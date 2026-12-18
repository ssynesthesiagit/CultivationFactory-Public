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

from functools import lru_cache
import json
from pathlib import Path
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

APP = Path(__file__).resolve().parents[1]
AUTHORITY = APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
BIBLE = APP / "authority" / "bible"

FORWARD_CUT = "tianxia.talent.sabers.forward_cut_entry_action_0_cp"
ZHAN_MA_DAO = "tianxia.mortal.weapon.zhan_ma_dao"


@lru_cache(maxsize=1)
def _mechanics():
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


def _bible(relative):
    return (BIBLE / relative).read_text(encoding="utf-8")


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


TURN_THE_FOOT = "choice:needle.turn_the_foot"
RETURN_THE_GRIP = "choice:needle.return_the_grip"
BUSY_HANDS_KIT = {**KIT, "items": [*KIT["items"], {"item_id": "tianxia.mortal.armor.shield",
                                                 "name": "Shield", "quantity": 1}]}


def _required_ft(bundle) -> int:
    """Turn the Foot's Prone minimum, read from the compiled menu option rather than repeated as a literal."""
    option = next(row for row in _menu(bundle, "turn_the_foot")["options"] if row["id"] == "prone")
    return int(next(effect for effect in option["effects"] if effect.get("if_moved_ft") is not None)["if_moved_ft"])


