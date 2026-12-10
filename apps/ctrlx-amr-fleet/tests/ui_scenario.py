"""UI smoke scenario for tools/ui_check.py (headless Chromium); helpers: templates/python-webapp/tests/ui_scenario.py.

    python3 ../../tools/ui_check.py . --narrow          # admin: simulation, details, lock, styling, widget
    python3 ../../tools/ui_check.py . --role reader     # view: no settings (button, drawer, API); + remote access
    python3 ../../tools/ui_check.py . --role operator   # operate: no settings either (they are configure)
    python3 ../../tools/ui_check.py . --device          # installed app: screenshots only, changes nothing

Screenshots: start, details (expanded tile), follow (lock + heading-up), focus-small (zoomed far out right
after the crosshair: small AMRs keep their shape, the enlarged outline pulses), path (driven path of the first
AMR), help (menu open), tutorial / tutorial-narrow (the "Focus" step after "Show me", 1400 / 390 px wide),
styling (unsaved preview of other colors), inputs (input mode + AMR list after an upload, before Save), map-file
(map drop-down after an upload, before Save), widget (the home screen widget on its own page, same origin
as on the device).
Remote access (--role reader only: locally the API checks tokens only without APP_DEV_NO_AUTH, i.e. with --role):
the page opened without a token like an IXON web view - login (the login screen), login-wrong, login-no-permission,
login-dark, account (the user button's dialog: who, Log out), session-expired (a 401 shows the login again), anonymous /
anonymous-narrow (setting access.anonymousView: the "View only" pill, the user button logs in), anonymous-login (the
login offered there), anonymous-off (switched off while viewing).
"""

import base64
import json
import os
import re
import tempfile
import time
import urllib.error
from urllib.parse import quote

GITHUB_URL = "https://github.com/bdkautzman/ctrlx-claude-build-context/tree/main/apps/ctrlx-amr-fleet"
TOKEN_KEY = "ctrlx-amr-fleet.token"
IDM_PATH = "/identity-manager/api/v2/auth/token"
# the identity manager, simulated in the browser (page.route): the device's test users plus one without a scope of
# this app; the password is "secret-<user>" (a text that must never show up in the page's storage)
IDM_USERS = {"kit-view": ["ctrlx-amr-fleet.web.all.r"], "kit-operate": ["ctrlx-amr-fleet.web.operate.x"],
             "kit-none": ["rexroth-solutions.web.all.r"]}

