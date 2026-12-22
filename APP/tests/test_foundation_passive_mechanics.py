"""Source-level Foundation formulas; causal/runtime acceptance is separate."""
import glob
import json
import re
from copy import deepcopy
from pathlib import Path

import path_keys
import pytest

from app.core import FoundryError
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.typed_amounts import static_bonus
import non_aspect_authority.foundation_mechanics as foundations
from stage2.service import _formula_value
from tests.h1_support import sheet
from tests.worker2_support import OWNER, FOE, fixture, candidate, settle, turn, reload


@pytest.fixture(scope="module")
def records():
    return foundations.verified_foundation_records()


def _profile(records, identity, paths, *, stage=None):
    return foundations.resolve_initial_foundation_mechanics(records[identity], paths, stage=stage)


def _value(modifier, pb=6):
    return _formula_value(modifier["formula"], {"pb": pb})[0]


def test_karma_reserve_targets_only_the_source_supported_selected_path(records):
    identity = next(key for key in records if "karma_knot" in key.lower())
    result = _profile(records, identity, ["tianxia.path.body_refining", "tianxia.path.spirit_awakening"])
    assert result["initial_state"]["stage"] == "Awakened"
    assert [(row["resource_id"], _value(row)) for row in result["resource_modifiers"]] == [
        ("tianxia.resource.resonance", 6),
    ]
    assert result["hp_maximum_modifiers"] == []
    assert result["initial_state"]["resource"]["initial_current"] == 0
    assert result["initial_state"]["resource"]["maximum"] == 1


def test_devouring_womb_has_one_flat_pb_bonus_and_no_automatic_refinement(records):
    identity = "heaven_devouring_shedding_womb_v0_2B"
    paths = ["tianxia.path.body_refining", "tianxia.path.spirit_awakening"]
    result = _profile(records, identity, paths)
    assert [_value(row) for row in result["hp_maximum_modifiers"]] == [6]
    assert result["resource_modifiers"] == []
    assert result["initial_state"]["awards_stage_advancement"] is False
    with pytest.raises(FoundryError):
        _profile(records, identity, paths, stage="Refined")


@pytest.mark.parametrize("identity", ["weak_reed_tendons_v0_2B", "dragon_wind_vessel_v0_2E"])
def test_unavailable_initial_speed_is_not_an_unconditional_statistic(records, identity):
    result = _profile(records, identity, ["tianxia.path.body_refining"])
    assert result["statistic_modifiers"] == []
    assert any(row["statistic"] == "speed_ft" and row["availability"] == "unavailable"
               for row in result["conditional_modifiers"])


def test_white_crane_speed_preserves_the_footwork_condition(records):
    result = _profile(records, "white_crane_cloud_step_v0_2B", ["tianxia.path.body_refining"])
    assert [_value(row) for row in result["hp_maximum_modifiers"]] == [6]
    assert result["statistic_modifiers"] == []
    speed = next(row for row in result["conditional_modifiers"] if row["statistic"] == "speed_ft")
    assert speed["availability"] == "condition_required"
    assert "armor or restraints" in speed["source_fields"]["Effect"]


def test_unstable_empty_bowl_cannot_claim_the_stable_reserve(records):
    result = _profile(records, "FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR",
                      ["tianxia.path.spirit_awakening"], stage="Unstable")
    assert result["resource_modifiers"] == []
    assert result["conditional_modifiers"]
    assert all(row["availability"] == "condition_required" for row in result["conditional_modifiers"])


def test_every_published_initial_choice_preserves_resource_and_source_constraints(records):
    paths = ["tianxia.path.body_refining", "tianxia.path.qi_cultivation", "tianxia.path.spirit_awakening"]
    for identity, record in records.items():
        for stage in record["stage"].split(" or "):
            result = _profile(records, identity, paths, stage=stage)
            initial = result["initial_state"]
            assert initial["resource"]["initial_current"] == 0
            assert initial["resource"]["maximum"] == 1
            assert initial["refill_current"] is False
            assert result["source_record_sha256"] == initial["source_record_sha256"]
            assert all("source_feature_sha256" in row for field in (
                "resource_modifiers", "hp_maximum_modifiers", "statistic_modifiers", "conditional_modifiers",
            ) for row in result[field])


