"""UI scenario for tools/ui_check.py: www/header.js and the page www/index.html (toolkit.js) in headless Chromium.

    python3 ../../tools/ui_check.py .                  # app started locally (Data Layer off), as admin
    python3 ../../tools/ui_check.py . --role reader    # as a user with only the view permission (also: operator, writer)

It runs on stand-ins of the ctrlX Data Layer, Logbook and Storage pages, so only locally; the real pages are only on a device (KNOWN-ISSUES.md
"Diagnostics"). Not run by tools/check.sh: run it after changes of header.js and look at the screenshots.
"""

import base64
import json
import time
import urllib.parse

START_PAGE = False           # tools/ui_check.py: toolkit() opens the page itself, in a frame like the ctrlX UI
SNAP = "ctrlx-os-toolkit"
# The ctrlX Data Layer page as far as header.js uses it (rexroth-automationcore 4.6: tag, class and id names, the pen's
# dialog, Home and Refresh). #pluginContainer: where the ctrlX UI puts header extensions.
DL_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Data Layer (stand-in)</title></head>
<body style="margin:0;font:16px system-ui,sans-serif">
<header style="display:flex;justify-content:flex-end;height:48px;border-bottom:1px solid #ccc"><div id="pluginContainer"
><ctrlx-os-toolkit-header></ctrlx-os-toolkit-header></div></header>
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
<script type="module" src="/ctrlx-os-toolkit/header.js"></script></body></html>"""
PEN = '<button class="btnNavigate"><mat-icon onclick="pen()">Pen</mat-icon></button>'
FILLER = '<div class="filler" style="flex:1 1 auto"></div>'

# The ctrlX Logbook, tab History, as far as logbook.js uses it (rexroth-deviceadmin 4.6). Its table asks the (faked)
# Logbook API like the real one: always with a filter, "search" is null or the column filters.
LOG_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Logbook (stand-in)</title><style>
bci-commandbar { display:flex; align-items:center; height:64px; background:#eff1f2 } mat-row, mat-header-row { display:flex; box-sizing:border-box } mat-header-row { height:48px; border-bottom:1px solid #000 }
cdk-virtual-scroll-viewport { display:block; position:relative; height:450px; overflow:auto } .cdk-virtual-scroll-content-wrapper { position:absolute; top:0; left:0; right:0 } mat-table { display:block }
mat-cell { display:flex; flex:1 1 0; min-width:0; align-items:center; border-bottom:1px solid #999 } .multiLine, .multiLine > div { width:100% }
.longText { display:block; white-space:nowrap; overflow:hidden; text-overflow:ellipsis } mat-cell { white-space:pre-line } .pointer { display:block; height:24px }
</style></head><body style="margin:0;font:16px system-ui,sans-serif">
<header style="display:flex;justify-content:flex-end;height:48px;border-bottom:1px solid #ccc"><div id="pluginContainer"
><ctrlx-os-toolkit-header></ctrlx-os-toolkit-header></div></header><button onclick="setTimeout(gear, 100)">Gear</button><main style="padding:16px"></main><div id="overlay" style="position:fixed;top:200px;left:300px;background:#fff"></div>
<script>
window.original = XMLHttpRequest.prototype.open;
window.columns = null; window.loading = 0; window.block = 500;
function get(what, limit) {
  return new Promise((done) => { const x = new XMLHttpRequest();
    x.open("GET", "/logbook/api/v2/" + what + "?limit=" + (limit || window.block) + "&fields=__CURSOR&filter=%7B%22%24and%22%3A%5B%5D%7D&search=" + encodeURIComponent(JSON.stringify(window.columns)));
    x.onloadend = () => done(x.status === 200 ? JSON.parse(x.responseText) : null); x.send(); });
}
async function download() { window.file = null; window.block = 10000;                 // the real page keeps it, too
  window.file = [await get("entry_count"), ((await get("query", 10000)) || { entries: [] }).entries.length]; }
async function load() {
  if (window.loading) return;                          // like the real page: Refresh is ignored while it reads
  window.loading = 1;
  const query = get("query"), number = await get("entry_count"), found = await query;
  window.loading = 0;
  document.querySelector(".count").textContent = (number || 0) + " items";
  window.entries = (found && found.entries) || [];
  rows();
}
// Like the real table: only the rows in view, each with the same height (3 lines, without Developer view 2)
const lines = () => (document.querySelector("rexroth-default-log-page") && !window.expanded ? 2 : 3);
function rows() {
  const view = document.querySelector("cdk-virtual-scroll-viewport");
  if (!view) return;
  const n = lines(), h = 24 * n + 8, first = Math.max(0, Math.floor(view.scrollTop / h) - 3), last = Math.ceil((view.scrollTop + view.clientHeight) / h) + 3;
  const three = (list) => "<div class=multiLine><div style='display:inline-grid'>" + list.slice(0, n).map((x) => "<span class=longText>" + (x || "\u200d") + "</span>").join("") + "</div></div>";
  const cell = (name, html) => "<mat-cell class='mat-column-" + name + "'>" + html + "</mat-cell>";
  view.querySelector(".cdk-virtual-scroll-spacer").style.height = window.entries.length * h + "px";
  view.firstElementChild.style.transform = "translateY(" + first * h + "px)";
  view.querySelector("mat-table").innerHTML = window.entries.slice(first, last).map((e, i) => "<mat-row style='height:" + h + "px'>" +
    cell("pos", "<span>" + (first + i + 1) + "</span>") + cell("level", "<div class=colLevel><mat-icon class='levelIcon bosch-ic-alert-info'>i</mat-icon></div>") +
    cell("date", " 12/28/2026\\n11:03:57.931 AM ") + cell("code", "<div class=multiLine>" + [e.code, "", ""].slice(0, n).map((c, k) => k < 2 ? "<a class=pointer onclick='window.linked=1'><span>" + (c || "") + "</span></a>" : "<span>\u200d</span>").join("") + "</div>") +
    cell("desc", three([e.mainTitle, e.detailedTitle, e.dynamicDescription])) + cell("source", three([e.entity, "", "init.scope"])) + cell("userId", e.userId) +
    cell("actions", "") + cell("bookmark", "<button onclick='window.marked=1'><mat-icon>m</mat-icon></button>") + "</mat-row>").join("");
}
window.addEventListener("resize", () => rows());
function gear() {                                             // like Angular: Apply enabled only for its own changes
  document.getElementById("overlay").innerHTML = "<rexroth-show-settings><form><mat-slide-toggle class='mat-mdc-slide-toggle-checked' id=t0>" +
    "<button type=button role=switch id=b0 class='mdc-switch--selected' aria-checked=true aria-labelledby=l0>o</button><label id=l0 for=b0>Developer view</label>" +
    "</mat-slide-toggle><p class=info-line>(Further diagnostics)</p></form><mat-dialog-actions><button class=button-primary disabled " +
    "onclick='document.getElementById(`overlay`).innerHTML=``'>Apply</button><button onclick='document.getElementById(`overlay`).innerHTML=``'>Cancel</button></mat-dialog-actions></rexroth-show-settings>";
}
function tab(name, view = "develop") {
  history.pushState(null, "", "/diagnostics/logbook/" + view + "/" + name);
  document.querySelector("main").innerHTML = name !== "logs" ? "<p>" + name + "</p>" : "<rexroth-" + view + "-log-page><bci-commandbar>" +
    "<span class=count></span>BAR<button onclick='REFRESH'><span class='ctrlx-ic-refresh'>Refresh</span></button>" +
    "<button>Download</button><div class='downloadMenu'><button role=menuitem disabled onclick='download()'>filtered</button><button role=menuitem onclick='download()'>all</button></div>" + (view === "develop" ? "" : "<div><button onclick='window.expanded=1;rows()'><mat-icon class=ctrlx-ic-expand-all>+</mat-icon></button></div>") +
    "<button onclick='window.eye=1' aria-label=Columns><mat-icon class=Bosch-Ic-show>eye</mat-icon></button></bci-commandbar>" +
    "<div id=idListContainer><mat-header-row>" + [["pos", ""], ["level", "Level"], ["date", "Date"], ["code", "Code"], ["desc", "Description"], ["source", "Source"], ["userId", "User ID"], ["actions", "Actions"], ["bookmark", ""]]
      .map(([name, text]) => "<mat-header-cell class='mat-column-" + name + "'>" + text + (["code", "desc", "source"].includes(name) ? "<div class=native style='width:20px'><button class=filterButton onclick='window.filter=1'><mat-icon class='filterIcon'></mat-icon></button></div>" : "") + "</mat-header-cell>").join("") +
    "</mat-header-row><cdk-virtual-scroll-viewport onscroll='rows();if(this.scrollTop>this.scrollHeight-this.offsetHeight-200)window.next=1'><div class=cdk-virtual-scroll-content-wrapper style='transform:translateY(0px)'><mat-table></mat-table></div>" +
    "<div class=cdk-virtual-scroll-spacer></div></cdk-virtual-scroll-viewport></div></rexroth-" + view + "-log-page>";
  window.expanded = 0;
  if (name === "logs") load();
}
tab("logs");
</script><script type="module" src="/ctrlx-os-toolkit/header.js"></script></body></html>"""
LOG_BAR = "<div class='fill-space' style='flex:1 1 auto'></div>"
LOG_ENTRIES = [
    {"userId": "", "mainTitle": "kvd: running " + "with a long description that does not fit into one line of the table " * 3},
    {"userId": "boschrexroth", "mainTitle": "Security: User login", "code": "080A0300", "mainDiagnosisCode": "080A0300", "detailedTitle": "Details of it",
     "dynamicDescription": "User boschrexroth", "entity": "health"},
    {"userId": "", "mainTitle": "kvd: stopped"}] + [{"userId": "", "mainTitle": "entry %d" % i} for i in range(300)]

