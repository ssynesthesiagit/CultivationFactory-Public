"""CHOICEELIG1: Forward Cut's saber requirement is the table's own gate, not a Game Master line.

Forward Cut's typed record carried the rider "The GM confirms that the saber is equipped and qualifying.",
which the executor posts as a GM_RIDER log line on every use (combat/typed_executor.py: one GM call per use
carries every untyped line). The table already checks the saber itself: the record's weapon_delivery row
(melee, saber family) makes combat/factory_compiler.py's _deliver_with_weapons withhold the talent while the
fighter has no saber-profile weapon, and bind the carried weapon's own damage at compile time. The reviewed
record now keeps that fact as a note, so a real use asks the Game Master nothing.

The saber family is the owner-editable groups list in combat/rules/weapon_specials.json (the same membership
proficiency uses), not a word in the weapon's name: the Zhan Ma Dao is a greatsword in the sword group.
"""

from types import SimpleNamespace

import pytest

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent, ReactionDecision
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService
from tests.saber_support import DAO, bundle as _bundle, cast as _cast, damage_rolls as _damage_rolls, engine as _engine
from tests.test_carry import KIT
from tests.test_pressure import FOUNDATION
from tests.test_reaction_ask_binding import FOE, ME, RESPONSE, ROOT, _commit, _foe_attack, _foe_turn
from tests.test_zones import SHEET

FORWARD_CUT = "tianxia.talent.sabers.forward_cut_entry_action_0_cp"
ZHAN_MA_DAO = "tianxia.mortal.weapon.zhan_ma_dao"


