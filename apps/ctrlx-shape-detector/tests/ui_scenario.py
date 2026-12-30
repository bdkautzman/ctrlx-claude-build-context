"""UI scenario for tools/ui_check.py - Shape Detector in headless Chromium.

    eval "$(./dev-env.sh)"; python3 ../../tools/ui_check.py . [--narrow]   # local: simulated camera (needs .dev/)
    python3 ../../tools/ui_check.py . --role reader       # view: no camera, teach or settings controls; + the login
                                                          # screen (login, login-wrong, login-no-permission, login-dark,
                                                          # account, session-expired) and the anonymous view (anonymous,
                                                          # anonymous-narrow, anonymous-login, anonymous-off)
    python3 ../../tools/ui_check.py . --role operator     # operate: detect, live, continuous, reconnect; no teaching
    python3 ../../tools/ui_check.py . --role writer       # configure without the admin scope: everything
    python3 ../../tools/ui_check.py . --device [NAME]     # the installed app (read-only steps)

Locally the app starts with the defaults (a GigE camera the build VM can't reach): prepare() switches it to the
simulated camera with the test image tests/data/scene-b.png (simulation.source = images). Admin/writer: the patterns
are taught in the page - New pattern, upload tests/data/scene-a.png, a rectangle drawn with the mouse around the
square (and one typed in for the triangle), a mask stroke, Test, Save - then Detect finds them in scene-b.png (the
poses are known: tests/data/README.md). Reader/operator: prepare() teaches the same two patterns through the API.
Steps (local admin): detect without patterns (error), teach two patterns (the list of what is drawn: a second stroke
selected there and removed with Delete; zoom with the mouse wheel, the rectangle moved while zoomed; the triangle in
its own color), polygon and circle areas (drawn, Delete), several examples and views on a real picture, choose the patterns (check boxes), detect, the result
table (a row shows only its object, sorting, the edit pen), the pattern table (columns, sorting), the history (pin an
older result, back to the newest, sorting), the live picture, continuous detection, edit a pattern, the settings
drawer (Discover lists the fake camera, an invalid value is rejected), download and upload of the patterns,
light/dark, About, the tutorial ("Show me" of the settings: the ring moves to the drawer).
On a device nothing is triggered and nothing taught (a detection changes the Data Layer result nodes a PLC may watch).
"""

import base64
import json
import math
import os
import shutil
import time
import urllib.request

SNAP = "ctrlx-shape-detector"
TOKEN_KEY = SNAP + ".token"
IDM_PATH = "/identity-manager/api/v2/auth/token"
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
SCENE_A, SCENE_B = os.path.join(DATA, "scene-a.png"), os.path.join(DATA, "scene-b.png")
PARTS = os.path.join(DATA, "camera-x7-parts.png")           # 3 USB sticks (the last one on its other side), 4 batteries
STICKS = ((319, 54, 184, 74, 9.5), (316, 296, 184, 74, -20.5), (527, 223, 184, 74, -71))    # tests/helpers.py PART_BOXES
# the identity manager, simulated in the browser (page.route): the device's test users plus one without a scope of
# this app; the password is "secret-<user>" (a text that must never show up in the page's storage)
IDM_USERS = {"kit-view": [SNAP + ".web.all.r"], "kit-operate": [SNAP + ".web.operate.x"],
             "kit-none": ["rexroth-solutions.web.all.r"]}
WIDGET_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="margin:0;font:14px system-ui,sans-serif;background:#eef0f2;color:#1f2328">
<div id="tile" style="width:320px;height:240px;margin:16px;background:#fff;border-radius:8px;padding:8px;
box-shadow:0 1px 3px rgba(0,0,0,.15)"><ctrlx-shape-detector-widget></ctrlx-shape-detector-widget></div>
<script src="/ctrlx-shape-detector/widgets.js"></script></body></html>"""
# scene-a.png: a filled square at (150, 140) turned 10 deg, an outlined triangle at (420, 160) turned -20 deg;
# scene-b.png: squares at (150, 140) 22 deg and (480, 300) -33 deg, the triangle at (180, 330) 75 deg (= -45, 3-fold)
SQUARE = {"x": 150, "y": 140, "width": 120, "height": 120, "angle": 10}
TRIANGLE = {"x": 420, "y": 160, "width": 140, "height": 140, "angle": -20}


def upload_teach(ui, path):
    """POST /teach/upload as an admin (the page's Kit.upload sends the file the same way: raw body)."""
    with open(path, "rb") as f:
        data = f.read()
    req = urllib.request.Request(ui.app.base + "/api/v1/teach/upload", method="POST", data=data, headers={
        "Content-Type": "image/png", "Authorization": "Bearer " + fake_token("ui-check-admin", ["rexroth-device.all.rwx"], 600)})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=30) as res:
        return json.loads(res.read())


def camera_image(ui, path):
    """What the simulated camera sees from now on."""
    images = os.path.join(ui.app.tmp, ".dev", "solutions", "activeConfiguration", SNAP, "test-images")
    os.makedirs(images, exist_ok=True)
    for name in os.listdir(images):
        os.remove(os.path.join(images, name))
    shutil.copy(path, images)


def prepare(ui):
    if not ui.local:
        return
    s = ui.api("GET", "/settings", as_admin=True)
    s["camera"]["source"] = "simulated"
    s["simulation"]["source"] = "images"
    s["continuous"]["intervalMs"] = 300
    s["live"]["intervalMs"] = 200
    ui.api("PUT", "/settings", s, as_admin=True)
    camera_image(ui, SCENE_B)
    if ui.role in ("reader", "operator"):    # they can't teach: the patterns come through the API
        teach = upload_teach(ui, SCENE_A)
        for name, rect in (("Square", SQUARE), ("Triangle", TRIANGLE)):
            ui.api("POST", "/patterns", {"teachId": teach["teachId"], "name": name, "rect": rect}, as_admin=True)
        first = ui.api("POST", "/detect", {"wait": True}, as_admin=True)
        assert first["count"] == 3, first


def seq(page):
    return int(page.locator("#r-seq").text_content().lstrip("#") or 0)


def wait_seq_above(page, n, timeout=60000):
    page.wait_for_function("n => Number(document.getElementById('r-seq').textContent.slice(1)) > n", arg=n,
                           timeout=timeout)


def drag(page, locator, points, steps=8, pause=0):
    """Mouse drag over an image overlay; points in image pixels (the overlay's viewBox: -0.5 -0.5 W H). Waits until
    the overlay stands still first (the editor scrolls into view smoothly)."""
    box = locator.bounding_box()
    for _ in range(40):
        page.wait_for_timeout(50)
        now = locator.bounding_box()
        if now == box:
            break
        box = now
    vb = [float(v) for v in locator.get_attribute("viewBox").split()]

    def screen(p):
        return (box["x"] + (p[0] - vb[0]) / vb[2] * box["width"], box["y"] + (p[1] - vb[1]) / vb[3] * box["height"])
    page.mouse.move(*screen(points[0]))
    page.mouse.down()
    for p in points[1:]:
        page.mouse.move(*screen(p), steps=steps)
        page.wait_for_timeout(pause)
    page.mouse.up()