# The ctrlX Storage page as far as storage.js uses it (ctrlX OS 4.6): an internal and a removable medium.
PAIR = "<bci-label-value-pair style='width:50%'><label class=label style='display:block;font:700 12px/18px sans-serif'>{}</label><div class=value>{}</div></bci-label-value-pair>"
CARD = ("<rexroth-media-tile><mat-card style='display:block;width:448px;padding:16px;margin-bottom:16px;background:#eff1f2'>{}<br><label>{}</label>"
        "<div class=details><div style='display:flex;flex-direction:column;gap:16px'><div style='display:flex;gap:24px'>" +
        PAIR.format("Size", "29.71 GB") + PAIR.format("Free space", "29.63 GB") + "</div></div></div></mat-card></rexroth-media-tile>")
STORAGE_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Storage (stand-in)</title></head>
<body style="margin:0;font:16px system-ui,sans-serif"><div id="pluginContainer"><ctrlx-os-toolkit-header></ctrlx-os-toolkit-header></div>
<rexroth-page-header style="display:flex;justify-content:space-between;padding:8px 32px;background:#fafafa"><span>Storage</span>
<div class="page-actions"><button id="btn-partition-manager" class="button-integrated"><mat-icon fontset="ctrlx-ic" class="mat-icon ctrlx-ic"></mat-icon>
Partition manager</button></div></rexroth-page-header><rexroth-storage style="display:block;padding:32px">CARDS</rexroth-storage>
<script type="module" src="/ctrlx-os-toolkit/header.js"></script></body></html>""".replace(
    "CARDS", CARD.format("System data", " ") + CARD.format("USD", " /dev/sda1 "))


def run(ui):
    if ui.local:
        toolkit(ui)
        header_extension(ui)
        logbook(ui)
        storage(ui)


# The ctrlX UI around an embedded app page (rexroth-deviceadmin 4.6): an empty title in the header, the page in a frame.
FRAME_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Frame (stand-in)</title></head>
<body style="margin:0;font:16px system-ui,sans-serif"><header style="display:flex;height:47px;align-items:center;padding:0 32px;border-bottom:1px solid #999">
<rexroth-header-title><div class="crumbs" style="display:flex;gap:8px" _ngcontent-ng-c1=""></div></rexroth-header-title><div id="pluginContainer"
><ctrlx-os-toolkit-header></ctrlx-os-toolkit-header></div><a href="/settings" onclick="history.pushState(null,'','/settings');return false">Menu</a></header>
<iframe src="/ctrlx-os-toolkit/" style="width:100%;height:700px;border:0"></iframe>
<script type="module" src="/ctrlx-os-toolkit/header.js"></script></body></html>"""


