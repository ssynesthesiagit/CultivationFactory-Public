// The fight's live state of one creature, read once from the table's state for every view of it: the table's panels and
// the pop-out sheet. character-sheet.js draws it.
import {plainSource} from "./attack-groups.js?v=variants1";
import {draftButtonStates, overlayButtonStates} from "./option-composition.js?v=optdraft1";

// Bookkeeping is not a condition of the creature: a dropped item lies on the map, being back under capacity is simply normal
// Speed, and a pick an ability remembers for its next use is a setting. Encumbered is shown.
const BOOKKEEPING = /\.(dropped_item|unburdened|shaping|augments|[a-z_]+_(?:choice|pick)|destruction_(?:blast|tether)_type|open_the_gate)$/;
// A mark named after a benefit ("Temporary Hit Point") is a misread line of a technique's text, not a mark any rule reads.
const MISREAD = /^condition:typed\.mark\.temporary_hit_points?\./;
// What stays as it is all fight long: a held item, an awake Gun, a sense, a benefit waiting for its moment.
const STEADY = /^condition:typed\.(?:held_object$|sense$|save_against$|mark\.|awake\.)/;
export const shownCondition = row => !row?.hidden && !BOOKKEEPING.test(row?.condition_id || "") && !MISREAD.test(row?.condition_id || "");

// The engine decides the tone (combat/condition_tone.py): what the condition does to its bearer, and whose side applied it.
const TONE_MEANING = {harmful: "red: this works against it", beneficial: "green: this helps it", neutral: "grey: a note for play"};
export const conditionTone = row => row?.tone in TONE_MEANING ? row.tone : "harmful";

/** What a condition does, in words. `info` is what /api/tabletop/conditions sends. */
export function conditionText(row, info) {
  const what = row?.detail || ruleText(info[String(row?.condition_id || "").split(".").pop()]);
  return what ? `${what.replace(/\.$/, "")}. Pill colour: ${TONE_MEANING[conditionTone(row)]}.` : "";
}

function ruleText(rule) {
  if (!rule) return "";
  if (rule.player_card) return rule.player_card.text;
  return [(rule.mechanics || []).map(line => line.replace(/\.$/, "")).join("; "), rule.reading].filter(Boolean).join(". ");
}

function condition(row, info) {
  // The engine's card also says who applied it and how long it lasts.
  const card = info[String(row.condition_id || "").split(".").pop()]?.player_card;
  return {condition_id: row.condition_id, display_name: row.display_name || row.condition_id, tone: conditionTone(row),
    steady: STEADY.test(row.condition_id || "") && conditionTone(row) !== "harmful",
    hover: row.hover?.player_card ? row.hover : card && {player_card: card}, text: conditionText(row, info)};
}

const armorClass = actor => actor.defenses?.find(row => row.defense_id === "defense:armor_class")?.value;

/**
 * `state` is the table's state and `actor` a creature of its presentation. `manual`: a person plays it. `draft`: the option
 * draft open for its decision (option-composition.js), or null. `pendingChoice`: what the table is asking its player.
 * `reaction`: the sign of its Reaction (combat/reaction_spent.py), for a fighter of this screen.
 */
