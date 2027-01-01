// The Set up tab: what a player decides before a fight. Every choice saves by itself.
import {SECTIONS, sectionOf} from "./entries.js?v=tablelook1";
import {relayed} from "./dom.js?v=tablelook1";
import {PoweringPicker} from "./powering_picker.js";

const NEXT = "Applies to fights started after this is saved.";
const REACTION_NOTES = {
  ask: "When you play this character at the table, the fight stops whenever one of its reactions can be used, and you choose Use or Pass. When the AI plays it, it reacts as Auto.",
  custom: "Most important first. When a reaction’s moment comes, it waits if one higher on the list can still answer the same attack (a hit, the damage); if that one can’t (no stamina left, damage too small), the lower one fires. Unticked reactions are never used; free triggers still happen. A reaction that answers only your marked creature keeps your Reaction for it (while it stands) from those ranked below it.",
  auto: "Auto uses a reaction when its trigger comes up, but keeps your Reaction for a damage soak or reduction (like Stamina Guard) instead of spending it on one that fires before the attack roll or only strikes back. An answer that stops all of the damage goes first. While a creature bearing your mark stands, a reaction that answers only that creature keeps your Reaction for it. Choose My order to rank them yourself.",
};
const REACTIONS_NEXT = "Applies at once, also in a fight already under way.";
const REACTIONS_SAVED = {custom: "Your order is used from now on.", ask: "You’ll be asked at the table from now on.", auto: "Auto picks your reactions from now on."};

