# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.

## Unreleased

## 0.3.2 (2026-12-23)

- No errors in the Logbook any more when a page is closed or reloaded while it loads (`Unhandled error for GET ...` with a
  `BrokenPipeError` / `ConnectionResetError` traceback per request; harmless; template's `ClientGone`, gotchas #139,
  KNOWN-ISSUES 23). A connection that the app itself loses is still logged.
- Tutorial: after "Show me" the ring moves to what it opened, e.g. the settings drawer (`www/kit.js` of the template, 2026-12-12,
  user's report from the Shape Detector); first build with it.

## 0.3.1 (2026-12-11)

- `tests/ui_scenario.py`: waits for the cam builder frame to be cleared after the dialog closes (a test-only race,
  KNOWN-ISSUES #21).
- `www/kit.js` from template Unreleased (gotchas #133): the connection dialog and the required login no longer close
  for a moment on a second Esc (Chromium closed them although `cancel` was prevented; kit.js reopened them, so
  they flickered).

## 0.3.0 (2026-12-09)

- **Start / Pause in the axis' head row** (the user's request 2026-12-09): zoom in / out, Start | Pause and the
  pencil (chart options) in one row of wide round buttons; the chosen one of Start / Pause is filled (was "Live" /
  "Pause"). The chart stays this page's own uPlot chart, not `Kit.chart` (the kit puts its buttons at the chart's top
  right; tried during the migration and dropped for this). A drag across the chart zooms in and holds it, Start goes
  back. Before the first values: "No values from the PLC yet." instead of an empty frame. Legend and drag selection
  look come from kit.css (`.uplot`).
- The recipes' "Are you sure?" is `Kit.confirm` (the kit took this page's dialog over); the alarm count on the
  Alarms tab is a kit `.tab-count` (red with errors).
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
X3 with the user's PLC project: values read (ModeAB, 5 rpm, gear ratio 2), the charts draw, the five buttons in
one row; the X7 has no PLC project (empty chart, same row). RSS: 37.2 MB (X7), 36.0 MB (X3, 6.2 % CPU with the PLC).

## 0.2.2 (2026-12-01)

