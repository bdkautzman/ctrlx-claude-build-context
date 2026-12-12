# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.

## 0.1.0 (2026-12-11)

First version, created from the ctrlX Python web-app template; camera, GigE handling, image storage and UI parts
taken over from `ctrlx-barcode-reader` 0.5.1.

- Pattern matching (`matcher.py`): edge directions (default) or gray-value correlation per pattern, image pyramid,
  FFT search over all angles at the top level, coarse-to-fine tracking, sub-pixel / sub-degree refinement; angle
  range, mirrored parts, size range, min. score, max. count per pattern; rotational symmetry detected when teaching.
- Reference point = center of the pattern's own edges (edge band, no gradient threshold, the paper's grid left
  out): within 0.36 px of the geometric center of rendered parts (a gradient-threshold version was 1.1 px off).
- Pattern library in the app data (`patterns/<number>/`), saved and loaded with configurations; teach editor in
  the web UI (rotated rectangle, mask brush, search region, live model preview, test on the teach or a new image).
- Detector runtime: detect (UI, PLC), continuous detection, live picture, history with thumbnails, PNG download,
  optional storage on a removable medium.
- Data Layer: PlcCommand `commands/detect` (Execute / Busy / Done / Error, parameter `patterns`), result arrays
  (REAL / DINT / STRING / BOOL) + `result/json`, camera state and counters, `patterns/list`.
- Roles: view sees everything, operate detects, configure teaches and changes settings.
- Symmetric patterns: every place found is also tried in its other n-1 orientations - real parts are never exactly
  symmetric (a hand-drawn triangle turned 150° was 4.3 px off, turned 240° not found; now 0.02 px). Test on a real
  camera picture (`tests/data/camera-x7.png`).
- Tested on the ctrlX CORE X7 with a Basler acA640-120gc: repeatability σ ≤ 0.025 px / 0.04°, 544 ms per detection
  with 3 patterns, 102 MB RSS (KNOWN-ISSUES 3, 8).