def toolkit(ui):
    """The page behind Settings > Toolkit, with the app's own API; the features are switched for real (local app)."""
    configure = ui.role in ("admin", "writer")
    base, page, puts = ui.app.base.rsplit("/" + SNAP, 1)[0], ui.new_page(), []
    page.set_default_timeout(15000)
    page.on("request", lambda r: puts.append((r.url.rsplit("/", 1)[1], r.post_data_json)) if r.method == "PUT" else None)
    page.route("**/frame/**", lambda route: route.fulfill(content_type="text/html", body=FRAME_PAGE))
    page.add_init_script("sessionStorage.setItem('idm_token', {});".format(json.dumps(token(ui))))
    page.goto(base + "/frame/" + SNAP + "%2F")
    frame = page.frame_locator("iframe")
    frame.locator("body[data-ui-ready=true]").wait_for()
    switch = lambda name: frame.get_by_role("switch", name=name)
    names = ("Data Layer tools", "Logbook tools", "Storage write rate")
    assert frame.locator("tbody tr").count() == 3 and frame.locator("th").all_inner_texts() == ["Feature", "Enabled", "Description", "Settings"]
    for name in names:
        assert switch(name).get_attribute("aria-checked") == "true", name
        assert switch(name).is_enabled() == configure, "switch vs role " + ui.role
    page.locator("." + SNAP + "-crumb a").wait_for()
    assert page.locator(".crumbs").inner_text().split() == ["Settings", "Toolkit"]
    page_shot(ui, page, "toolkit")
    if configure:
        for name in names:                                    # off, and on again
            for on in ("false", "true"):
                switch(name).click()
                frame.locator(".switch[aria-label='%s'][aria-checked=%s]:enabled" % (name, on)).wait_for()
                if on == "false" and name != names[0]:
                    assert frame.get_by_role("button", name="Settings of " + name).is_disabled()
        assert puts == [("features", {f: on}) for f in ("dataLayer", "logbook", "storage") for on in (False, True)], puts
        # the settings of two features; the compact view is saved and restored
        dialog, apply = frame.get_by_role("dialog"), frame.get_by_role("button", name="Apply")
        for on in (True, False):
            frame.get_by_role("button", name="Settings of Logbook tools").click()
            box = dialog.get_by_role("switch", name="Compact view")
            page.wait_for_timeout(500)
            assert box.is_checked() != on and apply.is_disabled()
            box.click()
            if on:
                page_shot(ui, page, "toolkit-logbook-settings")
            apply.click()
            dialog.wait_for(state="detached")
            assert puts[-1] == ("settings", {"compact": on})
        frame.get_by_role("button", name="Settings of Storage write rate").click()
        dialog.get_by_text("Write rate of removable media").wait_for()
        dialog.get_by_role("button", name="Cancel").click()
        dialog.wait_for(state="detached")
        # not saved: the switch stays, the reason is shown
        page.route("**/api/v1/features", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
        switch(names[2]).click()
        frame.get_by_role("alert").filter(has_text="Storage write rate not changed").wait_for()
        assert switch(names[2]).get_attribute("aria-checked") == "true"
        page.unroute("**/api/v1/features")
    page.locator("." + SNAP + "-crumb a").click()                                                # like the UI's own link
    page.locator("." + SNAP + "-crumb").first.wait_for(state="detached")
    assert page.evaluate("location.pathname") == "/settings"
    page.unroute_all(behavior="ignoreErrors")
    # a phone: every row is as high as its content
    page.set_viewport_size({"width": 390, "height": 800})
    page.goto(base + "/" + SNAP + "/")
    page.locator("body[data-ui-ready=true]").wait_for()
    boxes = [page.locator(sel).nth(i).bounding_box() for i in range(3) for sel in ("tbody tr", "td.description")]
    assert all(d["y"] + d["height"] <= r["y"] + r["height"] + 1 for r, d in zip(boxes[::2], boxes[1::2])), boxes
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page_shot(ui, page, "toolkit-narrow")
    page.close()


def storage(ui):
    """storage.js on a stand-in of the ctrlX Storage page: the counters are faked, the settings are the app's own."""
    configure = ui.role in ("admin", "writer")
    base = ui.app.base.rsplit("/" + SNAP, 1)[0]
    page = ui.new_page()
    page.set_default_timeout(15000)
    device = {"writtenBytes": 300 * 1024 ** 2, "seconds": 7260, "sincePowerOn": True, "rate": 148.76, "level": "medium"}
    data = {"available": True, "error": None, "size": "MB", "per": "hour", "devices": {"sda1": device}}
    page.route("**/api/v1/storage/writes", lambda route: route.fulfill(json=data))
    page.route("**/storage/storage", lambda route: route.fulfill(content_type="text/html", body=STORAGE_PAGE))
    page.add_init_script("sessionStorage.setItem('idm_token', {});".format(json.dumps(token(ui))))
    url = base + "/storage/storage"
    page.goto(url)
    row, gear = page.locator(".ctrlx-os-toolkit-writes"), page.get_by_role("button", name="Settings of the write rate")
    row.wait_for()
    assert row.count() == 1 and page.locator("rexroth-media-tile").nth(1).locator(".ctrlx-os-toolkit-writes").count() == 1
    text = row.inner_text()
    assert "149 MB/h" in text and "Medium" in text and "300 MB" in text, text
    assert row.get_attribute("title") == "300 MB written in 2 h 1 min, since the device was switched on."
    page_shot(ui, page, "storage-card")
    # the page builds the card anew; the medium is gone from the counters; the app can't read them
    page.evaluate("document.querySelector('.ctrlx-os-toolkit-writes').remove()")
    row.wait_for()
    for change in ({"devices": {}}, {"available": False, "error": "no plug", "devices": {}}):
        data.update(change)
        page.reload()
        page.get_by_text("Not available").wait_for()
    assert row.get_attribute("title") == "no plug"
    data.update(available=True, error=None, devices={"sda1": device})
    page.reload()
    row.wait_for()
    assert gear.count() == int(configure), "gear vs role " + ui.role
    if configure:
        storage_dialog(ui, page, gear, data)
        # switched off: the page stays as it is
        page.route("**/api/v1/features", lambda route: route.fulfill(json={"dataLayer": False, "logbook": False, "storage": False}))
        page.goto(url)
        page.wait_for_timeout(1500)
        assert row.count() == 0 and gear.count() == 0
    page.close()


def storage_dialog(ui, page, gear, data):
    dialog = page.get_by_role("dialog")
    apply = dialog.get_by_role("button", name="Apply")
    medium, high = dialog.get_by_label("Medium from"), dialog.get_by_label("High from")
    size, per = dialog.get_by_label("Unit"), dialog.get_by_label("Per", exact=True)

    def limits():
        return medium.input_value(), high.input_value()
    gear.click()
    page.wait_for_function("document.querySelector('.ctrlx-os-toolkit-tools').shadowRoot.querySelector('[name=mediumFrom]').value")
    assert limits() == ("100", "1000") and apply.is_disabled()
    # another unit: the limits keep their meaning, also after going back
    size.select_option("GB")
    per.select_option("day")
    assert limits() == ("2.344", "23.44") and apply.is_enabled(), limits()
    dialog.get_by_text("Medium from (GB/day)").wait_for()
    page_shot(ui, page, "storage-settings")
    size.select_option("MB")
    per.select_option("hour")
    assert limits() == ("100", "1000") and apply.is_disabled(), limits()
    high.fill("50")
    dialog.get_by_text("High has to start above Medium").wait_for()
    assert apply.is_disabled()
    dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="detached")
    gear.click()
    page.wait_for_function("document.querySelector('.ctrlx-os-toolkit-tools').shadowRoot.querySelector('[name=highFrom]').value === '1000'")
    per.select_option("minute")
    medium.fill("5")
    data.update(per="minute")
    apply.click()
    dialog.wait_for(state="detached")
    page.locator(".ctrlx-os-toolkit-writes").filter(has_text="MB/min").wait_for()
    gear.click()
    page.wait_for_function("document.querySelector('.ctrlx-os-toolkit-tools').shadowRoot.querySelector('[name=mediumFrom]').value === '5'")
    assert limits() == ("5", "16.67") and per.input_value() == "minute"
    page.keyboard.press("Escape")
    dialog.wait_for(state="detached")


