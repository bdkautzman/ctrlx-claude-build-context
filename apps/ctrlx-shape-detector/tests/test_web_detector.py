"""The detector's web routes with a real Detector, PatternLibrary and FakeCamera (tests/data/scene-b.png): teach
(upload, preview, test, save), the pattern library, the pattern choice, detect, history, images - and the role of
every route."""

import base64
import http.client
import json
import os
import tempfile
import time
import unittest

from app import auth, config
from app.datalayer_nodes import Commands
from app.datalayer_service import DataLayerService
from app.settings_rules import RULES, validate_settings
from app.settings_store import SettingsStore
from tests.helpers import (DEFAULTS_FILE, HAVE_IMAGING, PARTS, SCENE_A, SQUARE_RECT, TRIANGLE_RECT, FakeCamera,
                           parts_doc, which_part)

if HAVE_IMAGING:
    from app.detector import Detector
    from app.patterns import PatternLibrary, TeachImages
    from app.web_server import WebServer
    from tests.helpers import scene_b_frame

API = config.API_PREFIX


def token(scope):
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    return "{}.{}.sig".format(b64({"alg": "none"}), b64({"scope": [scope], "exp": time.time() + 3600, "name": "t"}))


VIEW, OPERATE, CONFIGURE = config.SCOPE_VIEW, config.SCOPE_OPERATE, config.SCOPE_CONFIGURE


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class DetectorRoutesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        active = os.path.join(self.tmp.name, "activeConfiguration")
        os.makedirs(active)
        self.store = SettingsStore(os.path.join(active, config.SNAP_NAME, "settings.json"), DEFAULTS_FILE, active,
                                   RULES, validator=validate_settings)
        self.store.load_from_disk(create_if_missing=True)
        FakeCamera.reset()
        FakeCamera.frame = scene_b_frame()
        self.lib = PatternLibrary(os.path.join(self.tmp.name, "patterns"))
        commands = Commands()
        self.dl = DataLayerService(self.store.get(), "test", commands)
        self.det = Detector(self.store, self.lib, self.dl.registry, camera_factory=FakeCamera)
        commands.bind(self.det)
        self.store.add_listener(self.det.on_settings)
        self.det.start()
        self._port = config.DEV_HTTP_PORT
        config.DEV_HTTP_PORT = 0
        self.web = WebServer(self.store, self.dl, self.det, self.lib, TeachImages())
        self.web.start()
        self.port = self.web._server.server_address[1]

    def tearDown(self):
        self.web.stop()
        self.det.stop()
        config.DEV_HTTP_PORT = self._port

    def req(self, method, path, body=None, scope=CONFIGURE, raw=None, ctype="application/json"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        headers = {"Authorization": "Bearer " + token(scope)}
        data = raw
        if body is not None:
            data = json.dumps(body)
        if data is not None:
            headers["Content-Type"] = ctype
        conn.request(method, API + path, body=data, headers=headers)
        res = conn.getresponse()
        payload = res.read()
        conn.close()
        if res.getheader("Content-Type", "").startswith(("application/json", "application/problem+json")) and payload:
            return res.status, json.loads(payload)
        return res.status, payload

    def upload(self, path=SCENE_A):
        with open(path, "rb") as f:
            status, body = self.req("POST", "/teach/upload", raw=f.read(), ctype="image/png")
        self.assertEqual(status, 201, body)
        return body["teachId"]

    def save(self, name, rect, **params):
        tid = self.upload()
        status, body = self.req("POST", "/patterns", dict(teachId=tid, name=name, rect=dict(rect), **params))
        self.assertEqual(status, 201, body)
        return body

    def test_teach_preview_test_save(self):
        tid = self.upload()
        status, jpeg = self.req("GET", "/teach/{}.jpg".format(tid))
        self.assertEqual((status, jpeg[:2]), (200, b"\xff\xd8"))
        status, pre = self.req("POST", "/teach/preview", {"teachId": tid, "rect": SQUARE_RECT})
        self.assertEqual(status, 200, pre)
        self.assertEqual(pre["symmetryUsed"], 4)
        self.assertGreater(len(pre["edges"]), 50)
        self.assertAlmostEqual(pre["taught"]["ref"][0], 150.0, delta=0.5)
        status, test = self.req("POST", "/teach/test", {"teachId": tid, "rect": SQUARE_RECT})
        self.assertEqual((status, len(test["objects"])), (200, 1), test)
        # test on a new camera image (scene-b.png): two squares
        status, cam = self.req("POST", "/teach/camera")
        self.assertEqual(status, 201, cam)
        status, test = self.req("POST", "/teach/test", {"teachId": tid, "imageId": cam["teachId"], "rect": SQUARE_RECT})
        self.assertEqual(len(test["objects"]), 2, test)
        status, saved = self.req("POST", "/patterns", {"teachId": tid, "name": "Square", "rect": SQUARE_RECT,
                                                       "mask": [{"mode": "ignore", "size": 8, "points": [[100, 200]]}]})
        self.assertEqual((status, saved["id"], saved["name"], saved["maskStrokes"]), (201, 1, "Square", 1))
        status, one = self.req("GET", "/patterns/1", scope=VIEW)
        self.assertEqual((status, len(one["mask"])), (200, 1))
        status, jpeg = self.req("GET", "/patterns/1/teach.jpg", scope=VIEW)
        self.assertEqual((status, jpeg[:2]), (200, b"\xff\xd8"))
        status, lst = self.req("GET", "/patterns", scope=VIEW)
        self.assertEqual(([p["name"] for p in lst["patterns"]], lst["selected"]), (["Square"], []))

    def test_several_examples_and_views(self):
        """Examples from two pictures: preview per example, test, save, edit with the teach images it returns."""
        first, other = self.upload(PARTS), self.upload(PARTS)
        body = parts_doc(((1, 2), (3,)), views=[{"name": "Front"}, {"name": "Back"}], teachId=first)
        body["examples"][1]["teachId"] = other              # the one without a teachId is on the first picture
        status, pre = self.req("POST", "/teach/preview", body)
        self.assertEqual(status, 200, pre)
        self.assertEqual([e["view"] for e in pre["examples"]], [1, 1, 2])
        for part, e in zip((1, 2, 3), pre["examples"]):
            self.assertEqual(which_part(*e["ref"]), part)
            self.assertGreater(len(e["edges"]), 100)
        self.assertGreater(len(pre["examples"][0]["dropped"]), 20)
        self.assertEqual([v["name"] for v in pre["taught"]["views"]], ["Front", "Back"])
        status, test = self.req("POST", "/teach/test", body)
        self.assertEqual(sorted(o["viewName"] for o in test["objects"]), ["Back", "Front", "Front"], test)
        status, saved = self.req("POST", "/patterns", body)
        self.assertEqual((status, len(saved["examples"])), (201, 2), saved)
        self.assertTrue(os.path.exists(os.path.join(self.lib.get(1).folder, "teach-2.jpg")))
        status, one = self.req("GET", "/patterns/1", scope=VIEW)
        self.assertEqual([e["mask"] for e in one["examples"]], [[], []])
        status, teach = self.req("POST", "/teach/pattern/1")
        self.assertEqual((status, len(teach["examples"])), (201, 2))
        self.assertEqual(teach["examples"][0]["teachId"], teach["teachId"])         # the same picture
        self.assertNotEqual(teach["examples"][1]["teachId"], teach["teachId"])
        # only the first example drawn again: the others keep their pictures
        rect = dict(body["rect"], width=180)
        status, saved = self.req("PUT", "/patterns/1", {"teachId": teach["teachId"], "rect": rect})
        self.assertEqual((status, saved["rect"]["width"], len(saved["examples"])), (200, 180, 2), saved)
        self.assertTrue(os.path.exists(os.path.join(self.lib.get(1).folder, "teach-2.jpg")))
        status, bad = self.req("POST", "/teach/preview", dict(body, examples=[dict(body["examples"][0], view=5)]))
        self.assertEqual(status, 400, bad)

    def test_teach_errors(self):
        status, body = self.req("POST", "/teach/upload", raw=b"not an image", ctype="image/png")
        self.assertEqual(status, 400, body)
        status, body = self.req("POST", "/teach/preview", {"rect": SQUARE_RECT})
        self.assertEqual(status, 400)
        self.assertIn("teachId missing", json.dumps(body))
        status, body = self.req("POST", "/teach/preview", {"teachId": "t99-gone", "rect": SQUARE_RECT})
        self.assertEqual(status, 410, body)
        tid = self.upload()
        status, body = self.req("POST", "/teach/preview", {"teachId": tid, "rect": dict(SQUARE_RECT, width=4)})
        self.assertEqual(status, 400, body)                       # too small
        status, body = self.req("POST", "/patterns", {"teachId": tid, "name": "1,2", "rect": SQUARE_RECT})
        self.assertEqual(status, 400, body)
        self.save("Square", SQUARE_RECT)
        status, body = self.req("POST", "/patterns", {"teachId": tid, "name": "SQUARE", "rect": TRIANGLE_RECT})
        self.assertEqual(status, 409, body)
        status, body = self.req("POST", "/teach/result")
        self.assertEqual(status, 404, body)                       # no result yet

    def test_edit_choose_detect_delete(self):
        self.save("Square", SQUARE_RECT)
        self.save("Triangle", TRIANGLE_RECT)
        status, body = self.req("PUT", "/patterns/1", {"minScore": 0.85})
        self.assertEqual((status, body["minScore"]), (200, 0.85))
        status, body = self.req("PUT", "/patterns/1", {"rect": dict(SQUARE_RECT, angle=30)})
        self.assertEqual(status, 400, body)                       # geometry without a teach image
        status, teach = self.req("POST", "/teach/pattern/1")      # its own teach image back, then re-teach
        self.assertEqual((status, teach["pattern"]), (201, 1))
        status, body = self.req("PUT", "/patterns/1", {"teachId": teach["teachId"],
                                                       "rect": dict(SQUARE_RECT, width=126, height=126)})
        self.assertEqual((status, body["rect"]["width"], body["minScore"]), (200, 126.0, 0.85))
        # the choice of patterns (Patterns page check boxes) is the setting detection.patterns
        status, body = self.req("PUT", "/detection/patterns", {"patterns": [2]})
        self.assertEqual((status, body["selected"]), (200, [2]))
        self.assertEqual(self.store.get()["detection"]["patterns"], [2])
        status, body = self.req("PUT", "/detection/patterns", {"patterns": [5]})
        self.assertEqual(status, 404, body)                       # no such pattern
        status, body = self.req("PUT", "/detection/patterns", {"patterns": ["x"]})
        self.assertEqual(status, 400, body)
        status, result = self.req("POST", "/detect", {"wait": True}, scope=OPERATE)
        self.assertEqual((status, [o["name"] for o in result["objects"]]), (200, ["Triangle"]))
        status, result = self.req("POST", "/detect", {"wait": True, "patterns": [1]}, scope=OPERATE)
        self.assertEqual([o["name"] for o in result["objects"]], ["Square", "Square"])
        status, body = self.req("POST", "/detect", {"wait": True, "patterns": [7]}, scope=OPERATE)
        self.assertEqual(status, 404, body)
        status, det = self.req("GET", "/detector", scope=VIEW)
        self.assertEqual((det["last"]["sequence"], det["view"]["selected"]), (2, [2]))
        status, hist = self.req("GET", "/history", scope=VIEW)
        self.assertEqual([r["sequence"] for r in hist], [2, 1])
        status, img = self.req("GET", "/images/2/display", scope=VIEW)
        self.assertEqual((status, img[:2]), (200, b"\xff\xd8"))
        status, png = self.req("GET", "/images/2/full", scope=VIEW)
        self.assertEqual((status, png[:4]), (200, b"\x89PNG"))
        self.assertEqual(self.req("GET", "/images/1/full", scope=VIEW)[0], 404)
        status, teach = self.req("POST", "/teach/result", {"sequence": 2})
        self.assertEqual((status, teach["width"]), (201, 658))
        # deleting a chosen pattern takes it out of the choice
        self.assertEqual(self.req("DELETE", "/patterns/2")[0], 204)
        self.assertEqual(self.store.get()["detection"]["patterns"], [])
        self.assertEqual(self.req("GET", "/patterns/2", scope=VIEW)[0], 404)

    def test_export_import(self):
        self.save("Square", SQUARE_RECT, color="#ff8800", shape="circle")
        self.save("Triangle", TRIANGLE_RECT)
        status, doc = self.req("GET", "/patterns/export", scope=VIEW)
        self.assertEqual(status, 200)
        self.assertEqual([it["pattern"]["name"] for it in doc["patterns"]], ["Square", "Triangle"])
        self.assertEqual((doc["patterns"][0]["pattern"]["color"], doc["patterns"][0]["pattern"]["shape"]), ("#ff8800", "circle"))
        status, one = self.req("GET", "/patterns/export?ids=2", scope=VIEW)
        self.assertEqual([it["pattern"]["name"] for it in one["patterns"]], ["Triangle"])
        self.assertEqual(self.req("GET", "/patterns/export?ids=x", scope=VIEW)[0], 400)
        self.assertEqual(self.req("GET", "/patterns/export?ids=9", scope=VIEW)[0], 404)
        doc["patterns"][1]["pattern"]["name"] = "Triangle copy"
        raw = json.dumps(doc).encode()
        self.assertEqual(self.req("POST", "/patterns/import", raw=raw, scope=OPERATE)[0], 403)
        status, body = self.req("POST", "/patterns/import", raw=raw)
        self.assertEqual(status, 200, body)
        self.assertEqual([(d["id"], d["name"], d["replaced"]) for d in body["imported"]],
                         [(1, "Square", True), (3, "Triangle copy", False)])
        status, lst = self.req("GET", "/patterns", scope=VIEW)
        self.assertEqual([p["name"] for p in lst["patterns"]], ["Square", "Triangle", "Triangle copy"])
        self.assertEqual(self.req("POST", "/patterns/import", raw=b"{not json")[0], 400)
        self.assertEqual(self.req("POST", "/patterns/import", raw=b'{"format": "x"}')[0], 400)

    def test_roles(self):
        """Every route at the lowest role that may use it: show = view, run = operate, set up = configure."""
        self.save("Square", SQUARE_RECT)
        tid = self.upload()
        routes = [("GET", "/detector", None, auth.VIEW), ("GET", "/history", None, auth.VIEW),
                  ("GET", "/patterns", None, auth.VIEW), ("GET", "/patterns/1", None, auth.VIEW),
                  ("GET", "/patterns/1/teach.jpg", None, auth.VIEW), ("GET", "/media", None, auth.VIEW),
                  ("GET", "/patterns/export", None, auth.VIEW),
                  ("POST", "/detect", {"wait": True}, auth.OPERATE), ("POST", "/continuous", {"enabled": False}, auth.OPERATE),
                  ("POST", "/camera/reconnect", None, auth.OPERATE),
                  ("POST", "/cameras/discover", None, auth.CONFIGURE),
                  ("PUT", "/patterns/1", {"minScore": 0.7}, auth.CONFIGURE),
                  ("PUT", "/detection/patterns", {"patterns": []}, auth.CONFIGURE),
                  ("POST", "/teach/camera", None, auth.CONFIGURE), ("GET", "/teach/{}.jpg".format(tid), None, auth.CONFIGURE),
                  ("POST", "/teach/preview", {"teachId": tid, "rect": SQUARE_RECT}, auth.CONFIGURE),
                  ("POST", "/teach/test", {"teachId": tid, "rect": SQUARE_RECT}, auth.CONFIGURE),
                  ("POST", "/teach/pattern/1", None, auth.CONFIGURE)]
        for scope, role in ((VIEW, auth.VIEW), (OPERATE, auth.OPERATE), (CONFIGURE, auth.CONFIGURE)):
            for method, path, body, needed in routes:
                status, answer = self.req(method, path, body, scope=scope)
                allowed = auth.ROLES.index(role) >= auth.ROLES.index(needed)
                self.assertEqual(status in (200, 201, 202, 204), allowed, (role, method, path, status, answer))
                if not allowed:
                    self.assertEqual(status, 403, (role, method, path))
        with open(SCENE_A, "rb") as f:
            data = f.read()
        self.assertEqual(self.req("POST", "/teach/upload", raw=data, ctype="image/png", scope=OPERATE)[0], 403)
        self.assertEqual(self.req("POST", "/patterns", {"teachId": tid, "name": "X", "rect": TRIANGLE_RECT},
                                  scope=OPERATE)[0], 403)
        self.assertEqual(self.req("DELETE", "/patterns/1", scope=OPERATE)[0], 403)
        self.assertEqual(self.req("DELETE", "/patterns/1")[0], 204)

    def test_live(self):
        status, _ = self.req("GET", "/live?after=0", scope=OPERATE)
        self.assertIn(status, (200, 204))
        deadline = time.monotonic() + 20
        while status != 200 and time.monotonic() < deadline:
            time.sleep(0.2)
            status, img = self.req("GET", "/live?after=0", scope=OPERATE)
        self.assertEqual((status, img[:2]), (200, b"\xff\xd8"))


if __name__ == "__main__":
    unittest.main()
