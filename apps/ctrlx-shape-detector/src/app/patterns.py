"""The pattern library: the taught patterns, in the app data (saved and loaded with ctrlX configurations).

    <app data>/patterns/<id>/pattern.json   name, method, teach geometry, search parameters (normalize() below)
                            /template.png   the part of the teach image around the teach rectangle (lossless,
                                            matcher.CROP_MARGIN around it): the model is built from it
                            /teach.jpg      the whole teach image (shown when editing; re-teaching pastes template.png
                                            back into it, so the pattern's own pixels stay lossless)
                            /template-<n>.png, teach-<n>.jpg   the same of further examples (n = 2, 3, ...)

A pattern has one or more examples (one drawn area each) in one or more views (views.py). The first example is the
pattern's own geometry (rect, shape, polygon, mask, ref + template.png + teach.jpg) and belongs to view 1, exactly as
in a pattern with one example - so versions before 0.5.0 still read the file and use that example. "examples" lists the
others with their view; examples from the same picture share its teach-<n>.jpg (teach.examples[].image).

Pattern ids are numbers 1..MAX_ID (the Data Layer reports them in result/pattern-id, settings detection.patterns lists
them). Files are written only when a user saves or deletes a pattern - never cyclically (flash). A folder is written
as <id>.tmp first and then renamed, so a configuration never holds half a pattern.

Models (matcher.Model) are built from template.png + pattern.json when first needed and kept in RAM; reload() (called
after a configuration load and every few seconds with stat() only) notices changed folders.

Teach images (TeachImages): the images a user teaches from - from the camera, an upload or a result - held in RAM
for a while under a token; nothing of them is written until a pattern is saved.

The area of a pattern: the teach rectangle ("rect"), or a circle (the ellipse inside the rectangle) or a polygon
(points in the rectangle's frame: relative to its center, x along its angle) inside it - everything of the rectangle
outside the circle or polygon is ignored, like a brush stroke "ignore" (care_mask()).

Export / import (export_doc(), PatternLibrary.import_doc()): one JSON file with every pattern's pattern.json and its
template.png and teach.jpg as base64 - the patterns of one controller on another, or a backup outside the
configurations.
"""

import base64

import copy
import datetime
import hashlib
import json
import logging
import math
import os
import re
import shutil
import threading
import time

from app import imaging, matcher, views

log = logging.getLogger("patterns")

MAX_ID = 9999
MAX_PATTERNS = 100
FORMAT_VERSION = 1
NAME_RE = re.compile(r"[^,;\x00-\x1f]{1,64}")
MAX_STROKES = 400
MAX_STROKE_POINTS = 20000          # all strokes together
OUTLINE_POINTS = 160               # pattern-frame points kept in pattern.json for drawing found objects
TEACH_JPEG_QUALITY = 92
TEACH_SLOTS = 16                   # teach images in RAM, at most ...
TEACH_BYTES = 64_000_000           # ... this much together (the newest TEACH_KEEP always)
TEACH_KEEP = 4
TEACH_TTL_S = 3600.0
MIN_RECT = 8.0
MAX_EXAMPLES = 16                  # of all views together
MAX_VIEWS = 6
VIEW_NAME_RE = re.compile(r"[^,;\x00-\x1f]{0,32}")
SHAPES = ("rect", "circle", "polygon")
MAX_POLYGON = 64
CIRCLE_POINTS = 72                 # the circle as a polygon (mask, outline for drawing)
TEMPLATE_RE = re.compile(r"template(-\d+)?\.png")
FILE_RE = re.compile(r"(template(-\d+)?\.png|teach(-\d+)?\.jpg)")
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
EXPORT_FORMAT = "ctrlx-shape-detector.patterns"
EXPORT_VERSION = 2                 # 1: only patterns with one example (still written as 1, for older versions)

# The pattern parameters, their defaults and limits (normalize()). Geometry is in teach-image pixels.
DEFAULTS = {
    "name": "",
    "method": matcher.EDGE,
    "rect": None,                      # {"x", "y", "width", "height", "angle"}: center, size, angle (deg, CW)
    "shape": "rect",                   # the area inside rect: rect, circle (ellipse inside it), polygon
    "polygon": [],                     # shape polygon: [[u, v], ...] in the rect frame (center 0, 0; along its angle)
    "color": "",                       # "#rrggbb" for drawing found objects; "" = by number (the UI's palette)
    "mask": [],                        # brush strokes: {"mode": "ignore"|"keep", "size": px, "points": [[x, y], ...]}
    "searchRegion": None,              # {"x", "y", "width", "height"}: where the reference point may be; None = all
    "contrast": 0.0,                   # edge threshold (gray levels per pixel), 0 = automatic
    "polarity": matcher.SAME,          # same: dark/bright as taught; any: also inverted
    "angleMin": -180.0,
    "angleMax": 180.0,
    "mirror": False,
    "scale": {"enabled": False, "min": 0.8, "max": 1.2},
    "minScore": 0.7,
    "maxCount": 10,
    "symmetry": -1,                    # -1 automatic (taught), 0 round, 1 none, 2..8 n-fold
    "ref": None,                       # [x, y] in the teach image: the reference point set by hand; None = automatic
    "examples": [],                    # further examples: {"view": 1.., "rect", "shape", "polygon", "mask", "ref"}
    "views": [{"name": "", "align": views.AUTO}],    # per view its name and how it is lined up with view 1 (views.py)
    "agreement": views.BEST,           # which edges the examples of a view keep: auto, most, all (views.py)
}
MODEL_KEYS = ("method", "rect", "mask", "contrast", "polarity", "shape", "polygon", "ref", "examples", "views", "agreement")
GEOMETRY_KEYS = ("rect", "mask", "shape", "polygon", "ref", "examples")
EXAMPLE_KEYS = ("rect", "shape", "polygon", "mask", "ref")
SYMMETRY_CHOICES = (-1, 0, 1, 2, 3, 4, 5, 6, 8)


