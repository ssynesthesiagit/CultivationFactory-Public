"""Walking-derived climbing grants at the real table and retained bundle boundary."""

import pytest

from combat import movement_speeds, roof_movement
from tests import test_walkable_roofs
from tests.auto_worker1_support import LEFT, RIGHT, fight
from tests.h1_support import sheet
from tests.test_roof_movement import owned_climber
from tests.test_walkable_roofs import OWNER, cold, roof_fight, route
from tests.worker2_support import candidate, settle

MONKEY = "TAL_MONKEY_STYLE_MONKEY_GRIP"
SPIDER = "TAL_ATHLETICS_SPIDER_S_TOUCH"


def test_monkey_grip_owned_row_grants_half_live_climb_speed_and_moves(tmp_path):
    combat, table, mid = roof_fight(tmp_path, owner_talents=(MONKEY,), owner_start=(3, 2))
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[OWNER]
    rows = engine.typed_passive_rows[OWNER]
    assert any(r.get("feature_id") == MONKEY and r.get("denominator") == 2 for r in rows)
    assert roof_movement.profile(engine, actor).speed_ft == 15
    assert not roof_movement.profile(engine, actor).ceiling
    candidate = route(combat, table, mid, [(3, 2, 0), (3, 2, 1)], mode="climb")
    assert candidate.movement_cost_ft == 5
    _, _, session = cold(combat, tmp_path, mid)
    actor = session.engine.state.actors[OWNER]
    assert actor.position.z == 1
    assert roof_movement.profile(session.engine, actor).speed_ft == 15


@pytest.mark.parametrize("talent,native,expected", [(MONKEY, 25, 25), (SPIDER, 0, 30)])
def test_owned_grants_move_and_replay_with_independent_speed(tmp_path, monkeypatch, talent, native, expected):
    def character(talents, **kwargs):
        document = sheet(talents, **kwargs)
        if talent in talents:
            document["ability_scores_and_statistics"]["speed"]["climbing_ft"] = native
        return document

    monkeypatch.setattr(test_walkable_roofs, "sheet", character)
    combat, table, mid = roof_fight(tmp_path, owner_talents=(talent,), owner_start=(3, 2))
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[OWNER]
    assert roof_movement.profile(engine, actor).speed_ft == expected
    assert not roof_movement.profile(engine, actor).ceiling
    assert not roof_movement.profile(engine, actor).physical_disabled
    before = actor.movement_remaining_ft
    candidate = route(combat, table, mid, [(3, 2, 0), (3, 2, 1)], mode="climb")
    assert candidate.movement_cost_ft == 5
    _, _, session = cold(combat, tmp_path, mid)
    actor = session.engine.state.actors[OWNER]
    assert actor.position.z == 1 and actor.movement_remaining_ft == before - 5
    assert roof_movement.profile(session.engine, actor).speed_ft == expected


def test_monkey_grip_uses_half_speed_not_full():
    engine, actor = owned_climber([MONKEY])
    assert roof_movement.profile(engine, actor).speed_ft == 15
    actor.speed_ft = 35
    assert roof_movement.profile(engine, actor).speed_ft == 17
    actor.climb_speed_ft = 25
    assert roof_movement.profile(engine, actor).speed_ft == 25
    engine.typed_passive_rows[actor.entity_id] = []
    actor.climb_speed_ft = 0
    assert roof_movement.profile(engine, actor).speed_ft == 0


def test_spider_speed_requires_retained_trait(monkeypatch):
    from combat import typed_reactions
    engine, actor = owned_climber([SPIDER])
    assert roof_movement.profile(engine, actor).speed_ft == 30
    assert not roof_movement.profile(engine, actor).ceiling
    monkeypatch.setattr(typed_reactions, "rules", lambda: {"features": {}})
    assert roof_movement.profile(engine, actor).speed_ft == 30
    engine.typed_passive_rows[actor.entity_id] = [
        row for row in engine.typed_passive_rows[actor.entity_id]
        if row.get("kind") != "movement_speed_grant"
    ]
    assert roof_movement.profile(engine, actor).speed_ft == 0


