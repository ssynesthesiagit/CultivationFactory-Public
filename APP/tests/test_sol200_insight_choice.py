"""An untyped printed prerequisite of a Cultivation Insight (a Path feature, a bond) is named, not assumed."""
from character_creation.insight_build_policy import unverified_prerequisites


def test_an_untyped_printed_prerequisite_is_reported():
    pressure = {"description": "**Prerequisite:** domain pressure, CL8+\n\nYour pressure grows in combat.",
                "prerequisites": [{"kind": "path", "operator": "requires", "target_id": "tianxia.path.spirit_awakening"}]}
    assert unverified_prerequisites(pressure, {"tianxia.path.spirit_awakening"}) == ["domain pressure"]
