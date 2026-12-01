"""UI scenario for tools/ui_check.py - Barcode Reader in headless Chromium.

    eval "$(./dev-env.sh)"; python3 ../../tools/ui_check.py . --narrow   # local: simulated camera (needs .dev/)
    python3 ../../tools/ui_check.py . --role reader                       # view: no camera/settings controls;
                                                                          # + the login screen (login, login-wrong,
                                                                          # login-no-permission, login-dark, account,
                                                                          # session-expired, anonymous,
                                                                          # anonymous-narrow, anonymous-login,
                                                                          # anonymous-off)
    python3 ../../tools/ui_check.py . --role operator                     # operate: read, live, continuous, reconnect
    python3 ../../tools/ui_check.py . --device [NAME]                     # the installed app (read-only steps)

Locally the app starts with the defaults (a GigE camera at 192.168.1.99 that the build VM can't stream
from): prepare() switches it to the simulated camera (Aravis' fake camera + generated codes) and makes one
read, so the start screenshot shows an image with code outlines.
Steps (local admin): Read, the history (pin an older read, back to the newest), draw a decode region with
the mouse and read inside it, clear it, the live picture, continuous reading on/off, the settings drawer
(symbology checkboxes, Discover lists the fake camera, an invalid value is rejected), light/dark, About, the tutorial.
On a device nothing is triggered (a read changes the Data Layer result nodes a PLC may watch).
"""

import base64
import json
import time

SNAP = "ctrlx-barcode-reader"
TOKEN_KEY = SNAP + ".token"
IDM_PATH = "/identity-manager/api/v2/auth/token"
# the identity manager, simulated in the browser (page.route): the device's test users plus one without a scope of
# this app; the password is "secret-<user>" (a text that must never show up in the page's storage)
IDM_USERS = {"kit-view": [SNAP + ".web.all.r"], "kit-operate": [SNAP + ".web.operate.x"],
             "kit-none": ["rexroth-solutions.web.all.r"]}


def prepare(ui):
    if not ui.local:
        return
    s = ui.api("GET", "/settings", as_admin=True)
    s["camera"]["source"] = "simulated"
    s["continuous"]["intervalMs"] = 300
    s["live"]["intervalMs"] = 200
    ui.api("PUT", "/settings", s, as_admin=True)
    first = ui.api("POST", "/read", {"wait": True}, as_admin=True)
    assert first["ok"], first


def seq(page):
    return int(page.locator("#r-seq").text_content().lstrip("#") or 0)


