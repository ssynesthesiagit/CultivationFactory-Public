"""Path feature passive statistics: base AC calculations and always-on bonuses."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.core import FoundryError, sha256_json
from projector.path_feature_statistics import (
    load_path_feature_statistic_formulas,
    resolve_armor_class,
    statistic_formulas_path,
)

ROOT = Path(__file__).resolve().parents[1]
BASELINE = {
    "rule_id": "tianxia.core.unarmored_ac.owner_r1",
    "formula": {"formula_id": "tianxia.core.baseline.unarmored_ac.owner_r1"},
}
UNARMORED = "tianxia.path.body_refining.feature.unarmored_defense"
TEMPERED = "tianxia.subpath.body.iron_shirt.feature.tempered_flesh"
STAFF = "tianxia.subpath.body.bojutsu.feature.staff_of_one"


def _context(*, con: int, dex: int, pb: int) -> dict:
    return {
        "ability_scores": {"STR": 10, "DEX": 10 + 2 * dex, "CON": 10 + 2 * con, "INT": 10, "WIS": 10, "CHA": 10},
        "ability_modifiers": {"STR": 0, "DEX": dex, "CON": con, "INT": 0, "WIS": 0, "CHA": 0},
        "cl": 10,
        "pb": pb,
    }


def test_shipped_statistic_formulas_are_sealed_and_anchored() -> None:
    formulas = load_path_feature_statistic_formulas(ROOT)
    rules = {rule["feature_id"]: rule for rule in formulas["rules"]}
    body = rules[UNARMORED]
    assert body["kind"] == "base_ac_calculation"
    assert body["source"]["heading"] == "CL1 - Unarmored Defense"
    assert body["source"]["path"].endswith("Tianxia_Body_Refining_Player_Path_Chapter_R8.md")
    assert {rule["kind"] for rule in formulas["rules"]} == {"base_ac_calculation", "ac_bonus", "conditional_ac_bonus"}
    for rule in formulas["rules"]:
        if rule["kind"] == "ac_bonus":
            assert rule["requires_base_calculation_feature_id"] == UNARMORED
            assert rule["source"]["heading"]


def test_tampered_statistic_formulas_fail_the_seal(tmp_path: Path) -> None:
    source = statistic_formulas_path(ROOT).read_text(encoding="utf-8")
    target_root = tmp_path / "root"
    (target_root / "authority").mkdir(parents=True)
    (target_root / "authority" / statistic_formulas_path(ROOT).name).write_text(source.replace('"bonus": 1', '"bonus": 5', 1), encoding="utf-8")
    with pytest.raises(FoundryError) as excinfo:
        load_path_feature_statistic_formulas(target_root)
    assert excinfo.value.code == "PROJECTION_STATISTIC_FORMULAS_INVALID"


def test_body_refiner_uses_unarmored_defense_and_always_on_subpath_bonus() -> None:
    formulas = load_path_feature_statistic_formulas(ROOT)
    # The finalized CL10 Body Refiner: CON +1, DEX +1, PB 4 read AC 11 from the
    # baseline; Unarmored Defense (10 + CON + PB) gives 15.
    result = resolve_armor_class(formulas, [UNARMORED, "tianxia.path.body_refining.feature.iron_fist"], baseline_rule=BASELINE, baseline_value=11, baseline_trace={"value": 11}, context=_context(con=1, dex=1, pb=4))
    assert result["ac_base"] == 15
    assert result["ac_active"] == 15
    assert result["ac_generation"]["calculation"] == "path_feature"
    assert result["ac_generation"]["calculation_feature_id"] == UNARMORED
    assert [row["value"] for row in result["ac_generation"]["alternatives_considered"]] == [11, 15]
    assert result["ac_generation"]["always_on_bonuses"] == []
    assert [rule["feature_id"] for rule, _trace in result["applied_rules"]] == [UNARMORED]

    with_bonus = resolve_armor_class(formulas, [UNARMORED, TEMPERED, STAFF], baseline_rule=BASELINE, baseline_value=11, baseline_trace={"value": 11}, context=_context(con=1, dex=1, pb=4))
    assert with_bonus["ac_base"] == 15
    assert with_bonus["ac_active"] == 16
    assert [row["feature_id"] for row in with_bonus["ac_generation"]["always_on_bonuses"]] == [TEMPERED]
    # Staff of One needs a wielded Staff: named as pending, never added.
    assert STAFF in with_bonus["ac_generation"]["conditional_bonuses_pending_execution"]


def test_alternate_calculations_replace_rather_than_stack_and_baseline_wins_when_higher() -> None:
    formulas = load_path_feature_statistic_formulas(ROOT)
    # A frail Body Refiner with high DEX at CL1: 10 + DEX(+4) = 14 beats 10 + CON(-1) + PB 2 = 11.
    result = resolve_armor_class(formulas, [UNARMORED, TEMPERED], baseline_rule=BASELINE, baseline_value=14, baseline_trace={"value": 14}, context={**_context(con=-1, dex=4, pb=2), "cl": 1})
    assert result["ac_base"] == 14
    assert result["ac_generation"]["calculation"] == "unarmored_base"
    # Tempered Flesh applies only while Unarmored Defense is the chosen calculation.
    assert result["ac_generation"]["always_on_bonuses"] == []
    assert TEMPERED in result["ac_generation"]["conditional_bonuses_pending_execution"]
    assert result["applied_rules"] == []


def test_qi_cultivator_keeps_the_baseline_and_names_qi_armor_as_pending() -> None:
    formulas = load_path_feature_statistic_formulas(ROOT)
    result = resolve_armor_class(formulas, ["tianxia.path.qi_cultivation.feature.qi_armor", "tianxia.path.qi_cultivation.feature.qi_sensing"], baseline_rule=BASELINE, baseline_value=13, baseline_trace={"value": 13}, context=_context(con=0, dex=3, pb=3))
    assert result["ac_base"] == result["ac_active"] == 13
    assert result["ac_generation"]["calculation"] == "unarmored_base"
    assert result["ac_generation"]["conditional_bonuses_pending_execution"] == ["tianxia.path.qi_cultivation.feature.qi_armor"]


def test_seal_matches_canonical_hash_of_unsigned_document() -> None:
    formulas = load_path_feature_statistic_formulas(ROOT)
    unsigned = {key: value for key, value in formulas.items() if key != "seal_sha256"}
    assert formulas["seal_sha256"] == sha256_json(unsigned)


# PATHQI1B: Qi Cultivation subpath features (Dream Qi Cultivator to the end of the Bible file)
# carry the costs and damage dice the pinned Bible prints. Every expected value is read from the
# Bible section at test time; the typed authority record is built output.
BIBLE = (ROOT / "authority/bible/03_paths_and_subpaths/02_qi_cultivation_subpaths.md").read_text(encoding="utf-8")
MECHANICS = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]

_HEADING = re.compile(r"^#{2,4}\s")
_DICE = re.compile(r"`(\d+)d(\d+)`")
# The Bible capitalizes every resource name ("Qi", "Calamity Charges", "Inner-Sea Depth");
# a lowercase unit ("120 feet") is a distance qualifier, not a cost part.  A lowercase
# adjective may precede the name ("matching Essence"), which _slug drops.
_PAIR = re.compile(r"(\d+|one or more|one|two|three|four|five|six|seven|eight|nine|ten)\s+((?:[a-z]+\s+)*[A-Z][A-Za-z\- ]*?)(?=\s+(?:and|or)\b|\s*$)")


def _section(heading_fragment):
    lines = BIBLE.splitlines()
    start = next(i for i, ln in enumerate(lines)
                 if _HEADING.match(ln) and heading_fragment in ln)
    end = start + 1
    while end < len(lines) and not _HEADING.match(lines[end]):
        end += 1
    return lines[start:end]


def _slug(phrase):
    """'Calamity Charges' -> 'calamity_charge', 'Inner-Sea Depth' -> 'inner_sea_depth'
    (the typed cost resource).  A printed '1 matching Essence' spends the Essence pool,
    so a leading 'matching ' names the pool rather than part of its name."""
    words = re.sub(r"[^a-z ]", " ", phrase.lower().replace("-", " ")).split()
    if words and words[0] == "matching":
        words = words[1:]
    if words and words[-1].endswith("s") and not words[-1].endswith(("ss", "us")):
        words[-1] = words[-1][:-1]
    return "_".join(words)


def _cost_line(section):
    for ln in section:
        if "**Cost:**" in ln:
            return ln.split("**Cost:**", 1)[1]
    raise AssertionError(f"no printed Cost line in section {section[0]!r}")


def _count(token):
    """A printed count: a digit, a number word, or "one or more" (the minimum, one)."""
    return int(token) if token.isdigit() else 1 if token == "one or more" else _NUMBER_WORDS[token]


def _printed_costs(section):
    """Every (amount, resource slug) printed on the section's first **Cost:** line."""
    line = _cost_line(section).removeprefix(" Spend").removeprefix("Spend ")
    return [(_count(m.group(1)), _slug(m.group(2))) for m in _PAIR.finditer(line)]


