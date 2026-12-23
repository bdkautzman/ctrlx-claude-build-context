# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.

## Unreleased

## 1.3.3 (2026-12-23)

- Web server: up to 64 connections wait for their answer instead of 5 (`request_queue_size`, as in the template since 0.1.8,
  gotchas #102, KNOWN-ISSUES 37): with more at once the reverse proxy could answer HTTP 502.

## 1.3.2 (2026-12-23)

Built, never installed: replaced by 1.3.3 on the same day.

- No errors in the Logbook any more when a page is closed or reloaded while it loads (`Unhandled error for GET ...` with a
  `BrokenPipeError` / `ConnectionResetError` traceback per request; harmless; template's `ClientGone`, gotchas #139,
  KNOWN-ISSUES 36). A connection that the app itself loses is still logged.
- Tutorial: after "Show me" the ring moves to what it opened, e.g. the settings drawer (`www/kit.js` of the template, 2026-12-12,
  user's report from the Shape Detector); first build with it.

## 1.3.1 (2026-12-11)

- FOSS list (`fossinfo.json`): ctrlx-fbs 2.7.0 (was 2.5.1) - the versions the snap ships.
- `www/kit.js` from template Unreleased (gotchas #133): the connection dialog and the required login no longer close
  for a moment on a second Esc (Chromium closed them although `cancel` was prevented; kit.js reopened them, so
  they flickered).

## 1.3.0 (2026-12-09)

- Replace a map / upload one that is there already: asks with `Kit.confirm` instead of the browser's `confirm()`.
- The status refresh retries every 3 s while the connection is lost (the dialog) and goes on by itself after it.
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
RSS a few minutes after the start: 38.9 MB (X7), 52.1 MB (X3).

## 1.2.1 (2026-12-01)

- **Memory leak fixed: every Data Layer read of one of the app's nodes leaked ~70 B of native memory**
  (ctrlxdatalayer 3.5.0 / 3.6.0 `ProviderNode` wraps the request data in a `VariantRef`; a read has none, so a
  new native variant is created and never deleted; found in ctrlx-ads-connector on the X7: +4.4 MB/h with WebIQ
  polling one node). The provider callbacks now close the request data after every create / read / write
  (`frees_request` from template 0.9.0, gotchas #127) (also the `fleet/amr/**` node of the per-AMR input modes). Tests: the fake `ctrlxdatalayer` hands over
  `VariantRef` like the real one and counts unfreed ones (`test_request_data_freed`).

## 1.2.0

- **Top bar** (the user's UI note 2026-11-15, kit.js / kit.css of template 0.8.0): **"View only"** in the anonymous
  view is the role pill now, a status like "Simulation" and "5 AMRs · live" (was the clickable "View only · Log in");
  a new **user button** (user icon, the size of light/dark and help, between them) opens the login, or - logged in - a
  dialog with who is logged in, the permission and **Log out** (moved out of the help menu); a thin divider between the
  status pills and the buttons (hidden while the top bar wraps on a narrow screen).
- Tutorial: "Your permission" points at the role pill, a new step "Your login" for the user button, Help no longer
  mentions Log out. `tests/ui_scenario.py` `remote_access`: the account dialog, the user button in the anonymous view.
- Server side unchanged (its own anonymous view routes since 1.1.0).
- Clean amd64 + arm64 snaps built 2026-11-15 (`ctrlx_check --snap`: 0 errors, 0 warnings; 9.2 / 8.6 MB); installed
  and tested on the X7 and X3 2026-11-15 (KNOWN-ISSUES 33).

## 1.1.0

- **Remote access through IXON etc.** (user's request 2026-11-13): opened through an IXON portal's web view (or a
  bookmark) the page showed "Session expired or no token - please reopen this app from the ctrlX menu": such a link
  opens `https://<core>/ctrlx-amr-fleet/` without the `?token=` of the ctrlX menu link, and the restricted `/api`
  answered 401. Now (README "Remote access"):
  - **New setting `access.anonymousView`** "Allow anonymous view access" (default off, configure role, app data:
    saved and loaded with configurations; old configurations load with it off).
  - **Public, read-only routes** `GET /ctrlx-amr-fleet/public/v1/status`, `/view-config`, `/fleet[?since=]`,
    `/fleet/path?id=`, `/map`, `/map/tiles/...` - the handlers of the view routes. Only while the setting is on (read on
    every request, no restart): otherwise 404 for every `/public/v1` path. Always the view role: the path is not
    restricted, so an `Authorization` header is never read there (a made-up admin token gets nothing more). Nothing
    else below `/public/v1` (no writes, `/values`, `/settings`, `/maps`, `/amr-list`, `/appdata`). The manifest is
    unchanged: `/ctrlx-amr-fleet/api` stays restricted, `/public` is not added. `/status` answers `anonymous`.
  - **Page** (`www/kit.js` / `kit.css`): token from the URL, else the tab's kept one, else the ctrlX UI's
    `sessionStorage["idm_token"]`. Without a token: anonymous view (API base `/public/v1`, view-only controls, a
    *View only · Log in* button) or a **login screen** in the kit's look, light and dark. It logs in at the
    identity manager on the same site (`POST /identity-manager/api/v2/auth/token`) and keeps only the token: "Wrong
    user name or password" for a 401 there, "This user has no permission for AMR Fleet View" when the app answers 403.
  - **401 → login** instead of the "reopen from the ctrlX menu" banner (also for map uploads, now through
    `Kit.upload`), with "Session expired - please log in again"; requests wait while the login screen is open.
    Switching the setting off while someone views: the next status poll shows the login.
  - **Log out** in the help menu: forgets the token (and ends the identity manager session the login screen started,
    gotchas #110); the ctrlX UI's `idm_token` is left alone, but the tab doesn't take it again.
  - ctrlX OS 4.6 answers a wrong password with **HTTP 400** `"dynamicDescription": "Invalid credentials"`, not the 401
    of its REST spec (X7, X3, 2026-11-13; gotchas #121): the page tells it from "Too many sessions" by that text.
- **Kit fix** (also in the template's `kit.js`, latent there): `applyRole()` hid every `[data-role]` element the role
  may not see - `<body>` carries `data-role` too, so with no role (after Log out) the whole page went blank behind the
  login dialog. Found on the X7 with the first 1.1.0 build; fixed before hand-over (`[data-role]:not(body)`).
- Dev only: `./run-local.sh --login` (`APP_DEV_LOGIN=1`): the API needs a token like on a device and the dev server
  stands in for the identity manager's login with fixed users (`src/app/dev_login.py`, never in the snap);
  `APP_DEV_TOKEN_SECONDS` shortens the tokens. The UI feedback overlay works in both modes.
- Tests: `tests/test_public_access.py` (setting off → 404 everywhere, also with a forged admin token; on → the GET
  routes without a token, same answers as the view role; writes/settings/values → 404; forged token stays view; toggle
  without restart; `/api` still needs a token; the dev login); `tests/ui_scenario.py` `--role reader`: login screen,
  wrong password, no permission, 401 → login, anonymous view, log in / log out there, switched off while viewing.
- Unchanged: the ctrlX menu link, the home screen widget, roles and scopes, the `/api/v1` routes.
- **Tested on the real X7 (amd64) and X3 (arm64)** 2026-11-13/14 with clean builds of both snaps (`--service` installs,
  previous state OPERATING restored): the identity manager and the reverse proxy probed, the public routes, the setting
  and forged tokens through the API, the page without a token against the real identity manager in headless Chromium
  (login, wrong password, log out, session ended on the device, anonymous view, switched off while viewing), and
  `ui_check --device` (menu link) as admin and the three test users - all OK (`KNOWN-ISSUES.md` 29-32).
- **Tested by the user 2026-11-14:** through a real IXON web view, and with a user that has none of the app's
  permissions ("This user has no permission ...") - both OK. The UI checked on the `run-local.sh --login` page.
- Handed over like 1.0.0 as **one file for both architectures** (user's go-ahead 2026-11-14):
  `ctrlx-amr-fleet_1.1.0.app` (17.9 MB, unsigned, `tools/make-app.sh`) with exactly the two clean snaps tested above;
  `check.sh --release` OK for both. The X7 and X3 run the same content (hashes of `www/`, the app code and
  `snap.yaml` compared on the devices), so the file was not installed again. Tag `ctrlx-amr-fleet/v1.1.0`.

## 1.0.0

- **First release** (user's request 2026-11-12): the app as of 0.6.0, no code changes - version 1.0.0.
- Handed over as **one file for both architectures**: `ctrlx-amr-fleet_1.0.0.app` (`tools/make-app.sh`) with the
  amd64 and the arm64 snap, each a full clean build; the device installs the snap of its own architecture.
  Unsigned: installs on devices that allow apps from unknown sources.
- Tested 2026-11-12 with that one file on the real X7 (amd64) and X3 (arm64): install, Data Layer, API roles,
  `ui_check --device` as admin and the three test users (`KNOWN-ISSUES.md`).

## 0.6.0

- **Kit UI** (template 0.5.0, user's request 2026-11-10): the page runs on the kit's `www/kit.js` / `kit.css`
  (API calls, roles, settings drawer, help menu, About, light/dark) instead of its own copies; app code stays in
  `app.js` / `style.css`. The app keeps its own help menu entries and map tutorial.
  - **Three roles** view / operate / configure (new scope `ctrlx-amr-fleet.web.operate.x`; manifest, menus and
    widget list all three). Configure: settings, map uploads, AMR list. Operate: writes of the app's writable Data
    Layer values through the web API (`PUT /values/<node>`, `NodeSpec.write_role`). View: map, list, details,
    `GET /values` (without `settings/active`, `NodeSpec.view_role`). `/status` answers `role`, `canOperate`,
    `canConfigure`, `style`, `about`.
  - **Settings drawer**: help texts as ⓘ tooltips next to the labels, true/false as switches, *Save* closes the
    drawer; *Input* takes the whole row (`wide`); the AMR list is one line with *Edit…* (dialog to add, remove,
    upload and download ids).
  - **Light / dark** button in the top bar (per browser) with new settings `style.panelDark` / `style.textDark`;
    the map colors stay as set.
  - **About** in the help menu: name, version, author, license (MIT), AI note (`GET /status` `about`;
    `config.py` `APP_AUTHOR`, `APP_URL`, `APP_LICENSE`, `APP_AI_NOTE`; `snapcraft.yaml` `license: MIT`).
  - *Rotate map with AMR* is a switch; map keys are ignored while the drawer or a dialog is open (Esc closes
    About again).
- Manifest: scope names and descriptions for the three roles.
- Tests: `tests/test_about.py`, role split in `tests/test_web_and_nodes.py`, UI scenario for reader and operator.
- **UI feedback overlay, dev only** (2026-11-09, from the kit template, user's request): `./run-local.sh` sets
  `APP_DEV_FEEDBACK` to the kit's `tools/ui-feedback/overlay.js`; the dev server (`src/app/dev_feedback.py`, hooks in
  `web_server.py` and `config.py`) adds it to the HTML pages and keeps the notes in `.dev/feedback.json`. Alt+click an
  element, type a note; skill `/ui-feedback` works through the notes. Only with `APP_DEV_NO_AUTH=1` outside the snap;
  `APP_DEV_FEEDBACK=0 ./run-local.sh` turns it off. Tests: `tests/test_dev_feedback.py`. No snap built with it
  (nothing in the snap changes behaviour).

## 0.5.0

- Settings: **Map file** is a drop-down of the available maps - the `.txt` files in the app's app data
  folder (with their size) and the bundled maps; a configured file that is missing shows as "not found".
  **Upload map…** stores a map file in the app data at once and selects it (*Save* shows it): streamed to
  a temp file (`*.tmp`, not part of configurations), name cleaned to A-Z a-z 0-9 `.` `_` `-`, `.txt`, at
  most 64 MB, map points in the first 64 KB; replacing a file in the app data asks first; upload progress
  in percent. Replacing the active map reloads it at once. Web API `GET /maps`, `PUT /maps/<name>[?replace=1]`.
- Simulation: the navigation grid keeps its cells in byte and int arrays instead of Python sets, lists and
  a Counter: 103 x 177 m map 3.9 -> 0.3 MB kept (peak 5.5 -> 0.4 MB), a 208 x 356 m map (40 mm cells,
  320k nav cells) 15.2 -> 1.0 MB (peak 23.9 -> 1.7 MB); measured with tracemalloc in the build VM.

## 0.4.0

- Input modes (new setting `fleet.input`, in the settings and the app data): `fleet-json` (default, as
  before: the whole fleet as one JSON string in `fleet/amrs`), `amr-json` (one JSON string node per
  AMR: `fleet/amr/<id>`) and `amr-fields` (one node per value and AMR: `fleet/amr/<id>/x`, `y`,
  `rotation`, `battery`, `name`, `state`, `info`). Per-AMR writes are validated one by one and merged
  into one fleet update per write cycle (when the writes pause for 20 ms, at the latest after 200 ms);
  number nodes accept any number type; `fleet/amrs` is
  read-only there and shows the merged fleet.
- AMR list for the per-AMR modes: `amr-list.txt` in the app data (default AMR-01 ... AMR-04), edited in
  the settings - add / remove ids, upload or download a list file - and stored with Save; changes from
  outside (Manage app data, loaded configurations) are picked up. Web API `GET` / `PUT /amr-list`.
- One wildcard provider node serves `fleet/amr/**`, registered only in the per-AMR modes (no node per
  AMR and value).
- Settings rules may give an enum `enumLabels` (shown in the select, the value is stored).
- `scripts/perf_test.py --inputs`: writes a fleet through the device's REST bulk API in each input mode
  and measures the app and the device. Real CORE, 5 updates/s, app CPU at 10 / 50 / 200 AMRs: whole
  fleet JSON 1.1 / 2.5 / 7.2 %, JSON per AMR 2.6 / 9.2 / 31.6 %, node per value 6.6 / 29.2 / 50.8 % (200
  AMRs per value: only 2.1 updates/s reached) - ~0.24 ms per node write; the settings help says so.

## 0.3.1

- AMR list: a tile writes only values that changed, and tiles outside the visible part of the list are
  not laid out or painted (`content-visibility`). Every tile was rewritten with each fleet update (since
  0.1). A/B test at 200 AMRs against 0.2.4 and 0.3.0: layout 193 / 178 -> 18 ms/s, style 34 -> 5 ms/s,
  overview 2.9 / 2.7 -> 3.2 fps, locked 2.3 / 2.2 -> 3.0 fps. Same for the fleet status pill.
- AMRs keep their shape (body with heading arrow) when zoomed out, at least 16 px long; the small
  arrowhead below 14 px was hard to see.
- Crosshair: the AMR's blue outline (as when locked) pulses three times for 2 s, then goes; zoomed out
  it is drawn bigger (at least 60 px) so the AMR is easy to find.
- Double-click on the locked AMR unlocks it.
- Top bar: pills and buttons have one height (26 px); the help button was 24 px (28 px on phones).
- Tutorial: the ring over the step's control pulses as long as the step is shown (it blinked 3 times).
- `scripts/browser_ab.py`: A/B test of page versions in headless Chromium against one local app.

## 0.3.0

- AMR paths: a path button on each AMR tile (next to crosshair and lock) draws where the AMR drove, in
  a darker shade of its color; several paths at once, remembered per browser. The app keeps the paths
  in memory (new setting `fleet.pathHistoryMinutes`, default 5, 0 = off; one point per 0.25 m, at most
  200,000 points for all AMRs), so a path is complete as soon as it is switched on;
  new route `GET /fleet/path?id=`; `/view-config` has `pathHistoryMinutes` and `pathStepM`.
- Help button (`?`, top right) with the app's GitHub page and a tutorial: a card at the bottom of the
  map steps through the controls with arrow buttons (or ← →); the control of each step blinks, the AMR
  steps use an example AMR that pulses on the map, and "Show me" does the step's action.
- The tile buttons (crosshair, lock, path) are in one row.

## 0.2.5

- Less memory for big maps (0.2.4 on a real CORE: 62-63 MB instead of 49-51 MB with the 103 x 177 m
  map; Python keeps the memory of short-lived objects): the map file is parsed in 256 KB chunks
  instead of one regex pass over the whole file (parser peak 7 MB instead of 39 MB), and each tile level is
  derived from the bitmap bytes of the level below instead of a set of all occupied cells (peak 2 MB
  instead of 23 MB, and 2.3 s instead of 5.0 s for all 7 levels in the emulated build VM).
- The file size limit is checked with `fstat` before reading; `read(limit + 1)` allocated the full
  64 MB limit up front.
- Measured on the real CORE (with 0.3.0, 2026-10-24): 55-58 MB during the big-map test instead of
  62-63 MB, peak 60 MB instead of 82 MB; the big map is ready after 4.9 s instead of 6.8 s.

## 0.2.4

- Browser: while the view moves from frame to frame (locked onto an AMR, panning, zooming) the map is
  drawn straight onto the canvas again; the cached map layer is used once the view stands still. In 0.2.3
  the layer was redrawn and copied every frame while locked - slightly slower than before (measured).

## 0.2.3

Performance (from the 2026-10-23 test: 103 x 177 m map, 10-200 AMRs, COREvirtual and real CORE):
- The map loads in a background thread: the web UI is there right after a (re)start and a settings save
  answers at once; the previous map stays until the new one is ready, the page shows "Loading map ...".
- Map loading ~3x faster: one regex pass for files without commas (decimal-comma files keep the careful
  line-by-line path), cell size from the distinct values, cells via lookup tables.
- Right after loading, all tile levels are built in the background (each from the level below), so the
  first tile of a zoom level no longer waits ~1 s on a CORE.
- Simulation on a fixed 200 ms rhythm: the work of a step no longer stretches the period (200 AMRs on a
  CORE reached 3.6 instead of 5 updates/s).
- Browser: the map is drawn into an offscreen layer only when the view, the colors or the loaded tiles
  change; while AMRs move only they are redrawn. AMRs zoomed far out keep 8 px (was 18 px) and are drawn
  as an arrowhead below 14 px; smaller minimap dots with many AMRs.

## 0.2.2

- Simulation scales to big maps and many AMRs (performance tests): up to 200 AMRs (was 50); A* paths
  instead of a breadth-first search over the whole map, goals within 25 m, at most 4 new paths per 200 ms
  step, avoid zones and neighbour checks only for nearby AMRs (coarse position grid). 200 AMRs on a
  103 x 177 m map: ~200 ms per step in the emulated build VM (was ~2 s), a few ms on a COREvirtual.
- Simulation picks the right floor when the walls are the map border: a region may touch the map edge
  with up to 5 % of its cells (door gaps). Before, a building with doors in its outer wall made the
  simulation use a small enclosed pocket (e.g. inside a rack pair).
- `scripts/make_large_map.py`: generator for a 103 x 177 m test map in the HMI_Map.txt format
  (shelving, production, open area; deterministic per seed).

## 0.2.1

- Simulation: AMRs no longer deadlock in narrow free space. After replanning around a blocking AMR they
  went back to their own cell centre first - often towards the blocker - and stayed "blocked" for
  minutes (seen on the COREvirtual with the bundled map: all 4 AMRs stuck). Regression test on the
  bundled map at the real 200 ms step (the open-room test with larger steps did not show it).
- Widget: rows are rebuilt only when name, state, rounded battery, staleness or colors change (it
  replaced all rows every 2 s - needless work on the busy ctrlX home screen).

## 0.2.0

- AMR list: a click on a tile expands its details (state, battery, position, heading, speed, last
  update, `info` fields); only the crosshair moves the map, the lock follows. Double-click on a tile
  no longer locks.
- Fleet JSON: optional `info` object (up to 16 fields) per AMR; the app adds `speed` (map units/s).
- Styling settings: accent, panel and text colors (the rest of the page is derived from them), map
  background/floor/walls/grid, stale AMRs and the AMR color list - color picker + hex field each,
  live preview, "Default colors".
- Read-only users (`.web.all.r`): no settings button, `#settings` does nothing, and GET /settings,
  /settings/meta and /values answer 403. The view gets its colors and units from the new
  GET /view-config.
- ctrlX home screen widget "AMR Fleet" (`widgets.js`, tag `ctrlx-amr-fleet-widget`): AMRs with name,
  state and battery; uses the ctrlX UI's login; "Open" starts the full view.
- Map labels are placed where they don't cover other labels or AMRs (else left out; the selected and
  the locked AMR always keep theirs); label colors follow the map floor.
- Simulation: AMRs keep their footprints apart, wait when blocked and plan around each other; they
  report goal, distance and trips as `info`.
- Narrow screens (<= 600 px): one-row top bar (icon-only settings, no simulation badge), smaller
  minimap, the lock bar at the top.

## 0.1.1

- Simulation: headings are wrapped to -180..180 degrees (they grew without bound, e.g. -495).
- `<body data-ui-ready>`: "true" once the first fleet answer is in and no visible map tile is loading.
- UI test: `tests/ui_scenario.py` for `tools/ui_check.py` (headless Chromium) replaces the QuickJS harness.

## 0.1.0

- Created from the ctrlX Python web-app template (0.1.4).
- Data Layer node `fleet/amrs`: all AMRs as one JSON string (id, x, y, rotation; optional name,
  state, battery), validated, rejected writes report `fleet/last-error`; status nodes `fleet/count`,
  `fleet/updates`, `fleet/rejected`, `map/info`.
- Occupancy map from a point-list file (bundled `HMI_Map.txt` or a file in the app data), reloaded on
  change, served as PNG tiles per zoom level.
- Web UI: canvas map with pan, zoom, pinch, fit, north-up, lock to an AMR (optionally heading-up),
  interpolated motion, labels, minimap, AMR list with filter, settings drawer.
- Built-in AMR simulation for demos and tests.
