"""Test images for the simulated camera (camera.source = simulated) and for the unit tests.

Aravis' built-in fake camera delivers the frames (so trigger, stream and buffers run through Aravis like with a real
camera), but its content is replaced by
  * the uploaded images (app data folder images/, PNG/JPEG/BMP, in name order) when simulation.source = images, or
  * a generated scene: simulation.shapes shapes (squares, triangles, circles, L-shapes, crosses, blobs, filled or
    outlined) at random places and angles on gridded paper, drawn 4x larger and scaled down (sub-pixel exact edges),
    then blurred and noisy like a camera picture. The poses are known (Scene.expected): the unit tests measure the
    matcher's accuracy with them.

A shape's frame: origin = its center (the middle of its outline), x axis = its "0 degree" direction. A pose maps a
shape point p to the image like the matcher does: q = (x, y) + scale * R(angle) * M * p (angle clockwise on screen).
"""

import logging
import math
import os
import random
from dataclasses import dataclass

from app import imaging

log = logging.getLogger("simulator")

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp")
SUPER = 4                      # drawn this much larger, then scaled down
PAPER, GRID, INK = 200, 165, 45


def _ngon(n, r, phase=0.0):
    return [(r * math.cos(phase + 2 * math.pi * k / n), r * math.sin(phase + 2 * math.pi * k / n)) for k in range(n)]


def _blob(r, seed):
    rng = random.Random(seed)
    harmonics = [(k, rng.uniform(0.05, 0.16) / k ** 0.5, rng.uniform(0, 2 * math.pi)) for k in (2, 3, 4)]
    pts = []
    for i in range(72):
        t = 2 * math.pi * i / 72
        rr = r * (1 + sum(a * math.cos(k * t + ph) for k, a, ph in harmonics))
        pts.append((rr * math.cos(t), rr * math.sin(t)))
    return pts


# name -> (outline in the shape frame at size 1 (radius ~1), n-fold symmetry: 1 none, 0 round)
def _shape_table():
    return {
        "square": (_ngon(4, math.sqrt(2) * 0.75, math.pi / 4), 4),
        "rectangle": ([(-1.0, -0.55), (1.0, -0.55), (1.0, 0.55), (-1.0, 0.55)], 2),
        "triangle": (_ngon(3, 1.0, -math.pi / 2), 3),
        "right-triangle": ([(-0.8, 0.6), (0.8, 0.6), (-0.8, -0.7)], 1),
        "circle": (_ngon(96, 0.85), 0),
        "l-shape": ([(-0.8, -0.9), (-0.25, -0.9), (-0.25, 0.35), (0.8, 0.35), (0.8, 0.9), (-0.8, 0.9)], 1),
        "cross": ([(-0.3, -0.9), (0.3, -0.9), (0.3, -0.3), (0.9, -0.3), (0.9, 0.3), (0.3, 0.3), (0.3, 0.9),
                   (-0.3, 0.9), (-0.3, 0.3), (-0.9, 0.3), (-0.9, -0.3), (-0.3, -0.3)], 4),
        "arrow": ([(-0.9, -0.25), (0.2, -0.25), (0.2, -0.6), (0.95, 0.0), (0.2, 0.6), (0.2, 0.25), (-0.9, 0.25)], 1),
        "blob": (_blob(0.85, 11), 1),
    }


SHAPES = _shape_table()


def outline(name, size):
    """Points of a shape's outline in its frame, centered (mean of the outline = 0), size = about its diameter."""
    pts = SHAPES[name][0]
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    k = size / 2.0
    return [((x - cx) * k, (y - cy) * k) for x, y in pts]


@dataclass
class Placed:
    shape: str
    x: float
    y: float
    angle: float = 0.0
    size: float = 60.0
    filled: bool = True
    mirrored: bool = False

    def as_dict(self):
        return {"shape": self.shape, "x": round(self.x, 3), "y": round(self.y, 3), "angle": round(self.angle, 3),
                "size": round(self.size, 2), "filled": self.filled, "mirrored": self.mirrored}


@dataclass
class Scene:
    frame: object            # imaging.Frame
    expected: list           # [Placed] of a generated scene; [] for image files
    source: str              # "generated" or the file name


