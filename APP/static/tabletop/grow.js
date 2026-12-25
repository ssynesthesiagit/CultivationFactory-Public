// The sheet's Grow tab: new Aspects, talents, and the arts a character makes itself (designs.js, creation/forging.py, creation/immortal.py).
// Rules-checked, with a GM override; the server decides legality (combat/table_advance.py). Additions apply to new fights.

import { createDesigns } from "./designs.js";

let deps = null;          // {h, $, fetchJson, toast, reloadSheet, projectId}
let data = null;          // GET /advancement
let query = { aspect: "", talent: "", legalOnly: true };
let forge = null;         // the builder of Forged Techniques
let raise = null;         // the builder of Immortal Arts
let busy = false;
let learning = {};
let featureDraft = {};
let learningSource = "campaign";
let insightDraft = { query: "", note: "From play", choice: "" };

export function initGrow(options) {
  deps = options;
  const root = deps.$("grow-root");
  forge = createDesigns({
    title: "Forged Techniques", one: "Forged Technique", hint: "Moves nobody else has, made from the arts this character knows. Begin with a good one and change it as you like.",
    ask: (design, job) => post("forge", { design, job, gm: gm() }),
    save: (designs, note, name) => run("Not forged", () => note === "let go"
      ? post("advancement/remove", { kind: "forged", record_id: data.forge.designs.find((one) => one.name === name).technique_id })
      : post("forge", { design: designs.findLast((one) => one.name === name), gm: gm(), save: true, source: learningSource }), async (result) => {
      data = result;
      await deps.reloadSheet();
      deps.toast("ok", `${name} ${note}`, "It counts in new fights.", 2600);
    }),
    extra: (one) => one.gm && deps.h("span", { class: "badge badge-gm", title: "Added past the rules by the GM" }, "GM"),
  });
  raise = createDesigns({
    title: "Immortal Arts", one: "Immortal Art", hint: "An ability this character has, raised by a Dao. One at level 15 and another with each level after it.",
    ask: (design, job) => post("advancement/immortal-art", { design, job }),
    save: (designs, note, name) => run("Not kept", () => post("advancement/immortal-art", { designs }), async (result) => {
      data = result;
      await deps.reloadSheet();
      deps.toast("ok", `${name} ${note}`, "It counts in new fights.", 2600);
    }),
  });
  root.before(raise.node, forge.node);
  root.addEventListener("click", onClick);
  root.addEventListener("change", onChange);
  root.addEventListener("input", onInput);
}

export async function loadGrow() {
  const { $, fetchJson, h } = deps;
  try {
    data = await fetchJson(`/api/tabletop/characters/${encodeURIComponent(deps.projectId())}/advancement`);
    methodPreview=null;methodDraft={method_id:"",source:"",note:"",opportunity:"",completed:false};
    render();
  } catch (error) {
    $("grow-root").replaceChildren(h("p", { class: "muted" }, `Could not load what this character can learn: ${error.message}`));
  }
}

function gm() { return Boolean(deps.$("grow-gm")?.checked); }

async function post(path, body) {
  const session = await deps.fetchJson("/api/session");
  return deps.fetchJson(`/api/tabletop/characters/${encodeURIComponent(deps.projectId())}/${path}`, {
    method: "POST", headers: { "Content-Type": "application/json", "X-Foundry-Token": session.token }, body: JSON.stringify(body),
  });
}

function why(row) {
  if (row.legal) return null;
  return (row.reasons || []).join("; ") || "not legal now";
}

// Training and Tools for Harvesting and Gathering (combat/ext/gatherer_training.py). Its proficiency choice is made
// when the Aspect is learned, so its Learn button opens this form instead of posting a plain Learn.
const OTHER_TOOL = "__other__";
const PATH_OPTION_LABEL = { option_a: "Printed kit (Option A)", option_b: "Coin (Option B)" };
let learnDraft = null;   // {aspect_id, proficiency, other, reason, bonus_talent_id, equip, path_id, path_option, picks}

function trainingSource(aspectId) {
  return (data?.source_learning || []).find((row) => row.aspect_id === aspectId) || null;
}

function trainingName(draft) {
  return draft.proficiency === OTHER_TOOL ? draft.other.trim() : draft.proficiency;
}

// The server owns the spellings: proficiency_aliases maps each accepted spelling to its canonical name.
// Same rule as the server's _key: trimmed, casefolded, curly and straight apostrophes alike.
function proficiencyKey(name) {
  return String(name).replace(/\u2019/g, "'").trim().toLowerCase();
}

function canonicalProficiency(src, name) {
  return (src.proficiency_aliases || {})[proficiencyKey(name)] || "";
}

function heldProficiency(src, name) {
  const canonical = canonicalProficiency(src, name);
  return Boolean(canonical) && (src.already_proficient || []).includes(canonical);
}

function isStandardProficiency(src, name) {
  const canonical = canonicalProficiency(src, name);
  return Boolean(canonical) && (src.standard_proficiencies || []).includes(canonical);
}

// Kit choice menus for the Path and Path kit option the player picked (background menus are included with each).
function kitMenusFor(src, d) {
  // Once the class or background kit is on the sheet, the server adds only the gatherer's item: no kit picks are sent.
  if (src.equipment_assigned) return [];
  const pathId = d.path_id || (src.path_ids || [])[0] || "";
  return ((src.kit_menus || {})[pathId] || {})[d.path_option || "option_a"] || [];
}