def run(ui):
    page = ui.page
    role = ui.role
    configure = role in ("admin", "writer")
    operate = configure or role == "operator"
    page.locator("#cam-pill", has_text="Camera:").wait_for()
    assert page.get_attribute("#tabs a[href='#detector']", "aria-current") == "page", "the Detector page first"

    # roles: every control belongs to the lowest role that may use it
    for b in ("#btn-detect", "#btn-live", "#btn-continuous", "#btn-reconnect"):
        assert page.locator(b).is_visible() == operate, b + " vs role " + role
    assert page.locator("#btn-settings").is_visible() == configure, "settings button vs role " + role
    assert page.locator("#role").is_visible() == (not configure), "role pill vs role " + role
    about(ui)
    if not ui.local:
        assert page.locator("#camera-kv dt").count() >= 1
        page.click("#tabs a[href='#patterns']")
        page.locator("#library-body tr").first.wait_for()
        ui.shot("patterns")
        return

    if not configure:
        page.locator("#r-seq", has_text="#1").wait_for()
        page.locator("#overlay g.obj").nth(2).wait_for()
        assert page.locator("#objects-body tr").count() == 3
        shown_on_image(ui)                                  # what the image shows is every user's own choice
        page.click("#tabs a[href='#patterns']")
        page.locator("#library-body tr", has_text="Triangle").wait_for()
        assert page.locator("#btn-new-pattern").is_hidden(), "teaching is for the configure role"
        assert page.locator("#library-body button").count() == 0, "no Edit / Delete below configure"
        assert page.locator("#library-body input[type=checkbox]:enabled").count() == 0, "the choice is a setting"
        ui.shot("patterns-" + role)
        page.click("#tabs a[href='#detector']")
        if operate:
            before = seq(page)
            page.click("#btn-detect")
            wait_seq_above(page, before)
            page.locator("#result-badge.badge-ok").wait_for()
        ui.allow_http(403)               # the API refuses what the page hides
        page.evaluate("Kit.api('POST', '/teach/camera').catch(() => null)")
        page.evaluate("Kit.api('GET', '/settings').catch(() => null)")
        ui.shot("role")
        tutorial(ui)
        if role == "reader":   # last: it allows HTTP 400/401/403/404
            login(ui)
        return

    # ---- no pattern yet: a detection ends with an error that says what to do
    page.locator("#placeholder", has_text="press Detect").wait_for()
    page.click("#btn-detect")
    page.locator("#result-badge.badge-err").wait_for()
    page.locator("#result-error", has_text="teach one").wait_for()

    # ---- teach the square: upload, draw the rectangle with the mouse, turn it by typing the angle, mask, test, save
    page.click("#tabs a[href='#patterns']")
    page.locator("#selection-note", has_text="No pattern taught").wait_for()
    page.click("#btn-new-pattern")
    page.locator("#editor:not([hidden])").wait_for()
    page.set_input_files("#teach-file", SCENE_A)
    page.locator("#teach-img:not([hidden])").wait_for()
    page.locator("#teach-source", has_text="658 × 492").wait_for()
    ov = page.locator("#teach-overlay")
    drag(page, ov, [(88, 78), (212, 202)])
    page.locator("#teach-overlay polygon.teach-rect").wait_for()
    rect = [float(page.input_value(i)) for i in ("#r-x", "#r-y", "#r-w", "#r-h")]
    assert all(abs(v - w) < 1.01 for v, w in zip(rect, (150, 140, 124, 124))), rect
    page.fill("#r-a", "10")
    page.press("#r-a", "Tab")
    page.locator("#teach-overlay path.teach-edges").wait_for()
    page.locator("#model-info", has_text="4-fold").wait_for()
    page.fill("#p-name", "Square")
    page.click("#tool-ignore")                    # a mask stroke along the rectangle's lower edge (paper only)
    drag(page, ov, [(100, 200), (200, 200)])
    assert page.locator("#teach-overlay path.stroke-ignore").count() == 1
    # a second stroke, selected in the list of what is drawn, removed with Delete
    drag(page, ov, [(250, 60), (300, 60)])
    items = page.locator("#drawing-list li.drawing-item")
    assert items.count() == 3, items.all_text_contents()            # area + 2 strokes
    items.nth(2).click()
    page.locator("#drawing-list li.selected", has_text="Stroke 2").wait_for()
    page.locator("#teach-overlay path.stroke-halo").wait_for(state="attached")    # a straight line: no height
    page.keyboard.press("Delete")
    page.locator("#drawing-list li.drawing-item").nth(2).wait_for(state="detached")
    assert page.locator("#teach-overlay path.stroke-ignore").count() == 1
    page.click("#tool-rect")
    # zoom with the mouse wheel over the rectangle; drawing stays in image pixels: the rectangle moved 10 px to the right
    rect_box = page.locator("#teach-overlay polygon.teach-rect").bounding_box()
    page.mouse.move(rect_box["x"] + rect_box["width"] / 2, rect_box["y"] + rect_box["height"] / 2)
    page.mouse.wheel(0, -600)
    page.wait_for_function("() => document.getElementById('zoom-label').textContent !== '100 %'")
    zoomed = page.locator("#teach-overlay polygon.teach-rect").bounding_box()
    assert zoomed["width"] > 1.8 * rect_box["width"], (zoomed, rect_box)
    x0 = float(page.input_value("#r-x"))
    drag(page, ov, [(150, 140), (160, 140)])
    assert abs(float(page.input_value("#r-x")) - (x0 + 10)) < 0.21, page.input_value("#r-x")
    drag(page, ov, [(160, 140), (150, 140)])
    assert abs(float(page.input_value("#r-x")) - x0) < 0.21, page.input_value("#r-x")
    ui.shot("teach-zoomed")
    page.click("#btn-zoom-fit")
    page.locator("#zoom-label", has_text="100 %").wait_for()
    page.click("#btn-pattern-test")
    page.locator("#model-info", has_text="Test: 1 found").wait_for()
    assert "Referencex 150" in page.locator("#model-info dl").text_content(), page.locator("#model-info dl").text_content()
    ui.shot("teach")
    page.click("#btn-pattern-save")
    page.locator("#editor").wait_for(state="hidden")
    page.locator("#library-body tr", has_text="Square").wait_for()

    # ---- the triangle: rectangle typed in, rotated with the round handle (+ Shift: 5 degree steps)
    page.click("#btn-new-pattern")
    page.set_input_files("#teach-file", SCENE_A)
    page.locator("#teach-img:not([hidden])").wait_for()
    for fid, v in (("#r-x", 420), ("#r-y", 160), ("#r-w", 140), ("#r-h", 140), ("#r-a", 0)):
        page.fill(fid, str(v))
        page.press(fid, "Tab")
    page.locator("#teach-overlay circle.handle-rot").wait_for()
    rot = page.locator("#teach-overlay circle.handle-rot")
    rx, ry = float(rot.get_attribute("cx")), float(rot.get_attribute("cy"))
    d = 160 - ry                                    # turn the handle 20 deg counterclockwise around the center
    a = math.radians(-20)
    page.keyboard.down("Shift")
    drag(page, ov, [(rx, ry), (420 + d * math.sin(a), 160 - d * math.cos(a))], steps=12)
    page.keyboard.up("Shift")
    assert abs(float(page.input_value("#r-a")) + 20) < 0.01, page.input_value("#r-a")
    page.fill("#p-name", "Triangle")
    page.fill("#p-color", "#ff00ff")
    page.locator("#model-info", has_text="3-fold").wait_for()
    page.click("#btn-pattern-save")
    page.locator("#editor").wait_for(state="hidden")
    page.locator("#library-body tr", has_text="Triangle").wait_for()
    assert page.locator("#library-body input[type=checkbox]:checked").count() == 2
    page.locator("#selection-note", has_text="all patterns").wait_for()
    shapes(ui)
    examples(ui)
    pattern_table(ui)
    ui.shot("patterns")

    # ---- only the square: uncheck the triangle
    page.locator("#library-body tr", has_text="Triangle").locator("input[type=checkbox]").uncheck()
    page.locator("#selection-note", has_text="checked patterns").wait_for()
    assert ui.api("GET", "/patterns", as_admin=True)["selected"] == [1]

    # ---- detect in scene-b.png: two squares
    page.click("#tabs a[href='#detector']")
    before = seq(page)
    page.click("#btn-detect")
    wait_seq_above(page, before)
    page.locator("#result-badge.badge-ok").wait_for()
    assert page.locator("#objects-body tr").count() == 2 and page.locator("#overlay g.obj").count() == 2
    last = ui.api("GET", "/detector", as_admin=True)["last"]
    found = sorted((round(o["x"]), round(o["y"]), round(o["angle"])) for o in last["objects"])
    assert found == [(150, 140, 22), (480, 300, -33)], found

    # ---- both again: the triangle too, its angle within the 3-fold range
    page.click("#tabs a[href='#patterns']")
    page.locator("#library-body tr", has_text="Triangle").locator("input[type=checkbox]").check()
    page.locator("#selection-note", has_text="all patterns").wait_for()
    page.click("#tabs a[href='#detector']")
    before = seq(page)
    page.click("#btn-detect")
    wait_seq_above(page, before)
    page.locator("#overlay g.obj").nth(2).wait_for()
    tri = [o for o in ui.api("GET", "/detector", as_admin=True)["last"]["objects"] if o["name"] == "Triangle"]
    assert len(tri) == 1 and abs(tri[0]["x"] - 180) < 1 and abs(tri[0]["angle"] + 45) < 0.5, tri
    assert page.locator("#overlay g.obj[style*='#ff00ff']").count() == 1, "the triangle in its own color"
    ui.shot("detect")
    shown_on_image(ui)
    result_table(ui)

    # ---- history: its own page; a click on an older result shows it on the Detector page, then back to the newest
    page.click('#tabs a[href="#history"]')
    page.locator("#history-body tr").nth(2).wait_for()
    page.locator("#history-body img.thumb[src]").nth(1).wait_for()
    ui.shot("history")
    page.locator("#history-body tr", has_text="Square ×2").filter(has_not_text="Triangle").first.click()   # the one with two squares
    page.locator('[data-page="detector"]:not([hidden])').wait_for()
    page.locator("#viewing-note:not([hidden])").wait_for()
    assert page.locator("#btn-download").is_disabled(), "PNG only for the newest result"
    assert page.locator("#overlay g.obj").count() == 2
    page.click("#btn-newest")
    page.locator("#viewing-note").wait_for(state="hidden")
    # sorted by number: high to low (the newest first, as unsorted), then low to high
    page.click('#tabs a[href="#history"]')
    page.click("table.history th[data-sort=sequence]")
    page.click("table.history th[data-sort=sequence]")
    page.locator("table.history th[data-sort=sequence][data-dir=up]").wait_for()
    assert page.locator("#history-body tr").first.locator("td").first.text_content() == "1"
    page.click("table.history th[data-sort=sequence]")              # unsorted again
    page.click('#tabs a[href="#detector"]')

    # ---- live picture (nothing detected), then continuous detection
    page.click("#btn-live")
    page.locator("#img-info", has_text="Live").wait_for()
    page.locator("#img-info", has_text="frame 2").wait_for()
    assert page.locator("#overlay g.obj").count() == 0, "live frames are not searched"
    page.click("#btn-live")
    page.locator("#btn-live[aria-pressed=false]").wait_for()
    before = seq(page)
    page.click("#btn-continuous")
    page.locator("#btn-continuous[aria-pressed=true]").wait_for()
    page.wait_for_function("n => Number(document.getElementById('r-seq').textContent.slice(1)) >= n + 2",
                           arg=before, timeout=60000)
    assert page.locator("#r-source").text_content() == "Continuous"
    page.click("#btn-continuous")
    page.locator("#btn-continuous[aria-pressed=false]").wait_for()

    # ---- edit a pattern: its teach image comes back, a changed min. score is saved
    page.click("#tabs a[href='#patterns']")
    page.locator("#library-body tr", has_text="Square").get_by_role("button", name="Edit").click()
    page.locator("#editor-h", has_text="Edit pattern 1").wait_for()
    page.locator("#teach-overlay path.teach-edges").wait_for()
    assert page.input_value("#p-name") == "Square" and page.locator("#teach-overlay path.stroke-ignore").count() == 1
    page.fill("#p-minscore", "0.8")
    page.click("#btn-pattern-test-cam")            # a new camera image (scene-b.png): two squares
    page.locator("#teach-note:not([hidden])").wait_for()
    page.locator("#model-info", has_text="Test: 2 found").wait_for()
    ui.shot("teach-test")
    page.click("#btn-back-teach")
    page.locator("#teach-note").wait_for(state="hidden")
    page.click("#btn-pattern-save")
    page.locator("#editor").wait_for(state="hidden")
    page.locator("#library-body tr", has_text="0.80").wait_for()

    # ---- settings drawer: discovery, an invalid value
    page.click("#btn-settings")
    page.locator("#drawer.open").wait_for()
    page.locator("#drawer button", has_text="Discover").click()
    page.locator(".found li", has_text="Fake").wait_for()
    assert page.locator("#f-detection-patterns").count() == 0, "the pattern choice is on the Patterns page"
    ui.shot("settings")
    ui.allow_http(400)
    page.fill("#f-live-intervalMs", "5")
    page.click("#btn-save")
    page.locator("#settings-errors li").first.wait_for()
    page.click("#btn-revert")
    page.click("#btn-close-settings")
    page.locator("#drawer.open").wait_for(state="detached")
    export_import(ui)

    widget(ui)
    connection_lost(ui)
    theme(ui, configure)
    tutorial(ui)


