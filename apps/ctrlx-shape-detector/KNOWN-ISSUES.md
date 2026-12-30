# Known issues and caveats - ctrlx-shape-detector

Working document (kit rule, CLAUDE.md "Definition of done"): everything that does not work as expected, works only
with a workaround, is a caveat for users or maintainers, or was not tested yet - with the evidence (device, versions,
measurements, error texts), what was tried and what is still open, so a later analysis can start from here.

* Add an entry as soon as you find something; date it (YYYY-MM-DD) and name the device/setup.
* Fixed or obsolete entries stay: mark them (e.g. "fixed in 0.1.2") instead of deleting them.
* Generic lessons (ctrlX OS, snapcraft, the kit) also go to `docs/ctrlx/gotchas.md` - reference their numbers here.
* Keep "Not tested yet" honest: list what was only tested locally / in unit tests, not on a device.
* "Diagnostics": the commands and snippets that produced the findings, so they can be repeated.

## Test setup

2026-12-11: build VM (amd64, Python 3.12), app 0.1.0 with Aravis 0.8.30 (Ubuntu 24.04 debs in `.dev/aravis`),
PyGObject 3.48.2, OpenCV 4.14.0.94, numpy 2.3.5 (`.dev/pylib`). Camera **Basler acA640-120gc** (serial 22275904,
658 × 492, Mono8, exposure 4 µs - 1 s, gain raw 100-1023, software trigger supported) at 192.168.1.18; **ctrlX COREplus
X7** `x7` (amd64) in its network. The user's test object: gridded white paper with squares, triangles and blobs of
several sizes drawn on it. The camera was taken out of `ctrlx-barcode-reader`'s settings so that app doesn't hold it (7).

## Overview