function trainingBlock() {
  const { h } = deps;
  if (!learnDraft) return null;
  const src = trainingSource(learnDraft.aspect_id);
  if (!src) { learnDraft = null; return null; }
  const d = learnDraft;
  const name = trainingName(d);
  const artisan = Boolean(name) && !isStandardProficiency(src, name);
  const alreadyHeld = heldProficiency(src, name);
  // The sheet's skill row for this name does not say whether it is held; the save refuses it, so do not offer Learn.
  const unresolved = Boolean(canonicalProficiency(src, name)) && (src.unresolved_proficiencies || []).includes(canonicalProficiency(src, name));
  // A bonus talent is granted only for a proficiency the character already has (the server re-checks).
  // An unheld custom tool gets no bonus: the server refuses a bonus unless the proficiency is held.
  const bonusOpen = alreadyHeld && !unresolved;
  const hint = !name ? "Choose a proficiency to see what else it asks for."
    : unresolved ? `Your sheet does not say whether you already have ${name}. Record it on the sheet, then learn Harvesting and Gathering.`
    : alreadyHeld ? `You already have ${name}, so choose one Mortal Realm Harvesting and Gathering talent as your bonus.`
    : bonusOpen ? "If you already have this tool, choose one Mortal Realm Harvesting and Gathering talent as your bonus; otherwise leave it at no bonus."
    : "You do not have this yet, so it is granted now and there is no bonus talent.";
  const paths = src.path_ids || [];
  const pathName = (id) => id.split(".").pop().replace(/_/g, " ");
  const kitMenus = kitMenusFor(src, d);
  const field = (label, control) => h("label", { class: "powering-row" }, label, control);
  const canSave = Boolean(name) && !busy && !unresolved
    && (!artisan || (gm() && d.reason.trim().length > 0))
    && (!alreadyHeld || Boolean(d.bonus_talent_id))
    && (!d.equip || Boolean(src.background_id))
    // An assigned sheet already has its class or background kit: a Learn without a pick would drop the gatherer's kit for good.
    && (!src.equipment_assigned || Boolean(d.equip));
  return h("div", { class: "def-block", id: "grow-training" },
    h("strong", null, "Harvesting and Gathering: Training and Tools"),
    h("p", { class: "def-note" }, "Learning this Aspect gives you one proficiency: you add your proficiency bonus to checks that use that skill or tool. " +
      "If you already have that proficiency, you choose one Mortal Realm Harvesting and Gathering talent instead."),
    field("Proficiency ", h("select", { class: "input", dataset: { growLearn: "proficiency" } },
      h("option", { value: "", selected: !d.proficiency || null }, "Choose…"),
      ...src.proficiencies.map((p) => h("option", { value: p, selected: d.proficiency === p || null },
        isStandardProficiency(src, p) ? p : `${p} (GM ruling needed)`)),
      h("option", { value: OTHER_TOOL, selected: d.proficiency === OTHER_TOOL || null }, "Another artisan’s tool (GM ruling needed)"))),
    d.proficiency === OTHER_TOOL ? h("input", { type: "text", class: "input", placeholder: "Name the artisan’s tool", maxlength: 120,
      dataset: { growLearn: "other" }, value: d.other }) : null,
    artisan ? h("div", { class: "def-note" },
      `${name} is an artisan’s tool, so the GM must rule that it suits gathering and say why. Turn on the GM override to save.`,
      h("input", { type: "text", class: "input", placeholder: "Why it suits gathering", maxlength: 1000,
        dataset: { growLearn: "reason" }, value: d.reason })) : null,
    field("Bonus talent ", h("select", { class: "input", disabled: !bonusOpen || null, dataset: { growLearn: "bonus_talent_id" } },
      h("option", { value: "", selected: !d.bonus_talent_id || null }, "No bonus talent"),
      ...src.bonus_talents.map((row) => h("option", { value: row.id, selected: d.bonus_talent_id === row.id || null }, row.name)))),
    h("p", { class: "def-note" }, hint),
    field("Starting equipment ", h("select", { class: "input", disabled: !src.background_id || null, dataset: { growLearn: "equip" } },
      h("option", { value: "", selected: !d.equip || null }, src.equipment_assigned ? "Choose…" : "None now"),
      h("option", { value: "class", selected: d.equip === "class" || null }, "From my class"),
      h("option", { value: "background", selected: d.equip === "background" || null }, "From my background"))),
    d.equip && !src.equipment_assigned && (src.path_options || []).length > 1 ? field("Path kit ", h("select", { class: "input", dataset: { growLearn: "path_option" } },
      ...src.path_options.map((option) => h("option", { value: option, selected: (d.path_option || "option_a") === option || null }, PATH_OPTION_LABEL[option] || option)))) : null,
    d.equip ? kitMenus.map((menu) => field(menu.printed ? `Starting kit: ${menu.printed}` : "Starting kit choice ", h("select", { class: "input", dataset: { growPick: menu.choice_id } },
      ...menu.options.map((label, index) => h("option", { value: String(index), selected: (d.picks?.[menu.choice_id] ?? menu.fallback_index ?? 0) === index || null }, label))))) : null,
    h("p", { class: "def-note" }, src.equipment_assigned
      ? `Your starting equipment is already assigned, so the basic gatherer’s kit (${(src.kit_contents || []).join(", ")}) is added to it, once.`
      : `Starting equipment adds one basic gatherer’s kit (${(src.kit_contents || []).join(", ")}). It is added once, next to the equipment your class or background already gives.`),
    d.equip && !src.equipment_assigned && paths.length > 1 ? field("Class for the equipment ", h("select", { class: "input", dataset: { growLearn: "path_id" } },
      ...paths.map((id) => h("option", { value: id, selected: (d.path_id || paths[0]) === id || null }, pathName(id))))) : null,
    h("div", { class: "powering-row" },
      h("button", { type: "button", class: "btn btn-accent", disabled: !canSave || null, dataset: { growLearningSave: "1" } }, "Learn Harvesting and Gathering"),
      h("button", { type: "button", class: "btn", disabled: busy || null, dataset: { growLearningCancel: "1" } }, "Cancel")));
}

function learnButton(kind, row) {
  const { h } = deps;
  const blocked = (row.feature_choices || []).some((r) => !r.options.length);
  const allowed = !blocked && (row.legal || gm());
  return h("button", { type: "button", class: `btn ${row.legal ? "btn-accent" : ""}`, disabled: !allowed || busy || null,
                       dataset: { growAdd: kind, id: row.id },
                       title: blocked ? why(row) : row.legal ? "Learn it" : gm() ? "Add it anyway as a GM grant" : "Turn on the GM override to add it anyway" },
           row.legal ? "Learn" : "GM add");
}


