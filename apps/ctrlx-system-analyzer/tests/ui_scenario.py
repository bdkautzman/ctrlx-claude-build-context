"""UI scenario for tools/ui_check.py (headless Chromium); helpers: templates/python-webapp/tests/ui_scenario.py.

    python3 ../../tools/ui_check.py . --narrow          # admin: every page, an app + process, marker, medium
    python3 ../../tools/ui_check.py . --role reader     # view: no marker, no settings;
                                                        # + the login screen (login, login-wrong, login-no-permission,
                                                        # login-dark, account, session-expired, anonymous,
                                                        # anonymous-narrow, anonymous-login, anonymous-off)
    python3 ../../tools/ui_check.py . --role operator   # operate: markers, no settings
    python3 ../../tools/ui_check.py . --device          # installed app: screenshots of every tab, changes nothing

Locally the app analyzes the build VM itself (/proc of the VM). prepare() samples every second so the
charts have some points, and creates a folder in the local stand-in for /media as a "USB stick".
Screenshots: start, range-custom, event-hover, chart-dialog, apps-detail, apps-charts, process, leaks, events-marker, settings,
settings-error, dark, about, tutorial
(local admin); <role>-events; device: overview, apps, leaks, events, about.
"""

import base64
import json
import os
import re
import time

SNAP = "ctrlx-system-analyzer"
TOKEN_KEY = SNAP + ".token"
IDM_PATH = "/identity-manager/api/v2/auth/token"
# the identity manager, simulated in the browser (page.route): the device's test users plus one without a scope of
# this app; the password is "secret-<user>" (a text that must never show up in the page's storage)
IDM_USERS = {"kit-view": [SNAP + ".web.all.r"], "kit-operate": [SNAP + ".web.operate.x"],
             "kit-none": ["rexroth-solutions.web.all.r"]}

LOCAL_MEDIUM = "USB-TEST"


def prepare(ui):
    if not ui.local:
        return
    os.makedirs(os.path.join(ui.app.tmp, ".dev", "media", LOCAL_MEDIUM), exist_ok=True)
    settings = ui.api("GET", "/settings", as_admin=True)
    settings["collector"]["intervalSeconds"] = 1
    ui.api("PUT", "/settings", settings, as_admin=True)
    time.sleep(12)                      # a few samples for the charts


def _tab(ui, name):
    """A page (tab under the top bar, kit.js Kit.setupTabs): the hash names it."""
    ui.page.click('#tabs a[href="#{}"]'.format(name))
    ui.page.locator('[data-page="{}"]:not([hidden])'.format(name)).wait_for()
    ui.wait_ready()


