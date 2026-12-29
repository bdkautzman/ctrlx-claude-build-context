"""UI scenario for tools/ui_check.py (headless Chromium); helpers: templates/python-webapp/tests/ui_scenario.py.

    python3 ../../tools/ui_check.py . --narrow          # admin: scans of 127.0.0.1, lists, profiles, downloads
    python3 ../../tools/ui_check.py . --role reader     # view: no scan start, no edits (API 403);
                                                        # + the login screen (login, login-wrong, login-no-permission,
                                                        # login-dark, account, session-expired, anonymous,
                                                        # anonymous-narrow, anonymous-login, anonymous-off)
    python3 ../../tools/ui_check.py . --role operator   # operate: start scans, no profiles / lists / settings
    python3 ../../tools/ui_check.py . --device          # installed app: screenshots of every tab, changes nothing

Locally the scans only target 127.0.0.1 (the build VM itself): a profile "local" with the app's own dev
port, which the blacklist forbids - so a scan has an alarm to show.
Screenshots: start, overview-scanned, results-detail, results-forbidden, history, profiles, profile-error,
lists, lists-edit, results-older, results-lists-changed, datalayer, settings, dark, about, tutorial (local admin); <role>-* ; device: overview, results, history,
datalayer, about.
"""

import base64
import json
import os
import time

SNAP = "ctrlx-network-scanner"
TOKEN_KEY = SNAP + ".token"
IDM_PATH = "/identity-manager/api/v2/auth/token"
# the identity manager, simulated in the browser (page.route): the device's test users plus one without a scope of
# this app; the password is "secret-<user>" (a text that must never show up in the page's storage)
IDM_USERS = {"kit-view": [SNAP + ".web.all.r"], "kit-operate": [SNAP + ".web.operate.x"],
             "kit-none": ["rexroth-solutions.web.all.r"]}


def _local_profile(port):
    return {"id": "local", "name": "Local test", "targets": "127.0.0.1", "exclude": "",
            "tcpPorts": "22, 80, 443, {}".format(port), "udpPorts": "53, 123",
            "discoverNeighbors": False, "discoverTcp": True, "discoverMulticast": False, "assumeAlive": False,
            "serviceDetection": True, "identifyAutomation": False, "resolveNames": False,
            "timeoutMs": 500, "retries": 0, "concurrency": 8, "ratePerSecond": 100, "scheduleMode": "off",
            "scheduleIntervalMinutes": 60, "scheduleTimes": "02:00", "scheduleDays": ""}


def _wait_idle(ui, timeout_s=90):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not ui.api("GET", "/scans/current", as_admin=ui.local and ui.role != "admin")["running"]:
            return
        time.sleep(1)
    raise AssertionError("scan did not finish within {} s".format(timeout_s))


def prepare(ui):
    if not ui.local:
        return
    port = ui.app.port
    settings = ui.api("GET", "/settings", as_admin=True)
    settings["profiles"].append(_local_profile(port))
    settings["lists"]["blacklist"] = [{"hosts": "", "ports": "tcp/{}".format(port), "note": "dev server port"}]
    ui.api("PUT", "/settings", settings, as_admin=True)
    ui.api("POST", "/scans", {"profile": "local"}, as_admin=True)   # a first scan for history/changes
    _wait_idle(ui)


