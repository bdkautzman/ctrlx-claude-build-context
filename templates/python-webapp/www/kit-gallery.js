// The UI kit gallery (kit-gallery.html): the kit's parts with example content, development only. Not app code, not
// copied into a new app (tools/new_app.py). Example data only - the one API call is GET /status for the page colors.
"use strict";

(function () {
  const { $, el, icon } = window.Kit;

  // ---- buttons: every kind, enabled and disabled --------------------------------------------------------------------
  function buttons(disabled) {
    const b = (cls, label, ic) => el("button", { type: "button", class: "btn " + cls, disabled },
      ...(ic ? [icon(ic)] : []), ...(label ? [label] : []));
    const square = el("button", { type: "button", class: "btn btn-square", title: "Edit", "aria-label": "Edit", disabled }, icon("pencil"));
    const tool = el("button", { type: "button", class: "tool tool-bare", title: "Close", "aria-label": "Close", disabled }, icon("close"));
    return [b("", "Default"), b("btn-primary", "Primary"), b("btn-ghost", "Ghost"), b("btn-danger", "Danger"),
      b("btn-primary btn-danger", "Primary danger"), b("btn-ghost btn-danger", "Ghost danger"),
      b("btn-with-icon", "With icon", "plus"), b("btn-small", "Small"), square, tool];
  }
  $("buttons-on").replaceChildren(...buttons(false));
  $("buttons-off").replaceChildren(...buttons(true));

  // ---- segmented buttons: one pressed per group ------------------------------------------------------------------------
  function segGroup(group, onPick) {
    group.addEventListener("click", (ev) => {
      const btn = ev.target.closest(".btn-seg");
      if (!btn || btn.disabled) return;
      for (const b of group.querySelectorAll(".btn-seg")) b.setAttribute("aria-pressed", String(b === btn));
      if (onPick) onPick(btn);
    });
  }
  segGroup($("seg-range"));
  segGroup($("seg-small"));

  // ---- text, key figures, a meter that moves ---------------------------------------------------------------------------
  const started = Date.now() - (3 * 86400 + 4 * 3600 + 17 * 60) * 1000;
  function tick() {
    const up = Math.round((Date.now() - started) / 1000);
    $("kv-uptime").textContent = Kit.fmtDuration(up);
    $("stat-uptime").textContent = Math.floor(up / 86400) + "d " + Math.floor(up % 86400 / 3600) + "h";
    $("kv-time").textContent = Kit.fmtTime(new Date());
  }
  tick();
  setInterval(tick, 1000);
  $("kv-bytes").textContent = Kit.fmtBytes(1288490) + " · " + Kit.fmtBytes(34816) + " · " + Kit.fmtBytes(512);
  $("kv-f32").textContent = String(Kit.f32(Math.fround(0.1))) + "  (stored: " + Math.fround(0.1) + ")";
  let scan = 0;
  setInterval(() => {
    scan = scan >= 100 ? 0 : scan + 5;
    $("meter-scan").style.width = scan + "%";
    $("meter-scan-text").textContent = scan + " %";
  }, 400);

  $("f-sw").replaceChildren(Kit.switchInput(true, { id: "f-enabled" }).node);
  $("f-enabled").setAttribute("aria-labelledby", "f-sw-label");

  $("code-sample").textContent = JSON.stringify({ setpoint: 12.5, limits: [0, 100], mode: "auto",
    axes: [{ name: "Master", position: 120.25 }, { name: "Slave", position: 60.125 }] }, null, 2);

  // ---- a table: filter, state buttons, sortable columns, a selected row, Delete with Kit.confirm -------------------
  const now = Date.now() / 1000;
  let items = [
    { name: "Conveyor 1", address: "192.168.1.21", state: "running", seen: now - 4, bytes: 1288490 },
    { name: "Conveyor 2", address: "192.168.1.22", state: "running", seen: now - 9, bytes: 734003 },
    { name: "Press", address: "192.168.1.30", state: "failed", seen: now - 3600, bytes: 52428800 },
    { name: "Robot cell", address: "192.168.1.41", state: "stopped", seen: now - 120, bytes: 20480 },
    { name: "Scanner", address: "192.168.1.55", state: "unknown", seen: null, bytes: null },
  ];
  const BADGE = { running: "badge-ok", stopped: "badge-warn", failed: "badge-err" };
  let selected = "Press", stateFilter = "";
  const sort = { key: "name", dir: 1 };
  const sorter = Kit.setupSortable("t-table", sort, renderTable);
  function renderTable() {
    const text = $("t-search").value.trim().toLowerCase();
    const shown = items.filter((r) => (!stateFilter || r.state === stateFilter) &&
      (!text || (r.name + " " + r.address).toLowerCase().includes(text)));
    const rows = sorter.rows(shown, (a, b) => a.name.localeCompare(b.name));
    $("t-body").replaceChildren(...rows.map((r) => {
      const edit = el("button", { type: "button", class: "tool tool-bare", title: "Edit " + r.name, "aria-label": "Edit " + r.name }, icon("pencil"));
      const del = el("button", { type: "button", class: "tool tool-bare", title: "Delete " + r.name, "aria-label": "Delete " + r.name }, icon("trash"));
      edit.disabled = r.state === "unknown";
      del.onclick = async (ev) => {
        ev.stopPropagation();
        const ok = await Kit.confirm({ title: "Delete " + r.name + "?", text: "Its settings and its history are deleted.",
          items: [r.name + " (" + r.address + ")"], ok: "Delete", danger: true });
        if (ok) { items = items.filter((x) => x !== r); renderTable(); }
      };
      edit.onclick = (ev) => ev.stopPropagation();
      const tr = el("tr", { class: "clickable" + (r.name === selected ? " selected" : ""), tabindex: "0" },
        el("td", { text: r.name }), el("td", { class: "addr", text: r.address }),
        el("td", {}, el("span", { class: "badge " + (BADGE[r.state] || ""), text: r.state })),
        el("td", { class: "nowrap", text: Kit.fmtTime(r.seen) }), el("td", { class: "num", text: Kit.fmtBytes(r.bytes) }),
        el("td", { class: "c-act" }, edit, del));
      tr.onclick = () => { selected = r.name; renderTable(); };
      tr.onkeydown = (ev) => { if (ev.key === "Enter") tr.onclick(); };
      return tr;
    }));
    $("t-empty").hidden = rows.length > 0;
  }
  $("t-search").addEventListener("input", renderTable);
  segGroup($("t-state"), (btn) => { stateFilter = btn.dataset.state; renderTable(); });
  $("t-refresh").onclick = renderTable;
  $("t-add").onclick = () => {
    const n = items.length + 1;
    items.push({ name: "New device " + n, address: "192.168.1." + (100 + n), state: "unknown", seen: null, bytes: null });
    renderTable();
  };
  renderTable();

  // ---- Kit.confirm -------------------------------------------------------------------------------------------------
  $("d-ask").onclick = async () => {
    const ok = await Kit.confirm({ title: "Apply the recipe?", text: "These PLC values change:",
      items: ["Master velocity: 100 → 120 mm/s", "Slave gear ratio: 1.0 → 1.5"], ok: "Apply" });
    $("d-answer").textContent = ok ? "OK (Apply)" : "Cancel";
  };
  $("d-delete").onclick = async () => {
    const ok = await Kit.confirm({ title: "Delete the profile “Night scan”?", text: "Its scans stay in the history.",
      ok: "Delete", danger: true });
    $("d-answer").textContent = ok ? "OK (Delete)" : "Cancel";
  };

  // ---- Kit.chart: three series, two event lines, a new point every 2 s -------------------------------------------------
  const STEP = 2, POINTS = 300;
  const t0 = Math.floor(Date.now() / 1000 / STEP) * STEP - (POINTS - 1) * STEP;
  const mem = [[], [], [], []];
  function memPoint(t) {
    const k = (t - t0) / STEP;
    mem[0].push(t);
    mem[1].push(Math.round((42 + 6 * Math.sin(k / 23) + Math.random() * 2) * 10) / 10);
    mem[2].push(k > 95 && k < 105 ? null : Math.round((18 + k * 0.03 + Math.random()) * 10) / 10);   // a gap: no data
    mem[3].push(Math.round((64 + 10 * Math.sin(k / 9) + Math.random() * 3) * 10) / 10);
  }
  for (let i = 0; i < POINTS; i++) memPoint(t0 + i * STEP);
  const memEvents = [
    { time: t0 + 60 * STEP, label: "service restarted", text: "database · restarted by systemd", color: "--warn" },
    { time: t0 + 120 * STEP, label: "service restarted", text: "nginx · restarted by systemd", color: "--warn" },
    { time: t0 + 230 * STEP, label: "marker", text: "Test run started", color: "--accent" },
  ];
  const memChart = Kit.chart("c-mem", { unit: "MB", height: 220, title: "Memory of three services (example)",
    series: [{ label: "nginx" }, { label: "my-app" }, { label: "database", dash: [6, 4] }] });
  const drawMem = () => memChart.set(mem.map((col) => col.slice()), memEvents);
  memChart.ready.then(drawMem);
  setInterval(() => {
    if (document.hidden) return;
    memPoint(mem[0][mem[0].length - 1] + STEP);
    for (const col of mem) col.shift();
    drawMem();
  }, STEP * 1000);

  // a chart that is not over time: a cam profile (slave position over the master angle), set and actual
  const cam = [[], [], []];
  for (let deg = 0; deg <= 360; deg += 3) {
    const set = 50 * (1 - Math.cos(deg * Math.PI / 180));
    cam[0].push(deg);
    cam[1].push(Math.round(set * 100) / 100);
    cam[2].push(Math.round((set + 1.5 * Math.sin(deg * Math.PI / 45) + Math.random() * 0.6) * 100) / 100);
  }
  const camChart = Kit.chart("c-cam", { time: false, xLabel: "Master", xUnit: "°", unit: "mm", height: 200,
    series: [{ label: "set" }, { label: "actual", dash: [5, 3] }] });
  camChart.ready.then(() => camChart.set(cam));

  // ---- connection lost: fake the network for 10 s (kit.js uses the global fetch) ------------------------------------
  function fakeNetwork(answer) {
    const real = window.fetch;
    window.fetch = (url, init) => (answer ? Promise.resolve(answer()) : Promise.reject(new TypeError("Failed to fetch")));
    setTimeout(() => { window.fetch = real; }, 10000);
    Kit.refreshStatus();   // a request that fails: kit.js checks again 1.5 s later, then shows its dialog
  }
  $("n-offline").onclick = () => fakeNetwork(null);
  $("n-noapp").onclick = () => fakeNetwork(() => new Response("<html>502 Bad Gateway</html>",
    { status: 502, headers: { "Content-Type": "text/html" } }));

  // ---- colors (Kit.cssColor) and icons (every symbol kit.js adds) --------------------------------------------------
  const COLORS = ["--accent", "--accent-ink", "--text", "--muted", "--card", "--bg", "--line", "--line-strong", "--hover",
    "--selected", "--field", "--ok", "--warn", "--err"];
  function swatches() {
    $("swatches").replaceChildren(...COLORS.map((name) => {
      const rgb = Kit.cssColor(name);
      return el("div", { class: "swatch", title: rgb }, el("i", { style: "background:" + rgb }), el("span", { class: "mono", text: name }));
    }));
  }
  swatches();
  document.addEventListener("kit:theme", swatches);
  document.addEventListener("kit:style", swatches);
  const names = [...document.querySelectorAll("symbol[id^='i-']")].map((s) => s.id.slice(2));
  $("icons").replaceChildren(...names.map((n) => el("figure", {}, icon(n), el("figcaption", { text: n }))));

  // the app's configured colors (settings "style"), title and version
  Kit.refreshStatus().then((s) => {
    if (s) document.title = "UI kit · " + s.title;
    Kit.ready(true);
  });
})();