| # | Issue | Status | Workaround / fix |
|---|---|---|---|
| 1 | Reference point up to 1.1 px off a part's center (gradient threshold, the paper's grid) | fixed in 0.1.0 (before the first build) | now ≤ 0.36 px on rendered gridded paper, see 1 |
| 2 | Results in pixels only, no calibration | by design for 0.1.0 (user, 2026-12) | a PLC converts; ROADMAP "Calibration" |
| 3 | RAM above the kit's 75 MB guideline: 102 MB RSS / 87 MB PSS on the X7 | accepted (user, 2026-12: "ignore the RAM limit") | figures in 3 |
| 4 | `camera.gain` 0 is below the Basler's raw gain range 100-1023, yet accepted without a warning and read back as 0.0 | caveat, open question | pictures are fine (8); what the camera really uses is not known |
| 5 | Taken over from ctrlx-barcode-reader: one controlling app per camera, COREvirtual with port forwarding gets no images, packet delay per device, numpy pinned 2.3.5 | caveats | its KNOWN-ISSUES 2, 3, 4, 7 |
| 6 | Not tested yet (list below) | open | - |
| 7 | Symmetric pattern on a real (not exactly symmetric) part turned beyond 180/n deg: 4.3 px off, or not found | fixed in 0.1.0 (2026-12-11, before hand-over) | each place is also tried in its other n-1 orientations, see 7 |
| 8 | First test on the X7 with the Basler: repeatability, times, Data Layer, roles | done 2026-12-11 | see 8 |
| 9 | Edge matching compares outlines: an outlined square is found as a filled "Square" (score 0.95) | by design (caveat) | `method` = gray values tells filled from outlined; or a min. score above the outline's |
| 10 | A pattern found at another size on a shape of other proportions has no exact position: the square model on a 67 × 63 px "square" has two fits 1-2 px apart | caveat | teach that shape as its own pattern; its score (0.74-0.9) shows the misfit |
| 11 | Tiny parts (22 px, a 42 px pattern at 0.5×) flip between two fits 1.3-2 px and ~3° apart from one picture to the next (1 of 20 in one run, 1 of 2 in another; scores 0.79-0.82 for both) | caveat | teach small parts at their size; larger parts in the picture |
| 12 | 0.2.0 on the X7 and the X3 (first arm64 test): install, smoke test, patterns copied X7 → X3 with Download / Upload | done 2026-12-12 | see 12 |
| 13 | Two devices, one camera: the second app logs `Camera not available: no control of camera (first found)` every few seconds while the other holds the GigE control channel | by design (GigE Vision: one controller) | set the idle device's `camera.source` to `simulated` (or another camera); see 12 |
| 14 | X7 vs X3: time per detection, CPU, RAM over 15 min of back-to-back continuous detection each | measured 2026-12-12 | see 14 |
| 15 | Matching 3-5× faster with the same results | in 0.3.0 (2026-12-23) | see 15 |
| 16 | Method "gray values" with a size range is very slow: 6.6 s per detection on the X7 for the three test patterns (edges: 0.55 s) | open | use the edge method, a narrower size range; see 15 |
| 17 | A gray-value pattern got other points at every teaching / app start: found positions of weak matches (score ~0.67) moved by up to 0.7 px, a borderline object came or went | fixed in 0.3.0 | see 17 |
| 18 | Pictures lost on the network: 2 of 184 on the X3, `image incomplete: timeout`; each ended its detection with an error | worked around in 0.3.1 (tested on the X3 with provoked losses) | taken again up to 2 times, see 18 |
| 19 | A page closed or reloaded while it loads: `BrokenPipeError` / `ConnectionResetError` tracebacks in the Logbook, one per request still on its way (harmless; found in ctrlx-barcode-reader, gotchas #139) | fixed in 0.3.2 (2026-12-23; on the X7 + X3 since then) | the template's `ClientGone`; tests in `tests/test_web_and_nodes.py`, which fail with the old web server |
| 20 | Long-term test of 0.3.1: 6 h continuous on the X3 (Basler) and the X7 (simulated pictures) | OK, 2026-12-23: no error, no restart, no growing memory | see 20 |
| 21 | One extra "Square Pattern" in 18 % of the pictures: a punched hole of the notebook page at the top edge of the picture, score 0.70-0.73 | not an error; a setting: *Search region* without the holes | see 21 |
| 22 | Version 0.3.2 on the X7 + X3 (2026-12-23) | smoke test OK on both | clean snaps on the **X7** and the **X3** (both OPERATING before and after): `running`, heartbeat, settings kept, `ui_check --device` as admin and kit-view OK, 60 requests aborted through the reverse proxy: no error in the Logbook, the next answer complete. RSS a few minutes after the start: X7 105.5 MB, X3 90.2 MB |
| 23 | A more difficult drawing on the X7 with the Basler: 8 hand-drawn circles, 12 other shapes (hatched, crossing, thin) between dashes and glare | done 2026-12-28 | 20 of 20 objects, no false one, in all 774 detections with three sets of patterns; limits (light, hidden parts, size, focus) in 23 |
| 24 | Narrow patterns are searched slowly: the coarse search started at the level the teach *rectangle's* smaller side allows, not the shape's ("Thin line", 16 px wide: 768 ms on the X7, 41 px wide with the same area: 37 ms) | fixed in 0.4.0 (2026-12-28) | the shape's own size decides, see 24 |
| 25 | Hatched (pencil) shapes: score 0.78 in a new picture of the unmoved sheet with the automatic edge contrast | fixed in 0.4.0 (2026-12-28) | the pattern has only edges the search can see: 0.98, see 25 |
| 26 | A pattern taught with a wide rectangle found only one of two parts close together (closer than half the rectangle's narrow side) | fixed in 0.4.0 (2026-12-28) | the shape's own outline decides (`matcher._same_place`); `test_matcher.SamePlaceTest` |
| 27 | Version 0.4.0 on the X7 (2026-12-28) | OK; not yet on the X3 (arm64 snap built, checked) | see 27 |
| 28 | 0.4.0: a narrow pattern in a tight rectangle can miss even its own teach picture | fixed in 0.5.0 (2026-12-29) | at least 20 edge points on the coarsest level, see 28 |
| 29 | Several examples and views of one pattern (0.5.0): what it finds, how specific it is | tested on the X7 and the X3 with two real pictures of one scene (31) | see 29 |
| 30 | *Gray values*: long narrow parts missed, even in their own picture; outline symmetric but the label not | fixed in 0.5.0 (2026-12-29; only tested on the build VM) | see 30 |
| 31 | Version 0.5.0 on the X7 + X3 (2026-12-29) | OK; live camera tested 2026-12-30 (34) | see 31 |
| 32 | 0.5.0: a stick taught with two examples missed at some angles although it would score 0.95-0.99 | fixed in 0.5.1 (2026-12-30) | each direction starts from its own best position, see 32 |
| 33 | 0.5.0 / 0.5.1: combined patterns whose ends look alike (batteries): angle turned by 180 deg by chance, X/Y up to 20 px off, now and then a touching part missed | fixed in 0.5.2 (2026-12-30) | true center + 2-fold symmetry, see 33 |
| 34 | Version 0.5.2 with the live camera on the X7, smoke test on the X3 (2026-12-30) | OK | see 34 |
| 35 | The camera picture on the X7 drifts after switching the camera on: 15 px upwards in 28 min, slowing down | open, not the app: camera or mount | see 35 |
| 36 | A nearly square pattern with *Find mirrored parts* finds a poor mirrored fit (0.79) instead of the good one (0.96) in half of the pictures (0.4.0 - 0.5.2, the user's Cardboard_Test) | open, setting | *Find mirrored parts* off: 60 of 60 good, see 36 |
| 37 | Drawing right after deleting an area: "too few edges" for a moment | fixed in 0.6.0 (2026-12-30) | the preview waits for the end of the drag, see 37 |
| 39 | Version 1.0.0 as one `.app` on the X7 and the X3 (2026-12-30) | OK | see 39 |
| 40 | Result table: *Score* cut off (scroll sideways) with a long pattern name and several views | open, small | from about 14 letters + a view like "Bottom" on, see 40 |
| 41 | Fewer objects when the light changes and the exposure is fixed (X7: 17 -> 10 of the same ferrules) | open, setup | constant light or a new exposure, see 41 |

## Details

### 1. Reference point off the part's center (fixed in 0.1.0, 2026-12-11)

The reference point is the point of the part a result reports. 0.1.0 at first took the gradient-weighted center of
all pixels in the teach rectangle with a gradient ≥ the edge contrast. On rendered parts (`app.simulator.render`,
gridded paper, blur 0.8, noise 2.5) that was up to **1.1 px** off the geometric center (a square at 0°): the
threshold cuts each edge's gradient profile unevenly. Attempts (worst offset over circle, square, triangle,
rectangle, cross; filled and outlined; 0/12/37/45°; x + 0/0.3/0.5 px):

| Variant | gridded paper | plain paper |
|---|---|---|
| gradient ≥ contrast, all pixels in the rectangle | 1.1 px | - |
| + only a band of 3 px around the model's edge pixels | (circle unchanged 0.45) | - |
| band 4 px, no threshold | 0.38 | - |
| + only gradients pointing like the nearest edge pixel's (**0.1.0**) | 0.36 filled / 0.36 outlined | 0.15 filled / 0.32 outlined |
| each band pixel divided by the nearest edge pixel's gradient | 1.14 | - |
| sub-pixel edge points (parabola), weighted by length | 3.7 (outlined triangle: Canny leaves 2 px wide pieces) | 3.9 |
| gradient / gray step ±3 px across the edge | 1.95 (outlined: the step crosses the other edge) | 1.90 |

What is left: an edge counts by its contrast, so where the grid meets a part's edge it counts a little less. Every
detection reports the same point of the part either way (repeatability ≤ 0.1 px typical) - the offset only matters
against an absolute "center" of the part. `tests/test_matcher.py` TeachCenterTest keeps it below 0.4 px.

### 3. RAM

X7, 2026-12-11, System Analyzer (`apps/summary`), 3 patterns (Square with size range 0.45-1.7, Triangle, Blob),
658 × 492 Mono8, history 50: idle after 20 detections **RSS 102.2 MB, PSS 86.9 MB, anon 48.7 MB**, 13 threads;
continuous detection once a second for 60 s (61 results): RSS 102.5 MB, anon 49.1 MB - no growth. CPU 49 % of one core
in that test (detection 490 ms of every second), 0.0 % idle. For comparison ctrlx-barcode-reader on the same X7: RSS
91.5 MB. The top-level score maps (≤ 64 MB, `matcher.TOP_MAP_BUDGET`) were not reached by these patterns.

### 7. Symmetric patterns on real parts turned further than 180/n degrees (fixed in 0.1.0, 2026-12-11)

A symmetric pattern is searched over 360/n degrees only (a square: ±45°). A real part is never exactly symmetric,
so a part turned further was reached through a rotated copy of the pattern that fits it worse. Found with the X7
camera picture (now `tests/data/camera-x7.png`), turned by software in 15° steps, every result compared with where
the part had to go (`test_matcher.RealCameraTest`; script: scratchpad `rotexp.py`, see "Diagnostics"):

| Pattern (taught on the picture) | before: worst over 24 angles | after |
|---|---|---|
| Triangle, 3-fold detected (symmetry score 0.66) | 4.5 px, score 0.72 at 90-210°; **not found** at 225-270° | 0.02 px, 0.01°, score ≥ 0.998 |
| Square, 4-fold (0.93), the taught one | 1.7 px, 3.2° | 0.01 px, 0.02° |
| Square at 0.55× (a 22 px square) | 2.4 px, 5°; not found at 75, 255, 285° | 0.04 px, 0.07°, score 0.96 |
| Blob, no symmetry | 0.01 px, 0.04° | unchanged |

Fix (`matcher.find`): every place that survives the pyramid also goes down the pyramid in its other n-1 orientations
(angle + k·360/n, from the top level, so a copy a few px off is still reached), all are refined, the best fit wins;
the reported angle is still the smallest equivalent. Cost: the Square with size range 230-300 → 270-400 ms (build VM).

### 8. First test on the X7 with the Basler acA640-120gc (2026-12-11)

* Install (device already in SERVICE), app data created, Data Layer 39 nodes, camera opened at once (empty address =
  the first camera found; then `camera.address` = 192.168.1.18): Mono8 658 × 492, packets 1628 B, delay 6 µs (auto),
  single frame per image. No missing or resent packets in 100+ images.
* Exposure: 20 ms (default) gives paper 78 / ink 18 gray levels in the room light; **45 ms: paper 172, ink 41**, none
  saturated - used for all tests. Image 54 ms (45 ms exposure + transfer).
* Teaching through the API like the editor: Square (filled 42 px square, size range 0.45-1.7), Triangle (filled),
  Blob (filled dog-bone). Symmetry detected 4 / 3 / none. Model build 21-370 ms.
* **20 detections in a row** (paper at rest), σ of each found part: position 0.004-0.025 px, angle 0.006-0.036°;
  scores Triangle 0.999, Blob 1.000, taught Square 0.999, other squares 0.81-0.98. Duration 544 ms (535-595): image 54 ms,
  matching 490 ms (Square 391 ms - the size range, Triangle 27 ms, Blob 69 ms).
* Between the first picture and the later ones every part moved +1.85 px in y (the sheet or the camera moved) - the same
  shift for all parts, nothing the matcher did.
* Data Layer: result arrays as ARRAY OF REAL / DINT / STRING / BOOL (`arfloat`, `arint32`, `arstring`, `arbool8`);
  PlcCommand: patterns "Triangle, Blob" → done with 2 objects in that order; execute false resets done; "Hexagon" →
  error, error-text "unknown pattern 'Hexagon'"; an int32 write to execute → `DL_TYPE_MISMATCH`.
* `ui_check --device x7` as admin and as kit-view: OK; the page shows the outlines on the real picture, view = read-only.
* Clean build (`--clean`) installed over it the same evening: patterns and settings kept, detections and PlcCommand as
  before, Logbook without warnings or errors.
* Logbook and journal: no warnings or errors. The device's Data Layer reconnect right after the install (state change)
  was handled (provider back after 25 s).

### 12. 0.2.0 on the X7 and the X3 (2026-12-12)

* Clean builds amd64 + arm64 (`--clean`, ~1-2 min each in the VirtualBox VM), `ctrlx_check --snap` 0 errors both, arm64
  snap: 45 ELF files, all aarch64. FOSS list unchanged (`foss_from_prime --write`).
* **X7** (0.1.0 → 0.2.0, `--service`): running, heartbeat counts, Logbook without errors, camera reconnected at once.
  The 0.1.0 patterns (no `shape` / `polygon` / `color` in their pattern.json) load as rectangles with the palette
  color and find the same 6 objects as before (Square ×4 incl. 0.48× / 1.5×, Triangle, Blob; 663 ms: image 54 ms,
  matching 608 ms). `ui_check --device x7`: OK, version v0.2.0 in the header, Columns / Download / Upload shown.
* **X3** (first install, arm64, ctrlX OS 4.6): running, heartbeat counts, `ui_check --device x3` OK. The X3 reaches the
  camera (ping 0.35 ms). Default settings = first camera found → `no control of camera` while the X7 held it (13).
* **Patterns X7 → X3** through the new routes: `GET /patterns/export` on the X7 (3 patterns, 253 535 bytes) → `POST
  /patterns/import` on the X3: all three added under their numbers 1-3 (`replaced: false, from: n`). Settings then
  differed only in `camera.exposureUs` (X7 45000, X3 20000) → X3 set to 45000.

### 14. X7 vs X3: 15 minutes of back-to-back continuous detection each (2026-12-12)

Setup: app 0.2.0 on both, the same 3 patterns (copied X7 → X3, 12): *Square Pattern* (67 × 62 px rectangle, edges,
all angles, **sizes 0.33-2.5**, min. score 0.7), *Triangle* (min. score 0.5), *Blob*, all edges, all angles, max. 10;
the same paper at rest under the Basler (6 objects found in each picture), Mono8 658 × 492, exposure 45 ms, single
frame per image, `continuous.intervalMs` 10 (= the next detection starts when the last one is done). One device at a
time holds the camera (13): X7 run, X3 run, X7 run again. Times from the app (`/history` every 10 s), CPU / RAM from
the System Analyzer (5 s samples; app CPU in % of one core). Both CPUs: the app may use cores 0-1 only (`Cpus_allowed_list
0-1`; cores 2-3 are `nohz_full` for the real-time side), and the matching runs in one thread.

| | X7 (i7-1185GRE, 2.8 GHz) | X3 (Cortex-A53, 1.2 GHz) |
|---|---|---|
| detections in 15 min | 1472 (97.9 / min) | 182 (12.1 / min) |
| time per detection: median / p95 / max | **611 / 624 / 644 ms** (σ 7) | **5001 / 5470 / 6508 ms** (σ 486) |
| image (45 ms exposure + transfer) | 54 ms | 58 ms |
| matching: Square (size range) / Triangle / Blob | 428 / 59 / 70 ms | 3702 / 582 / 543 ms |
| failed images | 0 (0 missing, 0 resent packets) | **1** `image incomplete: timeout` (84 missing, 47 resent packets; packet delay 40 µs auto, 1520 B) |
| app CPU (one core = 100 %) | 91 % | 90 % (max 106 %) |
| app RSS mean / max, anon mean | 111 / 121 MB, 57 MB | 104 / 115 MB, 57 MB |
| app idle before (RSS) | 104.5 MB | 90.2 MB |
| cores 0 / 1 busy (all apps) | 30 / 70 % | 77 / 73 % (other apps alone: ~53 % of one core) |
| RAM used / available (device) | 3.6 / 12.1 GB | 0.88 / 1.1 GB |

* **The X3 is 8.2× slower** per detection (matching 8.9×, the size-range pattern 8.6×) - about what a 1.2 GHz in-order
  A53 against a Tiger Lake core gives for numpy / OpenCV work. The X7 is very steady (σ 7 ms, no drift over 15 min);
  the X3 varies ±10 % (other apps share its two cores, which ran at ~75 %).
* No memory growth on either (RSS flat over each fifth of the run; the analyzer's `analysis/growing` does not list the
  app). The RSS swings of ±8 MB are the matching's work buffers. RAM is no problem on the X3 either (1.1 GB free).
* The X3's one lost image is the GigE packet loss already known on this X3 from ctrlx-barcode-reader (its KNOWN-ISSUES 2
  and 26: about 1 image in 100, socket buffer under load); the detection reports it (`ok` false, error text) and the
  next one is fine. The X7 lost no packet in 2944 images (two runs).
* The first X7 run (same setup, CPU 90.9 %, RSS 104-120 MB) lost its timings to a System Analyzer bug (its CSV export of
  `level=system` fails with HTTP 500, `IndexError` in `queries.py` line 173 - JSON works); it was repeated.
* What this means: on the X3 the same patterns allow a detection every ~5 s; a narrower size range, an angle range,
  a search region or fewer patterns per detection cut that most (the size range is 74 % of the time). The X7 does
  ~1.6 per second.

### 15. Where the matching time goes, and how 0.3.0 made it 3-5 times faster (2026-12-23)

Setup: the X7's three patterns (14), one still picture of its Basler (4 + 1 + 1 objects), `matcher.find()` alone (no image
grab), run over SSH with the installed 0.2.0 snap's Python / OpenCV on cores 0-1, median of 3-9 runs.

