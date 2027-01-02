"""Group F hit riders: one table per shape, one row per ability. Belongs in APP/tests."""
from tests.foundation_fight import *
from combat.typed_executor import BLOCKS, Context
from tests.h1_support import give, script, use

T = "tianxia.talent."
DAO = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao", "name": "Dao", "quantity": 1}]}}
MEAL = "HUNGER_BASE_DIGESTIVE_MANTLE"
PULSE = T + "sound.dissonant_pulse_1_turn_when_dealing_sound_damage_1_cp"


def fight(ids, **kw):
    kw.setdefault("qi", 20)
    return Fight(ids, focus=1, **kw)


def mark(f, name):
    f._give(FOE, {"type": "mark", "mark": name, "applies_to": "target", "duration": {"kind": "until_end_of_your_next_turn"}})


def press(f, name, die=15):
    """Take the named button against the foe (or wherever it aims) with every later die a 1."""
    ready(f.e)
    f.e.state.current_actor_id = ME
    found = [c for c in f.e.legal_candidates() if c.display_name == name]
    c = next((c for c in found if FOE in c.target_ids), found[0])
    script(f.e, [die] + [1] * 40)
    f.e.execute_intent(ActionIntent(intent_id="t", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=ME, target_ids=c.target_ids, destination=c.destination))


def fired(f, since, feature):
    return [e for e in f.e.events[since:] if e.source_definition_id == feature]


def spent(f, since, feature):
    return {e.payload["resource_id"].rsplit(".", 1)[-1]: e.payload["amount"] for e in fired(f, since, feature)
            if e.event_type == "RESOURCE_SPENT" and "uses." not in e.payload["resource_id"]}


def has(actor, part):
    return any(part in c.condition_id for c in actor.conditions.values())


def walk_round(f):
    """Two squares of movement that end beside the foe again."""
    c = next(c for c in f.e.legal_candidates() if c.display_name.startswith("Move") and c.destination and (c.destination.x, c.destination.y) == (5, 6))
    f.e.execute_intent(ActionIntent(intent_id="m", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=ME, destination=c.destination))
    ready(f.e)


def bloody_with_intent(f):
    f.foe.current_hp = 900
    mark(f, "Sword Intent")


# id, other owned ids, fight options, what happens first, button, cost, condition the foe gets
HIT_RIDERS = [
    (T + "water.cutting_current_pressure_0_cp_on_water_hit", ["WATER_BASE_WATER_LASH"], {}, None, "Water Lash", {}, None),
    (T + "sabers.cleaves_hewing_entries_cruel_edges#battleline_shove_cut", [], {"kit": DAO}, walk_round, "Unarmed Strike", {"qi": 1}, None),
    (T + "sword.sovereign_sword_arts#fatal_strike", [], {"kit": DAO, "cl": 15}, bloody_with_intent, "Dao (Saber / Broadsword) attack", {"qi": 8}, "reaction_denied"),
    (T + "the_hidden_eye.research_talents_combat_payoffs_vs_analyzed_foes#part_breaker", [], {}, lambda f: mark(f, "Analyzed"), "Unarmed Strike", {"martial_focus": 1}, None),
    (PULSE, [T + "sound.core_sonic_devastation_forbidden_silence#name_striking_tone"], {"cl": 17}, None, "Name-Striking Tone", {"qi": 1}, "dissonant_pulse"),
]


def test_hit_riders():
    for feature, others, options, before, button, cost, condition in HIT_RIDERS:
        f = fight([*others, feature], **options)
        if before:
            before(f)
        since = len(f.e.events)
        if button == "Name-Striking Tone":
            press(f, button, die=1)
        else:
            # Used after the attack's own die: the foe fails the save. Water Lash in reach rolls two d20s (Disadvantage).
            script(f.e, ([15] if button == "Water Lash" else []) + [1] * 20)
            f.me_hits(button)
        assert fired(f, since, feature) or "cutting_current" in feature, feature
        assert spent(f, since, feature) == cost, (feature, spent(f, since, feature))
        if condition:
            assert has(f.foe, condition), feature
        if "cutting_current" in feature:
            blow, = [e.payload for e in f.e.events[since:] if e.event_type == "DAMAGE_COMMITTED"]
            extra, = [p for p in blow["damage_components"] if p.get("source_id") == feature]
            assert (extra["damage_type"], extra["dealt"]) == ("SLASHING", 2)
        if "shove_cut" in feature:
            assert f.foe.position.x == 2, "pushed 10 ft"
        if "part_breaker" in feature:
            assert any(e.event_type == "MODIFIER_APPLIED" for e in fired(f, since, feature)), "speed halved"


