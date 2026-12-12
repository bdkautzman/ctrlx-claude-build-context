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
"""

import logging
import math
import time
from dataclasses import dataclass, field
from typing import List, Optional

from app import imaging

log = logging.getLogger("matcher")

EDGE, GRAY = "edge", "gray"
METHODS = (EDGE, GRAY)
SAME, ANY = "same", "any"

MIN_TOP_SIZE = 10          # px: the pattern's smaller side at the top pyramid level
MIN_TOP_POINTS = 12        # model points at the top level
MAX_LEVELS = 5
MAX_POINTS_L0 = 1500       # model points used at level 0 (edge)
MAX_POINTS = 800           # at the other levels
MAX_GRAY_POINTS_L0 = 3000
TOP_SPREAD_SIGMA = 1.0     # blur of the top level's direction field: tolerates ~1 px between the angle steps
ANGLE_STEP_FACTOR = 1.5    # top level: angle step = factor / radius (rad)
GREEDINESS = 0.7           # top-level threshold = minScore * self score * this
PRUNE_RATIO = 0.75         # a candidate below minScore * the pattern's own score * this at a level is dropped
TOP_PEAKS_MIN = 20         # places taken from the top level: at least this many,
TOP_PEAKS_PER_RESULT = 6   # or this many per wanted result
HYPS_PER_PEAK = 3          # distinct angles (scales, mirror) refined per place
HYP_RATIO = 0.8            # ... each scoring at least this share of the place's best
TOP_MAP_BUDGET = 32_000_000  # top-level scores kept in RAM (float16: 64 MB); more: computed twice
SYMMETRY_RATIO = 0.5       # a rotated copy scoring this share of the self score is the same shape (hand-drawn
                           # shapes are not exact: a 66 x 63 px "square" reaches 0.54 at 90 deg)
SYMMETRY_MARGIN = 0.2      # ... and stands out this much from its score at unrelated angles (the baseline)
ROUND_RATIO = 0.7          # round: every test angle reaches this share
SYM_SHIFT = 2              # px: a rotated copy may move this much (hand-drawn shapes),
SYM_ANGLE_TOL = 3          # deg: and turn this much
SYMMETRY_ORDERS = (8, 6, 5, 4, 3, 2)
# angles >= 11 deg away from every multiple of 360/n (n = 2..8): a shape matching itself there is round (or, when
# it matches there only half-way, a smooth blob - its baseline, which an n-fold peak has to stand out from)
ROUND_TEST_ANGLES = (23.0, 33.0, 103.0, 157.0, 251.0)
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


def unit_field(gx, gy, threshold):
    """Unit gradient vectors where the magnitude reaches threshold, else 0 -> (H, W, 2) float32."""
    cv2, np = _cv()
    mag = cv2.magnitude(gx, gy)
    keep = mag >= max(threshold, 1e-3)
    inv = np.zeros_like(mag)
    np.divide(1.0, mag, out=inv, where=keep)
    return cv2.merge([gx * inv, gy * inv])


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
    top_self: float = 1.0             # score of the pattern on itself at the top level (normalizes the threshold)
    outline: object = None            # (k, 2) level-0 points for drawing
    warnings: list = field(default_factory=list)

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
                max_levels=None):
    """Teach a pattern.

    crop: uint8 gray image holding the part; rect: (cx, cy, w, h, angle) of the teach rectangle in crop pixels;
    care: uint8 mask of the crop (0 = ignore) or None; contrast: edge threshold, None = automatic;
    search_contrast: None = 0.8 * contrast. Raises ValueError when the rectangle holds too little structure."""
    cv2, np = _cv()
    if crop.ndim != 2:
        raise ValueError("teach image must be gray")
    cx, cy, w, h, angle = (float(v) for v in rect)
    if w < 8 or h < 8:
        raise ValueError("the pattern rectangle must be at least 8 x 8 pixels")
    H, W = crop.shape
    if care is None:
        care = np.full((H, W), 255, np.uint8)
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
        search_contrast = 0.8 * contrast

    pyr = pyramid(crop, MAX_LEVELS)
    care_pyr = pyramid(care, MAX_LEVELS)

    def edge_points(level):
        img = pyr[level]
        src = smooth_for_gradient(img, level)
        gx, gy = gradients(img, level)
        edges = cv2.Canny(src, 4.0 * contrast, 8.0 * contrast, apertureSize=3, L2gradient=True)
        ys, xs = np.nonzero(edges)
        f = 2.0 ** level
        rect_l = (cx / f, cy / f, w / f, h / f, angle)
        keep = _inside_rect(xs, ys, rect_l, 1.0) & (care_pyr[level][ys, xs] > 127)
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

    levels = []
    limit_levels = max_levels or MAX_LEVELS
    for level in range(min(limit_levels, len(pyr))):
        f = 2.0 ** level
        if level > 0 and (min(w, h) / f < MIN_TOP_SIZE):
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
                # prefer the informative pixels: all strong-gradient ones, the rest evenly
                g = mag0[keep]
                order = np.argsort(-g)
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
                  outline=outline, warnings=warnings)
    # normalization of the top-level score and the symmetry, both measured on the teach crop itself
    pyr_fields = _Fields(crop, model)
    model.top_self = max(1e-3, _self_top_score(model, pyr_fields, ref))
    for li, lv in enumerate(model.levels):
        f = 2.0 ** lv.level
        lv.self_score = max(1e-3, float(_level_score(model, pyr_fields, li, ref[0] / f, ref[1] / f, angle, 1.0,
                                                     False)[0]))
    # symmetry always from the edges (gray-value correlation is too tolerant: a filled square scores half at 45 deg)
    if len(xs0) >= 8:
        idx = _subsample(len(xs0), 600)
        probe = Level(0, frame(xs0[idx], ys0[idx], 0), np.stack([ux0[idx], uy0[idx]], axis=1) @ to_frame.T)
        model.symmetry_auto, model.symmetry_scores = _detect_symmetry(model, pyr_fields, ref, probe)
    if model.num_levels == 1:
        model.warnings.append("small pattern: no coarse search level (slower search)")
    log.debug("Model %s: levels %d, points %s, contrast %.1f, symmetry %d, top self %.3f", method,
              model.num_levels, [len(lv.pts) for lv in levels], contrast, model.symmetry_auto, model.top_self)
    return model


# ---------------------------------------------------------------------------------------------------------------
# search image fields (lazy, per pyramid level)
class _Fields:
    """The pyramid of one image and the fields the matcher needs, computed on first use."""

    def __init__(self, gray, model_or_contrast):
        self.gray = gray
        self.pyr = pyramid(gray, MAX_LEVELS)
        self._cache = {}

    def level_image(self, level):
        return self.pyr[level]

    def unit(self, level, threshold, spread=0.0):
        key = ("unit", level, round(threshold, 3), spread)
        if key not in self._cache:
            cv2, _ = _cv()
            gx, gy = self.grad(level)
            f = unit_field(gx, gy, threshold)
            if spread > 0:
                f = cv2.GaussianBlur(f, (0, 0), spread)
            self._cache[key] = f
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

    def gray_f(self, level):
        """float32 gray (smoothed like the gradients) + gx + gy as a 3-channel image (gray method)."""
        key = ("grayf", level)
        if key not in self._cache:
            cv2, np = _cv()
            src = smooth_for_gradient(self.pyr[level], level).astype(np.float32)
            gx, gy = self.grad(level)
            self._cache[key] = cv2.merge([src, gx, gy])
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


def _edge_scores(field, P, D, cx, cy, polarity):
    """Scores of model points P (n,2) with directions D at the centers (cx, cy) (arrays of the same shape)."""
    _, np = _cv()
    cx = np.asarray(cx, np.float64).reshape(-1, 1)
    cy = np.asarray(cy, np.float64).reshape(-1, 1)
    xs = cx + P[:, 0][None, :]
    ys = cy + P[:, 1][None, :]
    s = sample(field, xs, ys)                                   # (k, n, 2)
    dots = s[..., 0] * D[:, 0][None, :] + s[..., 1] * D[:, 1][None, :]
    score = dots.mean(axis=1)
    return np.abs(score) if polarity == ANY else np.maximum(score, 0.0)


def _gray_scores(gimg, P, vals, cx, cy, polarity):
    """NCC of the model's gray values with the image sampled at P around the centers."""
    _, np = _cv()
    cx = np.asarray(cx, np.float64).reshape(-1, 1)
    cy = np.asarray(cy, np.float64).reshape(-1, 1)
    xs = cx + P[:, 0][None, :]
    ys = cy + P[:, 1][None, :]
    img = sample(gimg, xs, ys)
    if img.ndim == 3:
        img = img[..., 0]
    t = vals - vals.mean()
    tn = math.sqrt(float((t * t).sum())) or 1.0
    i = img - img.mean(axis=1, keepdims=True)
    inorm = np.sqrt((i * i).sum(axis=1))
    ncc = (i * t[None, :]).sum(axis=1) / (tn * np.maximum(inorm, 1e-6))
    return np.abs(ncc) if polarity == ANY else np.maximum(ncc, 0.0)


