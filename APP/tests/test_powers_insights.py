"""Insight and body-art powers in a real fight: one table per shape, one row per ability."""
from combat import stealth, typed_reactions
from tests.foundation_fight import *
from tests.h1_support import ready, script, use

TEN = "tianxia.talent.flowing_river.ten_thousand_edges_find_no_center_empty_bank_evasion#ten_thousand_edges_find_no_center"
EYE = "tianxia.talent.the_hidden_eye."


def strike(f, rolls, name="Unarmed Strike"):
    """I attack the foe with these dice, from beside it; returns what was rolled."""
    f.foe.position = f.foe.position.model_copy(update={"x": 4})
    f.me.turn_flags.pop("attack_action", None)
    f.e.state.current_actor_id = ME; ready(f.e); script(f.e, rolls); n = len(f.e.events)
    use(f.e, name, FOE)
    return [x.payload for x in f.e.events[n:] if x.event_type in ("DAMAGE_ROLLED", "SAVE_ROLLED")]


def test_paid_on_hit():
    """A paid rider on my hit: its dice double on a critical, it costs only when it lands, once a turn."""
    for ability, button, pool, price, dice, save, push in [
            ("insight.legacy-mountain-crushing-fist", "Unarmed Strike + Mountain-Crushing Fist", "stamina", 2, "2d8+0", "STR", 2)]:
        def new():
            return Fight([ability], stamina=10, primary="stamina")
        f = new(); rolled = strike(f, [15, 3, 8, 8, 1], button)
        assert rolled[1]["expression"] == dice and rolled[2]["dc"] == 16, ability
        assert rolled[2]["reason"].endswith(save) and f.pool(pool) == 10 - price and f.foe.position.x == 4 + push, ability
        assert len(strike(f, [15, 3, 8, 8, 1], button)) == 1 and f.pool(pool) == 10 - price, "once a turn"
        f = new(); assert strike(f, [20, 3, 8, 8, 8, 8, 1], button)[1]["expression"] == "4d8+0", "critical"
        f = new(); assert not strike(f, [2], button) and f.pool(pool) == 10, "a miss costs nothing"
        f = new(); assert len(strike(f, [15, 3])) == 1 and f.pool(pool) == 10, "only when chosen"


def test_hurt_below_half():
    for ability, pool, gain in [("insight.legacy-hidden-reserves", "stamina", 8)]:  # 2 x PB (4)
        f = Fight([ability], stamina=10, primary="stamina")
        f.me.resources["resource:core.stamina"] = 1
        f.foe_hits(4); assert f.pool(pool) == 1, "not yet at half"
        f.foe_hits(f.me.maximum_hp // 2); assert f.pool(pool) == 1 + gain, ability
        f.me.current_hp = f.me.maximum_hp; f.foe_hits(f.me.maximum_hp // 2 + 1)
        assert f.pool(pool) == 1 + gain, "once a day"


def test_from_initiative():
    for ability, save, other in [("insight.legacy-immortals-sinews", "STR", "DEX")]:
        f = Fight([ability])
        f.e.state.current_actor_id = ME; f.e.state.round_number = 1; f.e.state.current_slot_index = 0
        typed_reactions.on_turn_start(f.e, f.me)
        for ab, mode in ((save, "ADVANTAGE"), (other, "NORMAL")):
            f.save(ME, ab, success=True, condition="prone")
            assert [x.payload for x in f.e.events if x.event_type == "SAVE_ROLLED"][-1]["mode"] == mode, (ability, ab)


def test_resistance():
    for ability, kind, other in [("insight.legacy-iron-bones", "BLUDGEONING", "SLASHING")]:
        f = Fight([ability])
        for damage_type, taken in ((kind, 10), (other, 20)):
            before = f.me.current_hp; f.foe_hits(20, damage_type)
            assert before - f.me.current_hp == taken, (ability, damage_type)


def test_while_dodging():
    """The first melee hit each round against me while I Dodge misses, and I shift 5 feet."""
    for ability in [TEN]:
        for die in (19, 20):
            f = Fight([ability])
            f.foe_hits(10, die=die); assert f.me.current_hp < f.me.maximum_hp, "not dodging"
            f.me.current_hp = f.me.maximum_hp; f.me_uses("Dodge")
            where = f.me.position
            f.foe_hits(10, die=die)
            assert f.me.current_hp == f.me.maximum_hp and f.e.grid.distance_ft(where, f.me.position) == 5, (ability, die)
            f.me.position = where; f.foe_hits(10, die=die)
            assert f.me.current_hp < f.me.maximum_hp, "once a round"


def test_buttons():
    f = Fight([EYE + "hidden_focus_120_ft"], focus=1)
    f.me.resources["resource:core.martial_focus"] = 0
    f.e.state.current_actor_id = ME; ready(f.e)
    assert "Hidden Focus" not in {c.display_name for c in f.e.legal_candidates()}, "only while hidden"
    f.e._apply_condition(f.me, stealth.HIDDEN, "test", ME, expires_on="UNTIL_REMOVED"); ready(f.e)
    use(f.e, "Hidden Focus")
    assert f.me.resources["resource:core.martial_focus"] == 1 and f.me.action_available and not f.me.bonus_action_available
    f = Fight([EYE + "keen_observation_sudden_acuity"])
    f.e._apply_condition(f.foe, stealth.HIDDEN, "test", FOE, expires_on="UNTIL_REMOVED")
    f.e.state.current_actor_id = ME; ready(f.e); n = len(f.e.events)
    use(f.e, "Keen Observation & Sudden Acuity")
    assert "CHECK_ROLLED" in [x.event_type for x in f.e.events[n:]] and f.me.action_available and not f.me.bonus_action_available