// Ability scores (combat/table_advance.py): a GM respec sets all six scores under point-buy; a level increase adds
// bounded deltas at CL 4+. The server decides legality; this panel previews the modifiers the change would give.
let abilityDraft = { mode: "level_increase", values: {} };
const ABILITY_ORDER = ["STR", "DEX", "CON", "INT", "WIS", "CHA"];
const ABILITY_NAMES = { STR: "Strength", DEX: "Dexterity", CON: "Constitution", INT: "Intelligence", WIS: "Wisdom", CHA: "Charisma" };
const modOf = (score) => Math.floor((score - 10) / 2);
const signed = (n) => (n >= 0 ? `+${n}` : `${n}`);

function abilityDefaults() {
  const panel = data.ability_panel || {};
  if (abilityDraft.mode === "gm_respec") return { ...(panel.default_spread || {}) };
  return Object.fromEntries(ABILITY_ORDER.map((a) => [a, 0]));
}

function abilityPreview() {
  const panel = data.ability_panel || {};
  const current = panel.scores || {};
  const values = { ...abilityDefaults(), ...abilityDraft.values };
  if (abilityDraft.mode === "gm_respec") {
    // Only the server's authority may price a score; missing costs fail closed.
    const costs = panel.point_buy_cost || {};
    const spent = ABILITY_ORDER.reduce((s, a) => s + (costs[values[a]] ?? 0), 0);
    const cap = (panel.level_increase || {}).cap || 20;
    const rows = ABILITY_ORDER.map((a) => ({ a, from: current[a], base: values[a],
      bonus: (panel.respec_bonuses || {})[a] || 0,
      to: values[a] + ((panel.respec_bonuses || {})[a] || 0) }));
    const baseLegal = ABILITY_ORDER.every((a) => costs[values[a]] !== undefined) && spent === (panel.point_buy_budget || 27);
    const finalLegal = rows.every((r) => r.to >= 1 && r.to <= cap);
    return { legal: baseLegal && finalLegal, spent, rows,
      note: !baseLegal ? `Point-buy must be 8–15 and spend exactly ${panel.point_buy_budget || 27} points (now ${spent}).`
        : !finalLegal ? `Final scores, including earned increases, must be between 1 and ${cap}. A higher score requires the GM override.`
        : `Point-buy legal: ${panel.point_buy_budget} points. Earned Background and level increases are retained in the final scores.` };
  }
  const spent = ABILITY_ORDER.reduce((s, a) => s + (Number(values[a]) || 0), 0);
  const budget = (panel.level_increase || {}).budget || 2;
  const rule = panel.level_increase || {};
  const legal = (rule.cl || []).includes(data.cl) && !(rule.recorded_cls || []).includes(data.cl) &&
    spent === budget && ABILITY_ORDER.every((a) => {
      const increase = Number(values[a]) || 0;
      return (increase === 0 || (rule.deltas || []).includes(increase)) &&
        (current[a] ?? 0) + increase <= (rule.cap || 20);
    });
  return { legal, spent, rows: ABILITY_ORDER.map((a) => ({ a, from: current[a], to: (current[a] ?? 0) + (Number(values[a]) || 0) })),
    note: legal ? "Level increase legal: 2 points, +1 or +2 each." : `A level increase needs an unused opportunity at cultivation level ${(rule.cl || []).join(", ")}, exactly ${budget} points, and scores no higher than ${rule.cap || 20} (now ${spent} points).` };
}

// Plain text for the level-increase state: what is open now, or where the next one is.
function closedNote(rule) {
  const cl = rule.current_cl ?? data.cl;
  const after = rule.next_cl ? `The next level increase is at CL ${rule.next_cl}.` : "No level increase opportunities remain.";
  return (rule.recorded_cls || []).includes(cl)
    ? `The level increase at CL ${cl} is already recorded. ${after}`
    : `No level increase is open at CL ${cl}. ${after}`;
}

// "= 15 reset + 2 background + 2 at CL 8": the server's parts for one score, which add up to the shown score.
function scoreBreakdown(a) {
  const parts = ((data.ability_panel || {}).sources || {})[a] || [];
  if (!parts.length || (parts.length === 1 && parts[0].label === "total")) return "";
  const [first, ...rest] = parts;
  const tail = rest.map((p) => `${p.value < 0 ? "−" : "+"} ${Math.abs(p.value)} ${p.label}`).join(" ");
  return `= ${first.value} ${first.label}${tail ? ` ${tail}` : ""}`;
}

