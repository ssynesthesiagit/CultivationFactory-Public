"""Every Foundation whose Bible entry prints a Refined Hit Point increase gets it.

The expected Refined multiples are read from the pinned Bible Entry text at
test time (never typed here): a Refined-stage fighter's maximum Hit Points
use the printed multiple of Proficiency Bonus, and a base-stage fighter keeps
exactly the increase the initial mechanics already applied.
"""
from copy import deepcopy
from pathlib import Path
import re

from combat import table_foundation
from combat.factory_compiler import compile_character
from combat.foundation_hp import foundation_hp_increase
from non_sphere_authority import foundation_mechanics as fm
from stage2.formulas import evaluate_formula
from tests.h1_support import ME, sheet

APP = Path(__file__).resolve().parents[1]
BIBLE = APP / "authority" / "bible" / "04_methods_and_foundations" / "02_foundations_rules_and_catalog.md"
_PATHS = {
    "BODY_REFINING": "tianxia.path.body_refining",
    "QI_CULTIVATION": "tianxia.path.qi_cultivation",
    "SPIRIT_AWAKENING": "tianxia.path.spirit_awakening",
}
_REFINED_HP_RE = re.compile(
    r"hit points?\b[^.]*?\bbecomes?\s+(twice|three times|two times|2\s*[×x]\s*|3\s*[×x]\s*)\s*(?:your\s+)?proficiency bonus",
    re.IGNORECASE,
)
_WORD_MULTIPLES = {"twice": 2, "two times": 2, "three times": 3}
PB = 3
BASE_HP = 50


def _normalize(name):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.casefold()).split())


def _bible_refined_multiples(records):
    """{foundation_id: printed Refined multiple} read from the pinned Bible."""
    by_name = {_normalize(record["display_name"]): identity for identity, record in records.items()}
    found = {}
    for section in re.split(r"(?m)^## ", BIBLE.read_text(encoding="utf-8"))[1:]:
        title = re.sub(r"^\d+\.\s*", "", section.splitlines()[0]).strip()
        multiples = set()
        for match in _REFINED_HP_RE.finditer(section):
            word = match.group(1).strip().casefold()
            multiples.add(_WORD_MULTIPLES.get(word) or int(word[0]))
        if not multiples:
            continue
        assert len(multiples) == 1, f"{title}: conflicting Refined Hit Point multiples {multiples}"
        identity = by_name.get(_normalize(title))
        assert identity is not None, f"Bible section {title!r} has a Refined Hit Point increase but no Foundation record"
        found[identity] = multiples.pop()
    return found


def _mechanics(record):
    path = _PATHS[record["compatible_path_ids"][0]]
    stage = record["stage"].split(" or ")[0]
    return path, stage, fm.resolve_initial_foundation_mechanics(record, [path], stage=stage)


def _saved_increase(mechanics, pb):
    """The increase creation already applied: the saved initial modifiers."""
    return sum(evaluate_formula(row["formula"]["root"], {"pb": pb}).value
               for row in mechanics["hp_maximum_modifiers"])


def _table_sheet(identity, stage, mechanics, path):
    return {
        "identity": {"cultivation_level": 10, "proficiency_bonus": PB, "path_ids": [path]},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 14} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "hit_points": {"maximum": BASE_HP, "build_state_current": BASE_HP},
        },
        "foundation": {"foundation_id": identity, "stage": stage, "table_acquired": True,
                       "mechanics": mechanics},
    }


