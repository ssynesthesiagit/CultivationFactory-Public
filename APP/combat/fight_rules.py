"""The Table and Story start a fight here. The named rules travel with its saved battlefield."""
from contextvars import ContextVar
from pathlib import Path

from rule_files import rule_json
from .gate2_runtime_models import TerminalKind
from .history_feed import note
from .divinity import PARTS

ROWS = rule_json(Path(__file__).with_name("rules") / "fight_rules.json") | {
    f"labyrinth.{part}": {"text": f"God-Corpse Labyrinth · {part}", "labyrinth": part} for part in PARTS
}
SOURCE = "system:combat.fight_rules"
# Only the synchronous creation call needs the selection. A loaded fight reads its own map.
selection = ContextVar("fight_rules", default=())
SIDES = ("team:factory", "team:opponents")


def start(combat, *, fight_rules=(), trial=None, **setup):
    if setup.get("starts") is not None:  # the fighters come straight from somewhere else
        return _start_as_told(combat, fight_rules=fight_rules, trial=trial, **setup)
    from .trades import workshop
    sides = [[one.removeprefix("actor:factory.") for one in setup.get(side) or ()] for side in ("project_ids", "opponent_actor_ids")]
    workshop.rest_before_fight(combat, sides)
    fight = _start_as_told(combat, fight_rules=fight_rules, trial=trial, **setup)
    workshop.note_fight(combat, sides, fight["match_id"])
    return fight


def _start_as_told(combat, *, fight_rules, trial, **setup):
    if trial is not None or "tribulation" in fight_rules:
        from . import tribulation
        return tribulation.start(combat, fight_rules=[key for key in fight_rules if key != "tribulation"], **(trial or {}), **setup)
    return _start(combat, fight_rules=fight_rules, **setup)


def _start(combat, *, fight_rules, **setup):
    def refuse(message):
        raise combat._error("COMBAT_UI_DATA_INVALID", message, subsystem="combat.factory",
                            retry_safe=True, recommended_action="Change the lineup or the fight rules.")

    rows = [ROWS[key] for key in fight_rules]
    if sum("labyrinth" in row for row in rows) > 1:
        refuse("Choose one part of the Labyrinth.")
    if sum("finish" in row for row in rows) > 1:
        refuse("Choose one way to win the bout.")
    for row in rows:
        if "side_size" in row and any(len(setup.get(side) or ()) != row["side_size"] for side in ("project_ids", "opponent_actor_ids")):
            refuse(row["text"])
        if "rounds" in row:
            setup["maximum_rounds"] = row["rounds"]
    token = selection.set(fight_rules)
    try:
        return combat.create_factory_match(**setup)
    finally:
        selection.reset(token)


def bind(engine, battlefield):
    engine.trial = (battlefield or {}).get("tribulation")
    engine.fight_rules = [ROWS[key] for key in (battlefield or {}).get("fight_rules", ())]
    if engine.labyrinth:
        engine.bind_labyrinth(battlefield or {})
    engine.finish = next((row["finish"] for row in engine.fight_rules if "finish" in row), None)
    engine.sight_limit = next((row["sight_ft"] for row in engine.fight_rules if "sight_ft" in row), None)
    engine.blocked_damage = {kind for row in engine.fight_rules for defense in row.get("rule", {}).get("damage_resistance_rules", ())
                             for kind in defense["damage_types"]}


def open_fight(engine):
    if engine.labyrinth:
        engine.enter()
    if engine.trial:
        from .tribulation import appear
        appear(engine)
    for row in engine.fight_rules:
        note(engine, SOURCE, None, row["text"])
        if "rule" in row:
            for actor in engine.state.actors.values():
                engine._apply_condition(actor, "condition:typed.place", SOURCE, actor.entity_id, expires_on=None,
                                        data={"label": row["text"].split(".")[0], "rule": row["rule"]}, unavoidable=True)


def at_edge(engine, x, y):
    return x in (0, engine.grid.width - 1) or y in (0, engine.grid.height - 1)


def result(engine):
    """Read the first crossing or wound, even if the same action moves or heals the fighter again."""
    start = len(engine.events)
    while start and engine.events[start - 1].state_version == engine._transaction_result_version:
        start -= 1
    for event in engine.events[start:]:
        if engine.finish == "blood" and event.event_type == "DAMAGE_COMMITTED" and event.payload["hp_damage"] > 0:
            loser = engine.state.actors[event.target_ids[0]]
            why = "lost the first hit point"
        elif engine.finish == "edge" and event.event_type == "MOVEMENT_COMMITTED" and any(
                at_edge(engine, p["x"], p["y"]) for p in event.payload.get("path", [])[1:] or [event.payload["destination"]]):
            loser = engine.state.actors[event.actor_id]
            why = "crossed the ring boundary"
        else:
            continue
        if loser.primary_combatant and loser.team_id in SIDES:
            winner = 1 - SIDES.index(loser.team_id)
            return TerminalKind.VICTORY, SIDES[winner], f"Team {winner + 1} wins. {loser.display_name} {why}."


def lift(engine, actor, feet):
    from .falling import displace
    if actor.active and engine._on_battlefield(actor):
        note(engine, SOURCE, actor, f"The sky pulls {actor.display_name} upward.")
        displace(engine, actor, feet // 5, SOURCE, trigger_entry=True)


def tactics(engine, actor, candidates):
    """Both computer players see the same stakes. Keep a player's own menu intact."""
    from .ai_tactics import _effects
    from .stealth import hidden
    from .typed_executor import pool_of

    def params(c):
        action = engine.action_catalog.get(c.source_definition_id)
        return action.parameters if action else {}

    if engine.labyrinth:
        candidates = engine.weigh(actor, candidates)
    if engine.trial:
        from .tribulation import tactics
        return tactics(engine, actor, candidates)
    if engine.finish == "survive" and actor.team_id == SIDES[0]:
        hide = [c for c in candidates if params(c).get("stealth") == "hide"]
        if hide:
            return hide
        if hidden(actor):
            return [c for c in candidates if c.kind == "END_TURN"]
    if engine.finish == "edge":
        push = [c for c in candidates if params(c).get("typed", {}).get("unarmed_option") == "shove_push"]
        if push:
            return push
        candidates = [c for c in candidates if not any(at_edge(engine, point.x, point.y) for point in c.canonical_path[1:])]
    blocked = engine.blocked_damage
    immune = {name for row in engine.fight_rules for name in row.get("rule", {}).get("condition_immunities", ())}
    healing = any(row.get("rule", {}).get("healing_denied") for row in engine.fight_rules)
    dry = {row["no_regain"] for row in engine.fight_rules if "no_regain" in row}

    if not (healing or blocked or dry):
        return candidates

    def wasted(effect):
        return (effect["type"] == "damage" and effect.get("damage_types") and all(kind.upper() in blocked for kind in effect["damage_types"])
                or effect["type"] == "condition" and effect.get("condition") in immune
                or effect["type"] == "healing" and healing
                or effect["type"] == "gain_resource" and pool_of(actor, effect["resource_id"], gain=True) in dry)

    def useful(c):
        effects = [e for e in _effects(params(c).get("typed", {}).get("effects", ())) if e.get("type") not in ("save", "attack", "half_damage")]
        return not effects or not all(map(wasted, effects))

    return [c for c in candidates if useful(c)]
