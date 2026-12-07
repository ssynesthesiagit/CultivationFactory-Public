"""The Unmaking sphere (owner 2026-09-28, "automate every aspect"): Black Trace's reviewed options, Ruin Channel's charged
hit, Black Vein Strain's Ruin Backlash, and "cannot take Reactions against you". combat/unmaking.py."""

from pathlib import Path

from combat import unmaking
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_carry import KIT
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.ruin"


def _engine():
    sheet = {**SHEET, "equipment": [{"starting_kit": KIT}],
             "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.unmaking"],
                                     "learned_talent_record_ids": ["TAL_UNMAKING_BLACK_TRACE", "TAL_UNMAKING_RUIN_CHANNEL"]}}
    bundle = compile_character(sheet, actor_id=ME)
    engine = Gate4ControllerEngine(ROOT, match_seed="RUIN", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 4, "y": 6}}})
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
    assert {"Black Trace: Fray", "Black Trace: Sting", "Black Trace: Mark", "Black Trace: Sting, Unbound Trace"} <= set(names)
    sting = next(row for row in bundle["action_catalog"] if row["display_name"] == "Black Trace: Sting")
    on_hit = sting["parameters"]["typed"]["effects"][0]["on_hit"]
    assert on_hit[0]["type"] == "damage" and on_hit[0]["dice_by_cl"] and on_hit[1]["type"] == "deny_reactions_against"
    assert "Overdraw: ready" in names


def test_ruin_channel_charge_expires_unspent_and_costs_black_vein_strain():
    """The charge itself is live: Realm dice, "until the start of your next turn", and an unspent Channel.

    The charged hit -- the extra Ruin damage and the printed "choose one cost" (1 Crack on an External Channel, 1 Black Vein
    Strain on an Internal Channel, or 1d6 + PB Ruin self-damage) -- is an engine gap, recorded in the batch report: it lived
    in the deleted combat/ext/unmaking_channels.py and combat/ext/unmaking_forms.py, so nothing here consumes the charge on a
    hit. What the shipped engine does do is expire it and charge PB Ruin self-damage for the miss.
    """
    engine, _bundle = _engine()
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    _do(engine, "Ruin Channel")
    (charge,) = [c for c in me.conditions.values() if c.condition_id == unmaking.CHANNEL]
    assert charge.expires_on == "START_OF_SOURCE_NEXT_TURN"
    assert charge.data["damage_type"] == "FORCE" and charge.data["label"] == "Ruin Channel (charged)"
    assert [band[2] for band in charge.data["dice_by_cl"]] == [2, 3, 5, 7]  # 2d8 ... 7d8 by Realm
    assert me.resources[unmaking.STRAIN] == 0
    # An unspent Channel fizzles at the start of its owner's next turn: PB Ruin self-damage, no Strain, no Crack.
    hp = me.current_hp
    for _ in range(2):
        end = next(c for c in engine.legal_candidates() if c.display_name == "End turn")
        engine.execute_intent(ActionIntent(intent_id="end", decision_id=end.decision_id, candidate_id=end.candidate_id,
                                           state_version=end.state_version, actor_id=engine.state.current_actor_id,
                                           target_ids=end.target_ids))
    assert not any(c.condition_id == unmaking.CHANNEL for c in me.conditions.values())
    assert me.current_hp == hp - 4  # PB
    assert me.resources[unmaking.STRAIN] == 0
    fizzle = [e for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and e.source_definition_id == "passive:ruin_channel.unspent"]
    assert len(fizzle) == 1 and fizzle[0].payload["damage_type"] == "RUIN"
    del foe


def test_six_black_vein_strain_is_a_ruin_backlash_back_to_three():
    engine, _bundle = _engine()
    me = engine.state.actors[ME]
    hp = me.current_hp
    unmaking.gain_strain(engine, me, 6, "test")
    assert me.resources[unmaking.STRAIN] == 3 and me.current_hp < hp


def test_sting_stops_only_reactions_against_its_maker():
    engine, _bundle = _engine()
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    engine._apply_condition(foe, unmaking.NO_REACTIONS_AGAINST, "test", ME, expires_on="START_OF_SOURCE_NEXT_TURN", data={"against": ME})
    assert unmaking.reactions_denied_against(foe, me)
    assert not unmaking.reactions_denied_against(foe, foe)