def run(ui):
    page = ui.page
    if not ui.local:
        return device_tour(ui)
    if ui.role in ("reader", "operator"):          # markers = operate, settings = configure
        _tab(ui, "events")
        assert page.locator("#marker-form").is_visible() == (ui.role == "operator"), "marker form vs role"
        assert page.locator("#btn-settings").is_hidden(), "settings are for the configure role"
        ui.shot("events")
        tutorial(ui)
        if ui.role == "reader":   # last: it allows HTTP 400/401/403/404
            login(ui)
        return

    # overview: charts drawn by uPlot; legend markers are solid circles
    assert page.locator("#ch-sys-cpu canvas").count() == 1, "CPU chart"
    assert page.locator("#ch-top-mem .u-legend .u-series").count() >= 2, "top apps chart has series"
    marker = page.eval_on_selector("#ch-sys-mem .u-legend .u-series:nth-child(2) .u-marker",
                                   "m => [getComputedStyle(m).borderRadius, getComputedStyle(m).backgroundColor]")
    assert marker[0] == "50%" and marker[1] not in ("rgba(0, 0, 0, 0)", "transparent"), "legend marker " + str(marker)
    chart_hover_keeps_height(ui)
    range_presets(ui)
    event_lines(ui)
    chart_dialog(ui)
    chart_zoom(ui)

    # apps: open this app itself (it is always there), then its process and threads
    _tab(ui, "apps")
    row = page.locator("#apps-table tbody tr", has_text="this app")
    if not row.count():
        row = page.locator("#apps-table tbody tr").first
    row.click()
    ui.wait_ready()
    page.locator("#ch-app-mem canvas").wait_for()
    page.locator("#proc-table tbody tr.clickable").first.wait_for()
    ui.shot("apps-detail")
    ui.shot("apps-charts", page.locator("#app-detail .card").first)    # three charts, each with its own button
    assert page.locator("#app-detail .grid3 .chart-expand:visible").count() == 3
    page.locator("#proc-table tbody tr.clickable").first.click()
    page.locator("#proc-detail:not([hidden]) #ch-proc-cpu").wait_for()
    ui.wait_ready()
    ui.shot("process")

    # apps: the sorted column has an arrow and a bold title; a click cycles high -> low, low -> high, unsorted
    _tab(ui, "apps")
    assert _sort_state(ui, "apps-table", "rssMb") == ("down", True), "apps sorted by RSS high to low"
    sort_cycle(ui, "apps-table", "cpu", 4)

    # leaks: the table exists (too little data locally for a verdict); its columns sort the same way
    _tab(ui, "leaks")
    page.locator("#leak-table tbody tr").first.wait_for()
    sort_cycle(ui, "leak-table", "currentMb", 3)
    ui.shot("leaks")

    # events: add a marker with the real button
    _tab(ui, "events")
    page.fill("#marker-text", "UI check marker")
    page.click("#btn-marker")
    page.locator("#events-table tbody tr", has_text="UI check marker").wait_for()
    ui.shot("events-marker")

    # settings drawer: choose the local "USB stick" (refresh icon), save (the drawer closes); an invalid value
    # is rejected with a field error; true/false = a switch, help texts = info tooltips
    page.click("#btn-settings")
    page.locator("#drawer.open #f-recording-medium").wait_for()
    page.click("#btn-media-refresh")                   # the refresh icon looks for media again
    page.locator("#f-recording-medium option[value='{}']".format(LOCAL_MEDIUM)).wait_for(state="attached")
    page.select_option("#f-recording-medium", LOCAL_MEDIUM)
    assert page.get_attribute("#f-recording-threads", "role") == "switch"
    assert page.locator("#drawer .field .help").count() == 0 and page.locator("#drawer .info").count() >= 1
    ui.shot("settings")
    page.click("#btn-save")
    page.locator("#drawer.open").wait_for(state="detached")
    assert ui.api("GET", "/settings")["recording"]["medium"] == LOCAL_MEDIUM
    _tab(ui, "overview")
    page.locator("#rec-status dd", has_text=LOCAL_MEDIUM).wait_for()
    page.click("#btn-settings")
    page.locator("#drawer.open #f-collector-intervalSeconds").wait_for()
    ui.allow_http(400)
    page.fill("#f-collector-intervalSeconds", "0")
    page.click("#btn-save")
    page.locator("#settings-errors li").first.wait_for()
    ui.shot("settings-error")
    page.click("#btn-revert")
    page.click("#btn-close-settings")
    page.locator("#drawer.open").wait_for(state="detached")

    # light / dark: the charts are rebuilt in the theme's colors
    page.click("#btn-theme")
    page.locator("html[data-theme=dark]").wait_for(state="attached")
    page.locator("#ch-sys-cpu canvas").wait_for()
    ui.wait_ready()
    ui.shot("dark")
    page.click("#btn-theme")
    page.locator("html[data-theme=light]").wait_for(state="attached")
    about(ui)
    tutorial(ui)


def _overview_card_heights(ui):
    return ui.page.eval_on_selector_all("#tab-overview .card:has(.chart)",
                                        "cards => cards.map(c => Math.round(c.getBoundingClientRect().height))")


def chart_hover_keeps_height(ui):
    """The cursor over a chart shows its time and values in every legend; no card grows (user's note 2026-11-11).
    The live data can change a legend too (the busiest apps change), so a difference has to repeat 3 times."""
    page = ui.page
    box = page.locator("#ch-sys-mem .u-over").bounding_box()
    seen = []
    for _ in range(3):
        page.mouse.move(2, 2)
        page.wait_for_timeout(200)
        before = _overview_card_heights(ui)
        page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] / 2)
        page.wait_for_timeout(300)
        shown = page.locator("#ch-sys-mem .u-legend .u-series:first-child .u-value").inner_text()
        assert shown not in ("", "–"), "the legend shows no time under the cursor: " + repr(shown)
        after = _overview_card_heights(ui)
        if before == after:
            break
        seen.append((before, after))
    else:
        raise AssertionError("card heights changed with the cursor: {}".format(seen))
    page.mouse.move(2, 2)


