"""UI scenario for tools/ui_check.py - Core Connector in headless Chromium.

    python3 ../../tools/ui_check.py .                  # app started locally (Data Layer off)
    python3 ../../tools/ui_check.py . --role reader    # view: without the settings / add / remove controls;
                                                       # + the login screen (login, login-wrong, login-no-permission,
                                                       # login-dark, account, session-expired, anonymous,
                                                       # anonymous-narrow, anonymous-login, anonymous-off, browse-login,
                                                       # browse-anonymous)
    python3 ../../tools/ui_check.py . --role operator  # operate: value writes in the browser, no cores / KVD / settings
    python3 ../../tools/ui_check.py . --device         # the installed app on the default device (read-only steps)

Locally the Data Layer is off: tiles show "offline" and the browser page its "not connected" state (HTTP 503
from the API, allowed below). On a device the browser page of this device is opened, folders are expanded
through the tree, a node is selected through the address field and deselected with a click below the tree -
nothing is written there.

Help menu and tutorial: the GitHub link, every step of the start page's tutorial, its last step's "Show me"
continues the tutorial in the browser of this device, every step there, keyboard (arrows, Escape).
"""

import base64
import json
import re
import time

SNAP = "ctrlx-core-connector"
TOKEN_KEY = SNAP + ".token"
IDM_PATH = "/identity-manager/api/v2/auth/token"
# the identity manager, simulated in the browser (page.route): the device's test users plus one without a scope of
# this app; the password is "secret-<user>" (a text that must never show up in the page's storage)
IDM_USERS = {"kit-view": [SNAP + ".web.all.r"], "kit-operate": [SNAP + ".web.operate.x"],
             "kit-none": ["rexroth-solutions.web.all.r"]}

GITHUB_URL = "https://github.com/bdkautzman/ctrlx-claude-build-context/tree/main/apps/ctrlx-core-connector"

