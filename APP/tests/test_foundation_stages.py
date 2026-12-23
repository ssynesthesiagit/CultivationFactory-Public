"""Printed Foundation stages grant cumulative features through both consumers."""

import pytest

from character_creation.feature_choices import owed
from combat.factory_compiler import compile_character
from combat.tabletop import sheet_library
from non_aspect_authority import foundation_mechanics as fm
from non_aspect_authority.foundation_features import features_for_stage, foundation_feature_blocks, owned_features
from tests.h1_support import sheet
from tests.worker2_support import ALLY, FOE, OWNER, candidate, fixture, reload, sealed_native_attack, settle, turn

ASH = "ash_born_remnant_core_v0_2B"
DRAGON = "dragon_wind_vessel_v0_2E"
BOWL = "FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR"
MIRROR = "dream_mirror_soul_anchor_v0_2B"


def names(fid, stage):
    return {row["name"] for row in features_for_stage(fid, stage)}


@pytest.mark.parametrize("fid", [BOWL, DRAGON])
def test_integrated_progression_is_cumulative_and_includes_printed_rider(fid):
    awakened = names(fid, "Awakened")
    integrated = names(fid, "Integrated")
    printed_integrated = {row["name"] for row in foundation_feature_blocks(fm.verified_foundation_records()[fid])
                          if row["stage"] == "Integrated"}
    assert printed_integrated
    assert integrated == awakened | printed_integrated
    assert names(fid, "Intermediate") == integrated
    assert integrated < names(fid, "Refined") < names(fid, "Perfected")
    doc = sheet([], cl=9)  # from CL 10 on it is Refined
    doc["foundation"] = {"foundation_id": fid, "stage": "Integrated"}
    library = sheet_library(doc, [], set())
    group = next(g for g in library["groups"] if g["key"] == "cultivation")
    assert {row["name"] for row in group["entries"]} == integrated
    assert all(row["text"] for row in group["entries"])


@pytest.mark.parametrize("stage", [None, "", "Unknown", "Unstable", "Latent", [], {}])
def test_pre_feature_or_unknown_stages_do_not_grant_awakened_features(stage):
    assert features_for_stage(ASH, stage) == []
    assert features_for_stage(MIRROR, stage) == []


def test_all_catalog_foundations_grant_each_stage_cumulatively_without_duplicates():
    for fid in fm.verified_foundation_records():
        common = names(fid, "Common Expression")
        awakened = names(fid, "Awakened")
        integrated = names(fid, "Integrated")
        refined = names(fid, "Refined")
        perfected = names(fid, "Perfected")
        assert common <= awakened <= integrated <= refined <= perfected, fid
        assert names(fid, "Intermediate") == integrated, fid
        assert perfected == {row["name"] for row in foundation_feature_blocks(fm.verified_foundation_records()[fid])}
        for stage in ("Common Expression", "Awakened", "Integrated", "Intermediate", "Refined", "Perfected"):
            rows = features_for_stage(fid, stage)
            assert len(rows) == len({r["id"] for r in rows}), (fid, stage)
        assert names(fid, "Unstable") == names(fid, "Latent") == set(), fid


def test_weak_reed_evolutions_keep_their_printed_progression_floor():
    fid = "weak_reed_tendons_v0_2B"
    awakened = names(fid, "Awakened")
    refined = names(fid, "Refined")
    perfected = names(fid, "Perfected")
    evolutions = {"Refined: Wind-Reed Body", "Refined: River-Reed Flexibility", "Refined: Verdant Sinews", "Refined: Wire Tendons"}
    assert not evolutions & awakened
    assert evolutions <= refined
    assert "Perfected: Unbroken Reed" not in refined
    assert "Perfected: Unbroken Reed" in perfected


def test_the_stage_and_the_one_refined_pick_follow_the_cl():
    """Refined comes at CL 10 and Perfected at CL 15; where the Bible offers several Refined expressions the player picks one,
    and the sheet asks for it until then."""
    sword = "sword_bones_v0_2B"
    foundation = {"foundation_id": sword, "stage": "Awakened"}
    picked = f"foundation.{sword}.refined_bone_sheath_guard"

    def stages(cl, refined=None):
        doc = {**sheet([], cl=cl, refined=refined), "foundation": foundation}
        return [row["id"] for row in owned_features(doc) if row["stage"] in ("Refined", "Perfected")], owed(doc)

    choice = f"foundation.{sword}.refined_expression"
    assert stages(9) == ([], [])
    assert stages(10) == ([], [choice])
    assert stages(10, picked) == ([picked], [])
    assert stages(15, picked) == ([picked, f"foundation.{sword}.perfected_bone_deep_severance"], [])


def test_mei_jiang_integrated_last_cinder_guard_through_table_and_cold_reload(tmp_path):
    doc = sheet([], name="Mei Jiang")
    doc["foundation"] = {"foundation_id": ASH, "stage": "Integrated", "resource": {
        "name": "Remnant Cinder", "resource_id": "tianxia.resource.foundation." + ASH, "maximum": 1, "current": 1}}
    owner = compile_character(doc, actor_id=OWNER, reaction_plan={"ask": True})
    guard = "reaction:typed.foundation." + ASH + ".last_cinder_guard"

    def delivery(bundles):
        sealed_native_attack(bundles[2], "Hostile strike", damage_type="FORCE", sides=2, modifier=11, attack_bonus=100)

    combat, table, mid = fixture(tmp_path, [], owner_bundle=owner, bundle_transform=delivery, seed="FOUNDSTAGE1")
    turn(table, mid, FOE)
    before = reload(tmp_path, mid)
    assert before.state.actors[OWNER].resources["resource:foundation.remnant_cinder"] == 1
    hp = before.state.actors[ALLY].current_hp
    prompts = settle(table, mid, candidate(combat, mid, "Hostile strike", target=ALLY).candidate_id, picks={guard: "first"})
    assert any(p["context"]["reaction_source_id"] == guard for p in prompts), prompts
    after = reload(tmp_path, mid)
    damage = next(e for e in after.events if e.event_type == "DAMAGE_ROLLED" and e.actor_id == FOE)
    assert after.state.actors[ALLY].current_hp == hp - (damage.payload["total"] - 6)
    assert after.state.actors[OWNER].resources["resource:foundation.remnant_cinder"] == 0
    assert after.state.actors[OWNER].reaction_available is False