def run(ui):
    page = ui.page
    page.locator("#cam-pill", has_text="Camera:").wait_for()
    about(ui)
    if not ui.local:
        assert page.locator("#camera-kv dt").count() >= 1
        return
    page.locator("#r-seq", has_text="#1").wait_for()
    page.locator("#img:not([hidden])").wait_for()

    if ui.role in ("reader", "operator"):     # roles (user's split 2026-11-10): region + settings = configure
        operate = ui.role == "operator"
        for b in ("#btn-read", "#btn-live", "#btn-continuous", "#btn-reconnect"):
            assert page.locator(b).is_visible() == operate, b + " vs role " + ui.role
        for b in ("#btn-region", "#btn-settings"):
            assert page.locator(b).is_hidden(), b + " must be hidden for " + ui.role
        assert page.locator("#role").is_visible(), "role pill"
        ui.shot("role")
        tutorial(ui)
        if ui.role == "reader":   # last: it allows HTTP 400/401/403/404
            login(ui)
        return

    # read from the UI: codes in the result card, outlines on the image
    page.click("#btn-read")
    page.locator("#r-seq", has_text="#2").wait_for()
    page.locator("#result-badge.badge-ok").wait_for()
    n = page.locator("#codes li").count()
    assert n >= 1 and page.locator("#overlay polygon").count() == n, "one outline per code"
    ui.shot("read")

    # history: its own page (tab); a click on the older read shows it on the Reader page, then back to the newest
    page.click('#tabs a[href="#history"]')
    page.locator("#history-body tr").nth(1).wait_for()
    page.locator("#history-body img.thumb[src]").nth(1).wait_for()
    assert page.locator('[data-page="reader"]').is_hidden() and page.inner_text("#history-tab-count") == "2"
    ui.shot("history")
    page.locator("#history-body tr").nth(1).click()
    page.locator('[data-page="reader"]:not([hidden])').wait_for()
    page.locator("#viewing-note:not([hidden])").wait_for()
    assert page.locator("#r-seq").text_content() == "#1"
    assert page.locator("#btn-download").is_disabled(), "PNG only for the newest read"
    ui.shot("history-pinned")
    page.click("#btn-newest")
    page.locator("#r-seq", has_text="#2").wait_for()

    # decode region: drag on the image, the next read decodes only inside it
    page.click("#btn-region")
    box = page.locator("#overlay").bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.05, box["y"] + box["height"] * 0.05)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 0.6, box["y"] + box["height"] * 0.6, steps=8)
    page.mouse.up()
    page.locator("#btn-region-clear:not([hidden])").wait_for()
    assert page.locator("#overlay rect.roi").count() == 1
    page.click("#btn-read")
    page.locator("#r-seq", has_text="#3").wait_for()
    page.locator("#img-info", has_text="region").wait_for()
    ui.shot("region")

    # the camera sends only the region: image and outlines line up, a new region needs the full frame first
    s = ui.api("GET", "/settings", as_admin=True)
    s["decode"]["roi"]["onCamera"] = True
    ui.api("PUT", "/settings", s, as_admin=True)
    page.reload()
    page.locator("#img:not([hidden])").wait_for()
    before = seq(page)
    page.click("#btn-read")
    page.wait_for_function("n => Number(document.getElementById('r-seq').textContent.slice(1)) > n", arg=before)
    last = ui.api("GET", "/reader", as_admin=True)["last"]
    x, y = last["origin"]
    assert last["width"] < s["simulation"]["width"] and (x or y), last
    assert page.locator("#overlay").get_attribute("viewBox") == "{} {} {} {}".format(x, y, last["width"], last["height"])
    ui.shot("camera-region")
    page.click("#btn-region")
    page.locator("#banner", has_text="Clear it").wait_for()
    assert page.locator("#btn-region").get_attribute("aria-pressed") != "true"

    page.click("#btn-region-clear")
    page.locator("#btn-region-clear").wait_for(state="hidden")
    s = ui.api("GET", "/settings", as_admin=True)
    s["decode"]["roi"]["onCamera"] = False
    ui.api("PUT", "/settings", s, as_admin=True)

    # live picture (not decoded), then stop
    page.click("#btn-live")
    page.locator("#img-info", has_text="Live").wait_for()
    page.locator("#img-info", has_text="frame 2").wait_for()
    assert page.locator("#overlay polygon").count() == 0, "live frames are not decoded"
    ui.shot("live")
    page.click("#btn-live")
    page.locator("#btn-live[aria-pressed=false]").wait_for()

    # continuous reading: results keep coming until it is switched off
    before = seq(page)
    page.click("#btn-continuous")
    page.locator("#btn-continuous[aria-pressed=true]").wait_for()
    page.wait_for_function("n => Number(document.getElementById('r-seq').textContent.slice(1)) >= n + 2",
                           arg=before, timeout=60000)
    assert page.locator("#r-source").text_content() == "Continuous"
    page.click("#btn-continuous")
    page.locator("#btn-continuous[aria-pressed=false]").wait_for()

    # settings drawer: symbologies, discovery, an invalid value
    page.click("#btn-settings")
    page.locator("#drawer.open").wait_for()
    page.locator("#f-decode-formats input").first.wait_for()
    assert page.locator("#f-decode-formats input").count() == 19
    assert page.locator("#f-decode-formats input:checked").count() == 19
    page.locator("#drawer button", has_text="Discover").click()
    page.locator(".found li", has_text="Fake").wait_for()
    ui.shot("settings")
    ui.allow_http(400)
    page.fill("#f-live-intervalMs", "5")
    page.click("#btn-save")
    page.locator("#settings-errors li").first.wait_for()
    assert page.locator("#settings-errors li", has_text="live.intervalMs").count() == 1
    page.click("#btn-revert")
    page.click("#btn-close-settings")
    page.locator("#drawer.open").wait_for(state="detached")

    # a true/false setting is a switch; help texts are info tooltips
    page.click("#btn-settings")
    page.locator("#drawer.open").wait_for()
    switch = page.locator("#drawer [role=switch]").first
    switch.wait_for()
    assert page.locator("#drawer .field .help").count() == 0, "help texts belong into the info tooltips"
    assert page.locator("#drawer .info").count() >= 1
    page.click("#btn-close-settings")
    page.locator("#drawer.open").wait_for(state="detached")

    # light / dark (per browser), then the tutorial
    page.click("#btn-theme")
    page.locator("html[data-theme=dark]").wait_for(state="attached")
    ui.shot("dark")
    page.click("#btn-theme")
    page.locator("html[data-theme=light]").wait_for(state="attached")
    tutorial(ui)


def about(ui):
    """Help menu -> About: name, version, author, license, AI note; Esc closes it."""
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-about")
    dialog = page.locator("#about-dialog[open]")
    dialog.wait_for()
    text = dialog.inner_text()
    for part in ("Barcode Reader", "Version", "Author", "MIT", "AI"):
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
        assert page.inner_text("#login-title") == "Barcode Reader"
        page.keyboard.press("Escape")
        assert dialog.is_visible(), "Esc must not close a required login"
        page_shot(ui, page, "login")
        log_in(page, "kit-view", "wrong")
        wait_text(page, "login-error", "Wrong user name or password")
        assert page.input_value("#login-password") == "", "the password field is emptied"
        page_shot(ui, page, "login-wrong")
        log_in(page, "kit-none", "secret-kit-none")
        wait_text(page, "login-error", "no permission for Barcode Reader")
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
