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

## Not tested yet

* On the X7 (2026-12-11, 8): teach, detect, continuous, Data Layer, PlcCommand, roles view and configure. Not yet on
  the device: the teach editor in a browser by a user (mouse tools - only locally in `ui_scenario.py`), the live picture,
  the operate role, a long run (hours), the camera unplugged, mirrored parts and gray-value patterns with the real camera.
* The paper was not moved or turned by hand: rotation was tested by turning the camera picture in software (7).
* arm64 build, the X3, the COREvirtual.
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
