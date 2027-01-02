"""Shared parts that many powers print: one table per rule."""
import pytest

from combat import effect_cover, reaction_moment, reaction_plan, senses, typed_executor, typed_reactions, zones
from combat.effect_eligibility import denied_types
from combat.gate2_runtime_models import ActionIntent, Position
from combat.source_expressions import cultivation_check_detail
from combat.typed_executor import mark_condition_id
from tests.foundation_fight import Fight, use as use_button
from tests.h1_support import ALLY, FOE, ME, force_save, ready, script

T, Q, B = "tianxia.talent.", "tianxia.subpath.qi.", "tianxia.subpath.body."
SPIRIT = "tianxia.tradition.spirit."
WALL = Q + "calligraphy_cultivator.feature.great_character"
GREATBOW = Q + "star_piercing_greatbow_cultivator.feature."


def fight(*ids, cl=17, **more):
    return Fight(list(ids), qi=20, focus=1, cl=cl, **more)


def offers(f, name):
    ready(f.e)
    f.e.state.current_actor_id = ME
    return [c for c in f.e.legal_candidates() if c.actor_id == ME and c.display_name.startswith(name)]


def press(f, name, at=None, target=None, dice=()):
    """Press the button (at the square nearest ``at``); returns the events it wrote."""
    found = [c for c in offers(f, name) if (target is None or target in (c.target_ids or ()))]
    assert found, (name, sorted({c.display_name.split(" at ")[0] for c in f.e.legal_candidates()}))
    script(f.e, list(dice))
    before = len(f.e.events)
    c = min(found, key=lambda c: abs(c.destination.x - at[0]) + abs(c.destination.y - at[1])) if at else found[0]
    f.e.execute_intent(ActionIntent(intent_id=f"press:{before}", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=ME, target_ids=c.target_ids or (), destination=c.destination))
    return f.e.events[before:]


# ------------------------------------------------------------------------------------------------ raised walls
@pytest.mark.parametrize("ability, button, near, dealt", [
    (T + "sound.sovereign_sound_cataclysms#mountain_cracking_bell", "Mountain-Cracking Bell", False, 20 * 3),
    (T + "lightning.core_circuit_storm_techniques#formation_splitting_bolt", "Formation-Splitting Bolt", False, 10 * 3),
    (T + "axes.falling_mountain_judgment_hew", "Falling Mountain Judgment: 90-foot line", False, 14 * 2),
    (GREATBOW + "fortress_piercing_shot", "Fortress-Piercing Shot", False, 10 * 3),
    (T + "lightning.meridian_stopping_spark_overload_ward_control_arts#overload_ward", "Overload Ward: A Barrier or object (at a wall)", False, None),
    (T + "void.nullifying_strikes_barrier_erasure_spell_consumption#unmake_barrier", "Unmake Barrier (at a wall)", False, None),
    (T + "magma.lava_spit_action_15_ft_cone_1_cp", "Lava Spit", False, 8 * 2),
    (B + "stone_fist.feature.breaking_fist", "Attack a wall section", True, None),
])
def test_a_raised_wall_takes_the_printed_damage(ability, button, near, dealt):
    """A wall raised by a power is a Barrier and a structure to areas, aimed techniques, piercing lines and fists alike."""
    f = fight(ability, WALL, *(["TAL_MAGMA_MAGMA_INITIATION"] if ".magma." in ability else []))
    f.foe.position = Position(x=12, y=9)
    press(f, "Great Character of Mountain", at=(6, 6))
    wall = zones.typed_zones(f.e)[-1]
    wall.trigger_profile = {**wall.trigger_profile, "wall": {**wall.trigger_profile["wall"], "object": {"ac": 2, "hp": 999, "scope": "wall"}}}
    if near:
        f.me.position = Position(x=5, y=6)
    aimed = button.endswith("(at a wall)") or near
    events = press(f, button, at=(6, 6), dice=[10] * aimed + [1] * 40)
    lost = 999 - effect_cover.hit_points_left(wall, wall.affected_cells[0])
    rolled = [e.payload for e in events if e.event_type == "DAMAGE_ROLLED"]
    assert lost > 0 and (lost == dealt if dealt else lost % 2 == 0), (lost, rolled)


