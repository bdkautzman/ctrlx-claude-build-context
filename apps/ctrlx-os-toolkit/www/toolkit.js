// The page behind Settings > Toolkit: the optional features of this app with their switches, in the look of the ctrlX
// page Network Discovery. The ctrlX UI shows it in a frame of its shell (manifest: menus.settings, target "embedded");
// a frame of the same origin has the user's token.

import { DIALOG_CSS, api, el, showDialog } from "./common.js";
import { writeRateDialog } from "./storage.js";

const POLL_MS = 5000;
const FEATURES = [
  { id: "dataLayer", name: "Data Layer tools",
    text: "Adds a search for nodes to the toolbar of the Data Layer page (Settings > Data Layer), and the button New node, which creates " +
      "nodes in the Key Value Database app while that app is running." },
  { id: "logbook", name: "Logbook tools",
    text: "Adds a search over all entries to the Logbook (Diagnostics > Logbook, History), and a compact view with one line per entry and a " +
      "column and filter for each field.",
    dialog: compactDialog },
  { id: "storage", name: "Storage write rate",
    text: "Shows on the Storage page (Settings > Storage) how much is written to each USB stick and SD card since the device was switched on, " +
      "rated as low, medium or high.",
    dialog: writeRateDialog },
];

const $ = (selector) => document.querySelector(selector);
const root = $("#dialogs").attachShadow({ mode: "open" });
let unread = false;                        // the message shown is about load()
let turn = 0;                              // a slow answer from before a change must not undo what is shown

// Fonts and icons of the ctrlX UI around this page; without it (opened on its own) the system's font.
function look() {
  let links = [];
  try { if (parent !== self) links = [...parent.document.querySelectorAll("link[rel=stylesheet]")].map((l) => l.href); }
  catch (e) { /* another origin */ }
  links = [...new Set(links)].filter((href) => new URL(href).origin === location.origin);
  for (const href of links) document.head.prepend(el("link", { rel: "stylesheet", href }));       // first: this page's styles win
  return links.length > 0;
}
const shell = look();
const icon = (node, name, plain) => { if (shell) node.classList.add("bosch-ic-" + name); else node.textContent = plain; return node; };

function fail(message) {
  $("#error").textContent = message;
  $("#error").hidden = !message;
}

function build() {
  root.append(el("style", { text: DIALOG_CSS }));
  for (const f of FEATURES) {
    f.toggle = el("button", { type: "button", role: "switch", class: "switch", "aria-label": f.name, "aria-checked": "false", disabled: true });
    f.toggle.addEventListener("click", () => change(f));
    const settings = el("td", { class: "center" });
    if (f.dialog) {
      f.gear = el("button", { type: "button", class: "gear", title: "Settings", "aria-label": "Settings of " + f.name, disabled: true },
        icon(el("span", { class: "icon", "aria-hidden": "true" }), "settings-editor", "\u2699"));
      f.gear.addEventListener("click", () => { if (!root.querySelector("dialog")) f.dialog(root, f.gear, () => load()); });
      settings.append(f.gear);
    }
    $("tbody").append(el("tr", {}, el("td", { class: "name", text: f.name }), el("td", { class: "center" }, f.toggle),
      el("td", { class: "description", text: f.text }), settings));
  }
}

async function change(f) {
  const on = f.toggle.getAttribute("aria-checked") !== "true", mine = ++turn;
  f.busy = f.toggle.disabled = true;
  fail("");
  let problem = "";
  try { await api("PUT", "/features", { [f.id]: on }); }
  catch (e) { problem = f.name + " not changed: " + e.message; }
  f.busy = false;
  if (mine === turn) await load();
  if (problem) { unread = false; fail(problem); }
  if (!f.toggle.disabled && (document.activeElement === document.body)) f.toggle.focus();
}

async function load() {
  const mine = ++turn;
  try {
    const [status, features] = await Promise.all([api("GET", "/status"), api("GET", "/features")]);
    if (mine !== turn) return;
    for (const f of FEATURES) {
      const on = features[f.id];
      f.toggle.setAttribute("aria-checked", String(on));
      f.toggle.disabled = !!f.busy || !status.canConfigure;
      if (f.gear) f.gear.disabled = !on || !status.canConfigure;
    }
    if (unread) fail("");                  // the message of a change that failed stays
    unread = false;
  } catch (e) {
    if (mine !== turn) return;
    unread = true;
    for (const f of FEATURES) f.toggle.disabled = true;
    fail(e.message);
  }
}

// The compact view of the Logbook: the same setting as in the gear of the Logbook page.
async function compactDialog(root, opener, onSaved) {
  const input = el("input", { type: "checkbox", role: "switch", disabled: true });
  const { dialog, apply, fail: problem } = showDialog(root, "Settings", [
    el("label", { class: "switch" }, input, el("span", { text: "Compact view" })),
    el("p", { class: "hint", style: "margin-top:8px", text: "One line per entry, click an entry for all its details. For all users of the device." })],
  [], opener, async () => {
    await api("PUT", "/logbook/settings", { compact: input.checked });
    onSaved();
  });
  try {
    const stored = (await api("GET", "/logbook/settings")).compact;
    input.checked = stored;
    input.disabled = false;
    input.addEventListener("change", () => { apply.disabled = input.checked === stored; });
    if (dialog.open) input.focus();
  } catch (e) { problem(e); }
}

build();
load().then(() => { document.body.dataset.uiReady = "true"; });
setInterval(() => { if (!document.hidden && !root.querySelector("dialog") && !FEATURES.some((f) => f.busy)) load(); }, POLL_MS);
