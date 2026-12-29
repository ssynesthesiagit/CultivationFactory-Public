"""Shared rules behind the Insights, each checked once through a real Insight or a bare effect row."""
from types import SimpleNamespace

import pytest

from combat import concentration, event_filters, factory_compiler, life_state, posture, senses, speech, typed_executor, typed_reactions, unmaking, zones
from tests.foundation_fight import ALLY, FOE, ME, Fight
from tests.h1_support import mechanics, script

QI = "resource:core.qi"
UNTIL = {"duration": "until_removed", "applies_to": "target"}
FORCE = "tianxia.talent.force."
WHIP, STEP = "tianxia.talent.water.living_current_water_pressure#water_whip", "tianxia.talent.lightning.lightning_god_body_flash_step#flash_step"


def fight(*insights, extra=(), cl=20, primary="Qi", **kw):
    f = Fight([*("insight." + name for name in insights), *extra], cl=cl, primary=primary, **kw)
    f.foe.armor_class = 1
    typed_reactions.on_event(f.e, {"kind": "initiative", "actor": f.me, "subject": f.me})
    return f


def aspect(name, count=1, has=""):
    """The first abilities of an Aspect whose record holds these words."""
    return [key for key, row in mechanics().items() if row.get("aspect_id") == "tianxia.aspect." + name and has in str(row)][:count]


def told(f, kind, actor, subject, **more):
    typed_reactions.on_event(f.e, {"kind": kind, "actor": actor, "subject": subject, "source_id": "x", **more})


def run(f, who, *effects):
    """These rows on this creature, from the character's own first action."""
    action, target = next(a for a in f.e.action_catalog.values() if a.owner_id == ME), f.e.state.actors[who]
    typed_executor.run_effects(typed_executor.Context(f.e, f.me, action, None, {"numbers": {"pb": 4, "save_dc": 15, "cl": 20}}, [target], target, {}), list(effects))


def sources(f):
    """What each of the character's own abilities is: the action's id and its record."""
    return [(a.source_definition_id, a.parameters["typed"]) for a in f.e.action_catalog.values() if a.owner_id == ME and (a.parameters.get("typed") or {}).get("source")]


def rule(f, who, name, value, by=ME):
    f.e._apply_condition(f.e.state.actors[who], "condition:typed.state." + name, "test:" + name, by, expires_on="UNTIL_REMOVED",
                         data={"rule": value, "label": name, "numbers": {"cl": 10, "pb": 4, "save_dc": 15}})


def test_death_is_put_off_until_the_next_turn():
    """The rule "returns_from_death": the bearer is back with 1 Hit Point when its next turn comes, and only once."""
    f = fight("wheel-refuses-the-end")
    seen = []
    for _ in range(2):
        f.me.current_hp = 0
        life_state.die(f.e, f.me, "test", "test")
        for _turn in range(3):
            f.e.end_turn()
        seen.append(f.me.current_hp)
    assert seen == [1, 0]


def test_a_held_place_refuses_only_what_it_names_and_only_once():
    """anchored: "only", "check" and "once"."""
    f = fight("void-touched-core")
    script(f.e, [20] * 9)
    assert [typed_reactions.anchor_holds(f.e, f.me, f.foe, what) for what in ("moved", "teleported", "teleported")] == [False, True, False]


def test_a_spotter_and_a_seen_shout():
    """"spotter": an ally that sees the creature tells its place. "seen_shouts": a deaf ally that sees the speaker takes a Shout in."""
    f = fight(extra=[WHIP], cl=4)
    f.e._apply_condition(f.me, "condition:blinded", "test", FOE, expires_on="UNTIL_REMOVED")
    f.foe.position = f.foe.position.model_copy(update={"x": f.me.position.x + 13})  # too far to be heard
    before = senses.pinpoints(f.e, f.me, f.foe)
    rule(f, ME, "listening", {"spotter": "eyes"})
    rule(f, ALLY, "eyes", {})
    assert (before, senses.pinpoints(f.e, f.me, f.foe)) == (False, True)
    shout, typed = sources(f)[0]
    f._give(ALLY, {"type": "condition", "condition": "deafened", **UNTIL})
    f.e._remove_condition(f.me, "condition:blinded", "test")
    deaf = speech.can_hear_from(f.e, f.me, f.ally, shout)
    rule(f, ME, "voice", {"seen_shouts": [typed["source"]]})
    assert (deaf, speech.can_hear_from(f.e, f.me, f.ally, shout)) == (False, True)


