"""Which Paths may learn which Aspects, and how Body Refining uses them."""

import json
from pathlib import Path

from combat.body_variants import inward, inward_line
from factory_authoring.path_access import blocked, can_learn

BODY, QI = "tianxia.path.body_refining", "tianxia.path.qi_cultivation"
MECHANICS = json.loads((Path(__file__).resolve().parents[1] / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]
ERUPTION = next(key for key, row in MECHANICS.items() if row["name"] == "Volcanic Eruption")
LASH = next(key for key, row in MECHANICS.items() if row["name"] == "Wind Lash")
SPRING = next(key for key, row in MECHANICS.items() if row["name"] == "Spring After Calamity")
HEWING, INSIGHT = "TAL_AXES_HEWING_STRIKE", "insight.living-bellows-body"


def test_every_printed_route_is_open():
    assert can_learn("tianxia.aspect.ash", [BODY]), "Ashen Body is a printed route"
    assert can_learn("tianxia.aspect.beauty", [BODY])  # Conditional: Body Refining, through Perfected Bearing
    assert can_learn("tianxia.aspect.ash", [QI]) and can_learn("tianxia.aspect.axes", [BODY])
    assert can_learn("tianxia.aspect.magma", [BODY])  # Conditional: through Volcanic Body


def test_a_body_refiner_uses_every_technique_through_the_body():
    def able(paths, *insights):
        sheet = {"identity": {"path_ids": paths}, "aspects_and_talents": {"cultivation_insight_record_ids": list(insights)}}
        return inward([ERUPTION, LASH, HEWING, SPRING, *insights], MECHANICS, sheet)

    own = able([BODY])
    assert own[ERUPTION]["range"]["kind"] == "self" and own[ERUPTION]["area"]["exclude_self"], "a far area bursts around the user"
    assert not own[SPRING]["area"].get("exclude_self"), "a healing one is for the user too"
    assert own[LASH]["range"]["feet"] == 5 and inward_line(LASH, [BODY]) and not inward_line(LASH, [QI]), "a far technique is a touch"
    assert own[HEWING] == MECHANICS[HEWING], "a weapon attack stays as it is"
    assert able([QI])[ERUPTION] == able([BODY, QI])[ERUPTION] == MECHANICS[ERUPTION]
    assert able([BODY], INSIGHT)[LASH] == MECHANICS[LASH], "the Insight opens the outward form"
