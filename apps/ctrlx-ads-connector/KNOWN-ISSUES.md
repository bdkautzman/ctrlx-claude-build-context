# Known issues and caveats - ctrlx-ads-connector

Working document (kit rule, CLAUDE.md "Definition of done"): everything that does not work as expected, works only
with a workaround, is a caveat for users or maintainers, or was not tested yet - with the evidence (device, versions,
measurements, error texts), what was tried and what is still open, so a later analysis can start from here.

* Add an entry as soon as you find something; date it (YYYY-MM-DD) and name the device/setup.
* Fixed or obsolete entries stay: mark them (e.g. "fixed in 0.1.2") instead of deleting them.
* Generic lessons (ctrlX OS, snapcraft, the kit) also go to `docs/ctrlx/gotchas.md` - reference their numbers here.
* Keep "Not tested yet" honest: list what was only tested locally / in unit tests, not on a device.
* "Diagnostics": the commands and snippets that produced the findings, so they can be repeated.

## Test setup

* Controller for connection tests: Beckhoff **CX-39A650** (192.168.1.187), AMS Net ID `5.57.166.80.1.1`, **TwinCAT 3.1.4024
  on Windows CE 7.0** (build 2882), 32-bit (pointers 4 bytes). PLC project (started by the user 2026-11-23): device
  info "Plc30 App" 3.1.1967, 15 symbols / 54 data types (`tests/fixtures/`). **Rules (user, 2026-11-23): no changes on
  this controller; only `POU_Counter.bTest` and `POU_Counter.sTest` may be written.**
* ctrlX COREs: X3 (arm64, 192.168.1.7), X7 (amd64, 192.168.1.5), ctrlX OS 4.6; test users kit-view / kit-operate /
  kit-configure exist on both. The COREvirtual was not available.
