"""Action cost alternatives (fix/action-cost-alternatives, hunt 3 bug 2).

"Cost: 12 Stamina or 12 CP" (Monkey Style's Great Sage Equal to Heaven, and 82 more actions, bonus actions and reactions) is paid in
ONE of the printed ways.  ``_costs`` used to read only the first, so a character without that pool -- Jia Fengshan (Qi), Jiang Xi
(Resonance), Shi Xunyun -- got a row it could never pay and forced fight F3-07 offered only END_TURN.  The compiler now reads every
printed way: the character pays in whichever it holds pools for.  A character that holds the pools for more than one way gets one row
per way (the first printed way keeps the ability's name and id, the others are suffixed "(12 Qi)", "(2 Stamina)", "(Martial Focus)"
like the modifier rows of test_cost_alternatives.py), because the engine pays a row's costs all together and a row cannot choose
between pools when it is used; a character with one pool, or whose ways all cost the same there, still gets one row.

The modifiers K left out are covered at the bottom: a Martial-Focus-only "2 Spear Resource or expend Martial Focus" (Army-Breaking
Thrust, Pinning Strike) and an extra-CP-only "spend 1 Stamina or 1 CP" (Nullifying Strike).
"""

import re

import pytest

from tests.test_cost_alternatives import (AXE_KIT, AXES, FAIL, QI_ONLY, QI_STAMINA, STAMINA_ONLY, SWORD, _bundle, _costs, _engine,
                                          _legal, _pay)

MONKEY, VOID, SPEAR = "tianxia.aspect.monkey_style", "tianxia.aspect.void", "tianxia.aspect.spear"
RESONANCE_ONLY = {"name": "Resonance", "maximum": 40}
SPEAR_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.qiang", "name": "Qiang (Spear)", "quantity": 1}]}}
POOLS = ("qi", "stamina", "resonance", "martial_focus")

GREAT_SAGE_KEY, GREAT_SAGE = "tianxia.talent.monkey_style.great_sage_equal_to_heaven_sovereign_form", "Great Sage Equal to Heaven"
GREAT_SAGE_QI = GREAT_SAGE + " (12 Qi)"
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


@pytest.mark.parametrize("primary,pool", [(QI_ONLY, "qi"), (STAMINA_ONLY, "stamina"), (RESONANCE_ONLY, "resonance")],
                         ids=["qi-only", "stamina-only", "resonance-only"])
def test_great_sage_is_legal_and_paid_in_the_pool_a_single_pool_character_holds(primary, pool):
    """"12 Stamina or 12 CP": a Qi or Resonance character has no Stamina, so it pays the 12 CP (hunt 3: it was never legal); a Stamina
    character pays the 12 Stamina.  One pool, one row, no suffix."""
    bundle = _great_sage(primary=primary)
    assert _ways(bundle, GREAT_SAGE) == {GREAT_SAGE: [(pool, 12)]}
    engine = _engine(bundle)
    assert GREAT_SAGE in _legal(engine)
    lost, events = _lost(engine, GREAT_SAGE)
    assert lost == {pool: 12}
    assert {event.payload.get("resource_id", "").split(".")[-1] for event in events} >= {pool}


def test_a_character_with_both_pools_gets_a_row_per_way_and_each_pays_only_its_own():
    """The first printed way (Stamina) keeps the name; the CP way is "(12 Qi)" for a character whose CP is Qi."""
    bundle = _great_sage()
    assert _ways(bundle, GREAT_SAGE) == {GREAT_SAGE: [("stamina", 12)], GREAT_SAGE_QI: [("qi", 12)]}
    assert _lost(_engine(bundle), GREAT_SAGE)[0] == {"stamina": 12}
    assert _lost(_engine(bundle), GREAT_SAGE_QI)[0] == {"qi": 12}


@pytest.mark.parametrize("held,legal", [
    ({}, {GREAT_SAGE, GREAT_SAGE_QI}),
    ({"qi": 0}, {GREAT_SAGE}),
    ({"stamina": 0}, {GREAT_SAGE_QI}),
    ({"qi": 11}, {GREAT_SAGE}),
    ({"stamina": 11}, {GREAT_SAGE_QI}),
    ({"qi": 0, "stamina": 0}, set()),
], ids=["both", "no-qi", "no-stamina", "11-qi", "11-stamina", "neither"])
def test_only_the_ways_the_actor_can_afford_are_legal(held, legal):
    """The menu (and the AI) only ever sees the ways that can be paid now; draining one pool leaves the other way."""
    assert {name for name in _legal(_engine(_great_sage(), **held)) if name.startswith(GREAT_SAGE)} == legal


