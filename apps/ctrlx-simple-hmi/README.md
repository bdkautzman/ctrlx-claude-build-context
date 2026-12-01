# Simple HMI (`ctrlx-simple-hmi`)

ctrlX OS 4.6 app (snap, `core24`) written in Python: an operator panel for the **master and the slave axis** of a
PLC program. Layout after the user's HMI screenshots of 2026-11-16 (Motion) and 2026-11-30 (Alarms, Recipes).

* **Motion page**, one card per axis:
  * *Commands*: **Reset** (momentary: the PLC variable is TRUE while the button is held - mouse, finger, Space or
    Enter - and FALSE when let go) and **Mode** (a list: ModeAB 0, ModeAH 1, ModePosAbs 3, ModePosRel 4, ModeVel 6,
    ModeSyncPos 10, ModeSyncVel 11, ModeFlexProfile 14; written when chosen). With **ModeFlexProfile** a button next
    to Mode opens the **cam builder** (another app's page of 640 x 400 px, setting `hmi.camBuilderUrl`, default
    `/cam-builder`) in a dialog that fits it.
  * *Parameters*: **Position** [deg] and **Velocity** [rpm] (Enter or leaving the field writes, Esc goes back to the
    PLC's value); the slave axis also the **Gear Ratio** slider (written when let go; range `hmi.gearRatioMin..Max`).
  * *Status*: lamps **Power On**, **Error** (with the PLC's error number and text below), **In Synch**, **In Motion**.
  * *Chart*: the actual position (`Diag/Position`) over time, the last 10 minutes kept; zoom in/out (10 s … 10 min),
    Live / Pause, drag across the chart to zoom into a range, the pencil: time range and value axis (automatic or
    fixed; this browser keeps them).
* **Alarms page** (`app/alarms.py`, user's request 2026-11-30): four alarms, two per axis - **1/3 axis error** (level
  Error) while `Diag/Error` is TRUE, with the PLC's error number and text; it stays in the list until it is gone *and*
  acknowledged (operate role: Acknowledge in its row, in its details, or Acknowledge all). **2/4 velocity warning**
  (level Warning) while the velocity setpoint `Par/Velocity` is above `alarms.velocityWarning` (100 rpm); it leaves
  the list when it is gone, no acknowledgement. Level buttons (Errors / Warnings / Notifications), a filter (group,
  state, text), sorting, details; the tab shows the number of alarms (red with an error). Checked after every read of
  the PLC, also with no page open; each alarm that comes is logged at its level (ERROR / WARNING in the Logbook). The
  list is kept in RAM only.
* **Recipes page** (`app/recipes.py`, user's request 2026-11-30): named sets of Master Acceleration, Position,
  Velocity and Slave Acceleration, Gear Ratio, Position, Velocity. List with search and sorting | the recipe as a
  table, one row per value (axis, parameter, PLC variable, recipe value, **the PLC's value** - orange where they
  differ, unit) with a parameter search (user, 2026-12-01). **Add**, **Duplicate**, **Edit** (name and
  values), **Delete**, **Capture** (the PLC's values into the recipe; while editing: into the form) - configure role;
  **Apply** (the recipe into the PLC, after a list of what changes) - operate role (user's choice 2026-11-30).
  **CSV download / upload** for Excel (upload replaces all recipes, configure). Stored as `recipes.json` where the
  setting `recipes.storage` says: *App data* (saved with ctrlX configurations) or one external medium by name (SD card
  or USB stick, `/media/<medium>/ctrlx-simple-hmi/recipes.json`). No "Automatic" (user, 2026-12-01): a new install
  (the default `auto` = not chosen yet) picks the first mounted medium, else the app data, at the first use of the
  recipes and saves that in the settings. A new location without recipes gets a copy of the ones shown before.
* **PLC variables** (user's choice 2026-11-16, as in the PLC project on the X3): one struct per axis below the PLC
  program, `<plc.root>/<plc.masterAxis | plc.slaveAxis>/<variable>`:

  | Value | Default path | PLC type | Page |
  |---|---|---|---|
  | `reset` | `Cmd/Reset` | BOOL | Reset button (operate) |
  | `mode` | `Cmd/Mode` | INT | Mode list (operate) |
  | `position`, `velocity` | `Par/Position`, `Par/Velocity` | REAL | Parameters (operate), recipes; velocity: warning |
  | `acceleration` | `Par/Acceleration` | REAL | recipes only |
  | `gearRatio` | `Par/GearRatio` | DINT | slave's slider (operate), recipes |
  | `powerOn`, `error`, `inSynch`, `inMotion` | `Diag/PowerOn`, `Diag/Error`, `Diag/InSynch`, `Diag/InMotion` | BOOL | Status lamps; error: alarm |
  | `errorNum`, `errorMsg` | `Diag/ErrorNum`, `Diag/ErrorMsg` | STRING | below the lamps while Error is TRUE |
  | `diagPosition` | `Diag/Position` | REAL | chart |

  Defaults: `plc.root` = `plc/app/Application/sym/PLC_PRG`, structs `Master` and `Slave`. Every path is a setting
  (Settings → PLC, PLC variables). The app reads all of them in one bulk read every `plc.sampleIntervalMs` (100 ms)
  and writes with exactly the type the PLC variable has (nothing is converted). A missing variable is named in a
  banner and its control is disabled.
* **Three roles** (ctrlX scopes, Settings → Users & Permissions): *View* (`ctrlx-simple-hmi.web.all.r`: the axes,
  lamps, charts, alarms and recipes - the controls are disabled), *Operate* (`.web.operate.x`: also Reset, Mode,
  Position, Velocity and Gear Ratio, acknowledging alarms, applying recipes), *Configure* (`.web.all.rw`: also
  changing recipes and the settings). The cam builder button is there for every role that sees ModeFlexProfile; the
  cam builder app checks its own permissions.
* **Home screen widget** "Simple HMI": mode and state of both axes, "Open" button.
* **Data Layer**: the app reads and writes the PLC's variables (`DataLayerClient`); its own nodes under
  `ctrlx-simple-hmi/` are only `status/*` and `settings/active`.
* **Settings** as `settings.json` in the ctrlX **app data** (Solutions active configuration), saved/loaded with
  configurations: PLC paths, read interval, gear ratio range, cam builder page, velocity warning limit, recipe
  storage, styling, anonymous view.
* **Interfaces**: `removable-media` (recipes on an SD card / USB stick, user's OK 2026-11-30; the ctrlX installer
  connects it, gotchas #67) besides the template's ones.
* Charts: uPlot 1.6.32 (MIT, bundled in `www/vendor/`, from the System Analyzer; listed in `fossinfo.json`).
* Known issues, caveats and what is not tested on a device yet: [`KNOWN-ISSUES.md`](KNOWN-ISSUES.md).

## Layout

| Path | What |
|---|---|
| `snap/snapcraft.yaml` | snap definition (name, version, plugs/slots, parts `app` + `files`) |
| `src/pyproject.toml`, `src/app/` | the Python package - the only folder the snap's Python part builds (fast incremental builds) |
| `wrapper/run.sh` | start script of the daemon (`bin/run.sh` in the snap) |
| `configs/package-assets/<snap>.package-manifest.json` | ctrlX integration: proxy, menus, scopes, app-data commands |
| `configs/package-assets/<snap>.fossinfo.json` | open source components shipped in the snap |
| `LICENSE` | MIT (new apps: `tools/new_app.py` writes the year and author; `--license` for another) |
| `KNOWN-ISSUES.md` | working document: problems, workarounds, caveats, what is not tested on a device, diagnostics (keep current) |
| `defaults/settings.json` | default settings = structure + types of `settings.json` |
| `src/app/settings_rules.py` | value rules for settings (enum/min/max/labels) |
| `src/app/hmi.py` | **the HMI's link to the PLC**: bulk reads, chart history, writes with the PLC's types, momentary Reset, fresh reads / multi-writes for recipes |
| `src/app/alarms.py` | the four alarms: come / go / acknowledge, fed by every read (`HmiService(on_read=...)`) |
| `src/app/recipes.py` | the recipes: storage (medium or app data), checks, CSV |
| `src/app/hmi_api.py` | the HMI's routes `/hmi`, `/alarms`, `/recipes`, `/media` with their roles (web_server.py asks it first; the UI check's stand-in calls it too) |
| `src/app/datalayer_nodes.py` | the nodes this app provides (`build_node_specs`: status and settings only) |
| `src/app/datalayer_service.py` | ctrlxdatalayer provider glue (reconnects automatically); `on_client` for a client |
| `src/app/datalayer_client.py` | `DataLayerClient`: read / write / browse / metadata of other nodes (PLC variables) |
| `src/app/web_server.py` | HTTP routes (static UI + `/api/v1/...`) with their roles (`self._require(role)`); helpers for downloads and uploads; `/public/v1`: the anonymous view while the setting `access.anonymousView` is on (the view role's GET routes), else 404 (the page then shows its login screen) |
| `src/app/auth.py` | roles view / operate / configure from the token's scopes |
| `src/app/dev_login.py` | dev only (`run-local.sh --login`): stand-in for the ctrlX login with fixed dev users |
| `src/app/settings_store.py` | load/validate/persist/watch settings in app data |
| `src/app/appdata_commands.py` | Solutions save/load phases |
| `www/` | web UI (plain HTML/JS/CSS, no CDN): `index.html` + `app.js` (Motion, settings, tutorial) + `alarms.js` + `recipes.js` + `style.css` = this app's page (the axis card is `<template id="axis-tpl">`); `kit.js` + `kit.css` = the kit's shared parts (leave them as they are); `widgets.js` + `widget.svg` = home screen widget; `vendor/` = uPlot |
| `validation/` | slot/plug, unix socket, port descriptions (Bosch app validation) |
| `tests/` | unit tests incl. a fake `ctrlxdatalayer` and a fake PLC (`fake_plc.py`, the X3's PLC project); `ui_scenario.py` for `tools/ui_check.py` (locally it answers the page's `/hmi`, `/alarms`, `/recipes`, `/media` with the app's `HmiApi` on the fake PLC and a temporary recipe folder: the app has no simulation) |

## Develop

```bash
python3 -m unittest discover -s tests -t .     # tests, any PC
./run-local.sh                                  # http://127.0.0.1:8080/ctrlx-simple-hmi/ (no PLC: the banner says so)
(eval "$(../../tools/ctrlx.py --device x3 env)"; ./run-local.sh)   # with the X3's PLC (venv with ctrlx-datalayer:
#   docs/ctrlx/build-deploy-test.md §1) - the page then WRITES the X3's PLC variables
#   there: Alt+click an element -> note in .dev/feedback.json; skill /ui-feedback fixes the notes (dev only)
APP_DEV_HTTP_HOST=0.0.0.0 ./run-local.sh        # the same, reachable through the VM's port forwarding
./run-local.sh --login                          # like a page opened without the ctrlX menu: the login screen
#   users kit-admin, kit-configure, kit-operate, kit-view, kit-none (no permission); password = user name
python3 ../../tools/ui_check.py . --role operator   # the page in headless Chromium as an operator (reader, writer)
../../tools/check.sh .                          # ctrlX compliance checks
./build-snap-amd64.sh                           # snap for amd64: CORE X5/X7, COREvirtual (incremental)
./build-snap-arm64.sh                           # snap for arm64: CORE X2/X3
./build-snap-amd64.sh --clean                   # full clean build (hand-over / release)
../../tools/ctrlx.py install ./*_amd64.snap --service   # install on the default test device (needs SERVICE state)
```

## On the device

* Open: sidebar → **Simple HMI** (opens a new tab with the token in the URL).
* Opened without the menu (an IXON web view, a bookmark: `https://<core>/ctrlx-simple-hmi/`): the page shows a
  login screen for a ctrlX user (or takes the ctrlX UI's login of the same tab). With **Settings → Access → Allow
  anonymous view access** on, it shows the app view only without a login instead ("View only"); the user button in
  the top bar logs in. Logged in, the user button shows who it is and has **Log out**. An expired login brings the
  login screen back. Details: `docs/ctrlx/web-ui-and-reverse-proxy.md` "Login and remote access".
* Settings file: `Settings → Manage app data → ctrlx-simple-hmi/settings.json`.
* Data Layer: the PLC variables `Settings → Data Layer → plc/app/Application/sym/PLC_PRG/...`; the app's own nodes
  `ctrlx-simple-hmi/` (status, settings).
* Logs: Diagnostics → Logbook, filter on the app (`snap.ctrlx-simple-hmi.service`).
