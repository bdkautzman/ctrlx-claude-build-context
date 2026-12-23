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
| 2 | Search shows names of nodes the user may not open | by design (user's choice 2026-12-23) | "Left out" setting |
| 3 | Nodes created or removed by others appear after the next index refresh | by design | Refresh now, `commands/refresh-index`, shorter interval |
| 4 | KVD restarts for each new node: all KVD nodes are gone for ~1 s | KVD behaviour, gotchas #80 | the dialog says so |
| 5 | Core Connector and this app both edit `kvd/nodes.json` without a common lock | open | don't create nodes in both at the same moment |
| 6 | New node suggests `<selected node>/`, also when a variable is selected | open | change the address in the dialog |
| 7 | The first search index after a start can miss most nodes | fixed in 0.1.1 (exact case not seen again) | indexes again after 30 s and 2 min |
| 8 | Toast "Navigation to address 'undefined' failed" on the Data Layer page | ctrlX page, not this app | none needed |

## Details

### 1. Internals of the Data Layer page (automationcore 4.6)

`dl-command-bar .filler` (free space of the toolbar), `?nodepath=<path with %2F>` (selects a node, then removes itself from
the URL) and localStorage `ctrlx.rexroth-datalayer` (`expandTree`, `lastTreeNode`). `?nodepath=` decodes only `%2F`, so
addresses with other special characters go through localStorage. If only `?nodepath=` changed, a result would open the
page without the node. The toolbar must have 300 px of free space; at a window width of 800 px the X7 showed the icon.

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
that time (23514), so the case itself was only covered by a unit test. Apps that need over 2 min: next interval.

### 8. Toast "Navigation to address 'undefined' failed"

In a fresh browser session (no stored last node). Same with all requests to this app blocked (2 of 2 with, 2 of 2 without).

## Not tested yet

* `ui_check.py --device x7` (the app's own page on the device); a restart of the X7.
* Saving and loading a configuration with the app's settings on a device.
* arm64, other browsers than Chromium, a touch panel, other ctrlX themes and languages (the texts are English only).

## Diagnostics

* Is the header entry there: `tools/ctrlx.py api GET /package-manager/api/v1/manifests`, `uiExtensions.header`.
* Index: `tools/ctrlx.py api GET /ctrlx-datalayer-tools/api/v1/index`.
* The script stopped: browser console, "ctrlx-datalayer-tools: header extension stopped".
