"""matcher.py: accuracy on rendered scenes with known poses, symmetry, angle range, mirror, scale, gray method,
search region. The scenes come from app.simulator.render (gridded paper, blur, noise) - the poses are exact."""

import math
import unittest

from tests.helpers import HAVE_IMAGING

if HAVE_IMAGING:
    from app import matcher, patterns
    from app.simulator import Placed, render

W, H = 658, 492


def scene(*placed, seed=5):
    return render(W, H, list(placed), seed=seed)


def teach(gray, part, margin=1.3, **params):
    """Teach the part (a Placed) with a rectangle around it at its angle -> (params, model, ref in the image)."""
    side = part.size * margin
    doc = {"name": "t", "rect": {"x": part.x, "y": part.y, "width": side, "height": side, "angle": part.angle}}
    doc.update(params)
    p, errors = patterns.normalize(doc)
    assert not errors, errors
    model, _crop, box = patterns.build(gray, p)
    ref = patterns.taught_info(model, box)["ref"]
    return p, model, ref


def search(p, model, gray, max_count=10):
    sym = patterns.effective_symmetry(p, model)
    return matcher.find(model, gray, patterns.search_params(p, sym, max_count))


def expected_ref(taught, ref, part, scale=1.0, mirrored=False):
    """Where the reference point of `part` lies: the taught offset from the part's center, turned (and mirrored)."""
    dx, dy = ref[0] - taught.x, ref[1] - taught.y
    a0 = math.radians(taught.angle)                     # into the part's own frame
    fx = math.cos(a0) * dx + math.sin(a0) * dy
    fy = -math.sin(a0) * dx + math.cos(a0) * dy
    if mirrored:
        fx = -fx
    a1 = math.radians(part.angle)
    return (part.x + scale * (math.cos(a1) * fx - math.sin(a1) * fy),
            part.y + scale * (math.sin(a1) * fx + math.cos(a1) * fy))


