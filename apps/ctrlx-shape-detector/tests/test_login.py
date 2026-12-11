"""Login and remote access (kit.js login screen; first in ctrlx-amr-fleet 1.1.0, user's request 2026-11-13): the
public prefix /public/v1 that kit.js asks without a token - 404 everywhere, or, while the setting access.anonymousView
is on, the anonymous view (view role, read-only; kit-wide since 2026-11-15) - and the dev-only login stand-in."""

import base64
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from app import config, dev_login, web_server
from app.datalayer_nodes import Commands
from app.datalayer_service import DataLayerService
from app.detector import Detector
from app.patterns import PatternLibrary, TeachImages
from app.settings_rules import RULES, validate_settings
from app.settings_store import SettingsStore
from app.web_server import WebServer
from tests.helpers import HAVE_IMAGING, FakeCamera, make_library

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS_FILE = os.path.join(HERE, "..", "defaults", "settings.json")
SRC = os.path.join(HERE, "..", "src")
PUB = config.PUBLIC_PREFIX


def forged_token(scopes, name="mallory"):
    """What anyone can make: a JWT with any scopes and no valid signature (the proxy checks none on /public)."""
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    return "{}.{}.forged".format(b64({"alg": "HS256", "typ": "JWT"}),
                                 b64({"name": name, "scope": scopes, "exp": time.time() + 3600}))


ADMIN = {"Authorization": "Bearer " + forged_token([config.SCOPE_ADMIN])}


