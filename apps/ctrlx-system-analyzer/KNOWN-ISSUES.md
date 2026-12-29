# Known issues and caveats - ctrlx-system-analyzer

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
| **Real ctrlX CORE X3** | 0.1.1, 2026-10-30; 0.2.0 since 2026-11-12; 0.4.0 since 2026-12-09 10:06 CST; multi-hour leak test with 0.2.0 and 0.2.1 since 2026-11-14 13:33 CST. arm64, rexroth-arch01, ctrlX OS 4.6.5/4.6.6 (automationcore 4.6.5), 4 cores with apps on 0-1 [#73], cgroup v2, no `/proc/pressure` [#74], NTP inactive, clock 7 days behind [#75]. 213-215 processes, 425-437 threads. USB stick (FAT32) at `/media/sda1` [#76]; SD card (FAT32, 29.7 GB) at `/media/mmcblk1p1` (2026-11-14) |
| **Real ctrlX CORE X7** | amd64 (x86_64). 0.3.1 since 2026-12-01 (ran 182 h until the update); 0.4.0 since 2026-12-09 10:03 CST: ~17 ms CPU per sample at 5 s. `ctrlx-bmg-umc` installed (18) |
| **ctrlX COREvirtual** | 0.1.0, 2026-10-27; 0.2.0 since 2026-11-12 (multi-hour leak test 2026-11-14, 0.2.0; 0.2.1 not installed: it was off at the end). amd64, 4 cores, ctrlX OS 4.6, snapd 2.72, cgroup v1 hybrid. 176-180 processes, 744-1100 threads. It "runs 4 h at a time" |
| **Build VM** | emulated CPU [#47], 154 processes, 300 threads, 250-500 ms CPU per sample. Local runs and the unit tests |

Last recorded state (2026-11-14, after the multi-hour test):

* X3: 0.2.1, recording switched off again after the test. **67 test files (14 MB) are left on the user's SD card**
  (`/media/mmcblk1p1/ctrlx-system-analyzer/2026-11-14/`); the test leak process is stopped and its script removed.
* COREvirtual: still 0.2.0 (it shut down after its 4 h before 0.2.1 could be installed); the test leak process ended
  with it. Its saved settings still have the history budget of 40 MB.

Older state notes:

* Real CORE: recording switched off after the test. **60 test files (2.3 MB) are left on the user's USB stick.**
* COREvirtual: last recorded version 0.1.0. Its saved settings still have the old history budget of 40 MB. The probe
  snap `ctrlx-plug-probe` from #67 was still installed (recorded 2026-10-30).

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | Leak verdicts: 30-60 min fast leaks; 2026-11-14 slow leaks (2 and 3 MB/h) over 2.7-5.3 h on both devices | tested; days still open | see 1 and "Not tested yet" |
| 2 | An SD card as medium | **tested 2026-11-14** (X3, 5.3 h, read back after an update) | see 17 |
| 3 | The CORE's kernel has no pressure stall information | by design of the kernel [#74] | overview says so (0.1.1) |
| 4 | Device clock days off: every preset range was empty | fixed in 0.1.1 [#75] | "now" from the device; remaining caveat below |
| 5 | "CPU %" of the whole device understates how busy the CORE's app cores are | caveat [#73] | watch cores 0-1 |
| 6 | A sample costs ~4x more CPU on the CORE than on the COREvirtual | caveat [#68] | `collector.threads` off, longer interval |
| 7 | The analyzer's own RSS grows until its history budget is full | by design [#69] | `history.maxMemoryMb` |
| 8 | Short-lived processes made the analyzer grow 55 MB/h | fixed in 0.1.0 [#71] | own series only after >= 60 s |
| 9 | A test leak with deep dips was only "possible" | fixed in 0.1.0 [#72] | envelope with the steadier fit |
| 10 | Read back at 1-minute minimums the same leak was "possible" again (fit 0.48) | fixed in 0.1.1 [#72] | Hampel filter (0.93) |
| 11 | The analyzer's own leak row counted 0 restarts after two | fixed in 0.1.1 | own start event counted |
| 12 | `/proc/<pid>/smaps` is not readable by a strict snap | by design | `sudo cat /proc/<pid>/smaps` over SSH |
| 13 | Without `system-observe`: no PSS, I/O, pressure, AppArmor labels | caveat [#67] | the installer connects the plug, ~3 s after the start |
| 14 | PSS only every 30 s per process | by design [#68] | - |
| 15 | "Tasks" are Linux threads, no scheduler task timing | by design (user, 2026-10-27) | - |
| 16 | History is in RAM by default | by design (user, 2026-10-27) | optional recording on a medium |
| 17 | Recording: ~33 KB/min with threads; FAT32 rounds files up to its clusters | caveat [#76] | `recording.threads` off |
| 18 | `ctrlx-bmg-umc` 5.7.0 on the COREvirtual adds ~4 threads/min; on the X7 it stopped and started every 4.04 h on 12/06-12/07 | finding in another app, follow-up not recorded | - |
| 19 | uPlot was vendored by hand (no Node.js in the build VM) | maintenance caveat [#70] | see below |
| 20 | Not tested yet (list below) | open | - |
| 21 | Opened without the ctrlX menu (an IXON web view, a bookmark): "Session expired or no token - please reopen this app from the ctrlX menu" | fixed in 0.3.0 (login screen, kit.js of template 0.7.0); tested locally only | log in on the page (README) |
| 22 | A 3 MB/h leak whose allocator kept a freed buffer for 5-10 min was only "possible" over 1 h | fixed in 0.2.1 [#123] | rolling window >= 10 min |
| 23 | Anonymous view (setting `access.anonymousView`, 0.3.0): everyone who reaches the device's web server sees the overview, the apps with their processes, the charts, the leak table, the events and the CSV/JSON export without a password | caveat, by design (the user's choice 2026-11-15: everything a view user sees) | off by default; configure role only; read routes only |
| 24 | **Memory grew ~64 B with every Data Layer read of one of the app's nodes** (ctrlxdatalayer `VariantRef`, gotchas #127; first found in ctrlx-ads-connector: +4.4 MB/h with WebIQ reading one node) | fixed in 0.3.1 (`frees_request` of template 0.9.0), see 24 | - |
| 25 | Vertical lines in the charts (events) had no legend: not clear what a green line was (the user, 2026-12-09, ctrlx-bmg-umc's thread chart over 7 days on the X7) | fixed in 0.4.0 (legend row + box at the line); on the X7 + X3 2026-12-09 | Events page |
| 26 | A stop and the start after it, one sample apart, draw on the same pixel on a long range (red under green: looks like one green line, sometimes grayish) | caveat; 0.4.0 shows both in the legend count and the box at the line | Events page; a shorter range |
| 27 | The UI check failed in about 1 of 5 runs at the chart dialog (bare `AssertionError`: read the canvas count before kit.js dropped the large chart) | fixed 2026-12-11, test only | - |
| 28 | Version 0.5.1 on the X7 + X3 (2026-12-11) | smoke test OK on both | see 28 |
| 29 | CSV export of the **system** level always answered HTTP 500 (found 2026-12-12 on the X7, measuring ctrlx-shape-detector) | fixed in 0.5.2; on the X7 + X3 2026-12-12 | before 0.5.2: JSON; see 29 |
| 30 | The web server ignored every `BrokenPipeError` / `ConnectionResetError` of a request (since the first version, for pages closed while they load): a connection the *app* lost gave no log entry and no answer; a page closed at the answer to a missing login still gave a traceback (found by reading the code, gotchas #139) | fixed in 0.5.3 (2026-12-23; on the X7 + X3 since then) | the template's `ClientGone`: only the browser's connection is ignored; tests in `tests/test_web_and_nodes.py`, which fail with the 0.5.2 web server |
| 31 | The web server let only 5 connections wait (Python's default): with many requests at once, the reverse proxy answered HTTP 502 (gotchas #102; found by reading the code, then reproduced on both devices) | fixed in 0.5.4 (2026-12-23; on the X7 + X3 since then) | 64 may wait. On the devices, 10 x 50 requests at once through the reverse proxy: HTTP 502 for 227 of 500 (X7) and 203 of 500 (X3) before, 0 on both now. Build VM, 20 bursts of 50 connections to the Unix socket: 413 of 1000 refused before, 0 now; test `test_many_connections_at_once_are_not_refused`, which fails with the old web server |
| 32 | Version 0.5.4 on the X7 + X3 (2026-12-23) | smoke test OK on both | clean snaps on the **X7** and the **X3** (both OPERATING before and after): `running`, heartbeat, settings kept, `ui_check --device` as admin and kit-view OK, 60 requests aborted through the reverse proxy: no error in the Logbook, the next answer complete. RSS a few minutes after the start: X7 64.3 MB, X3 63.3 MB |

## Details

### 1. Leak verdicts so far

The purpose of the app is to see a **slow** leak over a long range. All recorded verdicts are from short runs with a
test leak far above the threshold (1 MB/h):

| Device | Test leak | Verdict |
|---|---|---|
| COREvirtual, 0.1.0, 2026-10-27 | bash process, ~33 MB/h | "growing" after 30 min, process and app level, `analysis/growing` |
| Real CORE, 0.1.1, 2026-10-30 | bash process, ~34 MB/h | "growing" (fit 0.98) after 30 min, process and app level, `analysis/growing` |
| Real CORE, read back from the USB stick | the same leak | "possible" (fit 0.48), then "growing" (0.93) with the 0.1.1 filter |

**Multi-hour test, 2026-11-14** (user's request: small leaks, especially on the X3). Test process: a bash array growing by
one string every 10 s, capped at 12 MB, ending by itself after 6 h (X3) / 4 h (virtual), plus a 2 MB buffer held for 2.5 of
every 5 minutes (garbage-collector-like teeth; bash copies it once, so ~4 MB in RssAnon). It lives in the SSH session, so
it shows as process `bash` of the app "User sessions". A logger read status, overview and both leak tables every 15 min.

| Device, version | Injected | Range | Verdict (process and app level) |
|---|---|---|---|
| X3 (arm64), 0.2.0 | 2.0 MB/h | 40 min | growing, 2.14 MB/h, fit 0.98 |
| X3, 0.2.0 | 2.0 MB/h | 1.7 h / 3 h / 5.1 h | growing, 1.97 / 1.96 / 1.99 MB/h, fit 0.996 / 0.999 / 0.997 |
| X3, 0.2.1, **read back from the SD card** after the update restarted the analyzer | 2.0 MB/h | 5.3 h | growing, 1.946 MB/h, fit 1.0 (RAM before the update: 1.947, 1.0) |
| COREvirtual (amd64), 0.2.0 | 3.0 MB/h | 40 min / 1 h / 1.7 h | **possible**, fit 0.04 / 0.25 / 0.76 (see 22) |
| COREvirtual, 0.2.0 | 3.0 MB/h | 2.7 h | growing, 2.91 MB/h, fit 0.994 |
| COREvirtual data of 1 h, 0.2.1 rule offline | 3.0 MB/h | 1 h | growing, 3.01 MB/h, fit 0.98 |

Every other app on the X3 was "stable" over the 5.3 h (e.g. `rexroth-automationcore` +0.16 MB/h fit 0.98, below the
threshold; `rexroth-deviceadmin` +0.2 MB/h). The `analysis/growing` node listed only the test leak at the end. Not tested:
a real app's leak, days.

### 22. Allocator plateaus (fixed in 0.2.1) [#123]

COREvirtual, 2026-11-14, the test leak above: glibc (amd64) sometimes kept the freed 4 MB buffer for 5-10 min instead of
handing it back, so the bottom of the teeth stayed high for one or two periods (8:16-8:21, 8:56-9:01, 9:06-9:09 CST). The
rolling window was 1/12 of the range - 5 min over 1 h - and followed those plateaus: fit 0.42, "possible", until the range
reached ~2.5 h. On the X3 (arm64) the buffer came back every time (fit 0.99 from 40 min on). 0.2.1: the window spans at
least 10 min (and at most a third of the points): the COREvirtual's 1-hour data then gives 3.01 MB/h, fit 0.98. Test
`test_allocator_plateaus_longer_than_the_window_are_bridged` fails with the old rule.

### 3. Kernel differences [#74]

`/proc/pressure` is missing on the CORE's kernel; the COREvirtual has it. 0.1.1 says so on the overview instead of blaming
the `system-observe` plug (`collector.pressure`: ok / missing / unreadable).

The CORE runs cgroup v2 (`/proc/<pid>/cgroup` has only the `0::/system.slice/<unit>` line), the COREvirtual cgroup v1 hybrid
(`1:name=systemd:` line). The app has to read both.

### 4. Device clock [#75, #45]

NTP inactive: 7 days behind on 2026-10-30, 14 h on 2026-10-22. A page that computes "the last hour" from the browser's
clock gets an empty range from device-stamped data. 0.1.1: `serverTime` in `/status`, ranges from that, a note says how far
the clock is off. **Remaining caveat:** samples, the date folders and the `time` column on the medium carry the device's
clock, so they are as wrong as the clock is. The clock being set while the analyzer runs: see "Not tested yet".

### 5. Cores on the real CORE [#73]

Kernel command line `irqaffinity=0 rcu_nocbs=2-3 nohz_full=2-3`. Every normal process runs in the cpuset 0-1
(`Cpus_allowed_list: 0-1`, `nproc` says 2, `nproc --all` 4). Cores 2-3 belong to the automationcore's real-time threads
(sysHwWdg FIFO 90, schedMain FIFO 89, SystemHandlerHP RR 91, ...). `/proc/stat` lists all 4.

### 6. Cost of a sample [#68]

| Device | Processes / threads | CPU per sample | at 5 s |
|---|---|---|---|
| Real CORE, 0.1.1 | 213-215 / 425-437 | 122-136 ms (#68: 123-136 ms at 215 / 431) | 2.4-2.7 % of one core |
| COREvirtual, 0.1.0 | 176-180 / 744-1100 | 29-36 ms | 0.6 % |
| Build VM | 154 / 300 | 250-500 ms | - |

`smaps_rollup` (PSS) is the expensive file: the kernel walks the process's page tables (123 ms of a 400 ms sample in the
build VM for 22 processes), hence every 30 s. With `collector.threads` off a sample reads only the processes; that cost
is not recorded. The app shows its own cost (*Sampling* pill, `collector/sample-cpu-ms`). For the code: read `/proc` files
with one `os.read` (a second read just to see EOF doubled the syscalls) and look keys up with `bytes.find`.

### 7. The analyzer's own memory [#69]

`array` rings allocate their full capacity at once: ~760 series are 22 MB right after the start. The app needs ~45 MB RSS
without its history.

| Device | Budget | RSS |
|---|---|---|
| COREvirtual, 0.1.0 | 40 MB | 60 MB after 2 min, 68.5 MB from 40 min on (23.5 MB history, 906 series), flat for the last 25 min of the test |
| Real CORE, 0.1.1 | not recorded (default 28 MB) | 52 MB after 2 min, 57 MB after 35 min |
| X3, 0.2.0, 2026-11-14 | 28 MB (25.0-25.5 MB used, 0 refused) | 66 MB at 1 h, 70.2-70.6 MB from 1.7 h to 5.1 h: **flat for 3.5 h** |
| COREvirtual, 0.2.0, 2026-11-14 | 40 MB (24.6-24.9 MB used) | 65.6 MB at 1 h, 70.6 MB at 3 h, still rising ~0.5 MB/h while its history stayed flat - shut down after 4 h, cause not found |

The default budget is 28 MB so that ~45 + 28 = ~73 MB stays below the App Guide's 75 MB. That sum is an estimate: **no
recorded test reached a full budget**. The COREvirtual's saved 40 MB would allow ~85 MB by the same sum, also not
measured. The leak table says "this app · history fills its budget" for its own row.

### 8. Short-lived processes [#71]

COREvirtual, 2026-10-27, before the fix: a test loop started `sleep 10` every 10 s. Each lived through 2 samples and got its
own series: 6 metrics x ~35 KB of rings = ~210 KB per `sleep`. The analysis flagged the analyzer itself as "growing" (anon
15 → 61 MB in 30 min), correctly; the budget would have stopped it at 40 MB. Fix: own series only for processes and threads
that have run for >= 60 s; ended processes with too little data are left out of the leak table (there were 118 `sleep` rows).

### 9-10. The envelope of the leak analysis [#72]

Test: a bash loop appending 20 KB to a string every 10 s. Not a straight line: steady growth (0.4 → 17.5 MB in 30 min,
~33 MB/h) with single samples far below (6.5 / 4.7 MB) when glibc hands freed memory back.

| Method | Data | Fit |
|---|---|---|
| rolling minimum | this leak, COREvirtual | 0.74, only "possible" |
| rolling 10th percentile | this leak, COREvirtual | 0.97 |
| rolling 10th percentile | regular GC saw teeth | 0.76 (rolling minimum: 0.996) |
| both, the steadier one (0.1.0) | 1-minute minimums read back from the stick on the real CORE, 30 points | 0.48 |
| + downward-only Hampel filter (0.1.1) | the same | 0.93 |

Hampel: value < median - 3 MAD of its 7 neighbours → median (`analysis.despike`). Saw teeth, restart drops and flat series
are unchanged. Other leak shapes: not tested.

### 12-13. What the plugs give [#67]

Tested 2026-10-27 with a throwaway probe snap on the COREvirtual, and the installer's connecting confirmed on arm64
[#74]. `snap connections` shows both plugs as `manual`, no `snap connect` needed (the user's condition for building the
app); neither is in the installer's denylist (`/snap/rexroth-deviceadmin/current/denylist.json`, 78 entries).

**Order**: the daemon starts with both plugs NOT connected; ~3 s later the installer connects them and restarts the service.
The app must not cache "no access" from its first seconds.

Readable from `/proc` of other processes without the plug: the PID list, `status`, `stat`, `statm`, `cgroup`, `cmdline`,
`task/` + `task/<tid>/stat`, `fd/` count, `/proc/stat`, `/proc/meminfo`. Only with the plug: `smaps_rollup`, `io`,
`attr/current`, `schedstat`, `/proc/pressure/*`. `/media` needs `removable-media`.

The README says the app still works without `system-observe`. The probe supports that; running the app itself on a device
without the plug is not recorded.

### 17. Recording on a USB stick [#76]

Real CORE, 2026-10-30. The stick (FAT32, mounted in Settings > Storage) appears as `/media/sda1`, named after the block
device, not the label, with `vfat` options `fmask=0022,dmask=0022`, owner root: only root may write, which snap daemons are.
`os.path.ismount` is true inside the strict snap with `removable-media`; `os.statvfs` gives size and free.

Measured with threads: ~33 KB per minute, ~47 MB per day (extrapolated). FAT32 rounds each file up to a cluster: `du` 1.3 MB
for 0.6 MB written (58 files, #76). The notes give 60 files, 2.3 MB at the end of the test. All file kinds were written;
after an app restart the range before it came back from the stick (charts, leak table, events).

**SD card, X3, 2026-11-14** (FAT32, 29.7 GB, mounted by the user): appears as `/media/mmcblk1p1` (named after the
block device, like the stick), seen by the app as writable. Recording with threads from 8:12 to 13:33 CST: 67 files,
321 minutes in `system.csv`, 13 MB written (~2.4 MB per hour, ~58 MB per day with threads on this device), 14 MB on the
card. The update to 0.2.1 restarted the analyzer; recording went on (the setting is in app data), and the whole run came
back from the card (leak table above, events: `snapd.snap-repair` starts/stops, the analyzer's start). Not tested: a day
rollover, a full card, pulling the card.

The user's words for the path: `<medium root>/ctrlx-system-analyzer/`. Keep it.

### 18. `ctrlx-bmg-umc` 5.7.0 on the COREvirtual

Found on the way, 2026-10-27: ~4 threads per minute (290 → 767 threads in 2 h). This is not a problem of the analyzer, it is
something the analyzer showed. Whether it was followed up is not recorded. **Still there on 2026-11-14** (COREvirtual,
0.2.0 leak tables): +239 threads per hour, memory "growing" 10.5-19 MB/h over 1-2.7 h.

**X7, 2026-12-06/07** (0.3.1 events, read 2026-12-09 before the update to 0.4.0): service `bmg-umc` *stopped* and
*started* 7 times, every 4.04 h from 12/06 09:09 to 12/07 09:23 CST, each time gone for one sample (5 s); none before
or after up to 12/09. Its thread count went 22 → 23 and back (the user's screenshot, see 25). Cause not looked into.

### 19. uPlot [#70]

The build VM has no `node` or `npm`. uPlot 1.6.32 (MIT, 51 KB) came from the npm registry: `curl
https://registry.npmjs.org/<pkg>` gives the versions and the tarball's `dist.integrity` (sha512, base64); download the
tarball, compare the hash, copy `dist/*.min.js` + CSS into `www/vendor/`, and add a fossinfo entry with the LICENSE text. An
update of uPlot means repeating that.

### Test note

0.1.1 changed the UI scenario: on a device an app's chart may be empty.

### 24. Memory growth with every Data Layer read (fixed in 0.3.1, 2026-12-01)

Every read of one of the app's Data Layer nodes leaked ~64-72 B of native memory: `ctrlxdatalayer` 3.5.0 / 3.6.0
`ProviderNode` wraps a callback's request data in `VariantRef(c_data)`; a read has none, so a new native variant
is created that nothing deletes (gotchas #127; found in ctrlx-ads-connector 0.2.0 on the X7 2026-11-25: +4.4 MB/h
while WebIQ read one node about 10 times a second). The app only grows while a Data Layer client reads its nodes
(an HMI, WebIQ, a PLC, the REST API) - its own web page uses the app's web API, not the Data Layer. Fix in 0.3.1:
`frees_request()` from template 0.9.0 closes the request data after every create / read / write (unit test
`test_request_data_freed`: the fake `ctrlxdatalayer` hands over `VariantRef` like the real one and counts the
unfreed ones; it fails without the fix). Writes through the fix: unit tests; on a device only the template's
(X7 + COREvirtual, 2026-12-01).

Measured 2026-12-01 with clean builds: 2500 REST reads of `ctrlx-system-analyzer/status/heartbeat` (6 threads, 30-60 reads/s)
unless noted, the app's RssAnon over SSH before / after, 60 s without reads before and after as a control
for the app's own growth (a throwaway script; the commands below). Status API, Data Layer connection and the
Logbook (no error lines) checked with each new version.

| Device | Version | RssAnon during the reads | B/read |
|---|---|---|---|
| X7 | 0.3.0 (3000 reads, ~2.5 h after its start) | +192 kB (+20 kB in 70 s idle) | 66 gross |
| X7 | 0.3.1 (8000 reads, 10 threads, 120 s idle before / after, 25 min after its start) | +184 kB; idle +164 / +84 kB in 120 s | 4.3 |
| COREvirtual | 0.3.1 (8000 reads, as on the X7, ~1 h after its start) | +172 kB; idle +100 / +44 kB in 120 s | 2.8 |
| X3 | 0.3.1 (8000 reads, 10 threads, 120 s idle before / after, ~10 min after its start) | +292 kB; idle +224 / +128 kB in 120 s | 4.9 |

The app grows by itself for a while after a start (its RAM history tiers fill): 1 min after the start +760 kB in
60 s, 25 min after it ~+1 kB/s. 2500 reads are lost in that, so the analyzer was measured with 8000 reads and
two idle phases of 120 s; the old leak would have added ~500 kB to those 8000 reads.

```bash
../../tools/ctrlx.py --device x7 ssh 'grep RssAnon /proc/$(systemctl show -p MainPID --value snap.ctrlx-system-analyzer.service.service)/status'
../../tools/ctrlx.py --device x7 dl-read ctrlx-system-analyzer/status/heartbeat      # one read; repeat a few thousand times
```

### 25. Event lines without a legend (fixed in 0.4.0, 2026-12-09)

The charts draw every event in the range as a vertical line with a triangle on top, colored by type (started green,
restarted orange, stopped red, updated and the analyzer's own start gray, marker blue), but nothing on the chart said
so - only the Events page listed them. The user's screenshot (2026-12-09, ctrlx-bmg-umc · Threads and processes over
7 days, X7) had seven lines on 12/6-12/7, green ones and grayish ones. They were 7 *stopped* + *started* pairs of the
service `bmg-umc`, 4.04 h apart, each pair 5 s (one sample) apart (the X7's event list, read before the update; 18):
on a 7-day chart both lines land on the same or the next pixel, the green one drawn over the red one - green, or a
red/green mix that looks gray (26). 0.4.0: a legend row under the chart names the types in it with a count ("service
started ×7, service stopped ×7"), and the mouse at a line shows type, time, app and text of every event within 5 px -
so such a pair shows both. A service whose processes are all replaced between two samples is one *restarted* event;
one that is gone for a sample or more is *stopped* + *started* (collector.py).

### 27. Flaky UI check at the chart dialog (fixed, test only, 2026-12-11)

`python3 tools/ui_check.py apps/ctrlx-system-analyzer` failed in about 1 of 5 runs (App Build Environment VM) with a
bare `AssertionError` at `tests/ui_scenario.py` `chart_dialog`: `#chart-view-plot canvas` count was not 0 right after
Esc closed the large chart. kit.js removes that chart in the dialog's `close` event, which comes after
`#chart-view[open]` is gone (gotchas #133), so the scenario read it too early. Fix: it waits for the canvas to be
detached. 6 of 6 runs OK afterwards. Found with a scratch copy of `ui_check.py` that prints the traceback.

### 28. Version 0.5.1 on the devices (2026-12-11)

Clean amd64 + arm64 snaps (built in the VirtualBox build VM, gotchas #134; snap check 0 errors), installed with
`tools/ctrlx.py install --service` on the **X7** (amd64, SERVICE before and after) and the **X3** (arm64, OPERATING
before and after): state `running`, heartbeat increasing, `settings.json` in app data, Logbook without errors,
`snap services` active, `ui_check.py --device` as admin and as the test user kit-view (`--role reader`) OK on both.
RSS from the System Analyzer a few minutes after the start: X7 59.4 MB, X3 59.2 MB. No leak run, no recording to a medium.
Not done this round: configuration save/load, reboot, writes by the test users kit-operate / kit-configure.

### 29. System-level CSV export: HTTP 500 (fixed in 0.5.2, 2026-12-12)

Found 2026-12-12 on the **X7** (0.5.1) during a 15-minute performance run of ctrlx-shape-detector: `GET
/ctrlx-system-analyzer/api/v1/export?level=system&format=csv&from=..&to=..` (and the page's Export with "System" +
CSV) always answered 500. The journal (`tools/ctrlx.py --device x7 ssh 'sudo snap logs -n 50 ctrlx-system-analyzer'`)
showed `IndexError: list index out of range` at `src/app/queries.py` line 173 in `export()`. Cause: the CSV branch
built the id columns of all four levels in one dict for every row and then picked one; for the system entity `sys`,
`entity.split(".")` is `["sys"]`, so the processes/threads entries' `parts[1]` failed before the pick. `format=json`
returns before that code, and the apps, processes and threads levels have a second part, so only system + CSV broke.
It was there since the first version (0.1.0); the unit test only exported the system level as JSON.

Fix in 0.5.2: `_id_cells()` builds only the requested level's columns. New unit test
`WebApiTest.test_export_csv_every_level`: all four levels as CSV (200, header, at least one row, every row as wide as
the header); it failed with the same `IndexError` on 0.5.1. Workaround before 0.5.2: export the system level as JSON.

**On the devices, 2026-12-12**: before the update both answered 500 to the system CSV export (0.5.1, last 10 min) -
the **X7** and the **X3** (the X3 too, so not device-specific). Clean amd64 + arm64 0.5.2 snaps (snap check 0 errors,
`fossinfo.json` unchanged by `foss_from_prime.py`), installed with `tools/ctrlx.py install --service` on the **X7**
(amd64) and the **X3** (arm64), both OPERATING before and after. Smoke test on both: version 0.5.2, `snap services`
active, heartbeat increasing, `settings.json` in app data, 11 Data Layer nodes, journal without errors since the start
(the only traceback is the 0.5.1 reproduction before the install), `ui_check.py --device` (admin) OK. Export of the
last 10 min a minute after the start, all **HTTP 200**: system CSV X7 6 rows / X3 9 rows (35 columns, all 4 cores; the
X3's pressure columns are empty, no PSI in its kernel [#74]), apps, processes and threads CSV and system JSON too;
every row as wide as its header. RSS of the analyzer a minute after the start: X7 57.9 MB, X3 57.4 MB.

## Not tested yet

* **0.5.4** (32): configuration save / load, reboot, the test users kit-operate / kit-configure.
* **0.5.0** (2026-12-09: the charts on `Kit.chart`, Start / Pause and Reset zoom per chart, kit.js / kit.css of
  template 0.10.0): `check.sh` and `ui_check` locally; clean amd64 + arm64 snaps installed on the **X7** and the **X3** 2026-12-10: state, heartbeat, settings kept, log clean, `ui_check --device` (admin) OK on both (overview, apps,
  leaks, events; 27 apps on the X7; RSS 58.6 / 55.8 MB). Not tested on a device: the large view with days of data
  (both analyzers restarted with the install, so only minutes of history).
* **0.4.0** (expand button, presets grayed out by the data, Custom, event legend and box; 2026-12-09): `ui_check`
  locally and the user's UI check on the dev page; clean snaps installed on the X7 (amd64) and X3 (arm64) 2026-12-09:
  status, Data Layer (11 nodes), log, `ui_check --device` (admin tour) OK; right after the start only 15 min is
  selectable. Not yet: the presets once days of data exist and with a medium's older recording, the box with many
  events close together (lists up to 4), the 0.4.0 snap on the COREvirtual.

* **The anonymous view and the user button** (template 0.8.0, 2026-11-15, in 0.3.0): unit tests (`AnonymousViewTest`)
  and `ui_check` admin + `--role reader` locally only - not through the device's reverse proxy, where `/public/v1` is
  unrestricted, and not through IXON.
* **0.3.0 on a device** (login screen, *Log out*, 401 → login; kit.js of template 0.7.0, 2026-11-14): tested locally
  only - unit tests (`tests/test_login.py`: `/public/v1` 404 when off, also with a forged admin token) and `ui_check
  --role reader` with the identity manager simulated in the browser. Not built, not installed. The same kit.js / kit.css
  were tested in AMR Fleet 1.1.0 on the X7 and X3 against the real identity manager and through a real IXON web view
  (the user, 2026-11-14). Open here: the page through the reverse proxy without a token, the real identity manager, a
  token expiring while the page is open, an export after a new login.
* **0.2.0 on a device** (kit UI, three roles): **amd64 done on the COREvirtual 2026-11-12**: settings and plugs (system-observe, removable-media)
  unchanged by the update, Data Layer and log clean, 61.7 MB a few minutes after start; roles through the API with
  kit-view / kit-operate / kit-configure (settings 403/403/200, marker 403/200/200 through `/events` and through
  `PUT /values/events/marker` - four test markers "role test ..." are in the event list); `ui_check --device virtual` as
  admin and the three test users OK. The RAM history starts again at the update (RAM only, as designed).
  **arm64 on the real CORE X3 2026-11-12**: the X3 had none of the apps any more (installed fresh, `--service`, about
  200 s each; the app data of 2026-11-05 was still there and loaded); plugs connected by the installer, Data Layer and
  log clean, the same role checks through the API as on the COREvirtual all as expected, `ui_check --device x3` as admin
  and the three test users OK. `system-observe` and `removable-media` connected by the installer; 64.0 MB a few minutes after
  the start, 70.0 MB after about 50 min (history filling its budget, 7); markers per role through `/events` and
  `PUT /values/events/marker`.
* **Multi-day ranges**: multi-hour tested 2026-11-14 (5.3 h on the X3, 2.7 h on the COREvirtual, 1-minute tier from 2 h on).
  Not tested: the 1-minute and 10-minute tiers over their full lengths (24 h, 7 days), the 30-day range, a verdict from them.
* **A leak of a real app** (the test leaks are synthetic; 2 MB/h is the slowest tested, twice the 1 MB/h threshold).
* **0.2.1 on the COREvirtual** (it was off at the end of the test; the rule was checked offline on its data).
* **Long recordings**: 60 files in a test. Day rollover (new date folder), a stick filling up, the ~47 MB per day: not
  measured over a day.
* **A full history budget** on either device, so RSS at the default 28 MB (see 7).
* **0.1.1 on the COREvirtual**: last recorded there is 0.1.0.
* **The device clock being set while it samples or records** (date folders, ranges): not recorded. A clock set on the
  real CORE on 2026-10-31 hit a Data Layer remote (#77); the analyzer was not part of that record.
* **Read-back after a reboot**: the README says yes, the recorded test is an app restart.
* **Medium problems**: pulled or not yet mounted (retried every minute, up to 60 minutes wait in RAM): not recorded on a
  device.
* **Settings**: `collector.threads` off, `recording.threads` off, `leak.metric` rss or pss on a device: not recorded.
* **Update events** (a snap whose processes run from a new revision): not recorded on a device. Restarts were seen.
* **`events/marker` from a PLC**: Data Layer nodes checked, a PLC write not recorded.
* **Read-only user on a device**: not recorded.
* **The app without `system-observe`** (see 12-13).

## Diagnostics

From the kit root (where only the file or the value was recorded, the command is the usual form):

```bash
python3 tools/ui_check.py apps/ctrlx-system-analyzer --device x3
tools/ctrlx.py --device x3 dl-read ctrlx-system-analyzer/collector/sample-cpu-ms     # own cost per sample
tools/ctrlx.py --device x3 dl-read ctrlx-system-analyzer/analysis/growing            # growing apps, last leak.nodeWindowMinutes
tools/ctrlx.py --device x3 dl-read ctrlx-system-analyzer/recording/state             # off, waiting, recording, error
tools/ctrlx.py --device x3 dl-read ctrlx-system-analyzer/apps/summary
tools/ctrlx.py --device x3 api GET /ctrlx-system-analyzer/api/v1/status              # serverTime
tools/ctrlx.py --device x3 ssh 'snap connections ctrlx-system-analyzer'              # both plugs "manual" [#67]
tools/ctrlx.py --device x3 ssh 'nproc; nproc --all; grep Cpus_allowed_list /proc/self/status; cat /proc/cmdline'   # [#73]
tools/ctrlx.py --device x3 ssh 'stat -fc %T /sys/fs/cgroup; ls /proc/pressure; timedatectl'    # cgroup2fs, PSI, clock [#74, #75]
tools/ctrlx.py --device x3 ssh 'sudo cat /proc/<pid>/smaps'                          # where inside a leaking process memory grows
tools/ctrlx.py --device x3 ssh 'du -sh /media/sda1/ctrlx-system-analyzer'            # recording on the stick [#76]
tools/ctrlx.py --device x3 ssh 'du -sh /media/mmcblk1p1/ctrlx-system-analyzer'       # recording on the SD card
tools/ctrlx.py --device x3 api GET '/ctrlx-system-analyzer/api/v1/analysis?level=processes&app=user&from=<epoch>&to=<epoch>'   # leak table of the test process
```

Test leaks (the exact scripts are not recorded; run them on a test device only):

* **Fast leak** [#72]: a bash loop appending 20 KB to a string every 10 s. Expect ~33 MB/h in RssAnon.
* **Slow, capped leak** (2026-11-14, multi-hour test): copy to the device as `/tmp/sa-leaktest.sh`, start with
  `nohup setsid bash -c 'exec -a sa-leaktest bash /tmp/sa-leaktest.sh 5600 12000000 6' >/dev/null 2>&1 < /dev/null &`
  (5600 bytes per 10 s = 2 MB/h, cap 12 MB, ends after 6 h), stop with `kill <pid>` and delete the file:

  ```bash
  add=$1; cap=$2; end=$((SECONDS + $3 * 3600))
  printf -v pad '%*s' "$add" ''
  a=(); total=0; n=0
  while [ $SECONDS -lt $end ]; do
    if [ $total -lt $cap ]; then a+=("$pad"); total=$((total + add)); fi
    n=$((n + 1))
    if [ $((n % 30)) -eq 0 ]; then printf -v buf '%*s' 2000000 ''; fi
    if [ $((n % 30)) -eq 15 ]; then unset buf; fi
    sleep 10
  done
  ```
* **Process churn** [#71]: a loop starting `sleep 10` every 10 s.

Locally:

```bash
cd apps/ctrlx-system-analyzer && APP_DEV_MEDIA_ROOT=/tmp/media ./run-local.sh    # folders in /tmp/media count as media
```
