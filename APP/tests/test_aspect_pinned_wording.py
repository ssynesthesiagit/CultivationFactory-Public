"""Player wording from the pinned component and compatibility authorities."""
from pathlib import Path

import pytest

from app.core import FoundryError
from non_sphere_authority.service import NonSphereAuthorityService
from sphere_component_authority import build_sphere_automatic_component_authority


ROOT = Path(__file__).resolve().parents[1]


def test_component_error_names_aspect_without_changing_error_code():
    with pytest.raises(FoundryError) as caught:
        build_sphere_automatic_component_authority("tianxia.sphere.air", [None])

    assert caught.value.code == "SPHERE_AUTOMATIC_COMPONENT_INVALID"
    assert caught.value.message == "An Aspect automatic-component row is not an object."


def test_authenticated_compatibility_result_names_aspect():
    # Loading the real service also verifies the resolver's declared identity.
    service = NonSphereAuthorityService(root_dir=ROOT)
    path = "QI_CULTIVATION"

    def provenance(source_class):
        return {
            "affinity_sphere_ids": {
                "air": [{
                    "source_surface_class": source_class,
                    "polarity": "POSITIVE",
                    "scoring_eligibility": "ORDINARY_COMPATIBILITY",
                }]
            }
        }

    service.methods["synthetic-method"] = {"compatibility_traits": {
        "method_id": "synthetic-method",
        "granted_path_ids": [path],
        "affinity_sphere_ids": ["air"],
        "trait_provenance": provenance("METHOD_CANONICAL_SPHERE_INTERFACE"),
    }}
    service.foundations["synthetic-foundation"] = {}
    service.foundation_traits["synthetic-foundation"] = {
        "foundation_id": "synthetic-foundation",
        "compatible_path_ids": [path],
        "affinity_sphere_ids": ["air"],
        "trait_provenance": provenance("FOUNDATION_CANONICAL_SPHERE_INTERFACE"),
    }

    result = service.resolve_compatibility("synthetic-method", "synthetic-foundation", [path])
    assert result["state"] == "GM_REVIEW_REQUIRED"
    assert result["evidence"] == [
        "shared_affinities=air",
        "One shared Aspect is insufficient for a stronger result.",
    ]
