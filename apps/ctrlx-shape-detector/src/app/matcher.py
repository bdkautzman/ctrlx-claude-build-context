"""Shape matching with OpenCV + numpy: a taught pattern is found again, rotated (and optionally scaled or mirrored).

Two methods per pattern (pattern parameter "method"):
  edge  (default): the direction of the pattern's edges is compared with the image's edge directions (Steger's
        similarity measure: the mean cosine between model and image gradient directions, both as unit vectors). Does
        not depend on the contrast, so it copes with lighting changes, and clutter or a covered part only lowers the
        score by the share of the pattern's edges it hides.
  gray: normalized cross-correlation of the gray values (gain and offset do not matter); for printed or textured
        parts under stable light.

Coordinates: image pixels, x to the right, y down, pixel centers at whole numbers ((0, 0) = center of the top-left
pixel). Angles in degrees, clockwise on the screen positive (that is the plain rotation matrix in y-down coordinates),
-180 < angle <= 180.

A pattern (the "model") is taught from a gray image, a rotated rectangle around the part (rect: center, size, angle)
and an optional mask of areas to ignore. Its frame:
  * origin = the reference point, the center of the pattern's edge points (for a symmetric shape its center of
    symmetry), the X/Y that is reported;
  * axes = the teach rectangle's axes: a found object's angle is the direction of the rectangle's x axis in the
    image. The taught part itself reports the rectangle's angle (0 for an unrotated rectangle).
A pose maps a model point p to the image: q = t + s * R(angle) * M * p, M = mirror about the pattern's y axis.

Search, coarse to fine over an image pyramid (cv2.pyrDown, level L = 1/2^L):
  1. top level: for every rotation (and scale, mirror) the score of every position at once, through one FFT
     correlation of the image's unit-gradient field (as complex numbers) with the rotated model; candidates = local
     maxima of the best score over all hypotheses;
  2. each lower level: local search +-2 px, +-2 angle steps around each candidate (point sampling with cv2.remap);
  3. level 0: least-squares fit - edge: every model point looks for the image edge along its normal (sub-pixel),
     then a rigid (or similarity) transform minimizes the point-to-edge distances (robust weights, iterated);
     gray: Gauss-Newton on the gray values with gain/offset.
Symmetric patterns (a square looks the same after 90 deg) are recognized when teaching; the top-level search then
covers only 360/n degrees, each place found is then also tried in its other n-1 orientations (real parts are never
exactly symmetric: the best fit decides the position), and the angle is reported in (-180/n, 180/n].

Speed (0.3.0, KNOWN-ISSUES 15): all candidates of a level are scored in a few big numpy / OpenCV calls instead of one
call per pose, the rotated kernels of the top level are remembered with the pattern, its FFTs are real ones of the
smallest exact size and run on two threads (a ctrlX CORE gives an app two cores). Measured with the same results as the
pose-by-pose code of 0.2.0.
"""

import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import List, Optional

from app import imaging

log = logging.getLogger("matcher")

EDGE, GRAY = "edge", "gray"
METHODS = (EDGE, GRAY)
SAME, ANY = "same", "any"

MIN_TOP_SIZE = 10          # px: the pattern's size at the top pyramid level (build_model)
MIN_TOP_POINTS = 20        # model points at the top level: with 12-15 a battery's place did not stand out from wood grain
                           # and lettering, and it was missed even in its own teach picture (KNOWN-ISSUES 28)
SEARCH_RATIO = 0.7         # edge threshold in searched images = this * the pattern's contrast. The pattern itself has
                           # only edges >= its contrast, so none of them drops out when a picture is a little weaker
                           # (pencil hatching: score 0.80 -> 0.98); lower finds more in the dark, but also finds
                           # fainter look-alikes (KNOWN-ISSUES 25)
MAX_LEVELS = 5
MAX_POINTS_L0 = 1500       # model points used at level 0 (edge)
MAX_POINTS = 800           # at the other levels
MAX_GRAY_POINTS_L0 = 3000
TOP_SPREAD_SIGMA = 1.0     # blur of the top level's direction field: tolerates ~1 px between the angle steps
ANGLE_STEP_FACTOR = 1.5    # top level: angle step = factor / radius (rad)
GREEDINESS = 0.7           # top-level threshold = minScore * self score * this
PRUNE_RATIO = 0.75         # a candidate below minScore * the pattern's own score * this at a level is dropped
GRAY_WINDOW_STEP = 15.0    # deg
GRAY_PEAKS_FACTOR = 5      # gray method: this many times the places; their exact score then chooses the ...
GRAY_CANDIDATES = 40       # ... candidates that are searched further
TOP_PEAKS_MIN = 20         # places taken from the top level: at least this many,
TOP_PEAKS_PER_RESULT = 6   # or this many per wanted result
HYPS_PER_PEAK = 3          # distinct angles (scales, mirror) refined per place
HYP_REACH = 4              # px (top level): how far from the place's peak each of them may have its own best position
HYP_RATIO = 0.8            # ... each scoring at least this share of the place's best
TOP_MAP_BUDGET = 32_000_000  # top-level scores kept in RAM (float16: 64 MB); more: computed twice
SYMMETRY_RATIO = 0.5       # a rotated copy scoring this share of the self score is the same shape (hand-drawn
                           # shapes are not exact: a 66 x 63 px "square" reaches 0.54 at 90 deg)
SYMMETRY_MARGIN = 0.2      # ... and stands out this much from its score at unrelated angles (the baseline)
ROUND_RATIO = 0.7          # round: every test angle reaches this share
SYM_SHIFT = 2              # px: a rotated copy may move this much (hand-drawn shapes),
SYM_ANGLE_TOL = 3          # deg: and turn this much
GRAY_SYMMETRY_RATIO = 0.85  # gray method: ... and its gray values this well
SYMMETRY_ORDERS = (8, 6, 5, 4, 3, 2)
# angles >= 11 deg away from every multiple of 360/n (n = 2..8): a shape matching itself there is round (or, when
# it matches there only half-way, a smooth blob - its baseline, which an n-fold peak has to stand out from)
ROUND_TEST_ANGLES = (23.0, 33.0, 103.0, 157.0, 251.0)
TOP_CHUNK = 16             # top level: hypotheses per round
KERNEL_CACHE = 64          # rounds of rotated kernels (~2 KB per hypothesis) remembered per pattern
POSE_BATCH = 16            # poses scored per numpy / OpenCV call: at most this many,
BATCH_BYTES = 1_000_000    # and no array above this: from 1 MiB on every new one comes fresh from the system
                           # (MALLOC_MMAP_THRESHOLD_ in snapcraft.yaml)
FIT_SAMPLES = 200_000      # image samples per call of the level-0 fit
FIELD_BORDER = 8           # px of zeros around the unit gradient field (_scores_near reads whole 6 x 6 pixel blocks)
NEAR = 2                   # px: local search +-2 on the lower levels
ACCEPT_PX = 6.0            # px: edges this close to one the examples share belong to it (build_model accept)
CROP_MARGIN = 32           # px around the teach rectangle kept with the pattern
ICP_ITERATIONS = 10
GN_ITERATIONS = 12


def _cv():
    return imaging.cv()


# ---------------------------------------------------------------------------------------------------------------
# geometry
def rot(deg):
    """2x2 rotation, clockwise on screen positive (y down)."""
    _, np = _cv()
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s], [s, c]], np.float64)


def wrap180(deg):
    """-> (-180, 180]"""
    d = math.fmod(deg, 360.0)
    if d > 180.0:
        d -= 360.0
    elif d <= -180.0:
        d += 360.0
    return d


def wrap_symmetric(deg, order):
    """Angle -> the equivalent one in (-180/n, 180/n] for an n-fold symmetric pattern; 0 for a round one."""
    if order == 0:
        return 0.0
    if order <= 1:
        return wrap180(deg)
    period = 360.0 / order
    d = math.fmod(deg, period)
    if d > period / 2:
        d -= period
    elif d <= -period / 2:
        d += period
    return d


def rect_corners(cx, cy, w, h, angle):
    """Corners of a rotated rectangle (top-left, top-right, bottom-right, bottom-left in its own frame)."""
    _, np = _cv()
    r = rot(angle)
    local = np.array([[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]])
    return local @ r.T + np.array([cx, cy])


