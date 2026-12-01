"""Self-test of tools/dev_proxy.py (no app, no device):  python3 -m unittest discover -s tools/tests"""

import http.client
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import dev_proxy  # noqa: E402


class Echo(http.server.BaseHTTPRequestHandler):
    """A dev server stand-in: answers with what it got (HTTP/1.0 like the apps; /nolength: no Content-Length)."""

    def log_message(self, *a):
        pass

    def _any(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode() if n else ""
        data = json.dumps({"name": self.server.name, "method": self.command, "path": self.path, "body": body,
                           "auth": self.headers.get("Authorization"), "conn": self.headers.get("Connection")}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Echo", "1")
        if not self.path.endswith("/nolength"):
            self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _any


def serve(srv):
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ProxyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backends = {}
        cls.servers = []
        for name in ("ctrlx-a", "ctrlx-b"):
            s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Echo)
            s.name = name
            cls.servers.append(serve(s))
            cls.backends[name] = s.server_address[1]
        cls.backends["ctrlx-down"] = free_port()              # nothing listens there
        cls.proxy = serve(dev_proxy.make_server("127.0.0.1", 0, cls.backends))
        cls.port = cls.proxy.server_address[1]

    @classmethod
    def tearDownClass(cls):
        for s in cls.servers + [cls.proxy]:
            s.shutdown()
            s.server_close()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def test_prefix_goes_to_its_app_with_path_query_and_token(self):
        r, data = self.req("GET", "/ctrlx-b/api/v1/status?x=1", headers={"Authorization": "Bearer t"})
        d = json.loads(data)
        self.assertEqual((r.status, d["name"], d["path"], d["auth"]), (200, "ctrlx-b", "/ctrlx-b/api/v1/status?x=1",
                                                                        "Bearer t"))
        self.assertEqual(r.getheader("X-Echo"), "1")
        self.assertIsNone(d["conn"], "hop-by-hop headers are not passed on")

    def test_body_is_forwarded(self):
        r, data = self.req("PUT", "/ctrlx-a/api/v1/settings", body=b'{"k": 1}',
                           headers={"Content-Type": "application/json"})
        self.assertEqual(json.loads(data)["body"], '{"k": 1}')

    def test_login_goes_to_the_app_of_the_page(self):
        for page, app in (("http://h:8080/ctrlx-a/", "ctrlx-a"), ("http://h:8080/ctrlx-b/browse.html?x", "ctrlx-b")):
            r, data = self.req("POST", "/identity-manager/api/v2/auth/token", body=b"{}", headers={"Referer": page})
            self.assertEqual((r.status, json.loads(data)["name"]), (200, app))

    def test_login_without_a_known_page_is_404(self):
        for headers in ({}, {"Referer": "http://h:8080/"}, {"Referer": "http://h:8080/ctrlx-other/"}):
            r, _ = self.req("POST", "/identity-manager/api/v2/auth/token", body=b"{}", headers=headers)
            self.assertEqual(r.status, 404, headers)

    def test_unknown_prefix_is_404_and_root_lists_the_apps(self):
        self.assertEqual(self.req("GET", "/ctrlx-c/")[0].status, 404)
        r, data = self.req("GET", "/")
        self.assertEqual(r.status, 200)
        self.assertIn(b'href="/ctrlx-a/"', data)
        self.assertIn(b'href="/ctrlx-b/"', data)

    def test_app_not_running_is_502(self):
        r, data = self.req("GET", "/ctrlx-down/")
        self.assertEqual(r.status, 502)
        self.assertIn(b"ctrlx-down", data)

    def test_response_without_length_arrives_whole(self):
        r, data = self.req("GET", "/ctrlx-a/nolength")
        self.assertEqual((r.status, r.getheader("Transfer-Encoding")), (200, "chunked"))
        self.assertEqual(json.loads(data)["path"], "/ctrlx-a/nolength")

    def test_head_has_no_body(self):
        r, data = self.req("HEAD", "/ctrlx-a/index.html")
        self.assertEqual((r.status, data), (200, b""))

    def test_keep_alive_serves_several_requests_on_one_connection(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        for path in ("/ctrlx-a/x", "/ctrlx-a/nolength", "/ctrlx-b/y"):
            c.request("GET", path)
            r = c.getresponse()
            self.assertEqual(json.loads(r.read())["path"], path)
        # an error answer reads the request body first, so the next request on the connection is intact
        c.request("POST", "/identity-manager/api/v2/auth/token", body=b'{"name": "x"}')
        r = c.getresponse()
        self.assertEqual(r.status, 404)
        r.read()
        c.request("GET", "/ctrlx-b/after")
        self.assertEqual(json.loads(c.getresponse().read())["path"], "/ctrlx-b/after")
        c.close()


RUN_LOCAL = """#!/usr/bin/env bash
echo "args=$* host=$APP_DEV_HTTP_HOST port=$APP_DEV_HTTP_PORT" > started.txt
exec python3 -m http.server --bind "$APP_DEV_HTTP_HOST" "$APP_DEV_HTTP_PORT"
"""


class AppsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def app(self, folder, name=None):
        d = os.path.join(self.tmp.name, folder)
        os.makedirs(os.path.join(d, "snap"))
        with open(os.path.join(d, "run-local.sh"), "w") as f:
            f.write(RUN_LOCAL)
        os.chmod(os.path.join(d, "run-local.sh"), 0o755)
        if name:
            with open(os.path.join(d, "snap", "snapcraft.yaml"), "w") as f:
                f.write("# x\nname: {}\nversion: 1.0.0\n".format(name))
        return d

    def test_snap_name_from_snapcraft_else_folder(self):
        self.assertEqual(dev_proxy.snap_name(self.app("x", "ctrlx-real")), "ctrlx-real")
        self.assertEqual(dev_proxy.snap_name(self.app("ctrlx-folder") + "/"), "ctrlx-folder")

    def test_parse_apps_ports(self):
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        self.addCleanup(busy.close)
        base = busy.getsockname()[1] - 1                      # base + 1 is busy, base + 2 is given below
        apps = dev_proxy.parse_apps([self.app("ctrlx-a"), "ctrlx-x={}".format(base + 2), self.app("ctrlx-b")], base)
        self.assertEqual([(s, p) for s, p, _ in apps][1], ("ctrlx-x", base + 2))
        started = [p for _, p, d in apps if d]
        self.assertEqual(len(set(started)), 2)
        self.assertTrue(all(p > base + 2 for p in started), (base, started))   # skips the busy and the given one
        with self.assertRaises(ValueError):
            dev_proxy.parse_apps([self.tmp.name], base)             # no run-local.sh
        with self.assertRaises(ValueError):
            dev_proxy.parse_apps(["ctrlx-x=1", "ctrlx-x=2"], base)  # twice

    def test_start_and_stop_an_app(self):
        d = self.app("ctrlx-s")
        port = dev_proxy.next_free_port(free_port(), set())
        proc = dev_proxy.start_app(d, port, login=True)
        try:
            self.assertTrue(dev_proxy.wait_listening(port, proc, timeout=20))
            with open(os.path.join(d, "started.txt")) as f:
                self.assertEqual(f.read().strip(), "args=--login host=127.0.0.1 port={}".format(port))
        finally:
            dev_proxy.stop_apps([proc])
        self.assertIsNotNone(proc.poll())
        self.assertTrue(dev_proxy.port_free(port))

    def test_proxy_and_its_apps_end_with_the_parent(self):
        # a stopped background task kills only the shell that started the proxy (gotcha: own process group)
        d = self.app("ctrlx-p")
        port = free_port()
        tool = os.path.join(os.path.dirname(os.path.abspath(dev_proxy.__file__)), "dev_proxy.py")
        parent = subprocess.Popen([sys.executable, "-c",
                                   "import subprocess, sys, time\n"
                                   "subprocess.Popen([sys.executable, sys.argv[1], '--host', '127.0.0.1', '--port', "
                                   "sys.argv[2], sys.argv[3]], start_new_session=True, stdout=subprocess.DEVNULL)\n"
                                   "time.sleep(120)", tool, str(port), d])
        started = os.path.join(d, "started.txt")
        try:
            self.assertTrue(dev_proxy.wait_listening(port, timeout=20), "the proxy did not start")
            end = time.monotonic() + 20
            while not os.path.exists(started) and time.monotonic() < end:
                time.sleep(0.1)
            with open(started) as f:
                app_port = int(f.read().split("port=")[1])
            self.assertTrue(dev_proxy.wait_listening(app_port, timeout=20), "the app did not start")
        finally:
            parent.kill()
            parent.wait()
        end = time.monotonic() + 15
        while time.monotonic() < end and not (dev_proxy.port_free(port) and dev_proxy.port_free(app_port)):
            time.sleep(0.2)
        self.assertTrue(dev_proxy.port_free(port), "the proxy outlived its parent")
        self.assertTrue(dev_proxy.port_free(app_port), "the app outlived the proxy")


if __name__ == "__main__":
    unittest.main()
