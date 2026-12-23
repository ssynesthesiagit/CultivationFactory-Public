// The one character sheet. It draws a character once and then writes only what an action changed.
// What each button is, costs and refuses is read in entries.js; DESIGN.md ("Showing a character in a fight") has the rules.
import {attackSource, attackTally, readAttack} from "./attack-groups.js?v=variants1";
import {h, icon, put, signed} from "./dom.js?v=onesheet1";
import {buildEntries, copiesOf, facts, idName, readWay, refuser, SECTIONS, UNSAID} from "./entries.js?v=onesheet1";

const words = text => String(text || "").trim().toLowerCase();
const PASSIVE = [["perception", "Perception"], ["investigation", "Investigation"], ["insight", "Insight"]];
const DEFENCES = [["resistances", "Resists", "good"], ["immunities", "Immune to", "good"], ["vulnerabilities", "Vulnerable to", "bad"], ["reductions", "Reduces", "good"]];
// A pick an ability remembers for its next use is not a condition of the character.
const NOT_A_CONDITION = /\.(shaping|augments|dropped_item|unburdened|[a-z_]+_(?:choice|pick)|destruction_(?:blast|tether)_type|open_the_gate)$/;

/**
 * Draw `sheet` (what /api/tabletop/characters/<id>/sheet sends).
 * press(row, element) runs a button; presets keeps the choices an attack remembers (preset-queue.mjs).
 * Returns the parts to place on the page, update(actor, looking) for the fight's live state (null: no fight), and sent(row).
 */