- **Memory leak fixed: every Data Layer read of one of the app's nodes leaked ~70 B of native memory**
  (ctrlxdatalayer 3.5.0 / 3.6.0 `ProviderNode` wraps the request data in a `VariantRef`; a read has none, so a
  new native variant is created and never deleted; found in ctrlx-ads-connector on the X7: +4.4 MB/h with WebIQ
  polling one node). The provider callbacks now close the request data after every create / read / write
  (`frees_request` from template 0.9.0, gotchas #127). Tests: the fake `ctrlxdatalayer` hands over
  `VariantRef` like the real one and counts unfreed ones (`test_request_data_freed`).

## 0.2.1 (2026-12-01)

Fixes of the two findings on the X7 with 0.2.0 and the cam builder dialog's scroll bar (user, 2026-12-01). Clean
builds (arm64 + amd64, 0 errors) installed with `tools/ctrlx.py install --service`: **X3** (the user's PLC project, SD
card) 21 of 21 API checks incl. Capture / Apply with the real PLC (accelerations +1, then back to 10), the real
cam-builder 2.2.1 in the dialog without a scroll bar at 1920 and 390 px, `ui_check.py --device x3` OK, 35.8 MB RSS;
**X7** (no PLC program, USB stick) 19 of 19 incl. Apply -> 409 "Recipe not applied" with the missing variables and
`lastApplied` unchanged, Capture / Apply disabled in the page with "Not in the PLC: ...", `ui_check.py --device x7`
OK, 35.7 MB RSS, 0.8 % CPU. Then (KNOWN-ISSUES 17 solved) as the kit test users: every 403 refusal on both devices,
`ui_check.py --device` as reader / operator / writer OK on the X3 and X7. The fix
of 18 is unit-tested only: the X7's switch to OPERATING did not restart its Data Layer this time.

- **No false "readable again" at a Data Layer restart** (KNOWN-ISSUES 18, gotchas #126): a bulk read with a
  `CLIENT_NOT_CONNECTED` item, or an "OK" item without a value, counts as a failed read as a whole - no Logbook line,
  values and chart kept, "Data Layer read failed" until the next good read. Capture refuses such a read too.
- **Apply refuses PLC variables that don't exist** (KNOWN-ISSUES 19): 409 "Recipe not applied" with the variables
  like Capture, nothing written, no "Last applied" (0.2.0: "applied in part: 0 of 7 values written - unsupported type
  unknown"). The page disables Capture and Apply while a recipe variable is missing and names it in the tooltip.
- **Cam builder dialog without a scroll bar**: the cam builder 2.2.1 page (now on the X3) is 6 px taller than its
  640 x 400 frame - only its bottom margin, the plot fits at every width - so the frame showed a scroll bar that
  scrolled nothing. The frame no longer scrolls (`scrolling="no"`).

## 0.2.0 (2026-12-01)

Alarms and Recipes pages after the user's screenshots of 2026-11-30 and their UI notes. Clean builds (arm64 + amd64,
`ctrlx-fbs` 2.7.0) installed on the **X3** (the user's PLC project, SD card: 21 of 21 API checks incl. Capture /
Apply with the real PLC, a real slave axis error as an ERROR alarm) and the **X7** (no PLC program, USB stick: 17 of
17); `ui_check.py --device` OK on both; 36-37 MB RSS. As the devices.toml admin: the kit test users' logins were
refused on both devices (KNOWN-ISSUES 17). Found on the X7: KNOWN-ISSUES 18 and 19 (not fixed in 0.2.0).

- **Alarms** (`app/alarms.py`): per axis an error while `Diag/Error` is TRUE (stays until gone and acknowledged,
  operate role) and a warning while `Par/Velocity` is above `alarms.velocityWarning` (100 rpm; leaves when gone).
  Level buttons, filter, sorting, details, Acknowledge / Acknowledge all, a count on the tab. Checked after every PLC
  read; each alarm that comes is logged as ERROR / WARNING. RAM only.
- **Recipes** (`app/recipes.py`): Master Acceleration / Position / Velocity and Slave Acceleration / Gear Ratio /
  Position / Velocity. Add, Duplicate, Edit, Delete, Capture (PLC -> recipe) for configure, Apply (recipe -> PLC,
  after a list of the changes) for operate; the PLC's value next to every recipe value; CSV download/upload. Stored
  in `recipes.json` on an external medium (SD card / USB stick, default when one is mounted) or in the app data,
  setting `recipes.storage`.
- New plug **`removable-media`** (user's OK 2026-11-30) for the external medium.
- New settings: `variables.acceleration` (`Par/Acceleration`), `alarms.velocityWarning`, `recipes.storage`.
- Cam builder dialog: fits a 640 x 400 page exactly (was as large as the window).
- The HMI's routes moved to `app/hmi_api.py` (also used by the UI check's stand-in).
- The user's UI notes of 2026-11-30 (worked through 2026-12-01): the recipe is a flat table (axis, parameter, PLC
  variable, recipe value, PLC value, unit) with a **parameter search**; the alarm and recipe lists in the kit
  template's table style (muted small header, a line per row, kit buttons and search fields); the settings group
  "Page" is now "User Interface"; **no "Automatic" recipe storage** - App data or a mounted medium; a new install
  chooses at the first use (medium if mounted, else app data) and keeps it (KNOWN-ISSUES 15).

## 0.1.1 (2026-11-16)

Clean arm64 build installed on the real CORE **X3** (update over 0.1.0, SERVICE state): the app starts with all 24
PLC variables readable; a wrong slave path in the settings for 3 s gave one WARNING line for 12 variables instead of
twelve. A real Data Layer restart was not repeated: neither the update nor SERVICE -> OPERATING -> SERVICE caused one,
so the restart lines are tested in unit tests only.

- PLC variables that can't be read are logged as one line per change instead of one line per variable (0.1.0 wrote
  24 WARNING and 24 INFO lines into the Logbook when the X3's Data Layer restarted). In the first 60 s after
  connecting to the Data Layer they are INFO - the PLC's symbols return ~15 s after the broker - and one WARNING
  follows only if they are still missing then. KNOWN-ISSUES 8.

## 0.1.0 (2026-11-16)

Clean arm64 build (8.6 MB) installed on the real CORE **X3** with the user's PLC project: the app's values = direct reads
of all 24 PLC variables, a chart point every 100 ms, writes through the app read back from the PLC (REAL, DINT, INT,
BOOL) and restored, momentary Reset and its release after the hold time, refused values never reach the PLC, roles
through the API with kit-view / kit-operate / kit-configure, ui_check --device x3 as admin and the three test users;
36 MB RSS, 5.6-5.8 % of one core with no page open. No amd64 build yet.

- Created from the ctrlX Python web-app template (0.8.0).
- Motion page after the user's HMI screenshot: master and slave axis with Reset (momentary), Mode (ModeAB 0, ModeAH 1,
  ModePosAbs 3, ModePosRel 4, ModeVel 6, ModeSyncPos 10, ModeSyncVel 11, ModeFlexProfile 14), Position, Velocity,
  Gear Ratio (slave), status lamps with the error text, a position chart per axis (uPlot 1.6.32: zoom, live/pause,
  options). ModeFlexProfile: a button opens the cam builder (`/cam-builder`) in a dialog.
- PLC variables: one struct per axis below `plc/app/Application/sym/PLC_PRG` (`Master`, `Slave`; `Cmd`, `Par`,
  `Diag`), every path a setting; one bulk read every 100 ms (`app/hmi.py`), writes with the PLC variable's type.
- Roles: view (see), operate (Reset, Mode, parameters), configure (settings). Home screen widget: both axes.
- Template example nodes removed: the app's own nodes are `status/*` and `settings/active`.
