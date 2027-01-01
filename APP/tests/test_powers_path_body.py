"""Body Refining: the shared engine rules its features were built on, one test per rule."""

from combat.factory_compiler import compile_character
from combat.movement_paths import resolve as force_path
from combat.paid_relocation import activation, transaction
from combat.typed_executor import level
from combat.typed_reactions import on_event, on_forced_movement
from tests.foundation_fight import Fight
from tests.h1_support import FOE, ME, duel, sheet

FEATURE = "tianxia.path.body_refining.feature."
TEMPERING = FEATURE + "core_tempering_expression"
STAMINA = "resource:core.stamina"
POISONED = "condition:typed.poisoned"


def _fight(*names, cl=10, expression=None, **kw):
    picks = {"picks": {TEMPERING: expression}} if expression else {}
    return Fight([FEATURE + name for name in names], cl=cl, primary="Stamina", stamina=kw.pop("stamina", 20), body_key="STR", loud=False, **picks, **kw)


def _attacked(fight, damage):
    """The foe's attack inside its own transaction, as in play: what was paid to answer it is announced."""
    with transaction(fight.e, fight.foe, "test:attack"):
        fight.foe_hits(damage)


def _spend(fight):
    """One Stamina paid through its own activation, as any ability pays."""
    with transaction(fight.e, fight.me, "test:turn"), activation(fight.e, fight.me, "test:spend"):
        fight.e._spend_resource(fight.me, STAMINA, 1, "test:spend")


def _has(fight, name):
    return any(c.condition_id.endswith("." + name) for c in fight.me.conditions.values())


def test_a_payment_is_an_event_that_rows_answer():
    """Blood-Furnace: "when you spend Stamina" heals a wounded body, gives temporary HP to a whole one, once a turn."""
    for cl, hp, healed, temp in ((10, 30, 4, 0), (10, None, 0, 4), (17, 30, 8, 0)):
        fight = _fight("core_tempering_expression", "stamina_guard", cl=cl, expression="blood_furnace")
        fight.me.current_hp = hp or fight.me.maximum_hp
        before = fight.me.current_hp
        _spend(fight)
        assert fight.me.current_hp - before == healed and fight.me.temporary_hp == temp, (cl, hp)
        _spend(fight)
        assert fight.me.current_hp - before == healed and fight.me.temporary_hp == temp, "once a turn"


def test_a_pool_spent_to_zero_is_one_level_of_exhaustion():
    """The printed 0 CP rule: above 0 to exactly 0 gives a level, and again after the pool is refilled and emptied."""
    fight = _fight("stamina_guard")
    for held, levels in ((2, 0), (None, 1), (1, 2)):
        fight.me.resources[STAMINA] = held or fight.me.resources[STAMINA]
        _spend(fight)
        assert level(fight.me) == levels, held
    fight.e._apply_condition(fight.me, "condition:typed.state.steady", "test:needle", FOE, expires_on="UNTIL_REMOVED",
                             data={"rule": {"spares_empty_pool": True}})
    for levels in (2, 3):  # a state that spares it works once
        fight.me.resources[STAMINA] = 1
        _spend(fight)
        assert level(fight.me) == levels


def test_a_row_can_end_only_what_its_source_level_allows():
    """Blood-Furnace at 17 also stops Bleeding from a source of its level or lower, not from a higher one."""
    for source_cl, stops in ((5, True), (19, False)):
        fight = _fight("core_tempering_expression", cl=17, expression="blood_furnace")
        fight.me.current_hp = 30
        fight.e._apply_condition(fight.me, "condition:typed.bleeding", "test:cut", FOE, expires_on="UNTIL_REMOVED",
                                 data={"label": "Bleeding", "source_cl": source_cl})
        _spend(fight)
        assert _has(fight, "bleeding") is not stops, source_cl


def test_a_soak_that_leaves_nothing_is_an_event():
    """Golden Bell: Stamina Guard stopping the whole hit grants temporary HP; a hit that gets through does not."""
    for cl, damage, temp in ((10, 3, 4), (10, 40, 0), (17, 3, 8)):
        fight = _fight("core_tempering_expression", "stamina_guard", cl=cl, expression="golden_bell")
        fight.me_uses("Golden Bell Circulation")
        _attacked(fight, damage)
        assert fight.me.temporary_hp == temp, (cl, damage)