class PatternError(Exception):
    """A pattern that can't be saved or used: status = HTTP status for the web API."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _num(value, name, lo, hi, errors):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        errors.append("{}: a number is needed".format(name))
        return None
    if not lo <= value <= hi:
        errors.append("{}: {} .. {}".format(name, lo, hi))
        return None
    return float(value)


def _box(value, name, errors, keys=("x", "y", "width", "height"), extra=()):
    if not isinstance(value, dict):
        errors.append("{}: an object with {} is needed".format(name, ", ".join(keys + extra)))
        return None
    out = {}
    for k in keys:
        lo, hi = (-1e5, 1e5) if k in ("x", "y") else (0.0, 1e5)
        out[k] = _num(value.get(k), "{}.{}".format(name, k), lo, hi, errors)
    for k in extra:
        out[k] = _num(value.get(k, 0.0), "{}.{}".format(name, k), -360.0, 360.0, errors)
    return None if None in out.values() else out


def normalize(doc, partial_base=None):
    """Check pattern parameters (from the web API or a pattern.json) -> (clean dict, [errors]).
    partial_base: the stored pattern for an update that sends only some fields."""
    errors = []
    if not isinstance(doc, dict):
        return None, ["a JSON object is needed"]
    base = copy.deepcopy(partial_base if partial_base is not None else DEFAULTS)
    out = {}
    for key, default in DEFAULTS.items():
        out[key] = copy.deepcopy(doc[key]) if key in doc else base.get(key, copy.deepcopy(default))
    name = out["name"].strip() if isinstance(out["name"], str) else None
    if not name or not NAME_RE.fullmatch(name) or name.isdigit():
        errors.append("name: 1 to 64 characters, no comma or semicolon, not only digits")
    out["name"] = name
    if out["method"] not in matcher.METHODS:
        errors.append("method: one of {}".format(", ".join(matcher.METHODS)))
    if out["polarity"] not in (matcher.SAME, matcher.ANY):
        errors.append("polarity: same or any")
    _geometry(out, "", errors)
    _examples(out, errors)
    if out["agreement"] not in views.AGREEMENTS:
        errors.append("agreement: one of {}".format(", ".join(views.AGREEMENTS)))
    if out["searchRegion"] is not None:
        region = _box(out["searchRegion"], "searchRegion", errors)
        if region and (region["width"] < 1 or region["height"] < 1):
            errors.append("searchRegion: at least 1 x 1 pixels")
        out["searchRegion"] = region
    if not isinstance(out["color"], str) or (out["color"] and not COLOR_RE.fullmatch(out["color"])):
        errors.append("color: \"#rrggbb\" or \"\" (automatic)")
    else:
        out["color"] = out["color"].lower()
    out["contrast"] = _num(out["contrast"], "contrast", 0.0, 255.0, errors)
    lo = _num(out["angleMin"], "angleMin", -360.0, 360.0, errors)
    hi = _num(out["angleMax"], "angleMax", -360.0, 360.0, errors)
    if lo is not None and hi is not None and not 0.0 <= hi - lo <= 360.0:
        errors.append("angleMax: from angleMin to angleMin + 360")
    out["angleMin"], out["angleMax"] = lo, hi
    if not isinstance(out["mirror"], bool):
        errors.append("mirror: true or false")
    scale = out["scale"]
    if not isinstance(scale, dict) or not isinstance(scale.get("enabled"), bool):
        errors.append("scale: {\"enabled\": true|false, \"min\", \"max\"}")
    else:
        smin = _num(scale.get("min", 1.0), "scale.min", 0.2, 1.0, errors)
        smax = _num(scale.get("max", 1.0), "scale.max", 1.0, 5.0, errors)
        out["scale"] = {"enabled": scale["enabled"], "min": smin, "max": smax}
    out["minScore"] = _num(out["minScore"], "minScore", 0.1, 1.0, errors)
    count = out["maxCount"]
    if isinstance(count, bool) or not isinstance(count, (int, float)) or count != int(count) or not 1 <= count <= 100:
        errors.append("maxCount: 1 .. 100")
    else:
        out["maxCount"] = int(count)
    if out["symmetry"] not in SYMMETRY_CHOICES or isinstance(out["symmetry"], bool):
        errors.append("symmetry: -1 (automatic), 0 (round), 1 (none) or 2..8")
    return out, errors


def _geometry(out, where, errors):
    """Check one example's drawing in place: rect, shape, polygon, mask, ref. where: "" or "examples[1]."."""
    if out["rect"] is None:
        errors.append(where + "rect: draw the pattern rectangle")
    else:
        rect = _box(out["rect"], where + "rect", errors, extra=("angle",))
        if rect and (rect["width"] < MIN_RECT or rect["height"] < MIN_RECT):
            errors.append("{1}rect: at least {0:.0f} x {0:.0f} pixels".format(MIN_RECT, where))
        out["rect"] = rect
    out["mask"] = _strokes(out["mask"], errors, where)
    if out["shape"] not in SHAPES:
        errors.append("{}shape: one of {}".format(where, ", ".join(SHAPES)))
    out["polygon"] = _polygon(out["polygon"], errors, where)
    if out["shape"] == "polygon" and len(out["polygon"]) < 3:
        errors.append(where + "polygon: at least 3 points")
    if out["shape"] != "polygon":
        out["polygon"] = []
    ref = out["ref"]
    if ref is not None:
        if not isinstance(ref, (list, tuple)) or len(ref) != 2:
            errors.append(where + "ref: [x, y] or null")
        else:
            out["ref"] = [_num(v, where + "ref", -1e5, 1e5, errors) for v in ref]


