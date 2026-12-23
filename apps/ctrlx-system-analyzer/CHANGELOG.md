# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.

## Unreleased

## 0.5.4 (2026-12-23)

- Web server: up to 64 connections wait for their answer instead of 5 (`request_queue_size`, as in the template since 0.1.8,
  gotchas #102, KNOWN-ISSUES 31): with more at once the reverse proxy could answer HTTP 502.

## 0.5.3 (2026-12-23)

Built, never installed: replaced by 0.5.4 on the same day.

- A connection that the app itself loses during a request is logged and answered with an error (500). Until 0.5.2 it was
  dropped silently, because the web server ignored every `BrokenPipeError` / `ConnectionResetError` to keep the Logbook quiet
  when a page is closed while it loads (KNOWN-ISSUES 30, gotchas #139). Now only the browser's own connection is ignored
  (the template's `ClientGone`), also where it still gave a traceback: the answer to a missing login, an incomplete request.

## 0.5.2 (2026-12-12)

- **Fix: the CSV export of the system level answered HTTP 500** (`IndexError` in `queries.export`: the id columns of
  every level were built for each row, and the system entity `sys` has no app part; KNOWN-ISSUES 29). JSON and the
  other levels were not affected. New unit test exports every level as CSV.

## 0.5.1 (2026-12-11)

- `www/kit.js` from template Unreleased (gotchas #133): the connection dialog and the required login no longer close
  for a moment on a second Esc (Chromium closed them although `cancel` was prevented; kit.js reopened them, so
  they flickered).
- Test only: the UI check waits for the large chart to go after Esc instead of counting at once (KNOWN-ISSUES 27).

## 0.5.0 (2026-12-09)

- **The charts are `Kit.chart`s** (the kit took them from this app, the user's request 2026-12-09): the same palette,
  stable entity colors, legend, event lines with the box and the "Events:" legend row (counts "×2"), the large view
  behind the button at the card's top right (now the kit's `#chart-view`). New: Start | Pause and Reset zoom at each
  chart's top right. A drag over a chart still shows that range in every chart (Custom); Reset zoom (or a double
  click) goes back to the preset or range before the first drag; Pause holds one chart's picture while the data
  goes on. The box over event lines shows four and "+ N more".
- The range presets are a kit `.seg`; the page's own uPlot, large-view and chart code and its chart styles are gone
  (about 250 lines).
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
The Kit.chart charts with the devices' data (27 apps on the X7). RSS a few minutes after the start: 58.6 MB (X7),
55.8 MB (X3).

## 0.4.0 (2026-12-09)

The user's notes on the charts and the range bar (2026-12-09):

Tested: unit tests, `ui_check` locally, the user's UI check on the dev page; clean amd64 + arm64 snaps installed on the X7
and X3 (status, Data Layer, log, `ui_check --device` OK). Not on the COREvirtual (not reachable).

- **Large view behind a button**: each chart's card (or its box in a card with three charts) has an expand button at
  its top right that opens the chart large in the dialog; its tooltip is the "Click for a large view" hint. A click on
  the chart no longer opens it, and the zoom-in cursor over the chart and its legend is gone (drag-zoom stays).
- **Range presets follow the data**: a preset longer than the data so far is grayed out and can't be selected (its
  tooltip says since when there is data); the shortest (15 min) always works. When the chosen preset doesn't fit (right
  after a start: the default 1 h), the longest one that does is taken. "The data" = the RAM history or, with a medium
  selected, its first recorded minute: new `GET /status` field `dataSince` (`Queries.data_since`, the medium's files read
  at most every 5 min; `test_data_since_reaches_back_to_the_medium`). A preset needs at least its length minus 2 %
  (min. 2 min), as the oldest history bucket starts at a whole minute / 10 minutes.
- **Custom range**: a new **Custom** button after the presets; the From / To fields and Apply only show with it (filled
  with the range shown so far). A drag-zoom selects Custom too.
- A grayed-out preset doesn't highlight under the mouse (`style.css`; kit.css `.btn:hover` also applies to disabled
  buttons). The text after the presets ("RAM · every sample (5 s) · data since …") is gone; the place only shows the
  warning when the device clock is off (the user's notes on the page, 2026-12-09).
- **Event lines explained**: a legend row under each chart's series legend names the event lines in it ("Events:" with
  the line symbol, *service started / restarted / stopped*, *app updated*, *analyzer started*, *marker*, and ×N); with
  the mouse at a line (5 px) a box says what happened - type, time, app and text (up to 4 events, then "+ N more on the
  Events page") - and the line gets thicker. Only in the chart under the mouse; also in the large view. The Events page
  shows the same names and symbol in its Type column. KNOWN-ISSUES 25.
- Tutorial: a step for the charts (button, event lines); the time range step mentions grayed-out presets and Custom.
  `tests/ui_scenario.py`: presets and Custom, the event box at the analyzer's start line, the button (not a click on the
  chart) opens the large view; screenshots `range-custom`, `event-hover`, `apps-charts`.

