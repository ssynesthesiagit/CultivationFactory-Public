from __future__ import annotations


import pytest

from app.core import FoundryError
from non_aspect_authority import NonAspectAuthorityService


def test_method_planning_matrix_covers_all_102_with_simple_server_projected_routes(fresh_db):
    records = NonAspectAuthorityService(fresh_db).method_catalog(initial_creation=True)["records"]
    assert len(records) == 102
    assert {row["method_id"] for row in records} == {f"METHOD-{index:03d}" for index in range(1, 103)}
    assert all(row["method_planning"]["preference_allowed"] for row in records)
    assert all(row["method_planning"]["auto_allowed"] for row in records)
    assert all(row["method_planning"]["required_record"]["authority_type"] == "method_access" for row in records)
    assert all(row["method_planning"]["exact_selection_available"] for row in records)
    assert sum(row["method_planning"]["direct_initial_acquisition_available"] for row in records) == 2
    assert all(row["method_planning"]["source_reference"]["method_record_sha256"] for row in records)
    assert all(
        option["choice_id"].startswith("route-") and option["label"]
        for row in records for option in row["method_planning"]["owner_route_options"]
    )


def test_custom_method_route_requires_and_persists_owner_explanation(catalog_environment):
    service = NonAspectAuthorityService(catalog_environment["db"])
    method = next(row for row in service.method_catalog(initial_creation=True)["records"] if row["method_id"] == "METHOD-002")
    custom = next(row for row in method["method_planning"]["owner_route_options"] if row["typed_route"] == "CUSTOM_DOCUMENTED_ROUTE")
    with pytest.raises(FoundryError) as exc:
        service.resolve_initial_method_access("METHOD-002", route_choice=custom["choice_id"], owner_annotation=" ")
    assert exc.value.code == "CHARACTER_METHOD_CUSTOM_EXPLANATION_REQUIRED"
    plan = service.resolve_initial_method_access(
        "METHOD-002", route_choice=custom["choice_id"], owner_annotation="Taught by a wandering archivist.",
    )
    assert plan["route_type"] == "CUSTOM_DOCUMENTED_ROUTE"
    assert plan["owner_annotation"] == "Taught by a wandering archivist."
    assert plan["source_route_sha256"] == custom["source_route_sha256"]
