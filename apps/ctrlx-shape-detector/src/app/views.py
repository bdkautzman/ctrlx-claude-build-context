"""Several examples and several views of one pattern (on top of matcher.py, which knows single models only).

Examples of a VIEW show the same side of the part with small differences (a label rolled to another place, scratches,
another background). Together they become one model: the edges they share.
  1. every example gets its own model; each one is laid over the others (_align: a normal search in the example's crop,
     near the drawn rectangle; a part drawn the wrong way round is turned);
  2. the example whose edges the others share best is the master: its model is the base of the view;
  3. each edge point of the master gets a vote from every example that has an edge there (VOTE_PX, same direction);
     points with too few votes are left out - lettering, floor lines, reflections. How many are needed (AGREEMENTS):
     most = more than half of the examples, all, or auto = more than half, and more until every example has GOOD_SHARE
     of the edges that are left (two fronts and one back: the edges only the fronts have go too);
  4. each edge point left moves to the mean place it has on the examples;
  5. the examples are laid again under the result (mostly the outline: better placed than with the differing
     lettering) and 3. and 4. are done once more.
Gray-value patterns: 1., 2. and 5. the same (laid over each other by their edges); the model is taught from the mean of
the pictures, each brought to the same brightness and contrast (_mean_gray).

VIEWS are different looks of the same part (top and bottom). Each has a model of its own; find_all() searches them all and
reports one object per place, the best view wins. All views report the same point and direction of the part: View.report
is the reported reference point and x axis in the model's own frame. For view 1 that is its first example's rectangle
axis and the center of its edges (or a point set by hand). The other views get it through their outline, which is laid
over view 1's - mirrored too, for a part turned over (_link); where the outlines don't match, or on the user's wish
("drawn"), the rectangles are taken as drawn.

One view with one example and no moved reference point is exactly the matcher's own model and result.
"""

import dataclasses
import logging
import math
from dataclasses import dataclass, field
from typing import List, Optional

from app import matcher
from app.matcher import ANY, EDGE

log = logging.getLogger("views")

BEST, MOST, ALL = "auto", "most", "all"
AGREEMENTS = (BEST, MOST, ALL)
AUTO, DRAWN = "auto", "drawn"
ALIGNS = (AUTO, DRAWN)

VOTE_PX = 1.5              # px: an example has the edge when it has one this close
VOTE_COS = 0.92            # ... pointing the same way (23 deg)
VOTE_SMOOTH = 3            # px: votes are averaged over the edge points around, so a chance hit in lettering doesn't count
VOTE_MARGIN = 0.05
GOOD_SHARE = 0.8           # agreement auto: every example should have this share of the pattern's edges
MASTER_TRIES = 4           # examples tried as the master
MIN_ALIGN = 0.3            # score: below, an example doesn't show the same shape (or was drawn elsewhere)
MIN_LINK = 0.35            # score: below, the outlines of two views don't match
ROUNDS = 2                 # the examples are laid over each other again under the shared edges
WEAK_SCORE = 0.7           # an example below matches so badly that a detection may miss such a part
MIN_COVER = 0.75           # the shared edges should go this far around the part (_cover)
DROPPED_PX = 2.5           # an example's edge further than this from the kept ones is shown as left out
MIN_SHARED = 12            # edge points the examples must share
TURNED_ALIKE = 0.85        # an example that matches this well turned by 360/n too: its direction can't be told reliably
TURNED_ORDERS = (4, 3, 2)
KEEP_DRAWN = 0.05          # the drawn direction stays unless another one is this much better


@dataclass
class Example:
    """One taught place: the crop of its picture, the rectangle in it (cx, cy, w, h, angle), the mask, a reference point
    set by hand (crop pixels) or None."""
    crop: object
    rect: tuple
    care: object = None
    ref: Optional[tuple] = None


