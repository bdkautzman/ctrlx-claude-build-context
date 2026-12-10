// Simple HMI - the Alarms page (user's request 2026-11-30): the list of src/app/alarms.py - per axis the axis error
// (stays until it is gone AND acknowledged) and the velocity warning (leaves when it is gone). GET /alarms when the
// list changed (the "alarms" counts of every GET /hmi, app.js event "hmi:update"); acknowledging needs the operate role.
"use strict";

(function () {
  const { $, el, api, can } = Kit;
  const LEVELS = ["error", "warning", "notification"];
  const LEVEL_TEXT = { error: "Error", warning: "Warning", notification: "Notification" };
  const STORE_KEY = Kit.PREFIX.slice(1) + ".alarms";   // this browser's level buttons and sort

  let data = null;              // the last GET /alarms
  let seq = -1;                 // its list version (alarms.summary().seq)
  let loading = false, again = false;
  const view = { levels: new Set(LEVELS), sort: "comes", dir: -1, group: "", state: "", text: "" };
  try {
    const saved = JSON.parse(localStorage.getItem(STORE_KEY) || "{}");
    if (Array.isArray(saved.levels)) view.levels = new Set(saved.levels.filter((l) => LEVELS.includes(l)));
    if (["level", "id", "comes", "group"].includes(saved.sort)) { view.sort = saved.sort; view.dir = saved.dir === 1 ? 1 : -1; }
  } catch (e) { /* storage blocked: the defaults */ }
  function remember() {
    try { localStorage.setItem(STORE_KEY, JSON.stringify({ levels: [...view.levels], sort: view.sort, dir: view.dir })); }
    catch (e) { /* this page only */ }
  }

  const H = () => window.SimpleHmi;
  const shown = () => $("alarm-rows").offsetParent !== null;

  // ---- the tab's badge: from every GET /hmi -------------------------------------------------------------------------
  function badge(sum) {
    const b = $("alarm-badge");
    const n = sum ? sum.counts.error + sum.counts.warning + sum.counts.notification : 0;
    b.hidden = !n;
    b.textContent = n ? String(n) : "";
    b.classList.toggle("tab-count-err", !!sum && sum.counts.error > 0);   // kit.css: red with an error, else orange
    const parts = [];
    if (sum && sum.counts.error) parts.push(sum.counts.error + (sum.counts.error === 1 ? " error" : " errors") +
      (sum.unacknowledged ? " (" + sum.unacknowledged + " not acknowledged)" : ""));
    if (sum && sum.counts.warning) parts.push(sum.counts.warning + (sum.counts.warning === 1 ? " warning" : " warnings"));
    $("tab-alarms").title = parts.length ? "Alarms: " + parts.join(", ") : "Alarms: none";
    b.setAttribute("aria-label", parts.join(", "));
  }

  document.addEventListener("hmi:update", (ev) => {
    const sum = ev.detail.snap.alarms;
    badge(sum);
    if (sum && sum.seq !== seq && (shown() || data === null)) load();
  });
  document.addEventListener("hmi:tab", (ev) => { if (ev.detail === "alarms") load(); });

  async function load() {
    if (loading) { again = true; return; }
    loading = true;
    try {
      data = await api("GET", "/alarms");
      seq = data.seq;
      render();
    } catch (e) { /* kit.js shows the connection problem; the next change tries again */ }
    finally {
      loading = false;
      if (again) { again = false; load(); }
    }
  }

  // ---- the list -----------------------------------------------------------------------------------------------------
  const fmtTime = (ms) => (ms ? H().fmtStamp(ms / 1000) : "–");
  function stateText(a) {
    if (a.active) return a.acknowledged ? "Active · acknowledged" : "Active";
    return "Gone " + fmtTime(a.goes).split(" ").pop() + (a.needsAck ? " · waiting for acknowledgement" : "");
  }
  function visible(a) {
    if (!view.levels.has(a.level)) return false;
    if (view.group && a.group !== view.group) return false;
    if (view.state === "active" && !a.active) return false;
    if (view.state === "gone" && a.active) return false;
    if (view.state === "unack" && !a.needsAck) return false;
    if (view.text && !(a.text + " " + a.id).toLowerCase().includes(view.text.toLowerCase())) return false;
    return true;
  }
  function compare(x, y) {
    const key = { level: (a) => LEVELS.indexOf(a.level), id: (a) => a.id, comes: (a) => a.comes, group: (a) => a.group }[view.sort];
    const kx = key(x), ky = key(y);
    return (kx < ky ? -1 : kx > ky ? 1 : 0) * view.dir || y.comes - x.comes || x.id - y.id;
  }

  function ackCell(a) {
    if (a.level !== "error") return el("span", { class: "muted", text: "not needed", title: "A warning leaves the list when it is gone" });
    if (a.acknowledged) {
      const span = el("span", { class: "acked", title: "Acknowledged " + fmtTime(a.acknowledgedAt) + (a.acknowledgedBy ? " by " + a.acknowledgedBy : "") });
      span.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#i-apply"/></svg>';
      span.append(a.acknowledgedBy || "Acknowledged");
      return span;
    }
    const b = el("button", { type: "button", class: "btn btn-small btn-ack", text: "Acknowledge",
      "aria-label": "Acknowledge alarm " + a.id });
    b.disabled = !can("operate");
    b.title = can("operate") ? "" : "Acknowledging needs the operate permission";
    b.onclick = () => acknowledge(a.id, b);
    return b;
  }
  function row(a) {
    const level = el("span", { class: "lvl-cell" });
    level.innerHTML = '<svg class="lvl" aria-hidden="true"><use href="#i-lvl-' + a.level + '"/></svg>';
    level.append(el("span", { class: "lvl-text", text: LEVEL_TEXT[a.level] }));
    level.title = LEVEL_TEXT[a.level];
    const details = el("button", { type: "button", class: "tool tool-bare", title: "Details", "aria-label": "Details of alarm " + a.id });
    details.innerHTML = '<svg class="ic"><use href="#i-details"/></svg>';
    details.onclick = () => openDetails(a.id);
    const tr = el("tr", { class: "lvl-" + a.level + (a.active ? " is-active" : " is-gone"), "data-id": String(a.id) },
      el("td", { class: "c-level" }, level),
      el("td", { class: "c-id", text: String(a.id) }),
      el("td", { class: "c-text" }, el("div", { text: a.text }), el("div", { class: "row-state muted small", text: stateText(a) + (a.count > 1 ? " · " + a.count + " times" : "") })),
      el("td", { class: "c-comes", text: fmtTime(a.comes) }),
      el("td", { class: "c-group", text: a.group }),
      el("td", { class: "c-ack" }, ackCell(a)),
      el("td", { class: "c-details" }, details));
    return tr;
  }

  function render() {
    if (!data) return;
    for (const l of LEVELS) {
      const n = data.counts[l];
      $("cnt-" + l).textContent = n ? String(n) : "";
      const b = $("flt-" + l);
      b.setAttribute("aria-pressed", String(view.levels.has(l)));
      b.title = (view.levels.has(l) ? "Shown" : "Hidden") + ": " + LEVEL_TEXT[l].toLowerCase() + "s (" + n + ") - click to " + (view.levels.has(l) ? "hide" : "show");
    }
    // group filter: the axes' names now
    const groups = [...new Set(data.definitions.map((d) => (H().cfg ? H().cfg.axes[d.axis].name : d.axis)))];
    const sel = $("flt-group");
    if (sel.options.length !== groups.length + 1 || [...sel.options].slice(1).some((o, i) => o.value !== groups[i])) {
      sel.replaceChildren(el("option", { value: "", text: "All" }), ...groups.map((g) => el("option", { value: g, text: g })));
      sel.value = groups.includes(view.group) ? view.group : "";
    }
    const filtering = !!(view.group || view.state || view.text);
    $("alarm-filter-dot").hidden = !filtering;
    $("alarm-filter-btn").classList.toggle("filtering", filtering);

    for (const th of document.querySelectorAll(".alarm-table th[aria-sort]")) {
      const key = th.querySelector(".sort").dataset.sort;
      th.setAttribute("aria-sort", key === view.sort ? (view.dir > 0 ? "ascending" : "descending") : "none");
    }
    const list = data.alarms.filter(visible).sort(compare);
    $("alarm-rows").replaceChildren(...list.map(row));
    const total = data.alarms.length;
    $("alarm-empty").hidden = list.length > 0;
    $("alarm-empty").textContent = total ? "No alarm matches the levels and the filter (" + total + " in the list)" : "No alarms";
    $("alarm-count").textContent = (list.length === total ? total : list.length + " of " + total) + (total === 1 ? " entry" : " entries");
    const ackAll = $("alarm-ack-all");
    ackAll.disabled = !can("operate") || !data.unacknowledged;
    ackAll.title = !can("operate") ? "Acknowledging needs the operate permission"
      : data.unacknowledged ? "Acknowledge the " + data.unacknowledged + " error(s) waiting for it" : "No error waits for an acknowledgement";
    if ($("alarm-dialog").open) fillDetails();
  }

  async function acknowledge(id, button) {
    if (button) button.disabled = true;
    try {
      await api("POST", id === null ? "/alarms/acknowledge" : "/alarms/" + id + "/acknowledge");
    } catch (e) {
      $("alarm-count").textContent = "Not acknowledged: " + e.message;
    }
    load();
  }
  $("alarm-ack-all").onclick = () => acknowledge(null, $("alarm-ack-all"));

  // ---- level buttons, sorting, filter ----------------------------------------------------------------------------------
  for (const l of LEVELS) {
    $("flt-" + l).onclick = () => {
      if (view.levels.has(l)) view.levels.delete(l); else view.levels.add(l);
      remember();
      render();
    };
  }
  for (const b of document.querySelectorAll(".alarm-table .sort")) {
    b.onclick = () => {
      const key = b.dataset.sort;
      if (view.sort === key) view.dir = -view.dir; else { view.sort = key; view.dir = key === "comes" ? -1 : 1; }
      remember();
      render();
    };
  }
  const pop = $("alarm-filter"), popBtn = $("alarm-filter-btn");
  function setPop(open) {
    pop.hidden = !open;
    popBtn.setAttribute("aria-expanded", String(open));
    if (open) $("flt-group").focus();
  }
  popBtn.onclick = () => setPop(pop.hidden);
  pop.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { ev.stopPropagation(); setPop(false); popBtn.focus(); } });
  document.addEventListener("pointerdown", (ev) => { if (!pop.hidden && !ev.target.closest("#alarm-filter, #alarm-filter-btn")) setPop(false); });
  $("flt-group").onchange = () => { view.group = $("flt-group").value; render(); };
  $("flt-state").onchange = () => { view.state = $("flt-state").value; render(); };
  $("flt-text").oninput = () => { view.text = $("flt-text").value.trim(); render(); };
  $("flt-clear").onclick = () => {
    Object.assign(view, { group: "", state: "", text: "" });
    $("flt-group").value = $("flt-state").value = $("flt-text").value = "";
    render();
  };

  // ---- details -----------------------------------------------------------------------------------------------------
  let detailsId = null, detailsFrom = null;
  function openDetails(id) {
    detailsId = id;
    detailsFrom = document.activeElement;
    fillDetails();
    $("alarm-dialog").showModal();
  }
  function fillDetails() {
    const a = data && data.alarms.find((x) => x.id === detailsId);
    const kv = $("alarm-kv");
    if (!a) {   // gone and acknowledged meanwhile
      $("alarm-dialog-title").textContent = "Alarm " + detailsId;
      kv.replaceChildren(el("dt", { text: "State" }), el("dd", { text: "No longer in the list" }));
      $("alarm-dialog-ack").hidden = true;
      return;
    }
    $("alarm-dialog-title").textContent = LEVEL_TEXT[a.level] + " " + a.id + " · " + a.group;
    const rows = [["Description", a.text], ["State", stateText(a)], ["Comes", fmtTime(a.comes)]];
    if (a.count > 1) rows.push(["First came", fmtTime(a.firstComes) + " (" + a.count + " times since)"]);
    if (a.goes) rows.push(["Gone", fmtTime(a.goes)]);
    if (a.kind === "axisError") {
      rows.push(["Error number", a.info.errorNum || "–"], ["Error text", a.info.errorMsg || "–"]);
      if (H().cfg) rows.push(["PLC variable", H().cfg.axes[a.axis].paths.error]);
    } else {
      rows.push(["Velocity setpoint", H().fmtNum(a.info.velocity) + " rpm"], ["Warning above", H().fmtNum(a.info.limit) + " rpm"]);
      if (H().cfg) rows.push(["PLC variable", H().cfg.axes[a.axis].paths.velocity]);
    }
    rows.push(["Acknowledged", a.level !== "error" ? "not needed (warning)" : a.acknowledged ? fmtTime(a.acknowledgedAt) +
      (a.acknowledgedBy ? " by " + a.acknowledgedBy : "") : "no"]);
    kv.replaceChildren(...rows.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })]));
    const ack = $("alarm-dialog-ack");
    ack.hidden = !a.needsAck;
    ack.disabled = !can("operate");
    ack.title = can("operate") ? "" : "Acknowledging needs the operate permission";
  }
  $("alarm-dialog-ack").onclick = async () => { await acknowledge(detailsId, $("alarm-dialog-ack")); };
  $("alarm-dialog-close").onclick = $("alarm-dialog-ok").onclick = () => $("alarm-dialog").close();
  $("alarm-dialog").addEventListener("close", () => { if (detailsFrom && detailsFrom.isConnected) detailsFrom.focus(); });

  document.addEventListener("kit:session", () => render());
})();
