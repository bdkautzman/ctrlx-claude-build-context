// Search and "New node" for the ctrlX Data Layer page (/automationcore/datalayer).
//
// Loaded by the ctrlX UI on EVERY page of its shell, for every user (manifest uiExtensions.header: a module script and
// one <ctrlx-datalayer-tools-header> in the page header). It runs inside the ctrlX page with the user's token, so:
//   * outside /automationcore/ it does nothing at all, and without a role of this app neither
//   * own Shadow DOM, texts only through textContent, no third-party code
//   * nothing here may throw into the ctrlX page
//
// Placement: into the free space of the page's own toolbar (TOOLBAR). That is an internal element of
// rexroth-automationcore 4.6, not an interface: when an update renames it, or it is too narrow, the same controls open
// in a panel below an icon in the page header instead.
//
// Opening a node works like the toolbar's pen ("Navigate to address"): the script fills in the page's own dialog, kept
// invisible, so the page moves to the node without loading again. If that doesn't work (an update changed the dialog, or
// the toolbar is not there), the page is loaded with ?nodepath= instead (also internal). That only decodes %2F, so an
// address with other special characters goes through the page's stored "last node" - which is what ?nodepath= sets, too.

const APP = "ctrlx-datalayer-tools";
const API = "/" + APP + "/api/v1";
const PAGE = "/automationcore/datalayer";
const BAR = "dl-command-bar", TOOLBAR = BAR + " .filler";
const PEN_DIALOG = "rexroth-path-input-dialog", TREE_TOP = "dl-tree-view mat-tree > mat-nested-tree-node";
const PAGE_STORE = "ctrlx.rexroth-datalayer";
const SCOPES = { "rexroth-device.all.rwx": 3, [APP + ".web.all.rw"]: 3, [APP + ".web.operate.x"]: 2, [APP + ".web.all.r"]: 1 };
const CHECK_MS = 500;
const GRACE_MS = 5000;                     // the page builds its toolbar after its first requests
const PLACE_WIDTH = 250, KEEP_WIDTH = 230; // px of free toolbar space to move in / to stay
const TYPES = ["bool8", "int8", "uint8", "int16", "uint16", "int32", "uint32", "int64", "uint64", "float32", "float64",
  "string", "arbool8", "arint8", "aruint8", "arint16", "aruint16", "arint32", "aruint32", "arint64", "aruint64",
  "arfloat32", "arfloat64", "arstring"];

const CSS = `
:host { font: inherit; color: #000; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
button, input, select { font: inherit; color: inherit; }
:focus-visible { outline: 2px solid #007bc0; outline-offset: 1px; }
.icon { display: flex; align-items: center; justify-content: center; width: 40px; height: 40px; border: 0;
  background: none; cursor: pointer; }
.icon:hover { color: #007bc0; }
svg { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 1.6; }
.bar { display: flex; gap: 8px; align-items: center; width: 100%; }
.search { position: relative; flex: 1 1 auto; min-width: 0; }
.search svg { position: absolute; left: 9px; top: 9px; width: 18px; height: 18px; pointer-events: none; }
.search input { width: 100%; height: 36px; padding: 0 10px 0 34px; border: 1px solid #8a9097; background: #fff; }
.new { flex: none; height: 36px; padding: 0 14px; border: 1px solid #007bc0; background: #fff; color: #007bc0;
  cursor: pointer; white-space: nowrap; }
.new:hover { background: #d1e4ff; }
.list { position: absolute; right: 0; top: 40px; width: max(100%, min(560px, 80vw)); max-height: 60vh; overflow: auto;
  background: #fff; border: 1px solid #c1c7cc; box-shadow: 0 4px 16px rgba(0,0,0,.25); z-index: 1000; }
.panel .list { position: static; width: 100%; box-shadow: none; margin-top: 8px; }
.hit { padding: 7px 12px; cursor: pointer; border-bottom: 1px solid #eff1f2; }
.hit[aria-selected=true] { background: #d1e4ff; }
.hit b { display: block; font-weight: 600; overflow-wrap: anywhere; }
.hit span { font-size: .85em; color: #525960; overflow-wrap: anywhere; }
.info { padding: 8px 12px; font-size: .85em; color: #525960; }
.panel { position: fixed; right: 16px; top: 56px; width: min(560px, calc(100vw - 32px)); padding: 12px; background: #fff;
  border: 1px solid #c1c7cc; box-shadow: 0 4px 16px rgba(0,0,0,.25); z-index: 1000; }
dialog { width: min(520px, calc(100vw - 32px)); padding: 24px; border: 1px solid #c1c7cc; color: #000; background: #fff; }
dialog::backdrop { background: rgba(0,0,0,.45); }
h2 { margin: 0 0 16px; font-size: 1.25em; }
form { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 16px; }
label { display: grid; gap: 4px; font-size: .9em; align-content: start; }
label.wide, .wide { grid-column: 1 / -1; }
label input:not([type=checkbox]), select { width: 100%; height: 38px; padding: 0 10px; font-size: 1.1em;
  border: 1px solid #8a9097; background: #fff; }
label.check { display: flex; align-items: center; gap: 8px; }
.error { margin: 0; color: #c00; white-space: pre-line; }
.actions { display: flex; justify-content: flex-end; gap: 8px; }
.actions button { height: 40px; padding: 0 20px; border: 1px solid #007bc0; background: #fff; color: #007bc0; cursor: pointer; }
.actions button[type=submit] { background: #007bc0; color: #fff; }
.actions button:disabled { opacity: .5; cursor: default; }
@media (max-width: 480px) { form { grid-template-columns: 1fr; } }`;

