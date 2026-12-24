# Known issues and caveats - ctrlx-simple-hmi

Working document (kit rule, CLAUDE.md "Definition of done"): everything that does not work as expected, works only
with a workaround, is a caveat for users or maintainers, or was not tested yet - with the evidence (device, versions,
measurements, error texts), what was tried and what is still open, so a later analysis can start from here.

* Add an entry as soon as you find something; date it (YYYY-MM-DD) and name the device/setup.
* Fixed or obsolete entries stay: mark them (e.g. "fixed in 0.1.2") instead of deleting them.
* Generic lessons (ctrlX OS, snapcraft, the kit) also go to `docs/ctrlx/gotchas.md` - reference their numbers here.
* Keep "Not tested yet" honest: list what was only tested locally / in unit tests, not on a device.
* "Diagnostics": the commands and snippets that produced the findings, so they can be repeated.

## Test setup

* PLC project of the user on the **CORE X3** (arm64, ctrlX OS 4.6, rexroth-plc 4.6.4, rexroth-motion 4.6.6), loaded
  2026-11-16: `plc/app/Application/sym/PLC_PRG/{Master,Slave}/{Cmd,Diag,Par}` - types read through REST that day:
  Cmd/Mode int16, Cmd/Reset bool8, Par/Position + Velocity + Acceleration float32, Par/GearRatio int32 (= 2),
  Diag/PowerOn + Error + InSynch + InMotion + Standstill bool8, Diag/Position + Velocity + Torque float32,
  Diag/ErrorNum + ErrorMsg string. The master showed `Error` TRUE, `090F0053`, "AxIf Init: could not read cfg of
  vMaster". The X7 has no PLC program (`PLC_PRG`: DL_INVALID_ADDRESS, 2026-11-16).
