# Known issues and caveats - ctrlx-os-toolkit

Working document (kit rule, CLAUDE.md "Definition of done"): everything that does not work as expected, works only
with a workaround, is a caveat for users or maintainers, or was not tested yet - with the evidence (device, versions,
measurements, error texts), what was tried and what is still open, so a later analysis can start from here.

* Add an entry as soon as you find something; date it (YYYY-MM-DD) and name the device/setup.
* Fixed or obsolete entries stay: mark them (e.g. "fixed in 0.1.2") instead of deleting them.
* Generic lessons (ctrlX OS, snapcraft, the kit) also go to `docs/ctrlx/gotchas.md` - reference their numbers here.
* Keep "Not tested yet" honest: list what was only tested locally / in unit tests, not on a device.
* "Diagnostics": the commands and snippets that produced the findings, so they can be repeated.

## Test setup

* X7 (192.168.1.5): rexroth-automationcore 4.6.2, rexroth-kvd 4.6.4. Headless Chromium 156.

Entries 1-12 come from ctrlx-datalayer-tools (0.1.0-1.0.0, same code); its versions and test results are meant there.

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | The toolbar placement and opening a node use internals of the ctrlX Data Layer page | caveat | falls back to a header icon with a panel; check after each ctrlX OS update |
| 2 | Search shows names of nodes the user may not open | by design (user's choice 2026-12-23) | setting `dataLayer.index.exclude` (0.1.0: `index.exclude`) |
| 3 | Nodes created or removed by others appear after the next index refresh | by design | `commands/refresh-index`, shorter interval |
| 4 | KVD restarts for each new node: all KVD nodes are gone for ~1 s | KVD behaviour, gotchas #80 | the dialog no longer says so (user's request 2026-12-23, 0.2.0) |
| 5 | Core Connector and this app both edit `kvd/nodes.json` without a common lock | open | don't create nodes in both at the same moment |
| 6 | New node suggests `<selected node>/`, also when a variable is selected | open | change the address in the dialog |
| 7 | The first search index after a start can miss most nodes | fixed in 0.1.1 | indexes again after 30 s and 2 min |
| 8 | Toast "Navigation to address 'undefined' failed" on the Data Layer page | ctrlX page, not this app | none needed |
| 9 | Long paths leave no room in the toolbar: at a window of 1500 px the controls move to the header icon | caveat | wider window, or hide the ctrlX menu |
| 10 | The check "is KVD installed" failed with DL_FAILED on a device without KVD | fixed in 0.2.0 | browses `system/apps/installed` |

| 11 | New node stayed visible when KVD was installed but disabled (user's report 2026-12-23) | fixed in 0.2.1 | KVD must run |
| 12 | A new node took 8.6 s on the X3 once, normally 2-5 s | fixed in 0.2.1 (seen once) | last look after the time is up |
| 13 | Logbook search and compact view use internals of the ctrlX Logbook page | caveat | without them the page stays as it is; check after each ctrlX OS update |
| 14 | A Logbook search is slow on a very full Logbook | ctrlX Logbook API | stop what floods the Logbook |
| 15 | "Downloads filtered data" stayed disabled when only this search was active | fixed in 0.3.0 | the script enables it; the file has the filtered entries |
| 21 | Column filters of the compact view end when the user leaves the Logbook or its tab; the page keeps its own ones | by design, like the search | - |
| 17 | The write rate on the Storage page uses internals of that page | caveat | without them the page stays as it is; check after each ctrlX OS update |
| 18 | After a restart of the app, a medium plugged in during operation counts as there since power-on | caveat | its rate is too low until the device restarts |
| 19 | Compact view: opened entries close when new entries, a search or a filter change the list | by design | open them again |
| 20 | Compact view: in a narrow window (about 1450 px) the text columns are short | caveat | hide columns (eye icon), or open the entry |
| 16 | A total from the page's first request can replace its counter while a search runs | caveat | the field shows the right number ("Filtered: n") |

## Details

### 1. Internals of the Data Layer page (automationcore 4.6)

`dl-command-bar .filler` (free space of the toolbar), `?nodepath=<path with %2F>` (selects a node, then removes itself from
the URL) and localStorage `ctrlx.rexroth-datalayer` (`expandTree`, `lastTreeNode`). `?nodepath=` decodes only `%2F`, so
addresses with other special characters go through localStorage. Since 0.2.0 both are only the fallback, see "Opening a node" below. If only `?nodepath=` changed, a result would open the
page without the node. The toolbar must have 250 px of free space; at a window width of 800 px the X7 showed the icon.

### 2. Live test in the X7's page without an installed app, 2026-12-23

Header entry added to `/package-manager/api/v1/manifests` in the test browser only, app code running in the build VM, Data
Layer and `nodes.json` over REST: search field in the toolbar, a result opened in the tree, `kit-test/dl-tools/speed`
(float32 1.5 m/s) created and opened in 3.5 s, no page errors. `nodes.json` restored afterwards, the node was gone.

### 3. Installed snap on the X7 (amd64), 2026-12-23

0.1.0, then 0.1.1 as an update, both with `--service`; device back in OPERATING.

* Index through `ipc://`: 23513-23541 nodes in about 14 s; a search through the API answers in 9-16 ms.
* Roles (kit-view / kit-operate / kit-configure, API): search for all; refresh from operate; create and settings only for
  configure; without a token 401. In the page the view user has the search field and no New node button.
* New node in the real page: `kit-test/dl-tools/speed` (float32 1.5) created and opened in 3.5 s, `nodes.json` written
  through the active-solution plug. Restored byte for byte afterwards.
* System Analyzer: 1.8 % CPU, RSS 57 MB, PSS 40 MB shortly after two index runs (target < 75 MB).

### 7. Incomplete first index

0.1.0, X7: 10378 nodes right after the install, 6721 after the switch SERVICE -> OPERATING, 23520 on a refresh later.
Likely cause (not proven): the other apps were still registering their nodes. Up to 10 min of missing results. Since 0.1.1
the index is built again 30 s and 2 min after each connect; both runs are in the X7's log. The first index was complete
that time (23514), so the case itself was only covered by a unit test. 0.2.0, same day: 23219 nodes at first, 23516 after 30 s. Apps that need over 2 min: next interval.

### 8. Toast "Navigation to address 'undefined' failed"

In a fresh browser session (no stored last node). Same with all requests to this app blocked (2 of 2 with, 2 of 2 without).

### 9. Toolbar width

X7, window 1500 px with the ctrlX menu open, node `framework/metrics/system/cpu-utilisation-percent`: the page's path takes
456 px and does not shrink, 195 px are left (the controls need 230, and 250 to move back in). At 1920 px: 615 px.

### 10. KVD not installed

`system/apps/installed/<name>` of a missing app answers DL_FAILED (X7, 4.6), not INVALID_ADDRESS. X7 and X3 both have KVD,
so at first only unit tests and a faked answer covered it. 0.2.1 on the X7 after KVD was uninstalled there: no button, answer
`available: false, installed: false`.

### Opening a node without loading the page (0.2.0)

The pen's dialog (`.btnNavigate mat-icon`, `rexroth-path-input-dialog`, `#urlInput`, `button[bciPrimaryButton]`) calls the tree's
`onReferenceClicked`. The script fills it in while `.cdk-overlay-container` is invisible. The page (a) ignores the address
while it still reads nodes: tried twice; (b) does not read its top level again: a new top-level branch needs Home, then
Refresh; (c) shortens long paths to `a/…/y/z`: the stored `lastTreeNode` tells which node is open. Nothing happened after
1.6 s five times (0.2.0: 4 s twice, so 5 s on the X3 right after opening the page), or the dialog is not found: the page is
loaded with `?nodepath=`.

X7, installed 0.2.0 (2026-12-23): seven search results opened in 0.2-0.8 s, a new node with a new top-level branch in
2.7 s, all without a page load; the 0.1 settings file loads unchanged; `/ctrlx-datalayer-tools/` answers 404, no menu entry.

### 11. KVD disabled

A disabled app stays in `system/apps/installed`, but its root node `kvd` is gone. "Available" is now: `kvd` is there, waiting up
to 3 s for a restart (X3: `kvd` missing for 0.7-0.9 s, the new node there after 2 s). X3, 0.2.1: KVD disabled in SERVICE, back to
OPERATING: no button (answer after 3.1 s), `POST /nodes` 503 "disabled or not running"; enabled again: button back. A page
that is already open keeps its button until it is opened again. Package manager: `enabled` is missing (not false) for a
disabled app; enabling and disabling need SERVICE.

### 12. X3 (arm64), 0.2.1, 2026-12-23

Index 15893 nodes in 7-15 s, search 90-460 ms, results opened in 0.1-1.4 s, new node 2-5 s, RSS 44 MB, roles as on the X7. The
8.6 s: a check hung while KVD restarted, so `nodes.json` was saved a second time although the node was there already.

### 13. Logbook page (rexroth-deviceadmin of ctrlX OS 4.6), trials 2026-12-28

At first without an installed snap: `www/*.js` loaded into the real pages of the X3 and X7 in the test browser only.

* The page (`rexroth-develop-log-page`) sends `GET /logbook/api/v2/query` and `/entry_count` through XMLHttpRequest, `search=null`
  or its column filters. Fields in use: `mainTitle` (also the text of system entries), `detailedTitle`, `dynamicDescription`,
  `mainDiagnosisCode`, `detailedDiagnosisCode`, `entity`, `dynamicSourceOrigin`, `dynamicSourceUnitname`, `systemUnit`,
  `dynamicSourceFilename`, `dynamicSourceFunctionname`, `userId`. `MESSAGE` found nothing more and was the slowest: left out.
* It ignores Refresh while it reads entries, and a late answer replaces a newer one. A cancelled request is harmless (no
  message): so a new search or clear cancels the running one.
* "Downloads all data" sends the same kind of request with `limit=10000`, and the page keeps that limit for its table
  afterwards. So a download is recognized by the click in its menu, not by the limit.
* The table calculates with 80 px per row. Lower rows (41 px) left 280-320 px empty after scrolling; scaled (`zoom`) it scrolls
  right. An empty table is 31 px high: scaled, the page then drew 2-3 rows when entries came back. Fixed: it measures again.
* Without "Developer view" the page is another component (`rexroth-default-log-page`, `/diagnostics/logbook/default/logs`) with the
  same toolbar and requests: supported since 2026-12-28, tried on the X3 and X7.
* Compact view (user's request 2026-12-28: in the settings dialog, not in the toolbar): the switch is a copy of the dialog's
  first one (`rexroth-show-settings`). The page enables Apply only for its own changes; enabled by the script, it just closes
  the dialog and saves nothing. If an update changes the dialog, the switch is missing and the view stays as last set
  (0.1.0-0.2.0: localStorage `ctrlx-os-toolkit.logbook.compact`, no longer read; since 0.3.0 settings.json `logbook.compact`).
* Compact view of 0.3.0 (`www/compact.js`, user's request 2026-12-28): the page's own cells in a grid, one line of 28 px. The page
  goes on calculating with 80 px per row (without Developer view 56 px), so its scroll container answers in that measure:
  `scrollTop`, `clientHeight`, `offsetHeight`, `scrollHeight`, `scrollTo`. `offsetHeight` was missing at first: the page then never
  read more than the first 500 entries (it reads on at `scrollTop > scrollHeight - offsetHeight - 200`).
* Without Developer view the page leaves out the third field of each column until its "Expand all" is pressed: the compact view
  presses it and hides that button; switched off, it presses "Collapse all" again.
* Column filters (`www/filters.js`, user's request 2026-12-28). The page has one filter per group: with Developer view with a field for
  each part (combined with OR or AND), without it one text for all parts. So per column only with an own filter, sent like the
  words of the search: `{"$and": [page's filter, {"$or": [{"mainTitle": "a"}, {"mainTitle": "b"}]}, ...]}`. Unit: `systemUnit` or
  `dynamicSourceUnitname`; line: `dynamicSourceLinenumber`, also finds parts of the number ("7" finds 719). Suggestions: `GET /logbook/api/v2/units`,
  `/fields/R_ENTITY`, `/fields/R_ORIGIN` (the user's token), as the page's own Source filter.
* Active filters are never hidden: a filtered column stays shown, and a filter of the page keeps its button.
* "Downloads filtered data": the page enables it only for its own filters. Enabled by the script it works (X7: 109 entries found, 109 in
  the CSV file).
* A search over 12,500 entries took 9.6 s on the X3 (2026-12-28), the same with and without the compact view: see 14.
* Works from Home without loading a page, too. Below about 1250 px window width the controls are behind the header icon.

### Installed 0.1.0, 2026-12-28

X7 (amd64) and X3 (arm64), next to ctrlx-datalayer-tools 1.0.0, both back in OPERATING: search, compact view with Cancel and Apply,
both Logbook views, scrolling, no page errors; the Data Layer page shows the older app's controls only. API roles right for the
three test users. RSS 53 MB (X7), 46 MB (X3). X3: one "provider start failed: CLIENT_NOT_CONNECTED" while the device changed its
state after the install, connected afterwards.

Later that day ctrlx-datalayer-tools was uninstalled from both (user's request): the toolkit's controls then showed on the Data Layer
page, search opened nodes without a reload, and the New node dialog opened on the X3 (KVD runs there; no node created). Its app
data folder `ctrlx-datalayer-tools/` (default settings only) stays in the active configuration, see gotchas #85.

### 14. Duration of a search

| Device | Entries | Search |
|---|---|---|
| X3 | 5,000-5,900 | 3-6 s |
| X7 | ~330,000 | 33-43 s |

X7: counting without any search takes 9 s, a search in one field 14 s. About 270 entries/s come from
`plc.cmp.datalayer.common`: "Could not get access node of symbol 'Application.PLC_PRG.Master...' (ERR_NO_OBJECT)", cause not looked for.

### 17. Write rate on the Storage page, trials 2026-12-28

`www/*.js` of 0.2.0 loaded into the real pages of the X7 (USB stick, sda1) and X3 (SD card, mmcblk1p1) in the test browser only; the
numbers came from the devices' `/proc/diskstats` through the app's own code on the build VM.

* Card: `rexroth-media-tile`, its label `/dev/<partition>` names the counter; the internal "System data" has no such label. The row is a copy
  of the row Size / Free space. Gear: a copy of the button in `rexroth-page-header .page-actions`.
* The dialog is the app's own, with the colors and sizes measured in the Logbook's settings dialog.
* `/proc/diskstats` needs `system-observe`: the rule is in the AppArmor profile of ctrlx-system-analyzer (has the plug), not in
  the one of this app 0.1.0. The Data Layer (`system/resources/storage/<uuid>/...`) has no write counter.
* Defaults: 100 MB/h = 2.4 GB/day, 1000 MB/h = 24 GB/day. A rough choice for a 32 GB card, no value from a manufacturer.
* 18: the kernel counts from 0 when a medium is plugged in, but does not say when. The app notices it only while it runs.

### Installed 0.2.0, 2026-12-28

Update from 0.1.0 on the X7 (amd64) and X3 (arm64), device states as before. `settings.json` converted. The first start has no access to
`/proc/diskstats` (one warning), the installer connects `system-observe` and restarts the app, 3 s (X7) and 17 s (X3) later it reads the
counters. A 20 MiB file written to the USB stick / SD card (deleted again) was counted as 20.01 MB. Dialog, the three switches
off and on, and the API roles of the three test users OK, no page errors. RSS 48 MB (X7), 42 MB (X3).

### Search trigger (0.2.0), 2026-12-28

Same way, X7 and X3: typing sends no request; a click elsewhere and Enter search; the clear button does not search the typed text
first; the node search of the Data Layer page still lists while typing (user's choice).

### Installed 0.3.0 on the X7, 2026-12-28

Update from 0.2.0 (clean amd64 build), back in OPERATING. The first start completed `settings.json` with `logbook.compact` and
`logbook.hiddenColumns`. Compact view switched on in the gear dialog: saved in the app data, still on after loading the page again (23 rows
instead of 8), an entry expanded, filters Main text and Detailed text (1095 -> 253 -> 249), cleared, switched off again: page as before.
`/logbook/settings`: read 200 for all three test users, change 403 / 403 / 200 (view / operate / configure). Write rate and node search still
work, no page errors, settings restored. RSS 53 MB less than 2 minutes after the start. X3: see 1.0.0.

### Toolkit page (0.4.0), 2026-12-28

0.4.1: State column (with its tooltips) and help icon removed (user's request). Clean amd64 build installed on the X7 the same day, the test
below repeated: OK, RSS 52 MB.

Clean amd64 build installed on the X7 (update from 0.3.0, settings unchanged, back in OPERATING): tile in Settings > System for kit-configure and
the administrator, not for kit-view and kit-operate (their `PUT /features`: 403). Page in the frame `/frame/ctrlx-os-toolkit%2F` with
breadcrumb and way back. Each feature switched off and on: saved in settings.json, its controls gone from the ctrlX page and back
again; the node index is read anew after switching on (14 s, state "Starting"). Both settings dialogs open. No page errors, settings restored, RSS 48 MB.
* The page's dialogs dim only the frame, not the menu and the header around it.
* For the page's fonts and icons it loads the shell's own stylesheet, and the breadcrumb uses `rexroth-header-title .crumbs`: both
  belong to ctrlX OS 4.6. Without them: the system's font and a plain gear character, no breadcrumb.

### 1.0.0 on the X7 and X3, 2026-12-28

First 0.4.1 (clean arm64 build) as an update of 0.2.0 on the X3, then `ctrlx-os-toolkit_1.0.0.app` (unsigned, 19.7 MB, sha256 f22b339d...) on
both, each time the same two scripts on both devices, same results: tile and page per role, the three switches, both dialogs opened, compact
view saved / after a reload / off again, expanding, filters and clearing, write rate, node search; no page errors, settings kept, no
warnings in the app's log. RSS 49 MB (X7), 45 MB (X3). New node: button and dialog on the X3 (KVD running), no button on the X7 (no KVD).
* After clearing a search the entries are back in 0.3 s, but the page's counter shows the old number until the ctrlX Logbook API has counted:
  9 s on the X7 with 306,000 entries, 0.7 s on the X3 with 10,500. The page's own request, not the toolkit's. Most of the X7's latest
  20,000 entries are errors of `rexroth-automationcore` "Could not get access node of symbol 'Application.PLC_PRG...'": something
  asks for PLC variables that do not exist there. The toolkit wrote 165 entries that day.

## Not tested yet

* Saving in the two settings dialogs of the Toolkit page on a device: only opened there, saved in `ui_check.py` (same API as the pages' own dialogs).


* Plugging in or changing a medium while the app runs: unit tests only.

* Logbook as a user with only the view or operate role on a device: kit-view, kit-operate and kit-configure have no ctrlX Logbook
  permission (`logbook.view`) and don't see the page. Covered by `ui_check.py --role` on the stand-in only.
* New node with this app installed (KVD on the X3): same code as ctrlx-datalayer-tools 1.0.0, not repeated.
* A restart of a device.
* Saving and loading a configuration with the app's settings on a device.
* Other browsers than Chromium, a touch panel, other ctrlX themes and languages (the texts are English only).

## Diagnostics

* Is the header entry there: `tools/ctrlx.py api GET /package-manager/api/v1/manifests`, `uiExtensions.header`.
* Index: `tools/ctrlx.py api GET /ctrlx-os-toolkit/api/v1/index`.
* The script stopped: browser console, "ctrlx-os-toolkit: header extension stopped".