const SVG = "http://www.w3.org/2000/svg";

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "text") node.textContent = value;
    else if (key in node && typeof value !== "string") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

function searchIcon() {
  const svg = document.createElementNS(SVG, "svg"), path = document.createElementNS(SVG, "path");
  svg.setAttribute("viewBox", "0 0 20 20");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", "M13 8a5 5 0 1 1-10 0a5 5 0 0 1 10 0M12 12l5 5");
  svg.append(path);
  return svg;
}

const token = () => sessionStorage.getItem("idm_token") || "";

// The user's level in this app (0 none, 1 view, 2 operate, 3 configure): only to show the right controls, the app
// checks every request itself.
function level() {
  try {
    const part = token().split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const scope = JSON.parse(atob(part)).scope || [];
    return Math.max(0, ...(Array.isArray(scope) ? scope : String(scope).split(" ")).map((s) => SCOPES[s] || 0));
  } catch (e) { return 0; }
}

async function api(method, path, body, signal) {
  const res = await fetch(API + path, {
    method, signal, body: body ? JSON.stringify(body) : undefined,
    headers: { Authorization: "Bearer " + token(), ...(body ? { "Content-Type": "application/json" } : {}) } });
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) {
    const error = new Error((data && data.title) || "Data Layer Tools does not answer (HTTP " + res.status + ")");
    error.details = (data && data.errors) || [];
    throw error;
  }
  return data;
}

function pageStore() {
  try { return JSON.parse(localStorage.getItem(PAGE_STORE)) || {}; } catch (e) { return {}; }
}

const crumbs = () => [...document.querySelectorAll(BAR + " bci-breadcrumb")].map((b) => b.textContent.trim()).join("/");

// What the page shows now; the last node too, as it shortens long paths in the toolbar ("a/…/y/z").
const shown = () => crumbs() + "\n" + (pageStore().lastTreeNode || "");

function isOpen(address) {
  const [head, tail] = crumbs().split("/…/"), store = pageStore();
  return (tail === undefined ? head === address : address.startsWith(head + "/") && address.endsWith("/" + tail))
    && (store.expandTree === false || store.lastTreeNode === address);
}

async function until(test, ms) {
  for (const end = Date.now() + ms; Date.now() < end; await new Promise((done) => setTimeout(done, 25))) {
    const found = test();
    if (found) return found;
  }
  return null;
}

