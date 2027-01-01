"""An ability with more than one printed way to pay: "Cost: 12 Stamina or 12 CP" (Monkey Style's Great Sage Equal to Heaven).

It is paid in ONE of the printed ways. Ways that differ only in the pool of Cultivation Points are one row, paid from the pool
picked for it (combat/paying.py, tests/test_powering_path.py); a way that pays something else besides, such as Martial Focus,
is a row of its own, "(Martial Focus)", like the modifier rows of test_cost_alternatives.py.
"""

import pytest

from tests.test_cost_alternatives import (AXE_KIT, AXES, FAIL, QI_ONLY, QI_STAMINA, STAMINA_ONLY, SWORD, _bundle, _engine,
                                          _legal, _pay)

MONKEY, VOID, SPEAR = "tianxia.aspect.monkey_style", "tianxia.aspect.void", "tianxia.aspect.spear"
RESONANCE_ONLY = {"name": "Resonance", "maximum": 40}
SPEAR_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.qiang", "name": "Qiang (Spear)", "quantity": 1}]}}
POOLS = ("qi", "stamina", "resonance", "martial_focus")

GREAT_SAGE_KEY, GREAT_SAGE = "tianxia.talent.monkey_style.great_sage_equal_to_heaven_sovereign_form", "Great Sage Equal to Heaven"
ROOT_HEWING_KEY = "tianxia.talent.axes.sever_the_standard_root_hewing_passage_authority_utility"
SEVER_KEY, SEVER = "tianxia.talent.axes.sever_the_standard_root_hewing_passage_authority_utility", "Fu (Short Axe) attack: Sever the Standard"


def _paid(costs):
    """[(pool, amount)] of a row's costs, without the once-per-rest use counter."""
    return [(resource.split(".")[-1], amount) for resource, amount in costs if resource.startswith("resource:core.")]


def _ways(bundle, prefix):
    """Every declared or selected hit-time price, keeping alternative coverage."""
    return {row["display_name"]: _paid([*row["costs"], *(
        cost for selection in (row["parameters"].get("typed", {}).get("attack_modifier_selected") or {}).values()
        for cost in selection["payment"])])
        for row in bundle["action_catalog"] if row["display_name"].startswith(prefix)}


def _lost(engine, name):
    """Use ``name``; the pools the actor lost (its once-per-rest counter left out), and the RESOURCE_SPENT events."""
    lost, events, _ = _pay(engine, name)
    return {pool: amount for pool, amount in lost.items() if pool in POOLS}, events


def _great_sage(**kw):
    return _bundle(MONKEY, [GREAT_SAGE_KEY], AXE_KIT, **kw)


# ------------------------------------------------------------------------------------ a pool the first way does not name


@pytest.mark.parametrize("primary,pool", [(QI_ONLY, "qi"), (STAMINA_ONLY, "stamina"), (RESONANCE_ONLY, "resonance"), (QI_STAMINA, "qi")],
                         ids=["qi-only", "stamina-only", "resonance-only", "both"])
def test_great_sage_is_legal_and_paid_in_the_pool_the_character_holds(primary, pool):
    """"12 Stamina or 12 CP": a Qi or Resonance character has no Stamina, so it pays the 12 CP; one row, whatever it holds."""
    bundle = _great_sage(primary=primary)
    assert _ways(bundle, GREAT_SAGE) == {GREAT_SAGE: [(pool, 12)]}
    engine = _engine(bundle)
    assert GREAT_SAGE in _legal(engine)
    lost, events = _lost(engine, GREAT_SAGE)
    assert lost == {pool: 12}
    assert {event.payload.get("resource_id", "").split(".")[-1] for event in events} >= {pool}


# -------------------------------------------------------------------------- a menu action, and ways that name Martial Focus


def _root_hewing(**kw):
    return _bundle(AXES, ["TAL_AXES_HEWING_STRIKE", ROOT_HEWING_KEY], AXE_KIT, **kw)


