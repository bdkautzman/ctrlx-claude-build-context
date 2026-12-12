# Web UI behind the ctrlX reverse proxy

Implementation: `templates/python-webapp/src/app/web_server.py`, `src/app/auth.py`, `www/` (`kit.js` + `kit.css`:
shared UI parts, `app.js` + `style.css` + `index.html`: the app's page, `widgets.js` + `widget.svg`: home screen widget).

## Request path

```
Browser ──HTTPS──► ctrlX reverse proxy (port 443) ──HTTP over Unix socket──► app
                   • TLS                              $SNAP_DATA/package-run/<name>/web.sock
                   • token check for "restricted" paths
                   • forwards the FULL path: /<name>/api/v1/... (no prefix stripping)
```

* Bind **only** to the Unix socket in the snap (App Guide 6.1.2/8.1). No TCP ports → no
  `portlist` entries, no firewall/port conflicts. Remove a stale socket file before binding,
  `chmod 0660`, delete on shutdown.
* Every route starts with `/<name>`. `/<name>` should redirect to `/<name>/` so relative
  asset URLs (`style.css`, `app.js`) resolve below the prefix. Use **relative URLs** in HTML.
* Python stdlib `http.server` + `socketserver.UnixStreamServer` with `ThreadingMixIn`
  (no framework → no extra FOSS, small snap). `get_request()` must return a fake
  `("local", 0)` client address (BaseHTTPRequestHandler expects a tuple).
* Outside the snap the same server runs on `127.0.0.1:8080` (`./run-local.sh`). There, and only there, it can add the
  dev-only UI feedback overlay to its pages (`/<name>/__dev/feedback[.js]`, `src/app/dev_feedback.py`;
  `build-deploy-test.md` §1 "UI feedback from the page").

## Authentication & authorization

1. Menu link `"/<name>/?token=${bearertoken}"` → ctrlX inserts the user's JWT.
2. `www/kit.js` (apps before template 0.2.0: `www/app.js`) moves the token from the URL to `sessionStorage` (removes it from history) and
   sends `Authorization: Bearer <token>` with every API call. Opened without a token: "Login and remote access" below.
3. Manifest `restricted: ["/<name>/api"]` → the proxy validates signature/expiry of the token
   for those paths and rejects invalid ones.
4. The app reads the `scope` claim (list) from the JWT payload **without** signature
   verification - safe only because of step 3 and the Unix-socket-only binding.
5. Every API route names the lowest role that may call it: `auth.require(self.headers, auth.VIEW | auth.OPERATE |
   auth.CONFIGURE)` ("Roles" below). Return 401 (no/invalid token) / 403 (role missing) as Problem JSON.
6. Static files are unrestricted (the page must load without a header) → **never put data or
   secrets into static files**; anything data-bearing goes under `/api`.

Token lifetime is limited (8 h on the test devices); on 401 kit.js forgets the token and shows its login screen
(template 0.7.0; before: a banner "reopen the app from the ctrlX menu").

## Login and remote access (template 0.7.0 / 0.8.0; ctrlx-amr-fleet 1.1.0, user's request 2026-11-13)

An IXON web view, a bookmark or a typed URL opens `https://<core>/<snap>/` itself: no `?token=`, and `sessionStorage`
is per site and tab, so nothing kept either (gotchas #121). `kit.js` handles it, the app's code doesn't change:
1. Token, the first one found: the URL → `sessionStorage["<snap>.token"]` (this tab, reload or an earlier login) →
   `sessionStorage["idm_token"]` (the ctrlX UI's own login in this tab).
2. None: `GET /<snap>/public/v1/status`. **404** (setting `access.anonymousView` off) → the kit's **login screen** (a
   `<dialog>`, the page stays covered): `POST /identity-manager/api/v2/auth/token` `{"name", "password"}` on the same
   site → `access_token`; only the token is kept, never the password. A wrong password answers **400 "Invalid
   credentials"** on ctrlX OS 4.6 (not 401) → "Wrong user name or password". Then `GET /api/v1/status` with the new
   token: 403 → "This user has no permission for <app>" (and the session is ended again). **200** → the anonymous view
   (below).
3. A 401 later (expired, logged out elsewhere) → the token is forgotten, the login comes back with "Session expired -
   please log in again". The **user button** (`#btn-user`, a user icon between light/dark and help; template 0.8.0,
   the user's note 2026-11-15 - it was "Log out" in the help menu) opens a dialog with who is logged in, the
   permission and **Log out** while there is a token; in the anonymous view it opens the login. Log out forgets the
   token (the ctrlX UI's `idm_token` stays, but this tab no longer takes it) and ends a session the login screen
   started (`DELETE /auth/token`, the identity manager limits sessions per user, #110).
4. `Kit.api` / `download` / `upload` / `fetchApi` wait while there is no session; `Kit.poll` skips;
   `document` gets the event `kit:session` after a login / log out (reload role-dependent parts there);
   `Kit.hasSession`, `Kit.anonymous`, `Kit.login()`, `Kit.logout()`.
5. Locally: `./run-local.sh --login` (`APP_DEV_LOGIN=1`) needs a token like the device and answers the login itself
   (`src/app/dev_login.py`: kit-admin, kit-configure, kit-operate, kit-view, kit-none = no permission; the password is
   the user name; `APP_DEV_TOKEN_SECONDS=60` for "Session expired"). Without `--login` (`APP_DEV_NO_AUTH=1`) the dev
   server answers `GET /public/v1/status` with `"anonymous": false`, so the page uses `/api/v1` without a token.
   UI test: `ui_check.py <app> --role reader` ends with the login screen (`tests/ui_scenario.py` `login`).

**Anonymous view (every app since template 0.8.0, the user's request 2026-11-15; an exception to "data only below
`/api`"):** read-only routes below `/<snap>/public/v1` for people without a login (a plant screen, IXON users without
a ctrlX user) - what a view user sees. The template's `web_server.py`: `_public` → `_api` with `self._anonymous`;
every route asks `self._require(role)` (never `auth.require` directly; `tests/test_login.py` checks it), which gives
the view role there and 404 for a route that needs more; POSTs that only read go into `PUBLIC_READ_POSTS`. First in
ctrlx-amr-fleet 1.1.0, which keeps its own `_view_route` list (`tests/test_public_access.py`). Rules:
* Only behind a configure-only setting (default off), read on every request: off → 404 for every `/public/v1` path,
  exactly like a path that doesn't exist.
* `/public/v1` is **not** restricted, so the reverse proxy checks no token there: those routes **never read the
  `Authorization` header** (auth.py reads scopes without checking signatures; a made-up token could claim admin).
  Always the view role: `/status` answers `"anonymous": true`, user `""`, `canOperate` / `canConfigure` false.
* GET routes of the view role (and the reads with a body in `PUBLIC_READ_POSTS`), through the same handlers as on
  `/api/v1`; never settings, writes (also not `PUT /values`, which view users may get: `canWrite` is false there),
  uploads or app data. A GET route must not change anything - the anonymous view may call it.
* Never add `/public` to `restricted` (the login screen depends on the 404/200 there), never remove `/api` from it, and
  never normalize `.` / `..` in the router (the proxy doesn't either: `/<snap>/public/../api/...` arrives unchecked).
  Unit tests: every `/public/v1` route 404 when off (also with a forged admin token), a forged admin token stays view
  when on, the dot-segment paths 404, the manifest restricts `/api` only.
* In the page: the role pill says "View only" (a status, not a button), the user button offers the login; switching
  the setting off while someone views brings up the login screen (the next status poll gets 404).
* Top bar (template 0.8.0): the status pills | the buttons (settings, light/dark, user, help) - kit.js puts a thin
  divider between the two groups and hides it while the bar wraps (narrow screens).
Verified on the X7 and X3 (LAN) and through a real IXON web view (the user, 2026-11-14).

## Roles: view / operate / configure (template 0.2.0, user's request 2026-11-07)

| Role | Scope | May | Template routes |
|---|---|---|---|
| view | `<name>.web.all.r` | see status, values, results | `GET /status`, `GET /values` |
| operate | `<name>.web.operate.x` | + write runtime values, start/stop/trigger/abort, acknowledge | `PUT /values/<name>` (`NodeSpec.write_role`) |
| configure | `<name>.web.all.rw`, `rexroth-device.all.rwx` | + settings, uploads that change the configuration, app data commands | `/settings*`, `/appdata/*` |

* Each role includes the ones before it (`auth.allows(scopes, role)`, `auth.role_of(scopes)`). The ctrlX admin always
  configures. Same three levels as ctrlX OS's own services (`scheduler.view/operate/manage`).
* Decide per route: does it only show something (view), run the app without changing how it is set up (operate),
  or change the setup (configure)? Examples from the apps: trigger a barcode read, start/abort a scan, write a marker,
  switch continuous reading = operate; scan profiles, camera address, connections to other cores, map uploads = configure.
* Settings are configure-only, reading included (amr-fleet and core-connector both hid them from read-only users,
  gotchas #55). When the page needs a setting to show its data (a unit, a color), give it to everyone through a view
  route of its own with just those values (amr-fleet: `GET /view-config`).
* Data Layer nodes: `NodeSpec(view_role=..., write_role=...)` for the web API (`GET /values` lists only what the role
  may see and says `canWrite` per node; `settings/active` is configure-only). **Writes through the Data Layer itself
  (PLC, REST `/automation/api/v2/nodes`) are not affected** - there the ctrlX user's Data Layer permissions apply.
* `GET /status` answers `role`, `canOperate`, `canConfigure` and `user` (login name; also in the log line of a
  settings change). In the page: `Kit.can("operate")`, and `data-role="operate"|"configure"` on elements only those
  roles see (kit.js hides them for the others); a pill in the top bar says "View only" / "Operator".
* Test locally: `python3 tools/ui_check.py <app> --role reader|operator|writer` (view / operate / configure);
  unit tests: `tests/test_web_and_nodes.py` `test_roles_on_routes`. On a device: a user with only one of the scopes
  (Settings → Users & Permissions).

Alternative: restricted path object with `"headersForwarding": ["X-Auth-Scopes", ...]` lets
the proxy pass decoded claims as headers (format not verified in this kit - see gotchas).

## UI guidelines

* No CDNs/external fonts: devices are often offline. Vendor small libs into `www/` and list
  them in `fossinfo.json`.
* Keep it light (ctrlX CORE X3 is a small ARM CPU). Poll ≥ 1–2 s or use the ctrlX Data Layer
  REST/SSE APIs from the browser if you need live data at higher rates.
  Live views (`apps/ctrlx-amr-fleet`, 250 ms): poll with a revision (`GET /fleet?since=<rev>`) and
  answer only a few status bytes when nothing changed; interpolate in the browser between updates;
  slow down to ≥ 2 s while `document.hidden`. (CPU load on a real CORE: not measured yet.)
* **Images/binary data from the API**: `<img src="api/...">` can't send the `Authorization` header
  (→ 401 on restricted paths). Use `fetch()` with the header → `res.blob()` → `createImageBitmap()`
  (canvas) or `URL.createObjectURL()` (`<img>`). Server: `self._send_bytes(200, data, "image/png")`;
  content-addressed URLs (hash in the path) can be cached: `cache_control="private, max-age=3600"`.
* **File downloads (PDF/CSV/JSON reports) from the API**: an `<a href="api/...">` can't send the header
  either. Page: `Kit.download(path, fallbackName)` (fetch with the token → blob → a temporary `<a download>`);
  server: `self._send_bytes(200, data, "text/csv", filename="report.csv")` sets `Content-Disposition` (also for
  non-ASCII names). `tests/ui_scenario.py` checks a download with Playwright's `page.expect_download()`.
* **File uploads** (maps, recipes, images): page `Kit.upload("PUT", path, file, onProgress)` (XMLHttpRequest: progress);
  server `size = self._receive_file(path, max_bytes, check=None)` streams the body into `<path>.tmp` in the app data
  (manifest `appPrivateFiles` keeps `*.tmp` out of configurations), fsyncs and renames it - never in memory. Raise
  `UploadError(status, text)` (also from `check(tmp_path)`) to reject; the rest of the body is read before the answer,
  otherwise the client sees a reset instead of it (gotchas #91). The reverse proxy passes big uploads (8.7 MB tested).
* **Many requests at once**: `Kit.api` runs at most 4 at a time and queues the rest - the reverse proxy answered 502
  when a page fired ~50 at once (gotchas #102; the server's listen backlog is 64 since template 0.1.8).
* **PDF documents**: no PDF library is needed - `apps/ctrlx-network-scanner/src/app/pdf_writer.py` (stdlib,
  standard fonts, tables via `report_pdf.py`) is self-contained and reusable. Look at what it produces
  with `python3 tools/pdf_check.py file.pdf` (pages → PNG + text), like UI screenshots.
* Large pictures (maps, layouts): serve tiles per zoom level and load only the visible ones -
  `apps/ctrlx-amr-fleet/src/app/occupancy_map.py` (1-bit palette PNG with stdlib `zlib`) and the
  tile cache in its `www/app.js`.
* Show permission state: hide what the user's role can't do (`data-role="operate"|"configure"`, `Kit.can(...)`;
  `GET /values` says `canWrite` per node) instead of showing controls that answer 403.
* `<body data-ui-ready="false">` in `index.html`; `app.js` calls `Kit.ready()` once the data is shown (and
  `Kit.ready(false)` while it loads more, e.g. map tiles). `tools/ui_check.py` waits for it before screenshots -
  Playwright's "network idle" never happens on a page that polls.
* Errors from the API are RFC 7807 Problem JSON: `{"type","title","status","detail", "errors"?}`.

## Adding an endpoint (checklist)

1. Route in `web_server.py` `_api()` with `auth.require(self.headers, auth.VIEW|OPERATE|CONFIGURE)` ("Roles").
2. Path below `/api/v1` (already restricted). Validate input; return Problem JSON on errors (`self._problem`).
   Helpers: `self._query()`, `self._read_json()`, `self._send_json()`, `self._send_bytes()`, `self._receive_file()`.
3. Unit test in `tests/test_web_and_nodes.py` (incl. 401/403 per role).
4. If it changes settings → go through `SettingsStore.update()` (persists + notifies).

## Shared UI parts: `www/kit.js` + `www/kit.css` (template 0.2.0)

What every app of the kit built the same way lives there instead of in each `app.js` (the user's request
2026-11-07: features several apps need are built once, in the kit): token handling and `Kit.api` (with the
request limit), `Kit.download` / `Kit.upload`, `Kit.refreshStatus` (title, version, role pill, `data-role`
elements), the connection-lost dialog (below), the **settings drawer** (`Kit.setupSettings`: form generated from `GET /settings/meta`,
slides in from the right, configure role only), the **help menu + tutorial** (`Kit.setupHelp(steps)`: a card that
steps through the page's controls and rings each one, "Show me" actions (the ring then moves to what they opened: the step's `shows()`, else a drawer or dialog that opened), ← → keys; from ctrlx-amr-fleet and
ctrlx-core-connector), `Kit.ready`, `Kit.poll` (skips while the tab is hidden or the connection is lost), icons (`Kit.icon`, `<use href="#i-...">`),
the login screen, log out and the anonymous view (template 0.7.0, "Login and remote access" above).
The list of functions is at the top of `kit.js`.

Since 2026-11-09 (user's request):
* **Info tooltips**: a settings rule's `help` is an "i" icon next to the field label (hover / keyboard focus / tap),
  not text under the field. Anywhere else: `<span class="info" tabindex="0" data-tip="...">` after a title.
* **Styling**: settings section `style` (Accent, Panels, Text + Panels / Text for dark mode, rule `format: "color"` =
  color picker + hex field). `GET /status` answers `style` for every role and `Kit.refreshStatus` applies it
  (`Kit.applyStyle`). `kit.css` derives all other colors from these with `color-mix()`: app styles use the variables
  (`--card`, `--text`, `--muted`, `--line`, `--hover`, `--field`, `--accent`, `--ok/--warn/--err`), never fixed
  colors, or they break in dark mode.
* **True/false = a switch** (`Kit.switchInput`, user's choice): settings form and value editors; label above it like
  every other field. Don't build checkboxes or true/false drop-downs for a single on/off.
* **Pages = tabs under the top bar** (`Kit.setupTabs`, user's choice): `<nav class="tabs" id="tabs">` with
  `<a href="#id">`, one `<div class="page" data-page="id">` per page; the hash names the page; `data-role` on a tab
  limits it to a role; tutorial steps with `page: "id"` switch to it. A one-page app removes the nav and the wrappers.
* **About** (help menu, 2026-11-10): `#btn-about` opens a `<dialog>` with name, version, author, license and the AI
  note - from `GET /status` "about" (`config.APP_AUTHOR` / `APP_URL` / `APP_LICENSE` / `APP_AI_NOTE`).
* **Light / dark**: `#btn-theme` in the top bar (every role), the choice per browser (localStorage), first visit from
  the OS; `<html data-theme="light|dark">`. Canvas drawings and charts read the colors with
  `getComputedStyle(document.documentElement).getPropertyValue("--text")` and redraw when `data-theme` changes.

* An app keeps its own code in `app.js` / `style.css` and leaves `kit.js` / `kit.css` as they came from the
  template, so a newer version can be copied over. Something every app needs → change it in the template.
* **One kit basis** (user's request 2026-12-09, `decisions.md`): `kit.js` / `kit.css` are the same files in every app;
  an app builds its own parts on top of them and never repeats or overrides a kit rule in `style.css` (a kit fix then
  reaches every app by copying the two files). Before an app builds a table, a status badge, key figures, segmented
  buttons, a toolbar, a meter, a note or an "Are you sure?" question, it uses the kit's: **`www/kit-gallery.html`** of
  the template shows every part with its class names, light and dark (`./run-local.sh`, then
  `/<snap>/kit-gallery.html`). A part a second app needs goes into the kit (and the gallery), not into a second
  `style.css`.
* Kit parts of template 0.10.0 (from the apps): `table.data` in `.table-wrap` (+ `.num`, `tr.clickable`,
  `tr.selected`, `.empty-state`, `Kit.setupSortable`), `.toolbar`, `.stats` / `.stat`, `.badge` (in tables and lists;
  `.pill` is the top bar's), `.tab-count`, `.seg` + `.btn-seg` (`aria-pressed`), `.btn-danger`, `.btn-square`,
  `.with-button`, `.meter`, `.note` / `.note-info`, `.banner-warn`, `pre.code`, `Kit.confirm` (never the browser's
  `confirm()`), `Kit.fmtTime` / `fmtBytes` / `f32` / `cssColor` / `svg`, and **`Kit.chart`** (user's request
  2026-12-09, from the System Analyzer): a chart with uPlot in `www/vendor/` (part of the kit, copied with it; the
  app lists uPlot in its `fossinfo.json` like the template). An app doesn't call uPlot itself. Every chart has its
  buttons at its own top right (user's notes 2026-12-09): Start | Pause for a chart over time, Reset zoom (an icon)
  for every chart; an app doesn't build its own zoom-out or live/pause buttons. An app that fetches the zoomed range
  itself (the System Analyzer) takes the drag with `onZoom(from, to)`, gets Reset zoom with `setZoomed(true)` and
  `onZoom(null, null)`, and ties several charts' cursors with `sync`. All seven apps use the kit as it is since
  2026-12-09. One exception, the user's choice 2026-12-09: the Simple HMI draws its axis charts itself (uPlot from
  `vendor/`, legend look from kit.css `.uplot`) because its Start / Pause belong in the axis' head row with its zoom
  in / out and options buttons, not at the chart's top right.
* **A lost connection is a modal dialog, never a banner** (user's request 2026-12-09): kit.js notices it on every
  request (no answer; a 502/503/504 that is not the app's own JSON = the reverse proxy, the app's socket is gone;
  HTML where the API answers JSON = no route, gotchas #38), checks again after 1.5 s, then covers the page with a
  dialog that names the controller's address (`location.hostname`) and what to check; it retries every 3 s and
  closes when the app answers (`kit:online`). An app's own 502/503/504 problem JSON (a PLC or a camera not
  answering) is an ordinary error, not a lost connection. Apps don't show "Cannot reach the app" themselves:
  errors with `err.offline` need no banner.
* No Data Layer pill in the top bar (user's request 2026-12-09, whatever the state): the app's own page shows its
  Data Layer state where it matters (the template: the Overview's status card).
* A disabled button doesn't highlight under the mouse (user's UI note 2026-12-09): kit.css hovers only
  `:where(:not(:disabled))`. An app's own button class with a hover color in `style.css` does the same
  (`.btn-x:where(:not(:disabled)):hover`); `:where()` keeps the specificity of a plain `:hover`, so the app's rule
  still wins over kit.css.
* `index.html` holds the markup kit.js works with (top bar buttons, help menu, drawer); its comments name the ids.
* An app needs its own control in the drawer (a list editor, a file upload, a "Discover" button): `Kit.setupSettings`
  `field(path, rule, def, id)` returns it for one setting, `afterBuild` / `onLoaded` / `beforeSave` / `onRevert` add
  and save the parts that are not one setting (AMR Fleet's AMR list, Barcode Reader's camera address). Long entries:
  rule `wide: true`. Own colors (a map, charts): listen to `kit:style` / `kit:theme`.
* Since 2026-11-11 all five apps run on `kit.js` / `kit.css` with the three roles (AMR Fleet 0.6.0, Barcode Reader
  0.3.0, Core Connector 0.3.0, Network Scanner 0.2.0, System Analyzer 0.2.0); a newer kit.js is copied into each
  `www/`. Core Connector's `www/common.js` only maps its old names to `Kit`; AMR Fleet keeps its own help menu
  entries and map tutorial.
* kit.js of template 0.7.0 (login, log out, anonymous view; 2026-11-14) is in all five apps: AMR Fleet 1.1.0 (with its
  anonymous view), Barcode Reader 0.4.0, Core Connector 0.4.0, Network Scanner 0.3.0, System Analyzer 0.3.0 (login
  screen only, 2026-11-14). An app that takes it over also needs the server side: `/public/v1` → 404 (with the dev
  `/status` answer for `APP_DEV_NO_AUTH`), and `Kit.API` / `Kit.token` are getters now (read them when needed, don't
  copy them at load).
* kit.js of template 0.8.0 (the user button with Log out, the top bar divider; 2026-11-15) is in all five apps, and
  the anonymous view in all of them: AMR Fleet 1.2.0 with its own server side (since 1.1.0), Barcode Reader 0.4.0,
  Core Connector 0.4.0, Network Scanner 0.3.0 and System Analyzer 0.3.0 with the template's (`_require`, setting
  `access.anonymousView`; everything a view user sees, the user's choice 2026-11-15; Core Connector lists
  `POST /cores/<id>/values`, Network Scanner `POST /estimate` in `PUBLIC_READ_POSTS`). A newer kit.js needs the app's
  tutorial to point at `#role` / `#btn-user` instead of `#btn-login` / `#btn-logout`.

## Home screen widgets (`uiExtensions.dashboard`) - verified on ctrlX OS 4.6 (COREvirtual, 2026-10-23), see `apps/ctrlx-amr-fleet`

The template has one since 0.2.0: `www/widgets.js` (the app's state and the nodes listed in `ROWS`, an "Open" button)
and `www/widget.svg` (its picture in the widget list); manifest `uiExtensions.dashboard` with all three role scopes
and `"noInitialCreation": true` (users add it from the list - a new app doesn't put itself on every home screen;
remove the flag when it should). Adapt `ROWS` and the title, or remove the three pieces when the app has no use for one.

* A widget is a **Web Component** in a JS file the app serves as a static file (e.g. `/<snap>/widgets.js`,
  unrestricted like other static files - it holds no data). The manifest entry names `src`, `tag`
  (custom element name - prefix it with the snap name), `title`, `description`, `image` (catalog picture,
  served by the app), `initialSize`/`minSize`/`maxSize` (`{"cols", "rows"}` of the home grid; the Bosch
  widgets use 3x3 ... 6x3) and `permissions` (scope ids; users without one don't see it in the catalog).
  Optional `settingsTag` (a second component for the widget's settings), `categories`, `i18n`.
  Upstream: `upstream-sdk-4.6.0/package-assets.md` "uiExtensions"; installed ones: GET
  `/package-manager/api/v1/manifests` → `uiExtensions`.
* It runs **inside the ctrlX UI page** (same origin as `/<snap>/api`, no CORS). The ctrlX UI keeps the
  user's bearer token in **`sessionStorage["idm_token"]`** (plus `"loggedIn": "true"`); its own widgets
  (motion, OPC UA, Data Layer watchlist) read it there and send `Authorization: Bearer <token>`. A widget
  does the same for the app's restricted API. The ctrlX UI also accepts `/?token=<jwt>` and stores it there.
* **After the install the widget is already on the home screen** (ctrlX OS 4.6 creates new widgets
  initially for the users who may see them) - set `"noInitialCreation": true` in the manifest entry if
  users should add it themselves from the catalog. Users remove it in the home screen's edit mode.
* Use Shadow DOM (`attachShadow`) so the ctrlX UI's CSS and yours don't mix; inherit the font; poll
  slowly (≥ 2 s) and only while `connectedCallback` .. `disconnectedCallback`; guard
  `customElements.define` with `customElements.get` (the file may be loaded twice). Rebuild DOM only
  when something visible changed: the home screen is already a heavy page, and churning elements
  every poll also breaks hover/selection (and Playwright's waits).
* Opening the full app from a widget: `window.open("/<snap>/?token=" + idm_token, "_blank")` - the same
  as the menu link's `${bearertoken}`.
* Test without the ctrlX UI: serve a small HTML page with the tag on the app's origin and put the token
  into `sessionStorage` first - `apps/ctrlx-amr-fleet/tests/ui_scenario.py` `widget()` (Playwright
  `page.route` + `add_init_script`).

