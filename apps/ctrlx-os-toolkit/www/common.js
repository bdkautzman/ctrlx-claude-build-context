// Shared by the parts of the header extension (header.js): DOM helpers, styles, the user's role, the app's API.

export const APP = "ctrlx-os-toolkit";
const API = "/" + APP + "/api/v1";
const SCOPES = { "rexroth-device.all.rwx": 3, [APP + ".web.all.rw"]: 3, [APP + ".web.operate.x"]: 2, [APP + ".web.all.r"]: 1 };

export const CSS = `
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
@media (max-width: 480px) { form { grid-template-columns: 1fr; } }.search.active input { border: 2px solid #007bc0; background: #e8f1ff; padding: 0 142px 0 33px; }
.search .state { position: absolute; right: 38px; top: 0; line-height: 36px; font-size: .85em; color: #00629a; pointer-events: none; }
.search .clear { position: absolute; right: 2px; top: 2px; width: 32px; height: 32px; border: 0; background: none; cursor: pointer; }
.search .clear:hover { color: #007bc0; }
input[type=search]::-webkit-search-cancel-button { display: none; }`;

const SVG = "http://www.w3.org/2000/svg";

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "text") node.textContent = value;
    else if (key in node && typeof value !== "string") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
}

export function searchIcon() {
  const svg = document.createElementNS(SVG, "svg"), path = document.createElementNS(SVG, "path");
  svg.setAttribute("viewBox", "0 0 20 20");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", "M13 8a5 5 0 1 1-10 0a5 5 0 0 1 10 0M12 12l5 5");
  svg.append(path);
  return svg;
}

export const token = () => sessionStorage.getItem("idm_token") || "";

// The user's level in this app (0 none, 1 view, 2 operate, 3 configure): only to show the right controls, the app
// checks every request itself.
export function level() {
  try {
    const part = token().split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const scope = JSON.parse(atob(part)).scope || [];
    return Math.max(0, ...(Array.isArray(scope) ? scope : String(scope).split(" ")).map((s) => SCOPES[s] || 0));
  } catch (e) { return 0; }
}

export async function api(method, path, body, signal) {
  const res = await fetch(API + path, {
    method, signal, body: body ? JSON.stringify(body) : undefined,
    headers: { Authorization: "Bearer " + token(), ...(body ? { "Content-Type": "application/json" } : {}) } });
  const data = await res.json().catch(() => null);
  if (!res.ok || !data) {
    const error = new Error((data && data.title) || "ctrlX OS Toolkit does not answer (HTTP " + res.status + ")");
    error.details = (data && data.errors) || [];
    throw error;
  }
  return data;
}

