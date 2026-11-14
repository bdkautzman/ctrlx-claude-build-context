"""Login and remote access (kit.js login screen; first in ctrlx-amr-fleet 1.1.0, user's request 2026-11-13): the
public prefix /public/v1 that kit.js asks without a token, and the dev-only login stand-in (no ctrlX needed)."""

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
from app.datalayer_service import DataLayerService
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


class _AppServer(unittest.TestCase):
    """The app's web server on a free port with its own app data (no tests of its own)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        active = os.path.join(cls.tmp.name, "activeConfiguration")
        os.makedirs(active)
        cls.store = SettingsStore(os.path.join(active, config.SNAP_NAME, "settings.json"), DEFAULTS_FILE, active, RULES)
        cls.store.load_from_disk(create_if_missing=True)
        cls.dl = DataLayerService(cls.store.get(), "test")
        cls._port = config.DEV_HTTP_PORT
        config.DEV_HTTP_PORT = 0
        cls.web = WebServer(cls.store, cls.dl)
        cls.web.start()
        cls.port = cls.web._server.server_address[1]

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


class PublicPrefixTest(_AppServer):
    # the API's routes with their bodies: none of them may answer below /public/v1 (also not with an admin token)
    ROUTES = [("GET", "/status", None), ("GET", "/values", None), ("PUT", "/values/setpoint", {"value": 1.0}),
              ("GET", "/settings", None), ("PUT", "/settings", {"example": {"label": "x"}}), ("GET", "/settings/meta", None),
              ("POST", "/settings/reset", None), ("POST", "/appdata/save", {"phase": "save", "id": "t"}),
              ("POST", "/appdata/load", {"phase": "abort", "id": "t"}), ("GET", "", None), ("GET", "/", None),
              ("GET", "/../api/v1/settings", None), ("GET", "/%2e%2e/api/v1/settings", None)]

    def test_every_public_route_is_404(self):
        """No anonymous view in the template: every /public/v1 path answers 404 like a path that doesn't exist, so
        kit.js shows its login screen - with and without a (made-up) admin token."""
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
        """The reverse proxy checks "restricted" without normalizing . and .. (X7, X3, 2026-11-13, gotchas #113:
        /<snap>/./api/... and /<snap>/public/../api/... arrive without a token check). The app must not normalize them
        into /api either: there a made-up token would count (auth.py reads scopes without checking signatures)."""
        before = self.store.get()
        for path in ("/./api/v1/settings", "/public/../api/v1/settings", "/public/v1/../../api/v1/settings",
                     "/%2e/api/v1/settings", "/public/%2e%2e/api/v1/settings", "/public/v1/%2e%2e/%2e%2e/api/v1/settings"):
            for method, body in (("GET", None), ("PUT", {"example": {"label": "forged"}})):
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
