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
import time

SNAP = "ctrlx-datalayer-tools"
TOKEN_KEY = SNAP + ".token"
IDM_PATH = "/identity-manager/api/v2/auth/token"
# the UI kit gallery stays in the template: tools/new_app.py leaves it out of a new app (gotchas #133)
GALLERY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "www", "kit-gallery.html")
# the identity manager, simulated in the browser (page.route): the device's test users plus one without a scope of
# this app; the password is "secret-<user>" (a text that must never show up in the page's storage)
IDM_USERS = {"kit-view": [SNAP + ".web.all.r"], "kit-operate": [SNAP + ".web.operate.x"],
             "kit-none": ["rexroth-solutions.web.all.r"]}
# The ctrlX Data Layer page as far as header.js uses it (rexroth-automationcore 4.6: tag and class names); the real page
# is only on a device. #pluginContainer: where the ctrlX UI puts header extensions.
DL_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Data Layer (stand-in)</title></head>
<body style="margin:0;font:16px system-ui,sans-serif">
<header style="display:flex;justify-content:flex-end;height:48px;border-bottom:1px solid #ccc"><div id="pluginContainer"
><ctrlx-datalayer-tools-header></ctrlx-datalayer-tools-header></div></header>
<dl-command-bar style="display:flex;align-items:center;height:64px;margin:16px;background:#eff1f2">
<span style="padding:0 16px">framework &gt; metrics</span>TOOLBAR<span style="padding:0 16px">Settings</span></dl-command-bar>
<p style="margin:16px">Stand-in for the ctrlX Data Layer page</p>
<script type="module" src="/ctrlx-datalayer-tools/header.js"></script></body></html>"""
FILLER = '<div class="filler" style="flex:1 1 auto"></div>'


def run(ui):
    page = ui.page
    configure = ui.role in ("admin", "writer")
    operate = configure or ui.role == "operator"

    # pages: tabs under the top bar; Overview first, the hash names the page
    assert page.locator("#status-card").is_visible() and page.locator("#open-page").is_visible() and page.locator("#values-card").is_hidden(), "Overview first"
    assert page.get_attribute("#tabs a[href='#overview']", "aria-current") == "page"
    page.click("#tabs a[href='#values']")
    page.locator("#values-card").wait_for()
    assert page.locator("#status-card").is_hidden() and page.url.endswith("#values"), "Data Layer tab"
    ui.wait_ready()
    ui.shot("values")

    # roles: the settings button only for configure, the role pill only for the others, Edit only for operate
    assert page.locator("#btn-settings").is_visible() == configure, "settings button vs role " + ui.role
    assert page.locator("#role").is_visible() == (not configure), "role pill vs role " + ui.role
    execute = page.locator("#values-body tr", has_text="/commands/refresh-index/execute")
    assert (execute.get_by_role("button", name="Edit").count() == 1) == operate, "Edit button vs role " + ui.role
    page.click("#tabs a[href='#overview']")
    page.locator("#status-card").wait_for()
    assert page.locator("#btn-refresh").is_visible() == operate, "Refresh vs role " + ui.role
    page.click("#tabs a[href='#values']")
    page.locator("#values-card").wait_for()
    assert (page.locator("#values-body tr", has_text="/settings/active").count() == 1) == configure, \
        "settings/active is for the configure role only"

    if not configure:   # the API refuses settings too (a GET: fine on a device)
        ui.allow_http(403)
        page.evaluate("Kit.api('GET', '/settings').catch(() => null)")

    if ui.local:
        header_extension(ui)
    theme(ui, configure)
    about(ui)
    if configure:
        connection_lost(ui)
    if not ui.local:
        return  # on a device: no changes
    if ui.role == "admin" and os.path.isfile(GALLERY):
        gallery(ui)

    if operate:  # the PLC command: without a Data Layer it ends with an error, execute false resets it
        def row(name):
            return page.locator("#values-body tr", has_text="/commands/refresh-index/" + name)

        def set_execute(value):
            row("execute").get_by_role("button", name="Edit").click()
            row("execute").get_by_role("switch").click()
            row("execute").get_by_role("button", name="Set").click()
            row("execute").locator("td.val", has_text=value).wait_for()

        set_execute("true")
        row("error-text").locator("td.val", has_text="not connected").wait_for()
        ui.shot("command-error")
        set_execute("false")
        row("error-text").locator("td.val", has_text="not connected").wait_for(state="detached")

    if configure:  # settings drawer: a valid change is saved, an invalid one is rejected with a field error
        page.click("#btn-settings")
        page.locator("#drawer.open #f-index-maxNodes").wait_for()
        page.fill("#f-index-maxNodes", "60000")
        page.click("#btn-save")
        page.locator("#drawer.open").wait_for(state="detached")              # saved -> the drawer closes
        page.click("#btn-settings")
        page.locator("#drawer.open #f-index-maxNodes").wait_for()
        assert page.input_value("#f-index-maxNodes") == "60000"
        ui.allow_http(400)
        page.fill("#f-general-heartbeatIntervalMs", "5")
        page.click("#btn-save")
        page.locator("#settings-errors li").first.wait_for()                 # not saved: it stays open
        assert page.locator("#drawer.open").count() == 1
        ui.shot("settings-error")
        page.click("#btn-revert")
        # Reset to defaults asks first (Kit.confirm, a kit dialog over the drawer); Cancel keeps the settings
        page.click("#btn-defaults")
        question = page.locator("#confirm-dialog[open]")
        question.wait_for()
        assert page.inner_text("#confirm-title") == "Reset to defaults?"
        assert "btn-danger" in page.get_attribute("#confirm-ok", "class"), "Reset: a red OK button"
        assert page.evaluate("document.activeElement.id") == "confirm-cancel", "danger: Cancel has the focus"
        ui.shot("settings-reset-question")
        page.click("#confirm-cancel")
        question.wait_for(state="detached")
        assert page.locator("#drawer.open").count() == 1, "the drawer stays open"
        assert page.input_value("#f-index-maxNodes") == "60000", "Cancel: not reset"
        page.click("#btn-close-settings")
        page.locator("#drawer.open").wait_for(state="detached")

        # help texts as info tooltips; colors: shown while edited, Revert drops them, saved they hold for the page
        accent = lambda: page.evaluate("getComputedStyle(document.querySelector('.brand-mark')).backgroundColor")  # noqa: E731
        default_accent = accent()
        page.click("#btn-settings")
        page.locator("#drawer.open #f-style-accent").wait_for()
        assert page.locator("#drawer .field .help").count() == 0, "help texts belong into the info tooltips"
        tip = page.locator("#h-f-index-maxNodes")
        assert "memory" in tip.get_attribute("data-tip"), "tooltip of Most nodes"
        assert page.get_attribute("#f-index-maxNodes", "aria-describedby") == "h-f-index-maxNodes"
        tip.hover()
        page.wait_for_function("() => getComputedStyle(document.querySelector('#h-f-index-maxNodes'), '::after')"
                               ".opacity === '1'")
        ui.shot("settings-tooltip")
        page.fill("#f-style-accent", "#aa3300")
        page.wait_for_function("() => getComputedStyle(document.querySelector('.brand-mark')).backgroundColor"
                               " === 'rgb(170, 51, 0)'")
        assert page.input_value(".color-input:has(#f-style-accent) .color-picker") == "#aa3300"
        page.click("#btn-revert")
        assert accent() == default_accent, "Revert drops the color preview"
        page.fill("#f-style-accent", "#aa3300")
        page.click("#btn-save")
        page.locator("#drawer.open").wait_for(state="detached")
        assert accent() == "rgb(170, 51, 0)", "saved accent color"

    # tutorial: help menu -> Tutorial, step through to the end (steps depend on the role)
    page.click("#btn-help")
    page.click("#btn-tutorial")
    page.locator("#tour:not([hidden])").wait_for()
    ui.shot("tutorial")
    disabled_hover(ui)
    for _ in range(12):
        if page.locator("#tour").is_hidden():
            break
        page.click("#tour-next")
    assert page.locator("#tour").is_hidden(), "the tutorial did not end"

    if ui.role == "reader":   # locally the API checks tokens only with --role; last: it allows HTTP 400/401/403/404
        login(ui)


def connection_lost(ui):
    """The browser loses the connection (Playwright offline): a modal dialog over the page names the controller's
    address, Esc doesn't close it, nothing under it can be clicked, no red banner; back online it closes by itself.
    Then HTML instead of JSON (no proxy route): "The app is not there". Only the browser's side changes - nothing
    on a device. Coming back, kit.js asks GET /public/v1/status (the one route without a token): with the anonymous
    view off (a device's default) the app answers 404 - its own JSON, so "the app is there"."""
    page = ui.page
    allowed = 404 in ui.allowed_http
    ui.allow_http(404)                                   # the probe of kit.js (above), only for this test
    page.context.set_offline(True)
    try:
        page.locator("#conn-dialog[open]").wait_for(timeout=15000)
        assert page.inner_text("#conn-title") == "No connection to the controller"
        assert page.evaluate("location.hostname") in page.inner_text("#conn-text"), "names the address"
        # Esc twice, no click between: Chromium closes a modal dialog on the second one even though "cancel" is
        # prevented (gotchas #133), and its "close" event comes later - so count the closes, not only [open] at once
        page.evaluate("""() => { window.__connCloses = 0;
            document.getElementById('conn-dialog').addEventListener('close', () => window.__connCloses++); }""")
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)                       # a close event would have come in
        assert page.evaluate("window.__connCloses") == 0, "Esc does not close it (not even for a moment)"
        assert page.locator("#conn-dialog[open]").count() == 1, "Esc does not close it"
        covered = page.evaluate("""() => [...document.querySelectorAll('.topbar-right button, #tabs a')]
            .filter((b) => b.offsetParent).every((b) => {
              const r = b.getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
              return !b.contains(hit); })""")
        assert covered, "the page under the dialog can't be clicked"
        assert page.locator("#banner").is_hidden(), "no banner"
        page_shot(ui, page, "connection-lost")
    finally:
        page.context.set_offline(False)
    page.locator("#conn-dialog[open]").wait_for(state="detached", timeout=15000)
    assert page.locator("#banner").is_hidden(), "no banner afterwards"

    # no proxy route any more (the app uninstalled, gotchas #38): the ctrlX UI's HTML where the API answers JSON
    def html(route):
        route.fulfill(status=200, content_type="text/html", body="<!DOCTYPE html><title>ctrlX</title>Loading...")
    for pattern in ("**/api/v1/**", "**/public/v1/**"):
        page.route(pattern, html)
    try:
        page.locator("#conn-dialog[open]").wait_for(timeout=15000)
        assert page.inner_text("#conn-title") == "The app is not there"
    finally:
        for pattern in ("**/api/v1/**", "**/public/v1/**"):
            page.unroute(pattern)
    page.locator("#conn-dialog[open]").wait_for(state="detached", timeout=15000)
    page.wait_for_timeout(500)                           # the probe's answer has come in
    if not allowed:
        ui.allowed_http.discard(404)


