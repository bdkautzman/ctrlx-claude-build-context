#!/usr/bin/env python3
"""Several apps' local dev servers (run-local.sh) behind ONE port - for a browser outside the build VM that reaches
only one forwarded port (the user forwards 8080 only, 2026-11-15). Like the ctrlX reverse proxy, by path:

    python3 tools/dev_proxy.py [--login] apps/ctrlx-a apps/ctrlx-b ...     -> http://localhost:8080/<snap>/
    python3 tools/dev_proxy.py --port 8080 apps/ctrlx-a ctrlx-b=8085        (ctrlx-b: a dev server already running)

APP (a folder with run-local.sh)  started with APP_DEV_HTTP_HOST=127.0.0.1 and the next free port from --port + 1
                                  (8081, 8082, ...); --login passes `--login` to every run-local.sh (the login screen)
SNAP=PORT                         a dev server that already runs on 127.0.0.1:PORT, only proxied
Routes:   /<snap>/...            -> that app's dev server, path unchanged (every app serves below /<snap>/)
          /identity-manager/...  -> the dev login (src/app/dev_login.py) of the app whose page sent it (Referer
                                    /<snap>/...): its token carries that app's scopes, as kit.js keeps one per app
          /                      -> a list of the apps
One origin for all apps, as on a device: the theme choice (localStorage) is shared, the logins are not
(sessionStorage per snap). The UI feedback overlay works per app (/<snap>/__dev/). Ctrl+C (or SIGTERM) stops the
proxy and the dev servers it started; they also end when the proxy is killed, and the proxy ends when the shell or
background task that started it ends. Dev only, standard library only.
"""

import argparse
import ctypes
import html
import http.client
import http.server
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse

HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade"}
IDM_PREFIX = "identity-manager"

try:
    _prctl = ctypes.CDLL(None, use_errno=True).prctl     # looked up before any fork (no import in preexec_fn)
except (OSError, AttributeError):
    _prctl = None


def _die_with_parent():
    """preexec_fn: SIGTERM to the dev server when the proxy dies (PR_SET_PDEATHSIG survives run-local.sh's exec)."""
    if _prctl:
        _prctl(1, signal.SIGTERM)


def first_segment(path):
    return urllib.parse.urlsplit(path).path.lstrip("/").split("/", 1)[0]


class Proxy(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ctrlx-kit-dev-proxy"

    def log_message(self, fmt, *args):     # quiet: the dev servers log their own requests
        pass

    def log_error(self, fmt, *args):
        sys.stderr.write("dev proxy: " + (fmt % args) + "\n")

    def _reply(self, status, ctype, text):
        data = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _index(self):
        rows = "".join('<li><a href="/{0}/">/{0}/</a> <small>127.0.0.1:{1}</small></li>'.format(html.escape(s), p)
                       for s, p in sorted(self.server.backends.items()))
        self._reply(200, "text/html; charset=utf-8",
                    "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                    "<title>Dev apps</title><body style='font:15px system-ui;margin:2em'><h1>Dev apps</h1>"
                    "<ul>" + rows + "</ul>")

    def _route(self):
        seg = first_segment(self.path)
        if seg in self.server.backends:
            return seg
        if seg == IDM_PREFIX:
            ref = first_segment(urllib.parse.urlsplit(self.headers.get("Referer", "")).path or "/")
            return ref if ref in self.server.backends else None
        return None

    def _forward(self):
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            self.close_connection = True
            return self._reply(411, "text/plain; charset=utf-8", "dev proxy: chunked request bodies not supported")
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None     # always read: keep-alive, also before an error
        if urllib.parse.urlsplit(self.path).path in ("", "/"):
            if self.command in ("GET", "HEAD"):
                return self._index()
            return self._reply(405, "text/plain; charset=utf-8", "dev proxy: method not allowed")
        snap = self._route()
        if snap is None:
            return self._reply(404, "text/plain; charset=utf-8", "dev proxy: no app for " + self.path)
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        port = self.server.backends[snap]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=300)
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            res = conn.getresponse()
        except OSError as e:
            conn.close()
            return self._reply(502, "text/plain; charset=utf-8",
                               "dev proxy: the dev server of {} (127.0.0.1:{}) is not reachable: {}".format(snap, port, e))
        try:
            self._copy(res)
        except (BrokenPipeError, ConnectionResetError):     # the browser went away
            self.close_connection = True
        finally:
            conn.close()

    def _copy(self, res):
        self.send_response(res.status, res.reason)
        for k, v in res.getheaders():
            if k.lower() not in HOP and k.lower() != "content-length":
                self.send_header(k, v)
        if self.command == "HEAD" or res.status in (204, 304) or res.status < 200:
            if res.getheader("Content-Length") is not None:
                self.send_header("Content-Length", res.getheader("Content-Length"))
            self.end_headers()
            return
        chunked = res.length is None                         # an HTTP/1.0 server without a length: re-chunk it
        self.send_header(*(("Transfer-Encoding", "chunked") if chunked else ("Content-Length", str(res.length))))
        self.end_headers()
        while True:
            data = res.read(65536)
            if not data:
                break
            self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data) if chunked else data)
        if chunked:
            self.wfile.write(b"0\r\n\r\n")

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _forward


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64      # several tabs of one origin open their connections at once (socketserver default: 5)