def _examples(out, errors):
    """Check the further examples and the views in place."""
    listed = out["views"]
    if not isinstance(listed, list) or not 1 <= len(listed) <= MAX_VIEWS:
        errors.append("views: a list of 1 to {} views".format(MAX_VIEWS))
        listed = [{}]
    clean = []
    for i, v in enumerate(listed):
        name = v.get("name", "") if isinstance(v, dict) else None
        align = v.get("align", views.AUTO) if isinstance(v, dict) else None
        if not isinstance(name, str) or not VIEW_NAME_RE.fullmatch(name.strip()):
            errors.append("views[{}].name: at most 32 characters, no comma or semicolon".format(i))
            name = ""
        if align not in views.ALIGNS:
            errors.append("views[{}].align: one of {}".format(i, ", ".join(views.ALIGNS)))
        clean.append({"name": name.strip(), "align": align})
    out["views"] = clean
    if not isinstance(out["examples"], list) or len(out["examples"]) >= MAX_EXAMPLES:
        errors.append("examples: a list, at most {} examples with the first one".format(MAX_EXAMPLES))
        out["examples"] = []
    examples = []
    for i, e in enumerate(out["examples"]):
        where = "examples[{}].".format(i)
        if not isinstance(e, dict):
            errors.append(where[:-1] + ": an object is needed")
            continue
        ex = {k: copy.deepcopy(e.get(k, DEFAULTS[k])) for k in EXAMPLE_KEYS}
        _geometry(ex, where, errors)
        view = e.get("view", 1)
        if isinstance(view, bool) or not isinstance(view, int) or not 1 <= view <= len(clean):
            errors.append("{}view: 1 .. {}".format(where, len(clean)))
            view = 1
        ex["view"] = view
        examples.append(ex)
    out["examples"] = examples
    empty = set(range(2, len(clean) + 1)) - {e["view"] for e in examples}
    if empty:
        errors.append("views: view {} has no example".format(min(empty)))


def example_list(params):
    """All examples of a pattern: the first one (the pattern's own geometry, view 1) and the others."""
    return [dict({k: params[k] for k in EXAMPLE_KEYS}, view=1)] + list(params["examples"])


def view_label(params, number):
    """The name of a view for results: its own or "View 2"; "" for a pattern with one view."""
    listed = params.get("views") or []
    if len(listed) < 2 or not 1 <= number <= len(listed):
        return ""
    return listed[number - 1]["name"] or "View {}".format(number)


def _strokes(value, errors, prefix=""):
    if not isinstance(value, list) or len(value) > MAX_STROKES:
        errors.append(prefix + "mask: a list of at most {} strokes".format(MAX_STROKES))
        return []
    out, total = [], 0
    for i, s in enumerate(value):
        where = "{}mask[{}]".format(prefix, i)
        if not isinstance(s, dict) or s.get("mode") not in ("ignore", "keep") or not isinstance(s.get("points"), list):
            errors.append(where + ": {\"mode\": \"ignore\"|\"keep\", \"size\", \"points\": [[x, y], ...]}")
            continue
        size = _num(s.get("size"), where + ".size", 1.0, 2000.0, errors)
        pts = []
        for p in s["points"]:
            if (not isinstance(p, (list, tuple)) or len(p) != 2
                    or any(isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c) or abs(c) > 1e5
                           for c in p)):
                errors.append(where + ": points are [x, y] numbers")
                break
            pts.append([round(float(p[0]), 1), round(float(p[1]), 1)])
        total += len(pts)
        if size is not None and pts:
            out.append({"mode": s["mode"], "size": size, "points": pts})
    if total > MAX_STROKE_POINTS:
        errors.append(prefix + "mask: at most {} points in all strokes".format(MAX_STROKE_POINTS))
    return out


def _polygon(value, errors, where=""):
    if not isinstance(value, list) or len(value) > MAX_POLYGON:
        errors.append(where + "polygon: a list of at most {} points".format(MAX_POLYGON))
        return []
    pts = []
    for p in value:
        if (not isinstance(p, (list, tuple)) or len(p) != 2
                or any(isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c) or abs(c) > 1e5
                       for c in p)):
            errors.append(where + "polygon: points are [u, v] numbers")
            return []
        pts.append([round(float(p[0]), 2), round(float(p[1]), 2)])
    return pts


def area_points(params):
    """The pattern's area as a polygon in the rect frame (center 0, 0), or None for the plain rectangle."""
    rect = params.get("rect")
    shape = params.get("shape", "rect")
    if not rect or shape == "rect":
        return None
    if shape == "circle":
        a, b = rect["width"] / 2.0, rect["height"] / 2.0
        return [[a * math.cos(t), b * math.sin(t)]
                for t in (2 * math.pi * i / CIRCLE_POINTS for i in range(CIRCLE_POINTS))]
    return [list(p) for p in params.get("polygon") or []] or None


def crop_box(rect, width, height, margin=matcher.CROP_MARGIN):
    """The part of the teach image kept with a pattern: the rotated rectangle's bounding box plus margin, in the image."""
    corners = matcher.rect_corners(rect["x"], rect["y"], rect["width"], rect["height"], rect["angle"])
    x0 = max(0, int(math.floor(min(c[0] for c in corners) - margin)))
    y0 = max(0, int(math.floor(min(c[1] for c in corners) - margin)))
    x1 = min(width, int(math.ceil(max(c[0] for c in corners) + margin)) + 1)
    y1 = min(height, int(math.ceil(max(c[1] for c in corners) + margin)) + 1)
    if x1 - x0 < MIN_RECT or y1 - y0 < MIN_RECT:
        raise PatternError("the pattern rectangle is outside the image")
    return x0, y0, x1 - x0, y1 - y0


def care_mask(strokes, box, shape, rect=None, area=None):
    """The brush strokes (teach-image pixels) and the pattern's area (area_points(), rect frame of `rect`) -> uint8
    mask of the crop at `box` (0 = ignore), or None if everything counts."""
    if not strokes and not area:
        return None
    cv2, np = matcher._cv()
    mask = np.full(shape, 255, np.uint8)
    ox, oy = box[0], box[1]
    for s in strokes:
        pts = np.array([[(x - ox) * 16, (y - oy) * 16] for x, y in s["points"]], np.int32).reshape(-1, 1, 2)
        color = 0 if s["mode"] == "ignore" else 255
        thick = max(1, int(round(s["size"])))
        if len(pts) == 1:
            cv2.circle(mask, tuple(int(v) for v in pts[0, 0]), int(round(s["size"] * 8)), color, -1, cv2.LINE_8, 4)
        else:
            cv2.polylines(mask, [pts], False, color, thick, cv2.LINE_8, 4)
    if area:
        a = math.radians(rect["angle"])
        c, s_ = math.cos(a), math.sin(a)
        poly = np.array([[(rect["x"] + c * u - s_ * v - ox) * 16, (rect["y"] + s_ * u + c * v - oy) * 16]
                         for u, v in area], np.int32).reshape(-1, 1, 2)
        inside = np.zeros(shape, np.uint8)
        cv2.fillPoly(inside, [poly], 255, cv2.LINE_8, 4)
        mask = cv2.bitwise_and(mask, inside)
    return mask