def render(width, height, placed, grid=25.0, blur=0.8, noise=2.5, seed=0, line=3.0):
    """Gray uint8 image of the shapes (list of Placed) on gridded paper."""
    cv2, np = imaging.cv()
    W, H = width * SUPER, height * SUPER
    img = np.full((H, W), PAPER, np.uint8)
    if grid:
        g = grid * SUPER
        for k in range(int(W / g) + 1):
            x = int(round(k * g + 0.37 * g))
            cv2.line(img, (x, 0), (x, H - 1), GRID, SUPER)
        for k in range(int(H / g) + 1):
            y = int(round(k * g + 0.61 * g))
            cv2.line(img, (0, y), (W - 1, y), GRID, SUPER)
    shift = 4
    for p in placed:
        pts = np.array(outline(p.shape, p.size), np.float64)
        if p.mirrored:
            pts[:, 0] *= -1
        a = math.radians(p.angle)
        r = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        q = pts @ r.T + np.array([p.x, p.y])
        # image pixel centers are whole numbers: pixel i covers [i - 0.5, i + 0.5) -> super pixels from (i - 0.5) * S
        qs = ((q + 0.5) * SUPER - 0.5) * (1 << shift)
        qi = np.round(qs).astype(np.int32).reshape(-1, 1, 2)
        if p.filled:
            cv2.fillPoly(img, [qi], INK, cv2.LINE_AA, shift)
        else:
            cv2.polylines(img, [qi], True, INK, max(1, int(round(line * SUPER))), cv2.LINE_AA, shift)
    small = cv2.resize(img, (width, height), interpolation=cv2.INTER_AREA)
    if blur:
        small = cv2.GaussianBlur(small, (0, 0), blur)
    if noise:
        n = np.random.default_rng(seed).normal(0, noise, small.shape)
        small = np.clip(small.astype(np.float64) + n, 0, 255).astype(np.uint8)
    return small


def random_scene(width, height, count, rng, sizes=(40, 90), shapes=None, outline_share=0.35):
    """Non-overlapping random placements."""
    names = list(shapes or SHAPES)
    placed = []
    tries = 0
    while len(placed) < count and tries < count * 60:
        tries += 1
        size = rng.uniform(*sizes)
        r = size * 0.75
        x = rng.uniform(r + 4, width - r - 4)
        y = rng.uniform(r + 4, height - r - 4)
        if any(math.hypot(x - p.x, y - p.y) < r + p.size * 0.75 + 6 for p in placed):
            continue
        placed.append(Placed(rng.choice(names), x, y, rng.uniform(-180, 180), size, rng.random() > outline_share))
    return placed


class Simulator:
    def __init__(self, images_dir, seed=None):
        self.images_dir = images_dir
        self._rng = random.Random(seed)
        self._file_index = 0
        self._layout = None

    def image_files(self):
        try:
            names = sorted(n for n in os.listdir(self.images_dir) if n.lower().endswith(IMAGE_EXT))
        except OSError:
            return []
        return [os.path.join(self.images_dir, n) for n in names]

    def next_scene(self, sim, frame_id=0):
        """sim: the simulation settings (source, width, height, shapes, motion)."""
        if sim.get("source") == "images":
            files = self.image_files()
            if files:
                path = files[self._file_index % len(files)]
                self._file_index += 1
                try:
                    with open(path, "rb") as f:
                        img = imaging.decode_image(f.read())
                except OSError as exc:
                    img = None
                    log.warning("Cannot read test image %s: %s", path, exc)
                if img is not None:
                    fmt = "Mono8" if img.ndim == 2 else "BGR8"
                    return Scene(imaging.Frame(img, fmt, frame_id=frame_id), [], os.path.basename(path))
                log.warning("Not an image: %s", path)
        return self.generate(sim["width"], sim["height"], sim["shapes"], frame_id, sim.get("motion", "random"))

    def generate(self, width, height, count, frame_id=0, motion="random"):
        """A scene; motion "random" = new places every frame, "fixed" = the same shapes moved and turned a little
        (a part on a conveyor: teach once, then find it again)."""
        r = self._rng
        if motion == "fixed" and self._layout and self._layout[0] == (width, height, count):
            placed = [Placed(p.shape, p.x + r.uniform(-15, 15), p.y + r.uniform(-15, 15),
                             p.angle + r.uniform(-25, 25), p.size, p.filled) for p in self._layout[1]]
        else:
            placed = random_scene(width, height, count, r)
            self._layout = ((width, height, count), placed)
        img = render(width, height, placed, seed=r.randrange(2 ** 32))
        return Scene(imaging.Frame(img, "Mono8", frame_id=frame_id), placed, "generated")
