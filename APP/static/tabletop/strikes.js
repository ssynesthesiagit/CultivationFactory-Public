// The short pictures of a fight: what each event of it shows on the ground (board.strikes). Nothing here waits; the words
// and dice of tabletop.js playEventBatch keep the time.
const TINTS = {FIRE: "#ff8a3c", COLD: "#a8dcff", LIGHTNING: "#a9b8ff", THUNDER: "#cfd6ea", ACID: "#b6e04a", POISON: "#8fd05a",
  NECROTIC: "#a070d8", RADIANT: "#ffe9a0", FORCE: "#b48cff", PSYCHIC: "#ff9adf", RUIN: "#d0486a"};
const LEFT = {FIRE: "soot", LIGHTNING: "soot", COLD: "rime", ACID: "etch", POISON: "etch", NECROTIC: "blight", RUIN: "blight", THUNDER: "dust"};   // what each leaves on the ground
const STEEL = "#e8e4da", QI = "#ffd890";
// The family is part of the rules key, even on a miss or a use with no damage.
const FAMILY = {fire: TINTS.FIRE, ice: TINTS.COLD, lightning: TINTS.LIGHTNING, poison: TINTS.POISON, force: TINTS.FORCE,
  water: "#60caff", air: "#c2f5ef", earth: "#dfad73", metal: STEEL, verdant_growth: "#90d880", blood: "#ff5268", dark: "#9266dd",
  radiance: TINTS.RADIANT, sound: "#c8c0ff", spirit_companions: "#8fe8d8", chakra: "#ff7454", sand: "#e6be78", smoke: "#b5becb",
  ash: "#bcaaa0", magma: "#ff5a1a", shadow: "#a690d9", death: TINTS.NECROTIC, disease: TINTS.POISON, life: "#9be08a",
  vitality: "#9be08a", flowers: "#ffaacd", illusion: "#c89aff", stars: "#8a8cff", music: "#c8c0ff", glass: "#bfe0d4",
  chakra_imbuement: "#ff7454", yang: TINTS.RADIANT, yin: "#a8b8ff", void: "#906ddd", weather: "#95d6ed"};
function family(source) {
  const key = source.replace(/^action:typed\.[^.]+\./, "");
  return FAMILY[key.match(/^(?:tianxia\.(?:talent|path|aspect)\.|manual\.)([^.]+)/)?.[1] || key.split("_BASE_")[0].toLowerCase()];
}

