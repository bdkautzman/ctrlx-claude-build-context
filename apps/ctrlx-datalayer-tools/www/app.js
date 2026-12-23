// Data Layer Tools web UI - this app's page. Plain JS, no build step, no CDN (devices are often offline).
// The shared parts (token + API calls, roles, settings drawer, help menu + tutorial, ...) are in kit.js:
// see the list at its top. Roles: view < operate < configure (GET /status says which one the user has).
"use strict";

(function () {
  const { $, el, api, can, fmtDuration, f32 } = window.Kit;

  // ---- status --------------------------------------------------------------
  async function refreshStatus() {
    const s = await Kit.refreshStatus();   // title, version, role pill, [data-role] elements
    if (!s) return;
    $("st-uptime").textContent = fmtDuration(s.uptimeSeconds);
    let errText = s.settings.error || s.datalayer.error || "";
    try {
      const [index, kvd] = await Promise.all([api("GET", "/index"), api("GET", "/kvd")]);
      $("st-index").textContent = index.refreshing ? "Reading the Data Layer…" : index.ready
        ? (index.truncated ? "Ready, but not complete (setting “Most nodes”)" : "Ready") : "Not ready";
      $("st-count").textContent = index.ready ? index.nodes.toLocaleString() : "–";
      $("st-updated").textContent = index.updatedAt
        ? new Date(index.updatedAt * 1000).toLocaleTimeString() + " (took " + (index.durationMs / 1000).toFixed(1) + " s)" : "–";
      $("st-kvd").textContent = !s.datalayer.connected ? "–" : kvd.running ? "Running" : kvd.available ? "Installed, not running" : "Not installed";
      $("btn-refresh").disabled = index.refreshing || !s.datalayer.connected;
      errText = errText || index.error || "";
    } catch (e) { return; }                // connection lost: kit.js shows it
    $("st-error").textContent = errText; $("st-error").hidden = !errText;
  }
  $("btn-refresh").addEventListener("click", async () => {
    $("btn-refresh").disabled = true;
    try { await api("POST", "/index/refresh"); } catch (e) { alert("Not refreshed: " + e.message); }
    setTimeout(refreshStatus, 300);
  });

  // ---- values --------------------------------------------------------------
  // GET /values lists the nodes the user may see; canWrite says whether they may write one (operate role).
  // Shown as stored, except float32 (PLC REAL): with the fewest digits that give the same float32 - the node holds
  // 0.10000000149011612 for 0.1, the PLC shows 0.1. Arrays as JSON. int64/uint64 above 2^53 lose digits in the
  // browser (JavaScript numbers): don't edit such values here.
  const isArray = (type) => type.startsWith("array-of-");
  function show(type, value) {
    const elemType = isArray(type) ? type.slice(9) : type;
    const one = (x) => (elemType === "float32" ? f32(x) : x);
    return isArray(type) ? JSON.stringify(value.map(one)) : String(one(value));
  }
  let editing = null; // name of the value currently edited (do not overwrite while typing)
  async function refreshValues() {
    if (editing) return;
    let values;
    try { values = await api("GET", "/values"); } catch (e) { return; }
    if (editing) return; // an edit may have started while the request was running
    const body = $("values-body");
    body.replaceChildren();
    for (const [name, v] of Object.entries(values)) {
      const full = show(v.type, v.value);
      const valueCell = el("td", { class: "val", text: full.length > 80 ? full.slice(0, 77) + "…" : full, title: full });
      const actionCell = el("td");
      if (v.canWrite) {
        const btn = el("button", { type: "button", class: "btn btn-small", text: "Edit" });
        // onclick (not addEventListener): startEdit replaces it with "Set" - with two listeners a
        // click on "Set" ran startEdit again first and wrote the old value back (gotchas #35)
        btn.onclick = () => startEdit(name, v, valueCell, btn);
        actionCell.append(btn);
      }
      body.append(el("tr", { title: v.description || "" },
        el("td", { class: "addr", text: v.address }), el("td", { text: v.type }), valueCell, actionCell));
    }
  }
  function startEdit(name, v, cell, btn) {
    editing = name;
    let input, sw = null;
    if (v.type === "bool8") {                       // true/false: the kit's switch (Space toggles, Enter sets)
      sw = Kit.switchInput(v.value === true, { labels: ["false", "true"] });
      input = sw.button;
      input.setAttribute("aria-label", v.address);
      cell.replaceChildren(sw.node);
    } else {
      input = el("input", { type: v.type === "string" || isArray(v.type) ? "text" : "number", step: "any" });
      input.value = show(v.type, v.value);
      cell.replaceChildren(input);
    }
    input.focus();
    btn.textContent = "Set";
    const done = async (commit) => {
      if (commit) {
        let value = input.value;
        try {
          if (v.type === "bool8") value = sw.value;
          else if (isArray(v.type)) value = JSON.parse(value);          // e.g. [1.5, 2]
          else if (v.type !== "string") value = Number(value);
          await api("PUT", "/values/" + encodeURIComponent(name), { value });
        } catch (e) { alert("Write rejected: " + e.message); }
      }
      editing = null;
      refreshValues();
    };
    btn.onclick = () => done(true);
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); done(true); }   // on the switch: set, don't toggle
      if (ev.key === "Escape") done(false);
    });
  }

  // ---- pages, settings drawer, help ---------------------------------------------
  Kit.setupTabs({ onShow: (page) => { if (page === "values") refreshValues(); } });   // fresh values when the tab opens
  const settings = Kit.setupSettings({ onSaved: () => { refreshStatus(); refreshValues(); } });
  Kit.setupHelp([
    { title: "Welcome",
      text: "This tour shows the controls of the Data Layer Tools. Step through it with the arrows (or the ← → keys); " +
        "the control of each step blinks. Everything stays usable while the tour is open." },
    { title: "Pages", target: () => $("tabs"),
      text: "The app's pages. Each one has its own address (…/#values), so a page can be bookmarked or linked." },
    { title: "On the Data Layer page", target: () => $("open-page"), page: "overview",
      text: () => "Opens the ctrlX Data Layer page. Its toolbar has a search field: type parts of a node's address, " +
        "choose a result with the arrow keys or the mouse. " + (can("configure") ? "New node creates a node in the " +
        "Key Value Database." : "Users with the configure permission also see New node there.") },
    { title: "Search index", target: () => $("status-card"), page: "overview",
      text: "The app reads the addresses of all nodes in the background. Nodes created since the last refresh are not " +
        "found yet: operators can refresh the index here." },
    { title: "Data Layer values", target: () => $("values-card"), page: "values",
      text: () => "The nodes this app provides in the ctrlX Data Layer (" + Kit.PREFIX.slice(1) + "/…). A PLC refreshes " +
        "the index with commands/refresh-index (Execute / Busy / Done / Error)." },
    { title: "Settings", when: () => can("configure"), target: () => $("btn-settings"),
      text: "Opens the settings. They are stored in the ctrlX app data, so they are saved and loaded with " +
        "configurations. Only users who may change settings see this button.",
      act: () => settings.open() },
    { title: "Your permission", when: () => !can("configure"), target: () => $("role"),
      text: () => Kit.anonymous ? "View only, without login: you see the app's data, but can't change anything. The " +
        "user button logs you in with your ctrlX user for more."
        : can("operate") ? "Operator: you may change values and run the app, but not change its settings."
        : "View only: you see the app's data, but can't change anything. Ask an administrator for more." },
    { title: "Light or dark", target: () => $("btn-theme"),
      text: "Switches the page between light and dark mode. Each browser keeps its own choice. The colors of both " +
        "modes are set in Settings → Styling (by users who may change settings)." },
    { title: "Your login", when: () => !!$("btn-user") && !$("btn-user").hidden, target: () => $("btn-user"),
      text: () => Kit.anonymous ? "Log in with your ctrlX user to do more than look."
        : "Shows who is logged in on this page and the permission; Log out ends the login here." },
    { title: "Help", target: () => $("btn-help"),
      text: "Start this tour again, open the app's page, or see About: version, author, license." },
  ]);

  (async function init() {
    await refreshStatus();
    await refreshValues();
    Kit.ready();                                   // for tools/ui_check.py (screenshots wait for it)
    if (location.hash === "#settings") settings.open();
    Kit.poll(refreshStatus, 5000);                 // not while the login screen waits or the connection is lost
    Kit.poll(refreshValues, 2000);
    // logged in, logged out, anonymous view (kit.js): the role and with it the controls change at once
    document.addEventListener("kit:session", () => { refreshStatus(); refreshValues(); });
  })();
})();