# -------------------------------------------------------------------------------------------- blessings and their Release
AUSPICE = T + "fate.auspices_action_in_combat_or_10_min_rite_touch_conc_1_hour_1_cp#"
UNIQUE = T + "fate.auspices_unique#"


def blessed(auspice, name, **at):
    """My ally bears the Auspice, beside me and with the turn; my own Reaction is spent, so only the ally can answer."""
    f = fight(auspice)
    f.ally.position = Position(x=f.me.position.x, y=f.me.position.y + 1)
    press(f, name, target=ALLY, dice=[3])
    f.ally.position = Position(**at) if at else f.ally.position
    ready(f.e)
    f.e.state.current_actor_id, f.me.reaction_available, f.ally.reaction_available = ALLY, False, True
    return f


def blessing_buttons(f):
    return [c for c in f.e.legal_candidates() if c.actor_id == ALLY and c.source_definition_id.startswith("system:blessing.")]


def bears(who, part):
    return any(part in str((c.data or {}).get("label")) or part in c.condition_id for c in who.conditions.values())


@pytest.mark.parametrize("auspice, name, at, button, target, holds", [
    (AUSPICE + "red_thread_auspice", "Red Thread", {}, "Release the Red Thread: swap places", ME, lambda f: (f.ally.position.y, f.me.position.y) == (6, 7)),
    (AUSPICE + "red_thread_auspice", "Red Thread", {}, "Release the Red Thread: spend a Hit Die", ME, lambda f: f.me.temporary_hp > 0),
    (UNIQUE + "guiding_star_auspice", "Guiding Star", {}, "Release the Guiding Star", ALLY, lambda f: bears(f.ally, "guiding_star_released")),
    (UNIQUE + "clear_mirror_judge_auspice", "Clear Mirror", {}, "Release the Clear Mirror", ALLY, lambda f: bears(f.ally, "Truesight")),
    (AUSPICE + "lone_lantern_auspice", "Lone Lantern", {"x": 1, "y": 9}, "Lone Lantern: Help yourself", ALLY, lambda f: bears(f.ally, "next_d20_mode")),
])
def test_whoever_bears_a_blessing_gets_its_button(auspice, name, at, button, target, holds):
    """The button is the bearer's, aimed at nobody it would do nothing to; a Release spends the bearer's Reaction and the blessing."""
    f = blessed(auspice, name, **at)
    (c,) = [c for c in blessing_buttons(f) if c.display_name.startswith(button)]
    assert c.target_ids == (target,)
    f.e.execute_intent(ActionIntent(intent_id="bless", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=ALLY, target_ids=c.target_ids, destination=c.destination))
    released = button.startswith("Release")
    assert holds(f) and f.ally.reaction_available is not released and bears(f.ally, "state.auspice") is not released
    assert not [c for c in blessing_buttons(f) if released or c.display_name.startswith(button)]


@pytest.mark.parametrize("auspice, name, roll, dice, succeeds, released", [
    (AUSPICE + "empty_road_auspice", "Empty Road", (ALLY, "prone", 16), [3, 4, 15], True, True),  # again, without the Disadvantage
    (UNIQUE + "harmonizing_cup_auspice", "Harmonizing Cup", (ALLY, "prone", 16), [1, 15], True, False),  # a natural 1 costs nothing
    (UNIQUE + "harmonizing_cup_auspice", "Harmonizing Cup", (ME, "prone", 16), [4, 15], True, True),  # another's roll nearby
    (UNIQUE + "turning_wheel_auspice", "Turning Wheel", (ALLY, "prone", 18), [11], True, True),  # +3 while it lasts, +3 more for the Release
    (AUSPICE + "moving_star_auspice", "Moving Star", (ALLY, "stunned", 30), [1, 2], False, True),
])
def test_a_release_changes_the_roll_or_ends_what_it_brought(auspice, name, roll, dice, succeeds, released):
    f = blessed(auspice, name)
    who, condition, dc = roll
    script(f.e, dice)
    saved = force_save(f.e, who, "WIS", typed=True, condition=condition, dc=dc)
    assert saved.payload["success"] is succeeds
    assert f.ally.reaction_available is not released
    assert not bears(f.e.state.actors[who], "typed." + condition)


