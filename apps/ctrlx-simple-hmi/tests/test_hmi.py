"""The HMI's link to the PLC (app/hmi.py) and its web routes - with a fake PLC (tests/fake_plc.py), no ctrlX needed."""

import base64
import copy
import http.client
import json
import logging
import os
import tempfile
import time
import unittest

from app import auth, config
from app.datalayer_service import DataLayerService
from app.hmi import CONNECT_GRACE_S, HISTORY_S, MODES, RESET_HOLD_S, HmiError, HmiService
from app.settings_rules import RULES, validate_settings
from app.settings_store import SettingsStore, validate
from app.web_server import WebServer
from tests.fake_plc import ROOT, FakePlc, hmi_api

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS_FILE = os.path.join(HERE, "..", "defaults", "settings.json")
M, S = ROOT + "/Master/", ROOT + "/Slave/"


def defaults():
    with open(DEFAULTS_FILE, encoding="utf-8") as f:
        return json.load(f)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class HmiTestCase(unittest.TestCase):
    def setUp(self):
        self.wall, self.mono = Clock(), Clock()
        self.hmi = HmiService(defaults(), clock=self.wall, monotonic=self.mono)
        self.plc = FakePlc()
        self.hmi.attach(self.plc)

    def poll(self, n=1, step=0.1):
        for _ in range(n):
            self.wall.now += step
            self.mono.now += step
            self.hmi.poll_once()