def crop_of(gray, example):
    """The part of a teach image kept with an example -> (crop, box)."""
    h, w = gray.shape[:2]
    box = crop_box(example["rect"], w, h)
    x, y, bw, bh = box
    return gray[y:y + bh, x:x + bw], box


def teach(crops, params):
    """The pattern ready to search from its examples' [(crop, box)] (order of example_list()) -> views.Taught.
    PatternError."""
    groups = [[] for _ in params["views"]]
    for ex, (crop, box) in zip(example_list(params), crops):
        r, ref = ex["rect"], ex["ref"]
        groups[ex["view"] - 1].append(views.Example(
            crop, (r["x"] - box[0], r["y"] - box[1], r["width"], r["height"], r["angle"]),
            care_mask(ex["mask"], box, crop.shape, r, area_points(ex)),
            (ref[0] - box[0], ref[1] - box[1]) if ref else None))
    try:
        return views.teach(groups, method=params["method"], contrast=params["contrast"] or None,
                           polarity=params["polarity"], agreement=params["agreement"],
                           aligns=[v["align"] for v in params["views"]], names=[v["name"] for v in params["views"]])
    except ValueError as exc:
        raise PatternError(str(exc))


def build(gray, params):
    """Teach a pattern with one example: its model from the full teach image -> (model, crop, box). PatternError."""
    crop, box = crop_of(gray, params)
    return teach([(crop, box)], params).views[0].model, crop, box


def view_indices(params):
    """Per view the indices of its examples in example_list()."""
    out = [[] for _ in params["views"]]
    for i, ex in enumerate(example_list(params)):
        out[ex["view"] - 1].append(i)
    return out


def taught_info(model, box, params=None, view=None):
    """What pattern.json keeps about a built model (shown in the UI, outline for drawing found objects; area: the circle
    or polygon, drawn instead of the box). view: the views.View of the model; its points are then in the frame of the
    reported point and direction. box: of the example the model is taken from; params: that example's drawing."""
    np = matcher._cv()[1]
    to_report = view.to_report if view is not None else lambda pts: np.asarray(pts, np.float64).reshape(-1, 2)
    ref = (box[0] + model.ref_in_crop[0], box[1] + model.ref_in_crop[1])
    if view is not None and not view.plain:
        x, y, angle = view.reported_pose(ref[0], ref[1], model.rect_angle)
        ref = (x, y)
    outline = model.outline
    if outline is not None and len(outline) > OUTLINE_POINTS:
        outline = outline[np.linspace(0, len(outline) - 1, OUTLINE_POINTS).astype(int)]
    info = model.summary()
    if view is not None and not view.plain:
        info["rectAngle"] = round(angle, 3)
    info.update(
        ref=[round(ref[0], 3), round(ref[1], 3)],
        box=[[round(float(a), 2), round(float(b), 2)] for a, b in to_report(model.rect_frame_corners())],
        outline=[[round(float(a), 1), round(float(b), 1)]
                 for a, b in (to_report(outline) if outline is not None and len(outline) else [])],
    )
    area = area_points(params) if params else None
    if area:
        cx, cy = model.rect_offset
        info["area"] = [[round(float(u), 2), round(float(v), 2)]
                        for u, v in to_report([[cx + u, cy + v] for u, v in area])]
    return info


def taught_doc(taught, boxes, params):
    """taught_info() of a whole pattern: view 1's, with symmetryDetected of all views together, plus - for a pattern with
    several examples or views - "views": [the same per view, name, master, scores, linked]."""
    examples = example_list(params)
    infos = []
    for number, (view, members) in enumerate(zip(taught.views, view_indices(params)), 1):
        master = members[view.master]
        info = taught_info(view.model, boxes[master], examples[master], view)
        info["warnings"] = list(view.warnings)
        info.update(name=view_label(params, number), master=master + 1, linked=view.linked,
                    examples=[{"example": i + 1, "score": s if p is not None else None}
                              for i, s, p in zip(members, view.scores, view.poses)])
        infos.append(info)
    if len(examples) == 1:
        return {k: v for k, v in infos[0].items() if k not in ("name", "master", "linked", "examples")}
    doc = copy.deepcopy({k: v for k, v in infos[0].items() if k not in ("name", "master", "linked", "examples")})
    doc["symmetryDetected"] = taught.symmetry_auto
    doc["warnings"] = [("{}: {}".format(i["name"], w) if i["name"] else w) for i in infos for w in i["warnings"]]
    doc["views"] = infos
    return doc


def effective_symmetry(params, model_or_info):
    if params["symmetry"] != -1:
        return params["symmetry"]
    if isinstance(model_or_info, dict):
        return model_or_info.get("symmetryDetected", 1)
    return model_or_info.symmetry_auto


def search_params(params, symmetry, max_count=None):
    sc = params["scale"]
    region = params["searchRegion"]
    return matcher.SearchParams(
        angle_min=params["angleMin"], angle_max=params["angleMax"],
        scale_min=sc["min"] if sc["enabled"] else 1.0, scale_max=sc["max"] if sc["enabled"] else 1.0,
        mirror=params["mirror"], min_score=params["minScore"],
        max_count=min(params["maxCount"], max_count or params["maxCount"]), symmetry=symmetry,
        region=(region["x"], region["y"], region["width"], region["height"]) if region else None)


def _now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def template_name(number):
    """The file of example `number` (1 = the first)."""
    return "template.png" if number == 1 else "template-{}.png".format(number)


def teach_name(number):
    return "teach.jpg" if number == 1 else "teach-{}.jpg".format(number)


def teach_infos(doc):
    """Per example of a pattern.json: {"image" (number of its teach image), "width", "height", "crop", "source"}."""
    t = doc.get("teach") if isinstance(doc.get("teach"), dict) else {}
    out = []
    for i, e in enumerate([t] + list(t.get("examples") or [])[:len(doc.get("examples") or [])]):
        c = e.get("crop") if isinstance(e, dict) and isinstance(e.get("crop"), dict) else {}
        out.append({"image": 1 if i == 0 else int(e.get("image") or 1), "width": int(e.get("width") or 0),
                    "height": int(e.get("height") or 0), "crop": {"x": int(c.get("x", 0)), "y": int(c.get("y", 0))},
                    "source": e.get("source") or ""})
    return out


