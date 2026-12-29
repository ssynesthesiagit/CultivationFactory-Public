"""Owned initiative/setup work, committed before the first turn starts.

Consumers declare tasks without changing state, then resolve their own task using
the ordinary choice transport and evented effects. No interactive constructor.
"""
from .alternative_payments import owned
from .gate2_runtime_models import FightSetupTask

SOURCE = 'system:combat.fight_setup'
SURPRISED = '_round_surprised'


def surprise(engine, actors) -> set[str]:
    """The fighters the fight's maker names under ``surprised``, less those that cannot be: a "condition_immunity" row against
    "surprised", in such a place ("where"), beside a companion that is there from the start ("with"), or for everybody within
    ``near_ft`` of its owner. Nobody holds a state before the fight, so a row that needs one ("self") spares nobody. They roll
    Initiative with Disadvantage, begin without Martial Focus, and stay surprised until their first turn ends."""
    from .event_filters import in_place

    def spares(row, owner, who) -> bool:
        return (row.get("block") == "condition_immunity" and "surprised" in row["conditions"] and not row.get("self")
                and (not row.get("where") or in_place(engine, owner, row["where"]))
                and (owner is who or row.get("near_ft", 0) >= engine._distance_actor_to_actor(owner, who) > 0)
                and (not row.get("with") or any(one["owner"] == owner.entity_id and one["arrives"] != "action" and row["with"] in (one["group"], one.get("kin"))
                                                for one in engine.summon_records.values())))

    caught = {name for name in engine._roster_setup.get("surprised") or () if not any(
        spares(row, owner, actors[name]) for owner in actors.values() for row in engine.typed_passive_rows.get(owner.entity_id, ()))}
    for name in caught:
        actors[name].turn_flags[SURPRISED] = True
        if "resource:core.martial_focus" in actors[name].resources:
            actors[name].resources["resource:core.martial_focus"] = 0
    return caught


def surprised(engine, who) -> bool:
    return SURPRISED in who.turn_flags and (not who.turns_started or who.turns_started == 1 and engine.state.current_actor_id == who.entity_id)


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


# Effects that put a question to the player when they run.
ASKS = {"choose_effects", "menu", "paid_option", "handle_item", "set_traps", "general_flight", "move_without_provoking", "rider_step", "movement"}


def _asks(row) -> bool:
    """Whether this row answers the Initiative roll with a question for its owner."""
    if row.get("block") == "circuit":
        return bool(row.get("opening"))
    if row.get("block") == "generic":
        return row.get("kind") == "initiative" and bool(row.get("ask")) and not row.get("held_back") and not row.get("free")
    from .effect_rows import walk_effects
    return row.get("event") == "initiative" and (bool(row.get("optional")) or any(
        effect.get("type") in ASKS or effect.get("choose") or effect.get("pick") for effect in walk_effects(row.get("effects"))))


def _asking(engine, actor_id) -> list[str]:
    rows = [row for field in ("typed_reaction_rows", "typed_passive_rows") for row in getattr(engine, field, {}).get(actor_id, ())]
    return sorted({str(row["feature_id"]) for row in rows if row.get("feature_id") and _asks(row)})


def ask_initiative_tasks(engine) -> list[dict[str, str]] | None:
    tasks = []
    control_modes = getattr(engine, "_roster_setup", {}).get("participant_control_modes", {})
    for actor_id in sorted(engine.state.actors):
        sources = _asking(engine, actor_id)
        if sources and control_modes.get(actor_id, "MANUAL") in {"MANUAL", "SUGGESTED"}:
            # One setup task runs this actor's complete Initiative checkpoint, including
            # automatic rows and any further Ask-me rows, exactly once.
            tasks.append({"actor_id": actor_id, "source_id": sources[0]})
    return tasks or None


def resolve_ask_initiative(engine, actor, source_id: str, intent) -> bool | None:
    if source_id not in _asking(engine, actor.entity_id):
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
    """"Add your Proficiency Bonus to your Initiative roll" (or "that ally gains +2"), chosen as Initiative is rolled: it goes
    before everybody not yet begun whose roll is now lower."""
    engine, me = ctx.engine, (ctx.target if row.get("applies_to") == "target" else ctx.actor).entity_id
    rolled = {event.actor_id: event.payload["total"] for event in engine.events if event.event_type == "INITIATIVE_ROLLED"}
    order, begun = engine.state.initiative_order, engine.state.actors[engine.state.initiative_order[0]].turns_started
    if order[0] != me or not begun:
        mine = rolled[me] + (row.get("flat") or ctx.formula(row["formula"]))
        others = [who for who in order if who != me]
        place = next((at for at, who in enumerate(others) if at >= begun and rolled.get(who, mine) < mine), len(others))
        engine.state.initiative_order = [*others[:place], me, *others[place:]]
        engine.state.current_actor_id = engine.state.initiative_order[0]
