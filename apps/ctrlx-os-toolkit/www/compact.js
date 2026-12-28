// Compact view of the ctrlX Logbook, tab "History": one text line per entry, each field in a column of its own, all
// fields of an entry below it after a click. Used by logbook.js. On or off for the whole device (settings.json,
// logbook.compact); the shown columns are the user's choice in this browser (default: logbook.hiddenColumns).
//
// It is still the page's own table: its cells stay where Angular has put them and are only laid out differently, so
// filters, bookmarks, help and loading on scrolling go on working. Two things need more than styles:
//   * The table builds only the rows in view and calculates with a fixed height per row (ITEM, 3 text lines). Here a row
//     has another height, and opened ones differ. So its scroll container answers the page in the page's own measure
//     (scrollTop, clientHeight, offsetHeight, scrollHeight), and the positions the page writes are translated back (layout()).
//   * Rows are reused for other entries while scrolling: what this script adds is set anew after each change (sync()).
//
// The element names belong to rexroth-deviceadmin 4.6, they are no interface.

import { APP, api, el, showDialog } from "./common.js";
import { filters } from "./filters.js";

// The id matches nothing: it only gives these styles more weight than the page's own.
const VIEW = ":is(rexroth-develop-log-page, rexroth-default-log-page, #" + APP + "-none)";
const VIEWPORT = VIEW + " cdk-virtual-scroll-viewport", HEAD = VIEW + " mat-header-row";
const EXPAND = VIEW + " .ctrlx-ic-expand-all", COLLAPSE = VIEW + " .ctrlx-ic-collapse-all";
const ROW = 28, ITEM = 80, ITEM_SHORT = 56;            // px: a row here / of the page / of the page with 2 lines
const DETAILS = APP + "-details", TITLE = APP + "-title", STYLE = APP + "-compact";
const HIDDEN_KEY = APP + ".logbook.hiddenColumns", EXPANDED_KEY = APP + ".logbook.expandedAll";

// id, column of the page, which of its fields (0: it has only one), width, name
const COLUMNS = [
  ["pos", "pos", 0, "44px", "Position"], ["level", "level", 0, "68px", "Level"], ["date", "date", 0, "204px", "Date and time"],
  ["code", "code", 1, "84px", "Code"], ["detailedCode", "code", 2, "122px", "Detailed code"],
  ["mainText", "desc", 1, "minmax(100px,5fr)", "Main text"], ["detailedText", "desc", 2, "minmax(72px,2.2fr)", "Detailed text"],
  ["dynamicText", "desc", 3, "minmax(72px,3fr)", "Dynamic text"],
  ["entity", "source", 1, "minmax(80px,1fr)", "Entity"], ["origin", "source", 2, "minmax(72px,1fr)", "Origin"],
  ["unit", "source", 3, "minmax(64px,2fr)", "Unit"],
  ["file", "devInfo", 1, "minmax(64px,1fr)", "File"], ["function", "devInfo", 2, "minmax(80px,1fr)", "Function"], ["line", "devInfo", 3, "64px", "Line"],
  ["userId", "userId", 0, "100px", "User ID"], ["actions", "actions", 0, "64px", "Actions"], ["bookmark", "bookmark", 0, "44px", "Bookmark"],
];
const GROUPS = ["code", "desc", "source", "devInfo"];
const FILTERED = ".ctrlx-ic-filter-fully-filled";     // the icon of a filter of the page that is active
const FIXED = ["bookmark"];                            // its header has the only access to the bookmark filter
const cells = (tag, names) => names.map((n) => VIEW + " " + tag + ".mat-column-" + n).join(", ");
const field = (column, n) => VIEW + " mat-cell.mat-column-" + column + " .multiLine > " +
  (column === "code" ? "" : "div > ") + ":nth-child(" + n + ")";

