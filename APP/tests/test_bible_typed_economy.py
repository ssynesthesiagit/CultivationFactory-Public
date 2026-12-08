"""Typed activation.economy must equal the economy word printed on the row's own Bible block.

A row's own word is its stat line, the parenthetical on its name line, or the economy word of
the heading its block sits under. Body text never counts. A printed choice ("Action or Bonus
Action") allows every word in the set. Rows with no own word are outside this table.
"""

import json
import re
from pathlib import Path

import pytest

from tools.bible_spans import resolve_bible

APP = Path(__file__).resolve().parents[1]
AUTHORITY = APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
RULES_TEXT = APP / "authority" / "typed_mechanics" / "rules_text.json"

ECON = {"Action": "action", "Bonus Action": "bonus_action", "Reaction": "reaction",
        "No Action": "no_action", "Free Action": "free_action"}
WORD = re.compile(r"\b(Bonus Action|No Action|Free Action|Reaction|Action)\b")
LEAD_BOLD = re.compile(r"^\s*(?:[-*]\s+|\d+\.\s+)?\*\*(.*?)\*\*")
PAREN = re.compile(r"\(([^),]*)")
STAT_BOLD = re.compile(r"\*\*(.+?)\*\*")


def printed_words(span, name):
    """The printed economy words for one row, or None when the row prints none of its own."""
    lines = span.splitlines()
    anchor = next((i for i, line in enumerate(lines) if name and name in line), None)
    if anchor is None:
        return None
    line = lines[anchor]
    if line.lstrip().startswith("#"):
        paren = PAREN.search(re.sub(r"^\s*#+", "", line))
    else:
        bold = LEAD_BOLD.match(line)
        paren = PAREN.search(bold.group(1)) if bold else None
    if paren and WORD.findall(paren.group(1)):
        return WORD.findall(paren.group(1))
    head = next((i for i in range(anchor, -1, -1) if lines[i].startswith("#")), None)
    if head is None:
        return None
    following = [line for line in lines[head + 1:] if line.strip()]
    if not following or not following[0].lstrip().startswith("**"):
        return None
    bolds = STAT_BOLD.findall(following[0].split("|")[0])
    return WORD.findall(bolds[0]) if bolds and WORD.findall(bolds[0]) else None


# Rows whose printed own word the typed authority must match. Pins the 30 economy fixes and the 8 rows already agreeing.
TABLE = [
    "BLACKSMITH_BASE_QUENCH_THE_MARK",
    "DREAMS_BASE_DREAM_SEED",
    "DREAMS_BASE_DROWSY_THOUGHT",
    "HARVESTING_GATHERING_BASE_READ_THE_SIGN",
    "LIFE_BASE_LIFE_INITIATION",
    "PROTECTION_BASE_AEGIS",
    "PROTECTION_BASE_ARMORED_AEGIS",
    "PROTECTION_BASE_BARRIER_WARD",
    "PROTECTION_BASE_WARD",
    "TAL_DARK_PERSISTENT_DARKNESS",
    "TAL_DARK_PERSISTENT_MELD",
    "TAL_FORCE_CUSHION_THE_BLOW",
    "TAL_FORCE_REFUSE_THE_MOVEMENT",
    "TAL_ILLUSION_MISDIRECTION_RESPONSES",
    "TAL_LIGHTNING_COURT_OF_CHARGED_PATHS",
    "TAL_SHADOW_UNWILLING_CREATURE",
    "TAL_SHADOW_WILLING_CREATURE",
    "TAL_UNMAKING_UNBOUND_TRACE",
    "TAL_WAX_CLINGING_SEAL",
    "TAL_WAX_SEAL_WOUND",
    "TAL_WAX_WAXEN_SHELL",
    "tianxia.subpath.body.jujutsu.feature.redirect_force",
    "tianxia.subpath.body.sun_piercing_bow_body.feature.sky_pinning_arrow",
    "tianxia.subpath.body.thousand_fold_steel_body.feature.quench_the_impact",
    "tianxia.subpath.body.vermilion_gate_guardian_body.feature.guardian_at_the_gate",
    "tianxia.subpath.body.white_elephant_sovereign_body.feature.shelter_beneath_the_tusks",
    "tianxia.subpath.qi.banner_cultivator.feature.advancing_standard",
    "tianxia.subpath.qi.banner_cultivator.feature.imperial_standard_of_heaven",
    "tianxia.subpath.qi.banner_cultivator.feature.rally_the_line",
    "tianxia.subpath.qi.blood_moon_execution_saber_cultivator.feature.blood_moon_falls_on_the_condemned",
    "PUPPETRY_BASE_RAISE_THE_VESSEL",
    "TAL_BEASTMASTERY_MEAT_SHIELD",
    "TAL_DAEMONIC_CULTIVATION_DEVOUR_ESSENCE",
    "TAL_FENCING_COURT_OF_MEASURED_OPENINGS",
    "TAL_MAGMA_BLACKGLASS_RIVER",
    "TAL_MAGMA_LAVA_FLOW",
    "TAL_MONKEY_STYLE_COURT_OF_THE_LAUGHING_SAGE",
    "TAL_SAND_DEVOURING_DUNE_MOUTH",
]


@pytest.fixture(scope="module")
def authority():
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


@pytest.fixture(scope="module")
def rules_text():
    return json.loads(RULES_TEXT.read_text(encoding="utf-8"))


@pytest.mark.parametrize("key", TABLE)
def test_typed_economy_matches_printed_own_word(key, authority, rules_text):
    record = authority[key]
    resolved = resolve_bible(key, rules_text[key])
    assert resolved is not None, f"{key}: no Bible span"
    words = printed_words(resolved[0], record.get("name") or "")
    assert words is not None, f"{key}: no own printed economy word"
    allowed = {ECON[word] for word in words}
    typed = record["activation"]["economy"]
    assert typed in allowed, f"{key}: printed {words}, typed {typed}"