export function createCharacterSheet(sheet, {press, presets}) {
  const summary = sheet.summary, buttons = sheet.buttons, byId = new Map(buttons.map(b => [b.id, b]));
  const library = new Map((sheet.library?.groups || []).flatMap(g => [...(g.entries || []), ...(g.aspects || []).flatMap(a => a.entries)]).map(item => [item.id, item]));
  let actor = null, refuse = refuser(null, byId), shown = "all", query = "";
  const spent = new Map(); // attacks of a weapon this sheet sent since its Attack action was last free
  const roll = (id, attrs, ...kids) => h("button", {type: "button", ...attrs, onclick: event => press(byId.get(id), event.currentTarget)}, ...kids);

  // ---------------------------------------------------------------- key numbers
  const hp = {now: h("b"), of: h("span"), temp: h("small"), meter: h("i")};
  const ac = h("b"), speed = h("b"), speedNote = h("small");
  const carrying = sheet.carrying;
  const number = (label, value, ...rest) => [h("span", null, label), value, ...rest];
  const numbers = h("div", {class: "numbers"},
    h("div", {class: "number number-hp", role: "group", "aria-label": "Hit points"}, h("span", null, "Hit points"),
      h("span", null, hp.now, hp.of, hp.temp), h("span", {class: "meter", "aria-hidden": "true"}, hp.meter)),
    h("button", {type: "button", class: "number", "data-tip-click": "", tip: () => ({armor: summary.armor_breakdown, actor})}, number("Armor Class", ac)),
    h("div", {class: "number", tabindex: 0, tip: speedTip}, number("Speed", h("span", null, speed, " ft"), speedNote)),
    roll("roll:initiative", {class: "number", title: "Roll initiative"}, number("Initiative", h("b", null, signed(summary.initiative)))),
    h("div", {class: "number"}, number("Technique attack", h("b", null, signed(summary.technique_attack_bonus)))),
    h("div", {class: "number"}, number("Technique save", h("b", null, `DC ${summary.technique_save_dc ?? "—"}`))));

  function speedTip() {
    const lines = [`Speed ${actor?.speed_ft ?? summary.speed_ft} ft.`];
    if (actor?.fly_speed_ft) lines.push(`Fly speed ${actor.fly_speed_ft} ft${actor.hover ? ", and it can hover in place" : ""}.`);
    if (actor?.altitude_ft) lines.push(`${actor.altitude_ft} ft above the ground.`);
    if (carrying) lines.push(`Carrying ${carrying.weight_lb} lb of ${carrying.capacity_lb} lb (15 x Strength).`);
    if (carrying?.unweighed?.length) lines.push(`Not weighed: ${carrying.unweighed.join(", ")}.`);
    return lines.join("\n");
  }

  function paintNumbers() {
    const max = actor?.hp.maximum ?? summary.hit_points.maximum, now = actor?.hp.current ?? max, temp = actor?.hp.temporary || 0;
    put(hp.now, now);
    put(hp.of, ` / ${max}`);
    put(hp.temp, temp ? `+${temp} temporary` : "");
    hp.meter.style.setProperty("--fill", max ? Math.min(1, now / max) : 0);
    numbers.firstChild.classList.toggle("is-low", now <= max / 4);
    put(ac, actor?.armor_class ?? summary.armor_class ?? "—");
    put(speed, actor?.speed_ft ?? summary.speed_ft ?? "—");
    put(speedNote, [actor?.fly_speed_ft && `Fly ${actor.fly_speed_ft} ft`, actor?.altitude_ft && `${actor.altitude_ft} ft up`,
      carrying?.over && "Over capacity: 5 ft"].filter(Boolean).join(", "));
  }

  // ---------------------------------------------------------------- resources, conditions, defences
  const state = h("div", {class: "state", "aria-label": "Resources, conditions and defences"});
  let stateDrawn = "";

  function pools() {
    const live = actor?.resources || [];
    const own = summary.resources?.length ? summary.resources : summary.resource ? [summary.resource] : [];
    // A pool the fight does not track shows full; the first one is always the fight's own.
    return [...live, ...own.filter((pool, i) => !(i === 0 && live.length) && !live.some(r => words(r.display_name) === words(pool.name)))
      .map(pool => ({display_name: pool.name, current: pool.maximum, maximum: pool.maximum}))];
  }

  function paintState() {
    const conditions = (actor?.conditions || []).filter(c => !NOT_A_CONDITION.test(c.condition_id));
    const drawn = JSON.stringify([pools(), conditions, actor?.damage_defenses]);
    if (drawn === stateDrawn) return;
    stateDrawn = drawn;
    const chip = (tone, tip, text) => h("span", {class: `chip chip-${tone}`, tabindex: 0, tip}, text);
    state.replaceChildren(
      ...pools().map(pool => h("span", {class: "pool", tabindex: 0, tip: () => ({resource: pool, buttons})}, pool.display_name, h("b", null, `${pool.current}/${pool.maximum}`),
        h("span", {class: "meter", "aria-hidden": "true"}, h("i", {style: {"--fill": pool.maximum ? pool.current / pool.maximum : 0}})))),
      ...conditions.map(c => chip(c.tone === "beneficial" ? "good" : c.tone === "neutral" ? "plain" : "bad", () => ({condition: c}), c.display_name)),
      ...DEFENCES.flatMap(([key, label, tone]) => (actor?.damage_defenses?.[key] || []).map(row => chip(tone, () => defenceTip(key, row), `${label} ${row.damage_type || row.condition}`))));
  }

  function defenceTip(key, row) {
    return [[row.source ? `From ${row.source}` : "Innate to this creature", row.until, row.note].filter(Boolean).join(". ") + ".",
      key === "resistances" && "A particular attack may ignore or pierce this: that is checked when the attack lands."].filter(Boolean).join("\n");
  }

  // ---------------------------------------------------------------- checks, saves, skills
  const keyAbilities = new Map((summary.path_key_abilities || []).map(row => [row.key_ability, row.path]));
  if (!keyAbilities.size && summary.key_ability) keyAbilities.set(summary.key_ability, "");
  const checks = [
    h("table", {class: "abilities"},
      h("thead", null, h("tr", null, ["Ability", "Score", "Check", "Save"].map(name => h("th", {scope: "col"}, name)))),
      h("tbody", null, summary.abilities.map(a => {
        const save = signed(summary.saves.find(row => row.ability === a.ability).bonus);
        return h("tr", {class: keyAbilities.has(a.ability) && "is-key"},
          h("th", {scope: "row", title: keyAbilities.has(a.ability) && `Key ability${keyAbilities.get(a.ability) ? ` of ${keyAbilities.get(a.ability)}` : ""}`}, a.name), h("td", null, a.score),
          h("td", null, roll(`check:${a.ability}`, {class: "roll", "aria-label": `Roll a ${a.name} check, ${signed(a.modifier)}`}, signed(a.modifier))),
          h("td", null, roll(`save:${a.ability}`, {class: "roll", "aria-label": `Roll a ${a.name} save, ${save}`}, save)));
      }))),
    h("section", null, h("h2", null, "Skills"), h("div", {class: "skills"}, summary.skills.map(row => {
      const training = {expertise: "Expertise", proficient: "Proficient"}[row.proficiency] || "Not proficient";
      return roll(buttons.find(b => b.group === "skills" && b.label === row.skill).id, {class: `roll skill is-${row.proficiency}`, title: `${row.skill} (${row.ability}): ${training}`,
        "aria-label": `Roll ${row.skill}, ${signed(row.bonus)}, ${training}`}, h("span", null, row.skill), h("b", null, signed(row.bonus)));
    }))),
    h("dl", {class: "senses"}, [["Proficiency bonus", signed(summary.proficiency_bonus)], ...PASSIVE.map(([key, name]) => [`Passive ${name}`, summary.passive[key] ?? "—"])]
      .map(([name, value]) => h("div", null, h("dt", null, name), h("dd", null, value)))),
  ];

  // ---------------------------------------------------------------- turn bar
  const turnTitle = h("b"), turnNote = h("span", {role: "status"}), pips = h("span", {class: "pips"});
  const endTurn = h("button", {type: "button", class: "btn btn-accent", hidden: true, onclick: event => press(byId.get("turn:end"), event.currentTarget)}, "End turn");
  const filters = h("div", {class: "filters", role: "group", "aria-label": "Show a section"});
  const search = h("input", {type: "search", class: "input", placeholder: "Find an ability", "aria-label": "Find an ability", oninput: () => { query = words(search.value); arrange(); }});
  let pipsDrawn = "";

  function paintTurn(looking) {
    const turn = actor?.turn, mine = Boolean(turn?.is_current), asked = mine && actor.pending_choice;
    put(turnTitle, looking ? "Looking for the table…" : !actor ? "No fight is open" : mine ? turn.manual ? "Your turn" : "Your turn, played by the table" : "Not this character’s turn");
    put(turnNote, looking ? "" : !actor ? "Checks, saves and skills roll here. The other buttons wait for a fight on the table."
      : !asked ? "" : asked.prompt ? `The table is waiting for you to choose ${asked.prompt}. Answer it on the table.`
        : "The table asked a question. Answer it on the table first.");
    turnNote.classList.toggle("is-asking", Boolean(asked));
    endTurn.hidden = !mine;
    const list = mine ? [["Action", turn.action], ["Bonus Action", turn.bonus_action], ["Reaction", turn.reaction], [`${turn.movement_ft} ft of movement`, turn.movement_ft > 0]] : [];
    if (pipsDrawn !== (pipsDrawn = JSON.stringify(list))) pips.replaceChildren(...list.map(([label, left]) =>
      h("span", {class: left ? "pip" : "pip is-spent"}, label, h("span", {class: "sr-only"}, left ? " left" : " used"))));
  }

  // ---------------------------------------------------------------- entries
  let entries = [], pinned = [];
  const list = h("div", {class: "sections"});
  const sections = new Map(SECTIONS.map(([key, title]) => {
    const part = {title, count: h("span", {class: "count"}), ready: h("div", {class: "entries"}), later: h("div", {class: "entries"}), laterCount: h("span"), order: ""};
    part.fold = h("details", {class: "later"}, h("summary", null, part.laterCount), part.later);
    part.filter = h("button", {type: "button", class: "filter", "aria-pressed": "false", onclick: () => { shown = shown === key ? "all" : key; arrange(); }}, title, part.count);
    part.node = h("section", {"aria-label": title}, h("h2", null, title), part.ready, part.fold);
    return [key, part];
  }));
  const strip = h("div", {class: "pinned", role: "group", "aria-label": "Pinned buttons"});

  function layout({hidden = [], pinned: pins = []}) {
    entries = buildEntries(buttons, new Set(hidden)).map(drawEntry);
    pinned = pins.map(id => byId.get(id)).filter(Boolean).map(row => {
      const way = {rows: [row]};
      way.node = h("button", {type: "button", class: "btn way", style: row.color && {"--tint": row.color}, tip: () => rowTip(way.now.row, way), onclick: () => use(way)}, row.label);
      return way;
    });
    strip.replaceChildren(...pinned.map(way => way.node));
    strip.hidden = !pinned.length;
    for (const part of sections.values()) part.order = "";
    const reactions = automaticReactions(entries);
    list.replaceChildren(...[...sections].filter(([key]) => entries.some(e => e.section === key) || key === "reactions" && reactions).map(([, part]) => part.node));
    if (reactions) sections.get("reactions").node.append(reactions);
    filters.replaceChildren(...[...list.children].map(node => [...sections.values()].find(part => part.node === node).filter));
    update(actor);
  }

  // The reactions the table uses by itself, so that a player sees every reaction the character has.
  function automaticReactions(drawn) {
    const names = new Set(drawn.map(e => words(e.name)));
    const line = (title, ids, how) => {
      const items = ids.map(id => library.get(id.split("#")[0]) || {name: idName(id)}).filter(item => !names.has(words(item.name)));
      return items.length ? h("p", {class: "by-itself"}, h("span", null, title), items.map(item => h("span", {class: "chip chip-plain", tabindex: 0, tip: () => ({ability: item, note: how})}, item.name))) : null;
    };
    sections.get("reactions").node.querySelector(".automatic")?.remove();
    const lines = [line("These happen by themselves", (sheet.features?.automated_reactions || []).filter(id => !/\.(mark_caps|opportunity_attack)$/.test(id)), "Fires by itself when its trigger happens."),
      line("Not automated yet", sheet.features?.gm_reactions || [], "Not automated yet: the fight skips it.")].filter(Boolean);
    return lines.length ? h("div", {class: "automatic"}, lines) : null;
  }

  function rowTip(row, {now} = {}) {
    return {row, sheet, refusal: now?.refusal || ""};
  }

  function factLine(items) {
    return items.map(([kind, text]) => h("span", {class: `fact fact-${kind}`}, text));
  }

  function wayButton(entry, way, className, ...content) {
    way.why = h("small", {class: "why"});
    way.node = h("button", {type: "button", class: className, tip: () => rowTip(way.now.row, way), onclick: () => use(way, entry)}, ...content);
    return way.node;
  }

  function drawEntry(entry) {
    const {ways, tools, options, section} = entry;
    const all = ways.map(way => facts(way.rows[0], section));
    const common = all[0].filter(([kind, text]) => all.every(list => list.some(([k, t]) => k === kind && t === text)));
    entry.live = h("small", {class: "entry-live"});
    entry.why = h("small", {class: "why"});
    entry.search = words([entry.name, ...ways.map(way => way.label), ...all.flat().map(([, text]) => text)].join(" "));
    const steps = entry.ways[0].rows[0].steps?.map(step => step.roll ? `${step.label || "Roll"} ${step.roll}` : byId.get(step.button)?.label || step.button);
    const title = [h("span", {class: "entry-name"}, entry.name, entry.live), h("span", {class: "facts"}, steps ? steps.join(", then ") : factLine(common)), entry.why];
    const parts = [h("button", {type: "button", class: "icon-btn about", "data-tip-click": "", "aria-label": `About ${entry.name}`, tip: () => rowTip(ways[0].now.row, ways[0])}, icon("info"))]; // shown where there is no pointer to hover with
    if (ways.length === 1) parts.push(wayButton(entry, ways[0], "entry-head way", ...title));
    else {
      const button = way => wayButton(entry, way, "way way-chip", way.label, h("span", {class: "facts"}, factLine(facts(way.rows[0], section).filter(([kind, text]) => !common.some(([k, t]) => k === kind && t === text)))));
      const addOns = ways.filter(way => way.addOn), fold = addOns.length > 2;
      parts.push(h("div", {class: "entry-head"}, ...title), h("div", {class: "ways", role: "group", "aria-label": `Ways to use ${entry.name}`}, ways.filter(way => !fold || !way.addOn).map(button)));
      if (fold) parts.push(h("details", null, h("summary", null, `Add-ons (${addOns.length})`), h("div", {class: "ways"}, addOns.map(button))));
    }
    if (tools.length) parts.push(h("div", {class: "tools"}, tools.map(way => wayButton(entry, way, "way tool", way.label))));
    if (options.length) {
      entry.active = h("span", {class: "active-names"});
      parts.push(h("details", {class: "options"}, h("summary", null, "Options", entry.active), h("div", null, options.map(way => drawOption(entry, way)))));
    }
    entry.node = h("article", {class: "entry", style: steps && entry.ways[0].rows[0].color && {"--tint": entry.ways[0].rows[0].color}}, parts);
    entry.ask = null;
    return entry;
  }

  // What changes an ability's next use: a pick (augment, area, form) or a switch of an attack with its own settings.
  function drawOption(entry, way) {
    const row = way.rows[0];
    const about = row.attack_modifier ? `${row.detail?.cost || "Free"} on a hit; a miss costs nothing.`
      : row.shape ? `For your next ${row.shape.zone_name} area${row.shape.default ? " (the usual one)" : ""}.` : row.augment ? "Any number can be on." : row.detail?.cost || "";
    const button = wayButton(entry, way, "way tool", several(row) ? `${way.label} (${byId.get(row.variant_of).label})` : way.label);
    way.selects = (row.attack_modifier ? modifierRow(row.id)?.selectors || [] : []).map(selector => {
      const node = h("select", {"aria-label": `${way.label}: ${selector.label}`, onchange: () => {
        presets.edit(presetKey(row.id, selector.field), node.value, picked(row.id, selector.field), actor?.match_id || "");
      }});
      return {field: selector.field, node, label: h("label", null, selector.label, node)};
    });
    return h("div", {class: "option"}, button, about && h("small", null, about), way.selects.map(s => s.label));
  }
  // A switch belongs to one attack row: name that attack when the ability has several.
  const several = row => row.attack_modifier && buttons.filter(b => b.attack_modifier && b.label === row.label).length > 1;
  const modifierRow = id => (actor?.attack_modifier_rows || sheet.attack_modifier_rows || []).find(row => row.button_id === id);
  const presetKey = (id, field) => `${actor?.match_id || ""}|${id}/${field}`;
  const picked = (id, field) => {
    const selector = modifierRow(id)?.selectors.find(s => s.field === field);
    return selector?.options.find(o => o.value === selector.current)?.button_id;
  };

  // ---------------------------------------------------------------- live state of the entries
  function paintWay(way) {
    way.now = readWay(way, refuse);
    const {row, refusal} = way.now, on = actor?.button_states?.[row.id]?.active === true || modifierRow(row.id)?.on === true;
    if (way.refusal !== refusal) {
      way.refusal = refusal;
      way.node.classList.toggle("is-refused", Boolean(refusal));
      if (refusal) way.node.setAttribute("aria-description", `Not available: ${refusal}`); else way.node.removeAttribute("aria-description");
    }
    if (way.on !== on) {
      way.on = on;
      way.node.classList.toggle("is-on", on);
      way.node.querySelector(".active-tag")?.remove();
      if (on) way.node.append(h("small", {class: "active-tag"}, "Active"));
    }
    return !refusal;
  }

  function paintEntry(entry) {
    const usable = entry.ways.map(paintWay).some(Boolean);
    const tools = entry.tools.filter(paintWay);
    // A weapon shows only what its hands can do now; on your turn with nothing possible, the first says why.
    entry.tools.forEach((way, i) => { way.node.hidden = refuse.waiting ? true : tools.length ? !tools.includes(way) : i > 0; });
    entry.options.forEach(way => { paintWay(way); paintSelects(way); });
    if (entry.active) put(entry.active, entry.options.filter(way => way.on).map(way => way.label).join(", "));
    entry.usable = usable || entry.tools.some(way => !way.now.refusal) || entry.options.some(way => !way.now.refusal);
    const reasons = new Set(entry.ways.map(way => way.now.refusal));
    put(entry.why, usable || refuse.waiting ? "" : [...reasons].find(text => text !== UNSAID) || UNSAID);
    put(entry.live, liveLine(entry));
    if (entry.ask && !entry.ask.way.now.ask) ask(entry, null);
  }

  function liveLine(entry) {
    if (!entry.group) return "";
    const [now, all] = copiesOf(entry, refuse), copies = all < 2 ? "" : now === all ? `×${all}` : `×${now} of ${all}`;
    if (!actor?.turn.is_current) return copies;
    const tally = attackTally(entry.group, {usable: row => !refuse(row), spent: spent.get(spentKey(entry.group.key)) || 0});
    const left = tally.attacks < 2 || !(tally.full || tally.rest) ? "" : !tally.known ? "attacks left" : `${tally.left} of ${tally.attacks} attacks left`;
    return [copies, left].filter(Boolean).join(", ");
  }

  function paintSelects(way) {
    for (const {field, node} of way.selects || []) {
      const row = way.rows[0], options = modifierRow(row.id)?.selectors.find(s => s.field === field)?.options || [];
      const drawn = options.map(o => o.button_id + o.label).join();
      if (node.drawn !== drawn) { node.drawn = drawn; node.replaceChildren(...options.map(o => h("option", {value: o.button_id}, o.label))); }
      const value = presets.value(presetKey(row.id, field), picked(row.id, field)) ?? "";
      if (node.value !== value) node.value = value;
    }
  }

  // On your turn the abilities you can use stand first; the rest of a section waits, with its reasons, in one fold.
  function arrange() {
    const folding = !refuse.waiting && !query;
    for (const [key, part] of sections) {
      const own = entries.filter(e => e.section === key && (!query || e.search.includes(query)));
      const ready = folding ? own.filter(e => e.usable) : own, later = folding ? own.filter(e => !e.usable) : [];
      put(part.count, refuse.waiting ? own.length : own.filter(e => e.usable).length);
      part.filter.setAttribute("aria-pressed", String(shown === key));
      const order = `${ready.map(e => e.key)}|${later.map(e => e.key)}`;
      if (order !== part.order) {
        part.order = order;
        part.ready.replaceChildren(...ready.map(e => e.node));
        part.later.replaceChildren(...later.map(e => e.node));
        part.fold.hidden = !later.length;
      }
      const reasons = new Set(later.map(e => e.why.shown));
      put(part.laterCount, `${later.length}${ready.length ? " more" : ""} not usable now${reasons.size === 1 && !reasons.has(UNSAID) ? `: ${[...reasons][0]}` : ""}`);
      part.node.hidden = shown !== "all" && shown !== key || Boolean(query) && !own.length;
    }
  }

  // ---------------------------------------------------------------- pressing
  const spentKey = family => `${actor?.match_id || ""}|${family}`;

  function use(way, entry) {
    if (way.now.ask && entry) { ask(entry, entry.ask?.way === way ? null : way); return; }
    press(way.now.row, way.node);
  }

  // With several attacks in the Attack action, the first press asks how to spend them.
  function ask(entry, way) {
    entry.ask?.node.remove();
    entry.ask = null;
    if (!way) return;
    const {attacks, allRow, eachRow} = way.now.ask;
    const answer = row => () => { ask(entry, null); press(row, way.node); };
    const node = h("div", {class: "ask", role: "group", "aria-label": `How to use the attacks of ${entry.name}`},
      h("p", null, `Use all ${attacks} attacks on one target, or choose each as it comes?`),
      h("button", {type: "button", class: "btn", onclick: answer(allRow)}, `All ${attacks} on this`),
      h("button", {type: "button", class: "btn", onclick: answer(eachRow)}, "Choose each"),
      h("button", {type: "button", class: "btn btn-quiet", onclick: () => { ask(entry, null); way.node.focus(); }}, "Cancel"));
    entry.ask = {way, node};
    entry.node.append(node);
    node.querySelector("button").focus({preventScroll: true});
  }

  function sent(row) {
    const read = readAttack(attackSource(row)), key = spentKey(read.family);
    if (!read.rest && !read.begin) spent.delete(key);
    else spent.set(key, Math.min(row.detail?.attacks || 1, read.begin ? 1 : (spent.get(key) || 0) + 1));
  }

  function update(live, looking = false) {
    actor = live;
    refuse = refuser(actor, byId);
    fight.classList.toggle("is-waiting", Boolean(refuse.waiting));
    paintNumbers();
    paintState();
    paintTurn(looking);
    entries.forEach(paintEntry);
    pinned.forEach(paintWay);
    arrange();
  }

  const turn = h("div", {class: "turn"}, turnTitle, pips, turnNote, endTurn);
  const fight = h("div", {class: "fight"}, h("div", {class: "tools-row"}, filters, search), strip, list);
  layout(sheet.layout || {});
  return {numbers, state, checks, turn, fight, byId, library, update, sent, layout,
    refusal: row => refuse(row), known: row => refuse.known(row),
    // A saved setting changes only the settings on show.
    settings: () => entries.forEach(entry => entry.options.forEach(way => { paintWay(way); paintSelects(way); }))};
}
