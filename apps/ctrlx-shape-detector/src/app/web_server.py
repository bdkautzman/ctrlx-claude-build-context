"""HTTP server behind the ctrlX reverse proxy (stdlib only, no web framework).

In the snap it listens on the Unix socket
    $SNAP_DATA/package-run/<snap>/web.sock
which the reverse proxy reaches via the package-manifest proxyMapping "binding".
Outside the snap (development) it listens on http://127.0.0.1:8080 with the same paths.

The proxy forwards the FULL path, so every route starts with config.URL_PREFIX.

Routes (role = the lowest role that may call it, auth.py: view < operate < configure)
  GET  /<snap>/                      index.html (static, unrestricted, no data!)
  GET  /<snap>/<file>                static assets from www/ (kit.js/kit.css: shared UI parts, widgets.js)
  GET  /<snap>/api/v1/status         view       (incl. the caller's role, the page colors - settings "style" - and
                                                  "about": author, url, license, AI note for the About dialog)
  GET  /<snap>/api/v1/values         view       (Data Layer nodes of this app the caller may see)
  PUT  /<snap>/api/v1/values/<name>  NodeSpec.write_role (default operate)  body {"value": ...}
  GET  /<snap>/api/v1/settings       configure
  GET  /<snap>/api/v1/settings/meta  configure  (defaults + rules for the settings form)
  PUT  /<snap>/api/v1/settings       configure  (validate, persist to app data, apply)
  POST /<snap>/api/v1/settings/reset configure
  POST /<snap>/api/v1/appdata/save   configure  Solutions save command
  POST /<snap>/api/v1/appdata/load   configure  Solutions load command
Shape detector (detector.py, patterns.py):
  GET  /<snap>/api/v1/detector                 view       camera, modes, newest result, chosen patterns, storage
  GET  /<snap>/api/v1/history                  view       results in RAM, newest first
  GET  /<snap>/api/v1/images/<seq>/<kind>      view       display|thumb (JPEG), full (PNG, newest result only)
  GET  /<snap>/api/v1/patterns                 view       the pattern library (outline and box for drawing)
  GET  /<snap>/api/v1/patterns/<id>            view       one pattern with its mask strokes
  GET  /<snap>/api/v1/patterns/<id>/teach.jpg  view       its teach image
  GET  /<snap>/api/v1/media                    view       mounted removable media
  POST /<snap>/api/v1/detect                   operate    body {"wait": true, "patterns": [ids]} -> the result
  POST /<snap>/api/v1/continuous               operate    body {"enabled": true|false}
  GET  /<snap>/api/v1/live?after=<seq>         operate    newest live JPEG (keeps live pictures coming), 204 = none
  POST /<snap>/api/v1/camera/reconnect         operate
  POST /<snap>/api/v1/cameras/discover         configure  GigE Vision cameras on the device's networks
  PUT  /<snap>/api/v1/detection/patterns       configure  body {"patterns": [ids]}: the patterns a detection uses
  POST /<snap>/api/v1/teach/camera             configure  a fresh camera image to teach from -> {teachId, ...}
  POST /<snap>/api/v1/teach/upload             configure  an image file (PNG/JPEG/BMP, raw body) -> {teachId, ...}
  POST /<snap>/api/v1/teach/result             configure  body {"sequence": n}: the newest result's image
  POST /<snap>/api/v1/teach/pattern/<id>       configure  a pattern's own teach images (to change its geometry); the
                                                            further examples' under "examples"
  GET  /<snap>/api/v1/teach/<teachId>.jpg      configure  a teach image
  POST /<snap>/api/v1/teach/preview            configure  body {teachId, pattern parameters} -> edges, symmetry; further
                                                            examples: "examples": [{teachId, view, rect, ...}]
  POST /<snap>/api/v1/teach/test               configure  body {teachId, imageId, pattern parameters} -> objects
  POST /<snap>/api/v1/patterns                 configure  body {teachId, pattern parameters} -> new pattern
  PUT  /<snap>/api/v1/patterns/<id>            configure  parameters (+ teachId: taught again)
  GET  /<snap>/api/v1/patterns/export[?ids=1,3] view       download: the patterns as one JSON file (files as base64)
  POST /<snap>/api/v1/patterns/import           configure  such a file (raw body): same name = replaced, others added
  DELETE /<snap>/api/v1/patterns/<id>          configure
Live pictures need the operate role: they make the camera take pictures.
All /api paths are "restricted" in the manifest -> the proxy validates the token.
  ANY  /<snap>/public/v1/...         the anonymous view (_public; user's request 2026-11-13, in every app since
                                     2026-11-15): a page opened without the ctrlX menu (an IXON web view, a bookmark)
                                     has no token; kit.js asks GET /public/v1/status - 404: the login screen; 200: the
                                     page without login, view only. Only while the setting access.anonymousView is on
                                     (read on every request, so switching it off closes the routes at once): every GET
                                     route above that needs only the view role, and the POST routes in
                                     PUBLIC_READ_POSTS (they only read), the same handlers as on /api/v1 - always as
                                     the view role: the path is NOT restricted, nobody checked a token there, so _public
                                     drops the Authorization header and _require() never reads one (auth.py). Everything
                                     else (writes, operate/configure routes, the setting off) answers 404. GET routes
                                     must not change anything (the anonymous view may call them).
                                     docs/ctrlx/web-ui-and-reverse-proxy.md "Login and remote access"
Dev only (run-local.sh, never in the snap): /<snap>/__dev/feedback[.js] for the UI feedback overlay, dev_feedback.py;
GET /<snap>/public/v1/status with APP_DEV_NO_AUTH=1 (the page then needs no token); POST/DELETE
/identity-manager/api/v2/auth/token, the stand-in for the device's login with APP_DEV_LOGIN=1, dev_login.py.

Helpers for your own routes (Handler): _query() (query parameters), _send_bytes() (binary data and file
downloads with a file name), _receive_file() (an upload streamed into the app data, never held in memory),
_read_json() / _send_json() / _problem(). Raise UploadError(status, text) to reject an upload.
"""

