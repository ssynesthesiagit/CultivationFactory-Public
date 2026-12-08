"""Miss riders wait for the final attack result, including later corrections."""
from pathlib import Path

import pytest

from combat import typed_reactions
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN

ROOT = Path(__file__).resolve().parents[1]
REACTOR = "actor:factory.miss-rider"

# A hit reaction carrying the one printed shape this file is about: an AC bonus and a rider that
# happens only if that bonus makes the attack miss. Synthetic, so no shipped ability is needed.
AUTHORITY = {"mechanics": {
    "GUARD_STEP": {
        "mechanic_id": "GUARD_STEP", "name": "Guard Step", "sphere_id": "tianxia.sphere.test", "kind": "talent",
        "activation": {"economy": "reaction", "trigger": "A creature hits you with a melee attack"},
        "effects": [{"type": "ac_bonus", "amount": 2},
                    {"type": "movement", "applies_to": "self", "distance_ft": 5, "only_if_miss": True}],
        "riders": [], "range": None, "area": None, "duration": {"kind": "instant"}, "cost": [],
    },
}}
REACTOR_SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14},
        "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30}, "technique_save_dc": 15,
        "technique_attack_bonus": 7,
    },
    "spheres_and_talents": {"learned_talent_record_ids": ["GUARD_STEP"]},
}


def _engine():
    bundle = compile_character(REACTOR_SHEET, actor_id=REACTOR, typed_authority=AUTHORITY)
    return Gate2Engine(ROOT, match_seed="FINAL-MISS-RIDER", typed_bundles=(bundle,),
                       roster_setup={"primary_actor_ids": [REACTOR, AN],
                                     "team_by_actor": {REACTOR: "team:a", AN: "team:b"}})


@pytest.mark.parametrize("replacement", ["none", "correction", "outcome"])
def test_guard_step_waits_for_the_final_miss(replacement):
    """The 5-foot rider is a consequence of the MISS, so it runs only after every later answer settled.

    A correction or an outcome replacement can turn the miss back into a hit; the step must not have
    happened by then (it used to run inside the paid Reaction, before that answer).
    """
    engine = _engine()
    reactor, attacker = engine.state.actors[REACTOR], engine.state.actors[AN]
    reactor.reaction_available = True
    later = {}
    if replacement == "correction":
        later["correct_ac_miss"] = lambda total, armor_class: armor_class + 100
    elif replacement == "outcome":
        later["replace_ac_miss"] = lambda total, armor_class: True
    _ac, hit = typed_reactions.on_attack_hit(
        engine, attacker, reactor, {"range_ft": None, "attack_name": "Test Strike"},
        total=14, natural=15, effective_ac=13, **later)
    assert hit is (replacement != "none")
    moved = [e for e in engine.events if e.event_type == "MOVEMENT_GRANTED" and e.actor_id == REACTOR]
    assert bool(moved) is (replacement == "none")


def test_black_claw_step_provokes_second_enemy_after_table_reload(tmp_path):
    from combat.gate5_service import CombatService
    from tests.h1_support import ROOT
    from tests.r1i_service_support import fixture, candidate, OWNER, FOE, SECOND

    positions = {OWNER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}, SECOND: {"x": 4, "y": 7}}
    combat, table, mid, send, commit = fixture(
        tmp_path, ["TAL_DAEMONIC_CULTIVATION_DEMON_SEED", "TAL_DAEMONIC_CULTIVATION_BLACK_CLAW_MANIFESTATION"],
        foe_ac=0, seed="OAFROM4-SECOND", positions=positions)
    commit(candidate(table, mid, "Demon Seed"))
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    commit(candidate(table, mid, "Black-Claw Manifestation"))
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != FOE:
        commit(table.state(mid)["menu"]["end_turn"])
    before = combat._load_session(mid).engine.state.event_sequence
    cid = next(o["candidate_id"] for o in table.state(mid)["menu"]["moves"] if o["destination"] == {"x": 4, "y": 8})
    answers = []
    for _ in range(20):
        result = send(cid, answers)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        prompt = result["reaction"]
        source = prompt["context"]["reaction_source_id"]
        answer = {**prompt["context"], "selection": "USE"}
        if prompt.get("choice"):
            options = prompt["choice"]["options"]
            selected = "move" if source.endswith("black_claw") else (
                "cell:2,6" if source.endswith("rider_step") else options[0]["id"])
            assert selected in {o["id"] for o in options}
            answer["option_ids"] = [selected]
        answers.append(answer)
    assert result["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    events = [e for e in loaded.engine.events if e.sequence > before]
    assert loaded.engine.state.actors[OWNER].position.model_dump(mode="json") == {"x": 2, "y": 6}
    assert any(e.event_type == "ATTACK_ROLLED" and e.actor_id == SECOND for e in events)
    assert not any(e.event_type == "ATTACK_ROLLED" and e.actor_id == FOE for e in events)
    assert loaded.mechanical.replay()["status"] == "PASS"
