"""Written data of the storage media, from a /proc in a temporary folder."""

import os
import tempfile
import time
import unittest

from app import storage_writes
from app.storage_writes import StorageWrites, level, parse_diskstats, rate

SETTINGS = {"enabled": True, "size": "MB", "per": "hour", "mediumFrom": 100.0, "highFrom": 1000.0}
MB = 1024 ** 2


def line(name, written):
    return "   8       1 {} 148 15235 19534 928 2 0 {} 5 0 508 933 0 0 0 0 0 0\n".format(name, written // 512)


class StorageWritesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = dict(SETTINGS)
        self.writes = StorageWrites(lambda: self.settings, self.tmp.name)

    def proc(self, uptime, **devices):
        for name, text in (("uptime", "{} 99.0\n".format(uptime)),
                           ("diskstats", "".join(line(n, w) for n, w in devices.items()))):
            with open(os.path.join(self.tmp.name, name), "w") as f:
                f.write(text)

    def test_parse(self):
        # a line of the X7 (ctrlX OS 4.6), and what is no medium
        text = (" 259       7 nvme0n1p7 16296 834 1702120 3009 10936 16603 1174556 20580 0 4020 23589 0 0 0 0 0 0\n"
                " 253       0 dm-0 1 0 1 1 1 0 9 1 0 1 1\n   7       0 loop0 1 0 1 1 1 0 9 1 0 1 1\n short line\n")
        self.assertEqual(parse_diskstats(text), {"nvme0n1p7": 1174556 * 512})

    def test_rate_and_level(self):
        self.assertEqual(rate(2 * MB, 7200, SETTINGS), 1)
        self.assertEqual(rate(3 * 1024 ** 3, 86400, dict(SETTINGS, size="GB", per="day")), 3)
        self.assertEqual(rate(1024, 1, dict(SETTINGS, size="kB", per="second")), 1 / 60)      # at least a minute
        self.assertEqual([level(v, SETTINGS) for v in (99.9, 100, 999, 1000)], ["low", "medium", "medium", "high"])

    def test_average_since_power_on(self):
        self.proc(3600, sda1=50 * MB, mmcblk1p1=2000 * MB)
        status = self.writes.status()
        self.assertTrue(status["available"])
        self.assertEqual((status["size"], status["per"]), ("MB", "hour"))
        self.assertEqual(status["devices"]["sda1"], {"writtenBytes": 50 * MB, "seconds": 3600, "sincePowerOn": True,
                                                     "rate": 50, "level": "low"})
        self.assertEqual(status["devices"]["mmcblk1p1"]["level"], "high")

    def test_plugged_in_later_or_replaced(self):
        self.proc(3600, sda1=50 * MB)
        self.writes.sample()
        self.proc(7200, sda1=60 * MB, sdb1=0)
        self.writes.sample()
        self.proc(10800, sda1=5 * MB, sdb1=200 * MB)                    # another stick is sda1 now: counts from 0
        self.writes.sample()
        self.proc(14400, sda1=5 * MB, sdb1=200 * MB)
        devices = self.writes.status()["devices"]
        self.assertEqual((devices["sda1"]["rate"], devices["sda1"]["seconds"]), (5, 3600))
        self.assertEqual((devices["sdb1"]["rate"], devices["sdb1"]["sincePowerOn"]), (100, False))
        self.proc(18000, sdb1=200 * MB)
        self.assertEqual(list(self.writes.status()["devices"]), ["sdb1"])

    def test_counters_not_readable(self):
        """Without system-observe, or in the seconds until the installer has connected it."""
        with self.assertLogs("storage", "WARNING") as logs:
            for _ in range(2):
                status = self.writes.status()
        self.assertEqual(len(logs.records), 1)
        self.assertFalse(status["available"])
        self.assertIn("system-observe", status["error"])
        self.assertEqual(status["devices"], {})
        self.proc(60, sda1=MB)
        self.assertTrue(self.writes.status()["available"])

    def test_thread_and_switching_off(self):
        self.proc(60, sda1=MB)
        self.writes.start()
        try:
            self._wait(lambda: self.writes._devices)
            self.settings = dict(SETTINGS, enabled=False)
            self.writes.on_settings()
            self._wait(lambda: self.writes._devices is None)
        finally:
            self.writes.stop()
        self.assertFalse(self.writes._thread.is_alive())

    def _wait(self, test):
        deadline = time.time() + 3
        while not test():
            self.assertLess(time.time(), deadline)
            time.sleep(0.01)

    def test_limits_in_order(self):
        self.assertEqual(storage_writes.check_settings({"storage": SETTINGS}), [])
        self.assertTrue(storage_writes.check_settings({"storage": dict(SETTINGS, highFrom=100.0)}))


if __name__ == "__main__":
    unittest.main()
