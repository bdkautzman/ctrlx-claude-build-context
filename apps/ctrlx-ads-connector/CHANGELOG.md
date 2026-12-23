# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.

## Unreleased

## 0.3.2 (2026-12-23)

- No errors in the Logbook any more when a page is closed or reloaded while it loads (`Unhandled error for GET ...` with a
  `BrokenPipeError` / `ConnectionResetError` traceback per request; harmless; template's `ClientGone`, gotchas #139,
  KNOWN-ISSUES 20). A connection that the app itself loses is still logged.
- Tutorial: after "Show me" the ring moves to what it opened, e.g. the settings drawer (`www/kit.js` of the template, 2026-12-12,
  user's report from the Shape Detector); first build with it.

## 0.3.1 (2026-12-11)

- FOSS list (`fossinfo.json`): ctrlx-fbs 2.7.0 (was 2.5.1) - the versions the snap ships.
- `www/kit.js` from template Unreleased (gotchas #133): the connection dialog and the required login no longer close
  for a moment on a second Esc (Chromium closed them although `cancel` was prevented; kit.js reopened them, so
  they flickered).
- PLC browser: a click or "Go to" right after "Add to Data Layer" / "Remove from Data Layer" no longer gets
  the previous variable's details shown over it (a struct: all its addresses), briefly or for good; the UI
  check failed in about half the runs because of it (KNOWN-ISSUES 18).

## 0.3.0 (2026-12-09)

- **Login screen and anonymous view** (template 0.7.0 / 0.8.0, as in the other kit apps): opened without the ctrlX
  menu (an IXON web view, a bookmark `https://<core>/ctrlx-ads-connector/`), the page shows the kit's login screen
  for a ctrlX user instead of "reopen this app from the ctrlX menu"; an expired login brings it back; *Log out*
  behind the user button. New setting `access.anonymousView` (configure, default off): on, the page can be opened
  read-only without a login - controllers, routes, nodes, the PLC browser and its values, below
  `/ctrlx-ads-connector/public/v1` (the view role; the Authorization header is never read there; the only POST is
  `/controllers/<name>/values`, which reads values). Off: every path below `/public/v1` answers 404, also with a
  forged admin token. Older configurations load as before (the setting is added off). Dev: `./run-local.sh --login`
  (`APP_DEV_LOGIN=1`, a simulated identity manager).
- Kit parts instead of the page's own: the controller, route and node dialogs are kit `.dialog`s; Remove controller,
  Remove node and Remove from the Data Layer ask with `Kit.confirm` instead of the browser's `confirm()`; the nodes
  are a `table.data`; the status and browser refreshes run through `Kit.poll` (paused without a login and while the
  connection is lost). Tutorial: a "Your login" step instead of "Data Layer".
- Tests: `tests/test_login.py` (`/public/v1` 404 while off, the anonymous view's reads and no PLC write without a
  login, dev login), `tests/test_dev_feedback.py` (`APP_DEV_LOGIN`); `ui_scenario.py --role reader`: login screen,
  anonymous view on and off.
- **UI kit of template 0.10.0** (one kit basis for every app, the user's request 2026-12-09): `www/kit.js`,
  `www/kit.css` and `www/vendor/` (uPlot 1.6.32, MIT, listed in `fossinfo.json`; loaded only for a chart) are the
  template's, byte for byte; the app's own `style.css` lost every rule the kit has now. A **lost connection** to the
  controller is a dialog over the whole page (it names the controller's address and asks to check that it is
  reachable; nothing under it can be used; it closes by itself once the app answers) instead of the red banner, and
  the polls pause meanwhile. **No "Data Layer" pill** in the top bar and no tutorial step for it. A disabled button
  no longer highlights under the mouse; the text in pills and badges is centered on the letters.

Tested: `tools/check.sh`, `ui_check` admin + `--role reader` locally (headless); the user's UI check OK (2026-12-09).
Clean builds amd64 + arm64 2026-12-10, installed with `--service` on the **X7** (amd64) and the **X3** (arm64): state
running, heartbeat counting, settings kept, log clean, device back in OPERATING, `ui_check --device` OK on both.
Also `--role reader` on the X7; with the anonymous view off, `/public/v1/status` answers 404 through the
reverse proxy. RSS a few minutes after the start: 37.3 MB (X7), 34.7 MB (X3).

## 0.2.1 - 2026-11-25 (clean builds for amd64 + arm64)

- **Memory leak fixed: every Data Layer read of one of the app's nodes leaked ~70 B of native memory.** On the X7
  the app grew 4.4 MB/h (18.6 -> 39.6 MB anon in 5 h) while WebIQ polled `connections/.../iCounter`. Cause: the
  `ctrlxdatalayer` library (3.5.0 in the snap, same code in 3.6.0) wraps a provider callback's request data in a
  `VariantRef`; a read has none, so it creates a new native variant that it never deletes. The provider callbacks
  now close that data after every create / read / write (`frees_request`, from the template; gotchas #127).
  Verified with 0.2.1: X7 0.00 MB/h over 12 min with WebIQ reading, 0 B per REST read on the X7 and the X3.
## 0.2.0 - 2026-11-25 (clean builds for amd64 + arm64)

- **Data Layer addresses of the PLC variables: `ctrlx-ads-connector/connections/<controller>/<address>`** (was
  `.../plc/...` up to 0.1.1; user's choice). Data Layer clients that read the old addresses need the new ones. The
  settings need no change (node addresses are stored below the folder), so configurations of 0.1.x load as they are.
- Tested on the X7 and the X3: reads and writes (bTest / sTest) at the new addresses, UI check on both; contains
  `ctrlx-fbs` 2.7.0 (0.1.x: 2.5.1; not pinned by the kit, gotchas #118).

UI notes of the user (2026-11-25, feedback overlay):
- PLC browser: no "Add to Data Layer" in the tree's tool bar, no "Go" (Enter) and no copy button at the path field.
  The details of a variable show "Add to Data Layer" only while it isn't a node; once it is, a "Data Layer" section
  with its address in a field + copy button and "Remove from Data Layer" (no "Not in the Data Layer" text). The write
  hint shows only the type.
- PLC browser: a struct, array or namespace whose members are nodes lists them in its Data Layer section (was: "Not
  in the Data Layer" + "Add its N values", which then failed with "address already used").
- Node list: sortable columns (a click on a title: high → low / A → Z, the other way, unsorted) through the
  template's new `Kit.setupSortable` (kit.js / kit.css from the template).
- Settings: section "Browser" (was "PLC browser"); its read interval's help says it's only for the browser page and
  that the Data Layer nodes use each controller's poll interval.

## 0.1.1 - 2026-11-25 (built for amd64 + arm64 for the read-speed tests on X7 and X3)

- Poll statistics per controller in the status (`/api/v1/controllers`, `stats`): cycles, overruns (a cycle longer
  than the poll interval), value changes, read time; real period and cycle time (avg / max) over the last 10 s. The
  Data Layer node `controllers/summary` also has pollIntervalMs, periodMsAvg, cycleMsAvg.
- PLC browser title: the device name only when it differs from the controller name.
- Read speed measured on X7 and X3 (README "Read speed", KNOWN-ISSUES 14): 20 ms holds on both, also with 98 nodes;
  X3 with 98 nodes at 20 ms: 12 % of one core, 0.3 % of the reads late.
- Unit test `test_nodes_are_polled` waits for all its nodes (failed now and then under load: 1 of 10 parallel runs).

## 0.1.0 - 2026-11-24 (built for amd64 + arm64; tested on the X7)

- First version: TwinCAT controllers over ADS (pyads 3.6.0 + Beckhoff AdsLib): controller tiles with TwinCAT / PLC
  state and the route the controller needs, PLC browser (namespaces, variables, struct members, array elements, values,
  details, write), PLC variables as Data Layer nodes `plc/<controller>/<address>` with the PLC variable's type (one
  wildcard provider node, sum-read polling, writes through symbol handles), node list, "Add route" (untested), home
  screen widget "TwinCAT controllers", settings drawer, tutorial, About; roles view / operate / configure.
- Symbol / data type parser checked against the tables of a TwinCAT 3.1.4024 CX (`tests/fixtures/`); fake PLC for tests
  and local runs (`src/app/dev_fake_plc.py`, not in the snap).
- After the first X7 test: the error of a controller that resets the connection names the missing route; AdsLib's own
  log lines follow the app's log level (no "connection closed by remote" every 10 s); retries every 30 s after 6 failures.
- X7 (amd64): installed, Add route (by the user) -> connected to the CX, nodes read through the Data Layer with the PLC
  types, 36.5 MB RSS, `ui_check --device x7` OK; Data Layer writes of bTest / sTest into the PLC, wrong type / read-only
  / too long refused. X3 (arm64): installed, Add route (by the user) -> the same reads, writes and UI checks as on the X7, 36.3 MB RSS /
  1.2 % CPU. Roles as the test users on both.
