"""Refined Foundation Hit Point tiers come from Foundation data, not a one-off block.

Synthetic Foundations only: each case is a small made-up record with a base Hit
Point passive and an optional Refined progression line. The pinned registry is
swapped at the one seam every consumer reads
(verified_foundation_records), so the resolver, the table projection and
the compiler all run for real over the fixture. Nothing here reads the pinned
Bible, the generated authority or owner data.
"""
from copy import deepcopy

import pytest

from combat import table_foundation
from combat.factory_compiler import compile_character
from combat.foundation_hp import foundation_hp_increase
from non_sphere_authority import foundation_mechanics as fm
from stage2.formulas import evaluate_formula

ME = "actor:factory.h1"
PB = 3
BASE_HP = 50
COMPILE_PB = 4  # the plain 60-HP sheet fixes Proficiency Bonus 4.
_PATHS = {"BODY_REFINING": "tianxia.path.body_refining"}
_WORDS = {2: "twice", 3: "three times"}

# identity, base multiple of Proficiency Bonus, Refined multiple (None = no Refined tier)
_CASES = (
    ("synthetic_double", 1, 2),
    ("synthetic_triple", 2, 3),
    ("synthetic_plain", 1, None),
)


def _record(identity, base, refined):
    if base == 2:
        effect = "Your maximum hit points increases by twice your proficiency bonus."
    else:
        effect = "Your maximum hit points increases by your proficiency bonus."
    features = (
        f"#### Synthetic Hardening {identity}\n"
        "**Type:** Passive\n"
        "**Available At:** Awakened\n"
        f"**Effect:** {effect}\n"
    )
    resource = (
        "### Synthetic Pool\n"
        "| Rule | Value |\n"
        "| **Maximum** | 1 |\n"
        "| **Starting Amount** | 0 |\n"
    )
    progression = "" if refined is None else (
        "### Refined\n"
        f"Your hit points become {_WORDS[refined]} your proficiency bonus.\n"
    )
    return {
        "foundation_id": identity,
        "display_name": identity.replace("_", " ").title(),
        "summary": "Synthetic fixture for public tests.",
        "stage": "Awakened",
        "compatible_path_ids": ["BODY_REFINING"],
        "foundation_resource": "Synthetic Pool 0/1",
        "source": {"fixture": "synthetic"},
        "semantic_surfaces": {"features": features, "resource": resource, "progression": progression},
    }


def _install(monkeypatch):
    records = {identity: _record(identity, base, refined) for identity, base, refined in _CASES}
    monkeypatch.setattr(fm, "verified_foundation_records", lambda: records)
    return records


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


def _blank_sheet():
    """The plain 60-HP creation sheet with Proficiency Bonus 4 and no Foundation."""
    return {
        "identity": {"proficiency_bonus": COMPILE_PB, "cultivation_level": 10,
                     "path": "Qi Cultivation", "key_ability": "CON"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 14, "modifier": 2}
                          for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14},
            "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
            "technique_save_dc": 16, "technique_attack_bonus": 8,
        },
    }


@pytest.mark.parametrize("identity,_,refined", _CASES, ids=[case[0] for case in _CASES])
def test_refined_hp_tier_comes_from_foundation_data(monkeypatch, identity, _, refined):
    record = _install(monkeypatch)[identity]
    path, initial_stage, mechanics = _mechanics(record)
    # The data carries exactly this Foundation's Refined tier: no more, no fewer.
    assert mechanics["hp_maximum_by_stage"].get("Refined") == refined

    saved = _saved_increase(mechanics, PB)
    stages = [(initial_stage, BASE_HP + saved)]
    if refined is not None:
        stages += [("Refined", BASE_HP + refined * PB), ("Perfected", BASE_HP + refined * PB)]
    for stage, expected in stages:
        # Table projection applies the printed tier once; a base stage keeps
        # the saved initial increase unchanged.
        doc = _table_sheet(identity, stage, deepcopy(mechanics), path)
        table_foundation.project(doc)
        hp = doc["ability_scores_and_statistics"]["hit_points"]
        assert hp["maximum"] == expected, (identity, stage, hp)
        assert hp["table_foundation_delta"] == expected - BASE_HP, (identity, stage, hp)
        # Compiling an already-projected sheet must not credit the tier again.
        assert compile_character(doc, actor_id=ME)["actor_template"]["maximum_hp"] == expected, (identity, stage)

    # A creation sheet has no recorded table delta: the base stage keeps the
    # saved increase, a later stage replaces it with the printed multiple.
    saved_compile = _saved_increase(mechanics, COMPILE_PB)
    compile_stages = [(initial_stage, 60)]
    if refined is not None:
        compile_stages.append(("Refined", 60 + refined * COMPILE_PB - saved_compile))
    for stage, expected in compile_stages:
        doc = _blank_sheet()
        doc["foundation"] = {"foundation_id": identity, "stage": stage, "mechanics": deepcopy(mechanics)}
        assert compile_character(doc, actor_id=ME)["actor_template"]["maximum_hp"] == expected, (identity, stage)

    # Unstable grants no stable Hit Point increase at any tier.
    assert foundation_hp_increase(mechanics, "Unstable", PB) == 0