def _level_score(model, fields, level_idx, x, y, angle, scale, mirrored, offsets=None):
    """Score(s) of one pose at a level (x, y in that level's pixels), optionally at several (dx, dy) offsets."""
    _, np = _cv()
    lv = model.levels[level_idx]
    P, D = _pose_points(lv, angle, scale, mirrored)
    if offsets is None:
        cx, cy = np.array([x]), np.array([y])
    else:
        cx, cy = x + offsets[:, 0], y + offsets[:, 1]
    if model.method == EDGE:
        field = fields.unit(lv.level, model.search_contrast)
        return _edge_scores(field, P, D, cx, cy, model.polarity)
    return _gray_scores(fields.gray_f(lv.level), P, lv.vals, cx, cy, model.polarity)


def _self_top_score(model, fields, ref):
    """The pattern's top-level score at its own place in the teach crop (FFT path), for normalizing thresholds."""
    _, np = _cv()
    top = model.levels[-1]
    f = 2.0 ** top.level
    maps, _ = _top_maps(model, fields, [(model.rect_angle, 1.0, False)], region=None)
    smap = maps[0]
    x, y = int(round(ref[0] / f)), int(round(ref[1] / f))
    y0, y1 = max(0, y - 1), min(smap.shape[0], y + 2)
    x0, x1 = max(0, x - 1), min(smap.shape[1], x + 2)
    return float(smap[y0:y1, x0:x1].max()) if y1 > y0 and x1 > x0 else 0.0


