"""Shared test helpers: a settings store in a temp folder, a pure-Python camera, a taught pattern library."""

import importlib
import json
import os
import tempfile
import threading
import time

from app import config
from app.camera import CameraError
from app.settings_rules import RULES, validate_settings
from app.settings_store import SettingsStore

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS_FILE = os.path.join(HERE, "..", "defaults", "settings.json")
DATA = os.path.join(HERE, "data")
SCENE_A = os.path.join(DATA, "scene-a.png")
SCENE_B = os.path.join(DATA, "scene-b.png")
# tests/data/README.md: what the scenes hold (reference points of the taught patterns, angles clockwise)
SQUARE_RECT = {"x": 150, "y": 140, "width": 120, "height": 120, "angle": 10}       # in scene-a.png
TRIANGLE_RECT = {"x": 420, "y": 160, "width": 140, "height": 140, "angle": -20}    # in scene-a.png
SCENE_B_SQUARES = [(150.0, 140.0, 22.0), (480.0, 300.0, -33.0)]
PARTS = os.path.join(DATA, "camera-x7-parts.png")
# the parts in camera-x7-parts.png: x, y, width, height, angle of a rectangle around each. 1-3: the same USB stick type
# (3 lies on its other side), 4-7: the same battery type, turned about its length (the label looks different)
PART_BOXES = {1: (319, 54, 184, 74, 9.5), 2: (316, 296, 184, 74, -20.5), 3: (527, 223, 184, 74, -71),
              4: (163, 214, 134, 42, 21), 5: (294, 181, 134, 42, 38.5), 6: (460, 100, 134, 42, -35),
              7: (185, 391, 134, 42, 42)}
STICKS, BATTERIES = (1, 2, 3), (4, 5, 6, 7)


def part_rect(i):
    return dict(zip(("x", "y", "width", "height", "angle"), PART_BOXES[i]))


def parts_doc(groups, **params):
    """Pattern parameters with an example per part: groups = per view its parts, e.g. ((1, 2), (3,))."""
    listed = [{"view": v, "rect": part_rect(i)} for v, group in enumerate(groups, 1) for i in group]
    return dict({"name": "Part", "rect": listed[0]["rect"], "examples": listed[1:],
                 "views": [{"name": ""} for _ in groups]}, **params)


def which_part(x, y):
    """The part of camera-x7-parts.png at a point, None = no part there."""
    i = min(PART_BOXES, key=lambda k: (PART_BOXES[k][0] - x) ** 2 + (PART_BOXES[k][1] - y) ** 2)
    return i if (PART_BOXES[i][0] - x) ** 2 + (PART_BOXES[i][1] - y) ** 2 < 25 ** 2 else None


SCENE_B_TRIANGLE = (180.0, 330.0, -45.0)            # turned 75 deg from the taught one: -45 within the 3-fold range


def have(*modules):
    """True if all modules import (OpenCV/numpy/gi come from .dev/ - tests/__init__.py)."""
    try:
        for m in modules:
            importlib.import_module(m)
        return True
    except Exception:  # noqa: BLE001 - ImportError or a broken native library
        return False


HAVE_IMAGING = have("numpy", "cv2")


def aravis_available():
    try:
        from app.camera import load_aravis
        load_aravis()
        return True
    except Exception:  # noqa: BLE001
        return False


def load_defaults():
    with open(DEFAULTS_FILE, encoding="utf-8") as f:
        return json.load(f)


def make_store(changes=None):
    """SettingsStore with app data in a temp folder; changes are applied over the defaults."""
    tmp = tempfile.TemporaryDirectory()
    active = os.path.join(tmp.name, "activeConfiguration")
    os.makedirs(active)
    store = SettingsStore(os.path.join(active, config.SNAP_NAME, "settings.json"), DEFAULTS_FILE, active,
                          RULES, validator=validate_settings)
    store.load_from_disk(create_if_missing=True)
    if changes:
        patch(store, changes)
    store.tmp = tmp            # keep the folder alive as long as the store
    return store


def merge(base, changes):
    out = dict(base)
    for k, v in changes.items():
        out[k] = merge(base.get(k, {}), v) if isinstance(v, dict) else v
    return out


