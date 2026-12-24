"""Which Paths may learn which Aspects, and Body Refining's external projection."""

import json
from pathlib import Path

from factory_authoring.path_access import blocked, can_learn

BODY, QI = "tianxia.path.body_refining", "tianxia.path.qi_cultivation"
MECHANICS = json.loads((Path(__file__).resolve().parents[1] / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]
ERUPTION = next(key for key, row in MECHANICS.items() if row["name"] == "Volcanic Eruption")


def test_every_printed_route_is_open():
    assert can_learn("tianxia.aspect.ash", [BODY]), "Ashen Body is a printed route"
    assert can_learn("tianxia.aspect.beauty", [BODY])  # Conditional: Body Refining, through Perfected Bearing
    assert can_learn("tianxia.aspect.ash", [QI]) and can_learn("tianxia.aspect.axes", [BODY])
    assert can_learn("tianxia.aspect.magma", [BODY])  # Conditional: through Volcanic Body


def test_body_refining_does_not_project_qi_without_an_exception():
    assert "projects Qi" in blocked(ERUPTION, [BODY])
    assert blocked(ERUPTION, [QI]) is None and blocked(ERUPTION, [BODY, QI]) is None
    assert blocked("TAL_AXES_HEWING_STRIKE", [BODY]) is None  # a weapon attack
