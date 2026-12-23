"""reader.py with a pure-Python camera: PLC handshakes, queue limit, errors, modes, history, settings."""

import json
import threading
import time
import unittest

from app import config
from app.camera import IncompleteImageError
from app.datalayer_nodes import NodeRegistry, NodeWriteError, build_node_specs
from tests.helpers import HAVE_IMAGING, FakeCamera, make_store, patch

if HAVE_IMAGING:
    import numpy as np

    from app import imaging
    from app.decoder import zxing
    from app.reader import IMAGE_RETRIES, MAX_CAMERA_ERRORS, MAX_QUEUE, Reader
    from app.simulator import Simulator


def wait_for(pred, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.02)
    return False


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy/zxing-cpp not available (README: Local development)")
class ReaderTest(unittest.TestCase):
    def setUp(self, changes=None):
        FakeCamera.reset()
        self.store = make_store(changes or {"camera": {"source": "simulated"},
                                            "simulation": {"width": 640, "height": 480, "codes": 2},
                                            "continuous": {"intervalMs": 100}, "live": {"intervalMs": 100}})
        self.reader = Reader(self.store, simulator=Simulator("/nonexistent", seed=3), camera_factory=FakeCamera)
        self.reg = NodeRegistry(config.DATALAYER_ROOT, build_node_specs(self.store.get(), "t", self.reader))
        self.reader.registry = self.reg
        self.store.add_listener(self.reader.on_settings)
        self.reader.start()
        self.assertTrue(wait_for(lambda: self.reader.status()["camera"]["state"] == "connected"))

    def tearDown(self):
        if FakeCamera.gate is not None:
            FakeCamera.gate.set()
        self.reader.stop()

    def seq(self):
        return self.reg.get("result/sequence")

    def read(self):
        req = self.reader.request_read("ui")
        self.assertTrue(req.done.wait(10))
        return req.result

    def test_trigger_handshake(self):
        self.reg.write("trigger", True)
        self.assertTrue(wait_for(lambda: self.seq() == 1))
        self.assertTrue(wait_for(lambda: self.reg.get("trigger") is False))
        self.assertFalse(self.reg.get("busy"))
        self.assertEqual(self.reg.get("result/source"), "trigger")
        summary = json.loads(self.reg.get("result/json"))
        self.assertEqual(summary["sequence"], 1)
        self.assertEqual(json.loads(self.reg.get("result/codes")), summary["codes"])
        self.assertEqual(self.reg.get("result/text"), summary["codes"][0]["text"])
        self.assertTrue(wait_for(lambda: self.reader.status()["last"] is not None))
        last = self.reader.status()["last"]
        self.assertGreaterEqual(len(last["simulation"]["expected"]), 1)
        self.assertEqual(self.reg.get("result/ok"), True)
        self.assertEqual(self.reg.get("result/count"), len(last["simulation"]["expected"]))
        self.assertEqual(sorted((c["format"], c["text"]) for c in last["codes"]),
                         sorted((e["format"], e["text"]) for e in last["simulation"]["expected"]))

    def test_second_true_while_pending_is_ignored(self):
        FakeCamera.gate = threading.Event()
        self.reg.write("trigger", True)
        self.reg.write("trigger", True)
        self.assertTrue(self.reg.get("busy"))
        FakeCamera.gate.set()
        self.assertTrue(wait_for(lambda: self.reg.get("trigger") is False))
        time.sleep(0.3)
        self.assertEqual(self.seq(), 1)

    def test_request_id_handshake(self):
        self.reg.write("request-id", 5)
        self.assertTrue(wait_for(lambda: self.reg.get("result/request-id") == 5))
        self.assertEqual(self.seq(), 1)
        self.assertEqual(self.reg.get("result/source"), "request")
        self.reg.write("request-id", 5)          # same id again: cyclic write, no new read
        self.reg.write("request-id", 0)          # reset
        time.sleep(0.3)
        self.assertEqual(self.seq(), 1)
        self.reg.write("request-id", 6)
        self.assertTrue(wait_for(lambda: self.reg.get("result/request-id") == 6))
        self.assertEqual(self.seq(), 2)

    def test_queue_limit(self):
        FakeCamera.gate = threading.Event()
        first = self.reader.request_read("ui")
        self.assertTrue(wait_for(lambda: self.reader.status()["queued"] == 0))   # running
        for i in range(MAX_QUEUE):
            self.reg.write("request-id", 100 + i)
        with self.assertRaises(NodeWriteError) as ctx:
            self.reg.write("request-id", 999)
        self.assertEqual(ctx.exception.reason, "invalid")
        with self.assertRaises(NodeWriteError):
            self.reg.write("trigger", True)
        self.assertEqual(self.reg.get("request-id"), 100 + MAX_QUEUE - 1)     # rejected value not stored
        FakeCamera.gate.set()
        self.assertTrue(first.done.wait(10))
        self.assertTrue(wait_for(lambda: self.seq() == 1 + MAX_QUEUE))
        self.assertTrue(wait_for(lambda: self.reg.get("busy") is False))
        self.assertEqual(self.reg.get("result/request-id"), 100 + MAX_QUEUE - 1)

    def test_camera_down_answers_with_error(self):
        FakeCamera.fail_open = "no camera at 192.0.2.5"
        self.reader.reconnect()
        self.assertTrue(wait_for(lambda: self.reader.status()["camera"]["state"] == "error"))
        self.reg.write("trigger", True)
        self.assertTrue(wait_for(lambda: self.seq() == 1))
        self.assertFalse(self.reg.get("result/ok"))
        self.assertIn("camera not connected: no camera", self.reg.get("result/error"))
        self.assertTrue(wait_for(lambda: self.reg.get("trigger") is False))
        self.assertEqual(self.reg.get("camera/state"), "error")
        FakeCamera.fail_open = None
        req = self.reader.request_read("ui")       # a read opens the camera right away
        self.assertTrue(req.done.wait(10))
        self.assertTrue(req.result["ok"])

    def test_grab_errors_reopen_camera(self):
        opened = FakeCamera.opened
        FakeCamera.grab_errors = ["no image within 3000 ms"] * MAX_CAMERA_ERRORS
        for _ in range(MAX_CAMERA_ERRORS):
            req = self.reader.request_read("ui")
            self.assertTrue(req.done.wait(10))
            self.assertEqual(req.result["error"], "no image within 3000 ms")
        self.assertTrue(wait_for(lambda: FakeCamera.opened == opened + 1))
        self.assertEqual(self.reg.get("camera/failures"), MAX_CAMERA_ERRORS)
        req = self.reader.request_read("ui")
        self.assertTrue(req.done.wait(10))
        self.assertIsNone(req.result["error"])

    def test_incomplete_image_is_taken_again(self):
        FakeCamera.grab_errors = [IncompleteImageError("image incomplete: timeout")] * IMAGE_RETRIES
        FakeCamera.grab_s = 0.02
        started = time.time()
        self.reg.write("request-id", 5)
        self.assertTrue(wait_for(lambda: self.reg.get("result/request-id") == 5))
        self.assertTrue(wait_for(lambda: self.reader.history()))
        self.assertEqual((self.reg.get("result/ok"), self.reg.get("result/error"), self.seq()), (True, "", 1),
                         "one request, one result")
        self.assertEqual(json.loads(self.reg.get("result/json"))["imageRetries"], IMAGE_RETRIES)
        self.assertEqual((self.reg.get("camera/failures"), self.reg.get("camera/frames"), self.reg.get("camera/error")),
                         (IMAGE_RETRIES, 1, ""), "the lost images stay visible")
        result = self.reader.history()[0]
        self.assertEqual(result["imageRetries"], IMAGE_RETRIES)
        self.assertGreaterEqual(result["grabMs"], 20.0 * (IMAGE_RETRIES + 1), "the time of the lost images included")
        self.assertEqual(self.reg.get("result/grab-ms"), result["grabMs"])
        self.assertGreaterEqual(result["epoch"], started + 0.02 * IMAGE_RETRIES, "the time of the image that was used")
        self.assertEqual(self.read()["imageRetries"], 0, "the next one has nothing to report")

    def test_incomplete_images_end_with_an_error(self):
        lost = IncompleteImageError("image incomplete: timeout")
        FakeCamera.grab_errors = [lost] * (IMAGE_RETRIES + 1)
        self.reg.write("trigger", True)
        self.assertTrue(wait_for(lambda: self.reg.get("trigger") is False and self.seq() == 1))
        self.assertEqual((self.reg.get("result/ok"), self.reg.get("result/error")), (False, "image incomplete: timeout"))
        self.assertEqual((FakeCamera.grabs, self.reg.get("camera/failures")), (IMAGE_RETRIES + 1, IMAGE_RETRIES + 1))
        self.assertIsNone(self.read()["error"])
        self.assertEqual(FakeCamera.opened, 1, "one failed read does not reopen the camera")
        FakeCamera.grab_errors = [lost] * (IMAGE_RETRIES + 1) * MAX_CAMERA_ERRORS
        for _ in range(MAX_CAMERA_ERRORS - 1):
            self.assertEqual(self.read()["error"], "image incomplete: timeout")
        self.assertEqual(FakeCamera.opened, 1, "a read counts as one error, however many images it lost")
        self.assertEqual(self.read()["error"], "image incomplete: timeout")
        self.assertTrue(wait_for(lambda: FakeCamera.opened == 2), "several reads in a row do")

    def test_only_incomplete_images_are_taken_again(self):
        FakeCamera.grab_errors = ["no image within 3000 ms"]
        self.assertEqual(self.read()["error"], "no image within 3000 ms")
        self.assertEqual(FakeCamera.grabs, 1)
        FakeCamera.grab_errors = [IncompleteImageError("image incomplete: timeout"), "acquisition start failed: busy"]
        self.assertEqual(self.read()["error"], "acquisition start failed: busy")
        self.assertEqual((FakeCamera.grabs, self.reg.get("camera/failures")), (3, 3))

    def test_lost_camera_ends_the_retries(self):
        FakeCamera.grab_errors = [IncompleteImageError("image incomplete: aborted")] * IMAGE_RETRIES
        FakeCamera.gate = threading.Event()
        req = self.reader.request_read("ui")
        self.assertTrue(wait_for(lambda: self.reader.status()["queued"] == 0))       # running: grab() waits for the gate
        FakeCamera.instances[-1].control_lost.set()
        FakeCamera.gate.set()
        self.assertTrue(req.done.wait(10))
        self.assertEqual((req.result["error"], FakeCamera.grabs), ("image incomplete: aborted", 1))
        self.assertTrue(wait_for(lambda: FakeCamera.opened == 2))

    def test_live_image_is_not_taken_again(self):
        patch(self.store, {"live": {"intervalMs": 5000}})        # one live image only
        FakeCamera.grab_errors = [IncompleteImageError("image incomplete: timeout")]
        self.assertIsNone(self.reader.touch_live())
        self.assertTrue(wait_for(lambda: self.reg.get("camera/failures") == 1))
        time.sleep(0.3)
        self.assertEqual((FakeCamera.grabs, self.reg.get("camera/frames")), (1, 0))

    def test_timing_and_packet_nodes(self):
        FakeCamera.packet_stats = {"resentPackets": 7, "missingPackets": 2}
        req = self.reader.request_read("ui")
        self.assertTrue(req.done.wait(10))
        self.assertEqual(self.reg.get("result/decode-ms"), req.result["decodeMs"])
        self.assertEqual(self.reg.get("camera/resent-packets"), 7)
        self.assertEqual(self.reg.get("camera/missing-packets"), 2)
        self.assertIn("decodeMs", json.loads(self.reg.get("result/json")))
        self.assertEqual(req.result["origin"], [0, 0])

    def test_reconnect_and_settings_forget_the_raised_delay(self):
        from app import camera as camera_mod
        self.addCleanup(camera_mod._raised_delay_us.clear)
        camera_mod._raised_delay_us["192.0.2.5"] = 60.0
        self.reader.reconnect()
        self.assertEqual(camera_mod._raised_delay_us, {})
        camera_mod._raised_delay_us["192.0.2.5"] = 60.0
        patch(self.store, {"camera": {"exposureUs": 5000.0}})     # no new stream: stays
        self.assertEqual(camera_mod._raised_delay_us, {"192.0.2.5": 60.0})
        patch(self.store, {"camera": {"packetDelayUs": 40.0}})
        self.assertEqual(camera_mod._raised_delay_us, {})

    def test_continuous(self):
        self.reg.write("continuous", True)
        self.assertTrue(wait_for(lambda: self.seq() >= 3))
        self.assertEqual(self.reg.get("result/source"), "continuous")
        self.reader.set_continuous(False)
        self.assertFalse(self.reg.get("continuous"))
        time.sleep(0.5)
        n = self.seq()
        time.sleep(0.5)
        self.assertEqual(self.seq(), n)

    def test_live_preview_is_not_decoded(self):
        self.assertIsNone(self.reader.touch_live())
        self.assertTrue(wait_for(lambda: (self.reader.touch_live() or {}).get("seq", 0) >= 2))
        live = self.reader.touch_live()
        self.assertTrue(live["jpeg"].startswith(b"\xff\xd8"))
        self.assertEqual((live["width"], live["height"]), (640, 480))
        self.assertTrue(self.reader.status()["live"])
        self.assertEqual(self.seq(), 0)

    def test_history_and_images(self):
        patch(self.store, {"images": {"historySize": 3}})
        for _ in range(5):
            self.assertTrue(self.reader.request_read("ui").done.wait(10))
        hist = self.reader.history()
        self.assertEqual([r["sequence"] for r in hist], [5, 4, 3])
        self.assertTrue(self.reader.image(4, "display").startswith(b"\xff\xd8"))
        self.assertTrue(self.reader.image(4, "thumb").startswith(b"\xff\xd8"))
        self.assertIsNone(self.reader.image(1, "display"))       # dropped from the history
        self.assertIsNone(self.reader.image(4, "full"))          # full size only for the newest
        self.assertTrue(self.reader.image(5, "full").startswith(b"\x89PNG"))

    def test_settings_changes(self):
        cam = FakeCamera.instances[-1]
        patch(self.store, {"camera": {"exposureUs": 5000.0}})
        self.assertTrue(wait_for(lambda: cam.exposure_applied == 1))
        self.assertFalse(cam.closed)
        patch(self.store, {"camera": {"address": "192.0.2.7"}})
        self.assertTrue(wait_for(lambda: cam.closed and len(FakeCamera.instances) == 2))
        self.assertTrue(wait_for(lambda: self.reader.status()["camera"]["state"] == "connected"))
        self.assertEqual(FakeCamera.instances[-1].settings["address"], "192.0.2.7")

    def test_decode_region(self):
        zx = zxing()
        a = np.asarray(zx.create_barcode("LEFT", zx.BarcodeFormat.QRCode).to_image(scale=4, add_quiet_zones=True))
        b = np.asarray(zx.create_barcode("RIGHT", zx.BarcodeFormat.QRCode).to_image(scale=4, add_quiet_zones=True))
        img = np.full((300, 700), 255, np.uint8)
        img[20:20 + a.shape[0], 20:20 + a.shape[1]] = a
        img[20:20 + b.shape[0], 400:400 + b.shape[1]] = b
        FakeCamera.frame = imaging.Frame(img, "Mono8")
        req = self.reader.request_read("ui")
        self.assertTrue(req.done.wait(10))
        self.assertEqual([c["text"] for c in req.result["codes"]], ["LEFT", "RIGHT"])
        patch(self.store, {"decode": {"roi": {"enabled": True, "x": 350, "y": 0, "width": 350, "height": 300}}})
        req = self.reader.request_read("ui")
        self.assertTrue(req.done.wait(10))
        self.assertEqual([c["text"] for c in req.result["codes"]], ["RIGHT"])
        self.assertEqual(req.result["region"], [350, 0, 350, 300])
        self.assertGreaterEqual(min(p[0] for p in req.result["codes"][0]["corners"]), 400)   # full-image pixels

    def test_camera_region(self):
        zx = zxing()
        a = np.asarray(zx.create_barcode("LEFT", zx.BarcodeFormat.QRCode).to_image(scale=4, add_quiet_zones=True))
        b = np.asarray(zx.create_barcode("RIGHT", zx.BarcodeFormat.QRCode).to_image(scale=4, add_quiet_zones=True))
        img = np.full((300, 700), 255, np.uint8)
        img[20:20 + a.shape[0], 20:20 + a.shape[1]] = a
        img[20:20 + b.shape[0], 400:400 + b.shape[1]] = b
        FakeCamera.frame = imaging.Frame(img, "Mono8")
        roi = {"enabled": True, "x": 350, "y": 0, "width": 350, "height": 300}
        patch(self.store, {"decode": {"roi": roi}})          # decoded in software: the camera stays open
        time.sleep(0.3)
        self.assertEqual(len(FakeCamera.instances), 1)
        self.assertIsNone(FakeCamera.instances[0].region)
        patch(self.store, {"decode": {"roi": {"onCamera": True}}})
        self.assertTrue(wait_for(lambda: len(FakeCamera.instances) == 2))
        self.assertEqual(FakeCamera.instances[-1].region, (350, 0, 350, 300))
        self.assertTrue(wait_for(lambda: self.reader.status()["camera"]["state"] == "connected"))
        req = self.reader.request_read("ui")
        self.assertTrue(req.done.wait(10))
        self.assertEqual([c["text"] for c in req.result["codes"]], ["RIGHT"])
        self.assertEqual((req.result["width"], req.result["height"], req.result["origin"]), (350, 300, [350, 0]))
        self.assertEqual(req.result["region"], [350, 0, 350, 300])
        self.assertGreaterEqual(min(p[0] for p in req.result["codes"][0]["corners"]), 400)   # sensor pixels
        self.assertEqual(self.reader.history()[0]["origin"], [350, 0])
        patch(self.store, {"decode": {"roi": {"x": 300, "width": 400}}})                     # a new region: reopened
        self.assertTrue(wait_for(lambda: len(FakeCamera.instances) == 3))
        self.assertEqual(FakeCamera.instances[-1].region, (300, 0, 400, 300))
        patch(self.store, {"decode": {"roi": {"enabled": False}}})                           # cleared: full frame
        self.assertTrue(wait_for(lambda: len(FakeCamera.instances) == 4))
        self.assertIsNone(FakeCamera.instances[-1].region)

    def test_camera_region_in_live_images(self):
        patch(self.store, {"decode": {"roi": {"enabled": True, "onCamera": True, "x": 100, "y": 50, "width": 200, "height": 100}}})
        self.assertTrue(wait_for(lambda: len(FakeCamera.instances) == 2))
        self.assertTrue(wait_for(lambda: (self.reader.touch_live() or {}).get("seq", 0) >= 1))
        live = self.reader.touch_live()
        self.assertEqual((live["width"], live["height"], live["origin"]), (200, 100, (100, 50)))

    def test_short_continuous_interval(self):
        patch(self.store, {"continuous": {"intervalMs": 10}})
        self.reg.write("continuous", True)
        self.assertTrue(wait_for(lambda: self.seq() >= 3))
        self.reader.set_continuous(False)


if __name__ == "__main__":
    unittest.main()
