"""UI smoke scenario for tools/ui_check.py - this app's page in headless Chromium. Adapt it to your UI.

    python3 ../../tools/ui_check.py .                  # app started locally (Data Layer off), as admin
    python3 ../../tools/ui_check.py . --role reader    # as a user with only the view permission (also: operator, writer);
                                                       # + the login screen (login, login-wrong, login-no-permission,
                                                       # login-dark, account, session-expired) and the anonymous view
                                                       # (anonymous, anonymous-narrow, anonymous-login, anonymous-off)
    python3 ../../tools/ui_check.py . --device         # the installed app on the default device
    python3 ../../tools/ui_check.py . --device x3 --role reader   # ... as the device's test user kit-view

tools/ui_check.py calls prepare(ui) before the page opens, then opens it, saves the screenshot "start"
and calls run(ui). Any JavaScript error, console error or HTTP error >= 400 fails the run.
  ui.page          Playwright page, sync API (https://playwright.dev/python/docs/api/class-page)
  ui.shot(name)    wait until the page is ready, save <app>/.ui-check/<local|device>-<name>.png
  ui.wait_ready()  after an action: let the page react, wait for <body data-ui-ready="true">
  ui.api(method, path, body[, as_admin=True])   call this app's API (/api/v1 + path) as the page's user;
                   as_admin (local only) e.g. to set up a test that runs with --role reader
  ui.shot(name, locator)       screenshot of one element instead of the page
  ui.new_page()                another tab (e.g. the home screen widget on its own)
  ui.role          "admin" (default; locally auth off), "writer" (configure), "operator" (operate) or "reader" (view);
                   on a device the test user kit-configure / kit-operate / kit-view (tools/ctrlx.py test-users)
  ui.allow_http(400)           before provoking an expected HTTP error
  ui.local         False with --device: don't change anything on a device unless the user asked
Click the real buttons (gotchas #35: "Set" wrote the old value back, Enter worked).
Not run by tools/check.sh (takes ~1 min in the build VM): run it after UI changes and look at the screenshots.
"""

import base64
import json
import os
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(APP_DIR, "src"), APP_DIR]
from app.web_server import content_disposition  # noqa: E402
from tests.fake_plc import ROOT, FakePlc, hmi_api  # noqa: E402

SNAP = "ctrlx-simple-hmi"
TOKEN_KEY = SNAP + ".token"
IDM_PATH = "/identity-manager/api/v2/auth/token"
# the identity manager, simulated in the browser (page.route): the device's test users plus one without a scope of
# this app; the password is "secret-<user>" (a text that must never show up in the page's storage)
IDM_USERS = {"kit-view": [SNAP + ".web.all.r"], "kit-operate": [SNAP + ".web.operate.x"],
             "kit-none": ["rexroth-solutions.web.all.r"]}
