"""OCF4 regressions: a Cultivation Insight is chosen at every printed level.

The level milestones are CL 4, CL 8, CL 12, CL 16 and CL 19, so the printed
number of level-selected Insights is one per listed CL at or below the
character's CL: CL4->1, CL8->2, CL12->3, CL16->4, CL19->5.

These tests drive the real ``creative_controller`` walk (the engine
``CharacterCreationExecutionService._run_dcc_linear_walk`` calls) over a
production-shaped frozen envelope, then the real response assembly, and finally
the real ledger -> portable-package projections.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

import pytest


def test_the_insights_tab_is_projected_from_the_ledger_occurrences() -> None:
    """The portable package's Insights tab was empty for every character.

    ``Insight_Execution_Coverage.json`` is written from
    ``command5_profile._feature_coverage_projection``, which returned an empty
    list for insights no matter what the character took, so a character who
    really had an Insight still showed no Insight coverage.
    """
    from factory_authoring.command5_profile import CharacterGMCommand5Profile

    ledger = {
        "features": [
            {"feature_id": "tianxia.path.qi_cultivation.feature.qi_sensing", "category": "path_feature",
             "source_packet_ids": ["packet.stage2.001.aa"]},
        ],
        "cultivation_insight_occurrences": [
            {"insight_id": "insight.alchemical-constitution", "name": "Alchemical Constitution",
             "gained_at_cl": 8, "source_packet_ids": ["packet.stage2.057.c5"]},
            {"insight_id": "insight.butcher-s-mercy", "name": "Butcher's Mercy",
             "gained_at_cl": 12, "source_packet_ids": []},
        ],
    }
    path_rows, subpath_rows, insight_rows, _companion = CharacterGMCommand5Profile._feature_coverage_projection(ledger)
    assert [row["feature_group_id"] for row in insight_rows] == [
        "insight.alchemical-constitution", "insight.butcher-s-mercy",
    ]
    assert [row["acquisition_cl"] for row in insight_rows] == [8, 12]
    assert [row["display_name"] for row in insight_rows] == ["Alchemical Constitution", "Butcher's Mercy"]
    assert all(row["coverage_status"] == "source_backed" for row in insight_rows)
    assert [row["feature_group_id"] for row in path_rows] == ["tianxia.path.qi_cultivation.feature.qi_sensing"]
    assert subpath_rows == []
    # A character with no Insights still projects no rows (no behaviour change).
    assert CharacterGMCommand5Profile._feature_coverage_projection({"features": []})[2] == []


def test_the_projected_insight_coverage_survives_the_sheet_projection() -> None:
    """The sheet reads ``Insight_Execution_Coverage.json``; the rows must read as text.

    ``CharacterSheetService`` drops any key its per-surface allow-list does not
    name, so a coverage row that carried only the coverage bookkeeping keys would
    reach the player as an empty object.  The ledger's own printed name and level
    must come through.
    """
    from character_sheet.service import CharacterSheetService
    from factory_authoring.command5_profile import CharacterGMCommand5Profile

    ledger = {
        "features": [],
        "insights": [
            {"insight_id": "insight.named-blade-listener", "name": "Named Blade Listener",
             "gained_at_cl": 8, "source_packet_ids": ["packet.stage2.059.cc"]},
        ],
    }
    _path, _subpath, insight_rows, _companion = CharacterGMCommand5Profile._feature_coverage_projection(ledger)
    projected = CharacterSheetService._complete_character_project_member(
        "insights",
        "Insight_Execution_Coverage.json",
        {"schema_version": "TianxiaFoundry.InsightExecutionCoverage.v1", "coverage": insight_rows,
         "source": "Character_Master_Ledger.json"},
    )
    assert [row["display_name"] for row in projected["coverage"]] == ["Named Blade Listener"]
    assert [row["acquisition_cl"] for row in projected["coverage"]] == [8]
    assert projected["coverage"][0]["source_packet_ids"] == ["packet.stage2.059.cc"]


INSIGHT_ID = "insight.crescent-projection-student"
INSIGHT_NAME = "Crescent Projection Student"


def _insight_typed_authority() -> dict:
    """A typed authority that holds exactly one Cultivation Insight.

    The printed benefit of taking an Insight is "its cultivation benefit", so an
    Insight with a typed combat effect must fight like any other owned record.
    The fixture is the smallest such record: one Action that deals 1d8 force
    damage, typed the way ``authority/Tianxia_Typed_Mechanics_Authority_R1.json``
    types one.
    """
    from tests.generic_reactions_support import _mechanic
    from factory_authoring.insight_sources import INSIGHT_KIND

    row = _mechanic(INSIGHT_ID, INSIGHT_NAME, "action", [
            {"type": "damage", "dice": {"count": 1, "sides": 8}, "damage_types": ["force"]},
        ])
    row.update(kind=INSIGHT_KIND, typing_status="reviewed_final", insight_selectable=True)
    return {"mechanics": {INSIGHT_ID: row}}


def _insight_sheet(*, record_ids: tuple[str, ...] = (), occurrences: tuple[str, ...] = ()) -> dict:
    """The real ``REACTOR_SHEET`` with the character-creation Insights it owns.

    ``record_ids`` is the owner sheet's Insight record list; ``occurrences`` is
    the per-level list, which is the only surface some sheets carry.
    """
    from tests.generic_reactions_support import REACTOR_SHEET

    block: dict = {}
    if record_ids:
        block["cultivation_insight_record_ids"] = list(record_ids)
    if occurrences:
        block["cultivation_insight_occurrences"] = [
            {"insight_id": insight_id, "gained_at_cl": 8} for insight_id in occurrences
        ]
    return {**REACTOR_SHEET, "aspects_and_talents": block}


def _bundle_sha256(bundle: dict) -> str:
    return hashlib.sha256(json.dumps(bundle, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def test_a_typed_insight_compiles_into_the_characters_fight_actions() -> None:
    """``compile_character`` must read the Insights the character owns.

    Printed rule: taking a Cultivation Insight gains "its cultivation benefit", so
    an Insight with a typed combat effect fights like any other owned record.
    The id list is built from every record the sheet says the character owns; the
    Insights were missing from it, so this compiles for real instead of asserting
    on the helper that reads the sheet.
    """
    from combat.factory_compiler import compile_character

    actor = "actor:factory.ocf4f1.insight"
    authority = _insight_typed_authority()
    control = compile_character(_insight_sheet(), actor_id=actor)
    assert INSIGHT_NAME not in {row["display_name"] for row in control["action_catalog"]}

    bundle = compile_character(_insight_sheet(record_ids=(INSIGHT_ID,)), actor_id=actor, typed_authority=authority)
    action = next((row for row in bundle["action_catalog"] if row["display_name"] == INSIGHT_NAME), None)
    assert action is not None, sorted(row["display_name"] for row in bundle["action_catalog"])
    assert action["source_definition_id"].endswith(f".{INSIGHT_ID}")
    assert action["owner_id"] == actor and action["resolution_kind"] == "TYPED"
    assert action["parameters"]["typed"]["effects"] == [
        {"type": "damage", "dice": {"count": 1, "sides": 8}, "damage_types": ["force"]},
    ]
    assert action["parameters"]["typed"]["source"] == INSIGHT_ID
    assert action["parameters"]["expected_damage"] == 4
    # The character really changed: the bundle is not the one it compiles to
    # without the Insight.
    assert _bundle_sha256(bundle) != _bundle_sha256(control)
    # A sheet that carries only the per-level occurrence list compiles the same.
    occurrences_only = compile_character(_insight_sheet(occurrences=(INSIGHT_ID,)), actor_id=actor, typed_authority=authority)
    assert _bundle_sha256(occurrences_only) == _bundle_sha256(bundle)


def _printed_prerequisite(text: str) -> str | None:
    """The prerequisite line of a printed Insight entry, in either printed form.

    Main entries print it on the bold Prerequisite line that also carries the
    Ability Bonus; the Additional entries print it on a plain Requires line.
    Returns the prerequisite only -- never any benefit prose.
    """
    match = re.search(r"\*\*Prerequisite:\*\*\s*(.+?)(?:\n|$)", text)
    if match:
        line = re.split(r"\s*·\s*\*\*Ability Bonus", match.group(1))[0]
    else:
        match = re.search(r"^Requires:\s*(.+?)(?:\n|$)", text, re.MULTILINE)
        if not match:
            return None
        line = match.group(1)
    return line.strip().rstrip(".").strip() or None


def _prerequisite_cl(prerequisite: str | None) -> int | None:
    """The minimum CL a prerequisite line prints, or None when it prints none."""
    match = re.search(r"\bCL\s*(\d+)", prerequisite or "")
    return int(match.group(1)) if match else None


# Alternate names for one aspect: the Bible's printed name and the typed
# catalog's name.  Both sides are mapped to the first form before comparison.
_ASPECT_NAME_ALIASES = (
    (r"\bharvesting and gathering\b", "harvest"),
    (r"\bdrunken master\b", "drunken"),
    (r"\bdrunken style\b", "drunken"),
    (r"\btwin weapons\b", "dual wielding"),
    (r"\bdemonic cultivation\b", "daemon"),
    (r"\bdaemonic cultivation\b", "daemon"),
    (r"\bdarkness\b", "dark"),
    (r"\baxes\b", "axe"),
    (r"\bsabers\b", "saber"),
    (r"\bdreams\b", "dream"),
    (r"\bmonkey style\b", "monkey"),
)


def _prerequisite_key(prerequisite: str | None) -> str | None:
    """A prerequisite line reduced to its content words, for comparison.

    The Bible's aspect rename is terminological, so it is normalised away on
    both sides: the printed ``Way of X`` and the typed ``X aspect`` (or
    ``X Aspect``) forms, plus the alternate aspect names above, compare
    equal.  The typed catalog also separates prerequisite clauses with commas
    where the Bible writes ``and``, so that separator is dropped with the
    punctuation.  What remains compared is prerequisite content and CL.
    """
    if prerequisite is None:
        return None
    key = re.sub(r"cl\s*(\d+)\+?", r"cl\1+", prerequisite.lower())
    key = re.sub(r"[^a-z0-9+]+", " ", key)
    key = re.sub(r"\bway of the\b", " ", key)
    key = re.sub(r"\bway of\b", " ", key)
    key = re.sub(r"\b(aspects?|aspects?)\b", " ", key)
    for pattern, replacement in _ASPECT_NAME_ALIASES:
        key = re.sub(pattern, replacement, key)
    key = re.sub(r"\band\b", " ", key)
    return re.sub(r"\s+", " ", key).strip()


# Substantive metadata disagreements recorded by COVMAP2I/COVMAP2IF1: the
# typed row and its pinned Bible entry differ in prerequisite content (1),
# after the aspect rename above is normalised away.  CL agrees on all 547 rows.  Re-measured after
# OLDDATATRAIN1 fix 4: legacy-* ids now resolve to their Additional appendix
# entries, and the typed prerequisite fallback reads the Bible printed line,
# so the 17 old prerequisite disagreements (open marker spellings in the
# replaced printed texts) no longer appear.
KNOWN_INSIGHT_METADATA_DISAGREEMENTS = frozenset({
    "insight.ancestral-bloodline-awakening",
})


def test_every_insight_row_matches_its_pinned_bible_metadata() -> None:
    """COVMAP2I: CL, prerequisite and selectable metadata, typed row vs Bible.

    One row per ``insight.*`` mechanic in the typed authority.  Both sides are
    read from data: the printed side is the pinned Bible entry resolved
    through ``non_aspect_authority.subpath_excerpts.resolve_bible`` and the typed
    side is the mechanic row itself (its prerequisite field when present,
    else the prerequisite line of its printed text in ``rules_text.json``,
    its ``min_cl`` field when present, and its ``insight_selectable`` flag).
    ``legacy-*`` ids are pre-unification duplicates: the Bible prints those
    entries under the canonical heading without the prefix, so an unresolved
    legacy id is resolved under that canonical key through the same helper.
    Printed selectable means the Bible prints an entry for the row.  A row
    is a disagreement when any of the three metadata values differs.

    The known substantive disagreements are pinned exactly below
    (COVMAP2IF1: 1 prerequisite-content row; CL agrees on every row).  The assertion compares the
    disagreement id set to that pin, so a new drift fails and fixing a
    pinned row fails until the pin is shrunk -- neither passes silently.
    Legacy-* ids resolve to their Additional appendix entries directly.
    """
    from combat.status_text import printed_rules
    from non_aspect_authority.subpath_excerpts import resolve_bible

    app = Path(__file__).resolve().parents[1]
    if not (app / "authority/bible/PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")
    mechanics = json.loads(
        (app / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8")
    )["mechanics"]
    rules_text = printed_rules()
    rows = []
    for insight_id in sorted(key for key in mechanics if key.startswith("insight.")):
        typed = mechanics[insight_id]
        printed_text = rules_text.get(insight_id, "")
        typed_prerequisite = typed.get("prerequisite") or _printed_prerequisite(printed_text)
        resolved = resolve_bible(insight_id, printed_text)
        printed_prerequisite = _printed_prerequisite(resolved[0]) if resolved else None
        rows.append((
            insight_id,
            _prerequisite_cl(printed_prerequisite),
            _prerequisite_cl(typed_prerequisite),
            _prerequisite_key(printed_prerequisite),
            _prerequisite_key(typed_prerequisite),
            resolved is not None,
            typed.get("insight_selectable") is True,
            typed.get("min_cl"),
        ))
    assert rows, "the typed authority carries no insight.* rows"
    disagreements = [
        row for row in rows
        if row[1] != row[2] or row[3] != row[4] or row[5] != row[6]
        or (row[7] is not None and row[7] != row[1])
    ]
    disagreement_ids = {row[0] for row in disagreements}
    assert disagreement_ids == KNOWN_INSIGHT_METADATA_DISAGREEMENTS, (
        f"new disagreements: {sorted(disagreement_ids - KNOWN_INSIGHT_METADATA_DISAGREEMENTS)}; "
        f"pinned rows now agreeing (shrink the pin): "
        f"{sorted(KNOWN_INSIGHT_METADATA_DISAGREEMENTS - disagreement_ids)}; "
        f"details: {disagreements}"
    )