class _AppServer(unittest.TestCase):
    """The app's web server on a free port with its own app data (no tests of its own)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        active = os.path.join(cls.tmp.name, "activeConfiguration")
        os.makedirs(active)
        cls.store = SettingsStore(os.path.join(active, config.SNAP_NAME, "settings.json"),
                                  DEFAULTS_FILE, active, RULES, validator=validate_settings)
        cls.store.load_from_disk(create_if_missing=True)
        FakeCamera.reset()
        # one taught pattern (needs OpenCV from .dev/), so its routes answer 200 for a viewer
        cls.library = make_library(("Square",)) if HAVE_IMAGING else PatternLibrary(os.path.join(cls.tmp.name, "p"))
        commands = Commands()
        cls.dl = DataLayerService(cls.store.get(), "test", commands)
        cls.detector = Detector(cls.store, cls.library, cls.dl.registry, camera_factory=FakeCamera)
        commands.bind(cls.detector)
        cls.store.add_listener(cls.dl.on_settings_changed)
        cls.store.add_listener(cls.detector.on_settings)
        cls.detector.start()
        cls._port = config.DEV_HTTP_PORT
        config.DEV_HTTP_PORT = 0
        cls.web = WebServer(cls.store, cls.dl, cls.detector, cls.library, TeachImages())
        cls.web.start()
        cls.port = cls.web._server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.web.stop()
        cls.detector.stop()
        config.DEV_HTTP_PORT = cls._port
        cls.tmp.cleanup()

    def snapshot(self):
        """What a request below /public must never change: the settings, the results, continuous detection, the
        pattern library."""
        api = config.API_PREFIX
        return (self.store.get(), self.req("GET", api + "/history", headers=ADMIN)[1],
                self.req("GET", api + "/detector", headers=ADMIN)[1]["continuous"],
                self.req("GET", api + "/patterns", headers=ADMIN)[1])

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=headers or {})
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        is_json = res.getheader("Content-Type", "").startswith("application/json")
        return res.status, (json.loads(raw) if raw and is_json else raw)


class PublicPrefixTest(_AppServer):
    # the API's routes with their bodies: none of them may answer below /public/v1 (also not with an admin token)
    ROUTES = [("GET", "/status", None), ("GET", "/detector", None), ("POST", "/detect", {"wait": True}),
              ("POST", "/continuous", {"enabled": True}), ("GET", "/live?after=0", None), ("GET", "/history", None),
              ("GET", "/images/1/display", None), ("GET", "/images/1/full", None), ("POST", "/cameras/discover", None),
              ("POST", "/camera/reconnect", None), ("GET", "/media", None),
              ("GET", "/patterns", None), ("GET", "/patterns/1", None), ("GET", "/patterns/1/teach.jpg", None),
              ("POST", "/patterns", {"teachId": "x", "name": "New"}), ("PUT", "/patterns/1", {"name": "Forged"}),
              ("DELETE", "/patterns/1", None), ("PUT", "/detection/patterns", {"patterns": [1]}),
              ("POST", "/teach/camera", None), ("POST", "/teach/result", None), ("POST", "/teach/pattern/1", None),
              ("GET", "/teach/abc.jpg", None), ("POST", "/teach/preview", {"teachId": "x"}),
              ("POST", "/teach/test", {"teachId": "x"}),
              ("GET", "/values", None), ("PUT", "/values/continuous", {"value": True}),
              ("GET", "/settings", None), ("PUT", "/settings", {"style": {"accent": "#ff0000"}}), ("GET", "/settings/meta", None),
              ("POST", "/settings/reset", None), ("POST", "/appdata/save", {"phase": "save", "id": "t"}),
              ("POST", "/appdata/load", {"phase": "abort", "id": "t"}), ("GET", "", None), ("GET", "/", None),
              ("GET", "/../api/v1/settings", None), ("GET", "/%2e%2e/api/v1/settings", None)]

    def test_every_public_route_is_404(self):
        """Setting access.anonymousView off (the default): every /public/v1 path answers 404 like a path that doesn't
        exist, so kit.js shows its login screen - with and without a (made-up) admin token."""
        self.assertIs(self.store.get()["access"]["anonymousView"], False)
        _, unknown = self.req("GET", config.URL_PREFIX + "/no-such-route")
        before = self.store.get()
        for method, path, body in self.ROUTES:
            for headers in (None, ADMIN):
                status, answer = self.req(method, PUB + path, body, headers)
                self.assertEqual(status, 404, (method, path, headers))
                self.assertEqual(answer, unknown, (method, path))      # nothing tells that the route exists
        self.assertEqual(self.store.get(), before)

    def test_api_status_is_not_anonymous(self):
        viewer = {"Authorization": "Bearer " + forged_token([config.SCOPE_VIEW], "anna")}
        status, s = self.req("GET", config.API_PREFIX + "/status", headers=viewer)
        self.assertEqual((status, s["role"], s["user"], s["anonymous"]), (200, "view", "anna", False))
        self.assertEqual(self.req("GET", config.API_PREFIX + "/status")[0], 401)

    def test_dot_segments_never_reach_the_api(self):
        """The reverse proxy checks "restricted" without normalizing . and .. (X7, X3, 2026-11-13, gotchas #121:
        /<snap>/./api/... and /<snap>/public/../api/... arrive without a token check). The app must not normalize them
        into /api either: there a made-up token would count (auth.py reads scopes without checking signatures)."""
        before = self.store.get()
        for path in ("/./api/v1/settings", "/public/../api/v1/settings", "/public/v1/../../api/v1/settings",
                     "/%2e/api/v1/settings", "/public/%2e%2e/api/v1/settings", "/public/v1/%2e%2e/%2e%2e/api/v1/settings"):
            for method, body in (("GET", None), ("PUT", {"style": {"accent": "#ff0000"}})):
                status, answer = self.req(method, config.URL_PREFIX + path, body, ADMIN)
                self.assertEqual(status, 404, (method, path, answer))
        self.assertEqual(self.store.get(), before)

    def test_manifest_restricts_api_not_public(self):
        with open(os.path.join(HERE, "..", "configs", "package-assets",
                               config.SNAP_NAME + ".package-manifest.json"), encoding="utf-8") as f:
            restricted = json.load(f)["services"]["proxyMapping"][0]["restricted"]
        self.assertEqual(restricted, [config.URL_PREFIX + "/api"])
        self.assertFalse(PUB.startswith(config.URL_PREFIX + "/api"))   # not caught by a prefix match of /api

    def test_dev_no_auth_status_is_not_anonymous(self):
        """run-local.sh without login (dev only): the page learns from /public/v1/status that /api needs no token."""
        with mock.patch.object(config, "DEV_NO_AUTH", True):
            status, s = self.req("GET", PUB + "/status")
            self.assertEqual(self.req("GET", PUB + "/values")[0], 404)
        self.assertEqual((status, s["anonymous"], s["role"]), (200, False, "configure"))
        self.assertEqual(self.req("GET", PUB + "/status")[0], 404)


class AnonymousViewTest(_AppServer):
    """Setting access.anonymousView on: the view role's read routes below /public/v1, never more (web_server.py)."""
    VIEWER = {"Authorization": "Bearer " + forged_token([config.SCOPE_VIEW], "anna")}
    def setUp(self):
        self.store.update({"access": {"anonymousView": True}})
        self.addCleanup(self.store.update, {"access": {"anonymousView": False}})

    def test_status_is_the_anonymous_view(self):
        for headers in (None, ADMIN):                      # a made-up admin token changes nothing
            status, s = self.req("GET", PUB + "/status", headers=headers)
            self.assertEqual((status, s["anonymous"], s["role"], s["user"], s["canOperate"], s["canConfigure"]),
                             (200, True, "view", "", False, False), headers)

    def test_reads_answer_like_for_a_viewer_everything_else_404(self):
        """Every read (GET) a viewer may make answers below /public/v1 with the viewer's status (the user's choice for
        the barcode reader, kept here: "everything a view user sees"); writes and operate/configure routes: 404 -
        with and without a made-up admin token, and nothing changes."""
        routes = [r for r in PublicPrefixTest.ROUTES if ".." not in r[1] and "%2e" not in r[1]]   # dot segments: below
        viewer = {}
        for method, path, body in routes:                  # reads only: they change nothing
            if web_server.public_route_allowed(method, path.split("?")[0]):
                viewer[method, path] = self.req(method, config.API_PREFIX + path, body, self.VIEWER)[0]
        if HAVE_IMAGING:
            self.assertEqual(viewer["GET", "/patterns/1/teach.jpg"], 200)
        self.assertEqual(viewer["GET", "/teach/abc.jpg"], 403)              # configure: never in the anonymous view
        before = self.snapshot()
        for method, path, body in routes:
            want = viewer.get((method, path), 403)
            for headers in (None, ADMIN):
                status, answer = self.req(method, PUB + path, body, headers)
                self.assertEqual(status, 404 if want in (401, 403) else want, (method, path, headers, answer))
        self.assertEqual(self.snapshot(), before)

    def test_values_without_writes(self):
        status, anon = self.req("GET", PUB + "/values", headers=ADMIN)
        self.assertEqual(status, 200)
        _, viewer = self.req("GET", config.API_PREFIX + "/values", headers=self.VIEWER)
        self.assertEqual(sorted(anon), sorted(viewer))          # the nodes a view user sees
        self.assertTrue(all(entry["canWrite"] is False for entry in anon.values()), anon)

    def test_a_read_post_still_gets_only_the_view_role(self):
        """PUBLIC_READ_POSTS opens a POST for the anonymous view - with the view role: a configure route stays 404."""
        before = self.snapshot()
        with mock.patch.object(web_server, "PUBLIC_READ_POSTS", (re.compile(r"/settings/reset"),)):
            self.assertTrue(web_server.public_route_allowed("POST", "/settings/reset"))
            self.assertEqual(self.req("POST", PUB + "/settings/reset", None, ADMIN)[0], 404)
        self.assertFalse(web_server.public_route_allowed("POST", "/settings/reset"))
        self.assertEqual(self.snapshot(), before)

    def test_dot_segments_never_reach_the_api(self):
        before = self.store.get()
        for path in ("/public/../api/v1/settings", "/public/v1/../../api/v1/settings",
                     "/public/%2e%2e/api/v1/settings", "/public/v1/%2e%2e/%2e%2e/api/v1/settings",
                     "/public/v1/../v1/settings"):
            for method, body in (("GET", None), ("PUT", {"style": {"accent": "#ff0000"}})):
                self.assertEqual(self.req(method, config.URL_PREFIX + path, body, ADMIN)[0], 404, (method, path))
        self.assertEqual(self.store.get(), before)

    def test_switching_it_off_closes_the_routes_at_once(self):
        self.assertEqual(self.req("GET", PUB + "/values")[0], 200)
        self.store.update({"access": {"anonymousView": False}})
        for route in ("/status", "/values"):
            self.assertEqual(self.req("GET", PUB + route)[0], 404, route)

    def test_every_api_route_asks_require(self):
        """Handler._require is the only caller of auth.require: a route that read the token itself would let a
        made-up one count in the anonymous view (it drops the header, but the rule keeps it simple to check)."""
        with open(web_server.__file__, encoding="utf-8") as f:
            source = f.read()
        self.assertEqual(source.count("auth.require("), 1, "use self._require(role) in the routes")


