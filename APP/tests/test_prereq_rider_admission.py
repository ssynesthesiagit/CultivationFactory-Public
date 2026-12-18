"""Prerequisite headers may leave riders only with both admission gates."""
from copy import deepcopy

from combat.technique_interception import min_cl_ready
from tools.build_typed_mechanics_authority import build, promote_enforced_cl_prerequisites


def test_cl_header_requires_catalog_and_action_admission():
    row = {"activation": {"economy": "action"}, "effects": [{"type": "damage"}],
           "riders": ["Prerequisite: CL 5+"], "coverage": "CORE_WITH_RIDERS"}
    talent = {"canonical_talent_id": "example", "minimum_cl": 5,
              "creator_selectability_can_be_evaluated_safely": True,
              "typed_prerequisites": [{"predicate_id": "cl", "kind": "minimum_cl", "value": 5}],
              "prerequisite_clauses": [{"raw_text": "Prerequisite: CL 5+", "scope": "acquisition",
                                        "resolution_status": "resolved",
                                        "alternatives": [{"predicate_ids": ["cl"]}]}]}
    text = {"example": "### Example\nPrerequisite: CL 5+\nAction Type: Action"}
    mechanics = {"example": deepcopy(row)}
    promote_enforced_cl_prerequisites(mechanics, text, [talent])
    result = mechanics["example"]
    assert result["riders"] == []
    assert result["min_cl"] == 5
    assert result["coverage"] == "FULL"
    assert min_cl_ready(None, {"min_cl": 5, "numbers": {"cl": 4}}) is False
    assert min_cl_ready(None, {"min_cl": 5, "numbers": {"cl": 5}}) is None

    # Unknown, compound, mismatched and passive gates must never disappear.
    cases = [
        (row, [], text),
        (row, [{**talent, "minimum_cl": 1}], text),
        (row, [{**talent, "typed_prerequisites": []}], text),
        (row, [{**talent, "prerequisite_clauses": [{"raw_text": "Prerequisite: CL 5+, Other", "resolution_status": "resolved"}]}], text),
        (row, [talent], {"example": "Prerequisite: CL 7+"}),
        ({**row, "activation": {"economy": "passive"}}, [talent], text),
        ({**row, "modifier": {"effects": []}}, [talent], text),
        ({**row, "typing_status": "reviewed_final"}, [talent], text),
    ]
    for original, catalog, source in cases:
        mechanics = {"example": deepcopy(original)}
        promote_enforced_cl_prerequisites(mechanics, source, catalog)
        assert mechanics["example"] == original


def test_authority_build_promotes_only_enforced_headers():
    mechanics = build(include_general_riders=False)["mechanics"]
    reviewed = mechanics["tianxia.talent.alchemy.choking_smoke_pellet_backdraft_fumes_volatile#backdraft_fumes"]
    assert reviewed["min_cl"] == 5
    assert reviewed["coverage"] == "FULL"
    assert not reviewed["riders"]

    # ENGPUSH308: Sand Burrow Step's printed "Prerequisite: CL 5+" rides the
    # same enforced min_cl seam; its standing-on-sand requirement and its
    # sealed-barrier/planar limits have no existing form and stay riders.
    burrow = mechanics["tianxia.talent.sand.glass_burial_mirage_arts#sand_burrow_step"]
    assert burrow["min_cl"] == 5
    assert burrow["riders"] == [
        "Requirement: You are standing on Sand Terrain or loose earth",
        "You cannot pass through sealed Barriers, cross planar boundaries, or enter a space too small for your body.",
    ]

    promoted = mechanics["TAL_BRUTE_LIVING_BATTERING_RAM"]
    assert promoted["min_cl"] == 5
    assert "Prerequisite: CL 5+" not in promoted["riders"]

    passive = mechanics["ALCHEMY_BASE_PILL_FORGING"]
    assert "Prerequisite: CL 10+." in passive["riders"]
    assert not passive.get("min_cl")