def angle_error(found, want, order=1):
    period = 360.0 / order if order > 0 else 360.0
    d = (found - want) % period
    return min(d, period - d)


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class HelpersTest(unittest.TestCase):
    def test_wrap(self):
        self.assertEqual(matcher.wrap180(190.0), -170.0)
        self.assertEqual(matcher.wrap180(-180.0), 180.0)
        self.assertAlmostEqual(matcher.wrap_symmetric(75.0, 3), -45.0)
        self.assertAlmostEqual(matcher.wrap_symmetric(50.0, 4), -40.0)
        self.assertAlmostEqual(matcher.wrap_symmetric(-33.0, 4), -33.0)

    def test_too_small_or_empty_rectangle(self):
        gray = scene(Placed("square", 200, 200, 0, 80))
        p, errors = patterns.normalize({"name": "t", "rect": {"x": 200, "y": 200, "width": 6, "height": 40,
                                                              "angle": 0}})
        with self.assertRaises(patterns.PatternError):
            patterns.build(gray, p)
        import numpy as np
        p, _ = patterns.normalize({"name": "t", "rect": {"x": 300, "y": 200, "width": 60, "height": 60, "angle": 0}})
        with self.assertRaises(patterns.PatternError):          # an even gray: no edges
            patterns.build(np.full((H, W), 180, np.uint8), p)


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class AccuracyTest(unittest.TestCase):
    """Rendered parts: reference point within 0.5 px, angle within 0.5 deg, score near 1, nothing else found."""

    def check(self, shape, order, filled=True):
        taught = Placed(shape, 200, 180, 12.0, 90, filled)
        gray = scene(taught, Placed("circle" if shape != "circle" else "square", 520, 380, 0, 70), seed=1)
        p, model, ref = teach(gray, taught)
        self.assertEqual(model.symmetry_auto, order, shape)
        parts = [Placed(shape, 150, 140, -71.0, 90, filled), Placed(shape, 470, 300, 143.5, 90, filled),
                 Placed(shape, 330, 390, 0.4, 90, filled)]
        found = search(p, model, scene(*parts, Placed("cross", 560, 90, 10, 70), seed=2))
        self.assertEqual(len(found), 3, (shape, found))
        for part in parts:
            # a round pattern is reported at angle 0: the taught offset of its reference point turned to 0 too
            want = expected_ref(taught, ref, Placed(shape, part.x, part.y, 0.0, 90) if order == 0 else part)
            m = min(found, key=lambda m: math.hypot(m.x - want[0], m.y - want[1]))
            self.assertLess(math.hypot(m.x - want[0], m.y - want[1]), 0.5, (shape, part, m))
            if order != 0:
                self.assertLess(angle_error(m.angle, part.angle, order), 0.5, (shape, part, m))
                self.assertEqual(m.angle, matcher.wrap_symmetric(m.angle, order) if order > 1 else m.angle)
            self.assertGreater(m.score, 0.9, (shape, m))
            self.assertFalse(m.mirrored)

    def test_square(self):
        self.check("square", 4)

    def test_triangle_outlined(self):
        self.check("triangle", 3, filled=False)

    def test_l_shape(self):
        self.check("l-shape", 1)

    def test_blob(self):
        self.check("blob", 1)

    def test_arrow(self):
        self.check("arrow", 1)

    def test_rectangle(self):
        self.check("rectangle", 2)

    def test_circle_is_round(self):
        self.check("circle", 0)


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class TeachCenterTest(unittest.TestCase):
    """The reference point of a symmetric part is its center: the center of the pattern's own edges (not of the
    paper's grid, not cut by a threshold) - it was 1.1 px off a square at 0 deg before 2026-12-11."""

    def test_symmetric_parts(self):
        worst = 0.0
        for shape in ("circle", "square", "triangle", "rectangle", "cross"):
            for filled in (True, False):
                for angle in (0.0, 12.0, 45.0):
                    for x in (200.0, 200.3, 200.5):
                        part = Placed(shape, x, 180.25, angle, 90, filled)
                        _p, _model, ref = teach(scene(part, seed=1), part)
                        worst = max(worst, math.hypot(ref[0] - x, ref[1] - 180.25))
        self.assertLess(worst, 0.4)


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class OptionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.taught = Placed("l-shape", 200, 180, 0.0, 90)
        cls.teach_img = scene(cls.taught, seed=1)

    def test_angle_range(self):
        p, model, ref = teach(self.teach_img, self.taught, angleMin=-20, angleMax=20)
        parts = [Placed("l-shape", 150, 140, 15.0, 90), Placed("l-shape", 470, 300, 60.0, 90)]
        found = search(p, model, scene(*parts, seed=3))
        self.assertEqual(len(found), 1, found)
        self.assertLess(angle_error(found[0].angle, 15.0), 0.5)

    def test_mirror(self):
        """A right triangle with unequal legs: its mirror image is no turned copy (the L-shape's nearly is)."""
        taught = Placed("right-triangle", 200, 180, 0.0, 90)
        teach_img = scene(taught, seed=1)
        mirrored = Placed("right-triangle", 470, 300, 30.0, 90, mirrored=True)
        gray = scene(Placed("right-triangle", 150, 140, -40.0, 90), mirrored, seed=4)
        p, model, ref = teach(teach_img, taught)
        self.assertEqual([m.mirrored for m in search(p, model, gray)], [False], "mirrored parts only when allowed")
        p, model, ref = teach(teach_img, taught, mirror=True)
        found = search(p, model, gray)
        self.assertEqual(sorted(m.mirrored for m in found), [False, True], found)
        m = next(m for m in found if m.mirrored)
        want = expected_ref(taught, ref, mirrored, mirrored=True)
        self.assertLess(math.hypot(m.x - want[0], m.y - want[1]), 0.6, m)

    def test_scale(self):
        big = Placed("l-shape", 420, 280, -25.0, 90 * 1.25)
        gray = scene(big, seed=6)
        p, model, ref = teach(self.teach_img, self.taught)
        off = search(p, model, gray)
        self.assertTrue(not off or off[0].score < 0.8, off)
        p, model, ref = teach(self.teach_img, self.taught, scale={"enabled": True, "min": 0.8, "max": 1.4})
        found = search(p, model, gray)
        self.assertEqual(len(found), 1, found)
        self.assertAlmostEqual(found[0].scale, 1.25, delta=0.01)
        want = expected_ref(self.taught, ref, big, scale=1.25)
        self.assertLess(math.hypot(found[0].x - want[0], found[0].y - want[1]), 0.6, found[0])
        self.assertLess(angle_error(found[0].angle, -25.0), 0.5)

    def test_gray_method(self):
        p, model, ref = teach(self.teach_img, self.taught, method="gray")
        part = Placed("l-shape", 400, 300, 77.0, 90)
        found = search(p, model, scene(part, Placed("blob", 150, 120, 0, 80), seed=7))
        self.assertEqual(len(found), 1, found)
        want = expected_ref(self.taught, ref, part)
        self.assertLess(math.hypot(found[0].x - want[0], found[0].y - want[1]), 0.6, found[0])
        self.assertLess(angle_error(found[0].angle, 77.0), 0.6)

    def test_search_region_and_max_count(self):
        parts = [Placed("l-shape", 120, 120, 5.0, 90), Placed("l-shape", 520, 360, -5.0, 90),
                 Placed("l-shape", 300, 360, 90.0, 90)]
        gray = scene(*parts, seed=8)
        p, model, ref = teach(self.teach_img, self.taught, searchRegion={"x": 400, "y": 250, "width": 250,
                                                                          "height": 240})
        found = search(p, model, gray)
        self.assertEqual(len(found), 1, found)
        self.assertGreater(found[0].x, 400)
        p, model, ref = teach(self.teach_img, self.taught)
        self.assertEqual(len(search(p, model, gray, max_count=2)), 2)
        self.assertEqual(len(search(p, model, gray)), 3)

    def test_polarity(self):
        """A light part on dark ground has the opposite edges: found with polarity "any" only."""
        dark = 255 - scene(Placed("l-shape", 400, 300, 30.0, 90), seed=9)
        p, model, ref = teach(self.teach_img, self.taught)
        self.assertEqual(search(p, model, dark), [])
        p, model, ref = teach(self.teach_img, self.taught, polarity="any")
        self.assertEqual(len(search(p, model, dark)), 1)


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class FastPathTest(unittest.TestCase):
    """The batched scoring, the FFT maps and the fit give what the plain formulas give (one pose, one point list)."""
    @classmethod
    def setUpClass(cls):
        cls.taught = Placed("l-shape", 200, 180, 0.0, 90)
        cls.teach_img = scene(cls.taught, seed=1)
        cls.gray = scene(Placed("l-shape", 150, 140, 15.0, 90), Placed("l-shape", 470, 300, 60.0, 90),
                         Placed("blob", 330, 380, 0, 80), seed=3)
        cls.models = {m: teach(cls.teach_img, cls.taught, method=m)[1] for m in ("edge", "gray")}

    @staticmethod
    def plain_score(model, fields, li, x, y, angle, scale, mirrored):
        """The definition: mean of (image direction * model direction), or the correlation of the gray values."""
        _, np = matcher._cv()
        lv = model.levels[li]
        P, D = matcher._pose_points(lv, angle, scale, mirrored)
        if model.method == "edge":
            v = matcher.sample(np.ascontiguousarray(fields.unit(lv.level, model.search_contrast)), x + P[:, 0], y + P[:, 1])
            return max(0.0, float((v * D).sum(axis=1).mean()))
        img = fields.gray(lv.level)
        mean = float(img.mean())                                # what lies outside the image counts as its mean gray
        v = matcher.sample(img - mean, x + P[:, 0], y + P[:, 1]).astype(np.float64) + mean
        v, t = v - v.mean(), lv.vals - lv.vals.mean()
        return max(0.0, float((v * t).sum() / max(math.sqrt((v * v).sum() * (t * t).sum()), 1e-9)))

    def test_scores(self):
        """Many poses at once, also at the picture's edge, far outside, turned, scaled and mirrored."""
        for method, model in self.models.items():
            fields = matcher.make_fields(self.gray)
            for li in range(model.num_levels):
                f = 2.0 ** li
                poses = [(150 / f, 140 / f, 15.0, 1.0, False), (470.4 / f, 300.7 / f, 60.0, 1.07, False),
                         (3.0, 2.0, -100.0, 1.0, True), (W / f - 1, H / f - 1, 33.0, 0.7, False),
                         (-500.0, 9000.0, 0.0, 1.0, False)] + [(40.0 + i, 30.0, 7.0 * i, 1.0, i % 2 == 1) for i in range(20)]
                got = matcher._scores(model, fields, li, poses, matcher.NEAR)
                self.assertEqual(got.shape, (25, 25))
                for pose, row in zip(poses, got):
                    for (dx, dy), v in zip(matcher._offsets(matcher.NEAR).tolist(), row):
                        want = self.plain_score(model, fields, li, pose[0] + dx, pose[1] + dy, *pose[2:])
                        self.assertAlmostEqual(float(v), want, delta=1e-4, msg=(method, li, pose, dx, dy))
                center = matcher._scores(model, fields, li, poses)[:, 0]
                self.assertLess(abs(center - got[:, 12]).max(), 1e-5)

    def test_top_maps(self):
        """The top level's FFT maps = the plain sum at every place; a search region's map = that part of the whole."""
        _, np = matcher._cv()
        hyps = [(20.0, 1.0, False), (-75.0, 1.3, True), (140.0, 0.8, False)]
        for method, model in self.models.items():
            fields = matcher.make_fields(self.gray)
            whole, origin = matcher._top_maps(model, fields, hyps, None)
            h, w = whole[0].shape
            self.assertEqual((origin, (h, w)), ((0, 0), fields.level_image(model.levels[-1].level).shape))
            for region in ((0, 0, 12, 9), (10, 5, w - 7, h - 3), (w - 6, h - 5, w, h)):
                part, (ox, oy) = matcher._top_maps(model, fields, hyps, region)
                for a, b in zip(whole, part):
                    self.assertLess(np.abs(a[region[1]:region[3], region[0]:region[2]] - b).max(), 1e-4, (method, region))
                self.assertEqual((ox, oy), region[:2])
            if method == "edge":
                top = model.levels[-1]
                field = np.ascontiguousarray(fields.unit(top.level, model.search_contrast, matcher.TOP_SPREAD_SIGMA))
                for smap, hyp in zip(whole, hyps):
                    P, D = matcher._pose_points(top, *hyp)
                    for x, y in ((0, 0), (w - 1, h - 1), (0, h // 2), (w // 3, h // 3), (w - 1, 0)):
                        want = float((matcher.sample(field, x + P[:, 0], y + P[:, 1]) * D).sum(axis=1).mean())
                        self.assertAlmostEqual(float(smap[y, x]), want, delta=0.02)   # sample(): 1/32 px steps

    def test_fit_of_many_is_the_fit_of_each(self):
        p, model, _ = teach(self.teach_img, self.taught)
        fields = matcher.make_fields(self.gray)
        m = min(search(p, model, self.gray), key=lambda m: m.x)
        poses = [(m.x + 0.8, m.y - 0.6, m.angle + 0.7, 1.0, False), (469.0, 301.5, 61.0, 1.0, False),
                 (330.0, 380.0, 0.0, 1.0, False), (20.0, 20.0, 5.0, 1.0, True),
                 (m.x - 0.7, m.y - 0.7, m.angle - 0.6, 1.0, False)]
        for refine_scale in (False, True):
            together = matcher._refine_edge(model, fields, poses, refine_scale)
            for pose, (fit, detail) in zip(poses, together):
                (alone, detail1), = matcher._refine_edge(model, fields, [pose], refine_scale)
                for a, b in zip(fit, alone):
                    self.assertAlmostEqual(a, b, places=6)
                self.assertEqual(detail["iterations"], detail1["iterations"])
            for i in (0, 4):                                    # two starts beside the part: both end on it
                self.assertLess(math.hypot(together[i][0][0] - m.x, together[i][0][1] - m.y), 0.05, together[i])

    def test_two_searches_at_once(self):
        """The detection and a test on the Patterns page run in different threads, with the same taught model."""
        from concurrent.futures import ThreadPoolExecutor
        p, model, _ = teach(self.teach_img, self.taught, scale={"enabled": True, "min": 0.8, "max": 1.3})
        small = scene(Placed("l-shape", 200, 200, -50.0, 90), seed=11)[:400, :420].copy()
        key = lambda r: [(round(m.x, 4), round(m.y, 4), round(m.angle, 4), round(m.score, 5)) for m in r]   # noqa: E731
        want = [key(search(p, model, g)) for g in (self.gray, small)]
        self.assertEqual([len(w) for w in want], [2, 1])
        with ThreadPoolExecutor(2) as pool:
            got = list(pool.map(lambda i: (i % 2, key(search(p, model, (self.gray, small)[i % 2]))), range(12)))
        for i, r in got:
            self.assertEqual(r, want[i])

    def test_gray_teaching_is_repeatable(self):
        """The same pattern taught again has the same points (0.2.0 did not: gotchas #138)."""
        _, np = matcher._cv()
        crop = self.teach_img[110:250, 130:270]
        seen, addresses = set(), []
        for i in range(12):
            addresses.append(np.empty(900 + 41 * i, np.float32))           # moves the next arrays in memory
            model = matcher.build_model(crop.copy(), (70, 70, 117, 117, 0), method="gray")
            seen.add(model.levels[0].vals.tobytes())
        self.assertEqual(len(seen), 1)


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class HardDrawingTest(unittest.TestCase):
    """tests/data/camera-x7-hard*.png: a drawing with hatched, narrow and crossing shapes, taught with a tight
    rectangle and automatic settings (KNOWN-ISSUES 23-25)."""

    @classmethod
    def setUpClass(cls):
        import os
        import cv2
        folder = os.path.join(os.path.dirname(__file__), "data")
        cls.gray, cls.dark = (cv2.imread(os.path.join(folder, n), cv2.IMREAD_GRAYSCALE)
                              for n in ("camera-x7-hard.png", "camera-x7-hard-dark.png"))

    def teach(self, x, y, width, height, angle, **params):
        p, errors = patterns.normalize(dict({"name": "t", "rect": {"x": x, "y": y, "width": width, "height": height,
                                                                   "angle": angle}}, **params))
        self.assertEqual(errors, [])
        return p, patterns.build(self.gray, p)[0]

    def test_hatched_bar_keeps_its_score(self):
        # with edges below the search threshold in the pattern: 0.80 in its own picture, 0.46 in the darker one
        p, model = self.teach(256, 160, 34, 124, -1)
        self.assertGreater(search(p, model, self.gray)[0].score, 0.97)
        found = search(p, model, self.dark)
        self.assertEqual(len(found), 1)
        self.assertGreater(found[0].score, 0.75)
        self.assertLess(math.hypot(found[0].x - 255, found[0].y - 162), 3)

    def test_thin_line_is_found_once_and_with_coarse_levels(self):
        # a tight rectangle (16 px) left one level: every position and angle was searched in the full picture
        for width, levels in ((16, 2), (60, 3)):           # 16: the third level has 17 points - too few (KNOWN-ISSUES 28)
            area = {"shape": "polygon", "polygon": [[-8, -52], [8, -52], [8, 52], [-8, 52]]}
            p, model = self.teach(316, 300, width, 104, -25, **area)
            self.assertEqual(model.num_levels, levels, width)
            for image in (self.gray, self.dark):
                found = search(p, model, image)
                self.assertEqual(len(found), 1, [(f.x, f.y, f.score) for f in found])
                self.assertLess(math.hypot(found[0].x - 314.5, found[0].y - 300), 3)
                self.assertLess(angle_error(found[0].angle, -25, 2), 0.5)

    def test_crossing_bars(self):
        for rect in ((454, 263, 80, 28, -26), (451, 256, 30, 140, -24)):
            p, model = self.teach(*rect)
            self.assertEqual(model.num_levels, 3)
            for image in (self.gray, self.dark):
                found = search(p, model, image)
                self.assertEqual(len(found), 1)
                self.assertGreater(found[0].score, 0.9)
                self.assertLess(math.hypot(found[0].x - rect[0], found[0].y - rect[1]), 5)


class SamePlaceTest(unittest.TestCase):
    """One result per part: long parts close together or crossing are several, one found twice along itself is one."""

    @staticmethod
    def picture(*bars):
        import cv2
        import numpy as np
        img = np.full((300, 400), 200, np.uint8)
        for x, y, angle in bars:
            cv2.fillConvexPoly(img, np.int32(np.round(cv2.boxPoints(((x, y), (100, 9), angle)) * 16)), 40,
                               cv2.LINE_AA, 4)
        return img

    def find(self, img, width=100, height=9, margin=8, **params):
        p, errors = patterns.normalize(dict({"name": "bar", "rect": {
            "x": 100, "y": 60, "width": width + margin, "height": height + margin, "angle": 0}}, **params))
        self.assertEqual(errors, [])
        model = patterns.build(self.picture((100, 60, 0)), p)[0]
        return sorted((round(f.x), round(f.y)) for f in search(p, model, img))

    def test_bars_side_by_side(self):
        img = self.picture((150, 100, 0), (150, 118, 0), (300, 200, 90), (320, 200, 90))
        want = [(150, 100), (150, 118), (300, 200), (320, 200)]
        self.assertEqual(self.find(img), want)
        self.assertEqual(self.find(img, height=52), want)      # a rectangle much wider than the bar

    def test_crossing_bars(self):
        self.assertEqual(self.find(self.picture((150, 100, 0), (165, 100, 90))), [(150, 100), (165, 100)])

    def test_one_bar_is_one_result(self):
        self.assertEqual(self.find(self.picture((150, 100, 30)), minScore=0.4), [(150, 100)])


class RealCameraTest(unittest.TestCase):
    """tests/data/camera-x7.png: the Basler on the X7, hand-drawn shapes on gridded paper (2026-12-11). Turned by
    software (cubic interpolation), every part must be found where it went - also beyond 180/n degrees of a
    symmetric pattern: hand-drawn shapes are not exactly symmetric (before the fix the triangle turned 150 deg was
    4.3 px off with score 0.72, turned 240 deg not found at all)."""

    @classmethod
    def setUpClass(cls):
        import os
        import cv2
        cls.cv2 = cv2
        cls.gray = cv2.imread(os.path.join(os.path.dirname(__file__), "data", "camera-x7.png"), cv2.IMREAD_GRAYSCALE)

    def turned(self, deg):
        h, w = self.gray.shape
        m = self.cv2.getRotationMatrix2D(((w - 1) / 2.0, (h - 1) / 2.0), -deg, 1.0)   # clockwise on the picture
        return m, self.cv2.warpAffine(self.gray, m, (w, h), flags=self.cv2.INTER_CUBIC,
                                      borderMode=self.cv2.BORDER_REPLICATE)

    def check(self, rect, order, angles, **params):
        p, errors = patterns.normalize(dict({"name": "t", "rect": rect}, **params))
        self.assertEqual(errors, [])
        model, _crop, _box = patterns.build(self.gray, p)
        self.assertEqual(patterns.effective_symmetry(p, model), order)
        here = search(p, model, self.gray)[0]
        self.assertGreater(here.score, 0.99)
        for deg in angles:
            m, img = self.turned(deg)
            want_x, want_y = m[:, :2] @ (here.x, here.y) + m[:, 2]
            found = [f for f in search(p, model, img) if math.hypot(f.x - want_x, f.y - want_y) < 15]
            self.assertTrue(found, deg)
            self.assertLess(math.hypot(found[0].x - want_x, found[0].y - want_y), 0.2, (deg, found[0]))
            self.assertLess(angle_error(found[0].angle, here.angle + deg, order), 0.2, (deg, found[0]))
            self.assertGreater(found[0].score, 0.99, deg)
            self.assertLessEqual(abs(found[0].angle), 180.0 / order + 1e-6)

    def test_triangle_every_orientation(self):
        self.check({"x": 353, "y": 172.5, "width": 88, "height": 82, "angle": 0}, 3, (75, 150, 240))

    def test_square_every_orientation(self):
        self.check({"x": 255.5, "y": 250.5, "width": 56, "height": 56, "angle": 0}, 4, (60, 120, 200))

    def test_blob_no_symmetry(self):
        self.check({"x": 254.5, "y": 321.5, "width": 78, "height": 70, "angle": 0}, 1, (100, 250))


if __name__ == "__main__":
    unittest.main()
