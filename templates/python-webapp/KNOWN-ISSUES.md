# Known issues and caveats - ctrlx-acme-template

Working document (kit rule, CLAUDE.md "Definition of done"): everything that does not work as expected, works only
with a workaround, is a caveat for users or maintainers, or was not tested yet - with the evidence (device, versions,
measurements, error texts), what was tried and what is still open, so a later analysis can start from here.

* Add an entry as soon as you find something; date it (YYYY-MM-DD) and name the device/setup.
* Fixed or obsolete entries stay: mark them (e.g. "fixed in 0.1.2") instead of deleting them.
* Generic lessons (ctrlX OS, snapcraft, the kit) also go to `docs/ctrlx/gotchas.md` - reference their numbers here.
* Keep "Not tested yet" honest: list what was only tested locally / in unit tests, not on a device.
* "Diagnostics": the commands and snippets that produced the findings, so they can be repeated.

## Test setup

<!-- devices, firmware/OS versions, external hardware, library versions the findings below refer to -->

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | **Memory grew ~70 B with every Data Layer read of one of the app's nodes** (ctrlxdatalayer `VariantRef`, gotchas #127; found in ctrlx-ads-connector: +4.4 MB/h with WebIQ reading one node) | fixed in 0.9.0 (`frees_request`), see 1 | apps from 0.8.0 or earlier: copy `frees_request` (template CHANGELOG 0.9.0) |

<!-- Status: open / worked around / fixed in <version> / by design / caveat / accepted (by whom, date) -->

## Details

<!-- One section per issue: symptom (exact error text), evidence and measurements, what was tried (table of
     attempts and results), workaround, open questions / next steps for the analysis. -->

### 1. Memory growth with every Data Layer read (fixed in 0.9.0, 2026-12-01)

`ctrlxdatalayer` 3.5.0 / 3.6.0 `ProviderNode` wraps a callback's request data in `VariantRef(c_data)`; a read has none,
so a new native variant is created that nothing deletes: ~70 B per read of any of the app's nodes (gotchas #127; found
in ctrlx-ads-connector 0.2.0 on the X7 2026-11-25, fix written there and in this template; upstream:
boschrexroth/ctrlx-automation-sdk#258). 0.9.0 has `frees_request()` around on_create / on_read / on_write. Ported on
2026-12-01 to ctrlx-amr-fleet 1.2.1, ctrlx-barcode-reader 0.4.1, ctrlx-core-connector 0.4.1, ctrlx-network-scanner
0.3.1, ctrlx-system-analyzer 0.3.1 and ctrlx-simple-hmi 0.2.2 (ctrlx-ads-connector has it since 0.2.1); their
KNOWN-ISSUES have the measurements of each.

Measured 2026-12-01 with clean builds: 2500 REST reads of `ctrlx-acme-template/status/heartbeat` (6 threads), the app's
RssAnon over SSH before / after, 60 s without reads before (and after, 0.9.0) as a control:

| Device | Version | RssAnon during the reads | B/read |
|---|---|---|---|
| X3 | 0.8.0 | +176 kB, idle 0 | 72 |
| X7 | 0.9.0 | +12 kB, idle 0 | 4.9 |
| COREvirtual | 0.9.0 | +8 kB, idle 0 | 3.3 |
| X3 | 0.9.0 | +16 kB, idle 0 | 6.6 |

Writes through the fix on the X7, the COREvirtual and the X3 (0.9.0): `values/setpoint` 12.5 written and read back, a string
refused with `DL_TYPE_MISMATCH`, set back to 0. The old apps on the X7 (before their own fix): 61-79 B/read.

## Not tested yet

* Everything only checked locally (unit tests, `run-local.sh`, `tools/ui_check.py` without `--device`).
* 0.5.0 (UI changes of 2026-11-09/10) runs on the COREvirtual only (2026-11-10, CHANGELOG 0.5.0): not on a real CORE
  (X3 / X7 not reachable that day), no arm64 build yet. Saving Styling colors was tested locally only.
