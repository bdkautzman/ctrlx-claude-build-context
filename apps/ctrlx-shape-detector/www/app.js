// Shape Detector web UI - this app's page. Plain JS, no build step, no CDN (devices are often offline).
// The shared parts (token + API calls, roles, settings drawer, help menu + tutorial, About, light/dark, the login
// screen) are in kit.js - see the list at its top. Roles: view < operate < configure (GET /status says which one the
// user has). Images are API data too: they are fetched with the token (apiBlob, Kit.fetchApi) and shown through
// object URLs.
//
// Coordinates everywhere: image (sensor) pixels, x right, y down, (0, 0) = center of the top-left pixel; angles in
// degrees, clockwise on the screen positive. The SVG overlays use these coordinates directly (viewBox).
"use strict";

(function () {
  const { $, el, api, can, showBanner } = Kit;
  const SVG_NS = "http://www.w3.org/2000/svg";
  const COLORS = ["#3ddc84", "#4fc3f7", "#ffb74d", "#f48fb1", "#ce93d8", "#fff176", "#80cbc4", "#ff8a65"];
  const autoColor = (pid) => COLORS[((pid || 1) - 1) % COLORS.length];
  // a pattern's color: its own (chosen in the editor) or the palette's by its number
  const colorOf = (pid) => { const p = byId.get(pid); return (p && p.color) || autoColor(pid); };
  const SHAPE_TEXT = { rect: "Rectangle", circle: "Circle", polygon: "Polygon" };

  // binary data (images) -> {status, blob, headers}; 204 -> blob null. kit.js adds the token and shows the login
  // again on a 401 (the next call waits there until the login is done)
  async function apiBlob(path) {
    const res = await Kit.fetchApi(path, { cache: "no-store" });
    if (res.status === 204) return { status: 204, blob: null, headers: res.headers };
    if (!res.ok) { const err = new Error(res.statusText); err.status = res.status; throw err; }
    return { status: res.status, blob: await res.blob(), headers: res.headers };
  }
  function errText(e) {
    const d = e && e.data;
    return (d && (d.errors && d.errors.join("; "))) || (d && d.detail) || (e && e.message) || String(e);
  }

  // ---- helpers -------------------------------------------------------------
  function svg(tag, attrs, text) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function icon(id) { const s = svg("svg", { class: "ic" }); s.append(svg("use", { href: "#" + id })); return s; }
  // the device's own time (ISO 8601 with its offset), like the Data Layer node and a PLC log - not the browser's zone
  function fmtTime(iso) {
    if (!iso) return "–";
    const m = /T(\d\d:\d\d:\d\d(\.\d+)?)/.exec(iso);
    return m ? m[1] : iso;
  }
  function fmtMs(ms) { return ms === null || ms === undefined ? "–" : (ms >= 1000 ? (ms / 1000).toFixed(2) + " s" : Math.round(ms) + " ms"); }
  const fix = (v, d) => (v === null || v === undefined || !isFinite(v) ? "–" : Number(v).toFixed(d));
  const SOURCES = { ui: "Web UI", plc: "PLC command", continuous: "Continuous" };
  function resultState(r) { return r.error ? "error" : (r.ok ? "ok" : "none"); }
  function setPressed(btn, on) { btn.setAttribute("aria-pressed", on ? "true" : "false"); }
  const SYMMETRY_TEXT = (n) => (n === 0 ? "round" : n === 1 ? "none" : n + "-fold (" + Math.round(360 / n) + "°)");

  // a found object's pose -> function mapping pattern-frame points to the image: q = t + s R(a) M p
  function poseFn(o) {
    const a = o.angle * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), k = o.scale || 1, m = o.mirrored ? -1 : 1;
    return ([px, py]) => [o.x + k * (c * m * px - s * py), o.y + k * (s * m * px + c * py)];
  }
  // dots as one path: "M x y h0" segments with round caps
  function dotsPath(points) { return points.map(([x, y]) => "M" + x.toFixed(1) + " " + y.toFixed(1) + "h0").join(""); }

  // draw found objects into an overlay: area (box, circle or polygon), edge dots, cross, 0-degree arrow, label.
  // items: [{o, n}] (n = the object's number in its result); pat(o) -> its pattern listing (color, taught)
  const numbered = (objects) => objects.map((o, i) => ({ o, n: i + 1 }));
  // a pattern with several views: the outline and box of the view an object was found with
  const taughtOf = (taught, view) => (taught && taught.views && taught.views[(view || 1) - 1]) || taught;
  // withNumbers: "1 Name" (a result), else "Name 0.98" (a test); withNames false: only the number
  function drawObjects(ov, items, pat, scale, withNumbers, withNames = true) {
    items.forEach(({ o, n }) => {
      const found = pat(o);
      const p = found && Object.assign({}, found, { taught: taughtOf(found.taught, o.view) });
      const color = (p && p.color) || colorOf(o.pattern);
      const T = poseFn(o);
      const g = svg("g", { class: "obj", style: "--c:" + color });
      let half = 20 * scale;
      if (p && p.taught) {
        const box = (p.taught.area || p.taught.box).map(T);
        g.append(svg("polygon", { class: "obj-box", points: box.map((q) => q.join(",")).join(" ") }));
        g.append(svg("path", { class: "obj-edges", d: dotsPath(p.taught.outline.map(T)) }));
        const w = Math.hypot(p.taught.box[1][0] - p.taught.box[0][0], p.taught.box[1][1] - p.taught.box[0][1]);
        half = 0.35 * w * (o.scale || 1);
      }
      const cs = 7 * scale;
      g.append(svg("path", { class: "obj-cross", d: `M${o.x - cs} ${o.y}H${o.x + cs}M${o.x} ${o.y - cs}V${o.y + cs}` }));
      const tip = poseFn(Object.assign({}, o, { mirrored: false, scale: 1 }))([half, 0]);
      const a = o.angle * Math.PI / 180, hs = 6 * scale;
      const back = (da) => [tip[0] - hs * Math.cos(a + da), tip[1] - hs * Math.sin(a + da)];
      const [b1, b2] = [back(0.5), back(-0.5)];
      g.append(svg("path", { class: "obj-arrow", d: `M${o.x} ${o.y}L${tip[0]} ${tip[1]}M${b1[0]} ${b1[1]}L${tip[0]} ${tip[1]}L${b2[0]} ${b2[1]}` }));
      const name = [o.name || (p && p.name), o.viewName].filter(Boolean).join(" · ");
      const label = !withNumbers ? name + " " + fix(o.score, 3) : withNames ? n + " " + name : String(n);
      const fs = 12 * scale, pad = 3 * scale;
      const tw = label.length * fs * 0.6 + 2 * pad;
      const tx = o.x + 8 * scale, ty = o.y + 8 * scale;
      g.append(svg("rect", { class: "obj-tag", x: tx, y: ty, width: tw, height: fs + 2 * pad, rx: 3 * scale }));
      g.append(svg("text", { class: "obj-text", x: tx + pad, y: ty + pad + fs * 0.85, "font-size": fs }, label));
      ov.append(g);
    });
  }

  // an <img> + <svg> overlay on a stage: the overlay covers the image exactly, viewBox in image pixels
  function placeOverlayOn(img, ov, width, height) {
    if (img.hidden || !width) { ov.replaceChildren(); return false; }
    ov.style.left = img.offsetLeft + "px";
    ov.style.top = img.offsetTop + "px";
    ov.style.width = img.clientWidth + "px";
    ov.style.height = img.clientHeight + "px";
    ov.setAttribute("viewBox", "-0.5 -0.5 " + width + " " + height);
    ov.setAttribute("preserveAspectRatio", "none");
    return true;
  }
  function setImageOn(img, placeholder, stage, blob, urlHolder, after) {
    const url = URL.createObjectURL(blob);
    return new Promise((resolve) => {
      img.onload = () => {
        if (urlHolder.url) URL.revokeObjectURL(urlHolder.url);
        urlHolder.url = url; img.hidden = false; placeholder.hidden = true; stage.classList.remove("empty");
        after(); resolve();
      };
      img.onerror = () => { URL.revokeObjectURL(url); resolve(); };
      img.src = url;
    });
  }

  // ---- state ------------------------------------------------------------------
  let det = null;                 // last /detector answer
  let tabs = null;                // Kit.setupTabs
  let library = { revision: -1, patterns: [], selected: [] };
  const byId = new Map();
  let shown = null;               // {kind: "result"|"live", result?, width, height}
  let viewSeq = 0;                // sequence pinned from the history (0 = follow the newest)
  let historySeq = -1;            // newest sequence in the history list
  const imgUrl = { url: null };

  async function refreshStatus() {
    const s = await Kit.refreshStatus();   // title, version, role pill, [data-role] elements, colors
    if (!s) return;
    renderLibrary();
  }

  // ---- pattern library ------------------------------------------------------------
  async function refreshLibrary() {
    let lib;
    try { lib = await api("GET", "/patterns"); } catch (e) { return; }
    library = lib;
    byId.clear();
    for (const p of lib.patterns) byId.set(p.id, p);
    $("patterns-tab-count").textContent = String(lib.patterns.length);
    $("patterns-tab-count").hidden = !lib.patterns.length;
    renderLibrary();
    renderObjects();                                 // colors, edit buttons, the pattern filter
    drawOverlay();
  }
  const selectedIds = () => (library.selected && library.selected.length ? library.selected : library.patterns.map((p) => p.id));

  function thumbSvg(p) {
    const s = svg("svg", { class: "shape-thumb", viewBox: "0 0 64 48", "aria-hidden": "true" });
    if (!p.taught) return s;
    const area = p.taught.area || p.taught.box;
    const pts = area.concat(p.taught.outline);
    const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const k = Math.min(56 / Math.max(1, x1 - x0), 40 / Math.max(1, y1 - y0));
    const map = ([x, y]) => [32 + (x - (x0 + x1) / 2) * k, 24 + (y - (y0 + y1) / 2) * k];
    s.append(svg("polygon", { class: "thumb-box", points: area.map(map).map((q) => q.join(",")).join(" ") }));
    s.append(svg("path", { class: "thumb-edges", d: dotsPath(p.taught.outline.map(map)), style: "stroke:" + colorOf(p.id) }));
    return s;
  }

  // the table's columns: key, title, cls, sort (sortable: value(p)), text (sorted A -> Z first), def (shown by
  // default), fixed (always shown); cell(p, ctx) -> text or node. Which are shown: this browser (localStorage)
  const fmtDate = (iso) => (iso ? iso.slice(0, 10) + " " + fmtTime(iso) : "–");
  const PCOLS = [
    { key: "use", title: "Detect", cls: "use", def: true, sort: true, value: (p, c) => (c.use.has(p.id) ? 0 : 1),
      cell: (p, c) => {
        const cb = el("input", { type: "checkbox", "aria-label": "Detect " + p.name });
        cb.checked = c.use.has(p.id);
        cb.disabled = !c.conf;
        cb.onchange = () => saveSelection();
        cb.dataset.id = String(p.id);
        return cb;
      } },
    { key: "id", title: "#", cls: "num", def: true, sort: true, value: (p) => p.id, cell: (p) => String(p.id) },
    { key: "thumb", title: "Shape", def: true, cell: (p) => thumbSvg(p) },
    { key: "color", title: "Color", def: false, sort: true, text: true, value: (p) => colorOf(p.id),
      cell: (p) => el("span", { class: "color-cell" }, el("span", { class: "swatch", style: "background:" + colorOf(p.id) }),
        document.createTextNode(p.color ? p.color : "automatic")) },
    { key: "name", title: "Name", fixed: true, sort: true, text: true, value: (p) => p.name,
      cell: (p) => {
        const box = el("span", {}, el("span", { class: "pat-name", text: p.name }));
        const n = 1 + (p.examples || []).length, v = (p.views || []).length;
        if (n > 1) box.append(el("div", { class: "muted small", text: (v > 1 ? v + " views · " : "") + n + " examples" }));
        if (p.error) box.append(el("div", { class: "error small", text: p.error }));
        return box;
      } },
    { key: "area", title: "Area", def: false, sort: true, text: true, value: (p) => SHAPE_TEXT[p.shape || "rect"],
      cell: (p) => SHAPE_TEXT[p.shape || "rect"] + (p.rect ? " " + Math.round(p.rect.width) + " × " + Math.round(p.rect.height) : "") },
    { key: "method", title: "Method", def: true, sort: true, text: true, value: (p) => (p.method === "gray" ? "Gray values" : "Edges"),
      cell: (p) => (p.method === "gray" ? "Gray values" : "Edges") },
    { key: "polarity", title: "Polarity", def: false, sort: true, text: true, value: (p) => p.polarity,
      cell: (p) => (p.polarity === "any" ? "Any" : "Same as taught") },
    { key: "contrast", title: "Edge contrast", cls: "num", def: false, sort: true,
      value: (p) => (p.contrast || (p.taught ? p.taught.contrast : null)),
      cell: (p) => (p.contrast ? fix(p.contrast, 0) : "auto" + (p.taught ? " (" + fix(p.taught.contrast, 0) + ")" : "")) },
    { key: "symmetry", title: "Symmetry", def: true, sort: true, value: (p) => p.symmetryUsed,
      cell: (p) => SYMMETRY_TEXT(p.symmetryUsed) + (p.symmetry === -1 ? " (auto)" : "") },
    { key: "angles", title: "Angles", def: true, sort: true, value: (p) => p.angleMax - p.angleMin,
      cell: (p) => (p.angleMax - p.angleMin >= 360 ? "all" : fix(p.angleMin, 0) + "…" + fix(p.angleMax, 0) + "°") },
    { key: "mirror", title: "Mirrored", def: false, sort: true, value: (p) => (p.mirror ? 1 : 0), cell: (p) => (p.mirror ? "also" : "no") },
    { key: "sizes", title: "Sizes", def: true, sort: true, value: (p) => (p.scale && p.scale.enabled ? p.scale.max - p.scale.min : 0),
      cell: (p) => (p.scale && p.scale.enabled ? p.scale.min + "–" + p.scale.max : "taught only") },
    { key: "minScore", title: "Min. score", cls: "num", def: true, sort: true, value: (p) => p.minScore, cell: (p) => fix(p.minScore, 2) },
    { key: "maxCount", title: "Max. objects", cls: "num", def: false, sort: true, value: (p) => p.maxCount, cell: (p) => String(p.maxCount) },
    { key: "region", title: "Search region", def: false, sort: true,
      value: (p) => (p.searchRegion ? p.searchRegion.width * p.searchRegion.height : null),
      cell: (p) => (p.searchRegion ? Math.round(p.searchRegion.width) + " × " + Math.round(p.searchRegion.height) + " at " +
        Math.round(p.searchRegion.x) + ", " + Math.round(p.searchRegion.y) : "whole image") },
    { key: "mask", title: "Mask strokes", cls: "num", def: false, sort: true, value: (p) => p.maskStrokes, cell: (p) => String(p.maskStrokes || 0) },
    { key: "points", title: "Edge points", cls: "num", def: false, sort: true, value: (p) => (p.taught ? p.taught.points[0] : null),
      cell: (p) => (p.taught ? String(p.taught.points[0]) : "–") },
    { key: "modified", title: "Changed", def: false, sort: true, text: true, value: (p) => p.modified || "", cell: (p) => fmtDate(p.modified) },
    { key: "actions", title: "", fixed: true, cls: "row-actions",
      cell: (p, c) => {
        const box = el("span", {});
        if (!c.conf) return box;
        const edit = el("button", { type: "button", class: "btn btn-small btn-with-icon", title: "Change the pattern" }, icon("i-pencil"), document.createTextNode("Edit"));
        edit.onclick = () => openEditor(p.id);
        const del = el("button", { type: "button", class: "btn btn-small btn-ghost btn-square", title: "Delete the pattern", "aria-label": "Delete " + p.name }, icon("i-trash"));
        del.onclick = () => deletePattern(p);
        box.append(edit, del);
        return box;
      } },
  ];
  const COLS_KEY = location.pathname.split("/").filter(Boolean)[0] + ".patternColumns";
  let colsShown = new Set(PCOLS.filter((c) => c.def).map((c) => c.key));
  try {
    const kept = JSON.parse(localStorage.getItem(COLS_KEY) || "null");
    if (Array.isArray(kept)) colsShown = new Set(kept.filter((k) => PCOLS.some((c) => c.key === k)));
  } catch (e) { /* storage blocked or broken: the defaults */ }
  const visibleCols = () => PCOLS.filter((c) => c.fixed || colsShown.has(c.key));
  const libSort = { key: null, dir: 1 };
  let libSorter = null;
  function buildLibraryHead() {
    const cols = visibleCols();
    if (libSort.key && !cols.some((c) => c.key === libSort.key)) libSort.key = null;
    $("library-head").replaceChildren(el("tr", {}, ...cols.map((c) => {
      const th = el("th", { class: c.cls || "", text: c.title });
      if (c.key === "actions") th.setAttribute("aria-label", "Actions");
      if (c.sort) { th.dataset.sort = c.key; if (c.text) th.dataset.text = ""; }
      return th;
    })));
    libSorter = Kit.setupSortable(document.querySelector("table.library"), libSort, renderLibrary);
  }
  function buildColumnsMenu() {
    const menu = $("cols-menu");
    const opts = PCOLS.filter((c) => !c.fixed).map((c) => {
      const cb = el("input", { type: "checkbox" });
      cb.checked = colsShown.has(c.key);
      cb.onchange = () => {
        if (cb.checked) colsShown.add(c.key); else colsShown.delete(c.key);
        try { localStorage.setItem(COLS_KEY, JSON.stringify([...colsShown])); } catch (e) { /* storage blocked */ }
        buildLibraryHead();
        renderLibrary();
      };
      return el("label", { class: "col-opt" }, cb, document.createTextNode(c.title));
    });
    const reset = el("button", { type: "button", class: "btn btn-small btn-ghost cols-reset", text: "Default columns" });
    reset.onclick = () => {
      colsShown = new Set(PCOLS.filter((c) => c.def).map((c) => c.key));
      try { localStorage.removeItem(COLS_KEY); } catch (e) { /* storage blocked */ }
      buildColumnsMenu(); buildLibraryHead(); renderLibrary();
    };
    menu.replaceChildren(...opts, reset);
  }
  function setColumnsMenu(open) {
    $("cols-menu").hidden = !open;
    $("btn-columns").setAttribute("aria-expanded", String(open));
    if (open) $("cols-menu").querySelector("input").focus();
  }

  function renderLibrary() {
    const body = $("library-body");
    if (!body) return;
    if (!libSorter) buildLibraryHead();
    const pats = library.patterns || [];
    $("library-count").textContent = pats.length ? "(" + pats.length + ")" : "";
    const chosen = library.selected || [];
    const missing = chosen.filter((id) => !byId.has(id));
    $("selection-note").textContent = !pats.length ? "No pattern taught yet." + (can("configure") ? " Start with New pattern." : "")
      : !chosen.length ? "Detection looks for all patterns (none is chosen on its own)."
      : "Detection looks for the checked patterns, in this order: " + chosen.filter((id) => byId.has(id)).map((id) => byId.get(id).name).join(", ") + "." +
        (missing.length ? " Missing: " + missing.join(", ") + "." : "");
    $("btn-export").disabled = !pats.length;
    const cols = visibleCols();
    if (!pats.length) { libSorter.show(); body.replaceChildren(el("tr", {}, el("td", { colspan: String(cols.length), class: "muted", text: "No patterns." }))); return; }
    const ctx = { use: new Set(selectedIds()), conf: can("configure") };
    const rows = libSorter.rows(pats, (a, b) => a.id - b.id, (p, key) => PCOLS.find((c) => c.key === key).value(p, ctx));
    body.replaceChildren(...rows.map((p) => {
      const tr = el("tr", {}, ...cols.map((c) => {
        const v = c.cell(p, ctx);
        return typeof v === "string" ? el("td", { class: c.cls || "", text: v }) : el("td", { class: c.cls || "" }, v);
      }));
      tr.dataset.id = String(p.id);
      return tr;
    }));
  }

  // ---- download / upload of patterns (one JSON file with their images) -------------------------
  function exportPatterns() {
    Kit.download("/patterns/export", "shape-detector-patterns.json").catch((e) => showBanner("Download failed: " + errText(e)));
  }
  async function importPatterns() {
    const file = $("import-file").files[0];
    $("import-file").value = "";
    if (!file) return;
    let doc = null;
    try { doc = JSON.parse(await file.text()); } catch (e) { showBanner("Not a pattern file: " + file.name + " is no JSON file."); return; }
    const items = doc && Array.isArray(doc.patterns) ? doc.patterns : null;
    if (!items || !items.length || doc.format !== "ctrlx-shape-detector.patterns") {
      showBanner("Not a pattern file of the Shape Detector: " + file.name);
      return;
    }
    const byName = new Map((library.patterns || []).map((p) => [p.name.toLowerCase(), p]));
    const lines = items.map((it) => {
      const name = it && it.pattern && it.pattern.name ? String(it.pattern.name) : "?";
      const old = byName.get(name.toLowerCase());
      return name + (old ? " - replaces pattern " + old.id : " - new");
    });
    const ok = await Kit.confirm({ title: "Upload " + items.length + (items.length === 1 ? " pattern?" : " patterns?"),
      text: "From " + file.name + ". A pattern with the same name is replaced (its number stays), the others are added.",
      items: lines, ok: "Upload" });
    if (!ok) return;
    $("btn-import").disabled = true;
    try {
      const r = await Kit.upload("POST", "/patterns/import", file);
      await refreshLibrary();
      showBanner("");
      for (const d of r.imported) flashRow(d.id);
    } catch (e) {
      showBanner("Upload failed: " + errText(e));
    } finally {
      $("btn-import").disabled = false;
    }
  }

  async function saveSelection() {
    const boxes = [...$("library-body").querySelectorAll("input[type=checkbox]")];
    const checked = boxes.filter((b) => b.checked).map((b) => Number(b.dataset.id));
    const ids = checked.length === boxes.length ? [] : checked;      // all checked = all, also patterns taught later
    if (!checked.length) { showBanner("Check at least one pattern."); renderLibrary(); return; }
    // keep the chosen order, new ones at the end
    const old = library.selected || [];
    const ordered = old.filter((id) => ids.includes(id)).concat(ids.filter((id) => !old.includes(id)));
    try {
      const r = await api("PUT", "/detection/patterns", { patterns: ordered });
      library.selected = r.selected;
    } catch (e) { showBanner("Selection not saved: " + errText(e)); }
    renderLibrary();
  }

  async function deletePattern(p) {
    const ok = await Kit.confirm({ title: "Delete pattern " + p.id + "?", text: "\"" + p.name + "\" is removed from the app data " +
      "(a saved configuration still has it).", ok: "Delete", danger: true });
    if (!ok) return;
    try { await api("DELETE", "/patterns/" + p.id); } catch (e) { showBanner("Not deleted: " + errText(e)); }
    if (ed.pid === p.id) closeEditor(true);
    refreshLibrary();
  }

  // ---- detector state ---------------------------------------------------------------
  const CAM_STATES = { connected: ["pill-ok", "connected"], connecting: ["pill-unknown", "connecting…"],
                       disconnected: ["pill-unknown", "disconnected"], error: ["pill-warn", "error"] };
  const view = () => (det && det.view) || {};
  async function refreshDetector() {
    let r;
    try { r = await api("GET", "/detector"); } catch (e) { return; }
    det = r;
    if (r.patternsRevision !== library.revision) refreshLibrary();
    const cam = r.camera || {};
    const info = cam.info || {};
    const [cls, word] = CAM_STATES[cam.state] || ["pill-unknown", cam.state || "?"];
    const pill = $("cam-pill");
    pill.className = "pill " + cls;
    pill.textContent = "Camera: " + (cam.state === "connected" ? (info.model || "connected") + (r.source === "simulated" ? " (simulated)" : "") : word);
    pill.title = cam.error || "Camera";
    renderCamera(r);
    setPressed($("btn-continuous"), r.continuous);
    $("btn-live").disabled = r.continuous;
    if (r.continuous && liveOn) stopLive();
    const last = r.last;
    if (last && !liveOn && !viewSeq && (!shown || shown.kind !== "result" || shown.result.sequence !== last.sequence)) {
      showResult(last);
    }
    if (last && last.sequence !== historySeq) refreshHistory();
    updateDownload();
  }

  // PNG only of the newest result (the only one with a full-size image), not while an older one or the live picture
  // is shown; the newest: what the status poll or the page's own Detect last returned, or the history's first row
  function updateDownload() {
    const last = det && det.last;
    const newest = Math.max(last ? last.sequence : 0, historySeq);
    $("btn-download").disabled = !last || !last.width || Boolean(viewSeq && viewSeq !== newest) || liveOn;
  }

  function renderCamera(r) {
    const cam = r.camera || {};
    const info = cam.info || {};
    const stats = cam.stats || {};
    const rows = [["State", cam.state + (r.source === "simulated" ? " · simulated" : "")]];
    if (info.model) rows.push(["Model", [info.vendor, info.model].filter(Boolean).join(" ")]);
    if (info.serial) rows.push(["Serial", info.serial + (info.firmware ? " · fw " + info.firmware : "")]);
    if (info.address) rows.push(["Address", info.address + (info.interface ? " (via " + info.interface + ")" : "")]);
    if (info.width && info.height) {
      $("stage").style.setProperty("--img-ratio", info.width + " / " + info.height);
      $("teach-stage").style.setProperty("--img-ratio", info.width + " / " + info.height);
    }
    if (info.width) rows.push(["Image", info.width + " × " + info.height + " · " + (info.pixelFormat || "?")]);
    if (info.exposureUs !== undefined && info.exposureUs !== null) rows.push(["Exposure / gain", Math.round(info.exposureUs) + " µs · " + info.gain]);
    if (info.acquisition) rows.push(["Acquisition", info.acquisition]);
    if (info.packetSize) rows.push(["Stream", "port " + info.streamPort + " · packets " + info.packetSize + " B" +
      (info.packetDelayUs !== undefined ? " · delay " + info.packetDelayUs + " µs" + (info.packetDelayAuto ? " (automatic)" : "") : "")]);
    rows.push(["Images", cam.frames + " received · " + cam.failures + " failed" +
      (stats.missingPackets ? " · " + stats.missingPackets + " packets missing" : "") +
      (stats.resentPackets ? " · " + stats.resentPackets + " resent" : "")]);
    $("camera-kv").replaceChildren(...rows.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: String(v) })]));
    $("camera-error").textContent = cam.error || "";
    $("camera-error").hidden = !cam.error;
    const warnings = info.warnings || [];
    $("camera-warnings").replaceChildren(...warnings.map((w) => el("li", { text: w })));
    $("camera-warnings").hidden = !warnings.length;
    const st = r.storage;
    let line = "Images are kept in RAM only (history).";
    if (st && st.target === "medium") {
      line = "Saving " + (st.save === "notfound" ? "images without objects" : "all images") + " to " + (st.path || "/media/" + st.medium) +
        ": " + st.state + (st.error ? " (" + st.error + ")" : "") + " · " + st.saved + " saved" +
        (st.dropped ? " · " + st.dropped + " not saved" : "") + (st.bytes ? " · " + Kit.fmtBytes(st.bytes) : "");
    }
    $("storage-line").textContent = line;
  }

  // ---- detector image + overlay ------------------------------------------------------
  function placeOverlay() {
    if (!shown || !placeOverlayOn($("img"), $("overlay"), shown.width, shown.height)) { $("overlay").replaceChildren(); return; }
    drawOverlay();
  }
  function drawOverlay() {
    const ov = $("overlay");
    ov.replaceChildren();
    if (!shown || shown.kind !== "result" || $("img").hidden) return;
    const scale = shown.width / Math.max(1, $("img").clientWidth);      // image pixels per screen pixel
    let items = numbered(shown.result.objects);
    if (objSel && objSel.sequence === shown.result.sequence) items = items.filter((it) => it.n === objSel.n);
    else if (onlyPattern !== null) items = items.filter((it) => it.o.pattern === onlyPattern);
    drawObjects(ov, items, (o) => byId.get(o.pattern), scale, true, namesOn);
  }

  // ---- what is shown: the names on the image (kept in this browser), the matches of one pattern (image and table,
  // until the page is loaded again). Only the page: detections and the Data Layer always have every object ----------
  const NAMES_KEY = location.pathname.split("/").filter(Boolean)[0] + ".imageNames";
  let namesOn = true;
  try { namesOn = localStorage.getItem(NAMES_KEY) !== "off"; } catch (e) { /* storage blocked */ }
  function showNames(on) {
    namesOn = on;
    setPressed($("btn-names"), on);
    $("btn-names").title = (on ? "Hide" : "Show") + " the pattern names on the image (the numbers stay)";
    drawOverlay();
  }
  function toggleNames() {
    showNames(!namesOn);
    try { localStorage.setItem(NAMES_KEY, namesOn ? "on" : "off"); } catch (e) { /* storage blocked */ }
  }

  let onlyPattern = null;         // number of the pattern whose matches are shown, null = all
  // the patterns to choose from: those the shown result was searched for (no result yet: the next one's)
  function filterOptions() {
    const r = curResult;
    const nameOf = (id) => (byId.has(id) ? byId.get(id).name : "Pattern " + id);
    const opts = r && r.patterns && r.patterns.length ? r.patterns.map((p) => ({ id: p.pattern, name: p.name || nameOf(p.pattern) }))
      : selectedIds().filter((id) => byId.has(id)).map((id) => ({ id, name: nameOf(id) }));
    if (onlyPattern !== null && !opts.some((o) => o.id === onlyPattern)) {
      if (byId.has(onlyPattern)) opts.push({ id: onlyPattern, name: nameOf(onlyPattern) });
      else onlyPattern = null;                       // deleted meanwhile
    }
    for (const o of opts) o.count = r ? r.objects.filter((q) => q.pattern === o.id).length : null;
    return opts;
  }
  const filterItems = () => [...$("filter-menu").querySelectorAll("[role=menuitemradio]")];
  function renderFilter() {
    const opts = filterOptions();
    const chosen = opts.find((o) => o.id === onlyPattern);
    $("filter-label").textContent = chosen ? chosen.name : "All patterns";
    $("btn-filter").classList.toggle("on", Boolean(chosen));
    $("btn-filter").disabled = !opts.length;
    if (!opts.length) setFilterMenu(false);
    const all = [{ id: null, name: "All patterns", count: curResult ? curResult.objects.length : null }, ...opts];
    const items = filterItems();
    const key = JSON.stringify(all.map((o) => [o.id, o.name, o.id === null ? "" : colorOf(o.id)]));
    const same = $("filter-menu").dataset.key === key;    // only new counts: keep the buttons (open menu, continuous detection)
    const buttons = same ? items : all.map((o) => {
      const b = el("button", { type: "button", role: "menuitemradio" },
        ...(o.id === null ? [] : [el("span", { class: "swatch", style: "background:" + colorOf(o.id) })]),
        el("span", { class: "pick-name", text: o.name }), el("span", { class: "pick-count" }));
      b.onclick = () => { setFilterMenu(false); $("btn-filter").focus(); showOnly(o.id); };
      return b;
    });
    all.forEach((o, i) => {
      buttons[i].setAttribute("aria-checked", String(o.id === onlyPattern));
      buttons[i].querySelector(".pick-count").textContent = o.count === null ? "" : String(o.count);
    });
    if (same) return;
    const at = items.indexOf(document.activeElement);
    $("filter-menu").replaceChildren(...buttons);
    $("filter-menu").dataset.key = key;
    if (at >= 0) buttons[Math.min(at, buttons.length - 1)].focus();
  }
  function setFilterMenu(open) {
    $("filter-menu").hidden = !open;
    $("btn-filter").setAttribute("aria-expanded", String(open));
    if (open) (filterItems().find((b) => b.getAttribute("aria-checked") === "true") || filterItems()[0]).focus();
  }
  function showOnly(id) {
    onlyPattern = id;
    objSel = null;
    renderObjects();
    drawOverlay();
  }

  // ---- the result table: sorted by a click on a column title, a click on a row shows only that object ----------
  const resSort = { key: null, dir: 1 };
  const resTable = Kit.setupSortable(document.querySelector("table.objects"), resSort, () => renderObjects());
  let curResult = null;           // the result in the table
  // the selected object: {sequence, n, pattern, x, y}. A newer result keeps it on the object of the same pattern
  // nearest to it (continuous detection: the same part stays selected while it moves a little)
  let objSel = null;
  const SEL_FOLLOW_PX = 25;
  function followSelection(r) {
    if (!objSel || objSel.sequence === r.sequence) return;
    let best = null, bestD = SEL_FOLLOW_PX;
    r.objects.forEach((o, i) => {
      const d = Math.hypot(o.x - objSel.x, o.y - objSel.y);
      if (o.pattern === objSel.pattern && d <= bestD) { best = i; bestD = d; }
    });
    objSel = best === null ? null
      : { sequence: r.sequence, n: best + 1, pattern: objSel.pattern, x: r.objects[best].x, y: r.objects[best].y };
  }
  function selectObject(n) {
    const r = curResult;
    if (!r) return;
    if (objSel && objSel.sequence === r.sequence && objSel.n === n) objSel = null;
    else { const o = r.objects[n - 1]; objSel = { sequence: r.sequence, n, pattern: o.pattern, x: o.x, y: o.y }; }
    renderObjects();
    drawOverlay();
  }
  function editPattern(pid) {
    if (tabs) tabs.show("patterns"); else location.hash = "#patterns";
    openEditor(pid);
  }
  // the View column: only while a pattern with several views is searched for (and not filtered out) - not depending on
  // what was found, so the columns stay as they are from result to result
  function hasViews(r, listed) {
    const several = (id) => { const p = byId.get(id); return Boolean(p && p.views && p.views.length > 1); };
    return listed.some((o) => o.viewName) || Boolean(r && (r.patterns || []).some((p) =>
      (onlyPattern === null || p.pattern === onlyPattern) && several(p.pattern)));
  }
  function renderObjects() {
    const r = curResult;
    const body = $("objects-body");
    const sel = objSel && r && objSel.sequence === r.sequence ? objSel.n : 0;
    renderFilter();
    const only = onlyPattern !== null;
    const listed = (r ? r.objects : []).map((o, i) => Object.assign({}, o, { i: i + 1 })).filter((o) => !only || o.pattern === onlyPattern);
    $("sel-note").hidden = !sel && !(only && r && r.objects.length);
    if (sel) $("sel-text").textContent = "Only object " + sel + " (" + r.objects[sel - 1].name + ") on the image.";
    else if (only && r) $("sel-text").textContent = "Only " + $("filter-label").textContent + ": " + listed.length + " of " + r.objects.length + " objects.";
    const views = hasViews(r, listed);
    $("th-view").hidden = !views;
    if (!views && resSort.key === "viewName") resSort.key = null;
    if (!listed.length) {
      resTable.show();
      body.replaceChildren(el("tr", {}, el("td", { colspan: views ? "7" : "6", class: "muted", text: !r ? "No result yet." : r.error ? "No detection."
        : only && r.objects.length ? "None of this pattern found." : "No object found." })));
      return;
    }
    const conf = can("configure");
    const rows = resTable.rows(listed, (a, b) => a.i - b.i);
    body.replaceChildren(...rows.map((o) => {
      const name = el("td", { class: "pat-cell" }, el("span", { class: "swatch", style: "background:" + colorOf(o.pattern) }),
        document.createTextNode(o.name + (o.mirrored ? " (mirrored)" : "") + (o.scale && Math.abs(o.scale - 1) > 1e-6 ? " ×" + fix(o.scale, 3) : "")));
      if (conf && byId.has(o.pattern)) {
        const pen = el("button", { type: "button", class: "tool pen", title: "Edit pattern " + o.pattern + " (" + o.name + ")",
          "aria-label": "Edit pattern " + o.name }, icon("i-pencil"));
        pen.onclick = (ev) => { ev.stopPropagation(); editPattern(o.pattern); };
        pen.onkeydown = (ev) => ev.stopPropagation();
        name.append(pen);
      }
      const tr = el("tr", { tabindex: "0", class: "clickable" + (o.i === sel ? " selected" : ""), "aria-selected": String(o.i === sel),
        title: o.i !== sel ? "Show only this object on the image" : only ? "Click again to show all of this pattern" : "Click again to show all objects" },
        el("td", { class: "num", text: String(o.i) }), name,
        ...(views ? [el("td", { class: "view-cell", text: o.viewName || "–", ...(o.viewName ? { title: o.viewName } : {}) })] : []),
        el("td", { class: "num", text: fix(o.x, 2) }), el("td", { class: "num", text: fix(o.y, 2) }),
        el("td", { class: "num", text: fix(o.angle, 2) + "°" }), el("td", { class: "num", text: fix(o.score, 3) }));
      tr.onclick = () => selectObject(o.i);
      tr.onkeydown = (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); selectObject(o.i); } };
      return tr;
    }));
  }

  async function showResult(result) {
    shown = { kind: "result", result, width: result.width, height: result.height };
    renderResult(result);
    if (result.width) {
      try {
        const { blob } = await apiBlob("/images/" + result.sequence + "/display");
        if (shown.kind === "result" && shown.result.sequence === result.sequence) {
          await setImageOn($("img"), $("placeholder"), $("stage"), blob, imgUrl, placeOverlay);
        }
      } catch (e) { /* dropped from the history meanwhile */ }
    } else {          // the detection got no image (camera error): don't leave the previous one on screen
      $("img").hidden = true;
      $("placeholder").hidden = false;
      $("placeholder").textContent = "No image: " + (result.error || "unknown error");
      placeOverlay();
    }
    const parts = ["#" + result.sequence];
    if (result.width) parts.push(result.width + " × " + result.height + " " + result.pixelFormat);
    if (result.grabMs !== null && result.grabMs !== undefined) parts.push("image " + fmtMs(result.grabMs));
    parts.push("detection " + fmtMs(result.detectMs));
    if (result.saved) parts.push("saved to the medium");
    $("img-info").textContent = parts.join(" · ");
  }

  function renderResult(r) {
    const state = resultState(r);
    const badge = $("result-badge");
    badge.className = "badge result-badge badge-" + { ok: "ok", none: "warn", error: "err" }[state];
    badge.textContent = { ok: r.count + (r.count === 1 ? " OBJECT" : " OBJECTS"), none: "NOTHING FOUND", error: "ERROR" }[state];
    followSelection(r);
    curResult = r;
    renderObjects();
    $("result-error").textContent = r.error || "";
    $("result-error").hidden = !r.error;
    const warnings = r.error ? [] : (r.warnings || []);
    $("result-warnings").replaceChildren(...warnings.map((w) => el("li", { text: w })));
    $("result-warnings").hidden = !warnings.length;
    $("r-seq").textContent = "#" + r.sequence;
    $("r-source").textContent = SOURCES[r.source] || r.source;
    $("r-time").textContent = fmtTime(r.timestamp);
    $("r-duration").textContent = fmtMs(r.durationMs) + (r.grabMs !== null && r.grabMs !== undefined ? " (image " + fmtMs(r.grabMs) + ", detection " + fmtMs(r.detectMs) + ")" : "");
    $("r-patterns").textContent = (r.patterns || []).map((p) => (p.name || "#" + p.pattern) + (p.error ? " (error)" : " " + fmtMs(p.ms))).join(" · ") || "–";
    const viewing = viewSeq && det && det.last && viewSeq !== det.last.sequence;
    $("viewing-note").hidden = !viewSeq;
    $("viewing-text").textContent = viewSeq ? "Showing result #" + viewSeq + " from the history" + (viewing ? "" : " (the newest)") : "";
  }

  // ---- detect / continuous / live ------------------------------------------------------
  async function doDetect() {
    const btn = $("btn-detect");
    btn.disabled = true;
    viewSeq = 0;
    if (liveOn) stopLive();
    try {
      const r = await api("POST", "/detect", { wait: true });
      if (det) det.last = r;                       // the newest before the next status poll says so
      await showResult(r);
      refreshHistory();
    } catch (e) {
      showBanner("Detection failed: " + errText(e));
    } finally {
      btn.disabled = false;
    }
  }

  async function toggleContinuous() {
    const on = $("btn-continuous").getAttribute("aria-pressed") !== "true";
    viewSeq = 0;
    try { await api("POST", "/continuous", { enabled: on }); setPressed($("btn-continuous"), on); }
    catch (e) { showBanner("Continuous detection: " + errText(e)); }
    refreshDetector();
  }

  let liveOn = false, liveSeq = 0, liveTimer = null;
  function startLive() {
    liveOn = true;
    viewSeq = 0;
    updateDownload();
    setPressed($("btn-live"), true);
    $("btn-live").classList.add("live-on");
    $("viewing-note").hidden = true;
    liveSeq = 0;
    liveTick();
  }
  function stopLive() {
    liveOn = false;
    clearTimeout(liveTimer);
    updateDownload();
    setPressed($("btn-live"), false);
    $("btn-live").classList.remove("live-on");
    if (det && det.last) showResult(det.last);
  }
  async function liveTick() {
    if (!liveOn) return;
    const interval = Math.max(150, (view().liveIntervalMs || 500) / 2);
    try {
      const res = await apiBlob("/live?after=" + liveSeq);
      if (res.blob && liveOn) {
        liveSeq = Number(res.headers.get("X-Live-Seq")) || liveSeq + 1;
        shown = { kind: "live", width: Number(res.headers.get("X-Image-Width")), height: Number(res.headers.get("X-Image-Height")) };
        await setImageOn($("img"), $("placeholder"), $("stage"), res.blob, imgUrl, placeOverlay);
        $("img-info").textContent = "Live " + shown.width + " × " + shown.height + " · nothing detected · frame " + liveSeq;
      }
    } catch (e) {
      if (e.status === 403) { stopLive(); return; }
    }
    if (liveOn) liveTimer = setTimeout(liveTick, interval);
  }

  // ---- history --------------------------------------------------------------------
  const thumbs = new Map();       // sequence -> object URL
  function objectsSummary(r) {
    const counts = new Map();
    for (const o of r.objects) counts.set(o.name, (counts.get(o.name) || 0) + 1);
    return [...counts].map(([n, c]) => n + (c > 1 ? " ×" + c : "")).join(" · ");
  }
  const histSort = { key: null, dir: 1 };
  const histTable = Kit.setupSortable(document.querySelector("table.history"), histSort, () => renderHistory());
  let histList = [];
  async function refreshHistory() {
    let list;
    try { list = await api("GET", "/history"); } catch (e) { return; }
    histList = list;
    historySeq = list.length ? list[0].sequence : 0;
    $("history-count").textContent = list.length ? "(" + list.length + ")" : "";
    $("history-tab-count").textContent = String(list.length);
    $("history-tab-count").hidden = !list.length;
    const keep = new Set(list.map((r) => r.sequence));
    for (const [seq, url] of thumbs) if (!keep.has(seq)) { URL.revokeObjectURL(url); thumbs.delete(seq); }
    renderHistory();
  }
  function renderHistory() {
    const list = histList;
    const body = $("history-body");
    if (!list.length) { histTable.show(); body.replaceChildren(el("tr", {}, el("td", { colspan: "6", class: "muted", text: "No results yet." }))); return; }
    const rows = histTable.rows(list, (a, b) => b.sequence - a.sequence,
      (r, key) => (key === "source" ? SOURCES[r.source] || r.source : key === "count" ? (r.error ? null : r.count) : r[key]));
    body.replaceChildren(...rows.map((r) => {
      const state = resultState(r);
      const img = el("img", { class: "thumb", alt: "" });
      if (thumbs.has(r.sequence)) img.src = thumbs.get(r.sequence);
      else if (r.width) loadThumb(r.sequence, img);
      const objs = el("td", { class: "objects-cell" });
      if (r.objects.length) objs.append(el("span", { class: "st-ok", text: r.count + " " }), document.createTextNode(objectsSummary(r)));
      else objs.append(el("span", { class: "st-" + state, text: r.error || "nothing found" }));
      const tr = el("tr", { tabindex: "0", class: "clickable" + (r.sequence === (viewSeq || (shown && shown.result && shown.result.sequence)) ? " selected" : "") },
        el("td", { class: "num", text: String(r.sequence) }), el("td", { text: fmtTime(r.timestamp) }),
        el("td", { text: SOURCES[r.source] || r.source }), el("td", {}, img), objs, el("td", { class: "num", text: fmtMs(r.durationMs) }));
      tr.dataset.seq = String(r.sequence);
      tr.onclick = () => pinHistory(r);
      tr.onkeydown = (ev) => { if (ev.key === "Enter") pinHistory(r); };
      return tr;
    }));
  }
  // at most 3 thumbnail requests at a time: a full history would otherwise open 50 connections at once
  const thumbQueue = [];
  let thumbsLoading = 0;
  function loadThumb(seq, img) { thumbQueue.push([seq, img]); pumpThumbs(); }
  async function pumpThumbs() {
    while (thumbsLoading < 3 && thumbQueue.length) {
      const [seq, img] = thumbQueue.shift();
      if (thumbs.has(seq)) { img.src = thumbs.get(seq); continue; }
      thumbsLoading++;
      apiBlob("/images/" + seq + "/thumb")
        .then(({ blob }) => { const url = URL.createObjectURL(blob); thumbs.set(seq, url); img.src = url; })
        .catch(() => { /* dropped from the history meanwhile */ })
        .finally(() => { thumbsLoading--; pumpThumbs(); });
    }
  }
  function pinHistory(r) {
    if (liveOn) stopLive();
    viewSeq = r.sequence;
    updateDownload();
    showResult(r);
    location.hash = "#detector";                     // the image is on the Detector page
    for (const tr of $("history-body").children) tr.classList.toggle("selected", tr.dataset.seq === String(r.sequence));
  }

  function download() {
    const last = det && det.last;
    if (!last) return;
    Kit.download("/images/" + last.sequence + "/full", "shape-detector-" + last.sequence + ".png")
      .catch((e) => showBanner("Download failed: " + (e.status === 404 ? "only the newest result has a full-size image" : errText(e))));
  }

  // ---- teach editor (configure role) -------------------------------------------------
  // ed.teach: the image the pattern is drawn on; ed.test: another image the pattern was tested on (shown instead).
  // The area around the part: ed.rect (center, size, angle) and ed.shape - rect, circle (the ellipse inside ed.rect) or
  // polygon (ed.poly: its corners in the rect's frame, center 0, 0, along its angle). ed.sel: the selected item
  // ({kind: "area" | "region" | "ref" | "stroke", i}) - Delete removes it. ed.drawing: the polygon being clicked (image
  // points).
  // A pattern has one or more examples (ed.items: teach image, area, strokes, reference point set by hand) in one or more
  // views (ed.views; item.view = its index). The tools work on the active one: ed.teach, rect, shape, poly, mask and ref
  // are those of ed.items[ed.cur]. ed.items is always ordered by view. item.info: what the last preview said about it.
  const EXAMPLE_KEYS = ["teach", "rect", "shape", "poly", "mask", "ref"];
  const newItem = (view, more) => Object.assign({ view, teach: null, rect: null, shape: "rect", poly: [], mask: [], ref: null, info: null }, more);
  const ed = { open: false, pid: null, items: [newItem(0)], cur: 0, views: [{ name: "", align: "auto" }], test: null, showing: "teach",
               region: null, tool: "rect", preview: null, testResult: null, drag: null, dirty: false,
               previewSeq: 0, taughtSym: null, sel: null, drawing: null, hover: null, finishedAt: 0 };
  for (const k of EXAMPLE_KEYS) Object.defineProperty(ed, k, { get: () => ed.items[ed.cur][k], set: (v) => { ed.items[ed.cur][k] = v; } });
  const viewName = (v) => ed.views[v].name || "View " + (v + 1);
  const inView = (v) => ed.items.filter((it) => it.view === v);
  const exampleNo = (it) => inView(it.view).indexOf(it) + 1;          // counted per view, as in the server's messages
  const exampleName = (it) => (ed.views.length > 1 ? viewName(it.view) + ", example " : "example ") + exampleNo(it);
  const teachUrl = { url: null };
  const R = (v) => Math.round(v * 10) / 10;
  const PARAM_DEFAULTS = { name: "", method: "edge", polarity: "same", contrast: 0, angleMin: -180, angleMax: 180,
    mirror: false, scale: { enabled: false, min: 0.8, max: 1.2 }, minScore: 0.7, maxCount: 10, symmetry: -1,
    shape: "rect", polygon: [], color: "", agreement: "auto" };
  const nextId = () => { let i = 1; while (byId.has(i)) i++; return i; };   // the number a new pattern will get

  const mirrorSwitch = Kit.switchInput(false, { id: "p-mirror", labels: ["No", "Yes"], onChange: () => { ed.dirty = true; } });
  const scaleSwitch = Kit.switchInput(false, { id: "p-scale", labels: ["No", "Yes"], onChange: () => { ed.dirty = true; updateScaleRow(); } });
  $("p-mirror-field").append(mirrorSwitch.node);
  $("p-scale-field").append(scaleSwitch.node);
  function updateScaleRow() { $("scale-row").hidden = !scaleSwitch.value; }

  function fillSymmetryOptions(detected) {
    const sel = $("p-symmetry");
    const cur = sel.value === "" ? "-1" : sel.value;
    const opts = [["-1", "Automatic" + (detected !== null && detected !== undefined ? " (" + SYMMETRY_TEXT(detected) + ")" : "")],
      ["1", "None"], ["2", "2-fold (180°)"], ["3", "3-fold (120°)"], ["4", "4-fold (90°)"], ["5", "5-fold (72°)"],
      ["6", "6-fold (60°)"], ["8", "8-fold (45°)"], ["0", "Round (no angle)"]];
    sel.replaceChildren(...opts.map(([v, t]) => el("option", { value: v, text: t })));
    sel.value = cur;
  }

  function fillForm(p) {
    $("p-name").value = p.name || "";
    $("p-color").value = p.color || autoColor(p.id || nextId());
    $("p-method").value = p.method;
    $("p-polarity").value = p.polarity;
    $("p-agreement").value = p.agreement;
    $("p-contrast").value = p.contrast;
    fillSymmetryOptions(p.taught ? p.taught.symmetryDetected : null);
    $("p-symmetry").value = String(p.symmetry);
    $("p-amin").value = p.angleMin;
    $("p-amax").value = p.angleMax;
    $("p-minscore").value = p.minScore;
    $("p-maxcount").value = p.maxCount;
    mirrorSwitch.value = p.mirror;
    scaleSwitch.value = p.scale.enabled;
    $("p-smin").value = p.scale.min;
    $("p-smax").value = p.scale.max;
    updateScaleRow();
  }
  const num = (id) => { const v = $(id).value; return v === "" ? NaN : Number(v); };
  function readParams() {
    return {
      name: $("p-name").value.trim(), method: $("p-method").value, polarity: $("p-polarity").value,
      contrast: num("p-contrast") || 0, symmetry: Number($("p-symmetry").value),
      angleMin: num("p-amin"), angleMax: num("p-amax"), minScore: num("p-minscore"), maxCount: num("p-maxcount"),
      mirror: mirrorSwitch.value, scale: { enabled: scaleSwitch.value, min: num("p-smin"), max: num("p-smax") },
      searchRegion: ed.region, color: $("p-color").value, agreement: $("p-agreement").value,
    };
  }
  // the drawn examples as the server wants them: the first one as the pattern's own area, the others in "examples";
  // views without a drawn example yet are left out (a preview while drawing)
  const drawnItems = () => ed.items.filter((it) => it.teach && it.rect);
  function readBody(items) {
    const used = [...new Set(items.map((it) => it.view))];
    const one = (it) => ({ teachId: it.teach.teachId, rect: it.rect, mask: it.mask, shape: it.shape,
                           polygon: it.shape === "polygon" ? it.poly : [], ref: it.ref });
    return Object.assign(readParams(), one(items[0]), {
      examples: items.slice(1).map((it) => Object.assign(one(it), { view: used.indexOf(it.view) + 1 })),
      views: used.map((v) => ({ name: ed.views[v].name, align: ed.views[v].align })),
    });
  }
  function fillRectFields() {
    const r = ed.rect;
    for (const [id, k] of [["r-x", "x"], ["r-y", "y"], ["r-w", "width"], ["r-h", "height"], ["r-a", "angle"]]) {
      if (document.activeElement !== $(id)) $(id).value = r ? R(r[k]) : "";
    }
  }

  async function openEditor(pid) {
    if (ed.open && ed.dirty && !(await Kit.confirm({ title: "Discard the changes?", text: "The pattern being edited is not saved.", ok: "Discard", danger: true }))) return;
    Object.assign(ed, { open: true, pid, items: [newItem(0)], cur: 0, views: [{ name: "", align: "auto" }], test: null,
                        showing: "teach", region: null, preview: null, previewError: null, testResult: null, drag: null,
                        dirty: false, sel: null, drawing: null, hover: null });
    resetZoom();
    $("editor").hidden = false;
    $("editor-h").textContent = pid ? "Edit pattern " + pid : "New pattern";
    $("pattern-errors").hidden = true;
    $("pattern-state").textContent = "";
    $("teach-img").hidden = true;
    $("teach-placeholder").hidden = false;
    $("teach-placeholder").textContent = pid ? "Loading the teach image…" : "Take or upload an image of the part first.";
    $("teach-stage").classList.add("empty");
    $("teach-source").textContent = "";
    $("teach-info").textContent = "";
    // nothing of the pattern edited before stays on screen while this one loads
    $("teach-overlay").replaceChildren();
    updateShapeTool();
    fillRectFields();
    renderExamples();
    renderModelInfo();
    renderDrawingList();
    if (pid) {
      try {
        const p = await api("GET", "/patterns/" + pid);
        fillForm(Object.assign({}, PARAM_DEFAULTS, p));
        const item = (e, view) => newItem(view, { rect: e.rect, mask: e.mask || [], shape: e.shape || "rect",
          poly: (e.polygon || []).map((q) => q.slice()), ref: e.ref || null });
        const all = [item(p, 0), ...(p.examples || []).map((e) => item(e, e.view - 1))];
        ed.region = p.searchRegion;
        ed.views = (p.views || [{ name: "", align: "auto" }]).map((v) => Object.assign({}, v));
        ed.items = all.slice().sort((a, b) => a.view - b.view);
        ed.cur = 0;
        updateShapeTool();
        fillRectFields();
        ed.taughtSym = p.taught ? p.taught.symmetryDetected : null;
        const t = await api("POST", "/teach/pattern/" + pid);
        [t, ...(t.examples || [])].forEach((one, i) => { all[i].teach = one; });
        await useTeachImage(t);
      } catch (e) { showBanner("Pattern not loaded: " + errText(e)); }
    } else {
      fillForm(Object.assign({}, PARAM_DEFAULTS));
      if (det && det.last && det.last.width) $("teach-placeholder").textContent = "Take a camera image, use the newest result's image or upload one.";
    }
    updateShapeTool();
    fillRectFields();
    renderExamples();
    renderModelInfo();
    renderDrawingList();
    selectTool("rect");
    $("editor").scrollIntoView({ block: "start", behavior: "smooth" });
  }
  async function closeEditor(force) {
    if (!force && ed.dirty && !(await Kit.confirm({ title: "Discard the changes?", text: "The pattern is not saved.", ok: "Discard", danger: true }))) return;
    ed.open = false;
    ed.drawing = null;
    resetZoom();
    $("editor").hidden = true;
  }

  async function useTeachImage(t, asTest) {
    const { blob } = await apiBlob("/teach/" + t.teachId + ".jpg");
    if (asTest) { ed.test = t; ed.showing = "test"; } else { ed.teach = t; ed.test = null; ed.showing = "teach"; ed.testResult = null; }
    resetZoom();
    await setImageOn($("teach-img"), $("teach-placeholder"), $("teach-stage"), blob, teachUrl, placeTeachOverlay);
    showTeachSource(asTest);
    updateTeachNote();
    renderExamples();
    if (!asTest) schedulePreview(0);
  }
  function showTeachSource(asTest) {
    const t = ed.teach;
    $("teach-source").textContent = asTest || !t ? "" : (ed.items.length > 1 ? "Image of " + exampleName(ed.items[ed.cur]) : "Teach image") +
      ": " + t.width + " × " + t.height + " · " + t.source;
  }
  async function showTeachImage() {
    if (!ed.teach) return;
    ed.showing = "teach";
    ed.testResult = null;
    const { blob } = await apiBlob("/teach/" + ed.teach.teachId + ".jpg");
    resetZoom();
    await setImageOn($("teach-img"), $("teach-placeholder"), $("teach-stage"), blob, teachUrl, placeTeachOverlay);
    showTeachSource(false);
    updateTeachNote();
    renderModelInfo();
  }
  function updateTeachNote() {
    const testing = ed.showing === "test";
    $("teach-note").hidden = !testing;
    $("teach-note-text").textContent = testing ? "Test image (" + ed.test.source + "): the drawing tools work on the teach image." : "";
    $("teach-stage").classList.toggle("testing", testing);
  }

  async function teachFrom(kind) {
    const btns = ["btn-teach-camera", "btn-teach-result", "btn-teach-upload"];
    btns.forEach((b) => { $(b).disabled = true; });
    try {
      let t;
      if (kind === "camera") t = await api("POST", "/teach/camera");
      else if (kind === "result") t = await api("POST", "/teach/result", {});
      else {
        const file = $("teach-file").files[0];
        $("teach-file").value = "";
        if (!file) return;
        $("pattern-state").textContent = "Uploading…";
        t = await Kit.upload("POST", "/teach/upload", file);
        $("pattern-state").textContent = "";
      }
      const sizeChanged = ed.teach && (ed.teach.width !== t.width || ed.teach.height !== t.height);
      if (sizeChanged) { ed.rect = null; ed.poly = []; ed.mask = []; ed.ref = null; if (ed.items.length === 1) ed.region = null; ed.sel = null; ed.drawing = null; fillRectFields(); }
      ed.dirty = ed.dirty || Boolean(ed.pid);
      await useTeachImage(t);
      renderDrawingList();
    } catch (e) {
      $("pattern-state").textContent = "";
      showBanner("No teach image: " + errText(e));
    } finally {
      btns.forEach((b) => { $(b).disabled = false; });
    }
  }

  // -- preview: the model of the current drawing (edges, symmetry), debounced -------
  let previewTimer = null;
  function schedulePreview(delay) {
    clearTimeout(previewTimer);
    ed.preview = null;
    for (const it of ed.items) it.info = null;
    previewTimer = setTimeout(runPreview, delay === undefined ? 350 : delay);
  }
  async function runPreview() {
    if (ed.drag && ed.drag.kind !== "pan") { previewTimer = setTimeout(runPreview, 150); return; }   // not of a half-drawn area
    const items = drawnItems();
    const seq = ++ed.previewSeq;                                    // an answer still on its way is out of date
    if (!items.length) { ed.previewError = null; $("pattern-state").textContent = ""; renderExamples(); renderModelInfo(); drawTeachOverlay(); return; }
    $("pattern-state").textContent = "Teaching…";
    try {
      const p = await api("POST", "/teach/preview", Object.assign(readBody(items), { name: "preview" }));
      if (seq !== ed.previewSeq) return;
      ed.preview = p;
      items.forEach((it, i) => { it.info = p.examples[i]; });
      ed.previewError = null;
      ed.taughtSym = p.taught.symmetryDetected;
      fillSymmetryOptions(ed.taughtSym);
    } catch (e) {
      if (seq !== ed.previewSeq) return;
      ed.preview = null;
      ed.previewError = errText(e);
    }
    $("pattern-state").textContent = "";
    renderExamples();
    renderModelInfo();
    drawTeachOverlay();
  }

  function renderModelInfo() {
    const box = $("model-info");
    const parts = [];
    if (!ed.teach) parts.push(el("p", { class: "muted", text: "No teach image yet." }));
    else if (ed.drawing) parts.push(el("p", { class: "muted", text: "Polygon: " + ed.drawing.length + " corners. Click the next one; " +
      "double-click, Enter or a click on the first corner closes it, Backspace takes the last one back, Esc stops." }));
    else if (!ed.rect) parts.push(el("p", { class: "muted", text: ed.shape === "polygon"
      ? "Draw a polygon around the part: drag for one with five corners, or click your own corners (Polygon tool)."
      : ed.shape === "circle" ? "Draw a circle around the part: drag from its center outwards (Circle tool)."
      : "Draw the rectangle around the part (Rectangle tool: drag on the image)." }));
    else if (ed.previewError && !ed.preview) parts.push(el("p", { class: "error", text: ed.previewError }));
    else if (ed.preview) {
      const it = ed.items[ed.cur], all = ed.preview.taught;
      const t = (it.info && all.views && all.views[it.info.view - 1]) || all;
      const several = inView(it.view).filter((x) => x.info).length > 1;
      const scores = Object.entries(t.symmetryScores || {}).filter(([k]) => k !== "baseline").map(([k, v]) => k + ": " + v).join(", ");
      parts.push(el("dl", { class: "kv" },
        ...(ed.views.length > 1 ? [el("dt", { text: "View" }), el("dd", { text: viewName(it.view) +
          (t.linked === "drawn" && it.view ? " · lined up as drawn" : it.view ? " · lined up by its outline" : "") })] : []),
        el("dt", { text: "Edges" }), el("dd", { text: t.points[0] + " points · " + t.levels + " pyramid levels" }),
        ...(several ? [el("dt", { text: "Example" }), el("dd", { text: it.info && it.info.ref ? "matches the combined pattern " + fix(it.info.score, 2) : "left out: does not match the others" })] : []),
        el("dt", { text: "Contrast" }), el("dd", { text: t.contrast + (Number($("p-contrast").value) ? "" : " (automatic)") }),
        el("dt", { text: "Symmetry" }), el("dd", { title: "self-match at the n-fold angles: " + scores, text: "detected: " + SYMMETRY_TEXT(all.symmetryDetected) +
          (ed.preview.symmetryUsed !== all.symmetryDetected ? " · used: " + SYMMETRY_TEXT(ed.preview.symmetryUsed) : "") }),
        el("dt", { text: "Reference" }), el("dd", { text: it.info && it.info.ref
          ? "x " + fix(it.info.ref[0], 2) + ", y " + fix(it.info.ref[1], 2) + " · angle " + fix(it.info.angle, 2) + "°" + (it.ref ? " · set by hand" : "") : "–" })));
      if (all.warnings && all.warnings.length) parts.push(el("ul", { class: "warn-list" }, ...all.warnings.map((w) => el("li", { text: w }))));
    } else parts.push(el("p", { class: "muted", text: "Teaching…" }));
    if (ed.testResult) {
      const r = ed.testResult;
      parts.push(el("p", { class: "test-line" }, el("strong", { text: "Test: " }),
        document.createTextNode(r.objects.length + " found in " + fmtMs(r.detectMs) + (r.objects.length ? ":" : " - lower the min. score or check the angle range."))));
      if (r.objects.length) {
        const views = r.objects.some((o) => o.viewName);
        parts.push(el("table", { class: "data test-table" },
          el("thead", {}, el("tr", {}, ...["#", "X", "Y", "Angle", "Score"].map((h) => el("th", { class: "num", text: h })), ...(views ? [el("th", { text: "View" })] : []))),
          el("tbody", {}, ...r.objects.map((o, i) => el("tr", {}, el("td", { class: "num", text: String(i + 1) }),
            el("td", { class: "num", text: fix(o.x, 2) }), el("td", { class: "num", text: fix(o.y, 2) }),
            el("td", { class: "num", text: fix(o.angle, 2) + "°" }), el("td", { class: "num", text: fix(o.score, 3) }),
            ...(views ? [el("td", { text: o.viewName })] : []))))));
      }
    }
    box.replaceChildren(...parts);
  }

  async function runTest(onNewImage) {
    const items = drawnItems();
    if (!items.length) { showBanner("Take a teach image and draw the area around the part first."); return; }
    $("btn-pattern-test").disabled = $("btn-pattern-test-cam").disabled = true;
    try {
      let imageId = ed.showing === "test" && ed.test ? ed.test.teachId : (ed.teach || items[0].teach).teachId;
      if (onNewImage) {
        $("pattern-state").textContent = "Taking an image…";
        const t = await api("POST", "/teach/camera");
        await useTeachImage(t, true);
        imageId = t.teachId;
      }
      $("pattern-state").textContent = "Testing…";
      const r = await api("POST", "/teach/test", Object.assign(readBody(items), { imageId, name: "test" }));
      ed.testResult = r;
      if (!ed.preview) ed.preview = r;
      items.forEach((it, i) => { it.info = r.examples[i]; });
    } catch (e) {
      showBanner("Test failed: " + errText(e));
    } finally {
      $("pattern-state").textContent = "";
      $("btn-pattern-test").disabled = $("btn-pattern-test-cam").disabled = false;
    }
    renderModelInfo();
    drawTeachOverlay();
  }

  async function savePattern(ev) {
    ev.preventDefault();
    const errors = [];
    const items = drawnItems();
    const p = items.length ? readBody(items) : readParams();
    for (const it of ed.items) {
      const what = ed.items.length > 1 ? " (" + exampleName(it) + ")" : "";
      if (!it.teach) errors.push("Take a teach image first" + what + ".");
      else if (!it.rect) errors.push("Draw the area around the part" + what + (what ? ", or remove the example." : "."));
      else if (it.shape === "polygon" && it.poly.length < 3) errors.push("The polygon needs at least 3 corners" + what + ".");
    }
    if (!p.name) errors.push("Give the pattern a name.");
    for (const [k, label] of [["angleMin", "Angle from"], ["angleMax", "Angle to"], ["minScore", "Min. score"], ["maxCount", "Max. objects"]]) {
      if (!isFinite(p[k])) errors.push(label + ": a number is needed.");
    }
    $("pattern-errors").replaceChildren(...errors.map((t) => el("li", { text: t })));
    $("pattern-errors").hidden = !errors.length;
    if (errors.length) return;
    $("btn-pattern-save").disabled = true;
    $("pattern-state").textContent = "Saving…";
    try {
      const saved = ed.pid ? await api("PUT", "/patterns/" + ed.pid, p) : await api("POST", "/patterns", p);
      ed.dirty = false;
      await closeEditor(true);
      await refreshLibrary();
      showBanner("");
      $("library-h").scrollIntoView({ block: "start", behavior: "smooth" });
      flashRow(saved.id);
    } catch (e) {
      $("pattern-errors").replaceChildren(el("li", { text: errText(e) }));
      $("pattern-errors").hidden = false;
    } finally {
      $("btn-pattern-save").disabled = false;
      $("pattern-state").textContent = "";
    }
  }
  function flashRow(id) {
    for (const tr of $("library-body").children) {
      if (tr.dataset.id === String(id)) { tr.classList.add("selected"); setTimeout(() => tr.classList.remove("selected"), 2000); }
    }
  }

  // -- drawing on the teach image ------------------------------------------------------
  function selectTool(tool) {
    ed.tool = tool;
    for (const b of document.querySelectorAll("[data-tool]")) setPressed(b, b.dataset.tool === tool);
    $("teach-stage").dataset.activeTool = tool;
    if (tool !== "rect" && ed.drawing) { ed.drawing = null; renderModelInfo(); }
  }
  const SHAPE_TITLES = {
    rect: "Rectangle around the part: drag to draw; drag inside to move, the corners and sides to resize, the round handle to rotate",
    circle: "Circle around the part: drag from its center outwards; drag inside to move, a point on it to resize, the round handle to rotate",
    polygon: "Polygon around the part: drag to draw one with five corners, or click your own corners and close it with a " +
      "double-click, Enter or a click on the first corner. " +
      "Drag a corner to move it, double-click a corner to remove it or a side to add one; drag inside to move, the round handle to rotate",
  };
  function updateShapeTool() {
    $("tool-rect-icon").setAttribute("href", ed.shape === "circle" ? "#i-circle" : ed.shape === "polygon" ? "#i-polygon" : "#i-rect");
    $("tool-rect-label").textContent = SHAPE_TEXT[ed.shape];
    $("tool-rect").title = SHAPE_TITLES[ed.shape];
    for (const b of shapeItems()) b.setAttribute("aria-checked", String(b.dataset.shape === ed.shape));
  }
  const shapeItems = () => [...$("shape-menu").querySelectorAll("[data-shape]")];
  function setShapeMenu(open) {
    $("shape-menu").hidden = !open;
    $("btn-shape").setAttribute("aria-expanded", String(open));
    if (open) (shapeItems().find((b) => b.dataset.shape === ed.shape) || shapeItems()[0]).focus();
  }
  // keys of a menu with one choice: arrows, Esc back to its button, Tab closes it
  function menuKeys(ev, items, setOpen, btn) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[ev.key];
    if (step) {
      ev.preventDefault();
      items[(items.indexOf(document.activeElement) + step + items.length) % items.length].focus();
    } else if (ev.key === "Escape") {
      ev.stopPropagation();
      setOpen(false);
      btn.focus();
    } else if (ev.key === "Tab") setOpen(false);
  }
  // another shape keeps the area where it is: circle = the square over the rectangle's longer side, polygon = five
  // corners in the same rectangle (then moved one by one)
  function changeShape(shape) {
    const r = ed.rect;
    ed.drawing = null;
    if (r && shape === "circle" && ed.shape !== "circle") {
      const d = R(Math.max(r.width, r.height));
      ed.rect = Object.assign({}, r, { width: d, height: d });
    }
    if (r && shape === "polygon" && ed.shape !== "polygon") ed.poly = pentagonOf(r);
    if (shape !== "polygon") ed.poly = [];
    ed.shape = shape;
    updateShapeTool();
    selectTool("rect");
    if (r) { ed.sel = { kind: "area" }; areaChanged(); } else { renderModelInfo(); drawTeachOverlay(); renderDrawingList(); }
  }
  // a regular pentagon, stretched to fill the rectangle: its box stays X, Y, W, H
  const pentagonOf = (r) => [[0, -0.5], [0.5, -0.118], [0.309, 0.5], [-0.309, 0.5], [-0.5, -0.118]]
    .map(([u, v]) => [R(u * r.width), R(v * r.height)]);
  // the area changed: the model again (debounced), the test result is gone
  function areaChanged() {
    ed.dirty = true;
    ed.testResult = null;
    fillRectFields();
    renderExamples();
    drawTeachOverlay();
    renderDrawingList();
    schedulePreview();
  }
  function teachSize() { const t = ed.showing === "test" && ed.test ? ed.test : ed.teach; return t ? [t.width, t.height] : [0, 0]; }
  function placeTeachOverlay() {
    const [w, h] = teachSize();
    if (!placeOverlayOn($("teach-img"), $("teach-overlay"), w, h)) return;
    drawTeachOverlay();
  }
  const teachScale = () => teachSize()[0] / Math.max(1, $("teach-img").clientWidth);     // image px per screen px (zoom too)
  function rectCorners(r) {
    const a = r.angle * Math.PI / 180, c = Math.cos(a), s = Math.sin(a);
    return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([u, v]) => [r.x + c * u * r.width / 2 - s * v * r.height / 2, r.y + s * u * r.width / 2 + c * v * r.height / 2]);
  }
  const toFrame = (r, p) => { const a = r.angle * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), dx = p[0] - r.x, dy = p[1] - r.y; return [c * dx + s * dy, -s * dx + c * dy]; };
  const fromFrame = (r, u) => { const a = r.angle * Math.PI / 180, c = Math.cos(a), s = Math.sin(a); return [r.x + c * u[0] - s * u[1], r.y + s * u[0] + c * u[1]]; };
  const HANDLES = [["c", -1, -1], ["c", 1, -1], ["c", 1, 1], ["c", -1, 1], ["e", 0, -1], ["e", 1, 0], ["e", 0, 1], ["e", -1, 0]];
  const rotateDist = (scale) => 28 * scale;
  const pointsAttr = (pts) => pts.map((q) => q[0] + "," + q[1]).join(" ");
  // the handles of the area in its frame: rectangle corners + sides, the circle's 4 points, the polygon's corners
  function areaHandles(r) {
    if (ed.shape === "circle") return [[1, 0], [0, 1], [-1, 0], [0, -1]].map(([u, v]) => ({ kind: "radius", f: [u * r.width / 2, v * r.height / 2] }));
    if (ed.shape === "polygon") return ed.poly.map((q, i) => ({ kind: "vertex", f: q, i }));
    return HANDLES.map(([t, u, v]) => ({ kind: t === "c" ? "corner" : "edge", u, v, f: [u * r.width / 2, v * r.height / 2] }));
  }
  function pointInPoly([x, y], pts) {
    let inside = false;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
      const [xi, yi] = pts[i], [xj, yj] = pts[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }
  function segDist(p, a, b) {
    const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
    const t = l2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)) : 0;
    return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
  }
  function insideArea(r, p, it) {
    const f = toFrame(r, p), shape = (it || ed).shape;
    if (shape === "circle") return (f[0] / (r.width / 2)) ** 2 + (f[1] / (r.height / 2)) ** 2 <= 1;
    if (shape === "polygon") return pointInPoly(f, (it || ed).poly);
    return Math.abs(f[0]) <= r.width / 2 && Math.abs(f[1]) <= r.height / 2;
  }
  // polygon corners (in the frame of r0) -> {rect, poly}: the rectangle around them along r0's angle, the corners
  // around its center
  function fitPolygon(r0, pts) {
    const us = pts.map((q) => q[0]), vs = pts.map((q) => q[1]);
    const u0 = Math.min(...us), u1 = Math.max(...us), v0 = Math.min(...vs), v1 = Math.max(...vs);
    const cu = (u0 + u1) / 2, cv = (v0 + v1) / 2;
    const c = fromFrame(r0, [cu, cv]);
    return { rect: { x: R(c[0]), y: R(c[1]), width: R(Math.max(8, u1 - u0)), height: R(Math.max(8, v1 - v0)), angle: r0.angle },
             poly: pts.map(([u, v]) => [R(u - cu), R(v - cv)]) };
  }

  function drawTeachOverlay() {
    const ov = $("teach-overlay");
    ov.replaceChildren();
    if ($("teach-img").hidden) return;
    const scale = teachScale();
    const [W, H] = teachSize();
    const color = $("p-color").value;
    if (ed.showing === "test") {
      if (ed.testResult && ed.preview) {
        drawObjects(ov, numbered(ed.testResult.objects), () => ({ taught: ed.preview.taught, name: $("p-name").value || "test", color }), scale, false);
      }
      return;
    }
    const sel = ed.sel || {};
    const reg = ed.region;
    if (reg) {
      ov.append(svg("path", { class: "region-shade", "fill-rule": "evenodd",
        d: `M-0.5 -0.5H${W - 0.5}V${H - 0.5}H-0.5Z M${reg.x} ${reg.y}V${reg.y + reg.height}H${reg.x + reg.width}V${reg.y}Z` }));
      ov.append(svg("rect", { class: "region" + (sel.kind === "region" ? " sel" : ""), x: reg.x, y: reg.y, width: reg.width, height: reg.height }));
    }
    ed.mask.forEach((st, i) => {
      const d = st.points.map((p, j) => (j ? "L" : "M") + p[0] + " " + p[1]).join("") + (st.points.length === 1 ? "h0.01" : "");
      if (sel.kind === "stroke" && sel.i === i) ov.append(svg("path", { class: "stroke-halo", d, "stroke-width": st.size + 5 * scale }));
      ov.append(svg("path", { class: "stroke stroke-" + st.mode + (sel.kind === "stroke" && sel.i === i ? " sel" : ""), d, "stroke-width": st.size }));
    });
    const here = ed.items.filter((it) => it.rect && it.teach && ed.teach && it.teach.teachId === ed.teach.teachId);
    for (const it of here) {                                       // the edges left out, then the ones the pattern keeps
      if (it.info && it.info.dropped.length) ov.append(svg("path", { class: "teach-dropped", d: dotsPath(it.info.dropped) }));
      if (it.info) ov.append(svg("path", { class: "teach-edges", d: dotsPath(it.info.edges), style: "stroke:" + color }));
    }
    for (const it of here) if (it !== ed.items[ed.cur]) ov.append(areaNode(it, "teach-other"));
    if (ed.testResult) drawObjects(ov, numbered(ed.testResult.objects), () => ({ taught: ed.preview && ed.preview.taught, name: "", color }), scale, false);
    const r = ed.rect;
    if (r) {
      const cls = "teach-rect" + (sel.kind === "area" ? " sel" : "");
      ov.append(areaNode(ed.items[ed.cur], cls));
      if (ed.shape !== "rect" && ed.tool === "rect") ov.append(svg("polygon", { class: "teach-frame", points: pointsAttr(rectCorners(r)) }));
      const top = fromFrame(r, [0, -r.height / 2]), rot = fromFrame(r, [0, -r.height / 2 - rotateDist(scale)]);
      ov.append(svg("line", { class: "teach-rect-line", x1: top[0], y1: top[1], x2: rot[0], y2: rot[1] }));
      // the 0-degree direction (the area's x axis): the angle found objects report
      const ax = fromFrame(r, [r.width / 2 * 0.6, 0]);
      ov.append(svg("path", { class: "teach-axis", d: `M${r.x} ${r.y}L${ax[0]} ${ax[1]}` }));
      if (ed.tool === "rect") {
        const hs = 4.5 * scale;
        for (const h of areaHandles(r)) {
          const q = fromFrame(r, h.f);
          ov.append(svg("rect", { class: "handle" + (h.kind === "vertex" ? " handle-vertex" : ""), x: q[0] - hs, y: q[1] - hs, width: 2 * hs, height: 2 * hs }));
        }
        ov.append(svg("circle", { class: "handle handle-rot", cx: rot[0], cy: rot[1], r: 5.5 * scale }));
      }
    }
    for (const it of here) {                                       // the point (and direction) a found part would report
      const [rx, ry] = it.ref || (it.info && it.info.ref) || [null, null], k = 6 * scale;
      if (rx === null) continue;
      ov.append(svg("path", { class: "teach-ref", d: `M${rx - k} ${ry - k}L${rx + k} ${ry + k}M${rx - k} ${ry + k}L${rx + k} ${ry - k}` }));
      if (ed.items.length > 1 && it.info && it.info.ref) {
        const a = it.info.angle * Math.PI / 180, len = 0.3 * Math.max(it.rect.width, 60 * scale), h = 7 * scale;
        const tip = [rx + len * Math.cos(a), ry + len * Math.sin(a)];
        const back = (da) => `${tip[0] - h * Math.cos(a + da)} ${tip[1] - h * Math.sin(a + da)}`;
        ov.append(svg("path", { class: "teach-ref teach-arrow", d: `M${rx} ${ry}L${tip[0]} ${tip[1]}M${back(0.5)}L${tip[0]} ${tip[1]}L${back(-0.5)}` }));
      }
    }
    if (ed.items.length > 1) for (const it of here) exampleTag(ov, it, scale);
    const dropped = here.some((it) => it.info && it.info.dropped.length);
    $("teach-info").replaceChildren(...(dropped ? [
      el("span", {}, el("span", { class: "swatch", style: "background:" + color }), document.createTextNode("edges the pattern uses")),
      el("span", {}, el("span", { class: "swatch swatch-dropped" }), document.createTextNode("edges left out: not on enough examples"))] : []));
    if (ed.drawing) {                     // the polygon being clicked: its corners, a line to the mouse
      const pts = ed.drawing.concat(ed.hover ? [ed.hover] : []);
      ov.append(svg("polyline", { class: "teach-drawing", points: pointsAttr(pts) }));
      ed.drawing.forEach((q, i) => ov.append(svg("circle", { class: "handle" + (i === 0 ? " handle-first" : ""), cx: q[0], cy: q[1], r: (i === 0 ? 6 : 3.5) * scale })));
    }
    if (ed.drag && ed.drag.kind === "region-new" && ed.drag.box) {
      const b = ed.drag.box;
      ov.append(svg("rect", { class: "region", x: b.x, y: b.y, width: b.width, height: b.height }));
    }
  }

  // the area of an example as an SVG node; the small number at its corner (with several examples)
  function areaNode(it, cls) {
    const r = it.rect;
    if (it.shape === "circle") return svg("ellipse", { class: cls, cx: r.x, cy: r.y, rx: r.width / 2, ry: r.height / 2, transform: `rotate(${r.angle} ${r.x} ${r.y})` });
    return svg("polygon", { class: cls, points: pointsAttr(it.shape === "polygon" ? it.poly.map((q) => fromFrame(r, q)) : rectCorners(r)) });
  }
  function exampleTag(ov, it, scale) {
    const label = (ed.views.length > 1 ? viewName(it.view) + " " : "") + exampleNo(it);
    const [W, H] = teachSize(), fs = 12 * scale, pad = 3 * scale, tw = label.length * fs * 0.6 + 2 * pad, th = fs + 2 * pad;
    const c = rectCorners(it.rect).reduce((a, b) => (b[0] + b[1] < a[0] + a[1] ? b : a));          // the top left corner
    const x = Math.max(0, Math.min(W - tw, c[0] - tw)), y = Math.max(0, Math.min(H - th, c[1] - th));
    const g = svg("g", { class: "teach-tag" + (it === ed.items[ed.cur] ? " active" : "") + (it.info && !it.info.ref ? " bad" : "") });
    g.append(svg("rect", { x, y, width: tw, height: th, rx: 3 * scale }), svg("text", { x: x + pad, y: y + pad + fs * 0.85, "font-size": fs }, label));
    ov.append(g);
  }

  // -- the examples and views of the pattern: a row per view with its examples; the active one is drawn on ----------
  function renderExamples() {
    const rows = ed.views.map((v, vi) => {
      const many = ed.views.length > 1;
      const row = el("div", { class: "example-row", role: "group", "aria-label": many ? viewName(vi) : "Examples" });
      if (many) {
        const name = el("input", { type: "text", maxlength: "32", class: "view-name", value: v.name, placeholder: "View " + (vi + 1),
          "aria-label": "Name of view " + (vi + 1), title: "The name of this view, e.g. Top or Bottom (shown with the results)" });
        name.oninput = () => { v.name = name.value.replace(/[,;]/g, "").trimStart(); ed.dirty = true; drawTeachOverlay(); };
        name.onchange = () => { v.name = v.name.trim(); renderExamples(); renderModelInfo(); showTeachSource(ed.showing === "test"); };
        row.append(name);
      } else row.append(el("span", { class: "examples-label muted small", text: "Examples" }));
      const chips = el("span", { class: "chips" });
      for (const it of inView(vi)) {
        const on = it === ed.items[ed.cur], n = exampleNo(it);
        const state = !it.rect ? "new" : it.info && !it.info.ref ? "bad" : it.info && it.info.score < 0.7 ? "weak" : "";
        const chip = el("button", { type: "button", class: "chip" + (on ? " active" : "") + (state ? " chip-" + state : ""), "aria-pressed": String(on),
          "aria-label": "Example " + n, text: String(n), title: "Example " + n + (state === "new" ? ": draw the area around the part"
            : state === "bad" ? ": does not match the others, it is left out" : it.info && ed.items.length > 1 ? " · matches the pattern " + fix(it.info.score, 2) : "") });
        chip.onclick = () => selectExample(it);
        chips.append(chip);
        if (on && ed.items.length > 1) {
          const del = el("button", { type: "button", class: "tool chip-del", title: "Remove this example", "aria-label": "Remove example " + n }, icon("i-trash"));
          del.onclick = () => removeExample(it);
          chips.append(del);
        }
      }
      const add = el("button", { type: "button", class: "btn btn-small btn-with-icon", title: "Another example of the same view: the edges all of them share are kept (the rest, like a label, is left out)" },
        icon("i-plus"), document.createTextNode("Example"));
      add.dataset.addExample = String(vi);
      add.disabled = !inView(vi).some((it) => it.rect) || ed.items.length >= 16;
      add.onclick = () => addExample(vi);
      row.append(chips, add);
      if (vi > 0) {
        const align = el("select", { class: "view-align", "aria-label": "How " + viewName(vi) + " is lined up with " + viewName(0),
          title: "Both views report the same point and direction of the part. By outline: the outline is laid over the first view's (also mirrored). As drawn: the rectangles are taken as drawn - turn this one so that its arrow points to the same end of the part" },
          el("option", { value: "auto", text: "Lined up by outline" }), el("option", { value: "drawn", text: "Lined up as drawn" }));
        align.value = v.align;
        align.onchange = () => { v.align = align.value; ed.dirty = true; ed.testResult = null; schedulePreview(0); };
        row.append(align);
      }
      return row;
    });
    $("example-rows").replaceChildren(...rows);
    $("btn-add-view").disabled = !ed.items.some((it) => it.rect) || ed.views.length >= 6 || ed.items.length >= 16;
    $("examples-hint").textContent = !drawnItems().length ? "" : ed.items.length === 1
      ? "Parts that look different? Add examples of the same view to combine them, or another view (e.g. the bottom)."
      : "All examples and views together are one pattern. The tools work on the highlighted example.";
    $("agreement-field").hidden = $("p-method").value !== "edge" || !ed.views.some((_, v) => inView(v).length > 1);
    $("area-legend").textContent = ed.items.length > 1 ? "Area of " + exampleName(ed.items[ed.cur]) : "Area";
  }
  async function selectExample(it) {
    const i = ed.items.indexOf(it);
    if (i < 0 || (i === ed.cur && ed.showing === "teach")) return;
    const before = ed.showing === "teach" && ed.teach ? ed.teach.teachId : null;
    ed.cur = i;
    ed.drawing = ed.hover = ed.drag = null;
    ed.sel = it.rect ? { kind: "area" } : null;
    if (ed.tool !== "rect" && !it.rect) selectTool("rect");
    exampleChanged();
    if (it.teach && it.teach.teachId !== before) await showTeachImage();
  }
  // the page after another example became the active one
  function exampleChanged() {
    updateShapeTool(); fillRectFields(); renderExamples(); renderModelInfo(); renderDrawingList();
    showTeachSource(ed.showing === "test");
    drawTeachOverlay();
  }
  async function insertExample(it) {
    const at = ed.items.findIndex((x) => x.view > it.view);
    ed.items.splice(at < 0 ? ed.items.length : at, 0, it);
    ed.dirty = true;
    ed.testResult = null;
    ed.cur = ed.items.indexOf(it);
    ed.sel = null;
    ed.drawing = ed.hover = ed.drag = null;
    selectTool("rect");
    exampleChanged();
    if (ed.showing === "test") await showTeachImage();
  }
  // on the same image as the active one: the next part in it is drawn, or a new image is taken for this example
  const addExample = (view) => insertExample(newItem(view, { teach: ed.teach, shape: ed.shape }));
  const addView = () => { ed.views.push({ name: "", align: "auto" }); return insertExample(newItem(ed.views.length - 1, { teach: ed.teach, shape: ed.shape })); };
  async function removeExample(it) {
    if (ed.items.length < 2) return;
    const before = ed.teach && ed.showing === "teach" ? ed.teach.teachId : null;
    const active = ed.items[ed.cur], view = it.view;
    ed.items = ed.items.filter((x) => x !== it);
    if (!inView(view).length) {                                     // its last one: the view goes too
      ed.views.splice(view, 1);
      for (const x of ed.items) if (x.view > view) x.view--;
    }
    ed.cur = Math.max(0, active === it ? Math.min(ed.items.findIndex((x) => x.view >= Math.min(view, ed.views.length - 1)), ed.items.length - 1) : ed.items.indexOf(active));
    ed.sel = null;
    ed.dirty = true;
    ed.testResult = null;
    ed.drawing = ed.hover = ed.drag = null;
    exampleChanged();
    if (!ed.teach || ed.teach.teachId !== before) await showTeachImage();
    schedulePreview(0);
  }

  function teachPoint(ev) {
    const r = $("teach-overlay").getBoundingClientRect();
    const [W, H] = teachSize();
    return [(ev.clientX - r.left) / r.width * W - 0.5, (ev.clientY - r.top) / r.height * H - 0.5];
  }
  function hitArea(p) {
    const r = ed.rect;
    if (!r) return null;
    const scale = teachScale(), tol = 9 * scale;
    const rot = fromFrame(r, [0, -r.height / 2 - rotateDist(scale)]);
    if (Math.hypot(p[0] - rot[0], p[1] - rot[1]) <= tol) return { kind: "rotate" };
    for (const h of areaHandles(r)) {
      const q = fromFrame(r, h.f);
      if (Math.hypot(p[0] - q[0], p[1] - q[1]) <= tol) return h;
    }
    if (insideArea(r, p)) return { kind: "move" };
    return null;
  }
  // another example under the mouse: a click makes it the active one
  const otherAt = (p) => ed.items.find((it) => it !== ed.items[ed.cur] && it.rect && it.teach && it.teach.teachId === ed.teach.teachId && insideArea(it.rect, p, it));
  // a view has one reference point: set on one example, it is gone from the view's others
  function setRef(p) {
    const me = ed.items[ed.cur];
    for (const it of inView(me.view)) it.ref = it === me ? [R(p[0]), R(p[1])] : null;
    ed.sel = { kind: "ref" };
    drawTeachOverlay();
  }
  const CURSORS = { rotate: "grab", move: "move", vertex: "pointer" };
  function cursorFor(hit) {
    if (!hit) return ed.rect && ed.shape === "polygon" ? "default" : "crosshair";
    if (hit.kind === "corner" || hit.kind === "edge" || hit.kind === "radius") {
      // the handle's direction on the screen -> the nearest resize cursor
      const d = fromFrame(Object.assign({}, ed.rect, { x: 0, y: 0 }), hit.f);
      const ang = ((Math.atan2(d[1], d[0]) * 180 / Math.PI) + 180) % 180;
      return ang < 22.5 || ang >= 157.5 ? "ew-resize" : ang < 67.5 ? "nwse-resize" : ang < 112.5 ? "ns-resize" : "nesw-resize";
    }
    return CURSORS[hit.kind];
  }

  function onTeachDown(ev) {
    if (!ed.teach || $("teach-img").hidden) return;
    $("teach-stage").focus({ preventScroll: true });               // for Delete, Enter, Esc, Space
    const tov = $("teach-overlay");
    if (ev.button === 1 || (ev.button === 0 && spaceHeld && zoom.z > 1)) {     // move the zoomed image
      ev.preventDefault();
      tov.setPointerCapture(ev.pointerId);
      ed.drag = { kind: "pan", sx: ev.clientX, sy: ev.clientY, x0: zoom.x, y0: zoom.y };
      tov.style.cursor = "grabbing";
      return;
    }
    if (ed.showing !== "teach" || ev.button > 0) return;
    ev.preventDefault();
    const p = teachPoint(ev);
    if (ed.tool === "rect") {
      if (ed.shape === "polygon" && ed.drawing) {                  // one more corner, or closed on the first one
        const first = ed.drawing[0];
        if (ed.drawing.length >= 3 && Math.hypot(p[0] - first[0], p[1] - first[1]) <= 9 * teachScale()) { finishPolygon(); return; }
        ed.drawing.push([R(p[0]), R(p[1])]);
        drawTeachOverlay(); renderModelInfo(); renderDrawingList();
        return;
      }
      const hit = hitArea(p);
      if (hit) {
        tov.setPointerCapture(ev.pointerId);
        ed.sel = { kind: "area" };
        ed.drag = Object.assign({ start: p, rect0: Object.assign({}, ed.rect), poly0: ed.poly.map((q) => q.slice()) }, hit);
        drawTeachOverlay(); renderDrawingList();
      } else if (otherAt(p)) {
        selectExample(otherAt(p));
      } else if (ed.shape === "polygon") {
        if (ed.rect) { ed.sel = null; drawTeachOverlay(); renderDrawingList(); return; }   // one at a time: Delete it first
        tov.setPointerCapture(ev.pointerId);                       // a click: the first corner; a drag: five corners at once
        ed.drag = { kind: "new-polygon", start: p };
        ed.drawing = [[R(p[0]), R(p[1])]];
        ed.hover = p;
        ed.sel = null;
        drawTeachOverlay(); renderModelInfo(); renderDrawingList();
      } else {
        tov.setPointerCapture(ev.pointerId);
        ed.drag = { kind: ed.shape === "circle" ? "new-circle" : "new", start: p };
      }
    } else if (ed.tool === "ignore" || ed.tool === "keep") {
      tov.setPointerCapture(ev.pointerId);
      const size = Number($("brush-size").value) * teachScale();
      ed.mask.push({ mode: ed.tool, size: R(Math.max(1, size)), points: [[R(p[0]), R(p[1])]] });
      ed.drag = { kind: "stroke" };
      drawTeachOverlay();
    } else if (ed.tool === "ref") {
      if (!ed.rect) { $("pattern-state").textContent = "Draw the area around the part first."; return; }
      tov.setPointerCapture(ev.pointerId);
      ed.drag = { kind: "ref" };
      setRef(p);
    } else if (ed.tool === "region") {
      tov.setPointerCapture(ev.pointerId);
      const reg = ed.region;
      if (reg && p[0] >= reg.x && p[0] <= reg.x + reg.width && p[1] >= reg.y && p[1] <= reg.y + reg.height) {
        ed.sel = { kind: "region" };
        ed.drag = { kind: "region-move", start: p, reg0: Object.assign({}, reg) };
        drawTeachOverlay(); renderDrawingList();
      } else {
        ed.drag = { kind: "region-new", start: p, box: null };
      }
    }
  }
  function onTeachMove(ev) {
    const d = ed.drag;
    if (d && d.kind === "pan") {
      zoom.x = d.x0 + ev.clientX - d.sx;
      zoom.y = d.y0 + ev.clientY - d.sy;
      clampPan();
      applyZoom();
      return;
    }
    const p = teachPoint(ev);
    if (!d) {
      if (ed.drawing) { ed.hover = p; drawTeachOverlay(); return; }
      if (ed.showing === "teach") {
        $("teach-overlay").style.cursor = spaceHeld && zoom.z > 1 ? "grab" : ed.tool !== "rect" ? "" : !hitArea(p) && !ed.drawing && otherAt(p) ? "pointer" : cursorFor(hitArea(p));
      }
      return;
    }
    if (d.kind === "new") {
      const x0 = Math.min(d.start[0], p[0]), x1 = Math.max(d.start[0], p[0]), y0 = Math.min(d.start[1], p[1]), y1 = Math.max(d.start[1], p[1]);
      if (x1 - x0 >= 2 && y1 - y0 >= 2) { ed.rect = { x: R((x0 + x1) / 2), y: R((y0 + y1) / 2), width: R(x1 - x0), height: R(y1 - y0), angle: 0 }; d.made = true; }
    } else if (d.kind === "new-polygon") {
      if (!d.made && Math.hypot(p[0] - d.start[0], p[1] - d.start[1]) < 6 * teachScale()) return;     // still a click
      const w = Math.abs(p[0] - d.start[0]), h = Math.abs(p[1] - d.start[1]);
      if (w >= 2 && h >= 2) {
        ed.rect = { x: R((d.start[0] + p[0]) / 2), y: R((d.start[1] + p[1]) / 2), width: R(w), height: R(h), angle: 0 };
        ed.poly = pentagonOf(ed.rect);
        ed.drawing = ed.hover = null;
        d.made = true;
      }
    } else if (d.kind === "new-circle") {
      const rr = Math.hypot(p[0] - d.start[0], p[1] - d.start[1]);
      if (rr >= 1) { ed.rect = { x: R(d.start[0]), y: R(d.start[1]), width: R(2 * rr), height: R(2 * rr), angle: 0 }; d.made = true; }
    } else if (d.kind === "move") {
      ed.rect = Object.assign({}, d.rect0, { x: R(d.rect0.x + p[0] - d.start[0]), y: R(d.rect0.y + p[1] - d.start[1]) });
    } else if (d.kind === "rotate") {
      const r0 = d.rect0;
      let a = Math.atan2(p[1] - r0.y, p[0] - r0.x) * 180 / Math.PI + 90;
      if (a > 180) a -= 360;
      if (ev.shiftKey) a = Math.round(a / 5) * 5;
      ed.rect = Object.assign({}, r0, { angle: R(a) });
    } else if (d.kind === "corner" || d.kind === "edge") {
      const r0 = d.rect0;
      const opp = fromFrame(r0, [-d.u * r0.width / 2, -d.v * r0.height / 2]);
      const f = toFrame(Object.assign({}, r0, { x: opp[0], y: opp[1] }), p);
      const w = d.u ? Math.max(8, d.u * f[0]) : r0.width;
      const h = d.v ? Math.max(8, d.v * f[1]) : r0.height;
      const c = fromFrame(Object.assign({}, r0, { x: opp[0], y: opp[1] }), [d.u * w / 2, d.v * h / 2]);
      ed.rect = { x: R(c[0]), y: R(c[1]), width: R(w), height: R(h), angle: r0.angle };
    } else if (d.kind === "radius") {
      const r0 = d.rect0, rr = Math.max(4, Math.hypot(p[0] - r0.x, p[1] - r0.y));
      ed.rect = Object.assign({}, r0, { width: R(2 * rr), height: R(2 * rr) });
    } else if (d.kind === "vertex") {
      const pts = d.poly0.map((q) => q.slice());
      pts[d.i] = toFrame(d.rect0, p);
      const f = fitPolygon(d.rect0, pts);
      ed.rect = f.rect; ed.poly = f.poly;
    } else if (d.kind === "ref") {
      setRef(p);
    } else if (d.kind === "stroke") {
      const st = ed.mask[ed.mask.length - 1], last = st.points[st.points.length - 1];
      if (Math.hypot(p[0] - last[0], p[1] - last[1]) >= Math.max(1, st.size / 4)) st.points.push([R(p[0]), R(p[1])]);
    } else if (d.kind === "region-new") {
      const [W, H] = teachSize();
      const x0 = Math.max(0, Math.min(d.start[0], p[0])), y0 = Math.max(0, Math.min(d.start[1], p[1]));
      const x1 = Math.min(W - 1, Math.max(d.start[0], p[0])), y1 = Math.min(H - 1, Math.max(d.start[1], p[1]));
      d.box = { x: Math.round(x0), y: Math.round(y0), width: Math.round(x1 - x0), height: Math.round(y1 - y0) };
    } else if (d.kind === "region-move") {
      const [W, H] = teachSize(), r0 = d.reg0;
      const x = Math.max(0, Math.min(W - 1 - r0.width, r0.x + p[0] - d.start[0]));
      const y = Math.max(0, Math.min(H - 1 - r0.height, r0.y + p[1] - d.start[1]));
      ed.region = Object.assign({}, r0, { x: Math.round(x), y: Math.round(y) });
      d.moved = true;
    }
    fillRectFields();
    drawTeachOverlay();
  }
  function onTeachUp() {
    const d = ed.drag;
    ed.drag = null;
    if (!d) return;
    if (d.kind === "pan") { $("teach-overlay").style.cursor = ""; return; }
    if (d.kind === "new-polygon" && !d.made) return;               // a click: the first corner is set, the next one follows
    if (d.kind === "new" || d.kind === "new-circle" || d.kind === "new-polygon") {
      if (!d.made || ed.rect.width < 8 || ed.rect.height < 8) {
        if (d.made) { ed.rect = null; ed.poly = []; }
        else ed.sel = null;                                       // a click beside the area: nothing selected
        fillRectFields(); drawTeachOverlay(); renderDrawingList(); renderModelInfo();
        return;
      }
      ed.sel = { kind: "area" };
    }
    if (d.kind === "region-new") {
      if (d.box && d.box.width >= 8 && d.box.height >= 8) { ed.region = d.box; ed.dirty = true; ed.sel = { kind: "region" }; }
      else ed.sel = null;
      drawTeachOverlay(); renderDrawingList();
      return;
    }
    if (d.kind === "region-move") { if (d.moved) ed.dirty = true; renderDrawingList(); return; }
    if (d.kind === "move" && d.rect0 && d.rect0.x === ed.rect.x && d.rect0.y === ed.rect.y) return;   // a click
    areaChanged();
  }
  function finishPolygon() {
    const pts = ed.drawing;
    ed.drawing = null;
    ed.hover = null;
    ed.finishedAt = performance.now();
    if (!pts || pts.length < 3) { drawTeachOverlay(); renderModelInfo(); renderDrawingList(); return; }
    const f = fitPolygon({ x: 0, y: 0, angle: 0 }, pts);          // image points = the frame of angle 0 at 0, 0
    ed.rect = f.rect;
    ed.poly = f.poly;
    ed.sel = { kind: "area" };
    areaChanged();
  }
  // polygon: a double-click closes the one being clicked, removes a corner or adds one on a side
  function onTeachDblClick(ev) {
    if (ed.showing !== "teach" || ed.tool !== "rect" || ed.shape !== "polygon") return;
    ev.preventDefault();
    const p = teachPoint(ev), tol = 9 * teachScale();
    if (ed.drawing) {
      // its two clicks added the last corner twice: drop the copies, then close
      while (ed.drawing.length > 1) {
        const a = ed.drawing[ed.drawing.length - 1], b = ed.drawing[ed.drawing.length - 2];
        if (Math.hypot(a[0] - b[0], a[1] - b[1]) > tol) break;
        ed.drawing.pop();
      }
      finishPolygon();
      return;
    }
    if (!ed.rect || performance.now() - ed.finishedAt < 600) return;    // the click that closed it was a double-click
    const r = ed.rect, f = toFrame(r, p);
    const vi = ed.poly.findIndex((q) => Math.hypot(q[0] - f[0], q[1] - f[1]) <= tol);
    let pts = null;
    if (vi >= 0) {
      if (ed.poly.length <= 3) { $("pattern-state").textContent = "A polygon keeps at least 3 corners."; return; }
      pts = ed.poly.filter((_, i) => i !== vi);
    } else {
      let best = -1, bestD = tol;
      ed.poly.forEach((a, i) => { const dd = segDist(f, a, ed.poly[(i + 1) % ed.poly.length]); if (dd <= bestD) { best = i; bestD = dd; } });
      if (best < 0 || ed.poly.length >= 64) return;
      pts = ed.poly.map((q) => q.slice());
      pts.splice(best + 1, 0, [R(f[0]), R(f[1])]);
    }
    const fp = fitPolygon(r, pts);
    ed.rect = fp.rect;
    ed.poly = fp.poly;
    ed.sel = { kind: "area" };
    areaChanged();
  }
  function deleteSelected() {
    const sel = ed.sel;
    if (!sel) return;
    ed.sel = null;
    if (sel.kind === "area") { ed.rect = null; ed.poly = []; ed.ref = null; areaChanged(); }
    else if (sel.kind === "ref") { ed.ref = null; areaChanged(); }
    else if (sel.kind === "region") { ed.region = null; ed.dirty = true; drawTeachOverlay(); renderDrawingList(); }
    else if (sel.kind === "stroke") { ed.mask.splice(sel.i, 1); areaChanged(); }
  }
  // keys on the teach image (it gets the focus with a click): Delete / Backspace removes the selected item, Esc
  // drops the selection; while a polygon is clicked: Enter closes it, Backspace takes the last corner back, Esc stops;
  // Space held: drag moves the zoomed image
  function onTeachKey(ev) {
    if (!ed.open || ev.altKey || ev.ctrlKey || ev.metaKey) return;
    if (ev.key === " ") { ev.preventDefault(); spaceHeld = true; return; }
    if (ed.drawing) {
      if (ev.key === "Enter") { ev.preventDefault(); finishPolygon(); }
      else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); ed.drawing = null; drawTeachOverlay(); renderModelInfo(); renderDrawingList(); }
      else if (ev.key === "Backspace" || ev.key === "Delete") {
        ev.preventDefault();
        ed.drawing.pop();
        if (!ed.drawing.length) ed.drawing = null;
        drawTeachOverlay(); renderModelInfo(); renderDrawingList();
      }
      return;
    }
    if ((ev.key === "Delete" || ev.key === "Backspace") && ed.sel) { ev.preventDefault(); deleteSelected(); }
    else if (ev.key === "Escape" && ed.sel && !ed.drag) { ev.stopPropagation(); ed.sel = null; drawTeachOverlay(); renderDrawingList(); }
  }
  function rectFromFields() {
    const v = ["r-x", "r-y", "r-w", "r-h", "r-a"].map(num);
    if (v.some((x) => !isFinite(x)) || v[2] < 8 || v[3] < 8) return;
    const old = ed.rect;
    ed.rect = { x: v[0], y: v[1], width: v[2], height: v[3], angle: v[4] };
    if (ed.shape === "polygon") {               // the corners follow the size; typed without corners: five
      ed.poly = old && ed.poly.length >= 3 ? ed.poly.map(([u, w]) => [R(u * v[2] / old.width), R(w * v[3] / old.height)]) : pentagonOf(ed.rect);
    }
    ed.drawing = null;
    ed.sel = { kind: "area" };
    areaChanged();
  }

  // -- the list of what is drawn: area, search region, brush strokes - select, change a stroke's type, remove -------
  function renderDrawingList() {
    const list = $("drawing-list");
    const isSel = (kind, i) => !!ed.sel && ed.sel.kind === kind && (kind !== "stroke" || ed.sel.i === i);
    const choose = (kind, i) => (kind === "stroke" ? { kind, i } : { kind });
    const item = (kind, i, label, extra) => {
      const on = isSel(kind, i);
      const li = el("li", { tabindex: "0", class: "drawing-item" + (on ? " selected" : ""), "aria-selected": String(on), "data-kind": kind });
      const del = el("button", { type: "button", class: "tool del", title: "Remove", "aria-label": "Remove " + label }, icon("i-trash"));
      del.onclick = (ev) => { ev.stopPropagation(); ed.sel = choose(kind, i); deleteSelected(); focusList(); };
      li.append(...(extra || []), el("span", { class: "drawing-label", text: label }), del);
      li.onclick = () => { ed.sel = on ? null : choose(kind, i); drawTeachOverlay(); renderDrawingList(); focusList(kind, i); };
      li.onkeydown = (ev) => {
        if (ev.target !== li) return;
        if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); li.click(); }
        else if (ev.key === "Delete" || ev.key === "Backspace") { ev.preventDefault(); ed.sel = choose(kind, i); deleteSelected(); focusList(); }
      };
      return li;
    };
    const items = [];
    const r = ed.rect;
    if (r) {
      const what = ed.shape === "circle"
        ? (Math.abs(r.width - r.height) < 0.05 ? "circle Ø " + Math.round(r.width) : "ellipse " + Math.round(r.width) + " × " + Math.round(r.height))
        : ed.shape === "polygon" ? "polygon, " + ed.poly.length + " corners, " + Math.round(r.width) + " × " + Math.round(r.height)
        : "rectangle " + Math.round(r.width) + " × " + Math.round(r.height);
      items.push(item("area", 0, "Area: " + what + " at " + Math.round(r.x) + ", " + Math.round(r.y) + (r.angle ? " · " + R(r.angle) + "°" : ""),
        [el("span", { class: "kind-dot area-dot" })]));
    } else if (ed.drawing) {
      items.push(el("li", { class: "drawing-item muted", text: "Polygon being drawn: " + ed.drawing.length + " corners" }));
    }
    if (ed.ref) {
      items.push(item("ref", 0, "Reference point at " + Math.round(ed.ref[0]) + ", " + Math.round(ed.ref[1]) + (ed.views.length > 1 ? " (" + viewName(ed.items[ed.cur].view) + ")" : ""),
        [el("span", { class: "kind-dot ref-dot" })]));
    }
    if (ed.region) {
      items.push(item("region", 0, "Search region " + ed.region.width + " × " + ed.region.height + " at " + ed.region.x + ", " + ed.region.y,
        [el("span", { class: "kind-dot region-dot" })]));
    }
    ed.mask.forEach((st, i) => {
      const mode = el("select", { class: "stroke-mode", "aria-label": "Type of stroke " + (i + 1), title: "Ignore: the pattern doesn't use what is under it; Keep: paints ignored parts back in" },
        el("option", { value: "ignore", text: "Ignore" }), el("option", { value: "keep", text: "Keep" }));
      mode.value = st.mode;
      mode.onclick = (ev) => ev.stopPropagation();
      mode.onchange = () => { st.mode = mode.value; ed.sel = { kind: "stroke", i }; areaChanged(); };
      items.push(item("stroke", i, "Stroke " + (i + 1) + " · " + Math.round(st.size) + " px · " + st.points.length + (st.points.length === 1 ? " point" : " points"),
        [el("span", { class: "kind-dot stroke-dot-" + st.mode }), mode]));
    });
    if (!items.length) items.push(el("li", { class: "drawing-item muted", text: ed.teach ? "Nothing yet." : "No teach image yet." }));
    list.replaceChildren(...items);
    $("btn-clear-mask").disabled = !ed.mask.length;
  }
  function focusList(kind, i) {
    const lis = [...$("drawing-list").querySelectorAll("li[tabindex]")];
    const same = kind ? lis.find((li) => li.dataset.kind === kind && (kind !== "stroke" || li.querySelector("select").getAttribute("aria-label") === "Type of stroke " + (i + 1))) : null;
    (same || lis[0] || $("teach-stage")).focus({ preventScroll: true });
  }

  // -- zoom (mouse wheel over the teach image), moving the zoomed image (middle mouse button, or Space + drag) ------
  // Zoomed, the image gets its size and place in the stage (position: absolute) and the overlay follows it
  // (placeTeachOverlay): drawing stays in image pixels, the handles keep their size on the screen.
  const ZOOM_MAX = 16;
  const zoom = { z: 1, x: 0, y: 0, fitW: 0, fitH: 0, stageW: 0, stageH: 0 };
  let spaceHeld = false;
  function applyZoom() {
    const img = $("teach-img"), stage = $("teach-stage");
    if (zoom.z <= 1) {
      zoom.z = 1;
      img.removeAttribute("style");
      stage.style.height = "";
      stage.classList.remove("zoomed");
    } else {
      stage.classList.add("zoomed");
      stage.style.height = zoom.stageH + "px";
      Object.assign(img.style, { position: "absolute", left: zoom.x + "px", top: zoom.y + "px", width: zoom.fitW * zoom.z + "px",
        height: zoom.fitH * zoom.z + "px", maxWidth: "none", maxHeight: "none" });
    }
    $("zoom-label").textContent = Math.round(zoom.z * 100) + " %";
    $("btn-zoom-fit").disabled = zoom.z === 1;
    placeTeachOverlay();
  }
  function resetZoom() { if (zoom.z !== 1) { zoom.z = 1; applyZoom(); } }
  function clampPan() {
    const w = zoom.fitW * zoom.z, h = zoom.fitH * zoom.z;
    zoom.x = w <= zoom.stageW ? (zoom.stageW - w) / 2 : Math.min(0, Math.max(zoom.stageW - w, zoom.x));
    zoom.y = h <= zoom.stageH ? (zoom.stageH - h) / 2 : Math.min(0, Math.max(zoom.stageH - h, zoom.y));
  }
  function onTeachWheel(ev) {
    const img = $("teach-img"), stage = $("teach-stage");
    if (img.hidden || !ed.open || ev.ctrlKey) return;               // Ctrl + wheel: the browser's own zoom
    ev.preventDefault();
    if (zoom.z === 1) {
      zoom.fitW = img.clientWidth; zoom.fitH = img.clientHeight; zoom.x = img.offsetLeft; zoom.y = img.offsetTop;
      zoom.stageW = stage.clientWidth; zoom.stageH = stage.clientHeight;
    }
    const sr = stage.getBoundingClientRect();
    const mx = ev.clientX - sr.left, my = ev.clientY - sr.top;
    const dy = ev.deltaMode === 1 ? ev.deltaY * 16 : ev.deltaMode === 2 ? ev.deltaY * 400 : ev.deltaY;
    const z0 = zoom.z, z1 = Math.min(ZOOM_MAX, Math.max(1, z0 * Math.exp(-dy * 0.002)));
    if (z1 === z0) return;
    zoom.x = mx - (mx - zoom.x) * z1 / z0;                         // the image point under the mouse stays there
    zoom.y = my - (my - zoom.y) * z1 / z0;
    zoom.z = z1 < 1.02 ? 1 : z1;
    clampPan();
    applyZoom();
  }
  function onTeachStageResize() {
    if (zoom.z > 1 && $("teach-stage").clientWidth !== zoom.stageW) { zoom.z = 1; applyZoom(); return; }   // new layout: fit
    placeTeachOverlay();
  }

  // ---- settings drawer (kit.js) with this app's own fields: camera address + Discover, medium -------------------
  function addressField(id) {
    const input = el("input", { id, type: "text", spellcheck: "false", autocomplete: "off" });
    const btn = el("button", { type: "button", class: "btn btn-small btn-with-icon", title: "Look for GigE Vision cameras" }, icon("i-search"), document.createTextNode("Discover"));
    const found = el("ul", { class: "found", hidden: true });
    btn.onclick = async () => {
      btn.disabled = true;
      found.hidden = false;
      found.replaceChildren(el("li", { class: "empty", text: "Searching…" }));
      try {
        const list = await api("POST", "/cameras/discover");
        found.replaceChildren(...(list.length ? list.map((c) => {
          const li = el("li", { text: [c.vendor, c.model].filter(Boolean).join(" ") + " · " + (c.address || c.id) + (c.serial ? " · " + c.serial : "") });
          li.onclick = () => { input.value = c.protocol === "Fake" ? c.id : (c.address || c.id); found.hidden = true; };
          return li;
        }) : [el("li", { class: "empty", text: "No camera answered. Cameras on other networks: enter the IP address." })]));
      } catch (e) {
        found.replaceChildren(el("li", { class: "empty", text: "Discovery failed: " + errText(e) }));
      }
      btn.disabled = false;
    };
    return { node: el("div", {}, el("div", { class: "with-button" }, input, btn), found), input, wide: true };
  }
  async function fillMedia(select, current) {
    // the current value right away: a Save before the list arrives must not clear it
    select.replaceChildren(el("option", { value: "", text: "(none)" }), el("option", { value: current, text: current || "…" }));
    select.value = current;
    let media = [];
    try { media = (await api("GET", "/media")).media; } catch (e) { /* keep the current value */ }
    const opts = [el("option", { value: "", text: "(none)" })];
    for (const m of media) {
      opts.push(el("option", { value: m.name, text: m.name + (m.freeMb !== null ? " · " + Math.round(m.freeMb) + " MB free" : "") + (m.writable ? "" : " · read-only") }));
    }
    if (current && !media.some((m) => m.name === current)) opts.push(el("option", { value: current, text: current + " (not mounted)" }));
    select.replaceChildren(...opts);
    select.value = current;
  }
  function mediumField(id) {
    const select = el("select", { id });
    select.setValue = (v) => fillMedia(select, v || "");
    select.getValue = () => select.value;
    return { node: select, input: select };
  }
  const settings = Kit.setupSettings({
    field: (path, rule, def, id) => (path === "camera.address" ? addressField(id) : path === "storage.medium" ? mediumField(id) : null),
    onSaved: async () => { await refreshDetector(); await refreshLibrary(); },
  });

  // ---- help menu, tutorial ----------------------------------------------------------
  Kit.setupHelp([
    { title: "Welcome",
      text: "This tour shows the controls of the Shape Detector: it finds the patterns you taught in the camera image " +
        "and reports where they are (X, Y in pixels) and how they are turned. Step through it with the arrows (or the ← → keys); " +
        "the control of each step blinks. Everything stays usable while the tour is open." },
    { page: "detector", title: "Detect", when: () => can("operate"), target: () => $("btn-detect"),
      text: "Takes one image and finds the patterns in it. A PLC starts detections through the Data Layer (commands/detect) " +
        "and reads the results there (result/x, result/y, result/angle, ...)." },
    { page: "detector", title: "Live picture", when: () => can("operate"), target: () => $("btn-live"),
      text: "A live picture for setting up the camera: focus, exposure, position. Nothing is detected." },
    { page: "detector", title: "Continuous", when: () => can("operate"), target: () => $("btn-continuous"),
      text: "Detects again and again (the interval is in the settings) until you switch it off." },
    { title: "Pages", target: () => $("tabs"),
      text: "The detector with the image and the result, the taught patterns, and the history of the last results." },
    { title: "Image", page: "detector", target: () => $("stage"),
      text: "The newest image with the found objects: their outline, the reference point (cross) and the 0° direction (arrow)." },
    { page: "detector", title: "What the image shows", target: () => [$("btn-filter"), $("btn-names")],
      text: "Choose a pattern to see only its matches, on the image and in the result table. Names hides or shows the pattern names " +
        "on the image; the numbers stay. Both change only what you see: the detection and the Data Layer keep every object." },
    { page: "detector", title: "Result", target: () => $("result-h").closest(".card"),
      text: () => "Every found object: its pattern, X and Y of its reference point (pixels, y downwards), its angle (degrees, " +
        "clockwise) and how well it matches (score, 1 = exactly as taught). Click a row to show only that object on the image, " +
        "a column title to sort." + (can("configure") ? " The pen next to a pattern opens it in the editor." : "") },
    { page: "detector", title: "Camera", target: () => $("camera-h").closest(".card"),
      text: () => "The camera and its state." + (can("operate") ? " Reconnect closes and opens it again." : "") },
    { page: "patterns", title: "Patterns", target: () => $("library-h").closest(".card"),
      text: () => "The taught patterns. " + (can("configure") ? "Check the ones a detection looks for (none: all), " +
        "change one with Edit, or teach a new one. " : "Users with the configure permission teach and change them. ") +
        "The gear at the right end of the title row chooses the columns; a click on a column title sorts the table." },
    { page: "patterns", title: "Download and upload", target: () => [$("btn-export"), $("btn-import")],
      text: () => "Download saves all patterns in one JSON file (with their images)." + (can("configure")
        ? " Upload adds the patterns of such a file - from a backup or another controller; one with the same name replaces the pattern here."
        : "") },
    { page: "patterns", title: "Teach a pattern", when: () => can("configure"), target: () => $("btn-new-pattern"),
      text: "Take an image of the part and draw the area around it - a rectangle, a circle or a polygon (rotate it with the " +
        "round handle: its x axis is the part's 0° direction). The mouse wheel zooms into the image. Paint over parts to ignore, " +
        "choose the color the pattern is shown in, set the angle range and test it before saving. Parts that don't all look the same: " +
        "+ Example combines several of them (only the edges they share count), + Other view adds another side of the part, which is " +
        "reported as the same pattern." },
    { title: "History", page: "history", target: () => $("history-h").closest(".card"),
      text: "The last results (kept in RAM). Click a row to show its image on the Detector page, a column title to sort." },
    { title: "Settings", when: () => can("configure"), target: () => $("btn-settings"),
      text: "Camera, detection, live picture and storage. Stored in the ctrlX app data with the patterns, so they are " +
        "saved and loaded with configurations.", act: () => settings.open() },
    { title: "Your permission", when: () => !can("configure"), target: () => $("role"),
      text: () => Kit.anonymous ? "View only, without login: you see the results, but can't start a detection. The user button logs " +
        "you in with your ctrlX user for more."
        : can("operate") ? "Operator: you may run detections and the camera, but not teach patterns or change the settings."
        : "View only: you see the results, but can't start a detection. Ask an administrator for more." },
    { title: "Light or dark", target: () => $("btn-theme"),
      text: "Switches the page between light and dark mode. Each browser keeps its own choice." },
    { title: "Your login", when: () => !!$("btn-user") && !$("btn-user").hidden, target: () => $("btn-user"),
      text: () => Kit.anonymous ? "Log in with your ctrlX user to do more than look."
        : "Shows who is logged in on this page and the permission; Log out ends the login here." },
    { title: "Help", target: () => $("btn-help"),
      text: "Start this tour again, open the app's page, or see About: version, author, license." },
  ]);

  // ---- start ---------------------------------------------------------------
  // one handler per element (onclick/onsubmit): see docs/ctrlx/gotchas.md #35
  $("btn-detect").onclick = doDetect;
  $("btn-continuous").onclick = toggleContinuous;
  $("btn-live").onclick = () => (liveOn ? stopLive() : startLive());
  $("btn-download").onclick = download;
  showNames(namesOn);
  $("btn-names").onclick = toggleNames;
  $("btn-filter").onclick = () => setFilterMenu($("filter-menu").hidden);
  $("filter-menu").addEventListener("keydown", (ev) => menuKeys(ev, filterItems(), setFilterMenu, $("btn-filter")));
  $("btn-newest").onclick = () => {
    viewSeq = 0; $("viewing-note").hidden = true; updateDownload();
    if (det && det.last) showResult(det.last);
    refreshHistory();
  };
  $("btn-reconnect").onclick = async () => { try { await api("POST", "/camera/reconnect"); } catch (e) { showBanner(errText(e)); } refreshDetector(); };
  $("btn-new-pattern").onclick = () => openEditor(null);
  $("btn-editor-close").onclick = () => closeEditor(false);
  $("btn-teach-camera").onclick = () => teachFrom("camera");
  $("btn-teach-result").onclick = () => teachFrom("result");
  $("btn-teach-upload").onclick = () => $("teach-file").click();
  $("teach-file").onchange = () => teachFrom("file");
  $("btn-back-teach").onclick = showTeachImage;
  for (const b of document.querySelectorAll("[data-tool]")) b.onclick = () => { selectTool(b.dataset.tool); drawTeachOverlay(); };
  $("brush-size").oninput = () => { $("brush-size-val").textContent = $("brush-size").value; };
  $("btn-clear-mask").onclick = () => {
    if (!ed.mask.length) return;
    ed.mask = [];
    if (ed.sel && ed.sel.kind === "stroke") ed.sel = null;
    areaChanged();
  };
  $("btn-shape").onclick = () => setShapeMenu($("shape-menu").hidden);
  $("shape-menu").addEventListener("keydown", (ev) => menuKeys(ev, shapeItems(), setShapeMenu, $("btn-shape")));
  for (const b of shapeItems()) b.onclick = () => {
    setShapeMenu(false);
    $("btn-shape").focus();
    if (b.dataset.shape !== ed.shape) changeShape(b.dataset.shape); else { selectTool("rect"); drawTeachOverlay(); }
  };
  $("p-color").oninput = () => { ed.dirty = true; drawTeachOverlay(); };
  $("btn-zoom-fit").onclick = resetZoom;
  for (const id of ["r-x", "r-y", "r-w", "r-h", "r-a"]) $(id).onchange = rectFromFields;
  $("btn-add-view").onclick = addView;
  for (const id of ["p-method", "p-polarity", "p-contrast", "p-agreement"]) $(id).onchange = () => { ed.dirty = true; ed.testResult = null; schedulePreview(); };
  for (const id of ["p-name", "p-amin", "p-amax", "p-minscore", "p-maxcount", "p-smin", "p-smax"]) $(id).oninput = () => { ed.dirty = true; };
  $("p-symmetry").onchange = () => { ed.dirty = true; if (ed.preview) schedulePreview(0); };
  $("pattern-form").onsubmit = savePattern;
  $("btn-pattern-test").onclick = () => runTest(false);
  $("btn-pattern-test-cam").onclick = () => runTest(true);
  const tov = $("teach-overlay");
  tov.onpointerdown = onTeachDown;
  tov.onpointermove = onTeachMove;
  tov.onpointerup = onTeachUp;
  tov.onpointercancel = () => { ed.drag = null; drawTeachOverlay(); };
  tov.ondblclick = onTeachDblClick;
  tov.addEventListener("mousedown", (ev) => { if (ev.button === 1) ev.preventDefault(); });   // no auto-scroll
  tov.onpointerleave = () => { if (ed.drawing && ed.hover) { ed.hover = null; drawTeachOverlay(); } };
  const tstage = $("teach-stage");
  tstage.addEventListener("wheel", onTeachWheel, { passive: false });
  tstage.onkeydown = onTeachKey;
  tstage.onblur = () => { spaceHeld = false; };
  document.addEventListener("keyup", (ev) => { if (ev.key === " ") spaceHeld = false; });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && ed.drag && !settings.isOpen()) { ed.drag = null; drawTeachOverlay(); }
  });
  new ResizeObserver(placeOverlay).observe($("stage"));
  new ResizeObserver(onTeachStageResize).observe($("teach-stage"));
  // the result table, the pattern library's head: columns, download, upload
  $("btn-show-all").onclick = () => showOnly(null);
  $("btn-export").onclick = exportPatterns;
  $("btn-import").onclick = () => $("import-file").click();
  $("import-file").onchange = importPatterns;
  buildColumnsMenu();
  $("btn-columns").onclick = () => setColumnsMenu($("cols-menu").hidden);
  $("cols-menu").addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") { ev.stopPropagation(); setColumnsMenu(false); $("btn-columns").focus(); }
  });
  document.addEventListener("pointerdown", (ev) => {
    if (!$("cols-menu").hidden && !ev.target.closest("#cols-wrap")) setColumnsMenu(false);
    if (!$("shape-menu").hidden && !ev.target.closest("#area-tool")) setShapeMenu(false);
    if (!$("filter-menu").hidden && !ev.target.closest("#filter-wrap")) setFilterMenu(false);
  });
  fillSymmetryOptions(null);

  (async function init() {
    await refreshStatus();
    tabs = Kit.setupTabs({ onShow: (page) => { if (page === "detector") placeOverlay(); if (page === "patterns") placeTeachOverlay(); } });
    await refreshLibrary();
    await refreshDetector();
    await refreshHistory();
    if (det && !det.last) $("placeholder").textContent = can("operate") ? "No image yet - press Detect." : "No image yet.";
    Kit.ready();                                   // for tools/ui_check.py (screenshots wait for it)
    if (location.hash === "#settings") settings.open();
    setInterval(() => { if (Kit.hasSession) refreshStatus(); }, 5000);   // not while the login screen waits
    (function poll() {
      (Kit.hasSession ? refreshDetector() : Promise.resolve())
        .finally(() => setTimeout(poll, det && det.continuous ? 400 : 1000));
    })();
    // logged in, logged out (kit.js): the role and with it the controls change at once; a viewer has no live picture
    document.addEventListener("kit:session", async () => {
      refreshDetector();
      refreshHistory();
      refreshLibrary();
      await refreshStatus();
      if (liveOn && !can("operate")) stopLive();
      if (ed.open && !can("configure")) closeEditor(true);
    });
  })();
})();
