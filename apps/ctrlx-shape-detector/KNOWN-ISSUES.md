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
| 3 | RAM above the kit's 75 MB guideline | accepted (user, 2026-12: "ignore the RAM limit") | figures in 3 |
| 4 | `camera.gain` default 0 is below the Basler's raw minimum 100 | open: check on the X7 | set the gain in the settings (100-1023) |
| 5 | Taken over from ctrlx-barcode-reader: one controlling app per camera, COREvirtual with port forwarding gets no images, packet delay per device, numpy pinned 2.3.5 | caveats | its KNOWN-ISSUES 2, 3, 4, 7 |
| 6 | Not tested yet (list below) | open | - |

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

Not measured on a device yet. Expected: ~35 MB (Python + Data Layer) + ~45 MB (numpy, OpenCV) + Aravis + pictures +
models + the top-level score maps (≤ 64 MB, `matcher.TOP_MAP_BUDGET`, only while a detection runs).

## Not tested yet

* Everything: only checked locally (186 unit tests, `run-local.sh` with the simulated camera, `tools/ui_check.py` as
  admin, reader and operator - 2026-12-11). Not on a device, not with the real camera, no snap built yet.
* arm64 build, the X3, the COREvirtual.
* Save / load of the patterns with ctrlX configurations; editing them in "Manage app data".
* A real PLC using `commands/detect`; image storage on a removable medium.

## Diagnostics

```bash
python3 tools/ctrlx.py --device x7 dl-read ctrlx-shape-detector/result/json
python3 tools/ctrlx.py --device x7 api GET /ctrlx-shape-detector/api/v1/detector
python3 tools/ctrlx.py --device x7 dl-read ctrlx-system-analyzer/apps/summary      # RAM / CPU of every app
python3 tools/ctrlx.py --device x7 ssh 'sudo snap logs -n 100 ctrlx-shape-detector'
```
