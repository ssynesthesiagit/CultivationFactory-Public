"""Scoundrel tricks and answers, Hidden Eye reactions and area Analyze, and two Jester powers change a fight as printed. One table per shape."""
from tests.foundation_fight import *
from tests.test_powers_analyze import ARTS, EYE, FOCUS, fight as analyzed_fight
from tests.test_powers_blasts_growth import press

S, DT, STEAL = "tianxia.talent.scoundrel.", "TAL_SCOUNDREL_DIRTY_TRICK", "TAL_SCOUNDREL_STEAL"
J, SCENE = "tianxia.talent.jester.", "JESTER_BASE_SET_THE_SCENE"


def held(actor):
    return [c.condition_id.split("typed.")[-1] for c in actor.conditions.values()]


def at(actor):
    return actor.position.x, actor.position.y


def rogue(*ids, cl=10):
    return Fight([DT, STEAL, *ids], cl=cl, qi=5, focus=1)


def trick(f, name, theirs=1, mine=19, rest=(4, 4, 4, 4, 4, 4)):
    return press(f, name, FOE, dice=(theirs, mine, *rest))


def test_tricks():
    for cl, damage in ((5, 6), (4, 4)):  # 1d6 + DEX from CL 5, PB before
        for won in (True, False):
            f = rogue(cl=cl); hp = f.foe.current_hp
            trick(f, "Dirty Trick", *((1, 19) if won else (19, 1)))
            assert (hp - f.foe.current_hp, bool(held(f.foe))) == ((damage, True) if won else (0, False)), (cl, won)
    for talent, button in [("TAL_SCOUNDREL_FANCY_FOOTWORK", "Dirty Trick + Fancy Footwork"),
                           (S + "reliances_reversals#steal_footing", "Dirty Trick + Steal Footing")]:
        for won in (True, False):
            f = rogue(talent); start = at(f.foe)
            trick(f, button, *((1, 19) if won else (19, 1)))
            assert (at(f.foe) != start) is won, (talent, won)
    for won in (True, False):
        f = rogue("TAL_SCOUNDREL_TWIST_THE_KNIFE")
        events = trick(f, "Dirty Trick + Twist the Knife", *((1, 19) if won else (19, 1)), rest=(4, 15, 3, 3, 3))
        assert len([e for e in events if e.event_type == "ATTACK_ROLLED"]) == int(won), won
        f = rogue(S + "double_dip_expend_focus")
        trick(f, "Dirty Trick + Double Dip", *((1, 19) if won else (19, 1)))
        assert f.me.resources[FOCUS] == (0 if won else 1), won  # paid only on a success
    for talent, button, feet in [("TAL_SCOUNDREL_RANGED_TRICKERY", "Dirty Trick + Ranged Trickery", 15),
                                 (S + "empty_sleeve_hand_quick_thievery#empty_sleeve_hand", "Steal + Empty-Sleeve Hand", 30)]:
        f = rogue(talent)
        assert next(a.range_ft for a in f.e.action_catalog.values() if a.display_name == button) == feet, talent


def test_thievery_and_court():
    for won in (True, False):
        f = rogue(S + "focusing_thievery_bonus_action"); f.me.resources[FOCUS] = 0
        trick(f, "Dirty Trick", *((1, 19) if won else (19, 1)))
        if won:
            press(f, "Focusing Thievery")
        assert f.me.resources[FOCUS] == int(won), won
    f = rogue(S + "court_of_ten_thousand_empty_sleeves_domain"); press(f, "Court of Ten Thousand Empty Sleeves")
    rolls = [e.payload["actor"]["mode"] for e in trick(f, "Dirty Trick", 1, 5, (19, 4, 4)) if e.event_type == "CHECK_ROLLED"]
    assert rolls == ["ADVANTAGE"] and f.me.resources[FOCUS] == 0
    f = rogue(S + "court_of_ten_thousand_empty_sleeves_domain"); press(f, "Court of Ten Thousand Empty Sleeves")
    for fired in (True, False):  # one free Opening each round
        f.me.reaction_available = True
        events = press(f, "Unarmed Strike", ME, dice=(1, 1, 1, 1), who=FOE)
        assert any(e.event_type == "PASSIVE_TRIGGERED" for e in events) is fired, fired