def choose_shape(page, name):
    """The caret of the area tool: its menu; the tool then carries the shape's name and is active."""
    page.click("#btn-shape")
    page.locator("#shape-menu [role=menuitemradio]", has_text=name).click()
    page.locator("#shape-menu").wait_for(state="hidden")
    assert page.locator("#tool-rect").inner_text().strip() == name
    assert page.get_attribute("#tool-rect", "aria-pressed") == "true"
    page.mouse.move(0, 0)
    assert area_tool_colors(page)[0] == area_tool_colors(page)[1]              # both halves highlighted


def area_tool_colors(page):
    """[background, border, text] of the area tool's two halves."""
    return page.evaluate("""() => ["tool-rect", "btn-shape"].map((id) => {
        const s = getComputedStyle(document.getElementById(id));
        return [s.backgroundColor, s.borderTopColor, s.color];
    })""")


def shapes(ui):
    """New pattern: a polygon (4 clicks + Enter), Delete removes it; five corners from a rectangle and by dragging; a
    circle (drag from the center); closed unsaved."""
    page = ui.page
    page.click("#btn-new-pattern")
    page.set_input_files("#teach-file", SCENE_A)
    page.locator("#teach-img:not([hidden])").wait_for()
    ov = page.locator("#teach-overlay")
    page.click("#btn-shape")
    ui.shot("shape-menu")
    page.keyboard.press("Escape")
    choose_shape(page, "Polygon")
    selected = area_tool_colors(page)
    page.click("#tool-ignore")                                      # another tool: neither half is highlighted
    page.mouse.move(0, 0)
    assert area_tool_colors(page)[0] == area_tool_colors(page)[1] != selected[1], (area_tool_colors(page), selected)
    page.click("#tool-rect")
    for p in ((345, 85), (495, 85), (495, 235), (345, 235)):
        drag(page, ov, [p])                                        # a click: one corner each
    page.keyboard.press("Enter")
    poly = page.locator("#teach-overlay polygon.teach-rect")
    poly.wait_for()
    assert len(poly.get_attribute("points").split()) == 4, poly.get_attribute("points")
    assert [round(float(page.input_value(i))) for i in ("#r-x", "#r-y", "#r-w", "#r-h")] == [420, 160, 150, 150]
    page.locator("#model-info", has_text="3-fold").wait_for()       # the triangle inside it
    page.locator("#drawing-list li", has_text="polygon, 4 corners").wait_for()
    page.keyboard.press("Delete")                                  # the area is selected: Delete removes it
    page.locator("#teach-overlay .teach-rect").wait_for(state="detached")
    fields = lambda: [round(float(page.input_value(i))) for i in ("#r-x", "#r-y", "#r-w", "#r-h")]   # noqa: E731
    choose_shape(page, "Rectangle")
    drag(page, ov, [(345, 85), (495, 235)])
    choose_shape(page, "Polygon")                                  # the rectangle becomes five corners in the same box
    page.locator("#drawing-list li", has_text="polygon, 5 corners").wait_for()
    assert len(poly.get_attribute("points").split()) == 5 and fields() == [420, 160, 150, 150], (poly.get_attribute("points"), fields())
    page.locator("#drawing-list li.drawing-item").first.click()
    page.keyboard.press("Delete")
    poly.wait_for(state="detached")
    drag(page, ov, [(345, 85), (495, 235)])                        # dragged: five corners at once
    page.locator("#drawing-list li", has_text="polygon, 5 corners").wait_for()
    assert fields() == [420, 160, 150, 150], fields()
    page.locator("#model-info", has_text="3-fold").wait_for()
    ui.shot("teach-polygon")
    page.keyboard.press("Delete")
    poly.wait_for(state="detached")
    choose_shape(page, "Circle")
    # from the center: radius 60; stopped half-way (no edge inside yet): the preview due after Delete waits for the end
    drag(page, ov, [(150, 140), (165, 140), (210, 140)], pause=500)
    page.locator("#teach-overlay ellipse.teach-rect").wait_for()
    assert [round(float(page.input_value(i))) for i in ("#r-w", "#r-h")] == [120, 120]
    page.locator("#model-info", has_text="4-fold").wait_for()
    ui.shot("teach-circle")
    page.click("#btn-editor-close")
    page.click("#confirm-ok")                                      # discard
    page.locator("#editor").wait_for(state="hidden")