def run(ui):
    if not ui.local:
        return device_tour(ui)
    if ui.role in ("reader", "operator"):
        return reader(ui)
    page = ui.page

    # run a scan from the overview with the real buttons
    page.select_option("#run-profile", "local")
    before = page.locator("#last-when").text_content()
    page.click("#btn-start")
    # finished = the "Last scan" card shows the new scan (not just "start button visible": that is true
    # before the first status poll after the click, too)
    page.wait_for_function("(b) => document.getElementById('last-when').textContent !== b && "
                           "!document.getElementById('btn-start').hidden", arg=before, timeout=90000)
    ui.shot("overview-scanned")

    # results: open the host, mark a port expected, filter forbidden
    page_tab(ui, "results")
    page.locator('#res-hosts tr[data-ip="127.0.0.1"]').wait_for()
    page.click('#res-hosts tr[data-ip="127.0.0.1"]')
    detail = page.locator("#res-hosts td.detail")
    detail.wait_for()
    assert detail.locator(".badge.forbidden").count() >= 1, "the dev port must be rated forbidden"
    ui.shot("results-detail")
    row22 = detail.locator("table.ports tr", has_text="tcp/22")
    if row22.count():
        row22.get_by_role("button", name="Expected").click()
        page.locator("#res-hosts td.detail table.ports tr", has_text="tcp/22").locator(".badge.badge-ok").wait_for()
        settings = ui.api("GET", "/settings")
        assert any("tcp/22" in e["ports"] for e in settings["lists"]["whitelist"]), "whitelist entry added"
    page.click('.btn-seg[data-filter="forbidden"]')
    ui.shot("results-forbidden")
    page.click('.btn-seg[data-filter="all"]')

    # downloads through fetch() + Authorization (PDF, CSV)
    for button, ext, magic in (("#btn-res-pdf", ".pdf", b"%PDF-"), ("#btn-res-csv", ".csv", b"\xef\xbb\xbfscan,")):
        with page.expect_download(timeout=60000) as info:
            page.click(button)
        dl = info.value
        assert dl.suggested_filename.endswith(ext), dl.suggested_filename
        target = os.path.join(ui.out, "local-download" + ext)
        dl.save_as(target)
        with open(target, "rb") as f:
            head = f.read(16)
        assert head.startswith(magic), (ext, head)

    # history (two scans: chart + table)
    page_tab(ui, "history")
    page.locator("#hist-chart svg").wait_for()
    ui.shot("history")
    open_older_scan(ui)

    # profiles: an invalid target is rejected with a field error, then reverted
    page_tab(ui, "profiles")
    page.locator("#prof-list li", has_text="Local test").click()
    page.wait_for_function("document.getElementById('prof-estimate').textContent.includes('address')", timeout=30000)
    ui.shot("profiles")
    ui.allow_http(400)
    page.fill("#p-targets", "300.1.1.1")
    page.click("#btn-prof-save")
    page.locator("#prof-errors li").first.wait_for()
    assert "invalid" in (page.locator("#p-targets").locator("xpath=..").get_attribute("class") or "")
    ui.shot("profile-error")
    page.click("#btn-prof-revert")

    edit_lists(ui)

    # Data Layer node table (its own page now)
    page_tab(ui, "datalayer")
    page.locator("#values-body td", has_text="scan/start").wait_for()
    ui.shot("datalayer")

    # settings drawer: generated form (no profiles / lists in it), Save closes it
    page.click("#btn-settings")
    page.locator("#drawer.open #f-scan-maxAddresses").wait_for()
    assert page.locator("#drawer [data-path^=profiles], #drawer [data-path^=lists]").count() == 0
    assert page.locator("#drawer .info").count() >= 1 and page.locator("#drawer .field .help").count() == 0
    ui.shot("settings")
    page.fill("#f-history-maxScans", "40")
    page.click("#btn-save")
    page.locator("#drawer.open").wait_for(state="detached")
    assert ui.api("GET", "/settings")["history"]["maxScans"] == 40

    # light / dark, About, the tutorial
    page.click("#btn-theme")
    page.locator("html[data-theme=dark]").wait_for(state="attached")
    page_tab(ui, "overview")
    ui.shot("dark")
    page.click("#btn-theme")
    page.locator("html[data-theme=light]").wait_for(state="attached")
    about(ui)
    tutorial(ui)


