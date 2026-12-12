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
