"""Recipes (app/recipes.py): where they are kept (external medium or app data), add / edit / duplicate / delete,
Capture from and Apply to the fake PLC, CSV download/upload, and the routes' roles (app/hmi_api.py)."""

import json
import os
import tempfile
import unittest

from app import auth
from app.recipes import CSV_HEADER, RecipeError, RecipeStore, empty_values
from tests.fake_plc import ROOT, FakePlc, hmi_api

HERE = os.path.dirname(os.path.abspath(__file__))
M, S = ROOT + "/Master/", ROOT + "/Slave/"


def defaults():
    with open(os.path.join(HERE, "..", "defaults", "settings.json"), encoding="utf-8") as f:
        return json.load(f)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def values(**changes):
    """A recipe's values: master/slave acceleration 100, position 180, velocity 50, gear ratio 2 (the screenshot's)."""
    v = {"master": {"acceleration": 100.0, "position": 180.0, "velocity": 50.0},
         "slave": {"acceleration": 100.0, "gearRatio": 2, "position": 180.0, "velocity": 50.0}}
    for key, value in changes.items():
        axis, name = key.split("_")
        v[axis][name] = value
    return v


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.appdata = os.path.join(self.tmp.name, "appdata")
        self.media = os.path.join(self.tmp.name, "media")
        os.makedirs(self.appdata)
        os.makedirs(self.media)
        self.settings = defaults()
        self.store = RecipeStore(self.settings, self.appdata, self.media, require_mount=False, clock=lambda: 1000.0)

    def tearDown(self):
        self.tmp.cleanup()

    def storage(self, value):
        self.settings["recipes"]["storage"] = value
        self.store.on_settings_changed(self.settings)

    def names(self):
        return [r["name"] for r in self.store.snapshot()["recipes"]]