def examples(ui):
    """A pattern with several examples and views on a real picture: two sticks combined, the third - it lies on its other
    side - as a view of its own; test, save, edit (everything comes back), remove an example, delete the pattern."""
    page = ui.page
    page.click("#btn-new-pattern")
    page.set_input_files("#teach-file", PARTS)
    page.locator("#teach-img:not([hidden])").wait_for()
    chips = page.locator("#examples .chip")
    add = page.locator("#examples button[data-add-example='0']")
    assert chips.count() == 1 and add.is_disabled() and page.locator("#btn-add-view").is_disabled()

    def type_area(values):
        for fid, v in zip(("#r-x", "#r-y", "#r-w", "#r-h", "#r-a"), values):
            page.fill(fid, str(v))
            page.press(fid, "Tab")
        page.wait_for_function("() => document.getElementById('pattern-state').textContent === ''")
    type_area(STICKS[0])
    page.locator("#teach-overlay path.teach-edges").wait_for()
    assert page.locator("#agreement-field").is_hidden() and page.locator("#teach-overlay .teach-tag").count() == 0
    # the second example: drawn with the mouse beside the first one, then set exactly
    add.click()
    page.locator("#examples .chip.active.chip-new", has_text="2").wait_for()
    drag(page, page.locator("#teach-overlay"), [(225, 240), (410, 355)])
    assert [round(float(page.input_value(i))) for i in ("#r-w", "#r-h")] == [185, 115]
    type_area(STICKS[1])
    page.locator("#model-info", has_text="matches the combined pattern").wait_for()
    page.locator("#teach-overlay path.teach-dropped").first.wait_for()          # the lettering
    page.locator("#teach-info", has_text="edges left out").wait_for()
    assert page.locator("#agreement-field").is_visible() and page.locator("#area-legend").text_content() == "Area of example 2"
    # another view: the third stick
    page.click("#btn-add-view")
    type_area(STICKS[2])
    page.locator("#model-info", has_text="lined up by its outline").wait_for()
    names = page.locator("#examples .view-name")
    for i, name in enumerate(("Front", "Back")):
        names.nth(i).fill(name)
        page.keyboard.press("Tab")
    assert page.locator("#teach-overlay .teach-tag").all_text_contents() == ["Front 1", "Front 2", "Back 1"]
    assert page.locator("#teach-overlay path.teach-arrow").count() == 3
    # a click on another example makes it the active one; the reference point set on it
    drag(page, page.locator("#teach-overlay"), [(319, 54)])
    page.locator("#area-legend", has_text="Front, example 1").wait_for()
    page.click("#tool-ref")
    drag(page, page.locator("#teach-overlay"), [(270, 46)])
    page.locator("#drawing-list li", has_text="Reference point at 270, 46").wait_for()
    page.locator("#model-info", has_text="set by hand").wait_for()
    page.click("#tool-rect")
    page.fill("#p-name", "Stick")
    page.click("#btn-pattern-test")
    page.locator("#model-info", has_text="Test: 3 found").wait_for()
    assert sorted(page.locator(".test-table tbody td:last-child").all_text_contents()) == ["Back", "Front", "Front"]
    ui.shot("teach-examples")
    page.click("#btn-pattern-save")
    page.locator("#editor").wait_for(state="hidden")
    row = page.locator("#library-body tr", has_text="Stick")
    assert "2 views · 3 examples" in row.text_content(), row.text_content()
    # edited: examples, names and the point come back; without the last example of a view the view is gone
    row.get_by_role("button", name="Edit").click()
    page.locator("#drawing-list li", has_text="Reference point at 270, 46").wait_for()
    page.locator("#teach-overlay .teach-tag").nth(2).wait_for()
    assert [names.nth(i).input_value() for i in (0, 1)] == ["Front", "Back"]
    page.locator("#examples .chip").nth(2).click()
    page.locator("#area-legend", has_text="Back, example 1").wait_for()
    page.click("#examples .chip-del")
    names.first.wait_for(state="detached")
    assert chips.count() == 2 and page.locator("#area-legend").text_content().startswith("Area of example")
    page.locator("#model-info", has_text="matches the combined pattern").wait_for()
    page.click("#btn-editor-close")
    page.click("#confirm-ok")
    page.locator("#editor").wait_for(state="hidden")
    view_column(ui)
    row.get_by_role("button", name="Delete Stick").click()
    page.click("#confirm-ok")
    row.wait_for(state="detached")