@dataclass
class View:
    model: matcher.Model
    master: int                      # index of the example the model is taken from
    poses: list                      # per example: (x, y, angle) of the model in its crop, None = it doesn't match
    scores: list                     # per example: how well the model matches there
    report: tuple = (0.0, 0.0, 0.0)  # reported reference point and x axis direction in the model's frame
    linked: str = AUTO               # how `report` was found (views after the first): auto or drawn
    warnings: List[str] = field(default_factory=list)
    edges: Optional[list] = None     # several examples: per example its own edge points in its crop (teach page)

    @property
    def plain(self):
        return self.report == (0.0, 0.0, 0.0)

    def to_report(self, pts):
        """Points of the model's frame -> the reported frame."""
        np = matcher._cv()[1]
        ox, oy, d = self.report
        return (np.asarray(pts, np.float64).reshape(-1, 2) - np.array([ox, oy])) @ matcher.rot(-d).T

    def reported_pose(self, x, y, angle, scale=1.0, mirrored=False, order=1):
        """Pose of the model -> (x, y, angle) of the reported point and axis."""
        ox, oy, d = self.report
        if self.plain or order == 0:
            return x, y, matcher.wrap_symmetric(angle, order)
        d = -d if mirrored else d
        a = matcher.wrap_symmetric(angle + d, order)
        # a symmetric part looks the same in n directions, turned about its center: the point belongs to the one reported
        cx, cy = self.model.center
        (mx, my), = matcher.transform_points([(cx, cy)], x, y, angle, scale, mirrored)
        (px, py), = matcher.transform_points([(ox - cx, oy - cy)], mx, my, a - d, scale, mirrored)
        return float(px), float(py), a


@dataclass
class Taught:
    """A pattern ready to search: one View per side."""
    views: List[View]

    @property
    def symmetry_auto(self):
        """The symmetry all views share (0 = round fits every other one)."""
        order = 0
        for v in self.views:
            order = math.gcd(order, v.model.symmetry_auto)
        return order


# ---------------------------------------------------------------------------------------------------------------
# examples -> one model
class _Edges:
    """The thinned edges of a crop and their directions, per threshold."""

    def __init__(self, crop):
        cv2, np = matcher._cv()
        self.src = matcher.smooth_for_gradient(crop, 0)
        gx, gy = matcher.gradients(crop, 0)
        mag = np.maximum(cv2.magnitude(gx, gy), 1e-6)
        self.ux, self.uy = gx / mag, gy / mag
        self._cache = {}

    def at(self, threshold):
        cv2, _ = matcher._cv()
        key = round(threshold, 2)
        if key not in self._cache:
            self._cache[key] = cv2.Canny(self.src, 8.0 * key, 8.0 * key, apertureSize=3, L2gradient=True) > 0
        return self._cache[key]


def _align(model, ex, contrast, polarity=None, mirror=False, floor=MIN_ALIGN, drawn=None):
    """The model's place on an example, near its rectangle in any direction -> (x, y, angle, mirrored, score) or None.
    drawn: the direction the model's x axis should have there as drawn, None = the rectangle's."""
    cx, cy, w, h, angle = ex.rect
    probe = dataclasses.replace(model, polarity=polarity or model.polarity, kernels={},
                                search_contrast=matcher.SEARCH_RATIO * min(model.contrast, contrast))
    reach = math.hypot(*model.rect_offset) + 0.2 * min(w, h) + 6.0
    fields = matcher.make_fields(ex.crop)

    def best(lo, hi, mirrored):
        got = matcher.find(probe, ex.crop, matcher.SearchParams(
            angle_min=lo, angle_max=hi, mirror=mirrored, min_score=floor, max_count=1,
            region=(cx - reach, cy - reach, 2 * reach, 2 * reach)), fields=fields)
        return got[0] if got else None

    found = best(-180.0, 180.0, mirror)
    if found is None:
        return None
    # the direction as drawn, unless another one fits clearly better. A mirrored model: its x axis points the other way
    drawn = angle if drawn is None else drawn
    if abs(matcher.wrap180(found.angle + (180.0 if found.mirrored else 0.0) - drawn)) > 30.0:
        near = [best(drawn - 30.0, drawn + 30.0, False)]
        if mirror:
            near.append(best(drawn + 150.0, drawn + 210.0, True))
            if near[1] is not None and not near[1].mirrored:
                near.pop()
        near = max((m for m in near if m is not None), key=lambda m: m.score, default=None)
        if near is not None and near.score >= found.score - KEEP_DRAWN:
            found = near
    return found.x, found.y, found.angle, found.mirrored, found.score


