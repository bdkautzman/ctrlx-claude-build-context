"""Unit tests that run on any PC (no ctrlX, no ctrlxdatalayer):  python3 -m unittest discover -s tests"""

import json
import os
import tempfile
import time
import unittest
from unittest import mock

from app import appdata_commands
from app.settings_rules import RULES
from app.settings_store import (LOAD_QUERY_TIMEOUT_S, SECRET_MASK, SettingsError, SettingsStore, redact,
                                restore_secrets, validate)

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS_FILE = os.path.join(HERE, "..", "defaults", "settings.json")


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_defaults():
    with open(DEFAULTS_FILE, encoding="utf-8") as f:
        return json.load(f)


class ValidateTest(unittest.TestCase):
    def test_defaults_are_valid(self):
        defaults = load_defaults()
        normalized, errors = validate(defaults, defaults, RULES)
        self.assertEqual(errors, [])

    def test_every_rule_points_to_an_existing_setting(self):
        defaults = load_defaults()
        for dotted in RULES:
            node = defaults
            for part in dotted.split("."):
                self.assertIn(part, node, "rule {} has no default".format(dotted))
                node = node[part]

    def test_missing_keys_filled_unknown_kept(self):
        defaults = load_defaults()
        normalized, errors = validate({"general": {"logLevel": "DEBUG"}, "future": 1}, defaults, RULES)
        self.assertEqual(errors, [])
        self.assertEqual(normalized["general"]["logLevel"], "DEBUG")
        self.assertEqual(normalized["general"]["heartbeatIntervalMs"], defaults["general"]["heartbeatIntervalMs"])
        self.assertEqual(normalized["future"], 1)

    def test_type_and_rule_errors(self):
        defaults = load_defaults()
        _, errors = validate({"general": {"logLevel": "LOUD", "heartbeatIntervalMs": True}}, defaults, RULES)
        self.assertTrue(any(e.startswith("general.logLevel") for e in errors))
        self.assertTrue(any(e.startswith("general.heartbeatIntervalMs") for e in errors))

    def test_style_colors(self):
        defaults = load_defaults()
        normalized, errors = validate({"general": {"logLevel": "INFO"}}, defaults, RULES)   # saved before "style"
        self.assertEqual((errors, normalized["style"]), ([], defaults["style"]))
        _, errors = validate({"style": {"accent": "#12345", "panel": "red", "textDark": "#A0b1C2"}}, defaults, RULES)
        self.assertEqual(sorted(e.split(":")[0] for e in errors), ["style.accent", "style.panel"])
        colors = [path for path, rule in RULES.items() if rule.get("format") == "color"]
        self.assertEqual(sorted(colors), sorted("style." + key for key in defaults["style"]))

    def test_int_accepted_for_float(self):
        defaults = load_defaults()
        normalized, errors = validate({"camera": {"exposureUs": 3000}}, defaults, RULES)
        self.assertEqual(errors, [])
        self.assertIsInstance(normalized["camera"]["exposureUs"], float)

    def test_root_must_be_object(self):
        _, errors = validate([1, 2], load_defaults(), RULES)
        self.assertTrue(errors)


class AppRulesTest(unittest.TestCase):
    def test_app_rules(self):
        from app.settings_rules import validate_settings
        defaults = load_defaults()
        for changes, path in (({"detection": {"patterns": [1, 1]}}, "detection.patterns"),
                              ({"detection": {"patterns": [0]}}, "detection.patterns"),
                              ({"detection": {"patterns": [10000]}}, "detection.patterns"),
                              ({"detection": {"patterns": list(range(1, 34))}}, "detection.patterns"),
                              ({"detection": {"maxResults": 0}}, "detection.maxResults"),
                              ({"detection": {"order": "random"}}, "detection.order"),
                              ({"storage": {"target": "medium", "medium": ""}}, "storage.medium"),
                              ({"storage": {"medium": "../etc"}}, "storage.medium"),
                              ({"camera": {"address": "1.2.3.4; rm"}}, "camera.address"),
                              ({"camera": {"pixelFormat": "Mono12"}}, "camera.pixelFormat"),
                              ({"simulation": {"shapes": 21}}, "simulation.shapes"),
                              ({"simulation": {"source": "video"}}, "simulation.source")):
            _, errors = validate(changes, defaults, RULES, validator=validate_settings)
            self.assertTrue(any(e.startswith(path) for e in errors), (changes, errors))
        normalized, errors = validate({"storage": {"target": "medium", "medium": "sda1"},
                                       "detection": {"patterns": [3, 1], "order": "x"}},
                                      defaults, RULES, validator=validate_settings)
        self.assertEqual(errors, [])
        self.assertEqual(normalized["detection"]["patterns"], [3, 1])

    def test_defaults(self):
        """New installs: the GigE camera without an address yet, Mono8, automatic packet delay, all patterns."""
        defaults = load_defaults()
        self.assertEqual((defaults["camera"]["source"], defaults["camera"]["address"]), ("gige", ""))
        self.assertEqual(defaults["camera"]["pixelFormat"], "Mono8")
        self.assertEqual(defaults["camera"]["packetDelayUs"], -2.0)
        self.assertEqual(defaults["detection"]["patterns"], [])
        self.assertEqual(defaults["storage"]["target"], "ram")
        self.assertEqual(validate(defaults, defaults, RULES)[1], [])

    def test_packet_delay_and_interval(self):
        from app.settings_rules import validate_settings
        defaults = load_defaults()
        for delay in (-2, -1, 0, 40.0):
            _, errors = validate({"camera": {"packetDelayUs": delay}}, defaults, RULES, validator=validate_settings)
            self.assertEqual(errors, [], delay)
        for delay in (-1.5, -0.5, -3):
            _, errors = validate({"camera": {"packetDelayUs": delay}}, defaults, RULES, validator=validate_settings)
            self.assertTrue(any(e.startswith("camera.packetDelayUs") for e in errors), delay)
        _, errors = validate({"continuous": {"intervalMs": 10}}, defaults, RULES, validator=validate_settings)
        self.assertEqual(errors, [])
        _, errors = validate({"continuous": {"intervalMs": 9}}, defaults, RULES, validator=validate_settings)
        self.assertTrue(errors)

    def test_pattern_choice_is_hidden_in_the_drawer(self):
        """detection.patterns is set on the Patterns page (check boxes), not as a field of the settings drawer."""
        self.assertTrue(RULES["detection.patterns"].get("hidden"))


