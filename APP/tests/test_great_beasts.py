"""The circle must last long enough for a player who reads the warning to escape it."""
from pathlib import Path

import pytest

from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from creatures import beast
from tests.auto11_service_support import play
from tests.lock2_support import act


@pytest.mark.parametrize("key, answer", [("empire", "Dodge"), ("late_shadow", "Drop prone")])
def test_only_the_hunter_who_ignores_the_warning_is_hit(tmp_path, key, answer):
    combat = CombatService(Path(__file__).resolve().parents[1], tmp_path)
    table = TabletopService(combat, tmp_path)
    combat.tabletop_maps.save({"display_name": "Bell yard", "width_squares": 18, "height_squares": 14,
                               "starts": {"team1": [[3, 3], [3, 8]], "team2": [[9, 5]]}})
    hunters = [combat.add_creature({"animal": "wolf", "core": "base", "name": name}) for name in ("Rush", "Flint")]
    keeper = FACTORY_ACTOR_PREFIX + combat.add_creature(beast.great_build(key))
    safe, struck = [FACTORY_ACTOR_PREFIX + key for key in hunters]
    mid = combat.create_factory_match(project_ids=hunters, opponent_actor_ids=[keeper], match_seed="BELL",
                                      arena_id="battlefield:map.bell-yard",
                                      control_modes={actor: "MANUAL" for actor in (keeper, safe, struck)})["match_id"]
    for _ in range(6):
        engine = combat._load_session(mid).engine
        if engine.state.current_actor_id == safe and any(z.active for z in engine.state.zones.values()):
            response = next(c for c in engine.legal_candidates() if c.display_name == answer)
            assert act(table, mid, response.source_definition_id)["status"] == "COMMITTED"
        if any(event.event_type == "ZONE_REMOVED" for event in engine.events):
            break
        assert act(table, mid, "end")["status"] == "COMMITTED"
    engine = combat._load_session(mid).engine
    [zone] = engine.state.zones.values()
    assert any(zone.trigger_profile["name"] in row["summary"] for row in table.events(mid, 0)["events"])
    assert [e.target_ids[0] for e in engine.events if e.event_type == "DAMAGE_COMMITTED"] == [struck]


def test_the_winged_tiger_lands_beside_far_prey_before_it_rakes(tmp_path):
    """Its claw reaches 10 feet. The 60 feet belong to the flight."""
    combat = CombatService(Path(__file__).resolve().parents[1], tmp_path)
    table = TabletopService(combat, tmp_path)
    combat.tabletop_maps.save({"display_name": "Long ridge", "width_squares": 24, "height_squares": 14,
                               "starts": {"team1": [[14, 2], [14, 9]], "team2": [[4, 5]]}})
    prey = [combat.add_creature({"animal": "ox", "core": "base", "name": name}) for name in ("Bell", "Plough")]
    tiger = FACTORY_ACTOR_PREFIX + combat.add_creature({"animal": "winged_tiger", "core": "base"})
    mid = combat.create_factory_match(project_ids=prey, opponent_actor_ids=[tiger], match_seed="RIDGE", arena_id="battlefield:map.long-ridge",
                                      control_modes={actor: "MANUAL" for actor in (tiger, *(FACTORY_ACTOR_PREFIX + key for key in prey))})["match_id"]
    while (engine := combat._load_session(mid).engine).state.current_actor_id != tiger:
        assert act(table, mid, "end")["status"] == "COMMITTED"
    pounce = next(c for c in engine.legal_candidates() if c.display_name == "Pounce Twice")
    play(table, mid, pounce.candidate_id, lambda prompt: prompt["choice"]["preferred"][0])
    events = combat._load_session(mid).engine.events
    assert {e.target_ids[0] for e in events if e.event_type == "ATTACK_ROLLED"} == {FACTORY_ACTOR_PREFIX + key for key in prey}