def open_older_scan(ui):
    """Open shows the scan of its row (2026-12-29: after deleting the shown scan the newest one came instead), and a
    scan that ends meanwhile does not take it away."""
    page = ui.page
    ui.api("POST", "/scans", {"profile": "local"})          # a third scan, not started on this page
    _wait_idle(ui)
    page.wait_for_function("document.querySelectorAll('#hist-body tr').length === 3", timeout=30000)
    ids = [s["id"] for s in ui.api("GET", "/scans")["scans"]]
    row = page.locator("#hist-body tr")
    row.nth(0).get_by_role("button", name="Open").click()
    page.wait_for_function("(id) => document.getElementById('res-scan').value === id", arg=ids[0])
    page_tab(ui, "history")
    row.nth(0).get_by_role("button", name="Delete the scan").click()
    page.locator("dialog[open]").get_by_role("button", name="Delete").click()
    page.wait_for_function("document.querySelectorAll('#hist-body tr').length === 2")
    row.nth(1).get_by_role("button", name="Open").click()
    page.wait_for_timeout(1500)
    assert page.input_value("#res-scan") == ids[2], "Open must show the scan of its row"
    ui.api("POST", "/scans", {"profile": "local"})
    _wait_idle(ui)
    page.wait_for_function("document.querySelectorAll('#res-scan option').length === 3", timeout=30000)
    page.wait_for_timeout(1000)
    assert page.input_value("#res-scan") == ids[2], "a finished scan must not replace an older one that is shown"


def edit_lists(ui):
    """Entries are text; the pen opens the fields (user's note 2026-12-29), Esc = back, Enter / Done = close, Save lists."""
    page = ui.page
    page_tab(ui, "lists")
    row = page.locator("#list-blacklist tr").first
    row.get_by_role("button", name="Edit this entry").wait_for()
    assert page.locator("#tab-lists tbody input").count() == 0, "no fields before the pen"
    ui.shot("lists")
    row.get_by_role("button", name="Edit this entry").click()
    note = row.get_by_label("note")
    note.fill("changed")
    note.press("Escape")
    assert "dev server port" in row.inner_text() and row.locator("input").count() == 0
    row.get_by_role("button", name="Edit this entry").click()
    note.fill("only the dev server")
    ui.shot("lists-edit")
    note.press("Enter")
    assert "only the dev server" in row.inner_text() and row.locator("input").count() == 0
    page.click('[data-add="blacklist"]')                    # an entry the app refuses opens again, marked
    page.locator("#list-blacklist tr").nth(1).get_by_label("hosts").fill("x$y")
    page.keyboard.press("Enter")
    ui.allow_http(400)
    page.click("#btn-lists-save")
    page.locator("#list-blacklist tr.invalid input").first.wait_for()
    page.locator("#list-blacklist tr").nth(1).get_by_role("button", name="Remove").click()
    page.click("#btn-lists-save")
    page.wait_for_function("document.getElementById('lists-state').textContent.startsWith('Saved')")
    assert [e["note"] for e in ui.api("GET", "/settings")["lists"]["blacklist"]] == ["only the dev server"]
    # an entry added from the results while the lists have unsaved changes: Save lists keeps both (KNOWN-ISSUES 34)
    before = ui.api("GET", "/settings")["lists"]["whitelist"]
    page.click('[data-add="whitelist"]')
    page.locator("#list-whitelist tr").last.get_by_label("hosts").fill("10.9.9.9")
    page.keyboard.press("Enter")
    page_tab(ui, "results")
    page.click('#res-hosts tr[data-ip="127.0.0.1"]')
    page.locator("#res-hosts td.detail").get_by_role("button", name="Host expected", exact=True).click()
    page.wait_for_function("document.getElementById('res-rated').textContent.includes('Added to the whitelist')")
    page_tab(ui, "lists")
    assert "unsaved" in page.inner_text("#lists-state")
    page.click("#btn-lists-save")
    page.wait_for_function("document.getElementById('lists-state').textContent.startsWith('Saved')")
    after = ui.api("GET", "/settings")["lists"]["whitelist"]
    assert [e["hosts"] for e in after if e not in before] == ["10.9.9.9", "127.0.0.1"], "an entry got lost: " + repr(after)
    # without the entry the newest scan differs from the history (the page says so), an older one keeps its rating
    row.get_by_role("button", name="Remove this entry").click()
    page.click("#btn-lists-save")
    page.locator("#list-blacklist", has_text="No entries").wait_for()
    page.wait_for_function("document.getElementById('lists-state').textContent.startsWith('Saved')")
    assert ui.api("GET", "/settings")["lists"]["blacklist"] == []
    page_tab(ui, "results")
    older = page.input_value("#res-scan")
    ids = [s["id"] for s in ui.api("GET", "/scans")["scans"]]
    assert older != ids[0], "open_older_scan left an older scan open"
    page.locator("#res-hosts .port.forbidden").first.wait_for()       # an older scan: rated as when it ran
    assert "with the whitelist / blacklist of that time" in page.inner_text("#res-rated")
    ui.shot("results-older")
    page.select_option("#res-scan", ids[0])                          # the newest: the current lists
    page.wait_for_function("document.getElementById('res-rated').textContent.includes('1 forbidden when it ran')")
    assert page.locator("#res-hosts .port.forbidden").count() == 0
    ui.shot("results-lists-changed")


