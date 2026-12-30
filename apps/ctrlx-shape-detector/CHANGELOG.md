# Changelog

Versions follow semantic versioning and must match `version:` in `snap/snapcraft.yaml`.

## 1.0.0 (2026-12-30)

First release, one `.app` for amd64 and arm64. No functional change since 0.6.0.

Tested: the `.app` installed on the X7 (amd64) and the X3 (arm64), all roles, see KNOWN-ISSUES 39.

## 0.6.0 (2026-12-30)

Detector page (every role; detections and the Data Layer keep every object):
- **Names** shows or hides the pattern names on the image; the numbers stay (they match the result table). Kept in the browser.
- **All patterns ▾** shows only the matches of one pattern, on the image and in the result table, with the number of matches of
  each pattern. It stays for the next results, until *All patterns* / **Show all** or the page is loaded again.
- The result table shows the view in a column of its own (only while a pattern with several views is searched for).
- Fixed: drawing a new area right after deleting one could show "too few edges" for a moment (KNOWN-ISSUES 37).

## 0.5.2 (2026-12-30)

Patterns with several examples or views whose two ends look almost the same (batteries; KNOWN-ISSUES 33). Patterns with one example
are not affected.
- X and Y are the middle of the part. They could jump by up to 20 px, whenever the other end happened to fit better.
- *Symmetry: Automatic* sees such a part as symmetric (2-fold: angle -90..90°) when the examples can't tell its ends apart. Before,
  the angle of some parts was turned by 180° by chance. *None* reports the end that fits better, as before.
- A part that touches another one is not missed or reported beside its place any more. The search of such patterns takes about
  30-50 % longer.

## 0.5.1 (2026-12-30)

- Fixed: a part whose outline looks almost the same turned by 180° (a USB stick) could be missed at some angles although it would
  score 0.95 and more, seen with two examples combined (KNOWN-ISSUES 32). Other patterns: same results, same speed.

## 0.5.0 (2026-12-29)

Parts that don't always look the same (KNOWN-ISSUES 29, README "Examples and views"):
- **Several examples of a pattern are combined**: draw an area around each of them, in one picture or in several. The pattern keeps
  the edges they share (the outline) and leaves out the rest (a label that is turned, reflections). The teach page shows both.
  *Gray values* patterns use the mean of the examples.
- **Several views of a part are one pattern**: e.g. top and bottom. Every part is reported once, under the same name and number, with
  the same reference point and direction. New Data Layer node `result/view` (number of the view, 1 = the first), `view` and
  `viewName` in `result/json`, the names of the views in `patterns/list`.
- **Reference point set by hand** (optional): the point of the part whose X and Y are reported.
- Fixed: a narrow part in a tight area could be missed, even in its own teach picture (0.4.0; KNOWN-ISSUES 28).
- Fixed, *Gray values* method (KNOWN-ISSUES 30): long narrow parts were often missed, also in their own picture; a symmetric outline
  with lettering was treated as symmetric; places half outside the picture scored too high. The search is about twice as fast.
- Saved patterns, settings and results keep their format. Exported files with several examples (format 2) can't be loaded by older
  versions, all others can. After going back to an older version such a pattern works with its first example only.

## 0.4.0 (2026-12-28)

Hatched and narrow parts need no special teaching any more (KNOWN-ISSUES 23-25; edge method, old and new drawing compared):
- **Hatched or textured parts keep their score.** A pattern now has only edges that reach its edge contrast, and the search
  goes a little below it (0.7 of it). Before, a pattern also took edges the search then ignored: a hatched bar scored 0.80 in its
  own picture and 0.46 in a darker one, now 0.99 and 0.81 with the automatic edge contrast.
- **Narrow parts are found fast however the rectangle is drawn.** The coarse search steps follow the size of the part itself, not
  the rectangle's narrow side: a line in a tight rectangle 946 → 50 ms, 13 patterns 1.86 → 0.50 s (build VM).
- Parts close together or crossing are told apart by their own outline, not by the rectangle: a second bar beside the first was left
  out when the rectangle was drawn wide; a long part is not reported twice along itself.
- Saved patterns, settings and results keep their format. Patterns are built anew from their saved picture when the app starts;
  their scores change a little (mostly up).

## 0.3.2 (2026-12-23)

- No errors in the Logbook any more when a page is closed or reloaded while it loads (`Unhandled error for GET ...` with a
  `BrokenPipeError` / `ConnectionResetError` traceback per request; harmless; template's `ClientGone`, gotchas #139,
  KNOWN-ISSUES 19). A connection that the app itself loses is still logged.

## 0.3.1 (2026-12-23)