def test_the_ways_of_one_action_share_its_once_per_rest_use():
    """Great Sage is once per rest: using it in Stamina must not leave the Qi row usable."""
    bundle = _great_sage()
    rows = _costs(bundle)
    counters = {resource for name in (GREAT_SAGE, GREAT_SAGE_QI) for resource, _ in rows[name] if resource.startswith("resource:uses.")}
    assert len(counters) == 1  # one counter for both rows
    engine = _engine(bundle)
    _pay(engine, GREAT_SAGE)
    engine.state.actors["actor:factory.costs"].bonus_action_available = True  # not the bonus action: the rest use
    assert not {name for name in _legal(engine) if name.startswith(GREAT_SAGE)}


# -------------------------------------------------------------------------- a menu action, and ways that name Martial Focus


def _root_hewing(**kw):
    return _bundle(AXES, ["TAL_AXES_HEWING_STRIKE", ROOT_HEWING_KEY], AXE_KIT, **kw)


def test_a_way_that_pays_martial_focus_and_a_pool(monkeypatch):
    """"2 CP, or Expend Focus + 1 CP": the second way is one row costing both."""
    monkeypatch.setattr("combat.terrain_materials.commands", lambda engine, who: True)  # a foe with a standard to sever
    bundle = _bundle(AXES, [SEVER_KEY], AXE_KIT)
    assert _ways(bundle, SEVER) == {SEVER: [("qi", 2)], SEVER + " (Martial Focus + 1 Qi)": [("martial_focus", 1), ("qi", 1)]}
    assert _lost(_engine(bundle), SEVER + " (Martial Focus + 1 Qi)")[0] == {"martial_focus": 1, "qi": 1}
    assert _ways(_bundle(AXES, [SEVER_KEY], AXE_KIT, primary=STAMINA_ONLY), SEVER) == {
        SEVER: [("stamina", 2)], SEVER + " (Martial Focus + 1 Stamina)": [("martial_focus", 1), ("stamina", 1)]}


# ---------------------------------------------------------------------------------------------- reactions and the caps


@pytest.mark.parametrize("primary,pool", [(QI_ONLY, "qi"), (STAMINA_ONLY, "stamina"), (QI_STAMINA, "stamina")],
                         ids=["qi-only", "stamina-only", "both-pools"])
def test_a_reaction_pays_the_first_printed_way_the_character_can(primary, pool):
    """Laughing Theft of Timing is "4 Stamina or 4 CP".  A reaction compiles to one row (combat/typed_reactions.py is not changed):
    a Qi-only character pays 4 CP, one with Stamina pays that, the first printed way."""
    bundle = _bundle(MONKEY, ["tianxia.talent.monkey_style.core_monkey_mastery#laughing_theft_of_timing"], AXE_KIT, primary=primary)
    rows = [row for row in bundle["typed_reactions"] if row["feature_id"] == "tianxia.talent.monkey_style.core_monkey_mastery#laughing_theft_of_timing"]
    assert len(rows) == 1
    assert [(cost["resource_id"].split(".")[-1], cost["amount"]) for cost in rows[0]["costs"] if cost["resource_id"].startswith("resource:core.")] == [(pool, 4)]


DAEMONIC = "tianxia.aspect.daemonic_cultivation"
DAEMONIC_TALENTS = ["TAL_DAEMONIC_CULTIVATION_DAEMONIC_AUGMENT", "TAL_DAEMONIC_CULTIVATION_DEMON_SEED", "tianxia.talent.daemonic_cultivation.hunger_refining_breath_hunger",
                    "tianxia.talent.daemonic_cultivation.parasite_meridian_needle_parasite", "tianxia.talent.daemonic_cultivation.world_devouring_maw_hell_opens_beneath_the_sect_gate",
                    "tianxia.talent.daemonic_cultivation.black_sun_over_the_dantian_corrupt_the_righteous_law"]