WIDGET_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;font:14px system-ui,sans-serif;background:#eef0f2;color:#1f2328">
<div id="tile" style="width:420px;height:300px;margin:16px;background:#fff;border-radius:8px;padding:8px;
box-shadow:0 1px 3px rgba(0,0,0,.15)"><ctrlx-core-connector-widget></ctrlx-core-connector-widget></div>
<script src="/ctrlx-core-connector/widgets.js"></script></body></html>"""


def prepare(ui):
    if ui.local:   # as admin: a reader may not add cores
        ui.api("POST", "/cores", {"name": "line-1", "host": "192.0.2.10", "user": "boschrexroth", "password": "x",
                                  "sslPort": 443, "skipCertificateCheck": True}, as_admin=True)


def run(ui):
    page = ui.page
    first = page.locator(".tile").first
    assert first.get_attribute("data-core") == "_local", "this device's tile comes first"
    count = page.locator("#cores-count").text_content()
    assert count.endswith(" of {} connected)".format(page.locator(".tile").count())), "count incl. this device: " + count
    assert first.locator(".btn", has_text="Remove").is_hidden(), "this device can't be removed"
    assert first.locator(".core-link").get_attribute("target") == "_blank"

    configure = ui.role in ("admin", "writer")   # cores, KVD nodes and settings (user's split 2026-11-10)
    if not configure:
        assert page.locator("#btn-settings").is_hidden() and page.locator("#btn-add").is_hidden()
        assert page.locator("#role").is_visible(), "role pill"
    else:
        settings_drawer(ui)
        add_dialog(ui)
    about(ui)
    page.click("#btn-theme")                               # light / dark (per browser)
    page.locator("html[data-theme=dark]").wait_for(state="attached")
    ui.shot("dark")
    page.click("#btn-theme")
    page.locator("html[data-theme=light]").wait_for(state="attached")

    widget(ui)
    if ui.local:
        ui.allow_http(503)   # no Data Layer locally: the browser page's API calls answer 503
    tutorial(ui)

    # a click on the tile (not on its name link) opens the Data Layer browser
    first = page.locator(".tile").first
    first.locator(".kv").click()
    page.wait_for_url("**/browse.html?core=_local")
    if ui.local:
        page.locator(".row-msg.error").wait_for()
        ui.shot("browse-offline")
        if ui.role == "reader":   # last: it allows HTTP 400/401/403/404
            login(ui)
        return
    browse_device(ui)


def settings_drawer(ui):
    page = ui.page
    page.click("#btn-settings")
    page.wait_for_selector("#drawer.open #f-general-pollIntervalMs")
    assert page.locator("#drawer .field .help").count() == 0, "help texts belong into the info tooltips"
    assert page.input_value("#f-browser-refreshMs") == "1000" or not ui.local, "the browser's read interval"
    page.wait_for_timeout(400)                             # slide-in animation
    ui.shot("settings")
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('drawer').classList.contains('open')")
    assert page.locator("#drawer-backdrop").is_hidden()


def add_dialog(ui):
    page = ui.page
    page.click("#btn-add")
    assert page.locator("#a-sslPort").count() == 0, "the port goes into the host field"
    assert page.get_attribute("#a-name", "placeholder") == "Line-8-Core"
    assert page.get_attribute("#a-host", "placeholder") == "192.168.1.1"
    sw = page.locator("#a-skipCertificateCheck")           # true/false: the kit's switch
    assert sw.get_attribute("role") == "switch" and sw.get_attribute("aria-checked") == "true"
    page.fill("#a-name", "Line-2")
    page.fill("#a-host", "192.0.2.11:8443")
    page.focus("#add-dialog .info[aria-label='HTTPS port']")   # its tooltip in the screenshot
    ui.shot("add-dialog")
    page.click("#btn-add-cancel")


def widget(ui):
    """The home screen widget alone in another tab on the app's origin - on a device the ctrlX UI hosts it."""
    page = ui.new_page()
    url = ui.app.base + "/__ui-check-widget.html"          # served by the browser test, same origin as the app
    page.route(url, lambda route: route.fulfill(status=200, content_type="text/html", body=WIDGET_PAGE))
    page.add_init_script("sessionStorage.setItem('idm_token', {})".format(json.dumps(ui.app.token or "")))
    page.goto(url, wait_until="load")                      # token in sessionStorage first, as in the ctrlX UI
    rows = 2 if ui.local else 1        # locally this device + the fake cores; a device may have no other core (the X7)
    page.wait_for_function(
        "(n) => { const w = document.querySelector('ctrlx-core-connector-widget');"
        " return w && w.shadowRoot && w.shadowRoot.querySelectorAll('li').length >= n; }", arg=rows)
    path = ui.out + "/{}-widget.png".format(ui.prefix)
    page.locator("#tile").screenshot(path=path)
    ui.shots.append(path)
    msg = page.evaluate("document.querySelector('ctrlx-core-connector-widget').shadowRoot.querySelector('.msg').textContent")
    assert not msg, "widget reports an error: " + msg
    page.close()


def browse_device(ui):
    page = ui.page
    ui.wait_ready()
    for path in ("framework", "framework/metrics"):
        page.locator('.row[data-path="{}"] .caret'.format(path)).click()
        page.wait_for_selector('.row[data-path^="{}/"]'.format(path))   # its children are shown
        ui.wait_ready()
    page.fill("#goto", "framework/metrics/system/cpu-utilisation-percent")
    page.press("#goto", "Enter")
    page.locator("pre.value").wait_for()
    page.wait_for_selector('.row.selected[data-path="framework/metrics/system/cpu-utilisation-percent"]')
    ui.shot("browse")
    if page.locator("#btn-add-node").is_visible():         # KVD runs on this device: its controls (nothing is changed)
        assert page.inner_text("#kvd-pill") == "Editable"
        kvd = ui.api("GET", "/cores/_local/kvd")
        kvd_nodes = sorted(p for p in kvd.get("nodes") or [] if "*" not in p)
        if kvd_nodes and kvd.get("running"):               # open one through the address field (may be in a folder);
            # a stopped KVD (installed, not running - the X7 2026-12-10) has none of its nodes in the Data Layer
            page.fill("#goto", kvd_nodes[0])
            page.press("#goto", "Enter")
            row = page.locator('.row.selected[data-path="{}"]'.format(kvd_nodes[0]))
            row.wait_for()
            assert row.locator(".tag-kvd svg use").get_attribute("href") == "#i-user", "a person marks user nodes"
            page.locator("#btn-delete-node").wait_for()
            ui.wait_ready()
            ui.shot("browse-kvd-node")
        page.click("#btn-add-node")
        page.fill("#n-name", "ui-check-example")
        page.select_option("#n-type", "arint32")
        ui.shot("add-node")
        page.click("#btn-node-cancel")
    # a click on the empty part of the tree deselects
    page.click("#btn-collapse")
    box = page.locator("#tree").bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] - 8)
    page.wait_for_function("!document.querySelector('#tree .row.selected')")
    assert page.input_value("#goto") == "" and "Select a node" in page.locator("#detail").text_content()
    ui.shot("browse-deselected")


