"""Path, Tradition and Insight features: one test per shared rule, each in a small real fight."""
import types

import pytest

from combat import zones
from combat.typed_executor import mark_capacity
from tests.foundation_fight import *
from tests.test_powers_zb import kit

FURNACE = "tianxia.subpath.qi.cremation_cinder_heart.feature.cremation_furnace_core"
CHARGE = "tianxia.subpath.qi.iron_rain_cavalry_saber_cultivator.feature.break_the_infantry_line"
FOREVER = {"kind": "until_removed"}


def button(f, start):
    f.e.state.current_actor_id = ME
    ready(f.e)
    return next((c for c in f.e.legal_candidates() if c.display_name.startswith(start)), None)


def press(f, start, target=None):
    found = button(f, start)
    f.me_uses(found.display_name, target or next(iter(found.target_ids), None))


def give_mark(f, name, times=1):
    for _ in range(times):
        f._give(FOE, {"type": "mark", "mark": name, "applies_to": "target", "stacking": 9, "duration": FOREVER})


# A raised limit that is read wrong silently drops the oldest mark.
@pytest.mark.parametrize("base,insight,mark,limit", [
    ("EARTH_BASE_WEIGHT_SEEKING_CLOD", "insight.burden-mark-adept", "Burden Mark", 4),  # Proficiency Bonus 4
    ("INK_BASE_PRESS_MARK", "insight.master-calligrapher", "Ink Mark", 6),  # and key modifier 2
])
def test_an_insight_raises_a_mark_limit(base, insight, mark, limit):
    raised = {"Burden Mark": 1, "Ink Mark": 2}[mark]
    limits = [mark_capacity(types.SimpleNamespace(engine=f.e, actor=f.me), mark, f.e.state.actors[FOE]) for f in (Fight([base]), Fight([base, insight]))]
    assert limits == [limit, limit + raised]


# "At least three marks" must not pay for two.
@pytest.mark.parametrize("marks,paid", [(2, False), (3, True)])
def test_a_reward_that_counts_marks(marks, paid):
    f = Fight(["insight.debt-collector"], cp=0)
    give_mark(f, "Debt Imprint", marks)
    f.foe.current_hp = 1
    f.me_hits()
    assert (f.pool("cp") > 0) is paid


# A small placed thing gives its effects only while it stands.
def test_a_placed_thing_ends_when_it_is_destroyed():
    from combat.effect_cover import damage_section

    f = Fight(["tianxia.subpath.qi.hearthfire_cultivator.feature.kindled_hearth"], qi=9)
    press(f, "Kindled Hearth")
    zone, = zones.typed_zones(f.e)
    damage_section(f.e, zone, zone.center, 99, "test:attack", "SLASHING")
    assert not zones.typed_zones(f.e)


# "Twice per scene" and "PB times" are more than one use and not endless.
def test_a_response_with_several_uses():
    f = Fight(["insight.legacy-flesh-regenerator"], stamina=9, primary="Stamina")
    f.me.current_hp = 1
    for _ in range(6):
        f.e._system_start_turn()
    assert f.me.current_hp == 1 + 5 * 4  # Proficiency Bonus 4


# "When a Qi-powered feature deals damage": only what was paid for with Qi counts.
@pytest.mark.parametrize("qi_feature", [True, False])
def test_damage_that_was_paid_for_with_qi(qi_feature):
    f = Fight([FURNACE, CHARGE], qi=9, ash_charge=2, kit=kit("dao"))
    script(f.e, [19, 3, 3])
    press(f, "Break the Infantry Line", FOE) if qi_feature else f.me_hits()
    fire = [e for e in f.e.events if e.event_type == "DAMAGE_COMMITTED" and e.payload.get("damage_type") == "FIRE"]
    assert (f.pool("ash_charge"), len(fire)) == ((1, 2) if qi_feature else (2, 0))
