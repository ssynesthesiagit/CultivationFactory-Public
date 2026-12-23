"""Damage riders, saves and attacks: one test for each rule several powers share, played through the real buttons."""
from combat import mark_limits, recipients
from tests.foundation_fight import *
from tests.h1_support import held

T = "tianxia.talent."
DREAM, VOID = T + "dreams.dream_prison_slumber", T + "void.core_void_nullification#void_prison"
NIGHTMARE = T + "dreams.nightmare_chain_nightmare"
ROOTS = T + "verdant_growth.sovereign_grove_arts#thousand_root_prison"
MISFORTUNE = T + "fate.chain_of_misfortune_execration_word_name_in_red_ink_auspices#chain_of_misfortune"
EDICT = T + "fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#consequence_edict"
PALM, HORIZONS = "TAL_EARTH_THE_WORLD_RESTS_ON_MY_PALM", T + "dual_wielding.one_intent_two_horizons"
TOMB, EFFIGY = T + "wax.wax_tomb_seal_talent", T + "wax.wax_effigy_effigy_talent"


def fight(mid, marks=None, **kw):
    f = Fight([mid], cl=17, qi=30, focus=1, **kw)
    f.foe.armor_class = 10
    for name, number in (marks or {}).items():
        mark_limits.add(f.e, f.me, f.foe, name, number, "test:mark")
    return f


def at(f, who, x, y=6):
    f.e.state.actors[who].position = f.me.position.model_copy(update={"x": x, "y": y})


def buttons(f, name):
    return [c.display_name for c in f.e.legal_candidates() if c.actor_id == ME and c.display_name.startswith(name)]


def press(f, name, target=FOE, dice=()):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, list(dice))
    return use(f.e, name, target)


def foe_strikes(f, who, die):
    f.e.typed_control_modes = {}  # nobody answers a question, so the first option is taken
    f.e.state.current_actor_id = FOE
    f.foe.action_available = True
    script(f.e, [2, die, 2, 2] if f.me.reaction_available else [die, 2, 2])
    before = f.foe.current_hp
    use(f.e, "Unarmed Strike", who, FOE)
    return before - f.foe.current_hp


def test_a_power_that_needs_several_marks():
    """Two Growth Marks offered the three-mark power before the number was read."""
    assert not buttons(fight(ROOTS, {"Growth Mark": 2}), "Thousand-Root")
    f = fight(ROOTS, {"Growth Mark": 3})
    press(f, "Thousand-Root Prison", dice=[2])
    assert held(f.foe, "condition:typed.restrained")


def test_a_prisoner_harms_only_what_is_near():
    """A dreamer harms nothing more than 10 feet away and nothing leaves the cage of absence, whose reach of 0 still counts."""
    for mid, name, beside in ((DREAM, "Dream Prison", True), (VOID, "Void Prison", False)):
        f = fight(mid, {"Dream Seed": 1})
        press(f, name, dice=[2, 2])
        at(f, FOE, 4)
        action = next(a for a in f.e.action_catalog.values() if a.owner_id == FOE and "unarmed" in a.source_definition_id)
        action = action.model_copy(update={"range_ft": 30})  # a strike with a long reach
        for x, reached in ((6, beside), (7, False)):
            at(f, ME, x)
            assert recipients.allowed(f.e, f.foe, f.me, action) is reached, (name, x)


def test_a_row_about_whoever_did_it():
    """The creature that misses, or that harms another inside the area, is the one that suffers, once each round."""
    f = fight(MISFORTUNE)
    at(f, FOE, 4)
    press(f, "Chain of Misfortune", dice=[2, 2, 2])
    f.me.reaction_available = False
    assert foe_strikes(f, ME, 2) > 0 and foe_strikes(f, ME, 2) == 0
    for x, harmed in ((4, True), (16, False)):
        f = fight(EDICT)
        press(f, "Consequence Edict", None)
        f.me.reaction_available = False
        at(f, FOE, x)
        at(f, ALLY, x + 1)
        assert bool(foe_strikes(f, ALLY, 19)) is harmed, x


def test_a_melee_attack_with_a_long_range_is_not_crowded():
    """A melee technique that reaches 60 feet was rolled with Disadvantage beside an enemy, like a bow."""
    f = fight(HORIZONS)
    at(f, FOE, f.me.position.x + 1, f.me.position.y)
    for name in sorted(set(buttons(f, "One Intent, Two Horizons"))):
        f = fight(HORIZONS)
        at(f, FOE, f.me.position.x + 1, f.me.position.y)
        assert next(e for e in press(f, name, dice=[15, 2]) if e.event_type == "ATTACK_ROLLED").payload["mode"] == "NORMAL", name


def test_a_button_that_lasts_as_long_as_its_power():
    """Kindle and Prick exist only while the tomb or the effigy does, and Kindle ends the tomb."""
    f = fight(TOMB)
    assert not buttons(f, "Kindle")
    press(f, "Wax Tomb", dice=[2])
    before = f.foe.current_hp
    press(f, "Kindle the Wax Tomb", dice=[2])
    assert f.foe.current_hp < before and not held(f.foe, "condition:typed.restrained") and not buttons(f, "Kindle")
    f = fight(EFFIGY, {"Impressed": 1})
    assert not buttons(f, "Prick")
    press(f, "Wax Effigy", None)
    assert buttons(f, "Prick")