def tutorial(ui):
    """Help menu, the start page's tutorial, handed over to the browser of this device, back to the start page."""
    page = ui.page
    menu = page.locator("#help-menu")
    page.click("#btn-help")
    menu.wait_for()
    link = page.locator("#help-github")
    assert (link.get_attribute("href"), link.get_attribute("target")) == (GITHUB_URL, "_blank")
    ui.shot("help")
    page.keyboard.press("Escape")
    assert menu.is_hidden()
    titles = step_through(ui, shot_at="Status of a core",
                          ring_at={"Web UI": page.locator(".tile-local .core-link")})
    assert titles[0] == "Welcome" and titles[-1] == "Data Layer browser", titles
    assert ("Add core" in titles) == ("Settings" in titles) == (ui.role in ("admin", "writer")), titles
    page.click("#tour-try")                                # "Show me": continues in the browser
    page.wait_for_url("**/browse.html?core=_local")        # ?tour=1 is taken off the address
    tour = page.locator("#tour")
    tour.wait_for()
    assert page.inner_text("#tour-title") == "Data Layer browser"
    assert page.inner_text("#tour-count").startswith("Step 1 of ")
    page.click("#tour-close")
    ui.wait_ready()
    browse_titles = step_through(ui, shot_at="Tree", act_at=None if ui.local else "Details",
                                 ring_at={"Back": page.locator("#btn-back"), "Tree": page.locator("#tree")},
                                 at_bottom=("Tree", "Details"))
    assert "Add node" in browse_titles or ui.role == "reader", "explains Add node on every core"
    assert browse_titles[0] == "Data Layer browser" and browse_titles[-1] == "Help", browse_titles
    page.click("#btn-help")                                # keyboard: arrows step, Escape ends
    page.click("#btn-tutorial")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowLeft")
    assert page.inner_text("#tour-title") == browse_titles[1]
    page.keyboard.press("Escape")
    assert tour.is_hidden() and page.locator("#tour-ring").is_hidden()
    page.go_back()
    page.wait_for_selector(".tile")
    ui.wait_ready()
    tutorial_narrow(ui)


def tutorial_narrow(ui):
    """390 px: the card fills the width at the bottom, the ring still marks the control."""
    page = ui.page
    size = page.viewport_size
    page.set_viewport_size({"width": 390, "height": 844})
    try:
        page.click("#btn-help")
        page.click("#btn-tutorial")
        while page.inner_text("#tour-title") != "Web UI":
            page.click("#tour-next")
        check_ring_over(ui, page.locator(".tile-local .core-link"))
        card = page.locator("#tour").bounding_box()
        assert card["x"] >= 0 and card["x"] + card["width"] <= 390, card
        ui.shot("tutorial-narrow")
        page.click("#tour-close")
    finally:
        page.set_viewport_size(size)


def step_through(ui, shot_at=None, act_at=None, ring_at=None, at_bottom=()):
    """Start the tutorial from the help menu, click through every step ("Done" at the end), return the titles.
    at_bottom: steps whose control the card covers only partly - the card stays at the bottom, over the ring."""
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-tutorial")
    assert page.locator("#help-menu").is_hidden()
    tour = page.locator("#tour")
    tour.wait_for()
    count = int(re.search(r"of (\d+)$", page.inner_text("#tour-count")).group(1))
    titles = []
    for i in range(count):
        assert page.inner_text("#tour-count") == "Step {} of {}".format(i + 1, count)
        titles.append(page.inner_text("#tour-title"))
        if titles[-1] in (ring_at or {}):
            check_ring_over(ui, ring_at[titles[-1]])
        if titles[-1] in at_bottom:
            assert "at-top" not in (tour.get_attribute("class") or ""), titles[-1] + ": the card stays at the bottom"
            z = page.evaluate("[document.getElementById('tour-ring'), document.getElementById('tour')]"
                              ".map(e => Number(getComputedStyle(e).zIndex))")
            assert z[0] < z[1], "the ring is under the card: {}".format(z)
        if titles[-1] == act_at:
            page.click("#tour-try")
            page.wait_for_selector("#tree .row.selected")
            ui.wait_ready()
        if titles[-1] == shot_at:
            ui.shot("tutorial-" + re.sub(r"\W+", "-", shot_at.lower()))
        if i < count - 1:
            page.click("#tour-next")
    if titles[-1] != "Data Layer browser":                  # (the start page's last step: "Show me" follows)
        page.click("#tour-next")                            # "Done"
        assert tour.is_hidden() and page.locator("#tour-ring").is_hidden(), "Done ends the tutorial"
    return titles


