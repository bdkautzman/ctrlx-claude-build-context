"""views.py and what builds on it: a pattern with several examples (combined) and several views (reported as one
object), on a real camera picture with USB sticks and batteries (tests/data/camera-x7-parts.png)."""

import json
import math
import os
import shutil
import unittest

from app import matcher, patterns, views
from app.detector import detect
from app.patterns import PatternError, normalize
from tests.helpers import (BATTERIES, HAVE_IMAGING, PART_BOXES, PARTS, SCENE_A, SQUARE_RECT, STICKS, make_library,
                           part_rect, parts_doc, read_gray, which_part)

if HAVE_IMAGING:
    import cv2
    import numpy as np


def params_of(doc):
    params, errors = normalize(doc)
    assert not errors, errors
    return params


def taught_of(gray, params, grays=None):
    examples = patterns.example_list(params)
    return patterns.teach([patterns.crop_of(g, e) for g, e in zip(grays or [gray] * len(examples), examples)], params)


def search(taught, params, gray):
    return views.find_all(taught, gray, patterns.search_params(params, patterns.effective_symmetry(params, taught)))


def turned(gray, angle, gain=1.0):
    """The picture turned about its center, on a larger one -> (picture, how a point moves)."""
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, 1.0)
    m[:, 2] += (400 - w / 2, 400 - h / 2)
    out = cv2.warpAffine(gray, m, (800, 800), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return np.clip(out * gain, 0, 255).astype(np.uint8), lambda x, y: m @ np.array([x, y, 1.0])


class ExampleParametersTest(unittest.TestCase):
    def test_rejected(self):
        two = parts_doc(((1,), (3,)))
        for doc, text in ((dict(two, views=[{"name": "top"}]), "examples[0].view"),
                          (dict(two, views=[{}, {}, {}]), "view 3 has no example"),
                          (dict(two, views=[]), "views"), (dict(two, views=[{"name": "a,b"}, {}]), "views[0].name"),
                          (dict(two, views=[{}, {"align": "x"}]), "views[1].align"),
                          (dict(two, examples=[{"view": 2}]), "examples[0].rect"),
                          (dict(two, examples=["x"]), "examples[0]"), (dict(two, agreement="none"), "agreement"),
                          (dict(two, ref=[1]), "ref"), (dict(two, ref=["a", 2]), "ref"),
                          (dict(two, examples=two["examples"] * patterns.MAX_EXAMPLES), "examples"),
                          (dict(two, examples=[dict(two["examples"][0], mask=[{"mode": "x"}])]), "examples[0].mask[0]")):
            _, errors = normalize(doc)
            self.assertTrue(any(text in e for e in errors), (text, errors))

    def test_names(self):
        params = params_of(parts_doc(((1,), (3,)), views=[{"name": " Top "}, {}]))
        self.assertEqual([patterns.view_label(params, n) for n in (1, 2, 3)], ["Top", "View 2", ""])
        self.assertEqual(patterns.view_label(params_of(parts_doc(((1, 2),))), 1), "")
        self.assertEqual(patterns.view_indices(params), [[0], [1]])


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class CombineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gray = read_gray(PARTS)

    def found(self, groups, gray=None, taught=None, **kw):
        params = params_of(parts_doc(groups, **kw))
        return search(taught or taught_of(self.gray, params), params, self.gray if gray is None else gray)

    def test_one_example_is_the_plain_search(self):
        params = params_of(parts_doc(((1,),)))
        taught = taught_of(self.gray, params)
        same = matcher.find(taught.views[0].model, self.gray, patterns.search_params(params, 1))
        got = search(taught, params, self.gray)
        self.assertEqual([(m.x, m.y, m.angle, m.score) for m in got], [(m.x, m.y, m.angle, m.score) for m in same])
        self.assertEqual([m.view for m in got], [1])

    def test_combined_examples_find_every_part(self):
        # one stick or one battery alone finds only some of the others: the label and the other side differ
        for parts in (STICKS, BATTERIES):
            taught = taught_of(self.gray, params_of(parts_doc((parts,))))
            self.assertEqual(taught.views[0].warnings, [])
            for angle, gain in ((0, 1.0), (75, 0.75), (160, 1.2)):
                gray, move = turned(self.gray, angle, gain)
                got = self.found((parts,), gray, taught)
                self.assertEqual(len(got), len(parts), (parts, angle, [(m.x, m.y, m.score) for m in got]))
                for i in parts:
                    x, y = move(*PART_BOXES[i][:2])
                    self.assertLess(min(math.hypot(m.x - x, m.y - y) for m in got), 24, (i, angle))   # its edges' center

    def test_a_battery_not_among_the_examples_is_found(self):
        for left_out in BATTERIES:
            got = self.found((tuple(i for i in BATTERIES if i != left_out),), minScore=0.75)
            self.assertEqual({which_part(m.x, m.y) for m in got}, set(BATTERIES), left_out)

    def test_different_parts_are_rejected(self):
        with self.assertRaises(PatternError) as ctx:
            taught_of(self.gray, params_of(parts_doc(((1, 4),))))
        self.assertIn("example 2 not found again", str(ctx.exception))
        with self.assertRaises(PatternError) as ctx:
            taught_of(self.gray, params_of(parts_doc(((1,), (3, 4)), views=[{}, {"name": "Back"}])))
        self.assertIn("Back: ", str(ctx.exception))

    def test_all_agreements_and_gray_method(self):
        for agreement in views.AGREEMENTS:
            got = self.found((STICKS,), agreement=agreement)
            self.assertEqual({which_part(m.x, m.y) for m in got}, set(STICKS), agreement)
        for parts in (STICKS, BATTERIES):                       # gray: the mean of the pictures
            got = self.found((parts,), method="gray")
            self.assertEqual(sorted(which_part(m.x, m.y) for m in got), list(parts))
            self.assertGreater(min(m.score for m in got), 0.75)

    def test_gray_method_finds_a_narrow_part(self):
        # until 0.4.0 the coarse gray search rated a narrow part below a square window: the right place got lost, even in
        # its own picture; and places half outside the image scored high (black outside)
        for polarity in ("same", "any"):
            for angle in (0, 130):
                gray, move = turned(self.gray, angle)
                params = params_of({"name": "n", "rect": part_rect(5), "method": "gray", "polarity": polarity})
                taught = taught_of(self.gray, params)
                self.assertEqual(taught.symmetry_auto, 1, "the outline is 2-fold, the label is not")
                best = search(taught, params, gray)[0]
                x, y = move(*PART_BOXES[5][:2])
                self.assertLess(math.hypot(best.x - x, best.y - y), 6, (polarity, angle))
                self.assertGreater(best.score, 0.9)

    def test_edges_for_the_teach_page(self):
        params = params_of(parts_doc((STICKS,)))
        view = taught_of(self.gray, params).views[0]
        for i in range(3):
            kept, dropped = views.edges_of(view, i)
            self.assertGreater(len(kept), 200)
            self.assertGreater(len(dropped), 50)                # the lettering

    def test_narrow_part_in_a_tight_box_finds_itself(self):
        # 0.4.0: 12-15 points on the coarsest search level, and the part was missed in its own picture
        for i in BATTERIES:
            x, y, w, h, a = PART_BOXES[i]
            for more in (-4, -2, 0, 4):
                rect = {"x": x, "y": y, "width": w + more, "height": h + more, "angle": a}
                params = params_of({"name": "n", "rect": rect, "polarity": "any", "symmetry": 1})
                got = search(taught_of(self.gray, params), params, self.gray)
                self.assertTrue(any(which_part(m.x, m.y) == i and m.score > 0.95 for m in got), (i, more))


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class ViewsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gray = read_gray(PARTS)
        cls.params = params_of(parts_doc(((1, 2), (3,)), views=[{"name": "Front"}, {"name": "Back"}]))
        cls.taught = taught_of(cls.gray, cls.params)

    def test_each_part_once_with_its_view(self):
        got = search(self.taught, self.params, self.gray)
        self.assertEqual({which_part(m.x, m.y): m.view for m in got}, {1: 1, 2: 1, 3: 2})
        self.assertEqual(len(got), 3)

    def test_both_views_report_the_same_point_and_direction(self):
        # a point on the metal plug, set in view 1: view 2 is lined up by the outline and reports it on the plug too
        gray, center = self.gray, {m.view: m for m in search(self.taught, self.params, self.gray)}
        self.assertEqual(self.taught.views[1].linked, "auto")
        for mirror in (False, True):                        # a picture of view 1, mirrored = the part turned over
            flipped = gray[:, ::-1] if mirror else gray
            x, y, w, h, a = PART_BOXES[1]
            rect = {"x": 657 - x if mirror else x, "y": y, "width": w, "height": h, "angle": 180 - a if mirror else a}
            ref = [x + 60, y + 10]
            params = params_of({"name": "n", "rect": part_rect(1), "ref": ref, "views": [{}, {}], "polarity": "any",
                                "examples": [{"view": 2, "rect": rect}]})
            taught = taught_of(gray, params, [gray, np.ascontiguousarray(flipped)])
            view = taught.views[1]
            self.assertEqual(view.linked, "auto")
            box = patterns.crop_box(rect, 658, 492)
            px, py, angle = view.reported_pose(*view.poses[0])
            want = (657 - ref[0] if mirror else ref[0], ref[1])
            self.assertLess(math.hypot(px + box[0] - want[0], py + box[1] - want[1]), 1.5, mirror)
        self.assertLess(math.hypot(center[2].x - 527, center[2].y - 223), 15)

    def test_a_part_that_looks_similar_turned_by_180_degrees(self):
        # on the coarsest level the stick turned the wrong way round fits as well as the right one, 2 px beside it: 0.5.0
        # started both from the same place and lost stick 1 (KNOWN-ISSUES 32)
        for angle in (8, 30, 84, 98, 188, 290):
            gray, move = turned(self.gray, angle)
            matches = search(self.taught, self.params, gray)
            self.assertEqual(len(matches), 3, angle)
            for i in STICKS:
                x, y = move(*PART_BOXES[i][:2])
                self.assertTrue([m for m in matches if math.hypot(m.x - x, m.y - y) < 25], (angle, i))

    def test_a_part_with_two_ends_alike_reports_its_middle(self):
        # the batteries' ends can't be told apart: 2-fold, and the point is the middle whichever end fits better
        # (0.5.1: X/Y up to 20 px off, KNOWN-ISSUES 33)
        for groups in (((4, 5), (6, 7)), ((4, 5, 7),)):
            params = params_of(parts_doc(groups))
            taught = taught_of(self.gray, params)
            at = {which_part(m.x, m.y): m for m in search(taught, params, self.gray)}
            for angle in (100, 140, 160, 200, 260, 320):
                gray, move = turned(self.gray, angle)
                matches = search(taught, params, gray)
                for i in BATTERIES:
                    x, y = move(at[i].x, at[i].y)
                    m = min(matches, key=lambda m: math.hypot(m.x - x, m.y - y))
                    self.assertLess(math.hypot(m.x - x, m.y - y), 1.0, (groups, angle, i))
                    self.assertLess(abs((m.angle - at[i].angle - angle + 90) % 180 - 90), 1.0, (groups, angle, i))
                    self.assertTrue(-90 < m.angle <= 90)
            self.assertEqual(taught.symmetry_auto, 2, groups)
        self.assertEqual(self.taught.symmetry_auto, 1)          # the sticks' ends can be told apart

    def test_equal_poses_of_a_symmetric_part_are_reported_alike(self):
        model = matcher.Model(method=matcher.EDGE, levels=[], contrast=1, search_contrast=1, polarity=matcher.SAME,
                              rect_size=(80, 30), rect_offset=(0, 0), ref_in_crop=(0, 0), rect_angle=0, center=(-7.0, 2.0))
        for report in ((-7.0, 2.0, 12.0), (30.0, 5.0, 12.0)):
            view = views.View(model, 0, [], [], report=report)
            for mirrored in (False, True):
                x, y, angle = 100.0, 50.0, 33.0
                a, b = (matcher.transform_points([model.center], x, y, angle + t, 1.0, mirrored)[0] for t in (0, 180))
                one = view.reported_pose(x, y, angle, 1.0, mirrored, order=2)
                other = view.reported_pose(x + a[0] - b[0], y + a[1] - b[1], angle + 180, 1.0, mirrored, order=2)
                np.testing.assert_allclose(one, other, atol=1e-6)

    def test_moved_reference_point(self):
        gray = self.gray
        params = params_of({"name": "n", "rect": part_rect(5), "ref": [330, 200]})
        got = [m for m in search(taught_of(gray, params), params, gray) if math.hypot(m.x - 330, m.y - 200) < 2]
        self.assertEqual(len(got), 1)
        self.assertAlmostEqual(matcher.wrap180(got[0].angle - PART_BOXES[5][4]), 0, delta=1)
        small = dict(params, searchRegion={"x": 320, "y": 190, "width": 20, "height": 20})      # around the point
        self.assertEqual(len(search(taught_of(gray, small), small, gray)), 1)

    def test_detect_reports_the_view(self):
        lib = make_library(patterns=())
        self.addCleanup(lib.tmp.cleanup)
        lib.save(self.gray, self.params)
        objects, info, warnings = detect(lib, self.gray, [1], 10)
        self.assertEqual((info[0]["found"], warnings), (3, []))
        self.assertEqual({which_part(o["x"], o["y"]): (o["pattern"], o["name"], o["view"], o["viewName"]) for o in objects},
                         {1: (1, "Part", 1, "Front"), 2: (1, "Part", 1, "Front"), 3: (1, "Part", 2, "Back")})
        self.assertEqual(lib.summary()[0]["views"], ["Front", "Back"])


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class ExampleLibraryTest(unittest.TestCase):
    def setUp(self):
        self.gray = read_gray(PARTS)
        self.lib = make_library(patterns=())
        self.addCleanup(self.lib.tmp.cleanup)
        params = params_of(parts_doc(((1, 2), (3,))))
        other = self.gray.copy()                            # the third example from another picture
        self.saved = self.lib.save(self.gray, params, source="camera", others=[
            {"gray": self.gray, "color": None, "source": "camera"}, {"gray": other, "color": None, "source": "file"}])

    def files(self, lib=None):
        return sorted(os.listdir((lib or self.lib).get(1).folder))

    def test_files_listing_and_reload(self):
        self.assertEqual(self.files(), ["pattern.json", "teach-2.jpg", "teach.jpg", "template-2.png", "template-3.png",
                                        "template.png"])
        self.assertEqual([v["name"] for v in self.saved["taught"]["views"]], ["View 1", "View 2"])
        self.assertNotIn("mask", self.saved["examples"][0])
        before = self.lib.taught(1)[1]
        after = patterns.PatternLibrary(self.lib.folder).taught(1)[1]       # a restart: built from the files
        self.assertIsNot(after, before)
        for a, b in zip(after.views, before.views):
            self.assertTrue(np.allclose(a.model.levels[0].pts, b.model.levels[0].pts))
            self.assertTrue(np.allclose(a.report, b.report))
        images = self.lib.teach_images(1)
        self.assertIs(images[0], images[1])
        self.assertIsNot(images[0], images[2])
        x, y = int(PART_BOXES[3][0]), int(PART_BOXES[3][1])
        self.assertTrue(np.array_equal(images[2][y - 20:y + 20, x - 20:x + 20], self.gray[y - 20:y + 20, x - 20:x + 20]))

    def test_changed_file_is_noticed(self):
        shutil.copy(os.path.join(self.lib.get(1).folder, "template-2.png"),
                    os.path.join(self.lib.get(1).folder, "template-3.png"))
        old = self.lib.taught(1)[1]
        self.lib.reload()
        self.assertIsNot(self.lib.get(1).model, old)

    def test_update_and_fewer_examples(self):
        old = self.lib.taught(1)[1]
        self.lib.update(1, {"minScore": 0.8})
        self.assertIs(self.lib.taught(1)[1], old)
        self.lib.update(1, {"agreement": "all"})
        self.assertIsNot(self.lib.taught(1)[1], old)
        renamed = self.lib.update(1, {"views": [{"name": "Front"}, {"name": "Back"}]})
        self.assertEqual([v["name"] for v in renamed["taught"]["views"]], ["Front", "Back"])
        with self.assertRaises(PatternError):
            self.lib.update(1, {"examples": []})            # geometry: needs the teach images
        self.lib.save(self.gray, params_of(parts_doc(((1,),))), pid=1)
        self.assertEqual(self.files(), ["pattern.json", "teach.jpg", "template.png"])
        self.assertNotIn("views", self.lib.get(1).doc["taught"])

    def test_export_import(self):
        doc = json.loads(json.dumps(self.lib.export_doc()))
        self.assertEqual(doc["formatVersion"], 2)
        self.assertEqual(sorted(doc["patterns"][0]["files"]), [f for f in self.files() if f != "pattern.json"])
        other = make_library(patterns=())
        self.addCleanup(other.tmp.cleanup)
        other.import_doc(doc)
        self.assertEqual(self.files(other), self.files())
        self.assertEqual(other.get(1).doc["taught"], self.lib.get(1).doc["taught"])
        for change, text in ((lambda p: p["files"].pop("template-3.png"), "template-3.png"),
                             (lambda p: p["pattern"]["teach"]["examples"].pop(), "teach.examples"),
                             (lambda p: p["pattern"]["teach"]["examples"][0].update(image=9), "not a teach image")):
            bad = json.loads(json.dumps(doc))
            change(bad["patterns"][0])
            with self.assertRaises(PatternError) as ctx:
                other.import_doc(bad)
            self.assertIn(text, str(ctx.exception))

    def test_patterns_of_older_versions(self):
        """pattern.json written by 0.4.0 has none of the new keys."""
        lib = make_library(patterns=())
        self.addCleanup(lib.tmp.cleanup)
        lib.save(read_gray(SCENE_A), params_of({"name": "Square", "rect": dict(SQUARE_RECT)}))
        path = os.path.join(lib.get(1).folder, "pattern.json")
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        for key in ("ref", "examples", "views", "agreement"):
            del doc[key]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        lib.reload(force=True)
        self.assertEqual((lib.get(1).doc["examples"], len(lib.get(1).doc["views"])), ([], 1))
        self.assertEqual(lib.model(1)[1].symmetry_auto, 4)
        self.assertEqual(lib.export_doc()["formatVersion"], 1)


if __name__ == "__main__":
    unittest.main()