def _printed_dice(section, line_fragment=None):
    """(count, sides) printed in the section, or on the first line carrying line_fragment."""
    lines = [ln for ln in section if line_fragment is None or line_fragment in ln]
    for ln in lines:
        m = _DICE.search(ln)
        if m:
            return int(m.group(1)), int(m.group(2))
    raise AssertionError(f"no printed dice{line_fragment and ' for ' + line_fragment!r} in {section[0]!r}")


def _record(entry):
    assert entry in MECHANICS, entry
    return MECHANICS[entry]


def _typed_costs(record):
    return {(str(part.get("resource")).replace("-", "_"), part.get("amount"))
            for alternative in record.get("cost") or []
            for part in alternative if isinstance(part, dict)}


def _typed_dice(value):
    found = set()
    if isinstance(value, dict):
        dice = value.get("dice")
        if isinstance(dice, dict) and "count" in dice and "sides" in dice:
            found.add((int(dice["count"]), int(dice["sides"])))
        for child in value.values():
            found |= _typed_dice(child)
    elif isinstance(value, list):
        for child in value:
            found |= _typed_dice(child)
    return found


def _effects(record):
    rows = []
    for key in ("effects", "options", "modifier"):
        rows.extend(_typed_dice(record.get(key)))
    return rows


# (entry, Bible heading fragment) — the fragment only locates the section.
COST_CASES = [
    ("tianxia.subpath.qi.dragon_vein_geomancer.feature.read_the_dragon_vein", "CL3 \u2014 Read the Dragon Vein"),
    ("tianxia.subpath.qi.go_stone_cultivator.feature.living_board", "CL14 \u2014 Living Board"),
    ("tianxia.subpath.qi.tribulation_vessel.feature.tribulation_release", "CL10 \u2014 Tribulation Release"),
    ("tianxia.subpath.qi.tribulation_vessel.feature.calamity_furnace", "CL14 \u2014 Calamity Furnace"),
    ("tianxia.subpath.qi.incense_cultivator.feature.mobile_censer", "CL6 \u2014 Mobile Censer"),
    ("tianxia.subpath.qi.incense_cultivator.feature.layered_fragrance", "CL10 \u2014 Layered Fragrance"),
    ("tianxia.subpath.qi.meridian_physician.feature.nine_needle_diagnosis", "CL3 \u2014 Nine-Needle Diagnosis"),
    ("tianxia.subpath.qi.meridian_physician.feature.extract_and_redirect_affliction", "CL6 \u2014 Extract and Redirect Affliction"),
    ("tianxia.subpath.qi.formation_breaking_halberd_cultivator.feature.three_edges_doctrine", "CL3 \u2014 Three Edges Doctrine"),
    ("tianxia.subpath.qi.star_piercing_greatbow_cultivator.feature.brace_the_heavens", "CL3 \u2014 Brace the Heavens"),
    ("tianxia.subpath.qi.blood_moon_execution_saber_cultivator.feature.write_the_first_sentence", "CL3 \u2014 Write the First Sentence"),
    ("tianxia.subpath.qi.blood_moon_execution_saber_cultivator.feature.execution_threshold", "CL10 \u2014 Execution Threshold"),
    ("tianxia.subpath.qi.blood_moon_execution_saber_cultivator.feature.blood_moon_falls_on_the_condemned", "CL18 \u2014 Blood Moon Falls on the Condemned"),
    ("tianxia.subpath.qi.bloodline_cultivator.feature.ancestral_bloodline_awakening", "CL3 \u2014 Ancestral Bloodline Awakening"),
    ("tianxia.subpath.qi.bloodline_cultivator.feature.bloodline_art", "CL6 \u2014 Bloodline Art"),
    ("tianxia.subpath.qi.bloodline_cultivator.feature.ancestral_memory_unsealed", "CL14 \u2014 Ancestral Memory Unsealed"),
    ("tianxia.subpath.qi.heaven_thunder_storm_soul.feature.tribulation_scarred_meridians", "CL3 \u2014 Tribulation-Scarred Meridians"),
    ("tianxia.subpath.qi.heaven_thunder_storm_soul.feature.heaven_punishing_reprisal", "CL6 \u2014 Heaven-Punishing Reprisal"),
    ("tianxia.subpath.qi.black_sea_leviathan_womb.feature.inner_sea_awakening", "CL3 \u2014 Inner Sea Awakening"),
    ("tianxia.subpath.qi.black_sea_leviathan_womb.feature.leviathan_swallows_the_moon", "CL14 \u2014 Leviathan Swallows the Moon"),
    ("tianxia.subpath.qi.living_quicksilver_immortal_embryo.feature.living_mercury_body", "CL3 \u2014 Living Mercury Body"),
    ("tianxia.subpath.qi.living_quicksilver_immortal_embryo.feature.divide_the_immortal_embryo", "CL6 \u2014 Divide the Immortal Embryo"),
    ("tianxia.subpath.qi.living_quicksilver_immortal_embryo.feature.thousandfold_quicksilver_court", "CL14 \u2014 Thousandfold Quicksilver Court"),
    ("tianxia.subpath.qi.nightmare_dream_qi_cultivator.feature.nightmare_feaster", "CL3 \u2014 Nightmare Feaster"),
    ("tianxia.subpath.qi.nightmare_dream_qi_cultivator.feature.nightmare_infection", "CL6 \u2014 Nightmare Infection"),
    ("tianxia.subpath.qi.calamity_devouring_tribulation_vessel.feature.eat_the_heavenly_decree", "CL14 \u2014 Eat the Heavenly Decree"),
    ("tianxia.subpath.qi.soul_collateral_contract_cultivator.feature.foreclose_minor_collateral", "CL6 \u2014 Foreclose Minor Collateral"),
    ("tianxia.subpath.qi.soul_collateral_contract_cultivator.feature.soul_foreclosure", "CL14 \u2014 Soul Foreclosure"),
    ("tianxia.subpath.qi.samsara_wheel_cultivator.feature.echoes_of_former_lives", "CL3 \u2014 Echoes of Former Lives"),
    ("tianxia.subpath.qi.karma_thread_cultivator.feature.see_and_bind_the_thread", "CL3 \u2014 See and Bind the Thread"),
    ("tianxia.subpath.qi.karma_thread_cultivator.feature.return_the_deed", "CL6 \u2014 Return the Deed"),
    ("tianxia.subpath.qi.heaven_splitting_conceptual_severance.feature.first_concept_cutting_edge", "CL3 \u2014 First Concept-Cutting Edge"),
    ("tianxia.subpath.qi.devil_heart_second_furnace.feature.devil_qi_augment", "CL6 \u2014 Devil-Qi Augment"),
    ("tianxia.subpath.qi.devil_heart_second_furnace.feature.heart_devil_counterflow", "CL14 \u2014 Heart-Devil Counterflow"),
    ("tianxia.subpath.qi.heaven_devouring_black_cauldron.feature.digest_the_broken_art", "CL6 \u2014 Digest the Broken Art"),
    ("tianxia.subpath.qi.calamity_banner_cultivator.feature.banner_guards_the_host", "CL6 \u2014 Banner Guards the Host"),
    ("tianxia.subpath.qi.calamity_banner_cultivator.feature.edict_of_the_calamity_court", "CL14 \u2014 Edict of the Calamity Court"),
]