const CSS = `
${VIEW} div:has(> button .ctrlx-ic-expand-all), ${VIEW} div:has(> button .ctrlx-ic-collapse-all) { display: none !important; }
${VIEWPORT} .cdk-virtual-scroll-content-wrapper { transform: translateY(var(--otk-top, 0)) !important; }
${VIEWPORT} .cdk-virtual-scroll-spacer { height: var(--otk-total, 0) !important; transform: none !important; }
${HEAD}, ${VIEW} mat-row { display: grid !important; grid-template-columns: var(--otk-columns); }
${HEAD} { width: var(--otk-width) !important; height: 49px; min-height: 49px; }
${HEAD}::before { content: ""; }
${VIEW} mat-row { grid-template-rows: ${ROW - 1}px; grid-auto-rows: auto; height: auto !important; min-height: ${ROW}px !important;
  font-size: 13px; line-height: ${ROW - 1}px; cursor: pointer; }
${VIEW} mat-row::before { content: ""; align-self: start; width: 6px; height: 6px; margin: 8px 0 0 7px; border: solid #525960; border-width: 0 1.5px 1.5px 0;
  transform: rotate(-45deg); }
${VIEW} mat-row[aria-expanded=true]::before { margin: 6px 0 0 8px; transform: rotate(45deg); }
${VIEW} mat-row:focus-visible { outline: 2px solid #007bc0; outline-offset: -2px; }
${VIEW} mat-row > mat-cell, ${field("code", "n")}, ${field("desc", "n")} { display: block; min-width: 0; max-width: none; height: ${ROW - 1}px; min-height: 0;
  margin: 0; padding: 0 6px !important; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-size: 13px !important;
  line-height: ${ROW - 1}px !important; }
${cells("mat-cell", GROUPS)}, ${VIEW} mat-cell .multiLine, ${VIEW} mat-cell .multiLine > div { display: contents !important; }
${field("code", 3)} { display: none !important; }
${VIEW} mat-row mat-icon { zoom: .75; line-height: 1 !important; }
${VIEW} mat-row mat-cell button { display: flex !important; align-items: center; height: ${ROW - 1}px !important; min-height: 0 !important; margin: 0 !important; padding: 0 !important; }
${VIEW} mat-row .colLevel { display: flex !important; align-items: center; height: ${ROW - 1}px; }
${HEAD} > mat-header-cell { height: 48px !important; min-height: 0 !important; box-sizing: border-box; border-bottom: 0 !important; background: none !important; min-width: 0; max-width: none; padding: 0 6px !important; overflow: hidden; font-size: 13px !important; white-space: nowrap; }
${HEAD} .column-date { display: flex; align-items: baseline; gap: 4px; }
${HEAD} .column-date p { margin: 0; }
${cells("mat-header-cell", GROUPS)} { display: grid !important; grid-template-columns: subgrid; grid-template-rows: 48px; padding: 0 !important; font-size: 0 !important; }
${VIEW} .${TITLE} { grid-row: 1; display: flex; align-items: center; gap: 2px; min-width: 0; padding: 0 0 0 6px; font-size: 13px; line-height: 20px;
  box-sizing: border-box; }
${VIEW} .${TITLE} > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
${VIEW} .${TITLE} > button { flex: none; display: flex; align-items: center; justify-content: center; width: 22px; min-width: 0; height: 48px; margin: 0; padding: 0;
  border: 0; background: none; cursor: pointer; }
${VIEW} .${TITLE} > button:hover, ${VIEW} .${TITLE} > button.otk-active { color: #007bc0; }
${cells("mat-header-cell", GROUPS).replaceAll(/(mat-column-\w+)/g, "$1 > :not(." + TITLE + ")")} { display: none; }
${cells("mat-header-cell", GROUPS).replaceAll(/(mat-column-\w+)/g, "$1 > :not(." + TITLE + "):has(" + FILTERED + ")")} { display: block; grid-row: 1; grid-column: 1; z-index: 1;
  justify-self: end; align-self: center; background: #fff; }
${HEAD} > mat-header-cell[hidden] { display: none !important; }
${VIEW} .${DETAILS} { grid-column: 1 / -1; display: grid; grid-template-columns: max-content minmax(0,1fr); gap: 2px 16px; padding: 6px 24px 12px 32px;
  line-height: 20px; cursor: auto; user-select: text; background: #fff; border-top: 1px solid #c1c7cc; }
${VIEW} .${DETAILS} b { font-weight: 700; }
${VIEW} .${DETAILS} span { white-space: pre-wrap; overflow-wrap: anywhere; }`;