# FOUNDKEY1: the Ancient Desolate Sacred Body rows read the Path key ability the
# pinned Bible prints, not Constitution.
APP = Path(__file__).resolve().parents[1]
AUTHORITY = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
GUARD = "foundation.ancient_desolate_sacred_body_v0_2C.golden_sea_guard"
LOCK = "foundation.ancient_desolate_sacred_body_v0_2C.refuse_heaven_lock"
REBUKE = "foundation.ancient_desolate_sacred_body_v0_2C.saint_body_rebuke"
STORM = "foundation.dragon_wind_vessel_v0_2E.storm_marrow_guard"
CONSENT = "reaction:typed." + GUARD


def _authority_mechanics():
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


@pytest.mark.parametrize("mechanic, formula, expected", [
    # STR key (+4), Constitution (-1), PB 2: Constitution must not move either number.
    (GUARD, "2*pb+key", 2 * 2 + 4),
    (LOCK, "pb+key", 2 + 4),
])
def test_ancient_desolate_rows_add_the_path_key_ability_not_constitution(mechanic, formula, expected):
    [effect] = _authority_mechanics()[mechanic]["effects"]
    assert effect["formula"] == formula
    assert static_bonus(effect, {"pb": 2, "key_mod": 4, "con_mod": -1}) == expected


def test_no_foundation_row_hardcodes_an_ability_where_the_bible_prints_path_key():
    # Rule by pattern over every Foundation typed row: no fixed-ability formula.
    fixed = re.compile(r"\b(str|dex|int|wis|cha|con)\b")
    for path in sorted(glob.glob(str(APP / "authority/typed_mechanics/reviewed_final.d/*.json"))):
        for key, row in (json.loads(Path(path).read_text(encoding="utf-8")).get("mechanics") or {}).items():
            if not key.startswith("foundation."):
                continue
            for effect in row.get("effects") or []:
                if isinstance(effect, dict) and effect.get("formula"):
                    assert not fixed.search(str(effect["formula"])), (path, key, effect["formula"])


def test_saint_body_rebuke_is_not_a_gm_rider_and_has_no_fixed_amount():
    # FOUNDKEY1F1: the Rebuke clause is combat-automatable, so it must not sit as a GM rider.
    reviewed = json.loads((APP / "authority/typed_mechanics/reviewed_final.d/tabik.json").read_text(encoding="utf-8"))
    row = reviewed["mechanics"][REBUKE]
    assert row.get("effects") == []
    assert "riders" not in row
    assert _authority_mechanics()[REBUKE]["effects"] == []


def test_storm_marrow_guard_distance_by_cause_holds_only_the_engine_causes():
    # The Bible lists more causes than the engine has ids for; only thunder, lightning and falling exist today.
    effect = _authority_mechanics()[STORM]["modifier"]["effects"][0]
    assert effect["distance_ft_by_cause"] == {"thunder": 10, "lightning": 10, "system:combat.falling": 10}


# Moved from tests/test_mgr_t14_ling_cautery_sum.py, which this cut deletes:
# the Golden Sea table test below needs this qualifying hit. PACKET is the
# flat fire damage the foe's qualifying attack carries.
PACKET = 8