function abilityBlock() {
  const { h } = deps;
  const panel = data.ability_panel || {};
  const rule = panel.level_increase || {};
  const isRespec = abilityDraft.mode === "gm_respec";
  const values = { ...abilityDefaults(), ...abilityDraft.values };
  const pv = abilityPreview();
  const rows = (data.added && data.added.abilities) || [];
  const gmOn = gm();
  // A level increase is entered only when one is open now; the GM override keeps the boxes, marked as a grant.
  const levelOpen = Boolean(rule.available_now);
  const canEdit = isRespec || levelOpen || gmOn;
  const note = !isRespec && !levelOpen ? (gmOn ? "No level increase is open now. GM override is on, so recording saves a GM grant past the rules." : closedNote(rule)) : null;
  return h("details", { class: "def-block def-details", id: "grow-abilities", open: true },
    h("summary", null, h("span", { class: "def-label" }, `Ability scores (${rows.length} change${rows.length === 1 ? "" : "s"})`)),
    h("div", { class: "grow-modes" },
      h("label", null, h("input", { type: "radio", name: "grow-ability-mode", value: "level_increase", id: "grow-ability-mode-level", checked: !isRespec || null, dataset: { growAbilityMode: "level_increase" } }), " Level increase"),
      h("label", null, h("input", { type: "radio", name: "grow-ability-mode", value: "gm_respec", id: "grow-ability-mode-respec", checked: isRespec || null, dataset: { growAbilityMode: "gm_respec" } }), " GM score reset (set six base scores; spend exactly 27 points)"),
      isRespec ? h("button", { type: "button", class: "btn", disabled: busy || null, dataset: { growAbilitySpread: "1" } }, "Optimized starting scores") : null),
    note ? h("p", { class: "def-note grow-why" }, note) : null,
    h("div", { class: "grow-list" }, ...ABILITY_ORDER.map((a) => h("div", { class: "grow-row" },
      h("span", null, `${ABILITY_NAMES[a]} `, h("span", { class: "def-note" }, `score ${(panel.scores || {})[a] ?? "—"}${isRespec ? "" : ` (modifier ${signed(modOf((panel.scores || {})[a] ?? 10))})`}`),
        scoreBreakdown(a) ? h("span", { class: "def-note grow-breakdown", title: "How this score is made up" }, ` ${scoreBreakdown(a)}`) : null),
      canEdit ? h("input", { type: "number", class: "input", id: `grow-ability-${a}`, min: isRespec ? 8 : 0, max: isRespec ? 15 : 2, step: 1, value: values[a], dataset: { growAbility: a } }) : null))),
    canEdit ? h("p", { class: `def-note${pv.legal ? "" : " grow-why"}` }, pv.note) : null,
    canEdit ? h("p", { class: "def-note" }, "A higher score improves checks and saves using that ability; its modifier also affects attacks, defenses, or other numbers that use it.") : null,
    canEdit ? h("p", { class: "def-note" }, pv.rows.map((r) => isRespec
      ? `${ABILITY_NAMES[r.a]}: base ${r.base} ${signed(r.bonus)} earned = final ${r.to} (current ${r.from ?? "—"})`
      : `${ABILITY_NAMES[r.a]} ${r.from ?? "—"}→${r.to ?? "—"}`).join(" · ")) : null,
    canEdit ? h("div", { class: "powering-row" },
      h("button", { type: "button", class: "btn", disabled: busy || null, dataset: { growAbilitySave: "1" } }, "Record change"),
      h("span", { class: "def-note" }, "Recording updates ability modifiers, hit points, Armor Class, saving throws, initiative, skills, and technique attack and save numbers.")) : null,
    rows.length ? h("div", { class: "grow-list" }, ...rows.map((row) => h("div", { class: "grow-row" },
      h("span", null, `${row.reason === "gm_respec" ? "GM respec" : "Level increase"} at CL ${row.cl}: ${Object.entries(row.changes || {}).map(([a, v]) => `${ABILITY_NAMES[a]} ${row.reason === "gm_respec" ? v : signed(v)}`).join(", ")}`,
        row.gm ? h("span", { class: "badge badge-gm", title: "Past the rules, by the GM" }, "GM") : null),
      row.with_level ? h("span", { class: "def-note" }, "Use Undo last level to remove")
        : h("button", { type: "button", class: "btn", disabled: busy || null, dataset: { growAbilityRemove: String(row.index) } }, "Remove"))))
      : null);
}

// Redraw only the ability block (mode, spread, typing): no request, no whole-tab re-render.
function renderAbilities() {
  const old = deps.$("grow-abilities");
  if (old) old.replaceWith(abilityBlock());
  else render();
}

function render(inPlace = false) {
  const { h, $ } = deps;
  if (!data) return;
  if (data.recovery_error) {
    $("grow-root").replaceChildren(h("div", {class: "def-block"},
      h("p", null, data.recovery_error), h("h3", null, "Added at the table"),
      ...(data.added.acquisitions || []).map((row) => h("div", {class: "grow-row"},
        h("span", null, `${row.name} · ${row.attainment} · ${row.reference}`),
        h("button", {type: "button", class: "btn", disabled: busy || null, dataset: {growRemove: "acquisition", id: row.id}}, "Remove")))));
    return;
  }
  const gmOn = gm();
  const added = data.added || { aspects: [], talents: [] };
  const addedRows = [
    ...added.aspects.map((row) => ["aspect", row.id, `${row.name} (Aspect)`, row.gm, row.learning_benefit_labels, false]),
    ...added.talents.map((row) => ["talent", row.id, `${row.name}${row.cl ? ` · cultivation level ${row.cl}` : ""}${row.source ? ` · ${row.source}` : ""}`, row.gm, row.learning_benefit_labels, row.source === "level"]),
    ...(added.acquisitions || []).map((row) => ["acquisition", row.id, `${row.name} · ${row.attainment} · ${row.reference}`, false, [], false]),
    ...(added.feature_choices || []).map((row) => ["feature", String(row.index), `${row.name} (learning choice)`, false, [], false]),
  ];
  const head = h("div", { class: "def-block" },
    h("div", { class: "powering-row" },
      h("span", null, `CL ${data.cl} · ${data.realm} · ${(data.paths || []).map((p) => p.split(".").pop().replace(/_/g, " ")).join(" + ")}`),
      h("label", { class: "grow-gm", title: "Add what the rules don't allow; it is marked as a GM grant" },
        h("input", { type: "checkbox", id: "grow-gm", checked: gmOn || null }), " GM override")),
    h("p", { class: "def-note" }, "What you add here counts at the table and in every new fight. The character you built in the " +
      "Factory stays as it was. An Aspect is open when one of your Paths can learn it; a talent is legal when you know its " +
      "Aspect and meet its prerequisites."));
  const addedBlock = h("details", { class: "def-block def-details", open: true },
    h("summary", null, h("span", { class: "def-label" }, `Added at the table (${addedRows.length})`)),
    addedRows.length ? h("div", { class: "grow-list" }, ...addedRows.map(([kind, id, label, isGm, benefits, isLevel]) => h("div", { class: "grow-row" },
      h("span", null, label, isGm ? h("span", { class: "badge badge-gm", title: "Added past the rules by the GM" }, "GM") : null,
        ...(benefits || []).map((benefit) => h("span", { class: "def-note" }, benefit))),
      isLevel ? h("span", { class: "def-note" }, "Use Undo last level to remove")
        : h("button", { type: "button", class: "btn", disabled: busy || null, dataset: { growRemove: kind, id } }, "Remove"))))
      : h("p", { class: "def-note" }, "Nothing yet."));

  const sq = query.aspect.trim().toLowerCase();
  const aspects = (data.aspects || []).filter((row) => !sq || `${row.name} ${row.body_refining_variant?.label || ""}`.toLowerCase().includes(sq));
  const aspectBlock = h("details", { class: "def-block def-details", id: "grow-aspects", open: $("grow-aspects")?.open || null },
    h("summary", null, h("span", { class: "def-label" }, `Learn an Aspect (${(data.aspects || []).filter((r) => r.legal).length} open)`)),
    h("input", { type: "search", class: "input", id: "grow-aspect-q", placeholder: "Find an Aspect…", value: query.aspect }),
    h("div", { class: "grow-list" }, ...aspects.map((row) => h("div", { class: "grow-row" },
      h("span", null, row.body_refining_variant?.label || row.name,
        row.body_refining_variant?.gate_note ? h("span", { class: "def-note" }, ` — ${row.body_refining_variant.gate_note}`) : null,
        why(row) ? h("span", { class: "def-note grow-why" }, ` — ${why(row)}`) : null), learningFields(row), learnButton("aspect", row)))));

  const tq = query.talent.trim().toLowerCase();
  const talents = (data.talents || []).filter((row) => (!query.legalOnly || row.legal || (gmOn && row.gm))
    && (!tq || `${row.name} ${row.aspect}`.toLowerCase().includes(tq)));
  const talentBlock = h("details", { class: "def-block def-details", id: "grow-talents", open: $("grow-talents")?.open ?? true },
    h("summary", null, h("span", { class: "def-label" }, `Learn a talent (${(data.talents || []).filter((r) => r.legal).length} legal now)`)),
    h("div", { class: "powering-row" },
      h("input", { type: "search", class: "input", id: "grow-talent-q", placeholder: "Find a talent or Aspect…", value: query.talent }),
      h("label", null, h("input", { type: "checkbox", id: "grow-legal-only", checked: query.legalOnly || null }), " legal only")),
    h("div", { class: "grow-list" }, ...talents.map((row) => h("div", { class: "grow-row", title: row.summary || "" },
      h("span", null, h("strong", null, row.name), ` · ${row.aspect}${row.minimum_cl ? ` · CL ${row.minimum_cl}` : ""}`,
        why(row) ? h("span", { class: "def-note grow-why" }, ` — ${why(row)}`) : null),
      learningFields(row), learnButton("talent", row)))),
    null);

  const sourcePicker = h("label", { class: "powering-row" }, "Learning source ",
    h("select", { id: "grow-source", class: "input" }, ...(data.sources || ["campaign", "manual", "jade tablet"]).map((value) =>
      h("option", { value, selected: learningSource === value || null }, value === "campaign" ? "Campaign reward or training" : value === "manual" ? "Martial manual" : "Jade tablet"))));
  const children = [head, featureChoiceBlock(), methodBlock(), levelBlock(), abilityBlock(), addedBlock, insightBlock(), sourcePicker, talentBlock, trainingBlock(), aspectBlock].filter(Boolean);
  if (inPlace) patchGrowNode($("grow-root"), h("div", {id:"grow-root"}, ...children));
  else $("grow-root").replaceChildren(...children);
  forge.node.hidden = data.cl < data.forge.minimum_cl;
  raise.node.hidden = !data.immortal.places;
  if (busy) return; // data does not know yet what is being saved
  forge.update(data.forge.designs, data.forge.places);
  raise.update(data.immortal.designs, data.immortal.places);
}

