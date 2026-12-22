"""A printed CL prerequisite is an enforced gate on the action, never leftover reminder text."""
from combat.technique_interception import min_cl_ready
from tools.build_typed_mechanics_authority import build


def test_printed_cl_prerequisites_are_enforced_gates():
    mechanics = build()["mechanics"]
    for key in ("tianxia.talent.alchemy.choking_smoke_pellet_backdraft_fumes_volatile#backdraft_fumes",
                "tianxia.talent.sand.glass_burial_mirage_arts#sand_burrow_step"):
        assert mechanics[key]["min_cl"] == 5
        assert not mechanics[key]["riders"]
    assert min_cl_ready(None, {"min_cl": 5, "numbers": {"cl": 4}}) is False
    assert min_cl_ready(None, {"min_cl": 5, "numbers": {"cl": 5}}) is None
