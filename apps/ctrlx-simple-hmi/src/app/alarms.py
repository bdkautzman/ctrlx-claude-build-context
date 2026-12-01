"""The alarms of the two axes (user's request 2026-11-30): four alarms, two per axis.

  error    while the axis' Diag/Error is TRUE - stays in the list until it is gone AND acknowledged (operate role)
  warning  while the velocity setpoint Par/Velocity is above the setting alarms.velocityWarning (100 rpm) - leaves
           the list when it is gone, no acknowledgement needed

HmiService calls update() after every read of the PLC (on_read), so alarms come and go without a page open. A
variable that could not be read (None) changes nothing. The list is kept in RAM only (no flash writes): after an
app restart an alarm whose condition is still there comes again; one that was gone but not acknowledged is lost.
Every come is logged at the alarm's level (ERROR / WARNING into the ctrlX Logbook), go and acknowledge as INFO.
"""

import logging
import math
import threading
import time

log = logging.getLogger("alarms")

ERROR, WARNING, NOTIFICATION = "error", "warning", "notification"
LEVELS = (ERROR, WARNING, NOTIFICATION)
AXIS_ERROR, VELOCITY = "axisError", "velocity"
# id, axis, kind - the IDs the page shows
DEFINITIONS = ((1, "master", AXIS_ERROR), (2, "master", VELOCITY), (3, "slave", AXIS_ERROR), (4, "slave", VELOCITY))
LEVEL_OF = {AXIS_ERROR: ERROR, VELOCITY: WARNING}


