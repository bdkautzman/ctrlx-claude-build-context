// Search and "New node" for the ctrlX Data Layer page (/automationcore/datalayer). Placed by header.js.
//
// Opening a node works like the toolbar's pen ("Navigate to address"): the script fills in the page's own dialog, kept
// invisible, so the page moves to the node without loading again. If that doesn't work (an update changed the dialog, or
// the toolbar is not there), the page is loaded with ?nodepath= instead (also internal). That only decodes %2F, so an
// address with other special characters goes through the page's stored "last node" - which is what ?nodepath= sets, too.

import { APP, CSS, api, el, level, searchIcon } from "./common.js";

const OTHER_APP = "ctrlx-datalayer-tools";
const PAGE = "/automationcore/datalayer";
const BAR = "dl-command-bar";
const PEN_DIALOG = "rexroth-path-input-dialog", TREE_TOP = "dl-tree-view mat-tree > mat-nested-tree-node";
const PAGE_STORE = "ctrlx.rexroth-datalayer";
const TYPES = ["bool8", "int8", "uint8", "int16", "uint16", "int32", "uint32", "int64", "uint64", "float32", "float64",
  "string", "arbool8", "arint8", "aruint8", "arint16", "aruint16", "arint32", "aruint32", "arint64", "aruint64",
  "arfloat32", "arfloat64", "arstring"];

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
export class DataLayerTools {
  static FEATURE = "dataLayer";
  static PATH = PAGE;
  static TOOLBAR = BAR + " .filler";       // the free space of the page's toolbar
  static LABEL = "Search Data Layer nodes";
  static PLACE_WIDTH = 250;                // px of free toolbar space to move in / to stay
  static KEEP_WIDTH = 230;

  // ctrlx-datalayer-tools (this app started as its copy) has the same controls: not twice when both are installed
  static present() {
    const other = document.querySelector(OTHER_APP + "-header");
    return !document.querySelector("." + OTHER_APP + "-tools") && (!other || !other.matches(":defined") || other.style.display === "none");
  }

  constructor() {
    this.host = el("div", { class: APP + "-tools" });
    this.root = this.host.attachShadow({ mode: "open" });
    this.input = el("input", { type: "search", placeholder: "Search nodes", role: "combobox", autocomplete: "off",
      "aria-label": DataLayerTools.LABEL, "aria-expanded": "false", "aria-controls": "list", "aria-autocomplete": "list" });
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
    if (index.ready && index.truncated) info += " The index is not complete (dataLayer.index.maxNodes in the app's settings.json).";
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