class ReadTest(HmiTestCase):
    def test_values_and_points(self):
        self.plc.set(M + "Cmd/Mode", 6)
        self.plc.set(M + "Diag/Position", 12.5)
        self.plc.set(S + "Diag/Position", 25.0)
        self.plc.set(S + "Diag/Error", True)
        self.plc.set(S + "Diag/ErrorMsg", "AxIf Init: could not read cfg of vMaster")
        self.poll()
        snap = self.hmi.snapshot()
        self.assertTrue(snap["connected"])
        self.assertIsNone(snap["error"])
        master, slave = snap["axes"]["master"], snap["axes"]["slave"]
        self.assertEqual((master["values"]["mode"], master["values"]["velocity"], master["values"]["gearRatio"]), (6, 5.0, 2))
        self.assertEqual((slave["values"]["error"], slave["values"]["errorMsg"]), (True, "AxIf Init: could not read cfg of vMaster"))
        self.assertEqual((master["missing"], slave["missing"], master["resetHeld"]), ({}, {}, False))
        self.assertEqual(snap["samples"], {"t": [1000100], "master": [12.5], "slave": [25.0]})
        self.assertEqual(snap["seq"], 1)

    def test_only_new_points_after_since(self):
        self.poll(3)
        first = self.hmi.snapshot()
        self.assertEqual(len(first["samples"]["t"]), 3)
        self.plc.set(M + "Diag/Position", 1.23456789)
        self.poll()
        nxt = self.hmi.snapshot(first["seq"])
        self.assertEqual((nxt["samples"]["master"], nxt["restart"]), ([1.2346], False))   # 4 decimals
        self.assertEqual(self.hmi.snapshot(nxt["seq"])["samples"]["t"], [])

    def test_unknown_seq_sends_everything(self):
        """After an app restart the page's seq is ahead: all points, "restart" (the page drops its own)."""
        self.poll(2)
        snap = self.hmi.snapshot(999)
        self.assertEqual((len(snap["samples"]["t"]), snap["restart"]), (2, True))

    def test_history_is_ten_minutes(self):
        self.assertEqual(self.hmi._samples.maxlen, int(HISTORY_S / 0.1) + 1)
        self.poll(int(HISTORY_S / 0.1) + 50)
        snap = self.hmi.snapshot()
        self.assertEqual(len(snap["samples"]["t"]), int(HISTORY_S / 0.1) + 1)
        self.assertTrue(self.hmi.snapshot(5)["restart"], "points the page missed are gone: everything again")

    def test_missing_variables(self):
        self.poll(step=CONNECT_GRACE_S)                             # connected for a while: missing now is a WARNING
        del self.plc.vars[S + "Cmd/Mode"]
        del self.plc.vars[S + "Diag/Position"]
        with self.assertLogs("hmi", "INFO") as logs:
            self.poll()
        self.assertEqual(logs.output, ["WARNING:hmi:PLC variables below {} not readable (2 of 26): INVALID_ADDRESS: "
                                       "Slave/Cmd/Mode, Slave/Diag/Position".format(ROOT)], "one line, not one per variable")
        snap = self.hmi.snapshot()
        self.assertEqual(snap["axes"]["slave"]["missing"], {"mode": "INVALID_ADDRESS", "diagPosition": "INVALID_ADDRESS"})
        self.assertIsNone(snap["axes"]["slave"]["values"]["mode"])
        self.assertEqual(snap["samples"]["slave"], [0.0, None])       # a gap in the chart
        with self.assertNoLogs("hmi", "INFO"):
            self.poll(3)                                            # logged once, not at every read
        self.plc.vars[S + "Cmd/Mode"] = ["int16", 6]
        with self.assertLogs("hmi", "INFO") as logs:
            self.poll()
        self.assertEqual(logs.output, ["INFO:hmi:PLC variables below {} readable again (1 of 26): Slave/Cmd/Mode".format(ROOT)])

    def test_broker_going_down_is_a_failed_read(self):
        """X7 2026-12-01 (KNOWN-ISSUES 18, gotchas #118): no PLC program, then one bulk read while the broker went
        down - the first item CLIENT_NOT_CONNECTED, the others "OK" with an empty variant. Not "readable again"."""
        self.plc.vars = {}
        with self.assertLogs("hmi", "WARNING"):
            self.poll(step=CONNECT_GRACE_S)                         # missing a minute after connecting
        before = self.hmi.snapshot()
        self.plc.read_many = lambda addresses: [("CLIENT_NOT_CONNECTED", None, None)] + [
            ("OK", "unknown", None)] * (len(addresses) - 1)
        with self.assertNoLogs("hmi", "INFO"):
            self.poll()
        snap = self.hmi.snapshot()
        self.assertEqual((snap["connected"], snap["error"]), (False, "Data Layer read failed: CLIENT_NOT_CONNECTED"))
        self.assertEqual((snap["seq"], snap["axes"]), (before["seq"], before["axes"]), "values, missing and chart kept")
        self.plc.read_many = lambda addresses: [("OK", "unknown", None)] * len(addresses)
        with self.assertNoLogs("hmi", "INFO"):
            self.poll()
        self.assertEqual(self.hmi.snapshot()["error"], "Data Layer read failed: OK without a value")
        del self.plc.read_many                                       # the fake's own again: still missing, no line
        with self.assertNoLogs("hmi", "INFO"):
            self.poll()
        self.assertEqual((self.hmi.snapshot()["connected"], self.hmi.snapshot()["seq"]), (True, before["seq"] + 1))

    def restart_data_layer(self, symbols_back_after_s):
        """Data Layer restart as on the X3 (app install, SERVICE <-> OPERATING): connection lost, back without the
        PLC's symbols, which return ~15 s after the broker (gotchas #116). Returns the log lines."""
        self.poll(step=CONNECT_GRACE_S * 2)
        plc_vars, self.plc.vars = self.plc.vars, {}
        with self.assertLogs("hmi", "INFO") as logs:
            self.hmi.attach(None)
            self.poll(5)
            self.hmi.attach(self.plc)
            for _ in range(int(symbols_back_after_s / 0.1)):
                self.poll()
            self.plc.vars = plc_vars
            self.poll(5)
            logging.getLogger("hmi").info("end")                   # assertLogs needs one line at least
        return logs.output[:-1]

    def test_data_layer_restart_is_info(self):
        lines = self.restart_data_layer(15)
        self.assertEqual(lines, [
            "INFO:hmi:PLC variables below {} not readable yet, 0 s after connecting to the Data Layer (26 of 26): "
            "INVALID_ADDRESS: Master/Cmd/Reset, Master/Cmd/Mode, Master/Par/Position, Master/Par/Velocity and 22 more"
            .format(ROOT),
            "INFO:hmi:PLC variables below {} readable again (26 of 26): Master/Cmd/Reset, Master/Cmd/Mode, "
            "Master/Par/Position, Master/Par/Velocity and 22 more".format(ROOT)])
        self.assertEqual(self.hmi.snapshot()["axes"]["slave"]["missing"], {})

    def test_still_missing_after_connecting_is_a_warning(self):
        lines = self.restart_data_layer(CONNECT_GRACE_S + 10)
        self.assertEqual([line.split(":")[0] for line in lines], ["INFO", "WARNING", "INFO"], lines)
        self.assertIn("still not readable 60 s after connecting to the Data Layer (26 of 26): INVALID_ADDRESS: "
                      "Master/Cmd/Reset", lines[1])

    def test_mixed_results_in_one_line(self):
        self.poll(step=CONNECT_GRACE_S)
        del self.plc.vars[M + "Cmd/Reset"]
        self.plc.read_many = lambda addresses, read=self.plc.read_many: [
            ("TYPE_MISMATCH", None, None) if a == S + "Par/GearRatio" else answer
            for a, answer in zip(addresses, read(addresses))]
        with self.assertLogs("hmi", "WARNING") as logs:
            self.poll()
        self.assertEqual(logs.output, ["WARNING:hmi:PLC variables below {} not readable (2 of 26): INVALID_ADDRESS: "
                                       "Master/Cmd/Reset; TYPE_MISMATCH: Slave/Par/GearRatio".format(ROOT)])

    def test_no_data_layer(self):
        self.hmi.attach(None)
        self.poll()
        snap = self.hmi.snapshot()
        self.assertEqual((snap["connected"], snap["error"], snap["samples"]["t"]), (False, "no Data Layer connection", []))
        self.hmi.attach(self.plc)
        self.plc.bulk_error = "DL_COMM_TIMEOUT"
        self.poll()
        self.assertEqual(self.hmi.snapshot()["error"], "Data Layer read failed: COMM_TIMEOUT")

    def test_config_for_the_page(self):
        cfg = self.hmi.config()
        self.assertEqual(cfg["axes"]["master"]["positionLabel"], "Master.Diag.Position")
        self.assertEqual(cfg["axes"]["slave"]["paths"]["mode"], ROOT + "/Slave/Cmd/Mode")
        self.assertEqual(cfg["modes"][-1], {"name": "ModeFlexProfile", "value": 14})
        self.assertEqual([m["value"] for m in cfg["modes"]], [0, 1, 3, 4, 6, 10, 11, 14])
        self.assertEqual((cfg["flexProfile"], cfg["gearRatio"], cfg["camBuilderUrl"], cfg["sampleIntervalMs"]),
                         (14, {"min": 1, "max": 10}, "/cam-builder", 100))

    def test_settings_change_the_addresses(self):
        self.poll(2)
        settings = defaults()
        settings["plc"]["slaveAxis"] = "Slave2"
        self.hmi.on_settings_changed(settings)
        snap = self.hmi.snapshot()
        self.assertEqual(snap["samples"]["t"], [], "the chart shows another variable: old points gone")
        self.assertIsNone(snap["axes"]["master"]["values"]["mode"])
        with self.assertLogs("hmi", "WARNING"):
            self.poll(step=CONNECT_GRACE_S)                         # a wrong path, connected for a while: WARNING
        self.assertEqual(self.hmi.snapshot()["axes"]["slave"]["missing"]["mode"], "INVALID_ADDRESS")
        settings["plc"]["sampleIntervalMs"] = 200
        self.hmi.on_settings_changed(settings)
        self.assertEqual(self.hmi._samples.maxlen, int(HISTORY_S / 0.2) + 1)


