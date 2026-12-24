"""Domains, seals, furnaces, fate and dragon veins: the general rules they share, each checked once through a real ability."""
import pytest

from combat import typed_executor, zones
from combat.effect_endings import remove_instance
from combat.gate2_runtime_models import Position
from combat.on_hit_data import roll_aspect
from tests.foundation_fight import ALLY, FOE, ME, Fight, mechanics, ready, script, use
from tests.test_powers_points_masks import choose

Q = "tianxia.subpath.qi."
QI, DEVIL_QI, CORRUPTION = "resource:core.qi", "resource:named.devil_qi", "resource:named.corruption"


def fight(*subpaths):
    ids = [i for i in mechanics() for name in subpaths if i.startswith(f"{Q}{name}.feature.")]
    f = Fight(ids, cl=18, qi=30)
    f.foe.current_hp = f.foe.maximum_hp = 2000
    return f


def press(f, name, *dice):
    f.e.state.current_actor_id = ME
    ready(f.e)
    f.me.resources[QI] = f.me.resource_maximums[QI]
    offers = [c for c in f.e.legal_candidates() if c.display_name.startswith(name)]
    here = f" at {f.foe.position.x},{f.foe.position.y}"
    pick = next((c for c in offers if here in c.display_name or FOE in (c.target_ids or ())), offers[0])
    script(f.e, [*dice, *[1] * 80])
    start = len(f.e.events)
    use(f.e, pick.display_name, FOE if FOE in (pick.target_ids or ()) else None)
    return f.e.events[start:]


def everyone_ends_a_turn(f):
    f.e.state.current_actor_id = ME
    ready(f.e)
    for _ in range(3):
        script(f.e, [1] * 60)
        use(f.e, "End turn", None, f.e.state.current_actor_id)


def held(who):
    return {c.condition_id.removeprefix("condition:typed.") for c in who.conditions.values()}


def end(f, state):
    one = next(c for c in f.me.conditions.values() if c.condition_id.endswith(state))
    start = len(f.e.events)
    script(f.e, [2] * 60)
    remove_instance(f.e, f.me, "condition", one.instance_id, "system:combat.expiration")
    return f.e.events[start:]


def hurt(events, who):
    return [e.payload["hp_damage"] for e in events if e.event_type == "DAMAGE_COMMITTED" and who in e.target_ids]


def test_an_area_that_grew_counts_who_stands_in_the_new_part():
    """size_while: the area was drawn larger, but its members were counted at the first size."""
    f = fight("dragon_vein_geomancer")
    press(f, "Read the Dragon Vein: Water Circuit")
    area = next(z for z in f.e.state.zones.values() if z.active)
    spot = Position(x=area.center.x + 3, y=area.center.y)
    before = zones._inside(f.e, f.foe, area, spot)
    press(f, "Dragon-Vein Network")
    assert (before, zones._inside(f.e, f.foe, area, spot)) == (False, True)


def test_what_is_decided_before_a_roll_ignores_the_die_and_is_used_up():
    """d20_rewrite "before": an attack that cannot miss and a save that cannot succeed, once each."""
    f = fight("divination_cultivator", "demon_prison_seal_cultivator")
    press(f, "Inevitable Strike: Inevitable Strike")
    f.foe.armor_class = 60
    hits = []
    for _ in range(2):
        start = len(f.e.events)
        ready(f.e)
        f._strike(2, "Unarmed Strike")
        hits.append(bool(hurt(f.e.events[start:], FOE)))
    assert hits == [True, False]

    f = fight("divination_cultivator", "demon_prison_seal_cultivator")
    press(f, "Inevitable Strike: Inevitable Judgment")
    press(f, "Turn the Prison Outward", 20, 20, 20)
    assert "demon_prisoner" in held(f.foe) and "state.inevitable_judgment" not in held(f.me)