class LocationTest(StoreTestCase):
    def test_first_use_picks_a_medium_and_keeps_it(self):
        chosen = []
        os.makedirs(os.path.join(self.media, "sda1"))
        os.makedirs(os.path.join(self.media, "mmcblk1p1"))
        store = RecipeStore(self.settings, self.appdata, self.media, require_mount=False, persist=chosen.append)
        with self.assertLogs("recipes", "INFO") as logs:
            loc = store.location()
        self.assertIn("Recipe storage: external medium mmcblk1p1 (first use", logs.output[0])
        self.assertEqual((loc["setting"], loc["kind"], loc["medium"]), ("mmcblk1p1", "medium", "mmcblk1p1"),
                         "the first by name: the SD card")
        self.assertEqual(loc["path"], os.path.join(self.media, "mmcblk1p1", "ctrlx-simple-hmi", "recipes.json"))
        self.assertEqual([m["name"] for m in loc["media"]], ["mmcblk1p1", "sda1"])
        self.assertEqual(chosen, ["mmcblk1p1"], "saved into the settings once")
        os.rmdir(os.path.join(self.media, "mmcblk1p1"))
        loc = store.location()
        self.assertEqual((loc["setting"], loc["path"]), ("mmcblk1p1", None), "no Automatic: it stays on the SD card")
        self.assertIn("mmcblk1p1 is not mounted", loc["error"])
        self.assertEqual(chosen, ["mmcblk1p1"])

    def test_first_use_without_a_medium_picks_the_app_data(self):
        chosen = []
        store = RecipeStore(self.settings, self.appdata, self.media, require_mount=False, persist=chosen.append)
        loc = store.location()
        self.assertEqual((loc["setting"], loc["kind"], loc["path"]), ("appdata", "appdata", os.path.join(self.appdata, "recipes.json")))
        os.makedirs(os.path.join(self.media, "mmcblk1p1"))
        self.assertEqual(store.location()["kind"], "appdata", "a medium plugged in later changes nothing")
        self.assertEqual(chosen, ["appdata"])
        self.storage("auto")                                           # an older configuration loaded
        store.on_settings_changed(self.settings)
        self.assertEqual(store.location()["medium"], "mmcblk1p1", "chosen again")
        self.assertEqual(chosen, ["appdata", "mmcblk1p1"])

    def test_the_choice_is_saved_in_the_settings(self):
        """main.py's persist: the settings file says where the recipes are; the store's listener keeps it."""
        import threading
        from app import main
        from app.settings_rules import RULES, validate_settings
        from app.settings_store import SettingsStore
        active = os.path.join(self.tmp.name, "solutions", "activeConfiguration")
        os.makedirs(active)
        settings = SettingsStore(os.path.join(active, "ctrlx-simple-hmi", "settings.json"),
                                 os.path.join(HERE, "..", "defaults", "settings.json"), active, RULES,
                                 validator=validate_settings)
        settings.load_from_disk(create_if_missing=True)
        os.makedirs(os.path.join(self.media, "mmcblk1p1"))
        saved = threading.Event()
        store = RecipeStore(settings.get(), self.appdata, self.media, require_mount=False,
                            persist=lambda choice: main._save_recipe_storage(settings, choice))
        settings.add_listener(store.on_settings_changed)
        settings.add_listener(lambda s: saved.set())
        store.add("A", values())
        self.assertTrue(saved.wait(5))
        with open(os.path.join(active, "ctrlx-simple-hmi", "settings.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["recipes"]["storage"], "mmcblk1p1")
        self.assertEqual(store.location()["setting"], "mmcblk1p1")

    def test_named_medium_and_app_data(self):
        self.storage("sda1")
        snap = self.store.snapshot()
        self.assertEqual((snap["recipes"], snap["location"]["path"]), ([], None))
        self.assertIn("sda1 is not mounted", snap["error"])
        with self.assertRaises(RecipeError) as ctx:
            self.store.add("A", values())
        self.assertEqual(ctx.exception.status, 503)
        os.makedirs(os.path.join(self.media, "sda1"))
        self.store.add("A", values())
        self.assertTrue(os.path.isfile(os.path.join(self.media, "sda1", "ctrlx-simple-hmi", "recipes.json")))
        self.storage("appdata")
        self.assertEqual(self.store.location()["kind"], "appdata")

    def test_a_new_location_gets_the_recipes_shown_before(self):
        self.store.add("Product_A", values())                       # no medium: the app data
        self.store.add("Product_B", values())
        os.makedirs(os.path.join(self.media, "mmcblk1p1"))          # SD card mounted and chosen in the settings
        self.storage("mmcblk1p1")
        with self.assertLogs("recipes", "INFO") as logs:
            self.assertEqual(self.names(), ["Product_A", "Product_B"])
        self.assertIn("Recipes copied to", logs.output[0])
        self.store.add("Product_C", values())
        self.assertEqual(len(json.loads(read(os.path.join(self.appdata, "recipes.json")))["recipes"]), 2,
                         "the app data copy stays as it was")
        self.storage("appdata")
        self.assertEqual(self.names(), ["Product_A", "Product_B"], "a location with a file keeps its own recipes")

    def test_first_start_with_a_medium_takes_the_app_data_recipes(self):
        self.store.add("Product_A", values())
        os.makedirs(os.path.join(self.media, "mmcblk1p1"))
        fresh = RecipeStore(self.settings, self.appdata, self.media, require_mount=False)
        self.assertEqual([r["name"] for r in fresh.snapshot()["recipes"]], ["Product_A"])

    def test_file_changed_on_disk_is_read_again(self):
        self.store.add("A", values())
        path = os.path.join(self.appdata, "recipes.json")
        data = json.loads(read(path))
        data["recipes"][0]["name"] = "Loaded"
        with open(path, "w") as f:
            json.dump(data, f)
        os.utime(path, ns=(1, 1))                                   # another mtime, as a configuration load gives
        self.assertEqual(self.names(), ["Loaded"])

    def test_a_broken_file_is_left_alone(self):
        path = os.path.join(self.appdata, "recipes.json")
        with open(path, "w") as f:
            f.write("{not json")
        snap = self.store.snapshot()
        self.assertIn("not readable", snap["error"])
        with self.assertRaises(RecipeError):
            self.store.add("A", values())
        self.assertEqual(read(path), "{not json", "never overwritten")

    def test_bad_recipes_in_a_file_are_left_out(self):
        path = os.path.join(self.appdata, "recipes.json")
        with open(path, "w") as f:
            json.dump({"recipes": [{"id": 1, "name": "ok", "values": values()},
                                   {"id": 1, "name": "same id", "values": values()},
                                   {"id": 2, "name": "no values"}], "nextId": 1}, f)
        with self.assertLogs("recipes", "WARNING"):
            self.assertEqual(self.names(), ["ok"])
        self.assertEqual(self.store.add("new", values())["id"], 2)


class EditTest(StoreTestCase):
    def test_add_update_duplicate_delete(self):
        a = self.store.add(" Product_A ", values(), "kit-configure")
        self.assertEqual((a["id"], a["name"], a["rev"], a["changedBy"], a["changed"]),
                         (1, "Product_A", 1, "kit-configure", 1000000))
        b = self.store.update(1, "Product_A", values(master_velocity=75), rev=1)
        self.assertEqual((b["rev"], b["values"]["master"]["velocity"]), (2, 75.0))
        with self.assertRaises(RecipeError) as ctx:
            self.store.update(1, "Product_A", values(), rev=1)
        self.assertEqual(ctx.exception.status, 409, "someone saved it meanwhile")
        copy1 = self.store.duplicate(1)
        copy2 = self.store.duplicate(1)
        self.assertEqual((copy1["name"], copy2["name"], copy2["id"]), ("Product_A copy", "Product_A copy 2", 3))
        self.store.delete(2)
        self.assertEqual(self.names(), ["Product_A", "Product_A copy 2"])
        self.assertEqual(self.store.add("B", values())["id"], 4, "IDs are not used again")
        with self.assertRaises(RecipeError) as ctx:
            self.store.delete(2)
        self.assertEqual(ctx.exception.status, 404)

    def test_checks(self):
        self.store.add("Product_A", values())
        cases = [("product_a", values(), "name"), ("", values(), "name"), ("x" * 41, values(), "name"),
                 ("B", values(slave_gearRatio=11), "slave.gearRatio"), ("B", values(slave_gearRatio=2.5), "slave.gearRatio"),
                 ("B", values(master_velocity=1e39), "master.velocity"), ("B", values(master_position="1"), "master.position"),
                 ("B", {"master": {}}, "master.acceleration")]
        for name, v, field in cases:
            with self.assertRaises(RecipeError) as ctx:
                self.store.add(name, v)
            self.assertIn(field, ctx.exception.errors, (name, v))
            self.assertEqual(ctx.exception.status, 400)

    def test_every_problem_at_once(self):
        self.store.add("Product_A", values())
        with self.assertRaises(RecipeError) as ctx:
            self.store.add("product_a", values(slave_gearRatio=11, master_velocity="x"))
        self.assertEqual(sorted(ctx.exception.errors), ["master.velocity", "name", "slave.gearRatio"])

    def test_empty_values(self):
        self.assertEqual(empty_values(1)["slave"], {"acceleration": 0.0, "gearRatio": 1, "position": 0.0, "velocity": 0.0})


class CsvTest(StoreTestCase):
    def test_roundtrip(self):
        self.store.add("Product_A", values())
        self.store.add("Grüne Kiste, 2", values(master_velocity=12.5, slave_gearRatio=3))
        raw = self.store.export_csv()
        self.assertTrue(raw.startswith("﻿".encode("utf-8")), "Excel needs the BOM for UTF-8")
        lines = raw.decode("utf-8-sig").splitlines()
        self.assertEqual(lines[0], ",".join(CSV_HEADER))
        self.assertEqual(lines[2], '2,"Grüne Kiste, 2",100,180,12.5,100,3,180,50')
        self.store.delete(1)
        self.assertEqual(self.store.import_csv(raw, "kit-configure"), 2)
        recipes = self.store.snapshot()["recipes"]
        self.assertEqual([(r["id"], r["name"]) for r in recipes], [(1, "Product_A"), (2, "Grüne Kiste, 2")])
        self.assertEqual(recipes[1]["values"], values(master_velocity=12.5, slave_gearRatio=3))
        self.assertEqual(self.store.add("C", values())["id"], 3)

    def test_semicolons_and_new_ids(self):
        text = "Name;ID;Master Acceleration;Master Position;Master Velocity;Slave Acceleration;Slave Gear Ratio;" \
               "Slave Position;Slave Velocity\r\nA;;1;2;3;4;5;6;7\r\n;;;;;;;;\r\nB;;1;2;3;4;5;6;7\r\n"
        self.assertEqual(self.store.import_csv(text.encode()), 2)
        self.assertEqual([(r["id"], r["name"]) for r in self.store.snapshot()["recipes"]], [(1, "A"), (2, "B")])

    def test_bad_files_change_nothing(self):
        self.store.add("Keep", values())
        head = ",".join(CSV_HEADER) + "\r\n"
        bad = {b"": "the file is empty", b"\xff\xfe": "not UTF-8", "ID,Name\r\n1,A\r\n".encode(): "columns missing",
               (head + "1,A,1,2,3,4,11,6,7\r\n2,B,1,2,3,4,5,6,x\r\n").encode():
                   "row 2: slave.gearRatio: outside 1..10; row 3: Slave Velocity: 'x' is not a number",
               (head + "1,A,1,2,3,4,5,6,7\r\n1,B,1,2,3,4,5,6,7\r\n").encode(): "row 3: ID 1 is not a new positive",
               (head + "1,A,1,2,3,4,5,6,7\r\n2,a,1,2,3,4,5,6,7\r\n").encode(): "row 3: name: 'a' exists already"}
        for raw, text in bad.items():
            with self.assertRaises(RecipeError) as ctx:
                self.store.import_csv(raw)
            self.assertEqual(ctx.exception.status, 400)
            self.assertIn(text, str(ctx.exception))
        self.assertEqual(self.names(), ["Keep"])


class RecipeRoutesTest(unittest.TestCase):
    """Capture and Apply against the fake PLC through HmiApi.handle, with the roles of the user's choice: configure
    edits, operate applies, view sees."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.plc = FakePlc()
        self.api = hmi_api(defaults(), self.tmp.name, self.plc)
        self.api.hmi.poll_once()

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, method, route, role=auth.CONFIGURE, body=None, raw=b""):
        order = [auth.VIEW, auth.OPERATE, auth.CONFIGURE]

        def require(needed):
            if order.index(role) < order.index(needed):
                raise auth.AuthError(403, "Forbidden")
        try:
            answer = self.api.handle(method, route, {}, lambda: raw, lambda: body, "kit-" + role, require)
        except auth.AuthError as exc:
            return exc.status, None
        return answer.status, (answer.body if answer.data is None else answer.data)

    def test_roles(self):
        status, recipe = self.call("POST", "/recipes", body={"name": "A", "values": values()})
        self.assertEqual(status, 201)
        rid = str(recipe["id"])
        for method, route, body in [("POST", "/recipes", {"name": "B", "values": values()}),
                                    ("PUT", "/recipes/" + rid, {"name": "A", "values": values(), "rev": 1}),
                                    ("POST", "/recipes/" + rid + "/duplicate", None),
                                    ("POST", "/recipes/" + rid + "/capture", None),
                                    ("PUT", "/recipes/import", None),
                                    ("DELETE", "/recipes/" + rid, None)]:
            self.assertEqual(self.call(method, route, auth.OPERATE, body)[0], 403, (method, route))
        self.assertEqual(self.call("POST", "/recipes/" + rid + "/apply", auth.VIEW)[0], 403)
        self.assertEqual(self.call("POST", "/recipes/" + rid + "/apply", auth.OPERATE)[0], 200)
        for route in ("/recipes", "/recipes/export", "/media", "/recipes/" + rid):
            self.assertEqual(self.call("GET", route, auth.VIEW)[0], 200, route)

    def test_capture_reads_the_plc(self):
        status, recipe = self.call("POST", "/recipes", body={"name": "A", "values": values()})
        self.plc.set(M + "Par/Velocity", 0.1)                      # float32 as the PLC holds it
        self.plc.set(M + "Par/Acceleration", 33.0)
        self.plc.set(S + "Par/GearRatio", 7)
        import struct
        self.plc.set(M + "Par/Velocity", struct.unpack("f", struct.pack("f", 0.1))[0])
        status, captured = self.call("POST", "/recipes/{}/capture".format(recipe["id"]))
        self.assertEqual(status, 200)
        self.assertEqual(captured["values"]["master"], {"acceleration": 33.0, "position": 0.0, "velocity": 0.1})
        self.assertEqual((captured["values"]["slave"]["gearRatio"], captured["rev"]), (7, 2))
        del self.plc.vars[S + "Par/Acceleration"]
        status, body = self.call("POST", "/recipes/{}/capture".format(recipe["id"]))
        self.assertEqual(status, 409)
        self.assertIn("Slave/Par/Acceleration: INVALID_ADDRESS", body["detail"])
        self.assertEqual(self.call("POST", "/recipes/99/capture")[0], 404)

    def test_apply_writes_the_plc_with_its_types(self):
        status, recipe = self.call("POST", "/recipes", body={"name": "A", "values": values(slave_gearRatio=4)})
        self.plc.writes.clear()
        status, body = self.call("POST", "/recipes/{}/apply".format(recipe["id"]), auth.OPERATE)
        self.assertEqual((status, body), (200, {"applied": recipe["id"], "written": 7}))
        self.assertEqual(sorted(self.plc.writes), sorted([
            (M + "Par/Acceleration", "float32", 100.0), (M + "Par/Position", "float32", 180.0),
            (M + "Par/Velocity", "float32", 50.0), (S + "Par/Acceleration", "float32", 100.0),
            (S + "Par/GearRatio", "int32", 4), (S + "Par/Position", "float32", 180.0),
            (S + "Par/Velocity", "float32", 50.0)]))
        last = self.call("GET", "/recipes", auth.VIEW)[1]["lastApplied"]
        self.assertEqual((last["name"], last["by"], last["written"], last["failed"]), ("A", "kit-operate", 7, {}))

    def test_apply_refuses_a_gear_ratio_outside_todays_range(self):
        status, recipe = self.call("POST", "/recipes", body={"name": "A", "values": values(slave_gearRatio=9)})
        settings = defaults()
        settings["hmi"]["gearRatioMax"] = 5
        self.api.recipes.on_settings_changed(settings)
        self.api.hmi.on_settings_changed(settings)
        self.plc.writes.clear()
        status, body = self.call("POST", "/recipes/{}/apply".format(recipe["id"]), auth.OPERATE)
        self.assertEqual(status, 409)
        self.assertIn("slave.gearRatio", body["errors"])
        self.assertEqual(self.plc.writes, [], "nothing written")

    def test_apply_refuses_variables_the_plc_does_not_have(self):
        """X7 2026-12-01 (KNOWN-ISSUES 19): no PLC program - 0.2.0 answered "applied in part: 0 of 7" and set
        lastApplied. Now like Capture: refused, nothing written, no lastApplied."""
        status, recipe = self.call("POST", "/recipes", body={"name": "A", "values": values()})
        del self.plc.vars[S + "Par/Position"]
        del self.plc.vars[M + "Par/Acceleration"]
        self.api.hmi.poll_once()
        self.plc.writes.clear()
        status, body = self.call("POST", "/recipes/{}/apply".format(recipe["id"]), auth.OPERATE)
        self.assertEqual((status, body["title"]), (409, "Recipe not applied"))
        self.assertEqual(body["detail"], "'A': not readable: {}Par/Acceleration: INVALID_ADDRESS, {}Par/Position: "
                                         "INVALID_ADDRESS".format(M, S))
        self.assertEqual(self.plc.writes, [], "nothing written")
        self.assertIsNone(self.call("GET", "/recipes", auth.VIEW)[1]["lastApplied"])

    def test_capture_refuses_a_read_while_the_broker_goes_down(self):
        status, recipe = self.call("POST", "/recipes", body={"name": "A", "values": values()})
        self.plc.read_many = lambda addresses: [("CLIENT_NOT_CONNECTED", None, None)] + [
            ("OK", "unknown", None)] * (len(addresses) - 1)
        status, body = self.call("POST", "/recipes/{}/capture".format(recipe["id"]))
        self.assertEqual((status, body["detail"]), (409, "Data Layer read failed: CLIENT_NOT_CONNECTED"))
        self.assertEqual(self.call("GET", "/recipes/{}".format(recipe["id"]), auth.VIEW)[1]["rev"], 1, "not changed")

    def test_apply_in_part(self):
        """A variable gone after the last read (the PLC program changed in between): the others are written."""
        status, recipe = self.call("POST", "/recipes", body={"name": "A", "values": values()})
        del self.plc.vars[S + "Par/Position"]
        status, body = self.call("POST", "/recipes/{}/apply".format(recipe["id"]), auth.OPERATE)
        self.assertEqual((status, body["detail"]), (409, "6 of 7 values written"))
        self.assertIn("slave.position", body["errors"])

    def test_without_plc(self):
        self.api.hmi.attach(None)
        status, recipe = self.call("POST", "/recipes", body={"name": "A", "values": values()})
        self.assertEqual(self.call("POST", "/recipes/{}/apply".format(recipe["id"]), auth.OPERATE)[0], 503)
        self.assertEqual(self.call("POST", "/recipes/{}/capture".format(recipe["id"]))[0], 503)

    def test_bad_requests(self):
        self.assertEqual(self.call("POST", "/recipes", body={"name": "A", "values": values(slave_gearRatio=0)})[0], 400)
        self.assertEqual(self.call("GET", "/recipes/abc", auth.VIEW)[0], 404)
        with self.assertRaises(ValueError):                         # the web server answers 400
            self.call("POST", "/recipes", body=[1])
        status, body = self.call("PUT", "/recipes/import", raw=b"ID,Name\r\n")
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
