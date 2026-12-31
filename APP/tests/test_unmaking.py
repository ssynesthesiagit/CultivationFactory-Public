"""The Unmaking aspect: Black Trace's reviewed options, Ruin Channel's charged
hit, Black Vein Strain's Ruin Backlash, and "cannot take Reactions against you". combat/unmaking.py."""

from pathlib import Path

from combat import typed_executor, unmaking
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, EconomyKind
from combat.gate4_engine import Gate4ControllerEngine
from tests.generic_reactions_support import FOE, foe_bundle
from tests.synthetic_character_support import KIT, SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.ruin"


def _engine(talents=("TAL_UNMAKING_BLACK_TRACE", "TAL_UNMAKING_RUIN_CHANNEL")):
    sheet = {**SHEET, "equipment": [{"starting_kit": KIT}],
             "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.unmaking"],
                                     "learned_talent_record_ids": list(talents)}}
    bundle = compile_character(sheet, actor_id=ME)
    engine = Gate4ControllerEngine(ROOT, match_seed="RUIN", typed_bundles=(bundle, foe_bundle(cl=bundle["cl"])),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine, bundle


def _do(engine, name):
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def test_black_trace_offers_its_trace_effects_each_with_realm_damage():
    _engine_, bundle = _engine()
    names = [row["display_name"] for row in bundle["action_catalog"]]
    assert {name for name in names if name.startswith("Black Trace")} == {  # "one creature or object": a raised wall too
        f"Black Trace: {effect}{aim}" for effect in ("Crack", "Mark", "Crack, Unbound Trace", "Mark, Unbound Trace") for aim in ("", " (at a wall)")}
    mark = next(row for row in bundle["action_catalog"] if row["display_name"] == "Black Trace: Mark")
    on_hit = mark["parameters"]["typed"]["effects"][0]["on_hit"]
    assert on_hit[0]["type"] == "damage" and on_hit[0]["dice_by_cl"] and on_hit[1]["type"] == "mark"
    assert "Overdraw: ready" in names


def test_ruin_channel_unspent_fades_for_pb_self_damage_and_no_strain():
    """A real turn cycle: the channel is up until the start of its owner's next turn, then costs PB."""
    engine, _bundle = _engine()
    me = engine.state.actors[ME]
    _do(engine, "Ruin Channel")
    (charge,) = [c for c in me.conditions.values() if c.condition_id == "condition:typed.state.ruin_channel"]
    assert charge.expires_on == "START_OF_SOURCE_NEXT_TURN"
    hp = me.current_hp
    for _ in range(2):
        end = next(c for c in engine.legal_candidates() if c.display_name == "End turn")
        engine.execute_intent(ActionIntent(intent_id="end", decision_id=end.decision_id, candidate_id=end.candidate_id,
                                           state_version=end.state_version, actor_id=engine.state.current_actor_id,
                                           target_ids=end.target_ids))
    assert charge.condition_id not in {c.condition_id for c in me.conditions.values()}
    assert (me.current_hp, me.resources[unmaking.STRAIN]) == (hp - 4, 0)


def test_five_black_vein_strain_is_a_ruin_backlash_that_removes_two():
    engine, _bundle = _engine()
    me = engine.state.actors[ME]
    unmaking.gain_strain(engine, me, 4, "test")
    hp = me.current_hp
    me.temporary_hp = 50
    unmaking.gain_strain(engine, me, 1, "test")
    assert me.resources[unmaking.STRAIN] == 3
    assert me.current_hp < hp and me.temporary_hp == 50  # irreducible: Temporary HP does not absorb it


def test_bitter_release_doubles_only_for_its_printed_conditions():
    """Bitter Release (Tianxia Bible, 75_unmaking.md:58): Overdraw adds +PB, or +2 x PB against a Bloodied,
    Restrained, Stunned, or Reaction-less target. Reaction-less is any condition whose typed rule forbids
    Reactions (Incapacitated, Drowsy, and the like), not only an explicit reaction_denied condition; a healthy
    foe that can still react earns only the single +PB."""

    def bonus_against(condition_id):
        engine, _bundle = _engine(("TAL_UNMAKING_BLACK_TRACE", "tianxia.talent.unmaking.bitter_release_overdraw"))
        me, foe = engine.state.actors[ME], engine.state.actors[FOE]
        engine._apply_condition(me, unmaking.OVERDRAW, "test", ME, expires_on="UNTIL_REMOVED",
                                data={"label": "Overdraw ready"})
        if condition_id:
            engine._apply_condition(foe, condition_id, "test", ME, expires_on="UNTIL_REMOVED")
        action = ActionDefinition(source_definition_id="action:typed.test.TAL_UNMAKING_BLACK_TRACE",
                                  display_name="Black Trace: Fray", owner_id=ME, economy=EconomyKind.ACTION,
                                  resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=30,
                                  parameters={"typed": {"effects": [], "numbers": {"pb": 3, "cl": 5}}})
        typed = {"effects": [], "numbers": {"pb": 3, "cl": 5, "save_dc": 15},
                 "duration": {"kind": "instant"}, "source": "TAL_UNMAKING_BLACK_TRACE"}
        unmaking.after_unmaking_damage(
            typed_executor.Context(engine, me, action, None, typed, [foe], foe), foe)
        rolled = next(r for r in engine.rolls if str(r.reason).startswith("OVERDRAW:"))
        committed = next(e for e in engine.events if e.event_type == "DAMAGE_COMMITTED"
                         and str(e.source_definition_id).endswith(".overdraw") and FOE in (e.target_ids or ()))
        return int(committed.payload.get("hp_damage") or 0) - int(rolled.total)

    assert bonus_against(None) == 3
    assert bonus_against("condition:typed.incapacitated") == 6
    assert bonus_against("condition:typed.drowsy") == 6
    assert bonus_against("condition:typed.reaction_denied") == 6


def test_sting_stops_only_reactions_against_its_maker():
    engine, _bundle = _engine()
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    engine._apply_condition(foe, unmaking.NO_REACTIONS_AGAINST, "test", ME, expires_on="START_OF_SOURCE_NEXT_TURN", data={"against": ME})
    assert unmaking.reactions_denied_against(foe, me)
    assert not unmaking.reactions_denied_against(foe, foe)
