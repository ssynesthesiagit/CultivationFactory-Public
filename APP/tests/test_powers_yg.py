"""Shared rules behind the Blood, Disease, Poison, Hunger, Daemonic, Karma, Fate and Life chapters."""
from combat import effect_endings, prefight, typed_executor
from tests.foundation_fight import *

T = "tianxia.talent."
SATIETY, FOUNT, ESSENCE = "resource:named.satiety", "resource:named.fount_of_life", "resource:named.devoured_essence"
MEAL, MANTLE = "HUNGER_BASE_REFINE_THE_MEAL", "HUNGER_BASE_DIGESTIVE_MANTLE"


def fight(*ids, cl=10, die=15):
    """Every d20 shows ``die``, every other die its average rounded up."""
    f = Fight(list(ids), cl=cl)
    f.die = die

    def roll(sides):
        f.e.roller.counter += 1
        return (f.die if sides == 20 else sides // 2 + 1), f.e.roller.counter - 1
    f.e.roller._die = roll
    return f


def run(f, by, on, effect):
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, by, action, None, {"numbers": {"pb": 4, "save_dc": 15}}, [on], on, {})
    (typed_executor.BLOCKS.get(effect["type"]) or typed_executor._apply_exhaustion_effect)(ctx, {"applies_to": "target", **effect})


def rite(f, part):
    bundle = next(b for b in f.e.typed_bundle_documents if b.get("actor_id") == ME)
    bundle["prefight"]["picks"] = [o["action_id"] for o in bundle["prefight"]["options"] if part in o["name"]]
    prefight.cast(f.e, f.me, bundle)


def held(creature, name):
    return any(name in c.condition_id for c in creature.conditions.values())


def test_a_save_knows_its_cause():
    """Advantage "against disease" or "against poison" answers what the save is about, not only a condition of that name."""
    for condition, mode in [("diseased", "ADVANTAGE"), ("frightened", "NORMAL")]:
        f = fight(T + "disease.clean_carrier_method")
        f.save(ME, "CON", False, condition)
        assert [x.payload["mode"] for x in f.e.events if x.event_type == "SAVE_ROLLED"][-1] == mode, condition


def test_an_answer_can_undo_the_hit():
    """Immunity to the triggering hit protects whoever was hit, the answering character included."""
    for who in (ALLY, ME):
        for die, lost in [(2, 0), (19, 30)]:  # the attacker's save against it fails, or holds
            f = fight(T + "fate.words#subvert_harm", cl=20, die=die)
            hurt, foe = f.e.state.actors[who], f.foe.current_hp
            before = hurt.current_hp
            f.foe_hits(30, who=who)
            assert (before - hurt.current_hp, foe > f.foe.current_hp) == (lost, not lost), (who, die)


def test_healing_can_be_answered():
    """A Reaction to healing reaches the healer (Grace), or cuts the healing before it lands (behind a save)."""
    f = fight("TAL_KARMA_RECORD_THE_DEED")
    f.me.current_hp = 20
    run(f, f.ally, f.me, {"type": "healing", "flat": 10})
    assert held(f.ally, "grace_imprint") and not held(f.me, "grace_imprint")
    law = T + "daemonic_cultivation.black_sun_over_the_dantian_corrupt_the_righteous_law#corrupt_the_righteous_law"
    for die, healed in [(2, False), (19, True)]:
        f = fight(law, cl=12, die=die)
        f.me_uses("Demon Seed")
        f.foe.current_hp = 100
        run(f, f.foe, f.foe, {"type": "healing", "flat": 10})
        assert (f.foe.current_hp == 110) == healed, die


def test_a_banked_effect_waits_for_the_bearers_reaction():
    """What is banked on an ally is the user's own effect, runs on the bearer's Reaction, and only once."""
    f = fight("LIFE_BASE_MEND_THE_PULSE", T + "life.latent_healing", cl=5)
    f.ally.current_hp = 30
    f.me_uses(next(c.display_name for c in f.e.legal_candidates() if "Bank Mend" in c.display_name), ALLY)
    assert f.ally.current_hp == 30
    f.foe_hits(10, who=ALLY)
    assert f.ally.current_hp > 20 and not f.ally.reaction_available
    after = f.ally.current_hp
    f.ally.reaction_available = True
    f.foe_hits(10, who=ALLY)
    assert f.ally.current_hp == after - 10


def test_rites_belong_before_the_fight():
    """A long rite is cast before the fight, is no button in it, and may hand one ally a die for one roll."""
    f = fight(MEAL, MANTLE)
    assert not [c for c in f.e.legal_candidates() if "Refine the Meal" in c.display_name]
    rite(f, "Common portion")
    assert f.me.resources[SATIETY] == 2  # beaten by 5
    f = fight(T + "hunger.the_last_meal_before_immortality", cl=15, die=11)
    rite(f, "Last Meal")
    results = []
    for _ in range(2):
        force_save(f.e, ALLY, "WIS", dc=15, typed=True, condition="frightened", forcer=FOE, on_fail=None)
        results.append(next(x.payload["success"] for x in reversed(f.e.events) if x.event_type == "SAVE_ROLLED"))
    assert results == [True, False] and not held(f.ally, "last_meal_die")


def test_pools_that_grow_and_fill():
    """A pool's maximum can grow by a formula for a while; a power can wait until a pool is full enough."""
    core = T + "life.deep_root_restoration_golden_marrow_meridian_repair#hundred_medicine_core"
    for ids, maximum, filled in [((), 100, False), ((core,), 200, True)]:
        me = fight(T + "life.fount_of_life", *ids).me
        assert (me.resource_maximums[FOUNT], me.resources[FOUNT] > 0) == (maximum, filled)
    for impurity, sick in [(0, False), (4, True)]:
        f = fight(MEAL, MANTLE, die=2)
        f.me.resources.update({SATIETY: 1, "resource:named.impurity": impurity})
        f.me_uses("Digestive Mantle: Thick Hide")
        assert held(f.me, "poisoned") == sick, impurity


def test_an_aura_can_be_left_behind():
    """An option that says where an aura stays overrules the ability's own aura."""
    base = T + "fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#serendipity_edict"
    for option, follows in [("Around you", True), ("Anchored", False)]:
        f = fight(base, T + "fate.edicts#bound_edict", cl=15)
        f.me_uses(next(c.display_name for c in f.e.legal_candidates() if option in c.display_name))
        zones = f.e.state.zones
        assert [z.trigger_profile["follows_owner"] for z in (zones.values() if hasattr(zones, "values") else zones)] == [follows]


def test_ending_all_effects():
    """"End all effects on it" needs no list of kinds, and leaves the other side's alone."""
    f = fight(MEAL)
    for by, name in [(f.ally, "blessed"), (f.foe, "frightened")]:
        run(f, by, f.ally, {"type": "condition", "condition": name, "duration": "one_minute"})
    ended = effect_endings.found(f.e, f.ally, {"type": "end_effect", "count": "all"})
    assert [row[2].condition_id for row in ended] == ["condition:typed.frightened"]


def test_exhaustion_is_a_condition_gained():
    """Exhaustion you cause is answered like any condition you cause, once per trigger."""
    f = fight("TAL_DAEMONIC_CULTIVATION_DEVOUR_ESSENCE", cl=5)
    run(f, f.me, f.foe, {"type": "exhaustion", "amount": 1})
    assert f.me.resources[ESSENCE] == 1
    assert not [c for c in f.e.legal_candidates() if "Devour Essence" in c.display_name]