// The pen's dialog with this address, as a user would do it. False: the dialog is not as expected.
async function penDialog(address) {
  const pen = document.querySelector(BAR + " .btnNavigate mat-icon");
  if (!pen) return false;
  const hide = el("style", { text: ".cdk-overlay-container { opacity: 0 !important; }" });
  document.head.append(hide);
  try {
    pen.click();
    const input = await until(() => document.querySelector(PEN_DIALOG + " #urlInput"), 2000);
    const ok = input && document.querySelector(PEN_DIALOG + " button[bciprimarybutton]");
    if (!ok) return false;
    input.value = address;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    ok.click();
    return !!await until(() => !document.querySelector(PEN_DIALOG), 2000);
  } finally { hide.remove(); }
}

let opening = false;

const inTree = (name) => [...document.querySelectorAll(TREE_TOP)].some((node) => {
  const text = node.querySelector(".datalayer-tree-node > span, .datalayer-tree-element > span");
  return !!text && text.textContent.trim() === name;
});

function press(button) {
  const icon = document.querySelector(BAR + " " + button + " mat-icon");
  if (icon) icon.click();
}

async function openNode(address) {
  if (opening || isOpen(address)) return;
  opening = true;
  try {
    const top = address.split("/")[0];
    if (!inTree(top)) {                              // a new branch: only Refresh at Home reads the top level again
      press(".btnHome");
      await until(() => !crumbs(), 1000);
      press("#btnRefresh");
      await until(() => inTree(top), 4000);
    }
    const before = shown();
    for (let i = 0; i < 5; i++) {                    // the page ignores the address while it still reads nodes
      if (!await penDialog(address)) break;
      if (await until(() => shown() !== before, 1600)) return;      // there, or as far as the page finds it
    }
    loadNode(address);
  } catch (e) {
    loadNode(address);
  } finally { opening = false; }
}

function loadNode(address) {
  if (/^[\w\-.~/]+$/.test(address)) {
    location.assign(PAGE + "?nodepath=" + address.replaceAll("/", "%2F"));
    return;
  }
  localStorage.setItem(PAGE_STORE, JSON.stringify({ ...pageStore(), expandTree: true, lastTreeNode: address }));
  location.assign(PAGE);                   // also loads the page again when it is this address already
}

// ---- the controls: search field with its results, "New node" and its dialog ---------------------------------------
class Tools {
  constructor() {
    this.host = el("div", { class: APP + "-tools" });
    this.root = this.host.attachShadow({ mode: "open" });
    this.input = el("input", { type: "search", placeholder: "Search nodes", role: "combobox", autocomplete: "off",
      "aria-label": "Search Data Layer nodes", "aria-expanded": "false", "aria-controls": "list", "aria-autocomplete": "list" });
    this.list = el("div", { id: "list", class: "list", role: "listbox", "aria-label": "Nodes found", hidden: true });
    this.create = el("button", { type: "button", class: "new", text: "New node", hidden: true,
      title: "Create a node in the Key Value Database" });
    this.root.append(el("style", { text: CSS }),
      el("div", { class: "bar" }, el("div", { class: "search" }, searchIcon(), this.input, this.list), this.create));
    this.selected = -1;
    this.input.addEventListener("input", () => { clearTimeout(this.timer); this.timer = setTimeout(() => this.search(), 150); });
    this.input.addEventListener("focus", () => { if (this.input.value.trim()) this.search(); });
    this.input.addEventListener("keydown", (ev) => this.key(ev));
    this.root.addEventListener("focusout", (ev) => { if (!this.root.contains(ev.relatedTarget)) this.close(); });
    this.list.addEventListener("mousedown", (ev) => ev.preventDefault());          // keep the focus in the field
    this.create.addEventListener("click", () => this.dialog());
    // the ctrlX page must not take the keys typed here for shortcuts
    for (const type of ["keydown", "keyup", "keypress"]) this.host.addEventListener(type, (ev) => ev.stopPropagation());
  }

  // Called when the controls appear: "New node" only for the configure role and if the KVD app runs.
  async prepare() {
    this.create.hidden = true;
    if (level() < 3) return;
    try {
      this.create.hidden = !(await api("GET", "/kvd")).available;
    } catch (e) { /* stays hidden */ }
  }

  open(address) {
    this.close();
    this.input.blur();
    if (this.onOpen) this.onOpen();
    openNode(address);
  }

  close() {
    this.list.hidden = true;
    this.input.setAttribute("aria-expanded", "false");
    this.input.removeAttribute("aria-activedescendant");
    this.selected = -1;
  }