def teach_doc(infos):
    """The reverse: "teach" of a pattern.json (the first example's as before 0.5.0, the others under "examples")."""
    doc = {k: v for k, v in infos[0].items() if k != "image"}
    if len(infos) > 1:
        doc["examples"] = infos[1:]
    return doc


class Pattern:
    """One pattern of the library: its pattern.json, its folder and (once built) its model."""

    def __init__(self, pid, doc, folder, fingerprint):
        self.id = pid
        self.doc = doc              # the whole pattern.json (params + id, created, modified, teach, taught)
        self.folder = folder
        self.fingerprint = fingerprint
        self.model = None
        self.error = None

    @property
    def name(self):
        return self.doc["name"]

    def params(self):
        return {k: self.doc[k] for k in DEFAULTS}

    def symmetry(self):
        if self.model is not None:
            return effective_symmetry(self.doc, self.model)
        return effective_symmetry(self.doc, self.doc.get("taught") or {})

    def listing(self):
        """For GET /patterns (view): everything to list and draw it."""
        out = {k: copy.deepcopy(v) for k, v in self.doc.items() if k not in ("mask",)}
        out["maskStrokes"] = sum(len(e["mask"]) for e in example_list(self.doc))
        out["examples"] = [{k: v for k, v in e.items() if k != "mask"} for e in out["examples"]]
        out["symmetryUsed"] = self.symmetry()
        out["error"] = self.error
        return out