def _detect_symmetry(model, fields, ref, probe_level):
    """n-fold rotational symmetry of the pattern's edges about its reference point, measured on the teach crop at
    level 0 (hand-drawn shapes are not exact: each test may move +-2 px and +-3 deg). -> (order, {n: score ratio})."""
    _, np = _cv()
    probe = Model(method=EDGE, levels=[probe_level], contrast=model.contrast, search_contrast=model.search_contrast,
                  polarity=model.polarity, rect_size=model.rect_size, rect_offset=model.rect_offset,
                  ref_in_crop=model.ref_in_crop, rect_angle=model.rect_angle)
    shift = SYM_SHIFT if min(model.rect_size) >= 50 else 1      # small patterns: 2 px would be a lot
    rng_xy = np.arange(-shift, shift + 0.01, 1.0)
    offs = np.array([(dx, dy) for dy in rng_xy for dx in rng_xy], np.float64)

    def best_at(delta):
        best = 0.0
        for d in np.arange(-SYM_ANGLE_TOL, SYM_ANGLE_TOL + 0.01, 1.0):
            s = _level_score(probe, fields, 0, ref[0], ref[1], model.rect_angle + delta + d, 1.0, False, offs)
            best = max(best, float(s.max()))
        return best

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
def _splat(kernel_shape, P, values):
    """Bilinear splat of complex-like values (n, 2) at points P (n, 2) (relative to the anchor (0, 0), wrapping
    around: an FFT-sized array) -> (H, W, 2) float32."""
    _, np = _cv()
    H, W = kernel_shape
    out = np.zeros((H, W, 2), np.float32)
    x0 = np.floor(P[:, 0])
    y0 = np.floor(P[:, 1])
    fx = P[:, 0] - x0
    fy = P[:, 1] - y0
    x0 = x0.astype(np.int64)
    y0 = y0.astype(np.int64)
    for dx, dy, wgt in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xi = (x0 + dx) % W
        yi = (y0 + dy) % H
        np.add.at(out[..., 0], (yi, xi), (values[:, 0] * wgt).astype(np.float32))
        np.add.at(out[..., 1], (yi, xi), (values[:, 1] * wgt).astype(np.float32))
    return out