export function initSetup(page) {
  const {h, $, toast, url, send, sheet} = page;
  const root = $("panel-setup");
  let picker = null, find = "";

  const pick = (label, value, options, onchange) => h("select", {"aria-label": label, onchange: event => onchange(event.currentTarget.value)},
    options.map(([key, text]) => h("option", {value: key, selected: String(key) === String(value ?? "")}, text)));
  const line = (name, ...controls) => h("div", {class: "setting"}, h("span", null, name), ...controls);
  const part = (title, note, ...rows) => h("section", {class: "setup-part"}, h("h2", null, title), ...rows, note && h("p", {class: "muted"}, note));

  async function save(path, body, title, message) {
    root.inert = true;
    try {
      await send(url(path), body);
      await page.reloadSheet();
      toast("ok", title, message, 2200);
    } catch (error) {
      toast("error", "Not saved", error.message);
      draw(); // back to the saved choice
    } finally { root.inert = false; }
  }

  function reactions() {
    const plan = sheet().reaction_plan, choices = plan?.choices || [];
    if (!choices.length) return null;
    const saveAs = next => save("reactions", {mode: plan.mode, order: [], off: [], options: plan.options || {}, ...next}, "Reactions saved", REACTIONS_SAVED[next.mode || plan.mode]);
    const byId = new Map(choices.map(row => [row.id, row])), off = new Set(plan.off);
    const ids = [...plan.order, ...plan.off].filter(id => byId.has(id));
    const ranked = (list, without) => saveAs({mode: "custom", order: list.filter(id => !without.has(id)), off: list.filter(id => without.has(id))});
    const move = (id, step) => { const list = [...ids], at = list.indexOf(id); list.splice(at + step, 0, ...list.splice(at, 1)); ranked(list, off); };
    const kept = plan.mode === "custom" ? {order: plan.order, off: plan.off} : {};
    return part("Reactions", `${REACTION_NOTES[plan.mode] || REACTION_NOTES.auto} ${REACTIONS_NEXT}`,
      line("Use my Reaction by", pick("How your Reaction is used", plan.mode, [["auto", "Auto (recommended)"], ["custom", "My order"], ["ask", "Ask me"]],
        mode => saveAs({mode, order: mode === "custom" ? plan.order : []}))), // My order starts from Auto's own order
      plan.mode === "custom" && h("ol", {class: "ranking"}, ids.map((id, i) => h("li", {class: off.has(id) && "is-off"},
        h("span", null, byId.get(id).name, byId.get(id).when && h("small", null, byId.get(id).when)),
        h("button", {type: "button", class: "btn", disabled: !i, "aria-label": `Move ${byId.get(id).name} up`, onclick: () => move(id, -1)}, "↑"),
        h("button", {type: "button", class: "btn", disabled: i === ids.length - 1, "aria-label": `Move ${byId.get(id).name} down`, onclick: () => move(id, 1)}, "↓"),
        h("label", null, h("input", {type: "checkbox", checked: !off.has(id), onchange: () => { off.has(id) ? off.delete(id) : off.add(id); ranked(ids, off); }}), "Use")))),
      plan.mode !== "ask" && choices.filter(row => row.options?.length > 1).map(row => line(row.name,
        pick(`${row.name}: option`, row.option, row.options.map((text, i) => [i, text]), value => saveAs({...kept, options: {...plan.options, [row.id]: Number(value)}})))));
  }

  // Which pool pays: only a character of several Paths has a choice. The picks show at once and save together.
  function powering() {
    const {pools = [], choices = {}} = sheet().powering || {}, rows = Object.entries(choices);
    if (!rows.length) return null;
    const saved = Object.fromEntries(rows.map(([id, row]) => [id, row.pool]));
    if (picker && !picker.hasPending) picker.adopt(saved);
    picker ||= new PoweringPicker({choices: saved, post: next => send(url("powering"), {choices: next}), onRollback: draw,
      onSaved: () => { toast("ok", "Saved", "New fights use these pools.", 2200); clearTimeout(picker.reload); picker.reload = setTimeout(async () => { await picker.flush(); await page.reloadSheet(); }, 350); }, // the printed costs follow the pool
      toast: (message, ms) => toast("error", "Not saved", message, ms)});
    return part("Which pool pays", `${NEXT} A fight already under way keeps its pools.`,
      line("Set all to", pools.map(pool => h("button", {type: "button", class: "btn", onclick: () => { picker.setAll(pool); draw(); }}, pool))),
      rows.map(([id, row]) => line(row.name, pick(`Which pool pays for ${row.name}`, picker.choices[id] || row.pool, pools.map(pool => [pool, pool]), pool => picker.set(id, pool)))));
  }

  function companions() {
    const plan = sheet().summons || {}, brought = (plan.groups || []).filter(row => row.arrives !== "action" && row.max > 0), rides = "mount" in plan;
    if (!brought.length && !plan.tamer && !rides) return null;
    const counts = Object.fromEntries(brought.map(row => [row.group, row.count])), beasts = [...(plan.picked || [])];
    const store = mount => save("summons", {counts, ...(plan.tamer && {beasts: beasts.filter(Boolean)}), ...(rides && {mount: mount ?? plan.mount ?? ""})}, "Companions saved", "New fights use them.");
    return part("Companions", "These are with the character when a fight begins, on its side, and act right after its turn. A Bonus Action commands a group; uncommanded, they Dodge, except those that act by themselves. A creature an ability calls, like the Painted Beast, comes when that ability is used. " + NEXT,
      rides && line("Mount", pick("The mount the character starts the fight on", plan.mount, [["", "None (on foot)"], ...(plan.mounts || []).map(row => [row.key, row.name])], store)),
      brought.map(row => line(row.name, pick(`How many: ${row.name}`, row.count, Array.from({length: row.max + 1}, (_, n) => [n, n]), n => { counts[row.group] = Number(n); store(); }))),
      plan.tamer && Array.from({length: plan.beast_limit || 1}, (_, i) => line(`Beast ${i + 1}`,
        pick(`Beast ${i + 1}`, beasts[i], [["", "None"], ...(plan.beasts || []).map(row => [row.key, `${row.name} (CR ${row.cr})`])], key => { beasts[i] = key; store(); }))));
  }

  // ---------------------------------------------------------------- buttons
  const combos = () => sheet().buttons.filter(b => b.kind === "combo");
  const layout = () => ({hidden: [], pinned: [], ...sheet().layout});

  /** Save the character's combos and which buttons show; the sheet is drawn again from the server's answer. */
  async function saveButtons(list, next, message) {
    const saved = await send(url("buttons"), {layout: next, buttons: list.map(({id, label, color, steps}) => ({id, label, ...(color && {color}),
      steps: steps.map(step => step.button ? {button: step.button, same_target: step.same_target === true} : {roll: step.roll, ...(step.label && {label: step.label})})}))});
    sheet().buttons = [...sheet().buttons.filter(b => b.kind !== "combo"), ...saved.buttons];
    sheet().layout = saved.layout;
    await page.redraw();
    toast("ok", "Buttons saved", message, 2200);
  }

  async function edit(combo) {
    const {editCombo} = await import("./combo-editor.js?v=tablelook1");
    editCombo({...page, combo, save: async next => {
      const others = combos(), at = others.findIndex(b => b.id === combo?.id), {hidden, pinned} = layout();
      others.splice(at < 0 ? others.length : at, at < 0 ? 0 : 1, ...(next ? [next] : []));
      const gone = id => next || id !== combo.id;
      await saveButtons(others, {hidden: hidden.filter(gone), pinned: pinned.filter(gone)}, next ? `“${next.label}” is in the Combos section.` : "The combo is deleted.");
    }});
  }

  function buttons() {
    const {hidden, pinned} = layout();
    const toggle = async (key, id, on) => {
      const next = layout();
      next[key] = [...next[key].filter(x => x !== id), ...(on ? [id] : [])];
      try { await saveButtons(combos(), next, key === "pinned" ? on ? "Pinned above the sections." : "No longer pinned." : on ? "Hidden from the Fight tab." : "Shown on the Fight tab again."); }
      catch (error) { toast("error", "Not saved", error.message); draw(); }
    };
    const section = b => b.kind === "roll" ? "Checks and saves" : SECTIONS.find(([key]) => key === sectionOf(b))[1];
    const rows = sheet().buttons.filter(b => !b.copy_of && b.id !== "turn:end").map(b => h("tr", null, h("th", {scope: "row"}, b.label), h("td", null, section(b)),
      h("td", null, b.kind !== "roll" && h("input", {type: "checkbox", checked: !hidden.includes(b.id), "aria-label": `Show ${b.label}`, onchange: event => toggle("hidden", b.id, !event.currentTarget.checked)})),
      h("td", null, h("input", {type: "checkbox", checked: pinned.includes(b.id), "aria-label": `Pin ${b.label}`, onchange: event => toggle("pinned", b.id, event.currentTarget.checked)}))));
    const filter = () => { for (const row of rows) row.hidden = !row.textContent.toLowerCase().includes(find.toLowerCase()); };
    const search = h("input", {type: "search", class: "input", value: find, placeholder: "Find a button", "aria-label": "Find a button", oninput: () => { find = search.value; filter(); }});
    filter();
    return part("Buttons", "A pinned button stands above the sections of the Fight tab. A hidden one leaves the tab until you show it again.",
      combos().map(b => line(b.label, h("button", {type: "button", class: "btn", "aria-label": `Edit ${b.label}`, onclick: () => edit(b)}, "Edit"))),
      h("div", {class: "setting"}, h("span", null, "A combo runs several buttons and rolls in order with one press."), h("button", {type: "button", class: "btn btn-accent", onclick: () => edit(null)}, "New combo")),
      h("details", {open: Boolean(root.querySelector(".button-list")?.parentElement.open)}, h("summary", null, "Choose which buttons show"), search,
        h("table", {class: "button-list"}, h("thead", null, h("tr", null, ["Button", "Section", "Shown", "Pinned"].map(name => h("th", {scope: "col"}, name)))), h("tbody", null, rows))));
  }

  function character() {
    const appearance = window.TianxiaAppearance;
    const name = h("input", {class: "input", value: sheet().summary.name, "aria-label": "Name at the table"});
    return part("This character", relayed() ? "Everything else here is set on the computer the game runs on." : "An empty name brings back the sheet’s own name. New fights use the new name.",
      !relayed() && h("form", {class: "setting", onsubmit: event => { event.preventDefault(); void save("name", {display_name: name.value.trim() || null}, "Renamed", "New fights use the new name."); }},
        h("span", null, "Name at the table"), name, h("button", {class: "btn"}, "Rename")),
      line("App style", pick("App style (also changes the Factory and the table)", appearance.current().style,
        [["lacquer", "Night Lacquer"], ["celestial", "Celestial Court"], ["ember", "Ember Forge"], ["classic", "Classic light"]], value => appearance.setStyle(value))));
  }

  function draw() {
    root.replaceChildren(...(relayed() ? [companions(), character()] : [reactions(), powering(), companions(), buttons(), character()]).filter(Boolean));
  }
  let drawn = null;
  return () => { if (drawn !== page.view()) { drawn = page.view(); draw(); } };
}
