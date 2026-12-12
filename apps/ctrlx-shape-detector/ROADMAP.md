# Roadmap - ctrlx-shape-detector

## 0.1.0 (2026-12-11)

Functionality first (the user's request): teach, detect, report, on the X7 with the Basler acA640-120gc. The kit's
pre-build UI check through the build VM's web server is skipped for now and comes back once the function is proven.

## Next

* **Calibration** (the user, 2026-12: "for now pixels, but full calibration may be added later"): pixels → mm with
  a calibration plate (scale, lens distortion), camera → machine/robot coordinates (hand-eye or a few taught points),
  results in mm and machine degrees on extra Data Layer nodes (keep the pixel nodes).
* **Speed**, after accuracy: measure on the X7 and the X3; search region per pattern is there - then e.g. patterns in
  parallel threads, a smaller top-level angle set for narrow angle ranges, reuse of the image pyramid between patterns
  (partly done: `matcher.make_fields`), the camera region (`Camera(region=...)` exists from the barcode reader).
* The user's UI check of 0.1.0 (kit rule, skipped for now) and the cleanup it brings.
* arm64 build and a test on the X3.

## Later

* **More cameras**: nodes per station are prepared (`datalayer_nodes.station_specs(prefix)`, `Detector(prefix=...)`,
  README "More cameras later"); missing: settings per camera, one Detector per camera, a camera choice in the UI.
* Hardware trigger (camera line input) instead of software-started single frames.
* Teach tools: polygon instead of rectangle, several reference points / a user-defined reference point and
  direction (e.g. a gripping point), pattern import/export between devices.
* Result filters: overlapping objects of different patterns, objects touching the picture's edge.