def _move(model, pose):
    """The model's pose (x, y, angle) on another example -> (R, t): point of the master's crop p -> R p + t there."""
    np = matcher._cv()[1]
    r = matcher.rot(pose[2] - model.rect_angle)
    return r, np.array(pose[:2]) - r @ np.array(model.ref_in_crop)


def _votes(pts, dirs, move, edges, any_polarity):
    """For edge points of the master's crop: does the example have an edge at the same place and direction -> bool, and
    how far it lies along the point's direction (px)."""
    np = matcher._cv()[1]
    (r, t), (on, ux, uy) = move, edges
    h, w = on.shape
    q = pts @ r.T + t
    d = dirs @ r.T
    near = np.full(len(q), np.inf)
    offset = np.zeros(len(q))
    n = int(math.ceil(VOTE_PX))
    for dy in range(-n, n + 1):
        for dx in range(-n, n + 1):
            x, y = np.rint(q[:, 0]).astype(int) + dx, np.rint(q[:, 1]).astype(int) + dy
            inside = (x >= 0) & (y >= 0) & (x < w) & (y < h)
            ex, ey = x - q[:, 0], y - q[:, 1]
            dist = ex * ex + ey * ey
            x, y = np.clip(x, 0, w - 1), np.clip(y, 0, h - 1)
            c = ux[y, x] * d[:, 0] + uy[y, x] * d[:, 1]
            ok = inside & on[y, x] & ((np.abs(c) if any_polarity else c) >= VOTE_COS) \
                & (dist <= VOTE_PX * VOTE_PX + 0.25) & (dist < near)
            near[ok] = dist[ok]
            offset[ok] = (ex * d[:, 0] + ey * d[:, 1])[ok]
    return np.isfinite(near), offset


def _average(model, pts, keep, offsets, shape):
    """Move the model's points to the mean place of the edge on the examples. pts, keep: the master's edge points (its
    crop), offsets: how far each one moves along its direction."""
    cv2, np = matcher._cv()
    img = np.full(shape, 255, np.uint8)
    xy = np.rint(pts[keep]).astype(int)
    img[xy[:, 1], xy[:, 0]] = 0
    _, labels = cv2.distanceTransformWithLabels(img, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    values = np.zeros(int(labels.max()) + 1)
    values[labels[xy[:, 1], xy[:, 0]]] = offsets[keep]
    back = matcher.rot(model.rect_angle)
    for lv in model.levels:
        f = 2.0 ** lv.level
        p = np.rint((lv.pts @ back.T) * f + np.array(model.ref_in_crop)).astype(int)
        x, y = np.clip(p[:, 0], 0, shape[1] - 1), np.clip(p[:, 1], 0, shape[0] - 1)
        lv.pts = lv.pts + lv.dirs * (values[labels[y, x]] / f)[:, None]


def _cover(pts, keep):
    """How much of the way around the part still has edges: the share of 15 deg sectors with edge points that keep some.
    A fragment of the outline would match many other things."""
    np = matcher._cv()[1]
    c = pts.mean(axis=0)
    sector = (np.degrees(np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])) // 15.0).astype(int)
    return len(np.unique(sector[keep])) / len(np.unique(sector))


def _choose(pts, votes, shape, agreement):
    """votes: (points, examples) of 0 / 1 -> the share of them the worst
    example has, which points stay (bool): those that enough examples have, and their _cover()."""
    np = matcher._cv()[1]
    n = votes.shape[1]
    mean = _smooth(pts, votes.mean(axis=1), shape)
    most = n // 2 + 1
    best = None
    for need in range(n if agreement == ALL else most, (most if agreement == MOST else n) + 1):
        keep = mean >= need / n - VOTE_MARGIN
        if np.count_nonzero(keep) < MIN_SHARED:
            break
        cover = _cover(pts, keep)
        if best is not None and cover < MIN_COVER:
            break
        worst = float(votes[keep].mean(axis=0).min())
        if best is None or worst > best[0] + 0.02:
            best = (worst, keep, cover)
        if worst >= GOOD_SHARE:
            break
    return best or (0.0, np.zeros(len(pts), bool), 0.0)