def view_column(ui):
    """The result table: a column of its own for the view (user's note 2026-12-30), only while a pattern with views is listed."""
    page = ui.page
    camera_image(ui, PARTS)
    page.click("#tabs a[href='#detector']")
    assert page.locator("#th-view").is_hidden(), "no pattern with views in this result"
    before = seq(page)
    page.click("#btn-detect")
    wait_seq_above(page, before)
    rows = page.locator("#objects-body tr", has_text="Stick")
    page.locator("#th-view:not([hidden])").wait_for()
    assert sorted(rows.locator("td.view-cell").all_text_contents()) == ["Back", "Front", "Front"]
    assert set(rows.locator("td.pat-cell").all_text_contents()) == {"Stick"}
    wrap = page.locator(".objects").evaluate("(t) => [t.parentNode.scrollWidth, t.parentNode.clientWidth]")
    assert page.viewport_size["width"] < 1300 or wrap[0] <= wrap[1], ("the table doesn't fit", wrap)
    page.click("#th-view")
    assert rows.locator("td.view-cell").all_text_contents() == ["Back", "Front", "Front"]
    ui.shot("views")
    for name, shown in (("Square", False), ("Stick", True), ("All patterns", True)):
        page.click("#btn-filter")
        page.locator("#filter-menu [role=menuitemradio]", has_text=name).click()
        assert page.locator("#th-view").is_visible() == shown, name
    camera_image(ui, SCENE_B)
    page.click("#tabs a[href='#patterns']")


def pattern_table(ui):
    """Columns: one more and back; sorted by name (A -> Z, Z -> A)."""
    page = ui.page
    gear, title = page.locator("#btn-columns").bounding_box(), page.locator("table.library th[data-sort=name]").bounding_box()
    trash = page.locator("#library-body .row-actions .btn-square").first.bounding_box()
    mid = gear["y"] + gear["height"] / 2
    assert title["y"] < mid < title["y"] + title["height"], (gear, title)      # the gear: in the title row ...
    if page.viewport_size["width"] > 900:                                       # (narrow: the table scrolls sideways)
        assert abs(gear["x"] - trash["x"]) < 2, (gear, trash)                   # ... above the trash buttons
    page.click("#btn-columns")
    ui.shot("columns")
    page.locator("#cols-menu label", has_text="Color").click()
    page.locator("table.library th", has_text="Color").wait_for()
    page.locator("#library-body td", has_text="#ff00ff").wait_for()
    page.locator("#cols-menu label", has_text="Color").click()
    page.locator("table.library th", has_text="Color").wait_for(state="detached")
    page.click("#btn-columns")
    page.locator("#cols-menu").wait_for(state="hidden")
    names = lambda: [t.strip() for t in page.locator("#library-body .pat-name").all_text_contents()]   # noqa: E731
    page.click("table.library th[data-sort=name]")
    assert names() == ["Square", "Triangle"], names()
    page.click("table.library th[data-sort=name]")
    assert names() == ["Triangle", "Square"], names()
    page.click("table.library th[data-sort=name]")                 # unsorted: by number
    assert names() == ["Square", "Triangle"], names()


def shown_on_image(ui):
    """2 squares + 1 triangle: the names on the image off and on (kept in this browser); only the triangle, only the
    squares (also after a new detection and with one object selected), all again."""
    page = ui.page
    objs, rows = page.locator("#overlay g.obj"), page.locator("#objects-body tr")
    tags = lambda: page.locator("#overlay .obj-text").all_text_contents()   # noqa: E731
    named = tags()
    assert len(named) == 3 and all(t.split(" ")[1] in ("Square", "Triangle") for t in named), named
    page.click("#btn-names")
    assert page.get_attribute("#btn-names", "aria-pressed") == "false" and tags() == ["1", "2", "3"], tags()
    assert page.evaluate("Object.keys(localStorage).filter((k) => k.endsWith('.imageNames')).map((k) => localStorage[k])") == ["off"]
    ui.shot("names-off")
    page.click("#btn-names")
    assert tags() == named, tags()

    def choose(name):
        page.click("#btn-filter")
        page.locator("#filter-menu [role=menuitemradio]", has_text=name).click()
        page.locator("#filter-menu").wait_for(state="hidden")
        assert page.locator("#filter-label").text_content() == name
    page.click("#btn-filter")
    items = page.locator("#filter-menu [role=menuitemradio]")
    texts = [[items.nth(i).locator(c).text_content() for c in (".pick-name", ".pick-count")] for i in range(items.count())]
    assert texts == [["All patterns", "3"], ["Square", "2"], ["Triangle", "1"]], texts
    ui.shot("filter-menu")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")                                   # by keyboard: the triangle
    page.locator("#sel-note", has_text="Only Triangle: 1 of 3 objects.").wait_for()
    assert objs.count() == rows.count() == 1 and tags() == [t for t in named if "Triangle" in t], tags()
    choose("Square")
    page.locator("#sel-note", has_text="Only Square: 2 of 3 objects.").wait_for()
    assert objs.count() == rows.count() == 2
    ui.shot("filter-square")
    if page.locator("#btn-detect").is_visible():                   # a new result keeps the choice
        before = seq(page)
        page.click("#btn-detect")
        wait_seq_above(page, before)
        page.wait_for_function("document.getElementById('btn-detect').disabled === false")
        assert objs.count() == rows.count() == 2 and page.locator("#result-badge").text_content() == "3 OBJECTS"
    rows.nth(0).click()                                            # one of them, then both again
    assert objs.count() == 1 and rows.count() == 2
    page.locator("#sel-note", has_text="Only object").wait_for()
    rows.nth(0).click()
    assert objs.count() == 2
    page.click("#btn-show-all")
    page.locator("#sel-note").wait_for(state="hidden")
    assert objs.count() == rows.count() == 3 and page.locator("#filter-label").text_content() == "All patterns"
    size = page.viewport_size
    for width in (390, 700, size["width"]):                        # the open menu is never cut off
        page.set_viewport_size({"width": width, "height": size["height"]})
        page.click("#btn-filter")
        box = page.locator("#filter-menu").bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width, (width, box)
        page.keyboard.press("Escape")
        page.locator("#filter-menu").wait_for(state="hidden")


