"""Recipes (user's request 2026-11-30): named sets of the axes' parameters, kept in one JSON file.

A recipe holds Master Acceleration, Position, Velocity and Slave Acceleration, Gear Ratio, Position, Velocity (the
PLC variables of hmi.VARIABLES). Capture reads them from the PLC into a recipe, Apply writes a recipe to the PLC
(app/hmi_api.py with HmiService.read_now / write_values). Roles (user's choice 2026-11-30): configure adds,
duplicates, edits, deletes, captures and uploads; operate applies; view sees them.

Where (setting recipes.storage; user's choices: external storage if available 2026-11-30, no "Automatic" in the
list 2026-12-01 - the place stays where it was chosen):
  appdata  <app data>/ctrlx-simple-hmi/recipes.json - saved and loaded with ctrlX configurations
  <name>   /media/<name>/ctrlx-simple-hmi/recipes.json only; while that medium is not mounted the recipes can't be used
  auto     not chosen yet (the default; an older configuration): the first use picks the first mounted, writable
           external medium (by name: SD card mmcblk1p1 before a USB stick sda1), else the app data, and keeps it -
           persist(choice) saves it into the settings
Media: /media/<name> mount points (removable-media plug, gotchas #67, #76); locally every folder in .dev/media.
When the location changes (setting, medium plugged in or pulled out) and the new one has no recipes.json yet, the
recipes shown before are copied there - nothing seems lost. The file is written only when a recipe changes (atomic:
.tmp + rename); it is read again when it changed on disk (a configuration was loaded, the medium was swapped).
"""

import copy
import csv
import io
import json
import logging
import math
import os
import struct
import threading
import time

log = logging.getLogger("recipes")

FILE_NAME = "recipes.json"
FORMAT_VERSION = 1
MAX_RECIPES = 500
NAME_MAX = 40
FLOAT32_MAX = 3.4028234663852886e38
INT32 = (-2147483648, 2147483647)
# the values of a recipe, in this order (page, CSV)
FIELDS = (("master", "acceleration"), ("master", "position"), ("master", "velocity"),
          ("slave", "acceleration"), ("slave", "gearRatio"), ("slave", "position"), ("slave", "velocity"))
INTEGER_FIELDS = {"gearRatio"}
LABELS = {"acceleration": "Acceleration", "position": "Position", "velocity": "Velocity", "gearRatio": "Gear Ratio"}
CSV_HEADER = ["ID", "Name"] + ["{} {}".format(axis.title(), LABELS[key]) for axis, key in FIELDS]


class RecipeError(Exception):
    """A refused request: status for the web API; errors: {"name" | "master.velocity" ...: text} for the form."""

    def __init__(self, status, message, errors=None):
        super().__init__(message)
        self.status = status
        self.errors = errors or {}


def list_media(root, require_mount=True):
    """Mounted media under root -> ([{"name", "path", "totalMb", "freeMb", "writable"}], error or None)."""
    try:
        names = sorted(os.listdir(root))
    except FileNotFoundError:
        return [], None
    except OSError as exc:
        return [], "cannot read {}: {}".format(root, exc.strerror or exc)
    media = []
    for name in names:
        path = os.path.join(root, name)
        if not os.path.isdir(path) or (require_mount and not os.path.ismount(path)):
            continue
        try:
            st = os.statvfs(path)
            total, free = st.f_blocks * st.f_frsize / 1048576.0, st.f_bavail * st.f_frsize / 1048576.0
        except OSError:
            total = free = None
        media.append({"name": name, "path": path, "totalMb": None if total is None else round(total, 1),
                      "freeMb": None if free is None else round(free, 1), "writable": os.access(path, os.W_OK)})
    return media, None


