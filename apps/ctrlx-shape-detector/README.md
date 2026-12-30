# Shape Detector (`ctrlx-shape-detector`)

Finds shapes a user taught in the images of a GigE Vision camera on ctrlX OS 4.6 and reports where they are:
X, Y and rotation of every found object, in the web UI and in the ctrlX Data Layer. Tested with a **Basler
acA640-120gc** (658 × 492, Mono8/Bayer, GigE); only standard GenICam (SFNC) features are used.

* **Acquisition**: [Aravis](https://github.com/AravisProject/aravis) 0.8.30 through PyGObject, taken over from
  `ctrlx-barcode-reader` (`src/app/camera.py`): every detection is a fresh exposure (one SingleFrame acquisition).
* **Teaching** in the web UI: take a picture (camera, newest result or a file), draw a rotated rectangle around
  the part, paint what doesn't belong to it away (mask brush), optionally limit where it is searched (search
  region). The model is built and shown at once (its edges over the picture), **Test** finds it in the same or a
  new picture. Patterns are kept in a library; one, several or all are searched.
* **Matching** (`src/app/matcher.py`, OpenCV 4.14 + numpy, accuracy first): edge directions (default; robust to
  light changes, clutter and partly hidden parts) or gray values (normalized correlation, per pattern) on an
  image pyramid - FFT search over all angles at the top level, coarse-to-fine tracking, then sub-pixel / sub-degree
  refinement (ICP + Gauss-Newton on the edges). Per pattern: angle range, mirrored parts, size range, minimum
  score, max. count; rotational symmetry detected when teaching (a square: 4-fold), changeable.
* **Results**: web UI (picture with outlines, table, history with thumbnails), Data Layer (REAL arrays + JSON),
  a PLC starts a detection with a PlcCommand (Execute / Busy / Done / Error); optionally images + CSV on a
  removable medium.

**Known issues, caveats, measurements and what is not tested yet: [KNOWN-ISSUES.md](KNOWN-ISSUES.md)** (working
document - keep it current). Plans: [ROADMAP.md](ROADMAP.md).