class ItemsPatternSecretRulesTest(unittest.TestCase):
    """Generic rule keys (used e.g. by apps/ctrlx-core-connector for its list of connections)."""
    DEFAULTS = {"token": "", "peers": []}
    RULES = {
        "token": {"secret": True},
        "peers": {"maxItems": 2, "unique": "name", "items": {
            "template": {"name": "", "port": 443, "password": ""},
            "rules": {"name": {"pattern": r"[a-z]+"}, "port": {"min": 1, "max": 65535},
                      "password": {"secret": True, "minLength": 1}}}},
    }

    def test_items_pattern_unique_max(self):
        ok, errors = validate({"peers": [{"name": "a", "password": "x"}]}, self.DEFAULTS, self.RULES)
        self.assertEqual(errors, [])
        self.assertEqual(ok["peers"][0]["port"], 443)  # filled from the item template
        _, errors = validate({"peers": [{"name": "A1", "password": "x", "port": 0}, {"name": "A1"}, {"name": "c"}]},
                             self.DEFAULTS, self.RULES)
        for expected in ("peers: at most 2 entries", "peers[0].name: invalid format", "peers[0].port: must be >= 1",
                         "peers[1].name: duplicate value 'A1'", "peers[1].password: must have at least 1 characters"):
            self.assertIn(expected, errors)

    def test_min_items_and_item_pattern(self):
        defaults = {"tags": ["a"]}
        rules = {"tags": {"minItems": 1, "itemPattern": r"[a-z]+"}}
        self.assertEqual(validate({"tags": ["x", "yz"]}, defaults, rules)[1], [])
        _, errors = validate({"tags": []}, defaults, rules)
        self.assertIn("tags: at least 1 entries", errors)
        _, errors = validate({"tags": ["ok", "No!", 3]}, defaults, rules)
        self.assertEqual(errors, ["tags[1]: invalid format", "tags[2]: invalid format"])

    def test_validator_hook_always_runs(self):
        # an app-level check (e.g. "host list must parse") runs together with the rule checks,
        # so the user sees every problem after one save
        def no_admin(settings):
            return ["peers[{}].name: reserved".format(i) for i, p in enumerate(settings["peers"]) if p["name"] == "admin"]
        _, errors = validate({"peers": [{"name": "admin", "password": "x"}, {"name": "B"}]},
                             self.DEFAULTS, self.RULES, no_admin)
        self.assertIn("peers[0].name: reserved", errors)
        self.assertIn("peers[1].name: invalid format", errors)

    def test_secrets_masked_and_restored(self):
        current = {"token": "t0p", "peers": [{"name": "a", "port": 443, "password": "pa"}]}
        shown = redact(current, self.RULES)
        self.assertEqual((shown["token"], shown["peers"][0]["password"]), (SECRET_MASK, SECRET_MASK))
        back = restore_secrets(shown, current, self.RULES)
        self.assertEqual((back["token"], back["peers"][0]["password"]), ("t0p", "pa"))
        fresh = restore_secrets({"peers": [{"name": "new", "password": SECRET_MASK}]}, current, self.RULES)
        self.assertEqual(fresh["peers"][0]["password"], "")  # never store the mask itself


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.active = os.path.join(self.tmp.name, "solutions", "activeConfiguration")
        self.file = os.path.join(self.active, "my-app", "settings.json")

    def tearDown(self):
        self.tmp.cleanup()

    def store(self):
        return SettingsStore(self.file, DEFAULTS_FILE, self.active, RULES)

    def test_no_storage_runs_with_defaults(self):
        store = self.store()
        self.assertFalse(store.load_from_disk(create_if_missing=True))
        self.assertEqual(store.get(), load_defaults())
        self.assertFalse(os.path.exists(self.file))

    def test_creates_file_and_update_persists(self):
        os.makedirs(self.active)
        store = self.store()
        self.assertTrue(store.load_from_disk(create_if_missing=True))
        self.assertTrue(os.path.isfile(self.file))
        seen = []
        store.add_listener(seen.append)
        store.update({"general": {"logLevel": "DEBUG", "heartbeatIntervalMs": 250}})
        with open(self.file, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["general"]["heartbeatIntervalMs"], 250)
        self.assertEqual(seen[-1]["general"]["logLevel"], "DEBUG")
        self.assertFalse(os.path.exists(self.file + ".tmp"))
        self.assertEqual(os.stat(self.file).st_mode & 0o777, 0o600)

    def test_invalid_update_rejected_and_not_written(self):
        os.makedirs(self.active)
        store = self.store()
        store.load_from_disk(create_if_missing=True)
        before = read_text(self.file)
        with self.assertRaises(SettingsError):
            store.update({"general": {"heartbeatIntervalMs": 1}})
        self.assertEqual(read_text(self.file), before)

    def test_external_change_is_picked_up_and_invalid_ignored(self):
        os.makedirs(os.path.dirname(self.file))
        store = self.store()
        store.load_from_disk(create_if_missing=True)
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"general": {"logLevel": "WARNING"}}, f)
        os.utime(self.file, ns=(1, 1))  # force a different mtime
        store.poll_external_change()
        self.assertEqual(store.get()["general"]["logLevel"], "WARNING")
        with open(self.file, "w", encoding="utf-8") as f:
            f.write("{broken")
        os.utime(self.file, ns=(2, 2))
        store.poll_external_change()  # logged, ignored
        self.assertEqual(store.get()["general"]["logLevel"], "WARNING")
        self.assertIn("cannot read", store.status()["error"])

    def test_solutions_load_cycle(self):
        os.makedirs(os.path.dirname(self.file))
        store = self.store()
        store.load_from_disk(create_if_missing=True)
        store.update({"camera": {"address": "10.1.1.1"}})

        def call(phase, kind="load"):
            body = json.dumps({"configurationPath": "x", "id": "op1", "phase": phase}).encode()
            fn = appdata_commands.handle_load if kind == "load" else appdata_commands.handle_save
            return fn(body, store)

        self.assertEqual(call("query")[0], 204)
        self.assertEqual(call("prepare")[0], 204)
        # Solutions copies the archived configuration (copyOnLoad) ...
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"camera": {"address": "10.2.2.2"}}, f)
        store.poll_external_change()  # paused during load: must not apply yet
        self.assertEqual(store.get()["camera"]["address"], "10.1.1.1")
        self.assertEqual(call("load")[0], 204)
        self.assertEqual(store.get()["camera"]["address"], "10.2.2.2")
        self.assertEqual(call("validate")[0], 204)
        self.assertEqual(call("activate")[0], 204)
        self.assertEqual(call("save", kind="save")[0], 204)
        self.assertEqual(call("some-future-phase")[0], 204)

    def test_refused_query_pauses_polling_only_briefly(self):
        # Seen on ctrlX OS 4.6: when another app refuses the load in "query", Solutions cancels the
        # operation without sending "abort" - polling must resume after LOAD_QUERY_TIMEOUT_S.
        os.makedirs(os.path.dirname(self.file))
        store = self.store()
        store.load_from_disk(create_if_missing=True)
        appdata_commands.handle_load(b'{"phase":"query","id":"q1"}', store)
        self.assertTrue(store._load_in_progress())
        now = time.monotonic()
        with mock.patch("app.settings_store.time.monotonic", return_value=now + LOAD_QUERY_TIMEOUT_S + 1):
            self.assertFalse(store._load_in_progress())
        # a load that goes ahead extends the pause to the full timeout
        appdata_commands.handle_load(b'{"phase":"query","id":"q2"}', store)
        appdata_commands.handle_load(b'{"phase":"prepare","id":"q2"}', store)
        with mock.patch("app.settings_store.time.monotonic", return_value=now + LOAD_QUERY_TIMEOUT_S + 1):
            self.assertTrue(store._load_in_progress())

    def test_load_without_data_resets_to_defaults(self):
        os.makedirs(os.path.dirname(self.file))
        store = self.store()
        store.load_from_disk(create_if_missing=True)
        store.update({"camera": {"address": "10.3.3.3"}})
        os.remove(self.file)
        status, _ = appdata_commands.handle_load(b'{"phase":"load","id":"x"}', store)
        self.assertEqual(status, 204)
        self.assertEqual(store.get(), load_defaults())

    def test_load_invalid_returns_problem(self):
        os.makedirs(os.path.dirname(self.file))
        store = self.store()
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"general": {"logLevel": 42}}, f)
        status, body = appdata_commands.handle_load(b'{"phase":"load","id":"op7"}', store)
        self.assertEqual(status, 400)
        self.assertIn("[op7]", body["dynamicDescription"])


if __name__ == "__main__":
    unittest.main()