def f32(value):
    """A REAL as the PLC holds it, with the fewest digits: 0.1, not 0.10000000149011612 (a captured value)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return value
    if abs(value) > FLOAT32_MAX:
        return float(value)
    want = struct.unpack("f", struct.pack("f", value))[0]
    for digits in range(1, 10):
        short = float("{:.{}g}".format(value, digits))
        if struct.unpack("f", struct.pack("f", short))[0] == want:
            return short
    return float(value)


def empty_values(gear_min=1):
    return {axis: {key: (gear_min if key in INTEGER_FIELDS else 0.0) for a, key in FIELDS if a == axis}
            for axis in ("master", "slave")}


class RecipeStore:
    def __init__(self, settings, appdata_dir, media_root, require_mount=True, folder="ctrlx-simple-hmi",
                 clock=time.time, persist=None):
        self._appdata_dir, self._media_root, self._require_mount, self._folder = (
            appdata_dir, media_root, require_mount, folder)
        self._clock = clock
        self._persist = persist     # persist(storage): "auto" was resolved - save the choice into the settings
        self._lock = threading.RLock()
        self._cache = None          # (path, stat key, data) of the last file read or written
        self._shown = None          # (path, data) the recipes last used: copied into a new, empty location
        self._apply(settings)

    def _apply(self, settings):
        self._storage = settings["recipes"]["storage"]
        self._gear = (settings["hmi"]["gearRatioMin"], settings["hmi"]["gearRatioMax"])

    def on_settings_changed(self, settings):
        with self._lock:
            self._apply(settings)

    @property
    def gear_range(self):
        return self._gear

    # -- where -------------------------------------------------------------------------------------------------------
    def location(self):
        """{"setting", "kind": "medium" | "appdata", "medium", "path" (the file; None: can't be used), "error",
        "media": the mounted media} for the current setting."""
        media, media_error = list_media(self._media_root, self._require_mount)
        if self._storage == "auto":
            self._choose(media)
        out = {"setting": self._storage, "kind": "appdata", "medium": "", "path": None, "error": None,
               "media": media, "mediaError": media_error}
        appdata = os.path.join(self._appdata_dir, FILE_NAME)
        if self._storage == "appdata":
            out["path"] = appdata
        else:
            out.update(kind="medium", medium=self._storage)
            medium = next((m for m in media if m["name"] == self._storage), None)
            if medium is None:
                out["error"] = "the medium {} is not mounted (Settings → Storage of the device)".format(self._storage)
            else:
                out["path"] = os.path.join(medium["path"], self._folder, FILE_NAME)
        return out

    def _choose(self, media):
        """"auto" (not chosen yet): the first writable medium, else the app data - from now on, saved (persist)."""
        with self._lock:
            if self._storage != "auto":
                return
            usable = [m for m in media if m["writable"]]
            self._storage = usable[0]["name"] if usable else "appdata"
        log.info("Recipe storage: %s (first use: %s; Settings → Recipes → Recipe storage changes it)",
                 "external medium " + self._storage if usable else "app data",
                 "a medium is mounted" if usable else "no external medium mounted")
        if self._persist:
            self._persist(self._storage)

    # -- the file ----------------------------------------------------------------------------------------------------
    @staticmethod
    def _empty():
        return {"version": FORMAT_VERSION, "nextId": 1, "recipes": []}

    def _load(self, loc):
        """The recipes at loc (cached while the file is unchanged). A new location without a file gets the recipes
        shown before. RecipeError 503: the location can't be used, 500: the file is not readable (left as it is)."""
        path = loc["path"]
        if path is None:
            raise RecipeError(503, loc["error"])
        try:
            st = os.stat(path)
        except FileNotFoundError:
            st = None
        except OSError as exc:
            raise RecipeError(503, "{}: {}".format(path, exc.strerror or exc))
        if st is None:
            data, source = self._empty(), self._shown
            appdata = os.path.join(self._appdata_dir, FILE_NAME)
            if source is None and path != appdata and os.path.isfile(appdata):
                try:                                # first start with a new medium: the app data's recipes
                    with open(appdata, encoding="utf-8") as f:
                        source = (appdata, self._check_file(json.load(f)))
                except (OSError, ValueError):
                    source = None
            if source and source[0] != path and source[1]["recipes"]:
                data = copy.deepcopy(source[1])
                self._save(path, data)
                log.info("Recipes copied to %s (%d, from %s)", path, len(data["recipes"]), source[0])
            self._shown = (path, data)
            return data
        key = (st.st_mtime_ns, st.st_size)
        if self._cache and self._cache[0] == path and self._cache[1] == key:
            data = self._cache[2]
        else:
            try:
                with open(path, encoding="utf-8") as f:
                    data = self._check_file(json.load(f))
            except (OSError, ValueError) as exc:
                raise RecipeError(500, "{} is not readable: {}".format(path, getattr(exc, "strerror", None) or exc))
            self._cache = (path, key, data)
        self._shown = (path, data)
        return data

    def _check_file(self, raw):
        """A recipes.json as the app wrote it (or a user's copy): bad recipes are left out with a warning."""
        if not isinstance(raw, dict) or not isinstance(raw.get("recipes"), list):
            raise ValueError("no recipe list")
        data, seen = self._empty(), set()
        for item in raw["recipes"]:
            try:
                rid = item["id"]
                if not isinstance(rid, int) or isinstance(rid, bool) or rid < 1 or rid in seen:
                    raise ValueError("bad id {!r}".format(rid))
                recipe = {"id": rid, "name": self._check_name(item.get("name"), data["recipes"]),
                          "values": self._check_values(item.get("values"), ranges=False),
                          "rev": item.get("rev") if isinstance(item.get("rev"), int) else 1,
                          "changed": item.get("changed") if isinstance(item.get("changed"), int) else None,
                          "changedBy": item.get("changedBy") if isinstance(item.get("changedBy"), str) else ""}
            except (RecipeError, ValueError, TypeError, KeyError) as exc:
                log.warning("Recipe left out of the file: %r (%s)", item if len(repr(item)) < 200 else "...", exc)
                continue
            seen.add(rid)
            data["recipes"].append(recipe)
        next_id = raw.get("nextId")
        data["nextId"] = max([next_id if isinstance(next_id, int) else 1] + [r["id"] + 1 for r in data["recipes"]])
        return data

    def _save(self, path, data):
        tmp = path + ".tmp"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            st = os.stat(path)
        except OSError as exc:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            log.error("Recipes not saved to %s: %s", path, exc)
            raise RecipeError(500, "not saved to {}: {}".format(path, exc.strerror or exc))
        self._cache = (path, (st.st_mtime_ns, st.st_size), data)
        self._shown = (path, data)

    def _change(self, fn):
        """Load, let fn change a copy, save it. Returns fn's result."""
        with self._lock:
            loc = self.location()
            data = copy.deepcopy(self._load(loc))
            result = fn(data)
            self._save(loc["path"], data)
            return result

    # -- checks ------------------------------------------------------------------------------------------------------
    @staticmethod
    def _check_name(name, recipes, own_id=None):
        if not isinstance(name, str):
            raise RecipeError(400, "name: expected a text", {"name": "expected a text"})
        name = name.strip()
        if not name:
            raise RecipeError(400, "name: must not be empty", {"name": "must not be empty"})
        if len(name) > NAME_MAX:
            raise RecipeError(400, "name: at most {} characters".format(NAME_MAX),
                              {"name": "at most {} characters".format(NAME_MAX)})
        if any(ord(c) < 32 or ord(c) == 127 for c in name):
            raise RecipeError(400, "name: no control characters", {"name": "no control characters"})
        if any(r["name"].casefold() == name.casefold() and r["id"] != own_id for r in recipes):
            raise RecipeError(400, "name: '{}' exists already".format(name), {"name": "exists already"})
        return name

    def _check_values(self, values, ranges=True):
        """{axis: {key: number}} with exactly the FIELDS -> REALs as float, the gear ratio as int. ranges: the gear
        ratio within the settings' range too (a file may hold older values; Apply checks them again)."""
        if not isinstance(values, dict):
            raise RecipeError(400, "values: expected an object", {"values": "expected an object"})
        out, errors = empty_values(), {}
        for axis, key in FIELDS:
            where = "{}.{}".format(axis, key)
            v = (values.get(axis) or {}).get(key) if isinstance(values.get(axis), dict) else None
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                errors[where] = "expected a number"
            elif key in INTEGER_FIELDS:
                if v != int(v):
                    errors[where] = "expected a whole number"
                elif not INT32[0] <= v <= INT32[1]:
                    errors[where] = "outside a DINT"
                elif ranges and not self._gear[0] <= v <= self._gear[1]:
                    errors[where] = "outside {}..{}".format(*self._gear)
                else:
                    out[axis][key] = int(v)
            elif abs(v) > FLOAT32_MAX:
                errors[where] = "outside a REAL"
            else:
                out[axis][key] = float(v)
        if errors:
            raise RecipeError(400, "; ".join("{}: {}".format(k, v) for k, v in errors.items()), errors)
        return out

    def check_values(self, values):
        return self._check_values(values)

    def _check_all(self, name, values, recipes, own_id=None):
        """Name and values checked together: the form shows every problem at once."""
        errors, out = {}, [None, None]
        for i, check in enumerate((lambda: self._check_name(name, recipes, own_id), lambda: self._check_values(values))):
            try:
                out[i] = check()
            except RecipeError as exc:
                errors.update(exc.errors)
        if errors:
            raise RecipeError(400, "; ".join("{}: {}".format(k, v) for k, v in errors.items()), errors)
        return out

    # -- the page ----------------------------------------------------------------------------------------------------
    def snapshot(self):
        """GET /recipes: the location and all recipes (error: why there are none)."""
        with self._lock:
            loc = self.location()
            try:
                data = self._load(loc)
                recipes, error = copy.deepcopy(data["recipes"]), None
            except RecipeError as exc:
                recipes, error = [], str(exc)
        return {"location": loc, "recipes": recipes, "error": error, "gearRatio": {"min": self._gear[0],
                                                                                   "max": self._gear[1]}}

    def get(self, rid):
        with self._lock:
            for recipe in self._load(self.location())["recipes"]:
                if recipe["id"] == rid:
                    return copy.deepcopy(recipe)
        raise RecipeError(404, "no recipe with id {}".format(rid))

    @staticmethod
    def _find(data, rid):
        for recipe in data["recipes"]:
            if recipe["id"] == rid:
                return recipe
        raise RecipeError(404, "no recipe with id {}".format(rid))

    def _stamp(self, recipe, user):
        recipe["changed"] = int(round(self._clock() * 1000))
        recipe["changedBy"] = user or ""

    def add(self, name, values, user=""):
        def fn(data):
            if len(data["recipes"]) >= MAX_RECIPES:
                raise RecipeError(409, "at most {} recipes".format(MAX_RECIPES))
            checked_name, checked = self._check_all(name, values, data["recipes"])
            recipe = {"id": data["nextId"], "name": checked_name, "values": checked, "rev": 1}
            self._stamp(recipe, user)
            data["nextId"] += 1
            data["recipes"].append(recipe)
            return copy.deepcopy(recipe)
        recipe = self._change(fn)
        log.info("Recipe %d '%s' added by %s", recipe["id"], recipe["name"], user or "?")
        return recipe

    def update(self, rid, name, values, rev=None, user=""):
        """rev: the version the page edited; another one -> 409 (someone else saved it meanwhile)."""
        def fn(data):
            recipe = self._find(data, rid)
            if rev is not None and rev != recipe["rev"]:
                raise RecipeError(409, "'{}' was changed meanwhile ({}) - load it again".format(
                    recipe["name"], recipe.get("changedBy") or "?"))
            checked_name, checked = self._check_all(name, values, data["recipes"], rid)
            recipe.update(name=checked_name, values=checked, rev=recipe["rev"] + 1)
            self._stamp(recipe, user)
            return copy.deepcopy(recipe)
        recipe = self._change(fn)
        log.info("Recipe %d '%s' changed by %s", rid, recipe["name"], user or "?")
        return recipe

    def set_values(self, rid, values, user=""):
        """Capture: the PLC's values into a recipe (REALs with their float32 digits). The gear ratio range is not
        checked here: the PLC holds what it holds."""
        values = {axis: {key: (int(v) if key in INTEGER_FIELDS else f32(v)) for key, v in keys.items()}
                  for axis, keys in values.items()}
        values = self._check_values(values, ranges=False)

        def fn(data):
            recipe = self._find(data, rid)
            recipe.update(values=values, rev=recipe["rev"] + 1)
            self._stamp(recipe, user)
            return copy.deepcopy(recipe)
        recipe = self._change(fn)
        log.info("Recipe %d '%s': PLC values captured by %s", rid, recipe["name"], user or "?")
        return recipe

    def duplicate(self, rid, user=""):
        def fn(data):
            if len(data["recipes"]) >= MAX_RECIPES:
                raise RecipeError(409, "at most {} recipes".format(MAX_RECIPES))
            source = self._find(data, rid)
            names = {r["name"].casefold() for r in data["recipes"]}
            n = 1
            while True:
                suffix = " copy" if n == 1 else " copy {}".format(n)
                name = source["name"][:NAME_MAX - len(suffix)] + suffix
                if name.casefold() not in names:
                    break
                n += 1
            recipe = {"id": data["nextId"], "name": name, "values": copy.deepcopy(source["values"]), "rev": 1}
            self._stamp(recipe, user)
            data["nextId"] += 1
            data["recipes"].append(recipe)
            return copy.deepcopy(recipe)
        recipe = self._change(fn)
        log.info("Recipe %d duplicated as %d '%s' by %s", rid, recipe["id"], recipe["name"], user or "?")
        return recipe

    def delete(self, rid, user=""):
        def fn(data):
            recipe = self._find(data, rid)
            data["recipes"].remove(recipe)
            return recipe["name"]
        name = self._change(fn)
        log.info("Recipe %d '%s' deleted by %s", rid, name, user or "?")

    # -- CSV (Excel) -------------------------------------------------------------------------------------------------
    def export_csv(self):
        """All recipes as CSV (UTF-8 with BOM, so Excel shows umlauts; comma-separated)."""
        with self._lock:
            recipes = copy.deepcopy(self._load(self.location())["recipes"])
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\r\n")
        writer.writerow(CSV_HEADER)
        for r in sorted(recipes, key=lambda r: r["id"]):
            writer.writerow([r["id"], r["name"]] + ["{:g}".format(r["values"][a][k]) if k not in INTEGER_FIELDS
                                                     else str(r["values"][a][k]) for a, k in FIELDS])
        return ("﻿" + out.getvalue()).encode("utf-8")

    def import_csv(self, raw, user=""):
        """Replace all recipes with the rows of a CSV (the export's columns; comma or semicolon, decimal point).
        Everything is checked first: one bad row -> RecipeError 400 with the row numbers, nothing changed."""
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeError:
            raise RecipeError(400, "the file is not UTF-8 text (save it from Excel as 'CSV UTF-8')")
        lines = text.splitlines()
        if not lines:
            raise RecipeError(400, "the file is empty")
        delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        header = [h.strip().casefold() for h in rows[0]]
        want = [h.casefold() for h in CSV_HEADER]
        missing = [CSV_HEADER[i] for i, h in enumerate(want) if h not in header]
        if missing:
            raise RecipeError(400, "columns missing: " + ", ".join(missing) + " (the header must be: " +
                              ", ".join(CSV_HEADER) + ")")
        col = {h: header.index(h) for h in want}
        recipes, errors, ids = [], [], set()
        for number, row in enumerate(rows[1:], start=2):
            if not any(c.strip() for c in row):
                continue
            cell = lambda h: row[col[h]].strip() if col[h] < len(row) else ""   # noqa: E731
            try:
                rid = cell("id")
                rid = int(rid) if rid else None
                if rid is not None and (rid < 1 or rid in ids):
                    raise RecipeError(400, "ID {} is not a new positive number".format(rid))
                values = {"master": {}, "slave": {}}
                for (axis, key), h in zip(FIELDS, want[2:]):
                    text_value = cell(h)
                    try:
                        parsed = float(text_value)
                    except ValueError:
                        raise RecipeError(400, "{}: '{}' is not a number".format(CSV_HEADER[want.index(h)], text_value))
                    whole = key in INTEGER_FIELDS and math.isfinite(parsed) and parsed == int(parsed)
                    values[axis][key] = int(parsed) if whole else parsed
                recipe = {"id": rid, "name": self._check_name(cell("name"), recipes),
                          "values": self._check_values(values), "rev": 1}
            except (RecipeError, ValueError) as exc:        # ValueError: an ID that is no number
                errors.append("row {}: {}".format(number, exc))
                continue
            if rid is not None:
                ids.add(rid)
            recipes.append(recipe)
        if errors:
            raise RecipeError(400, "nothing imported - " + "; ".join(errors[:10]) +
                              (" and {} more".format(len(errors) - 10) if len(errors) > 10 else ""))
        if len(recipes) > MAX_RECIPES:
            raise RecipeError(400, "at most {} recipes".format(MAX_RECIPES))

        def fn(data):
            next_id = max([1] + [r["id"] + 1 for r in recipes if r["id"]])
            for recipe in recipes:
                if not recipe["id"]:
                    recipe["id"] = next_id
                    next_id += 1
                self._stamp(recipe, user)
            data["recipes"] = recipes
            data["nextId"] = max(next_id, data["nextId"])       # IDs of deleted recipes are not used again
            return len(recipes)
        count = self._change(fn)
        log.info("%d recipes imported from CSV by %s (the earlier ones replaced)", count, user or "?")
        return count