def range_presets(ui):
    """Presets longer than the data so far are grayed out (locally: a fresh history, so only 15 min, which was picked
    instead of the default 1 h); the from/to fields show only with Custom, filled with the range shown so far."""
    page = ui.page
    assert not page.is_disabled('[data-preset="900"]') and page.get_attribute('[data-preset="900"]', "aria-pressed") == "true"
    for preset in ("3600", "21600", "86400", "604800", "2592000"):
        assert page.is_disabled('[data-preset="{}"]'.format(preset)), "preset {} s is not grayed out".format(preset)
    assert "Not enough data yet" in page.get_attribute('[data-preset="3600"]', "title")
    page.hover('[data-preset="3600"]')                  # a grayed-out preset doesn't highlight (user's note)
    page.wait_for_timeout(300)
    bg = "b => getComputedStyle(b).backgroundColor"
    assert page.eval_on_selector('[data-preset="3600"]', bg) == page.eval_on_selector("#btn-custom", bg), "hover on a grayed-out preset"
    assert page.inner_text("#range-info") == "", "no data source text in the range bar (only a clock warning)"
    assert page.locator("#custom-range").is_hidden(), "from/to only with Custom"
    page.click("#btn-custom")
    page.locator("#custom-range").wait_for()
    ui.wait_ready()
    assert page.get_attribute("#btn-custom", "aria-pressed") == "true"
    assert page.input_value("#range-from") and page.input_value("#range-to"), "from/to keep the range shown so far"
    ui.shot("range-custom", page.locator(".rangebar"))
    page.click('[data-preset="900"]')
    page.locator("#custom-range").wait_for(state="hidden")
    ui.wait_ready()


def event_lines(ui):
    """The analyzer's own start is an event line in the overview charts: the legend row under a chart names it, the
    mouse at the line shows what happened (the line is found by moving along the chart: it is close to its right end)."""
    page = ui.page
    legend = page.locator("#ch-sys-mem .ev-legend")
    assert legend.is_visible() and "analyzer started" in legend.inner_text(), "event legend: " + legend.inner_text()
    over = page.locator("#ch-sys-mem .u-over").bounding_box()
    tip = page.locator("#ch-sys-mem .ev-tip")
    y = over["y"] + over["height"] / 2
    x = over["x"] + over["width"] - 1
    while x > over["x"] and not tip.is_visible():
        page.mouse.move(x, y)
        page.wait_for_timeout(20)
        x -= 2
    assert x > over["x"], "no event box at the event line"
    # from the edge of the 5 px zone onto the line (the live chart moves it ~1 px per refresh: not at the edge)
    page.mouse.move(x - 3, y)
    page.wait_for_timeout(100)
    assert tip.is_visible(), "the event box closed on the line"
    text = tip.inner_text()
    assert "analyzer started" in text and "System Analyzer" in text and "null" not in text, text
    assert page.locator(".ev-tip:visible").count() == 1, "only the chart under the mouse shows a box"
    ui.shot("event-hover", page.locator("#ch-sys-mem").locator("xpath=.."))
    page.mouse.move(2, 2)
    tip.wait_for(state="hidden")


