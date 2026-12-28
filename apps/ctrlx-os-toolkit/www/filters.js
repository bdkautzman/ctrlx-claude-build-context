// Filters of the separated columns of the compact Logbook view (compact.js). The page has one filter for a whole group
// of them (with "Developer view" with a field for each, without it only one text for all), so each column gets its own
// button and a popup in the look of the page's ones. What is entered here goes into the page's requests together with
// the words of the search field (logbook.js): all column filters and words must match.
//
// Kept until the user leaves the page or switches the compact view off, like the search.

import { el, showDialog, token } from "./common.js";

// column -> the names of the Logbook API, as the page's own filters use them
const FIELDS = {
  code: ["mainDiagnosisCode"], detailedCode: ["detailedDiagnosisCode"],
  mainText: ["mainTitle"], detailedText: ["detailedTitle"], dynamicText: ["dynamicDescription"],
  entity: ["entity"], origin: ["dynamicSourceOrigin"], unit: ["systemUnit", "dynamicSourceUnitname"],
  file: ["dynamicSourceFilename"], function: ["dynamicSourceFunctionname"], line: ["dynamicSourceLinenumber"],
};
// the lists the page offers in its "Source" filter
const LISTS = { entity: "fields/R_ENTITY", origin: "fields/R_ORIGIN", unit: "units" };
const FUNNEL = '<svg viewBox="0 0 20 20" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true">' +
  '<path d="M3 3h14l-5.5 7v7l-3-2v-5z"/></svg>';

const texts = (value) => value.split("|").map((text) => text.trim()).filter(Boolean);

export const filters = {
  values: new Map(),                       // column -> what the user entered
  onChange: null,                          // the entries have to be read again
  root: null,                              // where the popup goes: () => a shadow root with DIALOG_CSS

  // One condition per filtered column; "a | b": one of them.
  conditions() {
    return [...this.values].map(([id, value]) => ({ $or: texts(value).flatMap((text) => FIELDS[id].map((field) => ({ [field]: text }))) }));
  },

  set(id, value) {
    if (texts(value).length) this.values.set(id, value.trim()); else this.values.delete(id);
    if (this.onChange) this.onChange();
  },

  // The button for a column's header, or null. like: a filter button of the page, to look the same.
  button(id, name, like) {
    if (!FIELDS[id]) return null;
    const active = this.values.has(id);
    const button = like ? like.cloneNode(true) : el("button", { type: "button" });
    for (const attribute of ["aria-describedby", "cdk-describedby-host", "aria-expanded", "id"]) button.removeAttribute(attribute);
    button.classList.remove("cdk-focused", "cdk-mouse-focused", "cdk-program-focused", "cdk-keyboard-focused");
    const icon = button.querySelector("mat-icon");
    if (icon) {
      icon.className = "mat-icon notranslate mat-icon-no-color " +
        (active ? "ctrlxFilterIcon ctrlx-ic-filter-fully-filled ctrlx-ic" : "filterIcon bosch-ic-filter Bosch-Ic");
    } else button.innerHTML = FUNNEL;
    button.classList.toggle("otk-active", active);
    button.setAttribute("aria-label", "Filter " + name);
    button.setAttribute("aria-pressed", String(active));
    button.setAttribute("aria-haspopup", "dialog");
    button.title = active ? "Filter: " + this.values.get(id) : "Filter " + name;
    button.addEventListener("click", (ev) => { ev.stopPropagation(); this.open(id, name, button); });
    return button;
  },

  open(id, name, button) {
    const root = this.root && this.root();
    if (!root || root.querySelector("dialog")) return;
    const before = this.values.get(id) || "", list = el("datalist", { id: "suggestions" });
    const input = el("input", { type: "text", placeholder: "Enter text", autocomplete: "off", spellcheck: "false", "aria-label": name });
    input.value = before;
    const reset = el("button", { type: "button", text: "Reset", disabled: !before });
    const { dialog, apply } = showDialog(root, "Enter search text in the '" + name + "' column",
      [el("label", {}, el("span", { text: name }), input), list,
        el("p", { class: "hint", text: "One of several texts: separate them with |" })],
      [reset], button, async () => this.set(id, input.value), button);
    input.addEventListener("input", () => { apply.disabled = input.value.trim() === before; });
    reset.addEventListener("click", () => { dialog.close(); this.set(id, ""); });
    input.focus();
    input.select();
    if (LISTS[id]) this.suggest(id, input, list);
  },

  async suggest(id, input, list) {
    try {
      const answer = await fetch("/logbook/api/v2/" + LISTS[id], { headers: { Authorization: "Bearer " + token() } });
      if (!answer.ok) return;
      list.replaceChildren(...(await answer.json()).map((value) => el("option", { value: String(value) })));
      input.setAttribute("list", list.id);
    } catch (e) { /* without suggestions */ }
  },
};