// events: one batch, as the table plays it. at(id): {x, y, size, flesh} of a creature or object, or undefined; flesh bleeds. Returns the
// pictures of one event: rows for the scene's burst.
export function strikes(events, at) {
  // A counterattack can share the transaction. Match each roll to its own first damage.
  const steps = new Map(), types = new Map();
  const key = row => row.raw?.transaction_id + "/" + row.actor_id;
  for (const row of events) {
    if (row.event_type !== "ATTACK_ROLLED" && row.event_type !== "DAMAGE_COMMITTED") continue;
    const id = key(row), step = steps.get(id) || {attacked: new Map(), hurt: 0, type: null}, target = row.target_ids?.[0];
    if (row.event_type === "ATTACK_ROLLED") step.attacked.set(target, row);
    if (row.event_type === "DAMAGE_COMMITTED") {
      const type = row.raw.payload.damage_type, roll = step.attacked.get(target);
      if (roll && !types.has(roll)) types.set(roll, type);
      step.hurt++;
      step.type ||= type;
    }
    steps.set(id, step);
  }
  return row => {
    const payload = row.raw?.payload || {}, source = row.source_definition_id || "";
    const from = at(row.actor_id), to = at(row.target_ids?.[0]), size = to?.size || 1;
    const far = from && to && Math.max(Math.abs(from.x - to.x), Math.abs(from.y - to.y)) > (from.size + size) / 2 + .6;
    switch (row.event_type) {
      case "INTENT_ACCEPTED": {
        if (!from || !/typed|talent|feature/.test(source) || /^action:typed\.[^.]+\.(weapon|natural|improvised)\./.test(source)) return [];
        const type = steps.get(key(row))?.type;
        return [{kind: "cast", to: from, size: 1.3 * from.size, ms: 650, tint: TINTS[type] || family(source) || (type ? STEEL : QI)}];
      }
      case "REACTION_RESOLVED": return from ? [{kind: "guard", to: from, size: 1.15 * from.size, ms: 520, tint: family(source) || "#9cc4ff"}] : [];
      case "SUMMON_APPEARED": return payload.position ? [{kind: "cast", to: payload.position, size: 1.5, ms: 800, tint: QI}] : [];
      case "ATTACK_ROLLED": {
        if (!to) return [];
        const missed = payload.provisional_hit === false, type = types.get(row), tint = TINTS[type] || family(source) || STEEL;
        return far || (from && !missed && (type === "PIERCING" || TINTS[type])) ? [{kind: "bolt", from, to, size: 1, ms: 480, tint}, ...missed ? [{kind: "miss", to, size, ms: 500, wait: 420, tint}] : []]
          : [{kind: missed ? "miss" : type === "BLUDGEONING" ? "blast" : "slash", from: from || to, to, size: 1.3 * size, ms: 480, wait: 120, tint}];
      }
      case "DAMAGE_COMMITTED": {
        if (!to) return [];
        const tint = TINTS[payload.damage_type] || family(source) || STEEL;
        if (!payload.hp_damage) return [{kind: "guard", to, size: 1.1 * size, ms: 520, tint: STEEL}];
        const type = payload.damage_type, much = size * (.55 + Math.min(payload.hp_damage, 60) / 80);
        const mark = LEFT[type] ? {kind: LEFT[type], size: much * 1.2, rays: 1} : TINTS[type] ? null : to.flesh ? {kind: "blood", size: much, drops: 1} : {kind: "dust", size: much, rays: 1};
        const step = steps.get(key(row)), struck = step.attacked.has(row.target_ids[0]), hit = {kind: step.hurt > 1 || struck || !far ? "hit" : "blast", to, size: 1.2 * size, ms: 560, tint, wait: struck ? 0 : 160, mark};
        return struck || !far || step.hurt > 1 ? [hit] : [{kind: "beam", from, to, size: 1, ms: 420, tint}, hit];
      }
      case "HEALING_APPLIED": return [{kind: "heal", to: to || from, size: 1.2 * (to || from)?.size, ms: 900, tint: "#9be08a"}];
      case "TEMP_HP_GRANTED": return [{kind: "guard", to: to || from, size: 1.2 * (to || from)?.size, ms: 700, tint: "#9cc4ff"}];
      case "ENTITY_DEFEATED": return [{kind: "fall", to: from, size: 1.4 * from?.size, ms: 900, tint: STEEL, mark: from?.flesh ? {kind: "blood", size: 1.1 * from.size} : null}];
      default: return [];
    }
  };
}

// What a fight has left on the ground so far, for a page that opens it later: the pictures of its blows that leave a mark, each where its creatures
// stood at that moment. events: the whole log; at: as above, where they are now.
export function traces(events, at) {
  const stood = new Map(), walks = row => row.event_type === "MOVEMENT_COMMITTED" && row.raw?.payload?.path;
  for (const row of events) if (walks(row) && !stood.has(row.actor_id)) stood.set(row.actor_id, walks(row)[0]);
  const pictures = strikes(events, id => {
    const now = at(id), then = stood.get(id), shift = now && (now.size - 1) / 2;
    return now && then ? {...now, x: then.x + shift, y: then.y + shift} : now;
  });
  return events.flatMap(row => {
    if (walks(row)) stood.set(row.actor_id, row.raw.payload.destination || walks(row).at(-1));
    return pictures(row).filter(picture => picture.mark);
  });
}