def seal_qualifying_attack(bundles, *, damage_type='fire', flat=PACKET):
    """The foe's real qualifying hit: a typed weapon attack that always lands,
    delivering the triggering hostile damage packet."""
    source = "action:test.cautery.qualifying_attack"
    row = {'source_definition_id': source, 'display_name': 'Cautery qualifying attack',
           'owner_id': bundles[2]['actor_id'], 'economy': 'ACTION',
           'resolution_kind': 'TYPED', 'target_kind': 'HOSTILE_ENTITY', 'range_ft': 60,
           'parameters': {'typed': {'source': source, 'range_ft': 60,
                                     'numbers': {'pb': 2, 'key_mod': -1, 'save_dc': 30, 'attack_bonus': 100},
                                     'effects': [{'type': 'attack', 'attack_kind': 'weapon', 'count': 1,
                                                  'on_hit': [{'type': 'damage', 'flat': flat,
                                                              'damage_types': [damage_type], 'applies_to': 'target'}]}],
                                     'duration': {'kind': 'instant'}, 'riders': []},
                        'expected_damage': flat}}
    bundles[2]['action_catalog'].append(row)
    bundles[2]['actor_template']['action_ids'].append(source)
    bundles[2].pop('bundle_sha256', None)
    bundles[2]['bundle_sha256'] = canonical_sha256(bundles[2])


def _str_key_refiner():
    """An Ancient Desolate Body Refiner: Body Refining key STR (+4), Constitution 8 (-1), PB 2, one Golden Sea Pulse."""
    document = sheet([GUARD], primary="Stamina", foundation={
        "foundation_id": "ancient_desolate_sacred_body_v0_2C", "stage": "Awakened",
        "resource": {"name": "Golden Sea Pulse", "resource_id": "tianxia.resource.test", "maximum": 1, "current": 1}})
    # sheet() records Qi Cultivation as the primary Path, whose key must be INT or CHA.
    # This refiner's Path is Body Refining, so record that Path and its STR pick instead;
    # Golden Sea Guard reads the character's Path key.
    document["identity"].update(path="Body Refining", path_id="tianxia.path.body_refining",
                                path_ids=["tianxia.path.body_refining"],
                                key_ability=path_keys.checked("tianxia.path.body_refining", "STR"))
    document["identity"]["proficiency_bonus"] = 2
    for row in document["ability_scores_and_statistics"]["abilities"]:
        if row["ability"] == "STR":
            row["score"], row["modifier"] = 18, 4
        if row["ability"] == "CON":
            row["score"], row["modifier"] = 8, -1
    return compile_character(document, actor_id=OWNER, reaction_plan={"ask": True})


def test_golden_sea_guard_reduces_by_twice_pb_plus_str_key_at_the_table(tmp_path):
    # Table level: a hostile hit with a Golden Sea Pulse held is reduced by 2*PB + STR = 8.
    def delivery(bundles):
        seal_qualifying_attack(bundles)
        for b in bundles:
            b.pop("bundle_sha256", None)
            b["bundle_sha256"] = canonical_sha256(b)
    combat, table, mid = fixture(tmp_path, [], seed="MGR-T14-s0", owner_bundle=_str_key_refiner(),
                                 bundle_transform=delivery)
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, "Cautery qualifying attack", target=OWNER).candidate_id,
           {CONSENT: "first"})
    engine = reload(tmp_path, mid)
    rows = [e.payload for e in engine.events if e.event_type == "REACTION_RESOLVED"
            and e.source_definition_id == GUARD]
    assert rows and rows[-1]["reduction"] == 8


# Merged from test_foundation_hp_tier.py (SDMERGE15): a Refined feature that
# raises its Foundation's Hit Point increase (Golden Blood Root: Saint-Body
# Frame becomes 3 x PB) must leave a legacy sheet alone.
FOUNDATION = 'ancient_desolate_sacred_body_v0_2C'
GOLDEN = 'foundation.' + FOUNDATION + '.refined_golden_blood_root'
FRAME = 'foundation.' + FOUNDATION + '.saint_body_frame'


def test_golden_blood_root_leaves_a_legacy_sheet_alone(tmp_path):
    doc = sheet([FRAME, GOLDEN], foundation={'foundation_id': FOUNDATION, 'stage': 'Refined'})
    _, _, mid = fixture(tmp_path, [], owner_bundle=compile_character(doc, actor_id=OWNER), seed='HP-TIER-LEGACY')
    assert reload(tmp_path, mid).state.actors[OWNER].maximum_hp == 60