0.2.0: ~50 % of the time was scoring candidates on the finer levels in ~2100 small calls (54 µs each, 9 µs of it OpenCV's
sampling), ~25 % the coarse search (156 angle/size steps, three FFTs each), a large part of that numpy's float32 → float16
conversion (`kept_maps`). 0.3.0 keeps the algorithm and computes it
differently (measured as a prototype first):

| Step | X7 | X3 |
|---|---|---|
| 0.2.0 | 550 ms | 5665 ms |
| all steps without extra RAM ("F": float16 with `cv2.convertFp16`; rotated kernels kept as sparse lists; real FFTs of the smallest exact size, only around the search region, buffers reused, on two threads; all candidates of a level scored in one go; the fits of all candidates in one go) | **124 ms** | **2132 ms** |
| + the kernels' spectra kept in RAM ("F+H", 29 MB for these patterns) - **not built in** (user, 2026-12-23) | 115 ms | 1850 ms |

* Same results, the finished code against 0.2.0's `matcher.py` (both taught and searched; with the fix of 17 in both):
  498 searches (18 pictures: real, turned, darkened + noise, rendered; × 3 patterns × 10 option sets: gray method,
  mirrored, angle range, size range, polarity any, no symmetry, search region, min. score 0.5, ...; gray with sizes on
  9 of them), 907 objects, no other count, differences < 1e-8 px / 1e-7 deg / 1e-6 score. Control: a barely blurred
  picture is reported (0.04 px). `tests/test_matcher.py` FastPathTest checks the batched code against the plain formulas.
* Every option set gets faster on the X7 (3.9-5.2×), except the gray method: 6.6 → 4.9 s. It compares up to 2400 pixels
  per pose (edges: 80-165 points here); needs its own work (fewer points = other results), no pattern uses it now.
* RAM (PC, matcher only): peak 86 → 89 MB; a 5 megapixel picture 385 → 410 MB (time 1301 → 691 ms).
* No gain: climbing to the best neighbour instead of the full local scan, merging candidates with the same pose (there
  are none), the scoring split over two threads, `OPENBLAS_NUM_THREADS` 1 or 2.
