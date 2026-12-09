"""Path feature statistics: base AC calculations, always-on bonuses, and the cost/dice typed from the pinned Bible for Spirit Awakening traditions."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.core import FoundryError, sha256_json
from combat.typed_numbers import authority_mechanics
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


# ---------------------------------------------------------------- Spirit Awakening tradition costs and dice (PATHSPIRIT1)
# The printed cost/dice are read back from the pinned Bible at runtime (only
# mechanic ids and Bible line locators are copied here); the built typed
# authority record must carry the same cost parts or dice in the fields the
# executor reads (``cost`` alternatives and effect ``dice``/``dice_by_cl``). A
# taken-on burden printed as a cost (Molt Debt, Fate Tension) is carried as the
# matching gain of that pool, because those pools start at 0 and the printed
# cost is taken on, not spent.
BIBLE = ROOT / "authority/bible/03_paths_and_subpaths/03_spirit_awakening_traditions.md"
P = "tianxia.tradition.spirit."

# mechanic id -> Bible lines whose printed cost the typed record must carry
COST_LINES = {
    P + "sovereign_will.feature.break_their_will": [228],
    P + "ancestral_channeler.feature.council_of_the_remembered": [622],
    P + "ancestral_channeler.feature.possession_by_the_past": [640],
    P + "miko.feature.kami_s_messenger": [906],
    P + "mudang.feature.gut_of_revealed_guests": [1104],
    P + "inner_soul_gate_ascetic.feature.root_soul_gate": [1267],
    P + "inner_soul_gate_ascetic.feature.sacral_soul_gate": [1300],
    P + "inner_soul_gate_ascetic.feature.solar_soul_gate": [1332],
    P + "inner_soul_gate_ascetic.feature.heart_soul_gate": [1358],
    P + "inner_soul_gate_ascetic.feature.crown_soul_gate": [1399],
    P + "dream_eater.feature.stolen_dreams": [1760],
    P + "dream_eater.feature.dream_eater_ascension": [1837],
    P + "soul_warden_necromancer.feature.speak_with_the_dead": [1945],
    P + "seraphic_molter.feature.molt_the_mortal_name": [2902],
    P + "fate_reader.feature.borrowed_ending": [3089],
    P + "grief_eater.feature.shared_burden": [3929],
    P + "mushroom_dreamwalker.feature.under_root_memory": [4392],
    P + "equal_measure_scripture.feature.the_scales_do_not_tremble": [6650],
    P + "last_inch_palm.feature.inside_every_guard": [7201],
    P + "sovereign_will.feature.commanding_voice": [196],
}

# mechanic id -> Bible lines whose printed dice the typed record must carry
DICE_LINES = {
    P + "sovereign_will.feature.retainer_of_the_empty_throne": [308],
    P + "sovereign_will.feature.hegemon_s_domain": [331],
    P + "ancestral_channeler.feature.ancestral_legion": [712],
    P + "ancestral_channeler.feature.ancestral_ascension": [745, 747],
    P + "miko.feature.minor_kami_favor": [827],
    P + "mudang.feature.greater_spirit_possession": [1173],
    P + "mudang.feature.grand_mudang_procession": [1207, 1211],
    P + "inner_soul_gate_ascetic.feature.solar_soul_gate": [1338],
    P + "yokai_channeler.feature.yokai_s_bargain": [1564],
    P + "yokai_channeler.feature.true_yokai_form": [1589],
    P + "yokai_channeler.feature.yokai_lord": [1642],
    P + "dream_eater.feature.sleeping_curse": [1809],
    P + "soul_warden_necromancer.feature.raise_specter": [2038, 2040],
    P + "soul_warden_necromancer.feature.lord_of_the_dead": [2111, 2139],
    P + "halo_eater.feature.stolen_benediction": [2242],
    P + "seraphic_molter.feature.molt_the_mortal_name": [2929],
    P + "fate_reader.feature.nudge_consequence": [3057],
    P + "candlemaker.feature.thousand_year_lantern": [3359],
    P + "grief_eater.feature.vessel_of_ten_thousand_sorrows": [4025],
    P + "mirror_speaker.feature.borrowed_reflection": [4184],
    P + "thrum_of_the_grave.feature.burial_drum": [4998],
    P + "thrum_of_the_grave.feature.call_the_unquiet": [5034, 5044, 5050],
    P + "thrum_of_the_grave.feature.the_earth_beats_once": [5067, 5081],
    P + "well_of_hours.feature.hourglass_mark": [5289, 5293],
    P + "well_of_hours.feature.refuse_the_moment": [5360],
    P + "black_current_walker.feature.procession_of_the_black_river": [5620],
    P + "unwritten_footprint.feature.step_no_record_keeps": [5702, 5704],
    P + "unwritten_footprint.feature.concept_of_the_missing_footstep": [5835],
    P + "echo_step_disciple.feature.echo_counter": [5908],
    P + "echo_step_disciple.feature.three_step_soul_execution": [5934, 5938],
    P + "echo_step_disciple.feature.hundred_echoes_kill_one_moment": [6008, 6020],
    P + "compass_breaking_hand.feature.three_bearing_footwork": [6334],
    P + "compass_breaking_hand.feature.break_the_four_directions": [6401],
    P + "compass_breaking_hand.feature.heaven_has_no_fixed_north": [6490],
    P + "equal_measure_scripture.feature.receive_and_return": [6554],
    P + "equal_measure_scripture.feature.exact_counterweight": [6582],
    P + "equal_measure_scripture.feature.threefold_recompense": [6625],
    P + "equal_measure_scripture.feature.court_of_equal_heaven": [6721],
    P + "plain_truth_fist.feature.word_and_hand": [6809, 6812],
    P + "plain_truth_fist.feature.unspoken_intention_made_visible": [6867],
    P + "plain_truth_fist.feature.deed_follows_word": [6899],
    P + "last_inch_palm.feature.world_of_one_handspan": [7238, 7258],
}


@pytest.fixture(scope="module")
def bible_lines() -> list[str]:
    if not BIBLE.is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")
    return BIBLE.read_text(encoding="utf-8").splitlines()


def _normalise_resource(name: str) -> str:
    # Typed resources use underscores ("dream_morsel"); printed names use spaces
    # ("Dream Morsel"). Normalise underscores to spaces first, or the slug
    # comparison drops the separator and the two forms never match.
    slug = re.sub(r"[^a-z ]", "", name.lower().replace("_", " ")).strip().replace(" ", "_")
    if slug.endswith("s") and not slug.endswith("ss"):
        slug = slug[:-1]
    return slug


def _printed_costs(lines: list[str], line_numbers: list[int]) -> list[tuple[str, int]]:
    found = []
    for number in line_numbers:
        text = lines[number - 1]
        assert "Cost:" in text, f"Bible line {number} is not a cost line: {text}"
        clause = text.split("Cost:", 1)[1].strip().strip("*").strip()
        for segment in re.split(r"\s+or\s+|\s+and\s+", clause):
            match = re.match(r"(?:up to\s+)?(\d+)\s+([A-Za-z][A-Za-z ]*?)\.?$", segment.strip())
            assert match, f"cannot read printed cost {segment!r} on Bible line {number}"
            found.append((_normalise_resource(match.group(2)), int(match.group(1))))
    return found


def _record_costs(record: dict) -> list[tuple[str, int]]:
    parts = []
    for alternative in record.get("cost") or []:
        for part in alternative or []:
            if isinstance(part, dict) and part.get("amount") is not None:
                parts.append((_normalise_resource(str(part.get("resource") or "")), int(part["amount"])))
    return parts


def _record_gains(record: dict) -> list[tuple[str, int]]:
    """(resource slug, amount) for gain_resource rows naming the pool in their evidence."""
    gains = []
    stack = [record]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get("type") == "gain_resource":
                evidence = str(node.get("evidence") or "").lower()
                for slug in ("molt_debt", "fate_tension"):
                    if slug.replace("_", " ") in evidence:
                        gains.append((slug, int(node.get("flat") or 0)))
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return gains


def _record_dice(record: dict) -> set[tuple[int, int]]:
    found = set()
    stack = [record]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            dice = node.get("dice")
            if isinstance(dice, dict) and dice.get("count") is not None and dice.get("sides"):
                found.add((int(dice["count"]), int(dice["sides"])))
            for band in node.get("dice_by_cl") or []:
                if isinstance(band, (list, tuple)) and len(band) == 4:
                    found.add((int(band[2]), int(band[3])))
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return found


def test_spirit_tradition_costs_match_bible(bible_lines: list[str]) -> None:
    mechanics = authority_mechanics()
    for mechanic_id, line_numbers in COST_LINES.items():
        record = mechanics[mechanic_id]
        carried = _record_costs(record) + _record_gains(record)
        for resource, amount in _printed_costs(bible_lines, line_numbers):
            assert (resource, amount) in carried, (
                f"{mechanic_id}: printed cost {amount} {resource} not carried "
                f"(record costs {record.get('cost')}, gains {_record_gains(record)})")


def test_spirit_tradition_dice_match_bible(bible_lines: list[str]) -> None:
    mechanics = authority_mechanics()
    for mechanic_id, line_numbers in DICE_LINES.items():
        record = mechanics[mechanic_id]
        carried = _record_dice(record)
        for number in line_numbers:
            for count, sides in re.findall(r"(\d+)d(\d+)", bible_lines[number - 1]):
                assert (int(count), int(sides)) in carried, (
                    f"{mechanic_id}: printed dice {count}d{sides} on Bible line {number} "
                    f"not carried (record dice {sorted(carried)})")

