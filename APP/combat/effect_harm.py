"""Pure harm contract for recipient policy, Forge delivery, reactions and area risk.

True means harmful, False means beneficial/nonharmful, None means unclassified.
Engine effect kinds declare their leaf semantics in combat/effect_kinds.py (HARMFUL).
Unknown leaves retain the caller's conservative fallback; classification never
chooses recipients. Containers use the same child traversal, including zones.
"""

from typing import Any

from .roll_mode_semantics import roll_mode_harmful
from .typed_amounts import amount_bounds

CHILD_KEYS = ('effects', 'on_hit', 'on_miss', 'on_fail', 'on_success', 'triggers', 'inside')


def children(row):
    """Immediate typed payloads, including zone triggers/inside rows and branches."""
    for key in CHILD_KEYS:
        for child in row.get(key) or ():
            if isinstance(child, dict):
                yield child


def rows(effects):
    """Walk typed effects and trigger records without discarding containers."""
    for row in effects or ():
        if isinstance(row, dict):
            yield row
            yield from rows(children(row))


def classify_effect(row, *, saving_throw=False, recursive=True, ignore_self=False, numbers=None,
                    ability_mods=None, weapon=None, source_id=None):
    """Classify a payload; recursive=False classifies only its own operation.

    Save/zone containers defer to their children. An attack roll is itself an
    adverse operation, even when its riders are benefits or it deals no damage.
    Recipient consumers still enforce the enclosing scope before its children.
    Helpful stance and once-per-creature usage marks override apparent harm.
    Signed native modifiers use amount_bounds without rolling. An input the caller did not
    supply is bounded by what the rules fix about it (PB/CL nonnegative, unbounded above)
    or left open when its sign is the creature's own, so a penalty an offset can push across
    zero stays harmful and a benefit whose sign no input can cross does not. Attack modifiers
    are hostile when positive, AC/save/speed modifiers when negative. Native
    speed halving and set rows are hostile. ignore_self excludes activation
    costs at any depth for area membership.
    """
    kind = row.get('type')
    if ((ignore_self and row.get('applies_to') == 'self') or row.get('stance') == 'helpful' or
            (kind == 'mark' and row.get('once_per_creature'))):
        return False
    from .effect_kinds import HARMFUL
    declared = HARMFUL.get(kind)
    nested = list(children(row))
    if row.get('harmful') is not None:
        own = bool(row['harmful'])
    elif declared is not None:
        own = declared
    elif kind == 'attack':
        own = True
    elif kind == 'save':
        own = not nested
    elif kind == 'zone':
        # Opaque saving-throw outcomes retain the existing conservative risk;
        # outside a save, callers still choose the unknown enemy fallback.
        own = False if nested else (True if saving_throw else None)
    elif kind is None and (row.get('rule') or row.get('muffles')):
        # Continuous zone rows are operations too. Classify their rule semantics,
        # not their saved roster (an owner may widen hostile harm to everyone).
        # Helpful rows stay helpful, and unknown rule keys remain unclassified.
        rule = row.get('rule') or {}
        adverse = {'silenced', 'cant_hear', 'no_reactions', 'no_cp_regain',
                   'temp_hp_denied', 'healing_halved', 'healing_denied'}
        modes = [rule.get(key) for key in ('save_mode', 'check_mode', 'save_against', 'concentration_mode')]
        def disadvantage(value):
            return value == 'DISADVANTAGE' or (isinstance(value, dict) and
                                              any(disadvantage(v) for v in value.values()))
        own = True if (row.get('muffles') or any(rule.get(key) for key in adverse) or
                       any(map(disadvantage, modes)) or rule.get('attacked_with_if_sight') == 'ADVANTAGE') else None
        if own is None and rule.get('attacked_with_if_sight') == 'DISADVANTAGE':
            own = False  # Incoming Disadvantage protects the recipient.
    elif kind is None and nested:
        own = False
    elif kind in {'advantage', 'disadvantage'}:
        own = roll_mode_harmful(row, source_id)
    elif kind in {'damage', 'extra_damage', 'condition', 'reaction_denied',
                  'forced_movement', 'healing_reduction', 'spend_resource',
                  'mark', 'vulnerability', 'deny_temp_hp', 'deny_invisible',
                  'deny_reactions_against', 'suppress_resistance', 'take_weapon', 'drop_item'}:
        own = True
    elif kind in {'speed', 'ac_bonus', 'attack_modifier', 'save_modifier'}:
        # These native rows encode magnitude differently from most typed effects:
        # speed uses `amount` (including halved/becomes), while AC can use amount
        # or flat. Keep that execution vocabulary in the shared harm contract.
        amount_row = ({**row, 'flat': row.get('amount')} if 'amount' in row else row)
        if kind == 'speed' and (row.get('halved') or row.get('becomes') is not None):
            own = True
        else:
            low, high = amount_bounds(amount_row, numbers, ability_mods=ability_mods, weapon=weapon)
            # ``low``/``high`` are the ends of the range the row's own amount can take, not one
            # reading of it. ``None`` is an unbounded end: some input (an ability modifier, an
            # unknown formula) was not supplied and the rules fix no sign for it, so only the
            # conservative reading is available. An attack_modifier harms when it can *rise* above
            # zero; AC/save/speed harm when it can *fall* below it.
            own = (high is None or high > 0) if kind == 'attack_modifier' else (low is None or low < 0)
    elif kind == 'next_damage_taken_bonus':
        own = True
    elif kind in {'healing', 'temp_hp', 'gain_resource', 'remove_condition',
                  'resistance', 'immunity', 'half_damage', 'cost_reduction'}:
        own = False
    else:
        own = True if saving_throw and not nested else None
    if not recursive or not nested:
        return own
    values = [classify_effect(child, saving_throw=saving_throw or kind == 'save', ignore_self=ignore_self,
                              numbers=numbers, ability_mods=ability_mods, weapon=weapon, source_id=source_id)
              for child in nested]
    if own is True or True in values:
        return True
    if own is None or None in values:
        return None
    return False