# ------------------------------------------------------------------------------------- nothing to act on, nothing offered
@pytest.mark.parametrize("ability, button, there, gone", [
    (T + "space.short_swap_action_30_ft_1_cp_bonus_action_for_2_cp_at_cl_10", "Short Swap", lambda f: None, False),
    (T + "spirit_companions.spirit_recall_bonus_action_60_ft_120_ft_foundation_300_ft_core", "Spirit Recall", None, True),
])
def test_a_button_that_would_do_nothing_is_not_offered(ability, button, there, gone):
    """Nobody changes places with oneself, and no bonded spirit is out to be called back."""
    f = fight(ability)
    f.e._apply_condition(f.foe, "condition:typed.charmed", "test", ME, expires_on="UNTIL_REMOVED")
    assert not gone or not offers(f, button)
    if there:
        there(f)
        assert offers(f, button) and all(c.target_ids != (ME,) for c in offers(f, button))


# ------------------------------------------------------------------------------- a paid "when you hit" power that is only a choice
def test_an_ability_without_a_button_leaves_no_augment_switch():
    """The table read the ability behind each switch, so a leftover switch stopped the whole page (Illusory Disguise)."""
    catalog = Fight(["tianxia.talent.illusion.illusory_disguise_action_60_ft_conc_10_min_1_cp",
                     "tianxia.talent.illusion.impossible_premise_world_of_false_premises_grand_illusions#permanent_illusion"], cl=20).e.action_catalog
    assert not [name for name, action in catalog.items() if action.parameters.get("augment_toggle", name) not in catalog]


@pytest.mark.parametrize("ability, first, pool, paid", [
    ("GRAVITY_BASE_WEIGHTED_STRIKE", "Weight Shift: Body Lightening", "qi", 1),  # only while the body is lightened or heavied
    (B + "kensei.feature.severing_palm", None, "stamina", 4),
])
def test_a_paid_choice_on_a_hit_is_taken_once_a_turn(ability, first, pool, paid):
    f = fight(ability, primary=pool.title(), stamina=20)
    for state in [None, first] if first else [None]:
        if state:
            press(f, state)
            ready(f.e)
        before = f.pool(pool)
        f.me_hits()
        f.me.action_available = True
        f.me_hits()
        assert f.pool(pool) == before - (paid if state == first else 0)
        ready(f.e)


# -------------------------------------------------------------------------------------------------------- a changed shape
MIST = T + "blood.scarlet_mist_form_blood_river_passage#scarlet_mist_form"
INK = T + "ink.scripture_prison_black_seal_edict_living_illustration#black_seal_edict"


@pytest.mark.parametrize("ability, first, button, ends, denies", [
    (T + "radiance.core_solar_exorcism_arts#heaven_reading_dawnbeam", None, "Heaven-Reading Dawnbeam", True, False),
    (T + "ink.scripted_technique_ink_river_passage_name_testing_brush#name_testing_brush", None, "Name-Testing Brush: Test the name", True, False),
    (INK, "Choose Black-Seal Edict: Shapeshift", "Black-Seal Edict", False, True),
    (T + "wax.sovereign_seal_of_the_chosen_shape_seal_talent", None, "Sovereign Seal of the Chosen Shape: Shape of Truth", True, True),
])
def test_a_changed_shape_is_ended_with_all_it_gave_or_refused(ability, first, button, ends, denies):
    f = fight(ability, MIST)
    f.foe.position = Position(x=f.me.position.x + 3, y=f.me.position.y)
    f.e._apply_condition(f.foe, mark_condition_id("Ink Mark", ME), "test", ME, expires_on="UNTIL_REMOVED")
    if first:
        press(f, first)
    form = offers(f, "Scarlet Mist Form")[0].source_definition_id
    for part in ("scarlet_mist_flight", "state.scarlet_mist_form"):
        f.e._apply_condition(f.foe, "condition:typed." + part, form, FOE, expires_on="UNTIL_REMOVED")
    press(f, button, at=(f.foe.position.x, f.foe.position.y) if "Dawnbeam" in button else None, target=None if "Dawnbeam" in button else FOE, dice=[1] * 40)
    assert bears(f.foe, "scarlet_mist") is not ends
    assert bool(denied_types(f.foe)) is denies
    f.foe.conditions, f.me.conditions = {}, {k: c for k, c in f.foe.conditions.items() if "denied" in c.condition_id}
    assert bool(offers(f, "Scarlet Mist Form")) is not denies


