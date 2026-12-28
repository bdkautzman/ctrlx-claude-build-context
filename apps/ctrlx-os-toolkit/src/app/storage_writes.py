"""How much is written to the storage media (USB stick, SD card), for the cards of the ctrlX Storage page.

The kernel counts the written sectors of each partition in /proc/diskstats, from 0 at power-on or when the medium is
plugged in. That needs the plug system-observe, which the ctrlX installer connects a few seconds after the first start.
The app shows the average: written bytes / time since power-on, or since the medium was plugged in if that was later.

Everything is in memory only: no history, nothing is saved, a restart of the device starts at 0.
"""

import logging
import re
import threading

log = logging.getLogger("storage")

POLL_S = 10.0                  # to notice when a medium is plugged in or replaced
SECTOR = 512                   # /proc/diskstats always counts 512 bytes, whatever the medium uses
MIN_SECONDS = 60.0             # a shorter time would turn a few kB into a high rate
SIZES = {"kB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3}         # 1024 as on the ctrlX Storage page
PERIODS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400}
IGNORED = re.compile(r"(loop|ram|zram|dm-|sr|md)\d")


def parse_diskstats(text):
    """{device: written bytes}, e.g. {"sda": 1024, "sda1": 1024}."""
    result = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 10 and fields[9].isdigit() and not IGNORED.match(fields[2]):
            result[fields[2]] = int(fields[9]) * SECTOR
    return result


def rate(written, seconds, settings):
    """Average in the unit of the settings (MB per hour, ...)."""
    return written / SIZES[settings["size"]] / (max(seconds, MIN_SECONDS) / PERIODS[settings["per"]])


def level(value, settings):
    return "high" if value >= settings["highFrom"] else "medium" if value >= settings["mediumFrom"] else "low"


def check_settings(settings):
    """Cross-field check for SettingsStore."""
    storage = settings["storage"]
    if storage["highFrom"] <= storage["mediumFrom"]:
        return ["storage.highFrom: must be greater than storage.mediumFrom"]
    return []


class StorageWrites:
    def __init__(self, get_settings, proc="/proc"):
        """get_settings() -> the "storage" settings."""
        self._get_settings = get_settings
        self._proc = proc
        self._lock = threading.Lock()
        self._devices = None            # {device: [written bytes, uptime when it was plugged in]}, None: not read yet
        self._uptime = 0.0
        self._error = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, name="storage", daemon=True)
        self._thread.start()

    def stop(self, timeout=5.0):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)

    def on_settings(self):
        self._wake.set()                # switched on or off: now, not at the next poll

    def _run(self):
        while not self._stop.is_set():
            enabled = self._get_settings()["enabled"]
            if enabled:
                self.sample()
            else:
                with self._lock:
                    self._devices = None
            self._wake.wait(POLL_S if enabled else None)
            self._wake.clear()

    def _read(self, name):
        with open(self._proc + "/" + name, encoding="ascii", errors="replace") as f:
            return f.read()

    def sample(self):
        """Read the counters. A device that is new or counts from 0 again was plugged in just now."""
        with self._lock:
            try:
                uptime = float(self._read("uptime").split()[0])
                counters = parse_diskstats(self._read("diskstats"))
            except (OSError, ValueError, IndexError) as exc:
                if self._error is None:
                    log.warning("Written data of the storage media not available: %s (is the plug system-observe "
                                "connected?)", exc)
                self._error = "The app can't read the device's write counters (interface system-observe)."
                return
            if self._error is not None or self._devices is None:
                log.info("Written data of the storage media: available")
            self._error = None
            old, self._devices, self._uptime = self._devices, {}, uptime
            for name, written in counters.items():
                known = old.get(name) if old is not None else [0, 0.0]        # first look: there since power-on
                since = known[1] if known is not None and written >= known[0] else uptime
                self._devices[name] = [written, since]

    def status(self):
        """For the Storage page: average rate and level per device, in the unit of the settings."""
        settings = self._get_settings()
        self.sample()
        with self._lock:
            devices = {}
            for name, (written, since) in (self._devices or {}).items():
                seconds = self._uptime - since
                value = rate(written, seconds, settings)
                devices[name] = {"writtenBytes": written, "seconds": int(seconds), "sincePowerOn": since == 0,
                                 "rate": value, "level": level(value, settings)}
            return {"available": self._error is None, "error": self._error, "size": settings["size"],
                    "per": settings["per"], "devices": {} if self._error else devices}