* Trap: `cv2.idft(..., nonzeroRows=n)` does not skip output rows, it ignores input rows (wrong maps); on the forward
  `cv2.dft` it is exact.
* The figures above were measured without the snap's `MALLOC_MMAP_THRESHOLD_`; with it, as the app runs (same still
  picture): X7 545 → 140 ms (3.9×), X3 6.6 → 2.8 s (2.4×, the X3 was busier that hour).

**Installed 0.3.0** (2026-12-23, both devices, clean builds; settings unchanged, no error in the log, `ui_check --device`
OK), detections one after the other through the app's API, 0.2.0 an hour before:

| | X7, Basler, paper at rest, 15 detections each | X3, simulated camera, 8 / 10 detections |
|---|---|---|
| matching, median (min-max) | 666 (625-687) → **147 (140-200) ms** | 6636 (4815-9865) → **2496 (2232-3546) ms** |
| Square / Triangle / Blob | 541 / 54 / 71 → 101 / 24 / 21 ms | 5943 / 207 / 466 → 1932 / 112 / 372 ms |
| whole detection | 721 → 202 ms | 6746 → 2615 ms |
| found | 4 + 1 + 1 in every picture, both | 6-8 squares → 8 (other random pictures) |
| RSS / anon | 105 / 50 MB | 91 / 42 MB |

* 4 fresh pictures per device, the device's result against 0.2.0's matcher on the very same picture: 24 + 32 objects, the
  same ones, largest difference 0.0005 px / 0.0005 deg (the rounding of the reported values). Between the two X7 runs all six
  objects had moved together by 0.05-0.2 px: the paper or the camera, not the matcher.

**0.3.0 on the X3 with the Basler** (2026-12-23, device clock 11:29-11:41; the X7's `camera.source` set to `simulated`
meanwhile, afterwards both settings restored and compared as identical):

* 15 single detections: 6 objects (4 + 1 + 1) in each, matching median 2492 ms. 4 pictures against 0.2.0's matcher on the
  same pictures: 24 objects, largest difference 0.0005 px. Positions = the X7's within 0.04 px for four of the six
  objects, 0.2 px for the other two.