class WriteTest(HmiTestCase):
    def test_exact_plc_types(self):
        self.poll()
        self.assertEqual(self.hmi.write("master", "mode", 14), 14)
        self.hmi.write("slave", "position", 90.5)
        self.hmi.write("slave", "velocity", 12)                       # a whole number into a REAL
        self.hmi.write("slave", "gearRatio", 3)
        self.assertEqual(self.plc.writes, [(M + "Cmd/Mode", "int16", 14), (S + "Par/Position", "float32", 90.5),
                                           (S + "Par/Velocity", "float32", 12.0), (S + "Par/GearRatio", "int32", 3)])
        self.assertEqual(self.hmi.snapshot()["axes"]["master"]["values"]["mode"], 14)   # shown before the next read

    def test_type_of_a_variable_not_read_yet(self):
        self.hmi.write("master", "velocity", 7.5)                     # no poll yet: read_typed asks the PLC
        self.assertEqual(self.plc.writes, [(M + "Par/Velocity", "float32", 7.5)])

    def test_only_the_listed_modes(self):
        self.poll()
        for bad in (2, 5, 14.5, True, "6", None):
            with self.assertRaises(HmiError) as ctx:
                self.hmi.write("master", "mode", bad)
            self.assertEqual(ctx.exception.status, 400, bad)
        for _, value in MODES:
            self.hmi.write("slave", "mode", value)
        self.assertEqual(len(self.plc.writes), len(MODES))

    def test_gear_ratio_range(self):
        self.poll()
        for bad in (0, 11, 2.5, float("nan")):
            with self.assertRaises(HmiError) as ctx:
                self.hmi.write("slave", "gearRatio", bad)
            self.assertEqual(ctx.exception.status, 400, bad)
        self.hmi.write("slave", "gearRatio", 10.0)
        self.assertEqual(self.plc.writes, [(S + "Par/GearRatio", "int32", 10)])

    def test_refused(self):
        self.poll()
        cases = [("other", "mode", 0, 404), ("master", "error", True, 404), ("master", "diagPosition", 1.0, 404),
                 ("master", "position", "1", 400), ("master", "position", float("inf"), 400),
                 ("master", "position", 1e39, 400)]                    # outside a REAL: checked before it is sent
        for axis, key, value, status in cases:
            with self.assertRaises(HmiError) as ctx:
                self.hmi.write(axis, key, value)
            self.assertEqual(ctx.exception.status, status, (axis, key, value))
        self.plc.refuse = "PERMISSION_DENIED"
        with self.assertRaises(HmiError) as ctx:
            self.hmi.write("master", "position", 1.0)
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("PERMISSION_DENIED", str(ctx.exception))
        self.hmi.attach(None)
        with self.assertRaises(HmiError) as ctx:
            self.hmi.write("master", "position", 1.0)
        self.assertEqual(ctx.exception.status, 503)
        self.assertEqual(self.plc.writes, [])

    def test_type_changed_in_the_plc(self):
        """The PLC refuses another type (TYPE_MISMATCH -> 409); the next read learns the new type."""
        self.poll()
        self.plc.vars[M + "Par/Position"][0] = "float64"               # e.g. REAL -> LREAL in a new PLC program
        with self.assertRaises(HmiError) as ctx:
            self.hmi.write("master", "position", 1.0)
        self.assertEqual(ctx.exception.status, 409)
        self.poll()
        self.hmi.write("master", "position", 1.0)
        self.assertEqual(self.plc.writes, [(M + "Par/Position", "float64", 1.0)])