def result_table(ui):
    """3 objects: a row shows only its object, again all; sorted by X; the pen opens the pattern in the editor."""
    page = ui.page
    rows = page.locator("#objects-body tr")
    rows.nth(1).click()
    page.locator("#objects-body tr.selected").wait_for()
    page.locator("#sel-note:not([hidden])").wait_for()
    assert page.locator("#overlay g.obj").count() == 1
    ui.shot("detect-one")
    rows.nth(1).click()
    page.locator("#sel-note").wait_for(state="hidden")
    assert page.locator("#overlay g.obj").count() == 3
    xs = lambda: [float(rows.nth(i).locator("td").nth(2).text_content()) for i in range(rows.count())]   # noqa: E731
    page.click("table.objects th[data-sort=x]")                     # numbers: high to low first
    assert xs() == sorted(xs(), reverse=True), xs()
    page.click("table.objects th[data-sort=x]")
    assert xs() == sorted(xs()), xs()
    page.click("table.objects th[data-sort=x]")
    page.locator("#objects-body tr", has_text="Triangle").locator("button.pen").click()
    page.locator('[data-page="patterns"]:not([hidden])').wait_for()
    page.locator("#editor-h", has_text="Edit pattern 2").wait_for()
    page.locator("#teach-overlay path.teach-edges").wait_for()
    assert page.input_value("#p-color") == "#ff00ff"
    page.click("#btn-editor-close")
    page.locator("#editor").wait_for(state="hidden")
    page.click("#tabs a[href='#detector']")


def export_import(ui):
    """Download: one JSON file with both patterns; upload it back with one renamed: Square replaced, a copy added."""
    page = ui.page
    page.click("#tabs a[href='#patterns']")
    with page.expect_download() as dl:
        page.click("#btn-export")
    with open(dl.value.path(), encoding="utf-8") as f:
        doc = json.load(f)
    assert [it["pattern"]["name"] for it in doc["patterns"]] == ["Square", "Triangle"], doc.get("patterns")
    doc["patterns"][1]["pattern"]["name"] = "Triangle copy"
    path = os.path.join(ui.app.tmp, "patterns-upload.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    page.set_input_files("#import-file", path)
    page.locator("#confirm-dialog[open]", has_text="replaces pattern 1").wait_for()
    ui.shot("upload")
    page.click("#confirm-ok")
    page.locator("#library-body tr", has_text="Triangle copy").wait_for()
    assert page.locator("#library-body tr").count() == 3
    lib = ui.api("GET", "/patterns", as_admin=True)["patterns"]
    assert [(p["id"], p["name"]) for p in lib] == [(1, "Square"), (2, "Triangle"), (3, "Triangle copy")], lib


def tutorial(ui):
    """Help menu -> Tutorial, step through to the end (the steps depend on the role). Settings step: "Show me"
    opens the drawer and the ring moves onto it (it stayed on the settings button under the drawer before)."""
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-tutorial")
    page.locator("#tour:not([hidden])").wait_for()
    ui.shot("tutorial")
    disabled_hover(ui)
    for _ in range(25):
        if page.locator("#tour").is_hidden():
            break
        if page.locator("#tour-title").text_content() == "Settings":
            page.click("#tour-try")
            page.locator("#drawer.open").wait_for()
            page.wait_for_timeout(400)                             # the drawer slides in
            ring, drawer = page.locator("#tour-ring").bounding_box(), page.locator("#drawer").bounding_box()
            assert ring and abs(ring["x"] - drawer["x"]) < 8 and ring["width"] > drawer["width"] - 4, (ring, drawer)
            ui.shot("tutorial-show-me")
            page.click("#btn-close-settings")
            page.locator("#drawer.open").wait_for(state="detached")
            page.wait_for_timeout(100)
            ring = page.locator("#tour-ring").bounding_box()
            button = page.locator("#btn-settings").bounding_box()
            assert ring and abs(ring["x"] - button["x"]) < 8, (ring, button)   # back on the button
        page.click("#tour-next")
    assert page.locator("#tour").is_hidden(), "the tutorial did not end"


def connection_lost(ui):
    """The browser loses the connection (Playwright offline): a modal dialog over the page names the controller's
    address, Esc doesn't close it, nothing under it can be clicked, no red banner; back online it closes by itself.
    Then HTML instead of JSON (no proxy route): "The app is not there". Only the browser's side changes - nothing
    on a device. Coming back, kit.js asks GET /public/v1/status (the one route without a token): with the anonymous
    view off (a device's default) the app answers 404 - its own JSON, so "the app is there"."""
    page = ui.page
    allowed = 404 in ui.allowed_http
    ui.allow_http(404)                                   # the probe of kit.js (above), only for this test
    page.context.set_offline(True)
    try:
        page.locator("#conn-dialog[open]").wait_for(timeout=15000)
        assert page.inner_text("#conn-title") == "No connection to the controller"
        assert page.evaluate("location.hostname") in page.inner_text("#conn-text"), "names the address"
        # Esc twice, no click between: Chromium closes a modal dialog on the second one even though "cancel" is
        # prevented (gotchas #133), and its "close" event comes later - so count the closes, not only [open] at once
        page.evaluate("""() => { window.__connCloses = 0;
            document.getElementById('conn-dialog').addEventListener('close', () => window.__connCloses++); }""")
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)                       # a close event would have come in
        assert page.evaluate("window.__connCloses") == 0, "Esc does not close it (not even for a moment)"
        assert page.locator("#conn-dialog[open]").count() == 1, "Esc does not close it"
        covered = page.evaluate("""() => [...document.querySelectorAll('.topbar-right button, #tabs a')]
            .filter((b) => b.offsetParent).every((b) => {
              const r = b.getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
              return !b.contains(hit); })""")
        assert covered, "the page under the dialog can't be clicked"
        assert page.locator("#banner").is_hidden(), "no banner"
        page_shot(ui, page, "connection-lost")
    finally:
        page.context.set_offline(False)
    page.locator("#conn-dialog[open]").wait_for(state="detached", timeout=15000)
    assert page.locator("#banner").is_hidden(), "no banner afterwards"

    # no proxy route any more (the app uninstalled, gotchas #38): the ctrlX UI's HTML where the API answers JSON
    def html(route):
        route.fulfill(status=200, content_type="text/html", body="<!DOCTYPE html><title>ctrlX</title>Loading...")
    for pattern in ("**/api/v1/**", "**/public/v1/**"):
        page.route(pattern, html)
    try:
        page.locator("#conn-dialog[open]").wait_for(timeout=15000)
        assert page.inner_text("#conn-title") == "The app is not there"
    finally:
        for pattern in ("**/api/v1/**", "**/public/v1/**"):
            page.unroute(pattern)
    page.locator("#conn-dialog[open]").wait_for(state="detached", timeout=15000)
    page.wait_for_timeout(500)                           # the probe's answer has come in
    if not allowed:
        ui.allowed_http.discard(404)