WIDGET_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;font:14px system-ui,sans-serif;background:#eef0f2;color:#1f2328">
<div id="tile" style="width:320px;height:240px;margin:16px;background:#fff;border-radius:8px;padding:8px;
box-shadow:0 1px 3px rgba(0,0,0,.15)"><ctrlx-simple-hmi-widget></ctrlx-simple-hmi-widget></div>
<script src="/ctrlx-simple-hmi/widgets.js"></script></body></html>"""
# shaped like the real cam builder 2.2.1 (X3, 2026-12-01): body margin 8 px, a plot of 16:10 of the width - 6 px
# taller than a 640 x 400 frame (only the bottom margin), which showed a scroll bar that scrolled nothing
CAM_STUB = """<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:8px;font:16px system-ui,sans-serif;background:#f4f6f8">
<div id="plot" style="aspect-ratio:16/10;display:grid;place-items:center;background:#fff">
<p id="stub">Cam builder (stand-in of the UI check) - token: <span id="tok"></span></p></div>
<script>document.getElementById("tok").textContent = new URL(location.href).searchParams.get("token") ? "yes" : "no";</script>
</body></html>"""
M, S = ROOT + "/Master/", ROOT + "/Slave/"


RECIPES = (("Product_A", 100.0, 180.0, 50.0, 100.0, 2, 180.0, 50.0), ("Product_B", 80.0, 90.0, 6.0, 80.0, 2, 90.0, 6.0),
           ("Product_C", 120.0, 270.0, 75.0, 120.0, 4, 270.0, 60.0))


class FakeHmi:
    """Locally the app has no PLC (and no simulation, user's choice 2026-11-16): the page's /hmi, /alarms, /recipes and
    /media are answered here (page.route) by the app's own route code (app/hmi_api.py) - HmiService on the fake PLC of
    the unit tests, whose axes move (master 36 deg/s, the slave at the gear ratio), AlarmService, and a RecipeStore in
    a temporary folder with a stand-in SD card (mmcblk1p1) and three recipes as on the user's screenshot. The app's own
    .dev data stays untouched. Roles are checked by the unit tests (tests/test_hmi.py, test_alarms.py,
    test_recipes.py), not by this stand-in."""

    def __init__(self, settings_source):
        self.settings_source = settings_source          # the app's settings: the page reloads its config after a save
        with open(os.path.join(APP_DIR, "defaults", "settings.json"), encoding="utf-8") as f:
            settings = json.load(f)
        self.t = time.time() - 90                       # 90 s of chart history before the page opens
        self.plc = FakePlc()
        self.tmp = tempfile.TemporaryDirectory(prefix="ui-check-hmi-")
        media = os.path.join(self.tmp.name, "media")
        os.makedirs(os.path.join(media, "mmcblk1p1"))
        # chart times: simulated (90 s of history at once); the Reset hold time: the real clock, as in the app (on the
        # simulated one a late page poll made a held Reset look released)
        self.api = hmi_api(settings, os.path.join(self.tmp.name, "appdata"), self.plc, media_root=media,
                           clock=lambda: self.t, monotonic=time.monotonic)
        self.hmi = self.api.hmi
        self.upload = None      # a file upload's bytes: page.route gets no body of a File sent by XHR (Chromium)
        for name, *v in RECIPES:
            self.api.recipes.add(name, {"master": dict(zip(("acceleration", "position", "velocity"), v[:3])),
                                        "slave": dict(zip(("acceleration", "gearRatio", "position", "velocity"), v[3:]))})
        for axis in (M, S):
            self.plc.set(axis + "Cmd/Mode", 6 if axis == M else 10)
            self.plc.set(axis + "Diag/InMotion", True)
            self.plc.set(axis + "Par/Velocity", 6.0)
        self.plc.set(S + "Diag/InSynch", True)
        self.advance()

    def advance(self):
        now = time.time()
        while self.t < now:
            self.t += 0.1
            master = (self.t * 36) % 360
            self.plc.set(M + "Diag/Position", master)
            self.plc.set(S + "Diag/Position", (master * self.plc.get(S + "Par/GearRatio")) % 360)
            self.hmi.poll_once()

    ROUTES = ("/hmi", "/alarms", "/recipes", "/media")

    @classmethod
    def wants(cls, url):
        path = urlsplit(url).path
        return "/api/v1/" in path and any(path.split("/api/v1", 1)[1].startswith(r) for r in cls.ROUTES)

    def handle(self, route):
        req = route.request
        url = urlsplit(req.url)
        path = url.path.split("/api/v1", 1)[1]
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        self.advance()
        if path == "/hmi" and q.get("config") == "1":
            settings = self.settings_source()
            for service in (self.api.hmi, self.api.alarms, self.api.recipes):
                service.on_settings_changed(settings)
        raw = req.post_data_buffer or b""
        if not raw and path == "/recipes/import" and self.upload is not None:
            raw, self.upload = self.upload, None    # the real web server reads it (tests/test_hmi.py CsvRouteTest)

        def read_json():
            try:
                return json.loads(raw.decode("utf-8") or "null")
            except ValueError:
                raise ValueError("body is not valid JSON")
        try:
            ans = self.api.handle(req.method, path, q, lambda: raw, read_json, "ui-check", lambda role: None)
        except ValueError as exc:
            return route.fulfill(status=400, content_type="application/json",
                                 body=json.dumps({"type": "about:blank", "title": "Bad request", "status": 400,
                                                  "detail": str(exc)}))
        if ans is None:
            return route.fulfill(status=404, content_type="application/json",
                                 body=json.dumps({"type": "about:blank", "title": "Unknown API route", "status": 404}))
        if ans.data is not None:
            return route.fulfill(status=ans.status, body=ans.data, headers={
                "Content-Type": ans.ctype, "Content-Disposition": content_disposition(ans.filename)})
        route.fulfill(status=ans.status, content_type="application/json",
                      body="" if ans.body is None else json.dumps(ans.body))


FAKE = None


def prepare(ui):
    """Before the page opens: locally the fake PLC behind /hmi and a stand-in for the cam builder's page."""
    global FAKE
    if not ui.local:
        return                                           # on a device: its real PLC
    FAKE = FakeHmi(lambda: ui.api("GET", "/settings", as_admin=True))
    ui.page.route(FakeHmi.wants, FAKE.handle)
    ui.page.route(lambda url: urlsplit(url).path.startswith("/cam-builder"),
                  lambda route: route.fulfill(status=200, content_type="text/html", body=CAM_STUB))


def wait_plc(page, address, value, timeout=15000):
    """The fake PLC got the value (the page wrote it)."""
    deadline = time.time() + timeout / 1000
    while time.time() < deadline:
        if FAKE.plc.get(address) == value:
            return
        page.wait_for_timeout(50)
    raise AssertionError("{} is {!r}, not {!r}".format(address, FAKE.plc.get(address), value))


def run(ui):
    page = ui.page
    configure = ui.role in ("admin", "writer")
    operate = configure or ui.role == "operator"

    # the Motion page (one tab for now): the master and the slave axis
    assert page.get_attribute("#tabs a[href='#motion']", "aria-current") == "page"
    assert page.inner_text("#master-title") == "Master Axis" and page.inner_text("#slave-title") == "Slave Axis"
    assert page.locator("#slave-gearRow").is_visible() and page.locator("#master-gearRow").is_hidden(), "gear ratio: slave only"
    if ui.local:
        page.locator("#master-powerOn.on").wait_for()
        page.locator("#slave-inSynch.on").wait_for()
        assert page.locator("#plc-banner").is_hidden(), page.inner_text("#plc-banner")
        assert page.inner_text("#master-modeValue") == "ModeVel" and page.inner_text("#slave-modeValue") == "ModeSyncPos"
        assert page.input_value("#master-velocity") == "6" and page.inner_text("#slave-gearValue") == "2"
        assert "Master.Diag.Position" in page.inner_text("#master-chart .u-legend")
        assert page.locator("#master-chart canvas").count() == 1
        assert page.locator("#slave-cam").is_hidden(), "the cam builder button only with ModeFlexProfile"
    ui.shot("motion")

    # roles: the settings button only for configure, the role pill only for the others, writing controls for operate
    assert page.locator("#btn-settings").is_visible() == configure, "settings button vs role " + ui.role
    assert page.locator("#role").is_visible() == (not configure), "role pill vs role " + ui.role
    if ui.local:   # on a device the controls also need the PLC variables
        for sel in ("#master-reset", "#master-mode", "#slave-gearRatio"):
            assert page.is_enabled(sel) == operate, sel + " vs role " + ui.role
        assert page.is_editable("#slave-position") == operate, "position vs role " + ui.role
    if not configure:   # the API refuses settings too (a GET: fine on a device)
        ui.allow_http(403)
        page.evaluate("Kit.api('GET', '/settings').catch(() => null)")

    chart_tools(ui)
    widget(ui)
    theme(ui, configure)
    about(ui)
    if not ui.local:   # on a device: the two other pages as they are, no changes
        page.click("#tabs a[href='#alarms']")
        page.locator("#alarm-count").wait_for()
        ui.shot("alarms")
        page.click("#tabs a[href='#recipes']")
        page.wait_for_function("document.getElementById('recipe-where').textContent !== ''")
        ui.shot("recipes")
        page.click("#tabs a[href='#motion']")
        return

    if operate:
        # Mode: a list; the arrow keys move in it without writing, Esc closes it
        page.focus("#master-mode")
        page.keyboard.press("ArrowDown")
        page.locator("#master-modeMenu:not([hidden])").wait_for()
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Escape")
        page.locator("#master-modeMenu").wait_for(state="hidden")
        assert FAKE.plc.get(M + "Cmd/Mode") == 6 and not [w for w in FAKE.plc.writes if w[0].endswith("Cmd/Mode")]
        # ModeFlexProfile (14): written at once, the cam builder button appears next to Mode
        page.click("#slave-mode")
        page.locator("#slave-modeMenu:not([hidden])").wait_for()
        ui.shot("mode-list")
        page.click("#slave-modeMenu [role=option]:text-is('ModeFlexProfile')")
        wait_plc(page, S + "Cmd/Mode", 14)
        page.locator("#slave-cam:not([hidden])").wait_for()
        assert page.inner_text("#slave-modeValue") == "ModeFlexProfile"
        ui.shot("flex-profile", page.locator("#axis-slave .axis-commands"))
        # the cam builder: its page in a dialog, with the page's login (none locally as admin: no token)
        page.click("#slave-cam")
        dialog = page.locator("#cam-dialog[open]")
        dialog.wait_for()
        assert page.get_attribute("#cam-frame", "src").startswith("/cam-builder")
        page.frame_locator("#cam-frame").locator("#stub").wait_for()
        assert page.inner_text("#cam-title") == "Cam Builder · Slave Axis"
        size = page.evaluate("(() => { const r = document.getElementById('cam-frame').getBoundingClientRect(); "
                             "return [r.width, r.height]; })()")
        assert size == [640, 400], "the cam builder's page is 640 x 400 (user, 2026-11-30): " + str(size)
        assert page.get_attribute("#cam-frame", "scrolling") == "no", "no scroll bar that scrolls nothing (user, 2026-12-01)"
        inner = page.frame_locator("#cam-frame").locator("html").evaluate(
            "d => [d.scrollHeight, d.clientHeight, Math.round(document.getElementById('plot').getBoundingClientRect().bottom)]")
        assert inner[0] > inner[1] and inner[2] <= inner[1], "the stand-in overflows by its margin, the plot fits: " + str(inner)
        ui.shot("cam-builder")
        page.keyboard.press("Escape")
        dialog.wait_for(state="detached")
        # app.js clears the frame in the dialog's "close" event, which comes a moment after the dialog is gone
        # (gotchas #133): wait for it instead of reading the attribute right away
        try:
            page.wait_for_function("document.getElementById('cam-frame').getAttribute('src') === 'about:blank'",
                                   timeout=5000)
        except Exception:
            raise AssertionError("the cam builder stops when closed")
        page.click("#slave-mode")
        page.click("#slave-modeMenu [role=option]:text-is('ModeSyncPos')")
        wait_plc(page, S + "Cmd/Mode", 10)
        page.locator("#slave-cam").wait_for(state="hidden")

        # Position: Enter writes the REAL; Velocity: Esc goes back to the PLC's value
        page.fill("#master-position", "123.4")
        page.press("#master-position", "Enter")
        wait_plc(page, M + "Par/Position", 123.4000015258789)          # the float32 of 123.4, as a PLC REAL
        page.wait_for_function("document.getElementById('master-position').value === '123.4'")
        page.fill("#master-velocity", "99")
        page.press("#master-velocity", "Escape")
        assert page.input_value("#master-velocity") == "6"
        assert FAKE.plc.get(M + "Par/Velocity") == 6.0
        ui.allow_http(400)                                               # a value the PLC type can't hold
        page.fill("#master-velocity", "1e39")
        page.press("#master-velocity", "Enter")
        page.locator("#master-msg:not([hidden])").wait_for()
        assert "Not written" in page.inner_text("#master-msg")
        ui.shot("write-error", page.locator("#axis-master .axis-commands"))

        # Gear ratio: written when the slider is let go (here: a key step)
        page.focus("#slave-gearRatio")
        page.keyboard.press("ArrowRight")
        wait_plc(page, S + "Par/GearRatio", 3)
        assert page.inner_text("#slave-gearValue") == "3"

        # Reset: TRUE while held (repeated by the page), FALSE when let go
        box = page.locator("#master-reset").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        wait_plc(page, M + "Cmd/Reset", True)
        assert "pressed" in page.get_attribute("#master-reset", "class")
        page.wait_for_timeout(2200)                                      # longer than the app's 1.5 s hold time
        assert FAKE.plc.get(M + "Cmd/Reset") is True, "the page keeps the Reset held"
        ui.shot("reset-held", page.locator("#axis-master .axis-commands"))
        page.mouse.up()
        wait_plc(page, M + "Cmd/Reset", False)
        resets = [w[2] for w in FAKE.plc.writes if w[0] == M + "Cmd/Reset"]
        assert resets == [True, False], resets
        page.focus("#slave-reset")                                       # the keyboard: Space held
        page.keyboard.down(" ")
        wait_plc(page, S + "Cmd/Reset", True)
        page.keyboard.up(" ")
        wait_plc(page, S + "Cmd/Reset", False)

        # an axis error: the lamp and its number and text
        FAKE.plc.set(S + "Diag/Error", True)
        FAKE.plc.set(S + "Diag/ErrorNum", "090F0053")
        FAKE.plc.set(S + "Diag/ErrorMsg", "AxIf Init: could not read cfg of vMaster")
        page.locator("#slave-error.on").wait_for()
        assert page.inner_text("#slave-errorText") == "090F0053 · AxIf Init: could not read cfg of vMaster"
        ui.shot("axis-error")
        FAKE.plc.set(S + "Diag/Error", False)
        page.locator("#slave-errorText").wait_for(state="hidden")

    alarms(ui, operate)
    recipes(ui, configure, operate)
    page.click("#tabs a[href='#motion']")

    # a PLC variable that is missing: the banner names it, the control is disabled
    del FAKE.plc.vars[M + "Cmd/Mode"]
    page.locator("#plc-banner:not([hidden])").wait_for()
    assert M + "Cmd/Mode" in page.inner_text("#plc-banner")
    assert page.is_disabled("#master-mode")
    ui.shot("missing-variable")
    FAKE.plc.vars[M + "Cmd/Mode"] = ["int16", 6]
    page.locator("#plc-banner").wait_for(state="hidden")

    if configure:  # settings drawer: the PLC paths; an invalid value is rejected with a field error
        page.click("#btn-settings")
        page.locator("#drawer.open #f-plc-root").wait_for()
        assert page.input_value("#f-plc-root") == ROOT
        assert page.input_value("#f-variables-mode") == "Cmd/Mode"
        # no "Automatic" (user, 2026-12-01): the stored "auto" shows the place chosen at the first use - the SD card
        page.wait_for_function("document.getElementById('f-recipes-storage').value === 'mmcblk1p1'")
        options = page.eval_on_selector_all("#f-recipes-storage option", "os => os.map(o => o.value)")
        assert options == ["appdata", "mmcblk1p1"], options
        legends = page.eval_on_selector_all("#settings-fields legend", "ls => ls.map(l => l.textContent)")
        assert "User Interface" in legends and "Page" not in legends, legends
        page.locator("#f-recipes-storage").scroll_into_view_if_needed()
        ui.shot("settings-recipes", page.locator("#drawer"))
        assert page.input_value("#f-alarms-velocityWarning") == "100"
        ui.shot("settings")
        ui.allow_http(400)
        page.fill("#f-hmi-camBuilderUrl", "https://other.site/")
        page.click("#btn-save")
        page.locator("#settings-errors li").first.wait_for()                 # not saved: it stays open
        assert page.locator("#drawer.open").count() == 1
        ui.shot("settings-error")
        page.click("#btn-revert")
        page.fill("#f-hmi-gearRatioMax", "20")
        page.click("#btn-save")
        page.locator("#drawer.open").wait_for(state="detached")              # saved -> the drawer closes
        page.wait_for_function("document.getElementById('slave-gearRatio').max === '20'")

        # help texts as info tooltips; colors: shown while edited, Revert drops them, saved they hold for the page
        accent = lambda: page.evaluate("getComputedStyle(document.querySelector('.brand-mark')).backgroundColor")  # noqa: E731
        default_accent = accent()
        page.click("#btn-settings")
        page.locator("#drawer.open #f-style-accent").wait_for()
        assert page.locator("#drawer .field .help").count() == 0, "help texts belong into the info tooltips"
        tip = page.locator("#h-f-plc-sampleIntervalMs")
        assert "10 minutes" in tip.get_attribute("data-tip"), "tooltip of Read interval"
        tip.hover()
        page.wait_for_function("() => getComputedStyle(document.querySelector('#h-f-plc-sampleIntervalMs'), '::after')"
                               ".opacity === '1'")
        ui.shot("settings-tooltip")
        page.fill("#f-style-accent", "#aa3300")
        page.wait_for_function("() => getComputedStyle(document.querySelector('.brand-mark')).backgroundColor"
                               " === 'rgb(170, 51, 0)'")
        page.click("#btn-revert")
        assert accent() == default_accent, "Revert drops the color preview"
        page.fill("#f-style-accent", "#aa3300")
        page.click("#btn-save")
        page.locator("#drawer.open").wait_for(state="detached")
        assert accent() == "rgb(170, 51, 0)", "saved accent color"
        ui.shot("accent")

    # tutorial: help menu -> Tutorial, step through to the end (steps depend on the role)
    page.click("#btn-help")
    page.click("#btn-tutorial")
    page.locator("#tour:not([hidden])").wait_for()
    ui.shot("tutorial")
    for _ in range(20):
        if page.locator("#tour").is_hidden():
            break
        page.click("#tour-next")
    assert page.locator("#tour").is_hidden(), "the tutorial did not end"

    if ui.role == "reader":   # locally the API checks tokens only with --role; last: it allows HTTP 400/401/403/404
        login(ui)


def chart_tools(ui):
    """The chart tools in one row in the axis' head (the user's request 2026-12-09): zoom in / out, Start / Pause, the
    options dialog (this browser keeps them); a drag across the chart zooms in and holds, Start goes back - this page's
    own chart, not Kit.chart. No PLC change, also on a device."""
    page = ui.page
    page.evaluate("localStorage.removeItem('ctrlx-simple-hmi.chart.master')")
    assert page.locator("#master-chart .chart-toolbar").count() == 0, "no kit chart buttons: they are in the head row"
    row = [page.locator("#master-" + part).bounding_box() for part in ("zoomIn", "zoomOut", "play", "pause", "edit")]
    middles = [b["y"] + b["height"] / 2 for b in row]
    assert max(middles) - min(middles) < 2, "zoom, Start / Pause and the pencil in one row: {}".format(middles)
    assert all(a["x"] < b["x"] for a, b in zip(row, row[1:])), "order: zoom in, zoom out, Start, Pause, pencil"
    assert "btn-primary" in page.get_attribute("#master-play", "class"), "live at the start"
    page.click("#master-zoomIn")
    page.click("#master-pause")
    assert "btn-primary" in page.get_attribute("#master-pause", "class")
    assert page.get_attribute("#master-play", "aria-pressed") == "false"
    page.click("#master-zoomOut")
    page.click("#master-zoomOut")
    page.click("#master-edit")
    dialog = page.locator("#chart-dialog[open]")
    dialog.wait_for()
    assert page.input_value("#chart-window") == "120", "60 s -> 30 -> 60 -> 120"
    page.click("#chart-yauto")                                     # the switch: Fixed
    page.fill("#chart-ymin", "400")
    page.fill("#chart-ymax", "0")
    page.click("#chart-apply")
    assert page.locator("#chart-error").is_visible() and dialog.is_visible(), "min must be below max"
    page.fill("#chart-ymin", "0")
    page.fill("#chart-ymax", "360")
    ui.shot("chart-options", dialog)
    page.click("#chart-apply")
    dialog.wait_for(state="detached")
    saved = json.loads(page.evaluate("localStorage.getItem('ctrlx-simple-hmi.chart.master')"))
    assert saved == {"window": 120, "yAuto": False, "yMin": 0, "yMax": 360}, saved
    page.click("#master-play")
    assert "btn-primary" in page.get_attribute("#master-play", "class")
    # a drag across the chart: zoomed in and held (Pause filled); Start: live again
    page.locator("#master-chart").scroll_into_view_if_needed()     # page.mouse does not scroll (gotchas #129)
    over = page.locator("#master-chart .u-over").bounding_box()
    y = over["y"] + over["height"] / 2
    page.mouse.move(over["x"] + over["width"] * 0.4, y)
    page.mouse.down()
    page.mouse.move(over["x"] + over["width"] * 0.7, y, steps=6)
    page.mouse.up()
    assert "btn-primary" in page.get_attribute("#master-pause", "class"), "a drag zoom holds the chart"
    page.click("#master-play")
    assert "btn-primary" in page.get_attribute("#master-play", "class")
    page.mouse.move(2, 2)
    ui.shot("chart-tools", page.locator("#axis-master"))
    page.evaluate("localStorage.removeItem('ctrlx-simple-hmi.chart.master')")

def theme(ui, configure):
    """Light / dark: the top bar button for every role; the browser keeps the choice (also on a device: nothing
    changes there)."""
    page = ui.page
    bg = lambda: page.evaluate("getComputedStyle(document.querySelector('.card')).backgroundColor")  # noqa: E731
    light = bg()
    page.click("#btn-theme")
    page.locator("html[data-theme=dark]").wait_for(state="attached")
    assert page.get_attribute("#btn-theme", "aria-pressed") == "true"
    assert bg() != light, "dark panels"
    ui.shot("dark")
    if configure:
        page.click("#btn-settings")
        page.locator("#drawer.open #f-style-accent").wait_for()
        page.wait_for_timeout(300)          # the drawer slides in
        ui.shot("settings-dark")
        page.click("#btn-close-settings")
        page.locator("#drawer.open").wait_for(state="detached")
    page.reload()
    ui.wait_ready()
    assert page.get_attribute("html", "data-theme") == "dark", "the browser keeps the theme"
    assert page.locator("#axis-master").is_visible(), "the page after a reload"
    page.click("#btn-theme")
    page.locator("html[data-theme=light]").wait_for(state="attached")
    assert bg() == light


def about(ui):
    """Help menu -> About: name, version, author, license, AI note (GET /status "about"); Esc closes it."""
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-about")
    dialog = page.locator("#about-dialog[open]")
    dialog.wait_for()
    text = dialog.inner_text()
    for part in (page.inner_text("#app-title"), "Version", "Author", "License", "AI"):
        assert part in text, "About dialog without " + part
    ui.shot("about", dialog)
    page.keyboard.press("Escape")
    dialog.wait_for(state="detached")


def widget(ui):
    """The home screen widget alone in another tab on the app's origin - on a device the ctrlX UI hosts it."""
    page = ui.new_page()
    url = ui.app.base + "/__ui-check-widget.html"          # served by the browser test, same origin as the app
    page.route(url, lambda route: route.fulfill(status=200, content_type="text/html", body=WIDGET_PAGE))
    token = ui.app.token or ""
    page.add_init_script("sessionStorage.setItem('idm_token', {})".format(json.dumps(token)))
    page.goto(url, wait_until="load")                      # token in sessionStorage first, as in the ctrlX UI
    tag = SNAP + "-widget"
    page.wait_for_function("() => { const w = document.querySelector('" + tag + "'); return !!(w && w.shadowRoot && "
                           "w.shadowRoot.querySelectorAll('dd').length >= 2); }")
    path = ui.out + "/{}-widget.png".format(ui.prefix)
    page.locator("#tile").screenshot(path=path)
    ui.shots.append(path)
    msg = page.evaluate("document.querySelector('{}').shadowRoot.querySelector('.msg').textContent".format(tag))
    assert not msg, "widget reports: " + msg
    page.close()


def fake_token(name, scopes, seconds):
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    now = int(time.time())
    return "{}.{}.unsigned".format(b64({"alg": "none", "typ": "JWT"}),
                                   b64({"name": name, "scope": scopes, "iat": now, "exp": now + seconds}))


def fake_identity_manager(route):
    """POST/DELETE /identity-manager/api/v2/auth/token as on a device (gotchas #121: a wrong password -> 400)."""
    req = route.request
    if req.method == "DELETE":
        return route.fulfill(status=204, body="")
    body = req.post_data_json or {}
    name = body.get("name")
    if name in IDM_USERS and body.get("password") == "secret-" + name:
        return route.fulfill(status=201, content_type="application/json",
                             body=json.dumps({"access_token": fake_token(name, IDM_USERS[name], 3600), "token_type": "Bearer"}))
    route.fulfill(status=400, content_type="application/json",     # as ctrlX OS 4.6 answers (X7, X3, 2026-11-13)
                  body=json.dumps({"type": "BadRequest", "title": "HTTP client error", "status": 400,
                                   "detail": "Bad request (400)", "mainDiagnosisCode": "080E0200",
                                   "detailedDiagnosisCode": "0C7A0202", "dynamicDescription": "Invalid credentials"}))


def page_shot(ui, page, name):
    path = ui.out + "/{}-{}.png".format(ui.prefix, name)
    page.screenshot(path=path)
    ui.shots.append(path)


def log_in(page, name, password):
    page.fill("#login-user", name)
    page.fill("#login-password", password)
    page.click("#login-submit")


def wait_text(page, element_id, text, timeout=15000):
    page.wait_for_function("([id, t]) => (document.getElementById(id) || {}).textContent?.includes(t)",
                           arg=[element_id, text], timeout=timeout)


def open_account(page, user):
    """The user button (between light/dark and help) -> the account part of the login dialog: who, Log out."""
    assert page.get_attribute("#btn-user", "title") == "Logged in as " + user
    page.click("#btn-user")
    page.locator("#login-account:not([hidden])").wait_for()
    assert page.inner_text("#account-user") == "Logged in as " + user
    assert page.locator("#login-form").is_hidden() and page.locator("#login-cancel").is_hidden()


def login(ui):
    """Opened without the ctrlX menu (an IXON web view, a bookmark): no token. Setting access.anonymousView off (the
    default): GET /public/v1/status -> 404, kit.js shows its login screen - a wrong password, a user without permission,
    log in, the user button's account dialog with Log out, a 401 -> the login again. On: the anonymous view (view only,
    /public/v1), the user button offers the login, Log out goes back to it; switched off while viewing -> the login.
    Each in a new tab: sessionStorage is per tab, so it has no token."""
    original = ui.api("GET", "/settings", as_admin=True)
    ui.allow_http(400, 401, 403, 404)
    pages = []

    def tab():
        p = ui.new_page()
        p.route("**" + IDM_PATH, fake_identity_manager)
        pages.append(p)
        return p
    try:
        # ---- setting off (default): the login screen, nothing to cancel to
        page = tab()
        page.goto(ui.app.base + "/", wait_until="load")
        dialog = page.locator("#login-dialog[open]")
        dialog.wait_for()
        assert "login-required" in dialog.get_attribute("class"), "no anonymous view: the page stays covered"
        assert page.locator("#login-cancel").is_hidden() and page.locator("#login-notice").is_hidden()
        assert page.inner_text("#login-title") == "Simple HMI"
        page.keyboard.press("Escape")
        assert dialog.is_visible(), "Esc must not close a required login"
        page_shot(ui, page, "login")
        log_in(page, "kit-view", "wrong")
        wait_text(page, "login-error", "Wrong user name or password")
        assert page.input_value("#login-password") == "", "the password field is emptied"
        page_shot(ui, page, "login-wrong")
        log_in(page, "kit-none", "secret-kit-none")
        wait_text(page, "login-error", "no permission for Simple HMI")
        page_shot(ui, page, "login-no-permission")
        page.evaluate("Kit.setTheme('dark', false)")
        page_shot(ui, page, "login-dark")
        page.evaluate("Kit.setTheme('light', false)")
        log_in(page, "kit-view", "secret-kit-view")
        dialog.wait_for(state="detached")
        page.wait_for_selector('body[data-ui-ready="true"]')
        assert page.inner_text("#role") == "View only"
        storage = page.evaluate("JSON.stringify([Object.entries(sessionStorage), Object.entries(localStorage)])")
        assert "secret-" not in storage, "the password must never be stored"
        assert page.evaluate("sessionStorage.getItem('{}Source')".format(TOKEN_KEY)) == "login"
        page.click("#btn-help")
        assert page.locator("#help-menu #btn-logout").count() == 0, "Log out is in the user button's dialog now"
        page.keyboard.press("Escape")
        open_account(page, "kit-view")
        assert "not change anything" in page.inner_text("#account-role")
        page_shot(ui, page, "account")
        page.click("#btn-logout")                          # the login screen again, visible (not <body> hidden)
        page.locator("#login-user").wait_for()
        assert page.locator("#login-cancel").is_hidden() and page.locator("#btn-user").is_hidden()
        assert page.evaluate("sessionStorage.getItem({})".format(json.dumps(TOKEN_KEY))) is None
        log_in(page, "kit-view", "secret-kit-view")
        dialog.wait_for(state="detached")
        page.wait_for_selector("#role:not([hidden])")
        # the token expires: 401 -> the login again, with a notice
        page.evaluate("sessionStorage.setItem({}, {})".format(json.dumps(TOKEN_KEY),
                                                              json.dumps(fake_token("kit-view", IDM_USERS["kit-view"], -60))))
        page.reload(wait_until="load")
        dialog.wait_for()
        wait_text(page, "login-notice", "Session expired")
        assert page.evaluate("sessionStorage.getItem({})".format(json.dumps(TOKEN_KEY))) is None, "the expired token is gone"
        page_shot(ui, page, "session-expired")
        log_in(page, "kit-operate", "secret-kit-operate")
        dialog.wait_for(state="detached")
        page.wait_for_function("document.getElementById('role').textContent === 'Operator'")
        page.close()

        # ---- setting on: the anonymous view (public routes only): "View only" pill, the user button logs in
        settings = json.loads(json.dumps(original))
        settings["access"]["anonymousView"] = True
        ui.api("PUT", "/settings", settings, as_admin=True)
        page = tab()
        api_calls = []
        page.on("request", lambda r: api_calls.append(r.url) if "/api/v1/" in r.url else None)
        page.goto(ui.app.base + "/", wait_until="load")
        page.wait_for_selector('body[data-ui-ready="true"]')
        page.locator("#master-mode").wait_for(state="attached")         # values from /public/v1/hmi
        assert page.evaluate("Kit.anonymous") is True and page.locator("#login-dialog[open]").count() == 0
        assert page.inner_text("#role") == "View only" and page.locator("#role").is_visible()
        assert page.locator("#btn-user").is_visible() and page.get_attribute("#btn-user", "title") == "Log in"
        assert page.locator("#btn-settings").is_hidden()
        order = page.evaluate("[...document.querySelector('.topbar-right').children].filter(n => !n.hidden)"
                              ".map(n => n.id || n.className)")
        assert order[-4:] == ["topbar-sep", "btn-theme", "btn-user", "menu-wrap"], order
        assert not api_calls, "the anonymous view uses /public/v1 only: " + ", ".join(api_calls[:3])
        assert page.is_disabled("#master-mode") and page.is_disabled("#master-reset"), "the anonymous view writes nothing"
        page_shot(ui, page, "anonymous")
        size = page.viewport_size
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        assert page.locator("#btn-user").is_visible()
        page_shot(ui, page, "anonymous-narrow")
        page.set_viewport_size(size)
        page.click("#btn-user")                            # the login as an offer: Cancel / Esc keep the view
        dialog = page.locator("#login-dialog[open]")
        dialog.wait_for()
        assert page.locator("#login-cancel").is_visible() and page.locator("#login-account").is_hidden()
        assert "login-required" not in dialog.get_attribute("class")
        page_shot(ui, page, "anonymous-login")
        page.keyboard.press("Escape")
        dialog.wait_for(state="detached")
        page.click("#btn-user")
        log_in(page, "kit-operate", "secret-kit-operate")
        dialog.wait_for(state="detached")
        page.wait_for_function("document.getElementById('role').textContent === 'Operator'")
        assert page.evaluate("Kit.anonymous") is False
        page.wait_for_function("document.getElementById('btn-user').title === 'Logged in as kit-operate'")
        open_account(page, "kit-operate")
        page.click("#account-close")
        dialog.wait_for(state="detached")
        open_account(page, "kit-operate")
        page.click("#btn-logout")                          # back to the anonymous view
        page.wait_for_function("Kit.anonymous === true && document.getElementById('btn-user').title === 'Log in'")
        page.wait_for_function("document.getElementById('role').textContent === 'View only'")
        assert page.evaluate("sessionStorage.getItem({})".format(json.dumps(TOKEN_KEY))) is None
        # ---- switched off while someone views: the next status poll (5 s) -> the login screen
        settings["access"]["anonymousView"] = False
        ui.api("PUT", "/settings", settings, as_admin=True)
        page.locator("#login-dialog.login-required[open]").wait_for(timeout=20000)
        wait_text(page, "login-notice", "switched off")
        page_shot(ui, page, "anonymous-off")
    finally:
        ui.api("PUT", "/settings", original, as_admin=True)
        for p in pages:
            if not p.is_closed():
                p.close()


def alarms(ui, operate):
    """The Alarms page: the slave's axis error of the Motion steps (gone, waiting for its acknowledgement), the master's
    error and a velocity warning; level buttons, filter, details, acknowledging (operate)."""
    page = ui.page
    FAKE.plc.set(M + "Diag/Error", True)
    FAKE.plc.set(M + "Diag/ErrorNum", "090F0053")
    FAKE.plc.set(M + "Diag/ErrorMsg", "AxIf Init: could not read cfg of vMaster")
    FAKE.plc.set(M + "Par/Velocity", 150.0)
    page.wait_for_function("document.getElementById('alarm-badge').textContent === (" + ("'3'" if operate else "'2'") + ")")
    assert "tab-count-err" in page.get_attribute("#alarm-badge", "class")
    page.click("#tabs a[href='#alarms']")
    page.locator("#alarm-rows tr").first.wait_for()
    rows = page.locator("#alarm-rows tr")
    ids = {rows.nth(i).get_attribute("data-id") for i in range(rows.count())}
    assert ids == ({"1", "2", "3"} if operate else {"1", "2"}), ids
    text = page.inner_text("#alarm-rows")
    assert "Master axis error: 090F0053 · AxIf Init: could not read cfg of vMaster" in text, text
    assert "Master velocity setpoint 150 rpm is above 100 rpm" in text, text
    if operate:   # the Motion steps raised (and cleared) the slave's error: still listed, waiting for acknowledgement
        assert "waiting for acknowledgement" in page.inner_text("#alarm-rows tr[data-id='3']")
    assert page.inner_text("#cnt-error") == ("2" if operate else "1") and page.inner_text("#cnt-warning") == "1"
    ui.shot("alarms")
    # level buttons: warnings hidden
    page.click("#flt-warning")
    page.locator("#alarm-rows tr[data-id='2']").wait_for(state="detached")
    assert "of" in page.inner_text("#alarm-count")
    page.click("#flt-warning")
    # filter: group Slave
    page.click("#alarm-filter-btn")
    page.locator("#alarm-filter:not([hidden])").wait_for()
    page.select_option("#flt-group", "Master")
    ui.shot("alarm-filter")
    page.keyboard.press("Escape")
    page.locator("#alarm-filter").wait_for(state="hidden")
    assert page.locator("#alarm-rows tr[data-id='3']").count() == 0 and page.locator("#alarm-filter-dot").is_visible()
    page.click("#alarm-filter-btn")
    page.click("#flt-clear")
    page.click("#alarm-filter-btn")
    # details
    page.click("#alarm-rows tr[data-id='1'] .c-details button")
    page.locator("#alarm-dialog[open]").wait_for()
    assert "090F0053" in page.inner_text("#alarm-kv")
    ui.shot("alarm-details", page.locator("#alarm-dialog"))
    assert page.is_visible("#alarm-dialog-ack") and page.is_enabled("#alarm-dialog-ack") == operate
    page.click("#alarm-dialog-ok")
    page.locator("#alarm-dialog").wait_for(state="hidden")
    assert page.is_enabled("#alarm-ack-all") == operate
    if operate:
        # the gone slave error: acknowledged -> out of the list; the active master error stays, acknowledged
        page.click("#alarm-rows tr[data-id='3'] .btn-ack")
        page.locator("#alarm-rows tr[data-id='3']").wait_for(state="detached")
        page.click("#alarm-ack-all")
        page.locator("#alarm-rows tr[data-id='1'] .acked").wait_for()
        assert page.is_disabled("#alarm-ack-all")
        ui.shot("alarms-acknowledged")
    else:
        assert page.locator("#alarm-rows .btn-ack:enabled").count() == 0
    # the conditions go: the warning leaves at once, the acknowledged error too
    FAKE.plc.set(M + "Par/Velocity", 6.0)
    FAKE.plc.set(M + "Diag/Error", False)
    page.locator("#alarm-rows tr[data-id='2']").wait_for(state="detached")
    if operate:
        page.locator("#alarm-empty:not([hidden])").wait_for()
        page.locator("#alarm-badge").wait_for(state="hidden")
    else:   # nobody acknowledged the master's error: it stays
        assert page.locator("#alarm-rows tr[data-id='1']").count() == 1


def recipes(ui, configure, operate):
    """The Recipes page: list, search, the PLC's values next to the recipe's; configure: add (with Capture into the
    form), edit, duplicate, delete, capture; operate: apply (with the list of changes); CSV download/upload."""
    page = ui.page
    page.click("#tabs a[href='#recipes']")
    page.locator("#recipe-rows tr").nth(2).wait_for()
    assert page.inner_text("#recipe-count") == "3 entries"
    assert "external medium mmcblk1p1." in page.inner_text("#recipe-where")
    assert page.get_attribute("#recipe-rows tr[data-id='1']", "aria-selected") == "true"
    assert page.input_value("#recipe-name") == "Product_A"
    row = "#param-rows tr[data-key='master.acceleration'] "
    assert [page.inner_text(row + c) for c in (".c-axis", ".c-param", ".c-var")] == ["Master", "Acceleration", "Master.Par.Acceleration"]
    assert page.input_value("#rv-slave-gearRatio") == "2"
    page.wait_for_function("document.getElementById('rv-master-velocity-plc').textContent.startsWith('6')")
    assert page.locator("#param-rows tr.differs").count() >= 3, "the PLC's values differ from Product_A's"
    assert page.inner_text("#param-count") == "7 parameters"
    ui.shot("recipes")
    for sel, enabled in (("#recipe-add", configure), ("#recipe-edit", configure), ("#recipe-delete", configure),
                         ("#recipe-duplicate", configure), ("#recipe-capture", configure), ("#recipe-apply", operate),
                         ("#recipe-import", configure), ("#recipe-export", True)):
        assert page.is_enabled(sel) == enabled, sel + " vs role " + ui.role
    # search and keyboard
    page.fill("#recipe-search", "_b")
    page.wait_for_function("document.querySelectorAll('#recipe-rows tr').length === 1")
    assert page.inner_text("#recipe-count") == "1 of 3 entries"
    page.click("#recipe-search-clear")
    page.click("#recipe-rows tr[data-id='2']")
    page.keyboard.press("ArrowDown")
    assert page.input_value("#recipe-name") == "Product_C"
    page.keyboard.press("ArrowUp")
    assert page.input_value("#recipe-name") == "Product_B"
    # the parameter search: every word must match (axis, parameter, PLC variable)
    page.fill("#param-search", "slave vel")
    page.wait_for_function("document.querySelectorAll('#param-rows tr:not([hidden])').length === 1")
    assert page.inner_text("#param-count") == "1 of 7 parameters"
    page.fill("#param-search", "position")
    page.wait_for_function("document.querySelectorAll('#param-rows tr:not([hidden])').length === 2")
    ui.shot("recipe-param-search")
    page.fill("#param-search", "nothing")
    page.locator("#param-empty:not([hidden])").wait_for()
    page.click("#param-search-clear")
    assert page.locator("#param-rows tr:not([hidden])").count() == 7
    # download (everybody)
    with page.expect_download() as dl:
        page.click("#recipe-export")
    csv_text = open(dl.value.path(), encoding="utf-8-sig").read()
    assert csv_text.splitlines()[0].startswith("ID,Name,Master Acceleration") and "Product_C" in csv_text, csv_text[:200]

    if operate:   # Apply Product_B: the dialog lists what changes, the PLC gets the values
        page.click("#recipe-rows tr[data-id='2']")
        page.click("#recipe-apply")
        page.locator("#confirm-dialog[open]").wait_for()
        assert "Slave.Par.Position: 0 → 90" in page.inner_text("#confirm-list"), page.inner_text("#confirm-list")
        ui.shot("recipe-apply", page.locator("#confirm-dialog"))
        page.click("#confirm-ok")
        wait_plc(page, S + "Par/Position", 90.0)
        page.wait_for_function("document.getElementById('recipe-msg').textContent.startsWith('Applied: Product_B')")
        assert FAKE.plc.get(M + "Par/Acceleration") == 80.0
        page.wait_for_function("document.querySelectorAll('#param-rows tr.differs').length === 0")
        assert "Last applied: Product_B" in page.inner_text("#recipe-where")
    if operate:   # a recipe variable the PLC doesn't have: Apply and Capture wait for it (KNOWN-ISSUES 19)
        saved = FAKE.plc.vars.pop(M + "Par/Acceleration")
        page.wait_for_function("document.getElementById('recipe-apply').disabled")
        assert page.get_attribute("#recipe-apply", "title") == "Not in the PLC: Master.Par.Acceleration"
        assert page.is_disabled("#recipe-capture")
        if configure:
            assert page.get_attribute("#recipe-capture", "title") == "Not in the PLC: Master.Par.Acceleration"
        FAKE.plc.vars[M + "Par/Acceleration"] = saved
        page.wait_for_function("!document.getElementById('recipe-apply').disabled")
    if not configure:
        return
    # Add: a new recipe, Capture fills the form with the PLC's values, Save
    page.click("#recipe-add")
    page.locator("#recipe-form.editing").wait_for()
    assert page.input_value("#recipe-name") == "New recipe" and page.is_disabled("#recipe-apply")
    page.fill("#recipe-name", "Product_D")
    page.click("#recipe-capture")
    assert page.input_value("#rv-master-velocity") == str(FAKE.plc.get(M + "Par/Velocity")).rstrip("0").rstrip(".")
    ui.shot("recipe-new")
    page.click("#recipe-save")
    page.wait_for_function("document.getElementById('recipe-msg').textContent === 'Added: Product_D'")
    assert page.inner_text("#recipe-count") == "4 entries"
    # Edit: a bad value and a name that exists are refused with the field's message
    page.click("#recipe-edit")
    ui.allow_http(400)
    page.fill("#recipe-name", "product_a")
    page.fill("#rv-slave-gearRatio", "11")
    page.fill("#param-search", "master")                           # the bad value's row hidden: Save shows it again
    page.click("#recipe-save")
    page.locator("#recipe-name-err:not([hidden])").wait_for()
    assert "exists already" in page.inner_text("#recipe-name-err")
    page.locator("#param-rows tr:has(#rv-slave-gearRatio) .field-err:not([hidden])").wait_for()
    assert "outside 1..10" in page.inner_text("#param-rows tr:has(#rv-slave-gearRatio) .field-err")
    assert page.input_value("#param-search") == "" and page.is_visible("#rv-slave-gearRatio")
    ui.shot("recipe-edit-error")
    page.fill("#recipe-name", "Product_D")
    page.fill("#rv-slave-gearRatio", "3")
    page.fill("#rv-master-velocity", "42.5")
    page.press("#rv-master-velocity", "Enter")
    page.wait_for_function("document.getElementById('recipe-msg').textContent === 'Saved: Product_D'")
    assert page.input_value("#rv-master-velocity") == "42.5" and not page.locator("#recipe-form.editing").count()
    # Duplicate, then Delete the copy (after the question)
    page.click("#recipe-duplicate")
    page.wait_for_function("document.getElementById('recipe-name').value === 'Product_D copy'")
    page.click("#recipe-delete")
    page.locator("#confirm-dialog[open]").wait_for()
    page.click("#confirm-ok")
    page.wait_for_function("document.getElementById('recipe-count').textContent === '4 entries'")
    # Capture into Product_A: the PLC's values (after the question)
    page.click("#recipe-rows tr[data-id='1']")
    FAKE.plc.set(M + "Par/Velocity", 33.0)
    page.wait_for_function("document.getElementById('rv-master-velocity-plc').textContent.startsWith('33')")
    page.click("#recipe-capture")
    page.locator("#confirm-dialog[open]").wait_for()
    assert "Master.Par.Velocity: 50 → 33" in page.inner_text("#confirm-list")
    page.click("#confirm-ok")
    page.wait_for_function("document.getElementById('rv-master-velocity').value === '33'")
    # Upload: the downloaded CSV again (3 recipes) replaces the 4
    with open(dl.value.path(), "rb") as f:
        FAKE.upload = f.read()
    page.set_input_files("#recipe-file", dl.value.path())
    page.locator("#confirm-dialog[open]").wait_for()
    assert "all 4 recipes" in page.inner_text("#confirm-text")
    page.click("#confirm-ok")
    page.wait_for_function("document.getElementById('recipe-count').textContent === '3 entries'")
    assert "3 recipes uploaded" in page.inner_text("#recipe-msg")
