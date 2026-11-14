"""Anonymous view access (user's request 2026-11-13): the read-only routes below /public/v1, gated by the setting
access.anonymousView, and the dev-only login stand-in (no ctrlX needed)."""

import base64
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from app import config, dev_login
from app.amr_list import AmrList
from app.datalayer_service import DataLayerService
from app.fleet import FleetState
from app.map_files import MapFiles
from app.map_source import MapSource
from app.settings_rules import RULES
from app.settings_store import SettingsStore
from app.web_server import WebServer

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
CONFIGURE = {"Authorization": "Bearer " + forged_token([config.SCOPE_CONFIGURE], "anna")}


class _AppServer(unittest.TestCase):
    """The app's web server on a free port with its own app data (no tests of its own)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        active = os.path.join(cls.tmp.name, "activeConfiguration")
        os.makedirs(active)
        cls.appdata = os.path.join(active, config.SNAP_NAME)
        cls.store = SettingsStore(os.path.join(cls.appdata, "settings.json"), DEFAULTS_FILE, active, RULES)
        cls.store.load_from_disk(create_if_missing=True)
        cls.fleet = FleetState(path_minutes=5)
        cls.dl = DataLayerService(cls.store.get(), "test", on_fleet_write=cls.fleet.receive)
        cls.store.add_listener(cls.dl.on_settings_changed)
        cls.maps = MapSource(config.MAP_SEARCH_DIRS)
        cls.maps.configure("HMI_Map.txt", 0)
        cls.maps.wait_idle(60)
        cls._port = config.DEV_HTTP_PORT
        config.DEV_HTTP_PORT = 0
        amr_list = AmrList(os.path.join(cls.appdata, "amr-list.txt"),
                           os.path.join(os.path.dirname(DEFAULTS_FILE), "amr-list.txt"))
        map_files = MapFiles([("app data", cls.appdata), ("bundled", config.BUNDLED_MAPS_DIR)], cls.appdata,
                             not_maps=("amr-list.txt",))
        cls.web = WebServer(cls.store, cls.dl, cls.fleet, cls.maps, amr_list, map_files)
        cls.web.start()
        cls.port = cls.web._server.server_address[1]
        cls.dl.registry.write("fleet/amrs", json.dumps([{"id": "A1", "x": 100, "y": 200, "rotation": 0}]))
        cls.tile = "/map/tiles/{}/0/0/0.png".format(cls.maps.current().id)

    @classmethod
    def tearDownClass(cls):
        cls.web.stop()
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


class PublicAccessTest(_AppServer):
    def setUp(self):
        self.set_anonymous(False)

    def set_anonymous(self, on):
        settings = self.store.get()
        settings["access"]["anonymousView"] = on
        self.store.update(settings)

    # every GET route of /public/v1 (the view routes of /api/v1 plus /status)
    def get_routes(self):
        return ["/status", "/view-config", "/fleet", "/fleet?since=1", "/fleet/path?id=A1", "/map", self.tile]

    # what view users and above get on /api/v1, but never anyone on /public/v1
    WRITES_AND_SETTINGS = [
        ("PUT", "/settings", {"access": {"anonymousView": False}}), ("GET", "/settings", None),
        ("GET", "/settings/meta", None), ("POST", "/settings/reset", None), ("GET", "/values", None),
        ("PUT", "/values/fleet/amrs", {"value": "[]"}), ("GET", "/amr-list", None), ("PUT", "/amr-list", {"ids": []}),
        ("GET", "/maps", None), ("PUT", "/maps/x.txt", None), ("POST", "/appdata/save", {"phase": "save", "id": "t"}),
        ("POST", "/appdata/load", {"phase": "abort", "id": "t"}), ("PUT", "/fleet", {}), ("DELETE", "/fleet", None),
        ("POST", "/status", {}), ("GET", "/nothing", None), ("GET", "", None), ("GET", "/", None),
        ("GET", "/../api/v1/settings", None), ("GET", "/%2e%2e/api/v1/settings", None),
    ]

    def test_off_every_public_route_is_404(self):
        """Default off: every /public/v1 path answers 404 like a path that doesn't exist - also with an admin token."""
        self.assertFalse(self.store.get()["access"]["anonymousView"], "default must be off")
        _, unknown = self.req("GET", config.URL_PREFIX + "/no-such-route")
        for path in self.get_routes() + [p for _, p, _ in self.WRITES_AND_SETTINGS]:
            for headers in (None, ADMIN):
                status, body = self.req("GET", PUB + path, headers=headers)
                self.assertEqual(status, 404, (path, headers))
                self.assertEqual(body, unknown, path)       # nothing tells that the route exists
        for method, path, body in self.WRITES_AND_SETTINGS:
            self.assertEqual(self.req(method, PUB + path, body, ADMIN)[0], 404, (method, path))

    def test_on_get_routes_work_without_token(self):
        self.set_anonymous(True)
        for path in self.get_routes():
            status, body = self.req("GET", PUB + path)
            self.assertEqual(status, 200, (path, body))
        status, s = self.req("GET", PUB + "/status")
        self.assertEqual((s["role"], s["canOperate"], s["canConfigure"], s["anonymous"], s["user"]),
                         ("view", False, False, True, ""))
        self.assertEqual(s["app"], config.SNAP_NAME)
        status, fleet = self.req("GET", PUB + "/fleet")
        self.assertEqual([a["id"] for a in fleet["amrs"]], ["A1"])
        self.assertEqual(fleet["mapId"], self.maps.current().id)
        status, small = self.req("GET", PUB + "/fleet?since={}".format(fleet["revision"]))
        self.assertTrue(small["unchanged"])
        status, png = self.req("GET", PUB + self.tile + "?color=ff0000")
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertEqual(self.req("GET", PUB + "/fleet/path?id=nobody")[0], 404)
        self.assertEqual(self.req("GET", PUB + self.tile + "?color=red")[0], 400)

    def test_on_answers_equal_the_view_role(self):
        """The same handlers as the view routes of /api/v1 (view role there)."""
        self.set_anonymous(True)
        viewer = {"Authorization": "Bearer " + forged_token([config.SCOPE_VIEW])}
        for path in ("/view-config", "/map"):
            self.assertEqual(self.req("GET", PUB + path)[1], self.req("GET", config.API_PREFIX + path, headers=viewer)[1], path)
        pub, api = (self.req("GET", prefix + "/fleet/path?id=A1", headers=h)[1]       # points [x, y, age in s]:
                    for prefix, h in ((PUB, None), (config.API_PREFIX, viewer)))      # the age ticks between the calls
        self.assertEqual([p[:2] for p in pub["points"]], [p[:2] for p in api["points"]])
        api_status = self.req("GET", config.API_PREFIX + "/status", headers=viewer)[1]
        pub_status = self.req("GET", PUB + "/status")[1]
        self.assertFalse(api_status["anonymous"])
        for key in ("uptimeSeconds", "anonymous", "user"):
            api_status.pop(key)
            pub_status.pop(key)
        self.assertEqual(api_status, pub_status)

    def test_on_no_writes_no_settings(self):
        """On: still nothing but the GET view routes - writes, settings, values, maps, AMR list, app data: 404."""
        self.set_anonymous(True)
        before = self.store.get()
        for method, path, body in self.WRITES_AND_SETTINGS:
            for headers in (None, ADMIN, CONFIGURE):
                status, _ = self.req(method, PUB + path, body, headers)
                self.assertEqual(status, 404, (method, path, headers))
        self.assertEqual(self.store.get(), before)
        self.assertEqual(self.dl.registry.get("fleet/amrs"), json.dumps([{"id": "A1", "x": 100, "y": 200, "rotation": 0}]))

    def test_forged_admin_token_stays_view_only(self):
        """A made-up admin token on /public/v1 (not restricted: the proxy checks no signature) gives nothing more."""
        self.set_anonymous(True)
        for headers in (ADMIN, CONFIGURE, {"Authorization": "garbage"}):
            status, s = self.req("GET", PUB + "/status", headers=headers)
            self.assertEqual(status, 200)
            self.assertEqual((s["role"], s["canOperate"], s["canConfigure"], s["anonymous"], s["user"]),
                             ("view", False, False, True, ""), headers)
            self.assertEqual(self.req("PUT", PUB + "/settings", {"access": {"anonymousView": False}}, headers)[0], 404)
        self.assertTrue(self.store.get()["access"]["anonymousView"])

    def test_api_still_needs_a_token(self):
        """The setting opens /public/v1 only: /api/v1 keeps asking for a token (and the role)."""
        self.set_anonymous(True)
        for path in ("/status", "/fleet", "/view-config", "/map", "/settings"):
            self.assertEqual(self.req("GET", config.API_PREFIX + path)[0], 401, path)
        viewer = {"Authorization": "Bearer " + forged_token([config.SCOPE_VIEW])}
        self.assertEqual(self.req("GET", config.API_PREFIX + "/settings", headers=viewer)[0], 403)

    def test_toggle_takes_effect_without_restart(self):
        for on in (True, False, True, False):
            self.set_anonymous(on)
            self.assertEqual(self.req("GET", PUB + "/status")[0], 200 if on else 404, on)
            self.assertEqual(self.req("GET", PUB + "/fleet")[0], 200 if on else 404, on)

    def test_setting_is_configure_only(self):
        """The setting itself: not public, not for view users; old settings files without it load with it off."""
        viewer = {"Authorization": "Bearer " + forged_token([config.SCOPE_VIEW])}
        self.assertEqual(self.req("PUT", config.API_PREFIX + "/settings", {"access": {"anonymousView": True}},
                                  headers=viewer)[0], 403)
        status, body = self.req("PUT", config.API_PREFIX + "/settings", {"access": {"anonymousView": "yes"}},
                                headers=CONFIGURE)
        self.assertEqual(status, 400, body)
        self.assertIn("access.anonymousView: expected boolean, got string", body["errors"])
        self.assertEqual(RULES["access.anonymousView"]["label"], "Allow anonymous view access")
        old = self.store.get()
        del old["access"]
        self.store.update(old)                              # a configuration saved by 1.0.0
        self.assertIs(self.store.get()["access"]["anonymousView"], False)

    def test_dot_segments_never_reach_the_api(self):
        """The reverse proxy checks "restricted" without normalizing . and .. (X7, X3, 2026-11-13: /<snap>/./api/...
        and /<snap>/public/../api/... arrive without a token check). The app must not normalize them into /api either:
        there a forged token would count (auth.py reads scopes without checking signatures)."""
        self.set_anonymous(True)
        for path in ("/./api/v1/settings", "/public/../api/v1/settings", "/public/v1/../../api/v1/settings",
                     "/%2e/api/v1/settings", "/public/%2e%2e/api/v1/settings", "/public/v1/%2e%2e/%2e%2e/api/v1/settings"):
            for method, body in (("GET", None), ("PUT", {"access": {"anonymousView": False}})):
                status, answer = self.req(method, config.URL_PREFIX + path, body, ADMIN)
                self.assertEqual(status, 404, (method, path, answer))
        self.assertTrue(self.store.get()["access"]["anonymousView"])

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
        self.assertEqual((status, s["anonymous"], s["role"]), (200, False, "configure"))
        self.assertEqual(self.req("GET", PUB + "/status")[0], 404)   # without it: the setting decides (off)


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