# Cost lines printed as two payable parts ("5 Qi and 1 Claim", "2 Qi or 1 Tribulation Spark"):
# every part on that line is typed.
MULTI_COST_CASES = [
    ("tianxia.subpath.qi.tribulation_vessel.feature.tribulation_release", "CL10 \u2014 Tribulation Release"),
    ("tianxia.subpath.qi.heaven_thunder_storm_soul.feature.heaven_punishing_reprisal", "CL6 \u2014 Heaven-Punishing Reprisal"),
    ("tianxia.subpath.qi.living_quicksilver_immortal_embryo.feature.divide_the_immortal_embryo", "CL6 \u2014 Divide the Immortal Embryo"),
    ("tianxia.subpath.qi.soul_collateral_contract_cultivator.feature.soul_foreclosure", "CL14 \u2014 Soul Foreclosure"),
]

# Cost lines printed as parts paid TOGETHER ("5 Qi and one Devoured Calamity"): the
# typed cost is one alternative holding every printed part, never one alternative per part.
TOGETHER_COST_CASES = [
    ("tianxia.subpath.qi.calamity_devouring_tribulation_vessel.feature.eat_the_heavenly_decree", "#### CL14 \u2014 Eat the Heavenly Decree"),
    ("tianxia.subpath.qi.soul_collateral_contract_cultivator.feature.soul_foreclosure", "#### CL14 \u2014 Soul Foreclosure"),
]

