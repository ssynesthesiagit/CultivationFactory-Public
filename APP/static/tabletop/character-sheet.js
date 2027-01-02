// The one character sheet, in three parts that a page places where it needs them: vitals (key numbers, resources, conditions),
// checks, and the fight (the turn and everything the character can do). Each is drawn once; an action rewrites only what it
// changed. `sheet` is what /api/tabletop/characters/<id>/sheet sends, or {buttons} for a creature without a character sheet;
// `actor` is its live state in a fight (live-state.js), or null; press(row, element) runs a button.
// What each button is, costs and refuses is read in entries.js; DESIGN.md ("Showing a character in a fight") has the rules.
import {attackSource, attackTally, readAttack} from "./attack-groups.js?v=variants1";
import {h, icon, put, relayed, signed} from "./dom.js?v=tablelook1";
import {payFrom} from "./paying.js";
import {createReactions, reactionLine} from "./reactions.js";
import {rulesTextFor} from "./rules.js?v=tablelook1";
import {ASKED, buildEntries, copiesOf, facts, idName, readWay, refuser, SECTIONS, UNSAID, versionsOf} from "./entries.js?v=tablelook1";

const words = text => String(text || "").trim().toLowerCase();
const PASSIVE = [["perception", "Perception"], ["investigation", "Investigation"], ["insight", "Insight"]];
const DEFENCES = [["resistances", "Resists", "good"], ["immunities", "Immune to", "good"], ["vulnerabilities", "Vulnerable to", "bad"], ["reductions", "Reduces", "good"]];

const roller = (buttons, press) => (id, attrs, ...kids) =>
  h("button", {type: "button", ...attrs, onclick: event => press(buttons.find(b => b.id === id), event.currentTarget)}, ...kids);

/** What is left of the turn: {node, update(actor)}. A Reaction is spent on other creatures' turns, so it shows on every turn;
 * that of a fighter played here carries its sign, which opens its reactions. ``primary``: the resource shown beside them. */
export function createPips(openReactions, primary) {
  const node = h("span", {class: "pips"});
  let drawn = "";
  return {node, update(actor) {
    const turn = actor?.turn, mine = Boolean(turn?.is_current);
    const list = !actor ? [] : [...(mine ? [["Action", turn.action], ["Bonus Action", turn.bonus_action]] : []), actor.reaction || ["Reaction", turn.reaction],
      ...(mine ? [[`${turn.movement_ft} ft`, turn.movement_ft > 0]] : [])];
    const pool = actor?.resources?.find(row => row.display_name === primary);
    if (drawn !== (drawn = JSON.stringify([list, pool?.current]))) node.replaceChildren(...list.map(row => {
      if (row === actor.reaction) return reactionLine(row, {mine, open: openReactions});
      const [label, left] = row;
      return h("span", {class: left ? "pip" : "pip is-spent"}, label, h("span", {class: "sr-only"}, `${label.endsWith(" ft") ? " of movement" : ""}${left ? " left" : " used"}`));
    }), pool ? h("b", {class: "turn-pool"}, primary, " ", pool.current) : "");
  }};
}

