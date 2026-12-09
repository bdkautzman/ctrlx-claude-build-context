# ctrlx-system-analyzer — System Analyzer for ctrlX OS 4.6

A diagnostic app to install **temporarily**: it samples CPU and memory of the whole system and of
every app (snap), process and thread from Linux `/proc`, keeps them as time series and shows them
over a selectable time range - more detail than the ctrlX OS performance view, and with history, so
that a slow memory leak becomes visible. A leak analysis ranks apps and processes by steady memory
growth (MB/h); restarts and updates are marked in the charts; data can be exported as CSV/JSON.

Built from the kit template (`templates/python-webapp`), Python standard library only. Charts:
uPlot 1.6.32 (MIT, bundled in `www/vendor/`, listed in `fossinfo.json`).

**Known issues, caveats, measurements and what is not tested yet: [KNOWN-ISSUES.md](KNOWN-ISSUES.md)** (working document - keep it current).

## Where the data comes from

| What | Source | Note |
|---|---|---|
| CPU per core, system memory, swap | `/proc/stat`, `/proc/meminfo` | |
| Pressure stall (CPU/memory/I/O waiting) | `/proc/pressure/*` | needs `system-observe` |
| App of a process | cgroup (`/system.slice/snap.<snap>.<app>.service`) | snap services, snapd-started commands/hooks, system services, user sessions, kernel threads |
| CPU per process | `/proc/<pid>/stat` utime+stime | % of **one** core (like `top`); an app = sum of its processes |
| Memory per process | `/proc/<pid>/status`: RSS = anon + file + shmem, swap, peak (VmHWM) | |
| PSS | `/proc/<pid>/smaps_rollup`, every 30 s per process | needs `system-observe`; shared pages split between processes |
| CPU per thread, scheduling | `/proc/<pid>/task/<tid>/stat`: policy (FIFO/RR = real-time), RT priority, nice, last core | the ctrlX real-time tasks (ctrlXAutomation, motionHighPrep, ...) are threads of the automationcore |
| Restarts / updates | a service whose processes are all replaced = restarted; a snap whose processes run from a new `/snap/<name>/<revision>/` = updated | events in RAM (and on the medium) |

**Confinement**: strict, with the plugs `system-observe` (read-only `/proc` of all processes) and
`removable-media` (optional recording). The ctrlX installer connects both by itself - no
`snap connect` needed (tested 2026-10-27, gotchas #67). Without `system-observe` the app still works:
the process list, CPU, RSS split and threads are readable by every strict snap; only PSS, I/O,
pressure and the AppArmor labels need the plug. The per-region memory map (`/proc/<pid>/smaps`) is
not readable by a strict snap at all - to see *where* inside a leaking process memory grows, use
`sudo cat /proc/<pid>/smaps` over SSH.

**Why "anon" for leaks**: `RssAnon` is heap and other private memory - where a leak shows. `RssFile`
(mapped files, libraries) goes up and down with the page cache, `shmem` is shared memory. The
metric is a setting (`leak.metric`: anon, rss, pss).

## History

| Tier | Resolution | Default length | Setting |
|---|---|---|---|
| every sample | 5 s (`collector.intervalSeconds`, 1-60) | 2 h | `history.rawMinutes` (10-360) |
| 1-minute | min / avg / max | 24 h | `history.minuteHours` (1-72) |
| 10-minute | min / avg / max | 7 days | `history.tenMinuteDays` (1-30) - not for threads |

All in RAM, bounded by `history.maxMemoryMb` (default 28 MB: the app needs ~45 MB RSS without its history, the App Guide asks for < 75 MB): when full, series of ended processes
go first, then no new process/thread series are created (apps and system always). Processes and
threads get their own series once they have run for a minute (short-lived helpers only count for their
app); idle threads get none until they use CPU. Min/max per bucket keep short CPU peaks and the
bottom of memory saw teeth visible at any zoom. A query picks the finest tier that reaches back to
the start of the range. The analyzer's own memory therefore grows over the first hours (more
threads get series, ended processes keep theirs until they age out) until the budget is full - its
leak-table row says so ("this app · history fills its budget"); measured on the COREvirtual (40 MB
budget): 60 MB RSS after 2 min, 68.5 MB from 40 min on (23.5 MB history, 906 series) - flat for the
last 25 min of the test.

