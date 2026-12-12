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
