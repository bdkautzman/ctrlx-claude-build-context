"""The HMI's link to the PLC: reads both axis structs, keeps the position history for the charts, writes the
operator's commands and parameters.

PLC variables (user's choice 2026-11-16, PLC project on the X3): one struct per axis below the PLC program,
    <plc.root>/<plc.masterAxis|slaveAxis>/<variables.<key>>   e.g. plc/app/Application/sym/PLC_PRG/Master/Cmd/Mode
with Cmd/Reset (BOOL), Cmd/Mode (INT), Par/Position, Par/Velocity (REAL), Par/GearRatio (DINT), Diag/PowerOn, Error,
InSynch, InMotion (BOOL), Diag/ErrorNum, ErrorMsg (STRING), Diag/Position (REAL). Every path is a setting.

Reading: one bulk read (DataLayerClient.read_many) of all variables of both axes every plc.sampleIntervalMs, in a
thread of its own; each read adds one point (time, master position, slave position) to a ring buffer of HISTORY_S.
The page asks GET /hmi?since=<seq> and gets the values and only the new points.

Writing: with exactly the type the PLC variable has (the type of its last read; DataLayerClient.write converts
nothing). Mode only takes the values of MODES, the gear ratio only hmi.gearRatioMin..Max.

Reset is momentary (user's choice 2026-11-16): TRUE while the button is held. The page repeats "pressed" every
0.5 s; RESET_HOLD_S without it (the browser closed or lost its connection) writes FALSE, so a Reset never stays TRUE.
"""

import logging
import math
import threading
import time
from collections import deque

from app.datalayer_client import DataLayerError

log = logging.getLogger("hmi")

AXES = ("master", "slave")
# Cmd/Mode values (user's list 2026-11-16); ModeFlexProfile shows the cam builder button next to Mode
MODES = (("ModeAB", 0), ("ModeAH", 1), ("ModePosAbs", 3), ("ModePosRel", 4), ("ModeVel", 6),
         ("ModeSyncPos", 10), ("ModeSyncVel", 11), ("ModeFlexProfile", 14))
MODE_VALUES = frozenset(v for _, v in MODES)
MODE_FLEX_PROFILE = 14
# the values of an axis (keys of the settings "variables") and whether the page writes them
VARIABLES = ("reset", "mode", "position", "velocity", "acceleration", "gearRatio", "powerOn", "error", "errorNum",
             "errorMsg", "inSynch", "inMotion", "diagPosition")
WRITABLE = ("reset", "mode", "position", "velocity", "gearRatio")
HISTORY_S = 600            # chart history: 10 minutes
RESET_HOLD_S = 1.5         # momentary Reset: FALSE when the page stopped repeating "pressed" for this long
# PLC variables missing right after connecting are expected: after a Data Layer restart (boot, SERVICE <-> OPERATING,
# an app install) the PLC's symbols return ~15 s after the broker (X3, gotchas #116). INFO then, WARNING if it lasts.
CONNECT_GRACE_S = 60.0
LOG_NAMES = 4              # variables named in a log line, the others counted


