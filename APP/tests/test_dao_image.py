"""What the witnesses see when an immortal unfolds or demands that enemies kneel."""
from combat import ai_tactics, dao_image, mythic
from combat.gate5_service import CombatService
from tests.foundation_fight import Fight, ME, ALLY, FOE, picking
from tests.h1_support import ROOT, script, use
from tests.lock2_support import act
from tests.persistence_support import replays
from tests.tabletop_support import answer_action, table_fight, LEFT
from tests.test_mythic_realms import _talents


def earth():
    return _talents("earth", 5)[-2:]


def test_the_image_and_its_broken_ground_survive_reload_and_replay(tmp_path):
    _, table, mid = table_fight(tmp_path, earth(), cl=21, ally_talents=[])
    assert act(table, mid, "mythic.unfold.qi")["status"] == "COMMITTED"
    view = next(a for a in table.state(mid)["presentation"]["actors"] if a["entity_id"] == LEFT)["dao_image"]
    assert view["hp"] == view["max_hp"] == mythic.rules()["image"]["levels"][0]["hp"] and len(view["squares"]) == 25
    assert view["material"] and view["aspects"] == ["earth"]
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.engine.state.actors[LEFT].resources["resource:core.qi"] == 18 and replays(session)
    assert answer_action(table, mid, "mythic.hand", pick="leave")["status"] == "COMMITTED"
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    foe = next(a for a in session.engine.state.actors.values() if a.team_id != session.engine.state.actors[LEFT].team_id)
    assert len(session.engine._hostile_difficult_cells(foe)) == 9
    assert replays(session)


def test_shadow_hit_then_cupped_ally_keeps_only_the_excess_and_owner_pays():
    f = Fight(earth(), cl=21)
    f.me.maximum_hp = f.me.current_hp = 215
    f.me_uses("Unfold Dao Image")
    f.foe.position = f.foe.position.model_copy(update={"x": 6})
    assert f.e._attack_defense(f.foe, f.me, {}) == (0, 15)
    assert dao_image.attack_distance(f.e, f.foe, f.me) == 5
    ranged = next(f.e.action_catalog[k] for k in f.me.action_ids if f.e.action_catalog[k].display_name == "Weight-Seeking Clod")
    assert not ai_tactics._own_prerequisites(f.e, f.me, ranged)
    use(f.e, "Cup the hands at 3,7")
    level = mythic.rules()["image"]["levels"][0]
    f.foe_hits(level["hp"] - 12)
    assert dao_image.standing(f.me)["hp"] == 12
    before = f.ally.current_hp
    f.foe_hits(20, who=ALLY, reach=30)
    assert f.ally.current_hp == before - 8 and f.me.current_hp == 215 - 215 // mythic.rules()["image"]["break_divisor"]
    assert not dao_image.standing(f.me)


def test_sweep_hits_both_edges_once_and_halves_the_blow_against_a_peer():
    f = Fight(earth(), cl=21, foe_cl=17)
    f.ally.team_id = f.foe.team_id
    f.ally.position = f.foe.position.model_copy(update={"y": 7})
    f.foe.position = f.foe.position.model_copy(update={"y": 5})
    f.ally.maximum_hp = f.ally.current_hp = f.foe.current_hp
    f.me_uses("Unfold Dao Image")
    script(f.e, [1]*40)
    before = f.me.current_hp
    use(f.e, "Sweep at 7,6")
    assert f.ally.current_hp == 2000 - 13 and f.foe.current_hp == 2000 - 78
    assert f.me.current_hp == before
    assert sum(c.condition_id.startswith("condition:typed.mark.") for a in [f.ally, f.foe] for c in a.conditions.values()) == 1
    assert all(any(c.condition_id == "condition:typed.prone" for c in a.conditions.values()) for a in [f.ally, f.foe])


def test_presence_works_without_unfolding_and_kneeling_covers_only_until_action():
    f = Fight(earth(), cl=31, foe_cl=18)
    with picking("Kneel"):
        f.me_uses("Kneel")
    assert any(c.condition_id == "condition:typed.kneeling" and c.data["label"] == "Kneeling" for c in f.foe.conditions.values())
    assert dao_image.covered(f.e, f.me, f.foe) and not dao_image.standing(f.me)
    assert f.me.action_available and not f.me.bonus_action_available
    f.e.end_turn()
    while f.e.state.current_actor_id != FOE:
        f.e.end_turn()
    use(f.e, "Dodge", actor_id=FOE)
    assert not dao_image.covered(f.e, f.me, f.foe)
    while f.e.state.current_actor_id != ME:
        f.e.end_turn()
    use(f.e, "Unfold Dao Image")
    before = len(f.e.events)
    while f.e.state.current_actor_id != FOE:
        f.e.end_turn()
    assert not [e for e in f.e.events[before:] if e.event_type == "DAMAGE_COMMITTED" and "mythic" in e.source_definition_id]  # Earth's own reactions may hurt it