def test_a_state_carries_what_it_grants():
    """Golden Bell's circulation: +2 AC once, and from 17 a d12 Stamina Guard and no push from a lower level."""
    for cl, die, held in ((10, None, False), (17, 12, True)):
        fight = _fight("core_tempering_expression", "stamina_guard", cl=cl, expression="golden_bell")
        fight.me_uses("Golden Bell Circulation")
        data = next(c.data for c in fight.me.conditions.values() if c.condition_id.endswith(".golden_bell"))
        assert data.get("soak_die") == die and bool(data.get("anchored")) is held, cl
        for level, moved in ((5, 0 if held else 10), (20, 10)):
            fight.e.typed_bundle_documents = [*(b for b in fight.e.typed_bundle_documents if b.get("actor_id") != FOE),
                                              {"actor_id": FOE, "cl": level}]
            assert on_forced_movement(fight.e, fight.me, fight.foe, 10) == moved, (cl, level)


def test_an_answer_to_being_moved_waits_until_the_move_is_over():
    """Rebounding Assault: pushed away first, then back beside whoever pushed and one blow."""
    fight = Fight(["tianxia.subpath.body.returning_heaven_momentum_body.feature.rebounding_assault"], cl=10)
    price = fight.e.typed_reaction_rows[ME][0]["costs"][0]["resource_id"]
    fight.me.resource_maximums = {**fight.me.resource_maximums, price: 2}
    fight.me.resources = {**fight.me.resources, price: 2}
    start, before = fight.me.position, len(fight.e.events)
    pushed = [start.model_copy(update={"x": start.x - step}) for step in (0, 1, 2)]
    force_path(fight.e, fight.me, pushed, "test:push", kind="forced", source_actor_id=FOE)
    done = [x for x in fight.e.events[before:] if x.event_type in ("MOVEMENT_COMMITTED", "RESOURCE_SPENT", "ATTACK_ROLLED")]
    assert [x.event_type for x in done[:4]] == ["MOVEMENT_COMMITTED", "RESOURCE_SPENT", "MOVEMENT_COMMITTED", "ATTACK_ROLLED"]
    assert done[0].payload["destination"]["x"] == start.x - 2


def test_a_melee_hit_row_spends_its_pulse():
    """Mountain-Rending: paying primes the next melee hit for extra force damage; a miss wastes it."""
    for hit, extra in ((True, True), (False, False)):
        fight = _fight("core_tempering_expression", "iron_fist", expression="mountain_rending")
        _spend(fight)
        assert _has(fight, "mountain_pulse")
        seen = len(fight.e.events)
        if not hit:
            fight.foe.armor_class = 40
        fight._strike(15 if hit else 2, "Iron Fist attack")
        forced = any("FORCE" in str(event.payload).upper() for event in fight.e.events[seen:] if "DAMAGE" in event.event_type)
        assert not _has(fight, "mountain_pulse") and forced is extra, hit


def test_magical_strikes_change_what_fists_are():
    """Refined Iron Fist makes unarmed strikes magical at 5; Heavenly Fist adds Force and doubles damage to objects at 17."""
    for cl, names, mundane, force in ((4, (), True, False), (5, ("refined_iron_fist",), False, False),
                                      (17, ("refined_iron_fist", "heavenly_fist"), False, True)):
        built = compile_character(sheet([FEATURE + n for n in ("iron_fist", *names)], cl=cl), actor_id=ME)
        fist = next(a for a in built["action_catalog"] if a["display_name"] == "Iron Fist attack")
        assert fist["parameters"]["typed"]["mundane"] is mundane, cl
        assert ("FORCE" in str(fist["parameters"])) is force, cl


def test_rising_from_zero_is_paid_once_and_never_doubles_the_regeneration():
    """Immortal Body: regain 20 when the turn starts above 0; at 0 pay 10 Stamina once to get up instead."""
    fight = _fight("immortal_body", cl=20)
    me = fight.me

    def turn():
        fight.e.state.current_actor_id = ME
        fight.e._system_start_turn()

    me.current_hp = 20
    turn()
    assert me.current_hp == 40 and me.resources[STAMINA] == 20
    me.current_hp = 10
    fight.foe_hits(40)
    assert me.life_state == "DYING"
    turn()
    assert (me.current_hp, me.life_state, me.resources[STAMINA], me.movement_remaining_ft) == (20, None, 10, 25)
    me.current_hp = 10
    fight.foe_hits(40)
    assert not me.active and me.resources[STAMINA] == 10, "used up"
    broke = _fight("immortal_body", cl=20, stamina=9)
    broke.me.current_hp = 10
    broke.foe_hits(40)
    assert not broke.me.active