class HmiError(Exception):
    """A write that is refused: status for the web API (400 bad value, 404 unknown, 409 PLC refused, 503 no PLC)."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _broken_read(answers):
    """Why a bulk read is no answer of the PLC, or None. While the broker goes down one item came back
    CLIENT_NOT_CONNECTED and the others "OK" with an empty variant ("unknown", no value) - for variables that don't
    even exist (X7, 2026-12-01, gotchas #118, KNOWN-ISSUES 18). Such a read counts as failed as a whole."""
    for result, vtype, _ in answers:
        if result == "CLIENT_NOT_CONNECTED":
            return result
    for result, vtype, _ in answers:
        if result == "OK" and vtype in (None, "unknown"):
            return "OK without a value"
    return None


def _round(value):
    """A chart point: finite number with 4 decimals (float32 positions carry no more), else None (a gap)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return round(value, 4)


class HmiService:
    def __init__(self, settings, clock=time.time, monotonic=time.monotonic, on_read=None):
        """on_read(values): called after every good read with {axis: {key: value or None}} (the alarms)."""
        self._clock, self._monotonic = clock, monotonic
        self._on_read = on_read
        self._lock = threading.RLock()
        self._client = None
        self._samples = None
        self._apply(settings)
        self._values = {axis: dict.fromkeys(VARIABLES) for axis in AXES}
        self._results = {}          # address -> result of its last read ("OK", "INVALID_ADDRESS", ...)
        self._types = {}            # address -> type name of its last good read ("float32", "int16", ...)
        self._reported = {}         # address -> result last logged (log a missing variable once, not every read)
        self._quiet = set()         # addresses logged missing as INFO only (right after connecting)
        self._attached_at = None    # monotonic time of the current Data Layer connection
        self._seq = 0
        self._connected = False
        self._error = None
        self._held = {}             # axis -> monotonic deadline of a held Reset
        self._stop = threading.Event()
        self._thread = None

    # -- settings --------------------------------------------------------------------------------------------------
    def _apply(self, settings):
        plc, hmi = settings["plc"], settings["hmi"]
        self._root = plc["root"].strip("/")
        self._axis_names = {"master": plc["masterAxis"].strip("/"), "slave": plc["slaveAxis"].strip("/")}
        self._vars = {key: settings["variables"][key].strip("/") for key in VARIABLES}
        self._interval = plc["sampleIntervalMs"] / 1000.0
        self._gear = (hmi["gearRatioMin"], hmi["gearRatioMax"])
        self._cam_url = hmi["camBuilderUrl"]
        maxlen = int(HISTORY_S / self._interval) + 1
        if self._samples is None or self._samples.maxlen != maxlen:
            self._samples = deque(self._samples or (), maxlen=maxlen)

    def on_settings_changed(self, settings):
        """SettingsStore listener. Other addresses: a held Reset is released on the old one first."""
        self.release_all()
        with self._lock:
            before = self.addresses()
            self._apply(settings)
            if self.addresses() != before:
                self._results.clear()
                self._types.clear()
                self._reported.clear()
                self._quiet.clear()
                for values in self._values.values():
                    values.update(dict.fromkeys(VARIABLES))
                if before[("master", "diagPosition")] != self.address("master", "diagPosition") or \
                        before[("slave", "diagPosition")] != self.address("slave", "diagPosition"):
                    self._samples.clear()           # the charts show other variables now

    def address(self, axis, key):
        return "/".join((self._root, self._axis_names[axis], self._vars[key]))

    def addresses(self):
        return {(axis, key): self.address(axis, key) for axis in AXES for key in VARIABLES}

    # -- Data Layer --------------------------------------------------------------------------------------------------
    def attach(self, client):
        """DataLayerService on_client: a DataLayerClient while connected (once per connection), None when not."""
        with self._lock:
            if client is None:
                self._connected = False
                self._error = "no Data Layer connection"
                self._attached_at = None
            else:
                self._attached_at = self._monotonic()
            self._client = client

    def start(self):
        self._thread = threading.Thread(target=self._run, name="hmi", daemon=True)
        self._thread.start()

    def stop(self, timeout=5.0):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)
        self.release_all()

    def _run(self):
        while not self._stop.is_set():
            started = self._monotonic()
            try:
                self.poll_once()
            except Exception:                          # never let the reader thread die
                log.exception("Reading the PLC variables failed")
            self._stop.wait(max(0.01, self._interval - (self._monotonic() - started)))

    def poll_once(self):
        """One bulk read of both axes, one chart point; releases a Reset the page stopped holding."""
        self._release_expired()
        client = self._client
        now_ms = int(round(self._clock() * 1000))
        if client is None:
            with self._lock:
                self._connected = False
                self._error = "no Data Layer connection"
            return
        with self._lock:
            addrs = self.addresses()
        try:
            answers = client.read_many(list(addrs.values()))
        except DataLayerError as exc:
            with self._lock:
                self._connected, self._error = False, "Data Layer read failed: " + exc.result
            return
        broken = _broken_read(answers)
        if broken:                                  # the broker going down: not an answer of the PLC (gotchas #118)
            with self._lock:
                self._connected, self._error = False, "Data Layer read failed: " + broken
            return
        with self._lock:
            if addrs != self.addresses():
                return                                  # settings changed while reading: next round
            missing, back = [], []
            for ((axis, key), address), (result, vtype, value) in zip(addrs.items(), answers):
                self._results[address] = result
                if result == "OK":
                    self._types[address] = vtype
                    self._values[axis][key] = value
                else:
                    self._values[axis][key] = None
                if self._reported.get(address) != result:
                    if result != "OK":
                        missing.append(address)
                    elif address in self._reported:
                        back.append(address)
                    self._reported[address] = result
            self._log_changes(addrs, missing, back)
            self._connected, self._error = True, None
            self._seq += 1
            self._samples.append((self._seq, now_ms, _round(self._values["master"]["diagPosition"]),
                                  _round(self._values["slave"]["diagPosition"])))
            values = {axis: dict(v) for axis, v in self._values.items()}
        if self._on_read is not None:
            self._on_read(values)

    def _log_changes(self, addrs, missing, back):
        """One log line per change, not one per variable (the Logbook got 24 WARNING + 24 INFO lines at every Data
        Layer restart). Missing right after connecting: INFO, and one WARNING if they are still missing after
        CONNECT_GRACE_S. Missing later (wrong path in the settings, PLC program changed): WARNING at once."""
        since = None if self._attached_at is None else self._monotonic() - self._attached_at
        fresh = since is not None and since < CONNECT_GRACE_S
        total, root = len(addrs), self._root
        self._quiet.difference_update(back)
        if missing:
            if fresh:
                self._quiet.update(missing)
                log.info("PLC variables below %s not readable yet, %.0f s after connecting to the Data Layer "
                         "(%d of %d): %s", root, since, len(missing), total, self._summary(missing))
            else:
                self._quiet.difference_update(missing)
                log.warning("PLC variables below %s not readable (%d of %d): %s",
                            root, len(missing), total, self._summary(missing))
        if back:
            log.info("PLC variables below %s readable again (%d of %d): %s", root, len(back), total, self._names(back))
        if self._quiet and since is not None and not fresh:
            still = [a for a in addrs.values() if a in self._quiet]
            self._quiet.clear()
            log.warning("PLC variables below %s still not readable %.0f s after connecting to the Data Layer "
                        "(%d of %d): %s", root, since, len(still), total, self._summary(still))

    def _names(self, addresses):
        """'Master/Cmd/Reset, Master/Cmd/Mode and 22 more' - the paths below the root."""
        prefix = self._root + "/"
        names = [a[len(prefix):] if a.startswith(prefix) else a for a in addresses]
        rest = len(names) - LOG_NAMES
        return ", ".join(names[:LOG_NAMES]) + (" and {} more".format(rest) if rest > 0 else "")

    def _summary(self, addresses):
        """The addresses grouped by their read result: 'INVALID_ADDRESS: Master/Cmd/Reset, ...'."""
        groups = {}
        for address in addresses:
            groups.setdefault(self._results.get(address, "?"), []).append(address)
        return "; ".join("{}: {}".format(result, self._names(group)) for result, group in groups.items())

    # -- the page ----------------------------------------------------------------------------------------------------
    def config(self):
        """What the page needs of the settings (view role: the settings themselves are configure-only)."""
        with self._lock:
            axes = {}
            for axis in AXES:
                name = self._axis_names[axis]
                axes[axis] = {"name": name,
                              "positionLabel": ".".join(name.split("/") + self._vars["diagPosition"].split("/")),
                              "paths": {key: self.address(axis, key) for key in VARIABLES},
                              # "Master.Par.Velocity": the recipe page's field labels, as the PLC names them
                              "labels": {key: ".".join(name.split("/") + self._vars[key].split("/"))
                                         for key in VARIABLES}}
            return {"axes": axes, "modes": [{"name": n, "value": v} for n, v in MODES],
                    "flexProfile": MODE_FLEX_PROFILE, "gearRatio": {"min": self._gear[0], "max": self._gear[1]},
                    "camBuilderUrl": self._cam_url, "sampleIntervalMs": int(round(self._interval * 1000)),
                    "historySeconds": HISTORY_S}

    def snapshot(self, since=0, points=True):
        """Values of both axes and the chart points after `since` (a seq of an earlier answer). An unknown seq
        (the app restarted, or older than the history): all points and "restart": true. points=False: none (the
        home screen widget)."""
        with self._lock:
            restart = since > self._seq or (since > 0 and self._samples and since < self._samples[0][0] - 1)
            first = 0 if restart else since
            points = [p for p in self._samples if p[0] > first] if points else []
            axes = {}
            for axis in AXES:
                missing = {}
                for key in VARIABLES:
                    result = self._results.get(self.address(axis, key))
                    if result not in (None, "OK"):
                        missing[key] = result
                axes[axis] = {"values": dict(self._values[axis]), "missing": missing,
                              "resetHeld": axis in self._held}
            return {"connected": self._connected, "error": self._error, "seq": self._seq,
                    "now": int(round(self._clock() * 1000)), "axes": axes, "restart": bool(restart),
                    "samples": {"t": [p[1] for p in points], "master": [p[2] for p in points],
                                "slave": [p[3] for p in points]}}

    def write(self, axis, key, value, user=""):
        """A value from the page (operate role). Returns the value as written."""
        if axis not in AXES:
            raise HmiError(404, "unknown axis " + str(axis))
        if key not in WRITABLE:
            raise HmiError(404, "{} can't be written".format(key))
        if key == "reset":
            if not isinstance(value, bool):
                raise HmiError(400, "reset: expected true or false")
            self.reset(axis, value, user)
            return value
        value = self._check(key, value)
        self._write(axis, key, value)
        log.info("%s %s := %r (%s)", self._axis_names[axis], self._vars[key], value, user or "?")
        return value

    def _check(self, key, value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise HmiError(400, "{}: expected a number".format(key))
        if key == "mode":
            if value not in MODE_VALUES:
                raise HmiError(400, "mode: {} is not one of {}".format(value, sorted(MODE_VALUES)))
            return int(value)
        if key == "gearRatio":
            if value != int(value):
                raise HmiError(400, "gearRatio: expected a whole number")
            low, high = self._gear
            if not low <= value <= high:
                raise HmiError(400, "gearRatio: {} is outside {}..{}".format(int(value), low, high))
            return int(value)
        return value

    def _write(self, axis, key, value):
        client = self._client
        if client is None:
            raise HmiError(503, "no Data Layer connection")
        address = self.address(axis, key)
        with self._lock:
            vtype = self._types.get(address)
        try:
            if vtype is None:                   # not read yet (or not readable): ask the variable itself
                vtype = client.read_typed(address)[0]
            client.write(address, vtype, value)
        except ValueError as exc:               # outside the PLC type's range (DataLayerClient checks first)
            raise HmiError(400, str(exc))
        except DataLayerError as exc:
            raise HmiError(409, "{}: {}".format(address, exc.result))
        with self._lock:
            if self.address(axis, key) == address:
                self._values[axis][key] = value     # the page sees it at once, the next read confirms it

    # -- recipes: read and write several variables at once -------------------------------------------------------------
    def read_now(self, fields):
        """A fresh read of [(axis, key), ...] (a recipe's Capture) -> {axis: {key: value}}. HmiError 503 without a
        Data Layer connection, 409 if one of them can't be read (nothing is returned then)."""
        client = self._client
        if client is None:
            raise HmiError(503, "no Data Layer connection")
        with self._lock:
            addrs = [self.address(axis, key) for axis, key in fields]
        try:
            answers = client.read_many(addrs)
        except DataLayerError as exc:
            raise HmiError(409, "Data Layer read failed: " + exc.result)
        broken = _broken_read(answers)
        if broken:
            raise HmiError(409, "Data Layer read failed: " + broken)
        bad =["{}: {}".format(a, r) for a, (r, _, _) in zip(addrs, answers) if r != "OK"]
        if bad:
            raise HmiError(409, "not readable: " + ", ".join(bad))
        out = {}
        for (axis, key), (_, _, value) in zip(fields, answers):
            out.setdefault(axis, {})[key] = value
        return out

    def write_values(self, values, user=""):
        """Write {axis: {key: value}} (a recipe's Apply), each with its PLC variable's type. Every value is checked
        first (gear ratio range, numbers): one bad value -> HmiError 400 and nothing is written; a variable the
        last read didn't find -> HmiError 409, nothing is written. Then all are written, also when one fails.
        Returns (written [(axis, key)], failed {"axis.key": text})."""
        if self._client is None:
            raise HmiError(503, "no Data Layer connection")
        checked = []
        for axis, keys in values.items():
            if axis not in AXES:
                raise HmiError(404, "unknown axis " + str(axis))
            for key, value in keys.items():
                if key not in WRITABLE + ("acceleration",) or key in ("reset", "mode"):
                    raise HmiError(404, "{} is not a recipe value".format(key))
                try:
                    checked.append((axis, key, self._check(key, value)))
                except HmiError as exc:
                    raise HmiError(400, "{}: {}".format(axis, exc))
        # like Capture: a variable the last read didn't find (no PLC program, a wrong path) -> nothing is written
        # (0.2.0 tried and answered "0 of 7 values written - unsupported type unknown", KNOWN-ISSUES 19)
        with self._lock:
            bad = []
            for axis, key, _ in checked:
                address = self.address(axis, key)
                result = self._results.get(address)
                if result not in (None, "OK"):
                    bad.append("{}: {}".format(address, result))
        if bad:
            raise HmiError(409, "not readable: " + ", ".join(bad))
        written, failed = [], {}
        for axis, key, value in checked:
            try:
                self._write(axis, key, value)
                written.append((axis, key))
            except HmiError as exc:
                failed["{}.{}".format(axis, key)] = str(exc)
        log.info("%d values written (%s)%s", len(written), user or "?",
                 "; failed: " + "; ".join("{} {}".format(k, v) for k, v in failed.items()) if failed else "")
        return written, failed

    # -- momentary Reset ---------------------------------------------------------------------------------------------
    def reset(self, axis, pressed, user=""):
        """pressed: TRUE on the first call, later calls only keep it held; False: FALSE at once."""
        if pressed:
            with self._lock:
                held = axis in self._held
                self._held[axis] = self._monotonic() + RESET_HOLD_S
            if held:
                return
            try:
                self._write(axis, "reset", True)
            except HmiError:
                with self._lock:
                    self._held.pop(axis, None)
                raise
            log.info("%s Reset pressed (%s)", self._axis_names[axis], user or "?")
        else:
            with self._lock:
                self._held.pop(axis, None)
            self._write(axis, "reset", False)

    def _release_expired(self):
        now = self._monotonic()
        with self._lock:
            expired = [axis for axis, deadline in self._held.items() if deadline < now]
            for axis in expired:
                del self._held[axis]
        for axis in expired:
            log.warning("%s Reset released: the page stopped holding it (closed or no connection)",
                        self._axis_names[axis])
            self._release(axis)

    def release_all(self):
        with self._lock:
            axes = list(self._held)
            self._held.clear()
        for axis in axes:
            self._release(axis)

    def _release(self, axis):
        try:
            self._write(axis, "reset", False)
        except HmiError as exc:
            log.error("%s Reset could not be set FALSE: %s", self._axis_names[axis], exc)
