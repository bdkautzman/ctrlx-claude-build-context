// Search and compact view for the ctrlX Logbook, tab "History", with and without its "Developer view"
// (/diagnostics/logbook/develop/logs, .../default/logs). Placed by header.js.
//
// Search: the page reads its entries from the ctrlX Logbook API and leaves the filtering to it ("search" parameter, used
// by the filters of its column headers). While a search is active, the script adds its words to those requests and
// presses the page's Refresh. So the page's own table, counter and loading on scrolling work with the result, and all
// entries are searched. Without an active search the page's requests are not touched.
//
// Compact view: compact.js. Switched in the page's own settings dialog (gear), with its Apply and Cancel.
//
// The element names belong to rexroth-deviceadmin 4.6, they are no interface: without them the page stays as it is.

import { APP, CSS, DIALOG_CSS, el, level, searchIcon } from "./common.js";
import { compact } from "./compact.js";
import { filters } from "./filters.js";

const VIEW = ":is(rexroth-develop-log-page, rexroth-default-log-page)", BAR = VIEW + " bci-commandbar";
const REFRESH = BAR + " .ctrlx-ic-refresh";
const SETTINGS = "rexroth-show-settings";
const DOWNLOAD_ITEM = ".downloadMenu [role=menuitem]";  // first: filtered data, second: all data
const REQUEST = /\/logbook\/api\/v2\/(query|entry_count)$/;
// the names the page's column filters use ("mainTitle" is also the text of system entries)
const FIELDS = ["mainTitle", "detailedTitle", "dynamicDescription", "mainDiagnosisCode", "detailedDiagnosisCode",
  "entity", "dynamicSourceOrigin", "dynamicSourceUnitname", "systemUnit", "dynamicSourceFilename",
  "dynamicSourceFunctionname", "userId"];
const MAX_WORDS = 6;                       // each word costs the device time
const START_MS = 8000, RETRY_MS = 700;     // the page ignores Refresh while it still reads entries: press it again
const ANSWER_MS = 180000;                  // 300,000 entries: 14-30 s on the X7
const DOWNLOAD_START_MS = 3000, DOWNLOAD_NEXT_MS = 1000;

const words = (text) => [...text.matchAll(/"([^"]+)"|(\S+)/g)].map((m) => (m[1] || m[2]).trim()).filter(Boolean).slice(0, MAX_WORDS);

const pause = (ms) => new Promise((done) => setTimeout(done, ms));

// ---- the page's requests, changed only while there are conditions ---------------------------------------------------------
const requests = {
  conditions: [], original: null, wrapper: null,
  open: new Set(),                         // the table's running requests
  onStart: null, onEnd: null,              // the table asks for its entries / has them and their number
  onCount: null,                           // the number of entries found
  all: false,                              // "Downloads all data" runs: its requests stay as they are

  install() {
    if (this.original) return;
    const self = this, original = this.original = XMLHttpRequest.prototype.open;
    this.wrapper = function (method, url, ...rest) {
      let target = url;
      try { target = self.see(this, method, url) || url; } catch (e) { target = url; }
      return original.call(this, method, target, ...rest);
    };
    XMLHttpRequest.prototype.open = this.wrapper;
  },

  // Someone else may have wrapped it meanwhile: then it stays, and without conditions it passes everything through.
  remove() {
    this.conditions = [];
    this.onStart = this.onEnd = this.onCount = null;
    if (this.original && XMLHttpRequest.prototype.open === this.wrapper) {
      XMLHttpRequest.prototype.open = this.original;
      this.original = this.wrapper = null;
    }
  },

  // Cancels what the table still waits for: the page takes no new Refresh before, and a late answer would replace a newer one.
  abort() {
    this.onStart = this.onEnd = null;
    const running = [...this.open];
    this.open.clear();
    for (const xhr of running) xhr.abort();
  },

  // Returns the address to use instead, or null.
  see(xhr, method, address) {
    if (String(method).toUpperCase() !== "GET") return null;
    const url = new URL(address, location.href), query = url.pathname.endsWith("/query");
    if (url.origin !== location.origin || !REQUEST.test(url.pathname)) return null;
    if (this.all) {
      this.downloading(DOWNLOAD_START_MS + ANSWER_MS);
      xhr.addEventListener("loadend", () => this.downloading(DOWNLOAD_NEXT_MS), { once: true });
      return null;
    }
    this.track(xhr, query);
    if (!this.conditions.length) return null;
    const page = JSON.parse(url.searchParams.get("search") || "null");           // the page's column filters stay active
    url.searchParams.set("search", JSON.stringify({ $and: page ? [page, ...this.conditions] : this.conditions }));
    return url.href;
  },

  // A download asks block after block. It is over when nothing more comes within ms.
  downloading(ms) {
    this.all = true;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => { this.all = false; }, ms);
  },

  track(xhr, query) {
    this.open.add(xhr);
    xhr.addEventListener("loadend", () => {
      if (!this.open.delete(xhr)) return;                    // cancelled
      if (query) this.status = xhr.status;
      else if (this.onCount && xhr.status < 300) this.onCount(parseInt(String(xhr.response).replace(/\D/g, ""), 10) || 0);
      if (!this.open.size && this.onEnd) this.onEnd(this.status);
    }, { once: true });
    if (query && this.onStart) this.onStart(true);
  },
};