* Speed, the fair comparison (0.2.0 and 0.3.0 alternately, 3 × each, on one picture of this camera, the snap's environment):
  5838 → 2678 ms, **2.2×**. The 2.7× above came from random simulated pictures.
* 10 min continuous, 184 results: 6 objects in all 182 good pictures; matching 2.4-2.7 s in the undisturbed minutes, up
  to 9.6 s at 11:32-11:36, while someone else installed `ctrlx-datalayer-tools` (`snap changes`). App CPU mean 76 %, RSS
  102-113 MB, no growth.
* **2 failed pictures**, both `image incomplete: timeout`, one after the other at 11:31:20-21 (195 packets missing, 369
  resent). The second loss made the app raise its automatic packet delay from 40 to 60 µs, and the 178 pictures after it were
  all good - at 60 µs. ~40 s later the install above began, so its upload may have played a part too (neither is proven). The image is taken while no matching runs, so 0.3.0's second thread does not compete with it. The rate
  (2 of 184) is in the range of 0.2.0's (1 of 182, 14); telling them apart needs hours.
* The whole picture moved by 0.7-1.1 px four times during the tests (all objects together): the setup was touched. The
  scatter without that common shift: 0.1 px (x), 0.03 px (y).

### 17. Gray-value patterns were not taught repeatably (fixed in 0.3.0, 2026-12-23)

Found by the comparison of 15: two libraries with the same pattern gave different results, with old and new code alike.
A gray-value pattern larger than 3000 px keeps its 1500 strongest-gradient pixels and 1500 of the others. The order came
from `cv2.magnitude`, whose last bit depends on where the arrays lie in memory (2 different results in 60 runs with the
same picture); of 28500 pixels only 2140 have different gradients, so ties fell differently and other pixels were
picked. Now sorted by the exact squared gradient (sums of whole 1/64), ties in pixel order; test
`test_gray_teaching_is_repeatable`. Edge patterns only differ in the last bit of their points (1e-9 px).

### 18. Incomplete pictures are taken again (0.3.1, 2026-12-23, user's request)

* Before: an incomplete picture ended the detection with an error (X3: 1 of 182 in 14, 2 of 184 in 15; X7: none). The two of
  15 came one after the other, so one retry would not have been enough: `IMAGE_RETRIES` = 2 in `detector.py`.
* Cost: a lost picture took 168-170 ms in 15. The second loss within 20 pictures also raises the automatic packet delay by
  one step (as before), so the third try already runs with it.
* Taken again: detections (PLC, page, continuous) and teach pictures. Not taken again: live pictures (the next one comes
  anyway), `no image within ... ms` (it already waited the whole timeout) and camera errors that last. A detection that
  loses all three pictures counts as one error in a row; three such detections reopen the camera, as before.
* Caveat for moving parts: the used picture is later than the trigger; `result/timestamp`, `grab-ms` and `imageRetries` show it.
* Tested: unit tests with scripted losses (`test_detector.py`, `test_camera.py`); the whole app with Aravis' fake camera and
  buffers reported as `timeout`: one result per request, warning on the page, `failures` counted.
* **0.3.1 on the X7 and the X3** (2026-12-23, `--service`): running, settings and patterns unchanged, `ui_check --device` OK on
  both, no error in the log. X7 with the Basler: 6 objects, matching median 161 ms in the last check (149-208 ms over all 8 detections; 0.3.0: 147 ms).
* **Real losses, provoked on the X3 with the Basler** (`camera.packetDelayUs` too short on purpose, fixed, so nothing raises it;
  only the Triangle searched; settings restored afterwards):

  | Packet delay | Detections | First picture good | Saved by 1 retry | by 2 retries | Error (all 3 lost) | Lost pictures |
  |---|---|---|---|---|---|---|
  | 15 µs | 37 | 22 | 6 | 3 | 6 | 30 |
  | 25 µs | 20 | 11 | 5 | 3 | 1 | 14 |

  So 17 of the 24 detections that 0.3.0 would have ended with an error got their result, at a loss rate of 47 % of the
  pictures. The Basler starts the next acquisition right after an incomplete one; image time 54-100 ms, with one retry
  211-254, with two 370-416, an error after 471-484. Same position with 0, 1 and 2 retries (≤ 0.02 px, 0.01°).
* X3 back on the automatic delay (40 µs), all patterns: 10 detections, no loss, 6 objects, matching median 2555 ms.
* The loss rate at normal settings over hours: 20.

### 20. Long-term test of 0.3.1: 6 hours continuous (2026-12-23, 12:38-18:38)

X3: Basler acA640-120gc, automatic packet delay, all patterns, interval 1 s (a detection takes longer, so one follows the
other). X7: simulated pictures (new random scene each time), interval 10 ms. One sample per minute over REST (358 / 357,
none missing) and the X3's complete history. Settings on both identical to before afterwards.

| | X3 (Basler) | X7 (simulated) |
|---|---|---|
| Detections | 7,090, one every 2.8 s (longest gap 5.8 s) | 164,400, 7.6 per second |
| Ended with an error | 0 | 0 |
| Lost pictures | 27 (0.38 %), each replaced by the first retry | 0 |
| Matching, median / p99 / max | 2753 / 4423 / 5695 ms | 100 / 118 / 191 ms |
| Memory (RSS), median / max; at the end | 109 / 117 MB; 102 MB | 111 / 119 MB; 106 MB |
| Growth of the app's own memory (anon) after the first 30 min | +0.24 MB/h, back at the start value at the end | -0.01 MB/h |
| Threads | 15 | 14-15 |
| CPU, median (100 % = one core) | 91 % | 108 % |

* All 6 objects of the X3's scene were found in every picture. Lowest score of a real object: 0.734 ("Square Pattern" at 474 / 366).
* **Loss rate and packet delay** (X3): the delay went from 40 to 60 µs in the first minute (2 losses) and after 5.2 h to 100 µs (2 losses
  within 20 pictures). 60 µs: 24 lost of 6,185 (0.39 %), evenly spread; 100 µs: 0 of 879 - a hint that it is better, not a proof
  (3 to 4 losses would be expected at 0.39 %). Without the retry of 0.3.1, 27 detections would have ended with an error. With one retry an image
  took 228-322 ms instead of 62.
* **The picture moves slowly**: every object drifted down by 1.1-1.2 px in 6 h (x: ≤ 0.2 px), evenly, so the paper, the camera or its holder, not the
  matching. Worth knowing when the positions are used for measuring.
* Logbook: no error on either device; two warnings on the X3 (the two steps of the packet delay).

### 21. Extra find: a punched hole of the notebook page (found in 20)

"Square Pattern" (minimum score 0.70, sizes down to about half) also matched something at x 14 / y 9, later at x 42 / y 9, in 1,272
of 7,090 pictures (18 %); score 0.700-0.726. Cause (picture of the X7, same camera and scene): the row of punched holes along the top edge of
the notebook page - dark, about 16 px wide, cut by the edge of the picture, so at that size nearly a small dark square. They came and went
with the slow movement of the picture (from 2.5 h on; at most 404 of 583 pictures in half an hour). Not an error of the matching:

* Best: a *Search region* for the pattern that starts below the holes (y ≥ 40 px).
* Or a smallest size above the holes - then the small real square (scale 0.51, score 0.734 at worst) is not found either.
* A higher minimum score is a weak separation here: 0.726 (hole) against 0.734 (real square). The user deleted these patterns on the X7 on 2026-12-28
  (new drawing, 23); the X3 still has them.

### 23. A more difficult drawing (2026-12-28, X7, app 0.3.2, Basler acA640-120gc)

The user's new sheet: a frame with 8 hand-drawn circles (22-28 px, some oval), a filled and an outlined bar that cross, a second
filled and a second outlined bar, a curved bar, a hook, a triangle and a flat triangle on the frame, a cross mark, a zigzag, a squiggle and
a thin line, many short dashes in between, a scribble outside the frame and glare on the left. 658 × 492, exposure 45 ms
(paper 236, ink 66: the room was brighter than on 2026-12-11), paper at rest. 13 patterns: one circle, 12 shapes.

| Set of patterns | detections | objects | matching (median) |
|---|---|---|---|
| 1: tight rectangles, circle "round" with size 0.7-1.3, min. score 0.6 | 41 | 20 of 20 each | 1,392 ms (Thin line 779) |
| 2: rectangles ≥ 81 px, circle with all angles, size 0.85-1.15 | 124 | 20 of 20 each | 300 ms |
| **3: rectangles ≥ 41 px (kept on the X7)** | 64 | 20 of 20 each | **407 ms** (Circle 108, others 13-39) |

Repeatability with set 3: σ ≤ 0.021 px and ≤ 0.009° for the 12 shapes. Circles: the oval ones have two fits half a turn apart, the
worst (271, 382) jumps by up to 1.5 px (its score 0.66-0.73, the lowest of all).

**Circles** (one taught, all 8 wanted): default settings find 1-4 of 8 at min. score 0.7 (depends on the circle taught; the user's own
try: 4), because hand-drawn circles differ in size and are not round. Taught on the circle at (469, 371), *symmetry none*, size
0.85-1.15: all 8 at 0.66-0.99, nearest wrong place inside the frame 0.52 → min. score 0.6. The scribble outside the frame
reaches 0.62 → search region = the frame.

**Limits** (set 3; pictures changed by software, matched by the app's code on the build VM; turned by 67° / 217° and "20 % hidden"
repeated on the X7: the same objects):

| Change | found of 20 | note |
|---|---|---|
| turned, 12 angles over 360° | 20 at every angle | shapes: median error 0.02 px, ≤ 0.03°; circles up to 1.8 px (two fits, see above). Set 1 lost up to 3 circles, set 2 none (24 angles each) |
| real exposure 25 / 30 / 45 / 60 ms (X7) | 20 | 20 ms: 18-19, 15 ms: 13-15, 70 ms: 18, 80 ms: 13-15; 10 ms, 120 ms: 0 (set 2) |
| shadow over the picture down to 30 % / hard shadow edge | 18 / 20 | |
| noise σ 5-20 | 20 | |
| blurred σ 1 / 1.5 / 2 px | 20 / 15 / 4 | |
| each part hidden by 10 / 20 / 30 / 40 % | 19 / 14 / 5 / 1 | min. score 0.5: 20 / 19 / 17 / 13, but about 12 false finds, mostly "Thin line" |
| size ±2 / ±5 / ±10 % without a size range | 20 / 15-18 / 9-10 | with size 0.88-1.12 for all: 20 each |
| sheet tilted 5 / 10 / 15 / 20° | 20 / 19 / 15 / 12 | |

False finds (set 3): none in any unchanged-size picture at min. score 0.7. When the size changed by 5-10 %, 1-2 ("Thin line" on the frame, 0.90-0.99;
"Crossed outlined bar" on the other outlined bar, 0.77). With a size range "Thin line" finds straight pieces of the frame everywhere (9 more
at 0.94-0.97): a straight line has nothing to tell it from others, so give such a pattern a search region and no size range.

During the test the user (or another session) installed another app: the automation core restarted, the provider was back
21 s after the loss, the detector went on running.

**RAM** (13 patterns): 170 MB RSS after the first tries, 219-274 MB with set 1 (tight rectangles: large score maps), then 221-233 MB over 479 back-to-back
detections in 4 minutes with set 3 (all with 20 objects), 222 MB idle afterwards: no growth, but twice the 105-119 MB of the
3 patterns before. What holds it (kernel caches, the teach pictures and test models of this session, heap not given back) is not analyzed. CPU 100-107 %
of one core. After the test the circle's min. score was set from 0.65 to 0.6 (its weakest circle: 0.66): 30 of 30 detections with 20 objects.
With 0.4.0 after a fresh start: 123 MB idle, 124-143 MB while detecting, 124 MB after 191 detections, so the 220 MB came from the many teaching tries and the large score
maps of the narrow patterns (24), not from the 13 patterns.

### 24. Narrow teach rectangles make the coarse search start too fine (found in 23)

`matcher.build_model` stops adding pyramid levels when the rectangle's smaller side falls below `MIN_TOP_SIZE` (10 px) at
that level. A thin line in a tight 16 px rectangle gets one level, so every position and angle is searched in the full picture. The same
area (polygon) in a wider rectangle, X7, same position and score:

| Pattern | tight | 41 px | 81 px |
|---|---|---|---|
| Thin line (16 px) | 743 ms | 37 | 35 |
| Filled bar (34) | 119 | 31 | 20 |
| Outlined bar (34) | 76 | 42 | 28 |
| Crossed outlined bar (30) | 133 | 25 | 16 |
| Tilted black bar (28) | 69 | 17 | - |
| Squiggle (34) | 66 | 24 | 11 |

81 px is too much for thin outlines: "Crossed outlined bar" (1/8 of the size at the top level) was no longer found at
brightness × 0.8 or × 1.15 and at 60 ms exposure; with 41 px it was. The UI warns only when there is no coarse level at all.
**Fix (0.4.0):** the size of the smallest box around the pattern's own edges decides (mean of its two sides ≥ 10 px at a level), so
every rectangle width gives the same levels: all shapes 3 (the triangles 4). An extra rule "edges at a level must be clearly above
the threshold" was tried and left out: without effect up to 1.7 ×, above that patterns lost all coarse levels (3 s each).
Build VM, tight rectangles, automatic contrast: Thin line 946 → 50 ms, Filled bar 168 → 39, Crossed outlined bar 194 → 44, 13 patterns
1,856 → 494 ms; the patterns with 41 px rectangles 591 → 555 ms.

### 25. Hatched shapes and the automatic edge contrast (found in 23)

The automatic edge contrast (15-16 here) lies in the middle of the gradients of pencil hatching: model edges just above it fall
below the search threshold (0.8 ×) in the next picture. Scores in 3 new pictures of the unmoved sheet, X7:

| Contrast | Filled bar | Curved bar | Triangle | Border triangle |
|---|---|---|---|---|
| automatic (15.2-16.4) | 0.76-0.78 | 0.89-0.91 | 0.92-0.93 | 0.90-0.93 |
| 8 | 0.95-0.97 | 0.97-0.98 | 0.96 | 0.97-0.99 |
| 12 | 0.86-0.89 | 0.94-0.96 | 0.93-0.94 | 0.94-0.97 |
| 25 | 0.80-0.82 | 0.68-0.72 | 0.81-0.84 | 0.82-0.85 |

**Cause:** Canny with hysteresis (0.5 / 1.0 × contrast) took edges down to half the contrast into the pattern, the search
ignored everything below 0.8 × - "Filled bar" scored 0.80 even in its own teach picture.

**Fix (0.4.0):** only edges ≥ the contrast are in the pattern, search threshold 0.7 ×. Real pictures, automatic contrast, taught at 45 ms:

| Shape | own picture | 45 ms | 30 ms | 25 ms | 20 ms |
|---|---|---|---|---|---|
| Filled bar | 0.80 → 0.99 | 0.80 → 0.98 | 0.57 → 0.92 | 0.46 → 0.81 | 0.38 → 0.63 |
| Curved bar | 0.93 → 1.00 | 0.90 → 0.97 | 0.70 → 0.92 | 0.57 → 0.80 | 0.43 → 0.63 |
| Triangle | 0.95 → 1.00 | 0.92 → 0.98 | 0.80 → 0.93 | 0.71 → 0.86 | 0.57 → 0.72 |
| Cross mark | 0.97 → 1.00 | 0.95 → 0.98 | 0.87 → 0.97 | 0.82 → 0.94 | 0.69 → 0.84 |

Choice of 0.7: 33 pictures of the new drawing (11 real ones at 10-80 ms, the others turned, darkened, noisy, blurred, resized or partly
covered by software; 660 objects) and 17 of the first drawing (102 objects), found / false finds:

| Search threshold | tight rectangles, automatic | patterns of the X7 (41 px, contrast 8) | first drawing |
|---|---|---|---|
| 0.3.2 (0.8 ×, pattern from 0.5 ×) | 555 / 2 | 589 / 0 | 101 / 0 |
| 0.5 × | 632 / 39 | 643 / 28 | 102 / 6 |
| 0.6 × | 610 / 16 | 629 / 12 | 102 / 3 |
| **0.7 ×** | **581 / 5** | **603 / 3** | **102 / 0** |

Lower thresholds find more in dark and blurred pictures, but let fainter look-alikes in: at 0.6 × "Thin line" matched the frame (0.73) in a real
picture at 30 ms. At 0.7 × no false find in any real or turned picture.

### 27. Version 0.4.0 on the X7 (2026-12-28)

Clean build, installed over 0.3.2 with `--service` (32 s), OPERATING before and after; settings and the 13 patterns kept, heartbeat,
`ui_check --device x7` as admin OK, Logbook without warnings. Same sheet, unmoved, measured right before and after the update:

| | 0.3.2 | 0.4.0 |
|---|---|---|
| 12 shapes, tight rectangles, everything automatic: matching together | 1,252 ms | 407 ms |
| ... Thin line / Crossed outlined bar / Filled bar | 709 / 126 / 114 ms | 54 / 42 / 38 ms |
| ... score of Filled bar / Curved bar / Triangle | 0.83 / 0.90 / 0.90 | 0.96 / 0.96 / 0.97 |
| the 13 stored patterns (41 px rectangles), 25 detections | 20 of 20, 400 ms | 20 of 20, 453 ms |
| real exposure 15 / 20 / 25-60 ms | 13-15 / 18-19 / 20 of 20 | 18 / 20 / 20 of 20 |
| real exposure 70 / 80 ms (paper saturated) | 18 / 13-15 | 17 / 11 |

The room was a little brighter in the 0.4.0 exposure series (paper 134 instead of 122 at 20 ms), which helps the dark and harms the overexposed
pictures; the same stored pictures searched with both versions: dark 39 of 60 instead of 33, overexposed 35 of 40 both. The stored patterns are
13 % slower because the wide rectangles no longer hide places near a better one (26): "Thin line" 30 → 55 ms, "Curved bar" 13 → 26 ms
(one coarse level less).

### 28. A narrow pattern can miss its own teach picture (0.4.0, found 2026-12-29)

A battery (118 x 30 px) in a tight rectangle: "found" everywhere but at its own place; 0.3.2 finds it with 0.99. Cause: since 0.4.0 the coarse search
depends on the size of the edges (24), so this pattern gets a fourth level with only 12-15 edge points (`MIN_TOP_POINTS` = 12) - too few to stand out
from wood grain and lettering, so its place is not among the candidates. Measured with 7 objects x 4 rectangle margins (4-20 px) in one X7 picture:
4 of 28 patterns miss themselves with 12 points, none with 16, 20, 24 or 30 (search time together 1.7 s with 12, 1.8-2.1 s with the others).
The user's patterns on the X7 that day have 57, 36 and 23 points there: not affected. Check: "points" in the pattern's `taught`, last number.
Workaround in 0.4.0: a slightly wider rectangle.

Fixed in 0.5.0: `MIN_TOP_POINTS` = 20. 7 objects x 8 margins (2-20 px) x 2 angles = 112 taught areas: missed in their own picture 16 (limit 12),
6 (16), 2 (20), 1 (26-40). The bench of 24/25 (three sets, 1422 objects) finds the same objects with 12, 20 and 28; 28 is about 10 % slower on the
hatched drawing. A thin line in a 16 px area loses one level (17 points): 83 -> 108 ms. Left: areas that cut through the part's outline (drawn 2-3 px
too small) can still miss it; **Test** shows it at once. `test_views.CombineTest.test_narrow_part_in_a_tight_box_finds_itself`.