// Method changes are cultivation events. Only the server calculates a preview.
let methodDraft = {method_id:"",source:"",note:"",opportunity:"",completed:false};
let methodPreview = null;

function methodBlock() {
  const {h}=deps, info=data.method_change;
  if (!info) return null;
  const selected=info.options.find(r=>r.id === methodDraft.method_id);
  const select=(key,label,rows)=>h("label",null,label," ",h("select",{class:"input",dataset:{methodField:key}},
    h("option",{value:""},"Choose…"),...rows.map(r=>h("option",{value:r.id,selected:methodDraft[key] === r.id || null},r.name))));
  return h("section",{id:"grow-method",class:"def-block"},h("h3",null,"Change Primary Method"),
    h("p",null,"Primary Method: "+info.primary.name),
    h("p",{class:"def-note"},"Only your Primary Method changes resource limits, breakthroughs, and Foundation relationships. Old Methods remain Known but inactive. Attainment Points (AP) advance a Path; only your Primary Method routes future points. PB means your proficiency bonus. Existing Path attainment, required choices, Foundation choices, scars, injuries, and deviations remain. No resources are restored."),
    h("p",{class:"def-note"},info.free_replacement
      ? "Your blank starting sect Method can be replaced freely for the first time; this is not a risky change."
      : "Requires a campaign source and completed downtime or story training. Not during combat, a short rest, or a daily loadout change."),
    select("method_id","New Primary Method",info.options.map(r=>({...r,name:r.name+(r.current ? " (current)" : "")+(!r.legal ? " — "+r.reasons.join("; ") : "")}))),
    selected ? h("div",null,h("p",null,selected.summary),
      ...[selected.foundation].map(t=>h("p",{class:"def-note"},t)),
      !selected.legal ? h("p",{class:"grow-why"},selected.reasons.join("; ")+" Requires GM override; recorded as a GM grant.") : null) : null,
    select("source","Campaign source",info.sources.map(s=>({id:s,name:s === "gm" ? "GM override" : s}))),
    h("label",null,"Name the source or permission ",h("input",{class:"input",value:methodDraft.note,maxLength:500,dataset:{methodField:"note"}})),
    select("opportunity","Completed cultivation opportunity",info.opportunities.map(s=>({id:s,name:s}))),
    h("label",null,h("input",{type:"checkbox",checked:methodDraft.completed || null,dataset:{methodField:"completed"}}),
      " Training or story event is complete; not a short rest or routine daily change."),
    h("div",{class:"powering-row"},h("button",{type:"button",class:"btn",disabled:busy || !selected || selected.current || (!selected.legal && !gm()) || null,dataset:{methodAction:"preview"}},"Preview Method change"),
      methodPreview ? h("button",{type:"button",class:"btn btn-accent",disabled:busy || null,dataset:{methodAction:"save"}},"Record Primary Method change") : null),
    methodPreview ? h("div",null,h("p",null,"New Primary Method: "+methodPreview.method.display_name+(methodPreview.change.gm ? " — GM grant" : "")),
      ...((methodPreview.statistics.primary_resource?.definitions) || []).map(p=>h("p",null,p.name+": "+p.current+" current / "+p.max+" maximum; no refill."))) : null,
    info.known.length ? h("p",{class:"def-note"},"Known Methods: "+info.known.map(r=>r.display_name+(r.state === "active" ? " (Primary)" : " (inactive)")).join(", ")) : null,
    ...info.history.map(r=>h("p",{class:"def-note"},r.name+" — "+r.source+(r.note ? ": "+r.note : "")+(r.gm ? " — GM grant" : "")+(r.free_replacement ? " — free starting sect replacement" : ""))),
    info.history.length ? h("button",{type:"button",class:"btn",disabled:busy || null,dataset:{methodAction:"undo"},title:"Undo later levels or remove later gains first."},"Undo last Method change") : null);
}