* 0.6.0 (2026-11-12, kit hooks from the apps' move onto kit.js): **arm64 on the real CORE X3**: app data of 2026-11-05
  kept, Data Layer and log clean, 33.2 MB; roles through the API with kit-view / kit-operate / kit-configure (settings and
  settings/meta 403/403/200, `PUT /values/values/setpoint` 403/200/200 - runtime only); `ui_check --device x3` as admin
  and the three test users OK. amd64 built, not installed (the COREvirtual had stopped).
* 0.7.0 (2026-11-14, login screen and Log out from ctrlx-amr-fleet 1.1.0): the template itself only locally (unit
  tests, `ui_check --role reader` with the identity manager simulated in the browser). The same kit.js / kit.css
  were tested in AMR Fleet 1.1.0 on the X7 and X3 against the real identity manager (2026-11-13/14) and by the user
  through a real IXON web view (2026-11-14). amd64 snap built (incremental) and checked (`check.sh --snap`), not
  installed on a device; no arm64 build.
* 0.8.0 (2026-11-15, the user button with Log out, the top bar divider, the anonymous view on the server side): only
  locally (unit tests, `ui_check` admin + `--role reader` with the identity manager simulated, a 390 px window). Clean
  amd64 + arm64 snaps built and checked (2026-11-15), not installed on a device; not through the reverse proxy: on a
  device, the anonymous view's routes go through `/public/v1` unrestricted.
* 0.9.0 (2026-12-01, the Data Layer leak fix `frees_request` and `Kit.setupSortable`): clean amd64 + arm64 snaps on the
  X7, the COREvirtual and the X3 - status API, Data Layer reads (1) and writes. The UI was not opened on a device
  (no change the template's page shows: it has no sortable table); `Kit.setupSortable` is tested in
  ctrlx-ads-connector only. 0.8.0 had been installed on all three devices a few hours before (2026-12-01, no test).
* 0.10.0 (2026-12-09, the UI kit basis: the apps' shared parts in kit.css / kit.js, `Kit.confirm`, `Kit.chart`, the
  connection-lost dialog, the gallery, no hover on disabled buttons): headless Chromium only (`ui_check` admin,
  reader, narrow; the gallery light + dark). **Update 2026-12-10**: copied into all seven apps; clean amd64 + arm64
  snaps of the template and the apps installed on the X7 and the X3, `ui_check --device` OK on both for each (the
  template's page, the connection dialog with the browser offline: it names 192.168.1.5). The gallery and its chart
  were not opened on a device (`tools/new_app.py` leaves the gallery out; the apps' charts were: System Analyzer,
  Simple HMI's own). The FOSS list in these snaps still names ctrlx-fbs 2.5.1 (shipped: 2.7.0, gotchas #118); fixed with the next version (user, 2026-12-10).
  `:where()` needs Chrome 88 / Firefox 78 / Safari 14, older than `color-mix()` below, so no new browser limit;
  `text-box` (centered pill text) Chrome 133 / Safari 18.2 - older browsers and Firefox get the previous look.
  **Connection dialog, not tested on a device**: the browser offline, a faked 502 and a faked HTML answer were tested;
  a real stopped app behind the ctrlX reverse proxy (Caddy: 502 with an empty body expected, gotchas #23), a real
  unplugged cable / VPN and an uninstalled app (the ctrlX UI's HTML, gotchas #38) were not. **Charts**: uPlot is
  vendored by hand like in the System Analyzer (no Node.js in the build VM, gotchas #70); an update means repeating
  that in the template and copying it to the apps.
* 0.10.0 + the Unreleased kit.js fixes on the **COREvirtual without hardware acceleration** (2026-12-15, clean
  amd64 build installed over 0.9.0 with `--service`, 189 s): state, heartbeat, version, Logbook, API, Data Layer
  and `ui_check --device` (admin) OK; 0.8 % CPU idle, 34.4 MB RSS. The emulated device is 20-40x slower (gotchas #137).
* Info tooltips, Styling colors, light/dark mode, switches and tabs (2026-11-09): headless Chromium only (`tools/ui_check.py`), not
  through the ctrlX reverse proxy, not on a touch panel (tap on the "i" icon) and not in Firefox/Safari.
  `color-mix()` needs Chrome 111 / Firefox 113 / Safari 16.2 or newer - older browsers show the page without colors
  for the derived parts (the AMR Fleet app has used it since 0.2.1).

## Diagnostics

<!-- commands / snippets used: tools/ctrlx.py calls, SSH commands, scripts run in the app's sandbox
     (`echo <base64> | base64 -d | sudo snap run --shell <snap>.service -c 'python3 -'`), counters, logs -->
