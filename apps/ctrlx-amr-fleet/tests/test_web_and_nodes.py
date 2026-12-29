"""Web API, auth and node registry tests (no ctrlX needed)."""

import base64
import http.client
import io
import json
import os
import socket
import tempfile
import time
import unittest
from unittest import mock
from urllib.parse import quote

from app import auth, config, web_server
from app.datalayer_nodes import NodeRegistry, NodeSpec, NodeWriteError, build_node_specs
from app.amr_list import AmrList
from app.datalayer_service import DataLayerService
from app.fleet import FleetState
from app.map_files import MapFiles
from app.map_source import MapSource
from app.settings_rules import RULES
from app.settings_store import SettingsStore
from app.web_server import ClientGone, WebServer

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS_FILE = os.path.join(HERE, "..", "defaults", "settings.json")


def make_token(scopes, exp_offset=3600):
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    return "{}.{}.sig".format(b64({"alg": "none"}), b64({"scope": scopes, "exp": time.time() + exp_offset}))


def bearer(scopes):
    return {"Authorization": "Bearer " + make_token(list(scopes))}


class AuthTest(unittest.TestCase):
    def test_roles(self):
        """view < operate < configure; each scope gives its role and the ones below, nothing above."""
        cases = [((config.SCOPE_VIEW,), auth.VIEW), ((config.SCOPE_OPERATE,), auth.OPERATE),
                 ((config.SCOPE_CONFIGURE,), auth.CONFIGURE), ((config.SCOPE_ADMIN,), auth.CONFIGURE),
                 ((config.SCOPE_VIEW, config.SCOPE_OPERATE), auth.OPERATE), (("other.app.r",), None)]
        for scopes, role in cases:
            self.assertEqual(auth.role_of(set(scopes)), role, scopes)
            for needed in auth.ROLES:
                allowed = role is not None and auth.ROLES.index(role) >= auth.ROLES.index(needed)
                self.assertEqual(auth.allows(set(scopes), needed), allowed, (scopes, needed))
                if allowed:
                    auth.require(bearer(scopes), needed)
                else:
                    with self.assertRaises(auth.AuthError) as ctx:
                        auth.require(bearer(scopes), needed)
                    self.assertEqual(ctx.exception.status, 403)

    def test_role_names_match_the_manifest(self):
        with open(os.path.join(HERE, "..", "configs", "package-assets",
                               config.SNAP_NAME + ".package-manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        declared = {s["identifier"] for d in manifest["scopes-declaration"] for s in d["scopes"]}
        self.assertEqual(declared, set(auth.ROLE_SCOPES.values()))
        for menu in manifest["menus"].values():       # every role must see the menu entries
            for entry in menu:
                self.assertEqual(set(entry["permissions"]), declared, entry["id"])

    def test_unknown_role_is_a_bug(self):
        with self.assertRaises(RuntimeError):
            auth.require(bearer([config.SCOPE_ADMIN]), True)    # the old require(headers, write=True)

    def test_missing_expired_malformed(self):
        for headers in ({}, {"Authorization": "Bearer x.y"},
                        {"Authorization": "Bearer " + make_token([config.SCOPE_ADMIN], -10)}):
            with self.assertRaises(auth.AuthError) as ctx:
                auth.require(headers)
            self.assertEqual(ctx.exception.status, 401)

    def test_user_name(self):
        token = base64.urlsafe_b64encode(json.dumps({"name": "anna", "scope": []}).encode()).decode().rstrip("=")
        self.assertEqual(auth.user_name({"Authorization": "Bearer a." + token + ".s"}), "anna")
        self.assertEqual(auth.user_name({}), "")


class NodeRegistryTest(unittest.TestCase):
    def setUp(self):
        self.reg = NodeRegistry("root", [
            NodeSpec("a/ro", "string", "x"),
            NodeSpec("a/f", "float64", 0, writable=True, minimum=-1, maximum=1),
            NodeSpec("a/u", "uint64", 0, writable=True),
            NodeSpec("a/b", "bool8", False, writable=True),
        ])

    def test_write_validation(self):
        self.assertEqual(self.reg.write("a/f", 0.5), 0.5)
        for name, value, reason in [("a/ro", "y", "readonly"), ("a/f", 2, "range"), ("a/f", "1", "type"),
                                    ("a/f", float("nan"), "invalid"), ("a/u", -1, "range"),
                                    ("a/b", 1, "type"), ("nope", 1, "unknown")]:
            with self.assertRaises(NodeWriteError) as ctx:
                self.reg.write(name, value)
            self.assertEqual(ctx.exception.reason, reason, (name, value))

    def test_on_write_can_reject(self):
        def reject_odd(value):
            if value % 2:
                raise NodeWriteError("invalid", "odd")
        reg = NodeRegistry("root", [NodeSpec("a/even", "uint64", 0, writable=True, on_write=reject_odd)])
        self.assertEqual(reg.write("a/even", 4), 4)
        with self.assertRaises(NodeWriteError):
            reg.write("a/even", 5)
        self.assertEqual(reg.get("a/even"), 4)  # a rejected value is not stored

    def test_template_specs_are_valid(self):
        with open(DEFAULTS_FILE, encoding="utf-8") as f:
            settings = json.load(f)
        reg = NodeRegistry(config.DATALAYER_ROOT, build_node_specs(settings, "1.0.0"))
        for name in reg.snapshot():
            self.assertRegex(name, r"^[a-z0-9-]+(/[a-z0-9-]+)*$", "use lowercase-dash node names")


class WebApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        active = os.path.join(cls.tmp.name, "activeConfiguration")
        os.makedirs(active)
        cls.store = SettingsStore(os.path.join(active, config.SNAP_NAME, "settings.json"),
                                  DEFAULTS_FILE, active, RULES)
        cls.store.load_from_disk(create_if_missing=True)
        cls.fleet = FleetState(path_minutes=5)
        cls.dl = DataLayerService(cls.store.get(), "test", on_fleet_write=cls.fleet.receive)
        cls.store.add_listener(cls.dl.on_settings_changed)
        cls.maps = MapSource(config.MAP_SEARCH_DIRS)
        cls.maps.configure("HMI_Map.txt", 0)
        cls.maps.wait_idle(60)
        cls._port = config.DEV_HTTP_PORT
        config.DEV_HTTP_PORT = 0  # let the OS pick a free port
        cls.amr_list = AmrList(os.path.join(active, config.SNAP_NAME, "amr-list.txt"),
                               os.path.join(os.path.dirname(DEFAULTS_FILE), "amr-list.txt"))
        cls.appdata = os.path.join(active, config.SNAP_NAME)
        cls.map_files = MapFiles([("app data", cls.appdata), ("bundled", config.BUNDLED_MAPS_DIR)], cls.appdata,
                                 not_maps=("amr-list.txt",))
        cls.web = WebServer(cls.store, cls.dl, cls.fleet, cls.maps, cls.amr_list, cls.map_files)
        cls.web.start()
        cls.port = cls.web._server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.web.stop()
        config.DEV_HTTP_PORT = cls._port
        cls.tmp.cleanup()

    def req(self, method, path, body=None, scopes=(config.SCOPE_CONFIGURE,)):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Authorization": "Bearer " + make_token(list(scopes))} if scopes is not None else {}
        data = json.dumps(body) if body is not None else None
        conn.request(method, path, body=data, headers=headers)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        self.last_headers = dict(res.getheaders())
        return res.status, (json.loads(raw) if raw and res.getheader("Content-Type", "").startswith("application/json") else raw)

    def put_raw(self, path, data):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("PUT", path, body=data, headers={"Authorization": "Bearer " + make_token([config.SCOPE_CONFIGURE]),
                                                      "Content-Type": "text/plain"})
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        return res.status, json.loads(raw)


    def test_role_split(self):
        """The user's split 2026-11-10: a route refuses (403) the role just below the one it needs."""
        below = {auth.OPERATE: (config.SCOPE_VIEW,), auth.CONFIGURE: (config.SCOPE_OPERATE,)}
        routes = [("PUT", "/settings", {}, auth.CONFIGURE), ("POST", "/settings/reset", None, auth.CONFIGURE),
              ("GET", "/amr-list", None, auth.CONFIGURE), ("PUT", "/amr-list", {"ids": []}, auth.CONFIGURE),
              ("GET", "/maps", None, auth.CONFIGURE), ("PUT", "/maps/x.txt", None, auth.CONFIGURE)]
        for method, path, body, needed in routes:
            res = self.req(method, config.API_PREFIX + path, body, scopes=below[needed])
            self.assertEqual(res[0], 403, (method, path, needed))

    def test_maps(self):
        """Map drop-down: the bundled maps and uploads into the app data (not the AMR list)."""
        url = config.API_PREFIX + "/maps"
        status, body = self.req("GET", url)
        self.assertEqual((status, body["active"], body["canUpload"]), (200, "HMI_Map.txt", True))
        self.assertIn(("HMI_Map.txt", "bundled"), [(m["name"], m["source"]) for m in body["maps"]])
        self.assertNotIn("amr-list.txt", [m["name"] for m in body["maps"]])
        data = b"0\t0\n40\t0\n0\t40\n"
        try:
            status, entry = self.put_raw(url + "/hall-2.txt", data)
            self.assertEqual((status, entry["name"], entry["source"], entry["size"]), (200, "hall-2.txt", "app data", len(data)))
            status, problem = self.put_raw(url + "/hall-2.txt", data * 2000)   # exists: 409 (the body is drained)
            self.assertEqual(status, 409, problem)
            status, entry = self.put_raw(url + "/hall-2.txt?replace=1", data * 2)
            self.assertEqual((status, entry["size"]), (200, 2 * len(data)))
            status, problem = self.put_raw(url + "/" + quote("bad name.txt"), data)
            self.assertEqual(status, 400, problem)
            status, problem = self.put_raw(url + "/words.txt", b"no map here\n")
            self.assertEqual(status, 400, problem)
            self.assertIn("no map points", problem["detail"])
            self.assertEqual(self.req("GET", url, scopes=(config.SCOPE_VIEW,))[0], 403)   # settings only
            names = [m["name"] for m in self.req("GET", url)[1]["maps"]]
            self.assertIn("hall-2.txt", names)
            self.assertNotIn("words.txt", names)
        finally:
            for name in ("hall-2.txt", "words.txt"):
                if os.path.exists(os.path.join(self.appdata, name)):
                    os.remove(os.path.join(self.appdata, name))

    def handle(self, request, answer=False):
        """One request on a socket pair, handled in this thread. answer=False: the client is gone before the answer."""
        client, server = socket.socketpair()
        with client, server:
            client.sendall(request.encode("latin-1"))
            if not answer:
                client.close()
            self.web._server.RequestHandlerClass(server, ("local", 0), self.web._server)
            server.close()
            return client.makefile("rb").read() if answer else None

    def request(self, method, path, token=True, length=0):
        auth_line = "Authorization: {}\r\n".format(bearer([config.SCOPE_CONFIGURE])["Authorization"]) if token else ""
        return "{} {} HTTP/1.0\r\n{}Content-Length: {}\r\n\r\n".format(method, path, auth_line, length)

    def test_a_closed_page_is_no_error(self):
        """The browser closes the page while its requests are on their way: nothing in the Logbook."""
        for request in (self.request("GET", config.URL_PREFIX + "/"),                           # static file
                        self.request("GET", config.API_PREFIX + "/status"),
                        self.request("GET", config.API_PREFIX + "/status", token=False),        # 401: answer to an error
                        self.request("GET", config.API_PREFIX + "/nothing"),                    # 404
                        self.request("GET", config.URL_PREFIX),                                 # redirect
                        self.request("PUT", config.API_PREFIX + "/settings", length=100),       # body never arrived
                        "BREW / HTTP/1.0\r\n\r\n"):                                            # answered by http.server
            with self.subTest(request.splitlines()[0]), self.assertNoLogs("web", level="INFO"):
                try:
                    self.handle(request)
                except ClientGone:                       # outside of a route: the server's handle_error gets it
                    self.assertTrue(request.startswith("BREW"))
        self.assertIn(b"200 OK", self.handle(self.request("GET", config.API_PREFIX + "/status"), answer=True))

    def test_a_lost_connection_of_the_app_itself_stays_an_error(self):
        """E.g. a PLC or a camera closes its connection while a route talks to it."""
        for error in (ConnectionResetError("PLC gone"), BrokenPipeError("PLC gone")):
            with self.subTest(error), mock.patch.object(self.store, "get_redacted", side_effect=error), \
                    self.assertLogs("web", "ERROR") as logs:
                self.assertIn(b" 500 ", self.handle(self.request("GET", config.API_PREFIX + "/settings"), answer=True))
            self.assertIn("Unhandled error for GET", logs.output[0])

    def test_errors_outside_of_a_route(self):
        server = self.web._server
        for error, printed in ((ClientGone("reset"), False), (RuntimeError("bug"), True)):
            with mock.patch("sys.stderr", new_callable=io.StringIO) as err, self.assertNoLogs("web", level="INFO"):
                try:
                    raise error
                except Exception:
                    server.handle_error(None, ("local", 0))
            self.assertEqual("Traceback" in err.getvalue(), printed)

    def test_many_connections_at_once_are_not_refused(self):
        """A page loads 50 parts at once while the server is busy: refused connections = HTTP 502 (gotchas #102)."""
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "web.sock")
            server = web_server._UnixHTTPServer(path, mock.Mock())      # accepts nothing here = busy
            self.addCleanup(server.server_close)
            for _ in range(50):
                client = socket.socket(socket.AF_UNIX)
                self.addCleanup(client.close)
                client.setblocking(False)
                client.connect(path)                                    # BlockingIOError: the queue is full

    def test_client_gone_during_a_map_upload(self):
        """No error in the Logbook and nothing left in the app data; a disk error stays an error."""
        before = sorted(os.listdir(self.appdata))
        put = self.request("PUT", config.API_PREFIX + "/maps/gone.txt", length=1000) + "0\t0\n"
        with self.assertNoLogs("web", level="INFO"):
            self.handle(put)                                                    # the connection ends in the body
            with mock.patch.object(self.map_files, "save", side_effect=ClientGone(104, "Connection reset by peer")):
                self.assertEqual(self.handle(put, answer=True), b"")            # ... or is reset
        self.assertEqual(sorted(os.listdir(self.appdata)), before)
        with mock.patch.object(self.map_files, "save", side_effect=OSError(28, "No space left on device")), \
                self.assertLogs("web", "ERROR"):
            self.assertIn(b" 500 ", self.handle(self.request("PUT", config.API_PREFIX + "/maps/gone.txt"), answer=True))

    def test_static_index_without_token(self):
        status, body = self.req("GET", config.URL_PREFIX + "/", scopes=None)
        self.assertEqual(status, 200)
        self.assertIn(b"<html", body)

    def test_static_traversal_blocked(self):
        status, _ = self.req("GET", config.URL_PREFIX + "/../app/config.py", scopes=None)
        self.assertEqual(status, 404)

    def test_api_requires_token(self):
        status, _ = self.req("GET", config.API_PREFIX + "/settings", scopes=None)
        self.assertEqual(status, 401)

    def test_read_only_user_cannot_write(self):
        status, _ = self.req("PUT", config.API_PREFIX + "/settings", {"general": {"logLevel": "DEBUG"}},
                             scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 403)

    def test_settings_roundtrip(self):
        status, body = self.req("PUT", config.API_PREFIX + "/settings", {"fleet": {"staleAfterMs": 9000}})
        self.assertEqual(status, 200)
        self.assertEqual(body["fleet"]["staleAfterMs"], 9000)
        self.assertIn('"staleAfterMs":9000', self.dl.registry.get("settings/active"))
        status, body = self.req("PUT", config.API_PREFIX + "/settings", {"fleet": {"rotationUnit": "grad"}})
        self.assertEqual(status, 400)
        self.assertTrue(body["errors"])

    def test_values(self):
        status, body = self.req("GET", config.API_PREFIX + "/values")
        self.assertEqual(status, 200)
        self.assertIn("fleet/amrs", body)
        status, _ = self.req("PUT", config.API_PREFIX + "/values/status/heartbeat", {"value": 1})
        self.assertEqual(status, 400)

    def test_fleet(self):
        fleet_json = json.dumps({"amrs": [{"id": "A1", "x": 100, "y": 200, "rotation": 45, "state": "driving"}]})
        status, _ = self.req("PUT", config.API_PREFIX + "/values/fleet/amrs", {"value": fleet_json})
        self.assertEqual(status, 200)
        status, body = self.req("GET", config.API_PREFIX + "/fleet", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        self.assertEqual(body["amrs"], [{"id": "A1", "x": 100.0, "y": 200.0, "rotation": 45.0, "state": "driving"}])
        self.assertFalse(body["stale"])
        self.assertEqual(body["mapId"], self.maps.current().id)
        status, small = self.req("GET", config.API_PREFIX + "/fleet?since={}".format(body["revision"]),
                                 scopes=(config.SCOPE_VIEW,))
        self.assertTrue(small["unchanged"])
        self.assertNotIn("amrs", small)
        status, problem = self.req("PUT", config.API_PREFIX + "/values/fleet/amrs", {"value": "[{}]"})
        self.assertEqual(status, 400)
        self.assertIn("amrs[0].id", problem["detail"])
        status, body2 = self.req("GET", config.API_PREFIX + "/fleet", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(body2["revision"], body["revision"])  # rejected write: fleet unchanged
        self.assertIn("amrs[0].id", body2["lastError"])
        status, _ = self.req("GET", config.API_PREFIX + "/fleet", scopes=None)
        self.assertEqual(status, 401)
        status, _ = self.req("PUT", config.API_PREFIX + "/values/fleet/amrs", {"value": fleet_json},
                             scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 403)

    def test_fleet_path(self):
        for x in (0, 400, 800):
            fleet_json = json.dumps([{"id": "P 1/ä", "x": x, "y": 0, "rotation": 0}])
            status, _ = self.req("PUT", config.API_PREFIX + "/values/fleet/amrs", {"value": fleet_json})
            self.assertEqual(status, 200)
        url = config.API_PREFIX + "/fleet/path?id=" + quote("P 1/ä")
        status, body = self.req("GET", url, scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        self.assertEqual(body["id"], "P 1/ä")
        self.assertEqual([p[:2] for p in body["points"]], [[0, 0], [400, 0], [800, 0]])
        self.assertTrue(all(0 <= p[2] < 60 for p in body["points"]))
        status, _ = self.req("GET", config.API_PREFIX + "/fleet/path?id=nobody", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 404)
        status, _ = self.req("GET", url, scopes=None)
        self.assertEqual(status, 401)

    def test_amr_list(self):
        url = config.API_PREFIX + "/amr-list"
        status, body = self.req("GET", url)
        self.assertEqual((status, body["ids"], body["file"]), (200, ["AMR-01", "AMR-02", "AMR-03", "AMR-04"], "amr-list.txt"))
        status, body = self.req("PUT", url, {"ids": ["T1", "T2"]})
        self.assertEqual((status, body["ids"], body["count"]), (200, ["T1", "T2"], 2))
        status, body = self.req("PUT", url, {"text": "# uploaded\nU1,first\nU2;second\n"})   # a file upload
        self.assertEqual(body["ids"], ["U1", "U2"])
        status, problem = self.req("PUT", url, {"text": "U1\nU 2\nU1"})
        self.assertEqual(status, 400)
        self.assertEqual([e.split(":")[0] for e in problem["errors"]], ["line 2", "line 3"])
        status, _ = self.req("PUT", url, {"ids": "U1"})
        self.assertEqual(status, 400)
        self.assertEqual(self.amr_list.ids(), ["U1", "U2"])          # failed writes changed nothing
        with open(os.path.join(self.tmp.name, "activeConfiguration", config.SNAP_NAME, "amr-list.txt")) as f:
            self.assertIn("U2\n", f.read())                            # stored in the app data folder
        for method, body in (("GET", None), ("PUT", {"ids": []})):
            status, _ = self.req(method, url, body, scopes=(config.SCOPE_VIEW,))
            self.assertEqual(status, 403)                               # part of the settings

    def test_read_only_users_get_no_settings(self):
        reader = (config.SCOPE_VIEW,)
        for path in ("/settings", "/settings/meta", "/amr-list", "/maps"):
            status, _ = self.req("GET", config.API_PREFIX + path, scopes=reader)
            self.assertEqual(status, 403, path)
        status, values = self.req("GET", config.API_PREFIX + "/values", scopes=reader)   # without settings/active
        self.assertEqual(status, 200)
        self.assertNotIn("settings/active", values)
        self.assertTrue(all(not v["canWrite"] for v in values.values()))
        status, view = self.req("GET", config.API_PREFIX + "/view-config", scopes=reader)
        self.assertEqual(status, 200)
        self.assertEqual(set(view), {"style", "unitsPerMeter", "amrLengthM", "amrWidthM", "staleAfterMs",
                                     "refreshIntervalMs", "pathHistoryMinutes", "pathStepM"})
        self.assertEqual((view["pathHistoryMinutes"], view["pathStepM"]), (5, 0.25))
        self.assertRegex(view["style"]["accent"], r"^#[0-9a-f]{6}$")
        self.assertGreaterEqual(len(view["style"]["amrColors"]), 1)
        status, _ = self.req("GET", config.API_PREFIX + "/view-config", scopes=None)
        self.assertEqual(status, 401)
        status, s = self.req("GET", config.API_PREFIX + "/status", scopes=reader)
        self.assertEqual((s["role"], s["canOperate"], s["canConfigure"]), ("view", False, False))

    def test_style_settings_validated(self):
        status, body = self.req("PUT", config.API_PREFIX + "/settings",
                                {"style": {"accent": "#12ab34", "amrColors": ["#000000", "#ffffff"]}})
        self.assertEqual(status, 200)
        status, view = self.req("GET", config.API_PREFIX + "/view-config", scopes=(config.SCOPE_VIEW,))
        self.assertEqual((view["style"]["accent"], view["style"]["amrColors"]), ("#12ab34", ["#000000", "#ffffff"]))
        status, problem = self.req("PUT", config.API_PREFIX + "/settings",
                                   {"style": {"accent": "blue", "amrColors": ["#12345", "#123456"]}})
        self.assertEqual(status, 400)
        self.assertIn("style.accent: invalid format", problem["errors"])
        self.assertIn("style.amrColors[0]: invalid format", problem["errors"])
        status, problem = self.req("PUT", config.API_PREFIX + "/settings", {"style": {"amrColors": []}})
        self.assertIn("style.amrColors: at least 1 entries", problem["errors"])
        self.req("POST", config.API_PREFIX + "/settings/reset")

    def test_widget_files(self):
        """Home screen widget: static script + image, tag and URL consistent with the manifest."""
        manifest_file = os.path.join(HERE, "..", "configs", "package-assets", config.SNAP_NAME + ".package-manifest.json")
        with open(manifest_file, encoding="utf-8") as f:
            widgets = json.load(f)["uiExtensions"]["dashboard"]
        self.assertEqual(len(widgets), 1)
        w = widgets[0]
        for key in ("src", "image"):
            self.assertTrue(w[key].startswith(config.URL_PREFIX + "/"), key)
            status, body = self.req("GET", w[key], scopes=None)   # static: the ctrlX UI loads it without header
            self.assertEqual(status, 200, w[key])
        status, script = self.req("GET", w["src"], scopes=None)
        self.assertIn('TAG = "{}"'.format(w["tag"]).encode(), script)
        self.assertIn(b'sessionStorage.getItem("idm_token")', script)
        self.assertEqual(set(w["permissions"]), {config.SCOPE_VIEW, config.SCOPE_OPERATE, config.SCOPE_CONFIGURE})
        self.assertTrue(w["tag"].startswith(config.SNAP_NAME + "-"))

    def test_map_and_tiles(self):
        status, info = self.req("GET", config.API_PREFIX + "/map", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        self.assertTrue(info["loaded"], info)
        self.assertEqual((info["source"], info["width"], info["height"]), ("bundled", 520, 890))
        self.assertEqual(info["unitsPerMeter"], 1000.0)
        tile = config.API_PREFIX + "/map/tiles/{}/0/1/1.png".format(info["id"])
        status, png = self.req("GET", tile + "?color=ff0000", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertEqual(self.last_headers["Content-Type"], "image/png")
        for path, expected in [(tile + "?color=red", 400),
                               (config.API_PREFIX + "/map/tiles/{}/0/9/9.png".format(info["id"]), 404),
                               (config.API_PREFIX + "/map/tiles/0123456789ab/0/0/0.png", 404)]:
            status, _ = self.req("GET", path, scopes=(config.SCOPE_VIEW,))
            self.assertEqual(status, expected, path)
        status, _ = self.req("GET", tile, scopes=None)
        self.assertEqual(status, 401)

    def test_appdata_endpoints(self):
        status, _ = self.req("POST", config.API_PREFIX + "/appdata/save", {"phase": "save", "id": "t"})
        self.assertEqual(status, 204)
        status, _ = self.req("POST", config.API_PREFIX + "/appdata/load", {"phase": "query", "id": "t"},
                             scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 403)
        status, _ = self.req("POST", config.API_PREFIX + "/appdata/load", {"phase": "abort", "id": "t"})
        self.assertEqual(status, 204)


if __name__ == "__main__":
    unittest.main()