// Levels are gained on a page of their own (static/level); here stand those the character has, and the way back.
function levelBlock() {
  const {h}=deps, info=data.level_up || {};
  // The levels the character was built with, then those gained at the table.
  const review=[...(info.built || []),...(info.history || [])].map((r) => h("details",{id:"level-history-"+r.cl},
    h("summary",null,"Cultivation level "+r.cl),
    h("p",null,[...(r.features || []),...(r.talents || [])].map((v) => v.name).join(", ")),
    r.scores?.length ? h("p",null,"Ability scores: "+r.scores.join(", ")) : null,
    r.hit_points ? h("p",null,"Hit Points: "+r.hit_points) : null,
    r.foundation ? h("p",null,"Foundation: "+r.foundation.name+" — "+r.foundation.stage) : null));
  return h("section",{id:"grow-level-panel",class:"def-block"},h("h3",null,"Level up"),
    h("div",{class:"powering-row"},
      data.cl < 20 ? h("a",{class:"btn btn-accent",href:"/static/level/level.html?project="+encodeURIComponent(deps.projectId())},"Level up") : h("p",null,"Cultivation level 20 is the highest."),
      info.history?.length ? h("button",{type:"button",class:"btn",disabled:busy || null,dataset:{levelUndo:"1"},
        title:"Undo one level at a time; remove any later campaign gains first."},"Undo last level") : null),
    ...review);
}

// Re-mark keyed panel nodes in place: retain focus, scroll and open sections.
function patchGrowNode(current,next) {
  function patch(old,fresh) {
    if (old.nodeType !== fresh.nodeType || old.nodeName !== fresh.nodeName) {old.replaceWith(fresh);return;}
    if (old.nodeType === 3) {if(old.nodeValue !== fresh.nodeValue) old.nodeValue=fresh.nodeValue;return;}
    const wasOpen=old.tagName === "DETAILS" ? old.open : null;
    for (const a of [...old.attributes]) if (!fresh.hasAttribute(a.name)) old.removeAttribute(a.name);
    for (const a of [...fresh.attributes]) if (old.getAttribute(a.name) !== a.value) old.setAttribute(a.name,a.value);
    for (const key of ["checked","disabled","hidden"]) if (key in fresh) old[key]=fresh[key];
    if ("value" in fresh && old.value !== fresh.value) old.value=fresh.value;
    const keyed=new Map([...old.childNodes].filter((n) => n.id).map((n) => [n.id,n]));
    let i=0;
    for (const child of [...fresh.childNodes]) {
      let found=child.id ? keyed.get(child.id) : old.childNodes[i];
      if (found?.id && found.id !== child.id) found=null;
      if (!found) old.insertBefore(child,old.childNodes[i] || null);
      else {if(old.childNodes[i] !== found) old.insertBefore(found,old.childNodes[i] || null);patch(found,child);}
      i++;
    }
    while(old.childNodes.length>i) old.lastChild.remove();
    if(wasOpen !== null) old.open=wasOpen;
  }
  const x=globalThis.scrollX,y=globalThis.scrollY;
  patch(current,next);
  globalThis.scrollTo?.(x,y);
}

// Campaign gains use the same persisted record as every other Grow entry.
function insightBlock() {
  const { h, $ } = deps;
  const q = insightDraft.query.toLowerCase().trim();
  const rows = (data.insights || []).filter((row) => !q || (row.name + " " + row.text).toLowerCase().includes(q));
  return h("details", { class: "def-block def-details", id: "grow-insights", open: $("grow-insights")?.open ?? true },
    h("summary", null, h("span", { class: "def-label" }, "Insights gained in play")),
    h("p", { class: "def-note" }, "Record a lesson or reward without gaining a level. You gain the Insight's benefit, not its level-selection ability-score increase. The sheet explains which benefits the fight automates and which need the Game Master."),
    h("label", null, "Where it came from ", h("input", { class: "input", id: "grow-insight-note", maxlength: 240, value: insightDraft.note })),
    h("label", null, "Choice required by the Insight (if any) ", h("input", { class: "input", id: "grow-insight-choice", maxlength: 240, value: insightDraft.choice })),
    h("p", { class: "def-note" }, "The GM override confirms story prerequisites and chosen options; it cannot bypass level, known-feature, or repeat limits."),
    h("input", { class: "input", type: "search", id: "grow-insight-q", placeholder: "Find an Insight…", value: insightDraft.query }),
    h("div", { class: "grow-list" }, ...rows.map((row) => h("details", { class: "grow-row" },
      h("summary", null, row.name),
      h("p", { class: "def-note", style: "white-space:pre-wrap" }, row.text),
      why(row) ? h("p", { class: "grow-why" }, why(row)) : null,
      h("button", { type: "button", class: "btn", disabled: busy || (!row.legal && !gm() && !row.needs_choice) || null,
        dataset: { growInsight: row.id } }, "Record Insight")))),
    ...(data.added.insights || []).map((row) => h("div", { class: "grow-row" },
      h("span", null, row.name, " — ", row.note, row.choice ? " · " + row.choice : "", row.gm ? " (GM confirmed)" : ""),
      h("button", { type: "button", class: "btn", disabled: busy || null,
        dataset: { growRemove: "insight", id: String(row.index) } }, "Remove"))));
}