### 29. Several examples and views (0.5.0, 2026-12-29)

The user's case: 3 USB sticks (one on its other side) and 4 batteries (label turned to another place) in one X7 picture
(`tests/data/camera-x7-parts.png`) must each be found as the same thing. Compared in 18 copies of that picture (turned in 60 deg steps, darker,
brighter), min. score 0.7, build VM:

| Pattern | sticks found (of 54) | batteries found (of 72) | wrong finds |
|---|---|---|---|
| the user's patterns (one example, 0.4.0) | 30 | 41 | 0 |
| all examples combined | 54, score >= 0.98 | 72, >= 0.84 | 0 |
| sticks: view 1 = 1 + 2, view 2 = 3 | 54, >= 0.79 | - | 0 |
| 3 batteries combined, the 4th unseen | - | 72 with each choice, >= 0.84 | one at 0.70-0.76 with each choice but one |

**A combined pattern is less specific**: it knows mostly the outline. Part of a USB stick matches a "battery" of 3 examples with up to 0.76 (4
examples: 0.64). So min. score 0.75-0.8 for such patterns, or 4 examples; *On all examples* makes it worse (8 wrong finds at 0.70-0.77).
**What it is not**: a statistical model - it does not learn how much a part may vary; sizes that differ need *Find other sizes*.
How it works and why (`views.py`): votes per edge point within 1.5 px (2-3 px tolerance keeps more lettering and finds less), points moved to their
mean place, the darkest example sets the contrast the search uses, at least 75 % of the way around the part must keep edges (else a warning).
Warnings on the page: an example left out, one that matches < 0.7, less than 75 % of the outline shared.
Views are lined up by outline: front / back of the stick differ by 8.0 px along the part, measured from the silhouettes 7.5 px. Two outlines that
don't match (< 0.35) are lined up as drawn, with a warning.
Teaching takes 0.1-0.8 s for 2-4 examples, 2.5 s for 12 (build VM); each view adds its own search time (40-85 ms here).

