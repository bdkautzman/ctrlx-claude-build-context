"""Login and remote access (kit.js of template 0.10.0; first in ctrlx-amr-fleet 1.1.0, user's request 2026-11-13; in
this app since 0.3.0, the user's choice 2026-12-09): the public prefix /public/v1 that kit.js asks without a token -
404 everywhere while the setting access.anonymousView is off (the default: the login screen), the anonymous view (the
view role, read-only: no PLC writes) while it is on - and the dev-only login stand-in (no ctrlX needed)."""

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
from app.controllers import ControllerManager
from app.datalayer_service import DataLayerService
from app.dev_fake_plc import FAKE_INFO, FakeLink, FakePlc
from app.plc_nodes import NodeMap
from app.settings_rules import RULES, validate_settings
from app.settings_store import SettingsStore
from app.web_server import WebServer

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS_FILE = os.path.join(HERE, "..", "defaults", "settings.json")
SRC = os.path.join(HERE, "..", "src")
PUB = config.PUBLIC_PREFIX
CTRL = "/controllers/plc"
SYM = "GVL_Demo.nInt"


def forged_token(scopes, name="mallory"):
    """What anyone can make: a JWT with any scopes and no valid signature (the proxy checks none on /public)."""
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    return "{}.{}.forged".format(b64({"alg": "HS256", "typ": "JWT"}),
                                 b64({"name": name, "scope": scopes, "exp": time.time() + 3600}))


ADMIN = {"Authorization": "Bearer " + forged_token([config.SCOPE_ADMIN])}