def disabled_hover(ui):
    """A disabled button doesn't highlight under the mouse (kit.css; the user's UI note 2026-12-09): the tutorial's
    Back button is disabled on its first step and enabled on the second. Leaves the tutorial on step 2."""
    page = ui.page
    prev = page.locator("#tour-prev")
    bg = lambda: page.evaluate("getComputedStyle(document.getElementById('tour-prev')).backgroundColor")  # noqa: E731
    assert prev.is_disabled(), "Back on the first step of the tutorial"
    page.mouse.move(0, 0)
    plain = bg()
    prev.hover()
    assert bg() == plain, "a disabled button highlights under the mouse: " + bg()
    ui.shot("tutorial-hover-disabled", page.locator("#tour"))
    page.click("#tour-next")
    assert prev.is_enabled(), "Back on the second step of the tutorial"
    page.mouse.move(0, 0)
    assert bg() == plain
    prev.hover()
    assert bg() != plain, "an enabled button highlights under the mouse"
    page.mouse.move(0, 0)


def theme(ui, configure):
    """Light / dark: the top bar button for every role; the browser keeps the choice (also on a device: nothing
    changes there)."""
    page = ui.page
    bg = lambda: page.evaluate("getComputedStyle(document.querySelector('.card')).backgroundColor")  # noqa: E731
    light = bg()
    page.click("#btn-theme")
    page.locator("html[data-theme=dark]").wait_for(state="attached")
    assert page.get_attribute("#btn-theme", "aria-pressed") == "true"
    assert bg() != light, "dark panels"
    ui.shot("dark")
    if configure:
        page.click("#btn-settings")
        page.locator("#drawer.open #f-style-accent").wait_for()
        page.wait_for_timeout(300)          # the drawer slides in
        ui.shot("settings-dark")
        page.click("#btn-close-settings")
        page.locator("#drawer.open").wait_for(state="detached")
    page.reload()
    ui.wait_ready()
    assert page.get_attribute("html", "data-theme") == "dark", "the browser keeps the theme"
    assert page.locator("#library-h").is_visible(), "the page from the hash (#patterns) after a reload"
    page.click("#btn-theme")
    page.locator("html[data-theme=light]").wait_for(state="attached")
    assert bg() == light


def about(ui):
    """Help menu -> About: name, version, author, license, AI note (GET /status "about"); Esc closes it."""
    page = ui.page
    page.click("#btn-help")
    page.click("#btn-about")
    dialog = page.locator("#about-dialog[open]")
    dialog.wait_for()
    text = dialog.inner_text()
    for part in (page.inner_text("#app-title"), "Version", "Author", "License", "AI"):
        assert part in text, "About dialog without " + part
    ui.shot("about", dialog)
    page.keyboard.press("Escape")
    dialog.wait_for(state="detached")


def widget(ui):
    """The home screen widget alone in another tab on the app's origin - on a device the ctrlX UI hosts it."""
    page = ui.new_page()
    url = ui.app.base + "/__ui-check-widget.html"          # served by the browser test, same origin as the app
    page.route(url, lambda route: route.fulfill(status=200, content_type="text/html", body=WIDGET_PAGE))
    token = ui.app.token or ""
    page.add_init_script("sessionStorage.setItem('idm_token', {})".format(json.dumps(token)))
    page.goto(url, wait_until="load")                      # token in sessionStorage first, as in the ctrlX UI
    tag = SNAP + "-widget"
    page.wait_for_function("() => { const w = document.querySelector('" + tag + "'); return !!(w && w.shadowRoot && "
                           "w.shadowRoot.querySelectorAll('dd').length >= 3); }")
    path = ui.out + "/{}-widget.png".format(ui.prefix)
    page.locator("#tile").screenshot(path=path)
    ui.shots.append(path)
    msg = page.evaluate("document.querySelector('{}').shadowRoot.querySelector('.msg').textContent".format(tag))
    assert not msg, "widget reports: " + msg
    page.close()


def fake_token(name, scopes, seconds):
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    now = int(time.time())
    return "{}.{}.unsigned".format(b64({"alg": "none", "typ": "JWT"}),
                                   b64({"name": name, "scope": scopes, "iat": now, "exp": now + seconds}))


def fake_identity_manager(route):
    """POST/DELETE /identity-manager/api/v2/auth/token as on a device (gotchas #121: a wrong password -> 400)."""
    req = route.request
    if req.method == "DELETE":
        return route.fulfill(status=204, body="")
    body = req.post_data_json or {}
    name = body.get("name")
    if name in IDM_USERS and body.get("password") == "secret-" + name:
        return route.fulfill(status=201, content_type="application/json",
                             body=json.dumps({"access_token": fake_token(name, IDM_USERS[name], 3600), "token_type": "Bearer"}))
    route.fulfill(status=400, content_type="application/json",     # as ctrlX OS 4.6 answers (X7, X3, 2026-11-13)
                  body=json.dumps({"type": "BadRequest", "title": "HTTP client error", "status": 400,
                                   "detail": "Bad request (400)", "mainDiagnosisCode": "080E0200",
                                   "detailedDiagnosisCode": "0C7A0202", "dynamicDescription": "Invalid credentials"}))


def page_shot(ui, page, name):
    path = ui.out + "/{}-{}.png".format(ui.prefix, name)
    page.screenshot(path=path)
    ui.shots.append(path)


def log_in(page, name, password):
    page.fill("#login-user", name)
    page.fill("#login-password", password)
    page.click("#login-submit")


def wait_text(page, element_id, text, timeout=15000):
    page.wait_for_function("([id, t]) => (document.getElementById(id) || {}).textContent?.includes(t)",
                           arg=[element_id, text], timeout=timeout)


def open_account(page, user):
    """The user button (between light/dark and help) -> the account part of the login dialog: who, Log out."""
    assert page.get_attribute("#btn-user", "title") == "Logged in as " + user
    page.click("#btn-user")
    page.locator("#login-account:not([hidden])").wait_for()
    assert page.inner_text("#account-user") == "Logged in as " + user
    assert page.locator("#login-form").is_hidden() and page.locator("#login-cancel").is_hidden()


