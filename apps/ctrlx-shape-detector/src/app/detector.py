"""The detector: one camera thread that captures images, finds the taught patterns in them and publishes the results.

Work, in this order of priority:
  1. calls into the camera thread (teach image from the camera, discovery)
  2. detection requests (UI button, PLC command commands/detect) - a queue of at most MAX_QUEUE
  3. continuous detection (continuous.intervalMs between the starts of two detections) while switched on
  4. live pictures (live.intervalMs, nothing detected) while a page asked for one in the last LIVE_HOLD_S
A detection: grab (software trigger or single frame) -> gray -> views.find_all for every selected pattern (one shared
image pyramid) -> Data Layer nodes -> display image + thumbnail into the RAM history -> optional copy to a
removable medium (storage.py).

Coordinates: sensor pixels, x right, y down, (0, 0) = center of the top-left pixel; angle in degrees, clockwise on
the screen positive, -180 < angle <= 180 (a symmetric pattern: -180/n < angle <= 180/n). Pixels only for now -
a calibration to millimeters may follow (ROADMAP.md).

Data Layer order for a PLC: all result/* values, then result/sequence; for a PLC command its done/error after that
(PlcCommand). result/json holds the whole result in one node.

More cameras later: a Detector serves one camera; its Data Layer nodes sit below `prefix` (today "", later e.g.
"cameras/2/") and build_node_specs makes them per camera (datalayer_nodes.station_specs). The pattern library is
shared.
"""

import collections
import datetime
import logging
import threading
import time

from app import camera as camera_mod
from app import imaging, matcher, views
from app.camera import Camera, CameraError, IncompleteImageError
from app.patterns import PatternError, effective_symmetry, search_params, view_label

log = logging.getLogger("detector")

MAX_QUEUE = 4
LIVE_HOLD_S = 5.0
RECONNECT_S = (1, 2, 5, 10, 20, 30)
MAX_CAMERA_ERRORS = 3
IMAGE_RETRIES = 2              # an incomplete image is taken again up to this many times
THUMB_WIDTH = 192
REOPEN_KEYS = ("source", "address", "pixelFormat", "acquisition", "packetSize", "packetDelayUs", "buffers")
EXPOSURE_KEYS = ("exposureUs", "exposureAuto", "gain", "gainAuto")
ARRAY_NODES = ("x", "y", "angle", "score", "scale")


class DetectorBusyError(Exception):
    """Too many detections waiting."""


class Request:
    def __init__(self, source, patterns=None):
        self.source = source
        self.patterns = patterns         # [ids] or None = settings detection.patterns
        self.created = time.monotonic()
        self.done = threading.Event()
        self.result = None


def _iso(epoch):
    return datetime.datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="milliseconds")


def order_objects(objects, order, pattern_order):
    """Sort found objects (settings detection.order)."""
    if order == "score":
        return sorted(objects, key=lambda o: -o["score"])
    if order == "x":
        return sorted(objects, key=lambda o: (o["x"], o["y"]))
    if order == "y":
        return sorted(objects, key=lambda o: (o["y"], o["x"]))
    rank = {pid: i for i, pid in enumerate(pattern_order)}
    return sorted(objects, key=lambda o: (rank.get(o["pattern"], 1 << 30), -o["score"]))


