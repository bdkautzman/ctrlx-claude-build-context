"""Alarms (app/alarms.py): two per axis - the axis error (needs an acknowledgement) and the velocity warning - fed by
the HMI's reads of the fake PLC, and their routes (app/hmi_api.py) with the roles."""

import json
import os
import tempfile
import unittest

from app import auth
from app.alarms import AlarmError, AlarmService
from app.hmi import HmiService
from tests.fake_plc import ROOT, FakePlc, hmi_api

HERE = os.path.dirname(os.path.abspath(__file__))
M, S = ROOT + "/Master/", ROOT + "/Slave/"


def defaults():
    with open(os.path.join(HERE, "..", "defaults", "settings.json"), encoding="utf-8") as f:
        return json.load(f)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class AlarmTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.alarms = AlarmService(defaults(), clock=self.clock)
        self.plc = FakePlc()
        self.hmi = HmiService(defaults(), clock=self.clock, monotonic=self.clock, on_read=self.alarms.update)
        self.hmi.attach(self.plc)

    def read(self, seconds=1.0):
        self.clock.now += seconds
        self.hmi.poll_once()

    def listed(self):
        return {a["id"]: a for a in self.alarms.snapshot()["alarms"]}

    def test_axis_error_needs_an_acknowledgement(self):
        self.read()
        self.assertEqual(self.listed(), {})
        self.plc.set(M + "Diag/Error", True)
        self.plc.set(M + "Diag/ErrorNum", "090F0053")
        self.plc.set(M + "Diag/ErrorMsg", "AxIf Init: could not read cfg of vMaster")
        with self.assertLogs("alarms", "ERROR") as logs:
            self.read()
        self.assertEqual(logs.output, ["ERROR:alarms:Alarm 1: Master axis error: 090F0053 · AxIf Init: could not read cfg "
                                       "of vMaster"], "an alarm level in the Logbook")
        alarm = self.listed()[1]
        self.assertEqual((alarm["level"], alarm["group"], alarm["active"], alarm["needsAck"], alarm["comes"]),
                         ("error", "Master", True, True, 1002000))
        self.plc.set(M + "Diag/Error", False)
        self.read()
        alarm = self.listed()[1]
        self.assertEqual((alarm["active"], alarm["goes"], alarm["needsAck"]), (False, 1003000, True),
                         "gone, but stays until acknowledged")
        self.assertEqual(self.alarms.acknowledge(1, "kit-operate"), 1)
        self.assertEqual(self.listed(), {}, "gone and acknowledged: out of the list")

    def test_acknowledged_while_active_stays_until_gone(self):
        self.plc.set(S + "Diag/Error", True)
        self.read()
        self.alarms.acknowledge(3, "kit-operate")
        alarm = self.listed()[3]
        self.assertEqual((alarm["acknowledged"], alarm["acknowledgedBy"], alarm["needsAck"]), (True, "kit-operate", False))
        self.read()
        self.assertIn(3, self.listed())
        self.plc.set(S + "Diag/Error", False)
        self.read()
        self.assertEqual(self.listed(), {})

    def test_error_comes_again_before_the_acknowledgement(self):
        self.plc.set(M + "Diag/Error", True)
        self.read()
        self.plc.set(M + "Diag/Error", False)
        self.read()
        self.plc.set(M + "Diag/Error", True)
        self.read()
        alarm = self.listed()[1]
        self.assertEqual((alarm["active"], alarm["count"], alarm["firstComes"], alarm["comes"], alarm["goes"]),
                         (True, 2, 1001000, 1003000, None))

    def test_velocity_warning_without_acknowledgement(self):
        self.plc.set(S + "Par/Velocity", 100.0)
        self.read()
        self.assertEqual(self.listed(), {}, "100 is not above 100")
        self.plc.set(S + "Par/Velocity", 150.0)
        with self.assertLogs("alarms", "WARNING") as logs:
            self.read()
        self.assertEqual(logs.output, ["WARNING:alarms:Alarm 4: Slave velocity setpoint 150 rpm is above 100 rpm"])
        alarm = self.listed()[4]
        self.assertEqual((alarm["level"], alarm["needsAck"], alarm["info"]["velocity"]), ("warning", False, 150.0))
        with self.assertRaises(AlarmError) as ctx:
            self.alarms.acknowledge(4)
        self.assertEqual(ctx.exception.status, 409)
        self.plc.set(S + "Par/Velocity", 50.0)
        self.read()
        self.assertEqual(self.listed(), {}, "a warning leaves the list when it is gone")

    def test_limit_from_the_settings(self):
        self.plc.set(M + "Par/Velocity", 60.0)
        settings = defaults()
        settings["alarms"]["velocityWarning"] = 50.0
        self.alarms.on_settings_changed(settings)
        self.read()
        self.assertIn("above 50 rpm", self.listed()[2]["text"])

    def test_unreadable_variables_change_nothing(self):
        self.plc.set(M + "Diag/Error", True)
        self.read()
        del self.plc.vars[M + "Diag/Error"]
        self.read()
        self.assertTrue(self.listed()[1]["active"], "no value: neither come nor go")

    def test_acknowledge_all_and_counts(self):
        self.plc.set(M + "Diag/Error", True)
        self.plc.set(S + "Diag/Error", True)
        self.plc.set(M + "Par/Velocity", 120.0)
        self.read()
        snap = self.alarms.snapshot()
        self.assertEqual((snap["counts"], snap["unacknowledged"], snap["active"]),
                         ({"error": 2, "warning": 1, "notification": 0}, 2, 3))
        self.plc.set(S + "Diag/Error", False)
        self.read()
        self.assertEqual(self.alarms.acknowledge(None, "kit-operate"), 2)
        self.assertEqual(sorted(self.listed()), [1, 2], "the gone error left, the active one and the warning stay")
        self.assertEqual(self.alarms.acknowledge(None), 0)
        with self.assertRaises(AlarmError) as ctx:
            self.alarms.acknowledge(3)
        self.assertEqual(ctx.exception.status, 404)

    def test_seq_changes_only_with_the_list(self):
        self.read()
        seq = self.alarms.summary()["seq"]
        self.read()
        self.assertEqual(self.alarms.summary()["seq"], seq)
        self.plc.set(M + "Par/Velocity", 120.0)
        self.read()
        self.assertGreater(self.alarms.summary()["seq"], seq)