def test_a_way_that_pays_martial_focus_and_a_pool(monkeypatch):
    """"2 CP, or Expend Focus + 1 CP": the second way is one row costing both."""
    monkeypatch.setattr("combat.terrain_materials.commands", lambda engine, who: True)  # a foe with a standard to sever
    bundle = _bundle(AXES, [SEVER_KEY], AXE_KIT)
    assert _ways(bundle, SEVER) == {SEVER: [("qi", 2)], SEVER + " (Martial Focus + 1 CP)": [("martial_focus", 1), ("qi", 1)]}
    assert _lost(_engine(bundle), SEVER + " (Martial Focus + 1 CP)")[0] == {"martial_focus": 1, "qi": 1}
    assert _ways(_bundle(AXES, [SEVER_KEY], AXE_KIT, primary=STAMINA_ONLY), SEVER) == {
        SEVER: [("stamina", 2)], SEVER + " (Martial Focus + 1 Stamina)": [("martial_focus", 1), ("stamina", 1)]}


# ---------------------------------------------------------------------------------------------- reactions and the caps


@pytest.mark.parametrize("primary,pool", [(QI_ONLY, "qi"), (STAMINA_ONLY, "stamina"), (QI_STAMINA, "qi")],
                         ids=["qi-only", "stamina-only", "both-pools"])
def test_a_reaction_pays_the_printed_way_the_character_can(primary, pool):
    """Laughing Theft of Timing is "4 Stamina or 4 CP"."""
    bundle = _bundle(MONKEY, ["tianxia.talent.monkey_style.core_monkey_mastery#laughing_theft_of_timing"], AXE_KIT, primary=primary)
    rows = [row for row in bundle["typed_reactions"] if row["feature_id"] == "tianxia.talent.monkey_style.core_monkey_mastery#laughing_theft_of_timing"]
    assert len(rows) == 1
    assert [(cost["resource_id"].split(".")[-1], cost["amount"]) for cost in rows[0]["costs"] if cost["resource_id"].startswith("resource:core.")] == [(pool, 4)]


DAEMONIC = "tianxia.aspect.daemonic_cultivation"
DAEMONIC_TALENTS = ["TAL_DAEMONIC_CULTIVATION_DAEMONIC_AUGMENT", "TAL_DAEMONIC_CULTIVATION_DEMON_SEED", "tianxia.talent.daemonic_cultivation.hunger_refining_breath_hunger",
                    "tianxia.talent.daemonic_cultivation.parasite_meridian_needle_parasite", "tianxia.talent.daemonic_cultivation.world_devouring_maw_hell_opens_beneath_the_sect_gate",
                    "tianxia.talent.daemonic_cultivation.black_sun_over_the_dantian_corrupt_the_righteous_law"]


@pytest.mark.parametrize("aspect,talents", [
    (DAEMONIC, DAEMONIC_TALENTS),  # "1 CP or 1 Stamina" added to what is used
    (SWORD, ["TAL_SWORD_SEVERING_FATE", "tianxia.talent.sword.core_sword_souls_crescents#heaven_cutting_crescent"]),  # attacks
    (VOID, ["tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#nullifying_strike"]),  # added to an attack
], ids=["augments", "attacks", "added to an attack"])
def test_a_second_pool_adds_no_rows_and_pays_the_same(aspect, talents):
    qi, both = (_ways(_bundle(aspect, talents, AXE_KIT, primary=primary, cl=15), "") for primary in (QI_ONLY, QI_STAMINA))
    assert {name.replace(" Qi)", " CP)"): paid for name, paid in qi.items()} == both


def test_optional_augment_spends_only_the_chosen_price():
    from tests.foundation_fight import Fight, picking

    fight = Fight(DAEMONIC_TALENTS[:1], qi=5, cl=15)
    with picking("Gain PB Temporary HP"):
        fight.me_hits()
    assert fight.pool("qi") == 4 and fight.me.temporary_hp == 4