def kill(f):
    f.ally.team_id = "team:b"  # a second enemy to scare
    f.foe.current_hp = 1
    press(f, "Unarmed Strike")
    assert has(f.ally, "reaction_denied")


def pass_poison_save(f):
    give(f.e, ME, satiety=4)
    f.me_uses("Digestive Mantle: Beast Strength")
    f.me.temporary_hp = 0
    f.save(ME, "con", success=True, condition="poisoned")
    assert f.me.temporary_hp == 4


def spend_in_mantle(f):
    give(f.e, ME, satiety=4)
    f.me_uses("Digestive Mantle: Beast Strength")


def spend_waning_mark(f):
    mark(f, "Waning Mark")
    f.foe_hits(20)


def stillness_bites(f):
    spend_waning_mark(f)
    assert f.foe.current_hp == 1990  # PB + key, and a die that reads 4 from CL 10


def marked_turn(f):
    from combat import typed_reactions
    mark(f, "Dawnmark")
    typed_reactions.on_turn_start(f.e, f.foe)
    assert has(f.foe, "reaction_denied")


def fail_field_save(f):
    press(f, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Turbulent")), die=1)
    from combat import zones
    # The field's own "uses a technique" moment is never raised by the engine; raise it here to reach the failed save.
    zone = next(z for z in f.e.state.zones.values())
    script(f.e, [1] + [4] * 10)
    zones.fire_trigger(f.e, zone, f.foe, "technique")
    assert has(f.foe, "turbulent_backlash")


def shove_prone(f):
    f.ally.team_id = "team:b"
    press(f, "Shove: Prone", die=1)
    assert has(f.ally, "prone")


# id, other owned ids, cost, the moment (its own assertion inside)
EVENT_RIDERS = [
    (T + "sabers.saber_scare_execution", [], {}, kill),
    (T + "hunger.bitter_medicine_belly_mantle_1_cp", [MEAL], {"qi": 1}, pass_poison_save),
    (T + "hunger.marrow_furnace_pulse_mantle", [MEAL], {}, spend_in_mantle),
    (T + "yin.seal_the_repetition_borrowed_consequence_yin_step#stillness_has_teeth", [], {"qi": 1}, stillness_bites),
    (T + "yin.seal_the_repetition_borrowed_consequence_yin_step#seal_the_repetition", [], {"qi": 3}, spend_waning_mark),
    (T + "radiance.dawnmark_scripture_purifying_radiance#dawnmark_scripture", [], {}, marked_turn),
    (T + "qiweaving.core_unweaving_control#turbulent_backlash", ["TAL_QIWEAVING_TURBULENT_FIELD"], {"qi": 1}, fail_field_save),
    (T + "iron_fist.falling_leaf_sweep_form_prereq_sweeping_kick", [], {}, shove_prone),
]


def test_event_riders():
    for feature, others, cost, moment in EVENT_RIDERS:
        f = fight([*others, feature])
        since = len(f.e.events)
        moment(f)
        assert fired(f, since, feature), feature
        assert spent(f, since, feature) == cost, (feature, spent(f, since, feature))


# id, fight options, cost, the ally's HP after a blow that would drop them
ALLY_HOLDS = [
    (T + "fate.borrowed_lifespan_talisman_sever_the_red_thread_golden_road_of_fortune", {}, {"qi": 10}, 1),
    (T + "karma.borrowed_tomorrow_mandate_of_heaven_no_lie_before_the_ledger#borrowed_tomorrow", {"cl": 20}, {"qi": 8}, 60),
]


def test_ally_holds():
    for feature, options, cost, hp in ALLY_HOLDS:
        f = fight([feature], **options)
        # Record the Deed (Karma's base Reaction) would answer the same blow first.
        rows = f.e.typed_reaction_rows[ME]
        f.e.typed_reaction_rows[ME] = type(rows)(r for r in rows if r["feature_id"] != "TAL_KARMA_RECORD_THE_DEED")
        f.ally.current_hp = 5
        since = len(f.e.events)
        f.foe_hits(40, who=ALLY)
        assert f.ally.current_hp == hp, (feature, f.ally.current_hp)
        assert spent(f, since, feature) == cost, feature


# id, whom the foe strikes
ESCAPES = [
    (T + "space.blink_guard_close_gate_spatial_displacement#blink_guard", ME),
    (T + "shadow.core_shadow_arts#shadowless_reversal", ME),
    (T + "monkey_style.sovereign_monkey_techniques#impossible_ape_reversal", ME),
]
INTO_SMOKE = [  # these land only in a place of their own: my smoke, a shadow
    (T + "smoke.sovereign_smoke_arts#thousand_chimney_escape", ME),
    (T + "smoke.sovereign_smoke_arts#thousand_chimney_escape", ALLY),
    (T + "shadow.shadow_ambush_binding_lurks#shadow_exchange", ALLY),
]


def test_a_hit_misses_whoever_teleports_out_of_its_reach():
    for feature, struck in ESCAPES:
        f = fight([feature])
        who = f.e.state.actors[struck]
        stood, hp = who.position, who.current_hp
        f.foe_hits(20, who=struck)
        assert who.position != stood and who.current_hp == hp, (feature, struck)
    for feature, struck in INTO_SMOKE:
        for smoke in (False, True):
            f = Fight([feature, "SMOKE_BASE_SMOKE_VEIL"], qi=20)
            if smoke: f.me_uses("Smoke Veil at 4,6")  # over us both
            who, held = f.e.state.actors[struck], f.pool("qi")
            stood, hp = who.position, who.current_hp
            f.foe_hits(20, who=struck)
            assert (who.position != stood, who.current_hp == hp, f.pool("qi") < held) == (smoke,) * 3, (feature, struck, smoke)


def test_peach_thief_escape_slips_the_grapple_and_the_square():
    f = fight([T + "monkey_style.trickster_reversals_stances#peach_thief_escape"])
    stood, f.e.state.current_actor_id = f.me.position, FOE
    act = next(iter(f.e.action_catalog.values()))
    BLOCKS["condition"](Context(f.e, f.foe, act, None, {"numbers": {"pb": 4, "save_dc": 15}}, [f.me], f.me, {}),
                        {"type": "condition", "condition": "grappled", "applies_to": "target"})
    assert not has(f.me, "grappled") and f.me.position != stood


def test_a_successful_save_halves_the_damage_behind_a_gate():
    rows = [{"type": "damage", "applies_to": "target", "damage_types": ["force"], "dice": {"count": 1, "sides": 4}},
            {"type": "if_bloodied", "applies_to": "target", "effects": [
                {"type": "extra_damage", "applies_to": "target", "damage_types": ["force"], "dice": {"count": 1, "sides": 10}, "on_hit_bonus": None},
                {"type": "condition", "condition": "prone", "applies_to": "target"}]}]
    f = fight([])
    f.foe.current_hp = 900
    f.foe.maximum_hp = 2000
    script(f.e, [20, 4, 10])
    f._give(FOE, {"type": "save", "ability": "con", "dc": 15, "applies_to": "target", "on_fail": rows,
                  "on_success": [{"type": "half_damage", "applies_to": "target"}]})
    assert f.foe.current_hp == 893 and not has(f.foe, "prone")


def test_a_severed_name_weakens_its_owner():
    f = fight([T + "music.song_of_the_forgotten_name_grand_harmonic_severance_rally"], cl=20)
    press(f, "Song of the Forgotten Name", die=1)
    f.e._roll_save(f.foe, "DEX", 5, "test:save")
    assert has(f.foe, "name_severed") and f.e.events[-1].payload["mode"] == "DISADVANTAGE"