def transform_points(pts, x, y, angle, scale=1.0, mirrored=False):
    """Model points (n, 2) -> image points for a pose."""
    _, np = _cv()
    p = np.asarray(pts, np.float64).reshape(-1, 2)
    if mirrored:
        p = p * np.array([-1.0, 1.0])
    return (scale * p) @ rot(angle).T + np.array([x, y])


# ---------------------------------------------------------------------------------------------------------------
# image fields
def pyramid(gray, levels):
    """[level 0 .. levels-1] of a uint8 image (cv2.pyrDown: level L pixel (x, y) is at level 0 (x, y) * 2^L)."""
    cv2, _ = _cv()
    out = [gray]
    for _ in range(1, levels):
        if min(out[-1].shape[:2]) < 4:
            break
        out.append(cv2.pyrDown(out[-1]))
    return out


def smooth_for_gradient(img, level):
    """Level 0 gets a light blur against noise; the other levels are already smoothed by pyrDown."""
    cv2, _ = _cv()
    return cv2.GaussianBlur(img, (0, 0), 0.8) if level == 0 else img


def gradients(img, level):
    """uint8 image -> gx, gy (float32, gray levels per pixel)."""
    cv2, _ = _cv()
    src = smooth_for_gradient(img, level)
    gx = cv2.Sobel(src, cv2.CV_32F, 1, 0, ksize=3, scale=0.125)
    gy = cv2.Sobel(src, cv2.CV_32F, 0, 1, ksize=3, scale=0.125)
    return gx, gy


def unit_field(gx, gy, threshold, border=0):
    """Unit gradient vectors where the magnitude reaches threshold, else 0 -> (H, W, 2) float32, with `border` px of
    zeros around. In place: no big temporary arrays."""
    cv2, np = _cv()
    h, w = gx.shape
    out = np.zeros((h + 2 * border, w + 2 * border, 2), np.float32)
    inner = out[border:border + h, border:border + w]
    inv = cv2.magnitude(gx, gy)
    inv[inv < max(threshold, 1e-3)] = np.inf
    np.divide(1.0, inv, out=inv)
    np.multiply(gx, inv, out=inner[..., 0])
    np.multiply(gy, inv, out=inner[..., 1])
    return out