Design decisions (the user's, 2026-12): based on `ctrlx-barcode-reader` (UI parts, camera, GigE, storage); OpenCV;
edge matching by default with gray-value matching per pattern; angle range and mirrored parts per pattern; a
library of patterns, one or several chosen for a detection; **pixels for now - a calibration to mm may come
later**; REAL arrays + JSON on the Data Layer with a PlcCommand; continuous detection, live picture, file upload
for teaching (no hardware trigger); degrees -180..180, clockwise positive; rotated rectangle + mask brush + search
region as teach tools; accuracy before speed; optional size range; symmetry detected and overridable; one camera
now, with the code laid out for more; parts that vary (2026-12-29): several examples combined into the edges they share and several
views of one pattern instead of a trained model - a few examples from one picture are enough, and the page shows which edges count;
history in RAM + optional removable medium; **no RAM limit** for this app
for now (see "RAM").

## Web UI

* **Detector** (start page): **Detect** (operate), **Live** picture for setting up (not searched), **Continuous**
  detection, **PNG** download of the newest picture in full size. The picture shows every found object: its area
  (rectangle, circle or polygon) and edges in the pattern's color, the reference point (cross), the direction
  (arrow) and a label (number, pattern). Next to it the result table (pattern, view - for patterns with several views -, X, Y, angle, score; scale and
  *mirrored* when they are used) and the times; below the camera card (state, model, address, image size, exposure,
  counters, **Reconnect**). A click on a result row shows only that object on the picture (again, or **Show all**:
  all of them; with continuous detection the selection follows the same part). Above the picture: **All patterns ▾** shows only
  the matches of one pattern (picture and table; stays for the next results), **Names** hides the pattern names on the
  picture (the numbers stay; kept in the browser). Both only change the page, not the detection or the Data Layer. The pen next to a pattern's name
  (configure) opens it in the editor.
* **Patterns** (the library): thumbnail, name, method, symmetry, angle range, sizes, min. score - the gear at
  the right end of the title row chooses more columns (color, area, polarity, edge contrast, mirrored, max. objects, search region, mask strokes, edge points,
  changed; kept in the browser). The check boxes choose the patterns a detection looks for (none checked = all;
  setting `detection.patterns`, configure). **Download** (view) saves all patterns as one JSON file with their
  pictures; **Upload…** (configure) loads such a file: a pattern with the same name is replaced (its number stays),
  the others are added (with their number from the file when it is free) - after a confirmation that lists them.
  **New pattern** and **Edit** open the editor (configure):
  1. *Teach image*: **Camera** (a new picture), **Newest result**, **Upload…** (PNG/JPEG/BMP/TIFF, 8 or 16 bit).
     The mouse wheel over the picture zooms in (up to 16×); the middle mouse button or Space + drag moves the
     zoomed picture, **Fit** shows all of it.
  2. *Area* tool (the first button, named after its shape); the caret next to it chooses the shape:
     *Rectangle*: drag to draw it, drag inside to move, the corner / edge handles to resize, the round handle to
     turn (Shift: 5° steps) - or type X, Y, W, H, angle. *Circle*: drag from its center outwards; a point on it
     resizes. *Polygon*: drag for one with five corners (a drawn rectangle or circle switched to *Polygon* gets five
     too), or click your own corners and close it with a double-click, Enter or a click on the first corner
     (Backspace takes the last one back, Esc stops); drag a corner to move it, double-click a corner to remove it
     or a side to add one. Only the edges inside the area count. Draw it tight around the part, turned with the
     part: the area's angle becomes the part's angle, and results add the rotation found (a part taught with
     the rectangle at 10° and found turned 12° further reports 22°). Draw it at 0° to get angles relative to
     the taught position.
  3. *Ignore* / *Keep* brush (size slider): paint over things in the area that are not part of the pattern
     (other parts, the paper's grid, a shadow); *Keep* takes it back. *Search region*: where the reference point
     may be found (default: the whole picture; drag it to move it).
     *Drawn on the image* (under the picture) lists the area, the search region and every stroke with its type
     (changeable): a click selects one (highlighted on the picture), **Delete** or its trash button removes it -
     the area and the search region are also selected by a click on them with their tool. **Remove all strokes**.
     Color: the color the pattern's objects are drawn in.
  4. Parameters: method (edges / gray values), polarity (*same as taught*, or *any* to find inverted contrast too),
     edge contrast (0 = automatic), symmetry (automatic = detected), angle from / to, min. score (0.1-1), max.
     objects, *find mirrored parts too*, *find other sizes* (scale from / to).
     Tips from a difficult drawing (KNOWN-ISSUES 23): **parts that vary** (hand-drawn, tolerances) - a small size range
     (0.85-1.15), for circles that are not quite round also symmetry *none*; look-alikes outside the work area - a search
     region; a plain straight line looks like every other straight edge - a search region and no size range.
  5. Parts that don't all look the same: **+ Example** and **+ Other view**, see "Examples and views". *Reference point*
     (optional): click the point of the part whose X and Y are reported.
  6. The model appears over the picture (dots in the pattern's color: the edges it matches) with its info (edge points, pyramid
     levels, contrast, symmetry, reference point). **Test** finds it in the teach picture, **Test on new image**
     takes a camera picture and finds it there (**Back to teach image** returns). **Save**.
  Editing a saved pattern brings back its teach picture (stored with it); changing only the search parameters
  (angle range, score, count, mirror, scale, name, color) keeps the model, area/mask/method/polarity/contrast build
  it again.
* **History**: the last `images.historySize` results with thumbnails (RAM only); a click shows that result's
  picture and objects on the Detector page.
* Every table sorts by a click on a column title: high → low, low → high, unsorted (texts A → Z first).
* **Settings** (configure): camera, detection, live picture, continuous interval, images, storage, simulation,
  page colors, anonymous view.

## Examples and views

One pattern can be taught from several areas ("examples"), each drawn with the same tools, in the same picture or in
pictures of their own (**Camera** / **Upload…** replace the picture of the highlighted example only).

* **+ Example** - the **same view** of the part again (another copy of it, or the same one turned): a battery whose label shows
  another text, parts with scratches. The examples are laid over each other and combined: the pattern keeps the edges they share.
  The page shows them in the pattern's color, the edges left out in red. Example numbers: click one to change it; a red ring means
  that it doesn't match the others and is left out.
* **+ Other view** - the part **looks different**, e.g. its bottom. A view has its own edges (from one or more examples). All views are the
  same pattern: a part is reported once, by the view that fits best. `result/view` tells a PLC which one (1 = the first).
* **All views report the same point and direction.** *Lined up by outline*: the outline of a view is laid over the first view's, also
  mirrored (a part turned over). Check the orange cross and arrow of each view: they must sit on the same spot of the part. If not:
  *Lined up as drawn* takes the areas as drawn - draw both the same way round -, or set the reference point in the view itself.
* *Edges to keep*: *Automatic* (more than half of the examples must have an edge, and more until each example has most of the edges
  that stay), *On most examples*, *On all examples*.

Tips: 3-4 examples that show the **real variation** are better than many equal ones. A combined pattern knows little more than the
outline, so other things of the same outline match too: look at the score of wrong places in a test picture and set *min. score* between
them and the parts. Parts of different **size** are no examples of each other: use *Find other sizes*.
**Both ends alike** (a battery): when the examples can't tell the ends apart, *Symmetry: Automatic* becomes 2-fold - the angle is -90..90°, X and Y are the
middle of the part. *None* reports the end that fits better, which can change from picture to picture. When top and bottom are views,
*Find mirrored parts* is not needed. Every view costs its own search time. At most 16 examples and 6 views. On an
X3 combining takes 2-11 s after every change (X7: below 1 s): teach on an X7 if you can, then **Download** / **Upload…**.

Roles: *View* (`ctrlx-shape-detector.web.all.r`) sees everything (results, pictures, history, patterns);
*Operate* (`.web.operate.x`) also detects, runs continuous detection and the live picture, reconnects the camera;
*Configure* (`.web.all.rw`) also teaches, edits, deletes and chooses patterns and changes the settings.

## Incomplete pictures

The camera sends a picture as many network packets; when some are lost for good, the picture is incomplete (seen on the X3,
KNOWN-ISSUES 18). The app then takes a new picture at once, up to two times, and only then ends the detection with
`image incomplete: ...`. Each lost picture costs about 0.17 s. **For moving parts:** the picture used is then that much later than
the start of the detection. `result/timestamp` is its real time, and `imageRetries` in `result/json` (0 = the first picture
was good) tells a PLC to correct or drop such a result.

## Coordinates, angles, reference point

* **Pixels** of the camera picture: X to the right, Y downwards, (0, 0) = the **center** of the top left pixel.
  No calibration to millimeters yet (ROADMAP.md) - a PLC has to convert (scale, offset, rotation of the camera).
* **Angle** in degrees, **clockwise positive** on the picture (Y points down), -180 < a ≤ 180. It is the angle of
  the found part's rectangle, so a part found exactly as it was taught reports the angle the rectangle was drawn
  with. Symmetric patterns report the smallest equivalent angle: an n-fold pattern within ±180/n (a square
  -45 < a ≤ 45, an equilateral triangle -60 < a ≤ 60); a round pattern always 0.
* **Reference point** = the point set by hand on the teach page, else the center of the pattern's own edges (each piece of edge counted by its length, the
  paper's grid and masked parts left out), fixed on the part: for a symmetric part its center. Rendered parts on
  gridded paper: within 0.36 px of the geometric center; on every detection the same point of the part.
* Accuracy on rendered test pictures (blur, noise, gridded paper): position ≤ 0.5 px, angle ≤ 0.5°, typically
  0.1 px / 0.1° (`tests/test_matcher.py`). On the X7 with the Basler (hand-drawn shapes, paper at rest): repeatability
  σ 0.004-0.025 px and 0.006-0.036°; a camera picture turned by software in 15° steps: every part found within
  0.04 px / 0.07° of where it went (KNOWN-ISSUES 7, 8).
* Edges compare outlines: a filled and an outlined square of the same size look alike to the default method; gray
  values tell them apart. A pattern found at another size on a shape of other proportions (a square model on a
  slightly rectangular "square") has no exact position: teach such shapes as patterns of their own.

## Data Layer (`ctrlx-shape-detector/...`)

| Node | Type | Access | Meaning |
|---|---|---|---|
| `commands/detect/execute` | bool8 | write (operate) | PlcCommand: rising edge starts a detection; write false after done/error |
| `commands/detect/patterns` | string | write (operate) | patterns to look for: names or numbers, comma separated (`Square, 3`); empty = the chosen ones (Patterns page), none chosen = all |
| `commands/detect/busy`, `done`, `error` | bool8 | read | the handshake; **all result nodes are set before `done`** |
| `commands/detect/error-text` | string | read | why it failed (camera, unknown pattern, no pattern) |
| `continuous` | bool8 | write (operate) | detect continuously (`continuous.intervalMs`) |
| `busy` | bool8 | read | a detection is waiting or running |
| `result/sequence` | uint32 | read | counts up with every result, set last |
| `result/source` | string | read | `plc`, `ui`, `continuous` |
| `result/ok` | bool8 | read | at least one object found, no error |
| `result/count` | uint32 | read | objects found = length of the arrays |
| `result/x`, `result/y` | array-of-float32 (ARRAY OF REAL) | read | reference point of each object [px] |
| `result/angle` | array-of-float32 | read | rotation [°], clockwise positive |
| `result/score` | array-of-float32 | read | match quality 0..1 |
| `result/scale` | array-of-float32 | read | size relative to the taught pattern (1.0 without size range) |
| `result/pattern-id` | array-of-int32 (ARRAY OF DINT) | read | pattern number of each object |
| `result/pattern` | array-of-string | read | pattern name of each object |
| `result/mirrored` | array-of-bool8 | read | found mirrored |
| `result/view` | array-of-int32 (ARRAY OF DINT) | read | number of the view each object was found with: 1 = the first (also for patterns with one view), 2 = the second, ... |
| `result/duration-ms`, `grab-ms`, `detect-ms` | float32 | read | request → result, image acquisition (with the pictures taken again), matching |
| `result/timestamp` | string | read | time of the picture (ISO 8601) |
| `result/error` | string | read | error text of the detection, else empty |
| `result/json` | string (JSON) | read | the whole result in one consistent read: `{sequence, ok, count, objects: [{pattern, name, x, y, angle, score, scale, mirrored, view, viewName}], times, imageRetries, error}` |
| `camera/state`, `model`, `address`, `error` | string | read | camera state (`connected`, `connecting`, `disconnected`, `error`) |
| `camera/frames`, `failures`, `resent-packets`, `missing-packets` | uint32 | read | camera counters; `failures` counts every lost picture, also one that was taken again |
| `patterns/list` | string (JSON) | read | the library: `[{id, name, method, symmetry}]`, for a pattern with several views also `views` (their names) |
| `status/state`, `status/version`, `status/heartbeat` | | read | as in every app of this kit |
| `settings/active` | string (JSON) | read (configure) | the active settings |

Objects are ordered by `detection.order`: by pattern (the order asked for, then score), score, X or Y. At most
`detection.maxResults` objects; each pattern finds at most its own *max. objects*.

PLC sequence (e.g. ctrlX PLC, Structured Text): write `commands/detect/patterns` (optional), set
`commands/detect/execute` TRUE, wait for `done` or `error`, read `result/count` and the arrays (or `result/json`),
set `execute` FALSE. A new start while `busy` is rejected.

## Settings (app data `ctrlx-shape-detector/settings.json`)

| Setting | Default | Meaning |
|---|---|---|
| `camera.source` | `gige` | `gige` or `simulated` (Aravis' fake camera with generated or stored pictures) |
| `camera.address` | empty | IP address (or Aravis id) of the camera; **Discover** lists the cameras in reach |
| `camera.pixelFormat` | `Mono8` | the matching works on gray; a Bayer format only for color pictures in the UI |
| `camera.exposureUs`, `exposureAuto` | 20000, Off | fixed exposure recommended (one frame per detection) |
| `camera.gain`, `gainAuto` | 0, Off | in the camera's own unit (Basler acA640-120gc: raw 100-1023) |
| `camera.acquisition` | `singleframe` | or `trigger` (software trigger) for cameras where it works |
| `camera.packetSize`, `packetDelayUs`, `timeoutMs`, `buffers` | 0 (auto), -2 (auto), 3000, 2 | GigE stream |
| `detection.maxResults` | 50 | objects per picture, all patterns together |
| `detection.order` | `pattern` | `pattern`, `score`, `x`, `y` |
| `detection.patterns` | `[]` | the chosen patterns (Patterns page check boxes); empty = all |
| `continuous.intervalMs` | 1000 | time between two continuous detections |
| `live.intervalMs`, `live.width` | 500, 960 | live picture |
| `images.displayWidth`, `jpegQuality`, `historySize` | 1280, 80, 50 | pictures in the UI and the history (RAM) |
| `storage.*` | RAM only | see below |
| `simulation.*` | generated, 658 × 492, 8 shapes, fixed | simulated camera: generated shapes on gridded paper (`fixed`: the same shapes, moved and turned a little each time) or the pictures in the app data folder `test-images/` |

The patterns are in the app data too (`ctrlx-shape-detector/patterns/<number>/`: `pattern.json`, `template.png`
= the part of the teach picture the model is built from, `teach.jpg` = the whole teach picture), so they are saved
and loaded with ctrlX configurations. Changing them in "Manage app data" is noticed within seconds.

Pattern file (Patterns page **Download** / **Upload…**; `GET /<snap>/api/v1/patterns/export[?ids=1,3]`, `POST
/<snap>/api/v1/patterns/import` with the file as the body): one JSON file
`{"format": "ctrlx-shape-detector.patterns", "formatVersion": 1, "appVersion", "exported", "patterns": [{"pattern":
<pattern.json>, "files": {"template.png": <base64>, "teach.jpg": <base64>}}]}` - about 100-300 kB per pattern.
The model is built again from `template.png` on upload, so a file from another version of the app works as long as
its format version is not newer.

## Image storage on a removable medium

Mount the medium in ctrlX **Settings → Storage**; it appears under `/media/<name>`. Settings → Image storage:
`Store images` = medium, choose the medium. Each detection (or only those that found nothing, `storage.save` =
`notfound`) is written to

    /media/<name>/ctrlx-shape-detector/<YYYY-MM-DD>/<HHMMSS>-<sequence>-<ok|none>.<jpg|png>
                                                   /results.csv   (time, sequence, source, ok, count, objects, durationMs, error, file)

(`objects`: JSON `[[pattern, name, x, y, angle, score, scale], ...]`) by its own thread; the oldest images are
deleted above `storage.maxMb`. Never the internal flash (kit rule).

## RAM

**Exception to the kit's 75 MB guideline, accepted by the user (2026-12):** this is the heaviest app of the kit so
far - Python + Data Layer library (~35 MB), numpy + OpenCV (~45 MB), Aravis, the picture buffers, the pattern
models (pyramids of every chosen pattern) and the matching's working memory (score maps of the top pyramid level
over all angles, at most 64 MB: `matcher.TOP_MAP_BUDGET`). **Measured on the X7 (2026-12-11)**: 102 MB RSS, 87 MB PSS,
49 MB anonymous with 3 patterns, steady over continuous detection (KNOWN-ISSUES 3). 0.2.0 over 15 min of
back-to-back detection: X7 111 MB RSS (max 121), X3 104 MB (max 115), no growth (KNOWN-ISSUES 14).
`MALLOC_MMAP_THRESHOLD_` (snapcraft.yaml) gives large buffers back to the system when they are freed.

## Speed

Matching with 3 patterns, one of them with a size range 0.33-2.5 (KNOWN-ISSUES 14, 15):

| | X7 (amd64) | X3 (arm64) |
|---|---|---|
| matching, 0.3.0 (0.2.0), Basler, 6 objects per picture | **147 ms** (666 ms) | **2.7 s** (5.8 s) |
| whole detection with the image (45 ms exposure) | 202 ms (721 ms) | 2.5-2.7 s, up to 9.6 s while another app is installed |
| RSS | 105 MB | 102-113 MB |

A size range costs most (Square 101 of 147 ms); a narrower size or angle range, a search region and fewer chosen patterns
help. *Gray values* is much slower than *Edges*, above all with a size range (KNOWN-ISSUES 16). The coarse search runs on
two threads, the rest on one; ctrlX OS gives apps cores 0-1 on both devices (2-3 are for real time).

## Camera and network

As in `ctrlx-barcode-reader` (its README "Camera and network": GVCP/GVSP over UDP, the 208 KB socket buffer limit
of ctrlX OS and the automatic packet delay, one controlling application per camera, reconnecting after a cable
pull, the COREvirtual with port forwarding getting no images). Here: Basler acA640-120gc at 192.168.1.18 in the
X7's network. Only one app may control a camera: don't point the barcode reader and this app at the same one.

## Test setup

* **Real camera**: the ctrlX CORE X7 in the camera's network, a sheet of gridded paper with squares, triangles and
  blobs drawn on it (the user's first test).
* **Local runs, COREvirtual**: `camera.source` = `simulated`. Aravis' fake camera delivers the frames, the content
  is a generated scene (`simulation.shapes` random shapes - square, rectangle, triangle, right triangle, circle,
  L-shape, cross, arrow, blob - filled or outlined, on gridded paper, blur and noise) or the pictures in
  `test-images/`. Each generated result carries the true poses (`simulation.expected`).
* `tests/data/`: two rendered scenes with known poses (unit tests and `tests/ui_scenario.py` teach in one and
  detect in the other).

## Local development

OpenCV, numpy and Aravis are not installed in the build VM. Put them into `.dev/` (git-ignored, no root needed),
PyGObject is the VM's `python3-gi`:

```bash
python3 -m pip install --no-deps --only-binary=:all: --target .dev/pylib -r wheels/requirements.txt --require-hashes
mkdir -p .dev/debs && (cd .dev/debs && apt-get download libaravis-0.8-0 gir1.2-aravis-0.8)
for f in .dev/debs/*.deb; do dpkg-deb -x "$f" .dev/aravis; done
```

Then `./run-local.sh` (it evaluates `./dev-env.sh`), `../../tools/check.sh .` (tests/__init__.py finds `.dev/`
itself) and `eval "$(./dev-env.sh)"; python3 ../../tools/ui_check.py .` (it switches the app to the simulated
camera and teaches two patterns in the page). Started with the defaults, the local app has no camera address;
set `camera.source` = `simulated` in the settings. `./run-local.sh --login`: the login screen with the dev users.

## More cameras later

One camera today. Prepared: `datalayer_nodes.station_specs(prefix, ...)` makes the command, result and camera
nodes of one station (today prefix "" → `ctrlx-shape-detector/result/...`; a second camera would get
`cameras/2/...`), `Detector(prefix=...)` publishes under its prefix, and the pattern library is shared. Missing: the
settings per camera, one Detector per camera in `main.py`, a camera choice in the UI.

## Licenses (FOSS)

The app itself: MIT (`LICENSE`).

All components and their license texts: `configs/package-assets/ctrlx-shape-detector.fossinfo.json` (shown by
ctrlX OS with the app). LGPL-2.1+ and GPL-3.0 (with GCC Runtime Library Exception) components are linked
dynamically and can be replaced; their sources are available through the **written offer**
`configs/package-assets/ctrlx-shape-detector.foss-offer.txt` (as in `ctrlx-barcode-reader`).

| Component | Version | License | How it gets into the snap |
|---|---|---|---|
| Aravis (`libaravis-0.8-0`, `gir1.2-aravis-0.8`) | 0.8.30 | LGPL-2.1-or-later | Ubuntu package |
| PyGObject (`python3-gi`) + GObject Introspection, GLib typelibs | 3.48.2 / 1.80.1 / 2.80 | LGPL-2.1-or-later | Ubuntu packages |
| libxml2 + ICU, libusb-1.0 (Aravis dependencies) | Ubuntu 24.04 | MIT, Unicode-3.0, LGPL-2.1-or-later | Ubuntu packages |
| opencv-python-headless | 4.14.0.94 | Apache-2.0 + bundled libraries (FFmpeg LGPL-2.1+, libgfortran GPL-3.0+ WITH GCC-exception-3.1, …) | PyPI wheel (part `wheels`) |
| numpy | 2.3.5 | BSD-3-Clause + bundled OpenBLAS, LAPACK, libgfortran, libquadmath | PyPI wheel (2.4+ needs x86-64-v2: not on the COREvirtual) |
| ctrlx-datalayer, ctrlx-fbs, flatbuffers | 3.5.0 / see fossinfo / 24.3.25 | MIT, Apache-2.0 | as in every app of this kit |

## Files

`src/app/`: `matcher.py` (teaching and finding one model: pyramid, FFT search, refinement, symmetry), `views.py` (several
examples combined into one model, several views of one part), `patterns.py` (pattern
library in app data, parameter checks, teach pictures in RAM), `detector.py` (camera thread, queue, modes, history,
Data Layer publishing), `camera.py` (Aravis), `imaging.py` (OpenCV), `simulator.py` (generated scenes),
`storage.py` (medium), `datalayer_nodes.py`, `web_server.py` (routes, teach preview/test), `settings_rules.py`.
`wheels/requirements.txt`: the hash-pinned binary wheels. `www/`: the page. `tests/`: unit tests (fake camera,
fake Data Layer) and `ui_scenario.py`.
