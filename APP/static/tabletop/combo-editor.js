// The dialog that builds one combo: a button that runs several buttons and rolls in order.
import {SECTIONS, sectionOf} from "./entries.js?v=tablelook1";
import {icon} from "./dom.js?v=tablelook1";

const MAX_STEPS = 8;
const DICE = /^[0-9d+\-\s]+(adv|dis)?$/i; // the server's own rule
const SWATCHES = ["#b3261e", "#d9822b", "#d9ad55", "#3f9d6b", "#2f8fa3", "#3b6fd1", "#7b4fc9", "#c2447e", "#6b7280"];
const slug = label => label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 28) || "combo";

/** save(combo) keeps it, save(null) deletes it; `combo` null starts a new one. */
export function editCombo({h, sheet, view, combo, save}) {
  const steps = (combo?.steps || []).map(step => ({...step}));
  const buttons = sheet().buttons.filter(b => b.kind !== "combo" && !b.copy_of);
  let color = combo?.color || SWATCHES[0], changed = false;
  const touch = () => { changed = true; error.textContent = ""; };
  const group = b => b.kind === "roll" ? "Roll" : SECTIONS.find(([key]) => key === sectionOf(b))[1];

  const name = h("input", {class: "input", maxlength: 40, value: combo?.label || "", placeholder: "Name of the combo", "aria-label": "Name", autocomplete: "off", oninput: touch});
  const colors = h("div", {class: "swatches", role: "group", "aria-label": "Colour"});
  const list = h("ol", {class: "steps"});
  const search = h("input", {type: "search", class: "input", placeholder: "Find a button to add", "aria-label": "Find a button to add", autocomplete: "off", oninput: drawPicks,
    onkeydown: event => { if (event.key === "Enter") { event.preventDefault(); picks.querySelector("button")?.click(); } }});
  const picks = h("div", {class: "picks"});
  const dice = h("input", {class: "input", placeholder: "2d6+3", "aria-label": "Dice, such as 1d20+5 or 1d20 adv", autocomplete: "off"});
  const diceLabel = h("input", {class: "input", placeholder: "Name of the roll (optional)", "aria-label": "Name of the roll", maxlength: 40, autocomplete: "off"});
  const error = h("p", {class: "editor-error", role: "alert"});
  const done = h("button", {type: "button", class: "btn btn-accent", onclick: () => store(false)}, "Save");
  const quit = () => { if (!changed || confirm("Discard your changes to this combo?")) dialog.close(); };

  function drawColors() {
    colors.replaceChildren(...SWATCHES.map(c => h("button", {type: "button", class: "swatch", "aria-pressed": String(c === color), "aria-label": `Colour ${c}`, style: {"--tint": c}, onclick: () => { color = c; touch(); drawColors(); }})),
      h("label", null, "Other ", h("input", {type: "color", value: color, oninput: event => { color = event.currentTarget.value; touch(); }})));
  }

  function drawSteps() {
    list.replaceChildren(...steps.map((step, i) => {
      const row = view().byId.get(step.button), title = step.roll ? step.label || "Roll" : row?.label || "A button this character no longer has";
      const move = by => { steps.splice(i + by, 0, ...steps.splice(i, 1)); touch(); drawSteps(); };
      const tool = (what, sign, off, onclick) => h("button", {type: "button", class: "icon-btn", disabled: off, "aria-label": `${what} step ${i + 1}`, onclick}, icon(sign));
      return h("li", null, h("span", null, title, h("small", null, step.roll || (row ? group(row) : step.button))),
        i > 0 && row?.kind === "combat" && h("label", null, h("input", {type: "checkbox", checked: step.same_target, onchange: event => { step.same_target = event.currentTarget.checked; touch(); }}), "Same target"),
        tool("Move up", "up", !i, () => move(-1)), tool("Move down", "down", i === steps.length - 1, () => move(1)), tool("Remove", "trash", false, () => { steps.splice(i, 1); touch(); drawSteps(); }));
    }));
  }

  function drawPicks() {
    const query = search.value.trim().toLowerCase();
    picks.replaceChildren(...buttons.filter(b => `${b.label} ${group(b)}`.toLowerCase().includes(query)).slice(0, 80)
      .map(b => h("button", {type: "button", onclick: () => add({button: b.id, same_target: true})}, b.label, h("small", null, group(b)))));
  }

  function add(step) {
    if (steps.length >= MAX_STEPS) { error.textContent = `A combo can have at most ${MAX_STEPS} steps.`; return false; }
    steps.push(step); touch(); drawSteps();
    return true;
  }

  function addDice() {
    const expression = dice.value.trim();
    if (!/\d/.test(expression) || !DICE.test(expression)) { error.textContent = `“${expression}” is not dice notation. Try 2d6+3 or 1d20 adv.`; dice.focus(); return; }
    if (add({roll: expression, label: diceLabel.value.trim()})) dice.value = diceLabel.value = "";
  }

  async function store(remove) {
    const label = name.value.trim();
    if (!remove && !(label && steps.length)) { error.textContent = label ? "Add at least one step." : "Give the combo a name."; return; }
    done.disabled = true;
    try {
      await save(remove ? null : {id: combo?.id || `custom:${slug(label)}-${Date.now().toString(36)}`, label, color, steps});
      dialog.close();
    } catch (problem) {
      const details = problem.body?.error?.details;
      error.textContent = [`Not saved: ${problem.message}`, ...(Array.isArray(details) ? details.slice(0, 3).map(d => `${(d.loc || []).join(".")}: ${d.msg}`) : [])].join("\n");
    } finally { done.disabled = false; }
  }

  const dialog = h("dialog", {class: "editor", "aria-label": combo ? `Edit ${combo.label}` : "New combo", onclose: () => dialog.remove(), oncancel: event => { event.preventDefault(); quit(); }},
    h("h2", null, combo ? "Edit combo" : "New combo"),
    h("div", {class: "editor-body"},
      h("div", null, name, colors, h("h3", null, `Steps, at most ${MAX_STEPS}`), list),
      h("div", null, h("h3", null, "Add a button"), search, picks, h("h3", null, "Add a dice roll"),
        h("form", {class: "setting", onsubmit: event => { event.preventDefault(); addDice(); }}, dice, diceLabel, h("button", {class: "btn"}, "Add roll")))),
    error,
    h("footer", null, combo && h("button", {type: "button", class: "btn btn-danger", onclick: () => store(true)}, "Delete combo"),
      h("button", {type: "button", class: "btn", onclick: quit}, "Cancel"), done));
  drawColors(); drawSteps(); drawPicks();
  document.body.append(dialog);
  dialog.showModal();
}
