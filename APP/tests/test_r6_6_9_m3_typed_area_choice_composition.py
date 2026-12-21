from __future__ import annotations

import json
from pathlib import Path

import pytest

from combat.choice_authority import validate_option_selection
from combat.gate2_runtime_models import CandidateKind, LegalCandidate

from tests.h1_support import FOE, duel

ROOT = Path(__file__).resolve().parents[1]


def _candidate(source: str, options: tuple[str, ...]) -> LegalCandidate:
    engine = duel([])
    actor = engine.state.actors[FOE]
    return engine._candidate(
        CandidateKind.ACTION,
        actor,
        source,
        source,
        target_ids=(),
        option_ids=options,
    )


# Deleted (sample-owned, A3): the area-candidate and scouring-blast tests used the built-in
# LING nocturne and AN scouring-blast actions, which the shared foe does not carry. Their
# engine-logic gaps are recorded in ENGINE_STEP_LIST.rows.md under PRACTICEMOVE14.


def test_unknown_multi_option_semantics_fail_closed_for_owner_composition() -> None:
    candidate = _candidate("action:test.unknown_multi_option", ("A", "B"))
    assert candidate.choice_authority_status == "GAP"
    assert candidate.choice_domains == ()
    assert "choice_authority_gap" in validate_option_selection(candidate, ("A",))


# Deleted (sample-owned, A3): the reaction-context test read the BAI policy and the
# spirit_intercession reaction; the shared foe has no reaction of that kind.


def test_ui_uses_exact_area_projection_and_typed_domains_without_client_radius_math() -> None:
    js = (ROOT / "static/app.js").read_text(encoding="utf-8")
    assert 'return {mode: "select_area", candidates: areaCandidates}' in js
    assert "candidate.area?.affected_cells" in js or "selectedAreaCandidate?.area?.affected_cells" in js
    assert "chooseCombatMapArea" in js
    assert "chooseCombatAreaTechnical" in js
    assert "Choose Area on Map" in js
    assert "combatRenderChoiceDomains" in js
    assert 'candidate.choice_authority_status === "GAP"' in js
    area_start = js.index("function renderCombatBoard")
    area_end = js.index("function combatSheetButton", area_start)
    area_body = js[area_start:area_end]
    for forbidden in ("Math.hypot", "radius_ft", "radius_cells *", "lineOfSight", "pathfind"):
        assert forbidden not in area_body


def test_choice_composition_schema_is_closed() -> None:
    schema = json.loads((ROOT / "schemas/TianxiaCombatChoiceComposition.v1.schema.json").read_text(encoding="utf-8"))
    assert schema["$id"] == "TianxiaCombatChoiceComposition.v1"
    assert schema["additionalProperties"] is False
    assert schema["properties"]["schema"]["const"] == "TianxiaCombatChoiceComposition.v1"
    assert schema["properties"]["selected_option_ids"]["uniqueItems"] is True


def test_m3_gap_report_explicitly_defers_absent_primary_spend_and_multitarget_domains() -> None:
    report_path = ROOT / "R6_6_9_M3_AUTHORITY_GAP_REPORT.md"
    if not report_path.is_file():
        pytest.skip("The retained M3 authority gap report is not included in this checkout")
    report = report_path.read_text(encoding="utf-8")
    assert "No current primary-action variable-spend domain" in report
    assert "No current composable multi-target domain" in report
    assert "does not infer" in report