# ------------------------------------------------------------------------------------------- the leftovers from K's modifiers


ARMY_BREAKING, PINNING = "Spear Thrust: Push Target + Army-Breaking Thrust: ", "Spear Thrust: Push Target + Pinning Strike: "


@pytest.mark.parametrize("primary,pool", [(QI_STAMINA, "qi"), (QI_ONLY, "qi"), (STAMINA_ONLY, "stamina")], ids=["both-pools", "qi-only", "stamina-only"])
def test_the_spear_modifiers_can_be_paid_with_martial_focus_instead_of_the_spear_resource(primary, pool):
    """"Cost: 2 Spear Resource or expend Martial Focus" (Army-Breaking Thrust; 1 for Pinning Strike): a Martial-Focus-only modifier that
    was paid in CP only, so a character out of CP could never use it.  Every option row now has a "(Martial Focus)" twin."""
    bundle = _bundle(SPEAR, ["tianxia.talent.spear.charges_nets_spear_light#army_breaking_thrust", "tianxia.talent.spear.pinning_strike_1_turn_on_spear_hit_1_resource_or_focus"], SPEAR_KIT, primary=primary)
    for prefix, amount in ((ARMY_BREAKING, 2), (PINNING, 1)):
        rows = _ways(bundle, prefix)
        focus = {name: paid for name, paid in rows.items() if name.endswith(" (Martial Focus)")}
        cp = {name: paid for name, paid in rows.items() if name not in focus}
        assert focus and len(focus) == len(cp)
        assert all(paid == [("martial_focus", 1)] for paid in focus.values())
        assert all(paid == [(pool, amount)] for paid in cp.values())
        assert {name[:-len(" (Martial Focus)")] for name in focus} == set(cp)


def test_each_way_of_pinning_strike_spends_that_way_only():
    bundle = _bundle(SPEAR, ["tianxia.talent.spear.pinning_strike_1_turn_on_spear_hit_1_resource_or_focus"], SPEAR_KIT, dc=FAIL)
    name = PINNING + "Reduce Speed"
    assert _lost(_engine(bundle), name)[0] == {"qi": 1}
    assert _lost(_engine(bundle), name + " (Martial Focus)")[0] == {"martial_focus": 1}
    for empty in (dict(qi=0, stamina=0), dict(martial_focus=0)):
        assert {n for n in _legal(_engine(bundle, **empty)) if n.startswith(name)} == {name, name + " (Martial Focus)"}


def test_who_is_felled_by_the_answer_to_an_act_has_nothing_left_to_pay(monkeypatch):
    """The answer to a Bonus Action drops the one who acts: the act is over, and only the end of the turn is left."""
    from combat import life_state, prepared_attack
    from tests.foundation_fight import Fight

    fight = Fight(["tianxia.talent.monkey_style.core_monkey_mastery"], cl=10)

    def felled(engine, actor, *_args):
        actor.current_hp = 0
        engine._defeat(actor, "test:answer")
        return False
    monkeypatch.setattr(life_state, "zero_hp", lambda *_args, **_kwargs: "DYING")
    monkeypatch.setattr(prepared_attack, "act_begins", felled)
    fight.me_uses("Capering Footwork")
    assert [c.display_name for c in fight.e.legal_candidates()] == ["End inactive turn"]


def test_an_act_is_paid_for_before_anybody_answers_its_beginning(monkeypatch):
    """Whoever answers the beginning of its own act (a save against what interrupts it) no longer has the points the act costs."""
    from combat import prepared_attack

    held = []

    def answered(_engine, actor, *_args):
        held.append((actor.bonus_action_available, actor.resources["resource:core.qi"]))
        return True
    monkeypatch.setattr(prepared_attack, "act_begins", answered)
    engine = _engine(_great_sage(primary=QI_ONLY))
    before = next(iter(engine.state.actors.values())).resources["resource:core.qi"]
    assert _lost(engine, GREAT_SAGE)[0] == {"qi": 12} and held == [(False, before - 12)]
