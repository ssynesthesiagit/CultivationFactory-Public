"""A free soul keeps its fighter's square, side and place in initiative."""
from . import needle, summons, typed_executor, zones
from .gate2_runtime_models import ActionDefinition
from .relations import ALLY, ENEMY, relation
from .source_expressions import numbers_of, cultivation_check_detail, opposed_modes

LIGHT = "condition:typed.fleeing_soul"
SOURCE = "system:combat.soul"
FLIGHT_SQUARES = 4
REACH = 30
ACTIONS = {SOURCE + "." + verb: verb for verb in ("seize", "crush", "imprison")}


def install(engine):
    for source, verb in ACTIONS.items():
        engine.action_catalog[source] = ActionDefinition(
            source_definition_id=source, display_name=verb.title() + " soul", owner_id="*",
            economy="ACTION", resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
            range_ft=REACH if verb == "seize" else 5,
            parameters={"typed": {"effects": [{"type": "soul_hunt", "verb": verb}], "numbers": {}, "riders": []}})


def soul(actor):
    return next((c for c in actor.conditions.values() if c.condition_id == LIGHT), None)


def view(actor):
    if light := soul(actor):
        return light.data["soul"]


def level(engine, actor):
    return numbers_of(engine, actor).get("cl", 0)


def abandon(engine, actor):
    willing = actor.life_state == "DYING"
    return needle.ask(engine, engine._active_intent, "ABANDON_BODY", actor, SOURCE + ".leave", ["leave"],
                      labels={"leave": "Destroy your body and flee as a soul"},
                      prompt=f"Abandon your body? Fly up to {FLIGHT_SQUARES} squares per turn and escape after two turns.",
                      allow_decline=True, automatic=needle.ai_controlled(engine, actor) and willing,
                      default="first" if willing and not needle.answerable(engine, actor) else "decline")


def can_hunt(engine, hunter, target):
    return (hunter.active and hunter.life_state not in ("DYING", "STABLE") and not soul(hunter)
            and relation(engine, hunter, target) == ENEMY and not needle.incapacitated(hunter)
            and (not view(target)["spirit"] or level(engine, hunter) >= level(engine, target)))


def in_reach(engine, hunter, target):
    reach = REACH if level(engine, hunter) >= 21 else 5
    return engine._distance_actor_to_actor(hunter, target) <= reach and engine._line_of_sight_actor_to_actor(hunter, target)


def beside(engine, hunter, target):
    from .gate2_grid import NEIGHBORS
    if engine._distance_actor_to_actor(hunter, target) <= 5:
        return target.position
    here = hunter.position
    occupied = engine._occupied_volumes_except(target.entity_id)
    spots = [here.model_copy(update={"x": here.x + dx, "y": here.y + dy}) for dx, dy in NEIGHBORS]
    spots.append(here.model_copy(update={"z": here.z + 1}))
    return min((at for at in spots if engine.grid.volume_legal(at, footprint=engine._footprint(target), occupied_cells=occupied)),
               key=lambda at: engine.grid.distance_ft(target.position, at), default=None)


def allowed(engine, hunter, target, verb):
    from .life_state import rows
    state = view(target)
    if not state or state["outcome"] or not can_hunt(engine, hunter, target):
        return False
    if verb == "seize":
        return not state["holder"] and in_reach(engine, hunter, target) and beside(engine, hunter, target) is not None
    return (state["holder"] == hunter.entity_id and hunter.turns_started > state["caught"]
            and (verb == "crush" or "vessel" in rows(engine, hunter)))


def offer(engine, actor):
    if actor.action_available and (targets := [a for a in engine.state.actors.values() if a.active and soul(a)]):
        return [key for key, verb in ACTIONS.items() if any(allowed(engine, actor, t, verb) for t in targets)]


def mark(engine, actor, state):
    hunter = state["holder"]
    label = "Fleeing soul · " + ("2 turns left" if state["turns_left"] == 2 else "1 turn left")
    if state["outcome"]:
        label = "Soul " + state["outcome"]
    elif hunter:
        label = "Soul held by " + engine.state.actors[hunter].display_name
    data = {"soul": state, "label": label, "flight_hover": True,
            "rule": {"no_actions": True, "no_reactions": True, "healing_denied": True, "free_passage": "no_oa"}}
    if old := soul(actor):
        engine._update_condition_data(actor, old, data, SOURCE)
    else:
        engine._apply_condition(actor, LIGHT, SOURCE, actor.entity_id, expires_on="UNTIL_REMOVED", data=data, unavoidable=True)


def finish(engine, actor, outcome):
    state = view(actor)
    mark(engine, actor, {**state, "outcome": outcome, "turns_left": 0,
                         "holder": state["holder"] if outcome == "imprisoned" else None})
    engine._defeat(actor, SOURCE, final=True)