def chart_dialog(ui):
    """The button at the top right of a chart's card opens it large in a dialog (a click on the chart does not); it
    follows the data; Esc closes it."""
    page = ui.page
    small = page.locator("#ch-sys-mem .u-over").bounding_box()
    page.mouse.click(small["x"] + small["width"] / 2, small["y"] + small["height"] / 2)
    page.wait_for_timeout(300)
    assert page.locator("#chart-view[open]").count() == 0, "a click on the chart must not open the large view"
    assert page.eval_on_selector("#ch-sys-mem .u-over", "n => getComputedStyle(n).cursor") != "zoom-in"
    button = page.locator(".card:has(#ch-sys-mem) > .chart-expand")
    assert page.locator("#ch-sys-mem[title]").count() == 0 and button.get_attribute("title") == "Large view"
    charts = page.locator("#tab-overview .chart:has(canvas)").count()
    assert page.locator("#tab-overview .chart-expand:visible").count() == charts, "one button per chart (not on empty ones)"
    button.click()
    dialog = page.locator("#chart-view[open]")
    dialog.wait_for()
    assert "System memory" in page.inner_text("#chart-view-title")
    big = page.locator("#chart-view-plot .u-over").bounding_box()
    assert big["width"] > small["width"] * 1.3 and big["height"] > small["height"] * 1.3, "the dialog chart is not larger"
    assert page.locator("#chart-view-plot .u-legend .u-series").count() >= 3, "legend in the dialog"
    page.wait_for_timeout(1500)                          # a refresh while it is open keeps it
    assert page.locator("#chart-view-plot canvas").count() == 1
    ui.shot("chart-dialog", dialog)
    page.keyboard.press("Escape")
    dialog.wait_for(state="detached")
    # kit.js drops the large chart in the dialog's "close" event, which comes after [open] is gone (gotchas #133)
    page.locator("#chart-view-plot canvas").wait_for(state="detached", timeout=5000)


def chart_zoom(ui):
    """Kit.chart's buttons at a chart's top right: a drag over a chart zooms every chart (a custom range), Reset zoom
    goes back to the preset before; Pause holds a chart, Start lets it follow again."""
    page = ui.page
    tool = lambda chart, act: page.locator("#{} .chart-toolbar [data-act={}]".format(chart, act))  # noqa: E731
    assert tool("ch-sys-mem", "reset").is_disabled() and tool("ch-sys-mem", "start").get_attribute("aria-pressed") == "true"
    page.locator("#ch-sys-mem").scroll_into_view_if_needed()      # page.mouse does not scroll (gotchas #129)
    over = page.locator("#ch-sys-mem .u-over").bounding_box()
    y = over["y"] + over["height"] / 2
    page.mouse.move(over["x"] + over["width"] * 0.3, y)
    page.mouse.down()
    page.mouse.move(over["x"] + over["width"] * 0.7, y, steps=8)
    page.mouse.up()
    page.wait_for_function("document.getElementById('btn-custom').getAttribute('aria-pressed') === 'true'")
    ui.wait_ready()
    for chart in ("ch-sys-mem", "ch-sys-cpu"):
        assert not tool(chart, "reset").is_disabled(), chart + ": Reset zoom after a drag over another chart"
    tool("ch-sys-cpu", "reset").click()
    page.wait_for_function("document.querySelector('[data-preset=\"900\"]').getAttribute('aria-pressed') === 'true'")
    ui.wait_ready()
    assert tool("ch-sys-mem", "reset").is_disabled() and page.locator("#custom-range").is_hidden()
    tool("ch-sys-mem", "pause").click()
    assert tool("ch-sys-mem", "pause").get_attribute("aria-pressed") == "true"
    tool("ch-sys-mem", "start").click()
    assert tool("ch-sys-mem", "start").get_attribute("aria-pressed") == "true"


def _sort_state(ui, table, key):
    return tuple(ui.page.eval_on_selector('#{} th[data-sort="{}"]'.format(table, key),
                                          "th => [th.dataset.dir || '', getComputedStyle(th).fontWeight === '700']"))


def _column(ui, table, index):
    texts = ui.page.eval_on_selector_all("#{} tbody tr".format(table),
                                         "rows => rows.map(r => (r.cells[{}] || {{}}).innerText || '')".format(index))
    return [float(m.group()) for m in (re.search(r"-?\d+(\.\d+)?", t) for t in texts) if m]


def sort_cycle(ui, table, key, index):
    """Click a column title three times: high -> low (arrow down), low -> high (arrow up), unsorted (no arrow)."""
    page = ui.page
    th = page.locator('#{} th[data-sort="{}"]'.format(table, key))
    th.click()
    assert _sort_state(ui, table, key) == ("down", True), "first click: high to low"
    assert page.eval_on_selector('#{} th[data-sort="{}"]'.format(table, key),
                                 "th => getComputedStyle(th, '::after').content").find("↓") >= 0
    values = _column(ui, table, index)
    assert values == sorted(values, reverse=True), "{} not high to low: {}".format(key, values)
    th.click()
    assert _sort_state(ui, table, key) == ("up", True), "second click: low to high"
    values = _column(ui, table, index)
    assert values == sorted(values), "{} not low to high: {}".format(key, values)
    th.click()
    assert _sort_state(ui, table, key)[0] == "" and page.locator("#{} th.sorted".format(table)).count() == 0, "unsorted"