WIDGET_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;font:14px system-ui,sans-serif;background:#eef0f2;color:#1f2328">
<div id="tile" style="width:420px;height:320px;margin:16px;background:#fff;border-radius:8px;padding:8px;
box-shadow:0 1px 3px rgba(0,0,0,.15)"><ctrlx-amr-fleet-widget></ctrlx-amr-fleet-widget></div>
<script src="/ctrlx-amr-fleet/widgets.js"></script></body></html>"""


def prepare(ui):
    if ui.local:   # as admin: a reader may not change settings
        ui.api("PUT", "/settings", {"simulation": {"enabled": True, "amrCount": 5}}, as_admin=True)


def run(ui):
    page = ui.page
    header_heights(ui)
    if ui.local:
        page.wait_for_function(r"/^\(\d+\)$/.test(document.getElementById('amr-count').textContent)",
                               timeout=30000)
    configure = ui.role in ("admin", "writer")   # maps, AMR list, settings (user's split 2026-11-10)
    if not configure:
        check_reader(ui)
    else:
        assert page.locator("#btn-settings").is_visible(), "a user who may configure sees the settings button"
    about_and_theme(ui)
    if page.locator("#amr-list li").count():
        details_and_lock(ui)
        path(ui)
    help_and_tutorial(ui)
    if configure and ui.local:
        styling(ui)
        inputs(ui)
        map_file(ui)
    widget(ui)
    if ui.local and ui.role == "reader":   # last: it allows HTTP 401/403/404 for the rest of the run
        remote_access(ui)


def check_reader(ui):
    page = ui.page
    assert not page.locator("#btn-settings").is_visible(), ui.role + ": no settings button"
    assert page.locator("#role").is_visible(), "role pill"
    page.evaluate("location.hash = '#settings'")
    page.reload(wait_until="load")   # the token stays in sessionStorage
    ui.wait_ready()
    assert page.locator("#drawer.open").count() == 0, ui.role + ": #settings must not open the drawer"
    for path in ("/settings", "/settings/meta", "/amr-list", "/maps"):
        try:
            ui.api("GET", path)
        except urllib.error.HTTPError as exc:
            assert exc.code == 403, (path, exc.code)
        else:
            raise AssertionError(path + " is readable for " + ui.role)


def details_and_lock(ui):
    page = ui.page
    tile = page.locator("#amr-list li").first
    tile.locator(".amr-head").click()                      # expands; must not move or lock the map
    tile.locator(".amr-details dt", has_text="Position").wait_for()
    assert page.locator("#followbar").is_hidden()
    ui.shot("details")
    tile.locator(".amr-head").click()
    assert tile.locator(".amr-details").is_hidden(), "a second click collapses the tile"
    tile.get_by_role("button", name=re.compile(r"^Center on ")).click()
    tile.get_by_role("button", name=re.compile(r"^Follow ")).click()
    page.wait_for_selector("#followbar:not([hidden])")
    page.click("#btn-zoom-in")
    ui.shot("follow")
    box = page.locator("#map").bounding_box()              # the locked AMR is in the middle of the map
    page.mouse.dblclick(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.wait_for_selector("#followbar", state="hidden")   # double-click on the locked AMR unlocks
    tile.get_by_role("button", name=re.compile(r"^Follow ")).click()
    page.wait_for_selector("#followbar:not([hidden])")
    box = page.locator("#map").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 150, y + 40, steps=6)
    page.mouse.up()
    page.wait_for_selector("#followbar", state="hidden")
    page.keyboard.press("f")
    for _ in range(5):                                     # far out: AMRs at their minimum size
        page.click("#btn-zoom-out")
    tile.get_by_role("button", name=re.compile(r"^Center on ")).click()
    shot_path = ui.out + "/{}-focus-small.png".format(ui.prefix)
    page.screenshot(path=shot_path)                        # at once: the outline pulses for 2 s only
    ui.shots.append(shot_path)
    page.keyboard.press("f")


def header_heights(ui):
    """Pills and buttons of the top bar have one height (the help button had another)."""
    boxes = ui.page.evaluate("""() => [...document.querySelectorAll('.topbar-right .pill, .topbar-right .btn')]
        .filter(e => e.getClientRects().length).map(e => [e.id, e.getBoundingClientRect().height, e.getBoundingClientRect().top])""")
    assert len({round(h, 1) for _, h, _ in boxes}) == 1 and len({round(t, 1) for _, _, t in boxes}) == 1, boxes


def path(ui):
    """Path button of the first AMR: the app's path for it (GET /fleet/path) is drawn on the map."""
    page = ui.page
    tile = page.locator("#amr-list li").first
    button = tile.get_by_role("button", name=re.compile(r"^Path of "))
    if button.is_hidden():                                 # path history 0 in the settings (device)
        return
    ident = tile.get_attribute("data-id")
    if button.get_attribute("aria-pressed") != "true":
        button.click()
    assert button.get_attribute("aria-pressed") == "true"
    assert "on" in button.get_attribute("class")
    if ui.local:                                           # the simulation drives: the path grows
        deadline = time.monotonic() + 40
        while len(ui.api("GET", "/fleet/path?id=" + quote(ident))["points"]) < 3:
            assert time.monotonic() < deadline, "no path recorded for " + ident
            time.sleep(1)
    tile.get_by_role("button", name=re.compile(r"^Center on ")).click()
    ui.shot("path")