class AlarmRoutesTest(unittest.TestCase):
    """HmiApi.handle as the web server calls it; require() checks the role like Handler._require."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.plc = FakePlc()
        self.api = hmi_api(defaults(), self.tmp.name, self.plc)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, method, route, role=auth.CONFIGURE, body=None):
        order = [auth.VIEW, auth.OPERATE, auth.CONFIGURE]

        def require(needed):
            if order.index(role) < order.index(needed):
                raise auth.AuthError(403, "Forbidden")
        try:
            answer = self.api.handle(method, route, {}, lambda: b"", lambda: body, "kit-" + role, require)
        except auth.AuthError as exc:
            return exc.status, None
        return answer.status, answer.body

    def test_list_ack_and_roles(self):
        self.plc.set(M + "Diag/Error", True)
        self.api.hmi.poll_once()
        status, body = self.call("GET", "/alarms", auth.VIEW)
        self.assertEqual((status, [a["id"] for a in body["alarms"]]), (200, [1]))
        status, body = self.call("GET", "/hmi", auth.VIEW)
        self.assertEqual(body["alarms"]["unacknowledged"], 1, "the tab's badge comes with the HMI values")
        self.assertEqual(self.call("POST", "/alarms/1/acknowledge", auth.VIEW)[0], 403)
        status, body = self.call("POST", "/alarms/1/acknowledge", auth.OPERATE)
        self.assertEqual((status, body), (200, {"acknowledged": 1}))
        self.assertEqual(self.call("POST", "/alarms/1/acknowledge", auth.OPERATE)[0], 409)
        self.assertEqual(self.call("POST", "/alarms/7/acknowledge", auth.OPERATE)[0], 404)
        self.assertEqual(self.call("POST", "/alarms/x/acknowledge", auth.OPERATE)[0], 404)
        self.assertEqual(self.call("POST", "/alarms/acknowledge", auth.OPERATE), (200, {"acknowledged": 0}))
        self.assertEqual(self.call("POST", "/alarms/acknowledge", auth.VIEW)[0], 403)


if __name__ == "__main__":
    unittest.main()