import http.server
import json
import logging
import mimetypes
import os
import re
import socketserver
import sys
import threading
import time
from urllib.parse import parse_qs, quote, unquote, urlsplit

from app import appdata_commands, auth, camera, config, dev_feedback, dev_login, imaging, storage, views
from app import patterns as patterns_mod
from app.datalayer_nodes import NodeWriteError
from app.detector import DetectorBusyError
from app.patterns import PatternError
from app.settings_store import SettingsError

# Anonymous view (setting access.anonymousView, module docstring): POST routes that only read (the body carries what
# a URL can't, e.g. a list of paths) and may be called below /public/v1 too - compiled regexes of the route. Every
# other POST, PUT and DELETE answers 404 there. None in the template; e.g. (re.compile(r"/cores/[^/]+/values"),)
PUBLIC_READ_POSTS = ()


def anonymous_view_allowed(store):
    """Setting access.anonymousView, read on every public request: switching it off closes the routes at once."""
    return store.get().get("access", {}).get("anonymousView") is True


def public_route_allowed(method, route):
    """May the anonymous view call this (if its role is view)? GET, or a POST listed in PUBLIC_READ_POSTS."""
    return method == "GET" or (method == "POST" and any(r.fullmatch(route) for r in PUBLIC_READ_POSTS))

log = logging.getLogger("web")

MAX_BODY_BYTES = 1024 * 1024        # JSON bodies; uploads (_receive_file) have their own limit
CHUNK_BYTES = 256 * 1024
DRAIN_MAX_BYTES = 64 * 1024 * 1024  # read at most this much of a rejected upload, else close the connection
MAX_IMAGE_UPLOAD = 64 * 1024 * 1024      # teach image files
MAX_IMAGE_PIXELS = 30_000_000
_IMAGE_ROUTE = re.compile(r"/images/(\d+)/(display|thumb|full)")
_PATTERN_ROUTE = re.compile(r"/patterns/(\d{1,4})(/teach\.jpg)?")
_TEACH_IMAGE_ROUTE = re.compile(r"/teach/([A-Za-z0-9-]{1,40})\.jpg")
_versions = None
STATIC_TYPES = {".html", ".js", ".css", ".svg", ".png", ".ico", ".json", ".woff2", ".map"}
_START_TIME = time.monotonic()


class UploadError(Exception):
    """An upload that is rejected (status 400/409/413/...); the rest of the body is read before the answer."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class ClientGone(ConnectionError):
    """The browser closed the connection of this request (page closed, reloaded, a request aborted): no error.
    Only the client's own connection raises it - a ConnectionError of the app's work (a PLC, a camera, another
    server) stays an error: logged, and answered with 500."""


class _ClientStream:
    """The client's side of a request (rfile / wfile): its ConnectionErrors become ClientGone."""

    def __init__(self, raw):
        self._raw = raw

    def _call(self, fn, *args):
        try:
            return fn(*args)
        except ConnectionError as exc:
            raise ClientGone(*exc.args) from exc

    def read(self, *args):
        return self._call(self._raw.read, *args)

    def readline(self, *args):
        return self._call(self._raw.readline, *args)

    def write(self, data):
        return self._call(self._raw.write, data)

    def flush(self):
        return self._call(self._raw.flush)

    def __getattr__(self, name):                 # close, closed, ...
        return getattr(self._raw, name)


class RequestBody:
    """A request body: read(n) returns at most the bytes still left of Content-Length."""

    def __init__(self, rfile, length):
        self._rfile, self.left = rfile, max(0, length)

    def read(self, n):
        data = self._rfile.read(min(n, self.left)) if self.left else b""
        self.left = self.left - len(data) if data else 0     # nothing more: the client is gone
        return data

    def drain(self, limit=DRAIN_MAX_BYTES):
        """Read the rest so the client gets our answer (http.server would otherwise close the socket and the
        client sees a reset, gotchas #91). False when more than `limit` is left: close the connection instead."""
        if self.left > limit:
            return False
        while self.left and self.read(CHUNK_BYTES):
            pass
        return True


def receive_file(body, path, max_bytes, check=None):
    """Stream a request body into <path>.tmp, then rename it to `path`; returns the size.

    Put uploads into the app data folder (config.APPDATA_DIR): the manifest's appPrivateFiles keeps the
    *.tmp file out of saved configurations. check(tmp_path) may look at the complete file first and raise
    UploadError to reject it. Any failure removes the .tmp file; the caller drains the body."""
    if body.left > max_bytes:
        raise UploadError(413, "larger than {} bytes".format(max_bytes))
    tmp = path + ".tmp"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    try:
        size = 0
        with open(tmp, "wb") as f:
            while body.left:
                chunk = body.read(CHUNK_BYTES)
                if not chunk:
                    raise UploadError(400, "upload incomplete (connection closed)")
                f.write(chunk)
                size += len(chunk)
            f.flush()
            os.fsync(f.fileno())
        if check is not None:
            check(tmp)
        os.replace(tmp, path)
        return size
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def content_disposition(filename):
    """Content-Disposition for a download: ASCII name plus the UTF-8 name (RFC 6266)."""
    ascii_name = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in filename)
    value = 'attachment; filename="{}"'.format(ascii_name)
    if ascii_name != filename:
        value += "; filename*=UTF-8''" + quote(filename, safe="")
    return value