def _smooth(pts, votes, shape):
    """The mean vote of the edge points within VOTE_SMOOTH px."""
    cv2, np = matcher._cv()
    x, y = np.rint(pts[:, 0]).astype(int), np.rint(pts[:, 1]).astype(int)
    total, count = np.zeros(shape, np.float32), np.zeros(shape, np.float32)
    np.add.at(total, (y, x), votes)
    np.add.at(count, (y, x), 1.0)
    k = np.arange(-VOTE_SMOOTH, VOTE_SMOOTH + 1)
    disk = (k[:, None] ** 2 + k[None, :] ** 2 <= VOTE_SMOOTH ** 2).astype(np.float32)
    total = cv2.filter2D(total, -1, disk, borderType=cv2.BORDER_CONSTANT)
    count = cv2.filter2D(count, -1, disk, borderType=cv2.BORDER_CONSTANT)
    return total[y, x] / np.maximum(count[y, x], 1.0)


def _distances(pts, keep, shape):
    """For every pixel: the distance to the nearest kept and to the nearest dropped edge point (build_model accept)."""
    cv2, np = matcher._cv()
    out = []
    for some in (keep, ~keep):
        img = np.full(shape, 255, np.uint8)
        img[np.rint(pts[some, 1]).astype(int), np.rint(pts[some, 0]).astype(int)] = 0
        out.append(cv2.distanceTransform(img, cv2.DIST_L2, 5) if some.any()
                   else np.full(shape, 1e6, np.float32))
    return tuple(out)


def _mean_gray(ex, others, inside):
    """Gray method: the mean picture of the examples in the frame of `ex` (uint8 crop). others: [(example, move into its
    crop)]; each is first brought to the brightness and contrast ex has on the pattern's area (inside)."""
    cv2, np = matcher._cv()
    h, w = ex.crop.shape
    base = ex.crop.astype(np.float32)
    total, count = base.copy(), np.ones((h, w), np.float32)
    for other, (r, t) in others:
        m = np.column_stack([r, t]).astype(np.float64)
        flags = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        img = cv2.warpAffine(other.crop.astype(np.float32), m, (w, h), flags=flags, borderMode=cv2.BORDER_REPLICATE)
        there = cv2.warpAffine(np.full(other.crop.shape, 255, np.uint8), m, (w, h), flags=flags) == 255
        both = inside & there
        if np.count_nonzero(both) < 64:
            continue
        gain = float(base[both].std()) / max(float(img[both].std()), 1.0)
        img = (img - float(img[both].mean())) * gain + float(base[both].mean())
        total[there] += img[there]
        count[there] += 1.0
    return np.clip(np.rint(total / count), 0, 255).astype(np.uint8)


