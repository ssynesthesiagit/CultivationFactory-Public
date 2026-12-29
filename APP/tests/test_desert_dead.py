from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX as P
from combat.factory_compiler import compile_character
from combat import creatures
from pathlib import Path

import pytest

from combat import mounts
from tests.persistence_support import replays


def fight(tmp_path, kind, foe="polar_bear", hp=None, seed="DUST", distance=1):
    combat = CombatService(Path(__file__).resolve().parents[1], tmp_path)
    builds = [{"animal": name, "core": "base"} for name in (kind, foe)]
    ids = [P + combat.add_creature(build) for build in builds]
    me, other = ids
    bundles = [compile_character(creatures.sheet(build), actor_id=aid) for build, aid in zip(builds, ids)]
    if hp:
        bundles[0] = combat._with_start(bundles[0], {"current_hp": hp})
    mid = combat._finish_factory_match(
        bundles, ids, {me: "team:factory", other: "team:opponents"},
        {me: {"x": 2, "y": 0}, other: {"x": 2 + distance, "y": 0}},
        combat.factory_arena("battlefield:factory_pillar_arena", include_retired=True), [me], [other],
        control_modes={}, match_seed=seed, display_name=kind, maximum_rounds=5)["match_id"]
    session = combat._load_session(mid)
    engine = session.engine
    if kind == "saddle_keeper":
        assert mounts.mount_of(engine, engine.state.actors[me]).display_name == "Bone Horse"
    for _ in range(40):
        if not engine.state.actors[me].active or engine.state.round_number > 2 or engine.state.terminal_result:
            break
        combat.local_step(mid, session=session, include_match=False)
    return combat._load_session(mid), me


@pytest.mark.parametrize("kind, stays", [("knot_keeper", False), ("saddle_keeper", True)])
def test_a_final_blow_decides_the_guards_even_when_the_fight_ends(tmp_path, kind, stays):
    session, keeper = fight(tmp_path, kind, "redcoat_column", 1, distance=2)
    actors = session.engine.state.actors
    assert not actors[keeper].active
    guards = [a for a in actors.values() if (a.summon or {}).get("group") == "corpse_servant"]
    assert len(guards) == 2 and all(a.active == stays for a in guards)
    assert replays(session)


def test_one_order_sends_both_guards_into_battle(tmp_path):
    session, keeper = fight(tmp_path, "saddle_keeper", seed="SAND", distance=3)
    events = session.engine.events
    order = next(e for e in events if e.event_type == "SUMMONS_COMMANDED" and e.actor_id == keeper)
    assert len(order.target_ids) == 2
    assert any(e.event_type == "DAMAGE_COMMITTED" and e.actor_id in order.target_ids for e in events)


@pytest.mark.parametrize("foe, rises", [("polar_bear", True), ("last_disciple", False)])
def test_a_fresh_corpse_survives_a_claw_once_but_not_cold(tmp_path, foe, rises):
    session, corpse = fight(tmp_path, "fresh_corpse", foe, 1, distance=1 if rises else 4)
    hits = [e.payload for e in session.engine.events if e.event_type == "DAMAGE_COMMITTED" and corpse in e.target_ids]
    assert hits[0]["rolled_or_pending_damage"] > 0
    assert (hits[0]["reduced_to"] == 0) == rises
