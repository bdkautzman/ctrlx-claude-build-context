"""UI scenario for tools/ui_check.py: www/header.js in headless Chromium. The app has no page of its own.

    python3 ../../tools/ui_check.py .                  # app started locally (Data Layer off), as admin
    python3 ../../tools/ui_check.py . --role reader    # as a user with only the view permission (also: operator, writer)

It runs on a stand-in of the ctrlX Data Layer page, so only locally; the real page is only on a device (KNOWN-ISSUES.md
"Diagnostics"). Not run by tools/check.sh: run it after changes of header.js and look at the screenshots.
"""

import base64
import json
import time

START_PAGE = False           # tools/ui_check.py: there is no /<snap>/ page to open
SNAP = "ctrlx-datalayer-tools"
# The ctrlX Data Layer page as far as header.js uses it (rexroth-automationcore 4.6: tag, class and id names, the pen's
# dialog, Home and Refresh). #pluginContainer: where the ctrlX UI puts header extensions.
DL_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Data Layer (stand-in)</title></head>
<body style="margin:0;font:16px system-ui,sans-serif">
<header style="display:flex;justify-content:flex-end;height:48px;border-bottom:1px solid #ccc"><div id="pluginContainer"
><ctrlx-datalayer-tools-header></ctrlx-datalayer-tools-header></div></header>
<dl-command-bar style="display:flex;align-items:center;height:64px;margin:16px;background:#eff1f2">
<button class="btnHome"><mat-icon onclick="go([])">Home</mat-icon></button><button id="btnRefresh"><mat-icon
onclick="refresh()">Refresh</mat-icon></button><span id="crumbs" style="padding:0 16px"></span>TOOLBAR
<span style="padding:0 16px">Settings</span></dl-command-bar>
<dl-tree-view><mat-tree></mat-tree></dl-tree-view><div class="cdk-overlay-container"></div>
<script>
const branches = ["framework", "plc", "speed"], KEY = "ctrlx.rexroth-datalayer";
const crumbs = () => [...document.querySelectorAll("bci-breadcrumb")].map((b) => b.textContent).join("/");
function tree() {
  document.querySelector("mat-tree").innerHTML = branches.map((b) => "<mat-nested-tree-node><div class=" +
    "'datalayer-tree-node'><button><span></span></button><span>" + b + "</span></div></mat-nested-tree-node>").join("");
}
function go(parts) {
  const box = document.getElementById("crumbs");
  box.replaceChildren(...parts.map((p) => { const b = document.createElement("bci-breadcrumb"); b.textContent = p; return b; }));
  if (parts.length) localStorage.setItem(KEY, JSON.stringify({ ...JSON.parse(localStorage.getItem(KEY)), lastTreeNode: parts.join("/") }));
}
function refresh() { if (!crumbs()) setTimeout(() => { branches.push("my"); tree(); }, 200); }
function pen() {
  const box = document.querySelector(".cdk-overlay-container");
  box.innerHTML = "<rexroth-path-input-dialog><input id=urlInput><button bciPrimaryButton>Navigate</button></rexroth-path-input-dialog>";
  let url = "";
  box.querySelector("input").addEventListener("input", (ev) => { url = ev.target.value; });
  box.querySelector("button").addEventListener("click", () => setTimeout(() => {
    box.replaceChildren();
    const parts = url.split("/");
    go(branches.includes(parts[0]) ? parts : []);
  }, 100));
}
tree();
const asked = new URLSearchParams(location.search).get("nodepath");
go((asked || JSON.parse(localStorage.getItem(KEY)).lastTreeNode).split("/"));
</script>
<script type="module" src="/ctrlx-datalayer-tools/header.js"></script></body></html>"""
PEN = '<button class="btnNavigate"><mat-icon onclick="pen()">Pen</mat-icon></button>'
FILLER = '<div class="filler" style="flex:1 1 auto"></div>'


def run(ui):
    if ui.local:
        header_extension(ui)


def header_extension(ui):
    """header.js on a stand-in of the ctrlX Data Layer page, with the app's answers for search and new nodes faked
    (locally there is no Data Layer)."""
    configure = ui.role in ("admin", "writer")
    base = ui.app.base.rsplit("/" + SNAP, 1)[0]
    posted, kvd = [], [True]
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
            return route.fulfill(json={"available": kvd[0], "installed": kvd[0]})
        items = [] if "q=zzz" in url else ["plc/app/Speed", "plc/app/<b>Max Speed", "speed"]
        route.fulfill(json={"items": items, "total": 120 if items else 0,
                            "index": {"ready": True, "nodes": 23302, "truncated": False, "error": None}})
    for path in ("search*", "kvd", "nodes"):
        page.route("**/" + SNAP + "/api/v1/" + path, answer)
    filler, pen = [FILLER], [PEN]
    page.route("**/automationcore/**", lambda route: route.fulfill(content_type="text/html",
                                                                   body=DL_PAGE.replace("TOOLBAR", pen[0] + filler[0])))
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
    page.evaluate("window.notReloaded = true")
    field.press("Enter")
    page.wait_for_function("crumbs() === 'plc/app/Speed'")       # through the page's own dialog, without loading again
    assert not hits.first.is_visible() and page.locator("rexroth-path-input-dialog").count() == 0

    field.fill("speed")
    hits.nth(1).click()
    page.wait_for_function("crumbs() === 'plc/app/<b>Max Speed'")
    # the page's dialogs become visible again
    page.wait_for_function("window.notReloaded && getComputedStyle(document.querySelector('.cdk-overlay-container')).opacity === '1'")

    if configure:
        new.click()
        dialog = page.get_by_role("dialog")
        address = dialog.get_by_label("Address")
        assert address.input_value() == "plc/app/<b>Max Speed/", "starts below the selected node"
        assert "restart" not in dialog.inner_text()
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
        page.wait_for_function("crumbs() === 'my/node' && window.notReloaded")     # a branch the tree did not have yet
        assert (posted[-1]["type"], posted[-1]["value"], posted[-1]["readOnly"]) == ("float32", "1.5", False)

    # KVD not installed or disabled: search only
    kvd[0] = False
    page.goto(url)
    field.wait_for()
    page.wait_for_timeout(500)
    assert new.count() == 0, "New node without KVD"
    page_shot(ui, page, "header-no-kvd")
    kvd[0] = True

    # the page without the pen (changed by an update): loaded with ?nodepath=, or through its stored last node
    pen[0] = ""
    page.goto(url)
    field.fill("speed")
    hits.first.click()
    page.wait_for_url("**/datalayer?nodepath=plc%2Fapp%2FSpeed")
    field.fill("speed")
    hits.nth(1).click()
    page.wait_for_url(url)
    page.wait_for_function("() => JSON.parse(localStorage.getItem('ctrlx.rexroth-datalayer')).lastTreeNode === "
                           "'plc/app/<b>Max Speed'")
    assert page.evaluate("JSON.parse(localStorage.getItem('ctrlx.rexroth-datalayer')).showWarnings") is True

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
    filler[0], pen[0] = FILLER, PEN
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


def page_shot(ui, page, name):
    path = ui.out + "/{}-{}.png".format(ui.prefix, name)
    page.screenshot(path=path)
    ui.shots.append(path)
