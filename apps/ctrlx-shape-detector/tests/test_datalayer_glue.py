"""Provider glue test against the FAKE ctrlxdatalayer in tests/fakes (see tests/fakes/README.md).

Verifies: nodes get registered under DATALAYER_ROOT, reads return the registry value (result arrays as
float32 = PLC REAL), writes are validated and mapped to Data Layer result codes, the detect PlcCommand,
every callback answers once.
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


class StubDetector:
    """Stands in for app.detector.Detector behind Commands: records what the nodes ask for."""

    def __init__(self):
        self.continuous = []
        self.detects = []
        self.fail = None

    def set_continuous(self, value):
        self.continuous.append(value)

    def plc_detect(self, params, registry):
        from app.datalayer_nodes import CommandError
        self.detects.append(params)
        if self.fail:
            raise CommandError(self.fail)


def wait_for(pred, timeout=3.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


@unittest.skipIf(REAL, "real ctrlxdatalayer installed - this test targets the fake")
class GlueTest(unittest.TestCase):
    def setUp(self):
        from app import config
        from app.datalayer_nodes import Commands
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
        self.detector = StubDetector()
        self.svc = DataLayerService(settings, "9.9.9", Commands(self.detector))
        self.svc.start()
        self.assertTrue(wait_for(lambda: self.svc.status()["connected"]), self.svc.status())
        self.provider = fake_provider.ALL_PROVIDERS[-1]
        self.root = config.DATALAYER_ROOT

    def tearDown(self):
        self.svc.stop()
        self.config.datalayer_connection_string = self._orig

    def write(self, name, setter, value):
        from ctrlxdatalayer.variant import Variant
        v = Variant()
        getattr(v, setter)(value)
        return self.provider.write(self.root + "/" + name, v)[0]

    def test_registered_and_readable(self):
        from ctrlxdatalayer.variant import Result
        self.assertIn(self.root + "/status/version", self.provider.nodes)
        result, variant = self.provider.read(self.root + "/status/version")
        self.assertEqual(result, Result.OK)
        self.assertEqual(variant.get_string(), "9.9.9")
        result, meta = self.provider.metadata(self.root + "/continuous")
        self.assertTrue(meta.meta["write_allowed"])
        self.assertEqual(meta.meta["type_path"], "types/datalayer/bool8")
        for name, vtype in (("result/x", "array-of-float32"), ("result/angle", "array-of-float32"),
                            ("result/pattern-id", "array-of-int32"), ("result/pattern", "array-of-string"),
                            ("result/mirrored", "array-of-bool8"), ("result/view", "array-of-int32"), ("result/count", "uint32"),
                            ("result/sequence", "uint32"), ("commands/detect/execute", "bool8"),
                            ("commands/detect/patterns", "string")):
            result, meta = self.provider.metadata(self.root + "/" + name)
            self.assertEqual(meta.meta["type_path"], "types/datalayer/" + vtype, name)
        result, meta = self.provider.metadata(self.root + "/result/x")
        self.assertFalse(meta.meta["write_allowed"])

    def test_result_arrays_read_as_float32(self):
        """The detector writes Python floats; a PLC reads ARRAY OF REAL (the value rounded to float32)."""
        from ctrlxdatalayer.variant import Result
        self.svc.registry.set_internal("result/x", [149.88, 480.05])
        self.svc.registry.set_internal("result/pattern", ["Square", "Square"])
        result, variant = self.provider.read(self.root + "/result/x")
        self.assertEqual(result, Result.OK)
        self.assertEqual([round(v, 3) for v in variant.get_array_float32()], [149.88, 480.05])
        result, variant = self.provider.read(self.root + "/result/pattern")
        self.assertEqual(variant.get_array_string(), ["Square", "Square"])

    def test_request_data_freed(self):
        """Every read gets a VariantRef(None) whose native variant only close() frees (the real library leaks it
        otherwise: gotchas #127); a writer's own variant stays open."""
        from ctrlxdatalayer import variant as fake_variant
        from ctrlxdatalayer.variant import Result, Variant
        fake_variant.UNFREED_REFS.clear()
        for _ in range(3):
            self.assertEqual(self.provider.read(self.root + "/status/version")[0], Result.OK)
            self.assertEqual(self.provider.read(self.root + "/result/x")[0], Result.OK)
        mine = Variant()
        mine.set_bool8(True)
        self.assertEqual(self.provider.write(self.root + "/continuous", mine)[0], Result.OK)
        wrong = Variant()
        wrong.set_string("x")
        self.assertEqual(self.provider.write(self.root + "/continuous", wrong)[0], Result.TYPE_MISMATCH)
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
        from ctrlxdatalayer.variant import Result
        self.assertEqual(self.write("continuous", "set_bool8", True), Result.OK)
        self.assertEqual(self.detector.continuous, [True])
        self.assertTrue(self.svc.registry.get("continuous"))
        self.assertEqual(self.write("continuous", "set_bool8", False), Result.OK)
        self.assertEqual(self.detector.continuous, [True, False])
        # exactly the node's type (no conversions, the user's choice 2026-11-08)
        for setter, value in (("set_int32", 1), ("set_uint8", 1), ("set_string", "true")):
            self.assertEqual(self.write("continuous", setter, value), Result.TYPE_MISMATCH, setter)
        self.assertEqual(self.write("status/state", "set_string", "x"), Result.PERMISSION_DENIED)
        self.assertEqual(self.write("status/state", "set_float64", 1.0), Result.PERMISSION_DENIED)  # read-only first
        self.assertEqual(self.write("result/x", "set_array_float32", [1.0]), Result.PERMISSION_DENIED)
        self.assertEqual(self.write("commands/detect/patterns", "set_string", "x" * 256), Result.INVALID_VALUE)

    def test_plc_command_detect(self):
        """Execute true -> busy -> done; the parameter reaches the detector; execute false resets done."""
        from ctrlxdatalayer.variant import Result
        reg = self.svc.registry
        self.assertEqual(self.write("commands/detect/patterns", "set_string", "Square, 3"), Result.OK)
        self.assertEqual(self.write("commands/detect/execute", "set_bool8", True), Result.OK)
        self.assertTrue(wait_for(lambda: reg.get("commands/detect/done")))
        self.assertEqual(self.detector.detects, [{"patterns": "Square, 3"}])
        self.assertFalse(reg.get("commands/detect/error"))
        self.assertFalse(reg.get("commands/detect/busy"))
        self.assertEqual(self.write("commands/detect/execute", "set_bool8", False), Result.OK)
        self.assertTrue(wait_for(lambda: not reg.get("commands/detect/done")))
        # a failing detection: error + its text, not done
        self.detector.fail = "unknown pattern: Hexagon"
        self.assertEqual(self.write("commands/detect/execute", "set_bool8", True), Result.OK)
        self.assertTrue(wait_for(lambda: reg.get("commands/detect/error")))
        self.assertIn("Hexagon", reg.get("commands/detect/error-text"))
        self.assertFalse(reg.get("commands/detect/done"))
        self.write("commands/detect/execute", "set_bool8", False)

    def test_heartbeat_and_reconnect(self):
        hb1 = self.svc.registry.get("status/heartbeat")
        time.sleep(0.35)
        self.assertGreater(self.svc.registry.get("status/heartbeat"), hb1)
        self.provider.connected = False  # simulate broker loss
        self.assertTrue(wait_for(lambda: not self.svc.status()["connected"], 2))
        self.assertEqual(self.provider.nodes, {})  # unregistered on disconnect


@unittest.skipIf(REAL, "real ctrlxdatalayer installed - this test targets the fake")
class ClientGlueTest(unittest.TestCase):
    """DataLayerService(on_client=...) hands out a DataLayerClient while connected; reads and writes through the
    (fake) broker reach the provider glue with exactly the given type."""

    def setUp(self):
        from app import config
        from app.datalayer_service import DataLayerService
        from ctrlxdatalayer import provider as fake_provider

        fake_provider.ALL_PROVIDERS.clear()
        self.config, self._orig = config, config.datalayer_connection_string
        config.datalayer_connection_string = lambda: "ipc://"
        with open(DEFAULTS_FILE, encoding="utf-8") as f:
            settings = json.load(f)
        settings["general"]["heartbeatIntervalMs"] = 100
        self.clients = []
        from app.datalayer_nodes import Commands
        self.svc = DataLayerService(settings, "9.9.9", Commands(StubDetector()), on_client=self.clients.append)
        self.svc.start()
        deadline = time.time() + 3
        while time.time() < deadline and not self.clients:
            time.sleep(0.02)
        self.assertTrue(self.clients and self.clients[-1] is not None)
        self.client, self.provider = self.clients[-1], fake_provider.ALL_PROVIDERS[-1]
        self.root = config.DATALAYER_ROOT

    def tearDown(self):
        self.svc.stop()
        self.config.datalayer_connection_string = self._orig

    def test_read_write_browse(self):
        from app.datalayer_client import DataLayerError
        c, root = self.client, self.root
        self.assertEqual(c.read(root + "/status/version"), "9.9.9")
        self.svc.registry.set_internal("result/angle", [21.94, -33.07])
        typed = c.read_typed(root + "/result/angle")
        self.assertEqual((typed[0], [round(v, 2) for v in typed[1]]), ("array-of-float32", [21.94, -33.07]))
        c.write(root + "/continuous", "bool8", True)
        self.assertTrue(self.svc.registry.get("continuous"))
        with self.assertRaises(DataLayerError) as ctx:
            c.write(root + "/continuous", "int32", 1)                    # the node is bool8: no conversion
        self.assertEqual(ctx.exception.result, "TYPE_MISMATCH")
        with self.assertRaises(DataLayerError) as ctx:
            c.write(root + "/status/state", "string", "x")
        self.assertEqual(ctx.exception.result, "PERMISSION_DENIED")
        with self.assertRaises(ValueError):
            c.write(root + "/continuous", "int8", 300)                   # checked before it is sent
        with self.assertRaises(DataLayerError) as ctx:
            c.read(root + "/nope")
        self.assertEqual(ctx.exception.result, "INVALID_ADDRESS")
        self.assertIn("angle", c.browse(root + "/result"))
        self.assertEqual(c.browse(root + "/commands/detect"),
                         ["busy", "done", "error", "error-text", "execute", "patterns"])

    def test_gone_on_disconnect(self):
        self.provider.connected = False
        deadline = time.time() + 2
        while time.time() < deadline and self.clients[-1] is not None:
            time.sleep(0.02)
        self.assertIsNone(self.clients[-1])


class ClientHelpersTest(unittest.TestCase):
    def test_names(self):
        from app.datalayer_client import DataLayerError, normalize_result, type_name
        self.assertEqual(normalize_result("DL_INVALID_ADDRESS"), "INVALID_ADDRESS")          # gotchas #78
        self.assertEqual(normalize_result("sec_noSEC_NO_TOKEN_token"), "SEC_NO_TOKEN")
        self.assertEqual(DataLayerError("DL_TYPE_MISMATCH").result, "TYPE_MISMATCH")
        for variant_name, name in (("FLOAT32", "float32"), ("ARRAY_INT16", "array-of-int16"),
                                   ("ARRAY_OF_TIMESTAMP", "array-of-timestamp"), ("UNKNON", "unknown"),
                                   ("FLATBUFFERS", "flatbuffers")):
            self.assertEqual(type_name(variant_name), name)


class DownTimeLogTest(unittest.TestCase):
    """No ERROR in the Logbook while a missing Data Layer is expected (first start, state switch, gotchas #28)."""

    def test_levels(self):
        from app.datalayer_service import DownTimeLog
        now = [100.0]
        down = DownTimeLog(grace_s=60, repeat_s=600, clock=lambda: now[0])

        def levels(text):
            with self.assertLogs("datalayer", level="DEBUG") as logs:
                down.failed(text)
            return [r.levelname for r in logs.records]

        self.assertEqual(levels("start failed"), ["INFO"])            # right after the app start
        now[0] += 59
        self.assertEqual(levels("start failed"), ["INFO"])
        now[0] += 2
        self.assertEqual(levels("start failed"), ["ERROR"])           # lasts > 60 s
        now[0] += 5
        self.assertEqual(levels("start failed"), ["DEBUG"])           # not at every retry
        now[0] += 600
        self.assertEqual(levels("start failed"), ["ERROR"])           # again after 10 min
        with self.assertLogs("datalayer", level="INFO") as logs:
            down.up()
        self.assertIn("connected again", logs.output[0])
        now[0] += 1000
        down.down()                                                     # e.g. SERVICE <-> OPERATING
        now[0] += 10
        self.assertEqual(levels("start failed"), ["INFO"])


if __name__ == "__main__":
    unittest.main()