* No cam builder app on the X3 or X7 (2026-11-16, `tools/ctrlx.py packages`). Since then the user installed
  `cam-builder` 2.2.1 on the **X3** (seen 2026-12-01); the X7 has none.

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | Not tested against the real PLC yet | fixed: tested on the X3 2026-11-16 (0.1.0) | - |
| 2 | Cam builder dialog not tested with the real cam builder app (0.2.0: sized for its 640 x 400 page) | the user opened cam-builder 2.2.1 on the X3 in it (2026-12-01): a scroll bar that scrolled nothing - fixed in 0.2.1, checked on the X3 | "Open in a new tab" in the dialog's head |
| 3 | Momentary Reset over a network: hold timeout and repeats | by design | see details |
| 4 | Polling, not subscriptions: 5.6-5.8 % of one core on the X3 with no page open | open | `plc.sampleIntervalMs` (50-1000 ms) |
| 5 | Units fixed: deg, rpm, "Degree" on the chart | caveat | - |
| 6 | Local UI check answers `/hmi` itself (fake PLC in the scenario) | caveat | roles of `/hmi` in unit tests |
| 7 | A PLC that writes a variable itself overwrites the HMI's value | by design | - |
| 8 | 24 WARNING lines in the Logbook when the Data Layer restarts (install, boot, state switch) | fixed in 0.1.1: one line per change, INFO for 60 s after connecting | - |
| 9 | Chart times come from the device clock (the X3's is ~11.6 h behind) | caveat | set the device clock |
| 10 | Alarms (0.2.0) not tested on a device | tested on the X3 2026-12-01 (real slave axis error, velocity warning) | - |
| 11 | Alarm list in RAM only: an app restart loses gone, unacknowledged errors | by design | an active one comes again |
| 12 | Alarms are the app's own (IDs 1-4), not ctrlX diagnostics; only Logbook lines | caveat | - |
| 13 | Recipes (0.2.0) not tested on a device, nor on a real SD card / USB stick | tested on the X3 (SD card) 2026-12-01 | - |
| 14 | Apply writes the 7 values one after the other, not at once | caveat | see details |
| 15 | Automatic recipe storage moves with the media (plugged in / pulled out) | changed 2026-12-01 (user): no Automatic - chosen once at the first use, then fixed | Settings → Recipe storage |
| 16 | CSV: comma or semicolon, but only the decimal point | caveat | Excel "CSV UTF-8" with a point |
| 17 | Role refusals (403) of the new routes not checked on a device: the kit test users' passwords are refused on the X3 and X7 (2026-12-01) | fixed 2026-12-01: the password is the user name since 2026-11-24 (the user's choice, other build VM); this VM's old devices.toml passwords removed - 403s checked on the X3 and X7 | - |
| 18 | A Data Layer restart: one read with "OK" but empty values -> a false "readable again" Logbook line and "–" for one read | fixed in 0.2.1: such a read counts as failed (unit test; no Data Layer restart on a device since) | - |
| 19 | Apply while the PLC variables don't exist: "applied in part: 0 of 7 values written - unsupported type unknown" | fixed in 0.2.1: refused like Capture ("Recipe not applied"), buttons disabled - checked on the X7 | - |
| 20 | **Memory grew ~64 B with every Data Layer read of one of the app's nodes** (ctrlxdatalayer `VariantRef`, gotchas #127; first found in ctrlx-ads-connector: +4.4 MB/h with WebIQ reading one node) | fixed in 0.2.2 (`frees_request` of template 0.9.0), see 20 | - |
| 21 | UI check failed now and then: "the cam builder stops when closed" | test-only race, fixed in the scenario (2026-12-11) | - |
| 22 | Version 0.3.1 on the X7 + X3 (2026-12-11) | smoke test OK on both | see 22 |
| 23 | A page closed or reloaded while it loads: `BrokenPipeError` / `ConnectionResetError` tracebacks in the Logbook, one per request still on its way (harmless; found in ctrlx-barcode-reader, gotchas #139) | fixed in 0.3.2 (2026-12-23; on the X7 + X3 since then) | the template's `ClientGone`; tests in `tests/test_web_and_nodes.py`, which fail with the old web server |
| 24 | Version 0.3.2 on the X7 + X3 (2026-12-23) | smoke test OK on both | clean snaps on the **X7** and the **X3** (both OPERATING before and after): `running`, heartbeat, settings kept, `ui_check --device` as admin and kit-view OK, 60 requests aborted through the reverse proxy: no error in the Logbook, the next answer complete. RSS a few minutes after the start: X7 37.6 MB, X3 36.7 MB |

## Details

### 1. Real PLC (2026-11-16) - tested on the X3 with 0.1.0
Setup: clean arm64 snap 0.1.0 on the CORE X3 (SERVICE state, the user's PLC project), script
`x3_hmi_test.py` (throwaway, in the session scratchpad: the app's API as kit-operate, direct REST reads as admin), 24 of
24 checks OK:
* all 24 variables readable (`missing` empty for both axes); the app's values = direct REST reads, types `bool8`,
  `int16`, `int32`, `float` (float32), `string`;
* chart points: 51 in 5 s, median 100 ms, max 101 ms apart;
* writes through `PUT /hmi` as kit-operate, read back through REST, then restored: Master Par/Velocity 5.0 -> 7.5 -> 5.0
  (REAL), Slave Par/Position 0.0 -> 12.5 -> 0.0 (REAL), Slave Par/GearRatio 2 -> 3 -> 2 (DINT); Cmd/Mode of both axes
  written with its value 0 (INT; no other mode was written to the PLC, so the axes did not change mode);
* Reset (BOOL): Master TRUE -> FALSE; Slave pressed once without repeats: TRUE, FALSE again after the 1.5 s hold
  (checked 2.5 s later);
* refused through the app, the PLC unchanged: Mode 2, Gear Ratio 11 (range 1..10), Velocity 1e39 (outside a REAL);
* roles: kit-view reads `/hmi` but `PUT` -> 403; kit-operate `GET /settings` -> 403; kit-configure -> 200.
* `ui_check --device x3` as admin, kit-view, kit-operate, kit-configure: OK, real values shown (ModeAB, Velocity 5,
  Gear Ratio 2, lamps off, positions 0), view-only controls disabled, the widget "ModeAB · Power off".
Not tried: other modes on the PLC (ModeFlexProfile included), what the PLC does on Reset (the axes were not powered),
a stopped PLC program (expected: the banner with INVALID_ADDRESS).

### 2. Cam builder (2026-11-16)
The page opens `hmi.camBuilderUrl` (default `/cam-builder`, the user's path) in an iframe of the same origin, with
`?token=<this page's token>` like the ctrlX menu opens apps (none in the anonymous view). Not tried with the real app:
* the app may refuse frames (`X-Frame-Options: DENY` / CSP `frame-ancestors`) - the dialog stays empty; then use
  "Open in a new tab" or ask its author for `SAMEORIGIN`;
* a server that redirects `/cam-builder` to `/cam-builder/` may drop the query (the kit's own apps do: their 301
  has no query) - then set `hmi.camBuilderUrl` to `/cam-builder/`;
* which token parameter it reads (`token` like the kit apps, or the ctrlX UI's `idm_token` in sessionStorage, which
  an iframe of the same tab shares).
Closing the dialog loads `about:blank` into the frame: unsaved work in the cam builder is lost (Esc closes it).

**The real cam builder (2026-12-01)**: the user installed `cam-builder` 2.2.1 on the X3 and opened it in the dialog
of 0.2.0: the page showed (token, no frame refusal), but with a vertical scroll bar whose thumb filled the track -
it scrolled nothing (the user's screenshot). Measured with a throwaway Playwright script as admin
(`/cam-builder?token=...`, 640 x 400 viewport): `body` margin 8 px, one `div#plot` of 16:10 of the width
(624 x 390 at 640 px), so the document is 406 px high in a 400 px frame - at every width 6 px more than the frame
(343 x 214: 220 px), and the plot ends 2 px above the frame's bottom; only the bottom margin overflows.
**Fixed in 0.2.1**: the frame has `scrolling="no"` (deprecated in HTML5 but honoured by Chromium, Firefox and
Safari; CSS on the `<iframe>` doesn't reach the page's own scroll bars, and changing the other app's page is not
ours to do). A cam builder page that really needs scrolling would be cut off - "Open in a new tab" then. The UI
check's stand-in has the same shape (8 px margin, a 16:10 plot) and checks the attribute and that the plot fits.
On the X3 (2026-12-01, throwaway Playwright script as admin with the browser's scroll bars **shown** - Playwright
hides them by default; the slave's cam button unhidden, no mode written to the PLC): 0.2.0 frame 640 x 400, the
page's `clientWidth` 625 (a 15 px scroll bar) at 1920 px and 326 of 341 at 390 px; 0.2.1 `scrolling="no"`,
`clientWidth` 640 / 341 (no scroll bar), the plot's bottom at 398 of 400 / 211 of 213 - the whole plot shows, the
axis label "Master ->" no longer under the scroll bar.

### 3. Momentary Reset (2026-11-16, user's choice)
The page writes TRUE on press and repeats it every 0.5 s while held (the app writes only the first one); FALSE on
release, but at least 0.2 s after the press (a short click is not a few ms only). Without a repeat for 1.5 s (page
closed, browser asleep, network gone) the app writes FALSE itself and logs a WARNING. If the connection comes back
while the button is still held, the next repeat is a new press: a second rising edge. Requests of one button are
sent in order (a release never overtakes its press). The window losing focus or the page being hidden releases it.

### 4. Load (2026-11-16)
One bulk read of 24 variables every 100 ms in the app; each open page asks `GET /hmi` every 250 ms (through the
reverse proxy). Measured on the X3 with the System Analyzer (`dl-read ctrlx-system-analyzer/apps/summary`):
**5.6-5.8 % of one core with no page open** (5.8 % with one page), **36.1 MB RSS** / 25.3 MB PSS, 8 threads - for
comparison the System Analyzer at its 5 s interval: 2.4-2.7 %. Ways down, not done: `plc.sampleIntervalMs` 200 (half the
reads, 5 points/s in the chart); read the 22 non-chart variables less often than the two positions; subscriptions
(datalayer-python.md: not in `DataLayerClient` yet - a template change).

### 5. Units
The X3's PLC variables have no unit in their metadata (`unit: ""`); the page shows deg / rpm and "Degree" as on
the user's screenshot.

### 6. UI check without a PLC
`tests/ui_scenario.py` answers the page's `/hmi` (page.route) with the app's `HmiService` on the fake PLC with
moving axes; it reads the app's settings when the page asks for its config. The server's role checks of `/hmi`
are therefore not part of the local UI check (they are in `tests/test_hmi.py`); with `--device` the scenario uses
the real app and PLC and changes nothing. Since 0.2.0 the stand-in answers `/hmi`, `/alarms`, `/recipes` and `/media` with the app's own
`HmiApi` (fake PLC, recipes in a temporary folder with a stand-in SD card). 2026-11-30: one operator run failed in
the Reset step (`[True, False, True, False, ...]`: the page's repeats came too late) while seven dev servers were
starting on the same VM; the same run passed right after - the 1.5 s hold time is tight for a busy test machine.

### 7. Values the PLC writes itself
The HMI writes a PLC variable once; a PLC program that assigns the same variable every cycle wins at once (the
page then shows the PLC's value again after 1.5 s).

### 8. Log lines when the Data Layer restarts (X3, 2026-11-16)
Installing 0.1.0 restarted the X3's Data Layer (`provider disconnected` 15:56:30 device time, `CLIENT_NOT_CONNECTED`
for 20 s, provider up 15:56:52). The PLC's variables came back ~15 s after the broker (15:57:07): meanwhile every read
answered `INVALID_ADDRESS`, and the app logged **one WARNING per variable (24)**, then 24 INFO "readable again" lines.
The same is expected at every boot and SERVICE <-> OPERATING switch. Proposed fix: one summary line per change, INFO
while the Data Layer connection is younger than 60 s (like the template's `DownTimeLog`, gotchas #28, #124). The PLC
program seemed to restart with the Data Layer: the master's error "AxIf Init: could not read cfg of vMaster" was gone
and Power On FALSE before the first test write.

**Fixed in 0.1.1** (2026-11-16): `HmiService._log_changes` logs one line per change for all variables of a read, grouped
by result, four paths below the root named and the rest counted. In the first 60 s after connecting to the Data Layer
(`CONNECT_GRACE_S`, from `attach()`, which runs once per connection) missing variables are INFO; still missing after
that: one WARNING "still not readable 60 s after connecting". Missing later (a wrong path in the settings, a changed
PLC program): one WARNING at once. Back: one INFO "readable again". A restart as on the X3 now gives two INFO lines.
Unit tests: `ReadTest.test_data_layer_restart_is_info`, `test_still_missing_after_connecting_is_a_warning`,
`test_missing_variables`, `test_mixed_results_in_one_line`.
On the X3 (clean arm64 0.1.1, `tools/ctrlx.py install --service`, SERVICE state): this time the **update** did not
restart the Data Layer - 0.1.0 had been a first install - so the app started with all 24 variables readable and logged
no `hmi` line. The restart path itself is therefore tested in unit tests only. The summary line on the device: slave
axis set to `SlaveX` in the settings for 3 s (then restored, settings equal again) -> one line
`WARNING hmi: PLC variables below plc/app/Application/sym/PLC_PRG not readable (12 of 24): INVALID_ADDRESS:
SlaveX/Cmd/Reset, SlaveX/Cmd/Mode, SlaveX/Par/Position, SlaveX/Par/Velocity and 8 more` instead of twelve. Back on the
old path the variables are new addresses again: no "readable again" line (they were never missing there).
**SERVICE -> OPERATING -> SERVICE on the X3** (user's OK, 2026-11-16 15:50:06-15:51:45 UTC, `tools/ctrlx.py state`,
75 s after each switch the app log and `GET /hmi`): **no Data Layer disconnect** - no "provider disconnected" line of
the template, no `hmi` line, all 24 variables readable throughout. So the only Data Layer restart seen on the X3 so far
came with the app's first install; the restart lines of 0.1.1 stay unit-tested. Side effect of the switch: **Power On
went TRUE on both axes** in OPERATING (the PLC program powers them, FALSE before) and **stayed TRUE back in SERVICE**;
Error FALSE, Mode 0, Velocity 5 unchanged, the X3 back in SERVICE.

### 9. Device clock
The chart's times and its date come from the CORE's clock (the app stamps each read); the X3's clock was **~11.6 h
behind** on 2026-11-16 (14:55:34 UTC here = 03:17:25 UTC on the X3 by `date -u` over SSH; `timedatectl`: not
synchronized, NTP inactive; gotchas #75), so its charts showed 11/15 that morning. (0.1.0's entry said ~18 h - not
measured, wrong.) 2026-12-01: **~21 h behind** (04:20 UTC here = 2026-11-30 07:15:31 UTC on the X3) - the
Logbook times of the 0.2.0 test below are the X3's.

### 10. Alarms (2026-11-30) - tested on the X3 2026-12-01
**X3, 0.2.0 arm64 (clean build), the user's PLC project, 2026-12-01:** the switch SERVICE -> OPERATING after the
install gave a real slave axis error: Logbook `err  alarms: Alarm 3: Slave axis error: 090F2505 · Profile: 0`, 10 s
later `info Alarm 3 gone`; the alarm stayed in the list (gone, needs acknowledgement) until `POST
/alarms/3/acknowledge` - then `info Alarm 3 acknowledged by boschrexroth (gone)` and the list was empty. The master's
`Diag/Error` was FALSE that day (no alarm 1). Velocity warnings: `alarms.velocityWarning` 2.5 below both setpoints
(5 rpm, the PLC unchanged) -> `warning Alarm 2: Master velocity setpoint 5 rpm is above 2.5 rpm` and Alarm 4 for
the slave within ~1.5 s; limit back to 100 -> both `gone` (INFO) and out of the list. Not tried on the device: an
error that comes while the page is open with a person looking at it, acknowledging as kit-operate (issue 17).

Four alarms, two per axis (`app/alarms.py`): 1/3 axis error while `Diag/Error` is TRUE (level Error), 2/4 velocity
warning while `Par/Velocity` > `alarms.velocityWarning` (100 rpm, strictly above; a negative setpoint never warns).
Checked after every read (HmiService `on_read`, 100 ms), also with no page open. A variable that can't be read changes
nothing (no come, no go). Error: stays until gone and acknowledged; acknowledged while active it stays until it goes;
comes again before the acknowledgement: same row, "n times", newer "Comes". Warning: leaves when gone, no
acknowledgement (the row says "not needed"). Each alarm that comes is one Logbook line at its level (ERROR / WARNING),
go and acknowledge INFO lines. The "Notifications" level button is there as on the user's screenshot; none of the
four alarms is a notification. Acknowledging does not reset the PLC's error (Reset on the Motion page does).
Tested: `tests/test_alarms.py` (fake PLC), `ui_check.py` locally as admin, operator, reader, narrow.

### 11. Alarm list in RAM
No flash writes (kit rule). After an app restart (update, reboot, crash) an alarm whose condition is still there
comes again with a new time; an error that was gone but not acknowledged is lost, and nothing records that it was
there (the Logbook line stays).

### 12. Not ctrlX diagnostics
The alarms live in this app (page, `GET /alarms`); they are not registered in the ctrlX diagnosis system, so the
ctrlX UI's diagnostics and other apps don't see them - only the Logbook lines. The PLC's own axis error is in the ctrlX
diagnostics already (from the motion app). Possible later: Data Layer nodes with the alarm states for the PLC.

### 13. Recipes (2026-11-30) - tested on the X3 2026-12-01
**X3, 0.2.0 arm64, SD card `/media/mmcblk1p1` (vfat, 30 GB), 2026-12-01** - throwaway script in the session
scratchpad (`hmi_device_test.py`: the app's API through the reverse proxy, direct REST reads of the PLC as admin),
21 of 21 checks OK: the installer connected `removable-media` (`snap connections`: manual); the stored settings had
no `recipes` group (0.1.1 file), the first `GET /media` chose `mmcblk1p1` and saved it (`settings.json` in the app
data: `"storage": "mmcblk1p1"`, INFO line "Recipe storage: external medium mmcblk1p1 (first use: a medium is
mounted ...)"); add / duplicate / edit / old rev (409) / bad name + gear ratio 11 (400 with both errors);
`/media/mmcblk1p1/ctrlx-simple-hmi/recipes.json` written (rename over an existing file on FAT32 works); CSV download
and the same file uploaded again (2 recipes); Capture = direct REST reads of the 7 variables; Apply of a recipe with
both accelerations +1 -> the PLC had 11.0 / 11.0, Apply of the captured one -> back to 10.0 / 10.0 (7 values
written each time); `lastApplied`; test recipes deleted again. The page through the reverse proxy: `ui_check.py
--device x3` OK (admin; screenshots `device-recipes.png`, `device-alarms.png`). RAM 36.1 MB RSS / 25.2 MB PSS, CPU
7.4 % of one core right after the UI check (System Analyzer). Not tried: a medium pulled while writing, the test users'
roles (issue 17).

Before (2026-11-30):
`app/recipes.py`: one `recipes.json` (atomic write: `.tmp` + rename + fsync, only when a recipe changes), read again
when it changed on disk (a configuration load, a swapped medium). Media: mount points under `/media` with the
`removable-media` plug (gotchas #67: the installer connects it; #76: SD card `/media/mmcblk1p1` and USB stick
`/media/sda1` writable for snaps, FAT32). Not tried on a device: the plug connection for this app, rename over an
existing file on FAT32, a medium pulled while writing. A broken `recipes.json` is never overwritten: the page shows
the error and nothing can be changed until it is fixed or another location is chosen. Bad single recipes in a file
are left out with a WARNING line. At most 500 recipes, names up to 40 characters, unique (case ignored).
Capture reads the 7 PLC variables in one fresh read (refused when one is missing); REALs are stored with their
float32 digits (0.1, not 0.10000000149011612).

### 14. Apply is not one write
Apply first checks all 7 values (gear ratio within today's `hmi.gearRatioMin..Max`, REAL range) - one bad value: nothing
is written. Then it writes them one after the other; a failed write is reported ("applied in part: 6 of 7", with the
variable) and the others stay written. A PLC program that reacts to single parameters (e.g. a new velocity while
moving) sees them arrive one by one within a few ms. If that matters: a recipe handshake with the PLC (write all,
then one "apply" flag) would be a change of the PLC program and the app.

### 15. Automatic storage follows the media - changed 2026-12-01
The user's UI note of 2026-11-30: no "Automatic" in the list, only *App data* and the mounted media. Now `auto` (the
default, also in older configurations) means "not chosen yet": the first use of the recipes (the Recipes page, the
storage list in the settings) picks the first mounted, writable medium, else the app data, and saves that in the
settings (`main._save_recipe_storage`, one write, INFO line "Recipe storage: ..."). From then on the place stays: a
pulled medium shows "the medium ... is not mounted" until it is back or another place is chosen. A medium plugged in
later is not taken by itself. If the `removable-media` plug were not connected yet at the first use (#67: the
installer connects it), the app data would be chosen - the settings change it. Tests: `tests/test_recipes.py`
(`test_first_use_*`, `test_the_choice_is_saved_in_the_settings`).

Before (0.2.0 as shown to the user 2026-11-30): `recipes.storage` = `auto` took the first mounted, writable medium (by name: `mmcblk1p1` before `sda1`), else the app
data. Plugging in or pulling out a medium moves the recipes' location; a location without `recipes.json` gets a copy
of the ones shown before, but one with an older file shows that file (the page says where the recipes are). A
configuration load (Solutions) changes only the app-data copy. For a fixed place choose *App data* or the medium by name.

### 16. CSV
Download: comma-separated, UTF-8 with BOM (Excel shows umlauts), decimal point, columns `ID, Name, Master
Acceleration, ..., Slave Velocity`. Upload: the same columns in any order, comma or semicolon, empty ID = a new one;
everything is checked first (row numbers in the message) and then **replaces all recipes**. A German Excel's
"1,5" (decimal comma) is refused as "not a number". In the local UI check Chromium's page.route gets no body of the
uploaded file: the scenario hands the bytes to its stand-in; the real server's upload is tested over HTTP
(`tests/test_hmi.py` `test_recipes_over_http`).

### 17. Test users refused on the X3 and X7 (2026-12-01)
`POST /identity-manager/api/v2/auth/token` for kit-view / kit-operate / kit-configure with the passwords of
`devices.toml [x3.test_users]` / `[x7.test_users]`: HTTP 400 "Invalid credentials" (0C7A0202) on both devices; the
users exist, `locked: false`, password policy without expiry (`expiresAfterDays` 0). They worked on the X3 on
2026-11-16, so their passwords were changed (or the user database restored) on the devices since then - not by the
kit's tools (`devices.toml` unchanged since 2026-11-12). The 403 refusals of the new routes are unit-tested only; a
reset of the three passwords needs the user's OK (CLAUDE.md "Test devices", build-deploy-test.md §4).

**Cause and fix (2026-12-01)**: the user works on the kit from a second build VM too; there, on 2026-11-24, they
chose "a test user's password is its user name" (`tools/ctrlx.py` `test_user_password`, build-deploy-test.md §4) and
set it so on the X3 and X7. This VM's `devices.toml` still had `[x3|x7|virtual.test_users]` passwords of 2026-11-08..12,
which override that rule. After GitHub's main was merged here and those three sections were removed (user's OK,
backup in the session's scratchpad), all three test users log in on the X3 and X7. The X7's users got the app's
scopes (`test-users grant ctrlx-simple-hmi`; the X3's had them since 2026-11-16). 0.2.1 then: device API test as
the test users - every 403 refusal (POST /recipes as view and operate, CSV upload as operate, Apply as view,
acknowledge as view) on the X3 (26 of 27; the one miss was the throwaway script reading only the first 300 bytes of
`recipes.json`, where the user's own recipes now come first) and the X7 (22 of 22); `ui_check.py --device x3|x7
--role reader|operator|writer`: all six OK. The COREvirtual was not running (its users not tried).
Side effect on the X3 (the user had worked on it 36 min before, by the X3's clock 18:38-18:43): the test's CSV
round trip re-imported the user's Test_Recipe_1 / _2 (same IDs and values; "changed by" now kit-configure, rev 1),
and Capture -> Apply +1 -> Apply wrote the 7 recipe values back as captured; its alarms 1 and 3 came from the user's
own mode changes before the test.

### 18. A false "readable again" at a Data Layer restart (X7, 2026-12-01)
X7 (amd64, no PLC program), 0.2.0 installed (SERVICE -> install -> OPERATING). Logbook (X7 time = UTC):
```
04:19:13.528 info hmi: ... not readable yet, 0 s after connecting to the Data Layer (26 of 26): INVALID_ADDRESS: ...
04:19:23.676 info hmi: ... not readable yet, 10 s after connecting to the Data Layer (1 of 26): CLIENT_NOT_CONNECTED: Master/Cmd/Reset
04:19:23.676 info hmi: ... readable again (25 of 26): Master/Cmd/Mode, Master/Par/Position, ... and 21 more
04:19:24.454 info datalayer: Data Layer provider disconnected - reconnecting
```
While the broker went down (the switch to OPERATING restarts it), one bulk read came back with the first item
`CLIENT_NOT_CONNECTED` and the other 25 with result OK and an empty variant (`ctrlxdatalayer` passes the C library's
per-item results unchanged; `variant_value` makes an empty variant `("unknown", None)`). `HmiService.poll_once` took
those as readable: the INFO line above and value None for one read (the page shows "–" for 100 ms; the alarms
ignore None, so nothing came or went). Fix idea (not built): a bulk read with any `CLIENT_NOT_CONNECTED` counts as
a failed read (connected = False, values and log state unchanged) - in `hmi.py`, maybe also in the template's
`DataLayerClient._bulk` (an OK item with an empty variant during a read is not a value). Generic: gotchas #126.

**Fixed in 0.2.1** (in the app; the template's `DataLayerClient` is unchanged): `hmi._broken_read` - a bulk read
with a `CLIENT_NOT_CONNECTED` item, or an OK item of type `unknown` (no value), is a failed read as a whole:
`connected` false, error "Data Layer read failed: CLIENT_NOT_CONNECTED" (or "OK without a value"), values,
`missing`, chart and log state kept, no log line. Capture (`read_now`) refuses such a read with 409. Tests:
`ReadTest.test_broker_going_down_is_a_failed_read` (the X7's read replayed),
`test_capture_refuses_a_read_while_the_broker_goes_down`. On a device it needs a Data Layer restart at the right
moment - see "Not tested yet". The 0.2.1 install on the X7 (SERVICE -> install -> OPERATING, 2026-12-01 15:12 UTC)
did **not** restart its Data Layer (no "provider disconnected", one INFO "not readable yet" at the start and the
expected WARNING "still not readable 60 s after connecting" - the X7 has no PLC program), unlike the 0.2.0 install;
so the fix itself has not met a real broker restart yet.

### 19. Apply with PLC variables that don't exist (X7, 2026-12-01)
On the X7 (no `PLC_PRG`) the Data Layer is connected, so the page enables Apply. `POST /recipes/<id>/apply` checked
the values, then tried to write: HTTP 409 "Recipe applied in part", detail "0 of 7 values written", every variable
"unsupported type unknown (datalayer_nodes.SUPPORTED_TYPES)" (its type was never read), and `lastApplied` says
"7 value(s) failed". Nothing was written, but the message is misleading. Capture on the same device answers clearly:
409 "not readable: ...Master/Par/Acceleration: INVALID_ADDRESS, ...". Fix idea (not built): Apply refuses like
Capture when a recipe variable is not readable (409 "Recipe not applied", no `lastApplied`), and the page disables
Capture / Apply while those variables are in `missing`.

**Fixed in 0.2.1**: `HmiService.write_values` checks after the values (400) that the last read found every recipe
variable (a result other than OK -> HmiError 409 "not readable: <address>: <result>, ...", nothing written); the
Apply route answers 409 "Recipe not applied" with that and leaves `lastApplied` alone. A variable that vanishes
between the last read and the write still gives "applied in part" (the others are written). The page disables
Capture and Apply while a recipe variable is in the snapshot's `missing`, with the tooltip "Not in the PLC:
Master.Par.Acceleration, ...". Tests: `test_apply_refuses_variables_the_plc_does_not_have`, the UI scenario
(a variable taken out of the fake PLC). **On the X7** (0.2.1 amd64, 2026-12-01): Apply -> 409 "Recipe not applied",
detail "'DeviceTest_A': not readable: .../Master/Par/Acceleration: INVALID_ADDRESS, ..." (all 7), `lastApplied`
unchanged; in the page with a recipe selected Capture and Apply disabled, tooltip "Not in the PLC:
Master.Par.Acceleration, Master.Par.Position, Master.Par.Velocity and 4 more", Edit enabled.

### 20. Memory growth with every Data Layer read (fixed in 0.2.2, 2026-12-01)

Every read of one of the app's Data Layer nodes leaked ~64-72 B of native memory: `ctrlxdatalayer` 3.5.0 / 3.6.0
`ProviderNode` wraps a callback's request data in `VariantRef(c_data)`; a read has none, so a new native variant
is created that nothing deletes (gotchas #127; found in ctrlx-ads-connector 0.2.0 on the X7 2026-11-25: +4.4 MB/h
while WebIQ read one node about 10 times a second). The app only grows while a Data Layer client reads its nodes
(an HMI, WebIQ, a PLC, the REST API) - its own web page uses the app's web API, not the Data Layer. Fix in 0.2.2:
`frees_request()` from template 0.9.0 closes the request data after every create / read / write (unit test
`test_request_data_freed`: the fake `ctrlxdatalayer` hands over `VariantRef` like the real one and counts the
unfreed ones; it fails without the fix). Writes through the fix: unit tests; on a device only the template's
(X7 + COREvirtual, 2026-12-01).

Measured 2026-12-01 with clean builds: 2500 REST reads of `ctrlx-simple-hmi/status/heartbeat` (6 threads, 30-60 reads/s)
unless noted, the app's RssAnon over SSH before / after, 60 s without reads before and after as a control
for the app's own growth (a throwaway script; the commands below). Status API, Data Layer connection and the
Logbook (no error lines) checked with each new version.

| Device | Version | RssAnon during the reads | B/read |
|---|---|---|---|
| X7 (no PLC program) | 0.2.1 | +148 kB, idle 0 | 61 |
| X7 | 0.2.2, 1 min after its start | +96 kB; idle +96 / +92 kB | 6.8 |
| X7 | 0.2.2, 25 min after its start | +12 kB, idle 0 | 4.9 |
| COREvirtual (no PLC program) | 0.2.2, 4 min after its start | +128 kB; idle +92 / +92 kB | 2.9 |
| X3 | 0.2.2, 10 min after its start | +16 kB, idle 0 | 6.6 |

In its first 10 minutes the app grows ~92 kB/min by itself: the chart history (`hmi.py` `HISTORY_S` = 600 s, a
`deque` with `maxlen`) fills; flat after that (X7, 25 min after the start: idle +0 kB).

```bash
../../tools/ctrlx.py --device x7 ssh 'grep RssAnon /proc/$(systemctl show -p MainPID --value snap.ctrlx-simple-hmi.service.service)/status'
../../tools/ctrlx.py --device x7 dl-read ctrlx-simple-hmi/status/heartbeat      # one read; repeat a few thousand times
```

### 21. UI check: "the cam builder stops when closed" now and then (test only, 2026-12-11)

`python3 tools/ui_check.py apps/ctrlx-simple-hmi` failed once in a run of all seven apps on the build VM:
`AssertionError: the cam builder stops when closed`. `www/app.js` sets `#cam-frame` to `about:blank` in the cam
dialog's `close` event, and Chromium fires that a moment after the dialog is gone (gotchas #133); the scenario read
`src` right after `wait_for(state="detached")`. The app itself was right. Fix in `tests/ui_scenario.py`: wait up to
5 s for `about:blank`. Afterwards 5 of 5 runs `UI CHECK: OK`. The scenario's other reads right after a dialog
closes passed every run so far and were left alone.

### 22. Version 0.3.1 on the devices (2026-12-11)

Clean amd64 + arm64 snaps (built in the VirtualBox build VM, gotchas #134; snap check 0 errors), installed with
`tools/ctrlx.py install --service` on the **X7** (amd64, SERVICE before and after) and the **X3** (arm64, OPERATING
before and after): state `running`, heartbeat increasing, `settings.json` in app data, Logbook without errors,
`snap services` active, `ui_check.py --device` as admin and as the test user kit-view (`--role reader`) OK on both.
RSS from the System Analyzer a few minutes after the start: X7 37.6 MB, X3 35.9 MB. X7 in SERVICE without a running PLC program: "PLC variables not found" (expected there); X3 (OPERATING): the PLC variables are read (Mode ModeAB, Velocity 5 rpm); no writes, recipes or cam builder on the device; X3 CPU 6.6 % of one core idle (5.6-5.8 % before).
Not done this round: configuration save/load, reboot, writes by the test users kit-operate / kit-configure.

## Not tested yet

* **0.3.2** (24): configuration save / load, reboot, the test users kit-operate / kit-configure.
* **0.3.0** (2026-12-09: kit.js / kit.css of template 0.10.0, Start / Pause in the axis' head row): `check.sh` and
  `ui_check` locally (fake PLC); clean amd64 + arm64 snaps installed on the **X7** and the **X3** 2026-12-10: state, heartbeat, settings kept, log clean, `ui_check --device` (admin) OK on both. X3 with the user's PLC project: values
  read (ModeAB, 5 rpm, gear ratio 2), both charts draw (position 0, axes at rest), zoom / Start / Pause / pencil in one
  row; the X7 (no PLC program) shows the same row and an empty chart. RSS 37.2 / 36.0 MB (X3: 6.2 % CPU with the PLC
  reads). Not tested on a device: the axes moving (no Start of motion), a drag zoom on live data.
* 0.2.1's fix of issue 18 at a real Data Layer restart (unit test only: the 0.2.1 installs restarted none).
* A medium pulled out while the recipes are written; a second medium (SD card and USB stick at once).
* amd64 on a PLC: the X7 has no PLC program - 0.2.0 amd64 there (2026-12-01): install, USB stick `/media/sda1` chosen
  at the first use, recipes / CSV / refusals of Capture and Apply (17 of 17 checks), `ui_check.py --device x7` OK,
  37.5 MB RSS, 0.8 % CPU; findings 18 and 19.
* On the X3: other modes written to the PLC, ModeFlexProfile written to the real PLC (the real cam builder 2.2.1 was
  opened in the dialog through the unhidden button, issue 2), Reset with
  powered axes, a stopped PLC program, the page by a person through the ctrlX menu (only `ui_check --device`).
* 0.1.1's log lines at a real Data Layer restart: unit tests only (issue 8). The update to 0.1.1 and two state
  switches did not restart the X3's Data Layer; a first install or a reboot would (the first restarted the PLC
  program too).
* Touch: the momentary Reset with a finger (pointer capture, no context menu on a long press) - only the mouse and
  the keyboard in headless Chromium.
* Firefox / Safari; the ctrlX reverse proxy; the home screen widget inside the ctrlX UI.

## Diagnostics

```bash
tools/ctrlx.py --device x3 dl-browse plc/app/Application/sym/PLC_PRG/Master/Diag
tools/ctrlx.py --device x3 dl-read plc/app/Application/sym/PLC_PRG/Slave/Par/GearRatio   # {"type": "int32", ...}
tools/ctrlx.py --device x3 api GET "/automation/api/v2/nodes/plc/app/Application/sym/PLC_PRG/Master/Diag/Position?type=metadata"
tools/ctrlx.py --device x3 api GET /ctrlx-simple-hmi/api/v1/hmi?points=0   # the app's view of both axes
tools/ctrlx.py --device x3 dl-read ctrlx-system-analyzer/apps/summary     # CPU / RAM per app (System Analyzer)
tools/ctrlx.py --device x3 logs --snap ctrlx-simple-hmi --limit 80         # the restart lines of issue 8
tools/ctrlx.py --device x3 ssh 'date -u; timedatectl'                       # device clock (issue 9)
tools/ctrlx.py --device x3 test-users grant ctrlx-simple-hmi              # the test users' scopes (done 2026-11-16)
```