def make_server(host, port, backends):
    srv = Server((host, port), Proxy)
    srv.backends = dict(backends)
    return srv


def snap_name(app_dir):
    """`name:` of snap/snapcraft.yaml, else the folder name (apps/<snap-name>/ by the kit's convention)."""
    try:
        with open(os.path.join(app_dir, "snap", "snapcraft.yaml")) as f:
            m = re.search(r"^name:\s*['\"]?([a-z0-9-]+)", f.read(), re.M)
            if m:
                return m.group(1)
    except OSError:
        pass
    return os.path.basename(os.path.normpath(app_dir))


def port_free(port):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))    # fails too while a server listens on 0.0.0.0:port
            return True
        except OSError:
            return False


def next_free_port(start, taken):
    port = start
    while port in taken or not port_free(port):
        port += 1
    return port


def _pipe(prefix, stream):
    with stream:
        for line in stream:
            sys.stdout.write(prefix + line)
            sys.stdout.flush()


def start_app(app_dir, port, login):
    env = dict(os.environ, APP_DEV_HTTP_HOST="127.0.0.1", APP_DEV_HTTP_PORT=str(port))
    proc = subprocess.Popen(["./run-local.sh"] + (["--login"] if login else []), cwd=app_dir, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            bufsize=1, preexec_fn=_die_with_parent)
    threading.Thread(target=_pipe, args=("[{}] ".format(snap_name(app_dir)), proc.stdout), daemon=True).start()
    return proc


def wait_listening(port, proc=None, timeout=60.0):
    """True once 127.0.0.1:port accepts connections; False if proc ended or the time ran out."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return True
        except OSError:
            time.sleep(0.2)
    return False


def stop_apps(procs):
    for p in procs:
        if p.poll() is None:
            p.terminate()
    end = time.monotonic() + 5
    for p in procs:
        try:
            p.wait(max(0.1, end - time.monotonic()))
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def parse_apps(items, port):
    """[(snap, port, app_dir or None)]: folders get the next free port after `port`, SNAP=PORT entries their port."""
    fixed = {}
    out = []
    for item in items:
        if "=" in item and not os.path.isdir(item):
            snap, _, p = item.partition("=")
            if not snap or not p.isdigit():
                raise ValueError("expected SNAP=PORT or an app folder: " + item)
            fixed[snap] = int(p)
    taken = {port} | set(fixed.values())
    for item in items:
        if "=" in item and not os.path.isdir(item):
            snap = item.partition("=")[0]
            out.append((snap, fixed[snap], None))
            continue
        if not os.path.isfile(os.path.join(item, "run-local.sh")):
            raise ValueError("no run-local.sh in " + item)
        p = next_free_port(port + 1, taken)
        taken.add(p)
        out.append((snap_name(item), p, item))
    names = [s for s, _, _ in out]
    dup = {s for s in names if names.count(s) > 1}
    if dup:
        raise ValueError("app given twice: " + ", ".join(sorted(dup)))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="0.0.0.0", help="where the proxy listens (default 0.0.0.0: port forwarding)")
    ap.add_argument("--port", type=int, default=8080, help="the one port for all apps (default 8080)")
    ap.add_argument("--login", action="store_true", help="run-local.sh --login: the pages show the login screen")
    ap.add_argument("apps", nargs="+", metavar="APP", help="an app folder (apps/<snap>) or SNAP=PORT")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    _die_with_parent()     # a stopped background task kills only its shell: the proxy (own process group) ends too
    try:
        apps = parse_apps(a.apps, a.port)
        srv = make_server(a.host, a.port, {s: p for s, p, _ in apps})   # bind first: a busy port fails before any start
    except (ValueError, OSError) as e:
        sys.exit("dev proxy: {}".format(e))
    procs = []
    try:
        for snap, port, app_dir in apps:
            if app_dir:
                procs.append(start_app(app_dir, port, a.login))
        for (snap, port, app_dir), proc in zip([x for x in apps if x[2]], procs):
            if not wait_listening(port, proc):
                sys.exit("dev proxy: {} did not start on 127.0.0.1:{} (its output is above)".format(snap, port))
        for snap, port, app_dir in apps:
            if not app_dir and not wait_listening(port, timeout=0.5):
                print("dev proxy: warning - nothing listens on 127.0.0.1:{} for {} yet".format(port, snap))
        shown = "localhost" if a.host in ("0.0.0.0", "::") else a.host
        print("dev proxy: http://{}:{}/  (Ctrl+C stops it{})".format(
            shown, a.port, " and the dev servers it started" if procs else ""))
        for snap, port, app_dir in apps:
            how = ("run-local.sh" + (" --login" if a.login else "")) if app_dir else "already running"
            print("  http://{}:{}/{}/  -> 127.0.0.1:{} ({})".format(shown, a.port, snap, port, how))
        sys.stdout.flush()
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        stop_apps(procs)


if __name__ == "__main__":
    main()