## 0.3.1 (2026-12-01)

- **Memory leak fixed: every Data Layer read of one of the app's nodes leaked ~70 B of native memory**
  (ctrlxdatalayer 3.5.0 / 3.6.0 `ProviderNode` wraps the request data in a `VariantRef`; a read has none, so a
  new native variant is created and never deleted; found in ctrlx-ads-connector on the X7: +4.4 MB/h with WebIQ
  polling one node). The provider callbacks now close the request data after every create / read / write
  (`frees_request` from template 0.9.0, gotchas #127). Tests: the fake `ctrlxdatalayer` hands over
  `VariantRef` like the real one and counts unfreed ones (`test_request_data_freed`).

## 0.3.0

- **Login screen** (kit.js of template 0.7.0, first in ctrlx-amr-fleet 1.1.0; the user's request 2026-11-13 for remote
  access through IXON): opened without the ctrlX menu (an IXON web view, a bookmark:
  `https://<core>/ctrlx-system-analyzer/`), the page shows the kit's login screen for a ctrlX user - it logs in at the
  device's identity manager and keeps only the token - instead of "Session expired or no token - please reopen this app
  from the ctrlX menu". A token from the menu link, the tab or the ctrlX UI's own login (`idm_token`) is taken as
  before. An expired login (401) brings the login screen back ("Session expired - please log in again"); **Log out**
  behind the user button. While the setting below is off (the default), every path below
  `/ctrlx-system-analyzer/public/v1` answers 404, also with a made-up admin token and with `.` / `..` segments; the
  manifest still restricts `/ctrlx-system-analyzer/api` only.
- `www/kit.js` / `kit.css` = template 0.8.0. `app.js`: the data timer and the status poll skip while the login screen
  waits; after a login or *Log out* (event `kit:session`) the status and the shown page reload (markers follow the role)
  and the timer starts again; an export that gets 401 shows the login instead of a banner. Tutorial: a step for the user
  button.
- Server as in template 0.8.0: `web_server.py` `_public` (404 while `access.anonymousView` is off; dev only, with
  `APP_DEV_NO_AUTH`: `GET /public/v1/status`, so the local page needs no token), `GET /status` from
  `_status_body(scopes)` with `"anonymous": false` (the app's own fields kept: `serverTime`, `collector`, `history`,
  `recording`, `leakMetric`); `auth.py`: "Token expired - log in again" and the note on unrestricted paths; `config.py`
  `PUBLIC_PREFIX`, `DEV_LOGIN`.
- Dev: `./run-local.sh --login` (`APP_DEV_LOGIN=1`, `src/app/dev_login.py`, never in the snap): the page like one opened
  without the menu; users kit-admin, kit-configure, kit-operate, kit-view, kit-none (no permission), the password is the
  user name. The UI feedback overlay works there too.
- Tests: `tests/test_login.py` (with the setting off, every API route of the app answers 404 below `/public/v1`, also
  with a forged admin token, and nothing changes - the settings, the event markers; dot segments never reach the API;
  the manifest restricts `/api` only; the dev login); `test_dev_feedback.py` with `APP_DEV_LOGIN`; `ui_check --role
  reader` ends with the login screen (wrong password, a user without permission, dark, *Log out*, an expired token).
- **Anonymous view** (template 0.8.0; the user's request 2026-11-15, "everything a view user sees"): new setting
  `access.anonymousView` **Allow anonymous view access** (Settings → Access; default off, configure role, app data). On:
  a page opened without a login shows the overview, the apps with their processes, the charts, the leak table, the
  events and the CSV/JSON export, view only ("View only" in the top bar; the user button logs in): every read the view
  role may make answers below `/public/v1` too, always as the view role - `web_server.py` `_public` drops the
  `Authorization` header and every route asks `self._require(role)` instead of `auth.require` (404 for anything above
  view). Switching it off closes the routes at once (the page then shows the login).
- **Top bar** (the user's UI note on AMR Fleet, 2026-11-15; kit.js / kit.css of template 0.8.0): the **user button** (a
  user icon between light/dark and help) opens the login or, logged in, a dialog with who is logged in, the permission
  and **Log out** (moved out of the help menu); "View only" is a status pill; a thin divider separates the status pills
  from the buttons.
- Tests: `test_login.py` `AnonymousViewTest` (status; every read as for a viewer, everything else 404 also with a forged
  admin token; nothing changes; `/values` without writes; dot segments; switching off; only `_require` calls
  `auth.require`); `ui_scenario.py` `login`: the account dialog, the anonymous view (+ 390 px), the login offered there,
  switched off while viewing.
- Not built, not on a device yet (KNOWN-ISSUES 21).

## 0.2.1

- Leak analysis: the rolling window of the lower envelope spans **at least 10 minutes** (still 1/12 of longer ranges,
  at most a third of the points). Found in the multi-hour test on the COREvirtual 2026-11-14: glibc kept a freed 4 MB
  buffer of the test process for 5-10 min at a time, the 5-min window of a 1-hour range followed those plateaus, and a
  3 MB/h leak was only "possible" (fit 0.42); with the 10-min floor "growing", 3.0 MB/h, fit 0.98. Tests for both.

Multi-hour test 2026-11-14 (KNOWN-ISSUES 1, 17, 22): a 2 MB/h test leak on the X3 was "growing" from 40 min on (1.96-1.99
MB/h, fit 0.996-0.999 up to 5.1 h); after installing 0.2.1 there the 5.3 h came back from the **SD card**
(`/media/mmcblk1p1`): 1.946 MB/h, fit 1.0. Every other app on the X3 stable; the analyzer flat at ~70.5 MB RSS for 3.5 h.
COREvirtual (0.2.0, 3 MB/h): "possible" up to ~2 h, "growing" (2.91 MB/h, 0.994) at 2.7 h - the case 0.2.1 fixes.
0.2.1 is installed on the X3; not on the COREvirtual (it was off).

## 0.2.0

- **Kit UI** (template 0.5.0, user's request 2026-11-10): the page runs on the kit's `www/kit.js` / `kit.css`
  (API calls, roles, settings drawer, help menu + tutorial, About, light/dark) instead of its own copies; app code stays
  in `app.js` / `style.css`.
- **Three roles** view / operate / configure (new scope `ctrlx-system-analyzer.web.operate.x`, manifest names and
  descriptions for all three). View: every page, exports (`/status` `leakMetric` for the Leaks page). Operate: event
  **markers**. Configure: settings incl. the recording medium. Before: `.r` / `.rw`.
- The **Settings tab is gone**: the settings are in the kit's drawer, the analyzer's status card is on the Overview;
  the medium field has a refresh icon (looks for media again) instead of "Look for media" (user's note 2026-11-11).
- **Charts** (user's notes 2026-11-11): the legend shows a solid circle per line; legend values keep their width, so a
  card no longer grows while the cursor shows time and values; **a click on a chart opens it large** in a dialog (it
  follows the data, drag zooms, Esc closes). Chart colors follow light/dark mode.
- **Sortable tables**: the Apps and Leaks column titles sort high → low, low → high, unsorted (text columns A → Z
  first); the sorted column has an arrow and a bold title.
- **Settings drawer** (kit): help texts as ⓘ tooltips next to the labels, true/false as switches, *Save* stores and
  closes the drawer.
- **Styling** settings (new, as in the template): `style.accent`, `panel`, `text`, `panelDark`, `textDark`; page
  background, lines and secondary text are derived. **Light / dark** button in the top bar (per browser).
- **About** in the help menu: name, version, author, license (MIT), AI note (`GET /status` `about`; `config.py`
  `APP_AUTHOR`, `APP_URL`, `APP_LICENSE`, `APP_AI_NOTE`; `snapcraft.yaml` `license: MIT`).
- `/status` answers `role`, `canOperate`, `canConfigure`, `style`, `about`; `GET /values` lists the nodes for view
  (`NodeSpec.view_role`: `settings/active` only for configure), `PUT /values/<node>` needs operate
  (`NodeSpec.write_role`).
- Tests: `tests/test_about.py`, the role split in `tests/test_web_and_nodes.py`, UI scenario as reader and operator.
- **UI feedback overlay, dev only** (2026-11-09, from the kit template, user's request): `./run-local.sh` sets
  `APP_DEV_FEEDBACK` to the kit's `tools/ui-feedback/overlay.js`; the dev server (`src/app/dev_feedback.py`, hooks in
  `web_server.py` and `config.py`) adds it to the HTML pages and keeps the notes in `.dev/feedback.json`. Alt+click an
  element, type a note; skill `/ui-feedback` works through the notes. Only with `APP_DEV_NO_AUTH=1` outside the snap;
  `APP_DEV_FEEDBACK=0 ./run-local.sh` turns it off. Tests: `tests/test_dev_feedback.py`. No snap built with it
  (nothing in the snap changes behaviour).

## 0.1.1

Found on the real ctrlX CORE (arm64, 2026-10-30):
- The page takes "now" from the device (`serverTime` in `/status`): the CORE's clock was 7 days behind
  (NTP off), so every preset range showed an empty week-old window. A note in the range bar and the
  status list says how far the device clock is off; all times shown are the device's.
- The CORE's kernel has no pressure stall information (`/proc/pressure` missing): the overview says so
  instead of blaming the `system-observe` plug (`collector.pressure`: ok / missing / unreadable).
- UI scenario: on a device an app's chart may be empty.
- The analyzer's own start event belongs to its app: its leak-table row now counts its restarts
  (on the CORE it said 0 after two restarts) and fits only the data since the last one.
- Leak analysis fills in single dips far below their neighbours (Hampel filter) before fitting: read
  back from the USB stick (1-minute minimums) the CORE's test leak had a dip every ~10 min and was only
  "possible" (fit 0.48); with the filter "growing" (0.93). Saw teeth and restart drops are unchanged.

Verified on the real CORE (arm64, ctrlX OS with automationcore 4.6.5, 2026-10-30): the installer
connects both plugs; 213-215 processes / 425-437 threads at 122-136 ms CPU per 5 s sample (2.4-2.7 %
of one core); RSS 52 MB after 2 min, 57 MB after 35 min; RT threads of the automationcore with
policy/priority/core (cores 2-3); cgroup v2 grouping; UI through the reverse proxy (ui_check --device
core); Data Layer nodes. Leak test: a bash process growing ~34 MB/h rated "growing" (fit 0.98) after
30 min at process and app level and in `analysis/growing`. Recording to a USB stick (FAT32,
`/media/sda1`): all file kinds written, ~33 KB/min with threads; after an app restart the range
before it came back from the stick (charts, leak table, events).

## 0.1.0

First version (2026-10-27), from the user's design decisions:
- strict confinement + `system-observe` (not devmode; classic is impossible on Ubuntu Core) - the
  ctrlX installer connects it (probe snap, gotchas #67);
- history in RAM by default; optional long-term recording to an external medium the user selects,
  in `<medium root>/ctrlx-system-analyzer/` (`removable-media` plug);
- "tasks" = Linux threads (the scheduler's task timing nodes need a write to start - not included);
- charts with uPlot 1.6.32 (MIT, bundled).

Contents: collector for system / apps / processes / threads from `/proc`, RAM history in three
tiers with a memory budget, leak analysis, restart/update events and markers, CSV recording and
read-back on the medium, CSV/JSON export, web UI (overview, apps, leaks, events, settings), Data
Layer nodes (summary, growing apps, marker, recording state).
Chosen without asking: CSV files per day and app on the medium; PSS read every 30 s; process and
thread series only for processes/threads that have run for a minute; CPU in % of one core.

Verified on the COREvirtual (amd64, 2026-10-27): the installer connects both plugs; 176-180
processes / 744-1100 threads at 29-36 ms CPU per 5 s sample (0.6 % of one core); RSS 60 MB after
2 min, flat at 68.5 MB from 40 min on (40 MB budget then; default now 28 MB); UI through the reverse
proxy (ui_check --device), Data Layer nodes. Leak test: a bash process growing ~33 MB/h was rated
"growing" (process and app level, Data Layer `analysis/growing`) after 30 min - that needed two
fixes found in the test: the envelope with the steadier fit (single deep dips, gotchas #72) and own
series only for processes older than a minute (`sleep` churn, gotchas #71). Found on the way:
`ctrlx-bmg-umc` 5.7.0 on that COREvirtual adds ~4 threads per minute (290 -> 767 threads in 2 h).
Not tested: the real CORE (arm64 snap built, not installed), a real USB stick / SD card (recording
tested locally and in unit tests only), multi-hour ranges (the COREvirtual runs 4 h at a time).