### 30. Gray values method and long narrow parts (found 2026-12-29 while building 29, present since 0.1)

One battery taught with *Gray values* was not found in its own picture (0.4.0), a USB stick only with polarity *same*. Causes, all fixed in 0.5.0:
the coarse search estimated the contrast below the part with a square window, so for a 134 x 42 px part hundreds of wrong places looked perfect and
the right one fell off the list -> window of the part's own shape, turned in 15 deg steps, and the exact correlation chooses the candidates;
what lies outside the picture counted as black in the fine search -> its mean gray; the symmetry came from the edges only (battery: 2-fold, so
a turned one was searched the wrong way round) -> the gray values must agree. Now one taught battery finds all 4 (0.72-0.99) in 0.8 s instead
of 2 s, all 4 averaged: 0.85-0.97, best wrong place 0.63. Results of saved gray patterns can change (more found; symmetry *automatic*: angles
outside +-90 deg appear when the label is not symmetric). `test_views.CombineTest.test_gray_method_finds_a_narrow_part`.

### 31. Version 0.5.0 on the X7 and the X3 (2026-12-29)

Clean builds (0.4.0 -> 0.5.0 on the X7, 0.3.2 -> 0.5.0 on the X3) with `--service`, OPERATING before and after: `running`, heartbeat, patterns kept,
`ui_check --device` as admin and kit-view OK on both. RSS X7 109 MB, X3 103 MB. The user's three patterns on the X7 find the same 7 objects
(position, angle, score) as 0.4.0 in the same picture.

**Two real pictures**: taught in `tests/data/camera-x7-parts.png`, searched in a picture the X7 took later that day (the scene 9.6 px further up) and in
four turned / darker / brighter copies of that. `teach/preview` + `teach/test`, nothing saved, min. score 0.7; both devices find the same with the same scores:

| Pattern | later picture | all 6 pictures: found, lowest score | combine X7 / X3 | search X7 / X3 |
|---|---|---|---|---|
| sticks 1 + 2, view 2 = 3 | 3 of 3, >= 0.95 | 18 of 18, 0.83 | 0.22 / 3.4 s | 63-96 ms / 0.8-2.9 s |
| batteries 4 + 5 + 6 + 7 | 4 of 4, >= 0.90 | 24 of 24, 0.85 | 0.64 / 7.4 s | 49-83 ms / 0.9-1.9 s |
| three batteries (4 choices) | 4 of 4, >= 0.94 | 24 of 24 each, 0.88 | 0.32-0.38 / 4.3-8.0 s | 47-94 ms / 0.9-3.3 s |
| one battery, no other example | 2 of 4 | 12 of 24 | 0.02 / 0.25 s | 51-86 ms / 1.3-2.3 s |

One wrong place at 0.70-0.71 with batteries 4 + 5 + 7 in 4 of 6 pictures (29: min. score 0.75). **On the X3 every change on the teach page takes
2-8 s with several examples**: teach on the X7 and take the patterns over with *Download* / *Upload*.

**Areas drawn 10 px off** (first try, boxes of the other picture): three batteries then gave "example 3 matches the combined pattern only weakly (0.62)"
and 2 of 4 found. The warning on the page is to be taken seriously: draw the area again.

**PLC start on the X3** (simulated camera, temporary pattern with a square and a triangle as views, deleted afterwards): `commands/detect` done,
`result/view` = [2, 1], `view` / `viewName` in `result/json`, view names in `patterns/list`.

**Camera**: the Basler (192.168.1.18) worked at 17:07 with 0.4.0 and was off the network after the update at 17:10: no answer to ping / ARP from the X7,
not in *Discover* - not the app (it had closed the camera properly). Nothing was taught or detected with 0.5.0 and the live camera.

### 32. Parts that look similar turned by 180 deg: missed at some angles (0.5.0, found 2026-12-30)

Found with the live test on the X7 (34): sticks 1 + 2 combined, picture turned in 2 deg steps: stick 1 missed in 13 of 180 pictures of
`camera-x7-parts.png`, in a second picture 4 of 270 sticks. The six turn angles of 29 had not hit one. On the coarsest level (22 points)
the stick turned the wrong way round scores more (0.67) than the right way (0.55), 2 px (16 px of the picture) beside the right place; both
directions were started from that place, and the right one was too far off to recover. Now (`matcher.HYP_REACH`) each direction starts from its own
best position near the peak: 0 of 180 and 0 of 270. Other patterns unchanged: bench of 24/25 the same 102 / 603 / 581 objects, same time.
Test: `test_views.ViewsTest.test_a_part_that_looks_similar_turned_by_180_degrees` (fails with 0.5.0).

### 33. Combined patterns with two ends alike (0.5.0 / 0.5.1, found 2026-12-30)

The batteries' + end is only a small nub: turned by 180 deg the combined pattern scores 87-99 % of the right way (sticks: 26-64 %). Three faults followed:
* the reported point was the center of the shared *edges*, up to 8 px beside the middle of the part: X/Y jumped by twice that when the other end
  fitted better (up to 20.8 px in 18 turned copies of a live picture);
* the automatic symmetry turns the pattern about that point, so it did not see the likeness (4 of 7 example sets "none"): up to 18 of 72 angles
  were turned by 180 deg;
* with 2-fold symmetry only one direction was searched; beside a touching battery it settled 22 px further along (score 0.79 instead of 0.97).

0.5.2, only for patterns with more than one example: `views._find_center` measures the true center on the examples (`Model.center`) and sets the
symmetry when one of them matches >= 85 % turned round; both directions are searched. Same 16 cases: X/Y within 0.5 px (one 2.9 px: a battery that is not an
example, score 0.71-0.75), nothing above the min. score missed. Search 30-50 % longer, sticks and patterns with one example unchanged.
**The + end of such a battery can't be reported**: angles are -90..90 deg. *Symmetry: None* reports the end that fits better - by chance.
Patterns with one example keep the old point (positions in PLC programs stay valid): with a symmetry their X/Y can still jump a little.

### 34. Version 0.5.2 live on the X7 and on the X3 (2026-12-30)

New scene on the X7 (Basler): one battery moved, its label rolled to another side, touching another battery; both cardboards moved; 10 pictures each, min. score 0.6:

| Pattern | taught in the picture of 2026-12-29 | taught live |
|---|---|---|
| sticks 1 + 2, view 2 = 3 | 30 of 30, >= 0.94 | 27 of 27, >= 0.94 |
| batteries 4 + 5 + 6 + 7 | 40 of 40, >= 0.84 | 36 of 36, >= 0.84 |
| three batteries (4 choices) | 40 of 40 each, >= 0.87 | 36 of 36 each, >= 0.70 |
| one battery | 30 of 40, >= 0.67 | 27 of 36, >= 0.65 |

No wrong find with the sticks and with four batteries; with three up to 0.74. sigma <= 0.015 px / 0.03 deg. Combining 0.3-0.8 s, search 66-93 ms.
Done with `teach/preview` + `teach/test` (nothing saved); the user's three patterns ran through *Detect* (250 ms), their results are the same in 0.4.0 - 0.5.2.
0.5.1 was installed on both devices for about 20 minutes before 0.5.2. `ui_check --device` OK on both, RSS X7 117 MB, X3 102 MB.

X3 (simulated camera, stored pictures of 31): the same finds and scores as the X7; combining 2 sticks + 1 takes 3.9 s, 4 batteries 10.7 s, search 0.8-3.2 s. PLC start with a
temporary pattern of two views as in 31: OK. Motion of the X3 was in "Configuration" before the update (no EtherCAT drive at its last start); it is "Running" since.

