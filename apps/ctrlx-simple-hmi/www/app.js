// Simple HMI web UI - the Motion page: the master and the slave axis of the PLC program, each with Commands,
// Parameters, Status and a chart of its actual position. Plain JS, no build step, no CDN (devices are often offline).
// The Alarms and Recipes pages are in alarms.js and recipes.js: they get the values of every refresh through the
// event "hmi:update" ({snap, cfg}) and the helpers in window.SimpleHmi.
// Charts: this page's own uPlot chart (vendor/, MIT), not Kit.chart: zoom in / out, Start / Pause and the chart options
// in one row in the axis' head (the user's request 2026-12-09); a drag zooms in and holds the picture.
// Data: GET /hmi?since=<seq> every POLL_MS - the values of both axes and only the chart points after <seq>
// (src/app/hmi.py reads the PLC every plc.sampleIntervalMs). Writes: PUT /hmi/<axis>/<value> (operate role; view
// users see the same page with the controls disabled).
// The shared parts (token + API calls, roles, settings drawer, tabs, help menu + tutorial, About, light/dark, the
// login screen) are in kit.js - see the list at its top.
"use strict";

(function () {
  const { $, el, api, can } = Kit;
  const POLL_MS = 250;
  const KEEP_MS = 500;          // a held Reset is repeated this often (hmi.py sets it FALSE after 1.5 s without)
  const MIN_PRESS_MS = 200;     // a Reset stays TRUE at least this long, also after a short click
  const HOLD_MS = 1500;         // after a write, the PLC's answer replaces the control's value only after this
  const WINDOWS = [10, 20, 30, 60, 120, 300, 600];   // chart time ranges [s]; zoom in/out steps through them
  const CHART_H = 270;
  const AXES = [{ id: "master", title: "Master Axis" }, { id: "slave", title: "Slave Axis", gear: true }];
  const LAMPS = ["powerOn", "error", "inSynch", "inMotion"];
  const STORE_KEY = Kit.PREFIX.slice(1) + ".chart.";  // + axis: this browser's chart options

  let cfg = null;               // GET /hmi?config=1 "config": modes, gear ratio range, cam builder page, labels
  let snap = null;              // the last GET /hmi
  let seq = 0;                  // the last chart point received
  const buf = { t: [], master: [], slave: [] };   // chart points: t in s (uPlot), positions in deg (null = gap)
  const axes = {};              // axis id -> {axis, node, parts, chart, view, ...}

  // ---- numbers ---------------------------------------------------------------------------------------------------
  // PLC REALs (float32) with the fewest digits that give the same float32: 0.1, not 0.10000000149011612 (kit.js)
  const f32 = Kit.f32;
  const fmtNum = (v) => (v === null || v === undefined ? "–" : String(Number(f32(v).toFixed(3))));
  const two = (n) => String(n).padStart(2, "0");
  function fmtStamp(sec) {
    const d = new Date(sec * 1000);
    return d.toLocaleDateString() + " " + two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds());
  }

  // ---- this browser's chart options --------------------------------------------------------------------------------
  function loadView(id) {
    const view = { window: 60, live: true, end: null, yAuto: true, yMin: 0, yMax: 360 };   // live / end: not kept
    try {
      const saved = JSON.parse(localStorage.getItem(STORE_KEY + id) || "{}");
      if (WINDOWS.includes(saved.window)) view.window = saved.window;
      if (typeof saved.yAuto === "boolean") view.yAuto = saved.yAuto;
      if (isFinite(saved.yMin) && isFinite(saved.yMax) && saved.yMin < saved.yMax) Object.assign(view, { yMin: saved.yMin, yMax: saved.yMax });
    } catch (e) { /* storage blocked or old content: the defaults */ }
    return view;
  }
  function saveView(a) {
    const { window: w, yAuto, yMin, yMax } = a.view;
    try { localStorage.setItem(STORE_KEY + a.axis.id, JSON.stringify({ window: WINDOWS.includes(w) ? w : 60, yAuto, yMin, yMax })); }
    catch (e) { /* storage blocked: for this page only */ }
  }

  // ---- the axis cards (#axis-tpl) ------------------------------------------------------------------------------------
  function buildAxis(axis) {
    const node = $("axis-tpl").content.firstElementChild.cloneNode(true);
    node.id = "axis-" + axis.id;
    const parts = {};
    for (const n of node.querySelectorAll("[data-part]")) { parts[n.dataset.part] = n; n.id = axis.id + "-" + n.dataset.part; }
    parts.title.textContent = axis.title;
    node.setAttribute("aria-labelledby", parts.title.id);
    parts.tools.setAttribute("aria-label", axis.title + " chart");
    for (const [part, label] of [["zoomIn", "Zoom in"], ["zoomOut", "Zoom out"], ["play", "Start"], ["pause", "Pause"],
      ["edit", "Chart options"]])
      parts[part].setAttribute("aria-label", label + " (" + axis.title + ")");
    parts.mode.setAttribute("aria-labelledby", parts.modeLabel.id + " " + parts.modeValue.id);
    parts.modeMenu.setAttribute("aria-labelledby", parts.modeLabel.id);
    parts.positionLabel.htmlFor = parts.position.id;
    parts.velocityLabel.htmlFor = parts.velocity.id;
    parts.gearRatioLabel.htmlFor = parts.gearRatio.id;
    parts.gearValue.htmlFor = parts.gearRatio.id;
    parts.gearRow.hidden = !axis.gear;
    parts.reset.setAttribute("aria-pressed", "false");
    parts.cam.title = "Cam builder: edit the FlexProfile of the " + axis.title.toLowerCase();
    parts.cam.setAttribute("aria-label", "Open the cam builder (" + axis.title + ")");
    $("axes").append(node);
    const a = { axis, node, parts, chart: null, view: loadView(axis.id), hold: {}, pressed: false, msgTimer: null };
    axes[axis.id] = a;
    setupReset(a);
    setupMode(a);
    for (const key of ["position", "velocity"]) setupNumber(a, key);
    setupGear(a);
    setupChartTools(a);
    parts.cam.onclick = () => openCam(a);
    return a;
  }

  function showMsg(a, text) {
    clearTimeout(a.msgTimer);
    a.parts.msg.textContent = text;
    a.parts.msg.hidden = !text;
    if (text) a.msgTimer = setTimeout(() => showMsg(a, ""), 8000);
  }
  const held = (a, key) => (a.hold[key] || 0) > Date.now();

  async function write(a, key, value) {
    a.hold[key] = Date.now() + HOLD_MS;
    try {
      await api("PUT", "/hmi/" + a.axis.id + "/" + key, { value });
      showMsg(a, "");
      return true;
    } catch (e) {
      a.hold[key] = 0;
      showMsg(a, "Not written: " + e.message);
      return false;
    }
  }
  // the controls that write the PLC: operate role, a Data Layer connection and a readable variable
  function writable(a, key) {
    return can("operate") && !!snap && snap.connected && !(key in snap.axes[a.axis.id].missing);
  }
  function missingTitle(a, key) {
    const result = snap && snap.axes[a.axis.id].missing[key];
    return result ? cfg.axes[a.axis.id].paths[key] + ": " + result : "";
  }

  // ---- Reset: momentary - TRUE while held (pointer, Space or Enter), repeated every KEEP_MS ----------------------------
  function setupReset(a) {
    const b = a.parts.reset;
    let chain = Promise.resolve(), timer = null, since = 0;
    function send(value) {   // in order: a release never overtakes its press
      chain = chain.then(() => api("PUT", "/hmi/" + a.axis.id + "/reset", { value }))
        .then(() => { if (!value) showMsg(a, ""); }, (e) => showMsg(a, "Reset: " + e.message));
    }
    function press() {
      if (a.pressed || b.disabled) return;
      a.pressed = true;
      since = Date.now();
      b.classList.add("pressed");
      b.setAttribute("aria-pressed", "true");
      send(true);
      timer = setInterval(() => send(true), KEEP_MS);
    }
    function release() {
      if (!a.pressed) return;
      a.pressed = false;
      clearInterval(timer);
      b.classList.remove("pressed");
      b.setAttribute("aria-pressed", "false");
      setTimeout(() => send(false), Math.max(0, MIN_PRESS_MS - (Date.now() - since)));
    }
    a.releaseReset = release;
    b.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0) return;
      b.setPointerCapture(ev.pointerId);   // the release reaches the button also off it
      press();
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture", "blur"]) b.addEventListener(type, release);
    b.addEventListener("keydown", (ev) => {
      if ((ev.key === " " || ev.key === "Enter") && !ev.repeat) { ev.preventDefault(); press(); }
    });
    b.addEventListener("keyup", (ev) => { if (ev.key === " " || ev.key === "Enter") { ev.preventDefault(); release(); } });
    b.addEventListener("contextmenu", (ev) => ev.preventDefault());   // a long touch is a long press, not a menu
  }
  window.addEventListener("blur", () => Object.values(axes).forEach((a) => a.releaseReset()));
  document.addEventListener("visibilitychange", () => { if (document.hidden) Object.values(axes).forEach((a) => a.releaseReset()); });

  // ---- Mode: a list that opens on click (arrow keys move in the open list, they don't write) -------------------------
  function setupMode(a) {
    const { mode: btn, modeMenu: menu } = a.parts;
    const options = () => [...menu.querySelectorAll("[role=option]")];
    function open() {
      if (btn.disabled) return;
      menu.hidden = false;
      btn.setAttribute("aria-expanded", "true");
      const sel = options().find((o) => o.getAttribute("aria-selected") === "true") || options()[0];
      if (sel) sel.focus();
    }
    function close(focus) {
      if (menu.hidden) return;
      menu.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      if (focus) btn.focus();
    }
    a.closeMode = close;
    async function choose(option) {
      close(true);
      const value = Number(option.dataset.value);
      showMode(a, value);
      if (!await write(a, "mode", value)) showMode(a, snap && snap.axes[a.axis.id].values.mode);
    }
    btn.addEventListener("click", () => (menu.hidden ? open() : close(false)));
    btn.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault(); open(); }
    });
    menu.addEventListener("click", (ev) => { const o = ev.target.closest("[role=option]"); if (o) choose(o); });
    menu.addEventListener("keydown", (ev) => {
      const list = options(), i = list.indexOf(document.activeElement);
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        list[Math.min(list.length - 1, Math.max(0, i + (ev.key === "ArrowDown" ? 1 : -1)))].focus();
      } else if (ev.key === "Home" || ev.key === "End") {
        ev.preventDefault();
        list[ev.key === "Home" ? 0 : list.length - 1].focus();
      } else if ((ev.key === "Enter" || ev.key === " ") && i >= 0) {
        ev.preventDefault();
        choose(list[i]);
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        ev.stopPropagation();
        close(true);
      } else if (ev.key === "Tab") {
        close(false);
      }
    });
    document.addEventListener("pointerdown", (ev) => { if (!ev.target.closest("#" + menu.id + ", #" + btn.id)) close(false); });
  }
  function fillModes(a) {
    a.parts.modeMenu.replaceChildren(...cfg.modes.map((m) => el("li", {
      role: "option", tabindex: "-1", "data-value": String(m.value), "aria-selected": "false", text: m.name })));
  }
  // the mode shown: the PLC's (or the one just chosen); the cam builder button only with ModeFlexProfile
  function showMode(a, value) {
    const m = cfg.modes.find((x) => x.value === value);
    a.parts.modeValue.textContent = m ? m.name : value === null || value === undefined ? "–" : "Unknown (" + value + ")";
    for (const o of a.parts.modeMenu.children) o.setAttribute("aria-selected", String(Number(o.dataset.value) === value));
    a.parts.cam.hidden = value !== cfg.flexProfile;
  }

  // ---- Position, Velocity: Enter (or leaving the field) writes, Esc goes back to the PLC's value -----------------------
  function setupNumber(a, key) {
    const input = a.parts[key];
    let shown = "";
    a.setNumber = a.setNumber || {};
    a.setNumber[key] = (text) => { shown = text; if (document.activeElement !== input) input.value = text; };
    let sending = null;
    async function commit() {
      if (input.value === shown || input.value === sending || input.readOnly) return;
      const value = Number(input.value);
      if (input.value.trim() === "" || !isFinite(value)) { showMsg(a, "Not written: enter a number"); input.value = shown; return; }
      sending = input.value;
      input.classList.add("sending");
      const ok = await write(a, key, value);
      input.classList.remove("sending");
      sending = null;
      if (ok) shown = input.value;
      else if (document.activeElement !== input) input.value = shown;
    }
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); commit().then(() => input.blur()); }
      if (ev.key === "Escape") { input.value = shown; input.blur(); }
    });
    input.addEventListener("change", commit);
    input.addEventListener("blur", () => { if (!held(a, key)) input.value = shown; });
  }

  // ---- Gear ratio (slave): a slider; the value is written when it is let go ------------------------------------------------
  function setupGear(a) {
    const range = a.parts.gearRatio;
    let dragging = false;
    a.gearBusy = () => dragging;
    range.addEventListener("pointerdown", () => { dragging = true; });
    range.addEventListener("pointerup", () => { dragging = false; });
    range.addEventListener("input", () => { a.parts.gearValue.textContent = range.value; });
    range.addEventListener("change", () => { dragging = false; write(a, "gearRatio", Number(range.value)); });
  }

  // ---- values -> page ---------------------------------------------------------------------------------------------------
  function render() {
    const s = snap;
    for (const a of Object.values(axes)) {
      const st = s.axes[a.axis.id], v = st.values, p = a.parts;
      for (const key of LAMPS) {
        const on = v[key] === true, lamp = p[key];
        lamp.classList.toggle("on", on);
        lamp.classList.toggle("unknown", typeof v[key] !== "boolean");
        lamp.title = missingTitle(a, key) || (lamp.textContent + ": " + (typeof v[key] === "boolean" ? (on ? "TRUE" : "FALSE") : "–"));
        lamp.setAttribute("aria-label", lamp.textContent + ": " + (typeof v[key] === "boolean" ? (on ? "on" : "off") : "unknown"));
      }
      const errText = v.error === true ? [v.errorNum, v.errorMsg].filter((x) => x).join(" · ") || "Error" : "";
      if (p.errorText.textContent !== errText) p.errorText.textContent = errText;
      p.errorText.hidden = !errText;

      // writing controls: operate role, connected, variable there
      const canMode = writable(a, "mode");
      p.mode.disabled = !canMode;
      if (!canMode) a.closeMode(false);
      p.mode.title = missingTitle(a, "mode");
      if (!held(a, "mode")) showMode(a, v.mode);
      p.reset.disabled = !writable(a, "reset");
      p.reset.title = missingTitle(a, "reset") || (can("operate") ? "TRUE while held" : "");
      if (p.reset.disabled && a.pressed) a.releaseReset();
      for (const key of ["position", "velocity"]) {
        const input = p[key];
        input.readOnly = !writable(a, key);
        input.classList.toggle("missing", key in st.missing);
        input.title = missingTitle(a, key);
        if (!held(a, key)) a.setNumber[key](v[key] === null || v[key] === undefined ? "" : String(f32(v[key])));
      }
      if (a.axis.gear) {
        const range = p.gearRatio, g = cfg.gearRatio;
        range.min = String(g.min);
        range.max = String(g.max);
        range.disabled = !writable(a, "gearRatio");
        range.title = missingTitle(a, "gearRatio") || g.min + " … " + g.max;
        if (!held(a, "gearRatio") && !a.gearBusy() && typeof v.gearRatio === "number") {
          range.value = String(v.gearRatio);
          p.gearValue.textContent = String(v.gearRatio);
        } else if (typeof v.gearRatio !== "number" && !a.gearBusy()) {
          p.gearValue.textContent = "–";
        }
      }
    }
    plcBanner(s);
  }

  function plcBanner(s) {
    let text = "";
    if (!s.connected) {
      text = "No PLC values: " + (s.error || "no Data Layer connection") + ".";
    } else {
      const gone = [];
      for (const a of Object.values(axes)) {
        for (const [key, result] of Object.entries(s.axes[a.axis.id].missing)) gone.push(cfg.axes[a.axis.id].paths[key] + " (" + result + ")");
      }
      if (gone.length) {
        text = "PLC variables not found: " + gone.slice(0, 4).join(", ") + (gone.length > 4 ? " and " + (gone.length - 4) + " more" : "") +
          ". Is the PLC program loaded and running?" + (can("configure") ? " The paths are in Settings → PLC." : "");
      }
    }
    const b = $("plc-banner");
    if (b.textContent !== text) b.textContent = text;
    b.hidden = !text;
  }

  // ---- data ---------------------------------------------------------------------------------------------------------------
  function addPoints(samples, restart) {
    if (restart) { buf.t = []; buf.master = []; buf.slave = []; }
    for (let i = 0; i < samples.t.length; i++) {
      buf.t.push(samples.t[i] / 1000);
      buf.master.push(samples.master[i]);
      buf.slave.push(samples.slave[i]);
    }
    const keepFrom = buf.t.length ? buf.t[buf.t.length - 1] - cfg.historySeconds : 0;
    let cut = 0;
    while (cut < buf.t.length && buf.t[cut] < keepFrom) cut++;
    if (cut) { buf.t.splice(0, cut); buf.master.splice(0, cut); buf.slave.splice(0, cut); }
  }

  let busy = false;
  async function refresh() {
    if (busy) return;              // a slow answer: no requests piling up
    busy = true;
    try {
      const first = !cfg;
      const s = await api("GET", "/hmi?since=" + (first ? 0 : seq) + (first ? "&config=1" : ""));
      if (first) start(s.config);
      snap = s;
      seq = s.seq;
      addPoints(s.samples, s.restart || first);
      render();
      drawCharts();
      document.dispatchEvent(new CustomEvent("hmi:update", { detail: { snap: s, cfg } }));
    } catch (e) {
      // kit.js shows the login, or its dialog while the connection is lost: the next poll tries again
    } finally {
      busy = false;
    }
  }

  // ---- charts: this page's own uPlot chart (vendor/, MIT), not Kit.chart - its Start / Pause sit in the axis' head row
  // with zoom in / out and the options (the user's request 2026-12-09); look and legend from kit.css (.uplot)
  let ink = {};
  function readInk() {
    const before = JSON.stringify(ink);
    ink = { muted: Kit.cssColor("--muted"), line: Kit.cssColor("--line"), accent: Kit.cssColor("--accent") };
    return JSON.stringify(ink) !== before;
  }
  readInk();

  function lastTime() { return buf.t.length ? buf.t[buf.t.length - 1] : Date.now() / 1000; }
  function xRange(a) {
    const end = a.view.live ? lastTime() : a.view.end;
    return [end - a.view.window, end];
  }
  function yRange(a, min, max) {
    if (!a.view.yAuto) return [a.view.yMin, a.view.yMax];
    if (min === null || max === null || !isFinite(min) || !isFinite(max)) return [0, 360];
    const pad = Math.max((max - min) * 0.1, 1);
    return [min - pad, max + pad];
  }
  // time axis: the first label with the date, the others mm:ss (as on the original HMI)
  function timeLabels(u, splits) {
    return splits.map((sec, i) => {
      const d = new Date(sec * 1000);
      const mmss = two(d.getMinutes()) + ":" + two(d.getSeconds());
      return i === 0 ? d.toLocaleDateString() + "\n" + two(d.getHours()) + ":" + mmss : mmss;
    });
  }
  function chartOpts(a, width) {
    return {
      width, height: CHART_H,
      cursor: { drag: { x: true, y: false, setScale: false }, points: { size: 6 } },
      scales: { x: { time: true, range: () => xRange(a) }, y: { range: (u, min, max) => yRange(a, min, max) } },
      axes: [
        { stroke: ink.muted, grid: { stroke: ink.line, width: 1 }, ticks: { stroke: ink.line, width: 1 }, values: timeLabels, space: 64, size: 44 },
        { stroke: ink.muted, grid: { stroke: ink.line, width: 1 }, ticks: { stroke: ink.line, width: 1 }, label: "Degree",
          labelSize: 16, size: 52, values: (u, vals) => vals.map((x) => String(Number(x.toFixed(3)))) },
      ],
      series: [
        { value: (u, v) => (v === null || v === undefined ? "–" : fmtStamp(v)) },
        { label: cfg.axes[a.axis.id].positionLabel, stroke: ink.accent, width: 2, points: { show: false }, spanGaps: false,
          value: (u, v) => (v === null || v === undefined ? "–" : fmtNum(v) + " deg") },
      ],
      legend: { live: true, markers: { width: 0, fill: () => ink.accent } },   // a filled dot in the line's color
      hooks: {
        // drag across the chart: zoom into that range and hold it (Start goes back to the chosen range, live)
        setSelect: [(u) => {
          if (u.select.width > 4) {
            const t0 = u.posToVal(u.select.left, "x"), t1 = u.posToVal(u.select.left + u.select.width, "x");
            u.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false);
            a.view.live = false;
            a.view.end = t1;
            a.view.window = Math.max(1, t1 - t0);
            updateTools(a);
            drawChart(a, true);
          }
        }],
      },
    };
  }
  function drawChart(a, force) {
    const node = a.parts.chart;
    if (node.offsetParent === null) return;          // another page is shown
    if (!buf.t.length) {                             // nothing yet: a line of text instead of an empty frame
      if (!a.chart && !node.querySelector(".chart-empty")) node.replaceChildren(el("p", { class: "chart-empty", text: "No values from the PLC yet." }));
      return;
    }
    const data = [buf.t, buf[a.axis.id]];
    if (!a.chart) {
      node.replaceChildren();
      a.chart = new uPlot(chartOpts(a, Math.max(240, node.clientWidth)), data, node);
      return;
    }
    if (a.view.live || force) a.chart.setData(data);   // held: the picture stays as it is
  }
  function drawCharts() { for (const a of Object.values(axes)) drawChart(a, false); }
  function rebuildCharts() {                           // new colors or settings (the series label)
    for (const a of Object.values(axes)) { if (a.chart) { a.chart.destroy(); a.chart = null; } }
    drawCharts();
  }
  // light/dark or new Styling colors: the charts are drawn on a canvas - rebuild them in the new colors
  function onInk() { if (readInk() && cfg) rebuildCharts(); }
  document.addEventListener("kit:theme", onInk);
  document.addEventListener("kit:style", onInk);
  const resizer = new ResizeObserver((entries) => {
    for (const entry of entries) {
      const a = Object.values(axes).find((x) => x.parts.chart === entry.target);
      if (a && a.chart) a.chart.setSize({ width: Math.max(240, Math.floor(entry.contentRect.width)), height: CHART_H });
    }
  });

  // ---- chart tools in the axis' head: zoom in / out, Start / Pause, options ---------------------------------------------
  function updateTools(a) {
    const p = a.parts, w = a.view.window;
    p.zoomIn.disabled = w <= WINDOWS[0];
    p.zoomOut.disabled = w >= WINDOWS[WINDOWS.length - 1];
    p.play.classList.toggle("btn-primary", a.view.live);
    p.pause.classList.toggle("btn-primary", !a.view.live);
    p.play.setAttribute("aria-pressed", String(a.view.live));
    p.pause.setAttribute("aria-pressed", String(!a.view.live));
  }
  function zoom(a, dir) {
    const w = a.view.window;
    const next = dir < 0 ? [...WINDOWS].reverse().find((x) => x < w) : WINDOWS.find((x) => x > w);
    if (!next) return;
    if (!a.view.live) a.view.end = a.view.end || lastTime();   // held: zoom around the end of the picture
    a.view.window = next;
    saveView(a);
    updateTools(a);
    drawChart(a, true);
  }
  function setLive(a, live) {
    a.view.live = live;
    a.view.end = live ? null : lastTime();
    if (live && !WINDOWS.includes(a.view.window)) a.view.window = WINDOWS.find((x) => x >= a.view.window) || 600;   // after a drag zoom
    updateTools(a);
    drawChart(a, true);
  }
  function setupChartTools(a) {
    const p = a.parts;
    p.zoomIn.onclick = () => zoom(a, -1);
    p.zoomOut.onclick = () => zoom(a, 1);
    p.play.onclick = () => setLive(a, true);
    p.pause.onclick = () => setLive(a, false);
    p.edit.onclick = () => openChartOptions(a);
    updateTools(a);
  }

  // options dialog: time range, value axis automatic or fixed (this browser keeps them)
  const yAuto = Kit.switchInput(true, { id: "chart-yauto", labels: ["Fixed", "Automatic"] });
  $("chart-yauto-slot").replaceWith(yAuto.node);
  $("chart-window").replaceChildren(...WINDOWS.map((w) => el("option", { value: String(w), text: w < 60 ? w + " s" : w / 60 + " min" })));
  let optionsFor = null;
  function yFields() { $("chart-ymin").disabled = $("chart-ymax").disabled = yAuto.value; }
  yAuto.button.addEventListener("click", yFields);
  for (const id of ["chart-ymin", "chart-ymax"]) $(id).addEventListener("input", () => { $("chart-error").hidden = true; });
  function openChartOptions(a) {
    optionsFor = a;
    $("chart-dialog-title").textContent = "Chart options · " + a.axis.title;
    const w = WINDOWS.includes(a.view.window) ? a.view.window : WINDOWS.find((x) => x >= a.view.window) || 600;
    $("chart-window").value = String(w);
    yAuto.value = a.view.yAuto;
    $("chart-ymin").value = String(a.view.yMin);
    $("chart-ymax").value = String(a.view.yMax);
    $("chart-error").hidden = true;
    yFields();
    $("chart-dialog").showModal();
  }
  $("chart-form").addEventListener("submit", (ev) => {
    const a = optionsFor, min = Number($("chart-ymin").value), max = Number($("chart-ymax").value);
    if (!yAuto.value && !($("chart-ymin").value !== "" && $("chart-ymax").value !== "" && isFinite(min) && isFinite(max) && min < max)) {
      ev.preventDefault();
      $("chart-error").textContent = "The minimum must be a number below the maximum.";
      $("chart-error").hidden = false;
      return;
    }
    Object.assign(a.view, { window: Number($("chart-window").value), yAuto: yAuto.value });
    if (!yAuto.value) Object.assign(a.view, { yMin: min, yMax: max });
    saveView(a);
    updateTools(a);
    drawChart(a, true);
  });
  $("chart-cancel").onclick = $("chart-dialog-close").onclick = () => $("chart-dialog").close();
  $("chart-dialog").addEventListener("close", () => { if (optionsFor) optionsFor.parts.edit.focus(); });

  // ---- cam builder (ModeFlexProfile): another app's page in a dialog ----------------------------------------------------
  // The page gets this page's token in its URL, as the ctrlX menu opens apps (?token=...); without login none.
  function camUrl() {
    const url = cfg.camBuilderUrl;
    if (!Kit.token || Kit.anonymous) return url;
    const hash = url.indexOf("#"), path = hash < 0 ? url : url.slice(0, hash), rest = hash < 0 ? "" : url.slice(hash);
    return path + (path.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(Kit.token) + rest;
  }
  let camFrom = null;
  function openCam(a) {
    camFrom = a;
    $("cam-title").textContent = "Cam Builder · " + a.axis.title;
    const url = camUrl();
    $("cam-frame").src = url;
    $("cam-open").href = url;
    $("cam-dialog").showModal();
  }
  $("cam-close").onclick = () => $("cam-dialog").close();
  $("cam-open").addEventListener("click", () => $("cam-dialog").close());
  $("cam-dialog").addEventListener("close", () => {
    $("cam-frame").src = "about:blank";          // the other app stops working in the background
    if (camFrom && !camFrom.parts.cam.hidden) camFrom.parts.cam.focus();
  });

  // ---- start ------------------------------------------------------------------------------------------------------------
  function start(config) {
    cfg = config;
    for (const axis of AXES) {
      const a = buildAxis(axis);
      fillModes(a);
      resizer.observe(a.parts.chart);
    }
  }

  async function refreshStatus() { await Kit.refreshStatus(); }

  // for alarms.js and recipes.js
  window.SimpleHmi = { f32, fmtNum, fmtStamp, get cfg() { return cfg; }, get snap() { return snap; } };

  Kit.setupTabs({ onShow: (id) => { drawCharts(); document.dispatchEvent(new CustomEvent("hmi:tab", { detail: id })); } });

  // settings drawer: "Recipe storage" is a list - App data and the media mounted now (GET /media); no "Automatic"
  // (user, 2026-12-01). The stored "auto" (not chosen yet) shows the place the app chose at the first use (GET /media).
  const mediumText = (m) => "Medium " + m.name + (m.freeMb !== null ? " · " + Math.round(m.freeMb) + " MB free" : "") + (m.writable ? "" : " · read-only");
  async function fillStorage(select, current) {
    const appdata = () => el("option", { value: "appdata", text: "App data (saved with ctrlX configurations)" });
    const named = current !== "auto" && current !== "appdata";
    select.replaceChildren(appdata(), ...(named ? [el("option", { value: current, text: "Medium " + current })] : []));
    select.value = current;
    let info = { media: [] };
    try { info = await api("GET", "/media"); } catch (e) { /* keep what is there */ }
    if (current === "auto" && info.storage && info.storage !== "auto") current = info.storage;
    const options = [appdata(), ...info.media.map((m) => el("option", { value: m.name, text: mediumText(m) }))];
    if (current !== "auto" && current !== "appdata" && !info.media.some((m) => m.name === current)) {
      options.push(el("option", { value: current, text: "Medium " + current + " · not mounted" }));
    }
    if (!info.media.length) options.push(el("option", { value: "", text: info.error || "(no medium mounted - Settings → Storage of the device)", disabled: true }));
    select.replaceChildren(...options);
    select.value = current;
    return current;
  }
  function storageField(id) {
    const select = el("select", { id });
    let current = "appdata";
    select.setValue = (v) => { current = v || "appdata"; fillStorage(select, current).then((c) => { current = c; }); };
    select.getValue = () => select.value || current;
    const look = el("button", { type: "button", class: "btn btn-refresh", id: "btn-media-refresh", title: "Look for media again",
      "aria-label": "Look for media again" }, Kit.icon("refresh"));
    look.onclick = () => fillStorage(select, select.value || current);
    return { node: el("div", { class: "with-button" }, select, look), input: select, wide: true };
  }
  const settings = Kit.setupSettings({
    field: (path, rule, def, id) => (path === "recipes.storage" ? storageField(id) : null),
    onSaved: () => { refreshStatus(); reloadConfig(); document.dispatchEvent(new CustomEvent("hmi:settings")); },
  });
  // settings changed (paths, gear ratio range, cam builder page): the page's part of them again
  async function reloadConfig() {
    try {
      const s = await api("GET", "/hmi?since=0&config=1");
      cfg = s.config;
      for (const a of Object.values(axes)) fillModes(a);
      snap = s;
      seq = s.seq;
      addPoints(s.samples, true);
      render();
      rebuildCharts();
    } catch (e) { /* the next poll */ }
  }
  Kit.setupHelp([
    { title: "Welcome",
      text: "This tour shows the controls of the Simple HMI: the master and the slave axis of the PLC program. Step " +
        "through it with the arrows (or the ← → keys); the control of each step blinks." },
    { title: "Pages", target: () => $("tabs"),
      text: "The app's pages: Motion shows both axes, Alarms their errors and warnings, Recipes the stored parameter sets. " +
        "The number on Alarms counts the alarms in the list (red: an error is among them)." },
    { title: "An axis", target: () => $("axis-master"), act: () => { location.hash = "#motion"; },
      text: () => "Each axis has its commands and parameters, its status and a chart of its actual position. The values " +
        "come from the PLC variables below " + (cfg ? cfg.axes.master.paths.mode.split("/").slice(0, -3).join("/") : "the PLC program") +
        " and are read " + (cfg ? Math.round(1000 / cfg.sampleIntervalMs) : 10) + " times per second." },
    { title: "Reset", target: () => $("master-reset"),
      text: () => "The axis' Reset variable is TRUE while you hold the button (mouse, finger, Space or Enter) and FALSE " +
        "when you let go." + (can("operate") ? "" : " Users with the operate permission can use it.") },
    { title: "Mode", target: () => $("master-mode"),
      text: () => "The operating mode of the axis: click it and choose one; the choice is written to the PLC at once. " +
        "With ModeFlexProfile a button next to it opens the cam builder." + (can("operate") ? "" : " Users with the operate permission can change it.") },
    { title: "Parameters", target: () => $("master-position").closest(".axis-commands"),
      text: () => (can("operate") ? "Type a value and press Enter (or leave the field) to write it; Esc goes back to the " +
        "PLC's value. The slave axis also has the gear ratio: it is written when you let the slider go."
        : "The axis' position and velocity parameters as the PLC holds them.") },
    { title: "Status", target: () => $("master-lamps"),
      text: "Filled: TRUE in the PLC. While Error is TRUE, its number and text are shown below the lamps." },
    { title: "Chart", target: () => $("master-chart"),
      text: "The actual position over time; the last 10 minutes are kept. Point at the line for the value, drag across the " +
        "chart to zoom into a range (the chart then holds; Start goes back)." },
    { title: "Chart tools", target: () => $("master-tools"),
      text: "Zoom in and out (10 s … 10 min), Start: the chart follows the PLC, Pause: it holds the picture while the " +
        "values keep coming, and the pencil: time range and value axis (this browser keeps them)." },
    { title: "Alarms", target: () => $("tab-alarms"), act: () => { location.hash = "#alarms"; },
      text: () => "Per axis an error while the PLC's Error variable is TRUE and a warning while the velocity setpoint is " +
        "above the limit. An error stays in the list until it is gone and acknowledged" +
        (can("operate") ? " (Acknowledge in its row, or Acknowledge all)" : " by a user with the operate permission") +
        "; a warning leaves it when it is gone. The level buttons and Filter choose what is shown." },
    { title: "Recipes", act: () => { location.hash = "#recipes"; },     // the page once it is shown ("Show me")
      target: () => { const b = document.querySelector(".recipes-body"); return b.getClientRects().length ? b : document.querySelector("#tabs a[href='#recipes']"); },
      text: () => "Named sets of both axes' parameters, one row per value with the PLC's value now (orange where they " +
        "differ); the search above the table finds a parameter. " +
        (can("configure") ? "Add, Duplicate, Edit and Delete change them, Capture takes the PLC's values into the recipe. " : "") +
        (can("operate") ? "Apply writes the selected recipe to the PLC after a check of what changes." : "Users with the operate permission can apply them.") +
        " The arrows below the list download and upload all recipes as a CSV file for Excel." },
    { title: "Settings", when: () => can("configure"), target: () => $("btn-settings"),
      text: "The paths of the PLC variables, the read interval, the gear ratio range, the cam builder page, the velocity " +
        "warning limit and where the recipes are stored. They are stored in the ctrlX app data, so they are saved and " +
        "loaded with configurations.",
      act: () => settings.open() },
    { title: "Your permission", when: () => !can("configure"), target: () => $("role"),
      text: () => Kit.anonymous ? "View only, without login: you see the axes, but can't change anything. The user button " +
        "logs you in with your ctrlX user for more."
        : can("operate") ? "Operator: you may use Reset, Mode and the parameters, but not change the app's settings."
        : "View only: you see the axes, but can't change anything. Ask an administrator for more." },
    { title: "Light or dark", target: () => $("btn-theme"),
      text: "Switches the page between light and dark mode. Each browser keeps its own choice." },
    { title: "Your login", when: () => !!$("btn-user") && !$("btn-user").hidden, target: () => $("btn-user"),
      text: () => Kit.anonymous ? "Log in with your ctrlX user to do more than look."
        : "Shows who is logged in on this page and the permission; Log out ends the login here." },
    { title: "Help", target: () => $("btn-help"),
      text: "Start this tour again, open the app's page, or see About: version, author, license." },
  ]);

  (async function init() {
    await refreshStatus();
    await refresh();
    Kit.ready();                                   // for tools/ui_check.py (screenshots wait for it)
    if (location.hash === "#settings") settings.open();
    setInterval(() => { if (Kit.hasSession) refreshStatus(); }, 5000);   // not while the login screen waits
    Kit.poll(refresh, POLL_MS);
    // logged in, logged out, anonymous view (kit.js): the role and with it the controls change at once
    document.addEventListener("kit:session", () => { refreshStatus().then(() => { if (snap) render(); }); refresh(); });
  })();
})();