def test_fraction_scales_only_non_bonus_walking_speed(monkeypatch):
    engine, actor = owned_climber([MONKEY])
    actor.speed_ft = 25
    # Isolate the already-restricted live +10 all-Speeds contribution.
    monkeypatch.setattr(movement_speeds, "walking_bonus", lambda engine, actor: 10)
    monkeypatch.setattr(engine, "_effective_speed", lambda actor: 35)
    grant = movement_speeds.land_speed_grant(engine, actor, "climb", 1, 2)
    assert grant == {"climb_speed_ft": 22, "climb_speed_bonus_included_ft": 10,
                     "climb_speed_uses_walk_bonus": 1}
    # One composer now reads capability inputs directly (movement_speeds.resolve
    # was folded into it), so the same grant is judged by the climb reader.
    assert movement_speeds.speed(engine, actor, "climb", native=0, rows=[grant]) == 22


HEWING = "TAL_AXES_HEWING_STRIKE"
KNEE = "TAL_AXES_HOOK_THE_GIANT_S_KNEE"
STRIKE = "Fu (Short Axe) attack: Hewing Strike: Bite"
FU_KIT = {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}


def _enable_riders(combat, table, mid, attack):
    """Turn on the owner's rider controls for one attack, as a human player does with the free setting rows."""
    engine = combat._load_session(mid).engine
    parent = next(a.source_definition_id for a in engine.action_catalog.values() if a.display_name == attack)
    rows = [a.source_definition_id for a in engine.action_catalog.values()
            if (a.parameters.get("attack_modifier_setting") or {}).get("family") == parent
            and a.parameters["attack_modifier_setting"]["field"] == "on"]
    assert rows, attack
    for source in rows:
        cid = next(c.candidate_id for c in engine.legal_candidates() if c.source_definition_id == source)
        settle(table, mid, cid)


@pytest.mark.parametrize("chosen,save_dc,expected", [
    ("walk", 1000, {"walk": 15, "fly": 60}),
    ("fly", 1000, {"walk": 30, "fly": 30}),
    ("walk", -100, {"walk": 20, "fly": 60}),
    ("fly", -100, {"walk": 30, "fly": 50}),
])
def test_hook_changes_only_the_chosen_mode(tmp_path, monkeypatch, chosen, save_dc, expected):
    """Hook the Giant's Knee: a failed save halves the chosen mode, a success takes 10 feet off it, and the other mode
    is unchanged. The d20 is forced to hit; the save outcome comes from the attack's own Save DC."""
    from combat.gate2_rolls import DeterministicRollAuthority
    real = DeterministicRollAuthority.raw_d20

    def always_hit(self, *, modifier, actor_id, reason, mode="NORMAL"):
        roll = real(self, modifier=modifier, actor_id=actor_id, reason=reason, mode=mode)
        if reason.startswith("ATTACK:"):
            return roll.model_copy(update={"natural_result": 20, "total": 1000, "dice": (20, *roll.dice[1:])})
        return roll

    monkeypatch.setattr(DeterministicRollAuthority, "raw_d20", always_hit)

    def larger(bundle):
        if bundle["actor_template"]["entity_id"] == RIGHT:
            bundle["actor_template"].update(size_category="Large", fly_speed_ft=60)

    combat, table, mid = fight(tmp_path, [HEWING, KNEE], left_kit=FU_KIT, left_save_dc=save_dc,
                              bundle_edit=larger,
                              positions={LEFT: {"x": 3, "y": 6}, RIGHT: {"x": 4, "y": 6}})
    _enable_riders(combat, table, mid, STRIKE)
    cid = candidate(combat, mid, STRIKE + " + Hook the Giant's Knee", target=RIGHT).candidate_id
    prompts = settle(table, mid, cid, choices={"choice:needle.movement_mode": chosen})
    choice = next(p for p in prompts if p["context"]["reaction_source_id"] == "choice:needle.movement_mode")
    assert chosen in [option["id"] for option in choice["choice"]["options"]]
    engine = combat._load_session(mid).engine
    foe = engine.state.actors[RIGHT]
    assert {mode: movement_speeds.speed(engine, foe, mode) for mode in ("walk", "fly")} == expected