def _fight(tmp_path, *, free_hand=True, ask=True, damage_guard=True):
    """The live fixture's fight, with Turn the Foot and Return the Grip learned.

    free_hand False carries a shield beside the dagger, so both hands are occupied.
    damage_guard False leaves out Stamina Guard, which an AI-controlled reactor reserves
    its Reaction for (declaration priority); the menus are then the AI's own answer.
    """
    me_sheet = {
        **SHEET,
        "equipment": [{"starting_kit": KIT if free_hand else BUSY_HANDS_KIT}],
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
    # The menus are the subject here, not the save roll: a save that cannot succeed keeps
    # both printed menus reachable whatever the dice or the exported record ids say.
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


def _response_row(bundle):
    return next(row for row in bundle["typed_reactions"]
                if row["feature_id"] == "TAL_FLOWING_RIVER_FLOWING_RESPONSE")


def _menu(bundle, menu_id):
    """The compiled rider_menu the live Flowing Response row really runs.

    Each Response talent's menu is the failed-save outcome of its own save, so a
    later talent's menu sits inside that save's on_fail, at any depth of the row.
    """
    def menus(value):
        if isinstance(value, dict):
            if value.get("type") == "rider_menu" and value.get("id") == menu_id:
                yield value
            for item in value.values():
                yield from menus(item)
        elif isinstance(value, list):
            for item in value:
                yield from menus(item)

    found = next(menus(_response_row(bundle)["effects"]), None)
    if found is None:
        raise AssertionError(f"{menu_id} is not on the compiled Flowing Response row")
    return found


def _printed_ids(bundle, menu_id):
    return [option["id"] for option in _menu(bundle, menu_id)["options"]]


def _choose(picks):
    def choose(context):
        source = context.reaction_source_id
        if source == RESPONSE:
            return "USE", ()
        if source.startswith("choice:needle."):
            return "USE", (picks[source.removeprefix("choice:needle.")],)
        return "DECLINE", ()  # a later defence (Stamina Guard) is not what this check is about
    return choose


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


@pytest.mark.parametrize("feet", [0, 5, 10, 15])
def test_prone_pick_waits_for_ten_feet_of_movement(tmp_path, feet):
    service, engine, bundle = _fight(tmp_path)
    required = _required_ft(bundle)
    _walk(engine, feet)
    foe_name = engine.state.actors[FOE].display_name
    intent = _foe_attack(engine)
    answers, _asked = _ask(service, engine, intent,
                           _choose({"turn_the_foot": "prone", "return_the_grip": "push"}))
    _commit(service, engine, intent, answers)
    notes = _notes(engine)
    if feet >= required:
        assert "condition:typed.prone" in _held(engine, FOE)
        assert not notes
    else:
        assert "condition:typed.prone" not in _held(engine, FOE)
        assert notes and foe_name in notes[-1]
        assert f"moved {feet} feet" in notes[-1] and f"{required} feet are required" in notes[-1]


def test_both_menus_serve_every_printed_option(tmp_path):
    service, engine, bundle = _fight(tmp_path)
    _walk(engine, 10)
    intent = _foe_attack(engine)
    answers, asked = _ask(service, engine, intent,
                          _choose({"turn_the_foot": "slow", "return_the_grip": "push"}))
    served = {context.reaction_source_id: context.extension_choice
              for context in asked if context.extension_choice is not None}
    for choice_id in (TURN_THE_FOOT, RETURN_THE_GRIP):
        menu_id = choice_id.removeprefix("choice:needle.")
        choice = served[choice_id]
        assert list(choice.option_ids) == _printed_ids(bundle, menu_id)
        assert list(choice.preferred_option_ids) == _printed_ids(bundle, menu_id)[:1]
    _commit(service, engine, intent, answers)


def test_ai_takes_the_first_menu_option(tmp_path):
    service, engine, _bundle = _fight(tmp_path, ask=False, damage_guard=False)
    _walk(engine, 10)
    intent = _foe_attack(engine)
    speed = engine._effective_speed(engine.state.actors[FOE])
    _commit(service, engine, intent, {})
    assert engine._effective_speed(engine.state.actors[FOE]) == speed - 10  # Turn the Foot's first: Speed -10
    forced = [event for event in engine.events if event.event_type == "MOVEMENT_COMMITTED"
              and event.actor_id == FOE and (event.payload or {}).get("forced")]
    assert forced, "Return the Grip's first option (Push 10 feet) moved the creature"
    assert (len(forced[-1].payload["path"]) - 1) * engine.grid.square_size_ft == 10
    assert "condition:typed.grappled" not in _held(engine, FOE)


@pytest.mark.parametrize("free_hand", [True, False])
def test_grapple_pick_needs_a_free_hand(tmp_path, free_hand):
    service, engine, _bundle = _fight(tmp_path, free_hand=free_hand)
    _walk(engine, 10)
    intent = _foe_attack(engine)
    answers, _asked = _ask(service, engine, intent,
                           _choose({"turn_the_foot": "slow", "return_the_grip": "grapple"}))
    _commit(service, engine, intent, answers)
    holds = [row for row in engine.state.actors[FOE].conditions.values()
             if row.condition_id == "condition:typed.grappled"]
    if free_hand:
        assert holds and str((holds[0].data or {}).get("grappling_part") or "").startswith("hand:")
    else:
        assert not holds

# ------------------------------------------------------ printed choices that used to be one-off effect types
# Dragon's Breath (Bible, body refining CL6): "Choose Lightning or Thunder damage." The general damage
# declaration (combat/ext/damage_declaration.py) carries that choice; the old `ryujin_choose_damage` marker
# had no live handler.
# Hammer Rebuke (Bible, Blacksmith): a failed Strength save makes the attacker "take 1d8 + key mod
# Bludgeoning/Fire, cannot make Opportunity Attacks, and loses 10 ft Speed until your next turn". That is
# every printed consequence, not a choice among them: the old `hammer_rebuke_choice` offered one and
# dropped the other two.


def test_dragons_breath_damage_type_is_declared_once_for_the_printed_pair():
    bible = _bible("03_paths_and_subpaths/01_body_refining_subpaths.md")
    assert "Choose Lightning or Thunder damage." in bible

    effects = _mechanics()["tianxia.subpath.body.ryujin.feature.dragon_s_breath"]["effects"]
    declaration = effects[0]
    assert declaration["type"] == "declare_damage_type"
    assert set(declaration["damage_types"]) == {"lightning", "thunder"}
    assert not [row for row in _rows(effects) if row.get("type") == "ryujin_choose_damage"]
    # Every printed damage row names the same pair, so the declaration can never name a type the damage lacks.
    damages = [row for row in _rows(effects) if row.get("type") in ("damage", "half_damage")]
    assert damages
    for row in damages:
        assert set(row["damage_types"]) == set(declaration["damage_types"])


def test_hammer_rebuke_failed_save_applies_each_printed_consequence_once():
    bible = _bible("02_aspects_of_the_dao/10_blacksmith.md")
    assert "cannot make Opportunity Attacks" in bible
    assert "loses **10 ft Speed**" in bible

    save = _mechanics()["tianxia.talent.blacksmith.hammer_rebuke_flaw_quench"]["effects"][0]
    assert save["type"] == "save"
    failed = save["on_fail"]
    assert [row["type"] for row in failed] == ["damage", "condition", "speed"]
    assert not [row for row in _rows(failed) if row.get("type") == "hammer_rebuke_choice"]
    # One row per printed consequence: none applied twice.
    assert [row["type"] for row in failed].count("damage") == 1
    assert failed[1]["condition"] == "no_opportunity_attacks"
    assert failed[2]["amount"] == -10


# Stomping Step (Body Refining path feature, CL1): the printed bonus action offers a choice between
# two ordinary actions. Its old single effect type is in no dispatch table, so a use fell through to
# the Game Master although the record was labelled FULL. The two choices are now ordinary options:
# the compiler builds one action per option (combat/factory_compiler.py), Dash as a movement row over
# the actor's Speed and Disengage as a zero-distance movement row that marks the actor disengaged
# (combat/typed_executor.py block_movement), sharing the one bonus-action economy.

STOMPING_STEP = "tianxia.path.body_refining.feature.stomping_step"


def test_stomping_step_is_typed_as_dash_and_disengage_options():
    mechanic = _mechanics()[STOMPING_STEP]
    assert mechanic["activation"]["economy"] == "bonus_action"
    assert mechanic["effects"] == []
    assert mechanic["riders"] == []
    assert not [row for row in _rows(mechanic) if row.get("type") == "dash_or_disengage"]

    options = {option["label"]: option["effects"] for option in mechanic["options"]}
    assert set(options) == {"Dash", "Disengage"}

    dash = options["Dash"]
    assert len(dash) == 1
    assert dash[0]["type"] == "movement"
    assert dash[0]["applies_to"] == "self"
    assert dash[0]["distance_ft"] == "speed"

    disengage = options["Disengage"]
    assert len(disengage) == 1
    assert disengage[0]["type"] == "movement"
    assert disengage[0]["applies_to"] == "self"
    assert disengage[0]["distance_ft"] == 0
    assert disengage[0]["no_opportunity_attacks"] is True


# Smoke Trace (Smoke base ability): the printed trace lasts until the end of your next turn and is
# placed once per round. Its old record also carried a parser condition row read from a placement
# trigger ("a creature ... becomes Invisible" inside the veil), which applied Invisible instead of
# placing a trace. The placement triggers themselves stay riders: no general seam covers the seven
# veil events together. The Proficiency Bonus cap is the mark_caps feature block, already covered by
# the generic mark-cap tests, and is not restated here.

def test_smoke_trace_places_a_timed_mark_once_per_round_not_invisibility():
    mechanic = _mechanics()["SMOKE_BASE_SMOKE_TRACE"]
    assert mechanic["use_limit"] == "once_per_round"
    assert [row["type"] for row in mechanic["effects"]] == ["mark"]
    assert not [row for row in _rows(mechanic) if row.get("condition") == "invisible"]

    mark = mechanic["effects"][0]
    assert mark["mark"] == "Smoke Trace"
    assert mark["applies_to"] == "target"
    assert mark["duration"] == {"kind": "until_end_of_your_next_turn"}
    assert any("Once per round, you may place a Smoke Trace" in rider for rider in mechanic["riders"])


# Steal Identity (Scoundrel talent, CL5+): on a successful Steal the thief may expend Martial Focus
# instead of taking an object and gains Advantage on Charisma (Deception) checks to impersonate that
# creature for 1 hour. That choice and its payment are the modifier's own fields; the old record also
# carried the same advantage as a loose top-level parser row. The two printed limits (a disguise may
# still be needed; no private memories are granted) stay riders as out-of-combat adjudication.

def test_steal_identity_is_an_optional_focus_choice_on_a_successful_steal():
    mechanic = _mechanics()["tianxia.talent.scoundrel.reliances_reversals#steal_identity"]
    assert mechanic["activation"]["trigger"] == "When you succeed on Steal against a creature"
    assert mechanic["effects"] == []

    modifier = mechanic["modifier"]
    assert modifier["targets"] == ["Steal"]
    assert modifier["when"] == "success"
    assert modifier["optional"] is True
    assert modifier["martial_focus"] is True

    assert len(modifier["effects"]) == 1
    effect = modifier["effects"][0]
    assert effect["type"] == "advantage"
    assert effect["applies_to"] == "self"
    assert effect["duration"] == "one_hour"
    assert effect["roll_target"]["checks"] == ["Deception"]

    assert mechanic["riders"] == [
        "A disguise, transformation, illusion, or Forged Technique may still be needed to reproduce physical appearance.",
        "Steal Identity does not grant private memories, passwords, cultivation secrets, or perfect knowledge of relationships.",
    ]
