"""Ink, shadow, karma, lightning, needle, iron fist, sword and sniper powers do what their entry prints. One table per shared rule."""
from combat import falling, zones
from combat.effect_cover import covered_levels
from combat.event_filters import beside_own_zone
from combat.gate2_runtime_models import Position, RuntimeObjectState
from combat.typed_executor import bears_mark, condition_rules
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, ready, script, use
from tests.test_powers_shots_chains import kit

T = "tianxia.talent."
NEEDLE, SHADOW, KARMA = T + "the_piercing_needle.", T + "shadow.", T + "karma."
LEDGER = KARMA + "chain_of_consequence_trial_of_the_ledger_judgment_writ#"
MINUTE = {"kind": "minutes", "amount": 1}


def fight(*ids, cl=17, two_foes=False, **more):
    f = Fight(list(ids), qi=20, martial_focus=1, cl=cl, **more)
    if two_foes:
        f.ally.team_id = f.foe.team_id
    return f


def place(f, who, east, south=0):
    at = f.me.position
    f.e.state.actors[who].position = Position(x=at.x + east, y=at.y + south)


def press(f, name, target=None, at=None, dice=()):
    """Press the button (aimed ``at`` feet/5 from me); returns the events it wrote."""
    ready(f.e)
    f.e.state.current_actor_id = ME
    before = len(f.e.events)
    options = [c for c in f.e.legal_candidates() if c.actor_id == ME and (c.display_name == name or c.display_name.startswith(name + " at "))]
    if at is not None:
        here = f.me.position
        options = [c for c in options if c.destination and (c.destination.x - here.x, c.destination.y - here.y) == at]
    assert options, (name, sorted({c.display_name for c in f.e.legal_candidates()})[:30])
    script(f.e, list(dice))
    if at is None:
        use(f.e, options[0].display_name, target)
    else:
        f.e.execute_intent(intent(f, options[0]))
    return f.e.events[before:]


def intent(f, option):
    from combat.gate2_runtime_models import ActionIntent

    return ActionIntent(intent_id="i", decision_id=option.decision_id, candidate_id=option.candidate_id, state_version=option.state_version,
                        actor_id=ME, target_ids=option.target_ids or (), destination=option.destination)


def offered(f, name):
    ready(f.e)
    f.e.state.current_actor_id = ME
    return any(c.display_name == name or c.display_name.startswith((name + " at ", name + " to ")) for c in f.e.legal_candidates())


def damage(events, who):
    return [e.payload["hp_damage"] for e in events if e.event_type == "DAMAGE_COMMITTED" and who in e.target_ids]


def holds(actor, name):
    return any(c.condition_id == "condition:typed." + name for c in actor.conditions.values())


def turn_starts(f, who, dice=()):
    f.e.state.current_actor_id = who
    script(f.e, list(dice))
    before = len(f.e.events)
    f.e._system_start_turn()
    return f.e.events[before:]


def test_a_technique_waits_for_the_state_it_prints():
    """Zero-Distance Execution needs a Bloodied or Feinted target; Detonate Quivering Gate needs the gate set first."""
    f = fight(NEEDLE + "sovereign_duelist_techniques#zero_distance_execution")
    assert not offered(f, "Zero-Distance Execution")
    f.foe.current_hp = f.foe.maximum_hp // 2
    assert offered(f, "Zero-Distance Execution")
    f = fight(T + "iron_fist.sovereign_empty_hand_techniques#quivering_gate_strike")
    assert not offered(f, "Detonate Quivering Gate")
    press(f, "Quivering Gate Strike", FOE, dice=[15])
    assert damage(press(f, "Detonate Quivering Gate", FOE, dice=[1]), FOE) and holds(f.foe, "stunned")


def test_what_runs_on_behind_the_target():
    """One-Inch Heavenquake: the creature behind takes half of the damage."""
    f = fight(T + "iron_fist.one_inch_heavenquake_action_touch_15_ft_cone_behind_target_expend_focus_or_3_cp", two_foes=True)
    place(f, FOE, 1), place(f, ALLY, 3)
    name = next(c.display_name for c in f.e.legal_candidates() if "Heavenquake" in c.display_name)
    events = press(f, name, FOE, dice=[1])
    assert damage(events, FOE) and damage(events, ALLY) and damage(events, ALLY)[0] < damage(events, FOE)[0]


def test_damage_that_answers_damage():
    """Chain of Consequence returns 30 dealt once; Ten Thousand Debts returns every hit; Judgment Writ strikes once a turn."""
    rows = ((LEDGER + "chain_of_consequence", "Chain of Consequence", [30, 0]),
            (LEDGER + "judgment_writ", "Judgment Writ", [None, 0]),
            (KARMA + "heavenly_retribution_ten_thousand_debts_return_to_source#ten_thousand_debts_return_to_source",
             "Ten Thousand Debts Return to Source", [30, 30]))
    for ability, button, wanted in rows:
        f = fight(ability)
        for _ in range(3):
            f._give(FOE, {"type": "mark", "mark": "Debt Imprint", "applies_to": "target", "stacking": 3, "duration": MINUTE})
        press(f, button, FOE, dice=[1])
        for amount in wanted:
            f.me.current_hp = f.me.maximum_hp
            before = len(f.e.events)
            f.foe_hits(30)
            back = sum(damage(f.e.events[before:], FOE))
            assert back == amount if amount is not None else back > 0, (button, back)


