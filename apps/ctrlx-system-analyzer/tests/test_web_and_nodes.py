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

from app import auth, config, grouping, web_server
from app.datalayer_nodes import NodeRegistry, NodeSpec, NodeWriteError, build_node_specs
from app.datalayer_service import DataLayerService
from app.main import Services
from app.settings_rules import RULES
from app.settings_store import SettingsStore
from app.web_server import ClientGone, WebServer
from tests.helpers import FakeProc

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
        cls.fake = FakeProc(os.path.join(cls.tmp.name, "proc"))
        cls.fake.add(100, "frame", "/system.slice/snap.alpha.control.service", "/snap/alpha/1/frame",
                     threads={101: {"comm": "worker"}}, pss=1500)
        os.makedirs(os.path.join(cls.tmp.name, "media", "USB1"))
        cls.services = Services(cls.store, proc_root=cls.fake.root, media_root=os.path.join(cls.tmp.name, "media"))
        cls.store.add_listener(cls.services.apply)
        now = time.time()
        for i in range(4):                      # four samples in the last minute
            cls.fake.update(100, utime=100 * i, anon=1000 + 10 * i)
            cls.fake.busy(100)
            cls.services.collector.sample(now - 40 + 10 * i)
        cls.dl = DataLayerService(cls.store.get(), "test", commands=cls.services.queries)
        cls.store.add_listener(lambda _s: cls.dl.on_settings_changed(cls.store.get_redacted()))
        cls._port = config.DEV_HTTP_PORT
        config.DEV_HTTP_PORT = 0  # let the OS pick a free port
        cls.web = WebServer(cls.store, cls.dl, cls.services)
        cls.web.start()
        cls.port = cls.web._server.server_address[1]
        cls.api = config.API_PREFIX

    @classmethod
    def tearDownClass(cls):
        cls.web.stop()
        config.DEV_HTTP_PORT = cls._port
        cls.tmp.cleanup()

    def req(self, method, path, body=None, scopes=(config.SCOPE_CONFIGURE,), raw=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Authorization": "Bearer " + make_token(list(scopes))} if scopes is not None else {}
        data = json.dumps(body) if body is not None else None
        conn.request(method, path, body=data, headers=headers)
        res = conn.getresponse()
        payload = res.read()
        conn.close()
        if raw:
            return res.status, payload, res
        return res.status, (json.loads(payload) if payload and res.getheader("Content-Type", "").startswith("application/json") else payload)


    def test_role_split(self):
        """The user's split 2026-11-10: a route refuses (403) the role just below the one it needs."""
        below = {auth.OPERATE: (config.SCOPE_VIEW,), auth.CONFIGURE: (config.SCOPE_OPERATE,)}
        routes = [("POST", "/events", {"text": "x"}, auth.OPERATE), ("PUT", "/settings", {}, auth.CONFIGURE),
              ("GET", "/settings", None, auth.CONFIGURE)]
        for method, path, body, needed in routes:
            res = self.req(method, config.API_PREFIX + path, body, scopes=below[needed])
            self.assertEqual(res[0], 403, (method, path, needed))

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

    def test_static_index_without_token(self):
        status, body = self.req("GET", config.URL_PREFIX + "/", scopes=None)
        self.assertEqual(status, 200)
        self.assertIn(b"<html", body)
        status, body = self.req("GET", config.URL_PREFIX + "/vendor/uPlot.iife.min.js", scopes=None)
        self.assertEqual(status, 200)

    def test_static_traversal_blocked(self):
        status, _ = self.req("GET", config.URL_PREFIX + "/../app/config.py", scopes=None)
        self.assertEqual(status, 404)

    def test_api_requires_token(self):
        for path in ("/settings", "/overview", "/series?ids=sys.cpu", "/export"):
            status, _ = self.req("GET", self.api + path, scopes=None)
            self.assertEqual(status, 401, path)

    def test_read_only_user_cannot_write(self):
        status, _ = self.req("PUT", self.api + "/settings", {"general": {"logLevel": "DEBUG"}},
                             scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 403)
        status, _ = self.req("POST", self.api + "/events", {"text": "x"}, scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 403)

    def test_settings_roundtrip(self):
        status, body = self.req("PUT", self.api + "/settings", {"leak": {"minMbPerHour": 2.5}})
        self.assertEqual(status, 200)
        self.assertEqual(body["leak"]["minMbPerHour"], 2.5)
        self.assertEqual(json.loads(self.dl.registry.get("settings/active"))["leak"]["minMbPerHour"], 2.5)
        status, body = self.req("PUT", self.api + "/settings", {"collector": {"intervalSeconds": 0}})
        self.assertEqual(status, 400)
        self.assertTrue(body["errors"])
        self.req("POST", self.api + "/settings/reset")

    def test_status_overview_group(self):
        status, body = self.req("GET", self.api + "/status", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        self.assertEqual(body["collector"]["samples"], 4)
        self.assertAlmostEqual(body["serverTime"], time.time(), delta=5)
        self.assertIn("tiers", body["history"])
        self.assertEqual(body["recording"]["state"], "off")
        oldest = min(t["oldest"] for t in body["history"]["tiers"] if t["oldest"])
        self.assertEqual(body["dataSince"], oldest)                # no medium: the RAM history
        status, body = self.req("GET", self.api + "/overview", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        alpha = [a for a in body["apps"] if a["key"] == "snap:alpha"][0]
        self.assertNotIn("processList", alpha)
        self.assertEqual(alpha["threads"], 2)
        status, body = self.req("GET", self.api + "/group?key=snap:alpha", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        self.assertEqual(body["processList"][0]["pid"], 100)
        self.assertEqual(len(body["processList"][0]["threadList"]), 2)
        status, _ = self.req("GET", self.api + "/group?key=snap:nope", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 404)

    def test_series(self):
        status, body = self.req("GET", self.api + "/series?ids=app.snap:alpha.anon,sys.cpu,app.snap:nope.anon&points=100",
                                scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        self.assertEqual(body["tier"], "raw")
        self.assertEqual(len(body["times"]), 4)
        self.assertAlmostEqual(body["series"]["app.snap:alpha.anon"]["avg"][-1], 1030 / 1024, places=2)
        self.assertNotIn("app.snap:nope.anon", body["series"])
        for bad in ("/series", "/series?ids=sys.cpu&from=10&to=5", "/series?ids=sys.cpu&from=x",
                    "/series?ids=sys.cpu&points=y"):
            status, _ = self.req("GET", self.api + bad, scopes=(config.SCOPE_VIEW,))
            self.assertEqual(status, 400, bad)

    def test_analysis(self):
        status, body = self.req("GET", self.api + "/analysis?level=apps", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        alpha = [r for r in body["results"] if r["entity"] == "app.snap:alpha"][0]
        self.assertEqual(alpha["verdict"], "insufficient")      # 30 s of data
        status, body = self.req("GET", self.api + "/analysis?level=processes&app=snap:alpha&metric=rss",
                                scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        self.assertEqual(body["results"][0]["process"], "frame")
        status, _ = self.req("GET", self.api + "/analysis?level=threads", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 400)

    def test_markers_by_api_and_datalayer(self):
        status, body = self.req("POST", self.api + "/events", {"text": "  test started "})
        self.assertEqual((status, body["type"], body["text"]), (200, "marker", "test started"))
        status, _ = self.req("PUT", self.api + "/values/events/marker", {"value": "from the PLC"})
        self.assertEqual(status, 200)
        status, body = self.req("GET", self.api + "/events", scopes=(config.SCOPE_VIEW,))
        texts = [e["text"] for e in body["events"]]
        self.assertIn("test started", texts)
        self.assertIn("from the PLC", texts)
        status, _ = self.req("POST", self.api + "/events", {"text": "  "})
        self.assertEqual(status, 400)
        status, _ = self.req("PUT", self.api + "/values/status/heartbeat", {"value": 1})
        self.assertEqual(status, 400)

    def test_analyzer_start_counts_as_restart_of_its_app(self):
        ev = self.services.events.add(time.time() - 20, "analyzer", "started",
                                      grouping.Group("snap:alpha", "alpha", "snap", "control", "alpha", True))
        try:
            status, body = self.req("GET", self.api + "/analysis?level=apps", scopes=(config.SCOPE_VIEW,))
            alpha = [r for r in body["results"] if r["entity"] == "app.snap:alpha"][0]
            self.assertEqual(alpha["restarts"], 1)
        finally:
            self.services.events._events.remove(ev)

    def test_media(self):
        status, body = self.req("GET", self.api + "/media", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 200)
        self.assertEqual([m["name"] for m in body["media"]], ["USB1"])

    def test_export(self):
        status, data, res = self.req("GET", self.api + "/export?level=apps&format=csv", scopes=(config.SCOPE_VIEW,), raw=True)
        self.assertEqual(status, 200)
        self.assertIn("attachment", res.getheader("Content-Disposition"))
        lines = data.decode().splitlines()
        self.assertTrue(lines[0].startswith("epoch,time,app,name,procs_min"))
        self.assertTrue(any(",snap:alpha,alpha," in line for line in lines[1:]))
        for level in ("processes", "threads", "system"):
            status, data, _ = self.req("GET", self.api + "/export?format=json&level=" + level,
                                       scopes=(config.SCOPE_VIEW,), raw=True)
            self.assertEqual(status, 200, level)
            self.assertIn("series", json.loads(data))
        status, _ = self.req("GET", self.api + "/export?level=nope", scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 400)

    def test_export_csv_every_level(self):
        """CSV export of each level (0.5.1: level=system answered 500, IndexError on the entity "sys")."""
        t1 = int(time.time()) + 1
        rng = "&from={}&to={}".format(t1 - 300, t1)
        expect = {"system": ("epoch,time,cpu_pct_min,", None),
                  "apps": ("epoch,time,app,name,procs_min,", ",snap:alpha,alpha,"),
                  "processes": ("epoch,time,app,process,pid,name,service,cpu_pct_min,", ",snap:alpha,"),
                  "threads": ("epoch,time,app,thread,pid,tid,name,cpu_pct_min,", ",snap:alpha,")}
        for level, (header, row_part) in expect.items():
            status, data, res = self.req("GET", self.api + "/export?format=csv&level=" + level + rng,
                                         scopes=(config.SCOPE_VIEW,), raw=True)
            self.assertEqual(status, 200, level)
            self.assertTrue(res.getheader("Content-Type").startswith("text/csv"), level)
            lines = data.decode().splitlines()
            self.assertTrue(lines[0].startswith(header), (level, lines[0]))
            self.assertGreater(len(lines), 1, level + ": no data rows")
            width = len(lines[0].split(","))
            for line in lines[1:]:
                self.assertEqual(len(line.split(",")), width, (level, line))
                if row_part:
                    self.assertIn(row_part, line, level)

    def test_appdata_endpoints(self):
        status, _ = self.req("POST", self.api + "/appdata/save", {"phase": "save", "id": "t"})
        self.assertEqual(status, 204)
        status, _ = self.req("POST", self.api + "/appdata/load", {"phase": "query", "id": "t"},
                             scopes=(config.SCOPE_VIEW,))
        self.assertEqual(status, 403)
        status, _ = self.req("POST", self.api + "/appdata/load", {"phase": "abort", "id": "t"})
        self.assertEqual(status, 204)


if __name__ == "__main__":
    unittest.main()
