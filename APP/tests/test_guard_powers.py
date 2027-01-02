"""Powers that answer an attack, a hit or an ally in danger: one table per shape, a row per ability (small fights, CL 10, PB 4, key modifier 2)."""
import pytest

from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME

P = "tianxia.talent."
YIN = P + "yin.preserving_yin_reaction_when_willing_ally_within_30_ft_drops_to_0_hp_2_cp_1_sr_per_ally"


def fight(ability, mark=None, **pools):
    f = Fight([ability], **pools)
    if mark:
        f._give(FOE, {"type": "mark", "mark": mark, "applies_to": "target"})
    return f


# ability, pools, foe's mark, who is hit, damage, least and most hp lost
REDUCTIONS = [
    (P + "water.living_current_water_pressure#water_shield", {"qi": 5}, None, ME, 40, 6, 34),
    (P + "water.living_current_water_pressure#water_shield", {"qi": 5}, None, ALLY, 40, 6, 34),
    ("TAL_YIN_SPENDING_A_WANING_MARK#diminish_force", {}, "Waning Mark", ME, 24, 4, 19),
]


@pytest.mark.parametrize("ability,pools,mark,who,damage,least,most", REDUCTIONS)
def test_paid_reduction(ability, pools, mark, who, damage, least, most):
    f = fight(ability, mark, **pools)
    hurt = f.e.state.actors[who]
    f.foe_hits(damage, who=who)
    assert least <= hurt.maximum_hp - hurt.current_hp <= most


def test_ask_me_does_not_spend_a_waning_mark_without_consent():
    ability = "TAL_YIN_SPENDING_A_WANING_MARK#diminish_force"
    f = fight(ability, "Waning Mark")
    f.e.typed_ask_reactors = {ME}
    for row in f.e.typed_reaction_rows[ME]:
        if row["feature_id"] == ability:
            row["ask"] = True
    f.foe_hits(24, who=ME)
    hurt = f.e.state.actors[ME]
    assert hurt.maximum_hp - hurt.current_hp == 24


# ability, pools, who is nearly down, their hp, damage, hp after, then a second hit and the hp it takes
KEPT_UP = [
    (P + "wax.sovereign_tracking_shelter_procession_rites#funeral_candle_shelter", {"cp": 10}, ALLY, 5, 24, 1, None),
    (YIN, {"cp": 10}, ALLY, 20, 30, 1, None),
    (YIN, {"cp": 10}, ALLY, 5, 24, 1, (10, 1)),  # the second hit is 4 less (PB), so 6 damage downs a 1 hp ally
    (P + "shield.sovereign_bastion_techniques#shield_soul_never_falls", {}, ME, 10, 40, 1, None),
]


@pytest.mark.parametrize("ability,pools,who,hp,damage,left,second", KEPT_UP)
def test_kept_at_one(ability, pools, who, hp, damage, left, second):
    f = fight(ability, **pools)
    # Receive Overextension (the Aspect's base) would otherwise take the one Reaction on the same hit.
    rows = f.e.typed_reaction_rows[ME]
    rows[:] = [r for r in rows if r.get("name") != "Receive Overextension"]
    hurt = f.e.state.actors[who]
    hurt.current_hp = hp
    f.foe_hits(damage, who=who)
    assert hurt.current_hp == left
    if "shield_soul" in ability:
        assert hurt.temporary_hp == 25


def test_later_hits_are_reduced():
    f = fight(YIN, cp=10)
    rows = f.e.typed_reaction_rows[ME]
    rows[:] = [r for r in rows if r.get("name") == "Preserving Yin"]
    f.ally.current_hp = 5
    f.foe_hits(24, who=ALLY)
    f.ally.current_hp = 40
    f.foe_hits(10, who=ALLY)
    assert f.ally.current_hp == 34


def test_spending_a_mark_holds_a_defense():
    ability = P + "blacksmith.quench_in_breath_quench"
    f = fight(ability)
    f._give(FOE, {"type": "mark", "mark": "Forge Mark", "applies_to": "target"})
    f._give(FOE, {"type": "spend_mark", "mark": "Forge Mark", "applies_to": "target"})
    f.foe_hits(24, "FIRE")
    assert f.me.maximum_hp - f.me.current_hp == 16  # 2 x PB from CL 10


def test_hit_rider_on_a_marked_foe():
    f = fight("ICE_BASE_CORE_FRACTURE_RESPONSES", "Fracture Mark")
    before = f.foe.current_hp
    f.me_hits()
    assert before - f.foe.current_hp >= 8  # the strike plus 3d6 + PB
    assert not f.foe.conditions