# ----------------------------------------------------------------------------------------------- free from a Source, 1 CP conjured
GATHER, CACHE = "SAND_BASE_GATHER_SAND", "TAL_SAND_HIDDEN_CACHE_OF_GRAINS"


@pytest.mark.parametrize("cl, cache, first, then", [
    (4, (), [("Action, conjured", 1)], [("Action", 0)]),
    (5, (), [("Action, conjured", 1), ("Bonus Action, conjured", 2)], [("Action", 0), ("Bonus Action", 1)]),
    (4, (CACHE,), [("Action", 0)], [("Action", 0)]),
])
def test_gather_sand_is_free_where_a_sand_source_is_in_range(cl, cache, first, then):
    f = fight(GATHER, *cache, cl=cl)
    for ways in (first, then):  # its own Sand Terrain is a Source for the next one
        assert {c.display_name.split(" at ")[0] for c in offers(f, "Gather Sand")} == {f"Gather Sand: {way}" for way, _ in ways}
        before = f.pool("cp")
        press(f, f"Gather Sand: {ways[0][0]}", at=(f.foe.position.x, f.foe.position.y))
        assert f.pool("cp") == before - ways[0][1]


# ----------------------------------------------------------------------------------------------- a paid share or rider on a base art
@pytest.mark.parametrize("base, rider, button, cost, who, left", [
    ("WEATHER_BASE_SKY_MANTLE", "weather.shared_weather_favor_1_cp_on_sky_mantle_2_cp_at_foundation", "Sky Mantle: Wind", 3, ALLY, "speed_ft"),
    ("TAL_GRAVITY_WEIGHT_SHIFT_BASE", "gravity.weight_arts_counters#shared_weight", "Weight Shift: Body Lightening, shared", 1, ALLY, "check_mode"),
    ("SMOKE_BASE_SMOKE_VEIL", "smoke.choking_clouds_walls_chimney_teleports#black_lung_cloud", "Smoke Veil + Black-Lung Cloud", 1, FOE, "poisoned"),
])
def test_a_paid_rider_reaches_the_one_it_is_for(base, rider, button, cost, who, left):
    f = fight(base, T + rider)
    here, at = f.me.position, Position(x=f.me.position.x + 3, y=f.me.position.y)
    f.foe.position, f.e.state.actors[ALLY].position = at, Position(x=here.x, y=here.y + 1)
    before = f.pool("cp")
    press(f, button, target=None if who == FOE else ME, at=(at.x, at.y) if who == FOE else None)
    script(f.e, [2] + [3] * 8)
    zones.on_turn_start(f.e, f.e.state.actors[who])
    bearer = f.e.state.actors[who]
    marks = [m.target_field for m in bearer.modifiers.values()] + [c.condition_id for c in bearer.conditions.values()]
    assert (before - f.pool("cp"), any(m.endswith(left) for m in marks)) == (cost, True), marks


