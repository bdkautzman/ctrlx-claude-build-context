# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.

## Unreleased

## 0.5.3 (2026-12-23)

- Web server: up to 64 connections wait for their answer instead of 5 (`request_queue_size`, as in the template since 0.1.8,
  gotchas #102, KNOWN-ISSUES 30): with more at once the reverse proxy could answer HTTP 502.

## 0.5.2 (2026-12-23)

Built, never installed: replaced by 0.5.3 on the same day.

- No errors in the Logbook any more when a page is closed or reloaded while it loads (`Unhandled error for GET ...` with a
  `BrokenPipeError` / `ConnectionResetError` traceback per request; harmless; template's `ClientGone`, gotchas #139,
  KNOWN-ISSUES 29). A connection that the app itself loses is still logged.
- Tutorial: after "Show me" the ring moves to what it opened, e.g. the settings drawer (`www/kit.js` of the template, 2026-12-12,
  user's report from the Shape Detector); first build with it.

## 0.5.1 (2026-12-11)

- `www/kit.js` from template Unreleased (gotchas #133): the connection dialog and the required login no longer close
  for a moment on a second Esc (Chromium closed them although `cancel` was prevented; kit.js reopened them, so
  they flickered).

## 0.5.0 (2026-12-09)

- Kit parts instead of the page's own: the connection and node dialogs are kit `.dialog`s, the CPU / RAM bars kit
  `.meter`s (red over the limit), Remove connection and Delete KVD node ask with `Kit.confirm` instead of the
  browser's `confirm()`. Tutorial: no "Data Layer" step.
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
Two device-only test assumptions fixed in `tests/ui_scenario.py` (the X7 has no other core; its KVD is installed
but stopped). RSS a few minutes after the start: 37.5 MB (X7), 35.3 MB (X3).

## 0.4.1 (2026-12-01)

- **Memory leak fixed: every Data Layer read of one of the app's nodes leaked ~70 B of native memory**
  (ctrlxdatalayer 3.5.0 / 3.6.0 `ProviderNode` wraps the request data in a `VariantRef`; a read has none, so a
  new native variant is created and never deleted; found in ctrlx-ads-connector on the X7: +4.4 MB/h with WebIQ
  polling one node). The provider callbacks now close the request data after every create / read / write
  (`frees_request` from template 0.9.0, gotchas #127). Tests: the fake `ctrlxdatalayer` hands over
  `VariantRef` like the real one and counts unfreed ones (`test_request_data_freed`).

## 0.4.0

- **Login screen** (kit.js of template 0.7.0, first in ctrlx-amr-fleet 1.1.0; the user's request 2026-11-13 for remote
  access through IXON): opened without the ctrlX menu (an IXON web view, a bookmark:
  `https://<core>/ctrlx-core-connector/`), the page shows the kit's login screen for a ctrlX user - it logs in at the
  device's identity manager and keeps only the token - instead of "Session expired or no token - please reopen this app
  from the ctrlX menu". A token from the menu link, the tab or the ctrlX UI's own login (`idm_token`) is taken as
  before. An expired login (401) brings the login screen back ("Session expired - please log in again"); **Log out**
  behind the user button. While the setting below is off (the default), every path below
  `/ctrlx-core-connector/public/v1` answers 404, also with a made-up admin token and with `.` / `..` segments; the
  manifest still restricts `/ctrlx-core-connector/api` only.
- `www/kit.js` / `kit.css` = template 0.8.0. `common.js`: `CC.API` / `CC.token` are getters of `Kit.API` / `Kit.token`
  (were copies made at load; neither page reads them today). Start page: the status poll skips without a session, the
  tiles poll through `Kit.poll`; after a login or *Log out* (event `kit:session`) status and tiles reload (*Add core* /
  *Remove* follow the role). Data Layer browser: its reads (tree values, the selected value, core state, read interval)
  skip without a session; after `kit:session` the role, the KVD state (*Add node*) and the selected node's details
  (*Write*, *Delete KVD node*) follow the new user. The browser page shows the same login screen. Tutorial: a step for
  the user button.
- Server as in template 0.8.0: `web_server.py` `_public` (404 while `access.anonymousView` is off; dev only, with
  `APP_DEV_NO_AUTH`: `GET /public/v1/status`, so the local page needs no token), `GET /status` from
  `_status_body(scopes)` with `"anonymous": false` (the app's own fields kept: `browserRefreshMs`); `auth.py`: "Token
  expired - log in again" and the note on unrestricted paths; `config.py` `PUBLIC_PREFIX`, `DEV_LOGIN`.
- Dev: `./run-local.sh --login` (`APP_DEV_LOGIN=1`, `src/app/dev_login.py`, never in the snap): the page like one opened
  without the menu; users kit-admin, kit-configure, kit-operate, kit-view, kit-none (no permission), the password is the
  user name. The UI feedback overlay works there too.
- Tests: `tests/test_login.py` (with the setting off, every API route of the app answers 404 below `/public/v1`, also
  with a forged admin token, and nothing changes - the connections (settings), Data Layer writes, KVD's `nodes.json`;
  dot segments never reach the API; the manifest restricts `/api` only; the dev login); `test_dev_feedback.py` with
  `APP_DEV_LOGIN`; `ui_check --role reader` ends with the login screen (wrong password, a user without permission, dark,
  *Log out*, an expired token) and the Data Layer browser page.
- **Anonymous view** (template 0.8.0; the user's request 2026-11-15, "everything a view user sees"): new setting
  `access.anonymousView` **Allow anonymous view access** (Settings → Access; default off, configure role, app data). On:
  a page opened without a login shows the cores and the Data Layer of this device and of every connected core (read with
  the logins stored for them), view only ("View only" in the top bar; the user button logs in): every read the view role
  may make answers below `/public/v1` too, always as the view role - `web_server.py` `_public` drops the `Authorization`
  header and every route asks `self._require(role)` instead of `auth.require` (404 for anything above view); the browse
  tree's `POST /cores/<id>/values` is listed in `PUBLIC_READ_POSTS`. Switching it off closes the routes at once (the
  page then shows the login).
- **Top bar** (the user's UI note on AMR Fleet, 2026-11-15; kit.js / kit.css of template 0.8.0): the **user button** (a
  user icon between light/dark and help) opens the login or, logged in, a dialog with who is logged in, the permission
  and **Log out** (moved out of the help menu); "View only" is a status pill; a thin divider separates the status pills
  from the buttons.
- Tests: `test_login.py` `AnonymousViewTest` (status; every read as for a viewer, everything else 404 also with a forged
  admin token; nothing changes; `/values` without writes; dot segments; switching off; only `_require` calls
  `auth.require`); `ui_scenario.py` `login`: the account dialog, the anonymous view (+ 390 px), the login offered there,
  switched off while viewing.
- Not built, not on a device yet (KNOWN-ISSUES 25).

## 0.3.0

- **Kit UI** (template 0.5.0, user's request 2026-11-10): the page runs on the kit's `www/kit.js` / `kit.css`
  (API calls, roles, settings drawer, help menu + tutorial, About, light/dark) instead of its own copies; app code stays
  in `app.js` / `style.css`.
- Both pages (tiles and the Data Layer browser) on the kit; `common.js` keeps the app's names for the kit functions.
- **Three roles** view / operate / configure (new scope `ctrlx-core-connector.web.operate.x`; manifest, menus and widget
  list all three). View: tiles, widget, browsing and reading every core. Operate: **writing values** on a connected
  core (`PUT .../values`). Configure: connections add/delete, **Key Value Database nodes** add/delete, settings
  (user's split 2026-11-10). Before: `.r` / `.rw` ("Manage Core Connector").
- The browser page reads its interval from `/status` `browserRefreshMs` (view users get no settings).
- *Skip certificate check* in the add dialog is a switch.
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

## 0.2.4

- **Setting "Data Layer browser → Read interval [ms]"** (`browser.refreshMs`, 500-60000, default 1000): how
  often the browser reads the visible tree values and the selected node's value (were fixed: 2 s / 1 s - the
  tree now also reads every second by default). The page picks up a change within 5 s; the next read is
  planned when the last one is done. Older settings files get the default.
- Browser: "**Editable**" instead of "KVD" in the top bar (nodes can be added: the Key Value Database app runs
  on the core); a **person icon** instead of the "KVD" tag marks a node a user added.
- Tutorial: the card stays at the bottom unless it would hide the step's control completely; the blinking
  ring is drawn under the card (step "Tree" had it over the card). "Add node" is now explained on every
  core (available wherever the KVD app is installed); texts name the new marks and the read intervals.
- Fix: the details of a node without a value - KVD's sample `samples/kvd/collection` - failed with "Cannot read
  this node" (HTTP 400 "Expecting value"): the read returns an empty JSON text (gotchas #87). Shown without a
  value now. The tutorial's "Show me" for KVD nodes skips KVD's `…/**` patterns.

Verified 2026-11-01 on the COREvirtual (amd64) and the real CORE (arm64), clean builds: `tools/ui_check.py
--device` on both (card at the bottom with the ring under it on "Tree", person icon in tree and details,
"Editable", the read interval in the settings drawer); `samples/kvd/collection` details without a value on
both cores and through a remote (COREvirtual → real CORE). The user's ctrlX OS 3.6 core, added on the
COREvirtual, shows "connected" (0.2.2).

## 0.2.3

- **Help button** in the top bar of both pages (as in the AMR Fleet View): the app's page on GitHub and a
  **tutorial** - a card that steps through the controls (arrows or ← →, Escape ends) while the control of
  each step blinks; everything stays usable meanwhile. Start page: cores, a core's status, web UI link,
  connection state, add/remove (users who may change settings), settings, Data Layer, home screen widget,
  help; its last step's "Show me" opens the browser of this device and continues there: tree, filter,
  address, details ("Show me" selects the CPU load), write and KVD steps (selecting only - nothing is
  written or deleted), this core's state, web UI, back, help. Shared code in `www/common.js` (`setupHelp`).
- Phone width: the top bar stays one row (no version number); the hint below "+ Add core" no longer touches it.

Verified 2026-10-31 on the COREvirtual (amd64) and the real CORE (arm64), clean builds: `tools/ui_check.py
--device` steps through both tutorials (start page 12 steps, browser 12 steps with the write and KVD steps),
the handover to the browser, "Show me" on "Details", the ring over the control, keyboard and 390 px width.

## 0.2.2

- **ctrlX OS 3.6 core shown as "not connected (INVALID_ADDRESS)"** although its remote connection worked: that
  core (192.168.1.10) has no `system/info/hostname`, `uptime` or `architecture` (its `system/info` holds only
  `ledDevice` and `setup-in-progress`) and no `system/apps`; the app required `system/info/uptime`. Now every
  status value is optional - a core is "connected" when any of the CPU/memory/uptime nodes can be read; missing
  ones show "–". A login/connection/session error still ends the poll at the first node.
- Data Layer browser on "This device": nodes of a remote below `devices/remotes/<name>/` showed no type and no
  value (their type reference is `devices/remotes/<name>/types/datalayer/<type>`) - recognized now.

Checked 2026-10-31 through the user's remote `iot-core` on the COREvirtual (ctrlX OS 3.6 core, 192.168.1.10):
metrics and `scheduler/admin/state` readable, `system/info/{hostname,uptime}` INVALID_ADDRESS; the app's
browser API browses it (bulk requests work with 3.6).

## 0.2.1

- **This device counts**: "(n of m connected)" on the start page and in the widget, and the Data Layer nodes
  `cores/configured` / `cores/connected`, now include the device the app runs on (`cores/summary` still lists
  only the connections).
- **Names may have capital letters** (`Line-8-Core`; letters, digits, `-`, max. 24). The remote keeps the
  case (`devices/remotes/cm-Line-8-Core`, checked on the COREvirtual); a name that differs from an existing one
  only in case is refused ("already used").
- **No HTTPS port field** in "Add core": a port other than 443 goes into the host field (`192.168.1.1:8443`, a
  pasted `https://host:port/` works too); the app stores it as before (`host` + `sslPort`).
- Data Layer browser: a click on the empty part of the tree deselects the node.
- Info icons: smaller, a filled gray circle with an upright "i" (was an italic serif "i" in a ring).
- Add core: placeholders `Line-8-Core` and `192.168.1.1`.

Verified 2026-10-31 on the COREvirtual (amd64) and the real CORE (arm64), clean builds: on each core a core
`Line-8-Core` added for the other one (CORE: `192.168.1.211:8443`, COREvirtual: pasted `https://192.168.1.7/`),
connected within 2 s as `devices/remotes/cm-Line-8-Core`, browsed and its KVD read through it, `line-8-core`
refused (409), counts 3 of 3 / 3 of 4 incl. this device on the page and in `cores/configured` /
`cores/connected`, then removed (remote gone). `tools/ui_check.py --device` on both: dialog without port field,
count, widget, deselect by a click below the tree.

## 0.2.0

Verified 2026-10-31 on the COREvirtual (amd64, ctrlX OS 4.6, KVD 4.6.3) and the real CORE (arm64, ctrlX OS
4.6.5/4.6.6, KVD 4.6.5), each watching the other: import of Core Monitor's settings (on the CORE after a
"Permission denied" retry on the first start), tiles + operating state, settings drawer, widget (test page),
Data Layer browser (`tools/ui_check.py --device`), and through the API on both cores in both directions:
browse, writes (float64, uint16 range check, read-only node, arint16, string, uint64 2^64-2), KVD add of 8
node kinds via the local file and via the other core's WebDAV (~1.8-2 s each, KVD restart), 2^64-1 refused,
duplicate refused, delete of all of them (~1.6-2 s each) - the user's KVD nodes untouched.

- **Renamed** Core Monitor → **Core Connector**: snap `ctrlx-core-connector` (URL, app data folder, Data Layer
  root, scopes renamed). On the first start it imports `ctrlx-core-monitor/settings.json` and takes over the
  `cm-*` remotes (prefix kept). Uninstall Core Monitor afterwards.
- Start page: the "This app" card is gone; settings are in a drawer that slides in from the right
  (only for users who may change them). A permanent tile for **this device**; the operating state on every
  tile; a tile's name opens that core's ctrlX web UI in a new tab, the rest of the tile the Data Layer browser.
- **Data Layer browser** per core: tree (bulk requests, values of simple nodes refreshed while visible,
  filter, keyboard), node details with metadata and live value, writing values (scalars, arrays, flatbuffers
  as JSON), address field.
- **Key Value Database nodes**: add variables (scalar/array types, initial value, unit, description,
  read-only) and folders, delete nodes defined in KVD's `nodes.json` - on this device (app data file) and
  on other cores (their Solutions WebDAV, HTTPS with the connection's user). One change at a time; waits
  until KVD (which restarts its nodes for ~1 s on every change) runs again, saves again if KVD missed the
  change, removes an entry KVD did not take; 64-bit initial values within ±2^53 (2^64-1 made KVD exit).
- **Home screen widget** "Connected cores": cores with operating state, Open button.
- A remote whose session became invalid (`SEC_INVALID_SESSION`, e.g. after the other core's clock was set)
  is recreated automatically; it stayed broken before.
- First start right after the install: the app data folder can be visible but not yet accessible -
  settings import/load is retried instead of crashing (the import would otherwise be skipped).
- Error texts on the tiles were never shown on a device: the Python library names results without
  the `DL_` prefix (`INVALID_ADDRESS`); now normalized.

## 0.1.2

- Template 0.1.4 layout: Python package in `src/`, one `files` part, incremental builds
  and `python-packages: []` (same snap content and behaviour). Builds: UI change 4.6 min
  instead of 12.8, Python change 13.3 instead of ~20, full 16.7 instead of ~20.

## 0.1.1

- ctrlX OS version also for ctrlX OS 3.6 devices (no `system/info/ctrlxOsVersion` there: taken
  from the Device Admin app, node `snap_rexroth-deviceadmin`); the UI shows only "ctrlX OS x.y".
- Add dialog: "Skip certificate check" label next to its checkbox; hints as (i) tooltips
  (core name, password storage, connections).

## 0.1.0

- Created from the ctrlX Python web-app template (0.1.2).
- Monitoring of other ctrlX COREs via Data Layer remote connections (`devices/remotes/cm-<name>`):
  host name, IP, ctrlX OS / Device Admin version, architecture, uptime, CPU and memory.
- Connections stored in `settings.json` (app data); web UI with "+ Add core" dialog and remove.
- Passwords never leave the app (masked in API responses and Data Layer nodes).
