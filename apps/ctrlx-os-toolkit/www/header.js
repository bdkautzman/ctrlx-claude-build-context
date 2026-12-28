// Adds controls to three pages of the ctrlX web interface: Data Layer (datalayer.js), Logbook (logbook.js) and Storage
// (storage.js). Each is a feature that can be switched off in settings.json (<feature>.enabled), asked when its page opens.
//
// Loaded by the ctrlX UI on EVERY page of its shell, for every user (manifest uiExtensions.header: a module script and
// one <ctrlx-os-toolkit-header> in the page header). It runs inside the ctrlX page with the user's token, so:
//   * on other pages it only compares the address, and without a role of this app it does nothing either
//   * own Shadow DOM, texts only through textContent, no third-party code
//   * nothing here may throw into the ctrlX page
//
// Placement: into the free space of the page's own toolbar (TOOLBAR of the two classes). Those are internal elements of
// ctrlX OS 4.6, not an interface: when an update renames them, or the space is too narrow, the same controls open in a
// panel below an icon in the page header instead.

import { APP, CSS, api, el, level, searchIcon } from "./common.js";
import { DataLayerTools } from "./datalayer.js";
import { LogbookTools } from "./logbook.js";
import { StorageTools } from "./storage.js";

const PAGES = [DataLayerTools, LogbookTools, StorageTools];
const CHECK_MS = 500;                      // the ctrlX UI changes pages without loading a new document
const RETRY_MS = 5000;                     // the app does not answer (it may be starting)
const GRACE_MS = 5000;                     // a page builds its toolbar after its first requests

// The page behind Settings > Toolkit is shown by the ctrlX UI in a frame, without the "Settings > ..." of its own pages in the
// header: added here in the same elements. The UI's own link in the menu changes the page without loading everything anew.
const CRUMBS = "rexroth-header-title .crumbs", FRAME = "/frame/" + APP;
function breadcrumb() {
  const box = document.querySelector(CRUMBS), own = document.querySelector("." + APP + "-crumb");
  if (!location.pathname.startsWith(FRAME)) {
    for (const e of document.querySelectorAll("." + APP + "-crumb")) e.remove();
    return;
  }
  if (!box || own || box.textContent.trim()) return;
  const scoped = (node) => {                                   // Angular's marks: the page's styles apply
    for (const { name } of box.attributes) if (name.startsWith("_ngcontent")) node.setAttribute(name, "");
    return node;
  };
  const link = scoped(el("a", { href: "/settings", text: "Settings" }));
  link.addEventListener("click", (ev) => {
    const menu = [...document.querySelectorAll('a[href="/settings"]')].find((a) => a !== link);
    if (menu) { ev.preventDefault(); menu.click(); }
  });
  box.append(scoped(el("div", { class: "crumb " + APP + "-crumb" }, link)), scoped(el("span", { class: "title " + APP + "-crumb", text: "Toolkit" })));
}

class HeaderExtension extends HTMLElement {
  connectedCallback() {
    this.style.display = "none";
    this.timer = setInterval(() => this.place(), CHECK_MS);
    this.place();
  }

  disconnectedCallback() {
    clearInterval(this.timer);
    this.leave();
  }

  leave() {
    if (!this.tools) return;
    if (this.tools.leave) this.tools.leave();
    this.tools.host.remove();
    this.tools = this.page = null;
    this.style.display = "none";
  }

  build(page) {
    this.page = page;
    this.since = Date.now();
    this.tools = new page();
    if (!page.TOOLBAR) return;
    const root = this.shadowRoot || this.attachShadow({ mode: "open" });
    this.icon = el("button", { type: "button", class: "icon", title: page.LABEL, "aria-label": page.LABEL,
      "aria-expanded": "false" }, searchIcon());
    this.panel = el("div", { class: "panel", hidden: true });
    this.tools.onOpen = () => { this.panel.hidden = true; this.icon.setAttribute("aria-expanded", "false"); };
    this.icon.addEventListener("click", () => this.toggle(this.panel.hidden));
    this.panel.addEventListener("keydown", (ev) => { if (ev.key === "Escape") this.toggle(false); });
    root.replaceChildren(el("style", { text: CSS }), this.icon, this.panel);
  }

  // Is the feature of this page switched on? Until the answer is there the page stays as it is.
  async ask(page) {
    this.asked = page;
    this.enabled = false;
    try {
      const features = await api("GET", "/features");
      if (this.asked === page) this.enabled = !!features[page.FEATURE];
    } catch (e) {
      setTimeout(() => { if (this.asked === page) this.asked = null; }, RETRY_MS);
    }
  }

  toggle(open) {
    this.panel.hidden = !open;
    this.icon.setAttribute("aria-expanded", String(open));
    if (open) this.tools.input.focus(); else this.icon.focus();
  }

  place() {
    try {
      breadcrumb();
      const page = PAGES.find((p) => location.pathname.startsWith(p.PATH));
      if (!page || !level()) {
        this.asked = null;
        return this.leave();
      }
      if (this.asked !== page) this.ask(page).then(() => { if (this.enabled) this.place(); });
      if (!this.enabled) return this.leave();
      if (page.watch) page.watch();
      if (!page.present()) return this.leave();
      if (this.page !== page) {
        this.leave();
        this.build(page);
      }
      if (!page.TOOLBAR) return this.tools.tick();
      if (this.tools.modalOpen()) return;                     // moving it would close the dialog
      if (this.tools.tick) this.tools.tick();
      const host = this.tools.host, bar = document.querySelector(page.TOOLBAR);
      const inBar = !!bar && host.parentNode === bar;
      const width = bar ? bar.getBoundingClientRect().width : 0;
      if (width >= (inBar ? page.KEEP_WIDTH : page.PLACE_WIDTH)) {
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
      try { this.leave(); } catch (e2) { /* nothing left to do */ }
      console.warn(APP + ": header extension stopped", e);
    }
  }
}

if (!customElements.get(APP + "-header")) customElements.define(APP + "-header", HeaderExtension);