// The page fills empty fields with an invisible character.
const textOf = (node) => (node ? node.textContent.replace(/[\u200b-\u200d\ufeff]/g, "").trim() : "");
const px = (text) => parseFloat(/-?[\d.]+/.exec(text || "0") || 0);

function read(key) {
  try { return JSON.parse(localStorage.getItem(key)); } catch (e) { return null; }
}
function store(key, value) {
  try {
    if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify(value));
  } catch (e) { /* not remembered */ }
}

export const compact = {
  on: false,                               // as in the settings of the app
  defaults: [],                            // columns hidden by default
  loaded: false,
  shown: false,                            // on this page now
  open: new Map(),                         // opened entries: index -> { extra: px more than a closed row, key }

  async load() {
    const settings = await api("GET", "/logbook/settings");
    this.on = settings.compact;
    this.defaults = settings.hiddenColumns;
    this.loaded = true;
  },

  async save(on) {
    await api("PUT", "/logbook/settings", { compact: on });
    this.on = on;
  },

  // As chosen by the user ...
  chosen() {
    const own = read(HIDDEN_KEY);
    return new Set(Array.isArray(own) ? own : this.defaults);
  },

  // ... but never a column whose filter is active: the user has to see why entries are missing.
  hidden() {
    const hidden = this.chosen(), row = document.querySelector(HEAD);
    for (const id of filters.values.keys()) hidden.delete(id);
    for (const group of row ? GROUPS : []) {
      if (row.querySelector(".mat-column-" + group + " > :not(." + TITLE + ") " + FILTERED)) hidden.delete(COLUMNS.find((c) => c[1] === group)[0]);
    }
    return hidden;
  },

  // Called again and again while the controls are on the page.
  tick() {
    if (!this.on) return this.leave();
    if (!this.shown) {
      this.shown = true;
      document.head.append(el("style", { id: STYLE, text: CSS }), el("style", { id: STYLE + "-columns" }));
      this.listen = [["click", (ev) => this.click(ev)], ["keydown", (ev) => this.key(ev)],
        ["mouseenter", (ev) => this.hover(ev)]];
      for (const [type, handler] of this.listen) document.addEventListener(type, handler, true);
    }
    const viewport = document.querySelector(VIEWPORT);
    if (viewport !== this.viewport) {
      this.detach();
      if (viewport) this.attach(viewport);
    }
    this.head();
  },

  // Everything as the page made it.
  leave() {
    if (!this.shown) return;
    this.shown = false;
    this.detach();
    this.header = null;
    if (filters.values.size) {
      filters.values.clear();
      if (filters.onChange) filters.onChange();
    }
    for (const [type, handler] of this.listen) document.removeEventListener(type, handler, true);
    for (const id of [STYLE, STYLE + "-columns"]) document.getElementById(id).remove();
    for (const own of document.querySelectorAll("." + TITLE)) own.remove();
    if (read(EXPANDED_KEY)) {              // this script had pressed "Expand all" (all())
      const icon = document.querySelector(COLLAPSE);
      if (icon) {
        icon.closest("button").click();
        store(EXPANDED_KEY, null);
      }
    }
    window.dispatchEvent(new Event("resize"));
  },

  // ---- columns ----
  // Names, filters and widths: they depend on the columns the page has (its own selection removes cells), on the user's
  // selection and on the active filters.
  head() {
    const row = document.querySelector(HEAD), view = document.querySelector(VIEW);
    if (!row || !view) return;
    const width = this.viewport ? this.viewport.clientWidth + "px" : "";
    if (view.style.getPropertyValue("--otk-width") !== width) view.style.setProperty("--otk-width", width);
    const names = [...row.children].map((cell) => /mat-column-(\w+)/.exec(cell.className)[1]), hidden = this.hidden();
    const state = JSON.stringify([names, [...hidden], [...filters.values]]);
    if (this.header === row && this.state === state && row.querySelector("." + TITLE)) return;
    this.header = row;
    this.state = state;
    this.present = names;
    const shown = ([id]) => !hidden.has(id) || FIXED.includes(id);
    const rules = COLUMNS.filter((c) => !shown(c)).map(([, column, n]) => (n ? field(column, n) :
      VIEW + " :is(mat-cell, mat-header-cell).mat-column-" + column));
    document.getElementById(STYLE + "-columns").textContent = rules.length ? rules.join(",\n") + " { display: none !important; }" : "";
    const focused = document.activeElement && row.contains(document.activeElement) && document.activeElement.getAttribute("aria-label");
    for (const old of row.querySelectorAll("." + TITLE)) old.remove();
    const like = row.querySelector(".filterButton"), widths = ["22px"];
    names.forEach((name, i) => {
      const cell = row.children[i], parts = COLUMNS.filter((c) => c[1] === name && shown(c));
      widths.push(...parts.map((part) => part[3]));
      if (!GROUPS.includes(name)) return;
      cell.style.setProperty("grid-column", "span " + (parts.length || 1));
      cell.toggleAttribute("hidden", !parts.length);
      parts.forEach(([id, , , , title], k) => {
        const box = el("div", { class: TITLE, style: "grid-column:" + (k + 1) }, el("span", { text: title, title }));
        const button = filters.button(id, title, like);
        if (button) box.append(button);
        cell.append(box);
        if (button && focused === button.getAttribute("aria-label")) button.focus();
      });
    });
    view.style.setProperty("--otk-columns", widths.join(" "));
  },

  selectable() {
    const present = this.present || [];
    return COLUMNS.filter(([id]) => !FIXED.includes(id)).map(([id, column, , , name]) => ({ id, name, there: present.includes(column) }));
  },

  // The eye of the page, as long as its own selection doesn't know the separated columns.
  choose(root, opener) {
    const hidden = this.chosen();
    const boxes = this.selectable().map(({ id, name, there }) => {
      const box = el("input", { type: "checkbox", role: "switch", name: id, disabled: !there });
      box.checked = there && !hidden.has(id);
      return el("label", { class: "switch" }, box, el("span", { text: name }));
    });
    const list = el("div", { class: "fields" }, ...boxes), inputs = boxes.map((label) => label.querySelector("input"));
    const start = JSON.stringify(inputs.map((box) => box.checked));
    const reset = el("button", { type: "button", text: "Defaults" });
    const content = [list];
    if (inputs.some((box) => box.disabled)) {
      content.push(el("p", { class: "hint", text: "Gray columns are hidden in the normal view. Switch off the compact view to show them again." }));
    }
    content.push(el("p", { class: "hint", text: "For this browser. A click on an entry shows all its fields." }));
    const { apply } = showDialog(root, "Select columns", content, [reset], opener, async () => {
      const off = inputs.filter((box) => !box.checked && !box.disabled).map((box) => box.name);
      const unseen = inputs.filter((box) => box.disabled && hidden.has(box.name)).map((box) => box.name);
      const chosen = [...off, ...unseen].sort();
      store(HIDDEN_KEY, JSON.stringify(chosen) === JSON.stringify([...this.defaults].sort()) ? null : chosen);
      this.open.clear();
      this.head();
      this.sync();
    });
    const changed = () => { apply.disabled = JSON.stringify(inputs.map((box) => box.checked)) === start; };
    list.addEventListener("change", changed);
    reset.addEventListener("click", () => {
      for (const box of inputs) box.checked = !box.disabled && !this.defaults.includes(box.name);
      changed();
    });
  },

  // ---- the scroll container ----
  attach(viewport) {
    const wrapper = viewport.querySelector(".cdk-virtual-scroll-content-wrapper"), spacer = viewport.querySelector(".cdk-virtual-scroll-spacer");
    if (!wrapper || !spacer) return;
    Object.assign(this, { viewport, wrapper, spacer });
    this.open.clear();
    const real = (name) => {
      for (let proto = Element.prototype; proto; proto = Object.getPrototypeOf(proto)) {
        const found = Object.getOwnPropertyDescriptor(proto, name);
        if (found) return found;
      }
      return null;
    };
    const top = this.top = real("scrollTop"), height = this.height = real("clientHeight");
    const self = this, scrollTo = Element.prototype.scrollTo;
    Object.defineProperties(viewport, {
      scrollTop: { configurable: true, get() { return self.toPage(top.get.call(viewport)); }, set(y) { top.set.call(viewport, self.fromPage(y)); } },
      clientHeight: { configurable: true, get() { return height.get.call(viewport) / ROW * self.item(); } },
      // the page reads the next 500 entries when scrollTop > scrollHeight - offsetHeight - 200
      offsetHeight: { configurable: true, get() { return height.get.call(viewport) / ROW * self.item(); } },
      scrollHeight: { configurable: true, get() { return self.count() * self.item(); } },
      scrollTo: { configurable: true, value(a, b) {
        if (typeof a !== "object") return scrollTo.call(viewport, a, self.fromPage(b));
        return scrollTo.call(viewport, a && a.top !== undefined ? { ...a, top: self.fromPage(a.top) } : a);
      } },
    });
    this.changes = new MutationObserver(() => this.sync());
    this.changes.observe(wrapper, { attributes: true, attributeFilter: ["style"], childList: true, characterData: true, subtree: true });
    this.changes.observe(spacer, { attributes: true, attributeFilter: ["style"] });
    // an empty table is flat: the page has to measure again when entries come back
    this.sizes = new ResizeObserver(() => requestAnimationFrame(() => {
      this.head();
      this.sync();
      window.dispatchEvent(new Event("resize"));
    }));
    this.sizes.observe(viewport);
    this.sync();
    window.dispatchEvent(new Event("resize"));
  },

  detach() {
    if (!this.viewport) return;
    this.changes.disconnect();
    this.sizes.disconnect();
    for (const name of ["scrollTop", "clientHeight", "offsetHeight", "scrollHeight", "scrollTo"]) delete this.viewport[name];
    for (const name of ["--otk-top", "--otk-total"]) this.viewport.style.removeProperty(name);
    for (const own of this.viewport.querySelectorAll("." + DETAILS)) own.remove();
    for (const row of this.rows()) for (const name of ["tabindex", "aria-expanded"]) row.removeAttribute(name);
    this.open.clear();
    this.viewport = this.wrapper = this.spacer = null;
  },

  // The page's height per row: without "Developer view" it is lower until "Expand all" is active.
  item() {
    const page = this.viewport.closest("rexroth-default-log-page");
    if (!page) return ITEM;
    const group = page.querySelector("mat-row .multiLine");
    if (group) this.short = !group.closest("mat-row").querySelector(".multiLine > :nth-child(3), .multiLine > div > :nth-child(3)");
    return this.short ? ITEM_SHORT : ITEM;
  },
  count() { return Math.round(px(this.spacer.style.height) / this.item()); },
  first() { return Math.round(px(this.wrapper.style.transform.replace(/^\D*/, "")) / this.item()); },
  rows() { return [...this.wrapper.querySelectorAll("mat-row")]; },

  // px from the top to the row with this index
  offset(index) {
    let y = index * ROW;
    for (const [i, { extra }] of this.open) if (i < index) y += extra;
    return y;
  },

  toPage(y) {
    let before = 0;
    for (const [i, { extra }] of [...this.open].sort((a, b) => a[0] - b[0])) {
      const start = i * ROW + before;
      if (y <= start) break;
      if (y < start + ROW + extra) return (i + (y - start) / (ROW + extra)) * this.item();
      before += extra;
    }
    return (y - before) / ROW * this.item();
  },
  fromPage(y) {
    const index = Math.floor(y / this.item()), start = this.offset(index);
    return start + (y / this.item() - index) * (this.offset(index + 1) - start);
  },

  // ---- rows ----
  sync() {
    if (!this.viewport) return;
    const first = this.first(), rows = this.rows();
    const entries = rows.map((row, i) => ({ row, index: first + i, entry: this.open.size ? this.open.get(first + i) : null }));
    // other entries at these places (refresh, search, filter): nothing is open any more
    if (entries.some(({ row, entry }) => entry && entry.key !== this.keyOf(row))) {
      this.open.clear();
      for (const e of entries) e.entry = null;
    }
    for (const { row, entry } of entries) {
      const details = row.querySelector("." + DETAILS), state = String(!!entry);
      if (row.getAttribute("aria-expanded") !== state) {
        row.setAttribute("aria-expanded", state);
        row.tabIndex = 0;
      }
      if (details && (!entry || details.key !== entry.key)) details.remove();
      if (entry && !row.querySelector("." + DETAILS)) row.append(this.details(row, entry.key));
      if (entry) entry.extra = row.querySelector("." + DETAILS).offsetHeight;
    }
    this.changes.takeRecords();                              // these were the changes of this script
    this.place("--otk-top", this.offset(first));
    this.place("--otk-total", this.offset(this.count()));
    this.head();                                             // with or without a scrollbar: as wide as the rows
    this.all(rows);
  },

  place(name, y) {
    const value = y + "px";
    if (this.viewport.style.getPropertyValue(name) !== value) this.viewport.style.setProperty(name, value);
  },

  // Without "Developer view" the page leaves out the third field of each column until "Expand all" is pressed.
  all(rows) {
    if (!rows.length || this.item() === ITEM || Date.now() - (this.pressed || 0) < 2000) return;
    const icon = document.querySelector(EXPAND);
    if (!icon) return;
    this.pressed = Date.now();
    store(EXPANDED_KEY, true);
    icon.closest("button").click();
  },

  value(row, column, n) {
    if (!n) return textOf(row.querySelector("mat-cell.mat-column-" + column)).replace(/\s+/g, " ");
    return textOf(row.querySelector("mat-cell.mat-column-" + column + " .multiLine > " + (column === "code" ? "" : "div > ") + ":nth-child(" + n + ")"));
  },
  keyOf(row) { return ["date", "desc", "source"].map((c) => textOf(row.querySelector("mat-cell.mat-column-" + c))).join("|"); },

  details(row, key) {
    const box = el("div", { class: DETAILS });
    for (const [id, column, n, , name] of COLUMNS) {
      if (["actions", "bookmark"].includes(id)) continue;
      let value = this.value(row, column, n);
      if (id === "level") {
        const icon = row.querySelector(".mat-column-level mat-icon"), found = icon && /alert-(\w+)/.exec(icon.className);
        value = found ? found[1][0].toUpperCase() + found[1].slice(1) : "";
      }
      if (value) box.append(el("b", { text: name }), el("span", { text: value }));
    }
    box.key = key;
    return box;
  },

  toggle(row) {
    const index = this.first() + this.rows().indexOf(row);
    if (this.open.has(index)) this.open.delete(index);
    else this.open.set(index, { extra: 0, key: this.keyOf(row) });
    this.sync();
    this.viewport.dispatchEvent(new Event("scroll"));        // the page builds the rows that come into view now
  },

  click(ev) {
    if (!(ev.target instanceof Element)) return;
    const eye = ev.target.closest("button");
    if (eye && ev.target.closest(VIEW + " bci-commandbar") && eye.querySelector(".Bosch-Ic-show")) {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      this.onChoose(eye);
      return;
    }
    const row = this.viewport && ev.target.closest(VIEWPORT + " mat-row");
    if (!row || ev.target.closest("button, a, ." + DETAILS) || !getSelection().isCollapsed) return;
    this.toggle(row);
  },

  key(ev) {
    if ((ev.key !== "Enter" && ev.key !== " ") || !this.viewport || !(ev.target instanceof Element) || !ev.target.matches(VIEWPORT + " mat-row")) return;
    ev.preventDefault();
    this.toggle(ev.target);
  },

  // The page's own hint for a cell doesn't find its place without a cell: the browser's instead, if the text is cut off.
  hover(ev) {
    if (!(ev.target instanceof Element) || !ev.target.closest(VIEWPORT + " mat-row")) return;
    if (ev.target.matches(".multiLine > div")) ev.stopPropagation();
    else if (ev.target.matches(".multiLine > a, .multiLine > div > span")) {
      const title = ev.target.scrollWidth > ev.target.clientWidth ? textOf(ev.target) : "";
      if (ev.target.title !== title) ev.target.title = title;
    }
  },
};
