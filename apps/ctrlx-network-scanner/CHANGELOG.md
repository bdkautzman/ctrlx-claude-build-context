# Changelog

## Unreleased

## 1.0.0 (2026-12-29)

- First release, one `.app` for amd64 and arm64. No functional change since 0.4.7.
- Test only: `test_probes` no longer fails now and then when the machine is busy (KNOWN-ISSUES 22).

Tested: the `.app` installed on the X3 (arm64) and the X7 (amd64), see KNOWN-ISSUES 35.

## 0.4.7 (2026-12-29)

- An entry added with *Expected* / *Forbidden* in the results is no longer lost when the whitelist / blacklist page has unsaved
  changes and is saved later (KNOWN-ISSUES 34).

Tested: `ui_check` in all roles; in the installed page on the X3 and the X7 with *Save lists* and *Revert*.

## 0.4.6 (2026-12-29)

- **Open in the history always shows the scan of its row** (KNOWN-ISSUES 33): after deleting the shown scan the newest one came instead, and a
  scan that ended replaced an older one on the *Results* page. Scans that end within 5 s appear in an open page, too.
- **An older scan shows the ratings of the time it ran** (web UI, PDF, CSV, JSON), as in the history; before, the current lists. The
  newest scan still uses the current lists. Scans stored by older versions have only the counts: hosts and ports show "–" there.