// Resolves with the first value given to done(), or with `late` after ms.
function answer(ms, late) {
  let done;
  const promise = new Promise((resolve) => { done = resolve; setTimeout(() => resolve(late), ms); });
  return { promise, done };
}

// ---- the controls ------------------------------------------------------------------------------------------------
export class LogbookTools {
  static FEATURE = "logbook";
  static PATH = "/diagnostics/logbook";
  static TOOLBAR = BAR + " .fill-space";
  static LABEL = "Search the Logbook";
  static PLACE_WIDTH = 250;
  static KEEP_WIDTH = 230;
  static present() { return !!document.querySelector(REFRESH); }                  // not on the tabs Alarms and Logger
  static placed = null;                    // the controls on the page now

  // Called by header.js again and again on all tabs of the Logbook: the settings dialog opens on each of them.
  static watch() {
    if (!this.listening) document.addEventListener("click", () => settings.clicked(), true);
    this.listening = true;
    if (!this.asked) this.asked = compact.load().catch(() => { this.asked = null; });
    settings.add();
  }

  constructor() {
    this.host = el("div", { class: APP + "-tools" });
    this.root = this.host.attachShadow({ mode: "open" });
    this.input = el("input", { type: "search", placeholder: "Search entries", autocomplete: "off", spellcheck: "false",
      "aria-label": LogbookTools.LABEL,
      title: "Finds entries that contain all words, in any column. \"Two words\" in quotes: exactly this text. Starts with Enter or when you leave the field." });
    this.state = el("span", { class: "state", role: "status" });
    this.clear = el("button", { type: "button", class: "clear", text: "✕", title: "Show all entries",
      "aria-label": "Clear the search", hidden: true });
    this.info = el("div", { class: "list info", role: "alert", hidden: true });
    this.box = el("div", { class: "search" }, searchIcon(), this.input, this.state, this.clear, this.info);
    this.root.append(el("style", { text: CSS }), el("div", { class: "bar" }, this.box));
    this.wanted = "[]";                    // the conditions the table shows, or is reading the entries for
    this.found = 0;
    this.turn = 0;
    this.menu = (ev) => {
      if (this.wanted !== "[]") this.allowDownload();
      const item = ev.target instanceof Element && ev.target.closest(DOWNLOAD_ITEM);
      if (!item) return;
      const first = item.parentNode.querySelector("[role=menuitem]") === item;
      if (first) requests.all = false; else requests.downloading(DOWNLOAD_START_MS);
    };
    document.addEventListener("click", this.menu, true);
    // A search takes seconds on a full Logbook: never while typing, only with Enter or when the user leaves the field
    // (not when another window comes to the front: then the field still is the active element).
    this.input.addEventListener("input", () => this.update());
    this.input.addEventListener("blur", () => {
      if (!this.gone && this.root.activeElement !== this.input) this.search();
    });
    this.input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); this.search(); }
      else if (ev.key === "Escape" && this.input.value) { ev.preventDefault(); ev.stopPropagation(); this.empty(); }
    });
    this.clear.addEventListener("mousedown", (ev) => ev.preventDefault());         // stays in the field: no search first
    this.clear.addEventListener("click", () => this.empty());
    // the ctrlX page must not take the keys typed here for shortcuts
    for (const type of ["keydown", "keyup", "keypress"]) this.host.addEventListener(type, (ev) => ev.stopPropagation());
  }

  async prepare() {
    LogbookTools.placed = this;
    compact.onChoose = (eye) => this.choose(eye);
    filters.root = () => this.popups();
    filters.onChange = () => {
      compact.tick();                      // the icon shows it at once
      this.search();
    };
    try { await compact.load(); } catch (e) { return; }
    if (!this.gone) compact.tick();
  }

  // Which columns the compact view shows: a dialog of its own, outside of the toolbar's styles.
  choose(eye) {
    const root = this.popups();
    if (!root.querySelector("dialog")) compact.choose(root, eye);
  }

  popups() {
    if (!this.dialogs) {
      this.dialogs = el("div", { class: APP + "-dialogs" });
      this.dialogs.attachShadow({ mode: "open" }).append(el("style", { text: DIALOG_CSS }));
      for (const type of ["keydown", "keyup", "keypress"]) this.dialogs.addEventListener(type, (ev) => ev.stopPropagation());
      document.body.append(this.dialogs);
    }
    return this.dialogs.shadowRoot;
  }

  // The page offers "Downloads filtered data" only for its own filters: also with this search and these column filters.
  async allowDownload() {
    for (let i = 0; i < 12 && !this.gone; i++, await pause(25)) {
      const item = document.querySelector(DOWNLOAD_ITEM);
      if (!item || !item.disabled) continue;
      item.disabled = false;
      item.setAttribute("aria-disabled", "false");
      // for the page it is still disabled, so its menu stays open
      item.addEventListener("click", () => {
        const backdrop = document.querySelector(".cdk-overlay-backdrop");
        if (backdrop) setTimeout(() => backdrop.click());
      }, { once: true });
      return;
    }
  }

  // The user went to another page or tab: nothing of this may stay active there.
  leave() {
    this.gone = true;                      // also: removing the focused field is no reason to search
    this.turn++;                           // a running search ends without effect
    document.removeEventListener("click", this.menu, true);
    requests.abort();
    requests.remove();
    LogbookTools.placed = null;
    filters.onChange = filters.root = null;
    compact.leave();
    if (this.dialogs) this.dialogs.remove();
  }

  modalOpen() { return false; }

  tick() { if (compact.loaded) compact.tick(); }

  empty() {
    this.input.value = "";
    if (filters.values.size) {
      filters.values.clear();
      compact.tick();
    }
    this.input.focus();
    this.search();
  }

  update() {
    const filtered = this.wanted !== "[]", used = !!this.input.value || filtered || !!this.busy;
    this.box.classList.toggle("active", used);
    this.clear.hidden = !used;
    this.state.textContent = this.busy ? "Searching…" : filtered ? "Filtered: " + this.found.toLocaleString() : "";
  }

  fail(text) {
    this.info.textContent = text;
    this.info.hidden = !text;
  }

  async search() {
    const list = [...words(this.input.value).map((word) => ({ $or: FIELDS.map((field) => ({ [field]: word })) })), ...filters.conditions()], key = JSON.stringify(list);
    if (key === this.wanted) return;
    const turn = ++this.turn;
    this.wanted = key;
    this.busy = list.length > 0;
    this.fail("");
    this.update();
    const problem = await this.run(list, turn);
    if (turn !== this.turn) return;                          // a newer search, or the user left the page
    if (problem) {
      this.wanted = "[]";
      filters.values.clear();
      this.fail(problem + " All entries are shown.");
    }
    this.busy = false;
    this.update();
  }

  // Lets the page read its entries again with these conditions. Returns what went wrong, or "".
  async run(list, turn) {
    requests.abort();
    requests.install();
    requests.conditions = list;
    requests.onCount = (found) => { this.found = found; this.update(); };
    const end = answer(ANSWER_MS, 0);
    if (!await this.refresh(turn, end.done)) {
      if (turn === this.turn) requests.remove();
      return "This version of the Logbook page can't be searched.";
    }
    if (!list.length) {
      requests.remove();                                     // from now on the page is on its own again
      return "";
    }
    const status = await end.promise;
    if (turn !== this.turn || (status >= 200 && status < 300)) return "";
    requests.abort();
    requests.conditions = [];
    await this.refresh(turn);
    if (turn === this.turn) requests.remove();
    return "The search failed (" + (status ? "HTTP " + status : "no answer") + ").";
  }

  // Presses the page's Refresh until the page asks for its entries. False: it doesn't, or this search is outdated.
  async refresh(turn, onEnd = null) {
    let started = false;
    requests.onStart = () => { started = true; };
    requests.onEnd = onEnd;
    requests.all = false;
    for (const stop = Date.now() + START_MS; !started && Date.now() < stop;) {
      const icon = document.querySelector(REFRESH);
      if (icon) (icon.closest("button") || icon).click();
      for (let ms = 0; !started && ms < RETRY_MS; ms += 25) await pause(25);
      if (turn !== this.turn) return false;
    }
    return started;
  }
}

