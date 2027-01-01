// Choosing: one list of options for one place or for many (a level 12 has dozens for arts), and the six ability scores.
// A tap on the ring takes an option; a tap on the rest opens what is printed and what it would change on the sheet.
import {h, icon, put} from "/static/tabletop/dom.js";
import {renderReadableRules} from "/static/tabletop/rules.js";
import {taking} from "./draft.js";

const SHORT = 6; // so few options need no row for what is chosen
const LONG = 14; // more need a search, and stay folded where nothing is left to choose
/** New children only when something they show changed: a rebuilt button loses the keyboard focus. */
const fill = (node, key, build) => { if (node.shown !== key) { node.shown = key; node.replaceChildren(...build()); } };
const words = text => String(text).toLowerCase(), GOOD = "Suits this character";

export function pinButton(actions, slot, what) {
  if (!actions.pin) return {node: "", update() {}}; // nothing here changes a choice behind the player's back
  const node = h("button", {type: "button", class: "pin", onclick: () => actions.pin(slot)});
  return {node, update() {
    const on = actions.kept(slot);
    node.setAttribute("aria-pressed", on);
    node.setAttribute("aria-label", `Keep ${what}`);
    node.title = on ? "The AI and the dice leave this alone. Tap to let them change it." : "Keep this: the AI and the dice will leave it alone.";
    put(node, on ? "Kept" : "Keep");
  }};
}

/** What an option is filtered by, one list for each row of filters. */
const tagsOf = option => option.tags || [option.does ? [option.does] : []];

/** A group is {title, hint, options, unfolded, whole, search, tabs: [{label, slots}]}: one list, and the places a tap can fill, one tab at a time.
    ``whole``: what is not open stands among the rest, with its reason. */
