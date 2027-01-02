"""Path and general Insights: one table per shape, one row per ability, so a data change that stops an Insight firing,
changes its number or lets it fire unasked or too often is caught by a real fight."""
import pytest

from tests.foundation_fight import *
from tests import test_sysv2_objects as yard
from tests.h1_support import bundle
from tests.equipment_sheet_support import HEAVY, _kit
from tests.test_powers_fists_shields import fist

QI, STAMINA, RESONANCE = "resource:core.qi", "resource:core.stamina", "resource:core.resonance"
PHASE = "tianxia.subpath.body.kukishin.feature.phase_flesh"
PUMP = "tianxia.path.body_refining.feature.blood_pump"
PRESSURE = "tianxia.path.spirit_awakening.feature.domain_pressure"
EMBER = "tianxia.talent.talismans.common_formulae_each_talent_teaches_1_formula#ember_talisman"


def fight(*ids, **kw):
    return Fight([i if i.startswith("tianxia") else "insight." + i for i in ids], **kw)


def pool(f, resource, amount, most=20):
    f.me.resources[resource], f.me.resource_maximums[resource] = amount, most


def status(who):
    return {c.condition_id.split(":")[-1].split(".")[-1] for c in who.conditions.values()}


def walked(f, squares):
    f.e._append_event("MOVEMENT_COMMITTED", "test", actor_id=ME, payload={"path": [{"x": x, "y": 6} for x in range(3 - squares, 4)]})


def technique(aspect):
    return next(k for k, v in mechanics().items() if v.get("aspect_id") == aspect and v.get("cost")
                and (v.get("activation") or {}).get("economy") == "action" and not v.get("weapon_delivery"))


def source(f, aspect):
    return next(a.source_definition_id for a in f.e.action_catalog.values()
                if a.owner_id == ME and typed_reactions._typed(f.e, a.source_definition_id).get("aspect") == aspect)


def publish(f, kind, src, spent=QI):
    typed_reactions.on_event(f.e, {"kind": kind, "actor": f.me, "subject": f.foe, "source_id": src, "amount": 2, "spent": [spent]})


TELEPORT = [{"type": "teleport", "applies_to": "target", "distance_ft": 10}]


@pytest.mark.parametrize("iid,guarded", [
    ("armored-meridian-circulation", {"condition": "prone"}),
    ("sword-tribulation-survivor", {"condition": "frightened"}),
    ("void-touched-core", {"on_fail": TELEPORT}),
    ("legacy-dao-anchor", {"on_fail": TELEPORT}),
    ("formation-collapse-survivor", {"on_fail": TELEPORT}),
])
def test_advantage_only_on_the_guarded_save(iid, guarded):
    for save, mode in ((guarded, "ADVANTAGE"), ({"condition": "stunned"}, "NORMAL")):
        f = fight(iid, **({"kit": {"starting_kit": _kit(HEAVY)}} if iid.startswith("armored") else {}))
        f.save(ME, "WIS", success=False, **save)
        assert [e for e in f.e.events if e.event_type == "SAVE_ROLLED"][-1].payload["mode"] == mode


def test_armored_circulation_gives_nothing_without_armor():
    f = fight("armored-meridian-circulation")
    f.save(ME, "STR", success=False, condition="prone")
    assert [e for e in f.e.events if e.event_type == "SAVE_ROLLED"][-1].payload["mode"] == "NORMAL"


@pytest.mark.parametrize("iid,aspect,thp,moved", [
    ("thunderstep", None, 0, 10),
    ("blood-meridian-refinement", "tianxia.aspect.blood", 4, 0),
    ("hollow-meridian-circulation", "tianxia.aspect.void", 4, 0),
    ("brute-body-adept", "tianxia.aspect.brute", 4, 0),
])
def test_paid_technique_answers_once_a_turn_and_only_for_its_aspect(iid, aspect, thp, moved):
    f = Fight(["insight." + iid, technique(aspect or "tianxia.aspect.fire")], qi=20)
    own = source(f, aspect or "tianxia.aspect.fire")
    start = len(f.e.events)
    if aspect:
        publish(f, "technique_paid", "action:none")
        assert f.me.temporary_hp == 0
    spent = STAMINA if aspect == "tianxia.aspect.blood" else QI
    publish(f, "technique_paid", own, spent)
    publish(f, "technique_paid", own, spent)
    assert f.me.temporary_hp == thp
    assert sum(e.payload["distance_ft"] for e in f.e.events[start:] if e.event_type == "MOVEMENT_GRANTED") == moved