def check_ring_over(ui, target):
    ring = ui.page.locator("#tour-ring")
    assert ring.is_visible(), "the step's control is marked"
    assert ring.evaluate("e => getComputedStyle(e).animationIterationCount") == "infinite", "blinks while the step is shown"
    r, t = ring.bounding_box(), target.bounding_box()
    e = 2   # the ring keeps 2 px from the window's edges (a control touching them: the tree)
    assert r["x"] <= t["x"] + e and r["y"] <= t["y"] + e and r["x"] + r["width"] >= t["x"] + t["width"] - e \
        and r["y"] + r["height"] >= t["y"] + t["height"] - e, (r, t)


def about(ui):
    """Help menu -> About: name, version, author, license, AI note; Esc closes it."""
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-about")
    dialog = page.locator("#about-dialog[open]")
    dialog.wait_for()
    text = dialog.inner_text()
    for part in ("Core Connector", "Version", "Author", "MIT", "AI"):
        assert part in text, "About dialog without " + part
    ui.shot("about", dialog)
    page.keyboard.press("Escape")
    dialog.wait_for(state="detached")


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
        assert page.inner_text("#login-title") == "Core Connector"
        page.keyboard.press("Escape")
        assert dialog.is_visible(), "Esc must not close a required login"
        page_shot(ui, page, "login")
        log_in(page, "kit-view", "wrong")
        wait_text(page, "login-error", "Wrong user name or password")
        assert page.input_value("#login-password") == "", "the password field is emptied"
        page_shot(ui, page, "login-wrong")
        log_in(page, "kit-none", "secret-kit-none")
        wait_text(page, "login-error", "no permission for Core Connector")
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
        # the Data Layer browser in a new tab (no token there either): the same login screen
        browse = tab()
        browse.goto(ui.app.base + "/browse.html?core=_local", wait_until="load")
        browse.locator("#login-dialog[open]").wait_for()
        title = browse.inner_text("#login-title")          # before a login: the page's own <title> (kit.js)
        assert title == "Data Layer - Core Connector", title
        page_shot(ui, browse, "browse-login")
        log_in(browse, "kit-view", "secret-kit-view")
        browse.locator("#login-dialog[open]").wait_for(state="detached")   # closed (it stays in the DOM)
        browse.wait_for_function("document.getElementById('role').textContent === 'View only'")
        browse.locator(".row-msg.error").wait_for()        # the tree loads (locally: Data Layer off)
        assert browse.locator("#btn-user").is_visible()
        browse.close()

        # ---- setting on: the anonymous view (public routes only): "View only" pill, the user button logs in
        ui.api("PUT", "/settings", {"access": {"anonymousView": True}}, as_admin=True)   # partial: merged
        page = tab()
        api_calls, public_errors = [], []
        page.on("request", lambda r: api_calls.append(r.url) if "/api/v1/" in r.url else None)
        page.on("response", lambda r: public_errors.append((r.status, r.url.split("/public/v1")[1]))
                if "/public/v1/" in r.url and r.status >= 400 and r.status != 503 else None)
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
        # the Data Layer browser without a login: view only, the tree from /public/v1 (locally: Data Layer off)
        browse = tab()
        browse.goto(ui.app.base + "/browse.html?core=_local", wait_until="load")
        browse.wait_for_function("typeof Kit !== 'undefined' && Kit.anonymous === true")
        browse.locator(".row-msg.error").wait_for()
        assert browse.locator("#login-dialog[open]").count() == 0 and browse.inner_text("#role") == "View only"
        assert browse.locator("#btn-user").is_visible()
        page_shot(ui, browse, "browse-anonymous")
        browse.close()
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
