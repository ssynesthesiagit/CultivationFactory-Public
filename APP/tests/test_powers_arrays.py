"""Formation patterns on Set Array, Hooked Character and Shield Talisman: what each does in a fight."""
import pytest

from combat import zones
from tests.foundation_fight import Fight
from tests.h1_support import FOE, ME, mechanics, ready, script, use

T = "tianxia.talent."
HOOK = T + "ink.combat_strokes_mobility#hooked_character"
SHIELD = T + "talismans.common_formulae_each_talent_teaches_1_formula#shield_talisman"


def lay(label, cl=10):
    """A Set Array with this pattern, laid on the foe's square (the ally and I stand in it too)."""
    f = Fight([k for k in mechanics() if k.startswith("FORMATIONS_BASE_")], qi=20, cl=cl)
    assert not any(c.display_name.startswith("Combat Array") for c in f.e.legal_candidates())  # one button, not two
    f.me_uses(f"Set Array: {label} at {f.foe.position.x},{f.foe.position.y}")
    assert f.pool("qi") == 19
    return f


def turns(f, hp=1.0):
    for who in (f.ally, f.me, f.foe):
        who.current_hp = int(who.maximum_hp * hp)
    before = [who.current_hp for who in (f.foe, f.ally, f.me)]
    for who in (f.foe, f.ally, f.me, f.foe):  # a second start in the same turn does nothing more
        zones.on_turn_start(f.e, who)
    lost = [was - who.current_hp for was, who in zip(before, (f.foe, f.ally, f.me))]
    return lost, [who.temporary_hp for who in (f.ally, f.me, f.foe)]


@pytest.mark.parametrize("label, hp, expected, difficult", [
    ("Killing Line", 1.0, ([4, 0, 0], [0, 0, 0]), False),  # PB, enemies only
    ("Nourishing Cycle", 1.0, ([0, 0, 0], [0, 0, 0]), False),
    ("Nourishing Cycle", 0.5, ([0, 0, 0], [4, 4, 0]), False),  # PB temporary HP, Bloodied allies only
    ("Locking Gate", 1.0, ([0, 0, 0], [0, 0, 0]), True),
], ids=["killing", "nourishing-healthy", "nourishing-bloodied", "locking"])
def test_array_pattern(label, hp, expected, difficult):
    f = lay(label)
    assert turns(f, hp) == expected
    assert (bool(zones.difficult_cells(f.e, f.foe)), bool(zones.difficult_cells(f.e, f.ally))) == (difficult, False)


@pytest.mark.parametrize("width, dice, ac, moved_ft, qi", [
    (1, [15], 10, 15, 4),
    (2, [15, 1, 1, 1, 1, 1], 10, 15, 4),  # Large, save failed
    (2, [15, 1, 1, 1, 20, 20], 10, 0, 4),  # Large, save made
    (1, [2], 40, 0, 5),  # a miss offers nothing
], ids=["medium", "large-fails", "large-saves", "miss"])
def test_hooked_character(width, dice, ac, moved_ft, qi):
    f = Fight(["INK_BASE_INK_LASH", HOOK], qi=5)
    f.e.actor_footprints[FOE] = f.e._footprint(FOE).model_copy(update={"width_cells": width})
    f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 6})
    f.foe.armor_class, start = ac, f.foe.position.x
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, dice)
    use(f.e, "Ink Lash", FOE)
    assert ((start - f.foe.position.x) * 5, f.pool("qi")) == (moved_ft, qi)


@pytest.mark.parametrize("cl, over_ac, hurt", [(10, 2, 0), (10, 3, 10), (11, 3, 0), (11, 4, 10)])
def test_shield_talisman(cl, over_ac, hurt):
    f = Fight([SHIELD], cl=cl)
    hp = f.me.current_hp
    f.foe_hits(10, die=10, attack_bonus=f.me.armor_class - 10 + over_ac)
    assert hp - f.me.current_hp == hurt
