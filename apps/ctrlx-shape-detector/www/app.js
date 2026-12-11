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
  const colorOf = (pid) => COLORS[((pid || 1) - 1) % COLORS.length];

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

  // draw found objects into an overlay: box, edge dots, cross, 0-degree arrow, label. pat(o) -> its pattern listing
  function drawObjects(ov, objects, pat, scale, numbered) {
    objects.forEach((o, i) => {
      const p = pat(o);
      const color = colorOf(o.pattern);
      const T = poseFn(o);
      const g = svg("g", { class: "obj", style: "--c:" + color });
      let half = 20 * scale;
      if (p && p.taught) {
        const box = p.taught.box.map(T);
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
      const label = (numbered ? (i + 1) + " " : "") + (o.name || (p && p.name) || "") + (numbered ? "" : " " + fix(o.score, 3));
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
    drawOverlay();
  }
  const selectedIds = () => (library.selected && library.selected.length ? library.selected : library.patterns.map((p) => p.id));

  function thumbSvg(p) {
    const s = svg("svg", { class: "shape-thumb", viewBox: "0 0 64 48", "aria-hidden": "true" });
    if (!p.taught) return s;
    const pts = p.taught.box.concat(p.taught.outline);
    const xs = pts.map((q) => q[0]), ys = pts.map((q) => q[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const k = Math.min(56 / Math.max(1, x1 - x0), 40 / Math.max(1, y1 - y0));
    const map = ([x, y]) => [32 + (x - (x0 + x1) / 2) * k, 24 + (y - (y0 + y1) / 2) * k];
    s.append(svg("polygon", { class: "thumb-box", points: p.taught.box.map(map).map((q) => q.join(",")).join(" ") }));
    s.append(svg("path", { class: "thumb-edges", d: dotsPath(p.taught.outline.map(map)), style: "stroke:" + colorOf(p.id) }));
    return s;
  }

  function renderLibrary() {
    const body = $("library-body");
    if (!body) return;
    const pats = library.patterns || [];
    $("library-count").textContent = pats.length ? "(" + pats.length + ")" : "";
    const chosen = library.selected || [];
    const missing = chosen.filter((id) => !byId.has(id));
    $("selection-note").textContent = !pats.length ? "No pattern taught yet." + (can("configure") ? " Start with New pattern." : "")
      : !chosen.length ? "Detection looks for all patterns (none is chosen on its own)."
      : "Detection looks for the checked patterns, in this order: " + chosen.filter((id) => byId.has(id)).map((id) => byId.get(id).name).join(", ") + "." +
        (missing.length ? " Missing: " + missing.join(", ") + "." : "");
    if (!pats.length) { body.replaceChildren(el("tr", {}, el("td", { colspan: "9", class: "muted", text: "No patterns." }))); return; }
    const use = new Set(selectedIds());
    const conf = can("configure");
    body.replaceChildren(...pats.map((p) => {
      const cb = el("input", { type: "checkbox", "aria-label": "Detect " + p.name });
      cb.checked = use.has(p.id);
      cb.disabled = !conf;
      cb.onchange = () => saveSelection();
      cb.dataset.id = String(p.id);
      const sym = p.symmetryUsed;
      const angles = (p.angleMax - p.angleMin >= 360 ? "all" : fix(p.angleMin, 0) + "…" + fix(p.angleMax, 0) + "°") +
        (p.mirror ? " · mirrored" : "") + (p.scale && p.scale.enabled ? " · size " + p.scale.min + "–" + p.scale.max : "");
      const name = el("td", {}, el("span", { class: "pat-name", text: p.name }));
      if (p.error) name.append(el("div", { class: "error small", text: p.error }));
      const actions = el("td", { class: "row-actions" });
      if (conf) {
        const edit = el("button", { type: "button", class: "btn btn-small btn-with-icon", title: "Change the pattern" }, icon("i-pencil"), document.createTextNode("Edit"));
        edit.onclick = () => openEditor(p.id);
        const del = el("button", { type: "button", class: "btn btn-small btn-ghost btn-square", title: "Delete the pattern", "aria-label": "Delete " + p.name }, icon("i-trash"));
        del.onclick = () => deletePattern(p);
        actions.append(edit, del);
      }
      return el("tr", {},
        el("td", { class: "use" }, cb), el("td", { class: "num", text: String(p.id) }),
        el("td", {}, thumbSvg(p)), name,
        el("td", { text: (p.method === "gray" ? "Gray values" : "Edges") + (p.polarity === "any" ? " · any polarity" : "") }),
        el("td", { text: SYMMETRY_TEXT(sym) + (p.symmetry === -1 ? " (auto)" : "") }),
        el("td", { text: angles }), el("td", { class: "num", text: fix(p.minScore, 2) }), actions);
    }));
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
    drawObjects(ov, shown.result.objects, (o) => byId.get(o.pattern), scale, true);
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
    const body = $("objects-body");
    if (r.objects.length) {
      body.replaceChildren(...r.objects.map((o, i) => el("tr", {},
        el("td", { class: "num", text: String(i + 1) }),
        el("td", {}, el("span", { class: "swatch", style: "background:" + colorOf(o.pattern) }), document.createTextNode(o.name +
          (o.mirrored ? " (mirrored)" : "") + (o.scale && Math.abs(o.scale - 1) > 1e-6 ? " ×" + fix(o.scale, 3) : ""))),
        el("td", { class: "num", text: fix(o.x, 2) }), el("td", { class: "num", text: fix(o.y, 2) }),
        el("td", { class: "num", text: fix(o.angle, 2) + "°" }), el("td", { class: "num", text: fix(o.score, 3) }))));
    } else {
      body.replaceChildren(el("tr", {}, el("td", { colspan: "6", class: "muted", text: r.error ? "No detection." : "No object found." })));
    }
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
  async function refreshHistory() {
    let list;
    try { list = await api("GET", "/history"); } catch (e) { return; }
    historySeq = list.length ? list[0].sequence : 0;
    $("history-count").textContent = list.length ? "(" + list.length + ")" : "";
    $("history-tab-count").textContent = String(list.length);
    $("history-tab-count").hidden = !list.length;
    const keep = new Set(list.map((r) => r.sequence));
    for (const [seq, url] of thumbs) if (!keep.has(seq)) { URL.revokeObjectURL(url); thumbs.delete(seq); }
    const body = $("history-body");
    if (!list.length) { body.replaceChildren(el("tr", {}, el("td", { colspan: "6", class: "muted", text: "No results yet." }))); return; }
    body.replaceChildren(...list.map((r) => {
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
    for (const tr of $("history-body").children) tr.classList.toggle("selected", tr.firstChild && tr.firstChild.textContent === String(r.sequence));
  }

  function download() {
    const last = det && det.last;
    if (!last) return;
    Kit.download("/images/" + last.sequence + "/full", "shape-detector-" + last.sequence + ".png")
      .catch((e) => showBanner("Download failed: " + (e.status === 404 ? "only the newest result has a full-size image" : errText(e))));
  }

  // ---- teach editor (configure role) -------------------------------------------------
  // ed.teach: the image the pattern is drawn on; ed.test: another image the pattern was tested on (shown instead)
  const ed = { open: false, pid: null, teach: null, test: null, showing: "teach", rect: null, mask: [], region: null,
               tool: "rect", preview: null, testResult: null, drag: null, dirty: false, previewSeq: 0, taughtSym: null };
  const teachUrl = { url: null };
  const R = (v) => Math.round(v * 10) / 10;
  const PARAM_DEFAULTS = { name: "", method: "edge", polarity: "same", contrast: 0, angleMin: -180, angleMax: 180,
    mirror: false, scale: { enabled: false, min: 0.8, max: 1.2 }, minScore: 0.7, maxCount: 10, symmetry: -1 };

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
    $("p-method").value = p.method;
    $("p-polarity").value = p.polarity;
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
      rect: ed.rect, mask: ed.mask, searchRegion: ed.region,
    };
  }
  function fillRectFields() {
    const r = ed.rect;
    for (const [id, k] of [["r-x", "x"], ["r-y", "y"], ["r-w", "width"], ["r-h", "height"], ["r-a", "angle"]]) {
      if (document.activeElement !== $(id)) $(id).value = r ? R(r[k]) : "";
    }
  }

  async function openEditor(pid) {
    if (ed.open && ed.dirty && !(await Kit.confirm({ title: "Discard the changes?", text: "The pattern being edited is not saved.", ok: "Discard", danger: true }))) return;
    Object.assign(ed, { open: true, pid, teach: null, test: null, showing: "teach", rect: null, mask: [], region: null,
                        preview: null, testResult: null, drag: null, dirty: false });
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
    if (pid) {
      try {
        const p = await api("GET", "/patterns/" + pid);
        fillForm(Object.assign({}, PARAM_DEFAULTS, p));
        ed.rect = p.rect; ed.mask = p.mask || []; ed.region = p.searchRegion;
        ed.taughtSym = p.taught ? p.taught.symmetryDetected : null;
        const t = await api("POST", "/teach/pattern/" + pid);
        await useTeachImage(t);
      } catch (e) { showBanner("Pattern not loaded: " + errText(e)); }
    } else {
      fillForm(Object.assign({}, PARAM_DEFAULTS));
      if (det && det.last && det.last.width) $("teach-placeholder").textContent = "Take a camera image, use the newest result's image or upload one.";
    }
    fillRectFields();
    renderModelInfo();
    selectTool("rect");
    $("editor").scrollIntoView({ block: "start", behavior: "smooth" });
  }
  async function closeEditor(force) {
    if (!force && ed.dirty && !(await Kit.confirm({ title: "Discard the changes?", text: "The pattern is not saved.", ok: "Discard", danger: true }))) return;
    ed.open = false;
    $("editor").hidden = true;
  }

  async function useTeachImage(t, asTest) {
    const { blob } = await apiBlob("/teach/" + t.teachId + ".jpg");
    if (asTest) { ed.test = t; ed.showing = "test"; } else { ed.teach = t; ed.test = null; ed.showing = "teach"; ed.testResult = null; }
    await setImageOn($("teach-img"), $("teach-placeholder"), $("teach-stage"), blob, teachUrl, placeTeachOverlay);
    $("teach-source").textContent = asTest ? "" : "Teach image: " + t.width + " × " + t.height + " · " + t.source;
    updateTeachNote();
    if (!asTest) schedulePreview(0);
  }
  async function showTeachImage() {
    if (!ed.teach) return;
    ed.showing = "teach";
    ed.testResult = null;
    const { blob } = await apiBlob("/teach/" + ed.teach.teachId + ".jpg");
    await setImageOn($("teach-img"), $("teach-placeholder"), $("teach-stage"), blob, teachUrl, placeTeachOverlay);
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
      if (sizeChanged) { ed.rect = null; ed.mask = []; ed.region = null; fillRectFields(); }
      ed.dirty = ed.dirty || Boolean(ed.pid);
      await useTeachImage(t);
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
    previewTimer = setTimeout(runPreview, delay === undefined ? 350 : delay);
  }
  async function runPreview() {
    if (!ed.teach || !ed.rect) { renderModelInfo(); drawTeachOverlay(); return; }
    const seq = ++ed.previewSeq;
    $("pattern-state").textContent = "Teaching…";
    try {
      const p = await api("POST", "/teach/preview", Object.assign(readParams(), { teachId: ed.teach.teachId, name: "preview" }));
      if (seq !== ed.previewSeq) return;
      ed.preview = p;
      ed.previewError = null;
      ed.taughtSym = p.taught.symmetryDetected;
      fillSymmetryOptions(ed.taughtSym);
    } catch (e) {
      if (seq !== ed.previewSeq) return;
      ed.preview = null;
      ed.previewError = errText(e);
    }
    $("pattern-state").textContent = "";
    renderModelInfo();
    drawTeachOverlay();
  }

  function renderModelInfo() {
    const box = $("model-info");
    const parts = [];
    if (!ed.teach) parts.push(el("p", { class: "muted", text: "No teach image yet." }));
    else if (!ed.rect) parts.push(el("p", { class: "muted", text: "Draw the rectangle around the part (Rectangle tool: drag on the image)." }));
    else if (ed.previewError) parts.push(el("p", { class: "error", text: ed.previewError }));
    else if (ed.preview) {
      const t = ed.preview.taught;
      const scores = Object.entries(t.symmetryScores || {}).filter(([k]) => k !== "baseline").map(([k, v]) => k + ": " + v).join(", ");
      parts.push(el("dl", { class: "kv" },
        el("dt", { text: "Edges" }), el("dd", { text: t.points[0] + " points · " + t.levels + " pyramid levels" }),
        el("dt", { text: "Contrast" }), el("dd", { text: t.contrast + (Number($("p-contrast").value) ? "" : " (automatic)") }),
        el("dt", { text: "Symmetry" }), el("dd", { title: "self-match at the n-fold angles: " + scores, text: "detected: " + SYMMETRY_TEXT(t.symmetryDetected) +
          (ed.preview.symmetryUsed !== t.symmetryDetected ? " · used: " + SYMMETRY_TEXT(ed.preview.symmetryUsed) : "") }),
        el("dt", { text: "Reference" }), el("dd", { text: "x " + fix(t.ref[0], 2) + ", y " + fix(t.ref[1], 2) + " · angle " + fix(t.rectAngle, 2) + "°" })));
      if (t.warnings && t.warnings.length) parts.push(el("ul", { class: "warn-list" }, ...t.warnings.map((w) => el("li", { text: w }))));
    } else parts.push(el("p", { class: "muted", text: "Teaching…" }));
    if (ed.testResult) {
      const r = ed.testResult;
      parts.push(el("p", { class: "test-line" }, el("strong", { text: "Test: " }),
        document.createTextNode(r.objects.length + " found in " + fmtMs(r.detectMs) + (r.objects.length ? ":" : " - lower the min. score or check the angle range."))));
      if (r.objects.length) {
        parts.push(el("table", { class: "data test-table" },
          el("thead", {}, el("tr", {}, ...["#", "X", "Y", "Angle", "Score"].map((h) => el("th", { class: "num", text: h })))),
          el("tbody", {}, ...r.objects.map((o, i) => el("tr", {}, el("td", { class: "num", text: String(i + 1) }),
            el("td", { class: "num", text: fix(o.x, 2) }), el("td", { class: "num", text: fix(o.y, 2) }),
            el("td", { class: "num", text: fix(o.angle, 2) + "°" }), el("td", { class: "num", text: fix(o.score, 3) }))))));
      }
    }
    box.replaceChildren(...parts);
  }

  async function runTest(onNewImage) {
    if (!ed.teach || !ed.rect) { showBanner("Take a teach image and draw the rectangle first."); return; }
    $("btn-pattern-test").disabled = $("btn-pattern-test-cam").disabled = true;
    try {
      let imageId = ed.showing === "test" && ed.test ? ed.test.teachId : ed.teach.teachId;
      if (onNewImage) {
        $("pattern-state").textContent = "Taking an image…";
        const t = await api("POST", "/teach/camera");
        await useTeachImage(t, true);
        imageId = t.teachId;
      }
      $("pattern-state").textContent = "Testing…";
      const r = await api("POST", "/teach/test", Object.assign(readParams(), { teachId: ed.teach.teachId, imageId, name: "test" }));
      ed.testResult = r;
      if (!ed.preview) ed.preview = { taught: r.taught, symmetryUsed: r.symmetryUsed, edges: [] };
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
    const p = readParams();
    if (!ed.teach) errors.push("Take a teach image first.");
    if (!p.rect) errors.push("Draw the rectangle around the part.");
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
      const body = Object.assign(p, { teachId: ed.teach.teachId });
      const saved = ed.pid ? await api("PUT", "/patterns/" + ed.pid, body) : await api("POST", "/patterns", body);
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
      const c = tr.children[1];
      if (c && c.textContent === String(id)) { tr.classList.add("selected"); setTimeout(() => tr.classList.remove("selected"), 2000); }
    }
  }

  // -- drawing on the teach image ------------------------------------------------------
  function selectTool(tool) {
    ed.tool = tool;
    for (const b of document.querySelectorAll("[data-tool]")) setPressed(b, b.dataset.tool === tool);
    $("teach-stage").dataset.activeTool = tool;
  }
  function teachSize() { const t = ed.showing === "test" && ed.test ? ed.test : ed.teach; return t ? [t.width, t.height] : [0, 0]; }
  function placeTeachOverlay() {
    const [w, h] = teachSize();
    if (!placeOverlayOn($("teach-img"), $("teach-overlay"), w, h)) return;
    drawTeachOverlay();
  }
  const teachScale = () => teachSize()[0] / Math.max(1, $("teach-img").clientWidth);
  function rectCorners(r) {
    const a = r.angle * Math.PI / 180, c = Math.cos(a), s = Math.sin(a);
    return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([u, v]) => [r.x + c * u * r.width / 2 - s * v * r.height / 2, r.y + s * u * r.width / 2 + c * v * r.height / 2]);
  }
  const toFrame = (r, p) => { const a = r.angle * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), dx = p[0] - r.x, dy = p[1] - r.y; return [c * dx + s * dy, -s * dx + c * dy]; };
  const fromFrame = (r, u) => { const a = r.angle * Math.PI / 180, c = Math.cos(a), s = Math.sin(a); return [r.x + c * u[0] - s * u[1], r.y + s * u[0] + c * u[1]]; };
  const HANDLES = [["c", -1, -1], ["c", 1, -1], ["c", 1, 1], ["c", -1, 1], ["e", 0, -1], ["e", 1, 0], ["e", 0, 1], ["e", -1, 0]];
  const rotateDist = (scale) => 28 * scale;

  function drawTeachOverlay() {
    const ov = $("teach-overlay");
    ov.replaceChildren();
    if ($("teach-img").hidden) return;
    const scale = teachScale();
    const [W, H] = teachSize();
    if (ed.showing === "test") {
      if (ed.testResult && ed.preview) drawObjects(ov, ed.testResult.objects, () => ({ taught: ed.preview.taught, name: $("p-name").value || "test" }), scale, false);
      return;
    }
    const reg = ed.region;
    if (reg) {
      ov.append(svg("path", { class: "region-shade", "fill-rule": "evenodd",
        d: `M-0.5 -0.5H${W - 0.5}V${H - 0.5}H-0.5Z M${reg.x} ${reg.y}V${reg.y + reg.height}H${reg.x + reg.width}V${reg.y}Z` }));
      ov.append(svg("rect", { class: "region", x: reg.x, y: reg.y, width: reg.width, height: reg.height }));
    }
    for (const s of ed.mask) {
      const d = s.points.map((p, i) => (i ? "L" : "M") + p[0] + " " + p[1]).join("") + (s.points.length === 1 ? "h0.01" : "");
      ov.append(svg("path", { class: "stroke stroke-" + s.mode, d, "stroke-width": s.size }));
    }
    if (ed.preview && ed.preview.edges) ov.append(svg("path", { class: "teach-edges", d: dotsPath(ed.preview.edges) }));
    if (ed.testResult) drawObjects(ov, ed.testResult.objects, () => ({ taught: ed.preview && ed.preview.taught, name: "" }), scale, false);
    const r = ed.rect;
    if (r) {
      const cs = rectCorners(r);
      ov.append(svg("polygon", { class: "teach-rect", points: cs.map((q) => q.join(",")).join(" ") }));
      const top = fromFrame(r, [0, -r.height / 2]), rot = fromFrame(r, [0, -r.height / 2 - rotateDist(scale)]);
      ov.append(svg("line", { class: "teach-rect-line", x1: top[0], y1: top[1], x2: rot[0], y2: rot[1] }));
      // the 0-degree direction (the rectangle's x axis): the angle found objects report
      const ax = fromFrame(r, [r.width / 2 * 0.6, 0]);
      ov.append(svg("path", { class: "teach-axis", d: `M${r.x} ${r.y}L${ax[0]} ${ax[1]}` }));
      if (ed.tool === "rect") {
        const hs = 4.5 * scale;
        for (const [, u, v] of HANDLES) {
          const q = fromFrame(r, [u * r.width / 2, v * r.height / 2]);
          ov.append(svg("rect", { class: "handle", x: q[0] - hs, y: q[1] - hs, width: 2 * hs, height: 2 * hs }));
        }
        ov.append(svg("circle", { class: "handle handle-rot", cx: rot[0], cy: rot[1], r: 5.5 * scale }));
      }
      if (ed.preview && ed.preview.taught) {
        const [rx, ry] = ed.preview.taught.ref, k = 6 * scale;
        ov.append(svg("path", { class: "teach-ref", d: `M${rx - k} ${ry - k}L${rx + k} ${ry + k}M${rx - k} ${ry + k}L${rx + k} ${ry - k}` }));
      }
    }
    if (ed.drag && ed.drag.kind === "region-new" && ed.drag.box) {
      const b = ed.drag.box;
      ov.append(svg("rect", { class: "region", x: b.x, y: b.y, width: b.width, height: b.height }));
    }
  }

  function teachPoint(ev) {
    const r = $("teach-overlay").getBoundingClientRect();
    const [W, H] = teachSize();
    return [(ev.clientX - r.left) / r.width * W - 0.5, (ev.clientY - r.top) / r.height * H - 0.5];
  }
  function hitRect(p) {
    const r = ed.rect;
    if (!r) return null;
    const scale = teachScale(), tol = 9 * scale;
    const rot = fromFrame(r, [0, -r.height / 2 - rotateDist(scale)]);
    if (Math.hypot(p[0] - rot[0], p[1] - rot[1]) <= tol) return { kind: "rotate" };
    for (const [type, u, v] of HANDLES) {
      const q = fromFrame(r, [u * r.width / 2, v * r.height / 2]);
      if (Math.hypot(p[0] - q[0], p[1] - q[1]) <= tol) return { kind: type === "c" ? "corner" : "edge", u, v };
    }
    const f = toFrame(r, p);
    if (Math.abs(f[0]) <= r.width / 2 && Math.abs(f[1]) <= r.height / 2) return { kind: "move" };
    return null;
  }
  const CURSORS = { rotate: "grab", move: "move", corner: "nwse-resize", edge: "ew-resize" };
  function cursorFor(hit) {
    if (!hit) return "crosshair";
    if (hit.kind === "corner" || hit.kind === "edge") {
      // the handle's direction on the screen -> the nearest resize cursor
      const r = ed.rect, d = fromFrame(Object.assign({}, r, { x: 0, y: 0 }), [hit.u, hit.v]);
      const ang = ((Math.atan2(d[1], d[0]) * 180 / Math.PI) + 180) % 180;
      return ang < 22.5 || ang >= 157.5 ? "ew-resize" : ang < 67.5 ? "nwse-resize" : ang < 112.5 ? "ns-resize" : "nesw-resize";
    }
    return CURSORS[hit.kind];
  }

  function onTeachDown(ev) {
    if (ed.showing !== "teach" || !ed.teach || ev.button > 0) return;
    ev.preventDefault();
    $("teach-overlay").setPointerCapture(ev.pointerId);
    const p = teachPoint(ev);
    if (ed.tool === "rect") {
      const hit = hitRect(p);
      ed.drag = hit ? Object.assign({ start: p, rect0: Object.assign({}, ed.rect) }, hit) : { kind: "new", start: p };
    } else if (ed.tool === "ignore" || ed.tool === "keep") {
      const size = Number($("brush-size").value) * teachScale();
      ed.mask.push({ mode: ed.tool, size: R(Math.max(1, size)), points: [[R(p[0]), R(p[1])]] });
      ed.drag = { kind: "stroke" };
      drawTeachOverlay();
    } else if (ed.tool === "region") {
      ed.drag = { kind: "region-new", start: p, box: null };
    }
  }
  function onTeachMove(ev) {
    const p = teachPoint(ev);
    const d = ed.drag;
    if (!d) {
      if (ed.showing === "teach" && ed.tool === "rect") $("teach-overlay").style.cursor = cursorFor(hitRect(p));
      return;
    }
    if (d.kind === "new") {
      const x0 = Math.min(d.start[0], p[0]), x1 = Math.max(d.start[0], p[0]), y0 = Math.min(d.start[1], p[1]), y1 = Math.max(d.start[1], p[1]);
      if (x1 - x0 >= 2 && y1 - y0 >= 2) { ed.rect = { x: R((x0 + x1) / 2), y: R((y0 + y1) / 2), width: R(x1 - x0), height: R(y1 - y0), angle: 0 }; d.made = true; }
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
    } else if (d.kind === "stroke") {
      const s = ed.mask[ed.mask.length - 1], last = s.points[s.points.length - 1];
      if (Math.hypot(p[0] - last[0], p[1] - last[1]) >= Math.max(1, s.size / 4)) s.points.push([R(p[0]), R(p[1])]);
    } else if (d.kind === "region-new") {
      const [W, H] = teachSize();
      const x0 = Math.max(0, Math.min(d.start[0], p[0])), y0 = Math.max(0, Math.min(d.start[1], p[1]));
      const x1 = Math.min(W - 1, Math.max(d.start[0], p[0])), y1 = Math.min(H - 1, Math.max(d.start[1], p[1]));
      d.box = { x: Math.round(x0), y: Math.round(y0), width: Math.round(x1 - x0), height: Math.round(y1 - y0) };
    }
    fillRectFields();
    drawTeachOverlay();
  }
  function onTeachUp() {
    const d = ed.drag;
    ed.drag = null;
    if (!d) return;
    if (d.kind === "new" && (!d.made || ed.rect.width < 8 || ed.rect.height < 8)) {
      if (d.made) ed.rect = null;
      fillRectFields(); drawTeachOverlay();
      return;
    }
    if (d.kind === "region-new") {
      if (d.box && d.box.width >= 8 && d.box.height >= 8) { ed.region = d.box; ed.dirty = true; }
      drawTeachOverlay();
      return;
    }
    if (d.kind === "move" && d.rect0 && d.rect0.x === ed.rect.x && d.rect0.y === ed.rect.y) return;   // a click
    ed.dirty = true;
    ed.testResult = null;
    schedulePreview();
  }
  function rectFromFields() {
    const v = ["r-x", "r-y", "r-w", "r-h", "r-a"].map(num);
    if (v.some((x) => !isFinite(x)) || v[2] < 8 || v[3] < 8) return;
    ed.rect = { x: v[0], y: v[1], width: v[2], height: v[3], angle: v[4] };
    ed.dirty = true;
    ed.testResult = null;
    drawTeachOverlay();
    schedulePreview();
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
    { page: "detector", title: "Result", target: () => $("result-h").closest(".card"),
      text: "Every found object: its pattern, X and Y of its reference point (pixels, y downwards), its angle (degrees, " +
        "clockwise) and how well it matches (score, 1 = exactly as taught)." },
    { page: "detector", title: "Camera", target: () => $("camera-h").closest(".card"),
      text: () => "The camera and its state." + (can("operate") ? " Reconnect closes and opens it again." : "") },
    { page: "patterns", title: "Patterns", target: () => $("library-h").closest(".card"),
      text: () => "The taught patterns. " + (can("configure") ? "Check the ones a detection looks for (none: all), " +
        "change one with Edit, or teach a new one." : "Users with the configure permission teach and change them.") },
    { page: "patterns", title: "Teach a pattern", when: () => can("configure"), target: () => $("btn-new-pattern"),
      text: "Take an image of the part, draw a rectangle around it (rotate it with the round handle: the rectangle's x axis " +
        "is the part's 0° direction), paint over parts to ignore, set the angle range and test it before saving." },
    { title: "History", page: "history", target: () => $("history-h").closest(".card"),
      text: "The last results (kept in RAM). Click a row to show its image on the Detector page." },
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
  $("btn-clear-mask").onclick = () => { if (ed.mask.length) { ed.mask = []; ed.dirty = true; ed.testResult = null; drawTeachOverlay(); schedulePreview(); } };
  $("btn-clear-region").onclick = () => { ed.region = null; ed.dirty = true; drawTeachOverlay(); };
  for (const id of ["r-x", "r-y", "r-w", "r-h", "r-a"]) $(id).onchange = rectFromFields;
  for (const id of ["p-method", "p-polarity", "p-contrast"]) $(id).onchange = () => { ed.dirty = true; ed.testResult = null; schedulePreview(); };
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
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && ed.drag && !settings.isOpen()) { ed.drag = null; drawTeachOverlay(); }
  });
  new ResizeObserver(placeOverlay).observe($("stage"));
  new ResizeObserver(placeTeachOverlay).observe($("teach-stage"));
  fillSymmetryOptions(null);

  (async function init() {
    await refreshStatus();
    Kit.setupTabs({ onShow: (page) => { if (page === "detector") placeOverlay(); if (page === "patterns") placeTeachOverlay(); } });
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