class ResetTest(HmiTestCase):
    """Momentary Reset (user's choice 2026-11-16): TRUE while held; FALSE when the page stops repeating the press."""

    def reset_writes(self):
        return [w[2] for w in self.plc.writes if w[0].endswith("/Cmd/Reset")]

    def test_held_and_released(self):
        self.poll()
        self.hmi.write("master", "reset", True)
        self.assertTrue(self.plc.get(M + "Cmd/Reset"))
        self.assertTrue(self.hmi.snapshot()["axes"]["master"]["resetHeld"])
        for _ in range(5):                                             # the page repeats it every 0.5 s
            self.poll(5)
            self.hmi.write("master", "reset", True)
        self.assertEqual(self.reset_writes(), [True], "repeats keep it held, they don't write again")
        self.hmi.write("master", "reset", False)
        self.assertEqual(self.reset_writes(), [True, False])
        self.assertFalse(self.hmi.snapshot()["axes"]["master"]["resetHeld"])

    def test_released_when_the_page_is_gone(self):
        self.hmi.write("slave", "reset", True)
        self.poll(int(RESET_HOLD_S / 0.1) - 2)
        self.assertTrue(self.plc.get(S + "Cmd/Reset"), "still held within the hold time")
        with self.assertLogs("hmi", "WARNING"):
            self.poll(4)
        self.assertEqual(self.reset_writes(), [True, False])
        self.assertFalse(self.plc.get(S + "Cmd/Reset"))

    def test_stop_and_settings_release_it(self):
        self.hmi.write("master", "reset", True)
        self.hmi.stop()
        self.assertEqual(self.reset_writes(), [True, False])
        self.hmi.write("master", "reset", True)
        settings = defaults()
        settings["plc"]["masterAxis"] = "Other"
        self.hmi.on_settings_changed(settings)
        self.assertEqual(self.reset_writes(), [True, False, True, False])
        self.assertFalse(self.plc.get(M + "Cmd/Reset"), "released on the old address")

    def test_failed_press_is_not_held(self):
        self.plc.refuse = "PERMISSION_DENIED"
        with self.assertRaises(HmiError):
            self.hmi.write("master", "reset", True)
        self.assertFalse(self.hmi.snapshot()["axes"]["master"]["resetHeld"])
        with self.assertRaises(HmiError) as ctx:
            self.hmi.write("master", "reset", 1)
        self.assertEqual(ctx.exception.status, 400)


