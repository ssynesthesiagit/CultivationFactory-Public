"""HUNT212 #2: native melee-weapon Conductive hit producer (Mantle).

Kept in its own file because public CI currently expands node selections to
whole files. Shared deterministic setup comes from test_h212_fix1.

The Electric Fist Method half was cut (MAINREDMUSE360): its Constitution
save was delivered only by the stripped add-on hook
``electric_fist_choice`` (reference/addons/combat/ext/lightning_riders.py),
which STRIPALL removed, so no live SAVE_ROLLED exists to assert. The Mantle
bonus itself is live through Conductive Strike (typed_executor
``named_hit_method``), which this file still proves. See the lane report's
Accepted debt (STRIPALL) for the removed id.
"""
import pytest

from tests.test_h212_fix1 import prepare, events
from tests.worker2_support import OWNER, FOE, fixture, candidate, settle, reload, turn

BODY = "tianxia.talent.lightning.lightning_god_body_flash_step#lightning_god_body"
MANTLE = "tianxia.talent.lightning.core_circuit_storm_techniques#true_lightning_god_mantle"
CONDUCTIVE = "tianxia.talent.lightning.conductive_strike_0_cp_1_turn_on_weapon_or_unarmed_hit"


def mantle_rolls(engine):
    return [e for e in events(engine, "DAMAGE_ROLLED")
            if e.payload["expression"].startswith(("1d8", "2d8")) and "True Lightning-God Mantle" in
            engine.action_catalog[e.source_definition_id].display_name]


def method_hit(combat, table, mid, tmp_path):
    """A confirmed legal melee Dao hit (the Conductive Strike producer)."""
    for _ in range(3):
        engine = reload(tmp_path, mid)
        before = len(engine.events)
        count = len(mantle_rolls(engine))
        def matches(c):
            action = engine.action_catalog.get(c.source_definition_id)
            if c.target_ids != (FOE,) or action is None:
                return False
            typed = action.parameters.get("typed") or {}
            return typed.get("range_ft", "missing") is None and action.display_name.startswith("Dao")
        hit = next(c for c in engine.legal_candidates() if matches(c))
        action = engine.action_catalog[hit.source_definition_id]
        settle(table, mid, hit.candidate_id)
        engine = reload(tmp_path, mid)
        after = engine.events[before:]
        attacks = [e for e in after if e.event_type == "ATTACK_ROLLED"
                   and e.source_definition_id == hit.source_definition_id]
        assert attacks, action.display_name
        if any(e.payload.get("provisional_hit") for e in attacks):
            return hit
        assert len(mantle_rolls(engine)) == count, "A miss must not spend the Mantle bonus"
        turn(table, mid, FOE)
        turn(table, mid, OWNER)
    raise AssertionError("Three seeded attacks missed")


@pytest.mark.parametrize("strike", ["Conductive Strike"])
def test_mantle_first_qualifying_hit_each_turn_survives_reload(tmp_path, strike):
    # 44_lightning.md:95 registers the once-per-turn +1d8 Lightning bonus;
    # the Conductive Strike producer below is a qualifying hit.
    combat, table, mid = fixture(tmp_path, [BODY, MANTLE, CONDUCTIVE], owner_kit={"starting_kit": {
        "items": [{"item_id": "tianxia.mortal.weapon.dao"}]}},
        bundle_transform=prepare, foe_position={"x": 4, "y": 7}, seed="H212-MANTLE-" + strike)
    settle(table, mid, candidate(combat, mid, "Lightning-God Body + True Lightning-God Mantle").candidate_id)
    engine = reload(tmp_path, mid)
    assert not mantle_rolls(engine), "Mantle never rolls targetless damage on activation"
    assert any(m.target_field == "typed_on_hit" and "44_lightning.md:95" in str(m.value)
               for m in engine.state.actors[OWNER].modifiers.values())
    turn(table, mid, FOE)
    turn(table, mid, OWNER)
    settle(table, mid, candidate(combat, mid, "Lightning Lash: Jolt", target=FOE).candidate_id)
    assert not mantle_rolls(reload(tmp_path, mid))
    turn(table, mid, FOE)
    turn(table, mid, OWNER)
    hit = method_hit(combat, table, mid, tmp_path)
    engine = reload(tmp_path, mid)
    rolls = mantle_rolls(engine)
    assert len(rolls) == 1, [(e.event_type, e.source_definition_id, e.payload.get("expression"), e.payload.get("total"))
                             for e in engine.events if e.event_type in {"DAMAGE_ROLLED", "SAVE_ROLLED"}]
    dealt = [e for e in events(engine, "DAMAGE_COMMITTED", rolls[0].source_definition_id)
             if e.sequence > rolls[0].sequence and FOE in e.target_ids]
    assert any(e.payload["damage_type"] == "LIGHTNING" and e.payload["hp_damage"] == rolls[0].payload["total"] for e in dealt)
    assert any(e.payload.get("provisional_hit") for e in events(engine, "ATTACK_ROLLED", hit.source_definition_id))
    turn(table, mid, FOE)
    turn(table, mid, OWNER)
    method_hit(combat, table, mid, tmp_path)
    assert len(mantle_rolls(reload(tmp_path, mid))) == 2