def combine(examples, method=EDGE, contrast=None, polarity=matcher.SAME, agreement=BEST):
    """The examples of one view -> View. ValueError when they have too little in common."""
    np = matcher._cv()[1]
    if len(examples) == 1:
        ex = examples[0]
        model = matcher.build_model(ex.crop, ex.rect, care=ex.care, method=method, contrast=contrast, polarity=polarity)
        return View(model, 0, [tuple(model.ref_in_crop) + (model.rect_angle,)], [1.0], warnings=list(model.warnings))
    numbers = list(range(1, len(examples) + 1))         # what they are called in messages
    # laid over each other by their edges, also for the gray method (its values may differ just where the label is)
    own = []
    for n, ex in zip(numbers, examples):
        try:
            own.append(matcher.build_model(ex.crop, ex.rect, care=ex.care, contrast=contrast, polarity=polarity,
                                           symmetry=False))
        except ValueError as exc:
            raise ValueError("example {}: {}".format(n, exc))
    edges = [_Edges(ex.crop) for ex in examples]
    any_polarity = polarity == ANY

    def points(i):
        m = own[i]
        return m.levels[0].pts @ matcher.rot(m.rect_angle).T + np.array(m.ref_in_crop), \
            m.levels[0].dirs @ matcher.rot(m.rect_angle).T

    def poll(i, placed):
        """Votes of the examples for the master i's points -> points, votes (points, examples) and
        the mean offset of their edges; placed: {example: (model, pose)}."""
        pts, dirs = points(i)
        votes, offsets = [np.ones(len(pts), bool)], [np.zeros(len(pts))]         # its own
        for j, (model, pose) in placed.items():
            thr = matcher.SEARCH_RATIO * min(own[i].contrast, own[j].contrast)
            hit, offset = _votes(pts, dirs, _move(model, pose), (edges[j].at(thr), edges[j].ux, edges[j].uy), any_polarity)
            votes.append(hit)
            offsets.append(offset)
        votes = np.stack(votes, axis=1).astype(np.float32)
        return pts, votes, (np.stack(offsets, axis=1) * votes).sum(axis=1) / votes.sum(axis=1)

    def place(model, i):
        out = {}
        for j, ex in enumerate(examples):
            got = _align(model, ex, own[j].contrast) if j != i else None
            if got is not None:
                out[j] = (model, got[:3])
        return out

    best = None
    for i in range(min(len(examples), MASTER_TRIES)):
        placed = place(own[i], i)
        pts, votes, _offsets = poll(i, placed)
        worst, _keep, cover = _choose(pts, votes, examples[i].crop.shape, agreement)
        rank = (len(placed), cover >= MIN_COVER, round(min(worst, GOOD_SHARE), 1), float(votes.mean()))
        if best is None or rank > best[0]:
            best = (rank, i, placed)
    _, master, placed = best
    ex = examples[master]
    model = None
    for turn in range(ROUNDS):
        if not placed:                          # an example that doesn't match has no vote
            break
        pts, votes, offsets = poll(master, placed)
        _worst, keep, cover = _choose(pts, votes, ex.crop.shape, agreement)
        if not keep.any():
            raise ValueError("the examples have almost no edges in common")
        accept = _distances(pts, keep, ex.crop.shape)
        shared = matcher.build_model(ex.crop, ex.rect, care=ex.care, contrast=own[master].contrast, polarity=polarity,
                                     accept=accept, symmetry=method == EDGE and turn == ROUNDS - 1)
        _average(shared, pts, keep, _smooth(pts, offsets, ex.crop.shape), ex.crop.shape)
        if turn < ROUNDS - 1:
            again = place(shared, master)
            placed = {j: again.get(j, got) for j, got in placed.items()}
            placed.update({j: got for j, got in again.items() if j not in placed})
        else:
            model = shared
    missing = [numbers[j] for j in range(len(examples)) if j != master and j not in placed]
    if model is None:
        raise ValueError("the examples don't show the same shape: example{} not found again - draw {} around the same part, "
                         "or use a view of {} own".format("s " + ", ".join(map(str, missing)) if len(missing) > 1
                                                          else " " + str(missing[0]),
                                                          "them" if len(missing) > 1 else "it",
                                                          "their" if len(missing) > 1 else "its"))
    if method != EDGE:
        inside = np.zeros(ex.crop.shape, bool)
        yy, xx = np.mgrid[0:ex.crop.shape[0], 0:ex.crop.shape[1]]
        inside |= matcher._inside_rect(xx, yy, ex.rect, 0.5)
        if ex.care is not None:
            inside &= ex.care > 127
        mean = _mean_gray(ex, [(examples[j], _move(m, pose)) for j, (m, pose) in placed.items()], inside)
        model = matcher.build_model(mean, ex.rect, care=ex.care, method=method, contrast=contrast, polarity=polarity)
    # the darkest example has to see its edges too
    model.search_contrast = min(model.search_contrast, matcher.SEARCH_RATIO * min(m.contrast for m in own))
    view = View(model, master, [None] * len(examples), [0.0] * len(examples), warnings=list(model.warnings))
    view.edges = [m.outline @ matcher.rot(m.rect_angle).T + np.array(m.ref_in_crop) for m in own]
    if cover < MIN_COVER:
        view.warnings.append("the examples share only {:.0f} % of their outline: the pattern may match other things too. Leave "
                             "out the example that differs or give it a view of its own (parts of another size: one "
                             "example and Find other sizes)".format(cover * 100))
    view.poses[master], view.scores[master] = tuple(model.ref_in_crop) + (model.rect_angle,), 1.0
    for j in range(len(examples)):
        if j == master:
            continue
        got = _align(model, examples[j], own[j].contrast)
        if got is not None:
            view.poses[j], view.scores[j] = got[:3], round(got[4], 3)
    weak = [numbers[j] for j, p in enumerate(view.poses) if p is not None and view.scores[j] < WEAK_SCORE]
    if weak:
        view.warnings.append("example{} match{} the combined pattern only weakly ({:.2f}): give {} a view of {} own".format(
            "s " + ", ".join(map(str, weak)) if len(weak) > 1 else " " + str(weak[0]), "" if len(weak) > 1 else "es",
            min(s for s, p in zip(view.scores, view.poses) if p is not None),
            "them" if len(weak) > 1 else "it", "their" if len(weak) > 1 else "its"))
    missing = [numbers[j] for j, p in enumerate(view.poses) if p is None]
    if missing:
        view.warnings.append("example{} {} not match the others and {} left out".format(
            "s " + ", ".join(map(str, missing)) if len(missing) > 1 else " " + str(missing[0]),
            "do" if len(missing) > 1 else "does", "are" if len(missing) > 1 else "is"))
    return view


