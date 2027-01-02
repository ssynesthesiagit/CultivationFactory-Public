"""The combat moments R3-R5 add for the trigger readings: other
creatures' actions, reactions and rolls; turn starts and initiative; moving into range or out of reach; grapples; an ally
about to drop to 0; one effect damaging several creatures; your own Dodge and named follow-ups.
"""

from pathlib import Path

from combat import typed_reactions
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionIntent, Position
from tests.generic_reactions_support import FOE, FOE_SHEET, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
REACTOR = "actor:factory.moments"
ALLY = "actor:factory.moments_ally"
SHEET = {
    "identity": {"key_ability": "INT", "proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
    "aspects_and_talents": {"learned_talent_record_ids": []},
}
TEMP = [{"type": "temp_hp", "flat": 3, "applies_to": "self", "evidence": "gain 3 temporary Hit Points"}]
# The ally is the shared foe's sheet under its own name, so a sentence naming both creatures can tell them apart.
ALLY_SHEET = {**FOE_SHEET, "identity": {**FOE_SHEET["identity"], "display_name": "Factory Ally"}}


def _engine(rows: list[dict]) -> Gate2Engine:
    bundle = compile_character(SHEET, actor_id=REACTOR, typed_authority={"mechanics": {}})
    engine = Gate2Engine(ROOT, match_seed="MOMENTS", typed_bundles=(bundle, foe_bundle(), compile_character(ALLY_SHEET, actor_id=ALLY)),
                         roster_setup={"primary_actor_ids": [REACTOR, ALLY, FOE], "team_by_actor": {REACTOR: "team:a", ALLY: "team:a", FOE: "team:b"}})
    engine.typed_reaction_rows[REACTOR] = rows
    engine.typed_actor_ids = {*engine.typed_actor_ids, ALLY}
    for actor_id, x, y in ((REACTOR, 5, 6), (ALLY, 6, 6), (FOE, 9, 6)):
        engine.state.actors[actor_id].position = Position(x=x, y=y)
    return engine


def _row(kind: str, effects=None, **extra) -> dict:
    return {"block": "generic", "feature_id": f"TEST_{kind.upper()}", "name": f"Test {kind}", "kind": kind, "costs": [],
            "numbers": {"pb": 4}, "effects": effects if effects is not None else list(TEMP), **extra}


def _fired(engine: Gate2Engine) -> bool:
    return engine.state.actors[REACTOR].temporary_hp == 3


def test_a_pending_roll_is_hindered_for_an_enemy_and_helped_for_an_ally():
    penalty = [{"roll_target": None, "type": "attack_modifier", "flat": 2, "applies_to": "target", "evidence": "the roll takes a -2 penalty"}]
    engine = _engine([_row("creature_d20", penalty, range_ft=60, rolls=["attack"])])
    shaped = typed_reactions.on_d20_pending(engine, engine.state.actors[FOE], "attack")
    assert shaped["bonus"] == -2 and not engine.state.actors[REACTOR].reaction_available
    engine = _engine([_row("creature_d20", penalty, range_ft=60, rolls=["save"])])
    assert typed_reactions.on_d20_pending(engine, engine.state.actors[FOE], "attack")["bonus"] == 0  # not a save
    boon = [{"roll_target": None, "type": "attack_modifier", "flat": 2, "applies_to": "ally"}, {"roll_target": None, "type": "advantage", "applies_to": "ally"}]
    engine = _engine([_row("creature_d20", boon, range_ft=30, allies_only=True, rolls=["save"])])
    assert typed_reactions.on_d20_pending(engine, engine.state.actors[FOE], "save")["bonus"] == 0  # an enemy's save: not for it
    shaped = typed_reactions.on_d20_pending(engine, engine.state.actors[ALLY], "save")
    assert shaped == {"bonus": 2, "modes": ["ADVANTAGE"]}


def test_after_a_roll_naturals_and_failures_are_moments():
    engine = _engine([_row("creature_nat", range_ft=60, natural=[20])])
    typed_reactions.after_d20(engine, engine.state.actors[FOE], "attack", success=True, natural=1, other=None)
    assert not _fired(engine)
    typed_reactions.after_d20(engine, engine.state.actors[FOE], "attack", success=True, natural=20, other=None)
    assert _fired(engine)
    engine = _engine([_row("own_d20_fail")])
    typed_reactions.after_d20(engine, engine.state.actors[REACTOR], "save", success=False, natural=5, other=engine.state.actors[FOE])
    assert _fired(engine)


def test_turn_starts_and_initiative():
    engine = _engine([_row("creature_turn_start", range_ft=60)])
    typed_reactions.on_turn_start(engine, engine.state.actors[ALLY])
    assert not _fired(engine)  # an ally's turn: not the enemy the reading names
    typed_reactions.on_turn_start(engine, engine.state.actors[FOE])
    assert _fired(engine)
    engine = _engine([_row("initiative")])
    first = engine.state.actors[engine.state.current_actor_id]
    engine.state.round_number, engine.state.current_slot_index, first.turns_started = 1, 0, 1
    typed_reactions.on_turn_start(engine, first)
    assert _fired(engine)


def test_an_enemy_entering_range_and_leaving_reach():
    engine = _engine([_row("enters_range", range_ft=10)])
    foe = engine.state.actors[FOE]
    typed_reactions.on_moved_geometry(engine, foe, Position(x=9, y=6), Position(x=7, y=6))  # 20 ft -> 10 ft from the reactor
    assert _fired(engine)
    engine = _engine([_row("leaves_reach")])
    typed_reactions.on_moved_geometry(engine, engine.state.actors[FOE], Position(x=6, y=7), Position(x=9, y=7))
    assert _fired(engine)  # from 5 ft (adjacent) to 20 ft


def test_actions_and_reactions_of_other_creatures():
    engine = _engine([_row("creature_acted", range_ft=60, economies=["BONUS_ACTION"])])
    typed_reactions.on_action_completed(engine, engine.state.actors[FOE], "ACTION", "action:x")
    assert not _fired(engine)
    typed_reactions.on_action_completed(engine, engine.state.actors[FOE], "BONUS_ACTION", "action:x")
    assert _fired(engine)
    engine = _engine([_row("reaction_used", range_ft=60)])
    typed_reactions._open(engine, {"feature_id": "FOE_REACTION"}, engine.state.actors[FOE], (), "ATTACK_DECLARED")
    assert _fired(engine)


def test_an_extra_reaction_can_answer_a_counter_with_the_same_power():
    from combat.prepared_attack import act_begins

    row = _row("creature_acts", range_ft=30, economies=["BONUS_ACTION", "REACTION"], any_subject=True)
    extra = {"block": "reaction_economy", "feature_id": "extra", "grant": "extra", "covers": {"any": True}}
    engine = _engine([row, extra])
    engine.typed_reaction_rows[FOE] = [row]
    act_begins(engine, engine.state.actors[FOE], "BONUS_ACTION", "test")
    assert [e.actor_id for e in engine.events if e.event_type == "REACTION_WINDOW_OPENED"] == [REACTOR, FOE, REACTOR]
    assert all(not engine.state.actors[who].reaction_available for who in (REACTOR, FOE))


def test_an_ally_about_to_drop_to_zero_can_be_saved():
    heal = [{"type": "damage_modifier", "flat": 10, "applies_to": "ally", "evidence": "reduce the damage by 10"}]
    engine = _engine([_row("ally_drop_to_zero", heal, range_ft=30)])
    ally = engine.state.actors[ALLY]
    ally.current_hp = 8
    left = typed_reactions.on_damage_final(engine, ally, 12, "FORCE", "test", FOE,
                                           ActionIntent(intent_id="i", decision_id="d", candidate_id="c", state_version=0, actor_id=FOE, target_ids=(ALLY,)))
    assert left == 2 and not engine.state.actors[REACTOR].reaction_available


def test_grapples_and_named_follow_ups():
    engine = _engine([_row("grapple_failed")])
    typed_reactions.on_grapple_outcome(engine, engine.state.actors[FOE], engine.state.actors[REACTOR], grabbed=False)
    assert _fired(engine)
    engine = _engine([_row("ally_grapple_succeeded")])
    typed_reactions.on_grapple_outcome(engine, engine.state.actors[ALLY], engine.state.actors[FOE], grabbed=True)
    assert _fired(engine)
    counter = _row("attacked", [], name="Counterstrike")
    follow = _row("own_ability", source_name="Counterstrike", free=True)
    engine = _engine([counter, follow])
    typed_reactions._run_generic_effects(engine, engine.state.actors[REACTOR], engine.state.actors[FOE], counter, [])
    assert _fired(engine) and engine.state.actors[REACTOR].reaction_available  # the follow-up rides it


MARK = [{"type": "mark", "mark": "Waning Mark", "applies_to": "attacker", "duration": {"kind": "until_end_of_your_next_turn"}}]
COUNTER = [{"type": "damage", "flat": 30, "applies_to": "attacker", "damage_types": ["force"]}]


def _round(rows: list[dict], foes: int = 2, acting: int = 0):
    """A round after the reactor's own turn: its foes act one after the other, and ``acting`` is the one whose turn it is."""
    names = [FOE, "actor:factory.foe_b", "actor:factory.foe_c"][:foes]
    bundles = (compile_character(SHEET, actor_id=REACTOR, typed_authority={"mechanics": {}}), *(foe_bundle(name, cl=10) for name in names))
    engine = Gate2Engine(ROOT, match_seed="MOMENTS", typed_bundles=bundles, roster_setup={
        "primary_actor_ids": [REACTOR, *names], "team_by_actor": {REACTOR: "team:a", **dict.fromkeys(names, "team:b")}})
    engine.typed_reaction_rows[REACTOR] = [{**row, "feature_id": f"TEST_{number}"} for number, row in enumerate(rows)]
    engine.state.initiative_order, engine.state.current_actor_id = [REACTOR, *names], names[acting]
    for place, foe in enumerate(map(engine.state.actors.get, names)):
        foe.position, foe.maximum_hp, foe.current_hp = Position(x=6, y=5 + place), 100, 100
    engine.state.actors[REACTOR].position = Position(x=5, y=6)
    engine.state.actors[names[acting]].action_available = False  # its Action is what the reactor answers
    return engine, engine.state.actors[REACTOR], [engine.state.actors[name] for name in names]


def _used(engine: Gate2Engine) -> set[str]:
    return {e.source_definition_id for e in engine.events if e.event_type == "REACTION_WINDOW_OPENED" and e.actor_id == REACTOR}


def test_auto_keeps_the_reaction_for_a_strong_counter_while_foes_are_still_to_act():
    """A mark for a foe's step waits, and the next foe's hit meets the counter; the last foe's step is answered with the mark."""
    rows = [_row("enters_range", MARK, range_ft=10), _row("hit", COUNTER)]
    step = Position(x=9, y=6), Position(x=7, y=6)
    engine, reactor, foes = _round(rows, foes=3)
    typed_reactions.on_moved_geometry(engine, foes[0], *step)
    assert reactor.reaction_available and not _used(engine)
    engine.state.current_actor_id = foes[1].entity_id
    typed_reactions.on_attack_hit(engine, foes[1], reactor, {"range_ft": None}, 25, 15, 14)
    assert _used(engine) == {"TEST_1"} and foes[1].current_hp == 70

    engine, reactor, foes = _round(rows, foes=3, acting=2)
    typed_reactions.on_moved_geometry(engine, foes[2], *step)
    assert _used(engine) == {"TEST_0"} and not reactor.reaction_available


def test_auto_takes_the_best_of_two_answers_and_the_one_that_keeps_it_standing():
    guard = [{"type": "damage_modifier", "flat": 10, "applies_to": "self"}]
    engine, reactor, foes = _round([_row("damaged", MARK), _row("damaged", guard)])
    assert typed_reactions.on_damage(engine, reactor, 20, 0, "test:attack", foes[0].entity_id) == 10
    assert _used(engine) == {"TEST_1"}

    stand = [{"type": "hold_at_1hp", "applies_to": "self"}]
    for life, used in ((60, "TEST_0"), (15, "TEST_1")):  # thirty damage: a wound, or the end that a guard of ten does not turn
        engine, reactor, foes = _round([_row("damaged", guard), _row("drop_to_zero", stand)], acting=1)
        reactor.current_hp = life
        typed_reactions.on_damage(engine, reactor, 30, 0, "test:attack", foes[1].entity_id)
        assert _used(engine) == {used}


def test_auto_weighs_an_answer_that_helps_several_friends():
    guard = [{"type": "damage_modifier", "flat": 10, "applies_to": "self"}]
    shout = [{"type": "extra_targets", "who": "ally", "range_ft": 30, "count": 3, "effects": [{"type": "temp_hp", "flat": 1, "applies_to": "target"}]}]
    engine, reactor, foes = _round([_row("damaged", shout), _row("damaged", guard)])
    assert typed_reactions.on_damage(engine, reactor, 20, 0, "test:attack", foes[0].entity_id) == 10
    assert _used(engine) == {"TEST_1"}
