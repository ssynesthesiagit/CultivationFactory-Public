"""PATHBODY1: Body Refining subpath features carry the costs and damage dice the
pinned Bible prints.

Every expected value below is read out of the Bible section for the feature at
test time (the printed ``**Cost:**`` line, or the printed dice on the named
Bible line); nothing about the expected amount is typed into this file.  The
typed authority record is built output, so this file also proves the reviewed
sources flow through the builder into the generated authority.
"""

import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
BIBLE = (APP / "authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md").read_text(encoding="utf-8")
MECHANICS = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]

_HEADING = re.compile(r"^#{2,4}\s")
_DICE = re.compile(r"`(\d+)d(\d+)`")


def _section(heading_fragment):
    lines = BIBLE.splitlines()
    start = next(i for i, ln in enumerate(lines) if heading_fragment in ln)
    end = start + 1
    while end < len(lines) and not _HEADING.match(lines[end]):
        end += 1
    return lines[start:end]


def _slug(phrase):
    """'Battle Hands' -> 'battle_hand', 'Devoured Essence' -> 'devoured_essence' (the typed cost resource)."""
    words = re.sub(r"[^a-z ]", "", phrase.lower()).split()
    if words and words[-1].endswith("s") and not words[-1].endswith(("ss", "us")):
        words[-1] = words[-1][:-1]
    return "_".join(words)


def _printed_cost(section):
    """(amount, resource slug) from the section's first printed **Cost:** line."""
    for ln in section:
        m = re.search(r"\*\*Cost:\*\*\s*(\d+)\s+([A-Z][A-Za-z ]+?)(?:\s+(?:and|or)\b|$)", ln)
        if m:
            return int(m.group(1)), _slug(m.group(2))
    raise AssertionError(f"no printed Cost line in section {section[0]!r}")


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
    # A record's printed price is typed where the engine charges it: the record's own cost for an
    # ability, or its named modifier's cost for a hit rider (a passive with a modifier builds no
    # action of its own, so a top-level price there would never be paid).
    rows = [(part.get("resource"), part.get("amount"))
            for alternative in record.get("cost") or []
            for part in alternative if isinstance(part, dict)]
    modifier = record.get("modifier") or {}
    rows += [(part.get("resource"), part.get("amount"))
             for alternative in modifier.get("cost") or []
             for part in alternative if isinstance(part, dict)]
    return set(rows)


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


ALL_CURRENT_CASES = [
    ("tianxia.subpath.body.returning_heaven_momentum_body.feature.heaven_returning_impact", "CL18 - Heaven-Returning Impact"),
    ("tianxia.subpath.body.heaven_thunder_drum_body.feature.world_shaking_cadence", "CL18 - World-Shaking Cadence"),
    ("tianxia.subpath.body.adamant_thunderbolt_body.feature.adamantine_descent", "CL18 - Adamantine Descent"),
]


def _walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def test_all_current_costs_use_the_spend_the_rest_form():
    """'all current X' is typed as the printed minimum in `cost` plus a spend_pool_scaled effect
    that spends whatever of the pool is left when the ability resolves (combat/ext/pool_spend.py).

    Heaven-Returning Impact's push direction is intentionally not asserted here: the Bible
    (:1854) pushes perpendicular to the line, and the forced-movement form has no such
    direction yet (see typed_executor.block_forced_movement), so the existing "away" row is
    kept without claiming it matches the printed direction."""
    for entry, heading in ALL_CURRENT_CASES:
        section = _section(heading)
        amount, resource = _printed_cost(section)
        record = _record(entry)
        assert (resource, amount) in _typed_costs(record), (entry, resource, amount)
        pool = next(m.group(1).strip(" *`") for ln in section for m in [re.search(r"all current (.+?)\s*$", ln)] if m)
        pool_slug = _slug(pool)
        scaled = [row for row in _walk(record.get("effects")) if row.get("type") == "spend_pool_scaled"]
        assert scaled and all(row.get("resource_id", "").endswith("." + pool_slug) for row in scaled), (entry, pool_slug)
        counted = {row.get("counted_cost") for row in scaled}
        typed_amounts = {amt for res, amt in _typed_costs(record) if res == pool_slug}
        assert counted == typed_amounts, (entry, counted, typed_amounts)


def test_thousand_link_reach_bonus_is_the_printed_feet():
    entry = "tianxia.subpath.body.heaven_binding_chain_body.feature.thousand_link_meridian_network"
    section = _section("CL14 - Thousand-Link Meridian Network")
    printed = next(int(m.group(1)) for ln in section for m in [re.search(r"increases by another (\d+) feet", ln)] if m)
    rows = [row for row in _walk(_record(entry).get("effects"))
            if row.get("type") == "path_passive" and row.get("kind") == "reach_bonus"]
    assert rows and all(row.get("feet") == printed for row in rows), (entry, printed, rows)