export function createPicker(title, actions) {
  let group = null, slots = [], options = [], choices = {}, byId = new Map(), query = "", does = "", closedToo = false, drawn = "", opened = null, waiting = 0, at = 0, pins = [], pinned = null, together = false, folded = true;
  const rows = new Map(), toggled = new Map(), picks = slot => choices[slot.slot]?.length ? choices[slot.slot] : slot.suggested ? slot.picked : [];
  const tally = h("span", {class: "tally"}), headPin = h("span"), hint = h("p", {class: "hint"}), tabs = h("div", {class: "tabs", role: "group", "aria-label": title}), places = h("ul", {class: "places"}), list = h("div", {class: "groups"}), note = h("p", {class: "note", role: "status"});
  const levels = h("dl"), byLevel = h("details", {class: "by-level", ontoggle: () => drawLevels()}, h("summary", null, "What you have, level by level"),
    h("button", {type: "button", class: "btn", onclick: () => { actions.clear(slots, id => byId.has(id)); node.focus({preventScroll: true}); }}, "Let all of them go"), levels);
  const search = h("input", {type: "search", class: "input", placeholder: "Search", "aria-label": `Search ${title}`, oninput: () => { query = words(search.value); draw(); }});
  const kinds = h("div", {class: "kind-rows", role: "group", "aria-label": "What it does"});
  const closed = h("input", {type: "checkbox", onchange: () => { closedToo = closed.checked; draw(); }}), closedText = h("span"), closedLine = h("label", {class: "closed-line"}, closed, closedText);
  const both = h("input", {type: "checkbox", onchange: () => { together = both.checked; }}), bothLine = h("label", {class: "closed-line"}, both, h("span", null, "Walk more than one Path"));
  const toldText = h("div", {class: "printed"}), told = h("details", {class: "told"}, h("summary", null, "What each one does"), toldText);
  const unfold = h("button", {type: "button", class: "btn unfold", onclick: () => { folded = false; drawPlaces(); (tools.hidden ? list : search).focus(); }});
  const tools = h("div", {class: "list-tools"}, search, kinds, closedLine);
  const node = h("section", {class: "choice", "aria-label": title, tabindex: -1}, h("header", null, h("h2", null, title), tally, headPin), hint, tabs, places, unfold, told, byLevel, tools, note, list, bothLine);

  const print = (body, id) => actions.text(id).then(text => { if (text.html) body.innerHTML = text.html; else body.replaceChildren(renderReadableRules(document, text.text)); }); // the same card as on the sheet

  /** The hover card of an option: what is printed, fetched as the pointer arrives. Its one line stands in until then. */
  const card = option => () => {
    const said = actions.known(option.id);
    if (!said) actions.text(option.id);
    return opened?.option.id === option.id ? "" : {ability: {name: option.name, text: said?.text || option.line, hover: said?.html && {text: said.text, player_card: said}}};
  };

  // Resting on an option, or reaching it by keyboard, tries it on.
  const aim = event => {
    const row = rows.get(event.target.closest?.(".option")?.dataset.id);
    clearTimeout(waiting);
    if (!row || isClosed(row.option)) return actions.takeOff();
    waiting = setTimeout(() => actions.tryOn(slots, row.option, byId), 110);
  };
  if (matchMedia("(hover: hover)").matches) list.addEventListener("pointerover", aim);
  list.addEventListener("focusin", event => event.target.matches(":focus-visible") && aim(event));
  list.addEventListener("pointerleave", () => { clearTimeout(waiting); actions.takeOff(); });

  const holder = id => slots.find(slot => picks(slot).includes(id)), isClosed = option => option.legal === false && !holder(option.id);

  const lacking = () => slots.reduce((n, slot) => n + (slot.optional ? 0 : Math.max(0, slot.needs - picks(slot).length)), 0);

  function take(option) {
    clearTimeout(waiting);
    folded = false;
    const next = taking(slots, choices, option, byId), before = lacking(), adds = next && !holder(option.id);
    put(note, next ? "" : slots.some(slot => picks(slot).length < slot.needs) ? `${option.name} opens at level ${option.cl}, and the places from there on are taken.` : "Every place is taken. Let one go first.");
    if (next) actions.choose(next, option, adds);
    if (!adds || lacking() || !before && !(slots.length === 1 && picks(slots[0]).length === slots[0].needs)) return;
    folded = true; // a long list closes over what was chosen from it, so what comes next is in sight
    drawPlaces();
    if (node.classList.contains("is-folded")) { node.focus({preventScroll: true}); node.scrollIntoView({block: "nearest"}); }
  }

  function open(row) {
    const was = opened;
    if (was) { was.more.remove(); was.node.classList.remove("is-open"); was.head.setAttribute("aria-expanded", "false"); }
    opened = was === row ? null : row;
    if (!opened) return;
    const change = h("p", {class: "change"}), body = h("div", {class: "printed"}), option = row.option;
    row.takeButton = isClosed(option) ? null : h("button", {type: "button", class: "btn btn-accent", onclick: () => take(row.option)});
    row.more = h("div", {class: "option-more"}, row.takeButton && h("div", {class: "option-act"}, row.takeButton, row.pinSpot = h("span"), change), body);
    row.node.append(row.more);
    row.node.classList.add("is-open");
    row.head.setAttribute("aria-expanded", "true");
    paintRow(row);
    print(body, option.id);
    if (!isClosed(option)) actions.change(slots, option, byId).then(said => put(change, said));
  }

  function rowOf(option, key = option.id) {
    let row = rows.get(key);
    if (!row) {
      row = {option, line: h("span", {class: `option-line${option.whole ? " is-whole" : ""}`}), level: h("small")};
      const face = [h("b", null, option.name), (option.does || options.length <= SHORT && option.group) && h("small", null, option.does || option.group), row.level, row.line];
      if (option.line) {
        row.ring = h("button", {type: "button", class: "ring", "aria-label": `Take ${option.name}`, onclick: () => take(row.option)});
        row.head = h("button", {type: "button", class: "option-head", "aria-expanded": "false", tip: card(option), onclick: () => open(row)}, face);
        row.node = h("article", {class: "option", dataset: {id: key}}, row.ring, row.head);
      } else { // nothing printed to open: a skill, an ability
        row.ring = h("button", {type: "button", class: "option-head"}, face);
        row.node = h("article", {class: "option is-plain", dataset: {id: key}, onclick: () => row.ring.disabled || take(row.option)}, h("span", {class: "ring"}), row.ring); // the circle takes it too
      }
      rows.set(key, row);
    }
    row.option = option;
    paintRow(row);
    return row;
  }

  function paintRow(row) {
    const {option} = row, slot = holder(option.id), on = Boolean(slot), shut = isClosed(option);
    row.node.classList.toggle("is-taken", on);
    row.node.classList.toggle("is-closed", shut);
    row.ring.disabled = shut;
    row.ring.setAttribute("aria-pressed", on);
    put(row.level, option.cl > 1 ? `Level ${option.cl}` : "");
    put(row.line, shut ? option.why_not : option.line || "");
    if (!row.takeButton) return;
    put(row.takeButton, on ? "Let go" : `Take ${option.name}`);
    row.takeButton.classList.toggle("btn-accent", !on);
    fill(row.pinSpot, on ? slot.slot : "", () => { row.pin = on && pinButton(actions, slot.slot, option.name); return on ? [row.pin.node] : []; });
    if (on) row.pin.update();
  }

  function fold([name, members], isFirst, few) {
    const isOpen = toggled.get(name) ?? (isFirst || few || Boolean(query));
    const box = h("div", {class: "options"}), node = h("details", {class: "group", open: isOpen}, h("summary", {onclick: () => toggled.set(name, !node.open)}, h("span", null, name), h("span", {class: "count"})), box);
    node.count = () => {
      const mine = members.filter(option => holder(option.id)).length, since = group.since?.get(name), open = members.filter(option => !isClosed(option)).length || "none";
      put(node.querySelector(".count"), [mine ? `${mine} of ${members.length} chosen` : `${open}${group.whole ? ` of ${members.length}` : ""} to choose from`, since].filter(Boolean).join(", "));
    };
    node.count();
    const show = () => { if (node.open && !box.childElementCount) box.append(...members.map(option => rowOf(option, name === GOOD ? GOOD + option.id : option.id).node)); };
    node.addEventListener("toggle", show);
    show();
    return node;
  }

  function draw() {
    const long = options.length > SHORT, open = options.filter(o => !isClosed(o)), later = options.length - open.length;
    tools.hidden = options.length <= LONG;
    closedLine.hidden = !later || group.whole;
    search.placeholder = group.search || "Search";
    put(closedText, `Also show the ${later} not open to you, and why`);
    const all = group.whole || closedToo || options.length <= LONG ? options : open;
    const tags = all.map(tagsOf), types = [0, 1].map(i => [...new Set(tags.flatMap(rows => rows[i] || []))].sort()).filter(row => row.length);
    kinds.replaceChildren(...types.flat().length > 1 ? types.map(row => h("div", {class: "kinds"}, row.map(type => h("button", {type: "button", class: "filter", "aria-pressed": String(type === does), onclick: () => { does = type === does ? "" : type; draw(); }}, type)))) : []);
    const shown = all.filter(o => (!does || tagsOf(o).flat().includes(does)) && (!query || words(`${o.name} ${o.line} ${o.group || ""} ${o.aspects || ""}`).includes(query)));
    const groups = new Map(), best = long && all.some(o => o.best);
    for (const option of shown) {
      for (const name of [...best && option.best ? [GOOD] : [], long && option.group || (best ? "All" : "")]) {
        if (!groups.has(name)) groups.set(name, []);
        groups.get(name).push(option);
      }
    }
    const first = name => name === GOOD ? 2 : Number(Boolean(group.since?.has(name))), sorted = [...groups].sort(([a], [b]) => first(b) - first(a)), top = group.whole ? sorted.findIndex(([, members]) => members.some(o => !isClosed(o))) : 0;
    opened = null;
    rows.forEach(row => { row.more?.remove(); row.takeButton = null; row.node.classList.remove("is-open"); row.head?.setAttribute("aria-expanded", "false"); });
    list.classList.toggle("is-plain", shown.every(o => !o.line));
    list.replaceChildren(...!shown.length ? [h("p", {class: "muted"}, query || does ? "Nothing here matches. Try fewer letters or another kind." : group.empty || "Nothing is open yet.")]
      : sorted.length === 1 && !sorted[0][0] ? [h("div", {class: "options"}, shown.map(option => rowOf(option).node))] : sorted.map((entry, i) => fold(entry, i === top, shown.length <= 60)));
  }

  /** The rules changed the list: the open card stays open and the focus where it was. */
  function redraw() {
    const was = opened, focus = list.contains(document.activeElement) && document.activeElement;
    draw();
    if (was?.node.isConnected) open(was);
    if (focus) (focus.isConnected ? focus : was?.head)?.focus({preventScroll: true});
  }

  /** What is chosen, on top of a list too long to find it in. With many places: folded, level by level. */
  function drawPlaces() {
    const several = slots.length > 1, need = lacking();
    const mine = slots.flatMap(slot => picks(slot).filter(id => byId.has(id)).map(id => ({slot, option: byId.get(id)}))), many = mine.length > 8;
    const extra = mine.filter(p => p.slot.optional).length, alone = slots.length === 1, room = slots.reduce((n, slot) => n + (slot.optional ? slot.needs - picks(slot).length : 0), 0), extras = alone && slots[0].optional, whole = alone && slots[0].needs > 1 && options.length <= LONG;
    const shut = folded && !group.unfolded && !need && options.length > LONG;
    node.classList.toggle("is-folded", shut);
    unfold.hidden = !shut;
    put(unfold, mine.length ? several && room ? "Learn more, or change" : "Change" : `Choose from ${options.filter(o => !isClosed(o)).length}`);
    unfold.setAttribute("aria-label", `${unfold.textContent}: ${title}`);
    put(tally, need ? `${need} still to choose` : extras ? mine.length ? `${mine.length} chosen` : "Only if you like" : several && (extra || room) ? `${mine.length || "None"} chosen${extra && extra < mine.length ? `, ${extra} of them extra` : ""}${room ? `, room for ${room} more` : ""}` : several || whole ? "All chosen" : "");
    tally.classList.toggle("is-open", need > 0);
    const pinOf = (slot, what) => { const pin = pinButton(actions, slot.slot, what); pins.push(pin); return pin.node; }, heads = mine.length && (alone && options.length <= SHORT || whole);
    places.hidden = options.length <= SHORT || many || whole || !mine.length;
    byLevel.hidden = !many;
    if (many) drawLevels();
    const key = heads ? slots[0].slot : mine.map(p => p.slot.slot + p.option.id).join();
    if (key !== pinned) { pinned = key; pins = []; headPin.replaceChildren(...heads ? [pinOf(slots[0], title)] : []); places.replaceChildren(...places.hidden ? [] : mine.map(({slot, option}) =>
      h("li", {class: "place"}, h("button", {type: "button", class: "place-name", tip: option.line && card(option), onclick: () => reveal(option)}, h("b", null, option.name), h("span", null, several && slot.level ? `Level ${slot.level}` : option.line)), pinOf(slot, option.name), letGo(option)))); }
    pins.forEach(pin => pin.update());
  }

  const letGo = option => h("button", {type: "button", class: "icon-btn", "aria-label": `Let go of ${option.name}`, onclick: () => { take(option); node.focus({preventScroll: true}); }}, icon("close"));

  function drawLevels() {
    if (!byLevel.open) return;
    const at = new Map();
    for (const slot of slots) at.set(slot.level, [...at.get(slot.level) || [], slot]);
    levels.replaceChildren(...[...at].sort(([a], [b]) => a - b).map(([level, own]) => h("div", null, h("dt", null, `Level ${level}`), h("dd", null, own.flatMap(slot => [
      ...picks(slot).map(id => byId.has(id) ? h("button", {type: "button", tip: card(byId.get(id)), onclick: () => reveal(byId.get(id))}, byId.get(id).name) : h("span", null, actions.name(id))).map((name, i) => h("span", {class: "had"}, name, letGo({id: picks(slot)[i], name: name.textContent}))),
      !slot.optional && picks(slot).length < slot.needs && h("span", {class: "is-empty"}, "One to choose")])))));
  }

  function reveal(option) {
    folded = false;
    drawPlaces();
    query = words(search.value = option.name);
    does = "";
    toggled.clear();
    draw();
    const row = rows.get(option.id);
    if (row.head && opened !== row) open(row);
    row.node.scrollIntoView({block: "nearest"});
  }

  function drawTabs() {
    const named = group.tabs.map(tab => tab.slots.flatMap(picks).filter(id => byId.has(id)).map(id => byId.get(id).name).join(", ") || tab.empty || "Open");
    tabs.hidden = named.length < 2;
    fill(tabs, `${at} ${named}`, () => group.tabs.map((tab, i) => {
      return h("button", {type: "button", class: "tab", "aria-pressed": String(i === at), onclick: () => { at = i; drawn = ""; put(note, ""); show(); tabs.children[i].focus(); }}, h("span", null, tab.label), h("b", null, named[i]));
    }));
  }

  function show() {
    const tab = group.tabs[at] || group.tabs[at = 0];
    const most = tab.slots[0]?.most, now = options.map(o => o.id + (o.legal === false ? o.why_not : o.cl || "") + (o.best ? "+" : "")).join();
    bothLine.hidden = !most || !picks(tab.slots[0]).length;
    if (most) both.checked = together ||= picks(tab.slots[0]).length > 1;
    slots = most && together ? [{...tab.slots[0], needs: most, optional: true}] : tab.slots;
    put(hint, tab.hint ?? group.hint ?? "");
    told.hidden = !group.told;
    if (group.told && told.shown !== group.told) { told.open = options.length < 9; print(toldText, told.shown = group.told); }
    if (now !== drawn) { drawn = now; rows.forEach((row, key) => byId.has(row.option.id) || rows.delete(key)); redraw(); } else {
      rows.forEach(row => { row.option = byId.get(row.option.id); paintRow(row); });
      for (const box of list.children) box.count?.();
    }
    drawTabs();
    drawPlaces();
  }

  return {node, update(next, draft) {
    group = next;
    ({options} = next);
    choices = draft.choices;
    byId = new Map(options.map(o => [o.id, o]));
    show();
  }};
}

