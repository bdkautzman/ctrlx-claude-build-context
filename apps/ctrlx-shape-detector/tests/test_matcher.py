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