export function liveActor(actor, {state, matchId, manual, sheet = null, draft = null, pendingChoice = null, conditionInfo = {}, reaction = null}) {
  const p = state.presentation, menu = state.menu, id = actor.entity_id;
  const current = id === p.current_actor_id && !p.terminal;
  const own = current && menu?.manual ? menu : null;
  const drafted = draft?.dirty ? new Set(Object.values(own?.composition || {}).map(pick => `act:${pick.family}`)) : new Set();
  const options = state.shapes?.[id] || [], rows = draft ? draft.project(options) : options;
  for (const entry of rows) {
    if (!drafted.has(`act:${entry.base}`)) continue;
    for (const choice of entry.choices || []) if (choice.activation) drafted.add(choice.button_id);
  }
  // A draft's costs are checked by its preview: the refusals of the choices now saved do not describe it.
  const reasons = current ? Object.fromEntries(Object.entries(state.unavailable_reasons || {}).filter(([key]) => !drafted.has(key))) : {};
  // The chosen augment combination stands in for its ability (alias_of). A header listed before its choices were checked can
  // be one the server already refuses.
  const offered = own ? [...own.actions.flatMap(group => [group.source_definition_id, group.alias_of]).filter(Boolean).map(source => `act:${source}`), ...drafted,
    ...rows.flatMap(entry => (entry.modifiers || []).filter(row => row.candidate_id).map(row => row.button_id)),
    ...(own.end_turn ? ["turn:end"] : [])].filter(key => !reasons[key]) : [];
  // In an Assisted turn the server ranks the abilities (source:<ability>) and their targets (<candidate>).
  const ability = ranked => own.actions.find(group => ranked === `source:${group.source_definition_id}` || group.options?.some(option => option.candidate_id === ranked));
  const suggested = own?.turn_mode === "Assisted" ? [["Action", 3], ["Bonus action", 2]].map(([slot, most]) => ({most,
    ids: (own.ranked_slots?.[slot] || []).map(ability).filter(Boolean).flatMap(group => [`act:${group.source_definition_id}`, ...group.alias_of ? [`act:${group.alias_of}`] : []])})) : [];
  const states = state.button_states?.[id] || {};
  return {
    type: "actor", actor_id: id, match_id: matchId, reaction, state_version: menu?.state_version,
    hp: {current: actor.hit_points.current, maximum: actor.hit_points.maximum, temporary: actor.hit_points.temporary || 0},
    armor_class: armorClass(actor), armor_base: actor.armor_base, armor_modifiers: actor.armor_modifiers || [],
    damage_defenses: actor.damage_defenses || null,
    speed_ft: actor.speed_ft, fly_speed_ft: actor.fly_speed_ft, altitude_ft: actor.altitude_ft, hover: actor.hover, on_roof: actor.on_roof, roof_height_ft: actor.roof_height_ft,
    resources: (actor.resources || []).filter(row => !/^resource:(uses|item\.alchemy|alchemy\.place)/.test(row.resource_id) && row.maximum > 0),
    circuit: actor.circuit, follow_call: own?.follow_call,
    conditions: (actor.conditions || []).filter(shownCondition).map(row => condition(row, conditionInfo)),
    // Its puppets, companions and spirits that are on the map.
    creatures: p.actors.filter(row => row.owner_id === id && row.summon_status === "present").map(row => ({display_name: row.display_name,
      current: row.hit_points.current, maximum: row.hit_points.maximum, armor_class: armorClass(row), speed_ft: row.speed_ft,
      conditions: (row.conditions || []).filter(shownCondition).map(entry => entry.display_name)})),
    // `waiting`: the turn is this player's, and the server is still working out what it can do.
    turn: {is_current: current, manual, waiting: current && manual && !menu, action: Boolean(actor.turn_state?.action), bonus_action: Boolean(actor.turn_state?.bonus_action),
      reaction: Boolean(actor.turn_state?.reaction), movement_ft: actor.movement_remaining_ft},
    pending_choice: pendingChoice || (state.pending_action ? {kind: "question"} : null),
    move_costs: Object.fromEntries((own?.actions || []).filter(group => group.move_cost).map(group => [`act:${group.source_definition_id}`, group.move_cost])),
    legal_button_ids: offered, suggested, unavailable_reasons: reasons, menu_rows: own && sheet ? menuRows(own, reasons, sheet.buttons) : [],
    weapon_copies: actor.weapon_copies || [], equipment_state: actor.equipment_state || null,
    button_states: draft ? overlayButtonStates(states, draftButtonStates(draft, options)) : states,
    attack_modifier_rows: rows.flatMap(entry => entry.modifiers || []),
  };
}

// What the fight offers beyond the character's own buttons: a door in reach, a weapon picked up here, a rider's combination,
// and everything a creature without a sheet can do. Settings show with their ability, and an ability with switches is offered
// in each of its versions too. Items have their panel.
function menuRows(menu, reasons, buttons) {
  const own = new Set(buttons.map(b => b.id)), switched = new Set(buttons.map(b => b.parent));
  return menu.actions.filter(group => !group.item && !group.shape && !group.stores_setting)
    .map(group => ({id: `act:${group.source_definition_id}`, label: group.label, kind: "combat", economy: group.economy,
      description: group.description, hover: group.hover, detail: {cost: group.cost_label}, variant: group.variant,
      combat: {source_definition_id: group.source_definition_id}, alias: group.alias_of}))
    .filter(row => !reasons[row.id] && !own.has(row.id) && !own.has(`act:${row.alias}`) && !switched.has(plainSource(row)));
}

// A creature without a sheet of its own (a summons, a map's guardian) has only what the fight offers it.
export const NO_SHEET = {buttons: [{id: "turn:end", label: "End turn", kind: "combat", economy: "FREE", combat: {end_turn: true}}]};