- Whitelist / blacklist: entries are text, a pencil opens the fields (Enter / *Done* closes, Esc goes back). Gray trash can icons instead of the
  red *Remove* and *Delete*; table cells are centered vertically (user's notes 2026-12-29).

Tested: unit tests, `ui_check` in all roles, on the X3 and the X7 (KNOWN-ISSUES 33).

## 0.4.5 (2026-12-29)

- **Saving the settings no longer takes megabytes for a moment** (KNOWN-ISSUES 29): the port entries of a profile are checked,
  counted (scan estimate in the editor) and compared (changes since the previous scan) as ranges, without the list of every
  port. With `1-65535` that list took 4.6 MB each time, and the C library kept more memory for all threads after it.
  Only the scan itself still builds the list, with about half the memory. Same results and same messages.
- About 3 MB less from the start: the preset `all` is no longer kept as a list.

Tested: unit tests, old against new code with 6000 random port entries, and on the X3 the same steps with the code of 0.4.4 and with 0.4.5:
58.9 MB against 44.7 MB. On the X7 a quick check with four scans.

## 0.4.4 (2026-12-28)

- **An unplugged device is no longer listed as up** because of an old entry in the kernel's neighbor table (KNOWN-ISSUES 27,
  gotchas #141): only a fresh ARP answer counts. The scan waits until the kernel has confirmed or dropped old entries,
  at most 13 s per check (on the X3 0-5 s more per scan), and asks hosts that only ARP reported once more at the end.
- **Changes: a network that the device lost or got** (cable unplugged, target `auto` / `if:`) is listed ("network no longer
  connected", "new network") and its hosts count as gone / new (KNOWN-ISSUES 28), in the web UI, the PDF, `last/changes`
  and `last/summary` (`changes.networksGone`, `changes.networksNew`). Edited targets are still no change.

Tested: unit tests, the comparison with the stored scans of the X3 test of 2026-12-28, and on the X3 with devices unplugged by
hand; on the X7 a quick check with four scans, nothing unplugged (KNOWN-ISSUES 32).

## 0.4.3 (2026-12-23)

- Web server: up to 64 connections wait for their answer instead of 5 (`request_queue_size`, as in the template since 0.1.8,
  gotchas #102, KNOWN-ISSUES 25): with more at once the reverse proxy could answer HTTP 502.

## 0.4.2 (2026-12-23)

Built, never installed: replaced by 0.4.3 on the same day.

- No errors in the Logbook any more when a page is closed or reloaded while it loads (`Unhandled error for GET ...` with a
  `BrokenPipeError` / `ConnectionResetError` traceback per request; harmless; template's `ClientGone`, gotchas #139,
  KNOWN-ISSUES 24). A connection that the app itself loses is still logged.
- Tutorial: after "Show me" the ring moves to what it opened, e.g. the settings drawer (`www/kit.js` of the template, 2026-12-12,
  user's report from the Shape Detector); first build with it.

## 0.4.1 (2026-12-11)

- `www/kit.js` from template Unreleased (gotchas #133): the connection dialog and the required login no longer close
  for a moment on a second Esc (Chromium closed them although `cancel` was prevented; kit.js reopened them, so
  they flickered).
- Test only: `test_probes` no longer fails now and then on the empty read of the probe's listen-only connection
  (KNOWN-ISSUES 22).

## 0.4.0 (2026-12-09)

- Abort scan, Delete scan, Delete profile and Discard changes ask with `Kit.confirm` instead of the browser's
  `confirm()` (red OK button); the filter buttons are kit `.btn-seg`s; the scan's chart is `.scan-chart` (`.chart` is
  the kit's).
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
No scan run on a device. RSS a few minutes after the start: 41.5 MB (X7), 39.7 MB (X3).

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
  `https://<core>/ctrlx-network-scanner/`), the page shows the kit's login screen for a ctrlX user - it logs in at the
  device's identity manager and keeps only the token - instead of "Session expired or no token - please reopen this app
  from the ctrlX menu". A token from the menu link, the tab or the ctrlX UI's own login (`idm_token`) is taken as
  before. An expired login (401) brings the login screen back ("Session expired - please log in again"); **Log out**
  behind the user button. While the setting below is off (the default), every path below
  `/ctrlx-network-scanner/public/v1` answers 404, also with a made-up admin token and with `.` / `..` segments; the
  manifest still restricts `/ctrlx-network-scanner/api` only.
- `www/kit.js` / `kit.css` = template 0.8.0. `app.js`: the status poll skips while the login screen waits; after a login
  or *Log out* (event `kit:session`) status, profiles (or settings), history and the shown scan reload (*Start*,
  *Delete*, the list buttons follow the role); a download that gets 401 shows the login instead of an alert. Tutorial: a
  step for the user button.
- Server as in template 0.8.0: `web_server.py` `_public` (404 while `access.anonymousView` is off; dev only, with
  `APP_DEV_NO_AUTH`: `GET /public/v1/status`, so the local page needs no token), `GET /status` from
  `_status_body(scopes)` with `"anonymous": false` (the app's own fields kept: `maxAddresses`, `scan`, `nextRuns`,
  `history`, `last` (the duplicate `user` key is gone)); `auth.py`: "Token expired - log in again" and the note on
  unrestricted paths; `config.py` `PUBLIC_PREFIX`, `DEV_LOGIN`.
- Dev: `./run-local.sh --login` (`APP_DEV_LOGIN=1`, `src/app/dev_login.py`, never in the snap): the page like one opened
  without the menu; users kit-admin, kit-configure, kit-operate, kit-view, kit-none (no permission), the password is the
  user name. The UI feedback overlay works there too.
- Tests: `tests/test_login.py` (with the setting off, every API route of the app answers 404 below `/public/v1`, also
  with a forged admin token, and nothing changes - the settings, the stored scans, a running scan; dot segments never
  reach the API; the manifest restricts `/api` only; the dev login); `test_dev_feedback.py` with `APP_DEV_LOGIN`;
  `ui_check --role reader` ends with the login screen (wrong password, a user without permission, dark, *Log out*, an
  expired token).
- **Anonymous view** (template 0.8.0; the user's request 2026-11-15, "everything a view user sees"): new setting
  `access.anonymousView` **Allow anonymous view access** (Settings → Access; default off, configure role, app data). On:
  a page opened without a login shows this device's network interfaces, the scans with their hosts, open ports and
  ratings, the PDF report and the CSV/JSON exports, view only ("View only" in the top bar; the user button logs in):
  every read the view role may make answers below `/public/v1` too, always as the view role - `web_server.py` `_public`
  drops the `Authorization` header and every route asks `self._require(role)` instead of `auth.require` (404 for
  anything above view); `POST /estimate` is listed in `PUBLIC_READ_POSTS`. Switching it off closes the routes at once
  (the page then shows the login).
- **Top bar** (the user's UI note on AMR Fleet, 2026-11-15; kit.js / kit.css of template 0.8.0): the **user button** (a
  user icon between light/dark and help) opens the login or, logged in, a dialog with who is logged in, the permission
  and **Log out** (moved out of the help menu); "View only" is a status pill; a thin divider separates the status pills
  from the buttons.
- Tests: `test_login.py` `AnonymousViewTest` (status; every read as for a viewer, everything else 404 also with a forged
  admin token; nothing changes; `/values` without writes; dot segments; switching off; only `_require` calls
  `auth.require`); `ui_scenario.py` `login`: the account dialog, the anonymous view (+ 390 px), the login offered there,
  switched off while viewing.
- Not built, not on a device yet (KNOWN-ISSUES 19).

## 0.2.0

- **Kit UI** (template 0.5.0, user's request 2026-11-10): the page runs on the kit's `www/kit.js` / `kit.css`
  (API calls, roles, settings drawer, help menu + tutorial, About, light/dark) instead of its own copies; app code stays
  in `app.js` / `style.css`.
- **Three roles** view / operate / configure (new scope `ctrlx-network-scanner.web.operate.x`, manifest names and
  descriptions for all three). View: results, history, reports, the profiles for the run card (`GET /profiles`,
  `/status` `maxAddresses`). Operate: **start, abort and delete scans** (delete: the user's choice 2026-11-10).
  Configure: profiles, whitelist/blacklist, settings. Before: `.r` / `.rw`.
- The **Settings tab is gone**: the settings are in the kit's drawer (*Settings* in the top bar), the status card is on
  the Overview, the Data Layer nodes on their own tab. Profiles and Whitelist/Blacklist tabs only for configure.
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

## 0.1.0 (2026-10-25)

First version (from the kit template 0.1.6).

* Scan engine: neighbor-table (ARP), TCP and mDNS/SSDP/WS-Discovery host discovery; TCP connect and
  UDP scans with load limits; service identification (banners, HTTP, TLS certificates) and optional
  automation device identification (Modbus, OPC UA, EtherNet/IP, ISO-on-TCP); names (DNS,
  NetBIOS, mDNS), MAC vendors (IEEE listing).
* Scan profiles in app data (targets, exclusions, ports, discovery, load limits, schedule: interval or
  daily times/weekdays); three defaults (Quick inventory, Automation devices, Deep).
* Whitelist/blacklist rating (rating only, never limits scanning), change detection against the
  previous scan of the profile, history on flash (capped), PDF/CSV/JSON downloads.
* Data Layer: start/abort nodes for PLCs, progress, results of the newest scan as counts and JSON.
* Web UI: overview with live progress, results with filters and list buttons, history with chart,
  profile editor with size estimate, list editor, settings and node table.

Brought back into the kit: settings validator hook + `minItems`/`itemPattern` (template), `tools/pdf_check.py`,
`tools/ui_check.py` copies `data/`, `tools/new_app.py` skips `.craft/`.

Verified 2026-10-25:
* COREvirtual (amd64, test build of 0.1.0): install, Data Layer (28 nodes; scan started by writing
  `scan/start`, unknown profile rejected with `DL_INVALID_VALUE`), scans of its 2 networks (quick: 4 hosts,
  22 open ports; automation: EtherNet/IP ListIdentity answered over TCP and UDP), interval schedule fired
  and restored, PDF from the device, UI through the reverse proxy (`ui_check --device`). CPU <= 4.7 %, RSS 45 MB.
* Real CORE (arm64, final 0.1.0): install (`--service`, back to OPERATING), quick scan of 192.168.1.0/24 in
  15 s (4 hosts with Bosch/HP vendors, 30 open ports), CPU max 9.7 %, RSS 42 MB, PDF, UI on the device
  (also 390 px wide). Numbers: gotchas #66.
* Locally: 96 unit tests, `ui_check` admin/narrow/reader (scan, list buttons, downloads), `pdf_check`.