def login(ui):
    """Opened without the ctrlX menu (an IXON web view, a bookmark): no token. Setting access.anonymousView off (the
    default): GET /public/v1/status -> 404, kit.js shows its login screen - a wrong password, a user without permission,
    log in, the user button's account dialog with Log out, a 401 -> the login again. On: the anonymous view (view only,
    /public/v1), the user button offers the login, Log out goes back to it; switched off while viewing -> the login.
    Each in a new tab: sessionStorage is per tab, so it has no token."""
    original = ui.api("GET", "/settings", as_admin=True)
    ui.allow_http(400, 401, 403, 404)
    pages = []

    def tab():
        p = ui.new_page()
        p.route("**" + IDM_PATH, fake_identity_manager)
        pages.append(p)
        return p
    try:
        # ---- setting off (default): the login screen, nothing to cancel to
        page = tab()
        page.goto(ui.app.base + "/", wait_until="load")
        dialog = page.locator("#login-dialog[open]")
        dialog.wait_for()
        assert "login-required" in dialog.get_attribute("class"), "no anonymous view: the page stays covered"
        assert page.locator("#login-cancel").is_hidden() and page.locator("#login-notice").is_hidden()
        assert page.inner_text("#login-title") == "Shape Detector"
        page.evaluate("""() => { window.__loginCloses = 0;
            document.getElementById('login-dialog').addEventListener('close', () => window.__loginCloses++); }""")
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")                     # the second one closed it in Chromium (gotchas #133)
        page.wait_for_timeout(300)                        # a close event would have come in
        assert page.evaluate("window.__loginCloses") == 0, "Esc must not close a required login (not even for a moment)"
        assert dialog.is_visible(), "Esc must not close a required login"
        page_shot(ui, page, "login")
        log_in(page, "kit-view", "wrong")
        wait_text(page, "login-error", "Wrong user name or password")
        assert page.input_value("#login-password") == "", "the password field is emptied"
        page_shot(ui, page, "login-wrong")
        log_in(page, "kit-none", "secret-kit-none")
        wait_text(page, "login-error", "no permission for Shape Detector")
        page_shot(ui, page, "login-no-permission")
        page.evaluate("Kit.setTheme('dark', false)")
        page_shot(ui, page, "login-dark")
        page.evaluate("Kit.setTheme('light', false)")
        log_in(page, "kit-view", "secret-kit-view")
        dialog.wait_for(state="detached")
        page.wait_for_selector('body[data-ui-ready="true"]')
        assert page.inner_text("#role") == "View only"
        storage = page.evaluate("JSON.stringify([Object.entries(sessionStorage), Object.entries(localStorage)])")
        assert "secret-" not in storage, "the password must never be stored"
        assert page.evaluate("sessionStorage.getItem('{}Source')".format(TOKEN_KEY)) == "login"
        page.click("#btn-help")
        assert page.locator("#help-menu #btn-logout").count() == 0, "Log out is in the user button's dialog now"
        page.keyboard.press("Escape")
        open_account(page, "kit-view")
        assert "not change anything" in page.inner_text("#account-role")
        page_shot(ui, page, "account")
        page.click("#btn-logout")                          # the login screen again, visible (not <body> hidden)
        page.locator("#login-user").wait_for()
        assert page.locator("#login-cancel").is_hidden() and page.locator("#btn-user").is_hidden()
        assert page.evaluate("sessionStorage.getItem({})".format(json.dumps(TOKEN_KEY))) is None
        log_in(page, "kit-view", "secret-kit-view")
        dialog.wait_for(state="detached")
        page.wait_for_selector("#role:not([hidden])")
        # the token expires: 401 -> the login again, with a notice
        page.evaluate("sessionStorage.setItem({}, {})".format(json.dumps(TOKEN_KEY),
                                                              json.dumps(fake_token("kit-view", IDM_USERS["kit-view"], -60))))
        page.reload(wait_until="load")
        dialog.wait_for()
        wait_text(page, "login-notice", "Session expired")
        assert page.evaluate("sessionStorage.getItem({})".format(json.dumps(TOKEN_KEY))) is None, "the expired token is gone"
        page_shot(ui, page, "session-expired")
        log_in(page, "kit-operate", "secret-kit-operate")
        dialog.wait_for(state="detached")
        page.wait_for_function("document.getElementById('role').textContent === 'Operator'")
        page.close()

        # ---- setting on: the anonymous view (public routes only): "View only" pill, the user button logs in
        settings = json.loads(json.dumps(original))
        settings["access"]["anonymousView"] = True
        ui.api("PUT", "/settings", settings, as_admin=True)
        page = tab()
        api_calls = []
        page.on("request", lambda r: api_calls.append(r.url) if "/api/v1/" in r.url else None)
        page.goto(ui.app.base + "/", wait_until="load")
        page.wait_for_selector('body[data-ui-ready="true"]')
        page.locator("#cam-pill", has_text="Camera:").wait_for()                                  # from /public/v1
        page.locator("#library-body tr", has_text="Square").wait_for(state="attached")
        assert page.evaluate("Kit.anonymous") is True and page.locator("#login-dialog[open]").count() == 0
        assert page.inner_text("#role") == "View only" and page.locator("#role").is_visible()
        assert page.locator("#btn-user").is_visible() and page.get_attribute("#btn-user", "title") == "Log in"
        assert page.locator("#btn-settings").is_hidden()
        order = page.evaluate("[...document.querySelector('.topbar-right').children].filter(n => !n.hidden)"
                              ".map(n => n.id || n.className)")
        assert order[-4:] == ["topbar-sep", "btn-theme", "btn-user", "menu-wrap"], order
        assert not api_calls, "the anonymous view uses /public/v1 only: " + ", ".join(api_calls[:3])
        page.click("#tabs a[href='#patterns']")
        page.locator("#library-body tr", has_text="Square").wait_for()
        assert page.locator("#btn-new-pattern").is_hidden() and page.locator("#library-body input[type=checkbox]:enabled").count() == 0
        page_shot(ui, page, "anonymous")
        size = page.viewport_size
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        assert page.locator("#btn-user").is_visible()
        page_shot(ui, page, "anonymous-narrow")
        page.set_viewport_size(size)
        page.click("#btn-user")                            # the login as an offer: Cancel / Esc keep the view
        dialog = page.locator("#login-dialog[open]")
        dialog.wait_for()
        assert page.locator("#login-cancel").is_visible() and page.locator("#login-account").is_hidden()
        assert "login-required" not in dialog.get_attribute("class")
        page_shot(ui, page, "anonymous-login")
        page.keyboard.press("Escape")
        dialog.wait_for(state="detached")
        page.click("#btn-user")
        log_in(page, "kit-operate", "secret-kit-operate")
        dialog.wait_for(state="detached")
        page.wait_for_function("document.getElementById('role').textContent === 'Operator'")
        assert page.evaluate("Kit.anonymous") is False
        page.wait_for_function("document.getElementById('btn-user').title === 'Logged in as kit-operate'")
        open_account(page, "kit-operate")
        page.click("#account-close")
        dialog.wait_for(state="detached")
        open_account(page, "kit-operate")
        page.click("#btn-logout")                          # back to the anonymous view
        page.wait_for_function("Kit.anonymous === true && document.getElementById('btn-user').title === 'Log in'")
        page.wait_for_function("document.getElementById('role').textContent === 'View only'")
        assert page.evaluate("sessionStorage.getItem({})".format(json.dumps(TOKEN_KEY))) is None
        # ---- switched off while someone views: the next status poll (5 s) -> the login screen
        settings["access"]["anonymousView"] = False
        ui.api("PUT", "/settings", settings, as_admin=True)
        page.locator("#login-dialog.login-required[open]").wait_for(timeout=20000)
        wait_text(page, "login-notice", "switched off")
        page_shot(ui, page, "anonymous-off")
    finally:
        ui.api("PUT", "/settings", original, as_admin=True)
        for p in pages:
            if not p.is_closed():
                p.close()