_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_TOGETHER_PART = re.compile(r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+([A-Za-z][A-Za-z\- ]+?)(?=\s+and\s+|\s+or\s+|$)")

# (entry, heading fragment, Bible line fragment carrying the printed dice, or None for the section's first dice)
DICE_CASES = [
    ("tianxia.subpath.qi.formation_breaking_halberd_cultivator.feature.behead_the_standard", "CL14 \u2014 Behead the Standard", "additional Slashing, Piercing, or Force damage"),
    ("tianxia.subpath.qi.heaven_thunder_storm_soul.feature.ninefold_heavenly_sentence", "CL14 \u2014 Ninefold Heavenly Sentence", "Lightning or Thunder damage"),
    ("tianxia.subpath.qi.heaven_thunder_storm_soul.feature.living_heavenly_tribulation", "CL18 \u2014 Living Heavenly Tribulation", "Lightning damage and one Thunder Seal"),
    ("tianxia.subpath.qi.heaven_thunder_storm_soul.feature.living_heavenly_tribulation", "CL18 \u2014 Living Heavenly Tribulation", "Thunder damage, Prone"),
    ("tianxia.subpath.qi.black_sea_leviathan_womb.feature.abyssal_maw", "CL6 \u2014 Abyssal Maw", "Cold or Force damage"),
    ("tianxia.subpath.qi.venomous_poison_cultivator.feature.living_venom_dantian", "CL3 \u2014 Living Venom Dantian", "damage of the Strain"),
    ("tianxia.subpath.qi.heaven_splitting_conceptual_severance.feature.divide_heaven_and_earth", "CL14 \u2014 Divide Heaven and Earth", "it crosses but takes"),
]


def test_printed_costs_are_typed_on_the_record():
    for entry, heading in COST_CASES:
        printed = _printed_costs(_section(heading))
        assert printed, (entry, heading)
        amount, resource = printed[0]
        assert (resource, amount) in _typed_costs(_record(entry)), (entry, resource, amount)


def test_multi_part_costs_are_typed_on_the_record():
    for entry, heading in MULTI_COST_CASES:
        typed = _typed_costs(_record(entry))
        for amount, resource in _printed_costs(_section(heading)):
            assert (resource, amount) in typed, (entry, resource, amount)


def _printed_together_parts(section):
    """Every (resource slug, amount) on the Cost line, number words included ("one"),
    in the same order as _typed_costs."""
    parts = []
    for m in _TOGETHER_PART.finditer(_cost_line(section)):
        token = m.group(1)
        parts.append((_slug(m.group(2)), int(token) if token.isdigit() else _NUMBER_WORDS[token]))
    return parts


def test_and_joined_cost_parts_are_one_alternative():
    for entry, heading in TOGETHER_COST_CASES:
        printed = _printed_together_parts(_section(heading))
        assert len(printed) > 1, (entry, printed)
        alternatives = _record(entry).get("cost") or []
        assert len(alternatives) == 1, (entry, alternatives)
        paid = {(str(part.get("resource")).replace("-", "_"), part.get("amount"))
                for part in alternatives[0] if isinstance(part, dict)}
        assert set(printed) <= paid, (entry, printed, paid)


def test_printed_dice_are_typed_on_the_record():
    for entry, heading, fragment in DICE_CASES:
        printed = _printed_dice(_section(heading), fragment)
        assert printed in _effects(_record(entry)), (entry, printed)