**External medium** (setting `recording.medium`, chosen in the app's settings drawer, *External medium*): ctrlX OS mounts
USB sticks and SD cards under `/media/<name>` (*Settings → Storage*; on the real CORE X3 a USB stick is `/media/sda1`,
an SD card `/media/mmcblk1p1` - named after the block device, not the label). Every minute the app appends
CSV rows (min/avg/max per metric) to

    <medium>/ctrlx-system-analyzer/<YYYY-MM-DD>/system.csv
                                               /events.csv
                                               /apps/<app>.csv          one row per minute
                                               /processes/<app>.csv     one row per process and minute
                                               /threads/<app>.csv       only with recording.threads

(dates and `time` local, `epoch` UTC seconds; units in the column names: `_mb_`, `_pct_`). Files are
only appended; nothing is written to the internal flash (App Guide 6.2.2). A medium that is not
mounted (yet) is retried every minute, up to 60 minutes wait in RAM. Ranges older than the RAM
history are read back from these files (1-minute resolution), also after a restart or reboot.
Unmount the medium in *Settings → Storage* before pulling it out.

## Leak analysis

For each app (or process) over the selected range: the lower envelope of the memory metric gets a
least-squares line → growth in MB/h and the fit R² (1 = perfectly steady). The envelope: per-bucket
minimum, then over a rolling window of 1/12 of the range (at least 10 min, so memory an allocator keeps for a while
doesn't count) either the minimum (the bottoms of
garbage-collector saw teeth) or the 10th percentile (growth with single deep dips, as a process that
sometimes hands memory back) - whichever gives the steadier line. Single dips far below their
neighbours are filled in first (Hampel filter), which matters at 1-minute resolution.
*growing* = growth ≥ `leak.minMbPerHour` (1 MB/h) and fit ≥ `leak.minFit` (0.8) over at least
`leak.minSpanMinutes` (30 min); *possible* = growth only. A restart inside the range starts the fit
anew after it. "Full in" = available system memory / growth. Thread count growth (threads/h) is
shown too (thread leaks). The Data Layer node `analysis/growing` has the *growing* apps of the last
`leak.nodeWindowMinutes` (60 min).

## Web UI

| Tab | |
|---|---|
| Overview | tiles (CPU, memory, pressure, apps, the analyzer's own load), CPU per core, system memory, the 8 largest / busiest apps, pressure, growing apps |
| Apps | table of all apps (CPU, anon, RSS, PSS, swap, growth over the range); an app: memory/CPU/count charts (optional min/max), its processes; a process: memory/CPU charts, threads with policy/priority/core, up to 8 threads charted |
| Leaks | ranked growth table (apps or processes, metric, app filter); a row: lowest values, average and the fitted trend |
| Events | restarts, stops, starts, updates, markers; add a marker (operate) |

The Overview also has the analyzer's status card (sampling cost, RAM history, tiers, medium). **Settings** (recording
medium with a refresh button that looks for media again, all settings) open in a drawer from the top bar (configure
only). The Apps and Leaks tables sort by a click on a column title: high → low, low → high, unsorted (arrow and bold
title on the sorted column). **The button at the top right of a chart opens it large** in a dialog. Vertical lines in
the charts are events (a triangle on top, the color per type): the row under the chart's legend names them, and the
mouse at a line shows what happened (type, time, app, text). The top bar has a light/dark button;
the help menu has the tutorial and **About** (name, version, author, license, AI note).

**Roles** (0.2.0; the kit's view < operate < configure): **view** (`ctrlx-system-analyzer.web.all.r`) sees every page
and exports; **operate** (`.web.operate.x`) also adds event markers; **configure** (`.web.all.rw`, and the ctrlX admin)
also changes the settings and the recording medium.

Opened without the ctrlX menu (an IXON web view, a bookmark: `https://<core>/ctrlx-system-analyzer/`), the page shows a
login screen for a ctrlX user (or takes the ctrlX UI's login of the same tab). With **Settings → Access → Allow
anonymous view access** on (default off), it shows the overview, the apps with their processes, the charts, the leak
table, the events and the CSV/JSON export without a login instead, view only - to anyone who reaches the device's web
server (the plant network, IXON users); the user button in the top bar logs in. Logged in, the user button shows who it
is and has **Log out**. An expired login brings the login screen back. Since 0.3.0, kit.js of template 0.8.0;
`docs/ctrlx/web-ui-and-reverse-proxy.md` "Login and remote access".

Range bar above all tabs: 15 min … 30 days (a preset longer than the data so far - RAM history or the medium's
recording, `GET /status` `dataSince` - is grayed out), **Custom** for a from/to range, drag across a chart to zoom;
presets follow "now" (refresh every 5 s for 15 min … every 4 min for 24 h). Export: apps, processes,
threads or system for the range as CSV or JSON.

## Data Layer (`ctrlx-system-analyzer/...`)

| Node | Type | |
|---|---|---|
| `status/version`, `status/state`, `status/heartbeat`, `settings/active` | | template |
| `collector/samples`, `collector/sample-cpu-ms` | uint64, float64 | the analyzer's own cost per sample |
| `system/cpu-percent` | float64 | all cores, last interval |
| `apps/summary` | string (JSON) | per app: cpu, anonMb, rssMb, pssMb, threads, processes - every sample |
| `analysis/growing` | string (JSON) | apps growing over the last `leak.nodeWindowMinutes` - every minute |
| `events/marker` | string, writable | write a text (e.g. from the PLC: "test started") to mark the charts and the recording |
| `recording/state` | string | off, waiting, recording, error |

## Cost

| Device | Processes / threads | CPU per sample | at 5 s | RSS |
|---|---|---|---|---|
| real ctrlX CORE (arm64, 4 cores, apps on cores 0-1) | 213-215 / 425-437 | 122-136 ms | 2.4-2.7 % of one core | 52 MB after 2 min, 57 MB after 35 min |
| COREvirtual (amd64, 4 cores) | 176-180 / 744-1100 | 29-36 ms | 0.6 % | 60 MB after 2 min, 68.5 MB from 40 min on |

The app shows its own CPU per sample (*Sampling* pill, Data Layer `collector/sample-cpu-ms`). PSS is
read only every 30 s because the kernel walks the page tables for it. With threads off
(`collector.threads`) a sample reads only the processes. Recording on the real CORE X3 with
threads: ~33 KB per minute on a USB stick (2026-10-30), ~40 KB per minute on an SD card over 5.3 h
(2026-11-14), i.e. ~50-60 MB per day; on FAT32 every file also takes at least one cluster.

**Device clock**: samples are stamped with the device's clock. A CORE without NTP can be days off
(the test CORE: 7 days behind); the page takes "now" from the device, says how far its clock is off,
and shows all times as the device's - also the date folders and `time` column on the medium.

## Develop

    ./run-local.sh                      # http://127.0.0.1:8080/ctrlx-system-analyzer/ - analyzes this machine
    #   there: Alt+click an element -> note in .dev/feedback.json; skill /ui-feedback fixes the notes (dev only)
    APP_DEV_HTTP_HOST=0.0.0.0 ./run-local.sh   # the same, reachable through the VM's port forwarding
    ./run-local.sh --login              # like a page opened without the ctrlX menu: the login screen
    #   users kit-admin, kit-configure, kit-operate, kit-view, kit-none (no permission); password = user name
    APP_DEV_MEDIA_ROOT=/tmp/media ./run-local.sh   # folders in /tmp/media count as media
    ../../tools/check.sh .
    python3 ../../tools/ui_check.py . --narrow
    python3 ../../tools/ui_check.py . --role reader      # / --role operator
    ./build-snap-amd64.sh               # / ./build-snap-arm64.sh

## License

MIT (`LICENSE`). Open source components shipped in the snap: `configs/package-assets/ctrlx-system-analyzer.fossinfo.json`.