def edges_of(view, i):
    """Example i of a view for the teach page, in its crop's px -> (kept edges, its own edges that are left out)."""
    cv2, np = matcher._cv()
    none = np.zeros((0, 2))
    if view.poses[i] is None:
        return none, view.edges[i] if view.edges else none
    x, y, angle = view.poses[i]
    kept = matcher.transform_points(view.model.outline, x, y, angle) if view.model.outline is not None else none
    if not view.edges or not len(kept):
        return kept, view.edges[i] if view.edges else none
    own = view.edges[i]
    low = np.floor(np.minimum(kept.min(axis=0), own.min(axis=0))) - 1
    size = np.ceil(np.maximum(kept.max(axis=0), own.max(axis=0)) - low).astype(int) + 2
    img = np.full((size[1], size[0]), 255, np.uint8)
    p = np.rint(kept - low).astype(int)
    img[p[:, 1], p[:, 0]] = 0
    q = np.rint(own - low).astype(int)
    return kept, own[cv2.distanceTransform(img, cv2.DIST_L2, 5)[q[:, 1], q[:, 0]] > DROPPED_PX]


# ---------------------------------------------------------------------------------------------------------------
# the reported point and direction
def _own_report(view, examples):
    """The reported frame from the view's own examples: the point set by hand (else None) and the direction of the first
    example's rectangle -> (point in the model's frame or None, direction in the model's frame)."""
    np = matcher._cv()[1]
    point = None
    for ex, pose in zip(examples, view.poses):
        if ex.ref is not None and pose is not None:
            p = (np.array(ex.ref) - np.array(pose[:2])) @ matcher.rot(-pose[2]).T
            point = (float(p[0]), float(p[1]))
            break
    for ex, pose in zip(examples, view.poses):          # the first one that matches
        if pose is not None:
            return point, matcher.wrap180(ex.rect[4] - pose[2])
    return point, 0.0


def _find_center(view, examples):
    """A part that looks (almost) the same turned by 360/n: sets the model's center, the point it is turned about, and its
    symmetry. The center of the edges the examples share can lie some px beside it - then the automatic symmetry
    of build_model, which turns the pattern about that point, doesn't see it, and the reported point would jump whenever
    the other direction happens to fit better."""
    np = matcher._cv()[1]
    model = view.model
    if model.symmetry_auto == 0:
        return
    reach = 0.5 * min(model.rect_size) + 6.0
    placed = [(ex, matcher.make_fields(ex.crop), pose) for ex, pose in zip(examples, view.poses) if pose is not None]
    placed.sort(key=lambda p: p[0] is not examples[view.master])         # the master first: most parts end there

    def fit(ex, fields, pose, angle):
        x, y = pose[:2]
        got = matcher.find(model, ex.crop, matcher.SearchParams(
            angle_min=angle - 15.0, angle_max=angle + 15.0, min_score=MIN_ALIGN, max_count=1,
            region=(x - reach, y - reach, 2 * reach, 2 * reach)), fields=fields)
        return got[0] if got else None

    for n in (model.symmetry_auto,) if model.symmetry_auto > 1 else TURNED_ORDERS:
        ratios, centers = [], []
        for ex, fields, pose in placed:
            right, turned = (fit(ex, fields, pose, pose[2] + a) for a in (0.0, 360.0 / n))
            if right is not None and turned is not None:
                ratios.append(turned.score / right.score)
                centers.append(np.linalg.solve(matcher.rot(right.angle) - matcher.rot(turned.angle),
                                               np.array([turned.x - right.x, turned.y - right.y])))
            elif not ratios:
                break
        if ratios and (max(ratios) >= TURNED_ALIKE or n == model.symmetry_auto):
            model.symmetry_auto = n
            model.symmetry_scores[n] = max(ratios)
            model.center = tuple(float(c) for c in np.mean(centers, axis=0))
            return