# --- tabik_dark (moved verbatim from combat/ext/tabik_dark.py)
# Shared area mechanics for owned zones: zone_made_now (the area a use just made), republish (re-publish a changed area
# so a saved fight replays it as the same area), _recenter, movable (areas a character may move), the ``move_zone`` effect
# and the ``skill_check`` effect. Shared by combat/ext/effect_kinds registrations, ash_talents and zone_mover (the stripped
# tabik_ninpo and disease add-ons in reference/ read the same helpers).
#
# The old Way of Darkness add-on is kept read-only in reference/addons/combat/ext/tabik_dark.py (STRIPALL 2026-12-07).
# ------------------------------------------------------------------------------------------------ helpers
def zone_made_now(ctx: Any) -> Any:
    """The area this use of the ability just made."""
    made = [zone for zone in ctx.engine.state.zones.values()
            if zone.active and zone.owner_id == ctx.actor.entity_id and zone.source_definition_id == ctx.source]
    return max(made, key=lambda zone: zone.zone_id.rsplit(":", 1)[-1].zfill(12), default=None)


def republish(engine: Any, zone: Any, source: str) -> None:
    """A changed area is published again (a saved fight replays it as the same area)."""
    from . import zones

    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
    zones.sync_inside(engine, source)


def _recenter(engine: Any, zone: Any, center: Any) -> None:
    from . import zones

    zone.center = center
    zone.affected_cells = zones._cells(engine, center, {"size_ft": zone.trigger_profile.get("size_ft"), "shape": zone.trigger_profile.get("shape"),
                                                        "spreads": zone.trigger_profile.get("spreads"),
                                                        # A run of connected cubes keeps the shape it was made with when the
                                                        # area is moved: the direction is the one stored on the area, not
                                                        # one re-decided from wherever its owner now stands.
                                                        **({"blocks": int(zone.trigger_profile["blocks"]),
                                                            "blocks_along": zone.trigger_profile.get("blocks_along")}
                                                           if int(zone.trigger_profile.get("blocks") or 1) > 1 else {})})  # not through walls (docket)


def movable(engine: Any, actor: Any, name: str = "Darkness") -> list[Any]:
    from . import zones

    return [zone for zone in zones.typed_zones(engine)
            if zone.owner_id == actor.entity_id and (zone.trigger_profile.get("name") or "") == name and not zone.trigger_profile.get("wall")
            and not zone.trigger_profile.get("anchor_id") and (zone.duration_rounds is not None or zone.concentration_link)]


