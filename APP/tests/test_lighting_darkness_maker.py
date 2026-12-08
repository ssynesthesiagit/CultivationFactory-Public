"""darkness_maker answers from the area's typed visual.darkness field, not from talent ids (STRIPREST2DF3)."""
from types import SimpleNamespace

from combat.ext.lighting import darkness_maker


def _action(parameters):
    return SimpleNamespace(parameters=parameters)


def test_a_typed_darkness_area_makes_darkness():
    action = _action({"typed": {"zone_spec": {"visual": {"darkness": True}}}})

    assert darkness_maker(None, None, action) == {"creates_darkness": True}


def test_old_darkness_talent_ids_alone_make_no_darkness():
    action = _action({"talents": ["Pure Darkness", "Snagging Darkness", "Clinging Darkness"],
                      "source": "TAL_DARK_PURE_DARKNESS"})

    assert darkness_maker(None, None, action) is None
