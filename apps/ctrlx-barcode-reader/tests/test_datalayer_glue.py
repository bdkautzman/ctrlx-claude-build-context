"""Provider glue test against the FAKE ctrlxdatalayer in tests/fakes (see tests/fakes/README.md).

Verifies: nodes get registered under DATALAYER_ROOT, reads return the registry value,
writes are validated and mapped to Data Layer result codes, every callback answers once.
"""

import importlib
import json
import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS_FILE = os.path.join(HERE, "..", "defaults", "settings.json")

try:  # use the real package if it is installed (App Build Environment), else the fake
    importlib.import_module("ctrlxdatalayer")
    REAL = True
except Exception:
    sys.path.insert(0, os.path.join(HERE, "fakes"))
    REAL = False


class StubCommands:
    def __init__(self):
        self.queue_ok = True
        self.reads = []

    def can_queue(self):
        return self.queue_ok

    def request_read(self, source, request_id=0):
        self.reads.append((source, request_id))

    def set_continuous(self, enabled):
        pass


@unittest.skipIf(REAL, "real ctrlxdatalayer installed - this test targets the fake")
class GlueTest(unittest.TestCase):
    def setUp(self):
        from app import config
        from app.datalayer_service import DataLayerService
        from ctrlxdatalayer import provider as fake_provider

        self.fake_provider = fake_provider
        fake_provider.ALL_PROVIDERS.clear()
        self.config = config
        self._orig = config.datalayer_connection_string
        config.datalayer_connection_string = lambda: "ipc://"
        with open(DEFAULTS_FILE, encoding="utf-8") as f:
            settings = json.load(f)
        settings["general"]["heartbeatIntervalMs"] = 100
        self.commands = StubCommands()
        self.svc = DataLayerService(settings, "9.9.9", self.commands)
        self.svc.start()
        deadline = time.time() + 3
        while time.time() < deadline and not self.svc.status()["connected"]:
            time.sleep(0.02)
        self.assertTrue(self.svc.status()["connected"], self.svc.status())
        self.provider = fake_provider.ALL_PROVIDERS[-1]
        self.root = config.DATALAYER_ROOT

    def tearDown(self):
        self.svc.stop()
        self.config.datalayer_connection_string = self._orig

    def test_registered_and_readable(self):
        from ctrlxdatalayer.variant import Result
        self.assertIn(self.root + "/status/version", self.provider.nodes)
        result, variant = self.provider.read(self.root + "/status/version")
        self.assertEqual(result, Result.OK)
        self.assertEqual(variant.get_string(), "9.9.9")
        result, meta = self.provider.metadata(self.root + "/request-id")
        self.assertTrue(meta.meta["write_allowed"])
        self.assertEqual(meta.meta["type_path"], "types/datalayer/uint64")

    def test_request_data_freed(self):
        """Every read gets a VariantRef(None) whose native variant only close() frees (the real library leaks it
        otherwise: gotchas #127); a writer's own variant stays open."""
        from ctrlxdatalayer import variant as fake_variant
        from ctrlxdatalayer.variant import Result, Variant
        fake_variant.UNFREED_REFS.clear()
        for _ in range(3):
            self.assertEqual(self.provider.read(self.root + "/status/version")[0], Result.OK)
            self.assertEqual(self.provider.read(self.root + "/status/heartbeat")[0], Result.OK)
        mine = Variant()
        mine.set_uint64(7)
        self.assertEqual(self.provider.write(self.root + "/request-id", mine)[0], Result.OK)
        wrong = Variant()
        wrong.set_string("x")
        self.assertEqual(self.provider.write(self.root + "/request-id", wrong)[0], Result.TYPE_MISMATCH)
        self.assertEqual(fake_variant.UNFREED_REFS, set())
        self.assertFalse(mine.closed or wrong.closed)

    def test_freed_when_the_callback_raises(self):
        from ctrlxdatalayer.variant import VariantRef
        from app.datalayer_service import frees_request

        def broken(userdata, address, data, cb):
            raise RuntimeError("boom")
        data = VariantRef(None)
        with self.assertRaises(RuntimeError):
            frees_request(broken)(None, "x", data, lambda r, d: None)
        self.assertTrue(data.closed)

    def test_write_paths(self):
        from ctrlxdatalayer.variant import Result, Variant
        ok = Variant()
        ok.set_uint64(7)
        self.assertEqual(self.provider.write(self.root + "/request-id", ok)[0], Result.OK)
        self.assertEqual(self.svc.registry.get("request-id"), 7)
        self.assertEqual(self.commands.reads, [("request", 7)])
        wrong_type = Variant()
        wrong_type.set_string("x")
        self.assertEqual(self.provider.write(self.root + "/request-id", wrong_type)[0], Result.TYPE_MISMATCH)
        self.commands.queue_ok = False            # reader busy: the write is rejected, the id not stored
        busy = Variant()
        busy.set_uint64(8)
        self.assertEqual(self.provider.write(self.root + "/request-id", busy)[0], Result.INVALID_VALUE)
        self.assertEqual(self.svc.registry.get("request-id"), 7)
        trig = Variant()
        trig.set_bool8(True)
        self.assertEqual(self.provider.write(self.root + "/trigger", trig)[0], Result.INVALID_VALUE)
        self.commands.queue_ok = True
        self.assertEqual(self.provider.write(self.root + "/trigger", trig)[0], Result.OK)
        self.assertEqual(self.commands.reads[-1], ("trigger", 0))
        ro = Variant()
        ro.set_string("x")
        self.assertEqual(self.provider.write(self.root + "/status/state", ro)[0], Result.PERMISSION_DENIED)
        ro_wrong_type = Variant()
        ro_wrong_type.set_float64(1.0)  # read-only wins over the type mismatch
        self.assertEqual(self.provider.write(self.root + "/status/state", ro_wrong_type)[0], Result.PERMISSION_DENIED)

    def test_heartbeat_and_reconnect(self):
        hb1 = self.svc.registry.get("status/heartbeat")
        time.sleep(0.35)
        self.assertGreater(self.svc.registry.get("status/heartbeat"), hb1)
        self.provider.connected = False  # simulate broker loss
        deadline = time.time() + 2
        while time.time() < deadline and self.svc.status()["connected"]:
            time.sleep(0.02)
        self.assertFalse(self.svc.status()["connected"])
        self.assertEqual(self.provider.nodes, {})  # unregistered on disconnect


if __name__ == "__main__":
    unittest.main()
