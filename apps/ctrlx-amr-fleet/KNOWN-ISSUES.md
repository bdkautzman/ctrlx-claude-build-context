# Known issues and caveats - ctrlx-amr-fleet

Working document: everything that does not work as expected, works only with a workaround, is a caveat for users
or maintainers, or was not tested, with the evidence, what was tried and what is still open. Keep it current: add
new findings, mark fixed ones (don't delete them - the history helps the next analysis), and date every entry.
Generic lessons also go to `docs/ctrlx/gotchas.md` (numbers in brackets).

Written 2026-11-04, after the fact, from the app's README and CHANGELOG, the gotchas, the kit `README.md`,
`apps/README.md` and the development notes of the sessions. Nothing was re-measured or re-checked on a device for
this document. **"Not recorded" means the records don't say** - it may have been done or not.

## Test setup

| What | Facts as recorded |
|---|---|
| **ctrlX COREvirtual** | x86, 4 cores, on a Windows PC, ctrlX OS 4.6 |
| **Real ctrlX CORE** | ARM, rexroth-arch01. The tables in the README say "2 cores": it has 4, apps get 2 of them [#73] |
| **Build VM** | emulated CPU [#47], headless Chromium without GPU: browser numbers only compare versions and AMR counts, they say nothing about a PC [#60] |
| **Who writes the AMRs** | no real PLC or fleet manager so far: the app's simulation, or the build VM through REST (`PUT /automation/api/v2/bulk?type=write`, up to 500 per request) |
| **Maps** | `HMI_Map.txt` (bundled, 10.4 x 17.8 m if the units are mm, 520 x 890 cells, 17,015 points); a generated 103 x 177 m map (`scripts/make_large_map.py`, 5153 x 8853 cells, 184k points; `Warehouse_Map.txt` on both devices); `Large_Warehouse_Map.txt` 208 x 356 m at 40 mm (5191 x 8893 cells, 477k points, 8.7 MB) |

Last recorded state of the devices. The state today was not checked.

| Device | App | Settings | Recorded |
|---|---|---|---|
| COREvirtual | 0.6.0 (amd64, installed 2026-11-11) | unchanged by the update: `Large_Warehouse_Map.txt`, `fleet.input` = `amr-fields`, simulation with 4 AMRs. Test users kit-view / kit-operate / kit-configure have the app's three scopes | 2026-11-11 |
| Real CORE X3 (arm64) | **1.2.0** (arm64 snap, 2026-11-15 ~18:30 CST, over 1.1.0, settings kept) - before: 1.1.0 (arm64 snap, 2026-11-14 ~00:30 CST, over 1.0.0); before that: 1.0.0 (from `ctrlx-amr-fleet_1.0.0.app`, over 0.6.0 2026-11-12; 0.6.0 installed fresh earlier that day - the X3 had none of the apps any more; 0.5.0 was on the COREvirtual only: the user's choice) | unchanged by the update (`settings.json` byte-identical): `HMI_Map.txt`, `fleet.input` = `fleet-json`, simulation off. `Warehouse_Map.txt` in the app data. `fleet/amrs` = `{"amrs": []}` (runtime, from the role test) | 2026-11-12 |
| Real CORE X7 (amd64) | **1.2.0** (amd64 snap, 2026-11-15 ~18:28 CST, over 1.1.0, settings kept) - before: 1.1.0 (amd64 snap, 2026-11-14 ~00:15 CST, over 1.0.0); before that: 1.0.0 (from the same `.app`, first install 2026-11-12) | defaults: `HMI_Map.txt`, `fleet-json`, simulation off. Test users created 2026-11-12 (user's request) with the app's three scopes. `fleet/amrs` = `{"amrs": []}` (runtime) | 2026-11-12 |

Versions on devices: 0.1.0, 0.2.0, 0.2.1 on the COREvirtual; 0.2.2, 0.2.3/0.2.4, 0.3.0, 0.4.0 on both; 0.5.0 on the
COREvirtual, 0.6.0 on the COREvirtual and the X3, 1.0.0 (`.app`) on the X3 and the X7, 1.1.0 (snaps) on the X7 and the X3 - the same snaps are in
`ctrlx-amr-fleet_1.1.0.app` (installed content compared with them 2026-11-14: equal; not installed from the file), 1.2.0
(snaps) on the X7 and the X3 2026-11-15 - found `access.anonymousView` on on the X7 (not by a test) and off on the X3,
left so.
1.1.0 left `access.anonymousView` off on both (the tests switched it on and back). **0.2.5 and 0.3.1 went to no device as such** (recorded as "built, not installed" and "built; devices
still run 0.3.0"): their changes reached the devices with the next installed version.

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | Map units (mm), fleet JSON format and rotation convention chosen without a real PLC or fleet manager | **open** (not confirmed by the user) | settings `map.unitsPerMeter`, `fleet.rotationUnit`; input modes |
| 2 | No test with a real PLC writing the nodes | **open** | tested through REST from the build VM only |
| 3 | 0.5.0 and the 208 x 356 m map are not measured on a real CORE | **open** | CORE left on 0.4.0 (user's choice, 2026-11-02) |
| 4 | Node per value: 200 AMRs at 5 updates/s not reachable on a CORE (~0.24 ms per node write) | caveat (measured) | one JSON node for big fleets; up to ~1000 node writes/s; write slow values on change |
| 5 | 200 AMRs in the browser: few frames per second, measured only in the emulated VM | **open** (no PC measurement) | 0.3.1 fixed the list's share |
| 6 | RSS 62-63 MB on the CORE after a big map (0.2.4) | fixed in 0.2.5 (measured with 0.3.0) | chunked parser, levels from bytes |
| 7 | `read(limit + 1)` counted as the full 64 MB limit | fixed in 0.2.5 | `fstat` size check first |
| 8 | Big map blocked the settings save (5.0 s on the CORE), first tile of a level ~1 s | fixed in 0.2.3 | background load, levels built ahead |
| 9 | Simulation stretched its period: 200 AMRs reached 3.6 of 5 updates/s on the CORE | fixed in 0.2.3 | fixed 200 ms rhythm |
| 10 | Locked view slightly slower with the cached map layer | fixed in 0.2.4 | layer used only when the view stands still |
| 11 | AMR list rewrote every tile with each update (since 0.1) | fixed in 0.3.1 (measured locally only) | writes only changes, `content-visibility` |
| 12 | "0.3.0 is slower than 0.2.4" in the browser | false alarm, VM noise [#60] | A/B in alternating rounds |
| 13 | Simulation: AMRs deadlocked in narrow free space | fixed in 0.2.1 | - |
| 14 | Simulation used a small enclosed pocket on maps whose walls are the border | fixed in 0.2.2 | - |
| 15 | Simulation: headings grew without bound | fixed in 0.1.1 | wrapped to -180..180 |
| 16 | Simulation grid kept 15 MB for the 208 x 356 m map | fixed in 0.5.0 [#92] | byte and int arrays |
| 17 | A write rejected in `on_write` still changed the node value | fixed in template 0.1.5 [#50] | `on_write` runs before storing |
| 18 | Widget replaced all rows every 2 s | fixed in 0.2.1 [#57] | rows rebuilt only on visible change |
| 19 | A rejected upload: the client saw a reset instead of the answer | fixed in 0.5.0 [#91] | `_drain` reads the rest of the body |
| 20 | `PUT /settings` replaces all settings; missing keys get the defaults | caveat, template behaviour [#89] | `GET`, change the copy, `PUT` everything |
| 21 | A real oversized test body to a writable route can get stored (`/amr-list`) | caveat for testers [#91] | use a header-only probe |
| 22 | While the simulation runs it overwrites external writes | by design | switch it off when a PLC writes |
| 23 | Limits (AMRs, map size, path points) | by design | see below |
| 24 | `settings/active` follows the ctrlX user's Data Layer permissions, not the app's scopes | caveat [#55] | - |
| 25 | The 208 x 356 m map and its generator are not in the repo | maintenance caveat | copy in `.dev/maps/` (git-ignored) |
| 26 | Parts of the README performance section predate later versions | documentation caveat | see below |
| 27 | Not tested yet (list below) | open | - |
| 28 | Web API `GET /values` reports `fleet/amrs` as writable (`canWrite`) for operate also in the per-AMR modes, where a write is rejected | caveat (0.6.0, seen on the COREvirtual) | the write answers 400 "read-only in input mode ..."; nothing changes |
| 29 | Opened through an IXON web view (or a bookmark): "Session expired or no token - please reopen this app from the ctrlX menu" | fixed in 1.1.0 (tested on the X7 and X3 from the LAN; through a real IXON web view by the user 2026-11-14) | login screen / anonymous view (README "Remote access") |
| 30 | Anonymous view: everyone who reaches the Core's web server sees map, AMRs and positions without a password | caveat, by design (user's request 2026-11-13) | off by default; configure role only; view routes only |
| 31 | 1.1.0 on a device: identity manager login, proxy and public routes verified on the X7 and X3; the real IXON web view and a user without the app's scopes: OK (the user, 2026-11-14); open: the widget on a real home screen | partly open | see below |
| 32 | First 1.1.0 build: after *Log out* with the anonymous view off the page stayed blank (`<body>` hidden by `applyRole`) | fixed in 1.1.0 before hand-over (X7, 2026-11-13) | kit.js `[data-role]:not(body)` |
| 33 | 1.2.0 (top bar: user button with Log out, "View only" pill, divider; the user's UI note 2026-11-15) on the X7 and X3 2026-11-15: API, browser and ui_check tests OK; open: IXON, 390 px title | partly open | see below |
| 34 | **Memory grew ~64 B with every Data Layer read of one of the app's nodes** (ctrlxdatalayer `VariantRef`, gotchas #127; first found in ctrlx-ads-connector: +4.4 MB/h with WebIQ reading one node) | fixed in 1.2.1 (`frees_request` of template 0.9.0), see 34 | - |
| 35 | Version 1.3.1 on the X7 + X3 (2026-12-11) | smoke test OK on both | see 35 |
| 36 | A page closed or reloaded while it loads: `BrokenPipeError` / `ConnectionResetError` tracebacks in the Logbook, one per request still on its way (harmless; found in ctrlx-barcode-reader, gotchas #139) | fixed in 1.3.2 (2026-12-23; on the X7 + X3 since then) | the template's `ClientGone`; also for a map upload that breaks off; tests in `tests/test_web_and_nodes.py`, which fail with the old web server |
| 37 | The web server let only 5 connections wait (Python's default): with many requests at once, the reverse proxy answered HTTP 502 (gotchas #102; found by reading the code, then reproduced on both devices) | fixed in 1.3.3 (2026-12-23; on the X7 + X3 since then) | 64 may wait. On the devices, 10 x 50 requests at once through the reverse proxy: HTTP 502 for 216 of 500 (X7) and 137 of 500 (X3) before, 0 on both now. Build VM, 20 bursts of 50 connections to the Unix socket: 350 of 1000 refused before, 0 now; test `test_many_connections_at_once_are_not_refused`, which fails with the old web server |
| 38 | Version 1.3.3 on the X7 + X3 (2026-12-23) | smoke test OK on both | clean snaps on the **X7** and the **X3** (both OPERATING before and after): `running`, heartbeat, settings kept, `ui_check --device` as admin and kit-view OK, 60 requests aborted through the reverse proxy: no error in the Logbook, the next answer complete. RSS a few minutes after the start: X7 39.6 MB, X3 47.7 MB |

## Details

### 1. Choices made without the user or a real PLC

Made at the start (2026-10-22) and not confirmed since. The kit `README.md` still lists them: "confirm when one is
connected". They decide whether the PLC side can write to the node without changes.

| Choice | What the app assumes | Where to change it |
|---|---|---|
| Map units | mm, `map.unitsPerMeter` 1000: `HMI_Map.txt` is then 10.4 x 17.8 m with 20 mm cells. Could also be cm | setting |
| Fleet JSON | `{"amrs":[{"id","x","y","rotation"}]}`, optional name/state/battery/info. The user's PLC or fleet manager may already use another format | code; 0.4.0 added per-AMR nodes (user's request) |
| Rotation | counter-clockwise from +x, degrees | `fleet.rotationUnit` for radians; the direction is fixed |
| Lock | heading-up by default: the map turns, the AMR appears stationary | toggle in the UI |

On 2026-10-23 the user looked at 0.1.0 in the browser: "things look good". That covers the view, not these points.

### 2. No real PLC write

All write tests come from the build VM through REST bulk. #90: "whole device 31 % of 2 cores" includes the REST
server. A PLC writes over IPC without it; the app's own cost stays. README: number nodes take any number type (a
PLC's REAL or INT). That was not tried with a PLC.

### 3. 0.5.0 on the real CORE

Measured on the COREvirtual only (2026-11-02): upload through the reverse proxy 7.3 s from the build VM, load
0.65-0.7 s, tile levels 0.4-0.5 s, simulation grid (433 x 742 cells) 0.4 s later, app memory after a start 60.6 MB
(peak 62.7 MB), against 52.4 MB with the 103 x 177 m map.

For scale, not a measurement: parsing a 184k-line map took 5.0 s on the CORE against 0.8 s on the COREvirtual (0.2.2,
~6x, #58). On the CORE the 103 x 177 m map needed 55-58 MB (0.3.0). What the larger map needs there, and how close it
comes to the 75 MB target, is not known.

### 4. Cost of a node write [#88, #90]

Measured 2026-11-01 with 0.4.0: the build VM writes a moving fleet through REST bulk 5 times per second, simulation
off. App CPU in % of one core on the **real CORE** (COREvirtual table: README, "Input modes"):

| | 10 AMRs | 50 AMRs | 200 AMRs |
|---|---|---|---|
| whole fleet as JSON (5 writes/s) | 1.1 % | 2.5 % | 7.2 % |
| JSON per AMR (5 writes/s per AMR) | 2.6 % | 9.2 % | 31.6 %, reached 4.5 of 5 updates/s |
| node per value (25 writes/s per AMR) | 6.6 % | 29.2 % | 50.8 %, reached 2.1 of 5 updates/s |

~0.24 ms per node write on the CORE, ~0.05 ms on the COREvirtual. The app's own Python is ~0.03 ms of it (build VM
benchmark), the rest is the `ctrlxdatalayer` callback path (ctypes, Variant). The README says ~0.25 ms in one place
and ~0.24 ms in another; the measured figure is 0.24. Memory stayed flat (CORE 36-37 MB, COREvirtual 55-57 MB), with
no failed or rejected writes. On the COREvirtual, node per value at 200 AMRs reached 4349 writes/s (4.35 of 5
updates/s). Rule of thumb for a CORE: up to ~1000 node writes per second (e.g. 50 AMRs x 4 values x 5/s), beyond that
one JSON node.

Internally one wildcard provider node serves `fleet/amr/**` instead of 1400 registrations (200 AMRs x 7 values). The
app also registers `<path>` itself; whether `/**` alone covers `<path>` was not tested [#88].

### 5. Browser at 200 AMRs

All browser numbers come from headless Chromium in the emulated build VM. With 0.3.1 the A/B test (2026-10-24, one
local app, 200 simulated AMRs, medians of 3 rounds) gave:

| Page | Overview fps | Locked fps | Layout ms/s (overview / locked) | Style ms/s |
|---|---|---|---|---|
| 0.2.4 | 2.9 | 2.3 | 193 / 136 | 34 / 30 |
| 0.3.0 | 2.7 | 2.2 | 178 / 127 | 34 / 31 |
| 0.3.1 | 3.2 | 3.0 | 18 / 18 | 5 / 10 |

What is left is drawing 200 AMRs with labels (JavaScript ~350 ms/s, a bit more since AMRs keep their full shape) and
software rasterizing without a GPU. The README expects a PC browser to have "far more room"; that was not measured.
Locked fps depend on whether the followed AMR moves (a parked one reuses the map layer: one run had 14 fps).

### 6-7. Memory after a big map [#59] (fixed in 0.2.5)

0.2.4 on the real CORE (2026-10-24): 62-63 MB instead of 49-51 MB, peak 82 MB, after the faster map parser of 0.2.3.
Python keeps the memory of millions of short-lived small objects for reuse, so RSS does not go back down. Fix: parse
in 256 KB chunks (parser peak 7 MB instead of 39 MB), derive each tile level from the bitmap bytes of the level below
(peak 2 MB instead of 23 MB, 2.3 s instead of 5.0 s for all 7 levels in the build VM), check the size with `fstat`.
The CHANGELOG says `read(limit + 1)` "allocated the full 64 MB limit up front"; #59 adds that tracemalloc shows the full
limit although on Linux only the bytes read become resident.

Measured on the real CORE with 0.3.0, the same day: 55-58 MB during the big-map test, peak 60 MB, 37 MB after a start
with the bundled map, big map ready after 4.9 s (0.2.4: 6.8 s). The result stays above 0.2.2's 49-51 MB, which also
had no path history.

### 8-10. Performance work on 0.2.3 and 0.2.4

Test 2026-10-23: 103 x 177 m map, 10-200 AMRs, both devices. Results before/after (0.2.2 → 0.2.4) are in the README's
performance table, for example on the CORE: settings save with the big map 5.0 s → 0.11 s, first tile of a level
0.9-1.2 s → 0.07 s, updates/s at 200 AMRs 3.63 → 4.81. Device differences [#58]: parsing ~6x, CPU for the same
simulation load ~5x (25 % vs 5 % of a core) slower on the CORE; the build VM another ~6x slower than the CORE.

0.2.3 redrew and copied the map layer every frame while locked, slightly slower than before (measured); 0.2.4 draws
straight onto the canvas while the view moves.

### 11-12. The AMR list and the false alarm [#60]

0.3.0 on the CORE test gave 2.5-2.7 fps in the overview at 200 AMRs against 4.1 for 0.2.4 the day before. The heavier
list was suspected. The A/B test showed the VM's speed had changed and 0.3.0 was **not** worse. The same page gave 4.1
fps one day and 2.5 the next; a locked view gave 1.0 / 2.4 / 14 fps depending on whether the AMR moved. The test also
found the real cost: the list rewrote all tiles with every update since 0.1, which 0.3.1 fixed.

The 0.3.1 fix was measured locally only. No browser measurement on a device is recorded since 0.3.0.

### 13-16. Simulation

* **Deadlock** (seen on the COREvirtual with the bundled map, 0.2.0, all 4 AMRs stuck): after replanning around a
  blocking AMR they went back to their own cell centre first, often towards the blocker, and stayed "blocked" for
  minutes. The open-room test with larger steps did not show it; regression test on the bundled map at the real 200 ms
  step (0.2.1).
* **Enclosed pocket**: with doors in the outer wall the simulation used a small enclosed area, e.g. inside a rack pair.
  A region may now touch the map edge with up to 5 % of its cells (0.2.2).
* **Headings** grew without bound, e.g. -495 (0.1.1).
* **Grid memory** [#92]: 103 x 177 m map 3.9 → 0.3 MB kept (peak 5.5 → 0.4 MB); 208 x 356 m map 15.2 → 1.0 MB (peak 23.9
  → 1.7 MB). Measured with tracemalloc in the build VM (0.5.0).

The simulation is for demos and tests. The numbers "with a real PLC expect ~5 % of a CORE core at 200 AMRs" in the
README are an estimate from the split of the work (78 % simulation, 17 % reading the JSON, 5 % `/fleet`). The later
REST measurement (table in 4) gave 7.2 %.

### 17-19. Fixed in the write and upload paths

* **Rejected write** [#50]: found while building 0.1.0 (a read returned the invalid JSON). Template 0.1.5 runs `on_write`
  before storing; a rejected write answers `DL_INVALID_VALUE` and keeps the old value.
* **Widget churn** [#57]: a widget replacing its rows every poll made Playwright's `locator.wait_for` time out; rows are
  rebuilt only when something visible changed (0.2.1).
* **Upload** [#91] (COREvirtual, 2026-11-02): when the app answered early (409 exists, 400 name) without reading the
  body, `http.server` closed the socket and the client saw a reset or `EOF occurred in violation of protocol`.
  A header-only probe got `100 Continue` up to 100 MB, so there is no small proxy body limit.

### 20-21. Traps when testing [#89, #91]

* A UI test cleanup that sent `{"fleet": {"input": "fleet-json"}}` switched the simulation off (its default), and a
  later step waited 90 s for AMRs. The web UI always sends the whole form.
* While probing the upload limits, a real oversized test body went to `/amr-list`: a body of `#` characters is a valid,
  **empty** list, and it was stored. Which device and how it was restored is not recorded.

### 22-23. Behaviour and limits (README)

* The simulation overwrites external writes while it runs; switching it off clears the fleet once.
* Fleet: max. 1000 AMRs, 1 MiB per write. Simulation: up to 200 AMRs. AMR list: at most 1000 ids.
* An invalid fleet JSON is rejected as a whole. An AMR missing from the next write disappears.
* Values are in memory only: after an app restart the fleet is empty until the next write. Switching the input mode
  starts with an empty fleet.
* Map: limit 100 million cells, upload at most 64 MB. Largest loaded so far: 46 million cells, 8.7 MB.
* Paths: at most 200,000 points for all AMRs together; with many AMRs the paths get shorter.
* Labels without room are left out (the list still has them).
* The maps in the app data are saved and loaded with ctrlX configurations.

### 24. Read-only users [#55]

An app that hides settings from `.r` users must also close `/settings/meta` and `/values` (which contains
`settings/active`) and give the page its data through its own endpoint (`/view-config`). The Data Layer node
`settings/active` follows the ctrlX user's Data Layer permissions.

### 25. Test maps

`scripts/make_large_map.py` generates the 103 x 177 m map. The generator of the 208 x 356 m map was a scratchpad script
(the user's choice) and is **not in the repo**. A copy of the map is in `apps/ctrlx-amr-fleet/.dev/maps/`, which is
git-ignored, so a clone of the repo does not have it. It was also uploaded to the COREvirtual.

### 26. README sections that predate later versions

* The table line "0.2.5 lowers the load peaks, not re-measured": it was re-measured with 0.3.0 (see 6-7).
* "Locked onto an AMR at 200 AMRs ... each rewriting all 200 rows of the AMR list (not yet measured separately)": 0.3.1
  measured and fixed that (see 11).
* The tables' "real ctrlX CORE (ARM, 2 cores)": 2 cores for apps, 4 in total [#73].

### 28. `canWrite` of `fleet/amrs` in the per-AMR modes (2026-11-11, 0.6.0, COREvirtual)

`GET /values` sets `canWrite` from the node's static `writable` flag and the user's role. `fleet/amrs` is writable
in `fleet-json` only; in `amr-json` / `amr-fields` `amr_inputs.py` rejects the write. Seen with the test users on
the COREvirtual (`fleet.input` = `amr-fields`): kit-view gets 403 "Missing permission: operate", kit-operate gets
400 "fleet/amrs is read-only in input mode amr-fields - write fleet/amr/<id>"; the fleet stays as it was. The page
has no value editor, so only API users see the flag. Open: let `canWrite` follow the input mode (not asked for).

### 29-31. Remote access through IXON (2026-11-13, 1.1.0)

**Problem (diagnosed by the user with Claude chat, 2026-11-13):** from the ctrlX menu the app works; opened through an
IXON portal web view link it showed "Session expired or no token - please reopen this app from the ctrlX menu". The
forwarding is fine: the app's only token source was the URL (`/ctrlx-amr-fleet/?token=${bearertoken}`, filled in by the
ctrlX UI, moved into `sessionStorage` by `kit.js`). The IXON link opens `https://<core>/ctrlx-amr-fleet/` - no token, and
`sessionStorage` is per site and tab, so nothing was kept either. Static files loaded (unrestricted), the first API call
to the restricted `/ctrlx-amr-fleet/api/...` got 401 from the reverse proxy, and `kit.js` showed the banner. [#121]

**Fix (1.1.0, the user's design):** setting `access.anonymousView` + public read-only routes below `/public/v1`; the page
takes the ctrlX UI's `idm_token` as a third token source, shows the anonymous view or a login screen, logs in at the
identity manager of the same site, and shows the login again on a 401. Details: README "Remote access", CHANGELOG 1.1.0.

**Tested (2026-11-13, build VM, no device):** `tests/test_public_access.py` (13 tests: off → 404 for every route and
method, also with a forged admin token; on → the GET routes without a token, the same answers as the view role on
`/api/v1`; writes, settings, values, maps, AMR list, app data → 404; a forged admin token stays view; toggling works
without a restart; `/api/v1` still 401 without a token; the dev login). `ui_check.py --role reader`: login screen, wrong
password, a user without the app's scopes, login, a 401 bringing the login back, the anonymous view (only `/public/v1`
requests), the login offered there, log in / log out, the setting switched off while viewing - screenshots looked at.
The identity manager was simulated in the browser (`page.route`), with the request and answer format of
`reference/rest-api/identitymanager.v2.10.0.openapi.json` and `tools/ctrlx.py`.

**On the devices (2026-11-13/14, X7 amd64 and X3 arm64, ctrlX OS 4.6, from the build VM over the LAN):**
* *Probe with 1.0.0 still installed* (read-only, logged out): `POST /identity-manager/api/v2/auth/token` - good login
  201 `{"access_token", "token_type"}`, token `exp - iat` = 28800 s on both, `maxSessionsPerUser` 100; **a wrong password
  or unknown user: 400 `"dynamicDescription": "Invalid credentials"`, not 401** - the first 1.1.0 code would have said
  "Login refused: Invalid credentials"; fixed in `kit.js` before the build (the dev stand-in and the UI scenario now
  answer the same way). `restricted` matches path segments (`/apix`, `/apiv1` not restricted); the proxy does not
  normalize `.`/`..` (`/./api/...`, `/public/../api/...` reach the app unchecked - the app routes them to 404; new unit
  test `test_dot_segments_never_reach_the_api`). Forged token on `/api`: 401 from the proxy. [#121]
* *API test with 1.1.0* (throwaway script, 61-62 checks per device, all OK on both; settings restored): off -> every
  `/public/v1` GET 404 (also with a forged admin token), `/api` without token 401; on -> the GET routes 200 without a
  token, `/status` view / anonymous / no user, a forged and the real admin token on `/public/v1` stay view; PUT/POST/
  settings/values/maps/AMR list/app data below `/public/v1` with a forged admin token 404; the dot-segment paths with a
  forged admin token never reach the API; kit-view / kit-operate / kit-configure log in at the identity manager and get
  their role on `/api/v1` and view on `/public/v1`; switched off -> 404 at once.
* *Browser test with 1.1.0* (headless Chromium, the page opened without a token like an IXON web view, the real identity
  manager; 16 checks per device, all OK on both, no page errors; screenshots looked at): login screen; wrong password
  -> "Wrong user name or password"; kit-view -> View only, no password in storage, Log out ends the identity manager
  session (its token refused afterwards); admin -> settings; a token in sessionStorage like the menu link (kit-operate)
  and that session ended on the device -> the next status poll shows the login with "Session expired"; kit-configure;
  anonymous view (only `/public/v1` requests), the login offered there, log in / log out, switched off while viewing ->
  the login screen.
* *Found by it (32)*: the first 1.1.0 build left the page blank after Log out with the setting off - `kit.js`
  `applyRole()` hid every `[data-role]` element the role may not see, `<body>` has `data-role` too, and only Log out
  sets the role back to none. Locally the anonymous fallback hid it (a role comes back at once). Fixed, rebuilt, the
  local UI scenario now logs out with the setting off as well.
* `ui_check.py --device x7` and `--device x3` (the menu link's `?token=`) as admin and kit-view / kit-operate /
  kit-configure: all OK. Logs clean; RSS X7 39.1 MB, X3 37.6 MB (HMI_Map, no AMRs; 1.0.0: 38.6 / 36.8).
* The X3's first install attempt failed at the tool's login ("timed out") - the second went through; nothing changed.

**Done by the user (2026-11-14):** the real IXON web view (their setup) - OK; a user without any of the app's view
permissions on a device - "This user has no permission ..." as expected.

**Open (31):**
* the home screen widget on a real home screen (code unchanged since 1.0.0);
* a login token is an identity manager session: Log out ends the one the login screen started, but a tab closed
  without logging out leaves it until it expires (8 h; `maxSessionsPerUser` 100 [#110]).

### 33. 1.2.0 on the devices (2026-11-15, X7 amd64 and X3 arm64)

Clean snaps installed over 1.1.0 with `ctrlx.py install --service` (~30 s each); settings before and after: equal. The
throwaway scripts of the 1.1.0 test, adapted to the user button (Log out in its account dialog):
* *API test* (61 checks per device, all OK on both; settings restored): as for 1.1.0 - the server side is unchanged.
* *Browser test* (headless Chromium, the page opened without a token, the real identity manager; 23 checks per device,
  22 OK on both, no page errors; screenshots looked at): login screen, wrong password; kit-view -> "View only" pill, no
  Log out in the help menu, user button "Logged in as kit-view", account dialog (who, "not change anything"), Log out
  -> the login screen without Cancel or user button, the identity manager session ended; admin -> Settings, no role
  pill, account dialog; a menu-link token ended on the device -> "Session expired"; kit-configure; anonymous view ->
  "View only" pill, user button "Log in", the divider, only `/public/v1` requests, the user button at 390 px, the login
  offered with Cancel, log in / Log out back to the anonymous view, switched off while viewing -> the login screen.
  The one failure was the script's: it expected the anonymous view's button order for admin too, where Settings sits
  between the divider and light/dark (`topbar-sep, btn-settings, btn-theme, btn-user, menu-wrap` - as designed).
* `ui_check.py --device x7` and `--device x3` as admin and kit-view / kit-operate / kit-configure: all OK; screenshots
  looked at (divider, user button, help menu without Log out). RSS X7 38.7 MB (VmRSS), X3 37.4 MB (System Analyzer;
  HMI_Map; 1.1.0: 39.1 / 37.6).
* **Seen, open**: anonymous view at 390 px - the title shrinks to the brand mark and an "A" (the "View only" and fleet
  pills, the divider and three buttons take the row). The same in the local run of the user's UI check (kit.css, so
  likely every app); cosmetic.
* The X3's clock is ~11.5 h behind (`date -u` there 12:55 while the build VM had ~00:30 UTC the next day): its log
  times are off. A device setting - not changed.

### Other gotchas from this app

* **Widget login** [#53, #57]: not in the SDK docs. The ctrlX UI (rexroth-deviceadmin 4.6) keeps the token in
  `sessionStorage["idm_token"]`. Verified on a real home screen of the COREvirtual with 0.2.0.
* **UI tests** [#51, #54]: the first QuickJS harness was replaced by headless Chromium in 0.1.1. With a second page use
  another tab, not `page.set_content()`: the old page's timers keep running.

### 34. Memory growth with every Data Layer read (fixed in 1.2.1, 2026-12-01)

Every read of one of the app's Data Layer nodes leaked ~64-72 B of native memory: `ctrlxdatalayer` 3.5.0 / 3.6.0
`ProviderNode` wraps a callback's request data in `VariantRef(c_data)`; a read has none, so a new native variant
is created that nothing deletes (gotchas #127; found in ctrlx-ads-connector 0.2.0 on the X7 2026-11-25: +4.4 MB/h
while WebIQ read one node about 10 times a second). The app only grows while a Data Layer client reads its nodes
(an HMI, WebIQ, a PLC, the REST API) - its own web page uses the app's web API, not the Data Layer. Fix in 1.2.1:
`frees_request()` from template 0.9.0 closes the request data after every create / read / write (unit test
`test_request_data_freed`: the fake `ctrlxdatalayer` hands over `VariantRef` like the real one and counts the
unfreed ones; it fails without the fix). Writes through the fix: unit tests; on a device only the template's
(X7 + COREvirtual, 2026-12-01).

Measured 2026-12-01 with clean builds: 2500 REST reads of `ctrlx-amr-fleet/status/heartbeat` (6 threads, 30-60 reads/s)
unless noted, the app's RssAnon over SSH before / after, 60 s without reads before and after as a control
for the app's own growth (a throwaway script; the commands below). Status API, Data Layer connection and the
Logbook (no error lines) checked with each new version.

| Device | Version | RssAnon during the reads | B/read |
|---|---|---|---|
| X7 | 1.2.0 | +192 kB (+40 kB in the idle minute before) | 79 gross |
| X7 | 1.2.1 | +4 kB, idle 0 | 1.6 |
| COREvirtual | 1.2.1 | +0 kB, idle 0 | 0 |
| COREvirtual | 1.2.1, `fleet/amr/AMR-01/x` (input `amr-fields`, 4 AMRs: the `fleet/amr/**` node) | +0 kB, idle 0 | 0 |
| X3 | 1.2.1 | +0 kB, idle 0 | 0 |

```bash
../../tools/ctrlx.py --device x7 ssh 'grep RssAnon /proc/$(systemctl show -p MainPID --value snap.ctrlx-amr-fleet.service.service)/status'
../../tools/ctrlx.py --device x7 dl-read ctrlx-amr-fleet/status/heartbeat      # one read; repeat a few thousand times
```

### 35. Version 1.3.1 on the devices (2026-12-11)

Clean amd64 + arm64 snaps (built in the VirtualBox build VM, gotchas #134; snap check 0 errors), installed with
`tools/ctrlx.py install --service` on the **X7** (amd64, SERVICE before and after) and the **X3** (arm64, OPERATING
before and after): state `running`, heartbeat increasing, `settings.json` in app data, Logbook without errors,
`snap services` active, `ui_check.py --device` as admin and as the test user kit-view (`--role reader`) OK on both.
RSS from the System Analyzer a few minutes after the start: X7 39.4 MB, X3 52.9 MB. No fleet data written, no map performance run.
Not done this round: configuration save/load, reboot, writes by the test users kit-operate / kit-configure.

## Not tested yet

* **1.3.3** (38): configuration save / load, reboot, the test users kit-operate / kit-configure.
* **1.3.0** (2026-12-09, kit.js / kit.css of template 0.10.0: connection-lost dialog, no Data Layer pill,
  `Kit.confirm`): `check.sh` and `ui_check` admin + `--role reader` locally; clean amd64 + arm64 snaps installed on the **X7** and the **X3** 2026-12-10: state, heartbeat, settings kept, log clean, `ui_check --device` (admin) OK on both
  (RSS 38.9 / 52.1 MB). The dialog at a real network loss (cable, VPN) is not seen yet. The FOSS list in these snaps still names ctrlx-fbs 2.5.1 (shipped: 2.7.0, gotchas #118); fixed with the next version (user, 2026-12-10).
* **1.2.0** (2026-11-15, kit.js / kit.css of template 0.8.0: the user button with Log out, the "View only" pill, the
  top bar divider): `check.sh`, `ui_check` admin + `--role reader` (login, account dialog, anonymous view, 390 px)
  locally and the user's look through the dev proxy; on the X7 and X3 since 2026-11-15 (33) - not through IXON (the
  server side is 1.1.0's, which the user tested through IXON).
* **A real PLC or fleet manager** writing any of the nodes, incl. the per-AMR nodes and PLC number types (REST only).
* **0.5.0 on the real CORE**: map drop-down, upload through the reverse proxy, the 208 x 356 m map (load, tiles, RSS,
  simulation). Bigger than recorded: nothing near the 64 MB upload limit or 100 million cells.
* **More than 200 AMRs**, up to the 1000 the app accepts.
* **A browser on a PC or an HMI**: every recorded fps number comes from the emulated VM; `--narrow` runs locally only.
* **0.3.1's list change on a device**: included since 0.4.0, no device measurement recorded.
* **`ui_check --device` on 0.4.0 and 0.5.0**: not recorded (last recorded before 0.6.0: 0.3.0 on the COREvirtual). For
  0.5.0 the map upload with the button through the reverse proxy is recorded. **0.6.0: done on the COREvirtual**
  2026-11-11 as admin and as kit-view / kit-operate / kit-configure (all OK, screenshots looked at).
* **0.6.0 on the real CORE (arm64)**: done on the X3 2026-11-12 with the app data of 2026-11-05 (`HMI_Map.txt`, simulation
  off, no AMRs): Data Layer and log clean, 36.7 MB; roles through the API as on the COREvirtual (settings, AMR list, maps
  403 for view and operate; `fleet/amrs` `canWrite` for operate and configure); `ui_check --device x3` as admin and the
  three test users OK. The 208 x 356 m map and the load tests were not repeated on the X3.
* **1.0.0 (`.app`, both architectures in one file) on the X7 (amd64) and the X3 (arm64)**: done 2026-11-12. The same
  `ctrlx-amr-fleet_1.0.0.app` (17.8 MB, unsigned) installed with `tools/ctrlx.py install --service` on both (X7 87 s, X3
  117 s; previous states SETUP / OPERATING restored); each installed its own snap (`uname -m` x86_64 / aarch64, `snap info`
  1.0.0). Service active, no errors in the log, heartbeat counting, `/status` version 1.0.0. Roles through the API with
  admin and kit-view / kit-operate / kit-configure on both: settings, settings/meta, maps, AMR list 403 for view and
  operate, 200 for configure; `PUT /values/fleet/amrs` 403 for view, 200 for operate and configure (a write of the
  empty string answers 400 "not valid JSON" - expected). `ui_check --device x7` and `--device x3` as admin and the three
  test users: all OK, screenshots looked at. RSS with `HMI_Map.txt` and no AMRs: X7 38.6 MB (`/proc` over SSH - no
  System Analyzer there), X3 36.8 MB (System Analyzer). Not on the COREvirtual; no map upload, simulation or load test.
* **The home screen widget on a real home screen**: `ui_check --device` (COREvirtual 0.6.0, X3 0.6.0) shows the widget's
  test page only.
* **Read-only user on a device**: done with 0.6.0 on the COREvirtual and the X3 (kit-view: no Settings, settings/maps/AMR-list
  API 403).
* **Long runs** (hours/days): memory growth, the path history at its 200,000-point cap.
* **Save/load of a ctrlX configuration** with the AMR list and large map files (size, time): not recorded.
* **Wildcard node**: whether `/**` alone covers the parent address [#88].
* ~~**1.1.0 through IXON** and with a user without the app's scopes on a device (issue 31)~~ - done by the user
  2026-11-14 (both OK). Done on the X7 and X3 before: login screen against the real identity manager, anonymous view,
  reverse proxy and `/public/v1`, menu link, roles.

## Diagnostics

Run from the app folder. `perf_test.py` changes settings on the device and restores them at the end, and it leaves the
uploaded map in the app data. Ask first.

```bash
python3 scripts/perf_test.py --device x3 --map MAP.txt [--counts 10,25,50,100,200] [--browser 10,50,200] [--out perf.json]
python3 scripts/perf_test.py --device x3 --inputs fleet-json,amr-json,amr-fields [--input-counts 10,50,200] [--rate 5]
python3 scripts/make_large_map.py OUT.txt [--seed 7] [--preview PREFIX]        # the 103 x 177 m map
~/.cache/ctrlx-kit/uivenv/bin/python scripts/browser_ab.py --map BIG.txt --amrs 200 --www 0.2.4=<dir>/www --www new=www [--rounds 3]
python3 ../../tools/ui_check.py . --narrow
python3 ../../tools/ui_check.py . --role reader
python3 ../../tools/ui_check.py . --device
```

`browser_ab.py` serves each page version in turns and reads CDP `Performance.getMetrics`: compare `LayoutDuration`,
`RecalcStyleDuration`, `ScriptDuration`, not only fps [#60]. An older page: `unsquashfs -d <dir> ctrlx-amr-fleet_0.2.4_amd64.snap www`.

From the kit root:

```bash
tools/ctrlx.py --device x3 ssh 'systemctl show -p MainPID --value snap.ctrlx-amr-fleet.service.service'   # then /proc/<pid>/stat fields 14+15, VmRSS, VmHWM [#58, #59]
tools/ctrlx.py dl-write ctrlx-amr-fleet/fleet/amrs '"[{\"id\":\"A1\",\"x\":1000,\"y\":30000,\"rotation\":90}]"' --type string   # mode fleet-json, simulation off
tools/ctrlx.py dl-read ctrlx-amr-fleet/fleet/last-error
tools/ctrlx.py dl-read ctrlx-amr-fleet/fleet/rejected
tools/ctrlx.py dl-read ctrlx-amr-fleet/map/info
tools/ctrlx.py api GET /ctrlx-amr-fleet/api/v1/map
curl -sk --noproxy '*' -w ' %{http_code}\n' https://<core>/ctrlx-amr-fleet/public/v1/status   # 404 = anonymous view off
```

Measuring notes: `tracemalloc` slows allocation-heavy code ~5-20x, so time without it [#59, #92]. `f.read(limit)` shows up
in tracemalloc as the full limit [#59]. Upload limits: only a header-only probe (`Content-Length` + `Expect: 100-continue`, no
body) [#91]. Change settings from a tool with `GET /settings`, change the copy, `PUT` the whole object [#89].
