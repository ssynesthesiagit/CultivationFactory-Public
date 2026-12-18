"""Foundation typed rows carry their printed gate and CP cost (COVMAP2F).

Kept from main of this file in the SDCUT6RB2 merge: this branch deleted
the base descriptor-release tests that stood here, and main had since
appended this self-contained parametrized check. The base tests stay
deleted; this block remains.
"""
import json
from pathlib import Path
import re

import pytest


# COVMAP2F: one row per typed foundation mechanic. The pinned Bible entry is
# found through the builder's own resolver; the printed gate and CP cost are
# read from that entry, the typed side from the authority row. No printed
# wording is copied here: only ids (from the authority), stage words and
# amounts (parsed at run time) appear.
_APP = Path(__file__).resolve().parents[1]
_FOUNDATION_MECHANICS = json.loads(
    (_APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]
_FOUNDATION_IDS = sorted(key for key in _FOUNDATION_MECHANICS if key.startswith("foundation."))

# COVMAP2FF1 (review of COVMAP2F): five printed-vs-typed disagreements await an
# owner ruling, so their ids carry a strict xfail. The assertions still run:
# a failure is the expected xfail, and a pass (the row fixed without removing
# the mark) fails the run, forcing the mark off. Four gate rows: the Bible
# groups each entry under its Awakened heading while the typed stage (from the
# catalog's Available At, as in rules_text) is Common Expression. Glass Heart:
# the Bible entry prints no CP cost while the typed row charges 2 CP (the
# catalog's Cost). Remove a mark only with the ruling that settles its row.
_XFAIL_REASONS = {
    "foundation.dream_mirror_soul_anchor_v0_2B.mirror_root_reserve":
        "owner ruling pending: Bible Awakened group heading vs typed Common Expression for foundation.dream_mirror_soul_anchor_v0_2B.mirror_root_reserve",
    "foundation.iron_oath_skin_v0_2B.oath_skin_frame":
        "owner ruling pending: Bible Awakened group heading vs typed Common Expression for foundation.iron_oath_skin_v0_2B.oath_skin_frame",
    "foundation.karma_knot_root_v0_2B.karmic_root_reserve":
        "owner ruling pending: Bible Awakened group heading vs typed Common Expression for foundation.karma_knot_root_v0_2B.karmic_root_reserve",
    "foundation.star_sovereign_core_imprint_v0_2B.old_light_core_reserve":
        "owner ruling pending: Bible Awakened group heading vs typed Common Expression for foundation.star_sovereign_core_imprint_v0_2B.old_light_core_reserve",
    "foundation.glass_heart_meridian_v0_2A.perfected_glass_heart_refraction":
        "owner ruling pending: Bible entry prints no CP cost vs typed 2 CP for foundation.glass_heart_meridian_v0_2A.perfected_glass_heart_refraction",
}
_FOUNDATION_PARAMS = [
    pytest.param(mechanic_id, marks=pytest.mark.xfail(strict=True, reason=_XFAIL_REASONS[mechanic_id]))
    if mechanic_id in _XFAIL_REASONS else mechanic_id
    for mechanic_id in _FOUNDATION_IDS
]

_STAGE_WORDS = ("Latent", "Common Expression", "Awakened", "Integrated", "Intermediate", "Refined", "Perfected")
_STAGE_ALT = "(?:" + "|".join(re.escape(word) for word in _STAGE_WORDS) + ")"
_STAGE_ALIASES = {"Intermediate": "Integrated"}
_marker_cache = {}


def _printed_stage_markers(rel_path):
    """Line number -> gate printed by the last stage-marker bullet before it."""
    if rel_path not in _marker_cache:
        gates, current = {}, None
        for number, line in enumerate((_APP / "authority/bible" / rel_path).read_text(encoding="utf-8").splitlines(), 1):
            match = re.match(r"\s*-\s+\*\*([^*]+):\*\*\s*(.*)$", line)
            if match and match.group(2).strip() == "" and match.group(1).strip() in _STAGE_WORDS:
                current = _STAGE_ALIASES.get(match.group(1).strip(), match.group(1).strip())
            gates[number] = current
        _marker_cache[rel_path] = gates
    return _marker_cache[rel_path]


def _printed_gate(entry_text, provenance):
    flat = " ".join(entry_text.split())
    match = re.search(r"\*\*(.+?):\*\*\s*(.*)$", flat)
    name, rest = (match.group(1), match.group(2)) if match else ("", "")
    prefix = re.match(rf"({_STAGE_ALT})\s*(?::|—)\s+", name)
    if prefix:
        return _STAGE_ALIASES.get(prefix.group(1), prefix.group(1))
    label = re.match(rf"({_STAGE_ALT})\s*:", rest)
    if label:
        return _STAGE_ALIASES.get(label.group(1), label.group(1))
    only = re.search(rf"\b({_STAGE_ALT}) only\b", rest)
    if only:
        return _STAGE_ALIASES.get(only.group(1), only.group(1))
    rel_path = provenance["path"].removeprefix("authority/bible/")
    return _printed_stage_markers(rel_path)[provenance["line"]]


def _printed_cp(entry_text):
    # CP also appears as a gain or a cap; only a spend/cost sentence prices
    # the feature, so only those sentences carry its printed CP cost.
    amounts = []
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(entry_text.split())):
        if re.search(r"\b(spend|spends|spent|spending|cost|costs|pay|pays)\b", sentence, re.IGNORECASE):
            amounts += [int(value) for value in re.findall(r"(\d+)\s*CP\b", sentence)]
    return sorted(amounts)


def _typed_cp(row):
    amounts = []
    for alternative in row.get("cost") or []:
        for part in alternative if isinstance(alternative, list) else []:
            if not isinstance(part, dict):
                continue
            if part.get("resource") == "cp" and isinstance(part.get("amount"), int):
                amounts.append(part["amount"])
            elif part.get("resource") == "text":
                amounts += [int(value) for value in re.findall(r"(\d+)\s*CP\b", part.get("text") or "")]
    return sorted(amounts)


@pytest.mark.parametrize("mechanic_id", _FOUNDATION_PARAMS)
def test_foundation_rows_carry_their_printed_gate_and_cp_cost(mechanic_id):
    if not (_APP / "authority/bible/PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")
    from non_aspect_authority.subpath_excerpts import resolve_bible
    row = _FOUNDATION_MECHANICS[mechanic_id]
    resolved = resolve_bible(mechanic_id, f"#### {row.get('name', '')}\n")
    assert resolved is not None, mechanic_id
    entry_text, provenance = resolved
    printed_gate = _printed_gate(entry_text, provenance)
    assert printed_gate == row.get("stage"), (mechanic_id, printed_gate, row.get("stage"))
    assert _printed_cp(entry_text) == _typed_cp(row), (mechanic_id, _printed_cp(entry_text), _typed_cp(row))
