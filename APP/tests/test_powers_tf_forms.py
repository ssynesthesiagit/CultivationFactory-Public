"""What the top forms and the Domain Armament Insights do in a fight: one test for each rule several of them share."""
import pytest

from combat import flight
from tests.foundation_fight import ALLY, FOE, ME, Fight, ready, script, use
from tests.h1_support import last
from tests.test_powers_fists_shields import KIT
from tests.test_powers_path_qi import ARMAMENT, QI, _use

T = "tianxia.talent."
SHIELD = T + "shield.sovereign_shield_soul_bastion_absolute_defense_apex"
SPEAR = T + "spear.spear_sovereign_zenith_martial_mastery_apex"
AIR = "TAL_AIR_SKY_SOVEREIGN_INCARNATION"
FULL = 2000  # Hit Points, the foe's own too
LIFE = T + "life.life_domain_hall_of_returning_breath_immortal_sanctuary_apex"


def _fight(*ids, **more):
    fight = Fight(list(ids), cl=17, **more)
    fight.me.maximum_hp = fight.me.current_hp = FULL
    fight.foe.armor_class = 1
    for name in fight.me.resource_maximums:
        fight.me.resource_maximums[name] = fight.me.resources[name] = 50
    fight.e.state.current_actor_id = ME
    ready(fight.e)
    return fight


def _start(fight, name):
    use(fight.e, next(row.display_name for row in fight.e.legal_candidates() if row.display_name.startswith(name)))


def _armed(*insights, at="4,5", **more):
    fight = _fight(*ARMAMENT, *("insight." + name for name in insights), **more)
    _use(fight, "Domain Armament: Slashing at " + at)
    return fight


# A rider on "when your Armament hits" must follow the Armament's own strike, not every attack of its owner.
@pytest.mark.parametrize("insight, more, strikes, extra, pushed", [
    ("armament-commander", {}, 1, 0, 1),
    ("elemental-armament", {"picks": {"insight.elemental-armament": "cold"}}, 1, 4, 0),
    ("legacy-flying-sword-commander", {}, 2, 3 * 3 + 2, 0),
])
def test_an_insight_adds_to_the_armaments_strike(insight, more, strikes, extra, pushed):
    fight = _armed(insight, **more)
    before, count = fight.foe.position.x, len(fight.e.events)
    script(fight.e, [15, 3, 3, 3] * 2)
    _use(fight, "Domain Armament: Assault", FOE)
    assert [row.event_type for row in fight.e.events[count:]].count("ATTACK_ROLLED") == strikes
    assert FULL - fight.foe.current_hp == 3 * 3 + 2 + extra
    assert fight.foe.position.x - before == pushed


# The Armament's reactions are measured from the Armament: next to its owner they answer, across the field they do not.
@pytest.mark.parametrize("insight, hit, near, far, price", [
    ("shield-orbit-discipline", True, "4,5", "8,12", 1),
    ("armament-reversal", False, "4,5", "8,12", 2),
])
def test_the_armament_answers_an_attack_beside_it(insight, hit, near, far, price):
    for at, answers in ((near, True), (far, False)):
        fight = _armed(insight, at=at)
        fight.me.armor_class = 58  # an attack of 59 hits it by one
        qi = fight.me.resources[QI]
        fight.foe_hits(20) if hit else fight.foe_misses()
        assert qi - fight.me.resources[QI] == (price if answers else 0)
        assert (fight.me.current_hp < FULL) is (hit and not answers)
        assert (fight.foe.current_hp < FULL) is (answers and not hit)


# "Its protected creature" is whoever Guard Mode covers: the owner or an ally, and nobody else.
def test_the_guardian_armament_shields_the_creature_it_protects():
    fight = _armed("guardian-armament")
    _use(fight, "Switch to Guard Mode")
    _use(fight, "Domain Armament: Guard", ALLY)
    for who, answers in ((ME, False), (ALLY, True)):
        qi, hp = fight.me.resources[QI], fight.e.state.actors[who].current_hp
        fight.foe_hits(20, who=who)
        assert qi - fight.me.resources[QI] == answers
        assert (hp - fight.e.state.actors[who].current_hp < 20) is answers


# Forced movement was stopped only when a talent said so to the mover; a form's immunity now holds against any push.
@pytest.mark.parametrize("form, name", [(SHIELD, "Sovereign Shield-Soul Bastion"), (AIR, "Sky-Sovereign")])
def test_a_form_cannot_be_moved_by_a_foe(form, name):
    from combat import typed_reactions

    fight = _fight(form)
    moved = lambda: typed_reactions.on_forced_movement(fight.e, fight.me, fight.foe, 10)
    assert moved() == 10
    _start(fight, name)
    assert moved() == 0


# "Double Jump distance" counts for height and length alike.
def test_a_form_doubles_the_jump():
    fight = _fight(SPEAR)
    height = flight.jump_base_height(fight.e, fight.me, fight.me.strength_score)
    _start(fight, "Spear-Sovereign Zenith")
    assert flight.jump_base_height(fight.e, fight.me, fight.me.strength_score) == 2 * height


# An upgrade that replaces an ability's effects in a form reached actions only; reactions keep the usual ones outside it.
def test_a_form_changes_a_reaction_only_while_it_runs():
    fight = _fight(SHIELD, "SHIELD_BASE_ACTIVE_DEFENSE", kit=KIT)
    raised = []
    for running in (False, True):
        if running:
            fight.e.state.current_actor_id = ME
            ready(fight.e)
            _start(fight, "Sovereign Shield-Soul Bastion")
        fight.me.armor_class = 54 if running else 58  # the form itself gives 4: an attack of 59 hits by one
        fight.foe_hits(20)
        raised.append(last(fight.e, "REACTION_RESOLVED").payload["ac_bonus"])
    assert raised == [3, 4]


# The two ways to raise the Hall differ in price, length and in what holds an ally up at 0 Hit Points.
@pytest.mark.parametrize("way, left", [("Hall of Returning Breath", 0), ("Sovereign Sanctuary", 4)])
def test_the_sovereign_sanctuary_keeps_an_ally_standing(way, left):
    fight = _fight(LIFE)
    use(fight.e, next(row.display_name for row in fight.e.legal_candidates() if row.display_name.endswith(f": {way}")))
    fight.foe_hits(fight.ally.current_hp + 5, "SLASHING", who=ALLY)
    assert fight.ally.current_hp == left