def patch(store, changes):
    """Change some settings (store.update replaces ALL settings: gotchas #89)."""
    store.update(merge(store.get(), changes))


def read_gray(path):
    from app import imaging
    cv2, _ = imaging.cv()
    return cv2.imread(path, cv2.IMREAD_GRAYSCALE)


def make_library(patterns=("Square", "Triangle"), on_change=None):
    """PatternLibrary in a temp folder with patterns taught from scene-a.png (Square = 1, Triangle = 2)."""
    from app.patterns import PatternLibrary
    tmp = tempfile.TemporaryDirectory()
    lib = PatternLibrary(os.path.join(tmp.name, "patterns"), on_change=on_change)
    lib.tmp = tmp
    gray = read_gray(SCENE_A)
    rects = {"Square": SQUARE_RECT, "Triangle": TRIANGLE_RECT}
    for name in patterns:
        teach(lib, gray, {"name": name, "rect": dict(rects[name])})
    return lib


def teach(lib, gray, doc, pid=None):
    """Like POST /patterns: normalize the parameters, then save (build the model)."""
    from app.patterns import normalize
    params, errors = normalize(doc)
    assert not errors, errors
    return lib.save(gray, params, pid=pid, source="file")


class FakeCamera:
    """Stands in for app.camera.Camera: frames from the simulator (or a fixed image), scripted errors."""

    fail_open = None           # error text -> open() raises CameraError
    grab_errors = []           # texts (or CameraErrors) popped by grab() before it returns frames again
    frame = None               # imaging.Frame returned by every grab (else simulator / blank image)
    packet_stats = {}          # added to stats(): resentPackets, missingPackets
    gate = None                # threading.Event: grab() waits for it (a slow camera)
    grab_s = 0.0               # how long every grab() takes, also a failing one
    instances = []
    opened = 0
    grabs = 0

    def __init__(self, cam_settings, simulator=None, sim_settings=None, region=None):
        self.settings = dict(cam_settings)
        self.region = region
        self.simulated = cam_settings["source"] == "simulated"
        self.simulator = simulator
        self.sim_settings = sim_settings or {"source": "generated", "width": 658, "height": 492, "shapes": 4,
                                             "motion": "fixed"}
        self.control_lost = threading.Event()
        self.last_expected = []
        self.info = {}
        self.exposure_applied = 0
        self.closed = False
        FakeCamera.instances.append(self)

    @classmethod
    def reset(cls):
        cls.fail_open = None
        cls.grab_errors = []
        cls.frame = None
        cls.packet_stats = {}
        cls.gate = None
        cls.grab_s = 0.0
        cls.instances = []
        cls.opened = 0
        cls.grabs = 0

    def open(self):
        if FakeCamera.fail_open:
            raise CameraError(FakeCamera.fail_open)
        FakeCamera.opened += 1
        self.info = {"vendor": "Test", "model": "Fake", "address": "192.0.2.5", "simulated": self.simulated,
                     "width": 658, "height": 492, "pixelFormat": "Mono8"}
        return self.info

    def close(self):
        self.closed = True

    def apply_exposure(self, s):
        self.exposure_applied += 1

    def stats(self):
        return dict(FakeCamera.packet_stats, completed=0)

    def grab(self, timeout_ms):
        if FakeCamera.gate is not None:
            FakeCamera.gate.wait(10)
        FakeCamera.grabs += 1
        time.sleep(FakeCamera.grab_s)
        if FakeCamera.grab_errors:
            error = FakeCamera.grab_errors.pop(0)
            raise error if isinstance(error, CameraError) else CameraError(error)
        from app import imaging
        if FakeCamera.frame is not None:
            return imaging.Frame(FakeCamera.frame.data, FakeCamera.frame.pixel_format, frame_id=FakeCamera.grabs)
        if self.simulator is not None:
            scene = self.simulator.next_scene(self.sim_settings, FakeCamera.grabs)
            self.last_expected = scene.expected
            return scene.frame
        _, np = imaging.cv()
        return imaging.Frame(np.full((120, 160), 128, np.uint8), "Mono8", frame_id=FakeCamera.grabs)


def scene_b_frame():
    from app import imaging
    return imaging.Frame(read_gray(SCENE_B), "Mono8")