def test_refined_hp_tiers_match_the_bible_at_table_and_compile():
    records = fm.verified_foundation_records()
    printed = _bible_refined_multiples(records)
    assert printed, "no Refined Hit Point increase found in the pinned Bible"

    # The data carries exactly the Bible's Refined tiers: no more, no fewer.
    for identity, record in records.items():
        _, _, mechanics = _mechanics(record)
        assert mechanics["hp_maximum_by_stage"].get("Refined") == printed.get(identity), identity

    compile_pb = 4  # tests.h1_support.sheet fixes Proficiency Bonus 4 on a 60-HP sheet.
    for identity, multiple in printed.items():
        record = records[identity]
        path, initial_stage, mechanics = _mechanics(record)
        saved = _saved_increase(mechanics, PB)

        # Table projection: Refined/Perfected use the printed multiple; the
        # base stage keeps the saved initial increase unchanged.
        for stage, expected in ((initial_stage, BASE_HP + saved),
                                ("Refined", BASE_HP + multiple * PB),
                                ("Perfected", BASE_HP + multiple * PB)):
            doc = _table_sheet(identity, stage, deepcopy(mechanics), path)
            table_foundation.project(doc)
            hp = doc["ability_scores_and_statistics"]["hit_points"]
            assert hp["maximum"] == expected, (identity, stage, hp)
            assert hp["table_foundation_delta"] == expected - BASE_HP, (identity, stage, hp)

        # Combat compile: the sealed bundle replaces the saved initial
        # contribution with the current stage's printed increase.
        saved_compile = _saved_increase(mechanics, compile_pb)
        for stage, expected in ((initial_stage, 60), ("Refined", 60 + multiple * compile_pb - saved_compile)):
            # tests.h1_support.sheet only writes doc["foundation"] when a
            # foundation_feature id is among its mids, so assign it directly:
            # passing it as sheet(..., foundation=...) with no mids silently
            # dropped the Foundation and compiled the plain 60-HP sheet.
            doc = sheet([])
            doc["foundation"] = {"foundation_id": identity, "stage": stage,
                                  "mechanics": deepcopy(mechanics)}
            assert doc["foundation"]["stage"] == stage, (identity, stage)
            bundle = compile_character(doc, actor_id=ME)
            assert bundle["actor_template"]["maximum_hp"] == expected, (identity, stage)


def test_table_projected_refined_sheet_compiles_without_double_counting():
    """A sheet table_foundation.project already credited with the Refined
    increase (maximum and table_foundation_delta) must not gain it again at
    compile: the compiler subtracts the contribution the sheet already
    carries, which for a reprojected table sheet is that recorded delta."""
    records = fm.verified_foundation_records()
    printed = _bible_refined_multiples(records)
    assert printed, "no Refined Hit Point increase found in the pinned Bible"
    for identity, multiple in printed.items():
        record = records[identity]
        path, initial_stage, mechanics = _mechanics(record)
        doc = sheet([])  # Proficiency Bonus 4, plain 60-HP maximum, no Foundation contribution yet.
        doc["identity"]["path_ids"] = [path]
        doc["ability_scores_and_statistics"]["hit_points"] = {"maximum": 60, "build_state_current": 60}
        doc["foundation"] = {"foundation_id": identity, "stage": "Refined", "table_acquired": True,
                             "mechanics": deepcopy(mechanics)}
        table_foundation.project(doc)
        hp = doc["ability_scores_and_statistics"]["hit_points"]
        assert hp["table_foundation_delta"] == multiple * 4, (identity, hp)
        assert hp["maximum"] == 60 + multiple * 4, (identity, hp)
        bundle = compile_character(doc, actor_id=ME)
        assert bundle["actor_template"]["maximum_hp"] == 60 + multiple * 4, (identity, initial_stage)


def test_compile_without_saved_initial_stage_adjusts_nothing():
    """Saved mechanics carrying tiers but no recorded initial stage: the sheet
    maximum cannot be split into a known initial contribution, so compile
    leaves it alone instead of adding the whole current-stage increase."""
    identity = "ancient_desolate_sacred_body_v0_2C"
    record = fm.verified_foundation_records()[identity]
    _, _, mechanics = _mechanics(record)
    mechanics = deepcopy(mechanics)
    del mechanics["initial_state"]
    doc = sheet([])
    doc["foundation"] = {"foundation_id": identity, "stage": "Refined", "mechanics": mechanics}
    bundle = compile_character(doc, actor_id=ME)
    assert bundle["actor_template"]["maximum_hp"] == 60, identity


def test_foundation_hp_increase_is_cumulative_and_stable_stages_only():
    records = fm.verified_foundation_records()
    for identity, record in records.items():
        _, initial_stage, mechanics = _mechanics(record)
        # Unstable grants no stable Hit Point increase at any tier.
        assert foundation_hp_increase(mechanics, "Unstable", PB) == 0, identity
        # Tier-less legacy mechanics adjust nothing at any stage.
        assert foundation_hp_increase({}, "Refined", PB) == 0, identity
        assert foundation_hp_increase(mechanics, initial_stage, PB) == _saved_increase(mechanics, PB), identity