class AlarmError(Exception):
    """A refused acknowledgement: status for the web API (404 unknown alarm, 409 nothing to acknowledge)."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _f32(value):
    """A REAL as the PLC means it: 150.0, not 150.00000596046448 (fewest digits that give the same float32)."""
    if not _number(value):
        return value
    import struct
    want = struct.unpack("f", struct.pack("f", value))[0]
    for digits in range(1, 10):
        short = float("{:.{}g}".format(value, digits))
        if struct.unpack("f", struct.pack("f", short))[0] == want:
            return short
    return value


class AlarmService:
    def __init__(self, settings, clock=time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._entries = {}          # id -> the alarm while it is in the list
        self._seq = 0               # +1 at every change of the list: the page reloads it only then
        self._apply(settings)

    def _apply(self, settings):
        self._limit = float(settings["alarms"]["velocityWarning"])
        self._names = {"master": settings["plc"]["masterAxis"].strip("/"),
                       "slave": settings["plc"]["slaveAxis"].strip("/")}

    def on_settings_changed(self, settings):
        """SettingsStore listener: the limit and the axis names (the next read re-checks the conditions)."""
        with self._lock:
            self._apply(settings)
            for entry in self._entries.values():
                entry["group"] = self._names[entry["axis"]]
            self._seq += 1

    def _now(self):
        return int(round(self._clock() * 1000))

    # -- conditions --------------------------------------------------------------------------------------------------
    def update(self, values):
        """values: {"master": {key: value or None}, "slave": {...}} - the variables of one read (hmi.VARIABLES)."""
        now = self._now()
        with self._lock:
            for alarm_id, axis, kind in DEFINITIONS:
                v = values.get(axis) or {}
                if kind == AXIS_ERROR:
                    active = v.get("error") if isinstance(v.get("error"), bool) else None
                    info = {"errorNum": v.get("errorNum") or "", "errorMsg": v.get("errorMsg") or ""}
                else:
                    velocity = v.get("velocity")
                    active = velocity > self._limit if _number(velocity) else None
                    info = {"velocity": _f32(velocity), "limit": self._limit}
                if active is not None:
                    self._step(alarm_id, axis, kind, active, info, now)

    def _step(self, alarm_id, axis, kind, active, info, now):
        entry = self._entries.get(alarm_id)
        if active:
            if entry is None:
                entry = {"id": alarm_id, "level": LEVEL_OF[kind], "kind": kind, "axis": axis,
                         "group": self._names[axis], "active": True, "comes": now, "firstComes": now, "goes": None,
                         "count": 1, "acknowledged": False, "acknowledgedBy": "", "acknowledgedAt": None,
                         "info": dict(info)}
                self._entries[alarm_id] = entry
                self._log_comes(entry)
                self._seq += 1
            elif not entry["active"]:              # came again before it was acknowledged
                entry.update(active=True, comes=now, goes=None, count=entry["count"] + 1)
                entry["info"].update(info)
                self._log_comes(entry)
                self._seq += 1
            elif self._changed(entry["info"], info):
                entry["info"].update(info)          # e.g. the error text arrives a cycle later
                self._seq += 1
            return
        if entry is None or not entry["active"]:
            return
        entry.update(active=False, goes=now)
        log.info("Alarm %d gone: %s", alarm_id, self.text(entry))
        if entry["level"] != ERROR or entry["acknowledged"]:
            del self._entries[alarm_id]             # warnings need no acknowledgement; this error had one
        self._seq += 1

    @staticmethod
    def _changed(old, new):
        """Worth a new list: the error text, or the velocity of a warning (not its every float)."""
        return any(old.get(k) != v for k, v in new.items() if v not in ("", None))

    def _log_comes(self, entry):
        level = logging.ERROR if entry["level"] == ERROR else logging.WARNING
        log.log(level, "Alarm %d: %s", entry["id"], self.text(entry))

    def text(self, entry):
        """The description the page shows."""
        info, name = entry["info"], entry["group"]
        if entry["kind"] == AXIS_ERROR:
            detail = " · ".join(x for x in (info.get("errorNum"), info.get("errorMsg")) if x)
            return "{} axis error{}".format(name, ": " + detail if detail else "")
        return "{} velocity setpoint {:g} rpm is above {:g} rpm".format(name, info.get("velocity"), info.get("limit"))

    # -- the page ----------------------------------------------------------------------------------------------------
    def _public(self, entry):
        out = {k: v for k, v in entry.items() if k != "info"}
        out["text"] = self.text(entry)
        out["info"] = dict(entry["info"])
        out["needsAck"] = entry["level"] == ERROR and not entry["acknowledged"]
        return out

    def summary(self):
        """For GET /hmi (the tab's badge, the home screen widget): counts of the list and its version."""
        with self._lock:
            counts = dict.fromkeys(LEVELS, 0)
            for entry in self._entries.values():
                counts[entry["level"]] += 1
            unacked = sum(1 for e in self._entries.values() if e["level"] == ERROR and not e["acknowledged"])
            return {"seq": self._seq, "counts": counts, "unacknowledged": unacked,
                    "active": sum(1 for e in self._entries.values() if e["active"])}

    def snapshot(self):
        """GET /alarms: the list (newest first) and the counts per level."""
        with self._lock:
            alarms = sorted((self._public(e) for e in self._entries.values()), key=lambda e: (-e["comes"], e["id"]))
        out = self.summary()
        out.update(alarms=alarms, now=self._now(), velocityWarning=self._limit,
                   definitions=[{"id": i, "axis": axis, "level": LEVEL_OF[kind], "kind": kind}
                                for i, axis, kind in DEFINITIONS])
        return out

    def acknowledge(self, alarm_id=None, user=""):
        """One error (alarm_id) or all of them (None). An acknowledged error that is gone leaves the list; an active
        one stays until it goes. Returns the number acknowledged."""
        now = self._now()
        with self._lock:
            if alarm_id is not None:
                entry = self._entries.get(alarm_id)
                if entry is None:
                    raise AlarmError(404, "alarm {} is not in the list".format(alarm_id))
                if entry["level"] != ERROR:
                    raise AlarmError(409, "alarm {} is a warning: it leaves the list when it is gone".format(alarm_id))
                if entry["acknowledged"]:
                    raise AlarmError(409, "alarm {} is acknowledged already".format(alarm_id))
                targets = [entry]
            else:
                targets = [e for e in self._entries.values() if e["level"] == ERROR and not e["acknowledged"]]
            for entry in targets:
                entry.update(acknowledged=True, acknowledgedBy=user or "", acknowledgedAt=now)
                log.info("Alarm %d acknowledged by %s%s", entry["id"], user or "?", "" if entry["active"] else " (gone)")
                if not entry["active"]:
                    del self._entries[entry["id"]]
            if targets:
                self._seq += 1
            return len(targets)