def test_scoundrel_answers():
    for mine, hurt in ((20, False), (1, True)):  # my die against the thief's
        f = rogue(S + "reliances_reversals#counter_theft"); hp = f.me.current_hp; f.me.reaction_available = True
        press(f, "Unarmed Strike", ME, dice=(18, mine, 21 - mine, 4, 4), who=FOE)
        assert (f.me.current_hp < hp, f.me.resources[FOCUS]) == (hurt, 0), mine
    for fired in (True, False):  # only a Shove that lands knocks me Prone
        f = rogue(S + "core_conceptual_robberies#rigged_escape"); f.me.reaction_available = True
        press(f, "Shove: Prone", ME, dice=(1 if fired else 20, 1, 4), who=FOE)
        assert (f.me.resources[FOCUS], held(f.me)) == (0 if fired else 1, []), fired
    f = rogue(S + "sovereign_heists#the_dao_of_shameless_survival", cl=15); f.me.current_hp = 1; f.me.reaction_available = True
    press(f, "Unarmed Strike", ME, dice=(18, 4, 4), who=FOE)  # targeted: gone before the blow lands
    assert (f.me.current_hp, at(f.me) != (3, 6), f.me.resources[FOCUS]) == (1, True, 0)
    f.foe.position = f.me.position.model_copy(update={"y": f.me.position.y + 1}); f.me.reaction_available, f.me.resources[FOCUS] = True, 1
    f.e._commit_damage(f.me, 5, "FORCE", "test:blow", FOE, None, reaction_depth=0)  # one use for all its answers
    assert f.me.current_hp == 0 and f.me.resources[FOCUS] == 1
    f = rogue(S + "sovereign_heists#steal_the_decisive_moment", cl=15); f.me.current_hp -= 50
    for taken, focus in ((False, 0), (True, 0)):  # one theft per Long Rest
        hp = f.me.current_hp; f.me.reaction_available = True
        press(f, "Unarmed Strike", ME, dice=(18, 4, 4), who=FOE)
        assert (f.me.current_hp < hp, f.me.resources[FOCUS]) == (taken, focus)


def test_hidden_eye():
    gaze, sever, vanish = ARTS + "inimical_gaze", ARTS + "sever_the_escape_route", ARTS + "vanish_between_heartbeats"
    for die, marked in ((19, True), (2, False)):
        f = analyzed_fight(gaze, cl=10, analyzed=False)
        press(f, "Inimical Gaze", dice=(die,))
        assert bool(held(f.foe)) is marked and f.me.resources[FOCUS] == 0, die
    for analyzed in (True, False):
        f = analyzed_fight(sever, cl=10, analyzed=analyzed); f.me.reaction_available = True
        f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 6})
        press(f, "Move to 11,6", who=FOE)
        assert (f.e._effective_speed(f.foe), f.me.resources[FOCUS]) == ((0, 0) if analyzed else (30, 1)), analyzed
    for die, moved in ((1, True), (19, False)):
        f = Fight([vanish], cl=10, focus=1); f.me.reaction_available = True; start = at(f.me)
        press(f, "Unarmed Strike", ME, dice=(die, 3, 3), who=FOE)
        assert (at(f.me) != start, f.me.resources[FOCUS]) == (moved, 0 if moved else 1), die
    for ability, success, moved in (("DEX", True, True), ("DEX", False, False), ("WIS", True, False)):
        f = Fight([vanish], cl=10, focus=1); start = at(f.me); f.save(ME, ability, success)
        assert (at(f.me) != start) is moved, (ability, success)
    f = Fight([EYE + "analysis_coordination_awareness_evolutions#discern_illusions"], cl=10)
    assert any(r.get("against") == ["illusion"] for r in f.e.typed_passive_rows[ME])


def test_jester():
    f = Fight([SCENE, J + "setups_roles_acrobatics#mock_praise_scripture"], cl=12)
    press(f, "Set the Scene: Come Closer + Ignore the Fool", FOE)
    assert len(held(f.foe)) == 3  # the Foil and both Propositions
    guest = J + "punchline_talents_reaction_on_fulfilled_proposition#after_you_honored_guest"
    for die, scene, hurt, shifted in ((1, True, 13, True), (19, True, 0, True), (1, False, 0, False)):
        f = Fight([SCENE, guest], cl=12, focus=1); f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 6})
        if scene:
            press(f, "Set the Scene: Come Closer", FOE)
        f.me.reaction_available = True; start, hp = at(f.me), f.foe.current_hp
        press(f, "Move to 5,6", who=FOE, dice=(die, 4, 4))
        assert (hp - f.foe.current_hp, at(f.me) != start, "prone" in held(f.foe)) == (hurt, shifted, bool(hurt)), (die, scene)