def move_zone(ctx: Any, eff: dict[str, Any]) -> None:
    engine = ctx.engine
    aim = getattr(ctx.intent, "destination", None)
    name = str(eff.get("zone_name") or "Darkness")
    rows = movable(engine, ctx.actor, name)
    if aim is None or not rows:
        ctx.rider(f"No {name} of yours to move.")
        return
    zone = min(rows, key=lambda row: (engine.grid.distance_ft(row.center, aim), row.zone_id))
    if eff.get("choose_zone"):
        from .ext.needle import CHOICE, ask, checkpoint_id

        eligible = sorted((row for row in rows if engine.grid.distance_ft(row.center, aim) <= int(eff.get("max_ft") or 30)),
                          key=lambda row: row.zone_id)
        selected = ask(engine, ctx.intent, checkpoint_id(engine, "ROLLING_BLACKOUT_AREA", ctx.actor.entity_id),
            ctx.actor, CHOICE + "rolling_blackout_area", [row.zone_id for row in eligible],
            labels={row.zone_id: f"{name} centered at ({row.center.x}, {row.center.y})" for row in eligible},
            preferred=[zone.zone_id], prompt=f"Rolling Blackout: {ctx.actor.display_name} moves Darkness; choose the area to move up to 30 feet")
        if not selected:
            return
        zone = engine.state.zones[selected[0]]
    if engine.grid.distance_ft(zone.center, aim) > int(eff.get("max_ft") or 30):
        ctx.rider(f"{name} moves at most {int(eff.get('max_ft') or 30)} feet.")
        return
    ctx.actor.turn_flags[f"moved_zone:{name}"] = True  # Smoke Veil: once during each turn
    _recenter(engine, zone, aim)
    republish(engine, zone, ctx.source)


def skill_check(ctx: Any, eff: dict[str, Any]) -> None:
    """The creature's ability check with a skill against the area maker's Cultivation Save DC (Shadow Slick: "a Dexterity
    (Acrobatics) check"); ``on_fail`` runs on it when it fails. Every actual
    check publishes its ability/skill in the native d20 scope, even without a
    tool, so finalized next-check riders can consume the roll they modify."""
    from dataclasses import replace
    from .check_context import metadata_document
    ctx = replace(ctx, check_metadata=metadata_document(eff.get("metadata")))
    creature = ctx.actor if eff.get('applies_to') == 'self' else ctx.target
    if creature is None or not creature.active:
        return
    from .ability_checks import modifier, skill

    ability = str(eff.get("ability") or "DEX").upper()[:3]
    from .ability_checks import ability_modifier

    fallback = ability_modifier(creature, ability,
        fallback=modifier(creature.dexterity_score) if ability == "DEX" else None)
    bonus = skill(ctx.engine, creature, str(eff.get("skill") or ""), fallback)
    dc = int(eff["dc"]) if "dc" in eff else int(ctx.numbers.get("save_dc") or 10)
    from .typed_executor import check_modes

    # Preserve independent sources until all contextual benefits/penalties are
    # known; adding a mode after cancellation would lose that provenance.
    skill_name = str(eff.get("skill") or "") or None
    modes = check_modes(creature, ability, skill_name, engine=ctx.engine, against_creature=ctx.actor,
                        metadata=ctx.check_metadata)
    mode = next(iter(modes)) if len(modes) == 1 else "NORMAL"

    # General, explicit inventory provenance. A skill label alone never names
    # an actual tool. Missing/uncarried references remain unknown and inert.
    from .item_uses import tool_use
    reason = f"CHECK:{ctx.source}:{eff.get('skill')}"
    used_tool = tool_use(ctx.engine, creature, eff)
    scope = ctx.engine.d20_scope({'kind': 'check', 'actor_id': creature.entity_id,
            'target_id': creature.entity_id, 'source_id': ctx.source,
            'reason': reason, 'skill': skill_name, 'ability': ability, 'dc': dc,
            'used_tool': used_tool})
    with scope:
        roll = ctx.engine.roller.d20(modifier=bonus, actor_id=creature.entity_id, reason=reason,
                                     mode=mode)
    ctx.engine._record_roll(roll)
    from .ext.d20_floor import floored

    roll = floored(ctx.engine, creature, roll, dc)
    failed = roll.total < dc
    ctx.engine._append_event("CHECK_ROLLED", ctx.source, actor_id=creature.entity_id, target_ids=(creature.entity_id,),
                             payload={"actor": roll.model_dump(mode="json"), "dc": dc, "success": not failed, "skill": eff.get("skill"),
                                      **({"check_metadata": ctx.check_metadata} if ctx.check_metadata else {})})
    if failed:
        from . import typed_executor

        typed_executor.run_effects(ctx, [dict(row) for row in eff.get("on_fail") or []])