def _link(first, first_examples, view, examples, align):
    """Report of a later view: the same point and direction of the part as view 1 reports."""
    np = matcher._cv()[1]
    point, drawn_dir = _own_report(view, examples)
    if point is None and view.model.center != (0.0, 0.0) and first.report[:2] == first.model.center:
        point = view.model.center                     # both sides are symmetric: the same point is the middle of each
    ex = examples[view.master]
    ox, oy, d1 = first.report
    if align == AUTO:
        # view 1 on this view's picture, then this view on view 1's: whichever fits better
        a = _align(first.model, ex, view.model.contrast, polarity=ANY, mirror=True, floor=MIN_LINK,
                   drawn=view.model.rect_angle + drawn_dir - d1)
        b = _align(view.model, first_examples[first.master], first.model.contrast, polarity=ANY, mirror=True,
                   floor=MIN_LINK, drawn=first.model.rect_angle + d1 - drawn_dir)
        rx, ry = view.model.ref_in_crop
        if a is not None and (b is None or a[4] >= b[4]):
            x, y, ang, mirrored, _ = a
            (qx, qy), = matcher.transform_points([(ox, oy)], x, y, ang, 1.0, mirrored)
            direction = ang - d1 + 180.0 if mirrored else ang + d1
            p = (np.array([qx - rx, qy - ry])) @ matcher.rot(-view.model.rect_angle).T
            return (point or (float(p[0]), float(p[1]))) + (matcher.wrap180(direction - view.model.rect_angle),), AUTO
        if b is not None:
            x, y, ang, mirrored, _ = b                  # this view's model on view 1's master: turn it round
            m1 = first.model
            (qx, qy), = matcher.transform_points([(ox, oy)], m1.ref_in_crop[0], m1.ref_in_crop[1], m1.rect_angle)
            p = np.array([qx - x, qy - y]) @ matcher.rot(-ang).T
            axis = m1.rect_angle + d1                   # the reported direction in view 1's picture
            if mirrored:
                p = p * np.array([-1.0, 1.0])
                direction = 180.0 - (axis - ang)
            else:
                direction = axis - ang
            return (point or (float(p[0]), float(p[1]))) + (matcher.wrap180(direction),), AUTO
    if point is None:
        # as drawn: the point lies in the rectangle where it lies in view 1's
        k1 = next(i for i, p in enumerate(first.poses) if p is not None)
        x, y, ang = first.poses[k1]
        r1 = first_examples[k1].rect
        (qx, qy), = matcher.transform_points([(ox, oy)], x, y, ang)
        rel = np.array([qx - r1[0], qy - r1[1]]) @ matcher.rot(-r1[4]).T
        k = next(i for i, p in enumerate(view.poses) if p is not None)
        r2, pose = examples[k].rect, view.poses[k]
        q = np.array(r2[:2]) + rel @ matcher.rot(r2[4]).T
        p = (q - np.array(pose[:2])) @ matcher.rot(-pose[2]).T
        point = (float(p[0]), float(p[1]))
    return point + (drawn_dir,), DRAWN