  async search() {
    if (this.request) this.request.abort();
    const query = this.input.value.trim();
    if (!query) return this.close();
    const request = this.request = new AbortController();
    let content;
    try {
      const found = await api("GET", "/search?limit=50&q=" + encodeURIComponent(query), null, request.signal);
      content = this.results(found);
    } catch (e) {
      if (e.name === "AbortError") return;
      content = [el("div", { class: "info", text: e.message })];
    }
    if (this.request !== request || !this.root.activeElement) return;              // left meanwhile
    this.list.replaceChildren(...content);
    this.list.hidden = false;
    this.input.setAttribute("aria-expanded", "true");
    this.select(this.hits().length ? 0 : -1);
  }

  results({ items, total, index }) {
    const rows = items.map((address, i) => {
      const cut = address.lastIndexOf("/");
      const row = el("div", { class: "hit", role: "option", id: "hit-" + i, "aria-selected": "false" },
        el("b", { text: address.slice(cut + 1) }), el("span", { text: cut < 0 ? "top level" : address.slice(0, cut) }));
      row.address = address;
      row.addEventListener("click", () => this.open(address));
      row.addEventListener("mousemove", () => { if (this.selected !== i) this.select(i, false); });
      return row;
    });
    let info = "";
    if (!index.ready) info = index.error ? "Search is not ready: " + index.error : "Reading the Data Layer, try again in a moment.";
    else if (!total) info = "No node found among " + index.nodes.toLocaleString() + ".";
    else if (total > items.length) info = items.length + " of " + total.toLocaleString() + " found. Add a word to narrow it down.";
    if (index.ready && index.truncated) info += " The index is not complete (index.maxNodes in the app's settings.json).";
    if (info) rows.push(el("div", { class: "info", text: info.trim() }));
    return rows;
  }

  hits() { return [...this.list.querySelectorAll(".hit")]; }

  select(i, scroll = true) {
    const hits = this.hits();
    this.selected = i;
    hits.forEach((hit, n) => hit.setAttribute("aria-selected", String(n === i)));
    if (hits[i]) {
      this.input.setAttribute("aria-activedescendant", hits[i].id);
      if (scroll) hits[i].scrollIntoView({ block: "nearest" });
    }
  }

  key(ev) {
    const hits = this.hits();
    if (ev.key === "Escape" && !this.list.hidden) { ev.preventDefault(); this.close(); }
    else if (this.list.hidden || !hits.length) return;
    else if (ev.key === "ArrowDown") { ev.preventDefault(); this.select((this.selected + 1) % hits.length); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); this.select((this.selected - 1 + hits.length) % hits.length); }
    else if (ev.key === "Enter" && hits[this.selected]) { ev.preventDefault(); this.open(hits[this.selected].address); }
  }

  dialog() {
    const field = (label, control, cls = "") => el("label", cls ? { class: cls } : {}, label, control);
    const parent = pageStore().lastTreeNode || "";
    const address = el("input", { name: "address", required: true, autocomplete: "off", spellcheck: "false" });
    address.value = parent ? parent + "/" : "";
    const nodeClass = el("select", { name: "nodeClass" }, el("option", { text: "Variable" }), el("option", { text: "Folder" }));
    const type = el("select", { name: "type" }, ...TYPES.map((t) =>
      el("option", { value: t, text: t.startsWith("ar") ? "array of " + t.slice(2) : t })));
    type.value = "float32";
    const value = el("input", { name: "value", autocomplete: "off" }), unit = el("input", { name: "unit", autocomplete: "off" });
    const description = el("input", { name: "description", autocomplete: "off" });
    const readOnly = el("input", { name: "readOnly", type: "checkbox" });
    const error = el("p", { class: "error wide", role: "alert", hidden: true });
    const submit = el("button", { type: "submit", text: "Create" }), cancel = el("button", { type: "button", text: "Cancel" });
    const variableOnly = [field("Type", type), field("Initial value", value), field("Unit", unit), field("Read-only", readOnly, "check")];
    const form = el("form", { novalidate: "" }, field("Address", address, "wide"), field("Kind", nodeClass), ...variableOnly,
      field("Description", description, "wide"),
      error, el("div", { class: "actions wide" }, cancel, submit));
    const dialog = el("dialog", { "aria-labelledby": "new-title" }, el("h2", { id: "new-title", text: "New node" }), form);
    let busy = false;
    nodeClass.addEventListener("change", () => variableOnly.forEach((f) => { f.hidden = nodeClass.value === "Folder"; }));
    cancel.addEventListener("click", () => dialog.close());
    dialog.addEventListener("cancel", (ev) => { if (busy) ev.preventDefault(); });
    dialog.addEventListener("close", () => { dialog.remove(); this.create.focus(); });
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (busy) return;
      busy = submit.disabled = cancel.disabled = true;
      submit.textContent = "Creating…";
      error.hidden = true;
      try {
        const node = await api("POST", "/nodes", { address: address.value, nodeClass: nodeClass.value, type: type.value,
          value: value.value, unit: unit.value, description: description.value, readOnly: readOnly.checked });
        busy = false;
        dialog.close();
        if (this.onOpen) this.onOpen();
        openNode(node.address);
      } catch (e) {
        error.textContent = [e.message, ...(e.details || [])].join("\n");
        error.hidden = false;
        busy = submit.disabled = cancel.disabled = false;
        submit.textContent = "Create";
      }
    });
    this.root.append(dialog);
    dialog.showModal();
    address.focus();
    address.setSelectionRange(address.value.length, address.value.length);
  }

  modalOpen() { return !!this.root.querySelector("dialog[open]"); }
}