def detect(library, gray, ids, max_results, order="pattern"):
    """Find the patterns `ids` in a gray image -> (objects, per-pattern info, [warnings]). Shared with the teach test."""
    fields = matcher.make_fields(gray)
    objects, info, warnings = [], [], []
    for pid in ids:
        t0 = time.monotonic()
        try:
            pat, taught = library.taught(pid)
        except PatternError as exc:
            warnings.append("pattern {}: {}".format(pid, exc))
            info.append({"pattern": pid, "error": str(exc)})
            continue
        timings = {}
        matches = views.find_all(taught, gray, search_params(pat.doc, effective_symmetry(pat.doc, taught), max_results),
                                 fields=fields, timings=timings)
        for m in matches:
            objects.append({"pattern": pid, "name": pat.name, "x": round(m.x, 3), "y": round(m.y, 3),
                            "angle": round(m.angle, 3), "score": round(m.score, 4), "scale": round(m.scale, 4),
                            "mirrored": bool(m.mirrored), "view": m.view, "viewName": view_label(pat.doc, m.view)})
        info.append({"pattern": pid, "name": pat.name, "found": len(matches),
                     "ms": round((time.monotonic() - t0) * 1000.0, 1), "timings": timings})
    objects = order_objects(objects, order, ids)
    if len(objects) > max_results:
        warnings.append("more than {} objects found: the rest is left out (detection.maxResults)".format(max_results))
        objects = objects[:max_results]
    return objects, info, warnings