def test_a_failed_escape_is_an_event_of_the_holder():
    f = fight("unyielding-grip")
    f._give(FOE, {"type": "condition", "condition": "grappled", **UNTIL})
    hp = f.foe.current_hp
    for _ in range(2):  # once a turn
        posture.stayed_held(f.e, f.foe, list(f.foe.conditions.values()), "test")
    assert hp - f.foe.current_hp == 4


def test_a_kept_concentration_is_paid_in_hit_points():
    """A rewrite of the Concentration save for one kind of technique, paid with PB × CL Hit Points."""
    f = fight("vessel-body-scripture", extra=["IMBUEMENT_BASE_PLACE_MANDATE"])
    source = next(source for source, _typed in sources(f) if "PLACE_MANDATE" in source)
    f.e._start_concentration(f.me, source)
    f.me.maximum_hp, f.me.current_hp = 400, 300
    script(f.e, [1] * 20)
    f.e._concentration_check(f.me, 60)
    assert f.me.current_hp == 300 - 4 * 20 and concentration.sources(f.me)


@pytest.mark.parametrize("cost, paid", [(1, 1), (3, 2), (4, 4)])
def test_a_cheaper_technique_has_a_floor_and_a_ceiling(cost, paid):
    """cost_plus "least", "up_to", "aspects" and "pools"."""
    f = fight("legacy-qi-efficiency", extra=aspect("fire", 1, "'action'"))
    source = next(source for source, typed in sources(f) if typed.get("aspect"))
    assert dict(f.e.effective_costs(f.me, source, [(QI, cost)])) == {QI: paid}
    assert dict(f.e.effective_costs(f.me, "test:other", [(QI, cost)])) == {QI: cost}


@pytest.mark.parametrize("doubled, lost", [(False, 20), (True, 16)])
def test_a_reduction_that_stands_in_for_a_second_resistance(doubled, lost):
    """"beside_resistance": the reduction counts only when Resistance comes from elsewhere as well."""
    f = fight("furnace-core-survivor")
    if doubled:
        run(f, ME, {"type": "resistance", "damage_types": ["fire"], **UNTIL})
    hp = f.me.current_hp
    f.foe_hits(40, "FIRE")
    assert hp - f.me.current_hp == lost


def test_a_free_slot_for_one_aspect():
    """"free_concentration": one technique of the named Aspect takes no slot."""
    fire, water = aspect("fire")[0], aspect("water")[0]
    f = fight(extra=[fire, water])
    source = next(source for source, typed in sources(f) if typed["source"] == fire)
    f.e._start_concentration(f.me, source)
    room = concentration.limit(f.e, f.me)
    rule(f, ME, "node", {"free_concentration": "tianxia.aspect.fire"})
    assert concentration.limit(f.e, f.me) == room + 1


def test_points_are_poured_into_another():
    f = fight()
    f.me.resources[QI], f.ally.resources[QI] = 9, 0
    room = f.ally.resource_maximums[QI]
    run(f, ALLY, {"type": "pour_cp", "applies_to": "target", "most": 5})
    given = min(5, room)
    assert (f.me.resources[QI], f.ally.resources[QI]) == (9 - given, given)


def test_an_option_only_for_abilities_that_roll():
    """upgrades "target_requires": {"rolls"}, and the added option "dc_plus"."""
    music = [key for key in mechanics() if (mechanics()[key].get("aspect_id") or "") == "tianxia.aspect.music" and "+" not in key][:12]
    f = fight("spirit-instrument", extra=music)
    offered, dcs = {}, {}
    for a in f.e.action_catalog.values():
        typed = a.parameters.get("typed") or {}
        if a.owner_id == ME and typed.get("aspect") == "tianxia.aspect.music":
            raised = "save DC +1" in a.display_name or "+1 save DC" in a.display_name or "DC" in a.display_name
            offered.setdefault(typed["source"], set()).add(raised)
            dcs.setdefault(raised, set()).add(typed["numbers"]["save_dc"])
    rolls = {source for source in offered if any(f"'type': '{kind}'" in str(mechanics()[source]) for kind in ("save", "attack"))}
    assert {source for source, raised in offered.items() if True in raised} <= rolls
    assert min(dcs[True]) == min(dcs[False]) + 1