def reader(ui):
    """view / operate (user's split 2026-11-10): operators start scans; profiles, lists and settings are configure."""
    page = ui.page
    operate = ui.role == "operator"
    assert page.locator("#btn-start").is_visible() == operate, "Start scan vs role " + ui.role
    assert page.locator("#run-note").is_visible() == (not operate), "the note for viewers"
    assert page.locator("#run-profile option").count() >= 1, "profiles from GET /profiles"
    for hidden in ('#tabs a[href="#profiles"]', '#tabs a[href="#lists"]', "#btn-settings"):
        assert page.locator(hidden).is_hidden(), hidden + " is for the configure role"
    if not operate:
        ui.allow_http(403)
        try:
            ui.api("POST", "/scans", {"profile": "local"})
            raise AssertionError("POST /scans must be refused for a viewer")
        except Exception as exc:   # urllib HTTPError 403
            assert "403" in str(exc), exc
    ui.shot("overview")
    page_tab(ui, "results")
    page.locator('#res-hosts tr[data-ip="127.0.0.1"]').click()
    page.locator("#res-hosts td.detail").wait_for()
    assert page.locator("#res-hosts td.detail button").count() == 0, "no list buttons below configure"
    ui.shot("results")
    page.goto(page.url.split("#")[0] + "#lists")          # a hidden page by its address: back to the first one
    ui.wait_ready()
    assert page.locator('[data-page="lists"]').is_hidden()
    tutorial(ui)
    if ui.role == "reader":   # last: it allows HTTP 400/401/403/404
        login(ui)


def device_tour(ui):
    """Installed app: look at every page, change nothing."""
    about(ui)
    for tab in ("overview", "results", "history", "datalayer"):
        page_tab(ui, tab)
        ui.shot(tab)


def page_tab(ui, name):
    """A page (tab under the top bar, kit.js Kit.setupTabs): the hash names it."""
    ui.page.click('#tabs a[href="#{}"]'.format(name))
    ui.page.locator('[data-page="{}"]:not([hidden])'.format(name)).wait_for()


def about(ui):
    """Help menu -> About: name, version, author, license, AI note; Esc closes it."""
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-about")
    dialog = page.locator("#about-dialog[open]")
    dialog.wait_for()
    text = dialog.inner_text()
    for part in ("Network Scanner", "Version", "Author", "MIT", "AI"):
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
        assert page.inner_text("#login-title") == "Network Scanner"
        page.keyboard.press("Escape")
        assert dialog.is_visible(), "Esc must not close a required login"
        page_shot(ui, page, "login")
        log_in(page, "kit-view", "wrong")
        wait_text(page, "login-error", "Wrong user name or password")
        assert page.input_value("#login-password") == "", "the password field is emptied"
        page_shot(ui, page, "login-wrong")
        log_in(page, "kit-none", "secret-kit-none")
        wait_text(page, "login-error", "no permission for Network Scanner")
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