def teach(groups, method=EDGE, contrast=None, polarity=matcher.SAME, agreement=BEST, aligns=None, names=None):
    """groups: per view its [Example] -> Taught. aligns: per view auto | drawn. In messages the examples are counted per
    view, as on the page. ValueError when a view can't be taught."""
    out = []
    several = sum(len(examples) for examples in groups) > 1         # one example: the reported point stays as it always was
    for i, examples in enumerate(groups):
        try:
            view = combine(examples, method, contrast, polarity, agreement)
        except ValueError as exc:
            if len(groups) > 1:
                raise ValueError("{}: {}".format((names[i] if names else "") or "View {}".format(i + 1), exc))
            raise
        if several:
            _find_center(view, examples)
        if i == 0:
            point, direction = _own_report(view, examples)
            if several or point is not None:
                view.report = (point or view.model.center) + (direction,)
        else:
            align = aligns[i] if aligns else AUTO
            view.report, view.linked = _link(out[0], groups[0], view, examples, align)
            if align == AUTO and view.linked == DRAWN:
                view.warnings.append("its outline doesn't match view 1's: lined up by the rectangles as drawn - check the "
                                     "cross and the arrow")
        out.append(view)
    return Taught(out)


# ---------------------------------------------------------------------------------------------------------------
# search
def _overlap(a, b):
    """Two found objects (view, pose of its model, reported point) of different views are the same part."""
    cv2, _ = matcher._cv()
    (va, pa, qa), (vb, pb, qb) = a, b
    sizes, boxes = [], []
    for v, (x, y, angle, scale, mirrored) in ((va, pa), (vb, pb)):
        bx, by, bw, bh, ba = v.model.extent
        (cx, cy), = matcher.transform_points([(bx, by)], x, y, angle, scale, mirrored)
        boxes.append(((float(cx), float(cy)), (bw * scale, bh * scale), angle + (-ba if mirrored else ba)))
        sizes.append((min(bw, bh) * scale, bw * bh * scale * scale))
    if math.hypot(qa[0] - qb[0], qa[1] - qb[1]) < 0.5 * min(s[0] for s in sizes):
        return True
    _, points = cv2.rotatedRectangleIntersection(*boxes)
    return points is not None and cv2.contourArea(cv2.convexHull(points)) > 0.5 * min(s[1] for s in sizes)


def find_all(taught, gray, params, fields=None, timings=None):
    """Find a pattern with all its views in a uint8 gray image -> [Match] with the reported point and angle, best first,
    each part once."""
    fields = fields or matcher.make_fields(gray)
    order = params.symmetry
    if len(taught.views) == 1 and taught.views[0].plain:
        return matcher.find(taught.views[0].model, gray, params, fields=fields, timings=timings)
    found, per_view = [], []
    for number, view in enumerate(taught.views, 1):
        ox, oy, d = view.report
        p = dataclasses.replace(params)
        full = params.angle_max - params.angle_min >= 360.0 - 1e-9
        if not full and d:                              # the angle range means the reported angle
            if params.mirror:
                p.angle_min, p.angle_max = -180.0, 180.0
            else:
                p.angle_min, p.angle_max = params.angle_min - d, params.angle_max - d
        if params.region and (ox or oy):                # and the region the reported point
            cx, cy = view.model.center
            r = (math.hypot(cx, cy) + math.hypot(ox - cx, oy - cy)) * params.scale_max + 1.0
            x, y, w, h = params.region
            p.region = (x - r, y - r, w + 2 * r, h + 2 * r)
        t = {}
        for m in matcher.find(view.model, gray, p, fields=fields, timings=t):
            pose = (m.x, m.y, m.found_angle, m.scale, m.mirrored)
            m.x, m.y, m.angle = view.reported_pose(*pose, order=order)
            m.view = number
            if params.region:
                x, y, w, h = params.region
                if not (x <= m.x <= x + w and y <= m.y <= y + h):
                    continue
            if not full and params.mirror and d and order == 1 \
                    and (m.angle - params.angle_min) % 360.0 > params.angle_max - params.angle_min + 1.0:
                continue
            found.append((m, (view, pose, (m.x, m.y))))
        per_view.append(t)
    found.sort(key=lambda f: f[0].score, reverse=True)
    kept = []
    for m, where in found:
        if not any(k.view != m.view and _overlap(where, w) for k, w in kept):
            kept.append((m, where))
    if timings is not None:
        if len(per_view) == 1:
            timings.update(per_view[0])
        else:
            timings["views"] = per_view
    return [m for m, _ in kept[:params.max_count]]