@pytest.mark.parametrize("name,iid,gain,again", [
    ("Heaven's Conduit", "heaven-s-conduit", 10, False),
    ("Reservoir Seal", "legacy-reservoir-seal", 8, False),
])
def test_once_a_fight_qi_buttons(name, iid, gain, again):
    f = fight(iid, qi=3)
    pool(f, QI, 3, 40)
    f.me_uses(name)
    assert f.me.resources[QI] == 3 + gain and not f.me.bonus_action_available
    ready(f.e)
    assert (name in {c.display_name for c in f.e.legal_candidates()}) is again


def test_heavenly_footwork_costs_stamina_and_no_action():
    f = fight("legacy-heavenly-footwork")
    pool(f, STAMINA, 3)
    f.me_uses("Heavenly Footwork")
    assert f.me.resources[STAMINA] == 2 and f.me.action_available and f.me.bonus_action_available
    assert "ignore_difficult" in status(f.me)


@pytest.mark.parametrize("domain,button,pick,more", [
    ("illusion.illusion_domain_court_of_false_premises_domain", "Illusion Domain: Court of False Premises", "+1 AC", 1),  # its area gives AC too
    ("air.court_of_the_four_winds_air_domain", "Court of the Four Winds", "Speed +10", 10),  # its area gives Speed too
    ("barrage.court_of_falling_stars_martial_domain", "Court of Falling Stars", "+1 AC", 1),  # it makes no area
])
def test_embodied_domain_is_asked_once_adds_to_the_domain_and_ends_with_it(domain, button, pick, more):
    totals = []
    for insight in ((), ("embodied-domain",)):
        f = fight(*insight, "tianxia.talent." + domain, qi=30, cl=20)
        with picking(pick):
            f.me_uses(button)
        totals.append(f.me.armor_class + f.e._ac_modifier(f.me) + f.e._effective_speed(f.me))
    given = [e.payload["condition_id"] for e in f.e.events if e.event_type == "CONDITION_APPLIED"].count("condition:typed.state.embodied_domain")
    assert (given, totals[1] - totals[0]) == (1, more)
    lasts = {c.condition_id.rsplit(".", 1)[-1]: c.expires_on for c in f.me.conditions.values() if ".state." in c.condition_id}
    assert lasts["embodied_domain"] == ("CONCENTRATION_END" if f.me.concentration else lasts["court_of_falling_stars"])


def test_karmic_debt_turns_one_failed_save_into_a_success():
    f = fight("legacy-karmic-debt")
    results = []
    for _ in range(2):
        f.save(ME, "WIS", success=False, condition="frightened")
        results.append([e for e in f.e.events if e.event_type == "SAVE_ROLLED"][-1].payload["success"])
    assert results == [True, False]


def test_elemental_counterflow_halves_elemental_damage_only():
    f = fight("elemental-counterflow", qi=10)
    pool(f, QI, 10)
    f.foe_hits(20, "SLASHING")
    assert f.me.resources[QI] == 10
    hp = f.me.current_hp + f.me.temporary_hp
    f.foe_hits(24, "FIRE")
    assert f.me.resources[QI] == 8 and hp - f.me.current_hp - f.me.temporary_hp <= 12


def test_missing_step_teleports_out_of_the_attack():
    f = fight("missing-step-technique", qi=10)
    pool(f, QI, 10)
    hp, f.e.state.current_actor_id, f.foe.action_available = f.me.current_hp, FOE, True
    script(f.e, (15, 4))
    use(f.e, "Unarmed Strike", ME, actor_id=FOE)
    assert f.me.resources[QI] == 7 and f.me.current_hp == hp


@pytest.mark.parametrize("squares,bonus", [(1, 0), (2, 4)])
def test_sword_line_needs_ten_feet_and_works_once(squares, bonus):
    hits = []
    for iid in (["sword-line-meridian"], ["legacy-karmic-debt"]):
        f = fight(*iid)
        walked(f, squares)
        dealt = []
        for _ in range(2):
            hp = f.foe.current_hp
            f.me.action_available = True
            f.me_hits()
            dealt.append(hp - f.foe.current_hp)
        hits.append(dealt)
    assert [hits[0][0] - hits[1][0], hits[0][1] - hits[1][1]] == [bonus, 0]


def test_poisoned_meridian_spends_two_qi_once_a_turn():
    f = fight("poisoned-meridian-scripture", "tianxia.talent.poison.core_venom_formulas_cultivation_severing_toxin", qi=10)
    pool(f, QI, 10)
    src = source(f, "tianxia.aspect.poison")
    for _ in range(2):
        typed_reactions.on_creature_event(f.e, f.foe, "creature_save_failed", source_id=src, by=f.me, ability="CON")
    assert f.me.resources[QI] == 8 and f.me.reaction_available