def test_readings_tell_the_printed_facts():
    """Abilities that read a creature tell only the facts they print ("facts" of the read_creature effect)."""
    for ability, button, wanted, untold in (
            ("tianxia.origin_insight.triage_mind", "Triage Mind", ("half its HP or less", "under Poisoned"), "Armor Class"),
            ("KARMA_BASE_LEDGER_EYE", "Ledger Eye", ("under Poisoned",), "HP"),
            ("HUNGER_BASE_TASTE_THE_QI", "Taste the Qi", ("creature type", "under Poisoned"), "HP")):
        f = Fight([ability])
        f._give(FOE, {"type": "condition", "condition": "poisoned", "applies_to": "target"})
        f.foe.current_hp = f.foe.maximum_hp // 3
        f.e.state.current_actor_id = ME
        ready(f.e)
        before = len(f.e.events)
        use_button(f.e, button, FOE)
        told = " ".join(str(event.payload.get("log")) for event in f.e.events[before:])
        assert all(fact in told for fact in wanted) and untold not in told, (ability, told)


def held(who, ending):
    return any(c.condition_id.split(".actor:")[0].endswith(ending) for c in who.conditions.values())


def test_condition_answer_strikes_whoever_caused_it():
    """Karmic Mirror: the foe that frightened a Red Thread ally saves, and on a failure bears that same condition."""
    f = Fight(["tianxia.talent.karma.harm_returned_karmic_mirror_burden_of_deeds#karmic_mirror"], cl=15, qi=20)
    f.e._apply_condition(f.foe, mark_condition_id("Debt Imprint", ME), "test", ME, expires_on="UNTIL_REMOVED", data={})
    f.e._apply_condition(f.ally, mark_condition_id("Red Thread", ME), "test", ME, expires_on="UNTIL_REMOVED", data={})
    f.save(ALLY, "WIS", success=False, condition="frightened")
    assert (held(f.foe, "frightened"), held(f.foe, "debt_imprint"), f.pool("qi")) == (True, False, 16)


def test_one_printed_option_is_asked_once(monkeypatch):
    """Candle Against the Dark spells its one option out in several entries; a player who passes is not asked again."""
    f = Fight([SPIRIT + "candlemaker.feature.candle_against_the_dark"], cl=10, primary="Resonance", resonance=9)
    f.e.typed_ask_reactors = {ME}
    reaction_plan.apply(f.e, {ME: {"all": "ask"}}, {})
    asked = []
    monkeypatch.setattr(reaction_moment, "_ask", lambda moment, reactor, answers, **rest: asked.append((moment.checkpoint, len(answers))) or {})
    f.i_force_save(ME, "WIS", condition="frightened")
    assert asked == [("D20_REROLL_SAVE", 1)]


def test_mark_spent_by_a_later_event_is_no_price_now():
    """Wick of the Self places the mark that its own follow-up spends, so the button is there without a mark."""
    f = Fight([SPIRIT + "candlemaker.feature.wick_of_the_self"], cl=10, primary="Resonance", resonance=9)
    f.e.state.current_actor_id = ME
    ready(f.e)
    assert any(c.display_name == "Wick of the Self" for c in f.e.legal_candidates())


def test_condition_bonus_reaches_every_ability_check():
    """Festival of Ten Thousand Listeners: +2 on checks, which only the Qiweaving reader used to see."""
    f = Fight(["tianxia.talent.scoundrel.reliances_reversals#counter_theft"], cl=15, focus=1)
    f._give(ME, {"type": "condition", "condition": "festival", "applies_to": "target", "duration": {"kind": "minutes", "amount": 1},
                 "condition_data": {"rule": {"check_bonus": {"ALL": 2}}}})
    modifiers = []
    for _ in range(2):
        seen = len(f.e.events)
        f.me.reaction_available = True
        intent = f.e._active_intent = f._intent(FOE, ME)
        typed_reactions.on_attacked(f.e, f.foe, f.me, {"attack_bonus": 9, "damage_type": "SLASHING", "reach_ft": 5}, intent)
        modifiers += [e.payload["actor"]["modifier"] for e in f.e.events[seen:] if e.event_type == "CHECK_ROLLED"]
        f.me.conditions = {}
        f.me.resources["resource:core.martial_focus"] = 1
    assert modifiers[0] == modifiers[1] + 2


