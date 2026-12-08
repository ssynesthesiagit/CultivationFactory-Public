"""Spirit Awakening tradition costs and dice match the pinned Bible (PATHSPIRIT1).

For each feature below, the printed cost/dice are read back from the pinned
Bible file at runtime (only mechanic ids and Bible line locators are copied
here); the built typed authority record must carry the same cost parts or
dice in the fields the executor reads (``cost`` alternatives and effect
``dice``/``dice_by_cl``). A taken-on burden printed as a cost (Molt Debt,
Fate Tension) is carried as the matching gain of that pool, because those
pools start at 0 and the printed cost is taken on, not spent.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from combat.typed_numbers import authority_mechanics

BIBLE = Path(__file__).resolve().parents[1] / "authority/bible/03_paths_and_subpaths/03_spirit_awakening_traditions.md"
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


def test_commanding_voice_charges_no_mandate(bible_lines: list[str]) -> None:
    # The Bible prints only the Resonance cost; the Mandate gained on a failed
    # save is a gain, never a second payment the player chooses.
    record = authority_mechanics()[P + "sovereign_will.feature.commanding_voice"]
    assert all(resource != "mandate" for resource, _amount in _record_costs(record)), record.get("cost")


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


def test_taken_on_burdens_name_their_pool_resource_id() -> None:
    # PATHSPIRIT1F1: the gain rows for the taken-on Molt Debt / Fate Tension
    # costs must carry the pool's resource id explicitly, so the compiler and
    # executor gain that pool instead of falling back to a rider. The pool ids
    # are the named-pool ids the compiler builds for these subpaths.
    mechanics = authority_mechanics()
    expected = {
        P + "seraphic_molter.feature.molt_the_mortal_name": "resource:named.molt_debt",
        P + "fate_reader.feature.borrowed_ending": "resource:named.fate_tension",
    }
    for mechanic_id, resource_id in expected.items():
        gains = []
        stack = [mechanics[mechanic_id]]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if node.get("type") == "gain_resource":
                    gains.append(node)
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
        assert gains, f"{mechanic_id}: no gain_resource row"
        assert any(row.get("resource_id") == resource_id for row in gains), (
            f"{mechanic_id}: gain rows name {sorted(str(r.get('resource_id')) for r in gains)}, "
            f"expected {resource_id}")


def _use_named(engine, prefix: str):
    """Activate the first legal candidate whose display name starts with prefix."""
    from tests.thrum_grave_support import use

    names = [c.display_name for c in engine.legal_candidates() if c.display_name.startswith(prefix)]
    assert names, f"no legal {prefix!r} candidate; legal: {sorted(c.display_name for c in engine.legal_candidates())}"
    return use(engine, names[0])


def test_mourners_embrace_does_not_damage_the_vessel_user_on_the_table() -> None:
    # PATHSPIRIT1F2: Mourner's Embrace (Bible line 4025) is one option of a
    # hostile creature's failed Charisma save: that creature may accept
    # 8d10 + Wisdom modifier Psychic damage. The Vessel's manifest row only
    # describes the field and its offices, so manifesting it must not deal
    # that damage to its user.
    from tests.thrum_grave_support import ME, fight

    engine = fight([P + "grief_eater.feature.vessel_of_ten_thousand_sorrows"])
    me = engine.state.actors[ME]
    before = me.current_hp
    events = _use_named(engine, "Vessel of Ten Thousand Sorrows")
    assert me.current_hp == before
    assert not any(e.event_type == "DAMAGE_COMMITTED" and ME in (e.target_ids or ()) for e in events)


def test_earth_beats_once_failed_save_deals_twelve_d10_on_the_table() -> None:
    # PATHSPIRIT1F1: The Earth Beats Once is typed as its printed Constitution
    # save (Bible lines 5065-5075): a failed save takes 12d10 + Wisdom modifier
    # damage. Rig every d20 to 1 so the foe's save fails against the sheet DC.
    from tests.thrum_grave_support import FOE, ME, TG_ALL, fight, fixed_d20, mark_resonance

    engine = fight(TG_ALL)
    foe = engine.state.actors[FOE]
    foe.current_hp = 30
    mark_resonance(engine, FOE)
    fixed_d20(engine, 1)
    me = engine.state.actors[ME]
    resonance_before = me.resources["resource:core.resonance"]
    before = foe.current_hp
    events = _use_named(engine, "The Earth Beats Once")
    assert foe.current_hp < before
    assert me.resources["resource:core.resonance"] < resonance_before
    assert any(e.event_type == "DAMAGE_COMMITTED" and FOE in (e.target_ids or ()) for e in events)