// ---- the switch of the compact view in the page's settings dialog (gear): for the whole device, so only who may configure
const settings = {
  // A click may be the one on the gear: the dialog comes a moment later.
  async clicked() {
    for (let i = 0; i < 20 && location.pathname.startsWith(LogbookTools.PATH); i++) {
      if (this.add()) return;
      await pause(25);
    }
  },

  // Adds the switch below the page's own ones, as a copy of the first, so it looks the same. True: it is there.
  add() {
    const dialog = document.querySelector(SETTINGS);
    if (!dialog) return false;
    if (level() < 3) return true;
    if (!compact.loaded) return false;
    if (dialog.querySelector("." + APP + "-switch")) return true;
    const rows = [...dialog.querySelectorAll("form")].filter((form) => form.querySelector("button[role=switch]"));
    const apply = dialog.querySelector("mat-dialog-actions button.button-primary");
    if (!rows.length || !apply) return false;
    const row = rows[0].cloneNode(true), button = row.querySelector("button[role=switch]");
    const label = row.querySelector("label"), info = row.querySelector(".info-line"), toggle = row.querySelector("mat-slide-toggle");
    if (!label || !info || !toggle) return false;
    row.classList.add(APP + "-switch");
    toggle.removeAttribute("id");
    toggle.classList.remove("cdk-focused", "cdk-program-focused", "mat-mdc-slide-toggle-focused");
    button.id = APP + "-switch";
    button.name = "slideCompactView";
    button.disabled = false;
    button.classList.remove("mdc-switch--disabled");
    label.id = button.id + "-label";
    label.htmlFor = button.id;
    button.setAttribute("aria-labelledby", label.id);
    label.textContent = "Compact view";
    info.textContent = "(One line per entry, click an entry for all its details)";
    let on = compact.on;
    const show = () => {
      button.setAttribute("aria-checked", String(on));
      button.classList.toggle("mdc-switch--selected", on);
      button.classList.toggle("mdc-switch--checked", on);
      button.classList.toggle("mdc-switch--unselected", !on);
      toggle.classList.toggle("mat-mdc-slide-toggle-checked", on);
      // The page enables Apply only for its own changes. Without one, its Apply just closes the dialog.
      if (on !== compact.on) apply.disabled = false;
    };
    show();
    row.addEventListener("submit", (ev) => ev.preventDefault());
    button.addEventListener("click", () => { on = !on; show(); });
    new MutationObserver(() => { if (apply.disabled) show(); }).observe(apply, { attributes: true, attributeFilter: ["disabled"] });
    apply.addEventListener("click", () => {
      if (on === compact.on) return;
      const page = LogbookTools.placed;
      compact.save(on).then(() => { if (page && !page.gone) compact.tick(); },
        (e) => { if (page && !page.gone) page.fail("Compact view not changed: " + e.message); });
    }, true);
    rows[rows.length - 1].after(row);
    return true;
  },
};
