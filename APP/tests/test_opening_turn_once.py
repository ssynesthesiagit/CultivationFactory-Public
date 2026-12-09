"""The initiative winner receives one saved start-of-turn effect, including after setup."""
from pathlib import Path

import pytest

from combat import gate4_engine
from combat.factory_compiler import compile_character
from combat.fight_setup import SOURCE
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent, FightSetupTask
from combat.gate5_service import CombatService
from tests.h1_support import sheet


ROOT = Path(__file__).resolve().parents[1]
MARK = "test_opening_turn_count"


@pytest.mark.parametrize("pending_setup", [False, True], ids=["ordinary", "pending_setup"])
def test_opening_actor_receives_turn_start_once(tmp_path, monkeypatch, pending_setup):
    calls = []
    real_turn_started = gate4_engine.turn_started

    def on_start(engine, actor):
        real_turn_started(engine, actor)
        calls.append((engine.state.match_id, actor.entity_id))
        actor.turn_flags[MARK] = actor.turn_flags.get(MARK, 0) + 1

    monkeypatch.setattr(gate4_engine, "turn_started", on_start)
    if pending_setup:
        def collect(engine):
            actor = engine.state.actors[engine.state.current_actor_id]
            return (FightSetupTask(actor_id=actor.entity_id, source_id=actor.action_ids[0]),)

        monkeypatch.setattr("combat.fight_setup.collect", collect)
        monkeypatch.setattr("combat.ext.ask_initiative.resolve_ask_initiative", lambda *args: True)

    service = CombatService(ROOT, tmp_path)
    view = service.create_match(encounter_id=service.catalog()["encounters"][0]["stable_id"],
                                display_name="Opening turn", match_seed="OPENING-TURN", control_modes={})
    match_id = view["match_id"]
    opener = view["state"]["current_actor_id"]
    if pending_setup:
        session = service.persistence.load_match(match_id)
        assert calls == []
        setup, = session.engine.legal_candidates()
        assert setup.source_definition_id == SOURCE
        intent = ActionIntent(intent_id="test:finish-setup", decision_id=setup.decision_id,
                              candidate_id=setup.candidate_id, state_version=setup.state_version,
                              actor_id=setup.actor_id, target_ids=setup.target_ids, option_ids=setup.option_ids)
        session.submit_intent(intent, primary_decision_record=None, reaction_provider=None)

    assert calls == [(match_id, opener)]
    reopened = CombatService(ROOT, tmp_path)
    state = reopened.persistence.load_match(match_id).engine.state
    replay = reopened.replay(match_id)
    assert state.actors[opener].turn_flags[MARK] == replay["state"]["actors"][opener]["turn_flags"][MARK] == 1
    assert [e["actor_id"] for e in replay["events"] if e["event_type"] == "TURN_STARTED"] == [opener]
    assert calls == [(match_id, opener)]


def test_immediate_opening_uses_owner_setup_prefight_and_sheet_preset(tmp_path):
    owner = "actor:factory.opening"
    stamina = "resource:core.stamina"
    starting_stamina = 5
    placed = {"x": 5, "y": 6}
    character = sheet([
        "tianxia.subpath.body.karate.feature.mushin",
        "tianxia.tradition.spirit.inner_soul_gate_ascetic.feature.root_soul_gate",
    ], cl=14, primary="Stamina")
    character["ability_scores_and_statistics"]["initiative"] = {"bonus": 30}
    character["spheres_and_talents"] = {
        "sphere_record_ids": ["tianxia.sphere.dark"],
        "automatic_sphere_component_record_ids": ["DARK_BASE_DARKNESS", "TAL_DARK_MELD", "TAL_DARK_DARKVISION"],
        "cultivation_insight_record_ids": ["insight.ancestral-bloodline-awakening"],
    }
    bundle = compile_character(character, actor_id=owner)
    meld, = (o["action_id"] for o in bundle["prefight"]["options"]
             if o["meld"] == "TAL_DARK_DARKVISION" and o["concentration"] and not o["costs"])
    preset, = (a["source_definition_id"] for a in bundle["action_catalog"]
               if any(effect.get("type") == "lineage_gift_pick" and effect.get("gift") == "tortoise"
                      for effect in a.get("parameters", {}).get("typed", {}).get("effects", [])))
    service = CombatService(ROOT, tmp_path)
    session = service.persistence.create_match(
        match_seed="OPENING-AFTER-SETUP", typed_bundles=(service._with_prefight(bundle, {owner: [meld]}),),
        roster_setup={"primary_actor_ids": [owner, AN], "team_by_actor": {owner: "team:a", AN: "team:b"},
                      "starting_positions": {owner: {"x": 3, "y": 6}},
                      "settings_presets_v1": {owner: [preset]}, "participant_control_modes": {owner: "LOCAL_AUTO"}},
        genesis_setup={owner: {"placement": placed, "resources": {stamina: starting_stamina}}},
    )

    opening, = (e for e in session.engine.events if e.event_type == "TURN_STARTED")
    assert opening.actor_id == owner
    actor = session.engine.state.actors[owner]
    assert actor.resources[stamina] == starting_stamina + 2
    assert actor.turn_flags["root_opening_from"] == [placed["x"], placed["y"]]
    gift, = (c for c in actor.conditions.values() if c.condition_id == "condition:typed.lineage_gift")
    assert gift.data["gift"] == "tortoise"
    assert actor.concentration is not None
    assert actor.concentration.source_definition_id == meld
    assert actor.concentration.started_sequence < gift.applied_sequence < opening.sequence
