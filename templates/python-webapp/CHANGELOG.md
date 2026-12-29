# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.
Every release needs a higher version than the previous one (ctrlX validation rule).

## Unreleased

- **No Logbook errors when a page is closed while it loads** (`src/app/web_server.py`, user's request 2026-12-23, found with
  the Barcode Reader): the answer to a browser that is gone failed with a `BrokenPipeError` or `ConnectionResetError`, logged
  as `Unhandled error for GET ...` with a traceback per request. The client's connection now raises `ClientGone`, which
  ends the request with a debug message. A `ConnectionError` of the app's own work (a PLC, a camera) stays an error with
  a 500 answer - so do not catch `BrokenPipeError` / `ConnectionResetError` in `_dispatch` instead (gotchas #139). In all
  eight apps since the same day (ADS Connector, Shape Detector, Simple HMI 0.3.2, AMR Fleet 1.3.2, Barcode Reader,
  System Analyzer 0.5.3, Core Connector 0.5.2, Network Scanner 0.4.2). Replaces the
  `except ConnectionError` in `_dispatch` (found with ctrlx-datalayer-tools on the X3, same day).
- Test `test_many_connections_at_once_are_not_refused` for the listen backlog of 64 (0.1.8, gotchas #102): four apps still had
  Python's 5 (AMR Fleet until 1.3.2, Core Connector 0.5.2, Network Scanner 0.4.2, System Analyzer 0.5.3).
- **Tutorial: "Show me" moves the ring to what it opened** (`www/kit.js`, user's report 2026-12-12 from the Shape
  Detector): after "Show me" of the Settings step the drawer slid in, but the ring kept blinking where the settings
  button is - now under the drawer. The ring now follows what the action opened: the step's new `shows()` if it has
  one, else a settings drawer or dialog that opened with it; back on the step's control once that closes or the step
  changes. All apps' `www/kit.js` updated (identical to the template's).
- **Connection dialog: Esc no longer closes it for a moment** (`www/kit.js`): Chromium closed the modal dialog on a
  second Esc without a click in between although its `cancel` was prevented; kit.js reopened it, so it flickered and
  lost the focus, and `ui_check.py` failed now and then at the connection-lost step. Esc is now blocked at its keydown
  while the connection is lost (gotchas #133). The same for the **required login** (no anonymous view): it flickered
  the same way on a second Esc. `tests/ui_scenario.py` presses Esc twice on both dialogs and counts `close` events
  instead of checking `[open]` right after the key press, waits for `Kit.confirm`'s answer in the gallery step (it
  comes with the dialog's later `close` event) instead of reading it at once, and runs the gallery step only when
  `www/kit-gallery.html` is there (`tools/new_app.py` leaves it out: a new app's UI check timed out after 90 s).
- `tests/test_about.py` accepts a bare `url:` in the snap description: an app created without a url (empty
  `url` in kit.toml, user's choice 2026-12-11) has no App page link and `APP_URL = ""`.

## 0.10.0 - 2026-12-09

One UI kit basis for every app (the user's request 2026-12-09): `www/kit.js` + `www/kit.css` are the same in every
app and reach them by copying; what several apps had built for themselves is now in the kit, and an app builds only
its own parts on top (`app.js`, `style.css`). Copied into all seven apps (user's OK 2026-12-09, "Looks good, migrate"):
`www/kit.js`, `www/kit.css` and `www/vendor/` (uPlot) are byte for byte the template's.

- **UI kit gallery** `www/kit-gallery.html` (+ `kit-gallery.js`): every part of kit.css / kit.js on one page with its
  class names, light and dark - `./run-local.sh`, then `/<snap>/kit-gallery.html`. Development only: `tools/new_app.py`
  leaves it out of a new app.
- **New in kit.css** (from the apps): `table.data` in a `.table-wrap` (muted header that stays on top, a line under each
  row, `.num`, `tr.clickable` / `tr.selected`; template, Network Scanner, System Analyzer, Simple HMI, Barcode Reader,
  ADS Connector had one each), `.empty-state`; `.toolbar` (+ `.toolbar-sep`) above a table or chart; key figures
  `.stats` / `.stat` (+ `-label`, `-value`, `-sub`, `-ok|warn|err|accent`; Network Scanner, System Analyzer); `.badge`
  (+ `-ok|warn|err|accent`; Barcode Reader, Network Scanner, System Analyzer); `.tab-count` (+ `-warn|err`; Simple HMI,
  Network Scanner); segmented buttons `.seg` + `.btn-seg` with `aria-pressed` (System Analyzer, Simple HMI, Network
  Scanner); `.btn-danger` (+ with `.btn-primary` filled, with `.btn-ghost` text only; Core Connector, ADS Connector,
  Network Scanner); `.btn-square` (icon only, as high as a field; System Analyzer, Simple HMI); `.with-button`
  (Barcode Reader, System Analyzer, Simple HMI); `.meter` (Core Connector, Network Scanner); `.note` / `.note-info`,
  `.banner-warn` (Core Connector, ADS Connector, Barcode Reader, Simple HMI); `pre.code` (Core Connector, ADS
  Connector); `.pill-err`, `.pill-accent`; `--selected`; utilities `.num`, `.nowrap`, `.spacer`, `.sr-only`,
  `.text-ok|warn|err`, `.ic-fill`. Search, e-mail, URL, date/time fields and `textarea` (monospace) look like the
  other fields. `.btn` doesn't wrap its text; a disabled `.tool` is grayed out like a disabled `.btn`.
- **New in kit.js**: `Kit.confirm({title, text, items, ok, danger})` - "Are you sure?" as a kit dialog (from Simple
  HMI's recipes) instead of the browser's `confirm()` (Core Connector, ADS Connector, AMR Fleet, Network Scanner);
  the settings drawer's "Reset to defaults" uses it. `Kit.fmtTime`, `Kit.fmtBytes`, `Kit.f32` (the template's
  app.js, Simple HMI, ADS Connector), `Kit.cssColor` (chart colors; System Analyzer, Simple HMI), `Kit.svg`; icons
  plus, pencil, copy, trash, search, filter, chevron (each in two to four apps' own sprites).
- **A disabled button no longer highlights under the mouse** (the user's UI note on the System Analyzer's grayed-out
  time-range buttons): `.btn`, `.btn-primary`, `.tool` (and the new danger / segmented buttons) hover only
  `:where(:not(:disabled))`. `:where()` adds no specificity, so an app's own `.btn-x:hover` in `style.css` still
  wins - an app's own button class with a hover color uses the same `:where(:not(:disabled))`.
- **Charts in the kit** (user's request 2026-12-09, from the System Analyzer): `Kit.chart(node, opts)` - a time chart
  with uPlot 1.6.32 (MIT, `www/vendor/`, the same files as the System Analyzer and Simple HMI, listed in
  `fossinfo.json`; loaded on the first chart only). Series colors from `Kit.PALETTE` (checked for color-vision
  deficiencies) or a kit variable; axes and grid in the theme's colors, rebuilt on light/dark and new colors; legend
  with fixed value widths; follows the card's width; drag over it to zoom in (or `onZoom` for the app's own range),
  double click back (`kit:zoom` event); event lines with a hover box and an "Events:" legend row; a large view in a
  dialog (button at the top right of the card); time axis in 24 h like `Kit.fmtTime`, value axis with the decimals
  the ticks need. Its own buttons at the chart's top right, above the plot (user's notes 2026-12-09): Start | Pause
  for a time chart (paused, `chart.set()` keeps the newest data but the picture holds still; a drag zoom pauses;
  Start shows the newest again) and Reset zoom as an icon (grayed while not zoomed; double click does the same).
  `time: false` (+ `xLabel`, `xUnit`) for a chart that is not over time: a number axis, Reset zoom only.
  For the apps' own charts (System Analyzer): `yRange(min, max)` (the app's value range), `xAxis` /
  `yAxis` (uPlot axis options merged over the kit's: tick labels, axis title), `title` / `subtitle` of the large view
  as texts or functions, `sync` (one cursor over several charts), `onZoom` (the app fetches the zoomed range; a paused
  chart then follows); methods `zoomTo([from, to])`, `xRange()`, `setZoomed(on)` (Reset zoom for the app's own zoom),
  `redraw()`. The event legend counts events of one name ("service restarted ×2"); the hover box shows four and
  "+ N more". The large view is `#chart-view` (`-title`, `-sub`, `-plot`, `-close`), so an app's own `#chart-dialog`
  doesn't clash.
- About lists the libraries an app names in `GET /status` `libraries` (`{"uPlot": "1.6.32"}`).
- A chart zoomed by the app (`onZoom`) into a range without data keeps Reset zoom next to its "no data" text (it
  had no buttons then; found with the System Analyzer: a drag over the minutes before its start).
- `kit:style` fires only when the page colors change (every status refresh applied them and fired it, so every
  `Kit.chart` was rebuilt and lost its cursor; found with the System Analyzer on `Kit.chart`).
- **A lost connection is a dialog, not a red banner** (user's request 2026-12-09): kit.js notices it on any request
  (no answer; the reverse proxy's 502/503/504 that is not the app's own JSON; HTML where the API answers JSON = no
  route, the app uninstalled) and checks again 1.5 s later; still gone -> a modal dialog over the whole page that
  names the controller's address and asks to check that it is reachable (cable, Wi-Fi, VPN, power) - or, when the
  controller answers but the app doesn't, that the app may be restarting, stopped or uninstalled (Settings → Apps).
  Nothing under it can be used, Esc doesn't close it; it tries again every 3 s and on "Try again", and closes by
  itself when the app answers (`kit:online` event, `Kit.offline`). `Kit.poll` pauses meanwhile; the requests fail
  with `err.offline` and show no banner.
- **No Data Layer pill in the top bar** (user's request 2026-12-09, whatever the state): `#conn` and its tutorial step
  are gone; the Overview's status card shows the Data Layer state.
- Text in pills, badges and tab counts is centered on the letters (`text-box: trim-both cap alphabetic`, same heights;
  the user's UI note "not centered vertically"); browsers without `text-box` keep the line-height version.
- The template's page uses the kit: the Data Layer values are a `table.data`, `Kit.f32` instead of its own copy;
  its status refresh runs through `Kit.poll` (paused while the connection is lost).
- `tests/ui_scenario.py`: the tutorial's disabled Back button doesn't change under the mouse, the enabled one does;
  "Reset to defaults" asks (Cancel keeps the settings); the gallery light + dark (full-page screenshots), every
  disabled button kind without hover, `Kit.confirm` (OK, Esc, danger), the gallery table's filter, sorting and Delete;
  no Data Layer pill in the top bar; the browser offline -> the connection dialog
  (the address, Esc, the page under it not clickable, no banner, closed when back online), HTML instead of JSON -> "The
  app is not there"; the gallery chart (legend, event legend, Start / Pause: the picture moves live and holds still
  paused, a drag zoom pauses, Reset zoom, double click, the large view with the same buttons), the chart that is not
  over time (Reset zoom only) and the "app not answering" demo (502). On a device the offline test allows the 404 of
  kit.js' probe `GET /public/v1/status` (the anonymous view is off by default) - only for that step.

Tested: `tools/check.sh`, `ui_check` (admin, `--role reader`) locally; the user's UI check OK (2026-12-09). Clean
builds amd64 + arm64 2026-12-10, installed with `--service` on the **X7** (amd64) and the **X3** (arm64): state running,
heartbeat counting, settings kept, log clean, `ui_check --device` OK on both; the connection dialog on the X7 names
192.168.1.5. RSS a few minutes after the start: 35.5 MB (X7), 33.0 MB (X3). The same kit in all seven apps, each built
and tested on both devices the same night (their CHANGELOGs).

## 0.9.0 - 2026-12-01

- **Memory leak fixed in the Data Layer provider: every read of an app's node leaked ~70 B of native memory**
  (ctrlxdatalayer 3.5.0 / 3.6.0: `ProviderNode` wraps the request data in `VariantRef`, a read has none, so a new
  native variant is created and never deleted; found in ctrlx-ads-connector on the X7 2026-11-25: +4.4 MB/h with
  WebIQ polling one node). `datalayer_service.frees_request()` wraps on_create / on_read / on_write and closes the
  request data afterwards (gotchas #127). Every app built from 0.8.0 or earlier has the leak: copy
  `frees_request` and the two `ProviderNodeCallbacks(...)` lines (plus the fake `VariantRef` for its tests).
  A workaround for a library bug (reported: boschrexroth/ctrlx-automation-sdk#258): remove it once ctrlx-datalayer
  is fixed (issue text and removal steps: `docs/ctrlx/upstream-issues/ctrlxdatalayer-provider-read-leak.md`).
- `Kit.setupSortable(table, sort, render)`: table columns sorted by a click on their title (`<th data-sort>`,
  `data-text` for text columns): high → low, low → high, unsorted; arrow and bold title on the sorted column (from
  the System Analyzer; first used by ctrlx-ads-connector's node list, 2026-11-25). Styles in `kit.css`. Apps keep
  their copies of `kit.js` / `kit.css` until they need it.
- Ported to every app on 2026-12-01 (AMR Fleet 1.2.1, Barcode Reader 0.4.1, Core Connector 0.4.1, Network Scanner
  0.3.1, System Analyzer 0.3.1, Simple HMI 0.2.2; only `frees_request` and the fakes - their `kit.js` / `kit.css` stay).
- Clean amd64 + arm64 snaps installed on the X7, the COREvirtual and the X3 (2026-12-01): status API, Data Layer
  reads (3-7 B per read; 0.8.0 on the X3: 72 B) and writes (KNOWN-ISSUES 1).

## 0.8.0 - 2026-11-15

- **Top bar** (the user's UI note on AMR Fleet, 2026-11-15): the status pills | the buttons, with a thin divider
  between the two groups (kit.js inserts it; hidden while the top bar wraps on a narrow screen). **"View only"** in the
  anonymous view is the role pill now - a status like the others, not a button (was "View only · Log in").
- **User button** `#btn-user` (a user icon, the size of light/dark and help, between them; kit.js creates it): in the
  anonymous view it opens the login; logged in, a dialog with who is logged in, the permission and **Log out** (moved
  out of the help menu); hidden while the login screen covers the page and on the dev server without login.
- **Anonymous view in every app** (the user's request 2026-11-15; ctrlx-amr-fleet 1.1.0 had the first): new setting
  `access.anonymousView` "Allow anonymous view access" (default off, configure role). While it is on, every GET route
  of the view role (and POST routes listed in `PUBLIC_READ_POSTS`, reads with a body) answers below `/public/v1` too -
  the same handlers, always as the view role: `_public` drops the `Authorization` header, and every route asks
  `Handler._require(role)` (instead of `auth.require`), which gives the view role there and 404 for anything more.
  Off: 404 everywhere, as before. `GET /values` there has `canWrite: false`.
- Tests: `tests/test_login.py` `AnonymousViewTest` (status, values like a viewer's without writes, everything else 404
  also with a forged admin token, a listed POST still view only, dot segments, switching off, only `_require` calls
  `auth.require`); `ui_scenario.py` `login` (`--role reader`): the account dialog, the anonymous view (+ narrow), the
  login offered there, switched off while viewing. Tutorial: a step for the user button.
- Clean amd64 + arm64 snaps built 2026-11-15 (`ctrlx_check --snap`: 0 errors, 0 warnings; 9.1 / 8.5 MB); not on a
  device yet.

## 0.7.0 - 2026-11-14

Login and remote access from ctrlx-amr-fleet 1.1.0 (user's request 2026-11-13: the IXON portal's web view showed
"Session expired or no token"; tested there on the X7 and X3 and by the user through IXON; ported 2026-11-14 on the
user's go-ahead "after device test"). `kit.js` / `kit.css` are now the same files as in AMR Fleet 1.1.0.
- **Token sources** (kit.js): the URL (`?token=`, the ctrlX menu) → the tab's kept token → the ctrlX UI's
  `sessionStorage["idm_token"]`.
- **Login screen** when there is none: GET `/public/v1/status` answers 404 → a dialog for a ctrlX user that posts to
  the device's identity manager (`/identity-manager/api/v2/auth/token`) and keeps only the token. "Wrong user name or
  password" (ctrlX OS 4.6 answers 400 "Invalid credentials", gotchas #121), "This user has no permission for <app>"
  (403 from the app).
- **401 → the login again** with "Session expired - please log in again" (was a banner "reopen this app from the
  ctrlX menu"); auth.py: "Token expired - log in again".
- **Log out** in the help menu (while there is a token): forgets it and ends a session the login screen started.
- **Anonymous view** support in kit.js ("View only · Log in" button) for an app that offers read-only routes below
  `/public/v1` behind a setting; the template offers none (`web_server.py` `_public`: 404; the rules in
  `docs/ctrlx/web-ui-and-reverse-proxy.md`).
- `Kit.api` / `download` / `upload` and the new `Kit.fetchApi` wait while there is no session; `Kit.poll` skips;
  event `kit:session`; `Kit.API` / `Kit.token` are getters; `Kit.hasSession`, `Kit.anonymous`, `Kit.login()`,
  `Kit.logout()`.
- Fix: `applyRole()` hid `<body>` when the role was cleared (it carries `data-role` too) - a blank page after Log
  out; found on the X7 with AMR Fleet 1.1.0.
- `/api/v1/status` has `"anonymous": false` (`_status_body`); `app.js` reloads status and values on `kit:session`
  and skips the status poll without a session; tutorial texts for the anonymous view and Log out.
- Dev: `./run-local.sh --login` (`APP_DEV_LOGIN=1`, `src/app/dev_login.py`: kit-admin, kit-configure, kit-operate,
  kit-view, kit-none; password = user name; `APP_DEV_TOKEN_SECONDS`). Without it the dev server answers
  `/public/v1/status` with `"anonymous": false`, so the page needs no token.
- Tests: `tests/test_login.py` (every `/public/v1` route 404 also with a forged admin token, dot segments never reach
  the API, the manifest restricts `/api` only, the dev login); `ui_check --role reader` ends with the login screen.

## 0.6.0 - 2026-11-12

From moving the five apps onto `kit.js` / `kit.css` (2026-11-10/11, user's request). Built for arm64 + amd64
2026-11-12 for the X3 test of all apps.
- `Kit.setupSettings` hooks for an app's own parts of the drawer: `field(path, rule, def, id)` returns the app's own
  control for a setting (`{node, input, wide}`; `input.getValue/setValue` when the value isn't `input.value`),
  `afterBuild(container, meta)`, `onLoaded(settings)`, `beforeSave(settings)` (async; throwing = not saved),
  `onRevert()`; the result also has `preview()`, `readForm()`, `fill(values)`, `meta`, `loaded`.
- Settings rules: `enumLabels` (the texts an enum shows; the value is stored) and `wide: true` (the field takes the
  whole row; `.field-wide`).
- Events on `document`: `kit:style` (detail = the style; an app's own colors, e.g. a map) and `kit:theme` (charts and
  canvas drawings redraw).
- Switches: the button has `setValue` / `getValue` (was `setSwitch`).
- About works on every page with `#btn-about` (also one with its own help menu); Esc closes it before a page's own
  key handler sees the key. AI note: "This app was created with the help of AI."
- Info icon: its middle at the middle of the letters for any font size; the label and its icon stay in one line
  also over an app's own `.field label`; `.info-down` shows the tooltip below the icon (top of a dialog).
- Icon `refresh` (circle arrow).

## 0.5.0

- **Help texts as info tooltips** (2026-11-09, user's request, the pattern of ctrlx-core-connector): a settings rule's
  `help` is an "i" icon next to the field's label (`kit.js`), the text shows on hover or keyboard focus (a tap on a
  touch panel) and is the input's `aria-describedby`; no text under the fields any more. `<span class="info"
  tabindex="0" data-tip="...">` (`kit.css`) works anywhere on a page too. Help added to Label and Example enabled.
- **Styling** (2026-11-09, user's choices, from ctrlx-amr-fleet): settings section `style` with Accent, Panels, Text
  and Panels / Text for dark mode; rule `format: "color"` (`COLOR` in `settings_rules.py`) gives a color picker + hex
  field. The colors apply for every role: `GET /status` answers `style`, `Kit.refreshStatus` sets them
  (`Kit.applyStyle`); while they are edited in the drawer the page previews them, Revert / closing drops the preview.
  `kit.css` derives background, lines, secondary text and hover from Panels + Text with `color-mix()` (no fixed colors
  left). Old settings without `style` get the defaults.
- **Light / dark mode** (2026-11-09, user's choice): moon/sun button `#btn-theme` in the top bar for every role; each
  browser keeps its choice (localStorage `<snap>.theme`), the first visit follows the OS/browser setting;
  `<html data-theme>`, `color-scheme` for native controls, status colors for dark backgrounds. The last applied colors
  are kept in the browser too (`<snap>.style`), so a page load starts with them. The home screen widget keeps its own
  colors (the ctrlX home screen hosts it). Existing apps keep their copies of kit.js / kit.css.
- **True/false = a switch** (2026-11-09, user's choice from four options): `Kit.switchInput` (button
  `role="switch"`, state text On / Off) for every boolean setting - label above like the other fields, so it lines
  up (the checkbox sat askew) - and for editing a bool8 value in the Data Layer table (Space toggles, Enter sets).
- **Pages as tabs under the top bar** (2026-11-09, user's choice from three options): `Kit.setupTabs`, markup
  `<nav class="tabs" id="tabs">` + `<div class="page" data-page="...">`; the hash names the page (bookmarks,
  back/forward, a reload keeps it), tabs with `data-role` only for that role, tutorial steps take `page: "..."` and
  switch to it. The template has two pages: Overview (status) and Data Layer (the values table).
- **Save closes the settings drawer** (2026-11-09, user's note); with errors it stays open and shows them.
- **About** in the help menu (2026-11-10, user's request): a dialog with the app's name, version, author (linked to
  its URL), license and a note that AI was used to create it. From `GET /status` "about" = `config.APP_AUTHOR`,
  `APP_URL`, `APP_LICENSE`, `APP_AI_NOTE`; `tests/test_about.py` checks they match `snap/snapcraft.yaml` and `LICENSE`.
- **MIT license** (2026-11-10, user's request): `LICENSE` and `license: MIT` in `snap/snapcraft.yaml` (snapcraft no
  longer warns about the missing license). `tools/new_app.py` writes it for new apps with the year and author;
  `--license` / kit.toml `license` for another SPDX id.
- **UI feedback overlay, dev only** (2026-11-09, user's request): `./run-local.sh` sets `APP_DEV_FEEDBACK` to the kit's
  `tools/ui-feedback/overlay.js`; the dev server (`src/app/dev_feedback.py`) then adds it to its HTML pages and keeps
  the notes in `.dev/feedback.json` (`/<snap>/__dev/feedback[.js]`). Alt+click an element, type a note; skill
  `/ui-feedback` works through the notes. Only with `APP_DEV_NO_AUTH=1` outside the snap; `ui_check.py` removes the
  variable. `APP_DEV_FEEDBACK=0 ./run-local.sh` turns it off. Tests: `tests/test_dev_feedback.py`.
  No snap built with it (nothing in the snap changes behaviour).
- Verified 2026-11-10 on the ctrlX COREvirtual (amd64, ctrlX OS 4.6; incremental build 9.1 MB, fresh install with
  `--service`): Data Layer 14 nodes, state running, heartbeat counting, `status/version` 0.5.0; `GET /status` through the
  reverse proxy answers `about` (MIT, AI note) and `style`; the app data of an older template version (no `style`)
  loads with the default colors; no error in the log (the Data Layer start in SERVICE state is retried, INFO).
  `ui_check.py --device virtual` as admin and as the new test users kit-view / kit-operate / kit-configure: tabs, About
  (version 0.5.0), light/dark with reload, roles (View only: no Edit, no settings/active), settings drawer with switch,
  tooltips and Styling in dark mode, home screen widget. **Not tested**: a real CORE (X3 / X7 not reachable that day),
  the arm64 build, a touch panel, Firefox / Safari, saving Styling colors on a device (the device check changes nothing).

## 0.4.0

- **Node types for PLC variables** (user's choice 2026-11-08): every scalar type of the Data Layer (bool8, int8 ..
  uint64, float32, float64, string) and `array-of-<type>`; each node accepts only its own type, nothing is converted.
  A PLC REAL needs a float32 node, DINT int32, ... (table: `docs/ctrlx/datalayer-python.md`). Before, only
  float64/int64/uint64 nodes existed and the X3 refused every PLC-typed write to them with `DL_TYPE_MISMATCH`
  (gotchas #111). float32 nodes hold the float32 a REAL holds; arrays are tuples, `NodeSpec.max_items`;
  `minimum`/`maximum`/`max_length` apply to each element. Example node `values/limits` (array-of-float32).
  The page shows float32 values with the fewest digits that give the same float32 and edits arrays as JSON.
- **`DataLayerClient`** (`datalayer_client.py`, from core-connector's `ClientAdapter`): read / read_typed /
  read_json / write (exact type) / write_json / browse / metadata / remove and bulk read / browse / metadata;
  `DataLayerService(..., on_client=callback)` opens it on the provider's connection (opt-in).
- `tests/ui_scenario.py`: the 403 check for settings also runs on a device (a GET); with `tools/ui_check.py --device
  NAME --role reader|operator|writer` it runs as the device's test users (`tools/ctrlx.py test-users`).
- Verified 2026-11-08 on the ctrlX CORE X3 (arm64, incremental build 8.5 MB): `DataLayerClient` inside the snap with
  the real library (read, read_typed, read_json, write, write_json, browse, metadata, the three bulk calls, result
  names; float32 into float64 and int32 into float64 refused); REST writes to `values/limits` as `arfloat32` / `arfloat`
  taken, `arfloat64` / `ardouble` refused; `ui_check.py --device x3` as admin and as the test users kit-view,
  kit-operate, kit-configure (first role check on a device with real ctrlX users); RAM 34.6 MB RSS / 23.5 MB PSS idle,
  as 0.3.0 (gotchas #112). Also on 0.3.0 that day: a start while busy is refused (`DL_INVALID_VALUE`) and the running
  command still ends with done. **Not tested**: a real ctrlX PLC writing the nodes; a scalar float32 node on a device.

## 0.3.0

- **PLC commands** with the PLCopen handshake Execute / Busy / Done / Error (+ error-text, parameters):
  `PlcCommand(path, run, params=[...])` in `datalayer_nodes.py`, the kit's standard (user's choice 2026-11-07).
  Example `commands/set-setpoint` (copies `target` into `values/setpoint` after 1 s; error while `values/enabled`
  is false), unit tests, UI-scenario step, tutorial step. Before, four apps built four different trigger schemes.
- `Commands` + `bind()`: nodes that call the app's worker, which is created after the registry (`build_node_specs(...,
  commands)`, `DataLayerService(..., commands)`); three apps had built this by hand.
- Data Layer not there at the start or after a SERVICE <-> OPERATING switch: INFO instead of ERROR, ERROR only when it
  lasts over 60 s, then every 10 min (`DownTimeLog`, gotchas #28) - every app logged an error at every boot (X3 Logbook).
- `NodeSpec.group`: an object with `bind(registry)` that made the node (used by `PlcCommand`).
- Verified 2026-11-07 on the ctrlX CORE X3 (arm64, incremental build 8.5 MB): 13 nodes; the handshake over the Data Layer
  REST API (as a PLC writes): target + execute true -> done and values/setpoint set, error with error-text while
  values/enabled is false, true written again ignored, execute false resets; the start-up log has no error line
  (an update: the Data Layer was there at once). Locally: unit tests, `ui_check.py` as admin, reader, operator.
  **Not tested on a device**: a start while busy (unit tests only - each REST call from the build VM takes ~1 s, longer
  than the example's work), the log levels after a reboot, `ui_check.py --device` for 0.3.0 (the X3 refused logins
  of the test user at that point, gotchas #110), a real ctrlX PLC writing the nodes.

## 0.2.0

- Roles: **view / operate / configure** (scopes `<snap>.web.all.r`, new `<snap>.web.operate.x`, `<snap>.web.all.rw`;
  each includes the one before). `auth.require(headers, auth.VIEW|OPERATE|CONFIGURE)` instead of `write=True/False`;
  `GET /status` answers `role`, `canOperate`, `canConfigure`, `user` (replaces `canWrite`). Writable Data Layer values
  need operate (`NodeSpec.write_role`), settings and app data commands configure - reading the settings too
  (view/operate users don't see them, as in ctrlx-amr-fleet and ctrlx-core-connector). `settings/active` is listed
  in `GET /values` for configure only (`NodeSpec.view_role`). Menus and widget list all three scopes. The log line of
  a settings change names the user. User's request (review of the five apps, 2026-11-07).
- Web UI split: `www/kit.js` + `www/kit.css` hold what every app needs (token, `Kit.api` with at most 4 requests at a
  time - gotchas #102, `Kit.download`, `Kit.upload`, status/role handling with `data-role` elements, the settings
  form), `app.js` / `style.css` only the app's page. Settings moved into a **drawer** (slides in from the right) and
  the page got a **help menu with a tutorial** (`Kit.setupHelp(steps)`) - both from ctrlx-amr-fleet /
  ctrlx-core-connector, where each was built separately.
- **Home screen widget** `ctrlx-acme-template-widget` (`www/widgets.js`, `www/widget.svg`, manifest `uiExtensions`,
  `noInitialCreation: true`): the app's state and a few values, "Open" button. From ctrlx-amr-fleet /
  ctrlx-core-connector.
- Web server helpers for app routes: `_query()`, `_send_bytes(..., filename=...)` (downloads, `Content-Disposition`
  also for non-ASCII names), `_receive_file(path, max_bytes, check)` (upload streamed into `<path>.tmp` in the app data,
  fsync, rename; `UploadError` rejects it after reading the rest of the body - gotchas #91). From ctrlx-amr-fleet,
  ctrlx-network-scanner, ctrlx-system-analyzer, ctrlx-barcode-reader.
- Data Layer: JSON nodes - `NodeSpec(..., "string", obj, json=True)`: `set_internal` takes the object (compact JSON),
  `get_json()`, writes must be valid JSON and `on_write` gets the parsed object. `settings/active` uses it. Every app
  of the kit published JSON strings with its own `json.dumps`.
- `tests/ui_scenario.py`: roles (`tools/ui_check.py --role reader|operator|writer`), drawer, tutorial, widget.
- Build scripts name the right COREs (arm64: X2, X3; amd64: X5, X7, COREvirtual).
- Verified 2026-11-07 on the ctrlX CORE X3 (arm64, ctrlX OS 4.6; update from 0.1.2, full build 8.5 MB): the device
  lists the three scopes with their names (`GET /identity-manager/api/v2/scopes`), the widget with all three scopes and
  `noInitialCreation` (`GET /package-manager/api/v1/manifests`), the app kept its settings, Data Layer 7 nodes incl. the
  JSON node `settings/active`, `GET /status` answers role `configure` for the admin, `ui_check.py --device x3`
  (page + widget through the reverse proxy) OK. Locally: `ui_check.py` as admin, reader, operator.
  **Not tested on a device**: a ctrlX user with only the view or only the operate scope (needs such users on the
  device), the widget on a real home screen, an upload through the reverse proxy with `_receive_file` (the same
  pattern passed in ctrlx-amr-fleet 0.5.0, gotchas #91).

## 0.1.8

- First start after an install: when the app data folder is there but not writable yet (gotchas #82), settings
  loading retries for up to 30 s instead of crashing (systemd restarted the app, the log showed a traceback).
  `tests/test_main.py`. From apps/ctrlx-barcode-reader.
- Web server: listen backlog 64 (`request_queue_size`) instead of socketserver's 5 - the reverse proxy answered
  502 when a page opened ~50 requests at once (gotchas #102). From apps/ctrlx-barcode-reader.

## 0.1.7

- Settings: `SettingsStore(..., validator=fn)` for checks the generic rules can't express (`fn(settings)`
  returns error messages starting with the dotted path); it runs on every validation together with the
  rules, so a save shows all problems at once. New rule keys `minItems` and `itemPattern` (arrays of
  strings). From apps/ctrlx-network-scanner (target/port syntax) and apps/ctrlx-amr-fleet (color lists).

## 0.1.6

- UI check in a real browser: `tests/ui_scenario.py` (run by `tools/ui_check.py`, headless Chromium via
  Playwright; one-time setup `tools/setup-ui-test.sh`) clicks Edit -> Set on a Data Layer value and
  saves a valid and an invalid setting. `index.html` starts with `<body data-ui-ready="false">`,
  `app.js` sets it to "true" once the data is shown - screenshots wait for it.
- `.ui-check/` (screenshots) is git-ignored.

## 0.1.5

- Data Layer: `NodeSpec.on_write` runs before the value is stored and can reject it by raising
  `NodeWriteError` (the write then fails with e.g. `DL_INVALID_VALUE` and the node keeps its old
  value). Before, a rejected value stayed in the node. From apps/ctrlx-amr-fleet (JSON input node).

## 0.1.4

- Layout: the Python package moved to `src/` (`src/pyproject.toml`, `src/app/`); the snap part
  `app` builds only that folder, so UI/config changes no longer rebuild the venv.
- The four dump parts (wrapper, configs, www, defaults) are one part `files` (same snap layout).
- `python-packages: []`: the venv's pip/setuptools/wheel are no longer upgraded during the build.
- Build scripts call `tools/build-snap.sh`: incremental by default, `--clean` for full builds.

## 0.1.3

- Settings rules: `items` (arrays of objects), `maxItems`, `unique`, `pattern` and `secret`
  (masked in API responses and the Data Layer node `settings/active`; a masked value sent back
  keeps the stored one). From apps/ctrlx-core-monitor (now ctrlx-core-connector).
- Data Layer: a wrong-typed write to a read-only node answers `DL_PERMISSION_DENIED`
  (was `DL_TYPE_MISMATCH`).

## 0.1.2

- Web UI: clicking "Set" after editing a Data Layer value wrote the old value back (the Edit
  button kept its first click handler); a refresh that was running when an edit started could
  discard the edit field.
- Removed the Settings-page menu entry: ctrlX OS 4.6 shows `_blank` settings tiles without a link
  and without a `category` under "core.settings.categories.undefined".

## 0.1.1

- Snap ~100 MB smaller: prime only the target architecture's `libcomm_datalayer.so*`; drop the
  static lib, headers and build tools of the ctrlx-datalayer .deb, and the venv tooling
  (pip, setuptools, wheel, packaging). fossinfo versions filled from the build.
- Solutions load: the polling pause started in the "query" phase expires after 60 s (Solutions
  sends no "abort" when another app refuses the load in "query").

## 0.1.0

- Initial version from the ctrlX Python web-app template.
