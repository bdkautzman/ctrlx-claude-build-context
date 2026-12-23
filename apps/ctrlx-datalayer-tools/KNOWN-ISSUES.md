# Known issues and caveats - ctrlx-datalayer-tools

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

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | The toolbar placement and opening a node use internals of the ctrlX Data Layer page | caveat | falls back to a header icon with a panel; check after each ctrlX OS update |
| 2 | Search shows names of nodes the user may not open | by design (user's choice 2026-12-23) | setting `index.exclude` |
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

## Not tested yet

* A restart of a device.
* Saving and loading a configuration with the app's settings on a device.
* Other browsers than Chromium, a touch panel, other ctrlX themes and languages (the texts are English only).

## Diagnostics

* Is the header entry there: `tools/ctrlx.py api GET /package-manager/api/v1/manifests`, `uiExtensions.header`.
* Index: `tools/ctrlx.py api GET /ctrlx-datalayer-tools/api/v1/index`.
* The script stopped: browser console, "ctrlx-datalayer-tools: header extension stopped".
