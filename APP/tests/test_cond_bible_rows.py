"""CONDAPPLY1: the drafted condition and affliction rows carry their pinned-Bible values.

The expected save ability, dice and conditions are read from the Bible line itself;
nothing printed is typed into this file. The executor check runs the Abyssal Pressure
Seal row on a target that cannot pass its save and reads the condition back after a
table commit and reload.
"""
import json
import re
from pathlib import Path

import pytest

from tests.worker2_support import ALLY, FOE, candidate, fixture, reload, settle

APP = Path(__file__).resolve().parents[1]
AUTHORITY = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
BIBLE = APP / "authority/bible"
CONDITIONS = APP / "combat/rules/typed_conditions.json"

DRAFTED = [
    ("TAL_FATE_CURSE_WORD", "02_aspects_of_the_dao/24_fate.md", "Curse Word"),
    ("TAL_WATER_ABYSSAL_PRESSURE_SEAL", "02_aspects_of_the_dao/79_water.md", "Abyssal Pressure Seal"),
    ("tianxia.talent.disease.symptom_cascade", "02_aspects_of_the_dao/18_disease.md", "Symptom Cascade"),
    ("tianxia.talent.disease.weakening_sickness", "02_aspects_of_the_dao/18_disease.md", "Weakening Sickness"),
    ("tianxia.talent.music.rallying_song", "02_aspects_of_the_dao/48_music.md", "Rallying Song"),
]
ABILITIES = {
    "strength": "STR", "dexterity": "DEX", "constitution": "CON",
    "intelligence": "INT", "wisdom": "WIS", "charisma": "CHA",
    "str": "STR", "dex": "DEX", "con": "CON", "int": "INT", "wis": "WIS", "cha": "CHA",
}

_MECHANICS = None


def mechanics():
    global _MECHANICS
    if _MECHANICS is None:
        _MECHANICS = json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]
    return _MECHANICS


def bible_line(path, name):
    for line in (BIBLE / path).read_text(encoding="utf-8").splitlines():
        if name in line and line.lstrip().startswith("- **"):
            return line
    raise AssertionError(f"{name} is not printed as a bullet in {path}")


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        yield value
        for child in value:
            yield from walk(child)


def record_dice(effects):
    """Every die a record carries: a dice spec, or a CL-scaling row [min CL, max CL, count, sides]."""
    found = set()
    for node in walk(effects):
        if isinstance(node, dict) and isinstance(node.get("dice"), dict):
            spec = node["dice"]
            if isinstance(spec.get("count"), int) and isinstance(spec.get("sides"), int):
                found.add((spec["count"], spec["sides"]))
        elif (isinstance(node, list) and len(node) == 4 and all(isinstance(part, int) for part in node)
              and node[2] and node[3]):
            found.add((node[2], node[3]))
    return found


@pytest.mark.parametrize("talent_id,bible_path,name", DRAFTED)
def test_drafted_row_carries_its_bible_line(talent_id, bible_path, name):
    line = bible_line(bible_path, name)
    effects = mechanics()[talent_id]["effects"]

    printed_save = re.search(
        r"\b(Strength|Dexterity|Constitution|Intelligence|Wisdom|Charisma|Str|Dex|Con|Int|Wis|Cha) save",
        line, re.IGNORECASE)
    if printed_save:
        wanted = ABILITIES[printed_save.group(1).lower()]
        assert any(str(node.get("ability", "")).upper() == wanted
                   for node in walk(effects) if isinstance(node, dict) and node.get("type") == "save"), (talent_id, wanted)

    for count, sides in {(int(c), int(s)) for c, s in re.findall(r"(\d+)d(\d+)", line)}:
        assert (count, sides) in record_dice(effects), (talent_id, count, sides)

    vocabulary = set(json.loads(CONDITIONS.read_text(encoding="utf-8"))["conditions"])
    serialized = json.dumps(effects).lower()
    for word in re.findall(r"[A-Z][a-z]+", line):
        if word.lower() in vocabulary:
            assert word.lower() in serialized, (talent_id, word.lower())


def test_sonic_cage_restrains_without_a_repeat_save_and_deals_its_printed_damage():
    # 65_sound.md prints Restrained with no repeat save, and 3d8 Thunder at the start of each turn.
    line = bible_line("02_aspects_of_the_dao/65_sound.md", "Sonic Cage")
    effects = mechanics()["TAL_SOUND_SONIC_CAGE"]["effects"]

    restrained = [node for node in walk(effects) if isinstance(node, dict)
                  and node.get("type") == "condition" and node.get("condition") == "restrained"]
    assert restrained, "Sonic Cage does not restrain its target"
    assert not any("repeat_save" in node for node in restrained), "the Bible grants no repeat save against Sonic Cage"

    periodic = [node for node in walk(effects) if isinstance(node, dict)
                and node.get("type") == "periodic_damage_state"]
    assert periodic, "Sonic Cage does not carry its start-of-turn damage"
    assert all(node.get("requires_condition") == "restrained" for node in periodic), periodic

    printed = {(int(count), int(sides)) for count, sides in re.findall(r"(\d+)d(\d+)", line)}
    assert printed, "the Bible line prints no damage dice"
    damages = [damage for node in periodic for damage in node.get("damage", [])]
    assert damages, "the periodic damage state has no damage row"
    for damage in damages:
        dice = damage.get("dice", {})
        assert (dice.get("count"), dice.get("sides")) in printed, (dice, printed)
        assert "thunder" in [kind.lower() for kind in damage.get("damage_types", [])], damage


def test_rallying_song_choice_prompt_reaches_an_ally(tmp_path):
    # The row's choice is inert unless the action carries a target: choose_effects returns early on ctx.target is None.
    combat, table, mid = fixture(tmp_path, ["tianxia.talent.music.rallying_song"])
    cast = candidate(combat, mid, "Rallying Song", target=ALLY)
    prompts = settle(table, mid, cast.candidate_id)
    assert any(p["context"]["reaction_source_id"].startswith("choice:needle.effect_choices") for p in prompts), prompts


def test_abyssal_pressure_seal_restrains_on_a_failed_save(tmp_path):
    # A save DC of 100 makes the failure certain, so the printed failed-save branch runs.
    combat, table, mid = fixture(tmp_path, ["TAL_WATER_ABYSSAL_PRESSURE_SEAL"], dc=100)
    cast = candidate(combat, mid, "Abyssal Pressure Seal", target=FOE)
    settle(table, mid, cast.candidate_id)
    engine = reload(tmp_path, mid)
    conditions = {row.condition_id for row in engine.state.actors[FOE].conditions.values()}
    assert "condition:typed.restrained" in conditions