### 35. The camera picture on the X7 drifts (2026-12-29 / 30)

Same parts, same places on the table: 9.6 px further up between two pictures on 2026-12-29. On 2026-12-30 (camera connected at about 08:04), against 08:06: 11.1 px at 08:18,
15.4 px at 08:34 - 0.9, then 0.3, at 08:38 still 0.2 px per minute. All parts of the picture move alike, X hardly (1.3 px): the camera or its mount moves, not a part and not
the detection. That it slows down fits warming up; not proven, a sagging joint is possible too. A PLC gets positions that are off by the drift. To do: check the mount,
measure again (13:53 -> 14:35 the same day: only 0.2-0.8 px up, about 0.02 px per minute - it settles, as with warming up); a fixed mark in the picture taught as a pattern would show (and could correct) it.

### 36. Mirrored fits of a nearly square pattern (found 2026-12-30, present since at least 0.4.0)

Cardboard_Test (user's pattern: hand-cut square, mirrored on, size 0.8-1.2): in 31 of 60 slightly shifted pictures the same cardboard is reported mirrored, 5-7 px off,
with 0.78-0.8 instead of 0.96. Eight look-alike directions (4 turns x mirrored) compete for three places per part on the coarse level (`HYPS_PER_PEAK`).
Mirrored off: 60 of 60 good; size range off as well: also no false find on the stick (0.70), 33 instead of 157 ms. Open: more places for such patterns.

### 37. Preview of a half-drawn area (all versions up to 0.5.2, found 2026-12-30)

Deleting an area plans a preview 350 ms later. When the next area was being dragged by then, the half-drawn one was taught: "too few edges" for a moment (HTTP 400
on `teach/preview`), gone when the mouse button was released. Seen as a now and then failing `ui_check.py`. Now the preview waits until the drag ends (`runPreview` in
`www/app.js`); `ui_scenario.shapes` stops half-way in a drag on purpose (fails with 0.5.2).

### 38. Version 0.6.0 on the X7 and the X3 (2026-12-30)

Names button, filter for one pattern, View column (user's note), wider result card. Installed on both, state "running", patterns before and after the update identical (export compared).
X7 with the live camera and the user's three ferrule patterns (17 objects, 214 ms): image and table show the same 6 / 5 / 6 objects per pattern as the menu counts; names off leaves the
numbers. X3 (simulated camera): 5 / 0 / 0, the same. `ui_check --device`: X7 kit-view OK, X3 admin OK. RSS X7 108 MB, X3 91 MB. No warnings in the Logbook.
The X7 result from before the update had 18 objects: the 18th was a Small_Ferrule with 0.7514 at a min. score of 0.75; the other 17 are found in 8 of 8 pictures. The detection
code is the same as in 0.5.2.

### 39. Version 1.0.0 on the X7 and the X3 (2026-12-30)

One `.app` (148.5 MB, unsigned) for both, same program as 0.6.0. X7: amd64 snap, OPERATING -> SERVICE -> OPERATING; X3: arm64 snap, installed in SERVICE and left there (the user had set
it). Both: state "running", heartbeat, patterns (export) and `settings.json` identical before and after, filter and names button right for every pattern. `ui_check --device` OK as admin,
kit-view, kit-operate and kit-configure on both. X3: a temporary pattern with two views, started like a PLC does: `result/view` [1, 2], *View* column "Top" / "Bottom"; removed again.
RSS X7 114 MB, X3 94 MB. Logbook: X7 one warning (pixel format BayerRG8 is set, the mono camera doesn't have it: the app stays with Mono8), X3 none.

### 40. Result table: long names together with the View column

The column added in 0.6.0 fits names like "USB stick"; "Medium_Ferrule" + "Bottom" is 17 px too wide, 18 letters 42 px: the table scrolls sideways and *Score* is partly hidden.
Patterns without views are not affected. To do: shorten long names in the table (whole name as a tooltip).

### 41. Changed light with a fixed exposure (X7, 2026-12-30)

The user's three ferrule patterns, taught at 13:52: 18 objects at 13:53, 17 at 14:32, 9-11 at 14:50-14:55, nothing moved. The picture got brighter (mean 182 -> 223, white pixels 1 % -> 16 %, still
rising) at a fixed exposure of 45 ms: the metal sleeves are as white as the boards now, their edges are gone. Not the version: the same code offline finds 21 objects in the teach picture and 10 in the
new one, like the X7. Brightening the teach picture by calculation costs less (17 of 21 at 1.4 x), so the direction of the light (reflections on the metal) matters too.
To do at the machine: a light of its own / shade from daylight, a shorter exposure; exposure *Auto* helps only against the brightness, not against reflections.

## Not tested yet

* **0.5.2** (28-34): a saved pattern with several views through *Detect* with the live camera (only with the simulated camera, X3); top and bottom of other
  parts; gray-value patterns and a reference point set by hand on a device; `result/view` read by a real PLC program.
* **0.4.0** (27): two real parts close together (only rendered, 26).
* **0.3.2** (22): configuration save / load, reboot.
* On the X7 (2026-12-11, 8): teach, detect, continuous, Data Layer, PlcCommand, roles view and configure. Not yet on
  the device: the teach editor in a browser by a user (mouse tools - only locally in `ui_scenario.py`), the live picture,
  the operate role, a long run (hours) with the real camera (simulated pictures: 20), the camera unplugged, mirrored parts and gray-value patterns with the real camera.
* 0.2.0 UI features (12): zoom, circle / polygon areas, Delete key, the list of drawn items, colors, column chooser,
  the edit pen, one object per result row, sortable tables and the Upload dialog were tested only locally
  (`ui_scenario.py`, simulated camera, 1400 px wide, as admin / operator / reader; `--narrow` only adds one
  picture of the start page; 2026-12-23 the column chooser and the area tool also looked at 390 px wide); on the devices only the pages'
  first view (`ui_check --device`) and the export / import routes (12). Circle and polygon patterns were taught
  from the real camera through the API (23), not yet in the editor.
* The paper was not moved or turned by hand: rotation was tested by turning the camera picture in software (7, 23).
* 0.3.1: a gray-value pattern on a device through the app.
* The COREvirtual; on the X3 (12, 14): the PlcCommand, the roles other than admin.
* Save / load of the patterns with ctrlX configurations; editing them in "Manage app data".
* A real PLC using `commands/detect`; image storage on a removable medium.

## Diagnostics

The X7 tests ran through two throwaway scripts (not part of the kit): `sd.py` (the app's REST API: settings, teach from
the camera, preview/test/save a pattern, N detections with timings, full PNG) and `rotexp.py` (teach from a PNG, turn it
in steps, compare every result with where the part went), both on top of `tools/ctrlx.py` / `app.matcher`. The same
checks by hand:

```bash
python3 tools/ctrlx.py --device x7 dl-read ctrlx-shape-detector/result/json
python3 tools/ctrlx.py --device x7 api GET /ctrlx-shape-detector/api/v1/detector
python3 tools/ctrlx.py --device x7 dl-read ctrlx-system-analyzer/apps/summary      # RAM / CPU of every app
python3 tools/ctrlx.py --device x7 ssh 'sudo snap logs -n 100 ctrlx-shape-detector'
python3 tools/ctrlx.py --device x7 api POST /ctrlx-shape-detector/api/v1/detect --data '{"wait": true}'
python3 tools/ctrlx.py --device x7 dl-write ctrlx-shape-detector/commands/detect/patterns '"Triangle, Blob"' --type string
python3 tools/ctrlx.py --device x7 dl-write ctrlx-shape-detector/commands/detect/execute true --type bool8
python3 tools/ctrlx.py --device x7 dl-read ctrlx-shape-detector/commands/detect/done
```