def reforge(engine, actor, cause, source):
    from .life_state import rows, restore_hp
    treasure = rows(engine, actor).get("reforge")
    if treasure and (body := typed_executor.active(engine, actor, treasure["while"])):
        engine._remove_condition_instance(actor, body.instance_id, SOURCE)
        restore_hp(engine, actor, 1, SOURCE)
        engine._apply_condition(actor, "condition:typed.reconstructing", SOURCE, actor.entity_id, expires_on="UNTIL_REMOVED",
                                data={"label": "Alive inside the treasure", "rule": {"no_actions": True, "no_reactions": True, "speed_zero": True}})
        return True


def release(engine, actor, *, imprisoned=False):
    from .life_state import rows, UNCONSCIOUS, RECOVERY
    spirit = rows(engine, actor).get("unbodied")
    if not actor.primary_combatant or not (level(engine, actor) >= 21 or spirit or imprisoned):
        return False
    for zone in zones.owned(engine, actor, "any"):
        if zones.follows_now(engine, zone) and zone.duration_rounds is None and not zone.concentration_link:
            zones.remove(engine, zone, "BODY_LOST")
    if spirit and not imprisoned and level(engine, actor) >= 21:
        fragment = next((a for a in summons.owned_by(engine, actor.entity_id, spirit["fragment"]) if a.active), None)
        if fragment and needle.ask(engine, engine._active_intent, "SOUL_FRAGMENT", actor, SOURCE + ".origin", ["fragment"],
                                   prompt="Flee from your fragment instead?", labels={"fragment": "Consume the fragment"}, allow_decline=True):
            summons.dismiss(engine, fragment, "Consumed by the fleeing soul")
            needle.step_to(engine, actor, fragment.position, SOURCE)
    engine._end_concentration(actor, SOURCE)
    for condition in (UNCONSCIOUS, RECOVERY, "condition:typed.prone"):
        engine._remove_condition(actor, condition, SOURCE)
    mark(engine, actor, {"turns_left": 2, "holder": None, "outcome": None, "spirit": bool(spirit), "began": actor.turns_started})
    if imprisoned or level(engine, actor) < 21:
        finish(engine, actor, "imprisoned" if imprisoned else "escaped")
    else:
        from .gate2_engine import dismiss_orphans
        dismiss_orphans(engine, actor)
        engine._set_life_state(actor, "CONSCIOUS", SOURCE)
        settle(engine)
    return True


def settle(engine):
    actors = engine.state.actors.values()
    for target in actors:
        if target.active and (state := view(target)):
            if not any(can_hunt(engine, a, target) for a in actors):
                finish(engine, target, "escaped")
            elif state["holder"] and not can_hunt(engine, engine.state.actors[state["holder"]], target):
                mark(engine, target, {**state, "holder": None})


def hunt(ctx, effect):
    engine, hunter, target = ctx.engine, ctx.actor, ctx.target
    if effect["verb"] != "seize":
        finish(engine, target, "imprisoned" if effect["verb"] == "imprison" else "destroyed")
    else:
        left, right = numbers_of(engine, hunter), numbers_of(engine, target)
        for stats in (left, right):
            if "highest_path_mod" in stats:
                stats["key_mod"] = stats["highest_path_mod"]
        attack, defense = opposed_modes(left, right)
        escort = any(a is not target and a.active and a.life_state not in ("DYING", "STABLE") and not needle.incapacitated(a)
                     and relation(engine, a, target) == ALLY and engine._distance_actor_to_actor(a, target) <= 5
                     for a in engine.state.actors.values())
        roll, _ = cultivation_check_detail(engine, hunter, left, 0, ctx.source, modes=[attack])
        _, free = cultivation_check_detail(engine, target, right, roll.total, ctx.source,
                                           modes=[defense, "ADVANTAGE" if escort else "NORMAL"])
        if not free:
            mark(engine, target, {**view(target), "holder": hunter.entity_id, "caught": hunter.turns_started})
            needle.step_to(engine, target, beside(engine, hunter, target), SOURCE)
    engine._check_victory()


def boundary(engine, actor, event):
    for target in engine.state.actors.values():
        if not target.active or not (state := view(target)):
            continue
        if state["holder"] == actor.entity_id:
            if event == "MOVEMENT_COMMITTED":
                if at := beside(engine, actor, target):
                    needle.step_to(engine, target, at, SOURCE)
            elif event == "damage":
                mark(engine, target, {**state, "holder": None})
            elif actor.turns_started > state["caught"]:
                finish(engine, target, "escaped")
        elif event == "TURN_ENDED" and actor is target and not state["holder"] and actor.turns_started > state["began"]:
            if state["turns_left"] == 1:
                finish(engine, actor, "escaped")
            else:
                mark(engine, actor, {**state, "turns_left": 1})
    if event == "TURN_ENDED" and any(soul(a) for a in engine.state.actors.values()):
        settle(engine)
        engine._check_victory()