// ---- the header element: puts the controls into the toolbar, else behind its icon -----------------------------------
class HeaderExtension extends HTMLElement {
  connectedCallback() {
    this.style.display = "none";
    if (!location.pathname.startsWith("/automationcore/")) return;
    this.since = 0;
    this.timer = setInterval(() => this.place(), CHECK_MS);
    this.place();
  }

  disconnectedCallback() {
    clearInterval(this.timer);
    if (this.tools) this.tools.host.remove();
  }

  build() {
    this.tools = new Tools();
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    this.icon = el("button", { type: "button", class: "icon", title: "Search Data Layer nodes",
      "aria-label": "Search Data Layer nodes", "aria-expanded": "false" }, searchIcon());
    this.panel = el("div", { class: "panel", hidden: true });
    this.tools.onOpen = () => { this.panel.hidden = true; this.icon.setAttribute("aria-expanded", "false"); };
    this.icon.addEventListener("click", () => this.toggle(this.panel.hidden));
    this.panel.addEventListener("keydown", (ev) => { if (ev.key === "Escape") this.toggle(false); });
    root.replaceChildren(el("style", { text: CSS }), this.icon, this.panel);
  }

  toggle(open) {
    this.panel.hidden = !open;
    this.icon.setAttribute("aria-expanded", String(open));
    if (open) this.tools.input.focus(); else this.icon.focus();
  }

  place() {
    try {
      if (!location.pathname.startsWith(PAGE) || !level()) {
        if (this.tools) this.tools.host.remove();
        this.style.display = "none";
        this.since = 0;
        return;
      }
      if (!this.tools) this.build();
      this.since = this.since || Date.now();
      const host = this.tools.host;
      if (this.tools.modalOpen()) return;                     // moving it would close the dialog
      const bar = document.querySelector(TOOLBAR);
      const inBar = !!bar && host.parentNode === bar;
      const width = bar ? bar.getBoundingClientRect().width : 0;
      if (width >= (inBar ? KEEP_WIDTH : PLACE_WIDTH)) {
        if (inBar) return;
        host.style.cssText = "display:block;width:100%;max-width:520px;margin:0 16px 0 auto";
        bar.append(host);
        this.style.display = "none";
        this.panel.hidden = true;
        this.tools.prepare();
      } else if (host.parentNode !== this.panel && Date.now() - this.since > GRACE_MS) {
        host.style.cssText = "display:block";
        this.panel.append(host);
        this.style.display = "";
        this.tools.prepare();
      }
    } catch (e) {
      clearInterval(this.timer);
      console.warn(APP + ": header extension stopped", e);
    }
  }
}

if (!customElements.get(APP + "-header")) customElements.define(APP + "-header", HeaderExtension);