def _top_maps(model, fields, hypotheses, region):
    """Score maps (top level) for hypotheses [(angle, scale, mirrored)] -> ([maps], (ox, oy) of map pixel 0 in the
    top level image). region: (x0, y0, x1, y1) of top-level pixels whose scores are wanted, None = all."""
    cv2, np = _cv()
    top = model.levels[-1]
    L = top.level
    img = fields.level_image(L)
    H, W = img.shape[:2]
    rmax = int(math.ceil(top.radius * max(h[1] for h in hypotheses))) + 2
    ph, pw = cv2.getOptimalDFTSize(H + 2 * rmax), cv2.getOptimalDFTSize(W + 2 * rmax)
    n = max(1, len(top.pts))

    if model.method == EDGE:
        key = ("Z", L, round(model.search_contrast, 3), ph, pw, rmax)

        def make_z():
            f = fields.unit(L, model.search_contrast, TOP_SPREAD_SIGMA)
            padded = np.zeros((ph, pw, 2), np.float32)
            padded[rmax:rmax + H, rmax:rmax + W] = f
            return cv2.dft(padded, flags=cv2.DFT_COMPLEX_OUTPUT)
        spec = fields.spectrum(key, make_z)
        norm = 1.0 / n
    else:
        key = ("I", L, ph, pw, rmax)

        def make_i():
            src = img.astype(np.float32)
            padded = np.zeros((ph, pw, 2), np.float32)
            # outside the image: its mean gray, which adds nothing to a zero-mean pattern's correlation (zeros
            # would look like a black frame around the image)
            padded[..., 0] = float(src.mean())
            padded[rmax:rmax + H, rmax:rmax + W, 0] = src
            return cv2.dft(padded, flags=cv2.DFT_COMPLEX_OUTPUT)
        spec = fields.spectrum(key, make_i)
        t = top.vals - top.vals.mean()
        tnorm = math.sqrt(float((t * t).sum())) or 1.0
        # local standard deviation of the image over the pattern's area (a square of the same area: the
        # rotation-independent stand-in for the rotated pattern; exact NCC follows on the lower levels)
        side = max(3, int(round(math.sqrt(n))) | 1)
        src = img.astype(np.float32)
        mean = cv2.boxFilter(src, cv2.CV_32F, (side, side))
        sq = cv2.boxFilter(src * src, cv2.CV_32F, (side, side))
        # floor at the noise level (~2 gray levels): flat paper would otherwise divide by almost nothing
        std = np.sqrt(np.maximum(sq - mean * mean, 4.0)) * math.sqrt(n)
    maps = []
    for angle, scale, mirrored in hypotheses:
        P, D = _pose_points(top, angle, scale, mirrored)
        if model.method == EDGE:
            kern = _splat((ph, pw), P, D)
        else:
            kern = _splat((ph, pw), P, np.stack([t, np.zeros_like(t)], axis=1))
        kspec = cv2.dft(kern, flags=cv2.DFT_COMPLEX_OUTPUT)
        prod = cv2.mulSpectrums(spec, kspec, 0, conjB=True)
        corr = cv2.idft(prod, flags=cv2.DFT_SCALE)[..., 0]
        smap = corr[rmax:rmax + H, rmax:rmax + W]
        if model.method == EDGE:
            smap = smap * norm
        else:
            # the square window is only a stand-in for the rotated pattern: keep the result in NCC's range
            smap = np.clip(smap / (tnorm * std), -1.0, 1.0)
        if model.polarity == ANY:
            smap = np.abs(smap)
        if region is not None:
            x0, y0, x1, y1 = region
            smap = smap[y0:y1, x0:x1]
        maps.append(np.ascontiguousarray(smap, np.float32))
    return maps, (0, 0) if region is None else (region[0], region[1])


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
    hyps = [(a, s, m) for m in mirrors for s in scales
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
    chunk = 16
    origin = (0, 0)
    for c0 in range(0, len(hyps), chunk):
        maps, origin = _top_maps(model, fields, hyps[c0:c0 + chunk], reg_top)
        for smap in maps:
            best = smap.copy() if best is None else np.maximum(best, smap)
        if keep_all:
            kept_maps.extend(m.astype(np.float16) for m in maps)
            if len(kept_maps) * best.size > TOP_MAP_BUDGET:
                keep_all, kept_maps = False, []
    ox, oy = origin
    thr = params.min_score * model.top_self * GREEDINESS
    nms = max(3, int(min(model.rect_size) * min(scales) / f * 0.5) | 1)
    dil = cv2.dilate(best, cv2.getStructuringElement(cv2.MORPH_RECT, (nms, nms)))
    peaks = np.argwhere((best >= dil) & (best >= thr))
    peaks = sorted(((float(best[y, x]), int(x), int(y)) for y, x in peaks), reverse=True)
    peaks = peaks[:max(TOP_PEAKS_MIN, TOP_PEAKS_PER_RESULT * params.max_count)]

    # pass 2: per place, the few best distinct hypotheses (a shape that is nearly symmetric at the coarse level
    # scores almost the same at the wrong angle - the fine levels decide)
    hmax, wmax = best.shape
    values = np.zeros((len(peaks), len(hyps)), np.float32)

    def gather(c0, maps):
        for i, smap in enumerate(maps):
            for k, (_, x, y) in enumerate(peaks):
                values[k, c0 + i] = float(smap[max(0, y - 1):min(hmax, y + 2), max(0, x - 1):min(wmax, x + 2)].max())
    if peaks:
        if keep_all:
            gather(0, kept_maps)
        else:
            for c0 in range(0, len(hyps), chunk):
                gather(c0, _top_maps(model, fields, hyps[c0:c0 + chunk], reg_top)[0])
    kept_maps = None
    cand = []
    sep = 2.0 * step_top
    for k, (score_top, x, y) in enumerate(peaks):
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
        cand.extend((float(values[k, h]), x, y, h) for h in chosen)
    t_top = time.monotonic()

    # refine down the pyramid; candidates far below the pattern's own score at a level are dropped there
    offs = np.array([(dx, dy) for dy in (-2, -1, 0, 1, 2) for dx in (-2, -1, 0, 1, 2)], np.float64)

    def descend(px, py, angle, scale, mirrored):
        """Top-level pose -> level-0 pose (x, y, angle, scale) and its level-0 score, or None when dropped."""
        step = step_of[scale] if scale in step_of else step_top
        sc_step = sstep
        best_s = -1.0
        for li in range(model.num_levels - 2, -1, -1):
            px, py = px * 2.0, py * 2.0
            step /= 2.0
            sc_step /= 2.0
            best_s, best_pose = -1.0, None
            a_list = [angle + k * step for k in (-2, -1, 0, 1, 2)] if order != 0 else [0.0]
            s_list = [scale] if len(scales) == 1 else [scale * (1 + k * sc_step) for k in (-1, 0, 1)]
            for a in a_list:
                for s in s_list:
                    sc = _level_score(model, fields, li, px, py, a, s, mirrored, offs)
                    k = int(np.argmax(sc))
                    if sc[k] > best_s:
                        best_s, best_pose = float(sc[k]), (px + offs[k, 0], py + offs[k, 1], a, s)
            px, py, angle, scale = best_pose
            if best_s < params.min_score * model.levels[li].self_score * PRUNE_RATIO:
                return None
        if model.num_levels == 1:
            # no coarser level: one local search at level 0 around the top-level peak
            best_s, best_pose = -1.0, None
            for k in (-1.0, -0.5, 0.0, 0.5, 1.0):
                a = angle + k * step_top if order != 0 else 0.0
                sc = _level_score(model, fields, 0, px, py, a, scale, mirrored, offs)
                j = int(np.argmax(sc))
                if sc[j] > best_s:
                    best_s, best_pose = float(sc[j]), (px + offs[j, 0], py + offs[j, 1], a, scale)
            px, py, angle, scale = best_pose
            if best_s < params.min_score * model.levels[0].self_score * PRUNE_RATIO:
                return None
        return (px, py, angle, scale), best_s

    # 1. every candidate down to level 0
    alive = []
    dropped = 0
    for score_top, x, y, hi_idx in cand:
        angle, scale, mirrored = hyps[hi_idx]
        got = descend(float(x + ox), float(y + oy), angle, scale, mirrored)
        if got is None:
            dropped += 1
            continue
        alive.append((got[1], got[0], mirrored, score_top, (float(x + ox), float(y + oy))))
    # 2. one per place (the best at level 0) - and for a symmetric pattern also its other n-1 orientations: a real
    # part is never exactly symmetric, so the search, which covers only 360/n degrees, can reach it through a copy
    # that fits worse (a hand-drawn triangle turned 120 deg further: 4 px off, score 0.72, or not found at all).
    # Each orientation goes down the pyramid from the top level, the best refined fit wins.
    alive.sort(key=lambda a: a[0], reverse=True)
    min_place = 0.5 * min(model.rect_size)
    places = []
    for item in alive:
        (px, py, _a, sc) = item[1]
        if all(math.hypot(px - q[1][0], py - q[1][1]) >= min_place * min(sc, q[1][3]) for q in places):
            places.append(item)
    tries = []
    for s0, pose, mirrored, score_top, top_xy in places:
        tries.append((pose, mirrored, score_top))
        if order >= 2:
            px, py, a0, sc = pose
            for k in range(1, order):
                got = descend(px / f, py / f, a0 + k * 360.0 / order, sc, mirrored)
                if got is not None:
                    tries.append((got[0], mirrored, score_top))
    # 3. level-0 fit
    results = []
    for (px, py, angle, scale), mirrored, score_top in tries:
        if model.method == EDGE:
            pose, detail = _refine_edge(model, fields, (px, py, angle, scale, mirrored), refine_scale=len(scales) > 1)
        else:
            pose, detail = _refine_gray(model, fields, (px, py, angle, scale, mirrored), refine_scale=len(scales) > 1)
        px, py, angle, scale = pose
        final = float(_level_score(model, fields, 0, px, py, angle, scale, mirrored)[0])
        detail["topScore"] = round(score_top / model.top_self, 3)
        results.append(Match(px, py, angle, scale, mirrored, final, detail))
    t_ref = time.monotonic()

    # keep the good ones, one per place
    results = [r for r in results if r.score >= params.min_score]
    if params.region:
        rx, ry, rw, rh = params.region
        results = [r for r in results if rx <= r.x <= rx + rw and ry <= r.y <= ry + rh]
    results.sort(key=lambda r: r.score, reverse=True)
    kept = []
    min_dist = 0.5 * min(model.rect_size)
    for r in results:
        if all(math.hypot(r.x - k.x, r.y - k.y) >= min_dist * min(r.scale, k.scale) for k in kept):
            kept.append(r)
        if len(kept) >= params.max_count:
            break
    for r in kept:
        r.angle = wrap_symmetric(r.angle, order)
    if timings is not None:
        timings.update(topMs=round((t_top - t0) * 1000, 1), refineMs=round((t_ref - t_top) * 1000, 1),
                       hypotheses=len(hyps), peaks=len(peaks), candidates=len(cand), dropped=dropped,
                       places=len(places), refined=len(tries), topLevel=L)
    return kept


def make_fields(gray):
    """The shared pyramid/field cache of one image for find()."""
    return _Fields(gray, None)


# ---------------------------------------------------------------------------------------------------------------
# level 0 refinement
def _refine_edge(model, fields, pose, refine_scale=False):
    """Point-to-edge least squares: each model point finds the image edge along its normal (sub-pixel), the pose
    (angle, x, y[, scale]) minimizes the distances; Tukey weights drop clutter and missing edges."""
    _, np = _cv()
    x, y, angle, scale, mirrored = pose
    lv = model.levels[0]
    g2 = fields.grad2(0)
    thr = model.search_contrast
    taus = np.arange(-3, 4, dtype=np.float64)
    detail = {"iterations": 0, "inliers": 0, "rms": None}
    for it in range(ICP_ITERATIONS):
        P, D = _pose_points(lv, angle, scale, mirrored)          # P relative to (x, y)
        qx = x + P[:, 0]
        qy = y + P[:, 1]
        half = 3 if it < 2 else 2
        t = taus[(taus >= -half) & (taus <= half)]
        sx = qx[:, None] + D[:, 0][:, None] * t[None, :]
        sy = qy[:, None] + D[:, 1][:, None] * t[None, :]
        g = sample(g2, sx, sy)                                   # (n, k, 2)
        proj = g[..., 0] * D[:, 0][:, None] + g[..., 1] * D[:, 1][:, None]
        if model.polarity == ANY:
            proj = np.abs(proj)
        k = np.argmax(proj, axis=1)
        n = len(k)
        rows = np.arange(n)
        peak = proj[rows, k]
        valid = (peak >= thr) & (k > 0) & (k < len(t) - 1)
        km = np.clip(k - 1, 0, len(t) - 1)
        kp = np.clip(k + 1, 0, len(t) - 1)
        fm, f0, fp = proj[rows, km], peak, proj[rows, kp]
        den = fm - 2 * f0 + fp
        delta = np.where(np.abs(den) > 1e-9, 0.5 * (fm - fp) / np.where(np.abs(den) > 1e-9, den, 1.0), 0.0)
        delta = np.clip(delta, -0.5, 0.5)
        r = t[k] + delta                                         # signed distance along the normal
        c = 3.0 if it == 0 else 1.5
        w = np.where(valid & (np.abs(r) < c), (1 - (r / c) ** 2) ** 2, 0.0)
        if np.count_nonzero(w) < max(6, 0.15 * n):
            break
        nx, ny = D[:, 0], D[:, 1]
        # d q / d angle (rad) = J * P, J = [[0, -1], [1, 0]]
        cols = [nx * (-P[:, 1]) + ny * P[:, 0], nx, ny]
        if refine_scale:
            cols.append(nx * P[:, 0] + ny * P[:, 1])
        A = np.stack(cols, axis=1)
        Aw = A * w[:, None]
        M = A.T @ Aw + np.eye(A.shape[1]) * 1e-6
        b = Aw.T @ r
        try:
            sol = np.linalg.solve(M, b)
        except np.linalg.LinAlgError:
            break
        angle += math.degrees(sol[0])
        x += sol[1]
        y += sol[2]
        if refine_scale:
            scale *= 1.0 + sol[3]
        detail.update(iterations=it + 1, inliers=int(np.count_nonzero(w)),
                      rms=round(float(math.sqrt((w * r * r).sum() / max(w.sum(), 1e-9))), 3))
        if abs(sol[1]) < 0.005 and abs(sol[2]) < 0.005 and abs(math.degrees(sol[0])) < 0.002:
            break
    return (x, y, angle, scale), detail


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