def _rows(value):
    """Every effect dict under an effect tree, at any depth."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _rows(child)
    elif isinstance(value, list):
        for child in value:
            yield from _rows(child)


def test_forward_cut_with_a_carried_dao_posts_no_gm_line():
    bundle = _bundle([DAO], talents=[FORWARD_CUT])
    action = next(row for row in bundle["action_catalog"] if row["display_name"] == "Forward Cut")
    assert action["parameters"]["typed"]["riders"] == [], action["parameters"]["typed"]["riders"]

    engine = _engine(bundle)
    first = len(engine.events)
    candidate = _cast(engine, "Forward Cut")
    assert _damage_rolls(engine), "the saber attack must resolve on the real table"
    gm = [event.payload.get("rider") for event in engine.events[first:]
          if event.event_type == "GM_RIDER" and event.source_definition_id == candidate.source_definition_id]
    assert gm == [], gm


def test_forward_cut_is_offered_for_a_saber_group_weapon_only():
    """A dao is in the saber group; a Zhan Ma Dao (greatsword) is in the sword group, so it is no saber."""
    dao = [c.display_name for c in _engine(_bundle([DAO], talents=[FORWARD_CUT])).legal_candidates()]
    assert "Forward Cut" in dao, dao
    greatsword = [c.display_name for c in _engine(_bundle([ZHAN_MA_DAO], talents=[FORWARD_CUT])).legal_candidates()]
    assert "Forward Cut" not in greatsword, greatsword


def _fight(tmp_path, *, ask=True, damage_guard=True):
    """The live fixture's fight, with Turn the Foot and Circular Throw learned; the foe's attack misses.

    damage_guard False leaves out Stamina Guard, which an AI-controlled reactor reserves its Reaction for.
    """
    me_sheet = {
        **SHEET,
        "equipment": [{"starting_kit": KIT}],
        "foundation": FOUNDATION,
        "identity": {**SHEET["identity"], "path": "Body Refining", "cultivation_level": 12},
        "ability_scores_and_statistics": {**SHEET["ability_scores_and_statistics"],
                                          "primary_resource": {"name": "Stamina", "maximum": 30}},
        "path_and_subpath": {"path_feature_record_ids": (["tianxia.path.body_refining.feature.stamina_guard"]
                                                       if damage_guard else [])},
        "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.flowing_river"],
                                "learned_talent_record_ids": ["TAL_FLOWING_RIVER_FLOWING_RESPONSE",
                                                              "TAL_FLOWING_RIVER_TURN_THE_FOOT",
                                                              "tianxia.talent.flowing_river.circular_throw_return_the_grip_response"]},
    }
    foe_sheet = {**SHEET, "equipment": [{"starting_kit": KIT}],
                 "aspects_and_talents": {"aspect_record_ids": [], "learned_talent_record_ids": []}}
    mine = compile_character(me_sheet, actor_id=ME, reaction_plan={"ask": True})
    theirs = compile_character(foe_sheet, actor_id=FOE)
    engine = Gate4ControllerEngine(ROOT, match_seed="FLOW-CHOICE", typed_bundles=(mine, theirs),
                                   roster_setup={"primary_actor_ids": [ME, FOE],
                                                 "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}})
    if ask:
        engine.typed_ask_reactors = frozenset({ME})  # a player controls ME with Ask me reactions
    _foe_turn(engine)
    # The choices are the subject here, not the dice.
    engine.state.actors[FOE].saving_throws.update({"STR": -100, "DEX": -100})
    return CombatService(ROOT, tmp_path), engine, mine


def _walk(engine, feet: int) -> None:
    """Move the striker feet on the board, ending adjacent to ME (its attack stays legal)."""
    moved = 0
    for _ in range(feet // 5):
        me = engine.state.actors[ME].position
        here = engine.state.actors[FOE].position
        steps = [c for c in engine.legal_candidates()
                 if c.actor_id == FOE and c.kind.value == "MOVE" and c.destination is not None
                 and c.movement_cost_ft == 5
                 and max(abs(c.destination.x - me.x), abs(c.destination.y - me.y)) <= 1
                 and (c.destination.x, c.destination.y) != (here.x, here.y)]
        assert steps, f"no 5-foot move keeps {FOE} next to {ME}"
        step = min(steps, key=lambda c: (c.destination.x, c.destination.y))
        engine.execute_intent(ActionIntent(intent_id=f"walk:{moved}", decision_id=step.decision_id,
                                           candidate_id=step.candidate_id, state_version=step.state_version,
                                           actor_id=FOE, destination=step.destination))
        moved += step.movement_cost_ft
    assert moved == feet


def _miss(engine):
    intent = _foe_attack(engine)
    chosen = next(c for c in engine.legal_candidates() if c.candidate_id == intent.candidate_id)
    engine.action_catalog[chosen.source_definition_id].parameters["typed"]["numbers"]["attack_bonus"] = -60
    return intent


def _pick_prone(context):
    """Flowing Response, then Turn the Foot, then Prone."""
    if context.extension_choice is None:
        return ("USE" if context.reaction_source_id == RESPONSE else "DECLINE"), ()
    options = context.extension_choice.option_ids
    return "USE", (next((o for o in options if "TURN_THE_FOOT" in o or o == "prone"), options[0]),)


def _ask(service, engine, intent, choose):
    """What the table does for an AI step: ask until every prompt is answered."""
    answers, asked = {}, []
    for _ in range(20):
        needed = service._ask_during_ai_step(SimpleNamespace(engine=engine), SimpleNamespace(intent=intent), answers)
        if needed is None:
            return answers, asked
        context = needed.context
        asked.append(context)
        selection, option_ids = choose(context)
        answers[(context.checkpoint, context.reactor_id, context.reaction_source_id)] = ReactionDecision(
            checkpoint=context.checkpoint, reactor_id=context.reactor_id,
            reaction_source_id=context.reaction_source_id, selection=selection, option_ids=tuple(option_ids))
    raise AssertionError("the prompts never ended")


def _held(engine, actor_id):
    return {row.condition_id for row in engine.state.actors[actor_id].conditions.values()}


def _notes(engine):
    return [str(event.payload.get("log") or "") for event in engine.events
            if event.event_type == "PASSIVE_TRIGGERED" and "feet are required" in str(event.payload.get("log") or "")]


@pytest.mark.parametrize("feet", [5, 10])
def test_prone_pick_waits_for_ten_feet_of_movement(tmp_path, feet):
    service, engine, _bundle = _fight(tmp_path)
    _walk(engine, feet)
    intent = _miss(engine)
    answers, _asked = _ask(service, engine, intent, _pick_prone)
    _commit(service, engine, intent, answers)
    assert ("condition:typed.prone" in _held(engine, FOE)) == (feet == 10)
    assert [f"moved {feet} feet; 10 feet are required" in note for note in _notes(engine)] == [True] * (feet < 10)


def test_ai_takes_the_first_menu_option(tmp_path):
    service, engine, _bundle = _fight(tmp_path, ask=False, damage_guard=False)
    _walk(engine, 10)
    speed = engine._effective_speed(engine.state.actors[FOE])
    _commit(service, engine, _miss(engine), {})
    assert engine._effective_speed(engine.state.actors[FOE]) == speed - 10  # Turn the Foot's first: Speed -10


# ------------------------------------------------------ printed choices that used to be one-off effect types
# Dragon's Breath (Bible, body refining CL6): "Choose Lightning or Thunder damage." The general damage
# declaration (combat/ext/damage_declaration.py) carries that choice; the old `ryujin_choose_damage` marker
# had no live handler.
# Hammer Rebuke (Bible, Blacksmith): a failed Strength save makes the attacker "take 1d8 + key mod
# Bludgeoning/Fire, cannot make Opportunity Attacks, and loses 10 ft Speed until your next turn". That is
# every printed consequence, not a choice among them: the old `hammer_rebuke_choice` offered one and
# dropped the other two.


# Stomping Step (Body Refining path feature, CL1): the printed bonus action offers a choice between
# two ordinary actions. Its old single effect type is in no dispatch table, so a use fell through to
# the Game Master although the record was labelled FULL. The two choices are now ordinary options:
# the compiler builds one action per option (combat/factory_compiler.py), Dash as a movement row over
# the actor's Speed and Disengage as a zero-distance movement row that marks the actor disengaged
# (combat/typed_executor.py block_movement), sharing the one bonus-action economy.


# Smoke Trace (Smoke base ability): the printed trace lasts until the end of your next turn and is
# placed once per round. Its old record also carried a parser condition row read from a placement
# trigger ("a creature ... becomes Invisible" inside the veil), which applied Invisible instead of
# placing a trace. The placement triggers themselves stay riders: no general seam covers the seven
# veil events together. The Proficiency Bonus cap is the mark_caps feature block, already covered by
# the generic mark-cap tests, and is not restated here.


# Steal Identity (Scoundrel talent, CL5+): on a successful Steal the thief may expend Martial Focus
# instead of taking an object and gains Advantage on Charisma (Deception) checks to impersonate that
# creature for 1 hour. That choice and its payment are the modifier's own fields; the old record also
# carried the same advantage as a loose top-level parser row. The pinned Bible prints only the
# one-line rule, so the record carries no riders.