function learningFields(row) {
  const { h } = deps;
  return h("span", null, featureFields(row.id, row.feature_choices || []), ...(row.learning_choices || []).map((choice) => h("label", null, choice.label,
    h("select", { class: "input", dataset: { learningRecord: row.id, learningChoice: choice.id } },
      h("option", { value: "" }, "Choose…"),
      ...choice.options.map((o) => h("option", { value: o.id,
        selected: learning[row.id]?.[choice.id] === o.id || null }, o.name))))));
}

// Source-bound feature choices use the Path feature menu shape, on gains and
// for a missing creation answer. No pattern or ability list lives in the client.
function featureFields(recordId, rows) {
  const {h}=deps;
  return h("span", null, ...rows.map((row) => !row.options.length
    ? h("span", {class:"def-note grow-why"}, row.exhausted_reason)
    : h("label", null, row.prompt,
    h("select", {class:"input", dataset:{featureRecord:recordId, featureChoice:row.feature_id}},
      h("option", {value:""}, "Choose…"),
      ...row.options.map((o) => h("option", {value:o.id,
        selected:featureDraft[recordId]?.[row.feature_id] === o.id || null}, o.name))))));
}

function featureChoiceBlock() {
  const {h}=deps, {made}=deps.sheet().choices, rows=[...data.level_up.pending_feature_choices, ...data.pending_feature_choices];
  if (!rows.length && !made.length) return null;
  return h("section", {class:"def-block", id:"grow-feature-choices"},
    h("h3", null, "Lasting choices"),
    ...made.map((row) => h("p", null, h("strong", null, row.name), `: ${row.picked}`)),
    ...rows.map((row) => h("div", {class:"grow-row"}, featureFields(row.feature_id, [row]),
      h("button", {type:"button", class:"btn", disabled:busy || !featureDraft[row.feature_id]?.[row.feature_id] || null,
        dataset:{growFeatureSave:row.feature_id}}, "Record choice"))));
}

async function run(label, call, after) {
  busy = true;
  render();
  try {
    const result = await call();
    if (after) await after(result);
  } catch (error) {
    deps.toast("error", label, error.message, 4200);
  } finally {
    busy = false;
    render();
  }
}

function onClick(event) {
  const t = event.target;
  const methodAction=t.closest("[data-method-action]")?.dataset.methodAction;
  if (methodAction) {
    void run("Method change not recorded",()=>post("advancement/method"+(methodAction === "undo" ? "/undo" : ""),
      methodAction === "undo" ? {} : {...methodDraft,gm:gm(),save:methodAction === "save"}),async result=>{
        if (methodAction === "preview") methodPreview=result;
        else {
          data=result;methodPreview=null;methodDraft={method_id:"",source:"",note:"",opportunity:"",completed:false};
          await deps.reloadSheet();
        }
      });
    return;
  }
  if (t.closest("[data-level-undo]")) {
    void run("Level not undone", () => post("advancement/level/undo", {}), async (result) => {
      data = result;
      await deps.reloadSheet();
      deps.toast("ok", "Last level undone", "The sheet and new fights use this growth record.", 2600);
    });
    return;
  }
  const insight = t.closest("[data-grow-insight]");
  if (insight) {
    void run("Insight not recorded", () => post("advancement/insight", {
      record_id: insight.dataset.growInsight, note: insightDraft.note, choice: insightDraft.choice, gm: gm()
    }), async (result) => { data = result; await deps.reloadSheet(); });
    return;
  }
  if (t.closest("[data-grow-learning-save]") && learnDraft) {
    const d = learnDraft;
    const src = trainingSource(d.aspect_id);
    if (!src) return;
    const name = trainingName(d);
    // Post the server's canonical spelling, so a typed "NATURE" or "weaver's tools" is sent as the name the sheet holds.
    const proficiency = canonicalProficiency(src, name) || name;
    const learning = { proficiency };
    if (!isStandardProficiency(src, name)) learning.artisan_ruling = { tool: proficiency, reason: d.reason.trim() };
    // Send the bonus only where the server accepts it: a held proficiency, and a talent it offered for this Aspect.
    const offeredBonus = (src.bonus_talents || []).some((row) => row.id === d.bonus_talent_id);
    if (d.bonus_talent_id && offeredBonus && heldProficiency(src, name)) learning.bonus_talent_id = d.bonus_talent_id;
    if (d.equip) learning.equipment_assignment = { by: d.equip, background_id: src.background_id,
      path_id: d.path_id || (src.path_ids || [])[0] || "", path_option: d.path_option || "option_a",
      picks: Object.fromEntries(kitMenusFor(src, d).map((menu) => [menu.choice_id, d.picks?.[menu.choice_id] ?? menu.fallback_index ?? 0])) };
    void run("Not learned", () => post("advancement", { kind: "aspect", record_id: d.aspect_id, gm: gm(), source: learningSource, learning }), async (result) => {
      data = result;
      learnDraft = null;
      await deps.reloadSheet();
      deps.toast("ok", "Learned", "New fights use it.", 2200);
    });
    return;
  }
  if (t.closest("[data-grow-learning-cancel]")) { learnDraft = null; render(); return; }
  const feature = t.closest("[data-grow-feature-save]");
  if (feature) {
    const id=feature.dataset.growFeatureSave;
    const learned=data.pending_feature_choices.some((row) => row.feature_id === id); // came with an Aspect or talent; the rest belong to a Path, Insight or Foundation
    void run("Choice not recorded", () => learned ? post("advancement", {kind:"feature", record_id:id, feature_choices:featureDraft[id]})
      : post("advancement/feature-picks", {picks:featureDraft[id]}), async (result) => {
      data=result;delete featureDraft[id];await deps.reloadSheet();
    });
    return;
  }
  const add = t.closest("[data-grow-add]");
  if (add && add.dataset.growAdd === "aspect" && trainingSource(add.dataset.id)) {
    learnDraft = { aspect_id: add.dataset.id, proficiency: "", other: "", reason: "", bonus_talent_id: "", equip: "", path_id: "", path_option: "option_a", picks: {} };
    render();
    return;
  }
  if (add) {
    void run("Not added", () => post("advancement", { kind: add.dataset.growAdd, record_id: add.dataset.id, gm: gm(), source: learningSource, learning_choices: learning[add.dataset.id] || {}, feature_choices:featureDraft[add.dataset.id] || {} }), async (result) => {
      delete featureDraft[add.dataset.id];
      data = result;
      await deps.reloadSheet();
      deps.toast("ok", "Learned", "New fights use it.", 2200);
    });
    return;
  }
  const abilityMode = t.closest("[data-grow-ability-mode]");
  if (abilityMode) {
    abilityDraft = { mode: abilityMode.dataset.growAbilityMode, values: {} };
    renderAbilities();
    return;
  }
  if (t.closest("[data-grow-ability-spread]")) {
    abilityDraft = { mode: "gm_respec", values: { ...((data.ability_panel || {}).default_spread || {}) } };
    renderAbilities();
    return;
  }
  if (t.closest("[data-grow-ability-save]")) {
    const pv = abilityPreview();
    const values = { ...abilityDefaults(), ...abilityDraft.values };
    const changes = Object.fromEntries(ABILITY_ORDER.map((a) => [a, Number(values[a]) || 0]));
    const body = abilityDraft.mode === "gm_respec"
      ? { reason: "gm_respec", changes, cl: data.cl, note: "", gm: gm() }
      : { reason: "level_increase", changes: Object.fromEntries(Object.entries(changes).filter(([, v]) => v)), cl: data.cl, note: "", gm: gm() };
    void run("Not recorded", () => post("advancement/ability", body), async (result) => {
      data = result;
      abilityDraft = { mode: abilityDraft.mode, values: {} };
      await deps.reloadSheet();
      deps.toast(pv.legal ? "ok" : "warn", "Ability scores recorded", "The sheet and new fights use the new scores.", 2600);
    });
    return;
  }
  const abilityRemove = t.closest("[data-grow-ability-remove]");
  if (abilityRemove) {
    void run("Not removed", () => post("advancement/remove", { kind: "ability", record_id: abilityRemove.dataset.growAbilityRemove }), async (result) => {
      data = result;
      await deps.reloadSheet();
    });
    return;
  }
  const remove = t.closest("[data-grow-remove]");
  if (remove) {
    void run("Not removed", () => post("advancement/remove", { kind: remove.dataset.growRemove, record_id: remove.dataset.id }), async (result) => {
      data = result;
      await deps.reloadSheet();
    });
    return;
  }
}

