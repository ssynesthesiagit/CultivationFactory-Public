"""Group F hit riders: one table per shape, one row per ability. Belongs in APP/tests."""
from tests.foundation_fight import *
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
            assert any(e.event_type == "DAMAGE_COMMITTED" and e.payload.get("damage_type") == "SLASHING" for e in f.e.events[since:]), feature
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
    assert f.foe.current_hp == 1994  # PB + key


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
    (T + "yin.seal_the_repetition_borrowed_consequence_yin_step#stillness_has_teeth", [], {"qi": 1}, spend_waning_mark),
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
