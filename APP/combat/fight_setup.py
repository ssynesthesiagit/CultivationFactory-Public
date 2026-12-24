"""Owned initiative/setup work, committed before the first turn starts.

Consumers declare tasks without changing state, then resolve their own task using
the ordinary choice transport and evented effects. No interactive constructor.
"""
from .alternative_payments import owned
from .gate2_runtime_models import FightSetupTask

SOURCE = 'system:combat.fight_setup'


def collect(engine):
    tasks = []
    for row in ask_initiative_tasks(engine) or ():
        task = FightSetupTask.model_validate(row)
        actor = engine.state.actors.get(task.actor_id)
        if actor is None or not actor.active or not owned(engine, actor, task.source_id):
            continue
        if task in tasks:
            raise ValueError('duplicate fight setup task')
        tasks.append(task)
    return tuple(tasks)


def resolve(engine, intent):
    for task in engine.state.setup_tasks:
        actor = engine.state.actors[task.actor_id]
        if not owned(engine, actor, task.source_id):
            raise ValueError('fight setup ability is no longer owned')
        if resolve_ask_initiative(engine, actor, task.source_id, intent) is not True:
            raise ValueError('exactly one consumer must finish each fight setup task')
    engine.state.setup_tasks = ()
    engine._append_event('FIGHT_SETUP_COMPLETED', SOURCE,
                         payload={'log': 'Fight setup is complete. The first turn begins.'})


def ask_initiative_tasks(engine) -> list[dict[str, str]] | None:
    tasks = []
    control_modes = getattr(engine, "_roster_setup", {}).get("participant_control_modes", {})
    for actor_id, rows in sorted((getattr(engine, "typed_reaction_rows", {}) or {}).items()):
        sources = sorted({str(row.get("feature_id") or "") for row in rows
                          if row.get("block") == "generic" and row.get("kind") == "initiative"
                          and row.get("ask") and not row.get("held_back")
                          and not row.get("free") and row.get("feature_id")})
        if sources and control_modes.get(actor_id, "MANUAL") in {"MANUAL", "SUGGESTED", "MANUAL_AI_BRIDGE"}:
            # One setup task runs this actor's complete Initiative checkpoint, including
            # automatic rows and any further Ask-me rows, exactly once.
            tasks.append({"actor_id": actor_id, "source_id": sources[0]})
    return tasks or None


def resolve_ask_initiative(engine, actor, source_id: str, intent) -> bool | None:
    rows = (getattr(engine, "typed_reaction_rows", {}) or {}).get(actor.entity_id, ())
    if not any(row.get("block") == "generic" and row.get("kind") == "initiative"
               and row.get("ask") and not row.get("free") and row.get("feature_id") == source_id for row in rows):
        return None
    from . import typed_reactions

    if actor.turn_flags.get("once_per_turn:_round_initiative_checkpoint_handled") is None:
        turns_started = int(actor.turns_started)
        actor.turn_flags["once_per_turn:_round_initiative_checkpoint_handled"] = turns_started
        engine._append_event("ONCE_PER_TURN_CLAIMED", "system:combat.initiative", actor_id=actor.entity_id,
                             payload={"scope": "_round_initiative_checkpoint_handled",
                                      "turns_started": turns_started})
    typed_reactions.on_own_event(engine, actor, None, "initiative")
    return True


def raise_initiative(ctx, row) -> None:
    """"Add your Proficiency Bonus to your Initiative roll", chosen as Initiative is rolled: the user goes before everybody
    not yet begun whose roll is now lower."""
    engine, me = ctx.engine, ctx.actor.entity_id
    rolled = {event.actor_id: event.payload["total"] for event in engine.events if event.event_type == "INITIATIVE_ROLLED"}
    order, begun = engine.state.initiative_order, engine.state.actors[engine.state.initiative_order[0]].turns_started
    if order[0] != me or not begun:
        mine = rolled[me] + ctx.formula(row["formula"])
        others = [who for who in order if who != me]
        place = next((at for at, who in enumerate(others) if at >= begun and rolled.get(who, mine) < mine), len(others))
        engine.state.initiative_order = [*others[:place], me, *others[place:]]
        engine.state.current_actor_id = engine.state.initiative_order[0]