function onChange(event) {
  if (event.target.dataset.methodField) {
    const t=event.target;methodDraft[t.dataset.methodField]=t.type === "checkbox" ? t.checked : t.value;
    methodPreview=null;render(true);return;
  }
  const t = event.target;
  if (t.dataset.growLearn && learnDraft) {
    learnDraft[t.dataset.growLearn] = t.value;
    if (t.dataset.growLearn === "path_id" || t.dataset.growLearn === "path_option") learnDraft.picks = {}; // kit choice ids are per Path and option
    render(); return;
  }
  if (t.dataset.growPick && learnDraft) { learnDraft.picks = { ...(learnDraft.picks || {}), [t.dataset.growPick]: Number(t.value) }; render(); return; }
  if (t.dataset.featureRecord) {
    (featureDraft[t.dataset.featureRecord] ||= {})[t.dataset.featureChoice]=t.value;
    render(true);return;
  }
  if (t.dataset.learningRecord) {
    const id = t.dataset.learningRecord;
    learning[id] ||= {};
    learning[id][t.dataset.learningChoice] = t.value;
    void run("Could not update learning choices", () => post("learning-preview", {
      kind: "aspect", record_id: id, learning_choices: learning[id],
    }), (result) => {
      const row = [...data.aspects, ...data.talents].find((r) => r.id === id);
      if (row) row.learning_choices = result.learning_choices;
      const keys = new Set(result.learning_choices.map((choice) => choice.id));
      learning[id] = Object.fromEntries(Object.entries(learning[id]).filter(([key]) => keys.has(key)));
    });
    return;
  }
  if (t.id === "grow-source") { learningSource = t.value; return; }
  if (t.id === "grow-gm") { methodPreview=null;render(); return; }
  if (t.id === "grow-legal-only") { query.legalOnly = t.checked; render(); return; }
}

let typing = 0;
function onInput(event) {
  if (event.target.dataset.growLearn && learnDraft) {
    learnDraft[event.target.dataset.growLearn] = event.target.value;
    const panel = deps.$("grow-training");
    if (panel) patchGrowNode(panel, trainingBlock());
    return;
  }
  if (event.target.dataset.methodField) {
    methodDraft[event.target.dataset.methodField]=event.target.value;methodPreview=null;
    const panel=deps.$("grow-method");if(panel) patchGrowNode(panel,methodBlock());return;
  }
  const ab = event.target.dataset && event.target.dataset.growAbility;
  if (ab) {
    const id = event.target.id;
    const start = event.target.selectionStart;
    const end = event.target.selectionEnd;
    abilityDraft.values = { ...abilityDraft.values, [ab]: Number(event.target.value) || 0 };
    renderAbilities();
    const input = deps.$(id);
    if (input) {
      input.focus();
      if (input.type === "text") input.setSelectionRange(start, end);
    }
    return;
  }
  const t = event.target;
  if (t.id === "grow-insight-note") { insightDraft.note = t.value; return; }
  if (t.id === "grow-insight-choice") { insightDraft.choice = t.value; return; }
  if (t.id === "grow-insight-q") {
    insightDraft.query = t.value;
    clearTimeout(typing);
    typing = setTimeout(() => { const at = t.selectionStart; render(); const again = deps.$("grow-insight-q");
      if (again) { again.focus(); again.setSelectionRange(at, at); } }, 150);
    return;
  }
  if (t.id === "grow-aspect-q" || t.id === "grow-talent-q") {
    query[t.id === "grow-aspect-q" ? "aspect" : "talent"] = t.value;
    clearTimeout(typing);
    typing = setTimeout(() => {
      const id = t.id, at = t.selectionStart;
      render();
      const again = deps.$(id);
      if (again) { again.focus(); again.setSelectionRange(at, at); }
    }, 150);
  }
}
