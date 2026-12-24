from __future__ import annotations


from non_aspect_authority import NonAspectAuthorityService
from path_method_authority import CANONICAL_PATH_IDS, compatibility_envelope, method_granted_path_ids


def test_path_authority_has_three_dormant_tracks_and_explicit_one_two_three_method_shapes(fresh_db):
    authority = NonAspectAuthorityService(fresh_db)
    state = authority.blank_state("pln1-level-zero")
    assert [row["path_id"] for row in state["paths"]] == list(CANONICAL_PATH_IDS)
    assert all(row["attainment"] == 0 and row["status"] == "DORMANT" for row in state["paths"])
    assert all(row["resource"]["active"] is False for row in state["paths"])

    methods = authority.method_catalog(initial_creation=True)["records"]
    grant_counts = {len(method_granted_path_ids(row)) for row in methods}
    assert {1, 2, 3} <= grant_counts
    for required in ([], list(CANONICAL_PATH_IDS[:1]), list(CANONICAL_PATH_IDS[:2]), list(CANONICAL_PATH_IDS)):
        envelope = compatibility_envelope(required, methods)
        assert envelope["all_path_ids"] == list(CANONICAL_PATH_IDS)
        assert envelope["required_advancing_path_ids"] == required
        assert envelope["level_zero_track_semantics"]["initial_attainment"] == 0
        assert envelope["level_zero_track_semantics"]["active_features"] is False
        assert envelope["level_zero_track_semantics"]["resource_progression"] is False
        assert all(method_id in envelope["method_granted_path_ids"] for method_id in envelope["compatible_method_ids"])