/** Key numbers, and the row of resources, conditions and defences: {numbers, state, update(actor)}. */
export function createVitals(sheet, press) {
  const summary = sheet.summary, buttons = sheet.buttons, roll = roller(buttons, press);
  let actor = null;

  // ---------------------------------------------------------------- key numbers
  const hp = {now: h("b"), of: h("span"), temp: h("small"), meter: h("i")};
  const ac = h("b"), speed = h("b"), speedNote = h("small");
  const carrying = sheet.carrying;
  const number = (label, value, ...rest) => [h("span", null, label), value, ...rest];
  const own = summary && [roll("roll:initiative", {class: "number", title: "Roll initiative"}, number("Initiative", h("b", null, signed(summary.initiative)))),
    h("div", {class: "number"}, number("Technique attack", h("b", null, signed(summary.technique_attack_bonus)))),
    h("div", {class: "number"}, number("Technique save", h("b", null, `DC ${summary.technique_save_dc ?? "—"}`)))];
  const numbers = h("div", {class: "numbers"},
    h("div", {class: "number number-hp", role: "group", "aria-label": "Hit points"}, h("span", null, "Hit points"),
      h("span", null, hp.now, hp.of, hp.temp), h("span", {class: "meter", "aria-hidden": "true"}, hp.meter)),
    h("button", {type: "button", class: "number", "data-tip-click": "", tip: () => ({armor: summary?.armor_breakdown, actor})}, number("Armor Class", ac)),
    h("div", {class: "number", tabindex: 0, tip: speedTip}, number("Speed", h("span", null, speed, " ft"), speedNote)), own);

  if (sheet.lifetime_marks?.length) numbers.append(h("div", {class: "number"}, h("span", null, "Pills taken"),
    ...sheet.lifetime_marks.map(m => h("div", {title: m.record.text}, m.name + " · " + m.day + (m.choice ? " · " + m.choice : "")))));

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
    put(hp.temp, temp ? `+${temp} temp` : "");
    hp.meter.style.setProperty("--fill", max ? Math.min(1, now / max) : 0);
    numbers.firstChild.classList.toggle("is-low", now <= max / 4);
    put(ac, actor?.armor_class ?? summary.armor_class ?? "—");
    put(speed, actor?.speed_ft ?? summary.speed_ft ?? "—");
    put(speedNote, [actor?.fly_speed_ft && `Fly ${actor.fly_speed_ft} ft`, actor?.altitude_ft && `${actor.altitude_ft} ft up`,
      carrying?.over && "Over capacity: 5 ft"].filter(Boolean).join(", "));
  }

  // ---------------------------------------------------------------- resources, conditions, defences
  const state = h("div", {class: "state", "aria-label": "Resources, creatures, conditions and defences"});
  let stateDrawn = "";
  // What helps and stays as it is all fight long (a held item, a sense, a resistance) waits behind one chip.
  const steady = h("button", {type: "button", class: "chip chip-good", "aria-expanded": "false", title: "Lasting benefits: show or hide them", onclick: () => {
    steady.setAttribute("aria-expanded", String(state.classList.toggle("is-open")));
  }});

  function pools() {
    const live = actor?.resources || [];
    const own = summary?.resources?.length ? summary.resources : summary?.resource ? [summary.resource] : [];
    // A pool the fight does not track shows full; the first one is always the fight's own.
    return [...live, ...own.filter((pool, i) => !(i === 0 && live.length) && !live.some(r => words(r.display_name) === words(pool.name)))
      .map(pool => ({display_name: pool.name, current: pool.maximum, maximum: pool.maximum}))];
  }

  function paintState() {
    const conditions = actor?.conditions || [];
    const creatures = actor?.creatures || [];
    const circuit = summary?.circuit, moves = actor?.circuit;
    const drawn = JSON.stringify([pools(), creatures, conditions, actor?.damage_defenses, moves]);
    if (drawn === stateDrawn) return;
    stateDrawn = drawn;
    const chip = (tone, tip, text, lasts) => h("span", {class: `chip chip-${tone}${lasts ? " is-steady" : ""}`, tabindex: 0, tip}, text);
    const gauge = (row, tip) => h("span", {class: "pool", tabindex: 0, tip}, row.display_name, h("b", null, `${row.current}/${row.maximum}`),
      h("span", {class: "meter", "aria-hidden": "true"}, h("i", {style: {"--fill": row.maximum ? row.current / row.maximum : 0}})));
    const chips = [
      ...conditions.map(c => chip(c.tone === "beneficial" ? "good" : c.tone === "neutral" ? "plain" : "bad", () => ({condition: c}), c.display_name, c.steady)),
      ...DEFENCES.flatMap(([key, label, tone]) => (actor?.damage_defenses?.[key] || []).map(row => chip(tone, () => defenceTip(key, row), `${label} ${row.damage_type || row.condition}`, tone === "good" && !row.until)))];
    if (circuit) {
      const title = name => name[0].toUpperCase() + name.slice(1);
      const tip = () => [
        `Move number N = ${circuit.n}. Open Wheels, lowest to highest:`,
        circuit.order.map(title).join(" → "),
        circuit.center.length && `Center: ${circuit.center.map(title).join(", ")}. Paid form costs no CP.`,
        moves?.credit && `Next paid ${title(moves.credit)} Move costs no CP.`,
        moves && `Used this round: ${[...moves.used.map(title), ...moves.directions].join(", ") || "none"}.`,
      ].filter(Boolean).join("\n");
      const coin = moves?.last ? "Last: " + title(moves.last) : "First Move";
      chips.unshift(h("button", {type: "button", class: "chip", "data-tip-click": "", tip},
        `Wheels · N ${circuit.n}${moves ? " · " + coin : ""}`));
    }
    const lasting = chips.filter(node => node.classList.contains("is-steady"));
    put(steady, `+${lasting.length}`);
    state.replaceChildren(
      ...pools().map(pool => gauge(pool, () => ({resource: pool, buttons}))),
      ...creatures.map(creature => gauge(creature, creatureTip(creature))),
      ...chips.filter(node => !lasting.includes(node)), ...lasting.length ? [steady, ...lasting] : []);
  }

  const creatureTip = c => [`${c.display_name}: ${c.current} of ${c.maximum} hit points, Armor Class ${c.armor_class}, Speed ${c.speed_ft} ft.`,
    c.conditions.length && `${c.conditions.join(", ")}.`].filter(Boolean).join("\n");

  function defenceTip(key, row) {
    return [[row.source ? `From ${row.source}` : "Innate to this creature", row.until, row.note].filter(Boolean).join(". ") + ".",
      key === "resistances" && "A particular attack may ignore or pierce this: that is checked when the attack lands."].filter(Boolean).join("\n");
  }

  return {numbers, state, update(live) { actor = live; paintNumbers(); paintState(); }};
}

