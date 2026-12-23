"""Insights of list XB: one table per shared rule, a row per ability, with the case where nothing may fire."""
import pytest

from combat.attack_modes import removed
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, duel, force_save, give, ready, script, use

I, T = "insight.", "tianxia.talent."
HEAL = T + "radiance.core_solar_exorcism_arts#dawn_cleansing_wave"


def spent(engine, start, pool="resource:core.qi"):
    return sum(e.payload["amount"] for e in engine.events[start:] if e.event_type == "RESOURCE_SPENT" and e.payload["resource_id"] == pool)


@pytest.mark.parametrize("insight, condition, helped", [
    ("legacy-iron-shirt", "prone", True), ("legacy-iron-shirt", "frightened", False),
    ("legacy-soul-ward", "possessed", True), ("legacy-tempered-organs", "poisoned", True)])
def test_advantage_on_saves_against_the_named_conditions(insight, condition, helped):
    """A failed save against a named condition is rolled again."""
    f = Fight([I + insight])
    f.e.state.current_actor_id = FOE
    script(f.e, [1, 20])
    start = len(f.e.events)
    force_save(f.e, ME, "CON", dc=15, typed=True, condition=condition)
    assert [e.payload["success"] for e in f.e.events[start:] if e.event_type == "SAVE_ROLLED"][-1] is helped


@pytest.mark.parametrize("insight, technique, helped", [
    ("legacy-formation-breaker", "FORMATIONS_BASE_SET_ARRAY", True), ("legacy-formation-breaker", "INK_BASE_INK_LASH", False)])
def test_advantage_on_saves_against_one_aspect(insight, technique, helped):
    """The rule reads the Aspect of the technique whose action asked for the save."""
    e = duel([I + insight], ally_mids=[technique])
    source = next(key for key, action in e.action_catalog.items() if technique in key and action.owner_id == ALLY)
    script(e, [1, 20])
    assert (force_save(e, ME, "CON", dc=15, source_id=source).total >= 15) is helped


def test_a_choice_on_a_technique_you_use_on_yourself():
    """One Breath, One Line adds its choice to Perfect Shot, which has no target."""
    f = Fight([I + "one-breath-one-line", T + "sniper.perfect_shot_bonus_action_expend_focus"], qi=9)
    assert not removed(f.e, f.me, f.foe, True)
    f.me_uses("Perfect Shot")
    assert removed(f.e, f.me, f.foe, True) == {"DISADVANTAGE:long_range"}


def test_an_option_with_a_price_is_paid_when_picked():
    """Meridian Overchannel: 1 Qi for 1d8 more healing on top of the technique's 5 Qi, once for both creatures."""
    f = Fight([I + "meridian-overchannel", HEAL], qi=12)
    f.me.current_hp, f.ally.current_hp = 10, 10
    start = len(f.e.events)
    f.me_uses("Dawn-Cleansing Wave")
    assert spent(f.e, start) == 6 and f.me.current_hp > f.ally.current_hp


@pytest.mark.parametrize("insight, technique, button, answers", [
    ("scripture-breaker", "INK_BASE_INK_LASH", "Ink Lash", True), ("scripture-breaker", "WATER_BASE_WATER_LASH", None, False),
    ("seal-breaker", "tianxia.subpath.qi.cultivator_of_seals.feature.prison_of_law", "Prison of Law", True)])
def test_a_reaction_to_techniques_of_one_kind(insight, technique, button, answers):
    """The reaction reads the Aspect or the ability of the technique an enemy starts."""
    e = duel([I + insight], ally_mids=[technique], cl=12)
    give(e, ME, qi=20), give(e, ALLY, qi=20)
    ready(e)
    foe = e.state.actors[ALLY]
    foe.team_id, foe.action_available, foe.bonus_action_available = "team:b", True, True
    e.state.current_actor_id, e.state.current_slot_index = ALLY, e.state.initiative_order.index(ALLY)
    script(e, [15] * 20)
    start = len(e.events)
    button = button or next(c.display_name for c in e.legal_candidates() if "Lash" in c.display_name)
    use(e, button, actor_id=ALLY)
    assert any(x.event_type == "REACTION_RESOLVED" and x.actor_id == ME for x in e.events[start:]) is answers


def test_a_severed_puppet_thread_gives_back_one_point_once():
    """Severed Thread Recovery answers the first fall of a vessel in a fight, not the second."""
    f = Fight([I + "severed-thread-recovery", "PUPPETRY_BASE_RAISE_THE_VESSEL"], qi=9)
    ready(f.e)
    use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Raise")))
    vessel = next(a for a in f.e.state.actors.values() if "Vessel" in a.display_name)
    gains = []
    for _ in range(2):
        vessel.active, vessel.current_hp = True, 1
        before = f.pool("qi")
        f.foe_hits(500, who=vessel.entity_id)
        gains.append(f.pool("qi") - before)
    assert gains == [1, 0]


def test_prison_warden_hardens_the_shackle():
    """The chain of Shackling Chain gets +2 AC and 5 x Proficiency Bonus HP."""
    seen = []
    for own in ([], [I + "prison-warden"]):
        f = Fight([T + "chains.shackling_chain_tether_prison", *own], qi=9)
        ready(f.e)
        script(f.e, [2] * 9)
        use(f.e, "Shackling Chain")
        seen.append(next((o.ac, o.maximum_hp) for o in f.e.state.objects.values() if o.object_kind == "BOUND_CHAIN"))
    assert seen[1] == (seen[0][0] + 2, seen[0][1] + 20)
