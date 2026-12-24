# Known issues and caveats - ctrlx-core-connector

Working document: everything that does not work as expected, works only with a workaround, is a caveat for users
or maintainers, or was not tested, with the evidence, what was tried and what is still open. Keep it current: add
new findings, mark fixed ones (don't delete them - the history helps the next analysis), and date every entry.
Generic lessons also go to `docs/ctrlx/gotchas.md` (numbers in brackets).

Written 2026-11-04, after the fact, from the app's README and CHANGELOG, the gotchas, the kit `README.md`,
`apps/README.md` and the development notes of the sessions. Nothing was re-measured or re-checked on a device for
this document. **"Not recorded" means the records don't say** - it may have been done or not.

## Test setup

| Device | Facts as recorded |
|---|---|
| **ctrlX COREvirtual** | ctrlX WORKS, amd64, ctrlX OS 4.6, KVD (`rexroth-kvd`) 4.6.3. From the LAN through the Windows host's port forwarding: `192.168.1.211:8443` (Data Layer ports 2069/2070 pass unchanged, verified 2026-10-22 [#45]) |
| **Real ctrlX CORE** | 192.168.1.7, arm64, ctrlX OS 4.6.5/4.6.6, KVD 4.6.5. Clock 14 h behind on 2026-10-22 [#45], 7 days behind until the user set it on 2026-10-31 [#77] |
| **The user's ctrlX OS 3.6 core** | 192.168.1.10. No login for it in `devices.toml`, so the kit tools can't reach it directly: seen only through the user's own remote `iot-core` on the COREvirtual and as core "IIoT-Core" in the app on the COREvirtual |
| Data Layer library | recorded as `ctrlx-datalayer` 3.5 client in #79; #78 quotes the 3.6 enum |

History on the devices. Last recorded: 0.3.0 on the COREvirtual since 2026-11-12, the real CORE (X3) 0.3.0 since 2026-11-12.

| Version | Installed and verified | How |
|---|---|---|
| 0.2.0 | 2026-10-31, both, each watching the other | API in both directions, `ui_check --device`; details in the CHANGELOG |
| 0.2.1 | 2026-10-31 ~15:35 CDT, both, clean builds | device test, `ui_check --device` |
| 0.2.2 | 2026-10-31 ~16:55 CDT, both, clean builds | checks through the remote `iot-core` |
| 0.2.3 | 2026-10-31 ~18:15 CDT, both, clean builds | `ui_check --device` (both tutorials) |
| 0.2.4 | 2026-11-01 ~01:15 CDT, both, clean builds | `ui_check --device`, collection details locally and through a remote |

Both cores were offline from ~19:45 CDT on 2026-10-31 until ~01:00 CDT on 2026-11-01 (cause not recorded).
Core Monitor was uninstalled on both on 2026-10-31: on the COREvirtual by the user, on the real CORE on the user's
go-ahead at ~14:45 CDT (SERVICE, uninstall task, back to OPERATING; Core Connector stayed connected).

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | KVD restarts all its nodes (~1 s) on every `nodes.json` change | caveat (KVD behaviour) | one change at a time; plan for the gap |
| 2 | KVD misses a change made during such a restart | worked around | app saves the file once more |
| 3 | KVD exits on a 64-bit initial value it can't convert (all KVD nodes down) | worked around | initial values within ±2^53; app takes a refused entry out |
| 4 | KVD keeps the values of deleted nodes | caveat (KVD behaviour) | write the value after creating the node |
| 5 | Solutions WebDAV ignores `If-Match` | caveat | app serializes its edits, re-reads before a change |
| 6 | Remote stuck at `SEC_INVALID_SESSION` after the other core's clock was set | fixed in 0.2.0 | app recreates the remote, at most every 30 s |
| 7 | Error texts never showed on a device (result names without `DL_`) | fixed in 0.2.0 | names normalized |
| 8 | First start after the install: "Permission denied" on the app data, import at risk | fixed in 0.2.0 | settings import/load retries |
| 9 | ctrlX OS 3.6 core shown "not connected (INVALID_ADDRESS)" | fixed in 0.2.2 | every status value optional |
| 10 | Browser on "This device": remote nodes without type and value | fixed in 0.2.2 | type reference below a remote recognized |
| 11 | Details of a KVD collection failed (HTTP 400 "Expecting value") | fixed in 0.2.4 | empty JSON text = no value |
| 12 | Passwords in plain text in `settings.json` and every saved configuration | by design | never returned by the API or the Data Layer; use users with few rights |
| 13 | Uninstalling an app keeps its app data, incl. plain-text passwords | caveat (ctrlX OS) | delete the folder afterwards |
| 14 | Core Monitor and Core Connector together delete each other's remotes | by design (same prefix) | uninstall Core Monitor |
| 15 | Certificate check off by default | caveat | needed for the default self-signed certificate; a setting per connection |
| 16 | Writes run with the rights of the app / connection user, not of the person in the browser | by design | give the operate and configure scopes sparingly |
| 17 | `run-local.sh` against a device's Data Layer manages that device's `cm-*` remotes | caveat | an empty local list deletes them - don't |
| 18 | A missing node and a remote that is not mounted answer the same | caveat | see 9 |
| 19 | A remote to the device itself failed | **open**, tested once | use a second device; this device is read from the root anyway |
| 20 | Provider glue from before template 0.1.5: `on_write` can't veto | caveat, current state not recorded | see "Maintainer facts" |
| 21 | Two KVD sample values changed on the COREvirtual by mistake | noted, previous value not read | see below |
| 22 | Not tested yet (list below) | open | - |
| 23 | A remote core that drops keeps its last values on the tile | caveat (0.3.0, seen on the COREvirtual) | the "error" mark and "not connected" show it; no time of the last read |
| 24 | Browser texts after the role split: the write hint names "Manage Core Connector", "Editable" shows to users who can't add nodes | **open** (0.3.0) | the hint should name "Operate Core Connector"; nothing is allowed that shouldn't be |
| 25 | Opened without the ctrlX menu (an IXON web view, a bookmark): "Session expired or no token - please reopen this app from the ctrlX menu" | fixed in 0.4.0 (login screen, kit.js of template 0.7.0); tested locally only | log in on the page (README) |
| 26 | Anonymous view (setting `access.anonymousView`, 0.4.0): everyone who reaches the device's web server sees the cores and the Data Layer of this device and of every connected core (read with the logins stored for them) without a password | caveat, by design (the user's choice 2026-11-15: everything a view user sees) | off by default; configure role only; read routes only |
| 27 | **Memory grew ~64 B with every Data Layer read of one of the app's nodes** (ctrlxdatalayer `VariantRef`, gotchas #127; first found in ctrlx-ads-connector: +4.4 MB/h with WebIQ reading one node) | fixed in 0.4.1 (`frees_request` of template 0.9.0), see 27 | - |
| 28 | Version 0.5.1 on the X7 + X3 (2026-12-11) | smoke test OK on both | see 28 |
| 29 | A page closed or reloaded while it loads: `BrokenPipeError` / `ConnectionResetError` tracebacks in the Logbook, one per request still on its way (harmless; found in ctrlx-barcode-reader, gotchas #139) | fixed in 0.5.2 (2026-12-23; on the X7 + X3 since then) | the template's `ClientGone`; tests in `tests/test_web_and_nodes.py`, which fail with the old web server |
| 30 | The web server let only 5 connections wait (Python's default): with many requests at once, the reverse proxy answered HTTP 502 (gotchas #102; found by reading the code, then reproduced on both devices) | fixed in 0.5.3 (2026-12-23; on the X7 + X3 since then) | 64 may wait. On the devices, 10 x 50 requests at once through the reverse proxy: HTTP 502 for 197 of 500 (X7) and 150 of 500 (X3) before, 0 on both now. Build VM, 20 bursts of 50 connections to the Unix socket: 425 of 1000 refused before, 0 now; test `test_many_connections_at_once_are_not_refused`, which fails with the old web server |
| 31 | Version 0.5.3 on the X7 + X3 (2026-12-23) | smoke test OK on both | clean snaps on the **X7** and the **X3** (both OPERATING before and after): `running`, heartbeat, settings kept, `ui_check --device` as admin and kit-view OK, 60 requests aborted through the reverse proxy: no error in the Logbook, the next answer complete. RSS a few minutes after the start: X7 38.5 MB, X3 30.7 MB |

## Details

### 1-4. KVD and its `nodes.json` [#80]

Seen 2026-10-31 on KVD 4.6.3 (COREvirtual) and 4.6.5 (real CORE). KVD watches `<active configuration>/kvd/nodes.json`
and applies a change without a load command, but logs `restarting ... stopped ... running`: for ~1 s **all** its
nodes and its own `kvd/...` root are gone. Measured through the app: add ~1.8-2 s, delete ~1.6-2 s (CHANGELOG 0.2.0).
Other nodes keep their current values (a written 12 stayed 12). What a PLC or other client that reads KVD nodes does
during the gap is not recorded.

* **Missed change**: after 8 deletes in a row on the real CORE the file was clean, but KVD still showed
  `cctest/folder` until the file was saved again (unchanged).
* **KVD exits**: a `uint64` initial value of 2^64-1 (KVD reads numbers as float64):
  `1.8446744073709552e+19 ... value not aUINT64 (DL_FAILED)` → "failed to connect", exit 1, systemd restarts it 10 s
  later (`restart-delay: 10s`) and it exits again while the entry is in the file. All KVD nodes were down ~11 s once
  on the COREvirtual. Larger values can be written once the node exists (a write of 2^64-2 worked, 0.2.0).
* **Early "gone"**: a check "is the node gone?" right after a change hits the restart window and says yes too early.
* **Old values**: KVD keeps the values of deleted nodes in its database (`kvd/value-count` counts them). A node
  created again at the same address starts with its last value, not with the initial value of the new entry.

What the app does: one entry at a time per core, waits until KVD runs again (`kvd` root back) and shows the change,
saves once more if KVD runs but missed it, takes an entry out at once when KVD exited. It only deletes entries that
are in `nodes.json`. The user's own KVD nodes stayed untouched in the 0.2.0 test.

### 5. Solutions WebDAV ignores `If-Match` [#81]

A PUT of `appdata/kvd/nodes.json` with a wrong ETag in `If-Match` still answered 201 and set a new ETag. There is no
optimistic locking: the app serializes its own edits and re-reads the file right before a change. An edit by someone
else between the read and the PUT is not detected.

### 6. Remote stuck after the clock was set [#77] (fixed in 0.2.0)

The real CORE's clock was 7 days behind. The user set it on 2026-10-31 (Logbook "Time settings changed successfully",
16:24:18 UTC). From that second every read through the COREvirtual's remote `cm-real-core` answered
`SEC_INVALID_SESSION` (REST: 401 `DL_SEC_INVALIDSESSION`), still 9 min later. Deleting `devices/remotes/cm-real-core`
and creating it again fixed it at once. The app now recreates a remote on `SEC_INVALID_SESSION`,
`SEC_INVALID_TOKEN_CONTENT` or `SEC_NO_TOKEN`, at most every 30 s. A second clock change after the fix: not recorded.

Note: a CORE that was powered off can come back with a wrong clock (#45, #75; NTP inactive), with remotes still working
in both directions but wrong Logbook timestamps.

### 7. Result names [#78] (fixed in 0.2.0)

REST and the C library say `DL_INVALID_ADDRESS`, `DL_SEC_INVALIDSESSION`. Python's `Result.name` says
`INVALID_ADDRESS`, `SEC_INVALID_SESSION` (and `SEC_NO_TOKEN` is spelled `sec_noSEC_NO_TOKEN_token` in the 3.6 enum).
Core Monitor compared with `"DL_..."`, so "not connected" and "login rejected" never showed on a device.

### 8. First start after the install [#82] (fixed in 0.2.0)

0.2.0 waited for `$SNAP_COMMON/solutions/activeConfiguration` (visible after 12 s), then `os.makedirs` of its own
folder raised `PermissionError` and the process crashed; systemd started it 1 s later and it worked. Here the import
of Core Monitor's settings must not decide "nothing to import" on that error, so `_load_settings` treats `OSError` as
"not ready yet" and tries again. Seen on the real CORE in the 0.2.0 test.

### 9, 18. ctrlX OS 3.6 core without `system/info/...` [#86, #44] (fixed in 0.2.2)

2026-10-31: the user's core 192.168.1.10 showed "not connected (INVALID_ADDRESS)" although its remote worked. Its
`system/info` held only `ledDevice` and `setup-in-progress` (= false), no `hostname`, `uptime`, `architecture`, and
it had no `system/apps`. `framework/metrics/system/*` and `scheduler/admin/state` were there. The app required
`system/info/uptime`. The address format was **not** the cause: the user's plain `tcp://user:pw@ip` remote connected,
and the app's `...?sslport=443&NoCheckCertificate=true` form connected to the same device on 2026-10-22.

Fix: every status value is optional; a core is "connected" when any of the CPU/memory/uptime nodes can be read;
missing ones show "–". A login, connection or session error still ends the poll at the first node. Confirmed: the
core, configured on the COREvirtual as "IIoT-Core", shows connected (recorded 2026-11-01). The tile of such a core has
no OS version: 3.6 versions come from `system/apps` (Device Admin), which this core lacks.

Caveats that remain: a read of a missing node through a remote answers `INVALID_ADDRESS`, the same as a read through a
remote that is not mounted. A failed login and a failed certificate check answer `SEC_UNAUTHORIZED` (tested with a
made-up user on 3.6 and 4.6). #44 saw `system/info/{hostname,architecture,uptime}` on a 3.6 device - don't rely on them.

### 10-11. Fixed browser problems

* **Nodes of a remote on "This device"** showed no type and no value: their type reference is
  `devices/remotes/<name>/types/datalayer/<type>` (#79). Recognized since 0.2.2.
* **`samples/kvd/collection`** (KVD 4.6.5, found on the real CORE): REST answers `""`, `read_json_sync` returns OK with
  an empty string, `json.loads("")` raised → "Cannot read this node" (HTTP 400 "Expecting value"). Fixed in 0.2.4,
  checked on both cores and through a remote [#87]. KVD's node list also holds patterns such as
  `samples/kvd/implicit/**` and `.../*`, which are not addresses; the tutorial's "Show me" skips them.

### 12-13. Passwords and uninstalling [#42, #85]

Passwords are in plain text in `settings.json` (needed for the remote connection) and so in every saved configuration.
They never leave through the web API or Data Layer nodes (`settings/active`, `cores/summary` masked); the Data Layer
shows remote addresses as `tcp://***:***@...`.

Uninstalling keeps the app data. Seen 2026-10-31: Core Monitor's `ctrlx-core-monitor/settings.json` stayed. On the
user's yes it was deleted on **both** cores (WebDAV DELETE, 204), after checking that Core Connector's own settings
were there. #85 holds for every app, so Core Connector's own folder will stay too when it is uninstalled.

### 14. Side by side with Core Monitor

The new snap name installs next to Core Monitor. While both run, each one deletes remotes the other one added (they
share the prefix `cm-`, kept on purpose to take over the remotes; the user's decision 2026-10-31: new name + import,
uninstall the old app afterwards). Done on both devices, see "Test setup".

### 15, 19. Certificates and remotes [#40, #41]

Without `NoCheckCertificate=true` a remote to a core with the default self-signed certificate never comes up. Logbook:
"Data layer remote connection could not be established - Connect error: DL_SEC_UNAUTHORIZED", although the same login
works for REST; the other device logs no login at all. The app's "Skip certificate check" is on by default and also
applies to its HTTPS requests for KVD.

A remote to the device itself (`tcp://...@127.0.0.1`) failed the same way, tested only **without** `NoCheckCertificate`
(2026-10-21). Not re-tested. The app reads this device from the root (`_local`), so it does not need one.

### 16-17. Rights and local runs (README)

Since 0.3.0 writing a value needs the operate scope, KVD changes and connections the configure scope. Writes and KVD
changes run with the rights of the **app** on this device and of each **connection's user** on the
other cores - not with those of the person in the browser. `run-local.sh` against a device's Data Layer manages that
device's `cm-*` remotes from its local settings: an empty list deletes them. The app never touches remotes that don't
start with `cm-`.

### 20. Maintainer facts

* **`on_write` order** [#50]: template 0.1.5 made `on_write` run before storing, so it can veto. #50 says apps created
  earlier (`ctrlx-core-monitor`) keep the old order, fine as long as `on_write` never rejects. Whether Core Connector
  still has the old order is not recorded.
* **Keep** the `cm-` prefix and the id `_local` (user's choices, 2026-10-31).
* **JSON forms of the client** [#79]: `read_json_sync` gives `{"type":"int32","value":77}` for simple types and
  arrays, the plain object for flatbuffers. `write_json_sync` wants the same; a bare `13` → `FAILED` "1: 2: error:
  declaration expected", a wrapper around a flatbuffers object → `FAILED` "unknown field: type".
* **Bulk** [#79], from the build VM through the COREvirtual's remote to the real CORE, 60 nodes: bulk read 55-72 ms, bulk
  metadata 150-160 ms, 60 single `read_json_sync` 1.6-1.8 s. Use responses inside the `with Bulk(...)` block; broker
  limit `maxBulkRequest` 1000.
* **Names**: arrays are `array-of-int16` in the type tree but `arint16` in `nodes.json`, REST and `read_json` [#83].
  Package ids are `snap_<name>`: compare `name`, not the id [#84].
* **Read-only first** [#43]: a wrong-typed write to a read-only node answered `DL_TYPE_MISMATCH`; now
  `DL_PERMISSION_DENIED`.
* **KVD entry schema**: `/snap/rexroth-kvd/current/configs/schemas/node.v1.0.schema.json` on the device [#80].
* **Remote versus shared Data Layer**: `devices/remotes/<name>`, not `datalayer/reverse-connections` [#39].

### 21. KVD sample values on the COREvirtual

On 2026-10-31, while probing, two KVD sample values on the COREvirtual were written by mistake and then restored:
`samples/kvd/variables/variable` was set to 0, its documented initial value. **Its previous value was not read**, so
that it was 0 before is not known. The records don't name the second value.

### 23. Last values of a remote that drops (2026-11-12, 0.3.0, COREvirtual)

Setup: 0.3.0 installed at 14:07 UTC, connections Test-Core (X3, 192.168.1.7) and IIoT-Core (the ctrlX OS 3.6 core,
192.168.1.10); the build VM could not reach 192.168.1.7 (no LAN access that day). `GET /cores`: both read once at
14:09:52 / 14:09:53 UTC, then state `error`, "not connected" (`CLIENT_NOT_CONNECTED`). The tiles kept the values of
that one read (uptime 2d 15h 43m 51s on both screenshots, 5 min apart) under the orange "error" mark. The app keeps
the last values on purpose (`monitor._set_status` only updates the state on an error); the API has `updated`, the tile
doesn't show it. Open: whether the remotes really connected for a moment, and whether the tile should grey out the
old values or show "last read HH:MM".

### 24. Browser texts after the role split (2026-11-12, 0.3.0)

Seen in the `ui_check --device virtual` screenshots and the source:

* `www/browse.js:373`: a user without the operate scope reads "Writing needs the permission “Manage Core Connector”" -
  the scope of that name is gone since 0.3.0; writing needs "Operate Core Connector". The tour step (line 622) is right.
* The **Editable** pill in the browser's top bar shows for every role when the core has KVD (it describes the core, not
  the user). The operator sees it but gets no *Add node*; view the same. Options: show it only with `canConfigure`, or
  a tooltip that says adding needs "Configure Core Connector".

Rights are not affected: the API answered 403 as it should ("Not tested yet" → 0.3.0). A fix changes the UI: user's UI
check, then 0.3.1.

### 27. Memory growth with every Data Layer read (fixed in 0.4.1, 2026-12-01)

Every read of one of the app's Data Layer nodes leaked ~64-72 B of native memory: `ctrlxdatalayer` 3.5.0 / 3.6.0
`ProviderNode` wraps a callback's request data in `VariantRef(c_data)`; a read has none, so a new native variant
is created that nothing deletes (gotchas #127; found in ctrlx-ads-connector 0.2.0 on the X7 2026-11-25: +4.4 MB/h
while WebIQ read one node about 10 times a second). The app only grows while a Data Layer client reads its nodes
(an HMI, WebIQ, a PLC, the REST API) - its own web page uses the app's web API, not the Data Layer. Fix in 0.4.1:
`frees_request()` from template 0.9.0 closes the request data after every create / read / write (unit test
`test_request_data_freed`: the fake `ctrlxdatalayer` hands over `VariantRef` like the real one and counts the
unfreed ones; it fails without the fix). Writes through the fix: unit tests; on a device only the template's
(X7 + COREvirtual, 2026-12-01).

Measured 2026-12-01 with clean builds: 2500 REST reads of `ctrlx-core-connector/status/heartbeat` (6 threads, 30-60 reads/s)
unless noted, the app's RssAnon over SSH before / after, 60 s without reads before and after as a control
for the app's own growth (a throwaway script; the commands below). Status API, Data Layer connection and the
Logbook (no error lines) checked with each new version.

| Device | Version | RssAnon during the reads | B/read |
|---|---|---|---|
| X7 | 0.4.0 | +156 kB, idle 0 | 64 |
| X7 | 0.4.1 | +0 kB, idle +4 kB | 0 |
| COREvirtual | 0.4.1 | +0 kB, idle 0 | 0 |
| X3 | 0.4.1 | +12 kB; idle +20 / 0 kB | 0.5 |

```bash
../../tools/ctrlx.py --device x7 ssh 'grep RssAnon /proc/$(systemctl show -p MainPID --value snap.ctrlx-core-connector.service.service)/status'
../../tools/ctrlx.py --device x7 dl-read ctrlx-core-connector/status/heartbeat      # one read; repeat a few thousand times
```

### 28. Version 0.5.1 on the devices (2026-12-11)

Clean amd64 + arm64 snaps (built in the VirtualBox build VM, gotchas #134; snap check 0 errors), installed with
`tools/ctrlx.py install --service` on the **X7** (amd64, SERVICE before and after) and the **X3** (arm64, OPERATING
before and after): state `running`, heartbeat increasing, `settings.json` in app data, Logbook without errors,
`snap services` active, `ui_check.py --device` as admin and as the test user kit-view (`--role reader`) OK on both.
RSS from the System Analyzer a few minutes after the start: X7 37.9 MB, X3 35.5 MB. No remote core added, no KVD nodes changed.
Not done this round: configuration save/load, reboot, writes by the test users kit-operate / kit-configure.

## Not tested yet

* **0.5.3** (31): configuration save / load, reboot, the test users kit-operate / kit-configure.
* **0.5.0** (2026-12-09, kit.js / kit.css of template 0.10.0: connection-lost dialog, no Data Layer pill, kit
  dialogs and meters, `Kit.confirm`): `check.sh` and `ui_check` admin + `--role reader` locally; clean amd64 + arm64 snaps installed on the **X7** and the **X3** 2026-12-10: state, heartbeat, settings kept, log clean, `ui_check --device` (admin) OK on both
  (RSS 37.5 / 35.3 MB). Two test assumptions failed on the X7 first and were fixed in `tests/ui_scenario.py`: the
  widget test waited for two rows (the X7 has no other core: one row), the browser test opened the first KVD node
  (the X7's KVD is installed but stopped, so none of its 16 nodes is in the Data Layer: `Node-RED/length` →
  INVALID_ADDRESS). **Seen there, older than 0.5.0**: with the KVD stopped, the browser page still shows the
  "Editable" pill and *Add node* (`/cores/_local/kvd` says `running: false`, the page doesn't use it); what *Add node*
  does then is not tested.
* **The anonymous view and the user button** (template 0.8.0, 2026-11-15, in 0.4.0): unit tests (`AnonymousViewTest`)
  and `ui_check` admin + `--role reader` locally only - not through the device's reverse proxy, where `/public/v1` is
  unrestricted, and not through IXON.
* **0.4.0 on a device** (login screen, *Log out*, 401 → login; kit.js of template 0.7.0, 2026-11-14): tested locally
  only - unit tests (`tests/test_login.py`: `/public/v1` 404 when off, also with a forged admin token) and `ui_check
  --role reader` with the identity manager simulated in the browser. Not built, not installed. The same kit.js / kit.css
  were tested in AMR Fleet 1.1.0 on the X7 and X3 against the real identity manager and through a real IXON web view
  (the user, 2026-11-14). Open here: the page through the reverse proxy without a token, the real identity manager, a
  token expiring while the page is open, the Data Layer browser page opened without the menu.
* **0.3.0 on a device** (kit UI, three roles): **amd64 done on the COREvirtual 2026-11-12**: settings and plugs unchanged by the update, Data
  Layer and log clean, 36.1 MB a few minutes after start; roles through the API with kit-view / kit-operate / kit-configure
  (settings 403/403/200, value write on a core 403/404/404 and KVD delete 403/403/404 - a core name that does not
  exist, so nothing was written); `ui_check --device virtual` as admin and the three test users OK. The remote cores
  (X3, the ctrlX OS 3.6 core) were not reachable: values read once at 14:09:52 UTC after the start, then "not
  connected" (see 23). **arm64 on the real CORE X3 2026-11-12**: the X3 had none of the apps any more (installed fresh, `--service`, about
  200 s each; the app data of 2026-11-05 was still there and loaded); plugs connected by the installer, Data Layer and
  log clean, the same role checks through the API as on the COREvirtual all as expected, `ui_check --device x3` as admin
  and the three test users OK. 35.0 MB a few minutes after the start. Its connection `virtual-core` (the COREvirtual through the
  Windows host, 192.168.1.211:8443) stayed "not connected": the COREvirtual had stopped by then (port 8443 did not
  answer from the build VM either), so no remote browsing between the two was tested.
* **App memory and CPU**: only one figure: 0.3.0 on the COREvirtual 2026-11-12, a few minutes after the start, 36.1 MB
  RSS, 3.4 % of one core, 8 threads (System Analyzer `apps/summary`; three connections, two not connected). No
  long run, nothing on the real CORE (the kit's target is < 75 MB per app).
* **Home screen widget on a real home screen**: 0.2.0 recorded "widget (test page)"; later `ui_check --device` runs
  list the widget, the real home screen is not recorded.
* **ctrlX OS 3.6 target**: recorded are the connected state, metrics, `scheduler/admin/state` and browsing through the
  API. Writing and KVD add/delete on a 3.6 core are not recorded.
* **Automatic remote recovery**: the recreate on `SEC_INVALID_SESSION` was built after the manual cure on 2026-10-31;
  a repeated clock change that shows it working by itself is not recorded.
* **Connection users with few rights** (writes and KVD through WebDAV): tests with a limited user are not recorded,
  only a failed login with a made-up user.
* **A core with the certificate check on** (`skipCertificateCheck` off, a certificate that passes): not recorded.
* **Recovery after an outage** (the other core rebooting or offline for hours): not recorded as a test.
* **More cores**: the most recorded is this device plus 3 connections (counts "3 of 4"). More: not recorded.
* **Long runs** (hours/days, memory growth): not recorded.
* **Save/load of a ctrlX configuration with this app's settings**: verified for the template, not recorded for this app.
* **Read-only user on a device**: not recorded.
* **`.app` package**: one file for both architectures was verified with Core Monitor 0.1.2 (#49), not recorded for
  Core Connector.

## Diagnostics

The commands recorded with the findings; where only the node or file was recorded, the command is the usual kit form.
Run from the kit root; `--device x3` = real CORE, without it the default device.

```bash
python3 tools/ui_check.py apps/ctrlx-core-connector --device x3     # start page, drawer, add dialog, widget, tutorial, browser
tools/ctrlx.py --device x3 dl-browse system/info                    # what a core really has (#86)
tools/ctrlx.py dl-read devices/remotes/cm-<name>/scheduler/admin/state    # through a remote
tools/ctrlx.py dl-read devices/remotes/cm-<name>/system/info/uptime       # INVALID_ADDRESS: node missing OR remote not mounted
tools/ctrlx.py --device x3 api GET /ctrlx-core-connector/api/v1/cores/_local/kvd    # KVD running? addresses in nodes.json
tools/ctrlx.py --device x3 appdata kvd/nodes.json                   # KVD's file
tools/ctrlx.py --device x3 dl-read kvd/value-count                  # kvd/db, kvd/value-count, kvd/verbose: KVD is running
tools/ctrlx.py --device x3 ssh 'sudo snap logs -n 50 rexroth-kvd'   # restarting ... stopped ... running
tools/ctrlx.py --device x3 ssh timedatectl                          # clock, NTP (#45)
tools/ctrlx.py --device x3 packages                                 # names and snap_ ids (#84)
```

Uninstall an app and remove what it leaves behind (#85). These change the device, so ask first:

```bash
tools/ctrlx.py state SERVICE
tools/ctrlx.py api POST /package-manager/api/v1/tasks --data '{"action": "uninstall", "parameters": {"id": "snap_<name>"}}'
tools/ctrlx.py api GET /package-manager/api/v1/tasks/<id>             # until done
tools/ctrlx.py state OPERATING
tools/ctrlx.py api DELETE /solutions/webdav/appdata/<snap>/           # 204: the folder with its files
```

Careful when probing KVD or a browser write: those are real writes on the device (see 21).