def disabled_hover(ui):
    """A disabled button doesn't highlight under the mouse (kit.css; the user's UI note 2026-12-09): the tutorial's
    Back button is disabled on its first step and enabled on the second. Leaves the tutorial on step 2."""
    page = ui.page
    prev = page.locator("#tour-prev")
    bg = lambda: page.evaluate("getComputedStyle(document.getElementById('tour-prev')).backgroundColor")  # noqa: E731
    assert prev.is_disabled(), "Back on the first step of the tutorial"
    page.mouse.move(0, 0)
    plain = bg()
    prev.hover()
    assert bg() == plain, "a disabled button highlights under the mouse: " + bg()
    ui.shot("tutorial-hover-disabled", page.locator("#tour"))
    page.click("#tour-next")
    assert prev.is_enabled(), "Back on the second step of the tutorial"
    page.mouse.move(0, 0)
    assert bg() == plain
    prev.hover()
    assert bg() != plain, "an enabled button highlights under the mouse"
    page.mouse.move(0, 0)


def gallery(ui):
    """The UI kit gallery (www/kit-gallery.html, development only): every kit part light and dark (full-page
    screenshots), Kit.chart (zoom, large view), the "app not answering" dialog, Kit.confirm (OK / Esc / danger), the
    table's filter, sorting and Delete, no hover on disabled buttons."""
    page = ui.new_page(ui.app.base + "/kit-gallery.html")
    try:
        page.wait_for_selector('body[data-ui-ready="true"]')
        assert page.locator("#icons figure").count() >= 20, "the icons"
        assert page.locator("#t-body tr").count() == 5 and page.inner_text("#t-body tr:first-child td:first-child") == "Conveyor 1"

        def shot(name):
            path = ui.out + "/{}-{}.png".format(ui.prefix, name)
            page.screenshot(path=path, full_page=True)
            ui.shots.append(path)
        page.locator("#c-mem .uplot canvas").wait_for()         # uPlot from www/vendor/, loaded on first use
        page.mouse.move(0, 0)
        shot("gallery")
        page.click("#btn-theme")
        page.locator("html[data-theme=dark]").wait_for(state="attached")
        page.mouse.move(0, 0)
        shot("gallery-dark")
        page.click("#btn-theme")
        page.locator("html[data-theme=light]").wait_for(state="attached")

        # disabled buttons of every kind: no hover color (kit.css :where(:not(:disabled)):hover)
        for b in page.locator("#buttons-off button").all():
            page.mouse.move(0, 0)
            before = b.evaluate("e => getComputedStyle(e).backgroundColor")
            b.hover()
            assert b.evaluate("e => getComputedStyle(e).backgroundColor") == before, "hover on " + b.get_attribute("class")

        # Kit.chart: the legend (time + three series), the event legend; its buttons at the top right (Start | Pause,
        # Reset zoom); live the picture moves, paused it holds still; a drag zooms in and pauses; Reset zoom, double click
        assert page.locator("#c-mem .u-legend .u-series").count() == 4
        assert page.locator("#c-mem .ev-legend .ev-key").count() == 2, "two event labels"
        assert page.inner_text("#c-mem .ev-legend .ev-key >> nth=0") == "service restarted ×2", "a label twice: ×2"
        tool = lambda act, chart="#c-mem": page.locator(chart + " .chart-toolbar [data-act={}]".format(act))
        pressed = lambda act: tool(act).get_attribute("aria-pressed") == "true"
        assert pressed("start") and not pressed("pause") and tool("reset").is_disabled(), "live, Reset zoom grayed"
        page.locator("#g-chart").scroll_into_view_if_needed()
        page.mouse.move(0, 0)
        picture = lambda: page.evaluate("document.querySelector('#c-mem canvas').toDataURL()")
        before = picture()
        page.wait_for_timeout(2600)                              # a new point every 2 s
        assert picture() != before, "live: the picture moves"
        tool("pause").click()
        assert pressed("pause") and not pressed("start")
        page.mouse.move(0, 0)
        before = picture()
        page.wait_for_timeout(2600)
        assert picture() == before, "paused: the picture holds still"
        tool("start").click()
        assert pressed("start")
        box = page.locator("#c-mem .u-over").bounding_box()
        y = box["y"] + box["height"] / 2

        def drag():
            page.mouse.move(box["x"] + box["width"] * 0.3, y)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] * 0.6, y, steps=6)
            page.mouse.up()
            page.wait_for_function("!document.querySelector('#c-mem [data-act=reset]').disabled", timeout=3000)
        drag()
        assert pressed("pause"), "a zoom pauses the chart"
        tool("reset").click()
        assert tool("reset").is_disabled() and pressed("pause"), "Reset zoom: still paused"
        drag()
        page.dblclick("#c-mem .u-over")
        page.wait_for_function("document.querySelector('#c-mem [data-act=reset]').disabled", timeout=3000)
        tool("start").click()
        assert pressed("start")
        # a status refresh with the same page colors keeps the chart (no "kit:style", no rebuild: the cursor stays)
        page.evaluate("document.querySelector('#c-mem canvas').dataset.probe = '1'")
        page.evaluate("Kit.refreshStatus()")
        page.wait_for_timeout(500)
        assert page.locator("#c-mem canvas[data-probe='1']").count() == 1, "the chart was rebuilt by a status refresh"
        # the mouse at an event line: a box with its label, time and text (found by moving along the chart; paused,
        # so the line doesn't move away from the mouse with the next point)
        tool("pause").click()
        tip = page.locator("#c-mem .ev-tip")
        y = box["y"] + box["height"] / 2
        x = box["x"] + box["width"] - 1
        while x > box["x"] and not tip.is_visible():
            page.mouse.move(x, y)
            x -= 3
        assert tip.is_visible(), "no event box at an event line"
        text = tip.inner_text()
        assert "null" not in text and text.strip(), "event box: " + repr(text)
        page.mouse.move(0, 0)
        tool("start").click()
        # a chart that is not over time: Reset zoom only, the x label from the app
        assert page.locator("#c-cam .chart-toolbar [data-act]").count() == 1 and tool("reset", "#c-cam").count() == 1
        assert page.locator("#c-cam .u-legend .u-series").first.inner_text().startswith("Master")
        page.click("#g-chart .chart-expand")
        page.locator("#chart-view[open] #chart-view-plot canvas").wait_for()
        assert page.inner_text("#chart-view-title") == "Memory of three services (example)"
        assert page.locator("#chart-view .chart-toolbar [data-act]").count() == 3, "the large view has the buttons too"
        page.mouse.move(0, 0)
        path = ui.out + "/{}-gallery-chart-large.png".format(ui.prefix)
        page.screenshot(path=path)
        ui.shots.append(path)
        page.keyboard.press("Escape")
        page.locator("#chart-view[open]").wait_for(state="detached")

        # the app not answering (the gallery fakes 502 from the proxy for 10 s): the dialog, then closed by itself
        page.click("#n-noapp")
        page.locator("#conn-dialog[open]").wait_for(timeout=10000)
        assert page.inner_text("#conn-title") == "The app is not answering" and "HTTP 502" in page.inner_text("#conn-text")
        path = ui.out + "/{}-gallery-conn-noapp.png".format(ui.prefix)
        page.screenshot(path=path)
        ui.shots.append(path)
        page.locator("#conn-dialog[open]").wait_for(state="detached", timeout=20000)

        # Kit.confirm: OK, Esc, danger
        page.click("#d-ask")
        page.locator("#confirm-dialog[open]").wait_for()
        assert page.locator("#confirm-list li").count() == 2 and page.inner_text("#confirm-ok") == "Apply"
        assert "btn-danger" not in page.get_attribute("#confirm-ok", "class")
        page.click("#confirm-ok")
        page.locator("#confirm-dialog[open]").wait_for(state="detached")
        # Kit.confirm answers on the dialog's "close" event, which comes after [open] is gone (gotchas #133): wait
        wait_text(page, "d-answer", "OK (Apply)")
        page.click("#d-delete")
        page.locator("#confirm-dialog[open]").wait_for()
        assert page.locator("#confirm-list").is_hidden(), "no list without items"
        assert page.evaluate("document.activeElement.id") == "confirm-cancel"
        path = ui.out + "/{}-gallery-confirm.png".format(ui.prefix)
        page.screenshot(path=path)
        ui.shots.append(path)
        page.keyboard.press("Escape")
        page.locator("#confirm-dialog[open]").wait_for(state="detached")
        wait_text(page, "d-answer", "Cancel")

        # the table: filter by text and state, sort, Delete asks first
        page.fill("#t-search", "conveyor")
        assert page.locator("#t-body tr").count() == 2
        page.fill("#t-search", "nothing like this")
        assert page.locator("#t-body tr").count() == 0 and page.locator("#t-empty").is_visible()
        page.fill("#t-search", "")
        page.click("#t-state [data-state=failed]")
        assert page.locator("#t-body tr").count() == 1 and page.get_attribute("#t-state [data-state=failed]", "aria-pressed") == "true"
        page.click("#t-state [data-state='']")
        page.click("#t-table th[data-sort=bytes]")              # numbers: high to low first
        assert page.inner_text("#t-body tr:first-child td:first-child") == "Press"
        page.click("#t-body tr:first-child [aria-label='Delete Press']")
        page.locator("#confirm-dialog[open]").wait_for()
        page.click("#confirm-ok")
        page.locator("#confirm-dialog[open]").wait_for(state="detached")
        page.locator("#t-body tr", has_text="Press").wait_for(state="detached")   # deleted after OK
    finally:
        page.close()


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
    assert page.locator("#values-card").is_visible(), "the page from the hash (#values) after a reload"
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