class _AppServer(unittest.TestCase):
    """The app's web server on a free port with its own app data and one controller, the demo PLC (no tests of its
    own)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        active = os.path.join(cls.tmp.name, "activeConfiguration")
        os.makedirs(active)
        cls.store = SettingsStore(os.path.join(active, config.SNAP_NAME, "settings.json"), DEFAULTS_FILE, active, RULES,
                                  validator=validate_settings)
        cls.store.load_from_disk(create_if_missing=True)
        cls.plc = FakePlc()
        cls.nodes = NodeMap()
        cls.manager = ControllerManager(cls.nodes, link_factory=lambda host, net_id, t: FakeLink(cls.plc),
                                        discover=lambda host: dict(FAKE_INFO))
        cls.manager.apply(cls.store.get())
        cls.store.add_listener(cls.manager.apply)
        cls.dl = DataLayerService(cls.store.get(), "test", plc_nodes=cls.nodes)
        cls.store.add_listener(cls.dl.on_settings_changed)
        cls._port = config.DEV_HTTP_PORT
        config.DEV_HTTP_PORT = 0
        cls.web = WebServer(cls.store, cls.dl, cls.manager)
        cls.web.start()
        cls.port = cls.web._server.server_address[1]
        entry = {"name": "plc", "host": "fake-plc", "amsNetId": "", "amsPort": 851, "pollIntervalMs": 50}
        status, body = cls.req(cls, "POST", config.API_PREFIX + "/controllers", entry, ADMIN)
        assert status == 201, body
        deadline = time.time() + 5
        while time.time() < deadline:
            st = next(c for c in cls.manager.snapshot() if c["name"] == "plc")
            if st["state"] == "connected" and st["plcState"] == 5:
                break
            time.sleep(0.02)
        else:
            raise AssertionError("demo PLC not connected: {}".format(st))

    @classmethod
    def tearDownClass(cls):
        cls.web.stop()
        cls.manager.stop()
        config.DEV_HTTP_PORT = cls._port
        cls.tmp.cleanup()

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=headers or {})
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        is_json = res.getheader("Content-Type", "").startswith("application/json")
        return res.status, (json.loads(raw) if raw and is_json else raw)

    def set_anonymous(self, on):
        """The setting access.anonymousView - the rest of the settings as they are (update() takes whole settings:
        a missing part would become its default, the controller with it)."""
        settings = self.store.get()
        settings["access"] = {"anonymousView": on}
        self.store.update(settings)

    def snapshot(self):
        """What a request below /public must never change: the settings (controllers, nodes), writes into the PLC."""
        return self.store.get(), list(self.plc.writes)


class PublicPrefixTest(_AppServer):
    # the API's routes with their bodies: none of them may answer below /public/v1 (also not with an admin token)
    ROUTES = [("GET", "/status", None), ("GET", "/values", None), ("PUT", "/values/nope", {"value": 1}),
              ("GET", "/controllers", None),
              ("POST", "/controllers", {"name": "x", "host": "fake-plc", "amsNetId": "", "amsPort": 851}),
              ("PUT", CTRL, {"pollIntervalMs": 60}), ("DELETE", CTRL, None),
              ("POST", "/discover", {"host": "fake-plc"}),
              ("POST", CTRL + "/route", {"user": "u", "password": "p", "routeName": "r"}),
              ("GET", CTRL + "/children?path=GVL_Demo", None), ("GET", CTRL + "/symbol?path=" + SYM, None),
              ("GET", CTRL + "/value?path=" + SYM, None), ("POST", CTRL + "/values", {"paths": [SYM]}),
              ("PUT", CTRL + "/symbol?path=" + SYM, {"value": "-1"}),
              ("GET", "/nodes", None), ("POST", "/nodes/plan", {"controller": "plc", "path": SYM}),
              ("POST", "/nodes", {"controller": "plc", "path": SYM}),
              ("POST", "/nodes/delete", {"controller": "plc", "addresses": ["x"]}),
              ("GET", "/settings", None), ("PUT", "/settings", {"style": {"accent": "#ff0000"}}),
              ("GET", "/settings/meta", None), ("POST", "/settings/reset", None),
              ("POST", "/appdata/save", {"phase": "save", "id": "t"}), ("POST", "/appdata/load", {"phase": "abort", "id": "t"}),
              ("GET", "", None), ("GET", "/", None),
              ("GET", "/../api/v1/settings", None), ("GET", "/%2e%2e/api/v1/settings", None)]

    def test_every_public_route_is_404(self):
        """Setting access.anonymousView off (the default): every /public/v1 path answers 404 like a path that doesn't
        exist, so kit.js shows its login screen - with and without a (made-up) admin token."""
        self.assertIs(self.store.get()["access"]["anonymousView"], False)
        _, unknown = self.req("GET", config.URL_PREFIX + "/no-such-route")
        before = self.snapshot()
        for method, path, body in self.ROUTES:
            for headers in (None, ADMIN):
                status, answer = self.req(method, PUB + path, body, headers)
                self.assertEqual(status, 404, (method, path, headers))
                self.assertEqual(answer, unknown, (method, path))      # nothing tells that the route exists
        self.assertEqual(self.snapshot(), before)

    def test_api_status_is_not_anonymous(self):
        viewer = {"Authorization": "Bearer " + forged_token([config.SCOPE_VIEW], "anna")}
        status, s = self.req("GET", config.API_PREFIX + "/status", headers=viewer)
        self.assertEqual((status, s["role"], s["user"], s["anonymous"]), (200, "view", "anna", False))
        self.assertEqual(self.req("GET", config.API_PREFIX + "/status")[0], 401)

    def test_dot_segments_never_reach_the_api(self):
        """The reverse proxy checks "restricted" without normalizing . and .. (gotchas #121): the app must not
        normalize them into /api either - there a made-up token would count."""
        before = self.snapshot()
        for path in ("/./api/v1/settings", "/public/../api/v1/settings", "/public/v1/../../api/v1/settings",
                     "/%2e/api/v1/settings", "/public/%2e%2e/api/v1/settings", "/public/v1/%2e%2e/%2e%2e/api/v1/settings"):
            for method, body in (("GET", None), ("PUT", {"style": {"accent": "#ff0000"}})):
                status, answer = self.req(method, config.URL_PREFIX + path, body, ADMIN)
                self.assertEqual(status, 404, (method, path, answer))
        self.assertEqual(self.snapshot(), before)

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
    # every route of the view role: the GETs and the one read POST (PUBLIC_READ_POSTS)
    READS = [("GET", "/status"), ("GET", "/values"), ("GET", "/controllers"), ("GET", "/nodes"),
             ("GET", CTRL + "/children?path=GVL_Demo"), ("GET", CTRL + "/symbol?path=" + SYM),
             ("GET", CTRL + "/value?path=" + SYM), ("POST", CTRL + "/values")]

    def setUp(self):
        self.set_anonymous(True)
        self.addCleanup(self.set_anonymous, False)

    def test_status_is_the_anonymous_view(self):
        for headers in (None, ADMIN):                      # a made-up admin token changes nothing
            status, s = self.req("GET", PUB + "/status", headers=headers)
            self.assertEqual((status, s["anonymous"], s["role"], s["user"], s["canOperate"], s["canConfigure"]),
                             (200, True, "view", "", False, False), headers)

    def test_read_routes_answer_like_for_a_viewer(self):
        for method, route in self.READS:
            body = {"paths": [SYM]} if method == "POST" else None      # the one read POST: values of tree rows
            status, anon = self.req(method, PUB + route, body, ADMIN)
            self.assertEqual(status, 200, (route, anon))
            if route == "/status":
                continue
            _, viewer = self.req(method, config.API_PREFIX + route, body, self.VIEWER)
            if route == "/values":
                self.assertEqual(sorted(anon), sorted(viewer))          # the nodes a view user sees
                self.assertTrue(all(entry["canWrite"] is False for entry in anon.values()), anon)
            elif route == "/controllers":
                self.assertEqual([c["name"] for c in anon], [c["name"] for c in viewer])

    def test_everything_else_is_404_and_changes_nothing(self):
        before = self.snapshot()
        for method, path, body in PublicPrefixTest.ROUTES:
            if (method, path) in self.READS:
                continue
            for headers in (None, ADMIN):
                status, answer = self.req(method, PUB + path, body, headers)
                self.assertEqual(status, 404, (method, path, headers, answer))
        self.assertEqual(self.snapshot(), before)

    def test_no_plc_write_without_login(self):
        """The PLC browser's write (operate) is 404 below /public/v1, also with a made-up operator token."""
        before = self.snapshot()
        operator = {"Authorization": "Bearer " + forged_token([config.SCOPE_OPERATE])}
        for headers in (None, operator, ADMIN):
            self.assertEqual(self.req("PUT", PUB + CTRL + "/symbol?path=" + SYM, {"value": "-1"}, headers)[0], 404)
        self.assertEqual(self.snapshot(), before)

    def test_a_read_post_still_gets_only_the_view_role(self):
        """PUBLIC_READ_POSTS opens a POST for the anonymous view - with the view role: a configure route stays 404."""
        before = self.snapshot()
        with mock.patch.object(web_server, "PUBLIC_READ_POSTS", (re.compile(r"/settings/reset"),)):
            self.assertTrue(web_server.public_route_allowed("POST", "/settings/reset"))
            self.assertEqual(self.req("POST", PUB + "/settings/reset", None, ADMIN)[0], 404)
        self.assertFalse(web_server.public_route_allowed("POST", "/settings/reset"))
        self.assertTrue(web_server.public_route_allowed("POST", CTRL + "/values"))
        self.assertFalse(web_server.public_route_allowed("POST", "/nodes/plan"))
        self.assertEqual(self.snapshot(), before)

    def test_dot_segments_never_reach_the_api(self):
        before = self.snapshot()
        for path in ("/public/../api/v1/settings", "/public/v1/../../api/v1/settings",
                     "/public/%2e%2e/api/v1/settings", "/public/v1/%2e%2e/%2e%2e/api/v1/settings",
                     "/public/v1/../v1/settings"):
            for method, body in (("GET", None), ("PUT", {"style": {"accent": "#ff0000"}})):
                self.assertEqual(self.req(method, config.URL_PREFIX + path, body, ADMIN)[0], 404, (method, path))
        self.assertEqual(self.snapshot(), before)

    def test_switching_it_off_closes_the_routes_at_once(self):
        self.assertEqual(self.req("GET", PUB + "/controllers")[0], 200)
        self.set_anonymous(False)
        for route in ("/status", "/values", "/controllers", CTRL + "/children?path=GVL_Demo"):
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