const MEANS = {STR: "Lifting, breaking, throwing, heavy weapons.", DEX: "Quick feet, light weapons, hiding, dodging.", CON: "Hit points, and holding on when it hurts.", INT: "Knowledge, craft, seeing how things work.", WIS: "Noticing, sensing, standing firm in spirit.", CHA: "Presence: winning people, or cowing them."};
export function createScores(actions) {
  let slot = null, values = {};
  const left = h("span", {class: "tally"}), pin = pinButton(actions, "scores", "the ability scores"), rows = new Map(), body = h("div", {class: "score-rows"});
  const node = h("section", {class: "choice", "aria-label": "Ability scores"}, h("header", null, h("h2", null, "Ability scores"), left, pin.node), h("p", {class: "hint"}, "Spend the points. Higher scores cost more, and 15 is the most before your Background adds to it."), body);
  const spent = () => Object.values(values).reduce((sum, value) => sum + slot.points.costs[value], 0);
  const step = (id, by) => { values = {...values, [id]: values[id] + by}; actions.choose({scores: Object.entries(values).map(([k, v]) => `${k}:${v}`)}, {name: `${rows.get(id).name} ${values[id]}`}, true); };
  return {node, update(group, draft, summary) {
    slot = group.tabs[0].slots[0];
    values = Object.fromEntries([...slot.options.map(o => [o.id, 8]), ...(draft.choices.scores || slot.picked).map(pick => pick.split(":")).map(([k, v]) => [k, +v])]);
    const free = slot.points.of - spent();
    put(left, free === 1 ? "1 point left" : free ? `${free} points left` : "All points spent");
    left.classList.toggle("is-open", free > 0);
    pin.update();
    pin.node.hidden = !draft.choices.scores;
    for (const option of slot.options) {
      let row = rows.get(option.id);
      if (!row) {
        row = {name: option.name, value: h("output"), total: h("span", {class: "score-total"}), key: h("small", {class: "key-mark"}), less: h("button", {type: "button", class: "btn", "aria-label": `Lower ${option.name}`, onclick: () => step(option.id, -1)}, "−"), more: h("button", {type: "button", class: "btn", "aria-label": `Raise ${option.name}`, onclick: () => step(option.id, 1)}, "+")};
        rows.set(option.id, row);
        body.append(h("div", {class: "score-row"}, h("div", null, h("b", null, option.name), row.key, h("span", {class: "option-line"}, MEANS[option.id])), row.total, h("div", {class: "stepper"}, row.less, row.value, row.more)));
      }
      const value = values[option.id], costs = slot.points.costs, total = summary?.abilities.find(a => a.ability === option.id)?.score, extra = total - +(slot.picked.find(p => p.startsWith(option.id))?.split(":")[1] ?? value);
      put(row.value, value);
      put(row.key, summary?.key_ability === option.id ? "Your key ability" : "");
      put(row.total, extra ? `${value + extra} in the end` : "");
      row.less.disabled = !(value - 1 in costs);
      row.more.disabled = !(value + 1 in costs) || costs[value + 1] - costs[value] > free;
    }
  }};
}