class SettingsRulesTest(unittest.TestCase):
    def test_defaults_are_valid(self):
        d = defaults()
        self.assertEqual(validate(d, d, RULES, validate_settings)[1], [])

    def test_paths_cam_page_and_gear_range(self):
        d = defaults()
        bad = copy.deepcopy(d)
        bad["plc"]["root"] = "plc//app"
        bad["variables"]["mode"] = "Cmd/Mode "
        bad["hmi"]["camBuilderUrl"] = "//other.site/cam"
        bad["hmi"]["gearRatioMin"] = 20
        _, errors = validate(bad, d, RULES, validate_settings)
        fields = sorted(e.split(":")[0] for e in errors)
        self.assertEqual(fields, ["hmi.camBuilderUrl", "hmi.gearRatioMax", "plc.root", "variables.mode"])
        for url in ("https://other.site/", "javascript:alert(1)", "cam-builder", "/cam builder", '/x"'):
            ok = copy.deepcopy(d)
            ok["hmi"]["camBuilderUrl"] = url
            self.assertTrue(validate(ok, d, RULES, validate_settings)[1], url)
        for url in ("/cam-builder", "/cam-builder/", "/cam-builder/?axis=slave#edit"):
            ok = copy.deepcopy(d)
            ok["hmi"]["camBuilderUrl"] = url
            self.assertEqual(validate(ok, d, RULES, validate_settings)[1], [], url)


def make_token(scopes):
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    return "{}.{}.sig".format(b64({"alg": "none"}), b64({"scope": scopes, "exp": time.time() + 3600}))


