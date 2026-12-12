"""patterns.py: parameter checks, the pattern library in app data (save, update, delete, reload, resolve), the
teach images in RAM."""

import json
import os
import shutil
import unittest
from unittest import mock

from app import patterns
from app.patterns import PatternError, normalize
from tests.helpers import HAVE_IMAGING, SQUARE_RECT, TRIANGLE_RECT

if HAVE_IMAGING:
    import numpy as np

    from tests.helpers import SCENE_A, make_library, read_gray, teach


def doc(**kw):
    d = {"name": "Square", "rect": dict(SQUARE_RECT)}
    d.update(kw)
    return d


class NormalizeTest(unittest.TestCase):
    def test_defaults(self):
        p, errors = normalize(doc())
        self.assertEqual(errors, [])
        self.assertEqual((p["method"], p["polarity"], p["angleMin"], p["angleMax"], p["mirror"]),
                         ("edge", "same", -180.0, 180.0, False))
        self.assertEqual((p["minScore"], p["maxCount"], p["symmetry"], p["mask"]), (0.7, 10, -1, []))
        self.assertEqual(p["scale"], {"enabled": False, "min": 0.8, "max": 1.2})

    def test_rejected(self):
        for changes, key in ((dict(name=""), "name"), (dict(name="12"), "name"), (dict(name="a,b"), "name"),
                             (dict(name="x" * 65), "name"), (dict(method="sift"), "method"),
                             (dict(polarity="dark"), "polarity"), (dict(rect=None), "rect"),
                             (dict(rect=dict(SQUARE_RECT, width=5)), "rect"),
                             (dict(angleMin=-10, angleMax=-20), "angleMax"), (dict(angleMin=-200, angleMax=200), "angleMax"),
                             (dict(angleMin=-400), "angleMin"), (dict(mirror="yes"), "mirror"),
                             (dict(scale={"enabled": True, "min": 0.1, "max": 1.2}), "scale.min"),
                             (dict(scale={"enabled": True, "min": 0.8, "max": 6}), "scale.max"),
                             (dict(scale={"min": 0.8}), "scale"), (dict(minScore=0.05), "minScore"),
                             (dict(maxCount=0), "maxCount"), (dict(maxCount=2.5), "maxCount"),
                             (dict(maxCount=True), "maxCount"), (dict(symmetry=7), "symmetry"),
                             (dict(symmetry=True), "symmetry"),
                             (dict(mask=[{"mode": "erase", "size": 5, "points": [[1, 2]]}]), "mask[0]"),
                             (dict(mask=[{"mode": "ignore", "size": 5, "points": [[1, "x"]]}]), "mask[0]"),
                             (dict(mask=[{"mode": "ignore", "size": 0, "points": [[1, 2]]}]), "mask[0].size"),
                             (dict(searchRegion={"x": 0, "y": 0, "width": 0, "height": 5}), "searchRegion")):
            _, errors = normalize(doc(**changes))
            self.assertTrue(any(e.startswith(key) for e in errors), (changes, errors))
        self.assertEqual(normalize([1])[1], ["a JSON object is needed"])

    def test_partial_update_keeps_the_rest(self):
        base, _ = normalize(doc(minScore=0.8, mirror=True))
        p, errors = normalize({"maxCount": 3}, partial_base=base)
        self.assertEqual(errors, [])
        self.assertEqual((p["name"], p["minScore"], p["mirror"], p["maxCount"]), ("Square", 0.8, True, 3))

    def test_mask_points_rounded(self):
        p, errors = normalize(doc(mask=[{"mode": "keep", "size": 12, "points": [[1.234, 5.678], [2, 3]]}]))
        self.assertEqual(errors, [])
        self.assertEqual(p["mask"], [{"mode": "keep", "size": 12.0, "points": [[1.2, 5.7], [2.0, 3.0]]}])

    def test_search_params(self):
        p, _ = normalize(doc(angleMin=-30, angleMax=40, mirror=True, minScore=0.6, maxCount=4,
                             scale={"enabled": True, "min": 0.9, "max": 1.1},
                             searchRegion={"x": 10, "y": 20, "width": 300, "height": 200}))
        sp = patterns.search_params(p, 4, max_count=2)
        self.assertEqual((sp.angle_min, sp.angle_max, sp.mirror, sp.min_score, sp.symmetry),
                         (-30.0, 40.0, True, 0.6, 4))
        self.assertEqual((sp.scale_min, sp.scale_max, sp.max_count), (0.9, 1.1, 2))   # the smaller count
        self.assertEqual(sp.region, (10.0, 20.0, 300.0, 200.0))
        off, _ = normalize(doc(scale={"enabled": False, "min": 0.5, "max": 2}))
        sp = patterns.search_params(off, 1)
        self.assertEqual((sp.scale_min, sp.scale_max, sp.max_count), (1.0, 1.0, 10))

    def test_shape_polygon_color(self):
        p, errors = normalize(doc())
        self.assertEqual(errors, [])
        self.assertEqual((p["shape"], p["polygon"], p["color"]), ("rect", [], ""))
        p, errors = normalize(doc(shape="polygon", polygon=[[-10, -10], [10.123, -10], [0, 12]], color="#3DDC84"))
        self.assertEqual(errors, [])
        self.assertEqual((p["polygon"][1], p["color"]), ([10.12, -10.0], "#3ddc84"))
        p, errors = normalize(doc(shape="circle", polygon=[[0, 0], [1, 0], [0, 1]]))
        self.assertEqual((errors, p["polygon"]), ([], []))              # only a polygon keeps its points
        for changes, key in ((dict(shape="hexagon"), "shape"), (dict(shape="polygon", polygon=[[0, 0], [1, 1]]), "polygon"),
                             (dict(shape="polygon", polygon=[[0, 0], [1, "x"], [2, 2]]), "polygon"),
                             (dict(polygon=[[0, 0]] * 65), "polygon"), (dict(color="red"), "color"),
                             (dict(color="#12345"), "color"), (dict(color=None), "color")):
            _, errors = normalize(doc(**changes))
            self.assertTrue(any(e.startswith(key) for e in errors), (changes, errors))

    def test_area_points(self):
        p, _ = normalize(doc())
        self.assertIsNone(patterns.area_points(p))
        p, _ = normalize(doc(shape="circle", rect=dict(SQUARE_RECT, width=100, height=60)))
        pts = patterns.area_points(p)
        self.assertEqual(len(pts), patterns.CIRCLE_POINTS)
        self.assertAlmostEqual(max(u for u, _v in pts), 50.0)
        self.assertAlmostEqual(max(v for _u, v in pts), 30.0, places=1)
        p, _ = normalize(doc(shape="polygon", polygon=[[-10, -10], [10, -10], [0, 12]]))
        self.assertEqual(patterns.area_points(p), [[-10.0, -10.0], [10.0, -10.0], [0.0, 12.0]])

    def test_effective_symmetry(self):
        p, _ = normalize(doc())
        self.assertEqual(patterns.effective_symmetry(p, {"symmetryDetected": 4}), 4)      # automatic
        p, _ = normalize(doc(symmetry=1))
        self.assertEqual(patterns.effective_symmetry(p, {"symmetryDetected": 4}), 1)      # chosen: full 360 deg


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.changes = []
        self.lib = make_library(on_change=self.changes.append)
        self.addCleanup(self.lib.tmp.cleanup)
        self.gray = read_gray(SCENE_A)

    def files(self, pid):
        return sorted(os.listdir(os.path.join(self.lib.folder, str(pid))))

    def test_saved(self):
        self.assertEqual(self.lib.ids(), [1, 2])
        self.assertEqual(self.files(1), ["pattern.json", "teach.jpg", "template.png"])
        self.assertEqual([s["name"] for s in self.lib.summary()], ["Square", "Triangle"])
        self.assertEqual([s["symmetry"] for s in self.lib.summary()], [4, 3])
        self.assertEqual(self.changes[-1], self.lib.summary())            # the Data Layer node follows
        self.assertFalse([n for n in os.listdir(self.lib.folder) if not n.isdigit()], "no .tmp / .old left")
        with open(os.path.join(self.lib.folder, "1", "pattern.json"), encoding="utf-8") as f:
            stored = json.load(f)
        self.assertEqual(stored["teach"]["width"], 658)
        self.assertAlmostEqual(stored["taught"]["ref"][0], 150.0, delta=0.5)
        self.assertAlmostEqual(stored["taught"]["ref"][1], 140.0, delta=0.5)
        listing = self.lib.listing()
        self.assertNotIn("mask", listing[0])
        self.assertEqual((listing[0]["maskStrokes"], listing[0]["symmetryUsed"], listing[0]["error"]), (0, 4, None))

    def test_names_unique_and_ids_reused(self):
        with self.assertRaises(PatternError) as ctx:
            teach(self.lib, self.gray, {"name": "square", "rect": dict(TRIANGLE_RECT)})
        self.assertEqual(ctx.exception.status, 409)
        self.lib.delete(1)
        self.assertEqual(self.lib.ids(), [2])
        self.assertFalse(os.path.exists(os.path.join(self.lib.folder, "1")))
        listing = teach(self.lib, self.gray, {"name": "square", "rect": dict(SQUARE_RECT)})
        self.assertEqual(listing["id"], 1)                                # the free number again
        with self.assertRaises(PatternError) as ctx:
            self.lib.delete(9)
        self.assertEqual(ctx.exception.status, 404)

    def test_resolve(self):
        self.assertEqual(self.lib.resolve("square, 2"), [1, 2])
        self.assertEqual(self.lib.resolve(" TRIANGLE ;square;Square"), [2, 1])
        self.assertEqual(self.lib.resolve(""), [])
        for text in ("3", "Hexagon", "Square, Hexagon"):
            with self.assertRaises(PatternError) as ctx:
                self.lib.resolve(text)
            self.assertEqual(ctx.exception.status, 404)

    def test_update(self):
        _, model = self.lib.model(1)
        listing = self.lib.update(1, {"minScore": 0.8, "name": "Big square"})
        self.assertEqual((listing["minScore"], listing["name"]), (0.8, "Big square"))
        self.assertIs(self.lib.model(1)[1], model, "search parameters only: the model stays")
        self.lib.update(1, {"polarity": "any"})
        self.assertIsNot(self.lib.model(1)[1], model, "a model parameter: built again from template.png")
        self.assertEqual(self.lib.model(1)[1].polarity, "any")
        for changes in ({"rect": dict(SQUARE_RECT, angle=20)}, {"mask": [{"mode": "ignore", "size": 5, "points": [[1, 1]]}]}):
            with self.assertRaises(PatternError):
                self.lib.update(1, changes)                               # geometry: needs the teach image
        with self.assertRaises(PatternError) as ctx:
            self.lib.update(1, {"name": "Triangle"})
        self.assertEqual(ctx.exception.status, 409)
        with self.assertRaises(PatternError):
            self.lib.update(1, {"minScore": 2})

    def test_reteach_keeps_the_number(self):
        listing = teach(self.lib, self.gray, {"name": "Square", "rect": dict(SQUARE_RECT, width=130, height=130)}, pid=1)
        self.assertEqual((listing["id"], listing["rect"]["width"]), (1, 130.0))
        self.assertEqual(self.lib.ids(), [1, 2])

    def test_reload_from_disk(self):
        """A configuration load replaces the folder: the library follows (models kept where nothing changed)."""
        _, square = self.lib.model(1)
        self.assertFalse(self.lib.reload())                               # nothing changed: no re-read
        other = patterns.PatternLibrary(self.lib.folder)
        self.assertEqual(other.ids(), [1, 2])
        self.assertEqual(other.get(2).doc, self.lib.get(2).doc)
        rev = self.lib.revision
        shutil.rmtree(os.path.join(self.lib.folder, "2"))
        self.assertTrue(self.lib.reload())
        self.assertEqual((self.lib.ids(), self.lib.revision), ([1], rev + 1))
        self.assertIs(self.lib.model(1)[1], square)

    def test_broken_pattern_is_left_out(self):
        with open(os.path.join(self.lib.folder, "2", "pattern.json"), "w", encoding="utf-8") as f:
            f.write("{broken")
        with self.assertLogs(patterns.log, "ERROR"):
            self.lib.reload(force=True)
        self.assertEqual(self.lib.ids(), [1])
        self.assertEqual(self.lib.model(1)[0].name, "Square")

    def test_teach_image(self):
        img = self.lib.teach_image(1)
        self.assertEqual(img.shape, self.gray.shape)
        crop = self.lib.get(1).doc["teach"]["crop"]
        x, y = crop["x"], crop["y"]
        self.assertTrue(np.array_equal(img[y:y + 50, x:x + 50], self.gray[y:y + 50, x:x + 50]), "template lossless")

    def test_circle_and_polygon_area(self):
        """Circle / polygon: the rectangle's pixels outside them are ignored (care mask), the area is kept for drawing."""
        rect = patterns.normalize(doc())[0]["rect"]
        box = patterns.crop_box(rect, 658, 492)
        params = normalize(doc(shape="circle"))[0]
        care = patterns.care_mask([], box, (box[3], box[2]), rect, patterns.area_points(params))
        cx, cy = int(round(rect["x"] - box[0])), int(round(rect["y"] - box[1]))
        corner = patterns.matcher.rect_corners(rect["x"] - box[0], rect["y"] - box[1], 116, 116, rect["angle"])[0]
        self.assertEqual(care[cy, cx], 255)                                 # the center counts
        self.assertEqual(care[int(round(corner[1])), int(round(corner[0]))], 0)   # a corner of the rectangle doesn't
        self.assertIsNone(patterns.care_mask([], box, (box[3], box[2]), rect, None))
        full = self.lib.model(1)[1]
        circle = teach(self.lib, self.gray, doc(name="Round", shape="circle", rect=dict(SQUARE_RECT, width=80, height=80)))
        self.assertEqual(len(circle["taught"]["area"]), patterns.CIRCLE_POINTS)
        self.assertNotIn("area", self.lib.get(1).doc["taught"])
        def radii(model):       # distance of the model's edge points from the rectangle's center
            return np.hypot(*(model.levels[0].pts - np.array(model.rect_offset)).T)
        self.assertGreater(radii(full).max(), 45.0)                       # the square's corners (side ~67 px)
        self.assertLess(radii(self.lib.model(circle["id"])[1]).max(), 41.0)   # cut off by the circle (radius 40)
        half = [[-60, -60], [0, -60], [0, 60], [-60, 60]]                    # the left half of the rectangle
        poly = teach(self.lib, self.gray, doc(name="Half", shape="polygon", polygon=half, color="#FF8800"))
        self.assertEqual((poly["shape"], poly["polygon"][1], poly["color"]), ("polygon", [0.0, -60.0], "#ff8800"))
        half_model = self.lib.model(poly["id"])[1]
        self.assertGreater((full.levels[0].pts[:, 0] - full.rect_offset[0]).max(), 30.0)
        self.assertLess((half_model.levels[0].pts[:, 0] - half_model.rect_offset[0]).max(), 1.0)
        with open(os.path.join(self.lib.folder, str(poly["id"]), "pattern.json"), encoding="utf-8") as f:
            stored = json.load(f)
        self.assertEqual((stored["shape"], len(stored["polygon"]), len(stored["taught"]["area"])), ("polygon", 4, 4))
        for changes in ({"shape": "circle"}, {"polygon": [[0, 0], [5, 0], [0, 5]]}):
            with self.assertRaises(PatternError):
                self.lib.update(poly["id"], changes)                      # geometry: needs the teach image

    def test_color_is_no_model_change(self):
        _, model = self.lib.model(1)
        listing = self.lib.update(1, {"color": "#FF0000"})
        self.assertEqual(listing["color"], "#ff0000")
        self.assertIs(self.lib.model(1)[1], model)

    def test_export_import(self):
        self.lib.update(2, {"color": "#00aaff", "minScore": 0.8})
        doc_ = json.loads(json.dumps(self.lib.export_doc(app_version="1.2.3")))     # through JSON like a file
        self.assertEqual((doc_["format"], doc_["formatVersion"], doc_["appVersion"]), (patterns.EXPORT_FORMAT, 1, "1.2.3"))
        self.assertEqual([it["pattern"]["name"] for it in doc_["patterns"]], ["Square", "Triangle"])
        self.assertEqual(sorted(doc_["patterns"][0]["files"]), ["teach.jpg", "template.png"])
        self.assertEqual([it["pattern"]["name"] for it in self.lib.export_doc([2])["patterns"]], ["Triangle"])
        with self.assertRaises(PatternError) as ctx:
            self.lib.export_doc([7])
        self.assertEqual(ctx.exception.status, 404)
        # into an empty library: the numbers of the file, the same models
        other = make_library(patterns=())
        self.addCleanup(other.tmp.cleanup)
        done = other.import_doc(doc_)
        self.assertEqual(done, [{"id": 1, "name": "Square", "replaced": False, "from": 1},
                                {"id": 2, "name": "Triangle", "replaced": False, "from": 2}])
        self.assertEqual((other.get(2).doc["color"], other.get(2).doc["minScore"]), ("#00aaff", 0.8))
        self.assertEqual(other.get(2).doc["taught"]["ref"], self.lib.get(2).doc["taught"]["ref"])
        self.assertEqual(other.model(1)[1].levels[0].pts.shape, self.lib.model(1)[1].levels[0].pts.shape)
        self.assertTrue(other.get(1).doc["teach"]["source"].startswith("imported"))
        img = other.teach_image(1)
        self.assertEqual(img.shape, self.gray.shape)
        # again: same names are replaced (number kept); a new name whose number is taken gets the next free one
        doc_["patterns"][1]["pattern"]["name"] = "Triangle 2"
        doc_["patterns"][0]["pattern"]["minScore"] = 0.9
        done = other.import_doc(doc_)
        self.assertEqual([(d["id"], d["name"], d["replaced"]) for d in done], [(1, "Square", True), (3, "Triangle 2", False)])
        self.assertEqual((other.ids(), other.get(1).doc["minScore"]), ([1, 2, 3], 0.9))
        self.assertFalse([n for n in os.listdir(other.folder) if not n.isdigit()], "no .tmp / .old left")

    def test_import_rejected(self):
        good = json.loads(json.dumps(self.lib.export_doc()))
        bad_png = json.loads(json.dumps(good))
        bad_png["patterns"][1]["files"]["template.png"] = "aGVsbG8="           # "hello": not an image
        twice = json.loads(json.dumps(good))
        twice["patterns"][1]["pattern"]["name"] = "SQUARE"
        no_crop = json.loads(json.dumps(good))
        del no_crop["patterns"][0]["pattern"]["teach"]
        bad_param = json.loads(json.dumps(good))
        bad_param["patterns"][0]["pattern"]["minScore"] = 7
        cases = [({"format": "other"}, "not a pattern file"), (dict(good, formatVersion=99), "newer"),
                 (dict(good, patterns=[]), "no patterns"), (bad_png, "not an image"), (twice, "twice"),
                 (no_crop, "teach.crop"), (bad_param, "minScore"), ([], "not a pattern file")]
        other = make_library(patterns=())
        self.addCleanup(other.tmp.cleanup)
        for data, text in cases:
            with self.assertRaises(PatternError) as ctx:
                other.import_doc(data)
            self.assertIn(text, str(ctx.exception))
            self.assertEqual(other.ids(), [], "nothing written when one pattern of the file is wrong")
        with mock.patch.object(patterns, "MAX_PATTERNS", 3):
            other.import_doc(good)
            renamed = json.loads(json.dumps(good))
            for i, it in enumerate(renamed["patterns"]):
                it["pattern"]["name"] = "Copy {}".format(i)
            with self.assertRaises(PatternError) as ctx:
                other.import_doc(renamed)
            self.assertEqual(ctx.exception.status, 409)

    def test_write_failure_leaves_the_old_pattern(self):
        before = self.lib.get(1).doc
        with mock.patch.object(patterns.os, "replace", side_effect=OSError(28, "No space left on device")), \
                mock.patch.object(patterns.os, "rename", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(PatternError):
                self.lib.update(1, {"minScore": 0.9})
        self.lib.reload(force=True)
        self.assertEqual(self.lib.get(1).doc["minScore"], before["minScore"])
        self.assertFalse([n for n in os.listdir(self.lib.folder) if not n.isdigit()], "no .tmp / .old left")


@unittest.skipUnless(HAVE_IMAGING, "OpenCV/numpy not available (README: Local development)")
class TeachImagesTest(unittest.TestCase):
    def test_slots_and_errors(self):
        t = patterns.TeachImages()
        gray = np.zeros((40, 60), np.uint8)
        first = t.add(gray, source="camera")
        self.assertEqual((first["width"], first["height"], first["source"]), (60, 40, "camera"))
        self.assertIs(t.get(first["teachId"])["gray"], gray)
        self.assertEqual(t.jpeg(first["teachId"])[:2], b"\xff\xd8")
        for _ in range(patterns.TEACH_SLOTS):
            t.add(gray)
        with self.assertRaises(PatternError) as ctx:
            t.get(first["teachId"])                                        # the oldest is gone
        self.assertEqual(ctx.exception.status, 410)
        with self.assertRaises(PatternError) as ctx:
            t.get("")
        self.assertIn("teachId missing", str(ctx.exception))
        newest = t.add(gray)["teachId"]
        with mock.patch.object(patterns.time, "monotonic", return_value=patterns.time.monotonic() + 2 * 3600):
            with self.assertRaises(PatternError):
                t.get(newest)                                              # older than the time limit


if __name__ == "__main__":
    unittest.main()