def help_and_tutorial(ui):
    page = ui.page
    menu = page.locator("#help-menu")
    page.click("#btn-help")
    menu.wait_for()
    link = page.locator("#help-github")
    assert (link.get_attribute("href"), link.get_attribute("target")) == (GITHUB_URL, "_blank")
    ui.shot("help")
    page.keyboard.press("Escape")
    assert menu.is_hidden()
    page.click("#btn-help")
    page.click("#btn-tutorial")
    assert menu.is_hidden()
    tour = page.locator("#tour")
    tour.wait_for()
    count = int(re.search(r"of (\d+)$", page.inner_text("#tour-count")).group(1))
    titles, has_amrs = [], page.locator("#amr-list li").count() > 0
    for i in range(count):
        assert page.inner_text("#tour-count") == "Step {} of {}".format(i + 1, count)
        titles.append(page.inner_text("#tour-title"))
        if titles[-1] == "Focus" and has_amrs:
            check_ring_over(ui, page.locator("#amr-list li").first.get_by_role("button", name=re.compile(r"^Center on ")))
            page.click("#tour-try")
            ui.shot("tutorial")
        page.click("#tour-next")                           # the last one is "Done"
    assert tour.is_hidden() and page.locator("#tour-ring").is_hidden(), "Done ends the tutorial"
    assert ("Settings" in titles) == (ui.role in ("admin", "writer")), titles
    assert titles[0] == "Welcome" and titles[-1] == "Help", titles
    page.click("#btn-help")                                # keyboard: arrows step, Escape ends
    page.click("#btn-tutorial")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowLeft")
    assert page.inner_text("#tour-title") == titles[1]
    page.keyboard.press("Escape")
    assert tour.is_hidden()
    if has_amrs:
        tutorial_narrow(ui)


def tutorial_narrow(ui):
    """390 px: the list floats over the map - the tutorial opens it for the AMR steps, "Show me" closes it."""
    page = ui.page
    size = page.viewport_size
    page.set_viewport_size({"width": 390, "height": 844})
    try:
        page.click("#btn-help")
        page.click("#btn-tutorial")
        while page.inner_text("#tour-title") != "Focus":
            page.click("#tour-next")
        assert page.locator("#panel").is_visible(), "the AMR steps show the list"
        check_ring_over(ui, page.locator("#amr-list li").first.get_by_role("button", name=re.compile(r"^Center on ")))
        page.click("#tour-try")
        assert page.locator("#panel").is_hidden(), "Show me closes the floating list: the result is on the map"
        ui.shot("tutorial-narrow")
        page.click("#tour-close")
    finally:
        page.set_viewport_size(size)


def check_ring_over(ui, target):
    ring = ui.page.locator("#tour-ring")
    assert ring.is_visible(), "the step's control is marked"
    assert ring.evaluate("e => getComputedStyle(e).animationIterationCount") == "infinite", "pulses while the step is shown"
    r, t = ring.bounding_box(), target.bounding_box()
    assert r["x"] <= t["x"] and r["y"] <= t["y"] and r["x"] + r["width"] >= t["x"] + t["width"] \
        and r["y"] + r["height"] >= t["y"] + t["height"], (r, t)


def styling(ui):
    page = ui.page
    accent = "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()"
    default = page.evaluate(accent)
    page.click("#btn-settings")
    page.wait_for_selector("#f-style-accent")
    page.fill("#f-style-accent", "#d4570a")                # hex field: preview at once
    assert page.evaluate(accent) == "#d4570a", page.evaluate(accent)
    page.fill("#f-style-mapWalls", "#7a2e9e")
    page.fill("#f-style-panel", "#22272e")                 # dark panels: text stays readable?
    page.fill("#f-style-text", "#e6edf3")
    page.locator("#f-style-amrColors .btn-add").click()
    assert page.locator("#f-style-amrColors .color-item").count() == 11
    ui.shot("styling")                                     # unsaved preview, map visible left of the drawer
    page.click("#btn-revert")
    assert page.evaluate(accent) == default, "Revert restores the saved colors"
    page.fill("#f-style-accent", "#d4570a")
    page.keyboard.press("Escape")
    assert page.evaluate(accent) == default, "closing the settings drops an unsaved preview"


