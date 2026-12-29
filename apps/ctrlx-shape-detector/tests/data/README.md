# Test images

658 × 492 Mono8 (the Basler acA640-120gc's size). Rendered with `app.simulator.render` (gridded paper, filled and
outlined shapes, blur and noise like a camera picture). Poses: x right, y down, angle clockwise in degrees.

| File | Contents |
|---|---|
| `scene-a.png` | filled square at (150, 140) turned 10°, outlined triangle at (420, 160) turned -20°, an L-shape, a blob |
| `camera-x7.png` | **a real camera picture**: the Basler acA640-120gc on the X7 (2026-12-11, exposure 45 ms, Mono8), hand-drawn shapes on gridded paper - filled squares of 22, 42, 63 and 65 px, an outlined square, filled and outlined triangles, filled and outlined blobs. `test_matcher.RealCameraTest` turns it by software |
| `camera-x7-hard.png` | **a real camera picture** of a more difficult drawing (2026-12-28, X7, exposure 45 ms): hatched bars, crossing bars, outlined bars, a thin line, 8 hand-drawn circles between dashes, glare on the left. `test_matcher.HardDrawingTest` |
| `camera-x7-hard-dark.png` | the same drawing (moved by about 1 px) at 25 ms exposure |
| `camera-x7-parts.png` | **a real camera picture** (2026-12-29, X7, exposure 45 ms): 3 USB sticks (one on its other side) and 4 batteries (each turned about its length: another part of the label shows). Rectangles: `tests/helpers.py` PART_BOXES. `test_views` |
| `scene-b.png` | squares at (150, 140) 22° and (480, 300) -33°, the triangle at (180, 330) turned 75° (reported -45°: 3-fold), the L-shape, the blob |

`tests/helpers.py` (SQUARE_RECT, TRIANGLE_RECT, SCENE_B_*) and `tests/ui_scenario.py` teach from scene-a.png and
detect in scene-b.png.