def test_repeated_save_of_an_area_is_offered_for_an_ally():
    """Harangue: the frightened ally in the area saves again; the button used to look only at the user and one target."""
    f = Fight(["tianxia.talent.warleader.rallying_speech_harangue_rousing_claxon_shouts_expend_focus_1_sr_per_ally#harangue"], cl=15, focus=1)
    f.e._apply_condition(f.ally, "condition:typed.frightened", "test", FOE, expires_on="UNTIL_REMOVED",
                         data={"repeat_save": {"ability": "WIS", "dc": 1, "when": "end"}})
    f.me_uses("Harangue")
    assert not held(f.ally, "frightened")


def test_a_sense_for_some_kinds_of_creature_shows_only_those():
    """Ghost Sight reaches 60 feet, but only to spirits and the dead."""
    f = Fight([SPIRIT + "exorcist.feature.ghost_sight_and_name_the_intruder"], cl=10)
    reach = []
    for kind in ("Humanoid", "Spirit"):
        f.foe.creature_types = (kind,)
        f.e._append_event("TURN_ENDED", "test", actor_id=ME, payload={})
        reach.append(senses.reach(f.e, f.me, "spiritual_sense", f.foe))
    assert reach == [0, 60]


KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + w, "name": w, "quantity": 1} for w in ("qiang", "dao")]}}


@pytest.mark.parametrize("ability,button,reaches", [
    ("tianxia.talent.spear.pinning_strike_1_turn_on_spear_hit_1_resource_or_focus", "Qiang (Spear) attack + Pinning Strike", True),
    ("tianxia.talent.spear.pinning_strike_1_turn_on_spear_hit_1_resource_or_focus", "Dao (Saber / Broadsword) attack + Pinning Strike", False),
])
def test_a_weapon_aspect_talent_reaches_that_weapons_plain_attack(ability, button, reaches):
    """"On spear hit" is any hit with a spear; the talent used to reach only the Spear Aspect's own techniques."""
    f = Fight([ability], qi=5, focus=1, cl=17, kit=KIT)
    assert any(c.display_name.startswith(button) for c in f.e.legal_candidates()) == reaches


def test_a_check_bonus_reaches_the_cultivation_check_it_names():
    """Lotus Smoke gives +1 to Cultivation Checks; the name was lost on the way to the roll."""
    rolled = []
    for bonus in ({}, {"Cultivation Check": 1}):
        f = Fight(["SPEAR_BASE_SPEAR_THRUST"], cl=10)
        if bonus:
            f.e._apply_condition(f.me, "condition:typed.zone_effect", "test", ME, expires_on="UNTIL_REMOVED", data={"rule": {"check_bonus": bonus}})
        source = next(a.source_definition_id for a in f.e.action_catalog.values() if a.owner_id == ME)
        rolled.append(cultivation_check_detail(f.e, f.me, {"pb": 4, "key_mod": 2}, 15, source)[0])
    assert rolled[1].modifier == rolled[0].modifier + 1


def test_a_ranged_only_rule_leaves_melee_attacks_alone():
    """Cloud Shroud's wind hinders ranged attacks; the printed "ranged" used to be dropped on the way to the roll."""
    f = Fight(["SPEAR_BASE_SPEAR_THRUST"], cl=10)
    f.e._apply_condition(f.me, "condition:typed.zone_effect", "test", ME, expires_on="UNTIL_REMOVED",
                         data={"rule": {"ranged_attacks_have": "DISADVANTAGE", "ranged_attacked_with": "ADVANTAGE"}})
    modes = [str(f.e._attack_mode(a, b, ranged=ranged)).split(".")[-1] for a, b in ((f.me, f.foe), (f.foe, f.me)) for ranged in (True, False)]
    assert modes == ["DISADVANTAGE", "NORMAL", "ADVANTAGE", "NORMAL"]


def test_a_versatile_weapon_answers_to_the_word():
    """Its printed property is "Versatile 1d10"; the die used to stay in the word, so Long Grip never reached it."""
    f = Fight([T + "weapons.foundation_arsenal_mastery#shifting_grip_scripture"], cl=10, kit=KIT)
    assert any(a.display_name == "Dao (Saber / Broadsword) attack (reach +5 ft)" for a in f.e.action_catalog.values())