def inputs(ui):
    """Settings: input mode select (labels) and the AMR list - add, remove, upload a file, Save; restored after."""
    page = ui.page
    original_list = ui.api("GET", "/amr-list", as_admin=True)["ids"]
    original = ui.api("GET", "/settings", as_admin=True)     # all of it: a partial PUT resets the rest
    try:
        with page.expect_response(lambda r: r.url.endswith("/api/v1/amr-list")):   # the editor stays from styling():
            page.click("#btn-settings")                                             # wait until it is reloaded
        page.locator("#amr-list-summary").wait_for()                 # the drawer: one line + "Edit…"
        labels = page.locator("#f-fleet-input option").all_inner_texts()
        assert labels[0].startswith("One JSON node for the whole fleet") and len(labels) == 3, labels
        dialog = page.locator("#amr-list-dialog[open]")
        page.click("#btn-amr-edit")                                  # the editor is a dialog (user's note 2026-11-11)
        dialog.wait_for()
        assert page.locator("#amr-ids .amr-id").count() == len(original_list)
        page.fill("#amr-id-new", "X-1")                              # Esc drops what was changed in the dialog
        page.keyboard.press("Enter")
        page.keyboard.press("Escape")
        dialog.wait_for(state="detached")
        assert "not saved" not in page.inner_text("#amr-list-count"), "Esc keeps the list as it was"
        page.click("#btn-amr-edit")
        dialog.wait_for()
        page.fill("#amr-id-new", "AMR 5")                      # invalid: a space
        page.click("#btn-amr-add")
        assert page.locator("#amr-list-errors").is_visible()
        page.fill("#amr-id-new", "AMR-05")
        page.keyboard.press("Enter")                           # Enter adds, does not submit the form
        assert page.locator("#amr-ids .amr-id").count() == len(original_list) + 1
        assert "not saved" in page.inner_text("#amr-list-count")
        page.locator('#amr-ids .amr-id[data-id="AMR-02"] button').click()
        with tempfile.TemporaryDirectory() as tmp:
            good = os.path.join(tmp, "fleet.csv")
            with open(good, "w") as f:
                f.write("# test fleet\nT-1,one\nT-2;two\nT 3\n")
            page.set_input_files("#amr-list-file", good)
            page.wait_for_selector("#amr-list-errors:not([hidden])")   # "T 3" is not valid: nothing loaded
            assert "line 4" in page.inner_text("#amr-list-errors")
            with open(good, "w") as f:
                f.write("# test fleet\nT-1,one\nT-2;two\nT-3\n")
            page.set_input_files("#amr-list-file", good)
            page.wait_for_function("document.querySelectorAll('#amr-ids .amr-id').length === 3")
        page.locator("#amr-list-dialog .info").focus()             # its help text: an info tooltip
        ui.shot("amr-list-dialog", page.locator("#amr-list-dialog"))
        page.click("#btn-amr-done")                                 # Done keeps the changes for Save
        dialog.wait_for(state="detached")
        assert page.inner_text("#amr-list-summary") == "T-1, T-2, T-3"
        page.select_option("#f-fleet-input", "amr-fields")
        ui.shot("inputs")
        page.click("#btn-save")
        page.wait_for_function("/^Saved/.test(document.getElementById('save-state').textContent)")
        assert ui.api("GET", "/amr-list", as_admin=True)["ids"] == ["T-1", "T-2", "T-3"]
        assert ui.api("GET", "/settings", as_admin=True)["fleet"]["input"] == "amr-fields"
        assert "not saved" not in page.inner_text("#amr-list-count")
        page.keyboard.press("Escape")
    finally:
        ui.api("PUT", "/amr-list", {"ids": original_list}, as_admin=True)
        ui.api("PUT", "/settings", original, as_admin=True)