@pytest.mark.parametrize("uses, exhausted", [(1, False), (2, True)])
def test_an_end_reads_how_far_a_mark_has_counted(uses, exhausted):
    """if_marked on effect_ended: the price at the end depends on the count, and the marks go with it."""
    f = fight("devil_heart_second_furnace")
    press(f, "Demon Emperor")
    f.me.resources[CORRUPTION] = 0
    for _ in range(uses):
        press(f, "Emperor's Overdraw")
        everyone_ends_a_turn(f)
    end(f, "state.second_engine")
    assert ("exhaustion" in held(f.me)) is exhausted
    assert not any("engine_corruption" in one for one in held(f.me))


def test_a_full_pool_answers_what_it_cannot_hold():
    """pool_full: the gain that finds no room gives the printed benefit instead."""
    f = fight("devil_heart_second_furnace")
    f.me.resources[DEVIL_QI] = f.me.resource_maximums[DEVIL_QI]
    f.me.current_hp = 40
    f.foe_hits(20)
    assert f.me.temporary_hp > 0


def test_a_field_that_ends_still_knows_who_stood_in_it(monkeypatch):
    """in_my_zone "ended <area>": the last act of a field reaches those inside although the field is gone."""
    choose(monkeypatch, "Dragon Quake", "Factory foe")
    f = fight("dragon_vein_geomancer")
    press(f, "Read the Dragon Vein: Earth Circuit")
    press(f, "Imperial Dragon Vein")
    anchor = next(z for z in f.e.state.zones.values() if z.active and "Imperial" in str(z.trigger_profile.get("name")))
    f.foe.position = Position(x=anchor.center.x, y=anchor.center.y)
    start = len(f.e.events)
    script(f.e, [1] * 80)
    f.e._end_concentration(f.me, "FAILED_DAMAGE_CHECK")
    assert hurt(f.e.events[start:], FOE)


def test_two_areas_that_weaken_checks_against_themselves_count_once():
    """check_bonus keyed by an area's name: read only for a check against that area, and one name counts once where two overlap."""
    f = fight("dragon_vein_geomancer")
    press(f, "Read the Dragon Vein: Earth Circuit at 5,7")
    press(f, "Imperial Dragon Vein at 6,8")
    f.foe.position = Position(x=5, y=7)
    ready(f.e)
    f.e.legal_candidates()
    any_action = next(iter(f.e.action_catalog.values()))
    claimed = [c for c in f.foe.conditions.values() if c.data.get("name") == "Claimed Ground"]
    bonuses = []
    for area in (["imperial anchor"], ()):
        context = typed_executor.Context(f.e, f.foe, any_action, None, {"source": "test:probe", "numbers": {"pb": 4, "key_mod": 2}}, [], None, {})
        script(f.e, [10, 3, 3])
        bonuses.append(roll_aspect(context, "Cultivation Check", 15, {"area": area}).total)
    assert (len(claimed) > 1, bonuses) == (True, [13, 16])


def test_flight_goes_to_whoever_the_ability_is_used_on():
    """general_flight on "target": only the user could ever be lifted, so an elixir handed to an ally stopped the fight."""
    f = fight("alchemical_cultivator")
    f.e.state.current_actor_id = ME
    ready(f.e)
    use(f.e, "Immortal Elixir: Cloud Ascension Elixir", ALLY)
    assert "general_flight" in held(f.ally) and "general_flight" not in held(f.me)


def test_an_answer_that_belongs_to_a_form_waits_for_the_form():
    f = Fight(["tianxia.tradition.spirit.miko.feature.kami_descent"], cl=18)
    f.me.resource_maximums["resource:core.resonance"] = f.me.resources["resource:core.resonance"] = 2
    lost = []
    for form in (False, True):
        if form:
            f._give(ME, {"type": "condition", "condition": "state.kami_descent_protection", "applies_to": "target", "duration": "one_minute"})
        f.me.reaction_available, before = True, f.ally.current_hp
        f.foe_hits(20, who=ALLY)
        lost.append(before - f.ally.current_hp)
    assert lost[1] < lost[0]
