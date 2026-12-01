"""The HMI's routes below /api/v1 (and /public/v1 for the anonymous view): Motion, Alarms, Recipes.

web_server.py hands every API request here first (HmiApi.handle); tests/ui_scenario.py calls the same code with the
fake PLC, so the local UI check runs the app's real route logic. Roles: require(role) raises auth.AuthError.

  GET    /hmi[?since=N][&config=1][&points=0]  view       both axes' values, chart points after seq N, the page's part
                                                          of the settings (config=1), the alarm counts ("alarms")
  PUT    /hmi/<axis>/<value>                   operate    {"value": ...} reset | mode | position | velocity | gearRatio
  GET    /alarms                               view       the alarm list (app/alarms.py)
  POST   /alarms/acknowledge                   operate    all unacknowledged errors
  POST   /alarms/<id>/acknowledge              operate    one error
  GET    /recipes                              view       location + all recipes (app/recipes.py)
  POST   /recipes                              configure  {"name", "values"} -> the new recipe
  PUT    /recipes/<id>                         configure  {"name", "values", "rev"}
  DELETE /recipes/<id>                         configure
  POST   /recipes/<id>/duplicate               configure
  POST   /recipes/<id>/capture                 configure  the PLC's values into the recipe
  POST   /recipes/<id>/apply                   operate    the recipe's values into the PLC
  GET    /recipes/export                       view       all recipes as CSV (download)
  PUT    /recipes/import                       configure  CSV body: replaces all recipes
  GET    /media                                view       the mounted external media and the storage in use
                                                            (settings field "Recipe storage")
"""

import logging
import time

from app import auth
from app.alarms import AlarmError
from app.hmi import HmiError
from app.recipes import FIELDS, RecipeError, list_media

log = logging.getLogger("hmi")


class Answer:
    """What the web server sends: JSON (body) or bytes (data + content type + download name)."""

    def __init__(self, status, body=None, data=None, ctype=None, filename=None):
        self.status, self.body, self.data, self.ctype, self.filename = status, body, data, ctype, filename


def problem(status, title, detail=None, errors=None):
    body = {"type": "about:blank", "title": title, "status": status}
    if detail:
        body["detail"] = detail
    if errors:
        body["errors"] = errors
    return Answer(status, body)


