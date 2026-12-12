"""Proficiency Bonus is read from the pinned Bible, once, for every caller.

The expected numbers are parsed from the printed Bible tables inside this
test, never typed in, so a Bible change that the game does not follow (or a
game change that drifts from the Bible) fails here.
"""
from __future__ import annotations

import re

from combat.factory_compiler import compile_character
from combat.path_numbers import PATH, numbers_for_compile
from non_sphere_authority.subpath_excerpts import bible_section
from proficiency_bonus import proficiency_bonus

_BIBLE_REL = "01_cultivators_handbook/01_welcome_and_core_rules.md"
_BIBLE_HEADING = "Realms, Proficiency Bonus, and Ability Caps"
_ROW_RE = re.compile(r"\*{0,2}(\d+)(?:\s*[–-]\s*(\d+))?\*{0,2}")
_PB_RE = re.compile(r"\+(\d+)\s*(?:\(CL\s*(\d+)(?:\s*[–-]\s*(\d+))?\s*\))?")


def _printed_table() -> dict[int, int]:
    printed: dict[int, int] = {}
    for line in bible_section(_BIBLE_REL, _BIBLE_HEADING).text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        head = _ROW_RE.fullmatch(cells[0])
        if not head:
            continue
        lo = int(head.group(1))
        hi = int(head.group(2) or lo)
        tokens = [
            (int(pb), int(a) if a else None, int(b or a) if a else None)
            for pb, a, b in _PB_RE.findall(cells[2])
        ]
        annotated = [token for token in tokens if token[1] is not None]
        if annotated:
            for pb, sub_lo, sub_hi in annotated:
                for cl in range(sub_lo, sub_hi + 1):
                    printed[cl] = pb
        else:
            for cl in range(lo, hi + 1):
                printed[cl] = tokens[0][0]
    return printed


def test_proficiency_bonus_matches_the_printed_bible_table_for_cl_0_to_40() -> None:
    printed = _printed_table()
    assert set(printed) == set(range(41))
    for cl in range(41):
        assert proficiency_bonus(cl) == printed[cl], f"CL {cl}"


def test_path_numbers_give_a_cl0_profile_pb_zero() -> None:
    info = {
        "numbers": {},
        "owner_sheet": {
            "path_and_subpath": {
                "paths": [{"path_id": PATH, "effective_cl": 0, "key_ability": "INT"}],
            },
            "ability_scores_and_statistics": {
                "abilities": [{"ability": "INT", "score": 14}],
            },
        },
    }
    numbers = numbers_for_compile(info)
    assert numbers["pb"] == 0
    assert numbers["attack_bonus"] == 2
    assert numbers["save_dc"] == 10


ABILITIES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")

SHEET = {
    "identity": {"proficiency_bonus": 0, "cultivation_level": 0, "path": "Qi Cultivation", "key_ability": "STR"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": ability, "score": 10, "modifier": 0} for ability in ABILITIES],
        "primary_resource": {"name": "Qi", "maximum": 30},
        "armor_class": {"base_value": 10},
        "hit_points": {"maximum": 20},
        "speed": {"walking_ft": 30},
    },
    "equipment": [{"starting_kit": {"items": [
        {"item_id": "tianxia.mortal.weapon.fu", "name": "Fu", "quantity": 1},
    ]}}],
}


def test_cl0_sheet_keeps_pb_zero_in_weapon_to_hit_and_saves() -> None:
    bundle = compile_character(SHEET, actor_id="actor:test.pb0")
    template = bundle["actor_template"]
    assert template["proficiency_bonus"] == 0
    assert template["saving_throws"] == {ability: 0 for ability in ABILITIES}
    weapon = next(row for row in bundle["action_catalog"] if row["source_definition_id"].endswith("weapon.fu"))
    assert weapon["parameters"]["typed"]["numbers"]["attack_bonus"] == 0
