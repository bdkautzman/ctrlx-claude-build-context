// Write rate of removable media on the cards of the ctrlX Storage page (/storage/storage), and its settings behind a
// gear in the page's header. Placed by header.js.
//
// The app counts (storage_writes.py), this only shows it. The rows on the cards and the gear are copies of the page's
// own elements, so they look the same. The element names belong to ctrlX OS 4.6, they are no interface: without them
// the page stays as it is.

import { APP, DIALOG_CSS, api, el, level, showDialog } from "./common.js";

const HEADER = "rexroth-page-header .page-actions", CARD = "rexroth-media-tile", ROW = APP + "-writes", GEAR = APP + "-gear";
const POLL_MS = 10000;
const SIZES = { kB: 1024, MB: 1024 ** 2, GB: 1024 ** 3 }, PERIODS = { second: 1, minute: 60, hour: 3600, day: 86400 };
const SHORT = { second: "s", minute: "min", hour: "h", day: "day" };
const LEVELS = { low: ["Low", "#e2f5e7", "#00884a"], medium: ["Medium", "#ffefd1", "#c37a00"], high: ["High", "#ffecec", "#ed0007"] };

const unitOf = ({ size, per }) => size + "/" + SHORT[per];
const bytesPerSecond = ({ size, per }) => SIZES[size] / PERIODS[per];

// 3 digits are enough: 0.0123, 1.23, 1,234
function number(value) {
  if (!value) return "0";
  if (value < 0.001) return "< 0.001";
  return value.toLocaleString(undefined, value >= 100 ? { maximumFractionDigits: 0 } : { maximumSignificantDigits: 3 });
}

function amount(bytes) {
  const unit = bytes >= SIZES.GB ? "GB" : bytes >= SIZES.MB ? "MB" : "kB";
  return number(bytes / SIZES[unit]) + " " + unit;
}

function duration(seconds) {
  const minutes = Math.floor(seconds / 60), hours = Math.floor(minutes / 60), days = Math.floor(hours / 24);
  return days ? days + " d " + hours % 24 + " h" : hours ? hours + " h " + minutes % 60 + " min" : minutes ? minutes + " min" : seconds + " s";
}

export class StorageTools {
  static FEATURE = "storage";
  static PATH = "/storage/storage";
  static TOOLBAR = null;                   // nothing to place: header.js only calls tick() and leave()
  static present() { return !!document.querySelector("rexroth-storage"); }

  constructor() {
    this.host = el("div", { class: APP + "-tools" });
    this.root = this.host.attachShadow({ mode: "open" });
    this.root.append(el("style", { text: DIALOG_CSS }));
    // the ctrlX page must not take the keys typed here for shortcuts
    for (const type of ["keydown", "keyup", "keypress"]) this.host.addEventListener(type, (ev) => ev.stopPropagation());
    document.body.append(this.host);
    this.asked = 0;
  }

  // Called by header.js again and again: the page builds its cards anew when a medium comes, goes or changes.
  tick() {
    this.gear();
    if (!document.hidden && Date.now() - this.asked > POLL_MS) this.load();
    for (const card of document.querySelectorAll(CARD)) this.show(card);
  }

  leave() {
    this.gone = true;
    for (const own of document.querySelectorAll("." + GEAR + ", ." + ROW)) own.remove();
  }

  async load() {
    this.asked = Date.now();
    let data;
    try { data = await api("GET", "/storage/writes"); }
    catch (e) { data = { available: false, error: e.message, devices: {} }; }
    if (this.gone) return;
    this.data = data;
    for (const card of document.querySelectorAll(CARD)) this.show(card);
  }

  // The internal storage has no "/dev/..." on its card: only removable media get the row.
  show(card) {
    const name = [...card.querySelectorAll("label")].map((l) => /^\/dev\/(\S+)$/.exec(l.textContent.trim())).find(Boolean);
    let row = card.querySelector("." + ROW);
    if (!name || !this.data) return row && row.remove();
    if (!row) {
      const first = card.querySelector(".details bci-label-value-pair");
      if (!first || first.parentNode.children.length !== 2) return;
      row = first.parentNode.cloneNode(true);
      row.classList.add(ROW);
      first.parentNode.parentNode.append(row);
    }
    const [rate, total] = row.children, device = this.data.available ? this.data.devices[name[1]] : null;
    const state = JSON.stringify([device, this.data.error, unitOf(this.data)]);
    if (row.state === state) return;
    row.state = state;
    const fill = (pair, label, ...content) => {
      pair.querySelector("label").textContent = label;
      pair.querySelector(".value").replaceChildren(...content);
    };
    if (!device) {
      fill(rate, "Average write rate", "Not available");
      fill(total, "Written", "–");
      row.title = this.data.error || "The device has no write counter for this medium.";
      return;
    }
    const [text, back, color] = LEVELS[device.level];
    fill(rate, "Average write rate", number(device.rate) + " " + unitOf(this.data) + " ",
      el("span", { class: ROW + "-level", text, style: "display:inline-block;margin-left:8px;padding:0 8px;font-size:12px;line-height:19px;" +
        "border-left:4px solid " + color + ";background:" + back }));
    fill(total, "Written", amount(device.writtenBytes));
    row.title = amount(device.writtenBytes) + " written in " + duration(device.seconds) + ", since " +
      (device.sincePowerOn ? "the device was switched on." : "the medium was plugged in.");
  }

