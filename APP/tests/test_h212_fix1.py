"""HUNT212 #2/#3/#4/#6: native table commits, cold loads and replay.

Printed rules are quoted beside the regression they govern. Initial bundles
set extreme statistics to isolate hit/save/check outcomes; production effects,
costs, choices and turn clocks are never replaced.
"""
import pytest

from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.cw2_service_support import seal
from tests.worker2_support import OWNER, FOE, fixture, candidate, settle, reload, turn

L = "TAL_LIGHTNING_"
DOWNBURST = "tianxia.talent.air.downburst_seal_storm"
GEN = "foundation.divine_king_body_v0_2B.generate_moon_sea_radiance"
RADIANCE = "resource:foundation.moon_sea_radiance"


def prepare(bundles):
    for bundle, initiative in zip(bundles, (100, -100, 0)):
        template = bundle["actor_template"]
        template["initiative_bonus"] = initiative
        template["maximum_hp"] = 1000
        template["armor_class"] = 0
        for action in bundle["action_catalog"]:
            if "typed" in action["parameters"]:
                action["parameters"]["typed"]["numbers"]["attack_bonus"] = 100
        seal(bundle)


def events(engine, kind, source=None):
    return [e for e in engine.events if e.event_type == kind
            and (source is None or e.source_definition_id == source)]


def test_first_named_hit_wording_is_deferred_for_any_method():
    from factory_authoring.typed_structure import mark_deferred
    effect = {"type": "extra_damage", "evidence": "Your first Example Method hit each turn deals additional fire damage equal to 1d8."}
    assert mark_deferred([effect])[0]["deferred"] is True


# Downburst's failed-save descent and knockdown ("is pushed to the ground, and
# falls Prone if it is on a surface") came from the retired Air add-on's
# air_downburst_descent (reference/addons/combat/ext/air_currents.py), so the
# failed-save entry is gone with it (STRIPALL; NEEDS-SYSTEM). The kept entry is
# a live result: a forged Downburst keeps its source talent's save and damage,
# and a successful save leaves the target standing. "Successful Save: It takes
# half damage and does not fall Prone."
@pytest.mark.parametrize("dc,prone", [(-100, False)])
def test_forged_downburst_keeps_its_source_save_and_damage(tmp_path, dc, prone):
    doc = sheet([DOWNBURST], cl=17, dc=dc)
    doc["forged_techniques"] = [{"technique_id": "forged:h212.downburst", "name": "Forged Downburst",
        "primary_aspect_effect": {"talent_id": DOWNBURST}, "base_form": {"form_id": "burst"},
        "drawbacks": [], "augments": [], "table_choices": {}, "cp_cost": {"final": 1}, "action_type": "action"}]
    owner = compile_character(doc, actor_id=OWNER, reaction_plan={"ask": True})
    combat, table, mid = fixture(tmp_path, [DOWNBURST], owner_bundle=owner,
        bundle_transform=prepare, seed=f"H212-DOWN-{dc}")
    cast = candidate(combat, mid, "Forged Downburst", at=(6, 6))
    action = combat._load_session(mid).engine.action_catalog[cast.source_definition_id]
    assert action.parameters["typed"]["forged_from"] == DOWNBURST
    settle(table, mid, cast.candidate_id)
    engine = reload(tmp_path, mid)
    assert any(c.condition_id.endswith(".prone") for c in engine.state.actors[FOE].conditions.values()) is prone
    saves = [e for e in events(engine, "SAVE_ROLLED", cast.source_definition_id) if e.actor_id == FOE]
    assert saves and saves[-1].payload["success"] is not prone
    assert events(engine, "DAMAGE_COMMITTED", cast.source_definition_id)


def test_moon_sea_gain_expires_at_end_of_next_owner_turn(tmp_path):
    # "Gain 1 Moon-Sea Radiance. Maximum 1." "It expires at the end of your
    # next turn." HUNT212 F7 gained at 188 and wrongly remained after 225/554.
    foundation = {"foundation_id": "divine_king_body_v0_2B", "stage": "Awakened",
        "resource": {"name": "Moon-Sea Radiance", "resource_id": "foundation.resource.divine_king_body_v0_2B",
                     "maximum": 1, "current": 0}}
    # The visible pressure save provides the native own_save_failed producer.
    doc = sheet([GEN, "tianxia.talent.force.compression_field_pressure_pin_force_wall"], cl=17, dc=100, foundation=foundation)
    owner = compile_character(doc, actor_id=OWNER, reaction_plan={"ask": True})
    combat, table, mid = fixture(tmp_path, [GEN], owner_bundle=owner,
        bundle_transform=prepare, foe_position={"x": 4, "y": 7}, seed="H212-MOON")
    cast = candidate(combat, mid, "Pressure Pin", target=FOE)
    settle(table, mid, cast.candidate_id, picks={GEN: "first"})
    engine = reload(tmp_path, mid)
    assert engine.state.actors[OWNER].resources[RADIANCE] == 1
    # The effect's resource_expires arms the clock once; the single trigger grants exactly one Radiance.
    gains = [e for e in events(engine, "RESOURCE_GAINED") if e.payload.get("resource_id") == RADIANCE]
    assert len(gains) == 1 and gains[0].payload["gained"] == 1, [e.payload for e in gains]
    settle(table, mid, table.state(mid)["menu"]["end_turn"])
    assert reload(tmp_path, mid).state.actors[OWNER].resources[RADIANCE] == 1
    turn(table, mid, OWNER)
    settle(table, mid, table.state(mid)["menu"]["end_turn"])
    engine = reload(tmp_path, mid)
    assert engine.state.actors[OWNER].resources[RADIANCE] == 0
    assert any(e.source_definition_id == "passive:resource_clock.expired"
               for e in events(engine, "RESOURCE_SPENT"))


# Talisman Reflection tests (the single redirect, the chained redirect to a
# second recipient, and the redirect cycle) were removed: the Crafting Check
# and redirect handler lived in the retired Talismans add-on
# (reference/addons/combat/ext/talismans.py, reflect_technique), gone with
# STRIPALL, and the typed talisman_reflection effect has no live handler
# (NEEDS-SYSTEM). The generic redirected-recipient window in
# typed_executor.activation_reactions remains for a future general seam.
