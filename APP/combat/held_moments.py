"""Moments that wait or come back: a push that lands later, what one ability holds back arriving now, and a kept picture of a creature."""

from __future__ import annotations

from typing import Any

from .typed_executor import CONDITION_PREFIX

IMAGE = CONDITION_PREFIX + "round_image"
DELAYED = CONDITION_PREFIX + "delayed_push"


def delay_push(ctx: Any, row: dict[str, Any]) -> None:
    """The feet this Reaction took off a push or a pull land at the end of the creature's next turn, by whoever pushed it."""
    engine, target, feet = ctx.engine, ctx.target, ctx.engine._typed_trigger_damage
    pusher = ctx.typed.get("triggering_source_id") or target.entity_id
    push = {"type": "forced_movement", "applies_to": "target", "distance_ft": feet, "direction": getattr(engine, "_push_direction", "away")}
    delay(engine, target, ctx.source, pusher, f"{ctx.action.display_name}: {feet} feet of push waiting", push)


def delay(engine, target, source, cause, label, effect):
    engine._apply_condition(target, DELAYED, source, cause, expires_on="END_OF_HOLDER_NEXT_TURN", unavoidable=True,
                            data={"label": label, "on_expire": [effect]})


def release(ctx: Any, row: dict[str, Any]) -> None:
    """What this ability holds back on anyone arrives now: its damage, its conditions, its push."""
    from . import deferred_damage
    from .effect_endings import SUPPRESSED_FLAG, restore_suppressed
    from .typed_executor import expired

    engine, actor, source = ctx.engine, ctx.actor, row.get("of") or ctx.source
    if state := row.get("state"):
        held = next(c for c in actor.conditions.values() if c.condition_id == CONDITION_PREFIX + "state." + state)
        engine._remove_condition_instance(actor, held.instance_id, source)
        return expired(engine, actor, held)
    whose = source.split("#")[0]  # an ability and its other answers are one
    for holder in list(engine.state.actors.values()):
        for held in list(holder.conditions.values()):
            if held.source_definition_id.split("#")[0] != whose:
                continue
            if held.condition_id == DELAYED:
                engine._remove_condition_instance(holder, held.instance_id, source)
                expired(engine, holder, held)
            elif held.condition_id == deferred_damage.CONDITION:
                deferred_damage.land(engine, holder, held)
        for waiting in list(holder.turn_flags.get(SUPPRESSED_FLAG) or []):
            if str(waiting.get("of")).split("#")[0] == whose:
                restore_suppressed(engine, holder, waiting)


def round_image(ctx: Any, row: dict[str, Any]) -> None:
    """The creature's space, Hit Points and conditions as they are now, kept for ``round_return``; a newer image replaces the older."""
    from .typed_executor import effect_subjects

    engine = ctx.engine
    for target in effect_subjects(ctx, row, harmful=False):
        for held in [held for held in target.conditions.values() if held.condition_id == IMAGE]:
            engine._remove_condition_instance(target, held.instance_id, ctx.source)
        engine._apply_condition(target, IMAGE, ctx.source, ctx.actor.entity_id, expires_on=row["expires_on"], unavoidable=True,
                                data={"label": f"Round Image: {target.current_hp} Hit Points", "position": target.position.model_dump(),
                                      "hp": target.current_hp, "conditions": list(target.conditions)})


# The conditions a return to the kept image can end.
ORDINARY_CONDITIONS = {"charmed", "frightened", "unconscious", "poisoned", "blinded", "deafened", "stunned",
                       "paralyzed", "restrained", "prone", "grappled", "incapacitated"}

def round_return(ctx: Any, row: dict[str, Any]) -> None:
    """Back to the kept image: its space (or the nearest free one within 15 feet), its Hit Points if they were more, and without the
    ordinary conditions gained since."""
    from . import zones
    from .typed_executor import run_effects

    engine, target = ctx.engine, ctx.target
    image = next((held.data for held in target.conditions.values() if held.condition_id == IMAGE), None)
    if image is None:
        return
    here, space = target.position, type(target.position)(**image["position"])
    if here != space:
        taken = engine._occupied_cells_except(target.entity_id)
        reach = engine.grid.reachable(space, movement_ft=15, occupied_cells=taken, difficult_cells=set(), footprint=engine._footprint(target))
        near = {space: 0} if space not in taken else {cell: cost for cell, (_path, cost) in reach.items() if cell != space}
        if near:
            target.position = min(near, key=near.get)
            zones.note(engine, ctx.source, target, f"{target.display_name} stands where the image was made.")
            zones.on_moved(engine, target, here, target.position, forced=True)
    for held in [held for key, held in target.conditions.items() if key not in image["conditions"]
                 and held.condition_id.removeprefix(CONDITION_PREFIX) in ORDINARY_CONDITIONS]:
        engine._remove_condition_instance(target, held.instance_id, ctx.source)
    if image["hp"] > target.current_hp:
        run_effects(ctx, [{"type": "healing", "applies_to": "target", "flat": image["hp"] - target.current_hp}])


def private_window(ctx, row):
    """Resolve only the listed action in the window. The paid technique stays on the outer delivery queue."""
    from .typed_executor import run_effects

    engine, user = ctx.engine, ctx.actor
    paused = []
    for other in engine.state.actors.values():
        if other is user or not other.active or engine._distance_actor_to_actor(user, other) > row['radius_ft']:
            continue
        data = {'label': 'Suspended', 'suspended': True, 'rule': {'no_actions': True, 'no_bonus_actions': True,
                'no_reactions': True, 'speed_zero': True, 'condition_immunities': ['forced_movement'], 'cant_hear': True}}
        engine._apply_condition(other, CONDITION_PREFIX + 'suspended', ctx.source, user.entity_id,
                                expires_on=None, unavoidable=True, data=data)
        paused.append((other, next(c for c in reversed(other.conditions.values()) if c.data.get('suspended'))))
    run_effects(ctx, row['effects'])
    for other, held in paused:
        engine._remove_condition_instance(other, held.instance_id, ctx.source)
    run_effects(ctx, row['after'])