def map_file(ui):
    """Settings: map drop-down (bundled + app data maps), upload a map (name cleaned, replace asks), Save loads it.
    Local only: the upload stays in the app data (the local app runs from a temp copy)."""
    page = ui.page
    original = ui.api("GET", "/settings", as_admin=True)
    try:
        with page.expect_response(lambda r: r.url.endswith("/api/v1/maps")):
            page.click("#btn-settings")
        options = page.locator("#f-map-file option").all_inner_texts()
        assert any(o.startswith("HMI_Map.txt – bundled") for o in options), options
        assert page.input_value("#f-map-file") == original["map"]["file"]
        with tempfile.TemporaryDirectory() as tmp:
            notes = os.path.join(tmp, "notes.md")
            with open(notes, "w") as f:
                f.write("0\t0\n")
            page.set_input_files("#map-upload-file", notes)              # checked in the browser: not a .txt
            page.wait_for_selector("#map-upload-errors:not([hidden])")
            hall = os.path.join(tmp, "UI test hall.txt")                # spaces -> UI_test_hall.txt
            with open(hall, "w") as f:                                  # a 4 x 3 m room, 20 mm cells, door gap
                f.writelines("{}\t{}\n".format(x, y) for x in range(0, 4001, 20) for y in (0, 3000) if not 1000 < x < 2000 or y)
                f.writelines("{}\t{}\n".format(x, y) for y in range(20, 3000, 20) for x in (0, 4000))
            page.set_input_files("#map-upload-file", hall)
            page.wait_for_function("/uploaded/.test(document.getElementById('map-upload-note').textContent)")
            assert page.input_value("#f-map-file") == "UI_test_hall.txt"
            assert "UI test hall.txt uploaded as UI_test_hall.txt" in page.inner_text("#map-upload-note")
            page.evaluate("document.getElementById('map-upload-note').textContent = ''")
            page.set_input_files("#map-upload-file", hall)              # again: replace after the question (Kit.confirm)
            page.locator("#confirm-dialog[open]").wait_for()
            assert page.inner_text("#confirm-title") == "Replace the map?", page.inner_text("#confirm-title")
            assert "UI_test_hall.txt" in page.inner_text("#confirm-list")
            ui.shot("map-replace", page.locator("#confirm-dialog"))
            page.click("#confirm-ok")
            page.wait_for_function("/uploaded/.test(document.getElementById('map-upload-note').textContent)")
        assert page.locator("#map-upload-errors").is_hidden()
        page.evaluate("document.getElementById('f-map-file').closest('fieldset').scrollIntoView()")
        ui.shot("map-file")
        page.click("#btn-save")
        page.wait_for_function("/^Saved/.test(document.getElementById('save-state').textContent)")
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            info = ui.api("GET", "/map", as_admin=True)
            if info["file"] == "UI_test_hall.txt" and info["loaded"]:
                break
            time.sleep(0.5)
        assert info["file"] == "UI_test_hall.txt" and info["loaded"] and not info["error"], info
        assert abs(info["right"] - info["left"] - 4020) < 1, info              # 4 m + one 20 mm cell
        page.keyboard.press("Escape")
    finally:
        ui.api("PUT", "/settings", original, as_admin=True)


def about_and_theme(ui):
    """About (help menu, kit.js) and light/dark: the map keeps its colors, the panels turn dark."""
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-about")
    dialog = page.locator("#about-dialog[open]")
    dialog.wait_for()
    text = dialog.inner_text()
    for part in ("AMR Fleet View", "Version", "Author", "MIT", "AI"):
        assert part in text, "About dialog without " + part
    ui.shot("about", dialog)
    page.keyboard.press("Escape")
    dialog.wait_for(state="detached")
    page.click("#btn-theme")
    page.locator("html[data-theme=dark]").wait_for(state="attached")
    page.wait_for_timeout(500)
    ui.shot("dark")
    page.click("#btn-theme")
    page.locator("html[data-theme=light]").wait_for(state="attached")