class DevLoginTest(_AppServer):
    """The stand-in for the identity manager (APP_DEV_LOGIN=1, run-local.sh --login) - dev only."""

    def test_login_route_only_with_dev_login(self):
        body = {"name": "kit-view", "password": "kit-view"}
        self.assertEqual(self.req("POST", dev_login.ROUTE, body)[0], 404)       # default (and always in the snap)
        with mock.patch.object(config, "DEV_LOGIN", True), mock.patch.object(config, "DEV_NO_AUTH", False):
            status, answer = self.req("POST", dev_login.ROUTE, body)
            self.assertEqual((status, answer["token_type"]), (201, "Bearer"))
            headers = {"Authorization": "Bearer " + answer["access_token"]}
            status, s = self.req("GET", config.API_PREFIX + "/status", headers=headers)
            self.assertEqual((status, s["role"], s["user"]), (200, "view", "kit-view"))
            self.assertEqual(self.req("GET", PUB + "/status")[0], 404)         # -> kit.js: the login screen
            for wrong in ({"name": "kit-view", "password": "x"}, {"name": "nobody", "password": "nobody"}, {"name": "kit-view"}):
                status, problem = self.req("POST", dev_login.ROUTE, wrong)    # as ctrlX OS 4.6: 400, not 401
                self.assertEqual((status, problem["dynamicDescription"]), (400, "Invalid credentials"), wrong)
            none = self.req("POST", dev_login.ROUTE, {"name": "kit-none", "password": "kit-none"})[1]["access_token"]
            self.assertEqual(self.req("GET", config.API_PREFIX + "/status",
                                      headers={"Authorization": "Bearer " + none})[0], 403)
            self.assertEqual(self.req("DELETE", dev_login.ROUTE, headers=headers)[0], 204)

    def test_dev_login_config_never_in_the_snap(self):
        def flags(**env):
            clean = {k: v for k, v in os.environ.items()
                     if k not in ("SNAP", "SNAP_DATA", "SNAP_COMMON", "APP_DEV_NO_AUTH", "APP_DEV_LOGIN")}
            clean.update(env, PYTHONPATH=SRC)
            out = subprocess.run([sys.executable, "-c", "from app import config; print(config.DEV_LOGIN, config.DEV_NO_AUTH)"],
                                 env=clean, capture_output=True, text=True, check=True)
            return out.stdout.split()
        self.assertEqual(flags(), ["False", "False"])
        self.assertEqual(flags(APP_DEV_LOGIN="1"), ["True", "False"])
        self.assertEqual(flags(APP_DEV_LOGIN="1", APP_DEV_NO_AUTH="1"), ["True", "False"])   # login wins over no-auth
        with tempfile.TemporaryDirectory() as snap:                                          # inside the snap: never
            self.assertEqual(flags(APP_DEV_LOGIN="1", SNAP=snap, SNAP_DATA=snap, SNAP_COMMON=snap), ["False", "False"])

    def test_token_lifetime(self):
        with mock.patch.dict(os.environ, {"APP_DEV_TOKEN_SECONDS": "5"}):
            token = dev_login.login({"name": "kit-operate", "password": "kit-operate"})[1]["access_token"]
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        self.assertEqual((claims["exp"] - claims["iat"], claims["scope"]), (5, [config.SCOPE_OPERATE]))


if __name__ == "__main__":
    unittest.main()