def device_tour(ui):
    """Installed app: look at every page, change nothing."""
    ui.shot("overview")
    about(ui)
    for name in ("apps", "leaks", "events"):
        _tab(ui, name)
        if name == "apps":
            row = ui.page.locator("#apps-table tbody tr", has_text="rexroth-automationcore")
            if row.count():
                row.click()
                ui.wait_ready()
                ui.page.locator("#ch-app-mem canvas, #ch-app-mem .chart-empty").first.wait_for()
        ui.shot(name)


def about(ui):
    """Help menu -> About: name, version, author, license, AI note; Esc closes it."""
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-about")
    dialog = page.locator("#about-dialog[open]")
    dialog.wait_for()
    text = dialog.inner_text()
    for part in ("System Analyzer", "Version", "Author", "MIT", "AI"):
        assert part in text, "About dialog without " + part
    ui.shot("about", dialog)
    page.keyboard.press("Escape")
    dialog.wait_for(state="detached")


def tutorial(ui):
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-tutorial")
    page.locator("#tour:not([hidden])").wait_for()
    ui.shot("tutorial")
    for _ in range(20):
        if page.locator("#tour").is_hidden():
            break
        page.click("#tour-next")
    assert page.locator("#tour").is_hidden(), "the tutorial did not end"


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
        assert page.inner_text("#login-title") == "System Analyzer"
        page.keyboard.press("Escape")
        assert dialog.is_visible(), "Esc must not close a required login"
        page_shot(ui, page, "login")
        log_in(page, "kit-view", "wrong")
        wait_text(page, "login-error", "Wrong user name or password")
        assert page.input_value("#login-password") == "", "the password field is emptied"
        page_shot(ui, page, "login-wrong")
        log_in(page, "kit-none", "secret-kit-none")
        wait_text(page, "login-error", "no permission for System Analyzer")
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
        ui.api("PUT", "/settings", {"access": {"anonymousView": True}}, as_admin=True)   # partial: merged
        page = tab()
        api_calls, public_errors = [], []
        page.on("request", lambda r: api_calls.append(r.url) if "/api/v1/" in r.url else None)
        page.on("response", lambda r: public_errors.append((r.status, r.url.split("/public/v1")[1]))
                if "/public/v1/" in r.url and r.status >= 400 else None)
        page.goto(ui.app.base + "/", wait_until="load")
        page.wait_for_selector('body[data-ui-ready="true"]')
        page.wait_for_timeout(2000)                        # the first polls of the public routes
        assert page.evaluate("Kit.anonymous") is True and page.locator("#login-dialog[open]").count() == 0
        assert page.inner_text("#role") == "View only" and page.locator("#role").is_visible()
        assert page.locator("#btn-user").is_visible() and page.get_attribute("#btn-user", "title") == "Log in"
        assert page.locator("#btn-settings").is_hidden()
        order = page.evaluate("[...document.querySelector('.topbar-right').children].filter(n => !n.hidden)"
                              ".map(n => n.id || n.className)")
        assert order[-4:] == ["topbar-sep", "btn-theme", "btn-user", "menu-wrap"], order
        assert not api_calls, "the anonymous view uses /public/v1 only: " + ", ".join(api_calls[:3])
        assert not public_errors, "a read of the anonymous view failed: " + repr(public_errors[:3])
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
        ui.api("PUT", "/settings", {"access": {"anonymousView": False}}, as_admin=True)
        page.locator("#login-dialog.login-required[open]").wait_for(timeout=20000)
        wait_text(page, "login-notice", "switched off")
        page_shot(ui, page, "anonymous-off")
    finally:
        ui.api("PUT", "/settings", {"access": {"anonymousView": False}}, as_admin=True)
        for p in pages:
            if not p.is_closed():
                p.close()