def test_blood_furnace_heart_adds_a_benefit_to_blood_pump():
    f = fight("blood-furnace-heart", PUMP)
    pool(f, STAMINA, 12)
    start = len(f.e.events)
    f.foe_hits(f.me.current_hp + 3)
    assert f.me.current_hp == 1
    assert [e.payload["distance_ft"] for e in f.e.events[start:] if e.event_type == "MOVEMENT_COMMITTED"] == [10]


def test_empty_meridian_gives_one_free_phase_flesh():
    f = fight("empty-meridian-refinement", PHASE)
    pool(f, STAMINA, 0)
    took = []
    for _ in range(2):
        f.me.current_hp = f.me.maximum_hp
        f.next_round()
        f.foe_hits(20, source=fist(f))
        took.append(f.me.maximum_hp - f.me.current_hp)
    assert took == [10, 20]


def test_pressure_intensification_reaches_farther_and_marks_twice_on_a_bad_failure():
    for die, marks in ((1, 2), (12, 1)):
        f = fight("legacy-pressure-intensification", PRESSURE, PRESSURE.replace("domain_pressure", "the_mark_goes_deeper"), cl=5)
        pool(f, RESONANCE, 12)
        f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 6})  # 30 feet off: only the wider Domain Pressure reaches it
        f.e.state.current_actor_id = ME
        ready(f.e)
        script(f.e, [die] * 4)
        use(f.e, "Domain Pressure")
        held = next(c for c in f.foe.conditions.values() if c.condition_id.startswith("condition:typed.mark"))
        assert f.me.resources[RESONANCE] == 9 and held.data.get("count", 1) == marks and "frightened" in status(f.foe)


def test_talisman_savant_throws_a_talisman_as_a_bonus_action_for_one_qi():
    f = fight("talisman-savant", EMBER, qi=5)
    pool(f, QI, 5)
    f.e.state.current_actor_id = ME
    ready(f.e)
    name = next(c.display_name for c in f.e.legal_candidates() if "Talisman Savant" in c.display_name)
    script(f.e, [1, 4, 4, 4, 4, 4])
    use(f.e, name)
    assert f.me.resources[QI] == 4 and f.me.action_available and not f.me.bonus_action_available
    assert not any("Talisman Savant" in c.display_name for c in f.e.legal_candidates())


@pytest.mark.parametrize("hidden_first,stamina", [(True, 3), (False, 1)])
def test_breathless_heart_regains_stamina_only_when_hidden(hidden_first, stamina):
    from combat.stealth import HIDDEN

    f = fight("breathless-heart-method")
    pool(f, STAMINA, 1)
    if hidden_first:
        f.e._apply_condition(f.me, HIDDEN, "test", ME, expires_on="UNTIL_REMOVED")
    typed_reactions.on_own_event(f.e, f.me, None, "initiative")
    assert f.me.resources[STAMINA] == stamina


@pytest.mark.parametrize("target,times", [({"temporary_barrier": True}, 3), ({}, 1)])
def test_formation_smasher_triples_unarmed_damage_to_a_barrier_only(target, times):
    wall = {"id": 1, "kind": "crate", "x": 4, "y": 6, "hp": 999, "threshold": 0, **target}
    engine = yard.fight(bundle(["insight.formation-smasher-palm"], actor_id=yard.ME), objects=[wall], foe=(8, 8))
    yard.force_d20(engine, 15, 19)
    before = len(engine.rolls)
    events = yard.use(engine, "Attack an object", "object:map.1")
    assert yard.lost(engine, "object:map.1", events) == times * yard.damage_dice(engine, before) > 0


@pytest.mark.parametrize("pick,dealt,taken", [(None, 0, 24), ("fire", 4, 12), ("cold", 0, 24)])
def test_the_pick_on_the_sheet_sets_the_damage_type(pick, dealt, taken):
    """Elemental Mastery's chosen type: +PB on my fire, and Elemental Fusion Body resists the same type."""
    def ignite(*insights):
        f = Fight(["FIRE_BASE_IGNITE", *insights], cl=10, picks={"insight.elemental-mastery": pick} if pick else None)
        script(f.e, [15] + [5] * 20)
        before = f.foe.current_hp
        f.me_uses(next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Ignite")), FOE)
        return f, before - f.foe.current_hp

    f, more = ignite("insight.elemental-mastery", "insight.elemental-fusion-body")
    assert more - ignite()[1] == dealt
    before = f.me.current_hp + f.me.temporary_hp
    f.foe_hits(24, "FIRE")
    assert before - f.me.current_hp == taken


def test_qi_devourer_cannot_take_more_than_the_fallen_creatures_level():
    f = fight("qi-devourer", foe_cl=1)
    pool(f, QI, 1)
    f.foe.current_hp = 1
    f.me_hits()
    assert f.me.resources[QI] == 2  # the sparring foe is CL 1, below our PB of 4