def sample(field, xs, ys):
    """Bilinear samples of a (H, W[, C]) float32 image at float positions (any shape) -> (..., C); 0 outside."""
    cv2, np = _cv()
    shape = xs.shape
    n = int(xs.size)
    cols = min(max(n, 1), 4096)                  # cv2.remap: rows and columns < 32767
    rows = -(-n // cols)
    mx = np.full(rows * cols, -10.0, np.float32)
    my = np.full(rows * cols, -10.0, np.float32)
    mx[:n] = xs.reshape(-1)
    my[:n] = ys.reshape(-1)
    out = cv2.remap(field, mx.reshape(rows, cols), my.reshape(rows, cols), cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    channels = 1 if field.ndim == 2 else field.shape[2]
    out = out.reshape(rows * cols, channels)[:n]
    return out.reshape(shape + ((channels,) if channels > 1 else ()))


# ---------------------------------------------------------------------------------------------------------------
# model
@dataclass
class Level:
    level: int
    pts: object               # (n, 2) float64: model points in the pattern frame, in this level's pixels
    dirs: object              # (n, 2) float64: unit gradient direction at each point (edge), pattern frame
    vals: object = None       # (n,) float64: gray values (gray method)
    radius: float = 1.0       # largest distance of a point from the origin (level pixels)
    self_score: float = 1.0   # score at the taught place in the teach image (measured when teaching)


@dataclass
class Model:
    method: str
    levels: List[Level]
    contrast: float                   # edge threshold of the pattern (gray levels per pixel)
    search_contrast: float            # edge threshold in searched images
    polarity: str
    rect_size: tuple                  # (w, h) of the teach rectangle
    rect_offset: tuple                # teach rectangle center in the pattern frame
    ref_in_crop: tuple                # reference point in the crop the model was built from
    rect_angle: float                 # the teach rectangle's angle = the taught part's angle
    symmetry_auto: int = 1            # detected: 1 none, n-fold, 0 round
    symmetry_scores: dict = field(default_factory=dict)
    center: tuple = (0.0, 0.0)        # what a symmetric pattern is turned about, in its own frame (views._find_center)
    top_self: float = 1.0             # score of the pattern on itself at the top level (normalizes the threshold)
    extent: tuple = (0.0, 0.0, 1.0, 1.0, 0.0)   # smallest box around the edges, pattern frame: x, y, w, h, angle
    outline: object = None            # (k, 2) level-0 points for drawing
    warnings: list = field(default_factory=list)
    kernels: dict = field(default_factory=dict, repr=False)   # top level: rotated kernels (_top_kernels)

    @property
    def num_levels(self):
        return len(self.levels)

    def rect_frame_corners(self):
        """The teach rectangle's corners in the pattern frame."""
        cx, cy = self.rect_offset
        w, h = self.rect_size
        return rect_corners(cx, cy, w, h, 0.0)

    def summary(self):
        return {
            "method": self.method,
            "levels": self.num_levels,
            "points": [int(len(lv.pts)) for lv in self.levels],
            "contrast": round(self.contrast, 2),
            "searchContrast": round(self.search_contrast, 2),
            "symmetryDetected": self.symmetry_auto,
            "symmetryScores": {str(k): round(v, 3) for k, v in self.symmetry_scores.items()},
            "rectAngle": round(self.rect_angle, 3),
            "warnings": list(self.warnings),
        }


def auto_contrast(mag_values):
    """Edge threshold from the gradient magnitudes inside the teach rectangle: a share of its strongest edges, so
    weak structure (paper texture, faint grid lines) stays out of the pattern."""
    _, np = _cv()
    if mag_values.size == 0:
        return 10.0
    strong = float(np.percentile(mag_values, 98))
    return max(4.0, 0.35 * strong)


def _inside_rect(xs, ys, rect, border):
    _, np = _cv()
    cx, cy, w, h, angle = rect
    r = rot(-angle)
    dx, dy = xs - cx, ys - cy
    u = r[0, 0] * dx + r[0, 1] * dy
    v = r[1, 0] * dx + r[1, 1] * dy
    return (np.abs(u) <= w / 2 - border) & (np.abs(v) <= h / 2 - border)


def _subsample(n, limit, seed=7):
    _, np = _cv()
    if n <= limit:
        return np.arange(n)
    return np.sort(np.random.default_rng(seed).choice(n, limit, replace=False))


def build_model(crop, rect, care=None, method=EDGE, contrast=None, search_contrast=None, polarity=SAME,
                max_levels=None, accept=None, symmetry=True):
    """Teach a pattern.

    crop: uint8 gray image holding the part; rect: (cx, cy, w, h, angle) of the teach rectangle in crop pixels;
    care: uint8 mask of the crop (0 = ignore) or None; contrast: edge threshold, None = automatic;
    search_contrast: None = SEARCH_RATIO * contrast. accept: (dg, db), for every crop pixel the distance to the nearest
    edge to use and to the nearest one to leave out (views.py: edges the examples of a pattern share); symmetry: False
    skips its detection. Raises ValueError when the rectangle holds too little structure."""
    cv2, np = _cv()
    if crop.ndim != 2:
        raise ValueError("teach image must be gray")
    cx, cy, w, h, angle = (float(v) for v in rect)
    if w < 8 or h < 8:
        raise ValueError("the pattern rectangle must be at least 8 x 8 pixels")
    H, W = crop.shape
    if care is None:
        care = np.full((H, W), 255, np.uint8)
    if accept is not None:
        care = np.where((accept[0] <= accept[1]) & (accept[0] < ACCEPT_PX), care, 0).astype(np.uint8)
    warnings = []

    # level 0 gradients and edge points
    gx0, gy0 = gradients(crop, 0)
    mag0 = cv2.magnitude(gx0, gy0)
    yy, xx = np.mgrid[0:H, 0:W]
    in_rect0 = _inside_rect(xx, yy, (cx, cy, w, h, angle), 1.0) & (care > 127)
    if contrast is None or contrast <= 0:
        contrast = auto_contrast(mag0[in_rect0])
    contrast = float(contrast)
    if search_contrast is None or search_contrast <= 0:
        search_contrast = SEARCH_RATIO * contrast

    pyr = pyramid(crop, MAX_LEVELS)
    care_pyr = pyramid(care, MAX_LEVELS)

    def edge_points(level):
        img = pyr[level]
        src = smooth_for_gradient(img, level)
        gx, gy = gradients(img, level)
        edges = cv2.Canny(src, 8.0 * contrast, 8.0 * contrast, apertureSize=3, L2gradient=True)
        ys, xs = np.nonzero(edges)
        f = 2.0 ** level
        rect_l = (cx / f, cy / f, w / f, h / f, angle)
        keep = _inside_rect(xs, ys, rect_l, 1.0)
        if accept is None or level == 0:
            keep &= care_pyr[level][ys, xs] > 127
        else:                          # the band around the edges to use is thinner than a pixel of the upper levels
            y0, x0 = np.minimum((ys * f).astype(int), H - 1), np.minimum((xs * f).astype(int), W - 1)
            keep &= (accept[0][y0, x0] <= accept[1][y0, x0]) & (accept[0][y0, x0] < ACCEPT_PX + 2 * f)
        xs, ys = xs[keep], ys[keep]
        gxs, gys = gx[ys, xs], gy[ys, xs]
        m = np.hypot(gxs, gys)
        ok = m > 1e-6
        return xs[ok].astype(np.float64), ys[ok].astype(np.float64), gxs[ok] / m[ok], gys[ok] / m[ok]

    xs0, ys0, ux0, uy0 = edge_points(0)
    # the band of 4 px around the pattern's own edges, and there only gradients that point like the nearest edge
    # point's: other structure in the rectangle (the paper's grid, texture) is not part of the model
    strong = np.zeros((H, W), bool)
    if len(xs0) >= 8:
        not_edge = np.full((H, W), 255, np.uint8)
        not_edge[ys0.astype(np.intp), xs0.astype(np.intp)] = 0
        dist, labels = cv2.distanceTransformWithLabels(not_edge, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        order = np.lexsort((xs0, ys0))               # labels number the edge pixels in row-major order
        nearest = order[np.clip(labels - 1, 0, len(xs0) - 1)]
        agree = (gx0 * ux0[nearest] + gy0 * uy0[nearest]) / np.maximum(mag0, 1e-6)
        strong = in_rect0 & (dist <= 4.0) & (agree > 0.7)
    if strong.any():
        # center of the edges: every pixel at an edge weighted with its gradient - across an edge the gradient adds
        # up to the edge's contrast whatever its direction, so each piece of edge counts by its length (thinned edge
        # pixels don't: a diagonal edge has 1/1.41 of them per length, Canny leaves some pieces 2 px wide).
        # No threshold on the gradient: cutting the edge profiles shifted the center up to 1.1 px (a square at
        # 0 deg); without the band the paper's grid pulled it. Left: an edge counts by its contrast, so where the
        # grid meets a part's edge it counts a little less. Rendered parts: within 0.36 px of the geometric center
        # on gridded paper, 0.15 px (filled) / 0.32 px (outlined) on plain paper; and it is the same point on the
        # part in every image (2026-12-11, tests/test_matcher.py TeachCenterTest)
        wgt = mag0[strong].astype(np.float64)
        ref = (float((xx[strong] * wgt).sum() / wgt.sum()), float((yy[strong] * wgt).sum() / wgt.sum()))
    else:
        ref = (cx, cy)
        if method == EDGE:
            raise ValueError("too few edges in the pattern rectangle ({} points) - lower the contrast or draw "
                             "the rectangle around a part with clear edges".format(len(xs0)))
        warnings.append("few edges: the reference point is the rectangle center")
    to_frame = rot(-angle)

    def frame(xs, ys, level):
        f = 2.0 ** level
        rel = np.stack([xs - ref[0] / f, ys - ref[1] / f], axis=1)
        return rel @ to_frame.T

    # the smallest box around the pattern's own edges, however the rectangle was drawn around them
    extent = (0.0, 0.0, w, h, 0.0)
    if len(xs0) >= 8:
        (bx, by), (bw, bh), ba = cv2.minAreaRect(frame(xs0, ys0, 0).astype(np.float32))
        extent = (bx, by, bw + 1.0, bh + 1.0, ba)
    # how far the pattern can shrink: a long narrow one as far as a square of the same circumference
    size = (extent[2] + extent[3]) / 2.0 if method == EDGE else min(w, h)
    levels = []
    limit_levels = max_levels or MAX_LEVELS
    for level in range(min(limit_levels, len(pyr))):
        f = 2.0 ** level
        if level > 0 and size / f < MIN_TOP_SIZE:
            break
        if method == EDGE:
            xs, ys, ux, uy = (xs0, ys0, ux0, uy0) if level == 0 else edge_points(level)
            if level > 0 and len(xs) < MIN_TOP_POINTS:
                break
            idx = _subsample(len(xs), MAX_POINTS_L0 if level == 0 else MAX_POINTS)
            pts = frame(xs[idx], ys[idx], level)
            dirs = np.stack([ux[idx], uy[idx]], axis=1) @ to_frame.T
            vals = None
        else:
            img = pyr[level]
            hl, wl = img.shape
            gy_, gx_ = np.mgrid[0:hl, 0:wl]
            keep = _inside_rect(gx_, gy_, (cx / f, cy / f, w / f, h / f, angle), 0.5) & (care_pyr[level] > 127)
            xs, ys = gx_[keep].astype(np.float64), gy_[keep].astype(np.float64)
            vals_all = img[keep].astype(np.float64)
            if level > 0 and len(xs) < 4 * MIN_TOP_POINTS:
                break
            if level == 0 and len(xs) > MAX_GRAY_POINTS_L0:
                # prefer the informative pixels: all strong-gradient ones, the rest evenly. Sorted by the exact squared
                # gradient, equal ones in pixel order: cv2.magnitude's last bit changes with the memory address, and
                # with thousands of equal gradients that picked other pixels at every start (gotchas #138)
                g = gx0[keep].astype(np.float64) ** 2 + gy0[keep].astype(np.float64) ** 2
                order = np.argsort(-g, kind="stable")
                n_strong = MAX_GRAY_POINTS_L0 // 2
                rest = order[n_strong:]
                pick = np.concatenate([order[:n_strong], rest[_subsample(len(rest), MAX_GRAY_POINTS_L0 - n_strong)]])
                idx = np.sort(pick)
            elif level > 0 and len(xs) > MAX_POINTS * 3:
                idx = _subsample(len(xs), MAX_POINTS * 3)
            else:
                idx = np.arange(len(xs))
            pts = frame(xs[idx], ys[idx], level)
            dirs = np.zeros_like(pts)
            vals = vals_all[idx]
            if float(vals.std()) < 2.0:
                raise ValueError("the pattern rectangle has (almost) no gray-value structure")
        radius = float(np.sqrt((pts ** 2).sum(axis=1)).max()) if len(pts) else 1.0
        levels.append(Level(level, pts, dirs, vals, max(radius, 1.0)))
    if not levels:
        raise ValueError("the pattern rectangle holds too little structure")

    rect_offset = tuple((np.array([cx - ref[0], cy - ref[1]]) @ to_frame.T).tolist())
    outline_src = frame(xs0, ys0, 0) if len(xs0) else levels[0].pts
    outline = outline_src[_subsample(len(outline_src), 400)]
    model = Model(method=method, levels=levels, contrast=contrast, search_contrast=float(search_contrast),
                  polarity=polarity, rect_size=(w, h), rect_offset=rect_offset, ref_in_crop=ref, rect_angle=angle,
                  extent=extent, outline=outline, warnings=warnings)
    # normalization of the top-level score and the symmetry, both measured on the teach crop itself
    pyr_fields = _Fields(crop)
    model.top_self = max(1e-3, _self_top_score(model, pyr_fields, ref))
    for li, lv in enumerate(model.levels):
        f = 2.0 ** lv.level
        lv.self_score = max(1e-3, float(_scores(model, pyr_fields, li, [(ref[0] / f, ref[1] / f, angle, 1.0,
                                                                         False)])[0, 0]))
    # symmetry from the edges (gray-value correlation is too tolerant: a filled square scores half at 45 deg); a gray
    # pattern's gray values must agree (a symmetric outline with lettering is not symmetric)
    if symmetry and len(xs0) >= 8:
        idx = _subsample(len(xs0), 600)
        probe = Level(0, frame(xs0[idx], ys0[idx], 0), np.stack([ux0[idx], uy0[idx]], axis=1) @ to_frame.T)
        model.symmetry_auto, model.symmetry_scores = _detect_symmetry(model, pyr_fields, ref, probe)
        if method == GRAY and model.symmetry_auto != 1:
            model.symmetry_auto = _gray_symmetry(model, pyr_fields, ref, model.symmetry_auto)
    if model.num_levels == 1:
        model.warnings.append("small pattern: no coarse search level (slower search)")
    log.debug("Model %s: levels %d, points %s, contrast %.1f, symmetry %d, top self %.3f", method,
              model.num_levels, [len(lv.pts) for lv in levels], contrast, model.symmetry_auto, model.top_self)
    return model


# ---------------------------------------------------------------------------------------------------------------
# search image fields (lazy, per pyramid level)
class _Fields:
    """The pyramid of one image and the fields the matcher needs, computed on first use."""

    def __init__(self, gray):
        self.pyr = pyramid(gray, MAX_LEVELS)
        self._cache = {}

    def level_image(self, level):
        return self.pyr[level]

    def unit(self, level, threshold, spread=0.0):
        """Unit gradient field; without spread it is the inner part of unit_padded()."""
        if spread <= 0:
            b = FIELD_BORDER
            return self.unit_padded(level, threshold)[b:-b, b:-b]
        key = ("unit", level, round(threshold, 3), spread)
        if key not in self._cache:
            cv2, _ = _cv()
            self._cache[key] = cv2.GaussianBlur(unit_field(*self.grad(level), threshold), (0, 0), spread)
        return self._cache[key]

    def unit_padded(self, level, threshold):
        """The unit gradient field with FIELD_BORDER px of zeros around it."""
        key = ("padded", level, round(threshold, 3))
        if key not in self._cache:
            self._cache[key] = unit_field(*self.grad(level), threshold, FIELD_BORDER)
        return self._cache[key]

    def grad(self, level):
        key = ("grad", level)
        if key not in self._cache:
            cv2, _ = _cv()
            gx, gy = gradients(self.pyr[level], level)
            self._cache[key] = (gx, gy)
        return self._cache[key]

    def grad2(self, level):
        """gx, gy as one 2-channel image (sampling both with one remap)."""
        key = ("grad2", level)
        if key not in self._cache:
            cv2, _ = _cv()
            gx, gy = self.grad(level)
            self._cache[key] = cv2.merge([gx, gy])
        return self._cache[key]

    def gray(self, level):
        """float32 gray, smoothed like the gradients."""
        key = ("gray", level)
        if key not in self._cache:
            _, np = _cv()
            self._cache[key] = smooth_for_gradient(self.pyr[level], level).astype(np.float32)
        return self._cache[key]

    def gray_f(self, level):
        """float32 gray (smoothed like the gradients) + gx + gy as a 3-channel image (gray method)."""
        key = ("grayf", level)
        if key not in self._cache:
            cv2, _ = _cv()
            gx, gy = self.grad(level)
            self._cache[key] = cv2.merge([self.gray(level), gx, gy])
        return self._cache[key]

    def spectrum(self, key, make):
        if key not in self._cache:
            self._cache[key] = make()
        return self._cache[key]


# ---------------------------------------------------------------------------------------------------------------
# scoring helpers
def _pose_points(level, angle, scale, mirrored):
    _, np = _cv()
    r = rot(angle)
    p = level.pts
    d = level.dirs
    if mirrored:
        p = p * np.array([-1.0, 1.0])
        d = d * np.array([-1.0, 1.0])
    return (scale * p) @ r.T, d @ r.T


def _offsets(reach):
    """Whole-pixel offsets of a local search, row by row: (2 * reach + 1)^2 of (dx, dy)."""
    _, np = _cv()
    r = range(-reach, reach + 1)
    return np.array([(dx, dy) for dy in r for dx in r], np.int32)


def _pose_arrays(poses):
    """[(x, y, angle, scale, mirrored)] -> x, y, angle, scale (float64) and the mirror sign (-1 / 1)."""
    _, np = _cv()
    a = np.array(poses, np.float64).reshape(-1, 5)
    return a[:, 0].copy(), a[:, 1].copy(), a[:, 2].copy(), a[:, 3].copy(), np.where(a[:, 4] != 0, -1.0, 1.0)


def _turned(lv, angle, scale, sign):
    """The model points and directions of a level for m poses (arrays) -> px, py, nx, ny, each (m, n)."""
    _, np = _cv()
    a = np.radians(angle)[:, None]
    c, s = np.cos(a), np.sin(a)
    sign, scale = sign[:, None], scale[:, None]
    x, y = lv.pts[None, :, 0] * sign * scale, lv.pts[None, :, 1] * scale
    dx, dy = lv.dirs[None, :, 0] * sign, lv.dirs[None, :, 1]
    return c * x - s * y, s * x + c * y, c * dx - s * dy, s * dx + c * dy


def _scores(model, fields, level_idx, poses, reach=0):
    """Scores of poses [(x, y, angle, scale, mirrored)] (in that level's pixels), each at the offsets of a local search
    of +-reach px -> (poses, (2 * reach + 1)^2)."""
    _, np = _cv()
    lv = model.levels[level_idx]
    x, y, angle, scale, sign = _pose_arrays(poses)
    out = np.empty((len(x), (2 * reach + 1) ** 2), np.float32)
    near = model.method == EDGE and reach == NEAR
    per_pose = len(lv.pts) * ((2 * NEAR + 2) ** 2 if near else out.shape[1]) * (8 if model.method == EDGE else 4)
    batch = max(1, min(POSE_BATCH, BATCH_BYTES // per_pose))
    for b in range(0, len(x), batch):
        q = slice(b, b + batch)
        px, py, nx, ny = _turned(lv, angle[q], scale[q], sign[q])
        # image positions in 1/32 px (cv2.remap's own resolution): a whole-pixel offset changes only the pixel
        qx = np.rint((px + x[q][:, None]).astype(np.float32) * 32).astype(np.int64)
        qy = np.rint((py + y[q][:, None]).astype(np.float32) * 32).astype(np.int64)
        if near:
            s = _scores_near(fields.unit_padded(lv.level, model.search_contrast), qx, qy, nx, ny)
        elif model.method == EDGE:
            v = _sample_offsets(fields.unit(lv.level, model.search_contrast), qx, qy, reach)
            d = np.stack([nx, ny], axis=-1).astype(np.float32).reshape(len(qx), -1, 1)
            s = np.matmul(v.reshape(v.shape[0], v.shape[1], -1), d)[..., 0] / len(lv.pts)
        else:                                           # normalized cross-correlation of the gray values
            t = lv.vals - lv.vals.mean()
            tn = math.sqrt(float((t * t).sum())) or 1.0
            img = fields.gray(lv.level)                 # outside the image: its mean gray, as in _top_maps
            v = _sample_offsets(img, qx, qy, reach, float(img.mean()))
            v = v - v.mean(axis=2, keepdims=True)
            s = (v @ t.astype(np.float32)) / (tn * np.maximum(np.sqrt(np.einsum("ijk,ijk->ij", v, v)), 1e-6))
        out[q] = np.abs(s) if model.polarity == ANY else np.maximum(s, 0.0)
    return out


def _sample_offsets(img, qx, qy, reach, outside=0.0):
    """Bilinear samples of an image at positions in 1/32 px (m, n), at every offset -> (m, offsets, n[, 2]);
    `outside` beyond its border."""
    cv2, np = _cv()
    offs = _offsets(reach)
    m, n = qx.shape
    pos = np.stack([qx >> 5, qy >> 5], axis=-1)[:, None] + offs[None, :, None]
    pos = np.clip(pos, -32768, 32767).astype(np.int16).reshape(m * len(offs), n, 2)
    frac = np.repeat((((qy & 31) << 5) | (qx & 31)).astype(np.uint16), len(offs), axis=0)
    out = cv2.remap(img, pos, frac, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=outside)
    return out.reshape((m, len(offs), n) + img.shape[2:])


def _scores_near(padded, qx, qy, nx, ny):
    """Mean of field * direction at the 25 offsets of a +-2 px search (as _sample_offsets + the sum over the points, but
    each point reads its 6 x 6 pixels once instead of 4 pixels 25 times). padded: _Fields.unit_padded."""
    _, np = _cv()
    k = 2 * NEAR + 2
    h, w = padded.shape[:2]
    # one item = k pixels of a row (2 float32 each), starting at every pixel
    rows = np.ndarray((h, w - k + 1), "V%d" % (8 * k), padded, 0, (padded.strides[0], 8))
    m, n = qx.shape
    ix = np.clip((qx >> 5) - NEAR + FIELD_BORDER, 0, w - k)      # far outside: lands in the border of zeros
    iy = np.clip((qy >> 5) - NEAR + FIELD_BORDER, 0, h - k)
    block = rows[iy[..., None] + np.arange(k), ix[..., None]].view(np.float32).reshape(m, n, 2 * k * k)
    fx, fy = ((qx & 31) / 32.0).astype(np.float32), ((qy & 31) / 32.0).astype(np.float32)
    corners = np.stack([(1 - fx) * (1 - fy), fx * (1 - fy), (1 - fx) * fy, fx * fy], axis=1)     # bilinear (m, 4, n)
    g = (np.matmul(corners * nx[:, None].astype(np.float32), block)[..., 0::2]
         + np.matmul(corners * ny[:, None].astype(np.float32), block)[..., 1::2]).reshape(m, 4, k, k)
    e = k - 1
    s = g[:, 0, :e, :e] + g[:, 1, :e, 1:] + g[:, 2, 1:, :e] + g[:, 3, 1:, 1:]
    return s.reshape(m, e * e) / n


def _self_top_score(model, fields, ref):
    """The pattern's top-level score at its own place in the teach crop (FFT path), for normalizing thresholds."""
    _, np = _cv()
    top = model.levels[-1]
    f = 2.0 ** top.level
    maps, _ = _top_maps(model, fields, [(model.rect_angle, 1.0, False)], region=None)
    model.kernels.clear()                       # this orientation is not needed again
    smap = maps[0]
    x, y = int(round(ref[0] / f)), int(round(ref[1] / f))
    y0, y1 = max(0, y - 1), min(smap.shape[0], y + 2)
    x0, x1 = max(0, x - 1), min(smap.shape[1], x + 2)
    return float(smap[y0:y1, x0:x1].max()) if y1 > y0 and x1 > x0 else 0.0


def _gray_symmetry(model, fields, ref, order):
    """The part of a symmetry found by the edges (order, 0 = round) that the gray values have too."""
    def score(delta):
        poses = [(ref[0], ref[1], model.rect_angle + delta + d, 1.0, False) for d in (-2.0, 0.0, 2.0)]
        return float(_scores(model, fields, 0, poses, 2).max())

    need = GRAY_SYMMETRY_RATIO * score(0.0)
    if order == 0 and all(score(a) >= need for a in ROUND_TEST_ANGLES):
        return 0
    for n in sorted(SYMMETRY_ORDERS, reverse=True):
        if (order == 0 or order % n == 0) and all(score(k * 360.0 / n) >= need for k in range(1, n // 2 + 1)):
            return n
    return 1


def _detect_symmetry(model, fields, ref, probe_level):
    """n-fold rotational symmetry of the pattern's edges about its reference point, measured on the teach crop at
    level 0 (hand-drawn shapes are not exact: each test may move +-2 px and +-3 deg). -> (order, {n: score ratio})."""
    _, np = _cv()
    probe = Model(method=EDGE, levels=[probe_level], contrast=model.contrast, search_contrast=model.search_contrast,
                  polarity=model.polarity, rect_size=model.rect_size, rect_offset=model.rect_offset,
                  ref_in_crop=model.ref_in_crop, rect_angle=model.rect_angle)
    shift = SYM_SHIFT if min(model.rect_size) >= 50 else 1      # small patterns: 2 px would be a lot
    turns = np.arange(-SYM_ANGLE_TOL, SYM_ANGLE_TOL + 0.01, 1.0)

    def best_at(delta):
        poses = [(ref[0], ref[1], model.rect_angle + delta + d, 1.0, False) for d in turns]
        return float(_scores(probe, fields, 0, poses, shift).max())

    self_score = max(1e-6, best_at(0.0))
    scores = {}
    for n in SYMMETRY_ORDERS:
        scores[n] = best_at(360.0 / n) / self_score
    other = [best_at(a) / self_score for a in ROUND_TEST_ANGLES]
    baseline = sum(other) / len(other)
    scores["baseline"] = baseline
    if min(other) >= ROUND_RATIO and all(scores[n] >= ROUND_RATIO for n in SYMMETRY_ORDERS):
        return 0, scores

    def matches(delta):
        v = best_at(delta) / self_score
        return v >= SYMMETRY_RATIO and v >= baseline + SYMMETRY_MARGIN

    for n in SYMMETRY_ORDERS:
        # an n-fold shape also matches at every multiple of 360/n
        if (scores[n] >= SYMMETRY_RATIO and scores[n] >= baseline + SYMMETRY_MARGIN
                and all(matches(k * 360.0 / n) for k in range(2, n // 2 + 1))):
            return n, scores
    return 1, scores


# ---------------------------------------------------------------------------------------------------------------
# top level: FFT correlation over all hypotheses
_pool = None
_pool_lock = threading.Lock()
_buffers = threading.local()


def _workers():
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(2, thread_name_prefix="match")
        return _pool


def _top_kernels(model, hypotheses, ph, pw):
    """The rotated top-level model of every hypothesis, splatted bilinearly around (0, 0) of a ph x pw array (wrapping
    around) -> [(flat indices, x values, y values)] - only the few pixels that are not 0. Remembered with the model."""
    _, np = _cv()
    key = (tuple(hypotheses), ph, pw)
    got = model.kernels.get(key)
    if got is not None:
        return got
    top = model.levels[-1]
    got = []
    for angle, scale, mirrored in hypotheses:
        P, D = _pose_points(top, angle, scale, mirrored)
        if model.method != EDGE:
            D = np.stack([top.vals - top.vals.mean(), np.zeros(len(P))], axis=1)
        x0, y0 = np.floor(P[:, 0]), np.floor(P[:, 1])
        fx, fy = P[:, 0] - x0, P[:, 1] - y0
        xi, yi = x0.astype(np.int64), y0.astype(np.int64)
        idx = np.concatenate([((yi + dy) % ph) * pw + (xi + dx) % pw for dy in (0, 1) for dx in (0, 1)])
        wgt = np.concatenate([(1 - fx) * (1 - fy), fx * (1 - fy), (1 - fx) * fy, fx * fy])
        used, inv = np.unique(idx, return_inverse=True)
        got.append((used,) + tuple(np.bincount(inv, np.tile(D[:, i], 4) * wgt, len(used)).astype(np.float32)
                                   for i in (0, 1)))
    if len(model.kernels) >= KERNEL_CACHE:
        model.kernels.clear()
    model.kernels[key] = got
    return got


def _gray_divisors(top, src, hypotheses, tnorm, wanted):
    """Gray method: for every hypothesis the divisor of its correlation, from the image's standard deviation below the
    pattern's own area (turned in steps of GRAY_WINDOW_STEP: a narrow part under a square window looks far too good)."""
    cv2, np = _cv()
    flat = src - src.mean()
    done, out = {}, []
    for angle, scale, mirrored in hypotheses:
        turn = round(angle / GRAY_WINDOW_STEP) % round(180 / GRAY_WINDOW_STEP)
        key = (turn, round(math.log(scale) / 0.1), mirrored)
        if key not in done:
            P, _ = _pose_points(top, turn * GRAY_WINDOW_STEP, scale, mirrored)
            r = int(math.ceil(np.abs(P).max())) + 1
            window = np.zeros((2 * r + 1, 2 * r + 1), np.float32)
            xy = np.rint(P).astype(int) + r
            window[xy[:, 1], xy[:, 0]] = 1.0
            window /= window.sum()
            mean, sq = (cv2.filter2D(a, cv2.CV_32F, window, borderType=cv2.BORDER_CONSTANT) for a in (flat, flat * flat))
            # floor at the noise level (~2 gray levels): flat paper would otherwise divide by almost nothing
            done[key] = (tnorm * math.sqrt(len(top.pts)) * np.sqrt(np.maximum(sq - mean * mean, 4.0)))[wanted]
        out.append(done[key])
    return out


def _top_maps(model, fields, hypotheses, region):
    """Score maps (top level) for hypotheses [(angle, scale, mirrored)] -> ([maps], (ox, oy) of map pixel 0 in the
    top level image). region: (x0, y0, x1, y1) of top-level pixels whose scores are wanted, None = all."""
    cv2, np = _cv()
    top = model.levels[-1]
    L = top.level
    img = fields.level_image(L)
    H, W = img.shape[:2]
    x0, y0, x1, y1 = region if region is not None else (0, 0, W, H)
    h, w = max(0, y1 - y0), max(0, x1 - x0)
    r = int(math.ceil(top.radius * max(hyp[1] for hyp in hypotheses))) + 2       # a score looks r px to every side
    n = max(1, len(top.pts))
    # the FFT correlates in a circle: whole image - r px of nothing serve both ends; region - r px of the image
    # around it are needed on each side
    if region is None:
        ph, pw = cv2.getOptimalDFTSize(H + r), cv2.getOptimalDFTSize(W + r)
        oy = ox = 0                                                 # image row / column in FFT row / column 0
    else:
        ph, pw = cv2.getOptimalDFTSize(h + 2 * r), cv2.getOptimalDFTSize(w + 2 * r)
        oy, ox = y0 - r, x0 - r
    top_y, left_x = y0 - oy, x0 - ox                                # the first wanted score

    def spectrum(src, outside=0.0):
        a = np.full((ph, pw), outside, np.float32)
        ya, yb, xa, xb = max(0, y0 - r), min(H, y1 + r), max(0, x0 - r), min(W, x1 + r)
        if yb > ya and xb > xa:
            a[ya - oy:yb - oy, xa - ox:xb - ox] = src[ya:yb, xa:xb]
        return cv2.dft(a)

    if model.method == EDGE:
        def make_z():
            u = fields.unit(L, model.search_contrast, TOP_SPREAD_SIGMA)
            return spectrum(u[..., 0]), spectrum(u[..., 1])
        spec = fields.spectrum(("Z", L, round(model.search_contrast, 3), ph, pw, ox, oy), make_z)
        divisors = [None] * len(hypotheses)
    else:
        src = img.astype(np.float32)
        # outside the image: its mean gray, which adds nothing to a zero-mean pattern's correlation (zeros would look
        # like a black frame around the image)
        spec = fields.spectrum(("I", L, ph, pw, ox, oy), lambda: (spectrum(src, float(src.mean())),))
        t = top.vals - top.vals.mean()
        tnorm = math.sqrt(float((t * t).sum())) or 1.0
        divisors = _gray_divisors(top, src, hypotheses, tnorm, (slice(y0, y1), slice(x0, x1)))

    def correlate(kernels):
        buf = getattr(_buffers, "arrays", None)                     # reused: fresh ones cost as much as the FFT
        if buf is None or buf[0].shape != (ph, pw):
            buf = _buffers.arrays = [np.zeros((ph, pw), np.float32) for _ in range(5)]
        kern, kspec, total, part, corr = buf
        flat = kern.reshape(-1)
        maps = []
        for (used, *values), divisor in kernels:
            for i, image_spec in enumerate(spec):                   # edge: x and y part, gray: one
                flat[used] = values[i]
                cv2.dft(kern, dst=kspec)
                cv2.mulSpectrums(image_spec, kspec, 0, c=part if i else total, conjB=True)
            if len(spec) > 1:
                cv2.add(total, part, dst=total)
            flat[used] = 0.0                                        # the buffer is empty again
            cv2.dft(total, dst=corr, flags=cv2.DFT_INVERSE | cv2.DFT_SCALE | cv2.DFT_REAL_OUTPUT)
            smap = corr[top_y:top_y + h, left_x:left_x + w]
            if divisor is None:
                smap = smap * np.float32(1.0 / n)
            else:
                # the window is turned in coarse steps only: keep the result in NCC's range
                smap = np.clip(smap / divisor, -1.0, 1.0).astype(np.float32)
            maps.append(np.abs(smap) if model.polarity == ANY else smap)
        return maps

    kernels = list(zip(_top_kernels(model, hypotheses, ph, pw), divisors))
    if len(kernels) > 1:
        half = (len(kernels) + 1) // 2
        first, second = _workers().map(correlate, (kernels[:half], kernels[half:]))
        maps = first + second
    else:
        maps = correlate(kernels)
    return maps, (x0, y0)


# ---------------------------------------------------------------------------------------------------------------
# search
@dataclass
class SearchParams:
    angle_min: float = -180.0
    angle_max: float = 180.0
    scale_min: float = 1.0
    scale_max: float = 1.0
    mirror: bool = False
    min_score: float = 0.7
    max_count: int = 10
    symmetry: int = 1           # 1 none, n-fold, 0 round
    region: Optional[tuple] = None   # (x, y, w, h) where the reference point may lie, None = whole image


@dataclass
class Match:
    x: float
    y: float
    angle: float
    scale: float
    mirrored: bool
    score: float
    detail: dict = field(default_factory=dict)
    view: int = 1               # number of the pattern's view it was found with (views.py)
    found_angle: float = 0.0    # the angle before wrap_symmetric(): x, y belong to the pattern turned like this


def _angles(lo, hi, step):
    """Angles from lo to hi (degrees) with at most `step`; a full circle without its duplicate end."""
    _, np = _cv()
    span = hi - lo
    if span <= 0:
        return [lo]
    full = span >= 360.0 - 1e-9
    n = max(1, int(math.ceil(span / step)))
    vals = np.linspace(lo, hi, n + (0 if full else 1), endpoint=not full)
    return [float(v) for v in vals]


def _search_range(params, order):
    """Angle range to search (degrees), narrowed by the symmetry."""
    lo, hi = params.angle_min, params.angle_max
    if order == 0:
        return 0.0, 0.0
    if order >= 2:
        half = 180.0 / order
        if hi - lo >= 2 * half:
            return -half, half
    return lo, hi


def _scales(params, step):
    _, np = _cv()
    if params.scale_max <= params.scale_min + 1e-9:
        return [params.scale_min]
    n = max(1, int(math.ceil(math.log(params.scale_max / params.scale_min) / step)))
    return [float(v) for v in np.exp(np.linspace(math.log(params.scale_min), math.log(params.scale_max), n + 1))]


def find(model, gray, params, fields=None, timings=None):
    """Find the pattern in a uint8 gray image -> [Match] (best first). fields: a _Fields of this image to share
    between patterns (make_fields)."""
    cv2, np = _cv()
    t0 = time.monotonic()
    if fields is None:
        fields = make_fields(gray)
    order = params.symmetry
    lo, hi = _search_range(params, order)
    top = model.levels[-1]
    L = top.level
    f = 2.0 ** L
    sstep = ANGLE_STEP_FACTOR / max(top.radius, 1.0)
    scales = _scales(params, sstep)
    mirrors = (False, True) if params.mirror else (False,)
    # the angle step shrinks with the radius: a larger scale needs finer steps
    step_of = {s: math.degrees(ANGLE_STEP_FACTOR / max(top.radius * s, 1.0)) for s in scales}
    step_top = step_of[scales[-1]]
    # a pattern that is only almost symmetric (views._find_center): each direction is searched on its own, because the worse
    # one can end up beside the part when another part touches it
    around = order if order > 1 and model.center != (0.0, 0.0) else 1
    hyps = [(a + k * 360.0 / around, s, m) for m in mirrors for s in scales for k in range(around)
            for a in (_angles(lo, hi, step_of[s]) if order != 0 else [0.0])]

    # top level region of interest for the reference point
    if params.region:
        rx, ry, rw, rh = params.region
        reg_top = (max(0, int(math.floor(rx / f))), max(0, int(math.floor(ry / f))),
                   min(fields.pyr[L].shape[1], int(math.ceil((rx + rw) / f)) + 1),
                   min(fields.pyr[L].shape[0], int(math.ceil((ry + rh) / f)) + 1))
    else:
        reg_top = None

    # pass 1: the best score of every position over all hypotheses
    best = None
    kept_maps = []
    keep_all = True
    chunk = TOP_CHUNK
    origin = (0, 0)
    for c0 in range(0, len(hyps), chunk):
        maps, origin = _top_maps(model, fields, hyps[c0:c0 + chunk], reg_top)
        for smap in maps:
            best = smap.copy() if best is None else np.maximum(best, smap, out=best)
        if keep_all:
            # float16 (numpy's astype gives the same bits, ~20 times slower)
            kept_maps.extend(cv2.convertFp16(m).view(np.float16) for m in maps)
            if len(kept_maps) * best.size > TOP_MAP_BUDGET:
                keep_all, kept_maps = False, []
    ox, oy = origin
    thr = params.min_score * model.top_self * GREEDINESS
    nms = max(3, int(min(model.extent[2:4]) * min(scales) / f * 0.5) | 1)
    dil = cv2.dilate(best, cv2.getStructuringElement(cv2.MORPH_RECT, (nms, nms)))
    peaks = np.argwhere((best >= dil) & (best >= thr))
    peaks = sorted(((float(best[y, x]), int(x), int(y)) for y, x in peaks), reverse=True)
    peaks = peaks[:max(TOP_PEAKS_MIN, TOP_PEAKS_PER_RESULT * params.max_count)
                  * (GRAY_PEAKS_FACTOR if model.method == GRAY else 1)]

    # pass 2: per place, the few best distinct hypotheses (a shape that is nearly symmetric at the coarse level
    # scores almost the same at the wrong angle - the fine levels decide). Each one starts from its own best position in the
    # area the peak speaks for: turned the wrong way round, a part fits best up to a few px beside its right position
    hmax, wmax = best.shape
    values = np.zeros((len(peaks), len(hyps)), np.float32)
    where = np.zeros((len(peaks), len(hyps)), np.uint8)           # index in the window around the peak
    if peaks:
        px, py = (np.array([p[i] for p in peaks])[:, None] for i in (1, 2))
        reach = np.arange(-min(nms // 2, HYP_REACH), min(nms // 2, HYP_REACH) + 1)
        near_y = np.clip(py + np.repeat(reach, len(reach)), 0, hmax - 1)
        near_x = np.clip(px + np.tile(reach, len(reach)), 0, wmax - 1)
        window_at = near_y * wmax + near_x                         # (peaks, window)
        rows = np.arange(len(peaks))

        def gather(c0, maps):
            for i, smap in enumerate(maps):
                window = smap.reshape(-1)[window_at].astype(np.float32)
                where[:, c0 + i] = j = window.argmax(axis=1)
                values[:, c0 + i] = window[rows, j]
        if keep_all:
            gather(0, kept_maps)
        else:
            for c0 in range(0, len(hyps), chunk):
                gather(c0, _top_maps(model, fields, hyps[c0:c0 + chunk], reg_top)[0])
    kept_maps = None
    cand = []
    sep = 2.0 * step_top
    for k, (score_top, _x, _y) in enumerate(peaks):
        chosen = []
        for h in np.argsort(-values[k]):
            v = float(values[k, h])
            if v < max(thr, HYP_RATIO * score_top) or len(chosen) >= HYPS_PER_PEAK:
                break
            a, sc, m = hyps[h]
            if any(m == hyps[c][2] and abs(sc / hyps[c][1] - 1) < sstep and
                   abs(wrap180(a - hyps[c][0])) < sep for c in chosen):
                continue
            chosen.append(int(h))
        cand.extend((float(values[k, h]), int(near_x[k, where[k, h]]), int(near_y[k, where[k, h]]), h) for h in chosen)
    if model.method == GRAY and cand:
        # the top level's gray score is an estimate (_gray_divisors): the exact correlation chooses
        exact = _scores(model, fields, model.num_levels - 1,
                        [(float(x + ox), float(y + oy)) + hyps[h] for _, x, y, h in cand], 1).max(axis=1)
        ranked = sorted(zip(exact.tolist(), cand), key=lambda c: -c[0])
        cand = [(sc, x, y, h) for sc, (_, x, y, h) in ranked if sc >= thr][:max(GRAY_CANDIDATES, 2 * params.max_count)]
    t_top = time.monotonic()

    # refine down the pyramid; candidates far below the pattern's own score at a level are dropped there
    turns = np.array([-2.0, -1.0, 0.0, 1.0, 2.0]) if order != 0 else np.zeros(1)
    sizes = np.array([-1.0, 0.0, 1.0]) if len(scales) > 1 else np.zeros(1)
    offs = _offsets(NEAR)
    if model.num_levels > 1:
        plan = [(li, 2.0, turns, sizes) for li in range(model.num_levels - 2, -1, -1)]
    else:
        # no coarser level: one local search at level 0 around the top-level peak
        plan = [(0, 1.0, turns / 2.0, np.zeros(1))]

    def descend(poses):
        """Top-level poses [(x, y, angle, scale, mirrored)] -> for each its level-0 pose (x, y, angle, scale) and the
        level-0 score, or None when dropped. All poses of a level at once."""
        result = [None] * len(poses)
        if not poses:
            return result
        idx = np.arange(len(poses))
        x, y, angle, scale, sign = _pose_arrays(poses)
        step = np.array([step_of.get(p[3], step_top) if model.num_levels > 1 else step_top for p in poses])
        sc_step = sstep
        score = None
        for li, zoom, turn, size in plan:
            x, y = x * zoom, y * zoom
            step, sc_step = step / zoom, sc_step / zoom
            # every pose with every turn and size around it, each at the 25 offsets
            a = np.repeat(angle[:, None] + turn * step[:, None], len(size), axis=1) if order != 0 \
                else np.zeros((len(x), len(size)))
            s = np.tile(scale[:, None] * (1.0 + size * sc_step), (1, len(turn)))
            k = a.shape[1]
            table = np.stack([np.repeat(x, k), np.repeat(y, k), a.reshape(-1), s.reshape(-1),
                              np.repeat(sign < 0, k)], axis=1)
            sc = _scores(model, fields, li, table, NEAR).reshape(len(x), -1)
            j = np.argmax(sc, axis=1)
            row = np.arange(len(x))
            hyp, off = j // len(offs), j % len(offs)
            score = sc[row, j]
            x, y, angle, scale = x + offs[off, 0], y + offs[off, 1], a[row, hyp], s[row, hyp]
            ok = score >= params.min_score * model.levels[li].self_score * PRUNE_RATIO
            idx, x, y, angle, scale, sign, step, score = (v[ok] for v in (idx, x, y, angle, scale, sign, step, score))
            if not len(idx):
                return result
        for q, i in enumerate(idx):
            result[i] = (float(x[q]), float(y[q]), float(angle[q]), float(scale[q])), float(score[q])
        return result

    # 1. every candidate down to level 0
    alive = []
    dropped = 0
    starts = [(float(x + ox), float(y + oy)) + hyps[h] for _, x, y, h in cand]
    for (score_top, _x, _y, h), got in zip(cand, descend(starts)):
        if got is None:
            dropped += 1
            continue
        alive.append((got[1], got[0], hyps[h][2], score_top))
    # 2. one per place (the best at level 0) - and for a symmetric pattern also its other n-1 orientations: a real
    # part is never exactly symmetric, so the search, which covers only 360/n degrees, can reach it through a copy
    # that fits worse (a hand-drawn triangle turned 120 deg further: 4 px off, score 0.72, or not found at all).
    # Each orientation goes down the pyramid from the top level, the best refined fit wins.
    alive.sort(key=lambda a: a[0], reverse=True)
    places = []
    for item in alive:
        if not any(_same_place(model, item[1] + (item[2],), q[1] + (q[2],)) for q in places):
            places.append(item)
    copies = max(0, order - 1)
    def turn(px, py, a0, sc, mirrored, by):
        """A pose turned about the pattern's center on the picture."""
        if model.center != (0.0, 0.0):
            (ax, ay), = transform_points([model.center], px, py, a0, sc, mirrored)
            (bx, by_), = transform_points([model.center], px, py, a0 + by, sc, mirrored)
            px, py = px + float(ax - bx), py + float(ay - by_)
        return px / f, py / f, a0 + by, sc, mirrored
    turned = descend([turn(*pose, mirrored, k * 360.0 / order) for _, pose, mirrored, _ in places for k in range(1, order)])
    tries = []
    for i, (_, pose, mirrored, score_top) in enumerate(places):
        tries.append((pose, mirrored, score_top))
        tries.extend((got[0], mirrored, score_top) for got in turned[i * copies:(i + 1) * copies] if got is not None)
    # 3. level-0 fit
    results = []
    if tries:
        starts = [pose + (mirrored,) for pose, mirrored, _ in tries]
        if model.method == EDGE:
            fits = _refine_edge(model, fields, starts, refine_scale=len(scales) > 1)
        else:
            fits = [_refine_gray(model, fields, p, refine_scale=len(scales) > 1) for p in starts]
        final = _scores(model, fields, 0, [pose + (p[4],) for (pose, _), p in zip(fits, starts)])[:, 0]
        for (pose, detail), (_, mirrored, score_top), score in zip(fits, tries, final):
            detail["topScore"] = round(score_top / model.top_self, 3)
            results.append(Match(*pose, mirrored, float(score), detail))
    t_ref = time.monotonic()

    # keep the good ones, one per place
    results = [r for r in results if r.score >= params.min_score]
    if params.region:
        rx, ry, rw, rh = params.region
        results = [r for r in results if rx <= r.x <= rx + rw and ry <= r.y <= ry + rh]
    results.sort(key=lambda r: r.score, reverse=True)
    kept = []
    for r in results:
        if not any(_same_place(model, (r.x, r.y, r.angle, r.scale, r.mirrored),
                               (k.x, k.y, k.angle, k.scale, k.mirrored)) for k in kept):
            kept.append(r)
        if len(kept) >= params.max_count:
            break
    for r in kept:
        r.found_angle = r.angle
        r.angle = wrap_symmetric(r.angle, order)
    if timings is not None:
        timings.update(topMs=round((t_top - t0) * 1000, 1), refineMs=round((t_ref - t_top) * 1000, 1),
                       hypotheses=len(hyps), peaks=len(peaks), candidates=len(cand), dropped=dropped,
                       places=len(places), refined=len(tries), topLevel=L)
    return kept


def _same_place(model, a, b):
    """Two poses (x, y, angle, scale, mirrored) are the same object: the reference points closer than half the
    pattern's narrow side, or the boxes around the pattern overlap by more than half of the smaller one (a long part
    found a second time further along itself)."""
    cv2, _ = _cv()
    bx, by, bw, bh, ba = model.extent
    d = math.hypot(a[0] - b[0], a[1] - b[1])
    small = min(a[3], b[3])
    if d < 0.5 * min(bw, bh) * small:
        return True
    if d > (math.hypot(bw, bh) + 2.0 * math.hypot(bx, by)) * max(a[3], b[3]):
        return False
    boxes = []
    for x, y, angle, scale, mirrored in (a, b):
        (cx, cy), = transform_points([(bx, by)], x, y, angle, scale, mirrored)
        boxes.append(((float(cx), float(cy)), (bw * scale, bh * scale), angle + (-ba if mirrored else ba)))
    _, points = cv2.rotatedRectangleIntersection(*boxes)
    return points is not None and cv2.contourArea(cv2.convexHull(points)) > 0.5 * bw * bh * small * small


def make_fields(gray):
    """The shared pyramid/field cache of one image for find()."""
    return _Fields(gray)


# ---------------------------------------------------------------------------------------------------------------
# level 0 refinement
def _refine_edge(model, fields, poses, refine_scale=False):
    """Point-to-edge least squares for poses [(x, y, angle, scale, mirrored)]: each model point finds the image edge
    along its normal (sub-pixel), the pose (angle, x, y[, scale]) minimizes the distances; Tukey weights drop clutter
    and missing edges. -> [((x, y, angle, scale), detail)]"""
    batch = max(1, FIT_SAMPLES // (7 * len(model.levels[0].pts)))
    out = []
    for b in range(0, len(poses), batch):
        out.extend(_refine_edge_batch(model, fields, poses[b:b + batch], refine_scale))
    return out


def _refine_edge_batch(model, fields, poses, refine_scale):
    cv2, np = _cv()
    x, y, angle, scale, sign = _pose_arrays(poses)
    lv = model.levels[0]
    n = len(lv.pts)
    g2 = fields.grad2(0)
    details = [{"iterations": 0, "inliers": 0, "rms": None} for _ in poses]
    live = np.arange(len(poses))                                 # the poses still moving
    for it in range(ICP_ITERATIONS):
        PX, PY, nx, ny = _turned(lv, angle[live], scale[live], sign[live])       # (m, n), P relative to (x, y)
        half = 3 if it < 2 else 2
        t = np.arange(-half, half + 1, dtype=np.float64)
        sx = (x[live][:, None] + PX)[..., None] + nx[..., None] * t
        sy = (y[live][:, None] + PY)[..., None] + ny[..., None] * t
        g = cv2.remap(g2, sx.reshape(len(live), -1).astype(np.float32), sy.reshape(len(live), -1).astype(np.float32),
                      cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0).reshape(sx.shape + (2,))
        proj = g[..., 0] * nx[..., None] + g[..., 1] * ny[..., None]              # (m, n, k)
        if model.polarity == ANY:
            proj = np.abs(proj)
        k = np.argmax(proj, axis=2)[..., None]
        f0 = np.take_along_axis(proj, k, 2)[..., 0]
        fm = np.take_along_axis(proj, np.maximum(k - 1, 0), 2)[..., 0]
        fp = np.take_along_axis(proj, np.minimum(k + 1, len(t) - 1), 2)[..., 0]
        k = k[..., 0]
        valid = (f0 >= model.search_contrast) & (k > 0) & (k < len(t) - 1)
        den = fm - 2 * f0 + fp
        curved = np.abs(den) > 1e-9
        delta = np.where(curved, 0.5 * (fm - fp) / np.where(curved, den, 1.0), 0.0)
        r = t[k] + np.clip(delta, -0.5, 0.5)                     # signed distance along the normal
        c = 3.0 if it == 0 else 1.5
        w = np.where(valid & (np.abs(r) < c), (1 - (r / c) ** 2) ** 2, 0.0)
        inliers = np.count_nonzero(w, axis=1)
        enough = inliers >= max(6, 0.15 * n)                     # the others stay where they are
        if not enough.any():
            break
        # d q / d angle (rad) = J * P, J = [[0, -1], [1, 0]]
        cols = [nx * -PY + ny * PX, nx, ny]
        if refine_scale:
            cols.append(nx * PX + ny * PY)
        A = np.stack(cols, axis=2)
        Aw = A * w[..., None]
        M = np.matmul(A.transpose(0, 2, 1), Aw) + np.eye(A.shape[2]) * 1e-6      # positive definite: never singular
        sol = np.linalg.solve(M, np.matmul(Aw.transpose(0, 2, 1), r[..., None]))[..., 0]
        rms = np.sqrt((w * r * r).sum(axis=1) / np.maximum(w.sum(axis=1), 1e-9))
        for i, count, v in zip(live[enough], inliers[enough], rms[enough]):
            details[i] = {"iterations": it + 1, "inliers": int(count), "rms": round(float(v), 3)}
        live, sol = live[enough], sol[enough]
        turn = np.degrees(sol[:, 0])
        angle[live] += turn
        x[live] += sol[:, 1]
        y[live] += sol[:, 2]
        if refine_scale:
            scale[live] *= 1.0 + sol[:, 3]
        done = (np.abs(sol[:, 1]) < 0.005) & (np.abs(sol[:, 2]) < 0.005) & (np.abs(turn) < 0.002)
        live = live[~done]
        if not len(live):
            break
    return [((float(x[i]), float(y[i]), float(angle[i]), float(scale[i])), details[i]) for i in range(len(poses))]


def _refine_gray(model, fields, pose, refine_scale=False):
    """Gauss-Newton on the gray values: image(pose(p)) ~ gain * pattern + offset."""
    _, np = _cv()
    x, y, angle, scale, mirrored = pose
    lv = model.levels[0]
    img3 = fields.gray_f(0)
    T = lv.vals
    detail = {"iterations": 0}
    for it in range(GN_ITERATIONS):
        P, _ = _pose_points(lv, angle, scale, mirrored)
        s = sample(img3, x + P[:, 0], y + P[:, 1])               # (n, 3): I, Ix, Iy
        I, Ix, Iy = s[:, 0], s[:, 1], s[:, 2]
        # gain / offset for the current pose (linear fit)
        A2 = np.stack([T, np.ones_like(T)], axis=1)
        (gain, off), *_ = np.linalg.lstsq(A2, I, rcond=None)
        if model.polarity == SAME and gain <= 0:
            break
        e = I - (gain * T + off)
        cols = [Ix * (-P[:, 1]) + Iy * P[:, 0], Ix, Iy]
        if refine_scale:
            cols.append(Ix * P[:, 0] + Iy * P[:, 1])
        J = np.stack(cols + [-T, -np.ones_like(T)], axis=1)
        M = J.T @ J + np.eye(J.shape[1]) * 1e-6
        try:
            sol = np.linalg.solve(M, -(J.T @ e))
        except np.linalg.LinAlgError:
            break
        # keep the step small (outside its basin Gauss-Newton can run away)
        if abs(sol[1]) > 3 or abs(sol[2]) > 3 or abs(math.degrees(sol[0])) > 5:
            break
        angle += math.degrees(sol[0])
        x += sol[1]
        y += sol[2]
        if refine_scale:
            scale *= 1.0 + sol[3]
        detail["iterations"] = it + 1
        if abs(sol[1]) < 0.005 and abs(sol[2]) < 0.005 and abs(math.degrees(sol[0])) < 0.002:
            break
    return (x, y, angle, scale), detail