class HmiApi:
    def __init__(self, hmi, alarms, recipes, clock=time.time):
        self.hmi, self.alarms, self.recipes = hmi, alarms, recipes
        self._clock = clock
        self.last_applied = None        # {"id", "name", "at", "by", "written", "failed"} - RAM only

    def handle(self, method, route, query, read_body, read_json, user, require):
        """None: not an HMI route (the web server goes on). read_body() -> bytes, read_json() -> the JSON body."""
        try:
            if route == "/hmi" or route.startswith("/hmi/"):
                return self._hmi(method, route, query, read_json, user, require)
            if route == "/alarms" or route.startswith("/alarms/"):
                return self._alarms(method, route, user, require)
            if route == "/recipes" or route.startswith("/recipes/"):
                return self._recipes(method, route, read_body, read_json, user, require)
            if route == "/media" and method == "GET":
                require(auth.VIEW)
                loc = self.recipes.location()
                return Answer(200, {"media": loc["media"], "error": loc["mediaError"], "storage": loc["setting"]})
        except HmiError as exc:
            return problem(exc.status, "Rejected", str(exc))
        except AlarmError as exc:
            return problem(exc.status, "Not acknowledged", str(exc))
        except RecipeError as exc:
            return problem(exc.status, "Recipe not changed" if exc.status != 503 else "Recipes not available",
                           str(exc), exc.errors)
        return None

    # -- Motion ------------------------------------------------------------------------------------------------------
    def _hmi(self, method, route, query, read_json, user, require):
        if route == "/hmi" and method == "GET":
            require(auth.VIEW)
            try:
                since = int(query.get("since", "0"))
            except ValueError:
                raise ValueError("since must be a whole number")
            body = self.hmi.snapshot(since, points=query.get("points") != "0")
            body["alarms"] = self.alarms.summary()
            if query.get("config") == "1":
                body["config"] = self.hmi.config()
            return Answer(200, body)
        if route.startswith("/hmi/") and method == "PUT":
            require(auth.OPERATE)
            parts = route[len("/hmi/"):].split("/")
            if len(parts) != 2:
                return problem(404, "Unknown API route")
            body = read_json()
            if not isinstance(body, dict) or "value" not in body:
                return problem(400, "Body must be {\"value\": ...}")
            try:
                value = self.hmi.write(parts[0], parts[1], body["value"], user)
            except HmiError as exc:
                return problem(exc.status, "Write rejected", str(exc))
            return Answer(200, {"axis": parts[0], "name": parts[1], "value": value})
        return None

    # -- Alarms ------------------------------------------------------------------------------------------------------
    def _alarms(self, method, route, user, require):
        if route == "/alarms" and method == "GET":
            require(auth.VIEW)
            return Answer(200, self.alarms.snapshot())
        if method != "POST":
            return None
        if route == "/alarms/acknowledge":
            require(auth.OPERATE)
            return Answer(200, {"acknowledged": self.alarms.acknowledge(None, user)})
        parts = route[len("/alarms/"):].split("/")
        if len(parts) == 2 and parts[1] == "acknowledge":
            require(auth.OPERATE)
            return Answer(200, {"acknowledged": self.alarms.acknowledge(_id(parts[0], "alarm"), user)})
        return None

    # -- Recipes -----------------------------------------------------------------------------------------------------
    def _recipes(self, method, route, read_body, read_json, user, require):
        store = self.recipes
        if route == "/recipes" and method == "GET":
            require(auth.VIEW)
            body = store.snapshot()
            body["lastApplied"] = self.last_applied
            body["fields"] = [{"axis": a, "key": k} for a, k in FIELDS]
            return Answer(200, body)
        if route == "/recipes" and method == "POST":
            require(auth.CONFIGURE)
            body = _object(read_json())
            return Answer(201, store.add(body.get("name"), body.get("values"), user))
        if route == "/recipes/export" and method == "GET":
            require(auth.VIEW)
            return Answer(200, data=store.export_csv(), ctype="text/csv; charset=utf-8", filename="recipes.csv")
        if route == "/recipes/import" and method == "PUT":
            require(auth.CONFIGURE)
            raw = read_body()                               # at most 1 MB (web_server.MAX_BODY_BYTES)
            return Answer(200, {"imported": store.import_csv(raw, user)})
        parts = route[len("/recipes/"):].split("/")
        rid = _id(parts[0], "recipe")
        if len(parts) == 1:
            if method == "PUT":
                require(auth.CONFIGURE)
                body = _object(read_json())
                rev = body.get("rev")
                if rev is not None and (not isinstance(rev, int) or isinstance(rev, bool)):
                    raise ValueError("rev must be a whole number")
                return Answer(200, store.update(rid, body.get("name"), body.get("values"), rev, user))
            if method == "DELETE":
                require(auth.CONFIGURE)
                store.delete(rid, user)
                return Answer(204)
            if method == "GET":
                require(auth.VIEW)
                return Answer(200, store.get(rid))
            return None
        if len(parts) != 2 or method != "POST":
            return None
        action = parts[1]
        if action == "duplicate":
            require(auth.CONFIGURE)
            return Answer(201, store.duplicate(rid, user))
        if action == "capture":
            require(auth.CONFIGURE)
            store.get(rid)                                  # 404 before the PLC is read
            values = self.hmi.read_now(FIELDS)
            return Answer(200, store.set_values(rid, values, user))
        if action == "apply":
            require(auth.OPERATE)
            recipe = store.get(rid)
            try:
                values = store.check_values(recipe["values"])  # the gear ratio range of now
            except RecipeError as exc:
                return problem(409, "Recipe not applied", "'{}': {}".format(recipe["name"], exc), exc.errors)
            try:
                written, failed = self.hmi.write_values(values, user)
            except HmiError as exc:
                if exc.status != 409:
                    raise
                # a PLC variable isn't there: nothing written, so no lastApplied (KNOWN-ISSUES 19)
                return problem(409, "Recipe not applied", "'{}': {}".format(recipe["name"], exc))
            self.last_applied = {"id": rid, "name": recipe["name"], "at": int(round(self._clock() * 1000)),
                                 "by": user or "", "written": len(written), "failed": failed}
            if failed:
                log.warning("Recipe %d '%s' applied by %s: %d of %d values written - %s", rid, recipe["name"],
                            user or "?", len(written), len(written) + len(failed),
                            "; ".join("{}: {}".format(k, v) for k, v in failed.items()))
                return problem(409, "Recipe applied in part", "{} of {} values written".format(
                    len(written), len(written) + len(failed)), failed)
            log.info("Recipe %d '%s' applied by %s (%d values)", rid, recipe["name"], user or "?", len(written))
            return Answer(200, {"applied": rid, "written": len(written)})
        return None


def _id(text, what):
    try:
        value = int(text)
    except ValueError:
        raise RecipeError(404, "no {} '{}'".format(what, text)) if what == "recipe" else AlarmError(
            404, "no alarm '{}'".format(text))
    return value


def _object(body):
    if not isinstance(body, dict):
        raise ValueError("body must be a JSON object")
    return body