class Detector:
    def __init__(self, store, library, registry=None, storage=None, simulator=None, camera_factory=Camera, prefix=""):
        self.store = store
        self.library = library
        self.registry = registry
        self.storage = storage
        self.simulator = simulator
        self.camera_factory = camera_factory
        self.prefix = prefix
        s = store.get()
        self._settings = s
        self._cond = threading.Condition()
        self._queue = collections.deque()
        self._running = None
        self._calls = []
        self._continuous = False
        self._live_until = 0.0
        self._live = None
        self._history = collections.deque(maxlen=s["images"]["historySize"])
        self._last_frame = None           # (sequence, Frame) of the newest result: PNG download, teach image
        self._sequence = 0
        self._camera = None
        self._cam = {"state": "disconnected", "error": None, "info": {}, "stats": {}, "frames": 0, "failures": 0}
        self._reopen = False
        self._exposure_dirty = False
        self._errors_in_row = 0
        self._stop = threading.Event()
        self._thread = None

    # -- lifecycle ----------------------------------------------------------------------------
    def start(self):
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
        self._thread.start()

    def stop(self, timeout=10.0):
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        if self._thread:
            self._thread.join(timeout)

    # -- commands (any thread) ----------------------------------------------------------------
    def can_queue(self):
        with self._cond:
            return len(self._queue) < MAX_QUEUE

    def request_detect(self, source, patterns=None):
        """Queue a detection -> Request (its done event is set when the result is published)."""
        with self._cond:
            if len(self._queue) >= MAX_QUEUE:
                raise DetectorBusyError("busy: {} detections are waiting".format(len(self._queue)))
            req = Request(source, patterns)
            self._queue.append(req)
            self._cond.notify_all()
        return req

    def plc_detect(self, params, registry):
        """PlcCommand commands/detect: detect now, the result nodes are set before done."""
        from app.datalayer_nodes import CommandError
        try:
            ids = self.library.resolve(params.get("patterns", "")) or None
            req = self.request_detect("plc", ids)
        except (PatternError, DetectorBusyError) as exc:
            raise CommandError(str(exc))
        timeout = self._settings["camera"]["timeoutMs"] / 1000.0 + 60.0
        if not req.done.wait(timeout):
            raise CommandError("no result within {:.0f} s".format(timeout))
        if req.result["error"]:
            raise CommandError(req.result["error"])

    def set_continuous(self, enabled):
        with self._cond:
            self._continuous = bool(enabled)
            self._cond.notify_all()
        self._set_node("continuous", bool(enabled))
        log.info("Continuous detection %s", "started" if enabled else "stopped")

    def touch_live(self):
        """A page wants live pictures: keep them coming for LIVE_HOLD_S -> newest live image."""
        with self._cond:
            self._live_until = time.monotonic() + LIVE_HOLD_S
            self._cond.notify_all()
            return self._live

    def call(self, fn, timeout=30.0):
        """Run fn(camera_or_None) in the camera thread and return its result."""
        holder = {"done": threading.Event()}
        with self._cond:
            self._calls.append((fn, holder))
            self._cond.notify_all()
        if not holder["done"].wait(timeout):
            raise TimeoutError("the camera thread did not answer in time")
        if "error" in holder:
            raise holder["error"]
        return holder.get("value")

    def discover(self):
        simulated = self._settings["camera"]["source"] == "simulated"
        return self.call(lambda _cam: camera_mod.discover(simulated))

    def reconnect(self):
        camera_mod.forget_raised_delay()
        with self._cond:
            self._reopen = True
            self._cond.notify_all()

    def grab_teach(self):
        """A fresh camera image for teaching -> (gray, display image or None, source text). CameraError."""
        timeout = self._settings["camera"]["timeoutMs"] / 1000.0 + 30.0
        frame = self.call(lambda _cam: self._grab(), timeout=timeout)
        return imaging.to_gray(frame), None if frame.pixel_format == "Mono8" else imaging.to_bgr(frame), "camera"

    def result_frame(self, sequence=None):
        """The newest result's image -> (gray, color or None, source), or None."""
        with self._cond:
            last = self._last_frame
        if last is None or (sequence is not None and last[0] != sequence):
            return None
        frame = last[1]
        return (imaging.to_gray(frame), None if frame.pixel_format == "Mono8" else imaging.to_bgr(frame),
                "result {}".format(last[0]))

    # -- settings ------------------------------------------------------------------------------
    def on_settings(self, s):
        old = self._settings
        with self._cond:
            self._settings = s
            if any(old["camera"][k] != s["camera"][k] for k in REOPEN_KEYS):
                camera_mod.forget_raised_delay()
                self._reopen = True
            elif any(old["camera"][k] != s["camera"][k] for k in EXPOSURE_KEYS):
                self._exposure_dirty = True
            if s["images"]["historySize"] != self._history.maxlen:
                self._history = collections.deque(self._history, maxlen=s["images"]["historySize"])
            self._cond.notify_all()
        if self.storage is not None:
            self.storage.configure(s["storage"])

    def selected_ids(self, requested=None):
        """The patterns a detection looks for: the request's, else settings detection.patterns, else all."""
        if requested:
            return list(requested)
        chosen = self._settings["detection"]["patterns"]
        existing = set(self.library.ids())
        if chosen:
            return [pid for pid in chosen if pid in existing]
        return sorted(existing)

    # -- queries (any thread) -----------------------------------------------------------------
    def status(self):
        with self._cond:
            last = self._history[-1]["result"] if self._history else None
            out = {
                "camera": {k: (dict(v) if isinstance(v, dict) else v) for k, v in self._cam.items()},
                "source": self._settings["camera"]["source"],
                "busy": bool(self._pending()),
                "queued": len(self._queue),
                "continuous": self._continuous,
                "live": time.monotonic() < self._live_until,
                "sequence": self._sequence,
                "last": last,
            }
        out["patterns"] = self.selected_ids()
        out["storage"] = self.storage.status() if self.storage is not None else None
        return out

    def history(self):
        with self._cond:
            return [e["result"] for e in reversed(self._history)]

    def image(self, sequence, kind):
        """kind display|thumb -> JPEG bytes; full -> PNG of the newest result's frame; None if gone."""
        if kind == "full":
            with self._cond:
                last = self._last_frame
            if last is None or last[0] != sequence:
                return None
            return imaging.png(imaging.to_bgr(last[1]))
        with self._cond:
            for e in self._history:
                if e["result"]["sequence"] == sequence:
                    return e.get(kind)
        return None

    # -- camera thread ------------------------------------------------------------------------
    def _pending(self):
        return list(self._queue) + ([self._running] if self._running else [])

    def _warm_up(self):
        """Load numpy and OpenCV now (~3 s on a ctrlX CORE) and build the patterns' models: the first detection
        shouldn't wait for that."""
        try:
            imaging.cv()
        except Exception as exc:  # noqa: BLE001 - detections report it again
            log.error("Image processing libraries not usable: %s", exc)
            return
        for pid in self.selected_ids():
            if self._stop.is_set():
                return
            try:
                self.library.taught(pid)
            except PatternError as exc:
                log.error("Pattern %d not usable: %s", pid, exc)

    def _run(self):
        self._warm_up()
        next_connect = 0.0
        attempt = 0
        next_cont = next_live = 0.0
        while not self._stop.is_set():
            try:
                self._run_calls()
                if self._reopen or (self._camera is not None and self._camera.control_lost.is_set()):
                    self._close_camera("reopening")
                    self._reopen = False
                    next_connect, attempt = 0.0, 0
                now = time.monotonic()
                if self._camera is None and now >= next_connect:
                    if self._open_camera():
                        attempt = 0
                    else:
                        next_connect = time.monotonic() + RECONNECT_S[min(attempt, len(RECONNECT_S) - 1)]
                        attempt += 1
                self._apply_dirty()

                work = None
                with self._cond:
                    s = self._settings
                    now = time.monotonic()
                    if self._calls:
                        continue
                    if self._queue:
                        work = ("detect", self._queue.popleft())
                        self._running = work[1]
                    elif self._camera is not None:
                        if self._continuous and now >= next_cont:
                            work = ("detect", Request("continuous"))
                            self._running = work[1]
                            next_cont = now + s["continuous"]["intervalMs"] / 1000.0
                        elif now < self._live_until and now >= next_live and not self._continuous:
                            work = ("live", None)
                            next_live = now + s["live"]["intervalMs"] / 1000.0
                    if work is None:
                        waits = [1.0]
                        if self._camera is None:
                            waits.append(next_connect - now)
                        elif self._continuous:
                            waits.append(next_cont - now)
                        elif now < self._live_until:
                            waits.append(next_live - now)
                        if not self._calls and not self._reopen:
                            self._cond.wait(max(0.01, min(waits)))
                        continue
                if work[0] == "detect":
                    self._set_node("busy", True)
                    self._do_detect(work[1])
                else:
                    self._do_live()
            except Exception:  # noqa: BLE001 - the camera thread must survive anything
                log.exception("Camera thread error")
                self._stop.wait(1.0)
        self._close_camera("app stops")

    def _run_calls(self):
        with self._cond:
            calls, self._calls = self._calls, []
        for fn, holder in calls:
            try:
                holder["value"] = fn(self._camera)
            except Exception as exc:  # noqa: BLE001 - handed to the caller
                holder["error"] = exc
            holder["done"].set()

    def _apply_dirty(self):
        s = self._settings
        if self._camera is not None:
            self._camera.sim_settings = s["simulation"]
            if self._exposure_dirty:
                self._exposure_dirty = False
                self._camera.apply_exposure(s["camera"])
                self._update_cam(info=dict(self._camera.info))

    def _update_cam(self, **kw):
        with self._cond:
            self._cam.update(kw)
        if self.registry is None:
            return
        for key, node in (("state", "camera/state"), ("error", "camera/error"),
                          ("frames", "camera/frames"), ("failures", "camera/failures")):
            if key in kw:
                self._set_node(node, kw[key] if kw[key] is not None else "")
        if "stats" in kw:
            stats = kw["stats"] or {}
            self._set_node("camera/resent-packets", stats.get("resentPackets", 0))
            self._set_node("camera/missing-packets", stats.get("missingPackets", 0))
        if "info" in kw:
            info = kw["info"] or {}
            self._set_node("camera/model", " ".join(x for x in (info.get("vendor"), info.get("model")) if x))
            self._set_node("camera/address", info.get("address") or "")

    def _open_camera(self):
        s = self._settings
        self._update_cam(state="connecting")
        cam = self.camera_factory(s["camera"], simulator=self.simulator, sim_settings=s["simulation"])
        try:
            info = cam.open()
        except CameraError as exc:
            log.warning("Camera not available: %s", exc)
            self._update_cam(state="error", error=str(exc), info={}, stats={})
            return False
        self._camera = cam
        self._errors_in_row = 0
        self._update_cam(state="connected", error=None, info=info, stats=cam.stats())
        return True

    def _close_camera(self, why):
        if self._camera is None:
            return
        log.info("Closing the camera (%s)", why)
        try:
            self._camera.close()
        finally:
            self._camera = None
            self._update_cam(state="disconnected", info={}, stats={})

    def _grab(self, retries=IMAGE_RETRIES):
        """A complete image -> imaging.Frame, CameraError. An incomplete one (packets lost on the network) is taken again
        up to `retries` times; each lost image counts in `failures`. Other camera errors are not tried again: they
        last (no camera) or already took the whole image timeout."""
        s = self._settings
        if self._camera is None and not self._open_camera():
            raise CameraError("camera not connected: {}".format(self._cam.get("error") or "unknown error"))
        t0 = time.monotonic()
        lost = 0
        while True:
            try:
                frame = self._camera.grab(s["camera"]["timeoutMs"])
                break
            except IncompleteImageError as exc:
                if lost >= retries or self._stop.is_set() or self._camera.control_lost.is_set():
                    self._grab_failed(exc)
                    raise
                lost += 1
                log.debug("%s - taken again (%d of %d)", exc, lost, retries)
                self._update_cam(failures=self._cam["failures"] + 1, stats=self._camera.stats(),
                                 info=dict(self._camera.info))
            except CameraError as exc:
                self._grab_failed(exc)
                raise
        frame.retries = lost
        if lost:
            frame.grab_ms = (time.monotonic() - t0) * 1000.0      # with the lost ones
        self._errors_in_row = 0
        self._update_cam(frames=self._cam["frames"] + 1, error=None, stats=self._camera.stats())
        return frame

    def _grab_failed(self, exc):
        """No image for this request; several requests in a row: the camera is opened again."""
        self._errors_in_row += 1
        self._update_cam(failures=self._cam["failures"] + 1, error=str(exc), stats=self._camera.stats(),
                         info=dict(self._camera.info))
        if self._errors_in_row >= MAX_CAMERA_ERRORS:
            self._reopen = True

    def _do_live(self):
        s = self._settings
        try:
            frame = self._grab(retries=0)              # the next live picture comes soon anyway
        except CameraError as exc:
            log.debug("Live image failed: %s", exc)
            return
        img = imaging.scaled(frame, s["live"]["width"])
        live = {"jpeg": imaging.jpeg(img, s["images"]["jpegQuality"]), "epoch": frame.timestamp,
                "width": frame.width, "height": frame.height}
        with self._cond:
            live["seq"] = (self._live["seq"] + 1) if self._live else 1
            self._live = live

    def _do_detect(self, req):
        s = self._settings
        frame = None
        objects, info, warnings, error = [], [], [], None
        detect_ms = 0.0
        expected = None
        ids = self.selected_ids(req.patterns)
        try:
            if not ids:
                raise PatternError("no pattern to look for - teach one on the Patterns page")
            frame = self._grab()
            if self._camera is not None and self._camera.simulated and self._camera.last_expected:
                expected = [p.as_dict() for p in self._camera.last_expected]
            gray = imaging.to_gray(frame)
            t0 = time.monotonic()
            objects, info, warnings = detect(self.library, gray, ids, s["detection"]["maxResults"],
                                             s["detection"]["order"])
            detect_ms = (time.monotonic() - t0) * 1000.0
            if len(warnings) == len(ids) and not objects:
                error = "; ".join(warnings)
            if frame.retries:
                warnings = warnings + ["{} incomplete image{} (packets lost on the network): taken again".format(
                    frame.retries, "" if frame.retries == 1 else "s")]
        except (CameraError, PatternError) as exc:
            error = str(exc)
        except Exception as exc:  # noqa: BLE001 - imaging/matcher problems end the detection with an error
            log.exception("Detection failed")
            error = "processing failed: {}".format(exc)
        epoch = frame.timestamp if frame is not None else time.time()
        with self._cond:
            self._sequence += 1
            seq = self._sequence
        result = {
            "sequence": seq,
            "source": req.source,
            "ok": bool(objects) and error is None,
            "count": len(objects),
            "objects": objects,
            "patterns": info,
            "warnings": warnings,
            "durationMs": round((time.monotonic() - req.created) * 1000.0, 1),
            "grabMs": round(frame.grab_ms, 1) if frame is not None and frame.grab_ms is not None else None,
            "detectMs": round(detect_ms, 1),
            "imageRetries": frame.retries if frame is not None else 0,
            "timestamp": _iso(epoch),
            "epoch": epoch,
            "error": error,
            "width": frame.width if frame is not None else 0,
            "height": frame.height if frame is not None else 0,
            "pixelFormat": frame.pixel_format if frame is not None else "",
            "saved": False,
        }
        if expected is not None:
            result["simulation"] = {"expected": expected}
        with self._cond:
            self._running = None
            busy = bool(self._queue)
        self._publish(result, busy)
        entry = {"result": result}
        if frame is not None:
            try:
                display = imaging.scaled(frame, s["images"]["displayWidth"])
                entry["display"] = imaging.jpeg(display, s["images"]["jpegQuality"])
                entry["thumb"] = imaging.jpeg(imaging.shrink(display, THUMB_WIDTH), 70)
            except Exception:  # noqa: BLE001
                log.exception("Display image failed")
            if self.storage is not None:
                result["saved"] = self.storage.submit(frame, result)
        with self._cond:
            self._history.append(entry)
            if frame is not None:
                self._last_frame = (seq, frame)
        req.result = result
        req.done.set()
        log.log(logging.INFO if req.source != "continuous" else logging.DEBUG,
                "Detection %d (%s): %s in %.0f ms (detect %.0f ms)%s", seq, req.source,
                error or ("{} object(s): ".format(len(objects)) + ", ".join(
                    "{} ({:.1f}, {:.1f}, {:.1f} deg, {:.2f})".format(o["name"], o["x"], o["y"], o["angle"], o["score"])
                    for o in objects[:5])) if objects or error else "nothing found",
                result["durationMs"], detect_ms,
                " - {} incomplete image(s) taken again".format(result["imageRetries"]) if result["imageRetries"] else "")

    def _publish(self, result, busy):
        if self.registry is None:
            return
        objs = result["objects"]
        summary = {k: result[k] for k in ("sequence", "source", "ok", "count", "durationMs", "grabMs", "detectMs",
                                          "imageRetries", "timestamp", "error", "width", "height")}
        summary["objects"] = [{k: o[k] for k in ("pattern", "name", "x", "y", "angle", "score", "scale", "mirrored", "view",
                                                 "viewName")}
                              for o in objs]
        values = [("result/source", result["source"]), ("result/ok", result["ok"]),
                  ("result/count", result["count"])]
        values += [("result/" + k, [o[k] for o in objs]) for k in ARRAY_NODES]
        values += [("result/pattern-id", [o["pattern"] for o in objs]),
                   ("result/pattern", [o["name"] for o in objs]),
                   ("result/mirrored", [o["mirrored"] for o in objs]),
                   ("result/view", [o["view"] for o in objs]),
                   ("result/duration-ms", float(result["durationMs"])),
                   ("result/grab-ms", float(result["grabMs"] or 0.0)),
                   ("result/detect-ms", float(result["detectMs"])),
                   ("result/timestamp", result["timestamp"]), ("result/error", result["error"] or ""),
                   ("result/json", summary),
                   ("result/sequence", result["sequence"] % (2 ** 32))]
        for name, value in values:
            self._set_node(name, value)
        self._set_node("busy", busy)

    def _set_node(self, name, value):
        if self.registry is not None:
            self.registry.set_internal(self.prefix + name, value)
