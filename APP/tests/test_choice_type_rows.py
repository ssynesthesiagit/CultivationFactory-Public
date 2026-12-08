"""Printed choices that used to be one-off effect types now read as general effects.

Dragon's Breath (Bible, body refining CL6): "Choose Lightning or Thunder damage."  The general
damage declaration (combat/ext/damage_declaration.py) carries that choice; the old
`ryujin_choose_damage` marker had no live handler.

Hammer Rebuke (Bible, Blacksmith): a failed Strength save makes the attacker "take 1d8 + key mod
Bludgeoning/Fire, cannot make Opportunity Attacks, and loses 10 ft Speed until your next turn".
That is every printed consequence, not a choice among them: the old `hammer_rebuke_choice`
offered one and dropped the other two.

Public-safe: reads only the committed typed authority and the pinned Bible.
"""
from functools import lru_cache
import json
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
AUTHORITY = APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
BIBLE = APP / "authority" / "bible"


@lru_cache(maxsize=1)
def _mechanics():
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


def _bible(relative):
    return (BIBLE / relative).read_text(encoding="utf-8")


def _rows(value):
    """Every effect dict under an effect tree, at any depth."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _rows(child)
    elif isinstance(value, list):
        for child in value:
            yield from _rows(child)


def test_dragons_breath_damage_type_is_declared_once_for_the_printed_pair():
    bible = _bible("03_paths_and_subpaths/01_body_refining_subpaths.md")
    assert "Choose Lightning or Thunder damage." in bible

    effects = _mechanics()["tianxia.subpath.body.ryujin.feature.dragon_s_breath"]["effects"]
    declaration = effects[0]
    assert declaration["type"] == "declare_damage_type"
    assert set(declaration["damage_types"]) == {"lightning", "thunder"}
    assert not [row for row in _rows(effects) if row.get("type") == "ryujin_choose_damage"]
    # Every printed damage row names the same pair, so the declaration can never name a type the damage lacks.
    damages = [row for row in _rows(effects) if row.get("type") in ("damage", "half_damage")]
    assert damages
    for row in damages:
        assert set(row["damage_types"]) == set(declaration["damage_types"])


def test_hammer_rebuke_failed_save_applies_each_printed_consequence_once():
    bible = _bible("02_aspects_of_the_dao/10_blacksmith.md")
    assert "cannot make Opportunity Attacks" in bible
    assert "loses **10 ft Speed**" in bible

    save = _mechanics()["tianxia.talent.blacksmith.hammer_rebuke"]["effects"][0]
    assert save["type"] == "save"
    failed = save["on_fail"]
    assert [row["type"] for row in failed] == ["damage", "condition", "speed"]
    assert not [row for row in _rows(failed) if row.get("type") == "hammer_rebuke_choice"]
    # One row per printed consequence: none applied twice.
    assert [row["type"] for row in failed].count("damage") == 1
    assert failed[1]["condition"] == "no_opportunity_attacks"
    assert failed[2]["amount"] == -10