/** Ability checks and saves, skills and passive senses. */
export function drawChecks(sheet, press) {
  const summary = sheet.summary, buttons = sheet.buttons, roll = roller(buttons, press);
  const keyAbilities = new Map((summary.path_key_abilities || []).map(row => [row.key_ability, row.path]));
  if (!keyAbilities.size && summary.key_ability) keyAbilities.set(summary.key_ability, "");
  return [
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
}

/**
 * The turn, and everything the character can do. `presets` keeps the choices an attack remembers (preset-queue.mjs).
 * `saveReactions` keeps the changed sheet.reaction_plan (without it the reactions are not set here), `openReactions` shows them
 * (without it: the section here). `savePools` keeps which pool pays (paying.js); `repriced` draws the sheet's new prices.
 * {turn, fight, update(actor, looking), sent(row), layout(saved), settings(), repriced(), byId, library, refusal(row), known(row)}
 */
export function createFight(sheet, {press, presets, saveReactions, savePools, openReactions}) {
  const buttons = sheet.buttons, byId = new Map(buttons.map(b => [b.id, b]));
  const library = new Map((sheet.library?.groups || []).flatMap(g => [...(g.entries || []), ...(g.aspects || []).flatMap(a => a.entries)]).map(item => [item.id, item]));
  let actor = null, refuse = refuser(null, byId), shown = "all", query = "";
  const spent = new Map(); // attacks of a weapon this sheet sent since its Attack action was last free

  // ---------------------------------------------------------------- turn bar
  const turnTitle = h("b"), turnNote = h("span", {role: "status"}), pips = createPips(openReactions || showReactions, sheet.summary?.resource?.name);
  const follow = h("p", {class: "follow-call"});
  const endTurn = h("button", {type: "button", class: "btn btn-accent", hidden: true, onclick: event => press(byId.get("turn:end"), event.currentTarget)}, "End turn");
  const filters = h("div", {class: "filters", role: "group", "aria-label": "Show a section"});
  const search = h("input", {type: "search", class: "input", placeholder: "Find an ability", "aria-label": "Find an ability", oninput: () => { query = words(search.value); shown = "all"; arrange(); }});
  const nothing = h("p", {class: "nothing", role: "status", hidden: true});

  function paintTurn(looking) {
    const turn = actor?.turn, mine = Boolean(turn?.is_current), asked = mine && actor.pending_choice;
    put(turnTitle, looking ? "Looking for the table…" : !actor ? "No fight is open" : mine ? turn.manual ? "Your turn" : "Your turn, played by the table" : "Not this character’s turn");
    put(turnNote, looking ? "" : !actor ? "Checks, saves and skills roll here. The other buttons wait for a fight on the table."
      : turn.waiting ? "Loading your choices…" : !asked ? "" : asked.waiting ? asked.waiting : asked.prompt ? `Choose ${asked.prompt} on the table first.` : "Answer the question on the table first.");
    turnNote.classList.toggle("is-asking", Boolean(asked));
    turnNote.classList.toggle("is-loading", Boolean(turn?.waiting));
    endTurn.hidden = !mine;
    endTurn.disabled = Boolean(turn?.waiting);
    pips.update(actor);
    put(follow, actor?.follow_call || "");
  }

  // ---------------------------------------------------------------- entries
  let own = [], entries = [], pinned = [], found = ""; // own: the character's; entries: with what the fight offers besides
  const list = h("div", {class: "sections"});
  const sections = new Map(SECTIONS.map(([key, title]) => {
    const part = {title, count: h("span", {class: "count"}), ready: h("div", {class: "entries"}), later: h("div", {class: "entries"}), laterCount: h("span"), order: ""};
    part.fold = h("details", {class: "later"}, h("summary", null, part.laterCount), part.later);
    part.filter = h("button", {type: "button", class: "filter", "aria-pressed": "false", onclick: () => { shown = shown === key ? "all" : key; arrange(); }}, title, part.count);
    part.node = h("section", {"aria-label": title}, h("h2", null, title), part.ready, part.fold);
    return [key, part];
  }));
  // The reactions with a setting stand in their own list, not among the buttons.
  const plan = saveReactions && sheet.reaction_plan?.choices.length ? sheet.reaction_plan : null, settable = new Set(plan?.choices.map(row => `act:${row.id}`));
  const reactions = plan && createReactions(plan, {save: saveReactions, savePools, rules: id => rulesTextFor(sheet, {id: `act:${id}`})});
  const isSet = entry => entry.section === "reactions" && [...entry.ways, ...entry.tools, ...entry.options].every(way => way.rows.every(row => settable.has(row.id)));
  if (reactions) sections.get("reactions").node.append(reactions.node);
  function showReactions() {
    shown = "reactions";
    arrange();
    sections.get("reactions").node.scrollIntoView({block: "nearest"});
  }
  const best = h("section", {class: "suggested", "aria-label": "Suggested"}, h("h2", null, "Suggested"), h("div", {class: "entries"}));
  const strip = createStrip("Pinned buttons"), quick = createStrip("Your next few abilities");

  const entryOf = row => entries.find(entry => entry.ways.some(way => way.rows.includes(byId.get(row.id)))) || row;
  const liveCost = row => actor?.move_costs?.[row.id] || row.detail?.cost;

  // Buttons that stand apart from the list.
  function createStrip(label) {
    const node = h("div", {class: "pinned", role: "group", "aria-label": label, hidden: true});
    let ways = [], shown = null;
    const update = () => ways.forEach(way => {
      paintWay(way);
      const row = way.now.row;
      put(way.note, [row.detail?.rank, way.own, row.detail?.range, liveCost(row)].filter(Boolean).join(" · "));
    });
    return {node, update, show(rows) {
      if (shown === (shown = rows.map(row => row.id).join())) return;
      ways = rows.map(row => {
        const way = {rows: [row]}, ways = entryOf(row).ways || [], own = ways.length > 1 && ways.find(each => each.rows.includes(byId.get(row.id))).label;
        way.own = row.detail?.rank ? "" : own;
        way.note = h("small");
        way.node = h("button", {type: "button", class: "btn way", style: row.color && {"--tint": row.color}, tip: () => rowTip(way.now.row, way), onclick: () => use(way)}, h("span", null, row.label), way.note);
        return way;
      });
      node.replaceChildren(...ways.map(way => way.node));
      node.hidden = !rows.length;
      update();
    }};
  }

  function layout({hidden = [], pinned: pins = []}) {
    own = buildEntries(buttons, new Set(hidden)).filter(entry => !isSet(entry)).map(drawEntry);
    pinned = pins.map(id => byId.get(id)).filter(Boolean);
    strip.show(pinned);
    found = "";
    place(own);
    update(actor);
  }

  function place(all) {
    entries = all;
    for (const part of sections.values()) part.order = "";
    const automatic = automaticReactions(entries);
    list.replaceChildren(...[...sections].filter(([key]) => entries.some(e => e.section === key) || key === "reactions" && (reactions || automatic)).map(([, part]) => part.node));
    if (automatic) sections.get("reactions").node.append(automatic);
    filters.replaceChildren(...[...list.children].map(node => [...sections.values()].find(part => part.node === node).filter));
  }

  // What the fight offers besides the character's own buttons (live-state.js menuRows): a door in reach, a weapon picked up.
  function paintFound() {
    const rows = actor?.menu_rows || [];
    if (found === (found = rows.map(row => row.id).join())) return;
    byId.clear();
    for (const row of [...buttons, ...rows]) byId.set(row.id, row);
    place([...own, ...buildEntries(rows).map(drawEntry)]);
  }

  // The reactions the table uses by itself, so that a player sees every reaction the character has.
  function automaticReactions(drawn) {
    const names = new Set([...drawn, ...plan?.choices || []].map(e => words(e.name)));
    const line = (title, ids, how) => {
      const items = ids.map(id => library.get(id.split(/[#@]/)[0]) || {name: idName(id)}).filter(item => !names.has(words(item.name)));
      return items.length ? h("p", {class: "by-itself"}, h("span", null, title), items.map(item => h("span", {class: "chip chip-plain", tabindex: 0, tip: () => ({ability: item, note: how})}, item.name))) : null;
    };
    sections.get("reactions").node.querySelector(".automatic")?.remove();
    const automatic = line("These happen by themselves", (sheet.features?.automated_reactions || []).filter(id => !/\.(mark_caps|opportunity_attack)$/.test(id)), "Fires by itself when its trigger happens.");
    return automatic && h("div", {class: "automatic"}, automatic);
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
    entry.live = h("small", {class: "entry-live"});
    entry.why = h("small", {class: "why"});
    entry.facts = h("span", {class: "facts"});
    entry.search = words([entry.name, ...ways.map(way => `${way.label} ${way.version} ${facts(way.rows[0], section).map(([, text]) => text).join(" ")}`)].join(" "));
    const {steps, color} = ways[0].rows[0];
    entry.steps = steps?.map(step => step.roll ? `${step.label || "Roll"} ${step.roll}` : byId.get(step.button)?.label || step.button);
    const title = [h("span", {class: "entry-name"}, entry.name, entry.live), entry.facts, entry.why];
    const parts = [h("button", {type: "button", class: "icon-btn about", "data-tip-click": "", "aria-label": `About ${entry.name}`, tip: () => rowTip(ways[0].now.row, ways[0])}, icon("info"))]; // shown where there is no pointer to hover with
    const ready = tools.map(way => wayButton(entry, way, "way tool", way.label)); // drawing and stowing a weapon
    if (ways.length === 1) parts.push(wayButton(entry, ways[0], "entry-head", ...title, h("span", {class: "press"}, section === "attacks" ? "Attack" : "Use")));
    else {
      const versions = versionsOf(entry);
      entry.version = versions.includes("") ? "" : versions[0];
      parts.push(h("div", {class: "entry-head", tip: () => rowTip(ways[0].now.row, ways[0])}, ...title));
      if (versions.length) parts.push(h("label", {class: "version"}, "Version", h("select", {onchange: event => { entry.version = event.target.value; paintFacts(entry); }}, versions.map(version => h("option", {value: version, selected: version === entry.version}, version || "Plain")))));
      const chips = ways.map(way => {
        way.facts = h("span", {class: "facts"});
        return wayButton(entry, way, "way way-chip", way.label, way.facts);
      });
      entry.open = h("div", {class: "ways", role: "group", "aria-label": `Ways to use ${entry.name}`}, chips, ready);
      parts.push(entry.open);
      if (ways[0].rows[0].detail?.rank) {
        ways.forEach(way => way.node.append(way.why));
        entry.rest = h("details", {class: "ways-rest", hidden: true}, h("summary"), h("div", {class: "ways"}));
        parts.push(entry.rest);
      }
    }
    if (tools.length && ways.length === 1) parts.push(h("div", {class: "tools"}, ready));
    entry.pay = payFrom([...ways, ...options].flatMap(way => way.rows), entry.name, savePools);
    if (entry.pay) parts.push(entry.pay.node);
    if (options.length) {
      entry.active = h("span", {class: "active-names"});
      parts.push(h("details", {class: "options"}, h("summary", null, "Options", entry.active), h("div", null, options.map(way => drawOption(entry, way)))));
    }
    entry.node = h("article", {class: "entry", style: steps && color && {"--tint": color}}, parts);
    entry.ask = null;
    entry.best = false;
    return entry;
  }

  // What a press now does, on each button only what sets it apart. A form changes the numbers of an ability while it lasts.
  function paintFacts(entry) {
    const drawn = [entry.version, entry.best, ...entry.ways.flatMap(way => [way.now.row.id, way.now.row.detail?.cost])].join();
    if (entry.drawn === drawn) return;
    entry.drawn = drawn;
    const ways = entry.ways.filter(way => entry.version === undefined || way.version === entry.version), all = ways.map(way => facts(way.now.row, entry.best ? "" : entry.section));
    const has = (list, [kind, text]) => list.some(([k, t]) => k === kind && t === text), common = all[0].filter(fact => all.every(list => has(list, fact)));
    entry.facts.replaceChildren(...entry.steps ? [entry.steps.join(", then ")] : factLine(common));
    if (entry.ways.length > 1) entry.ways.forEach(way => { way.node.hidden = !ways.includes(way); });
    if (entry.ways.length > 1) ways.forEach((way, i) => way.facts.replaceChildren(...factLine(all[i].filter(fact => !has(common, fact)))));
  }

  // What changes an ability's next use: a pick (augment, area, form) or a switch of an attack with its own settings.
  function drawOption(entry, way) {
    const row = way.rows[0];
    const cost = row.detail?.cost || "";
    const about = row.attack_modifier ? `${row.detail?.cost || "Free"} on a hit; a miss costs nothing.`
      : row.shape ? `For your next ${row.shape.zone_name} area${row.shape.default ? " (the usual one)" : ""}.` : row.augment ? [cost, "Any number can be on."].filter(Boolean).join(". ") : cost;
    const button = wayButton(entry, way, "way tool", way.label);
    way.selects = (row.attack_modifier ? modifierRow(row.id)?.selectors || [] : []).map(selector => {
      const node = h("select", {"aria-label": `${way.label}: ${selector.label}`, onchange: () => {
        for (const {id} of way.rows) presets.edit(presetKey(id, selector.field), optionOf(id, selector.field, node.value), picked(id, selector.field), actor?.match_id || "");
      }});
      return {field: selector.field, node, label: h("label", null, selector.label, node)};
    });
    return h("div", {class: "option"}, button, about && h("small", null, about), way.selects.map(s => s.label));
  }
  const modifierRow = id => (actor?.attack_modifier_rows || sheet.attack_modifier_rows || []).find(row => row.button_id === id);
  const presetKey = (id, field) => `${actor?.match_id || ""}|${id}/${field}`;
  const selectorOf = (id, field) => modifierRow(id)?.selectors.find(s => s.field === field);
  const optionOf = (id, field, value) => selectorOf(id, field)?.options.find(o => o.value === value)?.button_id;
  const picked = (id, field) => optionOf(id, field, selectorOf(id, field)?.current);

  // ---------------------------------------------------------------- live state of the entries
  const isOn = row => actor?.button_states?.[row.id]?.active === true || modifierRow(row.id)?.on === true;

  function paintWay(way) {
    way.now = readWay(way, refuse);
    const row = way.now.row, cost = liveCost(row);
    if (cost !== row.detail?.cost) way.now.row = {...row, detail: {...row.detail, cost}};
    const {refusal} = way.now, on = way.rows.some(isOn);
    if (way.refusal !== refusal) {
      way.refusal = refusal;
      way.node.classList.toggle("is-refused", Boolean(refusal));
      if (refusal) way.node.setAttribute("aria-description", `Not available: ${refusal}`); else way.node.removeAttribute("aria-description");
    }
    if (row.detail?.rank && way.facts) {
      put(way.why, refusal && !refuse.waiting ? refusal : "");
    }
    if (way.on !== on) {
      way.on = on;
      way.node.classList.toggle("is-on", on);
      way.node.querySelector(".active-tag")?.remove();
      if (on) way.node.append(h("small", {class: "active-tag"}, "Active"));
    }
    return !refusal;
  }

  // The calls of a Gun that are not open now lie behind one line that says why.
  function setAside({ways, open, rest}) {
    const away = refuse.waiting ? [] : ways.filter(way => way.now.refusal), drawn = away.map(way => way.now.row.id + way.now.refusal).join();
    if (rest.drawn === (rest.drawn = drawn)) return;
    open.replaceChildren(...ways.filter(way => !away.includes(way)).map(way => way.node));
    rest.lastChild.replaceChildren(...away.map(way => way.node));
    rest.hidden = !away.length;
    put(rest.firstChild, `${away.length}${away.length < ways.length ? " more" : " calls"}: ${[...new Set(away.map(way => way.now.refusal))].join(", ")}`);
  }

  function paintEntry(entry) {
    const usable = entry.ways.map(paintWay).some(Boolean);
    if (entry.rest) setAside(entry);
    const tools = entry.tools.filter(paintWay);
    // A weapon shows only what its hands can do now; on your turn with nothing possible, the first says why.
    entry.tools.forEach((way, i) => { way.node.hidden = refuse.waiting ? true : tools.length ? !tools.includes(way) : i > 0; });
    entry.options.forEach(way => { paintWay(way); paintSelects(way); });
    if (entry.active) put(entry.active, entry.options.filter(way => way.on).map(way => way.label).join(", "));
    paintFacts(entry);
    const reasons = new Set(entry.ways.map(way => way.now.refusal));
    entry.usable = usable; // drawing a weapon or setting an option is not using the ability
    entry.asked = reasons.has(ASKED);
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
    for (const {field, node, label} of way.selects || []) {
      label.hidden = !actor && relayed(); // a choice for the next fight is saved on the game's own computer
      const {id} = way.rows[0], options = selectorOf(id, field)?.options || [];
      const drawn = options.map(o => o.value + o.label).join();
      if (node.drawn !== drawn) { node.drawn = drawn; node.replaceChildren(...options.map(o => h("option", {value: o.value}, o.label))); }
      const chosen = presets.value(presetKey(id, field), picked(id, field)), value = options.find(o => o.button_id === chosen)?.value ?? "";
      if (node.value !== value) node.value = value;
    }
  }

  // In Assisted turns the fight ranks what can be done (live-state.js): the best few abilities stand above the list.
  function suggested() {
    return (actor?.suggested || []).flatMap(({ids, most}) => [...new Set(ids.map(id => entries.find(e => e.usable && e.section !== "free" && e.ways.some(way => way.rows.some(row => row.id === id)))))]
      .filter(Boolean).slice(0, most));
  }

  // On your turn the abilities you can use stand first; the rest of a section waits, with its reasons, in one fold. A section
  // with nothing to use stands after the others.
  function arrange() {
    const folding = !refuse.waiting && !query, few = folding && shown === "all" ? suggested() : [];
    let hits = 0;
    for (const entry of entries) if (entry.best !== (entry.best = few.includes(entry))) paintFacts(entry);
    const top = best.lastChild;
    if (few.length !== top.children.length || few.some((entry, i) => entry.node !== top.children[i])) top.replaceChildren(...few.map(e => e.node));
    best.hidden = !few.length;
    for (const [key, part] of sections) {
      const own = entries.filter(e => e.section === key && (!query || e.search.includes(query)));
      const now = folding ? own.filter(e => e.usable || e.asked) : own, ready = now.filter(e => !e.best), later = folding ? own.filter(e => !now.includes(e)) : [];
      const listed = key === "reactions" && reactions ? reactions.find(query) : 0, count = now.length + listed;
      hits += own.length + listed;
      put(part.count, count);
      part.filter.hidden = !count && shown !== key;
      part.filter.setAttribute("aria-pressed", String(shown === key));
      const order = `${ready.map(e => e.key)}|${later.map(e => e.key)}`;
      if (order !== part.order) {
        part.order = order;
        part.ready.replaceChildren(...ready.map(e => e.node));
        part.later.replaceChildren(...later.map(e => e.node));
        part.fold.hidden = !later.length;
      }
      part.node.classList.toggle("is-idle", folding && !count);
      const reasons = new Set(later.map(e => e.why.shown));
      put(part.laterCount, `${count ? `${later.length} more` : `${part.title}, ${later.length}`} not usable now${reasons.size === 1 && !reasons.has(UNSAID) ? `: ${[...reasons][0]}` : ""}`);
      part.node.hidden = shown !== "all" && shown !== key || Boolean(query) && !own.length && !listed || Boolean(count) && !listed && !ready.length && !later.length;
    }
    nothing.hidden = !query || hits > 0;
    put(nothing, `No ability matches “${search.value.trim()}”.`);
  }

  // ---------------------------------------------------------------- pressing
  const spentKey = family => `${actor?.match_id || ""}|${family}`;

  function use(way, entry) {
    if (way.now.ask && entry) { ask(entry, entry.ask?.way === way ? null : way); return; }
    press(way.rows.length > 1 && entry?.options.includes(way) ? switchAll(way) : way.now.row, way.node);
  }

  // One switch of an ability with several choices sets it on each of them.
  function switchAll(way) {
    const on = way.rows.some(isOn), rows = way.rows.filter(row => isOn(row) === on && !refuse(row));
    return {kind: "combo", label: way.label, steps: rows.map(row => ({button: row.id}))};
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
    if (row.kind === "combo") return;
    const read = readAttack(attackSource(row)), key = spentKey(read.family);
    if (!read.rest && !read.begin) spent.delete(key);
    else spent.set(key, Math.min(row.detail?.attacks || 1, read.begin ? 1 : (spent.get(key) || 0) + 1));
  }

  function update(live, looking = false) {
    actor = live;
    paintTurn(looking);
    fight.inert = Boolean(actor?.turn.waiting); // the last choices stay in view until the new ones are known
    if (fight.inert) return;
    refuse = refuser(actor, byId);
    reactions?.draw(actor?.reaction?.quiet);
    fight.classList.toggle("is-waiting", Boolean(refuse.waiting));
    paintFound();
    entries.forEach(paintEntry);
    strip.update();
    quick.update();
    arrange();
  }

  // The few that a small screen keeps in reach: pinned, suggested, used last, then the first of the list. One for each ability.
  function showQuick(recent, most) {
    const firstOf = list => list.filter(entry => entry.usable).map(entry => entry.ways.find(way => !way.now.refusal).now.row);
    const shown = new Set(), next = row => row && !refuse(row) && !shown.has(entryOf(row)) && shown.add(entryOf(row));
    quick.show([...pinned, ...firstOf(entries.filter(entry => entry.best)), ...recent.map(id => byId.get(id)), ...firstOf(entries)].filter(next).slice(0, most));
  }

  const turn = h("div", {class: "turn"}, turnTitle, pips.node, turnNote, endTurn);
  const fight = h("div", {class: "fight"}, h("div", {class: "tools-row"}, filters, h("label", {class: "search"}, icon("search"), search)), follow, strip.node, nothing, best, list);
  layout(sheet.layout || {});
  return {turn, fight, byId, library, update, sent, layout, quick: quick.node, showQuick, entries: () => entries,
    refusal: row => refuse(row), known: row => refuse.known(row),
    repriced() { own.forEach(entry => entry.pay?.paint()); update(actor); },
    // A saved setting changes only the settings on show.
    settings: () => entries.forEach(entry => entry.options.forEach(way => { paintWay(way); paintSelects(way); }))};
}