def _augmented(bundle):
    """The abilities Daemonic Augment has a variant on (a broad modifier on every eligible family)."""
    return {re.sub(r" \([^)]*\)$", "", name.split(" + ")[0]) for name in _costs(bundle) if " + Daemonic Augment" in name}


def test_a_second_pool_adds_ways_not_abilities_and_the_caps_count_abilities():
    """Daemonic Augment reaches every eligible family (``all_targets``: a broad paid modifier must not be truncated to the three
    strongest).  Which families are augmented must not depend on how many pools the character holds; and the augment lands on every
    way to pay the ability.  Counting rows would let the ways of one ability use up the eight variants each ability may carry."""
    seen = {}
    for label, primary in (("qi", QI_ONLY), ("stamina", STAMINA_ONLY), ("both", QI_STAMINA)):
        bundle = _bundle(DAEMONIC, DAEMONIC_TALENTS, AXE_KIT, primary=primary, cl=15)
        assert all("capped" not in row for row in bundle["modifiers"]), label
        seen[label] = _augmented(bundle)
    assert seen["qi"] == seen["stamina"] == seen["both"] and len(seen["both"]) == 14  # the needle has three buttons
    both = _ways(_bundle(DAEMONIC, DAEMONIC_TALENTS, AXE_KIT, cl=15), "")
    assert both["Demon Seed"] == [("qi", 1)] and both["Demon Seed (1 Stamina)"] == [("stamina", 1)]
    assert both["Demon Seed + Daemonic Augment: Gain PB Temporary HP"] == [("qi", 2)]
    assert both["Demon Seed (1 Stamina) + Daemonic Augment: Gain PB Temporary HP"] == [("stamina", 2)]
    assert both["Hunger-Refining Breath (2 Stamina)"] == [("stamina", 2)]


def test_attacks_printed_cp_or_stamina_get_a_row_per_way():
    """Severing Fate ("15 CP or 15 Stamina", one button per printed cut) and Heaven-Cutting Crescent ("6 CP or 6 Stamina"),
    for each pool setup."""
    talents = ["TAL_SWORD_SEVERING_FATE", "tianxia.talent.sword.core_sword_souls_crescents#heaven_cutting_crescent"]

    def ways(**kwargs):
        rows = _ways(_bundle(SWORD, talents, AXE_KIT, cl=15, **kwargs), "")
        return {name: paid for name, paid in rows.items() if name.startswith(("Severing Fate", "Heaven-Cutting")) and " + " not in name}

    for primary, pool in ((QI_ONLY, "qi"), (STAMINA_ONLY, "stamina")):
        one = ways(primary=primary)
        assert one.pop("Heaven-Cutting Crescent") == [(pool, 6)]
        assert one and all(paid == [(pool, 15)] for paid in one.values())
    both = ways()
    assert both.pop("Heaven-Cutting Crescent") == [("qi", 6)] and both.pop("Heaven-Cutting Crescent (6 Stamina)") == [("stamina", 6)]
    qi = {name: paid for name, paid in both.items() if " (15 Stamina)" not in name}
    stamina = {name.replace(" (15 Stamina)", ""): paid for name, paid in both.items() if name not in qi}
    assert qi and qi.keys() == stamina.keys()
    assert all(paid == [("qi", 15)] for paid in qi.values()) and all(paid == [("stamina", 15)] for paid in stamina.values())


# ------------------------------------------------------------------------------------------- the leftovers from K's modifiers


def test_nullifying_strike_is_paid_2_cp_or_2_stamina_on_every_pressure():
    """Every Void Pressure x Nullifying Strike action keeps both printed prices."""
    two = _ways(_bundle(VOID, ["tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#nullifying_strike"], AXE_KIT), "Void Needle")
    rows = {name: paid for name, paid in two.items() if " + Nullifying Strike" in name and "(at a wall)" not in name}
    groups = {}
    for name, paid in rows.items():
        groups.setdefault(re.sub(r" \(2 Stamina\)$", "", name), []).extend(map(tuple, [paid]))
    assert set(groups) == {f"Void Needle: {pressure} + Nullifying Strike"
                           for pressure in ("Empty Vitality", "Cost Lock", "Unsettle Invisibility")}
    assert all(sorted(ways) == [(("qi", 2),), (("stamina", 2),)] for ways in groups.values()), groups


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