@pytest.mark.parametrize("aspect_of, wisdom, dc", [("CHAINS_BASE", 6, 20), ("CHAINS_BASE", 1, None), ("tianxia.talent.water", 6, None)])
def test_another_ability_score_for_one_aspect(aspect_of, wisdom, dc):
    """attack_abilities.json with "attack_kind": "technique": the better score counts, for the Aspect's techniques alone."""
    source = next(key for key in mechanics() if key.startswith(aspect_of))
    action = SimpleNamespace(source_definition_id=source, model_copy=lambda update: SimpleNamespace(**update), parameters={"typed": {"source": source, "numbers": {"save_dc": 16, "key_mod": 2, "attack_bonus": 8}}})
    changed = factory_compiler.aspect_numbers(action, {"owned_ids": {"insight.soul-shackles"}, "mods": {"WIS": wisdom}, "pb": 6})
    assert (changed and changed.parameters["typed"]["numbers"]["save_dc"]) == dc


def test_an_ability_that_moves_its_user():
    """The event filter "moves"."""
    f = fight(extra=[WHIP, STEP])
    moved = {typed["source"]: event_filters.fits(f.e, f.me, {"moves": True}, {"kind": "technique_used", "actor": f.me, "subject": f.me, "source_id": source})
             for source, typed in sources(f)}
    assert (moved[WHIP], moved[STEP]) == (False, True)


def test_a_death_save_without_advantage_and_an_erased_failure():
    """death_save_now "plain"."""
    f = fight()
    f.ally.current_hp, f.ally.life_state = 0, "DYING"
    life_state.add_failed_death_save(f.e, f.ally, "test")
    run(f, ALLY, {"type": "death_save_now", "applies_to": "target", "result": "erase"})
    assert life_state._record(f.ally)["bad"] == 0
    script(f.e, [3, 17, 17])  # with Advantage the 17 would count
    run(f, ALLY, {"type": "death_save_now", "applies_to": "target", "plain": True})
    assert life_state._record(f.ally)["bad"] == 1


def test_an_overdraw_goes_deeper():
    f = fight("the-hand-that-pays")
    before = unmaking._deeper(SimpleNamespace(actor=f.me))
    rule(f, ME, "pays", {"overdraw_more": {"dice": 2, "strain": 1}})
    assert (before, unmaking._deeper(SimpleNamespace(actor=f.me))) == ({"dice": 0, "strain": 0}, {"dice": 2, "strain": 1})


def test_a_terrain_that_spares_a_creature():
    """"unharmed_by" also names what kind of ground an area is."""
    f = fight()
    ground = SimpleNamespace(owner_id=ME, trigger_profile={"name": "Pool", "terrain": ["molten terrain"]})
    before = zones.unharmed_by(ground, f.ally)
    rule(f, ALLY, "spared", {"unharmed_by": ["molten terrain"]})
    assert (before, zones.unharmed_by(ground, f.ally)) == (False, True)


def test_an_area_that_spares_its_makers_side_comes_to_rest():
    """The area itself gives the protection from what else it does: two allies in it keep that, and nothing flickers."""
    f = fight(extra=["tianxia.talent.dark.court_of_endless_night_darkness_domain#domain"])
    f.ally.position = f.me.position.model_copy(update={"y": f.me.position.y + 2})
    f.me_uses("Court of Endless Night")
    zones.sync_inside(f.e)
    held = [sorted(str((c.data or {}).get("name")) for c in who.conditions.values() if c.condition_id == zones.ZONE_EFFECT) for who in (f.me, f.ally)]
    assert held == [["Clearsight"], ["Clearsight"]], held


@pytest.mark.parametrize("row, ability", [({"type": "forced_movement", "distance_ft": 10}, "WIS"), ({"type": "condition", "condition": "prone"}, "WIS"),
                                          ({"type": "condition", "condition": "blinded"}, "STR")])
def test_another_save_against_named_harm(row, ability):
    """The state rule "save_with": only when the failed save would bring one of the named things."""
    f = fight()
    rule(f, FOE, "rooted", {"save_with": {"use": "WIS", "for": ["STR"], "against": ["forced_movement", "prone"]}})
    run(f, FOE, {"type": "save", "ability": "STR", "dc": 15, "on_fail": [{**row, "applies_to": "target"}]})
    assert ability in str([event.payload for event in f.e.events if event.event_type == "SAVE_ROLLED"][-1])