class PatternLibrary:
    def __init__(self, folder, on_change=None):
        self.folder = folder
        self.on_change = on_change   # called with summary() after every change (Data Layer node patterns/list)
        self._lock = threading.RLock()
        self._build_lock = threading.Lock()
        self._patterns = {}          # id -> Pattern
        self._signature = None
        self.revision = 0            # counts up with every change (the UI reloads its list)
        self.reload(force=True)

    # -- reading ----------------------------------------------------------------------------
    def _scan(self):
        """stat() of every pattern folder's files -> signature (no reads, no writes)."""
        sig = []
        try:
            entries = sorted(os.scandir(self.folder), key=lambda e: e.name)
        except OSError:
            return ()
        for e in entries:
            if not e.is_dir() or not e.name.isdigit():
                continue
            try:
                names = sorted(n for n in os.listdir(e.path) if TEMPLATE_RE.fullmatch(n) and n != "template.png")
            except OSError:
                names = []
            for f in ["pattern.json", "template.png"] + names:
                try:
                    st = os.stat(os.path.join(e.path, f))
                    sig.append((e.name, f, st.st_mtime_ns, st.st_size))
                except OSError:
                    sig.append((e.name, f, 0, 0))
        return tuple(sig)

    def reload(self, force=False):
        """Read the library again if a folder changed (configuration loaded, files edited). True if it changed."""
        sig = self._scan()
        with self._lock:
            if not force and sig == self._signature:
                return False
            self._signature = sig
            old = self._patterns
            new = {}
            for pid_text in sorted({s[0] for s in sig}, key=int):
                pid = int(pid_text)
                if not 1 <= pid <= MAX_ID:
                    continue
                pat = self._read(pid)
                if pat is None:
                    continue
                prev = old.get(pid)
                if prev is not None and prev.fingerprint == pat.fingerprint:
                    pat.model, pat.error = prev.model, prev.error
                new[pid] = pat
            self._patterns = new
            self.revision += 1
        log.info("Pattern library: %d pattern(s)%s", len(new),
                 (": " + ", ".join("{} {}".format(p.id, p.name) for p in new.values())) if new else "")
        if self.on_change is not None:
            try:
                self.on_change(self.summary())
            except Exception:  # noqa: BLE001 - a listener must not break the library
                log.exception("Pattern library listener failed")
        return True

    def summary(self):
        """[{id, name, method, symmetry[, views]}] - the Data Layer node patterns/list."""
        with self._lock:
            return [dict({"id": p.id, "name": p.name, "method": p.doc["method"], "symmetry": p.symmetry()},
                         **({"views": [view_label(p.doc, n + 1) for n in range(len(p.doc["views"]))]}
                            if len(p.doc["views"]) > 1 else {}))
                    for _pid, p in sorted(self._patterns.items())]

    def _read(self, pid):
        folder = os.path.join(self.folder, str(pid))
        try:
            with open(os.path.join(folder, "pattern.json"), "rb") as f:
                raw = f.read()
            doc = json.loads(raw.decode("utf-8"))
            template_hash = ""
            for n in range(1, 2 + len(doc.get("examples") or [])):
                with open(os.path.join(folder, template_name(n)), "rb") as f:
                    template_hash += hashlib.sha1(f.read()).hexdigest()
        except (OSError, ValueError, TypeError, AttributeError, UnicodeError) as exc:
            log.error("Pattern %d not usable: %s", pid, exc)
            return None
        params, errors = normalize(doc)
        if errors:
            log.error("Pattern %d has invalid parameters: %s", pid, "; ".join(errors))
            return None
        full = dict(doc)
        full.update(params)
        full["id"] = pid
        model_part = json.dumps({k: params[k] for k in MODEL_KEYS}, sort_keys=True)
        fingerprint = hashlib.sha1((model_part + template_hash).encode()).hexdigest()
        return Pattern(pid, full, folder, fingerprint)

    def ids(self):
        with self._lock:
            return sorted(self._patterns)

    def get(self, pid):
        with self._lock:
            return self._patterns.get(pid)

    def listing(self):
        with self._lock:
            return [p.listing() for _pid, p in sorted(self._patterns.items())]

    def resolve(self, text):
        """A PLC's pattern list ("Square, 3, Triangle": names or numbers) -> [ids]. PatternError for unknown ones."""
        out = []
        with self._lock:
            by_name = {p.name.casefold(): pid for pid, p in self._patterns.items()}
            for token in (t.strip() for t in re.split(r"[,;]", text or "")):
                if not token:
                    continue
                if token.isdigit() and int(token) in self._patterns:
                    pid = int(token)
                elif token.casefold() in by_name:
                    pid = by_name[token.casefold()]
                else:
                    raise PatternError("unknown pattern '{}'".format(token), 404)
                if pid not in out:
                    out.append(pid)
        return out

    def taught(self, pid):
        """The pattern ready to search, built from its template files on first use -> (Pattern, views.Taught).
        PatternError."""
        pat = self.get(pid)
        if pat is None:
            raise PatternError("pattern {} does not exist".format(pid), 404)
        if pat.model is not None:
            return pat, pat.model
        with self._build_lock:
            if pat.model is not None:
                return pat, pat.model
            t0 = time.monotonic()
            try:
                taught = teach(self._crops(pat), pat.params())
            except PatternError as exc:
                pat.error = str(exc)
                raise
            pat.model, pat.error = taught, None
            log.info("Pattern %d %r built in %.0f ms (%d example(s), %d view(s), symmetry %d)", pid, pat.name,
                     (time.monotonic() - t0) * 1000, 1 + len(pat.doc["examples"]), len(taught.views),
                     taught.symmetry_auto)
            return pat, taught

    def model(self, pid):
        """-> (Pattern, the matcher.Model of its first view)."""
        pat, taught = self.taught(pid)
        return pat, taught.views[0].model

    @staticmethod
    def _template(pat, number=1):
        name = template_name(number)
        try:
            with open(os.path.join(pat.folder, name), "rb") as f:
                img = imaging.decode_image(f.read())
        except OSError as exc:
            raise PatternError("{} of pattern {}: {}".format(name, pat.id, exc), 500)
        if img is None:
            raise PatternError("{} of pattern {} is not an image".format(name, pat.id), 500)
        if img.ndim == 3:
            img = matcher._cv()[0].cvtColor(img, matcher._cv()[0].COLOR_BGR2GRAY)
        return img

    def _crops(self, pat):
        """[(crop, box)] of all examples, from the template files."""
        out = []
        for number, info in enumerate(teach_infos(pat.doc), 1):
            crop = self._template(pat, number)
            out.append((crop, (info["crop"]["x"], info["crop"]["y"], crop.shape[1], crop.shape[0])))
        return out

    def teach_images(self, pid):
        """The pattern's teach images, one per example (examples from the same picture: the same array): teach.jpg with
        the template files pasted back, lossless where it matters."""
        pat = self.get(pid)
        if pat is None:
            raise PatternError("pattern {} does not exist".format(pid), 404)
        cv2, np = matcher._cv()
        infos, crops, images = teach_infos(pat.doc), self._crops(pat), {}
        for info, (crop, box) in zip(infos, crops):
            k = info["image"]
            if k not in images:
                try:
                    with open(os.path.join(pat.folder, teach_name(k)), "rb") as f:
                        img = imaging.decode_image(f.read())
                except OSError:
                    img = None
                if img is None:
                    img = np.full((info["height"] or crop.shape[0], info["width"] or crop.shape[1]),
                                  int(np.median(crop)), np.uint8)
                elif img.ndim == 3:
                    img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                images[k] = img.copy()
            x, y, w, h = box
            if y + h <= images[k].shape[0] and x + w <= images[k].shape[1]:
                images[k][y:y + h, x:x + w] = crop
        return [images[info["image"]] for info in infos]

    def teach_image(self, pid):
        """The first example's teach image."""
        return self.teach_images(pid)[0]

    # -- writing (user actions only) --------------------------------------------------------
    def _next_id(self):
        with self._lock:
            used = set(self._patterns)
        try:
            used |= {int(n.split(".")[0]) for n in os.listdir(self.folder) if n.split(".")[0].isdigit()}
        except OSError:
            pass
        for pid in range(1, MAX_ID + 1):
            if pid not in used:
                return pid
        raise PatternError("no free pattern number", 409)

    def _check_name(self, name, pid=None):
        with self._lock:
            for other in self._patterns.values():
                if other.id != pid and other.name.casefold() == name.casefold():
                    raise PatternError("a pattern named '{}' exists already (number {})".format(name, other.id), 409)

    def save(self, gray, params, pid=None, source=None, color=None, others=None):
        """Teach and store a pattern from full teach images: gray (color, source) for the first example, others for
        params["examples"] [{"gray", "color", "source"}] (None: all from the same image). pid None = a new pattern.
        -> listing of it."""
        with self._lock:
            if pid is None and len(self._patterns) >= MAX_PATTERNS:
                raise PatternError("at most {} patterns".format(MAX_PATTERNS), 409)
            if pid is not None and pid not in self._patterns:
                raise PatternError("pattern {} does not exist".format(pid), 404)
        self._check_name(params["name"], pid)
        first = {"gray": gray, "color": color, "source": source}
        items = [first] + [it if it["gray"] is not gray else first for it in (others or [first] * len(params["examples"]))]
        examples = example_list(params)
        if len(items) != len(examples):
            raise PatternError("a teach image for every example is needed")
        crops = [crop_of(it["gray"], ex) for it, ex in zip(items, examples)]
        taught = teach(crops, params)
        files, infos, images = {}, [], []
        for number, (it, (crop, box)) in enumerate(zip(items, crops), 1):
            files[template_name(number)] = imaging.png(crop)
            k = next((k for k, other in enumerate(images, 1) if other is it["gray"]), None)
            if k is None:
                images.append(it["gray"])
                k = len(images)
                img = it["color"] if it.get("color") is not None else it["gray"]
                files[teach_name(k)] = imaging.jpeg(img, TEACH_JPEG_QUALITY)
            infos.append({"image": k, "width": int(it["gray"].shape[1]), "height": int(it["gray"].shape[0]),
                          "crop": {"x": box[0], "y": box[1], "width": box[2], "height": box[3]},
                          "source": it.get("source") or ""})
        old = self.get(pid) if pid is not None else None
        doc = dict(params)
        doc.update(formatVersion=FORMAT_VERSION,
                   created=(old.doc.get("created") if old else None) or _now_iso(), modified=_now_iso(),
                   teach=teach_doc(infos), taught=taught_doc(taught, [box for _, box in crops], params))
        return self._write(pid, doc, files, taught, all_files=True)

    def update(self, pid, changes):
        """Change parameters without a new teach image (geometry stays) -> listing. PatternError."""
        pat = self.get(pid)
        if pat is None:
            raise PatternError("pattern {} does not exist".format(pid), 404)
        for key in GEOMETRY_KEYS:
            if key in changes and changes[key] != pat.doc[key]:
                raise PatternError("{}: changing the geometry needs the teach image (teachId)".format(key))
        params, errors = normalize(changes, partial_base=pat.params())
        if errors:
            raise PatternError("; ".join(errors))
        self._check_name(params["name"], pid)
        doc = dict(pat.doc)
        doc.update(params)
        doc.update(formatVersion=FORMAT_VERSION, modified=_now_iso())
        taught = None
        if any(params[k] != pat.doc[k] for k in MODEL_KEYS):
            crops = self._crops(pat)
            taught = teach(crops, params)
            doc["taught"] = taught_doc(taught, [box for _, box in crops], params)
        elif pat.model is not None:
            taught = pat.model
        return self._write(pid, doc, {}, taught)

    def _write(self, pid, doc, files, model, created=None, all_files=False):
        """Store pattern `pid` (None = the next free number). created: a new pattern with the number `pid`; all_files:
        `files` is all it has (the images of examples it had before go away)."""
        new = pid is None or bool(created)
        if pid is None:
            pid = self._next_id()
        doc["id"] = pid
        final = os.path.join(self.folder, str(pid))
        tmp = final + ".tmp"
        old = final + ".old"
        os.makedirs(self.folder, exist_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
        if not new and os.path.isdir(final):
            shutil.copytree(final, tmp)          # unchanged files (template, teach image) come along
        else:
            os.makedirs(tmp)
        try:
            if all_files:
                for name in os.listdir(tmp):
                    if FILE_RE.fullmatch(name) and name not in files:
                        os.remove(os.path.join(tmp, name))
            for name, data in files.items():
                with open(os.path.join(tmp, name), "wb") as f:
                    f.write(data)
            with open(os.path.join(tmp, "pattern.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f, indent=1, ensure_ascii=False)
                f.write("\n")
            for name in os.listdir(tmp):
                fd = os.open(os.path.join(tmp, name), os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            if os.path.isdir(final):
                shutil.rmtree(old, ignore_errors=True)
                os.rename(final, old)
            os.rename(tmp, final)
            shutil.rmtree(old, ignore_errors=True)
        except OSError as exc:
            shutil.rmtree(tmp, ignore_errors=True)
            if not os.path.isdir(final) and os.path.isdir(old):
                os.rename(old, final)
            raise PatternError("pattern not stored: {}".format(exc.strerror or exc), 500)
        self.reload(force=True)
        pat = self.get(pid)
        if pat is None:
            raise PatternError("pattern {} was stored but cannot be read back".format(pid), 500)
        if model is not None:
            pat.model = model
        log.info("Pattern %d %r %s", pid, doc["name"], "created" if new else "saved")
        return pat.listing()

    # -- export / import ----------------------------------------------------------------------
    def export_doc(self, ids=None, app_version=""):
        """The patterns `ids` (None = all) as one JSON-able dict with their files as base64. PatternError."""
        with self._lock:
            pats = [p for pid, p in sorted(self._patterns.items()) if ids is None or pid in ids]
        if ids is not None:
            missing = sorted(set(ids) - {p.id for p in pats})
            if missing:
                raise PatternError("pattern {} does not exist".format(missing[0]), 404)
        items = []
        for pat in pats:
            files, infos = {}, teach_infos(pat.doc)
            for name in [template_name(n) for n in range(1, len(infos) + 1)] + \
                    [teach_name(k) for k in sorted({info["image"] for info in infos})]:
                try:
                    with open(os.path.join(pat.folder, name), "rb") as f:
                        files[name] = base64.b64encode(f.read()).decode("ascii")
                except OSError:
                    if name.startswith("template"):
                        raise PatternError("{} of pattern {} is missing".format(name, pat.id), 500)
            doc = {k: copy.deepcopy(v) for k, v in pat.doc.items()}
            items.append({"pattern": doc, "files": files})
        version = EXPORT_VERSION if any(p.doc["examples"] for p in pats) else 1
        return {"format": EXPORT_FORMAT, "formatVersion": version, "appVersion": app_version,
                "exported": _now_iso(), "patterns": items}

    def import_doc(self, data):
        """Patterns from an export file (dict). A pattern whose name exists is replaced (its number stays); the others
        are added - with their number from the file when it is free. All are checked before the first is written.
        -> [{"id", "name", "replaced", "from"}]. PatternError."""
        if not isinstance(data, dict) or data.get("format") != EXPORT_FORMAT:
            raise PatternError("not a pattern file of the Shape Detector (format {!r} expected)".format(EXPORT_FORMAT))
        if not isinstance(data.get("formatVersion"), int) or data["formatVersion"] > EXPORT_VERSION:
            raise PatternError("pattern file format {} is newer than this app understands ({})".format(
                data.get("formatVersion"), EXPORT_VERSION))
        items = data.get("patterns")
        if not isinstance(items, list) or not items:
            raise PatternError("the file holds no patterns")
        cv2 = matcher._cv()[0]
        prepared, names = [], set()
        for i, item in enumerate(items):
            doc = item.get("pattern") if isinstance(item, dict) else None
            files = item.get("files") if isinstance(item, dict) else None
            label = "pattern {} of the file".format(i + 1)
            if not isinstance(doc, dict) or not isinstance(files, dict):
                raise PatternError(label + ": {\"pattern\": {...}, \"files\": {...}} expected")
            params, errors = normalize(doc)
            if errors:
                raise PatternError("{} ({}): {}".format(label, doc.get("name"), "; ".join(errors)))
            label = "pattern '{}'".format(params["name"])
            if params["name"].casefold() in names:
                raise PatternError(label + " is twice in the file")
            names.add(params["name"].casefold())
            listed = (doc.get("teach") or {}).get("examples") if isinstance(doc.get("teach"), dict) else None
            if len(params["examples"]) != len(listed if isinstance(listed, list) else []):
                raise PatternError(label + ": teach.examples does not fit its examples")
            sources = [doc.get("teach")] + (listed or [])
            for n, src in enumerate(sources, 1):
                c = src.get("crop") if isinstance(src, dict) and isinstance(src.get("crop"), dict) else {}
                if not all(isinstance(c.get(k), int) and not isinstance(c.get(k), bool) and c.get(k) >= 0
                           for k in ("x", "y")):
                    raise PatternError("{}: teach.crop (where {} was in the teach image) is missing".format(
                        label, template_name(n)))
                k = src.get("image", 1)
                if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= n:
                    raise PatternError(label + ": teach.examples[].image is not a teach image of it")
            crops, kept = [], {}
            infos = teach_infos(doc)
            for n, info in enumerate(infos, 1):
                name = template_name(n)
                try:
                    png = base64.b64decode(files.get(name) or "", validate=True)
                except (ValueError, TypeError):
                    raise PatternError(label + ": its files are not base64")
                crop = imaging.decode_image(png) if png else None
                if crop is None:
                    raise PatternError("{}: {} is missing or not an image".format(label, name))
                if crop.ndim == 3:
                    crop = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                kept[name] = png
                box = (info["crop"]["x"], info["crop"]["y"], crop.shape[1], crop.shape[0])
                crops.append((crop, box))
                info["crop"] = {"x": box[0], "y": box[1], "width": box[2], "height": box[3]}
                info["width"], info["height"] = info["width"] or crop.shape[1], info["height"] or crop.shape[0]
                info["source"] = "imported" + (" ({})".format(info["source"]) if info["source"] else "")
            for name in sorted({teach_name(info["image"]) for info in infos}):
                try:
                    jpg = base64.b64decode(files[name], validate=True) if files.get(name) else None
                except (ValueError, TypeError):
                    raise PatternError(label + ": its files are not base64")
                if jpg is None:
                    continue
                if imaging.decode_image(jpg) is None:
                    raise PatternError("{}: {} is not an image".format(label, name))
                kept[name] = jpg
            taught = teach(crops, params)
            fid = doc.get("id")
            prepared.append({"params": params, "taught": taught, "boxes": [box for _, box in crops], "files": kept,
                             "teach": teach_doc(infos),
                             "created": doc.get("created") if isinstance(doc.get("created"), str) else None,
                             "fileId": fid if isinstance(fid, int) and not isinstance(fid, bool) else None})
        with self._lock:
            by_name = {p.name.casefold(): pid for pid, p in self._patterns.items()}
            new_count = sum(1 for it in prepared if it["params"]["name"].casefold() not in by_name)
            if len(self._patterns) + new_count > MAX_PATTERNS:
                raise PatternError("at most {} patterns: {} there, {} new in the file".format(
                    MAX_PATTERNS, len(self._patterns), new_count), 409)
        done, taken = [], set()
        for it in prepared:
            name = it["params"]["name"]
            pid = by_name.get(name.casefold())
            replaced = pid is not None
            if pid is None:
                fid = it["fileId"]
                with self._lock:
                    free = fid is not None and 1 <= fid <= MAX_ID and fid not in self._patterns and fid not in taken
                pid = fid if free else self._next_id()
            taken.add(pid)
            doc = dict(it["params"])
            doc.update(formatVersion=FORMAT_VERSION, created=it["created"] or _now_iso(), modified=_now_iso(),
                       teach=it["teach"], taught=taught_doc(it["taught"], it["boxes"], it["params"]))
            saved = self._write(pid, doc, it["files"], it["taught"], created=not replaced, all_files=True)
            done.append({"id": saved["id"], "name": saved["name"], "replaced": replaced, "from": it["fileId"]})
        log.info("Imported %d pattern(s): %s", len(done), ", ".join("{} {}".format(d["id"], d["name"]) for d in done))
        return done

    def delete(self, pid):
        pat = self.get(pid)
        if pat is None:
            raise PatternError("pattern {} does not exist".format(pid), 404)
        trash = pat.folder + ".old"
        try:
            shutil.rmtree(trash, ignore_errors=True)
            os.rename(pat.folder, trash)
            shutil.rmtree(trash)
        except OSError as exc:
            raise PatternError("pattern not deleted: {}".format(exc.strerror or exc), 500)
        self.reload(force=True)
        log.info("Pattern %d %r deleted", pid, pat.name)


class TeachImages:
    """Teach images in RAM: token -> image, for TEACH_TTL_S after the last use, the last used TEACH_SLOTS (a pattern's
    examples may come from several pictures) within TEACH_BYTES."""

    def __init__(self):
        self._lock = threading.Lock()
        self._items = {}
        self._counter = 0

    def add(self, gray, color=None, source="", pattern=None):
        with self._lock:
            self._counter += 1
            token = "t{}-{}".format(self._counter, hashlib.sha1(os.urandom(8)).hexdigest()[:8])
            self._items[token] = {"gray": gray, "color": color, "source": source, "pattern": pattern,
                                  "used": time.monotonic(), "jpeg": None}
            total = 0
            for n, t in enumerate(sorted(self._items, key=lambda t: self._items[t]["used"], reverse=True)):
                item = self._items[t]
                total += item["gray"].nbytes + (item["color"].nbytes if item["color"] is not None else 0)
                if n >= TEACH_SLOTS or (n >= TEACH_KEEP and total > TEACH_BYTES):
                    del self._items[t]
        h, w = gray.shape[:2]
        return {"teachId": token, "width": int(w), "height": int(h), "source": source, "pattern": pattern}

    def get(self, token):
        if not token or not isinstance(token, str):
            raise PatternError("teachId missing: take a teach image first")
        with self._lock:
            now = time.monotonic()
            for t in [t for t, v in self._items.items() if now - v["used"] > TEACH_TTL_S]:
                del self._items[t]
            item = self._items.get(token)
            if item is not None:
                item["used"] = now
        if item is None:
            raise PatternError("the teach image is gone (too many newer ones, or not used for {} min) - take it "
                               "again".format(int(TEACH_TTL_S / 60)), 410)
        return item

    def jpeg(self, token, quality=90):
        item = self.get(token)
        if item["jpeg"] is None:
            img = item["color"] if item["color"] is not None else item["gray"]
            item["jpeg"] = imaging.jpeg(img, quality)
        return item["jpeg"]