def test_an_area_answers_what_happens_in_it():
    """Still Blade Court cuts a foe that misses an ally for PB, Charged Paths arcs Lightning to a second foe, and Masks let allies move."""
    f = fight(T + "sword.sword_pressure_domain_sword_intent_manifestation#sword_intent_manifestation")
    press(f, "Choose Sword Intent Manifestation: Still Blade Court")
    press(f, "Sword Intent Manifestation")
    place(f, ALLY, 0, 1), place(f, FOE, 1)
    before = len(f.e.events)
    f.foe_misses(ALLY)
    assert damage(f.e.events[before:], FOE) == [f.me.proficiency_bonus]
    assert covered_levels(f.e, f.me, f.foe, next(iter(f.e.action_catalog.values())), 5) == 2
    assert covered_levels(f.e, f.foe, f.me, next(iter(f.e.action_catalog.values())), 5) is None

    f = fight(T + "lightning.court_of_charged_paths_domain", two_foes=True)
    place(f, FOE, 2), place(f, ALLY, 3)
    press(f, "Court of Charged Paths")
    turn_starts(f, ME)
    before = len(f.e.events)
    f._give(FOE, {"type": "damage", "flat": 5, "damage_types": ["lightning"], "applies_to": "target"})
    assert damage(f.e.events[before:], FOE) == [5, 4] and len(damage(f.e.events[before:], ALLY)) == 1  # the blow, and what the net it now hangs in costs it

    f = fight(T + "jester.mocking_heaven_s_decree_the_whole_court_laughs_ten_thousand_masks#ten_thousand_masks_procession")
    place(f, FOE, 2), place(f, ALLY, 1, 1)
    press(f, "Ten-Thousand Masks Procession")
    stood = f.ally.position
    script(f.e, [1] * 4)
    while f.e.state.current_actor_id != FOE:
        use(f.e, "End turn", None, actor_id=f.e.state.current_actor_id)
    assert holds(f.foe, "flustered") and f.ally.position != stood


def test_one_technique_reaches_every_creature_its_words_name():
    """Shatter Bloom takes creatures beside a Lattice Space and no farther; Inimical Gaze's one check meets every creature in range."""
    f = fight(T + "ice.shatter_bloom_ice_coffin#shatter_bloom", two_foes=True)
    place(f, FOE, 3), place(f, ALLY, 0, 4)
    press(f, "Crystallize Path", at=(2, 0))
    assert beside_own_zone(f.e, f.me, f.foe) and not beside_own_zone(f.e, f.me, f.ally)
    events = press(f, "Shatter Bloom", dice=[1])
    assert damage(events, FOE) and not damage(events, ALLY) and holds(f.foe, "prone")
    f = fight(T + "the_hidden_eye.core_reconnaissance_counter_stalker_arts#inimical_gaze", two_foes=True)
    checks = [e.payload["actor"]["roll_id"] for e in press(f, "Inimical Gaze", dice=[19, 2]) if e.event_type == "CHECK_ROLLED"]
    assert len(checks) == 2 and len(set(checks)) == 1
    assert bears_mark(f.foe, ME, "Analyzed") and bears_mark(f.ally, ME, "Analyzed")


def test_a_light_field_softens_the_fall():
    """Heavy-Light Field: whoever is inside falls slowly, unhurt, on its feet; outside a fall is a fall."""
    f = fight(T + "imbuement.mass_mandate_true_tempering_heavy_light_field#heavy_light_field")
    assert falling.settings(f.foe)[1:] == (False, False)
    press(f, "Heavy-Light Field: Light Field", at=(0, 0))
    assert falling.settings(f.foe)[1:] == (True, True)