* pyads 3.6.0 (wheels `py3-none-manylinux_2_28` x86_64 / aarch64 with Beckhoff's AdsLib), Python 3.12.
* Build VM: App Build Environment behind VirtualBox NAT (10.0.2.15; to the LAN with the Windows host's IP).

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | ADS from the build VM goes out with the Windows host's IP: answered without a route, notifications of the host's XAE arrive | caveat (gotchas #115) | test from a CORE; from the VM only short read-only checks |
| 2 | The CX was in CONFIG mode at first: no PLC runtime (port 851: ADS 0x6) | by design (shown as "PLC not running") | start a PLC project (user did, 2026-11-23) |
| 3 | **Add route** | **works** (user, X7 and X3 → CX, 2026-11-24) | - |
| 4 | The CX needs a route per CORE: X7 without one got "Connection reset by peer" + 0x745 | by design (TwinCAT); error text names the route since the 2nd 0.1.0 build | Add route, or TwinCAT's route dialog |
| 5 | One PLC runtime per controller entry (one entry per AMS Net ID) | limitation | second runtime: not possible yet (see 5) |
| 6 | Not as Data Layer nodes: pointers, references, interfaces, bit-addressed symbols; bit members read-only | limitation | map the members / a copy in the PLC |
| 7 | Values are polled (sum reads), no ADS notifications | by design (v0.1) | poll interval per controller |
| 8 | A Data Layer write waits for the PLC (3 ADS requests, each up to `ads.timeoutMs`) in a Data Layer thread | caveat | short `ads.timeoutMs`; whether other Data Layer requests of the app wait meanwhile: not measured |
| 9 | Local AMS Net ID back to empty needs an app restart | caveat | restart the app |
| 10 | TwinCAT 2, TwinCAT/BSD, 64-bit TwinCAT, Secure ADS (TLS, port 8016) not tested / not supported | open | - |
| 11 | DATE / DT / TOD / TIME shown as raw numbers (s / ms) in the browser | caveat | - |
| 12 | AdsLib wrote "Info: connection closed by remote" to the Logbook at every reconnect (every 10 s while a route was missing, X7) | fixed in the 2nd 0.1.0 build: AdsLib's log level follows the app's (INFO -> AdsLib warnings + errors), retries every 30 s after 6 failures | - |
| 13 | Data Layer writes into the real CX from a CORE | **works** (X7, 2026-11-24, with the user's OK: bTest, sTest; restored) | - |
| 14 | Read speed: the fastest poll interval is 20 ms (settings limit); every node of a controller is read in one ADS sum read per cycle | **measured** (0.1.1, X7 + X3, 2026-11-25): 20 ms holds on both, also with 98 nodes; see "Read speed" | slower interval / fewer nodes on an X3 with many nodes; every PLC value (10 ms task) only with ADS notifications or a buffer in the PLC (not in v0.1) |
| 15 | PLC browser: a struct / array / namespace whose members were nodes showed "Not in the Data Layer" and "Add its N values" (adding failed: address already used) | fixed (2026-11-25, found while working through the user's UI notes): its details list the nodes below it, with "Remove", no "Add" | - |
| 16 | Data Layer folder of the PLC variables renamed `plc/` -> `connections/` | changed in 0.2.0 (user's choice 2026-11-25); device results of 0.1.x below name the old addresses | clients of the old addresses: use `connections/...` |
| 17 | **Memory grew 4.4 MB/h** (X7, 0.2.0, 2026-11-25) while WebIQ polled `connections/.../iCounter`: every Data Layer read of an app node leaked ~70 B of native memory (ctrlxdatalayer `VariantRef`) | fixed in 0.2.1 (`frees_request`, gotchas #127); see 17 | - |
| 18 | PLC browser: right after "Add to Data Layer", a quick click / "Go to" on another variable showed the added variable's details again (a struct: its N addresses) - for a moment, or for good | fixed (Unreleased, 2026-12-11; made `ui_check` fail in about half the runs) | - |
| 19 | Version 0.3.1 on the X7 + X3 (2026-12-11) | smoke test OK on both | see 19 |
| 20 | A page closed or reloaded while it loads: `BrokenPipeError` / `ConnectionResetError` tracebacks in the Logbook, one per request still on its way (harmless; found in ctrlx-barcode-reader, gotchas #139) | fixed in 0.3.2 (2026-12-23; on the X7 + X3 since then) | the template's `ClientGone`; tests in `tests/test_web_and_nodes.py`, which fail with the old web server |
| 21 | Version 0.3.2 on the X7 + X3 (2026-12-23) | smoke test OK on both | clean snaps on the **X7** and the **X3** (both OPERATING before and after): `running`, heartbeat, settings kept, `ui_check --device` as admin and kit-view OK, 60 requests aborted through the reverse proxy: no error in the Logbook, the next answer complete. RSS a few minutes after the start: X7 37.7 MB, X3 29.5 MB |

## Details

### 1. ADS from the build VM (2026-11-23)

Raw read-only probes and pyads from the VM (10.0.2.15) to the CX: TCP 48898 connects, ReadState / ReadDeviceInfo on
ports 10000 and 851 are answered for the source Net ID `10.0.2.15.1.1` although no route names it. While pyads was
connected AdsLib logged `Warning: No dispatcher found for notification` (4x): notifications of another ADS client on
the Windows host (TwinCAT XAE online view) came over this connection. Consequences: "works from the VM" says nothing
about the routes a CORE needs (4), and tests from the VM can disturb an XAE session. Gotchas #115.

What ran from the VM against the CX (all read-only except the allowed `sTest`): UDP server info; ReadState /
ReadDeviceInfo; symbol upload (19 ms); sum read of 4 variables + the symbol version: 8.8 ms; `sTest` written through a
handle ("ctrlX ADS test") and restored to `''` (2026-11-24 00:06 UTC); an invalid index offset -> ADS 0x703 mapped.

### 2. CONFIG mode

Before the user started the PLC project: system port 10000 state 15 (CONFIG), ports 851-854, 801, 811 ADS 0x6. The app
shows the tile "connected", TwinCAT state CONFIG, PLC "not running" and the error line; the nodes report
`RESOURCE_UNAVAILABLE` (unit test `test_plc_runtime_gone`). Gotchas #117.

### 3. Add route (user's request 2026-11-23: include it, the user tests it)

`POST /controllers/<name>/route` sends pyads' `adsAddRouteToPLC` (UDP 48899, TwinCAT's add-route request) with the
CORE's AMS Net ID, its IP toward the controller and the route name; True = added, False = user/password refused.
Not sent to any controller by the developer (no changes allowed on the CX). To test (the user): a controller without
a route for the CORE -> tile shows the route data and an error -> "Add route" with an administrator of the
controller -> the controller's route list (XAE / CE) has the new route -> the tile connects. Also to check: a wrong
password (expected: "The controller refused the user or password"), TwinCAT 3.1.4024+ with "Secure ADS" settings.
Caveat: like TwinCAT XAE's own request, it sends user and password **unencrypted** over UDP - use it only in the
machine network, or add the route on the controller instead.

### 3/4. Routes from the COREs (X7, 2026-11-24)

0.1.0 (1st build) on the X7: "Find" (UDP) answered from the X7 (5.57.166.80.1.1, CX-39A650, TwinCAT 3.1.4024); the TCP
connection opened, then the CX reset it (AdsLib: `Error: read frame failed with error: Connection reset by peer`,
`Info: connection closed by remote`) and every request timed out (0x745) - no route for `192.168.1.5.1.1` at
192.168.1.5. The user then used the app's **Add route** on the X7 (Logbook: `Add route on CX-39A650 (192.168.1.187) for
192.168.1.5.1.1 / 192.168.1.5 by boschrexroth: added`): connected, 15 symbols in 3 ms. The second 0.1.0 build names
the missing route in the error ("no ADS answer (timeout) - probably no route on the controller for AMS Net ID ... at
...") and keeps AdsLib's info lines out of the Logbook (12). X3: not reachable on 2026-11-24 (192.168.1.7:443 timed out).

### 5. One runtime per entry

pyads' `Connection.close()` deletes the route of its Net ID for all connections (gotchas #116); the app keeps one
route + AMS port per entry and refuses two entries with the same AMS Net ID (settings validator). Two entries with an
empty Net ID for the same controller are not caught: they would share AdsLib's route - avoid it.

### 17. Memory growth with a Data Layer reader (X7, 2026-11-25)

Found by the user: the System Analyzer on the X7 showed the app growing (`analysis/growing`: 4.389 MB/h, fit 1.0);
anon 18.6 -> 39.6 MB, RSS 39.0 -> 60.0 MB in 5 h of 0.2.0 (controller CX-39A650, 3 nodes, 100 ms). The user's WebIQ
app polls `connections/CX-39A650/POU_Counter/iCounter` (about 10 reads/s, estimated from the growth).

| Test (2026-11-25) | Result |
|---|---|
| X7, app as installed, 100 ms | +4.38 MB/h |
| X7, controller disabled (reads answer an error before any value) | flat (40.219 -> 40.227 MB in 7 min) |
| X7, 20 ms | +4.51 MB/h (= not per poll cycle) |
| X7, the app's ControllerManager + real pyads at 20 ms in a separate process, no Data Layer (12 000 cycles) | +136 KB once, then flat |
| build VM: pyads/AdsLib against `pyads.testserver`, 20 000 sum reads | 0 KB |
| build VM: the app with the fake PLC, no Data Layer, 6 min | flat |
| X7: the app with tracemalloc (service stopped, `snap run --shell`) | Python heap flat -> native memory |
| X7: 3000 REST reads each of `status/heartbeat` and `connections/.../iCounter` | ~100 B/read, both (incl. WebIQ's share) |
| build VM: local broker + provider + client (`System("").start(True)`), ctrlxdatalayer 3.5.0, libcomm_datalayer 3.5.2 | 66 B/read with any answer (value, error, no metadata); 1 B/read: client reads of a broker node, a provider node in C or with ctypes directly; **3 B/read with `frees_request`** |

Cause: `ctrlxdatalayer.provider_node.ProviderNode` wraps the request data as `VariantRef(c_data)`; c_data is NULL for a
read, so `Variant.__init__` creates a native variant (`DLR_variantCreate`) that `VariantRef` never deletes. Fix (also in
the template): `frees_request()` closes the request data after on_create / on_read / on_write. Unit tests: the fake
`ctrlxdatalayer` hands over `VariantRef` like the real one and counts unfreed ones (`test_request_data_freed`).
**0.2.1 on the devices (2026-11-25, clean builds):** X7: 3000 REST reads of `connections/.../iCounter` +0 KB
(`status/heartbeat` +44 KB = 15 B/read, the first reads after the install); then 12 min at 100 ms with WebIQ reading:
anon 16.625 -> 16.625 MB, **0.00 MB/h** (0.2.0: +4.4 MB/h), CPU 0.44 %. X3: iCounter 4 B/read, heartbeat 0 B/read in a
second run (34 B/read in the first, right after the install). That WebIQ still read during the 12 min was not
checked separately - the REST reads above are the direct evidence.
Data Layer subscriptions on the X7 did not include the app's nodes (WebIQ reads directly); the provider's packet counter
`datalayer/statistics/provider/<id>/packets/backend-in/read` showed only 5 reads - it does not count these reads.

### 18. Stale details after "Add to Data Layer" (build VM, 2026-12-11)

Found as a flaky `python3 tools/ui_check.py apps/ctrlx-ads-connector` in the App Build Environment (about every second
run; the same with the kit.js before and after gotchas #133): `Locator.wait_for: Error: strict mode violation:
locator("#detail .btn-copy-addr") resolved to 3 elements`, in `tests/ui_scenario.py` right after the scenario adds the
struct `MAIN.fbCounter` (3 values, address `counter`) and at once goes to `MAIN.fbCounter.nCount`.

Cause (`www/browse.js`): `submitAddNode` closes the dialog, then reloads the node list (`loadMapped`) and re-selects the
added variable to show its new Data Layer section. The page is usable again as soon as the dialog closes, so "Go to"
(or a row click) can start before that re-select. `select()` only dropped answers whose path was no longer `selected`,
and "Go to" sets `selected` only at its end (after its own `/symbol` request and opening the parents). So the struct's
re-select rendered its 3 addresses - one of them `.../counter/nCount`, which is why the scenario's address wait passed
and the copy-button wait then saw 3 - until the nCount details came. If the re-select started after "Go to"'s
`select()`, the struct's details stayed for good (not seen in the runs, but possible). Remove from the Data Layer had
the same pattern.
Probe (scratch change of the scenario: the detail name and the number of copy buttons every 50 ms for 2 s after Enter),
5 runs: 3x `fbCounter, 3 buttons` -> `nCount, 1 button`; 2x only `nCount`.

Fix: a navigation counter (`navSeq`): select, deselect and "Go to" count it up; a `select()` shows its answer only
when no newer navigation started meanwhile; "Go to" stops (no more parents opened, no select) when a click came
meanwhile; after Add / Remove the variable is re-selected only when the user did not go elsewhere. The scenario
waits for the nCount details by their exact name before it checks the address and the copy button, and checks
after `wait_ready()` that they are still shown with one copy button.
Verified: 5 `ui_check` runs in a row `UI CHECK: OK` (build VM, 2026-12-11). Not on a device yet (the race depends on
the answer times; the reverse proxy makes them longer, not shorter).

## Device results

* **X7 (amd64), 0.1.0 2nd build, 2026-11-24**: install with `--service`, settings kept; Data Layer provider 9 + 2
  registrations; pyads/AdsLib load in the snap. Against the CX (after Add route): nodes `POU_Counter/iCounter` (int16,
  read-only), `bTest` (bool8) and `sTest` (string) added through the API; REST reads of
  `ctrlx-ads-connector/plc/CX-39A650/POU_Counter/*` return the PLC types and live values (iCounter counting). Browser API:
  `POU_Counter` tree with values and DL marks, `pou_counter.stest` -> `POU_Counter.sTest` (STRING(80), 81 bytes),
  `TwinCAT_SystemInfoVarList._TaskInfo[1]` decoded (`Untitled1_PlcTask`, CycleTime 100000 = 10 ms). RAM 36.5 MB RSS /
  16.6 MB anon, 8 threads, ~0.3 % of one core with 1 controller and 3 nodes at 100 ms (`/proc` over SSH; no System
  Analyzer on the X7).
  **Data Layer writes into the CX** (user's OK 2026-11-24, only `bTest` / `sTest`): REST `dl-write` of `bTest` true
  (bool8) and `sTest` "ctrlX via Data Layer" (string) -> the PLC holds both (read back through the app); refused before
  the PLC: int16 into `bTest` -> `DL_TYPE_MISMATCH`, a write to the read-only node `iCounter` -> `DL_PERMISSION_DENIED`,
  81 characters into `sTest` (STRING(80)) -> `DL_INVALID_VALUE` (Logbook: "longer than STRING(80) (81 of 80 bytes)");
  restored to FALSE and `''`.
* **X3 (arm64), 0.1.0 2nd build, 2026-11-24**: install with `--service`; Data Layer provider 11 registrations, pyads /
  AdsLib (aarch64) load; the CX resets the connection (no route yet): error "no ADS answer (timeout) - probably no route
  on the controller for AMS Net ID 192.168.1.7.1.1 at 192.168.1.7". System Analyzer: 35.4 MB RSS / 16.4 MB anon / 24.2 MB
  PSS, 7 threads, 0.0 % CPU (while retrying every 30 s).

* **X3 (arm64) against the CX, 0.1.0 2nd build** (after the user's Add route on the X3, 2026-11-24; Logbook: `Add route on CX-39A650 ... for
  192.168.1.7.1.1 / 192.168.1.7 by boschrexroth: added`): connected (TwinCAT RUN, PLC RUN "Plc30 App"); nodes
  `iCounter` / `bTest` / `sTest` read through REST with the PLC types; `_TaskInfo[1]` decoded; Data Layer writes of
  `bTest` / `sTest` reached the PLC, int16 into `bTest` -> `DL_TYPE_MISMATCH`; restored to FALSE / `''`. System
  Analyzer while polling 3 nodes at 100 ms: 36.3 MB RSS / 17.3 MB anon, 1.2 % of one core, 8 threads.
  `ui_check --device x3` as admin: OK.

Roles on the devices (2026-11-24): `ui_check.py --device x7|x3 --role reader|operator|writer` as kit-view /
kit-operate / kit-configure (password = user name since 2026-11-24): all OK through the reverse proxy (X7 connected to
the CX, X3 without route - the scenario allows the browser's 503 for a controller that isn't connected).

* **Read speed, 0.1.1, 2026-11-25** (X7 amd64 and X3 arm64 against the CX, TwinCAT 3.1.4024, PLC task 10 ms
  (`_TaskInfo[1].CycleTime` = 100000 x 100 ns); the other CORE kept reading 3 nodes every 100 ms meanwhile). Per point:
  poll interval set through `PUT /controllers/CX-39A650`, 12 s settling, 60 s measured. App CPU from
  `/proc/<pid>/stat` over SSH (same method on both devices; the X7 has no System Analyzer), the rest from the new
  `stats` of `/api/v1/controllers` (period and read time over the last 10 s, totals as differences). "3 nodes" =
  `POU_Counter` iCounter / bTest / sTest; "98 nodes" = those plus all of `TwinCAT_SystemInfoVarList` and
  `Global_Version` (53 + 42 values: task info counters, library versions; ~38 / ~193 value changes per s). Settings
  restored afterwards (3 nodes, 100 ms; checked).

  | Device | Nodes | Interval | Reads/s | Real period avg / max | Read time avg / max | Overruns | App CPU (one core) |
  |---|---|---|---|---|---|---|---|
  | X7 | 3 | 1000 ms | 1.0 | 1000.1 / 1000.1 ms | 1.0 / 1.2 ms | 0 | 0.06 % |
  | X7 | 3 | 100 ms | 10.0 | 100.1 / 100.1 ms | 0.45 / 1.0 ms | 0 | 0.18 % |
  | X7 | 3 | 50 ms | 20.0 | 50.1 / 50.2 ms | 0.43 / 1.1 ms | 0 | 0.28 % |
  | X7 | 3 | 20 ms | 50.0 | 20.1 / 20.1 ms | 0.38 / 1.0 ms | 0 | 0.56 % |
  | X7 | 98 | 100 ms | 10.0 | 100.1 / 100.2 ms | 0.75 / 1.3 ms | 0 | 0.32 % |
  | X7 | 98 | 20 ms | 49.5 | 20.1 / 20.9 ms | 0.65 / 1.2 ms | 0 | 1.25 % |
  | X3 | 3 | 1000 ms | 1.0 | 1000.3 / 1001.1 ms | 2.9 / 8.1 ms | 0 | 0.26 % |
  | X3 | 3 | 100 ms | 9.9 | 100.4 / 113.8 ms | 1.8 / 11.7 ms | 0 | 1.18 % |
  | X3 | 3 | 50 ms | 19.9 | 50.3 / 56.1 ms | 1.9 / 20.8 ms | 0 | 2.18 % |
  | X3 | 3 | 20 ms | 49.2 | 20.3 / 26.0 ms | 1.5 / 15.4 ms | 0 | 4.74 % |
  | X3 | 98 | 100 ms | 10.0 | 100.4 / 103.5 ms | 3.9 / 19.1 ms | 0 | 2.75 % |
  | X3 | 98 | 20 ms | 49.6 | 20.4 / 26.8 ms | 3.6 / 19.4 ms | 8 of ~3000 (0.3 %) | 12.2 % |

  - **20 ms works on both.** The X7 stays at 20.1 ms with a read time of 0.4-0.7 ms (sum read over the network +
    decoding); the X3 needs 1.5-4 ms per read and shows scheduling jitter (single reads up to ~20 ms, period up to
    27 ms). Only the X3 with 98 nodes at 20 ms had overruns (8 reads in 60 s took longer than 20 ms), the average rate
    still 49.6/s.
  - CPU grows about linearly with reads per second and with the number of values that change: X3 12 % of one core
    at 50 reads/s with ~190 changes/s (decoding + Data Layer node updates in Python); the X7 needs ~1/10 of that.
    RAM does not change (X7 37.1-37.7 MB, X3 35.2-35.9 MB RSS; +0.6 MB for 95 more nodes).
  - At 20 ms with the 10 ms PLC task every read sees a new iCounter value (50 changes/s) - and every second PLC
    value is not seen: polling samples, it can't deliver every PLC cycle. (iCounter counts 0 ... ~1000 and starts
    again, ~100 per s - so it can't be used to count lost values.)
  - What happens when the interval is too short: the loop does not queue reads; a cycle that takes longer than the
    interval is followed by the next one at once (counted as an overrun), so the real rate drops to 1 / read time and
    the app's CPU rises (one thread; worst case one core). Values stay correct. The settings minimum (20 ms) is well
    above the read times measured; below 10 ms (the PLC task) no new values would come.
  - Not measured: write latency of Data Layer writes while polling at 20 ms (see 8); several controllers at 20 ms;
    the CX's own load (no access to its CPU figures; ADS reads only).

* **0.2.0 (clean builds), 2026-11-25, X7 (amd64) and X3 (arm64)**: installed with `--service`, settings of 0.1.1 kept
  (nodes now at `ctrlx-ads-connector/connections/CX-39A650/POU_Counter/...`, the old `plc/...` address answers
  `DL_INVALID_ADDRESS`); Data Layer provider connected, 11 registrations. REST reads of `iCounter` / `bTest` / `sTest`
  with the PLC types; Data Layer writes of `bTest` TRUE and `sTest` "ctrlX 0.2.0" reached the PLC (polled back), restored
  to FALSE / `''` on both. `ui_check --device x3` and `--device x7` as admin: OK (browser title: the name only). RAM: X3
  35.97 MB RSS / 17.1 MB anon, 1.4 % CPU (System Analyzer); X7 38.4 MB RSS / 17.5 MB anon (`/proc`). The builds
  contain `ctrlx-fbs` 2.7.0 (released that day; 0.1.x had 2.5.1, gotchas #118). On the X3 the first write attempt
  timed out at the token request (`identity-manager ... timed out`), the X3 answered ping; the same writes a few
  minutes later worked. Cause: the user's corporate VPN on the host (also the first failed amd64 build; gotchas #119).

### 19. Version 0.3.1 on the devices (2026-12-11)

Clean amd64 + arm64 snaps (built in the VirtualBox build VM, gotchas #134; snap check 0 errors), installed with
`tools/ctrlx.py install --service` on the **X7** (amd64, SERVICE before and after) and the **X3** (arm64, OPERATING
before and after): state `running`, heartbeat increasing, `settings.json` in app data, Logbook without errors,
`snap services` active, `ui_check.py --device` as admin and as the test user kit-view (`--role reader`) OK on both.
RSS from the System Analyzer a few minutes after the start: X7 37.4 MB, X3 35.6 MB. The TwinCAT controller CX-39A650 (192.168.1.187) was offline on both (no answer on UDP 48899): the ADS connection, the PLC browser against a real PLC and Data Layer writes into it are not tested with 0.3.1.
Not done this round: configuration save/load, reboot, writes by the test users kit-operate / kit-configure.

## Not tested yet

* **0.3.2** (21): configuration save / load, reboot, the test users kit-operate / kit-configure.
* **0.3.0** (2026-12-09: kit 0.10.0 - connection-lost dialog, no Data Layer pill, `Kit.confirm`; login screen and
  anonymous view `/public/v1`): unit tests (`tests/test_login.py`) and `ui_check` admin + `--role reader` locally;
  clean amd64 + arm64 snaps installed on the **X7** and the **X3** 2026-12-10: state, heartbeat, settings kept, log clean, `ui_check --device` (admin) OK on both, also
  `--role reader` on the X7 (kit-view); through the reverse proxy with the anonymous view off, `/public/v1/status` and
  `/public/v1/controllers` answer 404. Still open: the anonymous view switched on, on a device (`/public/v1` is
  unrestricted there), IXON, the connection dialog at a real network loss (cable, VPN). The FOSS list in these snaps still names ctrlx-fbs 2.5.1 (shipped: 2.7.0, gotchas #118); fixed with the next version (user, 2026-12-10).
* The widget in the ctrlX home screen, sidebar entry (the user clicks through).
* Writes on the real CX through the app (only `bTest` / `sTest` allowed); the struct / array / enum / WSTRING / 64-bit
  paths were tested against the fake PLC only (`src/app/dev_fake_plc.py`, unit tests + UI check).
* The parser against large projects (10k+ symbols), 64-bit TwinCAT (8-byte pointers), libraries with namespaces,
  `ARRAY [..] OF ARRAY`, unions, properties; TwinCAT 3.1.4026 (UTF-8 comments).
* Online change / download on a real PLC (symbol version change: unit tests with the fake only).

## Diagnostics

```bash
# UDP server info of a controller (read-only, no route needed) - what "Find" does
python3 - <<'PY'
import socket, struct
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(3)
s.sendto(struct.pack("<III6sHI", 0x71146603, 0, 1, bytes([1] * 6), 10000, 0), ("192.168.1.187", 48899))
print(s.recvfrom(2048)[0].hex())
PY
# the app's link against a controller from the build VM (read-only; mind #1)
PYTHONPATH=src:.dev/pylib python3 -c "from app import ads_link; l = ads_link.AdsLink('192.168.1.187', '5.57.166.80.1.1', 1000); l.open(); print(l.read_state(10000), l.read_state(851), l.read_device_info(851)); l.close()"
# on a device
../../tools/ctrlx.py --device x7 api GET /ctrlx-ads-connector/api/v1/controllers
../../tools/ctrlx.py --device x7 dl-read ctrlx-ads-connector/controllers/summary
../../tools/ctrlx.py --device x7 logs --snap ctrlx-ads-connector
# read speed: real period / read time (last 10 s) and totals (cycles, overruns, valueChanges) per controller
../../tools/ctrlx.py --device x3 api GET /ctrlx-ads-connector/api/v1/controllers | python3 -c 'import json,sys; [print(c["name"], c["pollIntervalMs"], c["stats"]) for c in json.load(sys.stdin)]'
# app CPU: two samples of utime + stime (ticks, CLK_TCK per s) over SSH
../../tools/ctrlx.py --device x3 ssh 'pid=$(systemctl show -p MainPID --value snap.ctrlx-ads-connector.service.service); cut -d" " -f14,15 /proc/$pid/stat; getconf CLK_TCK'
# memory: growth per hour of every app (System Analyzer, gotchas #72) and the app's RssAnon
../../tools/ctrlx.py --device x7 dl-read ctrlx-system-analyzer/analysis/growing
../../tools/ctrlx.py --device x7 ssh 'grep RssAnon /proc/$(systemctl show -p MainPID --value snap.ctrlx-ads-connector.service.service)/status'
# who subscribes to what (a Data Layer reader of the app's nodes; direct reads are not listed)
../../tools/ctrlx.py --device x7 dl-browse datalayer/subscriptions/clients
```
