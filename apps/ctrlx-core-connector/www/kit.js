// Shared UI parts of the kit's apps (templates/python-webapp/www/kit.js) - plain JS, no build step, no CDN.
// Load it before app.js; the app's own code uses window.Kit. Keep app code out of this file, so a newer
// kit.js from the template can replace it (docs/ctrlx/web-ui-and-reverse-proxy.md "Shared UI parts").
//
//   Kit.api(method, path, body)       JSON API call below /<snap>/api/v1 with the user's token (anonymous view:
//                                     /<snap>/public/v1); waits while there is no session (login screen); at most 4 at
//                                     once (more queue up: the reverse proxy answered 502 to ~50 parallel
//                                     requests, gotchas #102); errors: Error with .status and .data (Problem JSON)
//   Kit.fetchApi(path, init)          the same for the app's own fetch (images): a Response, not limited to 4
//   Kit.API, Kit.token, Kit.anonymous, Kit.hasSession   the API base now, the token, anonymous view, session ready
//   Kit.login(), Kit.logout()         the login dialog / forget the token (the user button: "Log out")
//   event "kit:session" on document   the session changed (logged in, logged out, anonymous view): detail {mode}
//   event "kit:online" on document    the app answers again after the connection was lost (Kit.offline: true while
//                                     lost). A lost connection is a modal dialog over the page, never a banner: it
//                                     names the controller's address, checks again every 3 s, nothing else is usable
//   Kit.download(path, fallbackName)  file download from the API (an <a href> can't send the token)
//   Kit.upload(method, path, file, onProgress)   file upload with progress (server: _receive_file)
//   Kit.refreshStatus()               GET /status -> title, version, role pill, role-based
//                                     visibility; returns the status for the app's own fields
//   Kit.can("operate"|"configure")    the user's role allows it (from the last /status)
//   [data-role="operate"|"configure"] elements only users with that role see (hidden for the others)
//   Kit.setupSettings({onSaved, field}) settings drawer: form generated from /settings/meta (configure role), closes
//                                     after a successful Save; field(path, rule, def, id) -> {node, input, wide} | null
//                                     lets the app build its own control for a setting (input: getValue/setValue
//                                     when the value isn't input.value; call .preview() of the result when it changes
//                                     colors); afterBuild(container, meta), onLoaded(settings), beforeSave(settings)
//                                     (async, throws = not saved), onRevert(): the app's own parts of the drawer
//                                     (the result also has fill(values), meta, loaded); rule enumLabels = texts of an enum,
//                                     wide: true = the whole row (long texts); a rule's
//                                     "help" becomes an info tooltip next to the label, format "color" a color picker
//   Kit.applyStyle(style)             page colors (settings "style": accent, panel, text, panelDark, textDark) - done
//                                     by Kit.refreshStatus for every role (GET /status "style"); kit.css derives the rest;
//                                     the event "kit:style" on document (detail = style) lets an app use its own colors
//   Kit.theme / Kit.setTheme("light"|"dark")   light/dark page; the top bar button #btn-theme switches it. Each
//                                     browser keeps its choice (localStorage); first visit: the OS/browser setting;
//                                     event "kit:theme" on document (charts and canvas drawings redraw on it)
//   <span class="info" tabindex="0" data-tip="..."> an info icon with a tooltip, e.g. next to a card title (kit.css)
//   Kit.switchInput(value, {id, labels, onChange})   a switch: the kit's control for every true/false choice
//                                     -> {node, button, value}; button has role="switch" + aria-checked
//   Kit.setupTabs({onShow})           pages as tabs under the top bar (#tabs, .page[data-page]); the URL hash names
//                                     the page -> {show(id), current}; without #tabs (one-page app) it does nothing
//   Kit.setupHelp(steps)              help menu (app page, tutorial, About) and the step-by-step tutorial; About
//                                     (#btn-about): a dialog with name, version, author, license, AI note (/status)
//   Kit.setupSortable(table, sort, render)  table columns sorted by a click on their title (<th data-sort="key">,
//                                     data-text on text columns): high -> low, low -> high, unsorted (text: A -> Z
//                                     first); arrow + bold title on the sorted column, Enter/Space on a focused title.
//                                     sort = {key, dir} (the app's state, may start sorted); render() draws the table
//                                     and calls .rows(rows, tie, value) of the result: the rows in the chosen order
//                                     (rows without a value last, numbers before texts; value(row, key) when a cell
//                                     isn't row[key])
//   Kit.confirm({title, text, items, ok, danger})   "Are you sure?" as a kit dialog (not the browser's confirm()):
//                                     Promise -> true = OK; items: a list of what it affects; danger: a red OK button
//   Kit.ready(true|false)             <body data-ui-ready> for tools/ui_check.py
//   Kit.poll(fn, ms)                  run fn every ms while the page is visible, has a session and a connection
//   Kit.fmtTime(t, {date})            Date / ISO text / epoch seconds -> "12/09/2026 14:05:09" (date: false = time only)
//   Kit.fmtBytes(n), Kit.fmtDuration(s)   "1.2 MB", "1d 2h 3m 4s"
//   Kit.f32(x)                        a PLC REAL (float32) as the PLC shows it: 0.1, not 0.100000001490116
//   Kit.cssColor("--accent")          a kit.css color as rgb() for a canvas or a chart; read again on "kit:theme"/"kit:style"
//   Kit.chart(node, opts) -> chart    a chart (uPlot, www/vendor/, loaded on first use; from the System Analyzer):
//                                     chart.set(data, events) with data = [[t in epoch s, ...], [y, ...], ...]; theme
//                                     colors, legend, resize, drag zoom, event lines, large view (button at the top
//                                     right of its card); its own buttons at its top right: Start / Pause (time
//                                     charts) and Reset zoom; time: false = x is not time; options at Kit.chart below
//   Kit.$, Kit.el, Kit.svg, Kit.icon, Kit.showBanner, Kit.humanize   DOM helpers; icons: Kit.icon(name) or
//                                     <svg class="ic"><use href="#i-NAME"/></svg>, names in ICONS below
//   kit.css parts (tables, key figures, badges, segmented buttons, ...): www/kit-gallery.html shows each with its markup
//
// Auth (remote access through IXON etc.: user's request 2026-11-13). The token - the first one found:
//   1. the URL: the ctrlX menu opens "/<snap>/?token=${bearertoken}"; it moves into sessionStorage[TOKEN_KEY] (not left
//      in history/bookmarks)
//   2. sessionStorage[TOKEN_KEY]: this tab had one (reload), or the login screen got one
//   3. sessionStorage["idm_token"]: the ctrlX UI's own login on this site in this tab (the widget uses it as well)
// It goes as "Authorization: Bearer" to /<snap>/api/v1; the reverse proxy validates it there ("/<snap>/api" is
// restricted in the package manifest). No token (an IXON web view or a bookmark opens /<snap>/ itself):
// GET /<snap>/public/v1/status - 200: anonymous view (setting access.anonymousView: read-only routes below /public/v1,
// view role, the role pill says "View only", the user button logs in); 404: the login screen. The login posts name +
// password to the identity manager of the same site (POST /identity-manager/api/v2/auth/token) and keeps only the
// token, never the password. A 401 later (token expired) clears the token and shows the login again; "Log out" (the
// user button between light/dark and help opens it, with who is logged in) forgets the token (the ctrlX UI's
// idm_token stays, but this tab no longer uses it) and ends a session the login screen started.
"use strict";