class HmiRoutesTest(unittest.TestCase):
    """GET /hmi for every role (and the anonymous view), PUT /hmi/<axis>/<value> for operate."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        active = os.path.join(cls.tmp.name, "activeConfiguration")
        os.makedirs(active)
        cls.store = SettingsStore(os.path.join(active, config.SNAP_NAME, "settings.json"), DEFAULTS_FILE, active,
                                  RULES, validator=validate_settings)
        cls.store.load_from_disk(create_if_missing=True)
        cls.plc = FakePlc()
        cls.api = hmi_api(cls.store, os.path.join(active, config.SNAP_NAME), cls.plc)
        cls.hmi = cls.api.hmi
        cls.dl = DataLayerService(cls.store.get(), "test")
        cls._port = config.DEV_HTTP_PORT
        config.DEV_HTTP_PORT = 0
        cls.web = WebServer(cls.store, cls.dl, cls.api)
        cls.web.start()
        cls.port = cls.web._server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.web.stop()
        config.DEV_HTTP_PORT = cls._port
        cls.tmp.cleanup()

    def req(self, method, path, body=None, scope=config.SCOPE_CONFIGURE):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Authorization": "Bearer " + make_token([scope])} if scope else {}
        conn.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        return res.status, (json.loads(raw) if raw else None)

    def test_read_for_every_role(self):
        self.hmi.poll_once()
        for scope in (config.SCOPE_VIEW, config.SCOPE_OPERATE, config.SCOPE_CONFIGURE):
            status, body = self.req("GET", config.API_PREFIX + "/hmi?config=1", scope=scope)
            self.assertEqual(status, 200, scope)
            self.assertEqual(body["config"]["axes"]["slave"]["positionLabel"], "Slave.Diag.Position")
            self.assertIn("mode", body["axes"]["master"]["values"])
        status, body = self.req("GET", config.API_PREFIX + "/hmi?since=1")
        self.assertEqual(status, 200)
        self.assertNotIn("config", body)
        status, body = self.req("GET", config.API_PREFIX + "/hmi?points=0&config=1")        # the widget
        self.assertEqual((status, body["samples"]["t"], body["config"]["modes"][0]["name"]), (200, [], "ModeAB"))
        self.assertEqual(self.req("GET", config.API_PREFIX + "/hmi?since=x")[0], 400)
        self.assertEqual(self.req("GET", config.API_PREFIX + "/hmi", scope=None)[0], 401)

    def test_write_needs_operate(self):
        path = config.API_PREFIX + "/hmi/slave/gearRatio"
        status, _ = self.req("PUT", path, {"value": 4}, scope=config.SCOPE_VIEW)
        self.assertEqual(status, 403)
        status, body = self.req("PUT", path, {"value": 4}, scope=config.SCOPE_OPERATE)
        self.assertEqual((status, body), (200, {"axis": "slave", "name": "gearRatio", "value": 4}))
        self.assertEqual(self.plc.get(S + "Par/GearRatio"), 4)
        status, body = self.req("PUT", path, {"value": 99}, scope=config.SCOPE_OPERATE)
        self.assertEqual(status, 400)
        self.assertIn("outside 1..10", body["detail"])
        self.assertEqual(self.req("PUT", path, [4], scope=config.SCOPE_OPERATE)[0], 400)
        self.assertEqual(self.req("PUT", config.API_PREFIX + "/hmi/slave", {"value": 4})[0], 404)
        self.assertEqual(self.req("PUT", config.API_PREFIX + "/hmi/slave/mode/x", {"value": 4})[0], 404)
        status, _ = self.req("PUT", config.API_PREFIX + "/hmi/master/reset", {"value": True}, scope=config.SCOPE_OPERATE)
        self.assertEqual(status, 200)
        self.req("PUT", config.API_PREFIX + "/hmi/master/reset", {"value": False}, scope=config.SCOPE_OPERATE)
        self.assertFalse(self.plc.get(M + "Cmd/Reset"))

    def test_recipes_over_http(self):
        """The recipe routes through the real web server: JSON, the CSV download (file name) and the CSV upload as a
        raw body (Kit.upload; the local UI check can't send one through page.route), the roles."""
        api = config.API_PREFIX
        status, recipe = self.req("POST", api + "/recipes", {"name": "HTTP", "values": {
            "master": {"acceleration": 1, "position": 2, "velocity": 3},
            "slave": {"acceleration": 4, "gearRatio": 5, "position": 6, "velocity": 7}}})
        self.assertEqual(status, 201)
        self.assertEqual(self.req("POST", api + "/recipes", {"name": "x", "values": {}}, scope=config.SCOPE_OPERATE)[0], 403)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", api + "/recipes/export", headers={"Authorization": "Bearer " + make_token([config.SCOPE_VIEW])})
        res = conn.getresponse()
        csv_raw = res.read()
        conn.close()
        self.assertEqual((res.status, res.getheader("Content-Type")), (200, "text/csv; charset=utf-8"))
        self.assertIn('filename="recipes.csv"', res.getheader("Content-Disposition"))
        self.assertIn(b"HTTP,1,2,3,4,5,6,7", csv_raw)
        upload = csv_raw.replace(b"HTTP,", b"Uploaded,")
        for scope, want in ((config.SCOPE_OPERATE, 403), (config.SCOPE_CONFIGURE, 200)):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            conn.request("PUT", api + "/recipes/import", body=upload, headers={
                "Authorization": "Bearer " + make_token([scope]), "Content-Type": "text/csv"})
            res = conn.getresponse()
            body = json.loads(res.read())
            conn.close()
            self.assertEqual(res.status, want, body)
        self.assertEqual(body["imported"], 1)
        status, body = self.req("GET", api + "/recipes", scope=config.SCOPE_VIEW)
        self.assertEqual([r["name"] for r in body["recipes"]], ["Uploaded"])
        self.assertEqual(self.req("POST", api + "/recipes/{}/apply".format(body["recipes"][0]["id"]),
                                  scope=config.SCOPE_OPERATE)[0], 200)
        self.assertEqual(self.plc.get(S + "Par/GearRatio"), 5)
        self.assertEqual(self.req("DELETE", api + "/recipes/{}".format(body["recipes"][0]["id"]))[0], 204)
        self.assertEqual(self.req("GET", api + "/alarms", scope=config.SCOPE_VIEW)[0], 200)
        self.assertEqual(self.req("GET", api + "/media", scope=config.SCOPE_VIEW)[0], 200)

    def test_gear_range_from_the_settings(self):
        status, _ = self.req("PUT", config.API_PREFIX + "/settings", {"hmi": {"gearRatioMin": -5, "gearRatioMax": 50}})
        self.assertEqual(status, 200)
        try:
            self.assertEqual(self.req("PUT", config.API_PREFIX + "/hmi/slave/gearRatio", {"value": 50})[0], 200)
            status, body = self.req("GET", config.API_PREFIX + "/hmi?config=1", scope=config.SCOPE_VIEW)
            self.assertEqual(body["config"]["gearRatio"], {"min": -5, "max": 50})
            status, body = self.req("PUT", config.API_PREFIX + "/settings", {"hmi": {"gearRatioMin": 60}})
            self.assertEqual(status, 400)
            self.assertTrue(any(e.startswith("hmi.gearRatioMax") for e in body["errors"]))
        finally:
            self.req("POST", config.API_PREFIX + "/settings/reset")

    def test_anonymous_view_reads_but_never_writes(self):
        public = config.PUBLIC_PREFIX
        self.assertEqual(self.req("GET", public + "/hmi", scope=None)[0], 404)          # off (the default)
        self.store.update({"access": {"anonymousView": True}})
        try:
            status, body = self.req("GET", public + "/hmi?config=1", scope=None)
            self.assertEqual((status, body["config"]["flexProfile"]), (200, 14))
            before = list(self.plc.writes)
            for scope in (None, config.SCOPE_ADMIN):                                     # a made-up token counts nowhere
                self.assertEqual(self.req("PUT", public + "/hmi/master/mode", {"value": 1}, scope=scope)[0], 404)
            self.assertEqual(self.plc.writes, before)
        finally:
            self.store.update({"access": {"anonymousView": False}})

    def test_roles_match_the_page(self):
        """view: GET /hmi; operate: + PUT /hmi (auth.py's roles)."""
        for scope, role in ((config.SCOPE_VIEW, auth.VIEW), (config.SCOPE_OPERATE, auth.OPERATE)):
            status, _ = self.req("PUT", config.API_PREFIX + "/hmi/master/velocity", {"value": 5}, scope=scope)
            self.assertEqual(status == 200, role == auth.OPERATE, role)


if __name__ == "__main__":
    unittest.main()