def widget(ui):
    """The widget alone in another tab on the app's origin - on a device the ctrlX UI hosts it."""
    page = ui.new_page()
    url = ui.app.base + "/__ui-check-widget.html"          # served by the browser test, same origin as the app
    page.route(url, lambda route: route.fulfill(status=200, content_type="text/html", body=WIDGET_PAGE))
    page.add_init_script("sessionStorage.setItem('idm_token', {})".format(json.dumps(ui.app.token or "")))
    page.goto(url, wait_until="load")                      # token in sessionStorage first, as in the ctrlX UI
    w = page.locator("ctrlx-amr-fleet-widget")
    w.locator(".status").first.wait_for()
    if ui.local:
        page.wait_for_function(
            "document.querySelector('ctrlx-amr-fleet-widget').shadowRoot.querySelectorAll('li').length >= 5")
    path = ui.out + "/{}-widget.png".format(ui.prefix)
    page.locator("#tile").screenshot(path=path)
    ui.shots.append(path)
    status = w.locator(".status").get_attribute("class")
    assert "error" not in status, "widget reports an error: " + json.dumps(page.evaluate(
        "document.querySelector('ctrlx-amr-fleet-widget').shadowRoot.querySelector('.msg').textContent"))
    page.close()


def fake_token(name, scopes, seconds):
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    now = int(time.time())
    return "{}.{}.unsigned".format(b64({"alg": "none", "typ": "JWT"}),
                                   b64({"name": name, "scope": scopes, "iat": now, "exp": now + seconds}))


def fake_identity_manager(route):
    """POST/DELETE /identity-manager/api/v2/auth/token as on a device (format: reference/rest-api, tools/ctrlx.py)."""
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


def remote_access(ui):
    """Opened without the ctrlX menu (IXON web view, a bookmark): no token. The login screen (wrong password, a user
    without permission, login), a 401 -> login again, log out, and the anonymous view of setting access.anonymousView
    (and switching it off while viewing). Each in a new tab: sessionStorage is per tab, so it has no token."""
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
        assert page.locator("#login-cancel").is_hidden()
        assert page.locator("#login-notice").is_hidden()
        assert page.inner_text("#login-title") == "AMR Fleet View"
        page.keyboard.press("Escape")
        assert dialog.is_visible(), "Esc must not close a required login"
        page_shot(ui, page, "login")
        log_in(page, "kit-view", "wrong")
        wait_text(page, "login-error", "Wrong user name or password")
        assert page.input_value("#login-password") == "", "the password field is emptied"
        page_shot(ui, page, "login-wrong")
        log_in(page, "kit-none", "secret-kit-none")
        wait_text(page, "login-error", "no permission for AMR Fleet View")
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
        assert page.locator("#help-menu #btn-logout").count() == 0, "Log out is in the user button's dialog (1.2.0)"
        page.keyboard.press("Escape")
        open_account(page, "kit-view")
        assert "not change anything" in page.inner_text("#account-role")
        page_shot(ui, page, "account")
        page.click("#btn-logout")                          # no anonymous view: the login screen again, visible
        page.locator("#login-user").wait_for()             # (1.1.0 before the fix: <body> hidden, X7 2026-11-13)
        assert page.locator("#login-cancel").is_hidden() and page.locator("#btn-user").is_hidden()
        assert page.evaluate("sessionStorage.getItem({})".format(json.dumps(TOKEN_KEY))) is None
        log_in(page, "kit-view", "secret-kit-view")
        dialog.wait_for(state="detached")
        page.wait_for_selector("#role:not([hidden])")
        # ---- the token expires: 401 -> the login again, with a notice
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
        page.wait_for_function(r"/^\(\d+\)$/.test(document.getElementById('amr-count').textContent)")
        assert page.inner_text("#role") == "View only" and page.locator("#role").is_visible()
        assert page.locator("#btn-user").is_visible() and page.get_attribute("#btn-user", "title") == "Log in"
        assert page.locator("#btn-settings").is_hidden() and page.locator("#login-dialog[open]").count() == 0
        assert page.evaluate("Kit.anonymous") is True
        order = page.evaluate("[...document.querySelector('.topbar-right').children].filter(n => !n.hidden)"
                              ".map(n => n.id || n.className)")
        assert order[-4:] == ["topbar-sep", "btn-theme", "btn-user", "menu-wrap"], order
        assert not api_calls, "the anonymous view uses /public/v1 only: " + ", ".join(api_calls[:3])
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
