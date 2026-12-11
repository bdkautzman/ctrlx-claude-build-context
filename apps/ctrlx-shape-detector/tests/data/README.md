# Test images

658 × 492 Mono8 (the Basler acA640-120gc's size), rendered with `app.simulator.render` (gridded paper, filled and
outlined shapes, blur and noise like a camera picture). Poses: x right, y down, angle clockwise in degrees.

| File | Contents |
|---|---|
| `scene-a.png` | filled square at (150, 140) turned 10°, outlined triangle at (420, 160) turned -20°, an L-shape, a blob |
| `scene-b.png` | squares at (150, 140) 22° and (480, 300) -33°, the triangle at (180, 330) turned 75° (reported -45°: 3-fold), the L-shape, the blob |

`tests/helpers.py` (SQUARE_RECT, TRIANGLE_RECT, SCENE_B_*) and `tests/ui_scenario.py` teach from scene-a.png and
detect in scene-b.png.