def test_a_bonus_kept_for_the_next_attack_outlives_the_instant_that_gave_it():
    """Banked Ember: the flare's Fire damage waits for the bearer's next attack; an instant ability used to lose it at once."""
    f = Fight([T + "fire.banked_ember"], cl=10, focus=1)
    f.me_uses("Banked Ember: Plant in a creature or its weapon", target=ME)
    f.me_uses("Banked Ember: Flare: Fire damage on the bearer's next attack", target=ME)
    f.me_hits()
    assert [e.payload["damage_type"] for e in f.e.events if e.event_type == "DAMAGE_COMMITTED"] == ["BLUDGEONING", "FIRE"]


def test_an_answer_to_one_target_also_answers_a_weapon_attack():
    """Subvert Harm: "alone" counts a technique's targets; a weapon attack has no technique in flight and has only one."""
    f = Fight([T + "fate.words#subvert_harm"], cl=10, qi=10, focus=1)
    f.foe_hits()
    assert any(e.event_type == "SAVE_ROLLED" and "subvert_harm" in e.payload["reason"] for e in f.e.events)


def test_a_teleport_out_of_an_area_is_answered_and_undone():
    """Frozen River Reversal: a marked creature that teleports off the Lattice is back where it stood when its save fails."""
    f = Fight(["ICE_BASE_CRYSTALLIZE_PATH", T + "ice.tactical_reactions_lattice_manipulation#frozen_river_reversal"], cl=10, qi=20)
    start = f.foe.position
    press(f, "Crystallize Path", at=(start.x, start.y))
    away = start.model_copy(update={"x": start.x + 6})
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == FOE)
    ended = []
    for die in (20, 1):
        f.foe.position, f.me.reaction_available = start, True
        f.e._apply_condition(f.foe, mark_condition_id("Fracture Mark", ME), "test", ME, expires_on="UNTIL_REMOVED", data={"count": 1})
        f.e._active_intent = f._intent(FOE, FOE)
        script(f.e, [die, 4, 4, 4])
        typed_executor.teleport_subject(typed_executor.Context(f.e, f.foe, action, away, {"numbers": {"pb": 4, "save_dc": 15}}, [f.foe], f.foe, {}), f.foe, away)
        f.e._active_intent = None
        ended.append(f.foe.position)
    assert ended == [away, start]


def test_cultivation_check_weighs_the_two_sources():
    from tests.test_feed_summary import format_history_feed, render, visible

    f = Fight(["SPEAR_BASE_SPEAR_THRUST"], cl=10)
    source = next(a.source_definition_id for a in f.e.action_catalog.values() if a.owner_id == ME)
    for level, mode in [(6, "ADVANTAGE"), (14, "DISADVANTAGE"), (10, "NORMAL")]:
        roll, _ = cultivation_check_detail(f.e, f.me, {"cl": 10}, 15, source, foe={"source_cl": level})
        assert roll.mode == mode
        if level != 10:
            feed = format_history_feed([f.e.events[-1].model_dump(mode="json")], [roll.model_dump(mode="json")],
                                       post_state={}, actor_names={ME: "Tester"}, definition_names={source: "Break seal"})
            line, = visible(render([feed]))
            assert mode.capitalize() in line and "4 levels" in line


def test_six_levels_higher_ends_a_technique_without_a_roll_or_extra_margin():
    from combat.effect_endings import _check

    f = Fight(["SPEAR_BASE_SPEAR_THRUST"], cl=10)
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, None, {"numbers": {"cl": 10}}, [f.foe], f.foe)
    f.e._apply_condition(f.foe, "condition:typed.bound", action.source_definition_id, FOE,
                         expires_on="UNTIL_REMOVED", data={"source_cl": 4})
    held = next(c for c in f.foe.conditions.values() if c.condition_id == "condition:typed.bound")
    before = len(f.e.events)
    assert _check(ctx, f.foe, held, {"name": "Cultivation Check"}) == 0
    assert [e.event_type for e in f.e.events[before:]] == ["PASSIVE_TRIGGERED"]