class _QuietClientGone:
    """ClientGone outside of a route (while the request line is read): no traceback on stderr = in the Logbook."""

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], ClientGone):
            log.debug("Client gone before its request was complete")
        else:
            super().handle_error(request, client_address)


class _UnixHTTPServer(_QuietClientGone, socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    # listen() backlog: socketserver's default 5 made the reverse proxy answer 502 when a page opened ~50
    # image requests at once (gotchas #102)
    request_queue_size = 64

    def get_request(self):
        request, _ = super().get_request()
        return request, ("local", 0)  # BaseHTTPRequestHandler expects a (host, port) tuple


class _TCPHTTPServer(_QuietClientGone, http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


def library_versions():
    global _versions
    if _versions is None:
        _versions = {}
        for mod in (imaging, camera):
            _versions.update(mod.library_versions())
    return _versions


def image_from_upload(data):
    """Image file bytes -> (gray uint8, color BGR or None). ValueError when it is not a usable image."""
    cv2, np = imaging.cv()
    img = imaging.decode_image(data)
    if img is None:
        raise ValueError("not an image file (PNG, JPEG or BMP)")
    if img.dtype != np.uint8:
        if img.dtype == np.uint16:
            img = (img >> 8).astype(np.uint8)
        else:
            raise ValueError("8- or 16-bit images only")
    if img.shape[0] * img.shape[1] > MAX_IMAGE_PIXELS or min(img.shape[:2]) < 16:
        raise ValueError("image size {} x {} not usable".format(img.shape[1], img.shape[0]))
    if img.ndim == 2:
        return np.ascontiguousarray(img), None
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), img


class Teacher:
    """Teach preview and test (configure role): the patterns being drawn, cached for a few requests."""

    CACHE = 4

    def __init__(self, teach_images):
        self.images = teach_images
        self._lock = threading.Lock()
        self._cache = []          # [(key, (Taught, boxes, ms))]

    def params(self, body):
        if not isinstance(body, dict):
            raise PatternError("a JSON object is needed")
        doc = dict(body)
        if not doc.get("name"):
            doc["name"] = "preview"
        params, errors = patterns_mod.normalize(doc)
        if errors:
            raise PatternError("; ".join(errors))
        return params

    def items(self, body, params):
        """The teach images of all examples: teachId, examples[].teachId (missing: the first example's)."""
        ids = [body.get("teachId")] + [e.get("teachId") or body.get("teachId") for e in body.get("examples") or []]
        return ids, [self.images.get(t) for t in ids[:1 + len(params["examples"])]]

    def taught(self, body, params):
        ids, items = self.items(body, params)
        key = json.dumps([ids] + [params[k] for k in patterns_mod.MODEL_KEYS], sort_keys=True)
        with self._lock:
            for k, v in self._cache:
                if k == key:
                    return v
        t0 = time.monotonic()
        crops = [patterns_mod.crop_of(item["gray"], ex) for item, ex in zip(items, patterns_mod.example_list(params))]
        value = (patterns_mod.teach(crops, params), [box for _, box in crops], (time.monotonic() - t0) * 1000.0)
        with self._lock:
            self._cache = ([(key, value)] + self._cache)[:self.CACHE]
        return value

    def preview(self, body):
        params = self.params(body)
        return self.describe(params, *self.taught(body, params))

    @staticmethod
    def describe(params, taught, boxes, ms):
        """What the page shows of a taught pattern: per example the edges kept and left out, the point reported."""
        def px(points, box):
            return [[round(float(x) + box[0], 1), round(float(y) + box[1], 1)] for x, y in points]

        examples = [None] * len(boxes)
        for number, (view, members) in enumerate(zip(taught.views, patterns_mod.view_indices(params)), 1):
            for k, i in enumerate(members):
                kept, dropped = views.edges_of(view, k)
                out = {"view": number, "edges": px(kept, boxes[i]), "dropped": px(dropped, boxes[i]),
                       "score": view.scores[k], "ref": None, "angle": None}
                if view.poses[k] is not None:
                    x, y, angle = view.reported_pose(*view.poses[k])
                    out.update(ref=px([(x, y)], boxes[i])[0], angle=round(angle, 2))
                examples[i] = out
        return {"taught": patterns_mod.taught_doc(taught, boxes, params), "examples": examples,
                "symmetryUsed": patterns_mod.effective_symmetry(params, taught), "edges": examples[0]["edges"],
                "buildMs": round(ms, 1)}

    def test(self, body):
        params = self.params(body)
        taught, boxes, ms = self.taught(body, params)
        image_id = body.get("imageId") or body.get("teachId")
        gray = self.images.get(image_id)["gray"]
        symmetry = patterns_mod.effective_symmetry(params, taught)
        timings = {}
        t0 = time.monotonic()
        matches = views.find_all(taught, gray, patterns_mod.search_params(params, symmetry), timings=timings)
        found_ms = (time.monotonic() - t0) * 1000.0
        return {"objects": [{"x": round(m.x, 3), "y": round(m.y, 3), "angle": round(m.angle, 3),
                             "score": round(m.score, 4), "scale": round(m.scale, 4), "mirrored": bool(m.mirrored),
                             "view": m.view, "viewName": patterns_mod.view_label(params, m.view)}
                            for m in matches],
                "detectMs": round(found_ms, 1), "timings": timings, "imageId": image_id,
                **self.describe(params, taught, boxes, ms)}


class WebServer:
    def __init__(self, store, datalayer, detector=None, library=None, teach_images=None):
        self.store = store
        self.datalayer = datalayer
        self.detector = detector
        self.library = library
        self.teach_images = teach_images or patterns_mod.TeachImages()
        self._server = None
        self._thread = None

    def start(self):
        handler = _make_handler(self.store, self.datalayer, self.detector, self.library, self.teach_images)
        if config.IN_SNAP:
            os.makedirs(config.SOCKET_DIR, exist_ok=True)
            try:
                os.unlink(config.SOCKET_PATH)  # stale socket from a previous run
            except FileNotFoundError:
                pass
            self._server = _UnixHTTPServer(config.SOCKET_PATH, handler)
            os.chmod(config.SOCKET_PATH, 0o660)
            log.info("Web server listening on unix:%s", config.SOCKET_PATH)
        else:
            self._server = _TCPHTTPServer((config.DEV_HTTP_HOST, config.DEV_HTTP_PORT), handler)
            log.info("DEV web server: http://%s:%d%s/", config.DEV_HTTP_HOST, config.DEV_HTTP_PORT,
                     config.URL_PREFIX)
            if config.DEV_NO_AUTH:
                log.warning("APP_DEV_NO_AUTH=1: all requests are treated as admin (dev only)")
            if config.DEV_LOGIN:
                log.warning("APP_DEV_LOGIN=1: the API needs a token; dev login users %s, the password is the user name "
                            "(dev only)", ", ".join(dev_login.USERS))
            if dev_feedback.enabled():
                log.info("UI feedback overlay on: Alt+click an element of the page -> %s (skill /ui-feedback)",
                         config.DEV_FEEDBACK_FILE)
        self._thread = threading.Thread(target=self._server.serve_forever, name="web", daemon=True)
        self._thread.start()

    def stop(self):
        if self._server:
            self._server.shutdown()
            self._server.server_close()
        if config.IN_SNAP:
            try:
                os.unlink(config.SOCKET_PATH)
            except OSError:
                pass


def _make_handler(store, datalayer, detector=None, library=None, teach_images=None):
    teacher = Teacher(teach_images) if teach_images is not None else None

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = config.SNAP_NAME
        sys_version = ""

        # -- plumbing -----------------------------------------------------
        def setup(self):
            super().setup()
            self.rfile, self.wfile = _ClientStream(self.rfile), _ClientStream(self.wfile)

        def log_message(self, fmt, *args):  # route http.server logs to DEBUG
            log.debug("%s - " + fmt, self.command, *args)

        def _send_json(self, status, body):
            data = b"" if body is None else json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            if body is not None:
                self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if data:
                self.wfile.write(data)

        def _problem(self, status, title, detail=None, errors=None):
            body = {"type": "about:blank", "title": title, "status": status}
            if detail:
                body["detail"] = detail
            if errors:
                body["errors"] = errors
            self._send_json(status, body)

        def _send_bytes(self, status, data, ctype, filename=None, cache_control="no-store", headers=None):
            """Binary data (images, PDF, CSV, ...). filename: a download ("Save as" name, Kit.download() in
            the page uses it). Content-addressed data may be cached: cache_control="private, max-age=3600"."""
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", cache_control)
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            if filename:
                self.send_header("Content-Disposition", content_disposition(filename))
            self.end_headers()
            self.wfile.write(data)

        def _query(self):
            """Query parameters of the request, first value of each: {"from": "17...", ...}."""
            return {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}

        def _receive_file(self, path, max_bytes, check=None):
            """Stream the request body into `path` (see receive_file); returns the size. On UploadError or
            OSError the rest of the body is read first, so the client gets the answer (gotchas #91)."""
            if self.headers.get("Content-Length") is None:
                raise UploadError(411, "Content-Length required")
            body = RequestBody(self.rfile, int(self.headers.get("Content-Length") or 0))
            try:
                return receive_file(body, path, max_bytes, check)
            except ClientGone:
                raise
            except (UploadError, OSError) as exc:
                if not body.drain():
                    self.close_connection = True
                if isinstance(exc, UploadError):
                    raise
                log.error("Upload to %s failed: %s", path, exc)       # e.g. app data full
                raise UploadError(500, "not stored: {}".format(exc.strerror or exc))

        def _read_body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY_BYTES:
                raise ValueError("request body too large")
            return self.rfile.read(length) if length > 0 else b""

        def _read_json(self):
            raw = self._read_body()
            try:
                return json.loads(raw.decode("utf-8") or "null")
            except (ValueError, UnicodeError):
                raise ValueError("body is not valid JSON")

        def _path(self):
            return unquote(urlsplit(self.path).path)

        # -- dispatch -----------------------------------------------------
        def do_GET(self):
            self._dispatch("GET")

        def do_PUT(self):
            self._dispatch("PUT")

        def do_POST(self):
            self._dispatch("POST")

        def do_DELETE(self):
            self._dispatch("DELETE")

        def _dispatch(self, method):
            path = self._path()
            try:
                self._route(method, path)
            except ClientGone:                       # nobody left to answer
                log.debug("Client gone: %s %s", method, path)
                self.close_connection = True

        def _route(self, method, path):
            self._anonymous = False                  # True only inside _public (one request at a time per handler)
            try:
                if path.startswith(config.API_PREFIX + "/") or path == config.API_PREFIX:
                    self._api(method, path[len(config.API_PREFIX):])
                elif path.startswith(config.PUBLIC_PREFIX + "/") or path == config.PUBLIC_PREFIX:
                    self._public(method, path[len(config.PUBLIC_PREFIX):])
                elif path == dev_login.ROUTE and config.DEV_LOGIN:
                    self._dev_login(method)
                elif path == config.URL_PREFIX:
                    self.send_response(301)
                    self.send_header("Location", config.URL_PREFIX + "/")
                    self.end_headers()
                elif path.startswith(config.URL_PREFIX + dev_feedback.ROUTE) and dev_feedback.enabled():
                    self._dev_feedback(method, path[len(config.URL_PREFIX + dev_feedback.ROUTE):])
                elif path.startswith(config.URL_PREFIX + "/") and method == "GET":
                    self._static(path[len(config.URL_PREFIX) + 1:])
                else:
                    self._problem(404, "Not found")
            except auth.AuthError as exc:
                self._problem(exc.status, exc.title)
            except UploadError as exc:
                self._problem(exc.status, "Upload rejected", str(exc))
            except ValueError as exc:
                self._problem(400, "Bad request", str(exc))
            except ClientGone:
                raise
            except Exception:
                log.exception("Unhandled error for %s %s", method, path)
                self._problem(500, "Internal error")

        # -- static files -------------------------------------------------
        def _static(self, rel):
            rel = rel or "index.html"
            base = os.path.realpath(config.WWW_DIR)
            full = os.path.realpath(os.path.join(base, rel))
            ext = os.path.splitext(full)[1].lower()
            if not full.startswith(base + os.sep) or ext not in STATIC_TYPES or not os.path.isfile(full):
                self._problem(404, "Not found")
                return
            with open(full, "rb") as f:
                data = f.read()
            if ext == ".html" and dev_feedback.enabled():
                data = dev_feedback.inject(data)
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ext in (".js", ".json", ".svg"):
                ctype += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        # -- dev only: UI feedback overlay (dev_feedback.py) ----------------
        def _dev_feedback(self, method, rest):
            if rest == "feedback.js" and method == "GET":
                try:
                    with open(config.DEV_FEEDBACK_JS, "rb") as f:
                        data = f.read()
                except OSError as exc:
                    return self._problem(404, "Overlay script not found", str(exc))
                return self._send_bytes(200, data, "text/javascript; charset=utf-8")
            if rest == "feedback" and method == "GET":
                return self._send_json(200, dev_feedback.load())
            if rest == "feedback" and method == "POST":
                return self._send_json(201, dev_feedback.add(self._read_json()))
            if rest.startswith("feedback/") and method == "DELETE":
                try:
                    item_id = int(rest[len("feedback/"):])
                except ValueError:
                    return self._problem(404, "Not found")
                if not dev_feedback.remove(item_id):
                    return self._problem(404, "No such note")
                return self._send_json(204, None)
            self._problem(404, "Not found")

        # -- dev only: stand-in for the identity manager's login (dev_login.py, APP_DEV_LOGIN=1) ---------------
        def _dev_login(self, method):
            if method == "POST":
                try:
                    body = self._read_json()
                except ValueError:
                    body = None
                status, answer = dev_login.login(body)
                return self._send_json(status, answer)
            if method == "DELETE":
                return self._send_json(204, None)
            self._problem(405, "Method not allowed")

        # -- status: GET /api/v1/status (the caller's role); an app's anonymous view: GET /public/v1/status ----
        def _status_body(self, scopes):
            """scopes None = anonymous (a public route): the view role, no user, no token read."""
            anonymous = scopes is None
            return {
                "app": config.SNAP_NAME,
                "title": config.APP_TITLE,
                "version": config.app_version(),
                "uptimeSeconds": int(time.monotonic() - _START_TIME),
                "settings": store.status(),
                "datalayer": datalayer.status(),
                "user": "" if anonymous else auth.user_name(self.headers),
                "role": auth.VIEW if anonymous else auth.role_of(scopes),   # view | operate | configure
                "canOperate": not anonymous and auth.allows(scopes, auth.OPERATE),
                "canConfigure": not anonymous and auth.allows(scopes, auth.CONFIGURE),
                "anonymous": anonymous,                     # kit.js: the anonymous view ("View only", the user button)
                "style": store.get().get("style"),      # page colors for every role (kit.js Kit.applyStyle)
                "about": {"author": config.APP_AUTHOR, "url": config.APP_URL,       # help menu -> About
                          "license": config.APP_LICENSE, "ai": config.APP_AI_NOTE},
            }

        # -- the caller's scopes: the token on /api/v1, the view role on /public/v1 (anonymous view) ----------
        def _require(self, role):
            """Every API route calls this (not auth.require): the caller's scopes, else AuthError (401 no token, 403
            role missing). Anonymous view (_public): the view role, the Authorization header is never read; a route
            that needs more answers 404, as if it didn't exist."""
            if self._anonymous:
                if role != auth.VIEW:
                    raise auth.AuthError(404, "Not found")
                return {config.SCOPE_VIEW}
            return auth.require(self.headers, role)

        # -- public routes (module docstring): the anonymous view, while the setting access.anonymousView is on -----
        def _public(self, method, route):
            # Never read the Authorization header here: this path is not restricted, nobody checked the token.
            if config.DEV_NO_AUTH and route == "/status" and method == "GET":
                # dev only, no login at all (run-local.sh): the page finds out here that /api needs no token
                return self._send_json(200, self._status_body({config.SCOPE_ADMIN}))
            if not anonymous_view_allowed(store) or not public_route_allowed(method, route):
                return self._problem(404, "Not found")              # as if the routes didn't exist
            del self.headers["Authorization"]   # a made-up token could claim any scope here: gone (and never read)
            self._anonymous = True
            self._api(method, route)

        # -- API ----------------------------------------------------------
        def _api(self, method, route):
            if route == "/appdata/save" and method == "POST":
                self._require(auth.CONFIGURE)
                status, body = appdata_commands.handle_save(self._read_body(), store)
                return self._send_json(status, body)
            if route == "/appdata/load" and method == "POST":
                self._require(auth.CONFIGURE)
                status, body = appdata_commands.handle_load(self._read_body(), store)
                return self._send_json(status, body)

            if route == "/status" and method == "GET":
                scopes = self._require(auth.VIEW)
                return self._send_json(200, self._status_body(None if self._anonymous else scopes))

            # settings: only for users who may change them (view/operate users don't see them at all; when the
            # page needs a setting to show its data, give it to them through a view route of its own)
            if route == "/settings" and method == "GET":
                self._require(auth.CONFIGURE)
                return self._send_json(200, store.get_redacted())
            if route == "/settings" and method == "PUT":
                self._require(auth.CONFIGURE)
                try:
                    store.update(self._read_json())
                except SettingsError as exc:
                    return self._problem(400, "Invalid settings", errors=exc.errors)
                log.info("Settings changed via web UI by %s", auth.user_name(self.headers) or "?")
                return self._send_json(200, store.get_redacted())
            if route == "/settings/meta" and method == "GET":
                self._require(auth.CONFIGURE)
                return self._send_json(200, {"defaults": store.defaults(), "rules": store.rules(),
                                                 "types": store.types()})
            if route == "/settings/reset" and method == "POST":
                self._require(auth.CONFIGURE)
                store.reset_to_defaults(persist=True)
                log.info("Settings reset to defaults via web UI by %s", auth.user_name(self.headers) or "?")
                return self._send_json(200, store.get_redacted())

            if route == "/values" and method == "GET":
                scopes = self._require(auth.VIEW)
                values = {}
                for name, entry in datalayer.registry.snapshot().items():
                    if auth.allows(scopes, entry.pop("viewRole")):
                        write_role = entry.pop("writeRole")
                        entry["canWrite"] = (entry["writable"] and not self._anonymous    # no writes without login
                                             and auth.allows(scopes, write_role))
                        values[name] = entry
                return self._send_json(200, values)
            if route.startswith("/values/") and method == "PUT":
                self._require(auth.VIEW)
                name = route[len("/values/"):]
                spec = datalayer.registry.spec(name)
                if spec is None:
                    return self._problem(404, "Write rejected", "unknown node " + name)
                self._require(spec.write_role)
                body = self._read_json()
                if not isinstance(body, dict) or "value" not in body:
                    return self._problem(400, "Body must be {\"value\": ...}")
                try:
                    value = datalayer.registry.write(name, body["value"])
                except NodeWriteError as exc:
                    status = 404 if exc.reason == "unknown" else 400
                    return self._problem(status, "Write rejected", str(exc))
                return self._send_json(200, {"name": name, "value": value})

            if detector is not None and self._detector_api(method, route):
                return
            self._problem(404, "Unknown API route")

        def _read_upload(self, max_bytes):
            """A raw request body (an image file) into memory, at most max_bytes."""
            if self.headers.get("Content-Length") is None:
                raise UploadError(411, "Content-Length required")
            body = RequestBody(self.rfile, int(self.headers.get("Content-Length") or 0))
            if body.left > max_bytes:
                if not body.drain():
                    self.close_connection = True
                raise UploadError(413, "larger than {} bytes".format(max_bytes))
            chunks = []
            while body.left:
                chunk = body.read(CHUNK_BYTES)
                if not chunk:
                    raise UploadError(400, "upload incomplete (connection closed)")
                chunks.append(chunk)
            return b"".join(chunks)

        def _set_selection(self, ids):
            s = store.get()
            s["detection"]["patterns"] = ids
            store.update(s)

        def _detector_api(self, method, route):
            """Shape detector routes -> True if handled (module docstring)."""
            try:
                return self._detector_routes(method, route)
            except PatternError as exc:
                self._problem(exc.status, "Pattern", str(exc))
                return True
            except SettingsError as exc:
                self._problem(400, "Invalid settings", errors=exc.errors)
                return True

        def _detector_routes(self, method, route):
            if route == "/detector" and method == "GET":
                self._require(auth.VIEW)
                body = detector.status()
                s = store.get()       # what the page needs from the settings (they are configure-only)
                body["view"] = {"liveIntervalMs": s["live"]["intervalMs"], "order": s["detection"]["order"],
                                "selected": s["detection"]["patterns"]}
                body["libraries"] = library_versions()
                body["patternsRevision"] = library.revision
                self._send_json(200, body)
                return True
            if route == "/detect" and method == "POST":
                self._require(auth.OPERATE)
                body = self._read_json() or {}
                if not isinstance(body, dict):
                    raise ValueError("body must be a JSON object")
                ids = body.get("patterns") or None
                if ids is not None:
                    if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
                        raise ValueError("patterns: a list of pattern numbers")
                    missing = [i for i in ids if library.get(i) is None]
                    if missing:
                        raise PatternError("pattern {} does not exist".format(missing[0]), 404)
                try:
                    req = detector.request_detect("ui", ids)
                except DetectorBusyError as exc:
                    self._problem(409, "Busy", str(exc))
                    return True
                if not body.get("wait"):
                    self._send_json(202, {"queued": True})
                    return True
                timeout = store.get()["camera"]["timeoutMs"] / 1000.0 + 60.0
                if not req.done.wait(timeout):
                    self._problem(504, "No result in time")
                    return True
                self._send_json(200, req.result)
                return True
            if route == "/continuous" and method == "POST":
                self._require(auth.OPERATE)
                body = self._read_json()
                if not isinstance(body, dict) or not isinstance(body.get("enabled"), bool):
                    raise ValueError("body must be {\"enabled\": true|false}")
                detector.set_continuous(body["enabled"])
                self._send_json(200, {"continuous": body["enabled"]})
                return True
            if route == "/live" and method == "GET":
                self._require(auth.OPERATE)
                live = detector.touch_live()
                after = self._query().get("after", "0")
                if live is None or (after.isdigit() and live["seq"] <= int(after)):
                    self.send_response(204)
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return True
                self._send_bytes(200, live["jpeg"], "image/jpeg", headers={
                    "X-Live-Seq": str(live["seq"]), "X-Image-Width": str(live["width"]),
                    "X-Image-Height": str(live["height"])})
                return True
            if route == "/history" and method == "GET":
                self._require(auth.VIEW)
                self._send_json(200, detector.history())
                return True
            m = _IMAGE_ROUTE.fullmatch(route)
            if m and method == "GET":
                self._require(auth.VIEW)
                seq, kind = int(m.group(1)), m.group(2)
                data = detector.image(seq, kind)
                if data is None:
                    self._problem(404, "Image not available", "only the newest result has a full-size image"
                                  if kind == "full" else "not in the history any more")
                elif kind == "full":
                    self._send_bytes(200, data, "image/png", filename="{}-{:06d}.png".format(config.SNAP_NAME, seq))
                else:
                    self._send_bytes(200, data, "image/jpeg", cache_control="private, max-age=3600")
                return True
            if route == "/cameras/discover" and method == "POST":
                self._require(auth.CONFIGURE)
                try:
                    found = detector.discover()
                except Exception as exc:  # noqa: BLE001 - shown in the UI
                    self._problem(503, "Discovery failed", str(exc))
                    return True
                self._send_json(200, found)
                return True
            if route == "/camera/reconnect" and method == "POST":
                self._require(auth.OPERATE)
                detector.reconnect()
                self._send_json(202, {"reconnecting": True})
                return True
            if route == "/media" and method == "GET":
                self._require(auth.VIEW)
                media, error = storage.list_media(config.MEDIA_ROOT, config.MEDIA_REQUIRE_MOUNT)
                self._send_json(200, {"root": config.MEDIA_ROOT, "media": media, "error": error})
                return True
            # -- the pattern library ---------------------------------------------------------------
            if route == "/patterns" and method == "GET":
                self._require(auth.VIEW)
                self._send_json(200, {"revision": library.revision, "patterns": library.listing(),
                                      "selected": store.get()["detection"]["patterns"]})
                return True
            if route == "/patterns" and method == "POST":
                self._require(auth.CONFIGURE)
                body = self._read_json()
                params = self._pattern_params(body)
                item, *others = teacher.items(body, params)[1]
                saved = library.save(item["gray"], params, source=item["source"], color=item["color"], others=others)
                log.info("Pattern %d %r taught by %s", saved["id"], saved["name"], auth.user_name(self.headers) or "?")
                self._send_json(201, saved)
                return True
            if route == "/patterns/export" and method == "GET":
                self._require(auth.VIEW)
                ids_text = self._query().get("ids", "")
                try:
                    ids = [int(t) for t in ids_text.split(",") if t.strip()] or None
                except ValueError:
                    raise ValueError("ids: pattern numbers separated by commas")
                doc = library.export_doc(ids, config.app_version())
                data = json.dumps(doc, indent=1, ensure_ascii=False).encode("utf-8")
                one = doc["patterns"][0]["pattern"]["name"] if len(doc["patterns"]) == 1 else None
                name = "shape-detector-patterns" + ("-" + re.sub(r"[^A-Za-z0-9_-]+", "_", one) if one else "") + ".json"
                self._send_bytes(200, data, "application/json", filename=name)
                return True
            if route == "/patterns/import" and method == "POST":
                self._require(auth.CONFIGURE)
                raw = self._read_upload(MAX_IMAGE_UPLOAD)
                try:
                    data = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeError) as exc:
                    raise PatternError("not a JSON file: {}".format(exc))
                done = library.import_doc(data)
                log.info("%d pattern(s) imported by %s", len(done), auth.user_name(self.headers) or "?")
                self._send_json(200, {"imported": done})
                return True
            if route == "/detection/patterns" and method == "PUT":
                self._require(auth.CONFIGURE)
                body = self._read_json()
                ids = body.get("patterns") if isinstance(body, dict) else None
                if not isinstance(ids, list):
                    raise ValueError("body must be {\"patterns\": [pattern numbers]}")
                missing = [i for i in ids if isinstance(i, int) and not isinstance(i, bool) and library.get(i) is None]
                if missing:
                    raise PatternError("pattern {} does not exist".format(missing[0]), 404)
                self._set_selection(ids)
                self._send_json(200, {"selected": store.get()["detection"]["patterns"]})
                return True
            m = _PATTERN_ROUTE.fullmatch(route)
            if m:
                pid = int(m.group(1))
                if m.group(2):
                    if method != "GET":
                        return False
                    self._require(auth.VIEW)
                    pat = library.get(pid)
                    try:
                        with open(os.path.join(pat.folder, "teach.jpg"), "rb") as f:
                            data = f.read()
                    except (AttributeError, OSError):
                        raise PatternError("no teach image of pattern {}".format(pid), 404)
                    self._send_bytes(200, data, "image/jpeg")
                    return True
                if method == "GET":
                    self._require(auth.VIEW)
                    pat = library.get(pid)
                    if pat is None:
                        raise PatternError("pattern {} does not exist".format(pid), 404)
                    out = pat.listing()
                    out.update({k: pat.params()[k] for k in ("mask", "examples")})        # with their mask strokes
                    self._send_json(200, out)
                    return True
                if method == "PUT":
                    self._require(auth.CONFIGURE)
                    body = self._read_json()
                    if not isinstance(body, dict):
                        raise ValueError("body must be a JSON object")
                    pat = library.get(pid)
                    if pat is None:
                        raise PatternError("pattern {} does not exist".format(pid), 404)
                    if body.get("teachId"):
                        params = self._pattern_params(body, pat.params())
                        item, *others = teacher.items(body, params)[1]
                        if "examples" not in body and params["examples"]:       # only the first example is new
                            others = [dict(gray=g, color=None, source=i["source"]) for g, i in
                                      zip(library.teach_images(pid)[1:], patterns_mod.teach_infos(pat.doc)[1:])]
                        saved = library.save(item["gray"], params, pid=pid, source=item["source"], color=item["color"],
                                             others=others)
                    else:
                        saved = library.update(pid, {k: v for k, v in body.items() if k in patterns_mod.DEFAULTS})
                    log.info("Pattern %d %r changed by %s", pid, saved["name"], auth.user_name(self.headers) or "?")
                    self._send_json(200, saved)
                    return True
                if method == "DELETE":
                    self._require(auth.CONFIGURE)
                    library.delete(pid)
                    chosen = store.get()["detection"]["patterns"]
                    if pid in chosen:
                        self._set_selection([i for i in chosen if i != pid])
                    log.info("Pattern %d deleted by %s", pid, auth.user_name(self.headers) or "?")
                    self._send_json(204, None)
                    return True
                return False
            # -- teaching ----------------------------------------------------------------------------
            if route == "/teach/camera" and method == "POST":
                self._require(auth.CONFIGURE)
                try:
                    gray, color, source = detector.grab_teach()
                except Exception as exc:  # noqa: BLE001 - camera errors shown in the UI
                    self._problem(503, "No camera image", str(exc))
                    return True
                self._send_json(201, teach_images.add(gray, color, source))
                return True
            if route == "/teach/upload" and method == "POST":
                self._require(auth.CONFIGURE)
                data = self._read_upload(MAX_IMAGE_UPLOAD)
                gray, color = image_from_upload(data)
                self._send_json(201, teach_images.add(gray, color, "file"))
                return True
            if route == "/teach/result" and method == "POST":
                self._require(auth.CONFIGURE)
                body = self._read_json()
                seq = body.get("sequence") if isinstance(body, dict) else None
                got = detector.result_frame(seq if isinstance(seq, int) else None)
                if got is None:
                    raise PatternError("only the newest result's image can be used - detect again", 404)
                self._send_json(201, teach_images.add(*got))
                return True
            if route.startswith("/teach/pattern/") and method == "POST":
                self._require(auth.CONFIGURE)
                pid_text = route[len("/teach/pattern/"):]
                if not pid_text.isdigit():
                    return False
                source, added = "pattern {}".format(pid_text), []
                for gray in library.teach_images(int(pid_text)):        # one per example, the same image only once
                    known = next((a for g, a in added if g is gray), None)
                    added.append((gray, known or teach_images.add(gray, None, source, pattern=int(pid_text))))
                self._send_json(201, dict(added[0][1], examples=[a for _, a in added[1:]]))
                return True
            m = _TEACH_IMAGE_ROUTE.fullmatch(route)
            if m and method == "GET":
                self._require(auth.CONFIGURE)
                self._send_bytes(200, teach_images.jpeg(m.group(1)), "image/jpeg", cache_control="private, max-age=3600")
                return True
            if route == "/teach/preview" and method == "POST":
                self._require(auth.CONFIGURE)
                self._send_json(200, teacher.preview(self._read_json()))
                return True
            if route == "/teach/test" and method == "POST":
                self._require(auth.CONFIGURE)
                self._send_json(200, teacher.test(self._read_json()))
                return True
            return False

        def _pattern_params(self, body, base=None):
            if not isinstance(body, dict):
                raise ValueError("body must be a JSON object")
            params, errors = patterns_mod.normalize(body, partial_base=base)
            if errors:
                raise PatternError("; ".join(errors))
            return params

    return Handler