def header_extension(ui):
    """header.js on a stand-in of the ctrlX Data Layer page, with the app's answers for search and new nodes faked
    (locally there is no Data Layer)."""
    configure = ui.role in ("admin", "writer")
    base = ui.app.base.rsplit("/" + SNAP, 1)[0]
    posted = []
    page = ui.new_page()
    page.set_default_timeout(15000)

    def answer(route):
        url = route.request.url
        if route.request.method == "POST":
            posted.append(route.request.post_data_json)
            bad = "bad" in posted[-1]["address"]
            body = {"title": "Invalid node", "errors": ["address: not allowed"]} if bad else {"address": posted[-1]["address"]}
            return route.fulfill(status=400 if bad else 201, json=body)
        if "/kvd" in url:
            return route.fulfill(json={"available": True, "running": True})
        items = [] if "q=zzz" in url else ["plc/app/Speed", "plc/app/<b>Max Speed", "speed"]
        route.fulfill(json={"items": items, "total": 120 if items else 0,
                            "index": {"ready": True, "nodes": 23302, "truncated": False, "error": None}})
    for path in ("search*", "kvd", "nodes"):
        page.route("**/" + SNAP + "/api/v1/" + path, answer)
    filler = [FILLER]
    page.route("**/automationcore/**", lambda route: route.fulfill(content_type="text/html",
                                                                   body=DL_PAGE.replace("TOOLBAR", filler[0])))
    level = {"reader": "all.r", "operator": "operate.x"}.get(ui.role, "all.rw")
    page.add_init_script("""sessionStorage.setItem('idm_token', {});
        if (!localStorage.getItem('ctrlx.rexroth-datalayer'))
          localStorage.setItem('ctrlx.rexroth-datalayer', '{{"lastTreeNode":"framework/metrics","showWarnings":true}}');"""
                         .format(json.dumps(ui.app.token or fake_token("x", [SNAP + ".web." + level], 3600))))
    url = base + "/automationcore/datalayer"
    page.goto(url)

    # in the toolbar; "New node" only for the configure role; results by keyboard
    field = page.locator("dl-command-bar .filler").get_by_role("combobox")
    field.wait_for()
    assert page.locator(SNAP + "-header").is_hidden(), "no header icon while the toolbar has the controls"
    new = page.get_by_role("button", name="New node")
    if configure:
        new.wait_for()
    assert new.count() == int(configure), "New node vs role " + ui.role
    field.fill("zzz")
    page.get_by_text("No node found among").wait_for()
    field.fill("speed")
    hits = page.get_by_role("option")
    hits.nth(2).wait_for()
    assert "<b>Max Speed" in hits.nth(1).inner_text(), "addresses are shown as text, never as HTML"
    page_shot(ui, page, "header-search")
    field.press("Escape")
    assert hits.count() == 0 or not hits.first.is_visible()
    field.fill("speed ")
    hits.first.wait_for()
    field.press("Enter")
    page.wait_for_url("**/datalayer?nodepath=plc%2Fapp%2FSpeed")

    # an address ?nodepath= can't take: through the page's stored last node, its other settings stay
    field.fill("speed")
    hits.nth(1).click()
    page.wait_for_url(url)
    page.wait_for_function("() => JSON.parse(localStorage.getItem('ctrlx.rexroth-datalayer')).lastTreeNode === "
                           "'plc/app/<b>Max Speed'")
    assert page.evaluate("JSON.parse(localStorage.getItem('ctrlx.rexroth-datalayer')).showWarnings") is True

    if configure:
        new.click()
        dialog = page.get_by_role("dialog")
        address = dialog.get_by_label("Address")
        assert address.input_value() == "plc/app/<b>Max Speed/", "starts below the selected node"
        address.fill("bad")
        dialog.get_by_label("Initial value").fill("1.5")
        ui.allow_http(400)
        dialog.get_by_role("button", name="Create").click()
        dialog.get_by_text("address: not allowed").wait_for()
        page_shot(ui, page, "header-new-node")
        dialog.get_by_label("Kind").select_option("Folder")
        assert dialog.get_by_label("Initial value").count() == 0 or not dialog.get_by_label("Initial value").is_visible()
        dialog.get_by_label("Kind").select_option("Variable")
        address.fill("my/node")
        dialog.get_by_role("button", name="Create").click()
        page.wait_for_url("**/datalayer?nodepath=my%2Fnode")
        assert (posted[-1]["type"], posted[-1]["value"], posted[-1]["readOnly"]) == ("float32", "1.5", False)

    # the page without that toolbar (changed by an update): the icon in the header with a panel
    filler[0] = ""
    page.goto(url)
    icon = page.get_by_role("button", name="Search Data Layer nodes")
    icon.wait_for(timeout=15000)
    icon.click()
    page.keyboard.type("speed")
    hits.first.wait_for()
    page_shot(ui, page, "header-panel")
    page.keyboard.press("Escape")                         # first the results, then the panel
    page.keyboard.press("Escape")

    # other pages of the ctrlX UI: nothing
    filler[0] = FILLER
    for other in ("/automationcore/scheduler", "/automationcore/datalayer"):
        page.goto(base + other)
        page.wait_for_timeout(1500)
        assert page.get_by_role("combobox").count() == int(other.endswith("datalayer")), other
    # a user without a role of this app: nothing
    page.add_init_script("sessionStorage.setItem('idm_token', {})".format(json.dumps(fake_token("x", ["other.all.r"], 60))))
    page.goto(url)
    page.wait_for_timeout(1500)
    assert page.get_by_role("combobox").count() == 0, "nothing without a role of this app"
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
        assert page.inner_text("#login-title") == "Data Layer Tools"
        page.evaluate("""() => { window.__loginCloses = 0;
            document.getElementById('login-dialog').addEventListener('close', () => window.__loginCloses++); }""")
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")                     # the second one closed it in Chromium (gotchas #133)
        page.wait_for_timeout(300)                        # a close event would have come in
        assert page.evaluate("window.__loginCloses") == 0, "Esc must not close a required login (not even for a moment)"
        assert dialog.is_visible(), "Esc must not close a required login"
        page_shot(ui, page, "login")
        log_in(page, "kit-view", "wrong")
        wait_text(page, "login-error", "Wrong user name or password")
        assert page.input_value("#login-password") == "", "the password field is emptied"
        page_shot(ui, page, "login-wrong")
        log_in(page, "kit-none", "secret-kit-none")
        wait_text(page, "login-error", "no permission for Data Layer Tools")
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
        page.locator("#values-body tr", has_text="/index/node-count").wait_for(state="attached")   # from /public/v1
        assert page.evaluate("Kit.anonymous") is True and page.locator("#login-dialog[open]").count() == 0
        assert page.inner_text("#role") == "View only" and page.locator("#role").is_visible()
        assert page.locator("#btn-user").is_visible() and page.get_attribute("#btn-user", "title") == "Log in"
        assert page.locator("#btn-settings").is_hidden()
        order = page.evaluate("[...document.querySelector('.topbar-right').children].filter(n => !n.hidden)"
                              ".map(n => n.id || n.className)")
        assert order[-4:] == ["topbar-sep", "btn-theme", "btn-user", "menu-wrap"], order
        assert not api_calls, "the anonymous view uses /public/v1 only: " + ", ".join(api_calls[:3])
        page.click("#tabs a[href='#values']")
        page.locator("#values-body tr", has_text="/index/node-count").wait_for()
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
