// Simple HMI - the Recipes page (user's request 2026-11-30): named sets of both axes' parameters (src/app/recipes.py).
// The list (search, sort by ID / name) | the selected recipe: one table row per value with the PLC's value next to it
// (orange: they differ - what Apply would change), a search over the parameters (user, 2026-12-01). Add / Duplicate / Edit / Delete / Capture (PLC -> recipe) and the CSV upload
// need the configure role, Apply (recipe -> PLC) the operate role (user's choice 2026-11-30); everybody sees them and
// can download them as CSV. PLC values: app.js event "hmi:update" (GET /hmi every 250 ms).
"use strict";

(function () {
  const { $, el, api, can } = Kit;
  const H = () => window.SimpleHmi;
  const UNITS = { position: "deg", velocity: "rpm", acceleration: "", gearRatio: "" };
  const NAMES = { acceleration: "Acceleration", position: "Position", velocity: "Velocity", gearRatio: "Gear ratio" };
  const RELOAD_MS = 5000;           // the list again while the page is shown (changes by other users)

  let data = null;                  // the last GET /recipes
  let selected = null;              // id of the selected recipe
  let editing = null;               // {id (null: a new one), rev} while the form is open for changes
  let builtFor = "";                // the labels the fields were built with
  let search = "", paramSearch = "";
  const sort = { key: "id", dir: 1 };
  const fields = {};                // "axis.key" -> {axis, key, label (the PLC variable), row, input, plc, err}
  let busy = false, msgTimer = null;

  const shown = () => $("recipe-rows").offsetParent !== null;
  const recipe = () => (data && data.recipes.find((r) => r.id === selected)) || null;
  const snapValue = (axis, key) => {
    const s = H().snap;
    const v = s && s.connected ? s.axes[axis].values[key] : null;
    return typeof v === "number" ? v : null;
  };
  const fmt = (key, v) => (v === null || v === undefined ? "–" : key === "gearRatio" ? String(v) : String(H().f32(v)));
  const same = (key, a, b) => (key === "gearRatio" ? a === b : Math.fround(a) === Math.fround(b));
  const fmtTime = (ms) => (ms ? H().fmtStamp(ms / 1000) : "–");

  // ---- messages, "are you sure?" -------------------------------------------------------------------------------------
  function msg(text, kind) {
    clearTimeout(msgTimer);
    const p = $("recipe-msg");
    p.textContent = text || "";
    p.className = "recipe-msg" + (kind ? " msg-" + kind : "");
    if (text && kind !== "error") msgTimer = setTimeout(() => msg(""), 8000);
  }
  function ask(title, text, items, okLabel) {
    const d = $("confirm-dialog");
    $("confirm-title").textContent = title;
    $("confirm-text").textContent = text;
    $("confirm-list").replaceChildren(...(items || []).map((t) => el("li", { text: t })));
    $("confirm-list").hidden = !(items && items.length);
    $("confirm-ok").textContent = okLabel || "OK";
    d.returnValue = "";
    d.showModal();
    $("confirm-cancel").focus();
    return new Promise((resolve) => d.addEventListener("close", () => resolve(d.returnValue === "ok"), { once: true }));
  }

  // ---- data ------------------------------------------------------------------------------------------------------------
  let loading = null, lastJson = "";
  function load() {
    if (!loading) {
      loading = api("GET", "/recipes").then((d) => {
        const json = JSON.stringify(d);
        if (json === lastJson && data) return;      // the 5 s reload: nothing new, the page stays as it is
        lastJson = json;
        data = d;
        if (selected === null || !data.recipes.some((r) => r.id === selected)) {
          const first = sorted(filtered())[0];
          selected = first ? first.id : null;
        }
        render();
      }).catch(() => { /* kit.js shows the connection problem */ }).finally(() => { loading = null; });
    }
    return loading;
  }
  document.addEventListener("hmi:tab", (ev) => { if (ev.detail === "recipes") load(); });
  document.addEventListener("hmi:settings", () => { builtFor = ""; lastJson = ""; load(); });   // new labels, location
  document.addEventListener("hmi:update", () => {
    if (!data) { if (shown()) load(); return; }
    if (builtFor !== labelsKey()) render(); else { renderPlc(); renderButtons(); }
  });
  document.addEventListener("kit:session", () => { if (data) render(); });
  setInterval(() => { if (shown() && !editing && !busy && Kit.hasSession) load(); }, RELOAD_MS);

  // ---- the list --------------------------------------------------------------------------------------------------------
  function filtered() {
    const q = search.toLowerCase();
    return data.recipes.filter((r) => !q || r.name.toLowerCase().includes(q) || String(r.id) === q);
  }
  function sorted(list) {
    return list.sort((a, b) => {
      const x = sort.key === "id" ? a.id : a.name.toLowerCase(), y = sort.key === "id" ? b.id : b.name.toLowerCase();
      return (x < y ? -1 : x > y ? 1 : 0) * sort.dir || a.id - b.id;
    });
  }
  function renderList() {
    const list = sorted(filtered());
    const focused = document.activeElement && document.activeElement.closest && document.activeElement.closest("#recipe-rows tr");
    const focusId = focused ? focused.dataset.id : null;     // a reload keeps the keyboard on its row
    const rows = list.map((r) => {
      const tr = el("tr", { "data-id": String(r.id), "aria-selected": String(r.id === selected), tabindex: r.id === selected ? "0" : "-1" },
        el("td", { class: "c-id", text: String(r.id) }), el("td", { text: r.name }));
      tr.onclick = () => choose(r.id, true);
      return tr;
    });
    $("recipe-rows").replaceChildren(...rows);
    if (focusId !== null) { const tr = $("recipe-rows").querySelector("tr[data-id='" + focusId + "']"); if (tr) tr.focus(); }
    $("recipe-rows").closest("table").classList.toggle("locked", !!editing);
    if (selected !== null && !list.some((r) => r.id === selected) && list.length && !editing) {
      // the selected one is filtered out: keep it in the form, but the arrows start at the first row
      rows[0].tabIndex = 0;
    }
    for (const th of document.querySelectorAll(".recipe-table th[aria-sort]")) {
      const key = th.querySelector(".sort").dataset.sort;
      th.setAttribute("aria-sort", key === sort.key ? (sort.dir > 0 ? "ascending" : "descending") : "none");
    }
    const total = data.recipes.length;
    $("recipe-count").textContent = (list.length === total ? total : list.length + " of " + total) + (total === 1 ? " entry" : " entries");
    const empty = $("recipe-empty");
    empty.hidden = list.length > 0;
    empty.textContent = data.error ? data.error : total ? "No recipe matches “" + search + "”"
      : can("configure") ? "No recipes yet - Add creates one." : "No recipes yet.";
    empty.classList.toggle("error", !!data.error);
    // where they are
    const loc = data.location, where = $("recipe-where");
    where.textContent = (loc.kind === "medium" ? "Stored on the external medium " + loc.medium
      : "Stored in the app data (saved with ctrlX configurations)") + "." + (can("configure") ? " Settings → Recipe storage changes it." : "");
    where.title = loc.path || loc.error || "";
    const last = data.lastApplied;
    if (last) {
      where.append(el("br"), "Last applied: " + last.name + " · " + fmtTime(last.at) + (last.by ? " · " + last.by : "") +
        (Object.keys(last.failed || {}).length ? " · " + Object.keys(last.failed).length + " value(s) failed" : ""));
    }
  }
  function choose(id, focus) {
    if (editing) { msg("Save or cancel the changes first.", "error"); return; }
    selected = id;
    msg("");
    render();
    if (focus) { const tr = $("recipe-rows").querySelector("tr[data-id='" + id + "']"); if (tr) tr.focus(); }
  }
  $("recipe-rows").addEventListener("keydown", (ev) => {
    if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp" && ev.key !== "Home" && ev.key !== "End") return;
    ev.preventDefault();
    const ids = [...$("recipe-rows").children].map((tr) => Number(tr.dataset.id));
    if (!ids.length) return;
    const i = ids.indexOf(selected);
    const next = ev.key === "Home" ? 0 : ev.key === "End" ? ids.length - 1
      : i < 0 ? 0 : Math.min(ids.length - 1, Math.max(0, i + (ev.key === "ArrowDown" ? 1 : -1)));
    choose(ids[next], true);
  });
  for (const b of document.querySelectorAll(".recipe-table .sort")) {
    b.onclick = () => {
      if (sort.key === b.dataset.sort) sort.dir = -sort.dir; else { sort.key = b.dataset.sort; sort.dir = 1; }
      renderList();
    };
  }
  $("recipe-search").addEventListener("input", () => { search = $("recipe-search").value.trim(); renderList(); });
  $("recipe-search").addEventListener("keydown", (ev) => { if (ev.key === "Escape") { $("recipe-search").value = ""; search = ""; renderList(); } });
  $("recipe-search-clear").onclick = () => { $("recipe-search").value = ""; search = ""; renderList(); $("recipe-search").focus(); };

  // ---- the form: the name, then a table - one row per value (axis, parameter, PLC variable, recipe value, PLC value, unit)
  const labelsKey = () => (H().cfg ? JSON.stringify([H().cfg.axes.master.labels, H().cfg.axes.slave.labels, H().cfg.axes.master.name, H().cfg.axes.slave.name]) : "");
  function build() {
    const cfg = H().cfg;
    if (!cfg || !data) return false;
    const rows = [];
    for (const f of data.fields) {
      const id = "rv-" + f.axis + "-" + f.key, label = cfg.axes[f.axis].labels[f.key];
      const input = el("input", { type: "number", step: f.key === "gearRatio" ? "1" : "any", inputmode: "decimal", id, readonly: true,
        "aria-label": cfg.axes[f.axis].name + " " + NAMES[f.key] + " (" + label + ")" });
      const plc = el("td", { class: "c-plc", id: id + "-plc" });
      const err = el("p", { class: "field-err error", hidden: true });
      input.setAttribute("aria-describedby", plc.id);
      const row = el("tr", { "data-key": f.axis + "." + f.key },
        el("td", { class: "c-axis", text: cfg.axes[f.axis].name }),
        el("td", { class: "c-param" }, NAMES[f.key] || f.key,      // phones: the unit here instead of its own column
          UNITS[f.key] ? el("span", { class: "p-unit muted", text: " [" + UNITS[f.key] + "]" }) : null),
        el("td", { class: "c-var", text: label }),
        el("td", { class: "c-val" }, input, err),
        plc,
        el("td", { class: "c-unit muted", text: UNITS[f.key] || "" }));
      input.addEventListener("input", () => { err.hidden = true; renderPlc(); });
      fields[f.axis + "." + f.key] = { axis: f.axis, key: f.key, label, row, input, plc, err,
        find: (cfg.axes[f.axis].name + " " + NAMES[f.key] + " " + label + " " + f.key).toLowerCase() };
      rows.push(row);
    }
    $("param-rows").replaceChildren(...rows);
    builtFor = labelsKey();
    filterParams();
    return true;
  }
  // the parameter search: rows whose axis, parameter or variable contain every word typed
  function filterParams() {
    const words = paramSearch.toLowerCase().split(/\s+/).filter(Boolean);
    let shownRows = 0;
    const all = Object.values(fields);
    for (const f of all) {
      const ok = words.every((w) => f.find.includes(w));
      f.row.hidden = !ok;
      if (ok) shownRows++;
    }
    $("param-count").textContent = words.length ? shownRows + " of " + all.length + " parameters" : all.length + " parameters";
    $("param-empty").hidden = shownRows > 0 || !all.length;
    $("param-empty").textContent = "No parameter matches “" + paramSearch + "”";
  }
  function setParamSearch(text) {
    $("param-search").value = text;
    paramSearch = text.trim();
    filterParams();
  }
  $("param-search").addEventListener("input", () => { paramSearch = $("param-search").value.trim(); filterParams(); });
  $("param-search").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") ev.preventDefault();               // not Save while editing
    if (ev.key === "Escape" && paramSearch) { ev.stopPropagation(); ev.preventDefault(); setParamSearch(""); }
  });
  $("param-search-clear").onclick = () => { setParamSearch(""); $("param-search").focus(); };

  function fill(name, values) {
    $("recipe-name").value = name;
    for (const f of Object.values(fields)) {
      f.input.value = values ? fmt(f.key, values[f.axis][f.key]) : "";
      if (f.input.value === "–") f.input.value = "";
      f.err.hidden = true;
    }
    $("recipe-name-err").hidden = true;
  }
  function formValue(f) {
    const t = f.input.value.trim();
    const v = Number(t);
    return t === "" || !isFinite(v) ? null : v;
  }
  function renderEditor() {
    const r = recipe();
    const form = $("recipe-form");
    form.classList.toggle("editing", !!editing);
    $("recipe-name").readOnly = !editing;
    for (const f of Object.values(fields)) f.input.readOnly = !editing;
    if (!editing) fill(r ? r.name : "", r ? r.values : null);
    $("recipe-meta").textContent = editing ? (editing.id === null ? "New recipe - not saved yet" : "Editing ID " + editing.id)
      : r ? "ID " + r.id + " · changed " + fmtTime(r.changed) + (r.changedBy ? " by " + r.changedBy : "")
      : data.recipes.length ? "Select a recipe" : "";
    $("recipe-save").disabled = $("recipe-cancel").disabled = !editing;
  }
  // the PLC's value next to each of the recipe's; orange where they differ (the form's value while editing)
  function renderPlc() {
    const r = recipe();
    for (const f of Object.values(fields)) {
      const pv = snapValue(f.axis, f.key);
      const rv = editing ? formValue(f) : r ? r.values[f.axis][f.key] : null;
      const differs = pv !== null && rv !== null && !same(f.key, rv, pv);
      const text = fmt(f.key, pv) + (differs ? " ≠" : "");
      if (f.plc.textContent !== text) f.plc.textContent = text;
      f.row.classList.toggle("differs", differs);
      f.plc.title = pv === null ? "No value from the PLC" : differs ? "The PLC has another value: Apply would write " + fmt(f.key, rv) : "The PLC has this value";
    }
  }

  // ---- buttons: role, selection, edit state, PLC connection --------------------------------------------------------------
  function enable(id, ok, why) {
    const b = $(id);
    b.disabled = !ok;
    b.title = ok ? b.dataset.tip || "" : why || "";
  }
  $("recipe-add").dataset.tip = "A new recipe (then Save)";
  $("recipe-duplicate").dataset.tip = "A copy of the selected recipe";
  $("recipe-delete").dataset.tip = "Delete the selected recipe";
  $("recipe-edit").dataset.tip = "Change the name and values of the selected recipe";
  $("recipe-capture").dataset.tip = "Take the PLC's values into the selected recipe";
  $("recipe-apply").dataset.tip = "Write the selected recipe's values to the PLC";
  function renderButtons() {
    if (!data) return;
    const r = recipe(), conn = !!(H().snap && H().snap.connected), cfgRole = can("configure"), ok = !data.error;
    const noCfg = "Changing recipes needs the configure permission";
    const why = (...pairs) => { for (const [cond, text] of pairs) if (cond) return text; return ""; };
    enable("recipe-add", cfgRole && ok && !editing, why([!cfgRole, noCfg], [!ok, data.error], [editing, "Save or cancel first"]));
    for (const id of ["recipe-duplicate", "recipe-delete", "recipe-edit"]) {
      enable(id, cfgRole && ok && !editing && !!r, why([!cfgRole, noCfg], [!ok, data.error], [editing, "Save or cancel first"], [!r, "Select a recipe first"]));
    }
    // recipe variables the PLC doesn't have (no PLC program, a wrong path): the server would refuse both anyway
    const snap = H().snap, gone = conn ? Object.values(fields).filter((f) => snap.axes[f.axis] && f.key in snap.axes[f.axis].missing) : [];
    const goneText = gone.length ? "Not in the PLC: " + gone.slice(0, 3).map((f) => f.label).join(", ") +
      (gone.length > 3 ? " and " + (gone.length - 3) + " more" : "") : "";
    const captureOk = (editing || !!r) && conn && !gone.length;
    enable("recipe-capture", cfgRole && ok && captureOk, why([!cfgRole, noCfg], [!ok, data.error], [!conn, "No PLC values (no Data Layer connection)"],
      [!r && !editing, "Select a recipe first"], [gone.length, goneText]));
    $("recipe-capture").dataset.tip = editing ? "Fill the form with the PLC's values (Save keeps them)" : "Take the PLC's values into the selected recipe";
    if (!$("recipe-capture").disabled) $("recipe-capture").title = $("recipe-capture").dataset.tip;
    enable("recipe-apply", can("operate") && ok && !!r && !editing && conn && !gone.length,
      why([!can("operate"), "Applying recipes needs the operate permission"], [!ok, data.error], [editing, "Save or cancel first"],
        [!r, "Select a recipe first"], [!conn, "No PLC (no Data Layer connection)"], [gone.length, goneText]));
    enable("recipe-export", ok && data.recipes.length > 0, ok ? "No recipes to download" : data.error);
    $("recipe-export").title = $("recipe-export").disabled ? $("recipe-export").title : "Download all recipes as a CSV file (Excel)";
    enable("recipe-import", cfgRole && ok && !editing, why([!cfgRole, noCfg], [!ok, data.error], [editing, "Save or cancel first"]));
    if (!$("recipe-import").disabled) $("recipe-import").title = "Upload a CSV file: it replaces all recipes";
    $("recipe-search").disabled = $("recipe-search-clear").disabled = !!editing;
  }

  function render() {
    if (!data) return;
    if (builtFor !== labelsKey() && !build()) return;
    renderList();
    renderEditor();
    renderPlc();
    renderButtons();
  }

  // ---- actions ---------------------------------------------------------------------------------------------------------
  async function run(fn) {
    if (busy) return;
    busy = true;
    try { await fn(); } finally { busy = false; renderButtons(); }
  }
  function diffs(from, to, fromName, toName) {
    const out = [];
    for (const f of Object.values(fields)) {
      const a = from(f), b = to(f);
      if (b === null) continue;
      if (a === null || !same(f.key, a, b)) out.push(f.label + ": " + fmt(f.key, a) + " → " + fmt(f.key, b));
    }
    return out;
  }
  function uniqueName(base) {
    const names = new Set(data.recipes.map((r) => r.name.toLowerCase()));
    for (let n = 1; ; n++) { const name = n === 1 ? base : base + " " + n; if (!names.has(name.toLowerCase())) return name; }
  }
  function startEdit(id) {
    const r = id === null ? null : recipe();
    editing = { id, rev: r ? r.rev : null };
    msg("");
    render();
    if (id === null) {
      const g = data.gearRatio.min;
      const values = { master: {}, slave: {} };
      for (const f of Object.values(fields)) values[f.axis][f.key] = f.key === "gearRatio" ? g : 0;
      fill(uniqueName("New recipe"), values);
    } else {
      fill(r.name, r.values);
    }
    renderPlc();
    $("recipe-name").focus();
    $("recipe-name").select();
  }
  function stopEdit() {
    editing = null;
    render();
  }
  $("recipe-add").onclick = () => startEdit(null);
  $("recipe-edit").onclick = () => startEdit(selected);
  $("recipe-cancel").onclick = () => { stopEdit(); msg(""); $("recipe-edit").focus(); };
  $("recipe-form").addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && editing) { ev.preventDefault(); stopEdit(); msg(""); }
  });
  $("recipe-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    if (!editing) return;
    run(async () => {
      const values = { master: {}, slave: {} };
      let bad = false;
      for (const f of Object.values(fields)) {
        const v = formValue(f);
        if (v === null) { f.err.textContent = "Enter a number"; f.err.hidden = false; bad = true; }
        values[f.axis][f.key] = v;
      }
      if (bad) { revealErrors(); msg("Not saved: every value needs a number.", "error"); return; }
      const body = { name: $("recipe-name").value, values };
      try {
        let saved;
        if (editing.id === null) saved = await api("POST", "/recipes", body);
        else saved = await api("PUT", "/recipes/" + editing.id, Object.assign(body, { rev: editing.rev }));
        const wasNew = editing.id === null;
        editing = null;
        selected = saved.id;
        await load();
        msg((wasNew ? "Added: " : "Saved: ") + saved.name, "ok");
        const tr = $("recipe-rows").querySelector("tr[data-id='" + saved.id + "']");
        if (tr) tr.focus();
      } catch (e) {
        const errors = (e.data && e.data.errors) || {};
        for (const [k, text] of Object.entries(errors)) {
          if (k === "name") { $("recipe-name-err").textContent = text; $("recipe-name-err").hidden = false; }
          else if (fields[k]) { fields[k].err.textContent = text; fields[k].err.hidden = false; }
        }
        revealErrors();
        const detail = Object.entries(errors).map(([k, v]) => (k === "name" ? "Name" : fields[k] ? fields[k].label : k) + ": " + v);
        msg("Not saved: " + (detail.length ? detail.join("; ") : (e.data && e.data.detail) || e.message), "error");
      }
    });
  });
  $("recipe-name").addEventListener("input", () => { $("recipe-name-err").hidden = true; });
  function revealErrors() {         // a value with an error in a row the parameter search hides: show all rows
    if (Object.values(fields).some((f) => !f.err.hidden && f.row.hidden)) setParamSearch("");
  }

  $("recipe-duplicate").onclick = () => run(async () => {
    try {
      const copy = await api("POST", "/recipes/" + selected + "/duplicate");
      selected = copy.id;
      await load();
      msg("Duplicated as: " + copy.name + " (Edit renames it)", "ok");
    } catch (e) { msg("Not duplicated: " + e.message, "error"); }
  });

  $("recipe-delete").onclick = () => run(async () => {
    const r = recipe();
    if (!r || !await ask("Delete recipe", "Delete “" + r.name + "” (ID " + r.id + ")? This can't be undone - " +
      "unless it is in a downloaded CSV file.", [], "Delete")) return;
    const list = sorted(filtered()), i = list.findIndex((x) => x.id === r.id);
    try {
      await api("DELETE", "/recipes/" + r.id);
      const next = list[i + 1] || list[i - 1];
      selected = next ? next.id : null;
      await load();
      msg("Deleted: " + r.name, "ok");
    } catch (e) { msg("Not deleted: " + e.message, "error"); }
  });

  $("recipe-capture").onclick = () => run(async () => {
    if (editing) {                                // into the form only; Save keeps it
      let n = 0;
      for (const f of Object.values(fields)) {
        const v = snapValue(f.axis, f.key);
        if (v !== null) { f.input.value = fmt(f.key, v); f.err.hidden = true; n++; }
      }
      renderPlc();
      msg(n === Object.keys(fields).length ? "The PLC's values are in the form - Save keeps them." : "Only " + n + " PLC values were there.", n ? "ok" : "error");
      return;
    }
    const r = recipe();
    const changes = diffs((f) => r.values[f.axis][f.key], (f) => snapValue(f.axis, f.key));
    if (!await ask("Capture into “" + r.name + "”", changes.length ? "Overwrite these values of the recipe with the PLC's current ones?"
      : "The recipe has the PLC's values already. Capture them anyway?", changes, "Capture")) return;
    try {
      await api("POST", "/recipes/" + r.id + "/capture");
      await load();
      msg("Captured: the PLC's values are in " + r.name + ".", "ok");
    } catch (e) { msg("Not captured: " + e.message, "error"); }
  });

  $("recipe-apply").onclick = () => run(async () => {
    const r = recipe();
    const changes = diffs((f) => snapValue(f.axis, f.key), (f) => r.values[f.axis][f.key]);
    if (!await ask("Apply “" + r.name + "”", changes.length ? "Write the recipe to the PLC? These values change:"
      : "The PLC has these values already. Write them anyway?", changes, "Apply")) return;
    try {
      const res = await api("POST", "/recipes/" + r.id + "/apply");
      await load();
      msg("Applied: " + r.name + " - " + res.written + " values written to the PLC.", "ok");
    } catch (e) {
      const errors = (e.data && e.data.errors) || {};
      const detail = Object.entries(errors).map(([k, v]) => (fields[k] ? fields[k].label : k) + ": " + v);
      await load();
      msg((e.status === 409 && e.data && e.data.title === "Recipe applied in part" ? "Applied in part: " : "Not applied: ") +
        ((e.data && e.data.detail) || e.message) + (detail.length ? " - " + detail.join("; ") : ""), "error");
    }
  });

  // ---- CSV -------------------------------------------------------------------------------------------------------------
  $("recipe-export").onclick = () => run(async () => {
    try { msg("Downloaded: " + await Kit.download("/recipes/export", "recipes.csv"), "ok"); }
    catch (e) { msg("Not downloaded: " + e.message, "error"); }
  });
  $("recipe-import").onclick = () => { $("recipe-file").value = ""; $("recipe-file").click(); };
  $("recipe-file").addEventListener("change", () => run(async () => {
    const file = $("recipe-file").files[0];
    if (!file) return;
    const n = data.recipes.length;
    if (!await ask("Upload recipes", "Replace " + (n === 1 ? "the 1 recipe" : "all " + n + " recipes") + " with the content of “" +
      file.name + "”? Columns: " + "ID, Name and the values as in a downloaded file.", [], "Replace")) return;
    try {
      const res = await Kit.upload("PUT", "/recipes/import", file);
      selected = null;
      await load();
      msg(res.imported + " recipes uploaded from " + file.name + ".", "ok");
    } catch (e) { msg("Nothing uploaded: " + ((e.data && e.data.detail) || e.message), "error"); }
  }));
})();