// ---- dialogs in the look of the ctrlX ones (measured in the Logbook's settings dialog, ctrlX OS 4.6) ------------------
export const DIALOG_CSS = `
* { box-sizing: border-box; }
[hidden] { display: none !important; }
:host { font: 400 16px/24px Bosch-Sans, sans-serif; color: #000; }
button, input, select { font: inherit; color: inherit; }
dialog { width: min(640px, calc(100vw - 32px)); max-height: calc(100vh - 32px); overflow: auto; padding: 24px 32px 32px; border: 0;
  color: #000; background: #fff; box-shadow: 0 0 8px rgba(0,0,0,.25); }
dialog::backdrop { background: rgba(113,118,124,.25); backdrop-filter: blur(4px); }
h2 { margin: 0 32px 16px 0; font-size: 24px; line-height: 30px; font-weight: 700; }
.close { position: absolute; right: 0; top: 0; width: 48px; height: 48px; padding: 12px; border: 0; background: none; cursor: pointer; }
.close:hover, .close:active { color: #007bc0; }
.close svg { display: block; width: 24px; height: 24px; fill: none; stroke: currentColor; stroke-width: 1.4; }
p { margin: 0 0 16px; }
.hint { font-size: 13px; line-height: 19.5px; }
.fields { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }
label { position: relative; display: block; height: 48px; background: #e0e2e5; }
label:hover { background: #c1c7cc; }
label span { position: absolute; left: 16px; top: 5px; font-size: 12px; line-height: 15px; pointer-events: none; z-index: 1; }
input, select { width: 100%; height: 48px; padding: 18px 16px 5px; border: 0; border-bottom: 1px solid transparent; border-radius: 0;
  background: none; line-height: 24px; }
input { border-bottom-color: #71767c; appearance: textfield; }
input::-webkit-inner-spin-button { display: none; }
input:focus { outline: 0; border-bottom: 2px solid #007bc0; }
select { appearance: none; padding-right: 48px; cursor: pointer;
  background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='24' viewBox='0 0 24 24' fill='none' stroke='%23000' stroke-width='1.4'%3E%3Cpath d='M4 8l8 8 8-8'/%3E%3C/svg%3E") no-repeat right 12px center / 24px; }
@supports (appearance: base-select) {
  select, ::picker(select) { appearance: base-select; }
  select::picker-icon { display: none; }
  ::picker(select) { border: 0; padding: 0; background: #fff; box-shadow: 0 0 8px rgba(0,0,0,.25); font: 400 16px/24px Bosch-Sans, sans-serif; }
  option { height: 48px; padding: 0 16px; align-items: center; }
  option:hover { background: #e0e2e5; }
  option:checked { background: #007bc0; color: #fff; }
  option::checkmark { display: none; }
}
:focus-visible { outline: 2px solid #007bc0; outline-offset: 1px; }
.error { color: #ed0007; white-space: pre-line; }
.actions { display: flex; justify-content: flex-end; gap: 16px; margin-top: 24px; }
.actions button { height: 48px; padding: 0 15px; border: 1px solid #007bc0; background: #fff; color: #007bc0; cursor: pointer; }
.actions button:hover { background: #d1e4ff; }
.actions .primary { background: #007bc0; color: #fff; }
.actions .primary:hover { background: #00629a; }
.actions .primary:disabled { border-color: #c1c7cc; background: #c1c7cc; color: #656a6f; cursor: default; }
@media (max-width: 480px) { .fields { grid-template-columns: 1fr; } }
.switch { display: flex; align-items: center; gap: 8px; height: 24px; background: none; cursor: pointer; }
.switch:hover { background: none; }
.switch span { position: static; font-size: 16px; line-height: 24px; }
.switch input { appearance: none; flex: none; width: 48px; height: 24px; margin: 0; padding: 0; border: 0; border-radius: 12px; cursor: pointer;
  background: radial-gradient(circle at 12px 12px, #fff 5.5px, transparent 6px) #8a9097; }
.switch input:checked { background: radial-gradient(circle at 36px 12px, #fff 5.5px, transparent 6px) #007bc0; }
.switch input:disabled { opacity: .4; cursor: default; }
.switch input:focus { border: 0; }
.actions .left { margin-right: auto; }
.actions button:disabled:not(.primary) { opacity: .4; cursor: default; }
dialog.popup { width: min(530px, calc(100vw - 32px)); margin: 0; padding: 16px; overflow: visible; }
dialog.popup::backdrop { background: none; backdrop-filter: none; }
.popup h2 { margin: 0 0 16px; font-size: 16px; line-height: 24px; }
.popup .hint { margin: 8px 0 0; }`;

// Title, content, Apply (disabled until the caller enables it) and Cancel; more: buttons for the left side. onApply may
// throw: the dialog stays and shows why. opener gets the focus back. below: a popup below this element (like the page's filters),
// closed by a click outside.
export function showDialog(root, title, content, more, opener, onApply, below = null) {
  const error = el("p", { class: "error hint", role: "alert", hidden: true });
  const apply = el("button", { type: "submit", class: "primary", text: "Apply", disabled: true });
  const cancel = el("button", { type: "button", text: "Cancel" });
  const close = el("button", { type: "button", class: "close", "aria-label": "Close dialog" });
  close.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4l16 16M20 4L4 20"/></svg>';
  for (const button of more) button.classList.add("left");
  const form = el("form", { novalidate: "" }, ...content, error, el("div", { class: "actions" }, ...more, apply, cancel));
  const dialog = el("dialog", { "aria-labelledby": "title" }, el("h2", { id: "title", text: title }), close, form);
  const fail = (e) => {
    error.textContent = [e.message, ...(e.details || [])].join("\n");
    error.hidden = false;
  };
  for (const button of [close, cancel]) button.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    dialog.remove();
    if (opener.isConnected) opener.focus();
  });
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (apply.disabled) return;
    apply.disabled = error.hidden = true;
    try {
      await onApply();
      dialog.close();
    } catch (e) {
      fail(e);
      apply.disabled = false;
    }
  });
  root.append(dialog);
  if (below) {
    close.remove();
    dialog.classList.add("popup");
    dialog.addEventListener("mousedown", (ev) => {
      const box = dialog.getBoundingClientRect();
      if (ev.clientX < box.left || ev.clientX > box.right || ev.clientY < box.top || ev.clientY > box.bottom) dialog.close();
    });
  }
  dialog.showModal();
  if (below) {
    const at = below.getBoundingClientRect(), place = (start, size, all) => Math.max(8, Math.min(start, all - size - 8)) + "px";
    dialog.style.left = place(at.left, dialog.offsetWidth, innerWidth);
    dialog.style.top = place(at.bottom + 8, dialog.offsetHeight, innerHeight);
  }
  return { dialog, apply, fail };
}
