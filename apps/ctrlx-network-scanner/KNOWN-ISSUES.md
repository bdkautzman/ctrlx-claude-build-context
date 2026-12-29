# Known issues and caveats - ctrlx-network-scanner

Working document: everything that does not work as expected, works only with a workaround, is a caveat for users
or maintainers, or was not tested, with the evidence, what was tried and what is still open. Keep it current: add
new findings, mark fixed ones (don't delete them - the history helps the next analysis), and date every entry.
Generic lessons also go to `docs/ctrlx/gotchas.md` (numbers in brackets).

Written 2026-11-04, after the fact, from the app's README and CHANGELOG, the gotchas, the kit `README.md`,
`apps/README.md` and the development notes of the sessions. Nothing was re-measured or re-checked on a device for
this document. **"Not recorded" means the records don't say** - it may have been done or not.

## Test setup

The scan tests are from 2026-10-25, with 0.1.0. 0.2.0 (kit UI, roles) is on the COREvirtual since 2026-11-12, without a
scan ("Not tested yet"); the real CORE (X3) 0.2.0 since 2026-11-12, also without a scan.

| Device | Facts as recorded |
|---|---|
| **Real ctrlX CORE** | arm64, 4 cores, 2 for apps [#73]. Final 0.1.0, installed with `--service`, back to OPERATING. Network: LAN 192.168.1.0/24, 254 addresses, 4 hosts up (Bosch/HP vendors), 30 open ports |
| **ctrlX COREvirtual** | amd64, ctrlX WORKS, QEMU user networking. 2 networks: the NAT network and a second address 192.168.2.19/24 on eth0 with nobody else on it. Quick scan: 508 addresses, 4 hosts, 22 open ports. It was already in SERVICE before the install (left as found) |
| **Locally** | 96 unit tests (scans only touch 127.0.0.x), `ui_check` admin/narrow/reader (scan, list buttons, downloads), `pdf_check` |

The CHANGELOG lists the COREvirtual checks under a "test build of 0.1.0". The notes say the final 0.1.0 (both
architectures, `--clean`) was then installed on both devices. A re-check of the final build on the COREvirtual is not
recorded. Each device kept a few test scans in its history. The state today was not checked.

The user approved these device tests: install with `--service` on both devices and light LAN scans (common ports,
rate-limited). **Ask before scanning other networks.**

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | No ICMP ping, SYN scan or OS fingerprinting possible in a strict snap | by design [#61] | ARP, TCP connect "pings", multicast |
| 2 | A host behind a router that drops all 10 discovery ports is not found | caveat | *Skip discovery* for such networks |
| 3 | IPv4 only | caveat | - |
| 4 | UDP without an answer is only "open or filtered" | caveat | listed, not counted |
| 5 | Scanning can fill the kernel's neighbor table, for the whole device | worked around [#62] | batches of 128 with ~2 s wait |
| 6 | Scanning can disturb fragile devices | caveat | conservative defaults; plant owner's consent |
| 7 | A scan from inside the COREvirtual partly sees itself | caveat (test setup) [#64] | test real discovery on a real CORE |
| 8 | Discovery was slow with TCP pings on local networks (77 s) | fixed before 0.1.0 [#66] | ARP decides there (20 s) |
| 9 | MAC vendor list would not have been in the snap | fixed before 0.1.0 [#63] | `stage:` entry, check `PART-STAGE-DIR` |
| 10 | Reverse DNS of the gateway returns `_gateway` | caveat [#65] | filter names starting with `_` |
| 11 | Ratings in the history can differ from the ratings shown | by design | history keeps the counts of scan end |
| 12 | Whitelist/blacklist semantics and the three default profiles are first versions | **open** | adjust after real use |
| 13 | Schedules run in the device's local time | caveat | check the clock/NTP |
| 14 | Inventory only: no logins, no vulnerability checks, no raw printer ports | by design | - |
| 15 | Custom code instead of libraries, built before the "ask first" rule | accepted (user, 2026-10-25) | see below |
| 16 | The MAC vendor list is a bundled snapshot | maintenance caveat | `scripts/make_oui.py` |
| 17 | `scan/start` is refused while a scan runs | by design [#65] | abort first, or wait |
| 18 | Not tested yet (list below) | open | - |
| 19 | Opened without the ctrlX menu (an IXON web view, a bookmark): "Session expired or no token - please reopen this app from the ctrlX menu" | fixed in 0.3.0 (login screen, kit.js of template 0.7.0); tested locally only | log in on the page (README) |
| 20 | Anonymous view (setting `access.anonymousView`, 0.3.0): everyone who reaches the device's web server sees this device's network interfaces, the scans with their hosts, open ports and ratings, the PDF report and the CSV/JSON exports without a password | caveat, by design (the user's choice 2026-11-15: everything a view user sees) | off by default; configure role only; read routes only |
| 21 | **Memory grew ~64 B with every Data Layer read of one of the app's nodes** (ctrlxdatalayer `VariantRef`, gotchas #127; first found in ctrlx-ads-connector: +4.4 MB/h with WebIQ reading one node) | fixed in 0.3.1 (`frees_request` of template 0.9.0), see 21 | - |
| 22 | `tests/test_probes.py` failed now and then (`received[0]` was the empty read of the probe's listen-only connection) | fixed 2026-12-11, test only; the same in the Modbus part of the test fixed 2026-12-29 | - |
| 23 | Version 0.4.1 on the X7 + X3 (2026-12-11) | smoke test OK on both | see 23 |
| 24 | A page closed or reloaded while it loads: `BrokenPipeError` / `ConnectionResetError` tracebacks in the Logbook, one per request still on its way (harmless; found in ctrlx-barcode-reader, gotchas #139) | fixed in 0.4.2 (2026-12-23; on the X7 + X3 since then) | the template's `ClientGone`; tests in `tests/test_web_and_nodes.py`, which fail with the old web server |
| 25 | The web server let only 5 connections wait (Python's default): with many requests at once, the reverse proxy answered HTTP 502 (gotchas #102; found by reading the code, then reproduced on both devices) | fixed in 0.4.3 (2026-12-23; on the X7 + X3 since then) | 64 may wait. On the devices, 10 x 50 requests at once through the reverse proxy: HTTP 502 for 254 of 500 (X7) and 218 of 500 (X3) before, 0 on both now. Build VM, 20 bursts of 50 connections to the Unix socket: 371 of 1000 refused before, 0 now; test `test_many_connections_at_once_are_not_refused`, which fails with the old web server |
| 26 | Version 0.4.3 on the X7 + X3 (2026-12-23) | smoke test OK on both | clean snaps on the **X7** and the **X3** (both OPERATING before and after): `running`, heartbeat, settings kept, `ui_check --device` as admin and kit-view OK, 60 requests aborted through the reverse proxy: no error in the Logbook, the next answer complete. RSS a few minutes after the start: X7 42.4 MB, X3 36.5 MB |
| 27 | **An unplugged device stays listed as up in the next scan(s)**: an old (STALE) entry of the kernel's neighbor table counts as an ARP answer | fixed in 0.4.4 (2026-12-28; found on the X3 with 0.4.3, fix tested there the same day) | up to 0.4.3: the scan after that is right; see 27 |
| 28 | **A whole network that disappears or comes back is not in the changes** (target `auto` / `if:`): its hosts are neither "gone" nor "new", and there is no note | fixed in 0.4.4 (2026-12-28; found on the X3 with 0.4.3, fix tested there the same day) | up to 0.4.3: compare the host lists; see 28 |
| 29 | Memory goes above the 75 MB target under continuous scanning (peak 78 MB), cause: the settings check built the full port list (up to 4.6 MB each time) | **fixed in 0.4.5**, proven on the X3 (2026-12-29) | see 29 |
| 30 | A device that gets another IP address is reported as "new host" + "gone host", not as moved (same MAC) | possible improvement (2026-12-28) | compare the MAC addresses |
| 31 | 4-hour test of 0.4.3 on the X3 (2026-12-28) | done | see 31 |
| 32 | Version 0.4.4 on the X3 + X7 (2026-12-28) | X3: unplug test OK; X7: quick check OK | see 32 |
| 33 | **Opening an old scan could show the newest one**; its forbidden count differs from the history's (user's report 2026-12-29) | fixed in 0.4.6; older scans keep their ratings (user's decision, 0.4.6) | see 33 |
| 34 | *Expected* / *Forbidden* in the results while the lists page had unsaved changes: a later *Save lists* dropped the new entry | fixed in 0.4.7 (2026-12-29; reproduced first) | test in `edit_lists` (`tests/ui_scenario.py`); on the X3 and X7 in the installed page, *Save lists* and *Revert* keep the entry |
| 35 | Version 1.0.0 on the X3 + X7 (2026-12-29, one `.app`) | smoke test OK on both | installed files equal to the packaged snaps; settings and history kept; scan started through the Data Layer, abort, PDF/CSV/JSON, older scans match the history; `ui_check --device` as admin, kit-operate and kit-view; no errors in the Logbook; RSS a few minutes after the start: X3 44.4 MB, X7 44.6 MB. The 4-hour test was not repeated since 0.4.4 |

## Details

### 1. What a strict snap with the `network` plug can do [#61]

Read from the AppArmor and seccomp profiles of an installed kit app on the COREvirtual 4.6. AppArmor allows `network
inet/inet6 stream|dgram` and `network netlink raw|dgram`; seccomp allows `socket AF_NETLINK - NETLINK_ROUTE`. So TCP
connects, UDP (also multicast and broadcast sends) and rtnetlink dumps work: addresses, routes, the neighbor table.

Not possible: raw and packet sockets (`network-control` is denied for ctrlX apps), and unprivileged ping:
`net.ipv4.ping_group_range` is `1 0` on the COREvirtual **and** the real CORE, which excludes the snap daemon's gid 0.

What works instead: one empty UDP datagram per address (the kernel ARPs for it), then the neighbor table on directly
connected networks; TCP connect (accepted or refused = up); a connected UDP socket reports an ICMP port unreachable as
`ECONNREFUSED` (UDP "closed").

Consequences (README): a host behind a router that drops everything to the 10 discovery ports is not found (#2). A
UDP port without any answer can't be told from filtered (#4).

### 5. Neighbor table [#62]

Every probed address on a directly connected network gets an entry (INCOMPLETE → FAILED for silent ones).
`net.ipv4.neigh.default.gc_thresh3` is 1024 on ctrlX OS. Above it new entries fail ("neighbour table overflow"), for the
whole device, also real-time traffic of other apps. The scanner therefore probes local networks in batches of 128 and
waits ~2 s per batch.

Measured on the real CORE [#66]: no "neighbour table overflow" in dmesg after the /24 scan, the table was back to its
3 entries right after. Scans above *Max. addresses per scan* are refused. Larger networks: see "Not tested yet".

### 6. Fragile devices (README)

The default profiles are conservative (100 or 50 attempts/s, 16-32 at a time). Scan production networks only with the
plant owner's consent. No effect on a device was recorded; the only real network tested was the user's LAN.

### 7. A scan from inside the COREvirtual [#64]

Verified 2026-10-25, QEMU user networking:

* `10.0.2.2` (gateway) is the Windows PC. TCP connections land on the PC's own services, including the ports it forwards
  back into the COREvirtual (2069/2070 Data Layer, 8443 web with the COREvirtual's certificate): the device partly
  sees itself there.
* `10.0.2.3` (QEMU DNS) answers ARP but never sends ICMP port unreachable: every UDP port is "open|filtered".
* The second address 192.168.2.19/24 has nobody else on its network.
* The device's own addresses answer SSDP (its UPnP "DeviceDiscovery" service) but never appear in its own neighbor
  table, so #64 says to mark them up directly.

So a COREvirtual scan says little about real discovery. That was tested on the real CORE.

### 8. Scan time and cost [#66]

Real CORE, "Quick inventory" of a /24 (254 addresses, 4 hosts up, ~75 common TCP ports, 100 attempts/s, 32 parallel): 15 s
and 588 connection attempts. Neighbor-table discovery ~10 s (2 ARP batches of 128 + 2 s wait each), port scan ~5 s. App
process: CPU max 9.7 %, average 4.7 % of one core; RSS 38.7 → 42.2 MB.

COREvirtual, same profile, 508 addresses: 77 s without the rule "no TCP ping for addresses that did not answer ARP" (2.4 k
TCP attempts in discovery alone), 20 s with it (767 attempts, same 4 hosts). On directly connected networks ARP decides;
TCP pings are for routed targets. CHANGELOG, COREvirtual: CPU <= 4.7 %, RSS 45 MB.

History: ~1.5 KB per scan as gzip JSON in #66 (4 hosts). The README gives ~5-20 KB for a /24 with ~20 hosts; a
measurement behind that figure is not recorded.

### 9. Files that don't reach the snap [#63]

A new top-level folder of an app is not in the snap unless it is in the `stage:` list of the `files` dump part. Here
`data/oui.tsv.gz`: the vendor lookup would have failed silently on the device. The kit checker warns now
(`PART-STAGE-DIR`), and `tools/ui_check.py` copies `data/` for local runs.

### 10, 13, 17. Runtime facts [#65]

* Reverse DNS of the default gateway returns systemd-resolved's synthetic name `_gateway`. #65 says to filter names
  starting with `_`.
* The snap sees the device's time zone (`datetime.astimezone()` gave CDT, like the host). Fixed-time schedules run in the
  **device's** local time. A CORE's clock can be days off with NTP inactive (#45, #75), so check it.
* `scan/start` rejecting a value answers a REST write with HTTP 400 `DL_INVALID_VALUE` and keeps its old value, as designed
  (#50). The result is the same while a scan runs or for an unknown profile. Manual and Data Layer starts are refused
  while a scan runs; scheduled scans wait in a queue.

### 11-12. The lists (the user's decision, 2026-10-25)

The lists only rate findings: whitelist = expected, blacklist = forbidden (alarm), neither = not listed, the blacklist
wins. They never limit what is scanned; targets and exclude do that. The **newest** scan is rated with the **current** lists
(also in `last/alarms`), older scans keep the ratings of their time like the history's "Forbidden" column (since 2026-12-29, see 33;
before, every scan was rated with the current lists).

The kit `README.md` lists the semantics and the three default profiles (Quick inventory, Automation devices, Deep) as
first versions, to adjust after real use.

### 14. Scope (chosen during the build, the user was told)

Inventory only: no logins or credentials (no SNMP community, no MQTT login), no vulnerability checks, identification
requests only (nothing written), no data to raw printer ports 9100-9107. Plug: `network` only.

### 15-16. Custom code (README "Custom tools in this app")

Built before the kit's "Custom tools: ask first" rule (2026-10-25, the rule came from this app), listed in the hand-over
report and committed with the user's OK the same day. To maintain:

* `src/app/pdf_writer.py`, `report_pdf.py`, `fontmetrics.py` (`scripts/make_font_metrics.py`): instead of a PDF library
  (reportlab and fpdf2 need Pillow, a C extension)
* `src/app/netinfo.py`: rtnetlink reader, no library for it in the standard library
* `scripts/make_oui.py` (vendor list), `scripts/device_scan.py` (scan + CPU/RAM on a device)
* in the kit: `tools/pdf_check.py` (+ pypdfium2 in the UI test venv), `ctrlx.py api`, checker rule `PART-STAGE-DIR`

The vendor list `data/oui.tsv.gz` comes from the IEEE listing and is rebuilt with `scripts/make_oui.py`. Its date is not
recorded in these sources.

### 21. Memory growth with every Data Layer read (fixed in 0.3.1, 2026-12-01)

Every read of one of the app's Data Layer nodes leaked ~64-72 B of native memory: `ctrlxdatalayer` 3.5.0 / 3.6.0
`ProviderNode` wraps a callback's request data in `VariantRef(c_data)`; a read has none, so a new native variant
is created that nothing deletes (gotchas #127; found in ctrlx-ads-connector 0.2.0 on the X7 2026-11-25: +4.4 MB/h
while WebIQ read one node about 10 times a second). The app only grows while a Data Layer client reads its nodes
(an HMI, WebIQ, a PLC, the REST API) - its own web page uses the app's web API, not the Data Layer. Fix in 0.3.1:
`frees_request()` from template 0.9.0 closes the request data after every create / read / write (unit test
`test_request_data_freed`: the fake `ctrlxdatalayer` hands over `VariantRef` like the real one and counts the
unfreed ones; it fails without the fix). Writes through the fix: unit tests; on a device only the template's
(X7 + COREvirtual, 2026-12-01).

Measured 2026-12-01 with clean builds: 2500 REST reads of `ctrlx-network-scanner/status/heartbeat` (6 threads, 30-60 reads/s)
unless noted, the app's RssAnon over SSH before / after, 60 s without reads before and after as a control
for the app's own growth (a throwaway script; the commands below). Status API, Data Layer connection and the
Logbook (no error lines) checked with each new version.

| Device | Version | RssAnon during the reads | B/read |
|---|---|---|---|
| X7 | 0.3.0 | +156 kB, idle 0 | 64 |
| X7 | 0.3.1 | +0 kB, idle 0 | 0 |
| COREvirtual | 0.3.1 | +0 kB, idle 0 | 0 |
| X3 | 0.3.1 | +0 kB, idle 0 | 0 |

```bash
../../tools/ctrlx.py --device x7 ssh 'grep RssAnon /proc/$(systemctl show -p MainPID --value snap.ctrlx-network-scanner.service.service)/status'
../../tools/ctrlx.py --device x7 dl-read ctrlx-network-scanner/status/heartbeat      # one read; repeat a few thousand times
```

### 22. Flaky unit test `test_banner_http_and_automation` (fixed, test only, 2026-12-11)

`tools/check.sh` failed now and then (2 of 5 runs of `python3 -m unittest tests.test_probes` alone, App Build
Environment VM) at `self.assertTrue(http.received[0].startswith(b"GET / HTTP/1.0\r\n"))`. The probe was right
every time (`http` parsed as expected). On an HTTP port `identify_tcp` first only listens (server-first protocols,
2 s), closes, then connects again and sends `GET`. The fake `TcpServer` (`tests/helpers.py`) waits in `recv` with its
own 2 s timeout: if the probe's close arrives first, it records `b""` for that first connection, so `received[0]` was
empty; if the timeout fires first, nothing is recorded. A scratch script that printed `received` showed
`[b'', b'GET / HTTP/1.0\r\n']` in 1 of 10 runs. Fix: the test checks the non-empty reads (exactly one, a `GET`).
12 of 12 runs OK afterwards.

2026-12-29: the Modbus part of the same test had the same weakness (`received[-1]` was the empty read; seen when two
`check.sh` ran at once). 24 runs, 8 at a time: 5 failed before, 0 of 48 after the same fix (test only, not in the snap).

### 23. Version 0.4.1 on the devices (2026-12-11)

Clean amd64 + arm64 snaps (built in the VirtualBox build VM, gotchas #134; snap check 0 errors), installed with
`tools/ctrlx.py install --service` on the **X7** (amd64, SERVICE before and after) and the **X3** (arm64, OPERATING
before and after): state `running`, heartbeat increasing, `settings.json` in app data, Logbook without errors,
`snap services` active, `ui_check.py --device` as admin and as the test user kit-view (`--role reader`) OK on both.
RSS from the System Analyzer a few minutes after the start: X7 41.7 MB, X3 39.9 MB. No scan run.
Not done this round: configuration save/load, reboot, writes by the test users kit-operate / kit-configure.

### 27. Unplugged devices stay listed (fixed in 0.4.4, 2026-12-28)

X3, 0.4.3, devices unplugged by hand; checked with TCP connects from the build VM. `Neighbor.valid` (`netinfo.py`)
accepts `NUD_STALE`, `NUD_DELAY` and `NUD_PROBE`. The discovery datagram moves a STALE entry to DELAY (5 s), then PROBE (3 x 1 s), so
a dead host's entry fails after ~8 s, but the scan reads the table after 2 s (`NEIGHBOR_WAIT_S`). The kernel does not
clean up below `gc_thresh1` (128 entries), so an entry can stay STALE for long: waiting between scans does not help.

Four completed scans listed a host that no longer answered before the scan started (via `arp` only, no open port, no
refused port):

| Scan | Host | Seen |
|---|---|---|
| 20261228-181241-quick | 192.168.1.48 (Rockwell) unplugged | entry STALE right before the scan; "gone" one scan later |
| 20261228-190807-deep | 192.168.1.187 (Beckhoff) unplugged | also in the quick scan before, during which it dropped out |
| 20261228-191240-quick | 192.168.1.6, drive now on .15 | off for > 60 s, entry STALE; the same MAC listed on .6 and .15 |
| 20261228-195612-quick | 192.168.1.15, drive now on .48 | the same MAC listed on .15 and .48 |

Three others (.6 and .10 at 12:40, .18 at 14:20) were "gone" in the first scan: their entry had already failed. A device
off for ~2 minutes was never "gone", only its port "closed" and "opened". With a rare schedule (daily) the wrong
result stands until the next scan.

Fix: only REACHABLE / PERMANENT is an answer (`Neighbor.confirmed`). `_confirm_neighbors` waits for old entries (at most
13 s: 5 s DELAY, 3 s PROBE, then 3 s ARP for a new MAC address, as another device may have the address) and leaves
undecided ones to the TCP attempts. `_drop_vanished` asks hosts known from ARP only, without any other answer, again at the
end of the scan. Tests: `OldNeighborEntryTest` (simulated table). **Left**: the kernel calls a host reachable for 15-45 s
after its last answer; one unplugged within that time before a short scan ends can still be listed once.
Checked on the X3, see 32. Not repeated there with 0.4.4: another device on an address whose old entry is still in the table.

### 28. Changes of a whole network (fixed in 0.4.4, 2026-12-28)

X3, XF51 (192.168.2.0/24) unplugged at 12:12, plugged in again at 12:40. `auto` covers the networks that are up when the
scan starts (762 -> 508 -> 762 addresses). `rating.compare` only compares addresses that both scans covered (right for
an edited profile), so 192.168.2.26 and the device's own 192.168.2.7 vanished and came back without a change entry, in all
three `auto` profiles.

Fix: with unchanged targets and exclusions, networks that only one of the scans covered are changes (`networksGone`,
`networksNew`), their hosts too. Tests: `test_compare_lost_and_returned_network`, `..._edited_targets_...`. The
stored scans of the X3 test compared again: the network shows up in the 6 scans that missed it, all others are unchanged.

### 29. Memory under continuous scanning (port list check; fixed in 0.4.5, 2026-12-29)

X3, 0.4.3, a scan about every minute plus API load, `VmRSS` once a minute (MB = kB / 1024): 51 at the start, 67 after 30 min, 71-76
from 12:30 to 13:45, 78 at 14:18 (peak `VmHWM` 78). After the reboot: 39, 63 after 20 min, 72 after 55 min. Cutting the
history from ~200 to 30 scans did not lower it. Steps came near the list and
export tests. Whether it keeps growing or levels off is not known; far more scans than in normal use.

**Cause (found 2026-12-28 on the X3 with 0.4.4):** no leak; `ports.check_spec` builds the whole port list only to validate the text, for
every profile at every settings save (also refused ones). `1-65535` needs 4.6 MB for a moment, the preset `all` 2.6 MB (`common`: 3 KB), and the
4-hour test had a profile with `all`. Freeing a block that large also makes glibc raise its mmap / trim thresholds for the whole process, so every
thread pool (malloc arena, up to 8 per core) keeps more after each scan and request.
Not affected in the same way: the default profiles (X7: 27 scans, 2800 reads, 100 PDFs: RSS levelled off at 54-56 MB).

| X3, the same steps (scans, settings saves, exports, refused settings), RSS / kept by the pools | start | after 10 steps |
|---|---|---|
| 0.4.4 as shipped | 39.3 / 1.6 MB | 60.7 / 21.4 MB (~2 MB of it in use) |
| only `check_spec` replaced by a check without the list | 39.3 / 1.6 MB | 48.3 / 8.9 MB |

With the replaced check a burst of 400 requests, 40 at a time, then opened 31 pools (+5 MB); after it level at 53-55 MB over 4 more steps.
Local, simulated /22, kept by the pools after 4 rounds: no all-ports profile 2.4 MB, with it 12.3, with it and the replaced check 4.3,
with it and fixed glibc thresholds 2.1. Wrong earlier conclusions: "history size is not the cause" was no proof (kept memory does not
drop when the history is cut; measured now: 200 scans in the history add 1-2 MB); a `MALLOC_ARENA_MAX` cap would only hide this.

**Fix (0.4.5):** `ports.parse_ranges` returns the entries as merged (first, last) ranges; `check_spec`, `web_server.estimate` (`count_spec`) and
`rating.compare` use it, only the scan itself still builds its list. The presets `all` / `well-known` are `range` objects (the list
took 2.9 MB for good). Old and new code give the same ports and messages for 6000 random entries; the check needs 1.4 KB. Tests:
`test_check_and_count_build_no_port_list`, `test_ranges_and_count`, `test_compare_with_port_ranges`, `test_estimate_and_network`.

| X3, 2026-12-29, the same 10 steps, the same network (6 hosts), RSS / kept by the pools | start | after 10 steps | from settings saves |
|---|---|---|---|
| code of 0.4.4 (`ports`, `rating`, `web_server` put in front of the installed ones) | 39.4 / 1.6 MB | 58.9 / 19.4 MB | 8.3 MB |
| 0.4.5 | 36.8 / 1.6 MB | 44.7 / 7.8 MB | nothing |

0.4.5 afterwards: 400 requests during a scan 50.2 MB, 4 more steps 52.4, a scan of all 65535 TCP ports 54.2 (+1.8), 3 more steps 55.5; peak 57 MB in 13 min.
X7, 0.4.5 (same day): installed with `--service`, settings kept, Data Layer connected, three *Quick inventory* (22.1 s) and one *Automation devices*
(34.9 s), estimate of `1-65535` right, `ui_check --device` as admin and kit-view OK, no warning in the Logbook, RSS 48 MB. No memory comparison there.
The rest is working memory of up to 31 pools; it still rose slowly at the end (~1 MB per 2-3 scans). Not repeated: the 4-hour test.
How it was measured (for the next app): gotcha #112/#127 method, plus `malloc_info()` (kept / used per arena) and
`sys._debugmallocstats()` through a signal, and the growth of the arenas logged around each function.

### 31. 4-hour test on the X3 (2026-12-28, 11:49-15:49)

0.4.3, state SERVICE, after the reboot OPERATING. Over 200 scans (manual, Data Layer, schedule), 979 checks, 967 OK; 6
failures are #28, 6 were a mistake of the test script (scheduled scans checked in the wrong order). A throwaway script, not in the kit.

OK: all three default profiles, all 65535 TCP ports of one host (229-233 s at 300/s), `if:`, ranges, exclusions, unknown host name (note), no
route, too many addresses (refused), TCP-only discovery, *Skip discovery*; start / abort through API and Data
Layer, refused while a scan runs; interval schedule (7 starts in 35 min) and a fixed time; new / gone hosts, ports
opened / closed, MAC changed (another device on the same address); whitelist / blacklist, `last/*` nodes; PDF, CSV, JSON;
history limit and delete; kit-view / kit-operate / kit-configure through the API; anonymous view through the reverse proxy
on / off; invalid settings refused; 7 x 400 requests during a scan without an error. **Reboot during a scan**: scan
stored as aborted, settings and history kept, web server up ~2 min 10 s after the command, Data Layer ~10 s later, interval schedule
went on by itself. No error in the Logbook. CPU 4.4 % of one core on average; no "neighbour table overflow", at most
636 entries seen.

Found on real devices: Rockwell, Beckhoff, Basler camera, a drive (MSC MAC), X7, a second X3, a drive on XF51.
Identified: EtherNet/IP over TCP and UDP (Rockwell 5069-L320ER/A, revision 35.11), OPC UA *Hello* (4 devices on 8 addresses). Not on this
network: Modbus, ISO-on-TCP, BACnet.

### 32. Version 0.4.4 on the X3 and the X7 (2026-12-28)

**X3**: clean arm64 snap, installed with `--service` (OPERATING before and after), settings and the 31 stored scans kept, no error
in the Logbook. *Quick inventory* scans, the neighbor table read over SSH right before each one, devices (un)plugged by hand:

| Time | Change | First scan after it |
|---|---|---|
| 16:16 | drive .48 unplugged during a scan | gone |
| 16:18 | Basler .18 (no open port) unplugged between two scans, **its entry still STALE at the scan start** | gone (0.4.3: listed as up) |
| 16:19 | XF51 unplugged, Rockwell on .48 | "network gone" 192.168.2.0/24, its 2 hosts gone; .48 new |
| 16:23 | XF51 and Basler plugged in | "network new", 3 hosts new |

The X7 (.5), also STALE at the scan start, stayed listed; at 16:26 four such hosts (also the Basler), no change reported. Scan times: 762 addresses 34-40 s (0.4.3: 33-36 s), 508 addresses
24-29 s (0.4.3: 27-28 s). Not done on the X3: the other profiles, configuration
save / load, `ui_check --device`.

**X7**: clean amd64 snap, installed with `--service` (OPERATING before and after), settings kept, Data Layer connected, no
warning or error in the Logbook, `ui_check --device` as admin and kit-view OK. Three *Quick inventory* scans (API and Data Layer,
508 addresses, 23.9 s each) and one *Automation devices* (35.9 s): the same 7 hosts each time, 0 changes; before the last one
the entries of .7 and .10 were STALE and both stayed listed. CPU at most 2.0 % of one core, RSS 41 -> 50 MB over the four scans.
No device was unplugged for the X7. Not done there: *Deep*, configuration save / load, reboot.

### 33. Opening a scan from the history (2026-12-29)

User's report: *Open* shows the right scan in the list, but the results don't match, as if always the newest one. Checked with 30 scans copied from
the X3, every one opened: hosts, ports and changes are right, 5 scans have another *Forbidden* count: the history keeps the count of the scan time, the
results were rated with the current lists. **User's decision (2026-12-29): an older scan shows the ratings of its time.** The scan file now keeps the
ratings of hosts and ports (30 files: 56 -> 59 KB); web UI, PDF, CSV and JSON use them (`rating.at_scan`, `ratedWith`: "lists at the scan"). The
*newest* scan is still rated with the current lists, so *Expected* / *Forbidden* take effect at once, as in `last/alarms`; the page says when
its count differs from the history. Scans stored before 0.4.6 have only the counts: shown as such, "–" for hosts and ports ("counts only"); if
nothing was on a list then, all is "not listed" for certain.
On the devices (0.4.6, 2026-12-29, installed with `--service`, settings kept): all older scans match the history (X3: 89, 9 of them "counts only"; X7: 34).
Two scans with a temporary blacklist entry tcp/443, then the entry removed: the older one kept its findings (X3 6, X7 5; PDF and CSV too), the
newest followed the lists (1 and 0). `ui_check --device` OK on both as admin and kit-view.
Three faults in `www/app.js`, found on the way, fixed:
* After deleting the scan that is shown, *Open* on another one also loaded the newest, which then replaced it. The scan asked for last is shown now.
* On *Results*, any scan that ended (also a scheduled one) replaced the older scan someone looked at. Now only if the newest was shown or the scan
  was started on this page.
* A scan shorter than the 5 s between two status polls did not appear in the open page.
Test: `open_older_scan` and `edit_lists` in `tests/ui_scenario.py`.

* After the X3 test of 2026-12-28 (31) these points below are done: anonymous view through the reverse proxy, *Automation devices* and
  *Deep* on a real CORE, Data Layer start / abort, fixed-time schedules, target forms, reboot. Still open: a real PLC
  writing the nodes, routed targets with hosts, > 762 addresses, configuration save / load, IXON.
* **0.4.3** (26): configuration save / load, reboot, the test users kit-operate / kit-configure.
* **0.4.0** (2026-12-09, kit.js / kit.css of template 0.10.0: connection-lost dialog, no Data Layer pill,
  `Kit.confirm`): `check.sh` and `ui_check` admin + `--role reader` locally; clean amd64 + arm64 snaps installed on the **X7** and the **X3** 2026-12-10: state, heartbeat, settings kept, log clean, `ui_check --device` (admin) OK on both
  (RSS 41.5 / 39.7 MB). No scan run on a device with 0.4.0.
* **The anonymous view and the user button** (template 0.8.0, 2026-11-15, in 0.3.0): unit tests (`AnonymousViewTest`)
  and `ui_check` admin + `--role reader` locally only - not through the device's reverse proxy, where `/public/v1` is
  unrestricted, and not through IXON.
* **0.3.0 on a device** (login screen, *Log out*, 401 → login; kit.js of template 0.7.0, 2026-11-14): tested locally
  only - unit tests (`tests/test_login.py`: `/public/v1` 404 when off, also with a forged admin token) and `ui_check
  --role reader` with the identity manager simulated in the browser. Not built, not installed. The same kit.js / kit.css
  were tested in AMR Fleet 1.1.0 on the X7 and X3 against the real identity manager and through a real IXON web view
  (the user, 2026-11-14). Open here: the page through the reverse proxy without a token, the real identity manager, a
  token expiring while the page is open, a download after a new login.
* **0.2.0 on a device** (kit UI, three roles): **amd64 done on the COREvirtual 2026-11-12**: settings and plugs unchanged by the update, Data
  Layer and log clean, 40.8 MB a few minutes after start; roles through the API with kit-view / kit-operate /
  kit-configure (settings 403/403/200, profiles and scans 200 for all, abort 403/409/409 - no scan was running;
  `canWrite` scan/start and scan/abort for operate and configure only); `ui_check --device virtual` as admin and the
  three test users OK. No scan was started on the device with 0.2.0. **arm64 on the real CORE X3 2026-11-12**: the X3 had none of the apps any more (installed fresh, `--service`, about
  200 s each; the app data of 2026-11-05 was still there and loaded); plugs connected by the installer, Data Layer and
  log clean, the same role checks through the API as on the COREvirtual all as expected, `ui_check --device x3` as admin
  and the three test users OK. 39.2 MB a few minutes after the start; the scan history was gone (it is snap data, not app data:
  removed with the uninstall), no scan was started with 0.2.0. Networks shown: XF10 192.168.1.7/24, eoe0 172.31.254.254/24.
* **Real CORE: only "Quick inventory"** of the LAN /24 is recorded. *Automation devices* and *Deep* there: not recorded.
* **Real CORE: Data Layer start/abort and schedules**: recorded on the COREvirtual only.
* **A real PLC** writing `scan/start` or `scan/abort` (recorded: REST).
* **Automation identification against real devices**: recorded is EtherNet/IP ListIdentity over TCP and UDP, on the
  COREvirtual's networks. Modbus, OPC UA, ISO-on-TCP and BACnet on a device: not recorded.
* **Fixed-time schedules and the catch-up after a power-off**: recorded is one interval schedule (fired, restored).
* **Larger networks**: the most recorded is 508 addresses on the COREvirtual, one /24 on the real CORE. Neighbor table
  behaviour near `gc_thresh3` (1024) was not measured.
* **Routed targets**: the TCP discovery path through a router on a device is not recorded.
* **A production network or fragile devices**: none. Only the user's LAN.
* **Long runs**: many scheduled scans, the history at its cap, flash use over time: not recorded.
* **Read-only user on a device**: reader recorded locally only.
* **Target forms on a device** other than the defaults (`if:XF10`, ranges, host names): not recorded.
* **Save/load of a ctrlX configuration** with profiles and lists: not recorded for this app.
* **Final 0.1.0 on the COREvirtual**: see "Test setup".

## Diagnostics

Scans run **from the device**: only where the network owner agreed. Run from the app folder:

```bash
python3 scripts/device_scan.py --device x3 --profile quick [--via datalayer] [--pdf out.pdf]   # scan + CPU/RAM over SSH, adds a scan to the history
python3 ../../tools/pdf_check.py report.pdf                  # render a report's pages to PNG and look at them
python3 ../../tools/ui_check.py . --narrow                   # also --role reader, --device
```

From the kit root (where only the file or the value was recorded, the command is the usual form):

```bash
tools/ctrlx.py --device x3 ssh 'sysctl net.ipv4.ping_group_range net.ipv4.neigh.default.gc_thresh3'    # "1 0", 1024
tools/ctrlx.py --device x3 ssh 'ip neigh | wc -l; sudo dmesg | grep -i "neighbour table"'              # neighbor table after a scan
tools/ctrlx.py --device x3 ssh 'sudo cat /var/lib/snapd/apparmor/profiles/snap.ctrlx-network-scanner.*'   # also /var/lib/snapd/seccomp/bpf/*.src [#61]
tools/ctrlx.py --device x3 dl-read ctrlx-network-scanner/last/summary
tools/ctrlx.py --device x3 dl-read ctrlx-network-scanner/scan/state
tools/ctrlx.py --device x3 dl-write ctrlx-network-scanner/scan/start '"quick"' --type string    # starts a scan; unknown id: HTTP 400 DL_INVALID_VALUE
tools/ctrlx.py --device x3 api GET /ctrlx-network-scanner/api/v1/status
```