def token(ui):
    level = {"reader": "all.r", "operator": "operate.x"}.get(ui.role, "all.rw")
    return ui.app.token or fake_token("x", [SNAP + ".web." + level], 3600)


def logbook(ui):
    """logbook.js on a stand-in of the ctrlX Logbook, with a small Logbook API; for all roles the same."""
    base = ui.app.base.rsplit("/" + SNAP, 1)[0]
    page = ui.new_page()
    page.set_default_timeout(15000)
    asked, fail, bar, refresh, held = [], [0], [LOG_BAR], ["load()"], []

    def matches(entry, search):
        if "$and" in search:
            return all(matches(entry, s) for s in search["$and"])
        if "$or" in search:
            return any(matches(entry, s) for s in search["$or"])
        (field, text), = search.items()
        return text.lower() in entry.get(field, "").lower()

    def answer(route):
        url = urllib.parse.urlsplit(route.request.url)
        search = json.loads(dict(urllib.parse.parse_qsl(url.query)).get("search", "null"))
        found = [e for e in LOG_ENTRIES if not search or matches(e, search)]
        if url.path.endswith("/units"):
            return route.fulfill(json=["init.scope", "snapd.service"])
        if url.path.endswith("entry_count"):
            return route.fulfill(json=len(found))
        asked.append(search)
        if search and "slow" in json.dumps(search):
            return held.append(route)                                # never answered: the script has to cancel it
        if fail[0] and search:
            return route.fulfill(status=fail[0], json={})
        route.fulfill(json={"entries": found}) if found else route.fulfill(status=204)
    page.route("**/logbook/api/v2/**", answer)
    page.route("**/diagnostics/**", lambda route: route.fulfill(
        content_type="text/html", body=LOG_PAGE.replace("BAR", bar[0]).replace("REFRESH", refresh[0])))
    page.add_init_script("sessionStorage.setItem('idm_token', {});".format(json.dumps(token(ui))))
    url, everything = base + "/diagnostics/logbook/develop/logs", "%d items" % len(LOG_ENTRIES)
    page.goto(url)
    field = page.locator("bci-commandbar .fill-space").get_by_role("searchbox")
    filtered = page.get_by_text("Filtered: ")
    count, clear = page.locator(".count"), page.get_by_role("button", name="Clear the search")
    untouched = "XMLHttpRequest.prototype.open === window.original"
    field.wait_for()
    assert page.evaluate(untouched) and not clear.is_visible(), "without a search nothing is changed"

    # Enter: all words, in any column, upper or lower case; the page's own table and counter
    field.fill("KVD run")
    field.press("Enter")
    filtered.wait_for()
    assert count.inner_text() == "1 items" and page.locator("mat-row").count() == 1 and filtered.inner_text() == "Filtered: 1"
    page_shot(ui, page, "logbook-search")
    # typing alone never searches; leaving the field does; the page's column filters stay active
    page.evaluate("window.columns = {$and: [{mainTitle: 'stopped'}]}")
    asked.clear()
    field.fill("kvd")
    page.wait_for_timeout(1500)
    assert not asked, "searched while typing"
    page.locator("header").click()
    page.wait_for_function("document.querySelector('.count').textContent === '1 items' && document.querySelector('mat-row').innerText.includes('stopped')")
    assert len(asked) == 1 and asked[0]["$and"][0] == {"$and": [{"mainTitle": "stopped"}]}, asked
    page.evaluate("window.columns = null")
    # quotes: exactly this text; nothing found
    for text, items in (('"user login"', 1), ('"login user"', 0), ("login user", 1)):
        field.fill(text)
        field.press("Enter")
        page.wait_for_function("n => document.querySelectorAll('mat-row').length === n && document.querySelector('.count').textContent === n + ' items'", arg=items)
    # downloads: "all data" stays all, "filtered data" gets the search, too
    for name, expected in (("all", [len(LOG_ENTRIES)] * 2), ("filtered", [1, 1])):
        page.get_by_role("button", name="Download").click()             # the page itself keeps "filtered" disabled here
        page.get_by_role("menuitem", name=name).click()
        page.wait_for_function("window.file")
        assert page.evaluate("window.file") == expected, (name, page.evaluate("window.file"))
        page.evaluate("window.file = null")
    page.wait_for_timeout(1100)                                      # over: the page's own Refresh is filtered again
    page.get_by_role("button", name="Refresh").click()
    page.wait_for_function("document.querySelector('.count').textContent === '1 items'")
    # a search that takes long: the next one doesn't wait for it, neither does clear
    for step in ("kvd", ""):
        field.fill("slow")
        field.press("Enter")
        page.get_by_text("Searching…").wait_for()
        field.fill(step)
        field.press("Enter")
        page.wait_for_function("t => document.querySelector('.count').textContent === t", arg="2 items" if step else everything)
        page.get_by_text("Searching…").wait_for(state="hidden")
    assert len(held) == 2 and page.evaluate(untouched)
    field.fill("login user")
    field.press("Enter")
    page.wait_for_function("document.querySelector('.count').textContent === '1 items'")
    # clear: everything again, the requests as before; text typed before is not searched first
    asked.clear()
    field.fill("not this")
    clear.click()
    page.wait_for_function("t => document.querySelector('.count').textContent === t", arg=everything)
    assert page.evaluate(untouched) and field.input_value() == "" and asked == [None], asked

    # compact view: a setting of the app, so only who may configure can switch it
    compact, apply = page.get_by_role("switch", name="Compact view"), page.get_by_role("button", name="Apply")
    line = lambda i: page.locator("mat-row").nth(i)
    row_height = lambda: line(0).bounding_box()["height"]
    height, settings, configure = row_height(), "**/api/v1/logbook/settings", ui.role in ("admin", "writer")

    def switch(expected, button):
        page.get_by_role("button", name="Gear").click()
        compact.wait_for()
        assert compact.get_attribute("aria-checked") == str(expected).lower() and apply.is_disabled()
        compact.click()
        assert compact.get_attribute("aria-checked") == str(not expected).lower() and apply.is_enabled()
        page.get_by_role("button", name=button).click()
        compact.wait_for(state="detached")
    if configure:
        switch(False, "Cancel")                                       # nothing changed
        assert row_height() == height
        switch(False, "Apply")
    else:
        page.get_by_role("button", name="Gear").click()
        page.wait_for_timeout(700)
        assert compact.count() == 0, "the switch is for configure only"
        page.get_by_role("button", name="Cancel").click()
        page.route(settings, lambda route: route.fulfill(json={"enabled": True, "compact": True, "hiddenColumns": ["origin", "file", "function", "line"]}))
        page.reload()
    page.wait_for_function("document.querySelector('mat-row') && document.querySelector('mat-row').offsetHeight === 28")
    titles = lambda: [e.inner_text() for e in page.locator("mat-header-row ." + SNAP + "-title").all()]
    assert titles() == ["Code", "Detailed code", "Main text", "Detailed text", "Dynamic text", "Entity", "Unit"], titles()
    boxes = [line(1).get_by_text(t, exact=True).bounding_box() for t in ("080A0300", "Security: User login", "Details of it", "User boschrexroth", "health", "init.scope")]
    middles = [box["y"] + box["height"] / 2 for box in boxes]
    assert max(middles) - min(middles) < 4, "one line per entry"
    page_shot(ui, page, "logbook-compact")

    # a click opens an entry with all its fields, another one closes it; links and buttons keep their own meaning
    details = page.locator("." + SNAP + "-details")
    line(1).get_by_text("Details of it").click()
    line(0).get_by_text("init.scope").click()
    assert details.count() == 2 and "Dynamic text\nUser boschrexroth\n" in details.nth(1).inner_text().replace("\n\n", "\n") + "\n", details.nth(1).inner_text()
    assert details.nth(0).get_by_text("table").bounding_box()["height"] >= 20 and line(1).get_attribute("aria-expanded") == "true"
    page_shot(ui, page, "logbook-details")
    line(2).locator("button").click()
    line(1).locator("a").first.click()
    assert details.count() == 2 and page.evaluate("window.marked && window.linked")
    # scrolling: always filled, the opened entries stay open and count for the length
    viewport = page.locator("cdk-virtual-scroll-viewport")
    full = """() => { const v = document.querySelector("cdk-virtual-scroll-viewport").getBoundingClientRect(),
      r = [...document.querySelectorAll("mat-row")].map((x) => x.getBoundingClientRect()); return r[0].top <= v.top && r[r.length - 1].bottom >= v.bottom - 1 }"""
    viewport.hover()
    for step in [170] * 12 + [-170] * 12:
        page.mouse.wheel(0, step)
        page.wait_for_function(full)
    page.wait_for_function("document.querySelectorAll('." + SNAP + "-details').length === 2")
    assert not page.evaluate("window.next"), "the end is not reached yet"
    page.mouse.wheel(0, 100000)
    page.wait_for_function("window.next")                             # the page would read more entries now
    page.wait_for_function(full)
    line(-1).get_by_text(str(len(LOG_ENTRIES)), exact=True).wait_for()
    page.mouse.wheel(0, -100000)
    page.wait_for_function("document.querySelector('mat-row').innerText.trim().startsWith('1')")
    line(1).focus()
    page.keyboard.press("Enter")
    assert details.count() == 1
    # other entries: closed again
    field.fill("security")
    field.press("Enter")
    filtered.wait_for()
    page.wait_for_function("document.querySelector('.count').textContent === '1 items' && !document.querySelector('." + SNAP + "-details')")

    # the eye: the separated columns, remembered in the browser
    dialog, eye = page.get_by_role("dialog", name="Select columns"), page.get_by_role("button", name="Columns", exact=True)
    eye.click()
    assert not page.evaluate("window.eye") and not dialog.get_by_role("switch", name="Origin").is_checked()
    assert dialog.get_by_role("switch", name="File").is_disabled() and dialog.get_by_role("button", name="Apply").is_disabled()
    for name in ("Detailed text", "Entity", "Unit"):
        dialog.get_by_role("switch", name=name).click()
    page_shot(ui, page, "logbook-columns")
    dialog.get_by_role("button", name="Apply").click()
    dialog.wait_for(state="detached")
    assert titles() == ["Code", "Detailed code", "Main text", "Dynamic text"], titles()
    page.reload()
    page.wait_for_function("document.querySelectorAll('." + SNAP + "-title').length === 4")
    assert not line(1).get_by_text("Details of it").is_visible()
    line(1).get_by_text("Security").click()
    assert details.get_by_text("Details of it").is_visible(), "opened: hidden columns, too"
    eye.click()
    dialog.get_by_role("button", name="Defaults").click()
    dialog.get_by_role("button", name="Apply").click()
    dialog.wait_for(state="detached")
    stored = page.evaluate("Object.keys(localStorage).filter((k) => k.includes('hiddenColumns'))")
    assert len(titles()) == 7 and not stored, (titles(), stored)

    # a filter for each separated column; the page's own one for the whole group is away
    popup, shown = page.get_by_role("dialog"), lambda n: page.wait_for_function("t => document.querySelector('.count').textContent === t", arg="%d items" % n)

    def filter_column(name, text, button="Apply"):
        page.get_by_role("button", name="Filter " + name, exact=True).click()
        popup.locator("input").fill(text)
        popup.get_by_role("button", name=button).click()
        popup.wait_for(state="detached")
    assert page.get_by_role("button", name="Filter ").count() == 7 and not page.locator(".native").first.is_visible()
    asked.clear()
    filter_column("Main text", "kvd", "Cancel")
    page.get_by_role("button", name="Filter Main text").click()
    page.mouse.click(5, 5)                                            # outside: closed as well
    popup.wait_for(state="detached")
    assert not asked, asked
    filter_column("Main text", "security | kvd")
    shown(3)
    assert asked == [{"$and": [{"$or": [{"mainTitle": "security"}, {"mainTitle": "kvd"}]}]}], asked
    page.get_by_role("button", name="Filter Unit").click()
    page.wait_for_function("(host) => host.shadowRoot.querySelectorAll('option').length === 2", arg=page.locator("." + SNAP + "-dialogs").element_handle())
    page_shot(ui, page, "logbook-filter")
    popup.get_by_role("button", name="Cancel").click()
    filter_column("Entity", "HEALTH")                                # both, and the words of the search
    shown(1)
    field.fill("login")
    field.press("Enter")
    page.wait_for_function("document.querySelector('.count').textContent === '1 items'")
    assert len(asked[-1]["$and"]) == 3 and page.locator(".otk-active").count() == 2, asked[-1]
    page_shot(ui, page, "logbook-filtered")
    # a filtered column can't be hidden; Reset takes one filter away, "Show all entries" all of them
    eye.click()
    dialog.get_by_role("switch", name="Entity").click()
    dialog.get_by_role("button", name="Apply").click()
    dialog.wait_for(state="detached")
    assert "Entity" in titles()
    page.get_by_role("button", name="Filter Entity").click()
    popup.get_by_role("button", name="Reset").click()
    page.wait_for_function("document.querySelectorAll('.otk-active').length === 1")
    assert "Entity" not in titles()
    clear.click()
    shown(len(LOG_ENTRIES))
    assert page.evaluate(untouched) and page.locator(".otk-active").count() == 0
    page.evaluate("localStorage.clear()")
    # a filter of the page that is active stays reachable, also when its columns are hidden
    page.evaluate("document.querySelector('.mat-column-source .filterButton mat-icon').className = 'ctrlx-ic-filter-fully-filled'")
    page.locator(".mat-column-source .native button").click()
    assert page.evaluate("window.filter") and page.locator(".native:visible").count() == 1

    # another tab without loading a page: controls, filter and compact view are gone; back: a fresh start
    field.fill("kvd")
    field.press("Enter")
    filtered.wait_for()
    page.evaluate("tab('alarms')")
    page.wait_for_function(untouched + " && !document.getElementById('ctrlx-os-toolkit-compact')")
    assert field.count() == 0 and page.locator(SNAP + "-header").is_hidden()
    page.evaluate("tab('logs')")
    field.wait_for()
    assert field.input_value() == "" and count.inner_text() == everything
    # the page without its "Developer view": the same, with the third field of each column; the switch is in the dialog on every tab
    page.evaluate("tab('logs', 'default')")
    field.wait_for()
    line(1).get_by_text("User boschrexroth").wait_for()
    assert row_height() == 28 and page.evaluate("window.expanded") and not page.locator(".ctrlx-ic-expand-all").is_visible()
    field.fill("kvd")
    field.press("Enter")
    filtered.wait_for()
    page.evaluate("tab('alarms', 'default')")
    page.wait_for_function(untouched)
    if configure:
        page.get_by_role("button", name="Gear").click()
        compact.wait_for()
        page_shot(ui, page, "logbook-settings")
        page.get_by_role("button", name="Cancel").click()
        page.evaluate("tab('logs')")
        page.wait_for_function("document.querySelector('mat-row') && document.querySelector('mat-row').offsetHeight === 28")
        filter_column("Main text", "kvd")
        shown(2)
        switch(True, "Apply")                                         # off again: everything as the page made it
        shown(len(LOG_ENTRIES))
    else:
        page.unroute(settings)
        page.goto(url)
    field.wait_for()
    page.wait_for_function("h => document.querySelectorAll('mat-row').length > 3 && document.querySelector('mat-row').offsetHeight === h", arg=height)
    assert not titles() and page.locator("mat-row").count() < 15

    # the search fails: said so, all entries are shown
    fail[0] = 500
    ui.allow_http(500)
    field.fill("kvd")
    field.press("Enter")
    page.get_by_text("The search failed (HTTP 500)").wait_for()
    page.wait_for_function("t => document.querySelectorAll('mat-row').length > 3 && document.querySelector('.count').textContent === t", arg=everything)
    assert page.evaluate(untouched)
    page_shot(ui, page, "logbook-error")
    fail[0] = 0

    # an update changed the page: Refresh sends no such request, or there is no free space in the toolbar
    refresh[0] = "0"
    page.goto(url)
    field.fill("kvd")
    field.press("Enter")
    page.get_by_text("can't be searched").wait_for()
    assert page.evaluate(untouched) and not filtered.is_visible()
    refresh[0], bar[0] = "load()", ""
    page.goto(url)
    page.get_by_role("button", name="Search the Logbook").click()
    page.keyboard.type("login")
    page.keyboard.press("Enter")
    filtered.wait_for()
    page_shot(ui, page, "logbook-panel")

    # a user without a role of this app: nothing
    bar[0] = LOG_BAR
    page.add_init_script("sessionStorage.setItem('idm_token', {})".format(json.dumps(fake_token("x", ["other.all.r"], 60))))
    page.goto(url)
    page.wait_for_timeout(1500)
    assert field.count() == 0, "nothing without a role of this app"
    page.close()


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
    page.add_init_script("""sessionStorage.setItem('idm_token', {});
        if (!localStorage.getItem('ctrlx.rexroth-datalayer'))
          localStorage.setItem('ctrlx.rexroth-datalayer', '{{"lastTreeNode":"framework/metrics","showWarnings":true}}');"""
                         .format(json.dumps(token(ui))))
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
    # ctrlx-datalayer-tools is installed, too: its controls only
    page.evaluate("document.querySelector('dl-command-bar').insertAdjacentHTML('beforeend', '<i class=ctrlx-datalayer-tools-tools></i>')")
    page.wait_for_function("!document.querySelector('.ctrlx-os-toolkit-tools')")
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
