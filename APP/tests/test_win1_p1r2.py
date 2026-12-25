from __future__ import annotations


import pytest

from app.core import FoundryError
from non_aspect_authority import NonAspectAuthorityService


def test_custom_method_route_requires_and_persists_owner_explanation(catalog_environment):
    service = NonAspectAuthorityService(catalog_environment["db"])
    custom = next(row for row in service.method_owner_route_options() if row["typed_route"] == "CUSTOM_DOCUMENTED_ROUTE")
    with pytest.raises(FoundryError) as exc:
        service.resolve_initial_method_access("METHOD-002", route_choice=custom["choice_id"], owner_annotation=" ")
    assert exc.value.code == "CHARACTER_METHOD_CUSTOM_EXPLANATION_REQUIRED"
    plan = service.resolve_initial_method_access(
        "METHOD-002", route_choice=custom["choice_id"], owner_annotation="Taught by a wandering archivist.",
    )
    assert plan["route_type"] == "CUSTOM_DOCUMENTED_ROUTE"
    assert plan["owner_annotation"] == "Taught by a wandering archivist."
    assert plan["source_route_sha256"] == custom["source_route_sha256"]