  // The gear like the one of the Logbook: a copy of the button that is there, with another icon. Only who may configure.
  gear() {
    const actions = document.querySelector(HEADER);
    if (level() < 3 || !actions || actions.querySelector("." + GEAR)) return;
    const model = actions.querySelector("button"), icon = model && model.querySelector("mat-icon");
    if (!icon) return;
    const button = model.cloneNode(false), own = icon.cloneNode(false);
    button.removeAttribute("id");
    button.disabled = false;
    button.classList.add(GEAR);
    button.title = "Settings";
    button.setAttribute("aria-label", "Settings of the write rate");
    own.className = "mat-icon notranslate bosch-ic-settings Bosch-Ic mat-icon-no-color";
    for (const name of ["fontset", "data-mat-icon-namespace"]) own.removeAttribute(name);
    for (const name of ["fonticon", "data-mat-icon-name"]) own.setAttribute(name, "bosch-ic-settings");
    button.append(own);
    button.addEventListener("click", () => writeRateDialog(this.root, button, () => this.load()));
    actions.append(button);
  }
}

// The dialog behind the gear; also opened from the Toolkit page (toolkit.js).
export async function writeRateDialog(root, gear, onSaved) {
  if (root.querySelector("dialog")) return;
  const choice = (label, name, values) => {
    const select = el("select", { name, "aria-label": label }, ...values.map((value) => el("option", { value, text: value })));
    return [el("label", {}, el("span", { text: label }), select), select];
  };
  const limit = (name) => {
    const text = el("span"), input = el("input", { type: "number", name, min: "0", step: "any", required: true, autocomplete: "off" });
    return [el("label", {}, text, input), input, text];
  };
  const [sizeField, size] = choice("Unit", "size", Object.keys(SIZES)), [perField, per] = choice("Per", "per", Object.keys(PERIODS));
  const [mediumField, medium, mediumText] = limit("mediumFrom"), [highField, high, highText] = limit("highFrom");
  const levels = el("p", { class: "hint", role: "status" });
  const { apply, dialog, fail } = showDialog(root, "Settings", [el("p", { text: "Write rate of removable media" }),
    el("div", { class: "fields" }, sizeField, perField, mediumField, highField), levels,
    el("p", { class: "hint", text: "The rate is the average since the device was switched on, or since the medium was plugged in if that was later." })],
  [], gear, async () => {
    await api("PUT", "/storage/settings", values());
    onSaved();
  });

  const unit = () => ({ size: size.value, per: per.value });
  const values = () => ({ ...unit(), mediumFrom: medium.valueAsNumber, highFrom: high.valueAsNumber });
  const speeds = new Map();              // limits in bytes/s, so changing the unit keeps their meaning without rounding on
  let stored = null;
  const update = () => {
    const now = values(), name = unitOf(now), valid = now.mediumFrom > 0 && now.highFrom > now.mediumFrom;
    mediumText.textContent = "Medium from (" + name + ")";
    highText.textContent = "High from (" + name + ")";
    levels.textContent = valid ? "Low: below " + number(now.mediumFrom) + " " + name + ". Medium: from " + number(now.mediumFrom) +
      " " + name + ". High: from " + number(now.highFrom) + " " + name + "." : "High has to start above Medium, and both above 0.";
    levels.classList.toggle("error", !valid);
    apply.disabled = !valid || !stored || JSON.stringify(now) === JSON.stringify(stored);
  };
  for (const input of [medium, high]) {
    input.addEventListener("input", () => { speeds.set(input, input.valueAsNumber * bytesPerSecond(unit())); update(); });
  }
  for (const select of [size, per]) {
    select.addEventListener("change", () => {
      for (const [input, speed] of speeds) if (speed > 0) input.value = String(Number((speed / bytesPerSecond(unit())).toPrecision(4)));
      update();
    });
  }
  try {
    const read = await api("GET", "/storage/settings");
    size.value = read.size;
    per.value = read.per;
    for (const input of [medium, high]) {
      input.value = String(read[input.name]);
      speeds.set(input, read[input.name] * bytesPerSecond(read));
    }
    stored = values();
  } catch (e) { fail(e); }
  if (dialog.open) update();
}
