"""detector.py with a pure-Python camera (tests/helpers.FakeCamera showing tests/data/scene-b.png): the PLC command
and the result nodes, the pattern choice, errors, queue limit, continuous detection, live pictures, history."""

import json
import math
import threading
import time
import unittest

from app import config
from app.camera import CameraError, IncompleteImageError
from app.datalayer_nodes import Commands, NodeRegistry, build_node_specs
from tests.helpers import (HAVE_IMAGING, SCENE_B_SQUARES, SCENE_B_TRIANGLE, FakeCamera, make_library, make_store,
                           patch)

if HAVE_IMAGING:
    from app.detector import (IMAGE_RETRIES, MAX_CAMERA_ERRORS, MAX_QUEUE, Detector, DetectorBusyError,
                              order_objects)
    from tests.helpers import scene_b_frame


def wait_for(pred, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class DetectorTest(unittest.TestCase):
    patterns = ("Square", "Triangle")

    def setUp(self):
        FakeCamera.reset()
        FakeCamera.frame = scene_b_frame()
        self.store = make_store({"camera": {"source": "simulated"}, "continuous": {"intervalMs": 50},
                                 "live": {"intervalMs": 100}})
        self.lib = make_library(self.patterns)
        self.addCleanup(self.lib.tmp.cleanup)
        commands = Commands()
        self.reg = NodeRegistry(config.DATALAYER_ROOT, build_node_specs(self.store.get(), "t", commands))
        self.det = Detector(self.store, self.lib, self.reg, camera_factory=FakeCamera)
        commands.bind(self.det)
        self.store.add_listener(self.det.on_settings)
        self.det.start()
        self.assertTrue(wait_for(lambda: self.det.status()["camera"]["state"] == "connected"))

    def tearDown(self):
        if FakeCamera.gate is not None:
            FakeCamera.gate.set()
        self.det.stop()

    def plc(self, patterns=""):
        """The PLC's handshake: parameter, execute true, wait for done/error, execute false -> (done, error-text)."""
        cmd = self.reg.spec("commands/detect/execute").group
        self.reg.write("commands/detect/patterns", patterns)
        self.reg.write("commands/detect/execute", True)
        self.assertTrue(cmd.wait(30))
        out = (self.reg.get("commands/detect/done"), self.reg.get("commands/detect/error-text"))
        self.reg.write("commands/detect/execute", False)
        return out

    def detect(self, patterns=None):
        req = self.det.request_detect("ui", patterns)
        self.assertTrue(req.done.wait(30))
        return req.result

    def test_plc_command_sets_the_result_nodes_before_done(self):
        self.assertEqual(self.plc(), (True, ""))
        reg = self.reg
        self.assertEqual((reg.get("result/sequence"), reg.get("result/source"), reg.get("result/ok"),
                          reg.get("result/count"), reg.get("busy")), (1, "plc", True, 3, False))
        self.assertEqual(list(reg.get("result/pattern")), ["Square", "Square", "Triangle"])   # order: pattern
        self.assertEqual(list(reg.get("result/pattern-id")), [1, 1, 2])
        self.assertEqual(list(reg.get("result/mirrored")), [False] * 3)
        self.assertEqual(list(reg.get("result/view")), [1] * 3)         # patterns with one view
        found = sorted(zip(reg.get("result/x"), reg.get("result/y"), reg.get("result/angle")))
        want = sorted(SCENE_B_SQUARES + [SCENE_B_TRIANGLE])
        for (x, y, a), (wx, wy, wa) in zip(found, want):
            self.assertLess(math.hypot(x - wx, y - wy), 0.5, found)
            self.assertLess(abs(a - wa), 0.5, found)
        self.assertTrue(all(0.95 < s <= 1.0 for s in reg.get("result/score")))
        self.assertEqual(list(reg.get("result/scale")), [1.0] * 3)
        summary = json.loads(reg.get("result/json"))
        self.assertEqual((summary["sequence"], summary["count"], summary["error"]), (1, 3, None))
        self.assertAlmostEqual(summary["objects"][0]["x"], reg.get("result/x")[0], places=3)
        self.assertGreater(reg.get("result/detect-ms"), 0.0)
        self.assertEqual(reg.get("result/error"), "")

    def test_plc_pattern_choice(self):
        self.assertEqual(self.plc("triangle"), (True, ""))
        self.assertEqual(list(self.reg.get("result/pattern")), ["Triangle"])
        self.assertEqual(self.plc("2, Square"), (True, ""))
        self.assertEqual(list(self.reg.get("result/pattern")), ["Triangle", "Square", "Square"])  # as asked
        done, error = self.plc("Hexagon")
        self.assertFalse(done)
        self.assertIn("unknown pattern 'Hexagon'", error)
        self.assertEqual(self.reg.get("result/sequence"), 2, "nothing detected for an unknown pattern")

    def test_settings_choose_the_patterns(self):
        patch(self.store, {"detection": {"patterns": [2]}})
        self.assertEqual([o["name"] for o in self.detect()["objects"]], ["Triangle"])
        self.assertEqual([o["name"] for o in self.detect([1])["objects"]], ["Square", "Square"])   # request wins
        self.lib.delete(2)
        self.assertEqual(self.det.selected_ids(), [], "a chosen pattern that is gone is left out")
        result = self.detect()
        self.assertIn("no pattern to look for", result["error"])
        patch(self.store, {"detection": {"patterns": []}})
        self.assertEqual(self.det.selected_ids(), [1], "none chosen: all")

    def test_order_and_max_results(self):
        patch(self.store, {"detection": {"order": "x"}})
        xs = [o["x"] for o in self.detect()["objects"]]
        self.assertEqual(xs, sorted(xs))
        patch(self.store, {"detection": {"order": "y", "maxResults": 2}})
        result = self.detect()
        self.assertEqual(len(result["objects"]), 2)
        self.assertTrue(any("detection.maxResults" in w for w in result["warnings"]))
        self.assertLessEqual(result["objects"][0]["y"], result["objects"][1]["y"])
        objs = [{"pattern": 2, "x": 1, "y": 5, "score": 0.9}, {"pattern": 1, "x": 3, "y": 2, "score": 0.95}]
        self.assertEqual([o["pattern"] for o in order_objects(objs, "pattern", [2, 1])], [2, 1])
        self.assertEqual([o["pattern"] for o in order_objects(objs, "score", [2, 1])], [1, 2])

    def test_nothing_found_is_no_error(self):
        from app import imaging
        _, np = imaging.cv()
        FakeCamera.frame = imaging.Frame(np.full((492, 658), 200, np.uint8), "Mono8")
        done, error = self.plc()
        self.assertEqual((done, error), (True, ""))
        self.assertEqual((self.reg.get("result/ok"), self.reg.get("result/count"), list(self.reg.get("result/x"))),
                         (False, 0, []))

    def test_camera_down_ends_with_an_error(self):
        FakeCamera.fail_open = "no camera at 192.0.2.9"
        self.det.reconnect()
        self.assertTrue(wait_for(lambda: self.det.status()["camera"]["state"] == "error"))
        self.assertEqual(self.reg.get("camera/state"), "error")
        done, error = self.plc()
        self.assertFalse(done)
        self.assertIn("192.0.2.9", error)
        self.assertIn("192.0.2.9", self.reg.get("result/error"))
        self.assertFalse(self.reg.get("result/ok"))

    def test_grab_errors_reopen_the_camera(self):
        FakeCamera.grab_errors = ["timeout"] * MAX_CAMERA_ERRORS
        for _ in range(MAX_CAMERA_ERRORS):
            self.assertEqual(self.detect()["error"], "timeout")
        self.assertTrue(wait_for(lambda: FakeCamera.opened >= 2), "reopened after the errors in a row")
        self.assertIsNone(self.detect()["error"])
        self.assertEqual(self.reg.get("camera/failures"), MAX_CAMERA_ERRORS)

    def test_incomplete_image_is_taken_again(self):
        FakeCamera.grab_errors = [IncompleteImageError("image incomplete: timeout")] * IMAGE_RETRIES
        FakeCamera.grab_s = 0.02
        self.assertEqual(self.plc(), (True, ""))
        self.assertEqual((self.reg.get("result/ok"), self.reg.get("result/count"), self.reg.get("result/sequence")),
                         (True, 3, 1), "one request, one result")
        self.assertEqual(json.loads(self.reg.get("result/json"))["imageRetries"], IMAGE_RETRIES)
        self.assertEqual((self.reg.get("camera/failures"), self.reg.get("camera/frames"), self.reg.get("camera/error")),
                         (IMAGE_RETRIES, 1, ""), "the lost images stay visible")
        result = self.det.history()[0]
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("2 incomplete images", result["warnings"][0])
        self.assertGreaterEqual(result["grabMs"], 20.0 * (IMAGE_RETRIES + 1), "the time of the lost images included")
        result = self.detect()
        self.assertEqual((result["imageRetries"], result["warnings"]), (0, []), "the next one has nothing to report")

    def test_incomplete_images_end_with_an_error(self):
        lost = IncompleteImageError("image incomplete: timeout")
        FakeCamera.grab_errors = [lost] * (IMAGE_RETRIES + 1)
        done, error = self.plc()
        self.assertEqual((done, error), (False, "image incomplete: timeout"))
        self.assertEqual((FakeCamera.grabs, self.reg.get("camera/failures")), (IMAGE_RETRIES + 1, IMAGE_RETRIES + 1))
        self.assertIsNone(self.detect()["error"])
        self.assertEqual(FakeCamera.opened, 1, "one failed detection does not reopen the camera")
        FakeCamera.grab_errors = [lost] * (IMAGE_RETRIES + 1) * MAX_CAMERA_ERRORS
        for _ in range(MAX_CAMERA_ERRORS):
            self.assertIsNotNone(self.detect()["error"])
        self.assertTrue(wait_for(lambda: FakeCamera.opened == 2), "several in a row do")

    def test_only_incomplete_images_are_taken_again(self):
        FakeCamera.grab_errors = ["no image within 3000 ms"]
        self.assertEqual(self.detect()["error"], "no image within 3000 ms")
        self.assertEqual(FakeCamera.grabs, 1)
        FakeCamera.grab_errors = [IncompleteImageError("image incomplete: timeout"), "acquisition start failed: busy"]
        self.assertEqual(self.detect()["error"], "acquisition start failed: busy")
        self.assertEqual((FakeCamera.grabs, self.reg.get("camera/failures")), (3, 3))

    def test_lost_camera_ends_the_retries(self):
        FakeCamera.grab_errors = [IncompleteImageError("image incomplete: aborted")] * IMAGE_RETRIES
        FakeCamera.gate = threading.Event()
        req = self.det.request_detect("ui")
        self.assertTrue(wait_for(lambda: self.det.status()["queued"] == 0))       # running: grab() waits for the gate
        FakeCamera.instances[-1].control_lost.set()
        FakeCamera.gate.set()
        self.assertTrue(req.done.wait(30))
        self.assertEqual((req.result["error"], FakeCamera.grabs), ("image incomplete: aborted", 1))
        self.assertTrue(wait_for(lambda: FakeCamera.opened == 2))

    def test_teach_image_is_taken_again_live_is_not(self):
        FakeCamera.grab_errors = [IncompleteImageError("image incomplete: timeout")]
        self.assertEqual(self.det.grab_teach()[0].shape, (492, 658))
        self.assertEqual(FakeCamera.grabs, 2)
        FakeCamera.grab_errors = [IncompleteImageError("image incomplete: timeout")]
        with self.assertRaises(CameraError):
            self.det.call(lambda _cam: self.det._grab(retries=0), timeout=10)
        self.assertEqual(FakeCamera.grabs, 3)

    def test_queue_limit(self):
        FakeCamera.gate = threading.Event()
        reqs = [self.det.request_detect("ui")]
        self.assertTrue(wait_for(lambda: self.det.status()["queued"] == 0))       # the first one is running
        reqs += [self.det.request_detect("ui") for _ in range(MAX_QUEUE)]
        with self.assertRaises(DetectorBusyError):
            self.det.request_detect("ui")
        self.assertTrue(self.reg.get("busy"))
        FakeCamera.gate.set()
        for r in reqs:
            self.assertTrue(r.done.wait(30))
        self.assertEqual([r.result["sequence"] for r in reqs], list(range(1, MAX_QUEUE + 2)))
        self.assertTrue(wait_for(lambda: self.reg.get("busy") is False))

    def test_continuous(self):
        self.reg.write("continuous", True)
        self.assertTrue(wait_for(lambda: self.reg.get("result/sequence") >= 3))
        self.assertEqual(self.reg.get("result/source"), "continuous")
        self.reg.write("continuous", False)
        time.sleep(0.2)
        n = self.reg.get("result/sequence")
        time.sleep(0.3)
        self.assertEqual(self.reg.get("result/sequence"), n, "stopped")
        self.assertFalse(self.det.status()["continuous"])

    def test_live_pictures_are_not_searched(self):
        self.assertIsNone(self.det.touch_live())
        self.assertTrue(wait_for(lambda: (self.det.touch_live() or {}).get("seq", 0) >= 2))
        live = self.det.touch_live()
        self.assertEqual(live["jpeg"][:2], b"\xff\xd8")
        self.assertEqual((live["width"], live["height"]), (658, 492))
        self.assertEqual(self.det.status()["sequence"], 0)

    def test_history_and_images(self):
        patch(self.store, {"images": {"historySize": 3}})
        for _ in range(4):
            self.detect()
        history = self.det.history()
        self.assertEqual([r["sequence"] for r in history], [4, 3, 2], "newest first, historySize kept")
        self.assertEqual(self.det.image(4, "display")[:2], b"\xff\xd8")
        self.assertEqual(self.det.image(2, "thumb")[:2], b"\xff\xd8")
        self.assertIsNone(self.det.image(1, "display"), "dropped from the history")
        self.assertEqual(self.det.image(4, "full")[:4], b"\x89PNG")
        self.assertIsNone(self.det.image(3, "full"), "full size only for the newest")
        gray, color, source = self.det.result_frame()
        self.assertEqual((gray.shape, color, source), ((492, 658), None, "result 4"))
        self.assertIsNone(self.det.result_frame(3))

    def test_teach_image_from_the_camera(self):
        gray, color, source = self.det.grab_teach()
        self.assertEqual((gray.shape, color, source), ((492, 658), None, "camera"))
        self.assertEqual(self.det.status()["sequence"], 0, "a teach image is no detection")

    def test_settings_reopen_or_apply_exposure(self):
        opened = FakeCamera.opened
        patch(self.store, {"camera": {"exposureUs": 5000.0}})
        self.assertTrue(wait_for(lambda: FakeCamera.instances[-1].exposure_applied >= 1))
        self.assertEqual(FakeCamera.opened, opened, "exposure: no reopen")
        patch(self.store, {"camera": {"address": "192.0.2.7"}})
        self.assertTrue(wait_for(lambda: FakeCamera.opened == opened + 1))


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class EmptyLibraryTest(DetectorTest):
    """No pattern taught yet: the detection says what to do (the first thing a new user sees)."""
    patterns = ()

    def test_no_pattern(self):
        done, error = self.plc()
        self.assertFalse(done)
        self.assertIn("teach one on the Patterns page", error)
        self.assertEqual(self.reg.get("result/sequence"), 1)
        self.assertFalse(self.reg.get("result/ok"))

    # the tests of DetectorTest need patterns
    test_plc_command_sets_the_result_nodes_before_done = test_plc_pattern_choice = None
    test_settings_choose_the_patterns = test_order_and_max_results = test_nothing_found_is_no_error = None
    test_camera_down_ends_with_an_error = test_grab_errors_reopen_the_camera = test_queue_limit = None
    test_continuous = test_history_and_images = None
    test_incomplete_image_is_taken_again = test_incomplete_images_end_with_an_error = None
    test_only_incomplete_images_are_taken_again = test_lost_camera_ends_the_retries = None


if __name__ == "__main__":
    unittest.main()