def test_a_hit_point_cost_is_lowered_but_never_waived():
    f = fight()
    paid = []
    for amount in (10, 2):
        rule(f, ME, "thrifty", {"hp_cost_less": "pb"})
        hp = f.me.current_hp
        run(f, ME, {"type": "hp_cost", "applies_to": "self", "amount": amount})
        paid.append(hp - f.me.current_hp)
    assert paid == [6, 1]


def test_the_lowest_soak_die_counts_as_its_highest():
    f = fight("legacy-adamantine-breath")
    held = lambda: any((c.data or {}).get("soak_top") for c in f.me.conditions.values())
    roll = SimpleNamespace(dice=[2, 7])
    assert held() and typed_reactions._soaked(f.e, f.me, roll, 10, "test") == 17 and not held()


def test_whoever_is_moved_by_an_enemy_goes_back():
    """The event "teleported_another" and a teleport to the "cell" where it began, past an area that has no rule against it."""
    f = fight("anchored-soul", extra=["tianxia.talent.music.battle_cadence_while_keeping_the_measure_0_cp"])
    f.me_uses("Keep the Measure: March")
    assert any("rule" not in row for zone in zones.typed_zones(f.e) for row in zone.trigger_profile["inside"])
    f.e.typed_ask_reactors = set()
    start = f.me.position
    told(f, "teleported_another", f.foe, f.me, **{"from": start.model_copy(update={"y": start.y + 3})})
    assert f.me.position.y == start.y + 3


def test_a_critical_hit_on_an_ally_becomes_a_hit():
    """The moment "ally_critical_hit", for an ally beside another."""
    f = fight("iron-captain", extra=["WARLEADER_BASE_SET_THE_STANDARD"])
    f.me.resources[next(pool for pool in f.me.resources if pool.endswith("momentum_mark"))] = 1
    beside = typed_reactions.offer_critical_hit(f.e, f.foe, f.ally)
    f.ally.position = f.me.position.model_copy(update={"y": f.me.position.y + 4})
    assert (beside, typed_reactions.offer_critical_hit(f.e, f.foe, f.ally)) == (False, True)


@pytest.mark.parametrize("version, first, more", [("version.force.returning_wave_scripture", 0, 4), (None, 1, 0)])
def test_a_version_makes_a_reaction_free_once_and_adds_to_what_is_stored(version, first, more):
    """Otherwise a Reaction asks its full price whatever makes it cheaper, and "+PB stored" empties the whole store."""
    f = Fight([FORCE + "kinetic_reservoir_unbroken_brace_rebounding_passage", "TAL_FORCE_COUNTERPRESSURE", "TAL_FORCE_IMPACT", *filter(None, [version])], qi=20, cl=10)
    for spent in (first, first + 1):
        f.foe_hits(24, "SLASHING", who=ME)
        assert f.pool("qi") == 20 - spent
        f.next_round()
    f.foe_hits(24, "SLASHING", who=ME)
    stored = next(c.data["holds"] for c in f.me.conditions.values() if c.condition_id.endswith("kinetic_reservoir"))
    f.me_uses("Impact: Melee", target=FOE)
    assert [e.payload["hp_damage"] for e in f.e.events if e.event_type == "DAMAGE_COMMITTED" and e.source_definition_id.endswith("#kinetic_reservoir")] == [stored + more]


def test_a_version_spares_allies_in_an_area():
    """Otherwise Hearth Flame gives up its bigger dice for nothing: its fire burns friends as before."""
    f = Fight(["FIRE_BASE_CONFLAGRATION", "version.fire.hearth_flame"], qi=20, cl=10)
    f.me_uses(next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(f"Conflagration at {f.foe.position.x},{f.foe.position.y}")))
    assert f.ally.current_hp == f.ally.maximum_hp and f.foe.current_hp < f.foe.maximum_hp


def test_what_changes_an_ability_one_lacks_changes_no_other():
    """Otherwise a version of Darkness without its areas gets the area's augments on "Hide in Darkness", and some of its fights cannot begin."""
    f = Fight(["TAL_DARK_MELD", "version.dark.meld_into_dark", "TAL_DARK_HIDE_IN_DARKNESS", "tianxia.talent.dark.darkness_augments_utility"], cl=8)
    names = {row.display_name for row in f.e.action_catalog.values()}
    assert "Meld: Hide in Darkness" in names and not [name for name in names if "Greater Darkness" in name or "Directional Darkness" in name]