def test_a_paid_turn_end_row_needs_something_to_repeat_and_follows_the_plan():
    """Meridian Reinforcement: 1 Stamina repeats a poison save at turn end; nothing is spent without one, or against Ask me."""
    for held, ask, spent, still in ((True, False, 1, False), (False, False, 0, False), (True, True, 0, True)):
        fight = _fight("meridian_reinforcement", stamina=5)
        if held:
            fight.e._apply_condition(fight.me, POISONED, "test:venom", FOE, expires_on="UNTIL_REMOVED",
                                     data={"label": "Poisoned", "origin_save": {"ability": "con", "dc": 1}})
        if ask:
            for row in fight.e.typed_passive_rows[ME]:
                if row["block"] == "on_event":
                    row["ask"] = True
            fight.e.typed_ask_reactors = {ME}
        on_event(fight.e, {"kind": "turn_end", "actor": fight.me, "subject": fight.me})
        assert fight.me.resources[STAMINA] == 5 - spent and _has(fight, "poisoned") is still, (held, ask)


def test_the_plan_lists_a_paid_event_row():
    """A row that spends Stamina on its own event can be set to Ask me or off like a paid reaction."""
    key = FEATURE + "meridian_reinforcement"
    for plan, flags in ((None, (None, None)), ({"all": "ask"}, (True, None)), ({"all": "auto", "each": {key: "off"}}, (None, True))):
        built = compile_character(sheet([key], primary="Stamina", cl=10), actor_id=ME, **({"reaction_plan": plan} if plan else {}))
        row = next(r for r in built["typed_passives"] if r["block"] == "on_event")
        assert (row.get("ask"), row.get("held_back")) == flags, plan
        assert key in [choice["id"] for choice in built["reaction_plan"]["choices"]]


def test_a_gain_of_a_named_pool_is_answered_against_what_was_held():
    """Heart-Devil Negotiator: "DC 12 + your current Corruption", and success takes the new points back. A button that only
    hurts its owner (Broken Seal) is left to the player."""
    engine = duel(["insight.heart-devil-negotiator", "insight.legacy-broken-seal"])
    me, pool, seen = engine.state.actors[ME], "resource:named.corruption", len(engine.events)
    me.resources[pool] = 3
    engine._gain_resource(me, pool, 2, "test:taint")
    check = next(event.payload for event in engine.events[seen:] if event.event_type == "CHECK_ROLLED")
    assert (check["dc"], check["success"], me.resources[pool]) == (15, True, 3)
    assert next(a for a in engine.action_catalog.values() if a.display_name == "Broken Seal").parameters["inert"]


def test_a_state_lowers_the_save_dcs_its_bearer_forces():
    """Qi-Disrupting Dao Mark: "the save DCs of its ... abilities are reduced by 2"."""
    engine = duel([])
    me, seen = engine.state.actors[ME], len(engine.events)
    engine._apply_condition(engine.state.actors[FOE], "condition:typed.state.disrupted", "test:mark", ME, expires_on="UNTIL_REMOVED",
                            data={"rule": {"save_dc": -2}})
    engine._roll_save(me, "wis", 15, "test:foe", roll_context={"source_actor_id": FOE})
    assert [event.payload["dc"] for event in engine.events[seen:] if event.event_type == "SAVE_ROLLED"] == [13]


def test_rotate_a_tethered_creature_a_quarter_turn_each_way(monkeypatch):
    from combat import needle, save_context
    from combat.gate2_runtime_models import Position
    from tests.foundation_fight import picking, script

    for way, y in [('Clockwise', 8), ('Counterclockwise', 4)]:
        f = Fight(['tianxia.subpath.body.heaven_binding_chain_body.feature.drag_the_heavens'], cl=10, primary='Stamina')
        f.foe.position, f.ally.position = Position(x=5, y=6), Position(x=1, y=1)
        f._give(FOE, {'type': 'mark', 'mark': 'Tethered', 'applies_to': 'target', 'duration': {'kind': 'until_removed'}})
        script(f.e, [1] * 12)
        with picking('Rotate it', way):
            monkeypatch.setattr(save_context, 'ask', needle.ask)
            f.me_uses('Drag the Heavens', FOE)
        assert f.foe.position == Position(x=3, y=y)