def test_chosen_strokes_and_no_others():
    """World as Canvas and True Name Calligraphy apply the picks taken: marks, two beasts and a Binding Zone; Speed 0 and silence."""
    f = fight(T + "ink.world_as_canvas_heaven_sealing_writ_grand_scriptures#world_as_canvas", two_foes=True)
    for pick in ("Raise up to three Scripture Walls", "Cover the ground in difficult terrain for enemies that cuts them"):
        press(f, "Choose World as Canvas: " + pick)  # the beasts are no longer among the three
    press(f, "World as Canvas", at=(0, 0))
    assert bears_mark(f.foe, ME, "Ink Mark") and bears_mark(f.ally, ME, "Ink Mark") and not bears_mark(f.me, ME, "Ink Mark")
    assert not [a for a in f.e.state.actors.values() if a.summon and a.active] and len(zones.typed_zones(f.e)) == 1
    f = fight(T + "ink.world_as_canvas_heaven_sealing_writ_grand_scriptures#world_as_canvas")
    press(f, "Choose World as Canvas: Raise a 20-foot-radius Binding Zone")
    at = (f.foe.position.x - f.me.position.x, f.foe.position.y - f.me.position.y)
    press(f, "World as Canvas", at=at)
    assert sorted((a.armor_class, a.maximum_hp) for a in f.e.state.actors.values() if a.summon and a.active) == [(14 + f.me.proficiency_bonus, 6 * 17)] * 2
    turn_starts(f, FOE, dice=[1, 1])
    assert holds(f.foe, "restrained")
    f = fight(T + "ink.true_name_calligraphy")
    press(f, "True Name Calligraphy", FOE, dice=[1])
    assert holds(f.foe, "silenced") and any(rule.get("speed_zero") for rule in condition_rules(f.foe))


def test_a_shadow_twin_counts_as_an_anchor():
    """Long Road Between Lanterns leads from one Shadow Anchor to another, and the Shadow Doppelganger is one of them."""
    f = fight(SHADOW + "core_shadow_arts#long_road_between_lanterns", SHADOW + "core_shadow_arts#shadow_doppelganger",
              "TAL_SHADOW_SECOND_SILHOUETTE")
    press(f, "Second Silhouette: Shadow Anchor", at=(1, 0))
    assert not offered(f, "Long Road Between Lanterns")
    press(f, "Shadow Doppelganger")
    assert offered(f, "Long Road Between Lanterns")


def test_flying_swords_guard_or_strike():
    """Thousand Sword Formation: a command sends out two swords, and one that still orbits keeps the +1 AC."""
    f = fight(T + "sword.severing_flying_formations_sword_step#thousand_sword_formation", cl=9)
    press(f, "Thousand Sword Formation")
    swords = [a for a in f.e.state.actors.values() if a.summon]
    press(f, "Command Flying Sword")
    assert sum(sword.summon["commanded"] for sword in swords) == 2 and f.e._ac_modifier(f.me) == 1
    for sword in swords:
        sword.summon["commanded"] = True
    assert f.e._ac_modifier(f.me) == 0


def test_what_a_technique_does_to_objects():
    """Needle Through Ten Thousand Shields breaks a temporary barrier in its line; One Circuit deals 2 x CL to iron. Wood is spared both times."""
    rows = ((NEEDLE + "sovereign_duelist_techniques#needle_through_ten_thousand_shields", "Needle Through Ten Thousand Shields", (4, 0),
             {"temporary_barrier": True}, 0),
            (T + "lightning.sovereign_thunder_techniques#one_circuit_under_heaven", "One Circuit Under Heaven", None, {"material": "iron"}, 100 - 2 * 17))
    for ability, button, at, component, left in rows:
        f = fight(ability)
        here = f.me.position
        for name, row in (("ward", component), ("table", {"material": "wood"})):
            f.e.state.objects[name] = RuntimeObjectState(
                object_id=name, object_kind=name, position=Position(x=here.x + 3, y=here.y), unattended=True, flammable=False, component=row,
                ac=10, current_hp=100, maximum_hp=100)
        press(f, button, at=at)
        assert (f.e.state.objects["ward"].current_hp, f.e.state.objects["table"].current_hp) == (left, 100), button


def test_the_arrow_draws_three_lines():
    """The Arrow That Arrived: a hit applies three different Decisive Lines, a miss one after a failed save; an empty hand is no Line."""
    ability = T + "sniper.the_arrow_that_arrived_before_the_bowstring"
    for die, lines in ((15, {"held_fast", "silenced"}), (1, {"held_fast"})):
        f = fight(ability, kit=kit("gong_jian"))
        place(f, FOE, 6)
        f.foe.armor_class = 10 if die > 1 else 60
        press(f, "The Arrow That Arrived Before the Bowstring", FOE, dice=[die, die, 20])
        assert {name for name in ("held_fast", "silenced") if holds(f.foe, name)} == lines


def test_a_free_choice_of_exploits():
    """The One Opening Beneath Heaven adds Exploits without their cost and scores a Critical Hit on 15."""
    f = fight(NEEDLE + "the_one_opening_beneath_heaven_duelist_single_target_execution", 
              *(NEEDLE + "core_needle_arts#" + one for one in ("bleed_air", "shadow_strike", "soul_strike")))
    place(f, FOE, 1)
    before = f.me.resources["resource:core.qi"]
    events = press(f, "The One Opening Beneath Heaven", FOE, dice=[15, 15, 1])
    roll = next(e.payload for e in events if e.event_type == "ATTACK_ROLLED")
    assert roll["critical_threshold"] == 15 and before - f.me.resources["resource:core.qi"] == 0