- A picture that arrives incomplete (`image incomplete: ...`, packets lost on the network) is taken again at once, up to two
  times, before a detection or a teach picture ends with an error (KNOWN-ISSUES 18). The lost pictures stay visible: they
  count in `camera/failures`, the result gets a warning and `imageRetries` (API, `result/json`), and `grab-ms` includes
  them. `result/timestamp` is the time of the picture that was used. Other camera errors end the detection as before.

## 0.3.0 (2026-12-23)

Faster matching, same results (KNOWN-ISSUES 15; with the Basler on the X7 666 → 147 ms, on the X3 5.8 → 2.7 s):
- `matcher.py` computes the same search differently: all candidates of a level are scored together instead of one call
  per pose, the rotated patterns of the coarse search are remembered, its FFTs are real ones of the smallest exact size
  (only around the search region, if one is set) on two threads. No setting, pattern or result format changes.
- Compared with 0.2.0's matcher: 498 searches (all pattern options, real, turned, darkened and rendered pictures), 907
  objects, the same ones with the same position, angle and score (differences < 1e-8 px).
- Fixed: a *Gray values* pattern was not taught exactly the same way at every start of the app (gotchas #138). Its
  positions can differ slightly from 0.2.0's once; edge patterns are not affected.

The user's UI notes of 2026-12-23:
- The column chooser of the pattern table is a gear at the right end of the title row, above the trash buttons (was a
  *Columns* button over the table).
- The area tool is one split button as high as its neighbors: it is named after its shape (Rectangle / Circle /
  Polygon, was *Area*), and a narrow caret opens the choice (was a dropdown that repeated the name). Both halves
  are highlighted while the tool is selected.
- The polygon area has five corners: switching a drawn area to *Polygon* turns it into a pentagon in the same X / Y /
  W / H (was the rectangle's four corners, which looked unchanged), and dragging with the Polygon tool draws one.
  Clicking any number of own corners works as before.

## 0.2.0 (2026-12-12)

The user's list of 2026-12-12:
- **Pattern color**: a color per pattern (editor, next to the name; default: the palette color of its number) - found
  objects, the result table, the thumbnails and the test in the editor use it (`color` in pattern.json).
- **Area shapes**: the area around the part is a rectangle, a circle (drag from its center; the ellipse inside the
  rectangle) or a polygon (click its corners; drag a corner, double-click a corner to remove it or a side to add
  one) - dropdown next to the Area tool. The rectangle's pixels outside a circle or polygon are ignored like a mask
  stroke (`shape`, `polygon` in pattern.json; the outline is drawn for found objects).
- **Zoom in the editor**: the mouse wheel over the teach picture zooms (up to 16×, at the mouse); the middle mouse
  button or Space + drag moves the zoomed picture; **Fit** shows all of it again. Drawing stays in image pixels.
- **Delete key** removes the selected item: the area (selected by a click on it or after drawing it), the search
  region (a click on it with its tool; it can now be dragged too) or a stroke.
- **List of what is drawn** under the teach picture: the area, the search region and every brush stroke (one per
  mouse down to up) with its type (Ignore / Keep, changeable) - select, Delete or the trash button removes it.
  **Remove all strokes** instead of *Clear mask* / *Clear region*.
- **Download / Upload of patterns** on the Patterns page: one JSON file with every pattern's pattern.json,
  template.png and teach.jpg (base64; `GET /patterns/export` view, `POST /patterns/import` configure). An upload
  replaces patterns of the same name (their number stays) and adds the others (with their number from the file
  when it is free); all are checked before the first is written.
- **Columns** of the pattern table: a menu chooses them (kept in the browser): Detect, #, Shape, Color, Name, Area,
  Method, Polarity, Edge contrast, Symmetry, Angles, Mirrored, Sizes, Min. score, Max. objects, Search region, Mask
  strokes, Edge points, Changed.
- **Edit pen** next to the pattern name in the result table (configure): opens that pattern in the editor.
- **One object on the picture**: a click on a result row shows only that object (again: all; **Show all**); with
  continuous detection the selection follows the same part (same pattern, nearest within 25 px).
- **Sortable tables** (Results, Patterns, History; `Kit.setupSortable`): a click on a column title sorts high → low,
  low → high, unsorted.
- **Tutorial "Show me"** (kit, all apps): the ring moved to the opened settings drawer instead of staying on the
  settings button under it (template CHANGELOG "Unreleased").
- Fixed: opening the editor for another pattern showed the previous pattern's drawing, area fields and model info
  until the new teach picture had loaded (an edit right after another could be saved with the wrong rectangle
  if one typed quickly; it also made the UI check fail now and then).
- Tested on the X7 and, for the first time, the X3 (arm64): patterns copied with Download / Upload; 15 min of
  back-to-back detection each: X7 611 ms, X3 5.0 s per detection (3 patterns, 6 objects), 111 / 104 MB RSS, no
  growth (KNOWN-ISSUES 12-14).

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