window.Kit = (function () {
  const PREFIX = "/" + location.pathname.split("/").filter(Boolean)[0]; // "/<snap-name>"
  const API = PREFIX + "/api/v1";
  const PUBLIC = PREFIX + "/public/v1";                  // read-only, without login - only if the app allows it
  const IDM_TOKEN = "/identity-manager/api/v2/auth/token";
  const TOKEN_KEY = PREFIX.slice(1) + ".token";
  const SOURCE_KEY = TOKEN_KEY + "Source";               // "url" | "login": where the kept token came from
  const NO_IDM_KEY = TOKEN_KEY + "NoIdm";                // "1": don't take the ctrlX UI's idm_token (logged out, refused)
  const ROLES = ["view", "operate", "configure"];
  const MAX_PARALLEL = 4;

  const session = {   // sessionStorage can be blocked: then without
    get: (k) => { try { return sessionStorage.getItem(k); } catch (e) { return null; } },
    set: (k, v) => { try { sessionStorage.setItem(k, v); } catch (e) { /* storage blocked */ } },
    del: (k) => { try { sessionStorage.removeItem(k); } catch (e) { /* storage blocked */ } },
  };
  function captureToken() {   // -> [token, source]: "url" | "login" | "idm" | ""
    const url = new URL(location.href);
    const fromUrl = url.searchParams.get("token") || url.searchParams.get("access_token");
    if (fromUrl) {
      session.set(TOKEN_KEY, fromUrl);
      session.set(SOURCE_KEY, "url");
      session.del(NO_IDM_KEY);
      url.searchParams.delete("token");
      url.searchParams.delete("access_token");
      history.replaceState(null, "", url.pathname + url.search + url.hash);
      return [fromUrl, "url"];
    }
    const kept = session.get(TOKEN_KEY);
    if (kept) return [kept, session.get(SOURCE_KEY) === "login" ? "login" : "url"];
    const idm = session.get(NO_IDM_KEY) ? "" : session.get("idm_token");
    return idm ? [idm, "idm"] : ["", ""];
  }
  let [token, tokenSource] = captureToken();
  // "api": /api/v1 with the token (or, dev server only, without one) | "anonymous": /public/v1 | "login": waits for it
  // | "starting": finding out which. Kit.api waits for sessionReady (set at the end of this file).
  let mode = token ? "api" : "starting";
  let sessionReady = null;
  const hasSession = () => mode === "api" || mode === "anonymous";
  const base = () => (mode === "anonymous" ? PUBLIC : API);

  // ---- DOM helpers -------------------------------------------------------------------------------
  const $ = (id) => document.getElementById(id);
  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on") && typeof v === "function") node[k] = v;
      else if (v === true) node.setAttribute(k, "");
      else if (v !== false && v !== null && v !== undefined) node.setAttribute(k, v);
    }
    for (const c of children) if (c !== null && c !== undefined && c !== false) node.append(c);
    return node;
  }
  // icons: <svg class="ic"><use href="#i-NAME"/></svg>; the symbols are added to the page below
  const ICONS = {
    sliders: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    close: '<path d="M6 6l12 12M18 6L6 18"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.3a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.2-2.4 3.8"/><path d="M12 17.3h.01"/>',
    play: '<circle cx="12" cy="12" r="9"/><path d="M10 8.5l5 3.5-5 3.5z"/>',
    left: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    right: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    upload: '<path d="M12 20V9M7 14l5-5 5 5M5 4h14"/>',
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
    refresh: '<path d="M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5"/>',
    login: '<path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3"/>',
    logout: '<path d="M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M15 17l5-5-5-5M20 12H9"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    // used by several apps (2026-12-09)
    plus: '<path d="M12 5v14M5 12h14"/>',
    pencil: '<path d="M4 20l1-4.5L15.5 5a2.1 2.1 0 0 1 3 3L8 18.5zM13.5 7l3 3"/>',
    copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a1 1 0 0 1 1-1h10"/>',
    trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    search: '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
    filter: '<path d="M4 5h16l-6 7.5V19l-4-2v-4.5z"/>',
    chevron: '<path d="M9 6l6 6-6 6"/>',
    expand: '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>',
    run: '<path d="M8 5.5v13l10-6.5z"/>',                                   // filled: Kit.icon("run", "ic-fill")
    pause: '<path d="M7.5 6h3v12h-3zM13.5 6h3v12h-3z"/>',                   // filled: Kit.icon("pause", "ic-fill")
    "zoom-out": '<circle cx="13" cy="10" r="6"/><path d="M8.8 14.2L4 19M10.5 10h5"/>',
    warning: '<path d="M12 3.5L2.5 20h19z"/><path d="M12 10v4.5M12 17.5h.01"/>',
  };
  (function addIconSymbols() {
    const sprite = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    sprite.setAttribute("aria-hidden", "true");
    sprite.style.cssText = "position:absolute;width:0;height:0;overflow:hidden";
    sprite.innerHTML = Object.entries(ICONS)
      .map(([name, body]) => '<symbol id="i-' + name + '" viewBox="0 0 24 24">' + body + "</symbol>").join("");
    document.body.prepend(sprite);
  })();
  const SVG_NS = "http://www.w3.org/2000/svg";
  // an SVG element (a chart, a drawing): Kit.svg("rect", {x: 0, y: 0, width: 10, height: 4}, "optional text")
  function svg(tag, attrs, text) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined && v !== false) node.setAttribute(k, v);
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }
  function icon(name, cls) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "ic" + (cls ? " " + cls : ""));
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#i-" + name);
    svg.append(use);
    return svg;
  }
  // ---- page colors (settings "style") and light / dark theme --------------------------------------------
  // The configured colors go onto <html> as the base variables of kit.css; the last ones are kept in this browser, so
  // the next page load starts with them instead of the defaults. localStorage can be blocked: then just without.
  const HEX = /^#[0-9a-fA-F]{6}$/;
  const STYLE_KEY = PREFIX.slice(1) + ".style", THEME_KEY = PREFIX.slice(1) + ".theme";
  const STYLE_VARS = { accent: "accent", panel: "panel-light", text: "text-light", panelDark: "panel-dark", textDark: "text-dark" };
  const stored = (key) => { try { return localStorage.getItem(key); } catch (e) { return null; } };
  const store = (key, value) => { try { localStorage.setItem(key, value); } catch (e) { /* storage blocked */ } };
  function inkFor(hex) {   // readable text on the accent: dark on light colors, white on dark ones
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((c) => (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4)));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.4 ? "#1f2328" : "#ffffff";
  }
  // preview = true: only shown (settings drawer while editing), not kept for the next page load. "kit:style" only when
  // the colors change: every status refresh applies them, and charts / maps redraw on the event (a rebuilt chart
  // loses its cursor - found with the System Analyzer on Kit.chart, 2026-12-09)
  let shownStyle = null;
  function applyStyle(style, preview) {
    if (!style || typeof style !== "object") return;
    if (!preview) store(STYLE_KEY, JSON.stringify(style));
    const key = JSON.stringify(Object.keys(STYLE_VARS).map((k) => (HEX.test(style[k] || "") ? style[k] : "")));
    if (key === shownStyle) return;
    shownStyle = key;
    const root = document.documentElement.style;
    for (const [key, name] of Object.entries(STYLE_VARS)) if (HEX.test(style[key] || "")) root.setProperty("--" + name, style[key]);
    if (HEX.test(style.accent || "")) root.setProperty("--accent-ink", inkFor(style.accent));
    document.dispatchEvent(new CustomEvent("kit:style", { detail: style }));   // the app's own colors (map, charts)
  }
  try { applyStyle(JSON.parse(stored(STYLE_KEY) || "null"), true); } catch (e) { /* nothing kept yet */ }

  const darkQuery = matchMedia("(prefers-color-scheme: dark)");
  const themeOf = () => (["light", "dark"].includes(stored(THEME_KEY)) ? stored(THEME_KEY) : darkQuery.matches ? "dark" : "light");
  function setTheme(name, remember) {
    document.documentElement.dataset.theme = name;
    if (remember !== false) store(THEME_KEY, name);
    const btn = $("btn-theme");               // a toggle: aria-pressed = dark mode on
    if (btn) {
      btn.setAttribute("aria-pressed", String(name === "dark"));
      btn.title = name === "dark" ? "Switch to light mode" : "Switch to dark mode";
      btn.replaceChildren(icon(name === "dark" ? "sun" : "moon"));
    }
    document.dispatchEvent(new CustomEvent("kit:theme", { detail: name }));   // charts/canvas: redraw in the new colors
  }
  setTheme(themeOf(), false);
  darkQuery.addEventListener("change", () => { if (!stored(THEME_KEY)) setTheme(themeOf(), false); });
  if ($("btn-theme")) $("btn-theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");

  // ---- true/false: a switch (user's choice 2026-11-09: the kit's standard, also in the settings form) -----------
  // node: .ctl-row with the switch and its state text ("Off" / "On", or opts.labels); a <label for=id> toggles it too.
  function switchInput(value, opts) {
    opts = opts || {};
    const [offText, onText] = opts.labels || ["Off", "On"];
    const button = el("button", { type: "button", class: "switch", role: "switch", id: opts.id, "aria-checked": "false" });
    const state = el("span", { class: "switch-state", "aria-hidden": "true" });
    function set(v) { button.setAttribute("aria-checked", String(!!v)); state.textContent = v ? onText : offText; }
    const get = () => button.getAttribute("aria-checked") === "true";
    button.addEventListener("click", () => { set(!get()); if (opts.onChange) opts.onChange(get()); });
    button.setValue = set; button.getValue = get;   // for code that holds only the button (the settings form)
    set(value);
    return { node: el("span", { class: "ctl-row" }, button, state), button, get value() { return get(); }, set value(v) { set(v); } };
  }

  function showBanner(msg) { const b = $("banner"); if (b) { b.textContent = msg; b.hidden = !msg; } }
  function fmtDuration(s) {
    const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
    return (d ? d + "d " : "") + (h || d ? h + "h " : "") + m + "m " + (s % 60) + "s";
  }
  function humanize(key) { return key.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/^./, (c) => c.toUpperCase()); }
  // ---- formatting and colors that several apps had their own copy of (2026-12-09) ----------------------------------
  const two = (n) => String(n).padStart(2, "0");
  // a point in time -> "12/09/2026 14:05:09": the browser's date format, 24 h; t = Date, ISO text or epoch seconds
  // (milliseconds: t / 1000); opts.date false: "14:05:09"; nothing (or 0) -> "–"
  function fmtTime(t, opts) {
    if (!t) return "–";
    const d = t instanceof Date ? t : new Date(typeof t === "number" ? t * 1000 : t);
    if (isNaN(d)) return String(t);
    const time = two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds());
    if (opts && opts.date === false) return time;
    return d.toLocaleDateString(undefined, { year: "numeric", month: "2-digit", day: "2-digit" }) + " " + time;
  }
  // bytes -> "512 B", "34 KB", "1.2 MB", "3.4 GB" (1 KB = 1024 B)
  function fmtBytes(n) {
    if (n === null || n === undefined || !isFinite(n)) return "–";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    while (Math.abs(n) >= 1024 && i < units.length - 1) { n /= 1024; i++; }
    return (i < 2 ? Math.round(n) : n.toFixed(1)) + " " + units[i];
  }
  // a PLC REAL (float32) as the PLC shows it: the shortest decimal that is the same float32 (0.1, not 0.100000001490116)
  function f32(x) {
    if (typeof x !== "number" || !isFinite(x)) return x;
    for (let p = 1; p <= 9; p++) { const s = Number(x.toPrecision(p)); if (Math.fround(s) === x) return s; }
    return x;
  }
  // a kit.css color as rgb() for a canvas or a chart library (Kit.cssColor("--accent")); read the colors again on the
  // events "kit:theme" (light/dark) and "kit:style" (the configured colors)
  let colorProbe = null;
  function cssColor(name) {
    if (!colorProbe) { colorProbe = el("span", { hidden: true, "aria-hidden": "true" }); document.body.append(colorProbe); }
    colorProbe.style.color = "var(" + name + ")";
    return getComputedStyle(colorProbe).color;
  }
  function ready(on) { document.body.dataset.uiReady = on === false ? "false" : "true"; }
  function poll(fn, ms) { return setInterval(() => { if (!document.hidden && hasSession() && !conn.lost) fn(); }, ms); }

  // ---- API ---------------------------------------------------------------------------------------
  let running = 0;
  const waiting = [];
  function acquire() {
    if (running < MAX_PARALLEL) { running++; return Promise.resolve(); }
    return new Promise((resolve) => waiting.push(resolve));
  }
  function release() { const next = waiting.shift(); if (next) next(); else running--; }   // hand the slot on

  function authHeaders(extra) {
    const headers = Object.assign({ "Accept": "application/json" }, extra || {});
    if (token && mode === "api") headers["Authorization"] = "Bearer " + token;   // never to the public routes
    return headers;
  }
  // The session of a request: the base URL and the token it went with (a 401 for an older token changes nothing).
  function requestSession() { return { url: base(), token, anonymous: mode === "anonymous" }; }
  // 401 on /api: the token expired (or was refused) -> login. 404 for /public/v1/status: anonymous view was switched off.
  function apiError(status, statusText, data, req, path) {
    const msg = (data && data.title) ? data.title + (data.detail ? " - " + data.detail : "") : statusText || "HTTP " + status;
    const err = new Error(msg); err.status = status; err.data = data;
    if (req && status === 401 && !req.anonymous) err.sessionLost = sessionLost("expired", req.token);
    if (req && status === 404 && req.anonymous && path === "/status") err.sessionLost = sessionLost("anonymousOff");
    return err;
  }
  function parse(text) {
    if (!text) return null;
    try { return JSON.parse(text); } catch (e) { return { title: text }; }
  }
  async function api(method, path, body) {
    await sessionReady;
    await acquire();
    const req = requestSession();
    try {
      const headers = authHeaders(body !== undefined ? { "Content-Type": "application/json" } : null);
      const res = await reach(fetch(req.url + path, {
        method, headers, body: body === undefined ? undefined : JSON.stringify(body),
        credentials: "same-origin", cache: "no-store",
      }), true);
      const data = parse(await res.text());
      if (!res.ok) throw offlineMark(apiError(res.status, res.statusText, data, req, path), res);
      return data;
    } finally { release(); }
  }
  // The app's own requests (e.g. images: res.blob()): the Response as it is, not in the queue of 4; 401 -> login.
  async function fetchApi(path, init) {
    await sessionReady;
    const req = requestSession();
    const res = await reach(fetch(req.url + path, Object.assign({ headers: authHeaders(), credentials: "same-origin" }, init || {})));
    if (res.status === 401 && !req.anonymous) sessionLost("expired", req.token);
    return res;
  }
  // the server names the file (Content-Disposition, Handler._send_bytes(..., filename=...))
  async function download(path, fallbackName) {
    await sessionReady;
    await acquire();
    let res, blob;
    const req = requestSession();
    try {
      res = await reach(fetch(req.url + path, { headers: authHeaders(), credentials: "same-origin", cache: "no-store" }));
      if (!res.ok) throw offlineMark(apiError(res.status, res.statusText, parse(await res.text()), req, path), res);
      blob = await res.blob();
    } finally { release(); }
    const disp = res.headers.get("Content-Disposition") || "";
    const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(disp), plain = /filename="([^"]+)"/i.exec(disp);
    const name = utf8 ? decodeURIComponent(utf8[1]) : plain ? plain[1] : fallbackName || "download";
    const url = URL.createObjectURL(blob);
    const a = el("a", { href: url, download: name, hidden: true });
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    return name;
  }
  // XMLHttpRequest: fetch reports no upload progress. onProgress(0..1) is optional.
  async function upload(method, path, file, onProgress) {
    await sessionReady;
    await acquire();
    const req = requestSession();
    try {
      return await new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open(method, req.url + path);
        for (const [k, v] of Object.entries(authHeaders({ "Content-Type": file.type || "application/octet-stream" }))) {
          xhr.setRequestHeader(k, v);
        }
        if (onProgress) xhr.upload.onprogress = (ev) => { if (ev.lengthComputable) onProgress(ev.loaded / ev.total); };
        xhr.onload = () => {
          const data = parse(xhr.responseText);
          const noApp = appMissing(xhr.status, xhr.getResponseHeader("Content-Type"), true);
          if (noApp) connFailed(xhr.status, !NO_APP.includes(xhr.status)); else connAnswered();
          if (xhr.status >= 200 && xhr.status < 300) resolve(data);
          else { const err = apiError(xhr.status, xhr.statusText, data, req, path); if (noApp) err.offline = true; reject(err); }
        };
        xhr.onerror = () => { connFailed(0); reject(offlineError(0)); };
        xhr.send(file);
      });
    } finally { release(); }
  }

  // ---- connection to the controller (user's request 2026-12-09: a dialog instead of the red banner) -------------
  // A request without an answer (fetch fails: network, VPN, the controller off or restarting), a 502/503/504 that is
  // not the app's own JSON (the ctrlX reverse proxy, Caddy: the app's socket is gone - it is stopped or restarting),
  // or HTML where the API answers JSON (no proxy route: the app is not installed, gotchas #38) -> a check 1.5 s
  // later; the same there -> a modal dialog over the whole page: the page can't be used under it, Esc does not close
  // it. It checks again every 3 s (and on "Try again"); an answer closes it, reloads the status and sends
  // "kit:online". Kit.poll pauses meanwhile; the requests fail with err.offline (the apps show no banner for those).
  const NO_APP = [502, 503, 504];
  const CONN_RETRY_MS = 3000;
  const conn = { lost: false, timer: null, probing: false, status: 0, html: false, last: null };
  // json: the route answers JSON (the API, /public/v1) - not a download, whose file may be HTML
  const appMissing = (status, type, json) => (NO_APP.includes(status) && !/json/i.test(type || "")) ||
    (!!json && /text\/html/i.test(type || ""));
  function offlineError(status) {
    const err = new Error(status ? "the app does not answer (HTTP " + status + ")" : "no connection to the controller");
    err.offline = true; err.status = status || 0;
    return err;
  }
  function offlineMark(err, res) { if (appMissing(res.status, res.headers.get("Content-Type"))) err.offline = true; return err; }
  // a fetch() of the app: no answer, the proxy's 5xx or HTML instead of JSON -> the check; any other answer: connected
  async function reach(promise, json) {
    let res;
    try { res = await promise; } catch (e) {
      if (e.name === "AbortError") throw e;
      connFailed(0);
      throw offlineError(0);
    }
    const type = res.headers.get("Content-Type");
    if (!appMissing(res.status, type, json)) { connAnswered(); return res; }
    connFailed(res.status, !NO_APP.includes(res.status));
    if (json) throw offlineError(res.status);   // the API: an error; fetchApi/download: the Response as it came
    return res;
  }
  function connFailed(status, html) {
    conn.status = status || 0;
    conn.html = !!html;
    if (conn.lost) { connText(); return; }
    if (!conn.timer && !conn.probing) conn.timer = setTimeout(probe, 1500);
  }
  function connAnswered() {
    if (!conn.timer && !conn.lost) return;
    clearTimeout(conn.timer); conn.timer = null;
    if (conn.lost) connBack();
  }
  async function probe() {
    conn.timer = null;
    conn.probing = true;
    let res = null;
    try {
      res = await fetch(PUBLIC + "/status", { headers: { "Accept": "application/json" }, credentials: "same-origin", cache: "no-store" });
    } catch (e) { /* no answer */ }
    conn.probing = false;
    conn.last = new Date();
    if (res && !appMissing(res.status, res.headers.get("Content-Type"), true)) { connBack(); return; }
    conn.status = res ? res.status : 0;
    conn.html = !!res && !NO_APP.includes(res.status);
    if (conn.lost) connText(); else connLost();
    if (!conn.timer) conn.timer = setTimeout(probe, CONN_RETRY_MS);
  }
  function connBack() {
    clearTimeout(conn.timer); conn.timer = null;
    if (!conn.lost) return;
    conn.lost = false;
    if (connDlg && connDlg.open) connDlg.close();
    if (hasSession()) refreshStatus();
    document.dispatchEvent(new CustomEvent("kit:online"));
  }
  let connDlg = null;
  function connLost() {
    conn.lost = true;
    if (!connDlg) {
      connDlg = el("dialog", { id: "conn-dialog", class: "dialog conn-dialog", role: "alertdialog",
        "aria-labelledby": "conn-title", "aria-describedby": "conn-text" },
        el("div", { class: "dialog-body" },
          el("div", { class: "card-head dialog-head" }, icon("warning"), el("h2", { id: "conn-title" })),
          el("div", { id: "conn-text" }),
          el("div", { class: "conn-retry" }, el("span", { class: "conn-dot", "aria-hidden": "true" }),
            el("span", { id: "conn-when", class: "muted", "aria-live": "polite" }),
            el("button", { type: "button", id: "conn-retry", class: "btn btn-small", text: "Try again" }))));
      document.body.append(connDlg);
      // only an answer from the app closes it: Esc is blocked (escBlocked below), a close by the browser opens it again
      connDlg.addEventListener("cancel", (ev) => ev.preventDefault());
      connDlg.addEventListener("close", () => { if (conn.lost) { connDlg.showModal(); $("conn-retry").focus(); } });
      $("conn-retry").onclick = () => {
        if (conn.probing) return;
        clearTimeout(conn.timer); conn.timer = null;
        $("conn-when").textContent = "Trying …";
        probe();
      };
    }
    connText();
    if (!connDlg.open) connDlg.showModal();
    $("conn-retry").focus();
    showBanner("");
  }
  function connText() {
    if (!connDlg) return;
    const host = location.hostname || location.host;
    const app = (lastStatus && lastStatus.title) || "This app";
    const strong = (t) => el("strong", { text: t });
    if (conn.html) {
      $("conn-title").textContent = "The app is not there";
      $("conn-text").replaceChildren(
        el("p", {}, "The controller at ", strong(host), " answers, but not with " + app + "."),
        el("p", { text: "It may have been uninstalled, or the controller has no route to it yet (right after an " +
          "install). Check it on the controller: Settings → Apps." }));
    } else if (conn.status) {
      $("conn-title").textContent = "The app is not answering";
      $("conn-text").replaceChildren(
        el("p", {}, "The controller at ", strong(host), " answers, but " + app + " does not (HTTP " + conn.status + ")."),
        el("p", { text: "It may be restarting (after an update, a restore or a change of its settings) or it was " +
          "stopped. Check its state on the controller: Settings → Apps." }));
    } else {
      $("conn-title").textContent = "No connection to the controller";
      $("conn-text").replaceChildren(
        el("p", {}, "This page gets no answer from the controller at ", strong(host), " any more."),
        el("p", {}, "Check that ", strong(host), " is still reachable from this computer: the network cable or " +
          "Wi-Fi, a VPN that blocks the local network, and that the controller is switched on."));
    }
    $("conn-when").textContent = "Trying again every " + CONN_RETRY_MS / 1000 + " s" +
      (conn.last ? " · last try " + fmtTime(conn.last, { date: false }) : "");
  }

  // ---- status, roles -----------------------------------------------------------------------------
  let role = null;   // view | operate | configure (null until /status answered)
  let lastStatus = null;
  function can(needed) { return role !== null && ROLES.indexOf(role) >= ROLES.indexOf(needed); }
  function applyRole() {
    // not <body>: it carries data-role too (below) - with no role (logged out) it would hide the whole page
    for (const node of document.querySelectorAll("[data-role]:not(body)")) node.hidden = !can(node.dataset.role);
    rolePill();
    document.body.dataset.role = role || "";
    if (tabs) tabs.refresh();          // a tab this role may not see: back to the first page
  }
  // The role pill: a status like the others, not a button. Shown when the user may not do everything - also in the
  // anonymous view ("View only"; the user button next to the help button logs in).
  function rolePill() {
    const pill = $("role");
    if (!pill) return;
    const anonymous = mode === "anonymous";
    pill.hidden = !anonymous && (role === null || role === "configure");
    pill.textContent = anonymous || role === "view" ? "View only" : "Operator";
    pill.title = anonymous ? "You see this app without logging in: view only. The user button logs you in."
      : role === "view" ? "You may look, but not change anything (permission: view)"
      : "You may operate the app, but not change its settings (permission: operate)";
  }
  // one request at a time: callers while it runs (e.g. waiting for the login) get the same answer
  let statusPending = null;
  function refreshStatus() {
    if (!statusPending) statusPending = loadStatus().finally(() => { statusPending = null; });
    return statusPending;
  }
  async function loadStatus() {
    try {
      const s = await api("GET", "/status");
      lastStatus = s;
      const before = role;
      role = s.role;
      updateAuthControls();
      document.title = s.title;
      if ($("app-title")) $("app-title").textContent = s.title;
      if ($("app-version")) $("app-version").textContent = /^\d/.test(s.version) ? "v" + s.version : s.version;
      // no Data Layer pill in the top bar (user's note 2026-12-09): the app's own page shows its Data Layer state
      if (role !== before) { applyRole(); if (settings && !can("configure")) settings.close(); }
      if (s.style && !(settings && settings.isOpen())) applyStyle(s.style);   // not over a preview in the drawer
      showBanner("");
      return s;
    } catch (e) {
      if (e.status !== 401 && !e.sessionLost && !e.offline) showBanner("App status: " + e.message);   // offline: the dialog
      return null;
    }
  }

  // ---- session: anonymous view, login screen, log out (see "Auth" at the top) ---------------------------------
  // No token: GET /public/v1/status. 200 -> anonymous view (or, dev server without login, "anonymous": false -> the
  // API needs no token); 404 -> the login screen, until a login works. No answer: retry. notice: why (shown above
  // the login: "Session expired ..."); in the anonymous view it opens the login as an offer.
  async function resolveWithoutToken(notice) {
    mode = "starting";
    for (;;) {
      let res = null;
      try {
        res = await reach(fetch(PUBLIC + "/status", { headers: { "Accept": "application/json" }, credentials: "same-origin", cache: "no-store" }), true);
      } catch (e) { /* no connection: reach() started the check, its dialog says so */ }
      if (res && res.ok) {
        const s = parse(await res.text()) || {};
        mode = s.anonymous === false ? "api" : "anonymous";
        showBanner("");
        if (notice && mode === "anonymous") openLogin({ notice });
        return;
      }
      if (res && res.status === 404) {
        mode = "login";
        showBanner("");
        await openLogin({ notice, required: true });
        return;
      }
      if (res && !appMissing(res.status, res.headers.get("Content-Type"))) showBanner("The app answers HTTP " + res.status + " - trying again …");
      await new Promise((resolve) => setTimeout(resolve, 3000));
    }
  }
  function forgetToken() {
    session.del(TOKEN_KEY);
    session.del(SOURCE_KEY);
    session.set(NO_IDM_KEY, "1");     // the ctrlX UI's idm_token is its own: kept, but not taken again in this tab
    token = ""; tokenSource = "";
  }
  function sessionChanged() {
    refreshStatus();
    document.dispatchEvent(new CustomEvent("kit:session", { detail: { mode } }));
  }
  // "expired": a 401 for the current token. "anonymousOff": the public routes answer 404. Returns true when handled.
  function sessionLost(reason, usedToken) {
    if (reason === "expired" && (mode !== "api" || !token || usedToken !== token)) return mode !== "api";
    if (reason === "anonymousOff" && mode !== "anonymous") return true;
    if (reason === "expired") forgetToken();
    updateAuthControls();
    sessionReady = resolveWithoutToken(reason === "expired" ? "Session expired - please log in again."
      : "Viewing without login has been switched off - please log in.");
    sessionReady.then(sessionChanged);
    return true;
  }
  function logout() {
    if (tokenSource === "login") endIdmSession(token);   // only a session the login screen started (gotchas #110)
    forgetToken();
    role = null; lastStatus = null;
    applyRole();
    if (settings) settings.close();
    updateAuthControls();
    sessionReady = resolveWithoutToken();
    sessionReady.then(sessionChanged);
  }
  function endIdmSession(t) {   // DELETE /auth/token: the identity manager limits the sessions per user
    fetch(IDM_TOKEN, { method: "DELETE", headers: { "Authorization": "Bearer " + t }, credentials: "same-origin",
      keepalive: true }).catch(() => { /* it times out on the device anyway */ });
  }

  // Top bar (user's note 2026-11-15): the status pills | the buttons (settings, light/dark, user, help), a thin
  // divider between the two groups (inserted before the first button of .topbar-right, so no markup is needed).
  (function topbarDivider() {
    const bar = document.querySelector(".topbar-right");
    if (!bar || bar.querySelector(".topbar-sep")) return;
    const first = [...bar.children].find((c) => c.matches("button, .btn, .menu-wrap"));
    if (!first) return;
    const sep = el("span", { class: "topbar-sep", "aria-hidden": "true" });
    first.before(sep);
    // only between a pill and a button on the same line: a narrow window wraps the top bar (phone, HMI)
    const shown = (n) => n && n !== sep && n.offsetParent !== null && n.getBoundingClientRect().width > 0;
    const mid = (n) => { const r = n.getBoundingClientRect(); return r.top + r.height / 2; };
    function place() {
      const kids = [...bar.children], i = kids.indexOf(sep);
      const prev = kids.slice(0, i).reverse().find(shown), next = kids.slice(i + 1).find(shown);
      sep.style.visibility = prev && next && Math.abs(mid(prev) - mid(next)) < 6 ? "" : "hidden";
    }
    if (window.ResizeObserver) new ResizeObserver(place).observe(bar);
  })();
  // The user button (#btn-user, between light/dark and help, created here): in the anonymous view it opens the login,
  // logged in the account dialog (who, the permission, Log out). Hidden while there is nobody to log in or out (the
  // login screen covers the page; the dev server without login).
  function userButton() {
    let btn = $("btn-user");
    const bar = document.querySelector(".topbar-right");
    if (!btn && bar) {
      btn = el("button", { type: "button", id: "btn-user", class: "btn btn-small btn-user", "aria-haspopup": "dialog" },
        icon("user"));
      btn.onclick = () => (mode === "anonymous" ? openLogin({}) : openAccount());
      const theme = $("btn-theme"), help = bar.querySelector(".menu-wrap");
      if (theme && theme.parentNode === bar) theme.after(btn); else if (help) help.before(btn); else bar.append(btn);
    }
    return btn;
  }
  function updateAuthControls() {
    rolePill();
    const anonymous = mode === "anonymous", loggedIn = mode === "api" && !!token;
    const btn = anonymous || loggedIn ? userButton() : $("btn-user");
    if (btn) {
      btn.hidden = !(anonymous || loggedIn);
      const user = lastStatus && lastStatus.user;
      const label = anonymous ? "Log in" : user ? "Logged in as " + user : "Logged in";
      btn.title = label;
      btn.setAttribute("aria-label", label);
    }
    if (loginDlg && loginDlg.open && loginDlg.classList.contains("account") && !loggedIn) loginDlg.close();
  }

  // ---- login screen: a dialog of the kit; required = there is nothing to see without it (no anonymous view) ------
  let loginDlg = null, loginRequired = false;
  // Esc on a dialog that must stay (the connection dialog while the connection is lost, a required login): blocked at
  // its keydown. A prevented "cancel" alone is not enough: Chromium closes a modal dialog on the second Esc without a
  // click in between (gotchas #133). Their "close" handlers open them again for other close requests (Android's back)
  const escBlocked = () => conn.lost || (loginRequired && !!loginDlg && loginDlg.open);
  window.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && escBlocked()) { ev.preventDefault(); ev.stopImmediatePropagation(); }
  }, true);
  const loginWaiters = [];        // resolve() of each required openLogin() still waiting for a login
  const appTitle = () => (lastStatus && lastStatus.title) || document.title;
  function loginDialog() {
    if (loginDlg) return loginDlg;
    const field = (id, label, attrs) => el("div", { class: "field" }, el("label", { for: id, text: label }),
      el("input", Object.assign({ id, required: true }, attrs)));
    const form = el("form", { id: "login-form", class: "login-form", novalidate: true },
      field("login-user", "User name", { type: "text", name: "username", autocomplete: "username",
        autocapitalize: "none", spellcheck: "false" }),
      field("login-password", "Password", { type: "password", name: "password", autocomplete: "current-password" }),
      el("p", { id: "login-error", class: "error login-error", role: "alert", hidden: true }),
      el("div", { class: "actions" }, el("button", { type: "submit", id: "login-submit", class: "btn btn-primary", text: "Log in" }),
        el("button", { type: "button", id: "login-cancel", class: "btn", text: "Cancel" })));
    loginDlg = el("dialog", { id: "login-dialog", class: "dialog login-dialog", "aria-labelledby": "login-title",
      "aria-describedby": "login-hint" },
    el("div", { class: "dialog-body" },
      el("div", { class: "login-brand" }, el("span", { class: "brand-mark", "aria-hidden": "true" }),
        el("h2", { id: "login-title" })),
      el("p", { id: "login-hint", class: "muted login-hint", text: "Log in with your ctrlX user." }),
      el("p", { id: "login-notice", class: "login-notice", hidden: true }),
      form,
      // logged in (the user button): who, the permission, Log out - instead of the form
      el("div", { id: "login-account", class: "login-account", hidden: true },
        el("p", { id: "account-user", class: "account-user" }),
        el("p", { id: "account-role", class: "muted account-role" }),
        el("div", { class: "actions" },
          el("button", { type: "button", id: "btn-logout", class: "btn btn-primary btn-with-icon" }, icon("logout"),
            el("span", { text: "Log out" })),
          el("button", { type: "button", id: "account-close", class: "btn", text: "Close" })))));
    document.body.append(loginDlg);
    form.onsubmit = submitLogin;
    $("login-cancel").onclick = () => loginDlg.close();
    $("account-close").onclick = () => loginDlg.close();
    $("btn-logout").onclick = () => { loginDlg.close(); logout(); };
    // Esc: only when the page has something to show without a login; a dialog that closes anyway comes back
    loginDlg.addEventListener("cancel", (ev) => { if (loginRequired) ev.preventDefault(); });
    loginDlg.addEventListener("close", () => { if (loginRequired) loginDlg.showModal(); });
    return loginDlg;
  }
  function loginMessage(text) { const p = $("login-error"); p.textContent = text || ""; p.hidden = !text; }
  // required: -> a Promise that resolves after a successful login (the session waits for it); else an offer that can be
  // cancelled (anonymous view)
  function dialogPart(account) {   // the login form, or the account part (logged in)
    $("login-form").hidden = account;
    $("login-hint").hidden = account;
    $("login-account").hidden = !account;
    if (account) $("login-notice").hidden = true;
    loginDlg.classList.toggle("account", account);
  }
  const ROLE_TEXT = { view: "You may look, but not change anything.",
    operate: "You may operate the app, but not change its settings.",
    configure: "You may operate the app and change its settings." };
  function openAccount() {
    const dlg = loginDialog();
    dialogPart(true);
    $("login-title").textContent = appTitle();
    const user = lastStatus && lastStatus.user;
    $("account-user").replaceChildren(...(user ? ["Logged in as ", el("strong", { text: user })] : ["Logged in"]));
    $("account-role").textContent = ROLE_TEXT[role] || "";
    if (!dlg.open) dlg.showModal();
    $("btn-logout").focus();
  }
  function openLogin(opts) {
    const dlg = loginDialog();
    dialogPart(false);
    loginRequired = loginRequired || !!opts.required;
    dlg.classList.toggle("login-required", loginRequired);
    $("login-cancel").hidden = loginRequired;
    $("login-title").textContent = appTitle();
    $("login-notice").textContent = opts.notice || "";
    $("login-notice").hidden = !opts.notice;
    loginMessage("");
    if (!dlg.open) dlg.showModal();
    ($("login-user").value ? $("login-password") : $("login-user")).focus();
    return opts.required ? new Promise((resolve) => loginWaiters.push(resolve)) : null;
  }
  function problemText(data, res) {   // the identity manager's Problem JSON: dynamicDescription ("Too many sessions")
    return (data && (data.dynamicDescription || data.detail || data.title)) || "HTTP " + res.status;
  }
  async function submitLogin(ev) {
    ev.preventDefault();
    const name = $("login-user").value.trim(), pw = $("login-password");
    if (!name || !pw.value) { loginMessage("Enter user name and password."); return; }
    const submit = $("login-submit");
    submit.disabled = true;
    submit.textContent = "Logging in …";
    loginMessage("");
    try {
      let res, data;
      try {
        res = await fetch(IDM_TOKEN, { method: "POST", credentials: "same-origin", cache: "no-store",
          headers: { "Content-Type": "application/json", "Accept": "application/json" },
          body: JSON.stringify({ name, password: pw.value }) });
        data = parse(await res.text());
      } catch (e) {
        loginMessage("Cannot reach the ctrlX login: " + e.message);
        return;
      }
      pw.value = "";                                 // the password is used once, never kept
      // ctrlX OS 4.6 answers a wrong name or password with 400 "Invalid credentials" (X7, X3, 2026-11-13; gotchas #121)
      // - the same status and diagnosis code as "Too many sessions", so the text decides; 401 as in the REST spec
      const bad = res.status === 401 || (res.status === 400 && /invalid credentials/i.test((data && data.dynamicDescription) || ""));
      if (bad) { loginMessage("Wrong user name or password"); pw.focus(); return; }
      if (!res.ok || !data || !data.access_token) { loginMessage("Login refused: " + problemText(data, res)); return; }
      const newToken = data.access_token;
      // the right password, but may this user use the app? It answers 403 to a user without its scopes
      let st, status;
      try {
        st = await fetch(API + "/status", { headers: { "Accept": "application/json", "Authorization": "Bearer " + newToken },
          credentials: "same-origin", cache: "no-store" });
        status = parse(await st.text());
      } catch (e) {
        endIdmSession(newToken);
        loginMessage("Cannot reach the app: " + e.message);
        return;
      }
      if (st.status === 403) {
        endIdmSession(newToken);
        loginMessage("This user has no permission for " + appTitle() + ".");
        $("login-user").select();
        return;
      }
      if (!st.ok) { endIdmSession(newToken); loginMessage("The app did not accept the login: " + problemText(status, st)); return; }
      finishLogin(newToken);
    } finally {
      submit.disabled = false;
      submit.textContent = "Log in";
    }
  }
  function finishLogin(newToken) {
    if (tokenSource === "login" && token && token !== newToken) endIdmSession(token);
    token = newToken; tokenSource = "login";
    session.set(TOKEN_KEY, token);
    session.set(SOURCE_KEY, "login");
    session.del(NO_IDM_KEY);
    mode = "api";
    loginRequired = false;
    loginDlg.classList.remove("login-required");
    loginDlg.close();
    $("login-form").reset();
    updateAuthControls();
    const waiting = loginWaiters.splice(0);
    if (waiting.length) waiting.forEach((resolve) => resolve());   // sessionReady goes on (then: sessionChanged)
    else sessionChanged();                                         // from the anonymous view
  }

  // ---- pages: tabs under the top bar (user's choice 2026-11-09) ------------------------------------------------
  // Markup (index.html): <nav class="tabs" id="tabs"> with <a href="#id"> per page, and <div class="page"
  // data-page="id"> per page (all but the first with "hidden", so nothing flashes). The hash names the page: links,
  // browser back/forward and bookmarks work; other hashes (#settings) keep the page. A tab with data-role="..." is
  // only for that role (applyRole hides it; its page then falls back to the first one).
  let tabs = null;
  function setupTabs(opts) {
    opts = opts || {};
    const nav = $("tabs");
    if (!nav) return null;
    const links = () => [...nav.querySelectorAll("a[href^='#']")];
    const ids = () => links().filter((a) => !a.hidden).map((a) => a.getAttribute("href").slice(1));
    let current = null;
    function show(id) {
      if (!ids().includes(id)) id = ids()[0];
      if (!id) return;
      for (const a of links()) {
        if (a.getAttribute("href") === "#" + id) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      }
      for (const page of document.querySelectorAll(".page[data-page]")) page.hidden = page.dataset.page !== id;
      const hash = location.hash.slice(1);    // the URL names the page; another hash (#settings) stays
      if (hash !== id && (!hash || ids().includes(hash))) history.replaceState(null, "", location.pathname + location.search + "#" + id);
      const changed = current !== id;
      current = id;
      if (changed && opts.onShow) opts.onShow(id);
    }
    window.addEventListener("hashchange", () => { if (ids().includes(location.hash.slice(1))) show(location.hash.slice(1)); });
    show(location.hash.slice(1));
    tabs = { show, get current() { return current; }, refresh: () => show(current) };
    return tabs;
  }

  // ---- settings drawer (form generated from defaults + rules, GET /settings/meta) -------------------
  // Markup (index.html): #btn-settings (data-role="configure"), #drawer-backdrop, #drawer with
  // #btn-close-settings, #settings-form, #settings-fields, #settings-errors, #btn-save, #btn-revert,
  // #btn-defaults, #save-state. Opens with the button or the URL hash #settings.
  let settings = null;
  function setupSettings(opts) {
    opts = opts || {};
    let meta = null, loaded = null;
    const drawer = $("drawer");

    // a rule's "help": an info icon next to the label, the text as its tooltip; the input names it (aria-describedby)
    function infoIcon(id, text) {
      return el("span", { class: "info", id: "h-" + id, tabindex: "0", role: "img", "aria-label": text, "data-tip": text });
    }
    // a color (rule format "color"): picker + hex text field in step; the text field holds the value (data-path)
    function colorInput(id) {
      const picker = el("input", { type: "color", class: "color-picker", "aria-label": "Pick a color" });
      const text = el("input", { id, type: "text", class: "color-hex", maxlength: "7", spellcheck: "false",
        autocomplete: "off", placeholder: "#rrggbb" });
      text.syncColor = () => { if (HEX.test(text.value)) picker.value = text.value.toLowerCase(); };
      picker.addEventListener("input", () => { text.value = picker.value; preview(); });
      text.addEventListener("input", () => { text.syncColor(); preview(); });
      return { node: el("span", { class: "color-input" }, picker, text), text };
    }
    // colors are shown while they are edited; Revert, closing the drawer or another load restore the saved ones
    function preview() { if (loaded) applyStyle(readForm().style, true); }

    function buildFields(container, defaults, path) {
      for (const [key, def] of Object.entries(defaults)) {
        const full = path ? path + "." + key : key;
        const rule = (meta.rules && meta.rules[full]) || {};
        const label = rule.label || humanize(key);
        if (rule.hidden) continue; // value is kept unchanged (readForm starts from the loaded settings)
        if (def !== null && typeof def === "object" && !Array.isArray(def)) {
          const inner = el("div", { class: "fields" });
          container.append(el("fieldset", {}, el("legend", { text: label }), inner));
          buildFields(inner, def, full);
          continue;
        }
        const id = "f-" + full.replace(/\./g, "-");
        const info = rule.help ? infoIcon(id, rule.help) : null;
        let input, control = null;
        const own = opts.field ? opts.field(full, rule, def, id) : null;   // the app's own control
        if (own) {
          input = own.input; control = own.node;
        } else if (rule.format === "color" && typeof def === "string") {
          const c = colorInput(id);
          input = c.text; control = c.node;
        } else if (Array.isArray(rule.enum)) {
          input = el("select", { id });
          const labels = rule.enumLabels || {};       // what the list shows; the value is stored
          for (const opt of rule.enum) input.append(el("option", { value: String(opt), text: labels[opt] || String(opt) }));
        } else if (typeof def === "boolean") {
          const sw = switchInput(false, { id });
          input = sw.button; control = sw.node;
        } else if (typeof def === "number") {
          const isInt = (meta.types || {})[full] === "integer";
          input = el("input", { id, type: "number", step: isInt ? "1" : "any", min: rule.min, max: rule.max });
        } else if (Array.isArray(def)) {
          input = el("input", { id, type: "text", placeholder: "JSON array" });
        } else {
          input = el("input", { id, type: rule.secret ? "password" : "text", maxlength: rule.maxLength,
            autocomplete: rule.secret ? "new-password" : "off" });
        }
        input.dataset.path = full;
        input.dataset.kind = input.dataset.kind || (Array.isArray(def) ? "array" : typeof def);
        if (info) input.setAttribute("aria-describedby", info.id);
        // the info icon outside the <label>: a click on it would move the focus into the input (and hide the tip)
        const field = el("div", { class: "field" + ((own && own.wide) || rule.wide ? " field-wide" : "") },
          el("div", { class: "field-label" }, el("label", { for: id, text: label }), info), control || input);
        container.append(field);
      }
    }
    const getAt = (obj, path) => path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);
    function setAt(obj, path, value) {
      const parts = path.split("."); let o = obj;
      for (const p of parts.slice(0, -1)) { if (typeof o[p] !== "object" || o[p] === null) o[p] = {}; o = o[p]; }
      o[parts[parts.length - 1]] = value;
    }
    const inputs = () => document.querySelectorAll("#settings-fields [data-path]");
    function fillForm(values) {
      for (const input of inputs()) {
        const v = getAt(values, input.dataset.path);
        if (input.setValue) input.setValue(input.dataset.kind === "boolean" ? !!v : v);
        else if (input.dataset.kind === "array") input.value = JSON.stringify(v ?? []);
        else input.value = v ?? "";
        if (input.syncColor) input.syncColor();
        input.closest(".field").classList.remove("invalid");
      }
    }
    function readForm() {
      const result = JSON.parse(JSON.stringify(loaded)); // keeps unknown and hidden keys
      for (const input of inputs()) {
        let v;
        if (input.getValue) v = input.getValue();
        else if (input.dataset.kind === "number") v = input.value === "" ? NaN : Number(input.value);
        else if (input.dataset.kind === "array") { try { v = JSON.parse(input.value || "[]"); } catch (e) { v = input.value; } }
        else v = input.value;
        setAt(result, input.dataset.path, v);
      }
      return result;
    }
    function showErrors(errors) {
      const list = $("settings-errors");
      list.replaceChildren(...(errors || []).map((m) => el("li", { text: m })));
      list.hidden = !errors || !errors.length;
      for (const input of inputs()) {
        const bad = (errors || []).some((m) => m.startsWith(input.dataset.path + ":") || m.startsWith(input.dataset.path + "["));
        input.closest(".field").classList.toggle("invalid", bad);
      }
    }
    async function load() {
      try {
        if (!meta) {
          meta = await api("GET", "/settings/meta");
          $("settings-fields").replaceChildren();
          buildFields($("settings-fields"), meta.defaults, "");
          if (opts.afterBuild) opts.afterBuild($("settings-fields"), meta);   // the app's own parts of the form
        }
        loaded = await api("GET", "/settings");
        fillForm(loaded);
        applyStyle(loaded.style, true);
        showErrors([]);
        if (opts.onLoaded) await opts.onLoaded(loaded);
      } catch (e) {
        meta = null;
        $("settings-fields").replaceChildren(el("p", { class: "error", text: "Cannot load settings: " + e.message }));
      }
    }
    async function save(ev) {
      ev.preventDefault();
      if (!loaded) return;
      $("save-state").textContent = "Saving…";
      try {
        if (opts.beforeSave) await opts.beforeSave(readForm());   // the app's own parts first; throws -> not saved
        loaded = await api("PUT", "/settings", readForm());
        fillForm(loaded);
        applyStyle(loaded.style);
        showErrors([]);
        $("save-state").textContent = "Saved " + new Date().toLocaleTimeString();
        if (opts.onSaved) opts.onSaved(loaded);
        close();                                         // saved: done here (with errors the drawer stays open)
      } catch (e) {
        showErrors((e.data && e.data.errors) || [e.message]);
        $("save-state").textContent = "Not saved";
      }
    }
    async function resetDefaults() {
      const ok = await confirmDialog({ title: "Reset to defaults?", ok: "Reset", danger: true,
        text: opts.resetQuestion || "All settings get their default values. This is saved right away." });
      if (!ok) return;
      try {
        loaded = await api("POST", "/settings/reset");
        fillForm(loaded); applyStyle(loaded.style); showErrors([]);
        $("save-state").textContent = "Defaults restored";
        if (opts.onSaved) opts.onSaved(loaded);
      } catch (e) { showErrors([e.message]); }
    }
    const isOpen = () => drawer.classList.contains("open");
    function open() {
      if (!can("configure")) return;   // the API answers 403 anyway
      drawer.classList.add("open");
      drawer.removeAttribute("inert");
      drawer.setAttribute("aria-hidden", "false");
      $("drawer-backdrop").hidden = false;
      $("btn-settings").setAttribute("aria-expanded", "true");
      $("save-state").textContent = "";
      load();
      $("btn-close-settings").focus({ preventScroll: true });
    }
    function close() {
      if (!isOpen()) return;
      if (loaded) applyStyle(loaded.style, true);      // drop an unsaved color preview
      drawer.classList.remove("open");
      drawer.setAttribute("inert", "");
      drawer.setAttribute("aria-hidden", "true");
      $("drawer-backdrop").hidden = true;
      $("btn-settings").setAttribute("aria-expanded", "false");
      $("btn-settings").focus({ preventScroll: true });
    }
    // one handler per element (onclick/onsubmit): gotchas #35
    $("settings-form").onsubmit = save;
    $("btn-revert").onclick = () => {
      if (loaded) { fillForm(loaded); applyStyle(loaded.style, true); }
      if (opts.onRevert) opts.onRevert();
      showErrors([]); $("save-state").textContent = "";
    };
    $("btn-defaults").onclick = resetDefaults;
    $("btn-settings").onclick = () => (isOpen() ? close() : open());
    $("btn-close-settings").onclick = close;
    $("drawer-backdrop").onclick = close;
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && isOpen() && !document.querySelector("dialog[open]")) close();
    });
    settings = { open, close, isOpen, reload: load, preview, readForm: () => (loaded ? readForm() : null),
      fill: (values) => fillForm(values), get meta() { return meta; }, get loaded() { return loaded; } };
    return settings;
  }

  // ---- About (help menu): name, version, author, license, libraries, AI note - GET /status "about" (config.APP_*) --
  let aboutDlg = null;
  async function showAbout() {
    const s = lastStatus || await refreshStatus() || {};
    const a = s.about || {};
    if (!aboutDlg) {
      aboutDlg = el("dialog", { id: "about-dialog", class: "dialog", "aria-labelledby": "about-title" },
        el("div", { class: "dialog-body" },
          el("div", { class: "card-head dialog-head" }, el("h2", { id: "about-title", text: "About" }),
            el("button", { type: "button", id: "about-close", class: "tool tool-bare", title: "Close", "aria-label": "Close" },
              icon("close"))),
          el("dl", { class: "kv", id: "about-list" }),
          el("p", { class: "about-ai", id: "about-ai" })));
      document.body.append(aboutDlg);
      $("about-close").onclick = () => aboutDlg.close();
      aboutDlg.addEventListener("click", (ev) => { if (ev.target === aboutDlg) aboutDlg.close(); });   // backdrop
      // Esc closes it here, before a page's own key handler (e.g. a map's) can cancel the key
      aboutDlg.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); aboutDlg.close(); } });
    }
    const author = a.url ? el("a", { href: a.url, target: "_blank", rel: "noopener noreferrer", text: a.author || a.url })
      : document.createTextNode(a.author || "–");
    const rows = [["App", s.title || document.title], ["Version", s.version || "–"], ["Author", author],
      ["License", a.license === "MIT" ? "MIT License" : a.license || "–"]];
    // an app's libraries with their versions (GET /status "libraries": {name: version}), e.g. an image decoder
    const libs = Object.entries(s.libraries || {}).map(([k, v]) => k + " " + v).join(", ");
    if (libs) rows.push(["Libraries", libs]);
    $("about-list").replaceChildren(...rows.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", {}, v)]));
    $("about-ai").replaceChildren(icon("info"), el("span", { text: a.ai || "" }));
    $("about-ai").hidden = !a.ai;
    aboutDlg.showModal();
  }

  // ---- charts: uPlot (www/vendor/, MIT, listed in fossinfo) - from the System Analyzer (2026-12-09) ----------------
  // Kit.chart(node, opts) -> chart. node: an empty <div> (id or element) in a card; its parent gets the large-view
  // button at the top right (with expand: false none). chart.set(data, events) draws; chart.destroy(). data: uPlot's
  // columns [[t in epoch seconds...], [y of series 1...], ...], null = a gap. opts:
  //   series   [{label, color, width, dash}] - color: a kit variable ("--accent") or #hex; missing: PALETTE in order
  //   unit     "MB", "%", "mm" (legend values); fmt: v -> text (axis + legend; default: 3 significant digits)
  //   height   px (200); fromZero: the y axis starts at 0 (default true; false: around the data)
  //   yRange   (min, max) => [lo, hi]: the app's own value axis (a fixed range, its own padding); min/max of the data
  //   range    () => [from, to]: a fixed x range in epoch s (default: the data's)
  //   xAxis, yAxis   extra uPlot axis options (values, label, size, space, labelSize), e.g. the app's own time labels
  //   time     false: x is not time (a position, an angle): number axis, no Start / Pause; xLabel, xUnit for the legend
  //   onZoom   (from, to) => ...: a drag over the chart (the app sets its range and gives the chart its data; a
  //            paused chart then follows; a range without data keeps Reset zoom next to the "no data" text),
  //            (null, null) = Reset zoom or Start; default:
  //            the chart zooms itself (and pauses); Reset zoom or a double click goes back; event "kit:zoom" on node,
  //            detail [from, to] or null
  // Buttons at the chart's top right (user's notes 2026-12-09): Start | Pause for a time chart - paused, chart.set()
  // keeps the newest data but the picture holds still; Start shows the newest again (and ends a zoom) - and Reset zoom
  // (grayed while not zoomed). chart.play(), chart.pause(), chart.paused; event "kit:pause" on node, detail true/false.
  //   sync     "key": charts with the same key show the cursor together; empty: the text without data
  //   title    the large view's title (default: the card's <h2>), subtitle under it - texts or functions that give
  //            them; expand: false = no large view
  // chart.zoomTo([from, to]) zooms like a drag (an app's own zoom buttons); chart.xRange() = the x range shown;
  // chart.setZoomed(true) after an onZoom zoom the app did elsewhere (Reset zoom then works here too); chart.redraw()
  // = the same data again, e.g. after the app changed range or yRange
  // events (optional): [{time, label, text, color}] - a line with a triangle on top, a box under the mouse (label,
  // time, text; at most 4, then "+ N more"), a legend row "Events:" with each label once ("×3" when it is there
  // more than once). Light/dark and new page colors: rebuilt by itself.
  const PALETTE = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"];  // color-vision checked
  let uplotLoad = null;
  function loadUPlot() {
    if (window.uPlot) return Promise.resolve();
    if (!uplotLoad) {
      uplotLoad = new Promise((resolve, reject) => {
        const first = document.querySelector('link[rel="stylesheet"]');   // before kit.css: kit.css wins over it
        document.head.insertBefore(el("link", { rel: "stylesheet", href: PREFIX + "/vendor/uPlot.min.css" }), first);
        const js = el("script", { src: PREFIX + "/vendor/uPlot.iife.min.js" });
        js.onload = () => resolve();
        js.onerror = () => { uplotLoad = null; reject(new Error("vendor/uPlot.iife.min.js not found")); };
        document.head.append(js);
      });
    }
    return uplotLoad;
  }
  const charts = new Set();
  const fmtValue = (v) => { const a = Math.abs(v); return a >= 100 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : a >= 1 ? v.toFixed(2) : String(Number(v.toPrecision(3))); };
  const colorOf = (c) => (c && c.startsWith("--") ? cssColor(c) : c);
  // axis labels: times in 24 h like Kit.fmtTime (seconds only when the ticks are closer than a minute, the date when
  // they are days apart); numbers with as many decimals as the tick spacing needs
  function timeTicks(u, vals, axis, space, incr) {
    return vals.map((v) => {
      const d = new Date(v * 1000);
      if (incr >= 86400) return d.toLocaleDateString(undefined, { month: "2-digit", day: "2-digit" });   // as fmtTime
      return two(d.getHours()) + ":" + two(d.getMinutes()) + (incr < 60 ? ":" + two(d.getSeconds()) : "");
    });
  }
  function numTicks(u, vals, axis, space, incr) {
    const dec = Math.max(0, Math.min(6, -Math.floor(Math.log10(incr || 1) + 1e-9)));
    return vals.map((v) => (v === null ? "" : v.toFixed(dec)));
  }
  function chart(node, opts) {
    if (typeof node === "string") node = $(node);
    opts = opts || {};
    const self = { node, opts, u: null, big: null, data: null, events: [], zoom: null, paused: false, latest: null,
      held: null, appZoomed: false };
    const timeBased = opts.time !== false;
    node.classList.add("chart");
    const fmt = opts.fmt || fmtValue;
    const ink = () => ({ muted: cssColor("--muted"), line: cssColor("--line"), accent: cssColor("--accent") });
    const strokes = () => (opts.series || []).map((s, i) => colorOf(s.color) || PALETTE[i % PALETTE.length]);
    function drawEvents(u) {
      const evs = self.events;
      if (!evs.length) return;
      const ctx = u.ctx, { left, top, width, height } = u.bbox, dpr = devicePixelRatio || 1;
      ctx.save();
      ctx.setLineDash([]);   // not the dash of the series drawn last
      for (const e of evs) {
        const x = Math.round(u.valToPos(e.time, "x", true));
        if (x < left || x > left + width) continue;
        ctx.lineWidth = (u._hot && u._hot.has(e) ? 3 : 1) * dpr;          // the line(s) under the mouse: thicker
        ctx.strokeStyle = ctx.fillStyle = colorOf(e.color) || cssColor("--muted");
        ctx.beginPath(); ctx.moveTo(x + 0.5, top); ctx.lineTo(x + 0.5, top + height); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(x - 4 * dpr, top); ctx.lineTo(x + 4 * dpr, top); ctx.lineTo(x, top + 6 * dpr); ctx.fill();
      }
      ctx.restore();
    }
    const mark = (e) => {
      const m = el("span", { class: "ev-mark", "aria-hidden": "true" });
      m.append(svg("svg", { viewBox: "0 0 10 14", width: 10, height: 14 }));
      m.firstChild.append(svg("path", { d: "M1 0h8L5 6z", fill: "currentColor" }),
        svg("path", { d: "M5 2v12", stroke: "currentColor", "stroke-width": 1.5 }));
      m.style.color = colorOf(e.color) || cssColor("--muted");
      return m;
    };
    function eventLegend(u) {
      let row = u._evLegend;
      if (!row) { row = u._evLegend = el("div", { class: "ev-legend" }); u.root.append(row); }
      const seen = new Map();   // label -> [first event, count]
      for (const e of self.events) { const k = seen.get(e.label); if (k) k[1]++; else seen.set(e.label, [e, 1]); }
      row.hidden = !seen.size;
      row.replaceChildren(el("span", { text: "Events:" }), ...[...seen.values()].map(([e, n]) =>
        el("span", { class: "ev-key" }, mark(e), el("span", { text: (e.label || "") + (n > 1 ? " ×" + n : "") }))));
    }
    function hoverEvents(u) {   // the mouse within 5 px of an event line: a box says what happened
      const x0 = u.cursor.left;
      const near = u._over && x0 >= 0 ? self.events.filter((e) => Math.abs(u.valToPos(e.time, "x") - x0) <= 5) : [];
      let tip = u._tip;
      if (!tip) { tip = u._tip = el("div", { class: "ev-tip", role: "tooltip", hidden: true }); u.over.append(tip); }
      const key = near.map((e) => e.time + (e.label || "")).join("|");
      if (key !== u._tipKey) {
        u._tipKey = key;
        u._hot = new Set(near);
        requestAnimationFrame(() => { if (u.root.isConnected) u.redraw(false, false); });
        const items = near.slice(0, 4).map((e) => el("div", {},
          el("div", { class: "ev-tip-head" }, mark(e), el("strong", { text: e.label || "" }), el("span", { class: "muted", text: fmtTime(e.time) })),
          e.text ? el("div", { text: e.text }) : null));
        if (near.length > 4) items.push(el("div", { class: "muted", text: "+ " + (near.length - 4) + " more" }));
        tip.replaceChildren(...items);   // (the DOM's replaceChildren writes a null as the text "null")
      }
      tip.hidden = !near.length;
      if (!near.length) return;
      const x = u.valToPos(near[0].time, "x"), w = u.over.clientWidth, h = u.over.clientHeight;
      tip.style.left = (x + 12 + tip.offsetWidth <= w ? x + 12 : Math.max(0, x - 12 - tip.offsetWidth)) + "px";
      tip.style.top = Math.max(0, Math.min(h - tip.offsetHeight, u.cursor.top - tip.offsetHeight / 2)) + "px";
    }
    function options(width, height) {
      const c = ink(), st = strokes();
      const xText = (v) => (v === null || v === undefined ? "–" : timeBased ? fmtTime(v)
        : fmt(v) + (opts.xUnit ? " " + opts.xUnit : ""));
      return {
        width, height,
        padding: [34, null, null, null],   // a band at the top for the chart's buttons (chart-toolbar)
        cursor: { sync: opts.sync ? { key: opts.sync } : undefined, drag: { x: true, y: false, setScale: false },
          points: { size: 6 }, bind: { dblclick: () => () => null } },
        scales: {
          x: { time: timeBased, range: (u, min, max) => self.zoom || (self.paused && self.held) ||
            (opts.range ? opts.range() : min === max ? [min - 1, max + 1] : [min, max]) },
          y: { range: (u, min, max) => {
            if (opts.yRange) return opts.yRange(min, max);
            if (min === null || max === null) return [0, 1];
            if (opts.fromZero === false) { const pad = (max - min) * 0.1 || Math.abs(max) * 0.05 || 1; return [min - pad, max + pad]; }
            return [Math.min(0, min), max > 0 ? max * 1.08 : 1];
          } },
        },
        axes: [
          Object.assign({ stroke: c.muted, grid: { stroke: c.line, width: 1 }, ticks: { stroke: c.line, width: 1 },
            values: timeBased ? timeTicks : numTicks }, opts.xAxis),
          Object.assign({ stroke: c.muted, grid: { stroke: c.line, width: 1 }, ticks: { show: false }, size: 52,
            values: opts.fmt ? (u, vals) => vals.map((v) => (v === null ? "" : opts.fmt(v))) : numTicks }, opts.yAxis),
        ],
        series: [{ label: timeBased ? "Time" : opts.xLabel || "x", value: (u, v) => xText(v) }].concat((opts.series || []).map((s, i) => ({
          label: s.label, stroke: st[i], width: s.width || 2, dash: s.dash, points: { show: false }, spanGaps: false,
          value: (u, v) => (v === null || v === undefined ? "–" : fmt(v) + (opts.unit ? " " + opts.unit : "")),
        }))),
        legend: { live: true, markers: { width: 0, fill: (u, i) => st[i - 1] } },   // a solid circle (kit.css)
        hooks: {
          setSelect: [(u) => {
            if (u.select.width <= 4) return;
            const a = u.posToVal(u.select.left, "x"), b = u.posToVal(u.select.left + u.select.width, "x");
            u.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false);
            if (opts.onZoom) {   // the app shows the range with its data: a paused chart follows it
              if (self.paused) { self.paused = false; self.held = null; node.dispatchEvent(new CustomEvent("kit:pause", { detail: false })); }
              self.appZoomed = true; syncTools(); opts.onZoom(a, b); return;
            }
            if (timeBased && !self.paused) pauseNow();   // the zoomed picture holds still
            setZoom([a, b]);
          }],
          draw: [drawEvents],
          setCursor: [hoverEvents],
        },
      };
    }
    function make(target, width, height) {
      const u = new window.uPlot(options(width, height), self.data, target);
      u.over.addEventListener("mouseenter", () => { u._over = true; });
      u.over.addEventListener("mouseleave", () => { u._over = false; hoverEvents(u); });
      u.over.addEventListener("dblclick", () => self.resetZoom());
      eventLegend(u);
      toolbar(u);
      return u;
    }
    // the chart's own buttons, at its top right above the plot (one set per plot: the card's and the large view's)
    const btn = (act, ic, title, onclick) => el("button", { type: "button", class: "btn btn-small btn-square" +
      (act === "reset" ? "" : " btn-seg"), "data-act": act, title, "aria-label": title, onclick }, ic);
    function toolbar(u) {
      const bar = el("div", { class: "chart-toolbar", role: "toolbar", "aria-label": "Chart" });
      if (timeBased) {
        bar.append(el("div", { class: "seg" },
          btn("start", icon("run", "ic-fill"), "Start: show the newest values", () => self.play()),
          btn("pause", icon("pause", "ic-fill"), "Pause: hold the picture (the values keep coming)", () => self.pause())));
      }
      bar.append(btn("reset", icon("zoom-out"), "Reset zoom", () => self.resetZoom()));
      (u.root.querySelector(".u-wrap") || u.root).append(bar);
      u._bar = bar;
      syncBar(bar);   // self.u / self.big.u are set after make() returns
    }
    function syncBar(bar) {
      for (const b of bar.querySelectorAll("[data-act]")) {
        if (b.dataset.act === "start") b.setAttribute("aria-pressed", String(!self.paused));
        else if (b.dataset.act === "pause") b.setAttribute("aria-pressed", String(self.paused));
        else b.disabled = !(self.zoom || self.appZoomed);
      }
    }
    function syncTools() {
      for (const u of [self.u, self.big && self.big.u]) if (u && u._bar) syncBar(u._bar);
      if (!self.u && window.uPlot && !!(self.zoom || self.appZoomed) !== !!emptyBar) showEmpty();
    }
    // no data: a line of text; zoomed into a range without data (an app's drag zoom), Reset zoom stays at the top right
    let emptyBar = null;
    function showEmpty() {
      const p = el("p", { class: "chart-empty", text: opts.empty || "No data yet." });
      emptyBar = self.zoom || self.appZoomed ? el("div", { class: "chart-toolbar", role: "toolbar", "aria-label": "Chart" },
        btn("reset", icon("zoom-out"), "Reset zoom", () => self.resetZoom())) : null;
      node.replaceChildren(emptyBar ? el("div", { class: "chart-empty-box" }, p, emptyBar) : p);
    }
    function pauseNow() {
      const x = self.u && self.u.scales.x;
      self.held = x && x.min !== null && x.min !== undefined ? [x.min, x.max] : null;   // the range as it was shown
      self.paused = true;
      syncTools();
      node.dispatchEvent(new CustomEvent("kit:pause", { detail: true }));
    }
    const hasData = () => self.data && self.data[0] && self.data[0].length > 0;
    function setZoom(range) {
      self.zoom = range;
      if (self.u) redrawAll();
      syncTools();
      node.dispatchEvent(new CustomEvent("kit:zoom", { detail: range }));
    }
    function redrawAll() { for (const u of [self.u, self.big && self.big.u]) if (u) { eventLegend(u); u.setData(self.data); } }
    const height = () => opts.height || 200;
    function build() {
      if (!window.uPlot) return;
      if (self.u) { self.u.destroy(); self.u = null; }
      if (!hasData()) {
        showEmpty();
      } else {
        emptyBar = null;
        node.replaceChildren();
        self.u = make(node, Math.max(220, node.clientWidth), height());
      }
      if (self.big) showBig();
      if (expandBtn) expandBtn.hidden = !hasData();
    }
    // the large view: a dialog over the page (Esc, Close or a click beside it close it)
    let expandBtn = null;
    const box = node.parentElement;
    if (opts.expand !== false && box) {
      expandBtn = el("button", { type: "button", class: "tool chart-expand", title: "Large view", hidden: true },
        icon("expand"));
      box.classList.add("chart-box");
      box.append(expandBtn);
      expandBtn.onclick = () => openBig();
    }
    const titleOf = () => {
      if (opts.title) return typeof opts.title === "function" ? opts.title() : opts.title;
      const card = node.closest(".card"), h = card && card.querySelector("h2");
      return h ? h.textContent.trim() : "Chart";
    };
    if (expandBtn) expandBtn.setAttribute("aria-label", "Large view: " + titleOf());
    function openBig() {
      const d = bigDialog();
      $("chart-view-title").textContent = titleOf();
      const sub = (typeof opts.subtitle === "function" ? opts.subtitle() : opts.subtitle) || "";
      $("chart-view-sub").textContent = sub;
      $("chart-view-sub").hidden = !sub;
      self.big = { u: null };
      d._chart = self;
      d.showModal();
      showBig();
    }
    function showBig() {
      const plot = $("chart-view-plot");
      if (self.big.u) self.big.u.destroy();
      plot.replaceChildren();
      self.big.u = hasData() ? make(plot, Math.max(320, plot.clientWidth), bigHeight()) : null;
    }
    self.closeBig = () => { if (self.big && self.big.u) self.big.u.destroy(); self.big = null; };
    self.resizeBig = () => { if (self.big && self.big.u) self.big.u.setSize({ width: $("chart-view-plot").clientWidth, height: bigHeight() }); };
    let lastWidth = 0;
    const ro = window.ResizeObserver ? new ResizeObserver(() => {
      const w = node.clientWidth;
      if (self.u && w > 0 && w !== lastWidth) { lastWidth = w; self.u.setSize({ width: Math.max(220, w), height: height() }); }
    }) : null;
    if (ro) ro.observe(node);
    self.set = (data, events) => {
      self.latest = { data, events: events !== undefined ? events || [] : self.latest ? self.latest.events : self.events };
      if (self.paused && hasData()) return;   // paused: the picture holds still, the newest data wait for Start
      show();
    };
    function show() {
      const had = hasData();
      self.data = self.latest.data;
      self.events = self.latest.events;
      if (!window.uPlot) return;
      if (had && hasData() && self.u) redrawAll(); else build();
    }
    self.pause = () => { if (timeBased && !self.paused) pauseNow(); };
    self.play = () => {
      const wasZoomed = self.zoom || self.appZoomed;
      self.paused = false;
      self.held = null;
      self.zoom = null;
      if (self.appZoomed) { self.appZoomed = false; opts.onZoom(null, null); }
      if (self.latest) show(); else if (self.u) redrawAll();
      syncTools();
      node.dispatchEvent(new CustomEvent("kit:pause", { detail: false }));
      if (wasZoomed) node.dispatchEvent(new CustomEvent("kit:zoom", { detail: null }));
    };
    self.rebuild = build;
    self.destroy = () => {
      charts.delete(self);
      if (ro) ro.disconnect();
      if (self.u) self.u.destroy();
      if (expandBtn) expandBtn.remove();
      node.replaceChildren();
    };
    self.zoomTo = (range) => {   // an app's own zoom buttons: like a drag
      if (!range || !(range[1] > range[0])) return;
      if (timeBased && !self.paused) pauseNow();
      setZoom([range[0], range[1]]);
    };
    self.xRange = () => {
      const x = self.u && self.u.scales.x;
      return x && x.min !== null && x.min !== undefined ? [x.min, x.max] : null;
    };
    self.setZoomed = (on) => { self.appZoomed = !!on; syncTools(); };
    self.redraw = () => { if (self.u) redrawAll(); };
    self.resetZoom = () => {   // stays paused when it was
      if (self.appZoomed) { self.appZoomed = false; syncTools(); opts.onZoom(null, null); return; }
      if (self.zoom) setZoom(null);
    };
    charts.add(self);
    node.replaceChildren(el("p", { class: "chart-empty", text: opts.empty || "No data yet." }));
    self.ready = loadUPlot().then(build, (e) => { node.replaceChildren(el("p", { class: "chart-empty error", text: "Chart: " + e.message })); });
    return self;
  }
  const bigHeight = () => Math.max(260, Math.min(640, Math.round(innerHeight * 0.62)));
  let chartDlg = null;
  function bigDialog() {
    if (chartDlg) return chartDlg;
    chartDlg = el("dialog", { id: "chart-view", class: "dialog chart-dialog", "aria-labelledby": "chart-view-title" },
      el("div", { class: "dialog-body" },
        el("div", { class: "card-head dialog-head" },
          el("div", {}, el("h2", { id: "chart-view-title" }), el("p", { class: "sub", id: "chart-view-sub", hidden: true })),
          el("button", { type: "button", class: "tool tool-bare", id: "chart-view-close", title: "Close", "aria-label": "Close" }, icon("close"))),
        el("div", { id: "chart-view-plot", class: "chart" })));
    document.body.append(chartDlg);
    $("chart-view-close").onclick = () => chartDlg.close();
    // a click beside the dialog closes it; a zoom drag that ends there does not
    chartDlg.addEventListener("pointerdown", (ev) => { chartDlg._downOutside = ev.target === chartDlg; });
    chartDlg.addEventListener("click", (ev) => { if (ev.target === chartDlg && chartDlg._downOutside) chartDlg.close(); });
    chartDlg.addEventListener("close", () => { if (chartDlg._chart) chartDlg._chart.closeBig(); chartDlg._chart = null; $("chart-view-plot").replaceChildren(); });
    window.addEventListener("resize", () => { if (chartDlg.open && chartDlg._chart) chartDlg._chart.resizeBig(); });
    return chartDlg;
  }
  // light/dark or new page colors: a chart is drawn on a canvas - build it again in the new colors
  function rebuildCharts() { for (const c of charts) c.rebuild(); }
  document.addEventListener("kit:theme", rebuildCharts);
  document.addEventListener("kit:style", rebuildCharts);

  // ---- "Are you sure?" (from Simple HMI's recipes, 2026-12-09): a kit dialog, not the browser's confirm() -----------
  // Kit.confirm({title, text, items, ok, cancel, danger}) or Kit.confirm("text") -> Promise: true = OK; Cancel, Esc and
  // a click beside it = false. items: what it affects (a list under the text); ok: the button's text ("Delete");
  // danger: the OK button red, and Cancel has the focus (Enter does nothing harmful).
  let confirmDlg = null, confirmDone = null;
  function confirmDialog(opts) {
    if (typeof opts === "string") opts = { text: opts };
    opts = opts || {};
    if (!confirmDlg) {
      confirmDlg = el("dialog", { id: "confirm-dialog", class: "dialog confirm-dialog", "aria-labelledby": "confirm-title",
        "aria-describedby": "confirm-text" },
      el("form", { method: "dialog", class: "dialog-body" },
        el("div", { class: "card-head dialog-head" }, el("h2", { id: "confirm-title" })),
        el("p", { id: "confirm-text" }),
        el("ul", { id: "confirm-list", class: "confirm-list" }),
        el("div", { class: "actions" },
          el("button", { type: "submit", value: "ok", id: "confirm-ok", class: "btn btn-primary" }),
          el("button", { type: "submit", value: "cancel", id: "confirm-cancel", class: "btn" }))));
      document.body.append(confirmDlg);
      confirmDlg.addEventListener("click", (ev) => { if (ev.target === confirmDlg) confirmDlg.close("cancel"); });   // backdrop
      confirmDlg.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); confirmDlg.close("cancel"); }
      });
      confirmDlg.addEventListener("close", () => {
        const done = confirmDone;
        confirmDone = null;
        if (done) done(confirmDlg.returnValue === "ok");
      });
    }
    if (confirmDone) { const old = confirmDone; confirmDone = null; old(false); }   // a question still open: "no"
    $("confirm-title").textContent = opts.title || "Are you sure?";
    $("confirm-text").textContent = opts.text || "";
    $("confirm-text").hidden = !opts.text;
    const items = opts.items || [];
    $("confirm-list").replaceChildren(...items.map((t) => el("li", { text: t })));
    $("confirm-list").hidden = !items.length;
    $("confirm-ok").textContent = opts.ok || "OK";
    $("confirm-ok").className = "btn btn-primary" + (opts.danger ? " btn-danger" : "");
    $("confirm-cancel").textContent = opts.cancel || "Cancel";
    confirmDlg.returnValue = "";
    if (!confirmDlg.open) confirmDlg.showModal();
    (opts.danger ? $("confirm-cancel") : $("confirm-ok")).focus();
    return new Promise((resolve) => { confirmDone = resolve; });
  }

  // ---- help menu and tutorial ----------------------------------------------------------------------
  // The help button in the top bar opens a menu: the app's page (link in index.html) and the tutorial - a card
  // at the bottom of the window that steps through the controls of the page; the control of each step blinks
  // (a ring laid over it, position: fixed, so nothing clips it; it stays under the card). The card moves to the
  // top only when it would hide the control completely. Everything stays usable while the card is open; "Show
  // me" does the step's action. Steps:
  //   {title, text: string | () => string, target: () => element | element[] | null, page: "id" (Kit.setupTabs: the
  //    tab to show first), when: () => bool (step shown?), act: () => void ("Show me"), canAct: () => bool (button shown?),
  //    shows: () => element (what "Show me" opened: the ring moves there)}
  // After "Show me" the ring rings what it opened: shows(), else a settings drawer or dialog that opened with it (the
  // control of the step is often under it, e.g. the settings button under the drawer); back on the control once that
  // closes or the step changes.
  // Markup (index.html): .menu-wrap with #btn-help and #help-menu (role=menu) holding #btn-tutorial.
  // A tour can continue on another page of the app: open it with ?tour=1 and check .handedOver there.
  function setupHelp(steps) {
    const helpBtn = $("btn-help"), helpMenu = $("help-menu");
    function setHelpMenu(open) {
      helpMenu.hidden = !open;
      helpBtn.setAttribute("aria-expanded", String(open));
      if (open) helpMenu.querySelector("[role=menuitem]").focus();
    }
    helpBtn.onclick = () => setHelpMenu(helpMenu.hidden);
    helpMenu.addEventListener("click", () => setHelpMenu(false));     // an item was chosen
    helpMenu.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") { ev.stopPropagation(); setHelpMenu(false); helpBtn.focus(); return; }
      if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
      ev.preventDefault();
      const items = [...helpMenu.querySelectorAll("[role=menuitem]")];
      const i = items.indexOf(document.activeElement);
      items[(i + (ev.key === "ArrowDown" ? 1 : items.length - 1)) % items.length].focus();
    });
    document.addEventListener("pointerdown", (ev) => {
      if (!helpMenu.hidden && !ev.target.closest(".menu-wrap")) setHelpMenu(false);
    });

    const navBtn = (id, cls, label, ...kids) => el("button", { type: "button", id, class: cls, title: label, "aria-label": label }, ...kids);
    const prev = navBtn("tour-prev", "btn btn-arrow", "Previous step", icon("left"));
    const next = navBtn("tour-next", "btn btn-primary btn-arrow", "Next step", icon("right"), el("span", { class: "tour-done", text: "Done" }));
    const close = navBtn("tour-close", "tool tool-bare", "End the tutorial", icon("close"));
    const tryBtn = el("button", { type: "button", id: "tour-try", class: "btn btn-small", hidden: true, text: "Show me" });
    const card = el("div", { id: "tour", class: "tour", role: "dialog", "aria-labelledby": "tour-title",
      "aria-describedby": "tour-text", hidden: true },
    el("div", { class: "tour-head" }, el("span", { id: "tour-count", class: "muted" }), close),
    el("h3", { id: "tour-title" }), el("p", { id: "tour-text", "aria-live": "polite" }),
    el("div", { class: "tour-nav" }, prev, next, el("span", { class: "spacer" }), tryBtn));
    const ring = el("div", { id: "tour-ring", class: "tour-ring", hidden: true, "aria-hidden": "true" });
    document.body.append(card, ring);

    let tour = null;   // {i, step, acted}: acted = what was open before "Show me" (Set of elements) or null
    const OPENED = ".drawer.open, dialog[open]";
    const shown = () => steps.filter((st) => !st.when || st.when());
    function render() {
      const list = shown();
      tour.i = Math.max(0, Math.min(tour.i, list.length - 1));
      const st = tour.step = list[tour.i];
      tour.acted = null;
      if (st.page && tabs) tabs.show(st.page);
      $("tour-count").textContent = "Step " + (tour.i + 1) + " of " + list.length;
      $("tour-title").textContent = st.title;
      $("tour-text").textContent = typeof st.text === "function" ? st.text() : st.text;
      prev.disabled = tour.i === 0;
      const last = tour.i === list.length - 1;
      card.classList.toggle("last", last);
      next.setAttribute("aria-label", last ? "End the tutorial" : "Next step");
      next.title = last ? "End the tutorial" : "Next step";
      tryBtn.hidden = !st.act || (st.canAct && !st.canAct());
      ring.classList.remove("blink");
      void ring.offsetWidth;                  // restart the blinking
      ring.classList.add("blink");
      place();
    }
    // every frame while open: the ring follows its control (data updated, page scrolled)
    function ringed() {
      const st = tour.step;
      if (tour.acted) {
        const s = st.shows ? st.shows() : null;
        if (s && s.getClientRects().length) return s;
        const opened = [...document.querySelectorAll(OPENED)].filter((e) => !tour.acted.has(e));
        if (opened.length) return opened[opened.length - 1];
      }
      return st.target ? st.target() : null;
    }
    function place() {
      if (!tour) return;
      const t = ringed();
      const els = (Array.isArray(t) ? t : [t]).filter((e) => e && e.getClientRects().length);
      if (!els.length) { ring.hidden = true; card.classList.remove("at-top"); return; }
      const rs = els.map((e) => e.getBoundingClientRect());
      const x0 = Math.max(2, Math.min(...rs.map((r) => r.left)) - 4), y0 = Math.max(2, Math.min(...rs.map((r) => r.top)) - 4);
      const x1 = Math.min(innerWidth - 2, Math.max(...rs.map((r) => r.right)) + 4);
      const y1 = Math.min(innerHeight - 2, Math.max(...rs.map((r) => r.bottom)) + 4);
      Object.assign(ring.style, { left: x0 + "px", top: y0 + "px", width: (x1 - x0) + "px", height: (y1 - y0) + "px" });
      ring.hidden = false;
      const cw = card.offsetWidth, ch = card.offsetHeight;
      const cx0 = (innerWidth - cw) / 2, cy1 = innerHeight - 8, cy0 = cy1 - ch - 8;
      const hides = x0 >= cx0 && x1 <= cx0 + cw && y0 >= cy0 && y1 <= cy1;
      card.classList.toggle("at-top", hides);
    }
    function loop() { if (tour) { place(); requestAnimationFrame(loop); } }
    function start() {
      const running = !!tour;
      tour = { i: 0, step: null };
      card.hidden = false;
      render();
      if (!running) requestAnimationFrame(loop);
      next.focus();
    }
    function end() {
      tour = null;
      card.hidden = true;
      ring.hidden = true;
    }
    function step(delta) {
      if (tour.i + delta >= shown().length) { end(); return; }
      tour.i = Math.max(0, tour.i + delta);
      render();
    }
    prev.onclick = () => step(-1);
    next.onclick = () => step(1);
    close.onclick = end;
    tryBtn.onclick = () => {
      if (!tour || !tour.step.act) return;
      const before = new Set(document.querySelectorAll(OPENED));
      tour.step.act();
      if (tour) tour.acted = before;
    };
    $("btn-tutorial").onclick = start;
    if ($("btn-about")) $("btn-about").onclick = showAbout;
    // ← → step, Escape ends - not while typing or in a dialog/the settings drawer
    document.addEventListener("keydown", (ev) => {
      if (!tour || !["ArrowLeft", "ArrowRight", "Escape"].includes(ev.key) || ev.altKey || ev.ctrlKey || ev.metaKey) return;
      if (ev.target.closest("input, textarea, select, [role=tree], dialog, .drawer")) return;
      if (ev.key === "Escape" && document.querySelector("dialog[open], .drawer.open")) return;
      ev.preventDefault();
      if (ev.key === "Escape") end(); else step(ev.key === "ArrowRight" ? 1 : -1);
    });
    const url = new URL(location.href);
    const handedOver = url.searchParams.get("tour") === "1";
    if (handedOver) {
      url.searchParams.delete("tour");
      history.replaceState(null, "", url.pathname + url.search + url.hash);
    }
    return { start, end, refresh: () => { if (tour) render(); }, handedOver };
  }

  // ---- sortable tables (from the System Analyzer, 2026-11-11; in the kit since 2026-11-25) ----------------------
  function sortRows(rows, sort, tie, value) {
    if (!sort.key) return rows;
    const val = value ? (r) => value(r, sort.key) : (r) => r[sort.key];
    return rows.slice().sort((x, y) => {
      const a = val(x), b = val(y);
      if (a === b) return tie ? tie(x, y) : 0;
      if (a === null || a === undefined || a === "") return 1;
      if (b === null || b === undefined || b === "") return -1;
      const na = typeof a === "number", nb = typeof b === "number";
      if (na !== nb) return na ? -1 : 1;       // a column with numbers and texts: the numbers first, either way
      const cmp = na ? a - b : String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
      return (cmp || (tie ? tie(x, y) : 0)) * (cmp ? sort.dir : 1);
    });
  }
  function setupSortable(table, sort, render) {
    if (typeof table === "string") table = $(table);
    const heads = [...table.querySelectorAll("th[data-sort]")];
    const show = () => {
      for (const th of heads) {
        const on = th.dataset.sort === sort.key;
        th.classList.toggle("sorted", on);
        th.dataset.dir = on ? (sort.dir > 0 ? "up" : "down") : "";
        th.setAttribute("aria-sort", on ? (sort.dir > 0 ? "ascending" : "descending") : "none");
        th.title = on ? (sort.dir > 0 ? "Sorted low to high (A → Z)" : "Sorted high to low (Z → A)") + " - click to change"
          : "Click to sort";
      }
    };
    for (const th of heads) {
      th.tabIndex = 0;
      const step = () => {
        const first = th.dataset.text !== undefined ? 1 : -1;
        if (sort.key !== th.dataset.sort) { sort.key = th.dataset.sort; sort.dir = first; }
        else if (sort.dir === first) sort.dir = -first;
        else sort.key = null;
        render();
      };
      th.addEventListener("click", step);
      th.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); step(); } });
    }
    show();
    return { rows: (rows, tie, value) => { show(); return sortRows(rows, sort, tie, value); }, show };
  }

  // About works on every page with #btn-about, also one with its own help menu (setupHelp wires it as well)
  if ($("btn-about")) $("btn-about").onclick = showAbout;

  // the session: with a token at once; without one the public status decides (anonymous view or login screen)
  sessionReady = token ? Promise.resolve() : resolveWithoutToken();

  return {
    PREFIX, $, el, svg, icon, showBanner, fmtDuration, fmtTime, fmtBytes, f32, cssColor, humanize, ready, poll, showAbout,
    confirm: confirmDialog, chart, PALETTE,
    api, fetchApi, download, upload, refreshStatus, can, get role() { return role; }, setupSettings, setupTabs, setupHelp,
    applyStyle, setTheme, get theme() { return document.documentElement.dataset.theme; }, switchInput, setupSortable,
    get status() { return lastStatus; },
    get API() { return base(); }, get token() { return token; }, get anonymous() { return mode === "anonymous"; },
    get hasSession() { return hasSession(); }, get offline() { return conn.lost; }, login: () => openLogin({}), logout,
  };
})();
