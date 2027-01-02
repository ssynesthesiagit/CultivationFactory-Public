"""Pools, marks and bonuses that hold at an event or in a state: one table per shape, so a record that stops compiling or firing is caught."""
import pytest

from combat import typed_reactions
from combat.attack_reach import melee_reach
from combat.gate2_runtime_models import ActionIntent, DiceSpec
from combat.stealth import HIDDEN
from tests import h1_support
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, ready, script, use
from tests.test_auto_martial import DAGGER_PAIR_KIT
from tests.test_powers_answers import SWORD_KIT

T = "tianxia.talent."
EYE = T + "the_hidden_eye."


def mark(f, name, who=FOE):
    f._give(who, {"type": "mark", "mark": name, "applies_to": "target"})


def marked(f, name):
    return any(name.lower().replace(" ", "_") in str(c).lower().replace(" ", "_") for c in f.foe.conditions.values())


def turn_start(f, who=ME):
    f.e.state.current_actor_id = who
    typed_reactions.on_turn_start(f.e, f.e.state.actors[who])


def press(f, name, target=None, dice=(15, 15, 1, 1, 1, 1, 1, 1, 1, 1)):
    f.me.reaction_available = True
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, list(dice))
    use(f.e, name, target)


def kill(f):
    f.foe.current_hp = 1
    f.me_hits()


def fill_uses(f):
    for key in f.me.resources:
        if "uses" in key:
            f.me.resources[key] = 1


# A pool that comes back when something happens.
@pytest.mark.parametrize("ids, pool, mark_name, expected", [
    (["TAL_DAEMONIC_CULTIVATION_DEVOUR_ESSENCE"], "devoured_essence", None, 1),
    ([EYE + "research_talents_combat_payoffs_vs_analyzed_foes#adroit_focus"], "focus", "Analyzed", 1),
    ([EYE + "research_talents_combat_payoffs_vs_analyzed_foes#adroit_focus"], "focus", None, 0),
    (["insight.red-execution-discipline"], "focus", "Execution Mark", 1),
], ids=["devour-essence", "adroit-focus", "adroit-unmarked", "red-execution"])
def test_pool_on_a_kill(ids, pool, mark_name, expected):
    f = Fight(ids, **{pool: 0})
    if mark_name:
        mark(f, mark_name)
    kill(f)
    assert f.pool(pool) == expected


def test_radiance_once_a_scene():
    f = Fight(["insight.radiance-s-blessing"], qi=0)
    fill_uses(f)
    turn_start(f)
    assert f.pool("qi") == 4
    f.me.resources["resource:core.qi"] = 0
    f.next_round()
    turn_start(f)
    assert f.pool("qi") == 0


# A state I enter, then a miss pays it off.
FALSE = T + "jester.false_opening_pratfall_focus"
REED = T + "flowing_river.reed_in_storm_patient_water_focus#reed_in_storm"


def test_false_opening():
    f = Fight([FALSE], focus=0)
    ac = f.e._ac_modifier(f.me)
    f.foe_misses()
    assert f.pool("focus") == 0
    press(f, "False Opening")
    assert f.e._ac_modifier(f.me) == ac - 2
    f.foe_misses()
    assert f.pool("focus") == 1


def test_reed_in_storm():
    f = Fight([REED], focus=0)
    f.foe_misses()
    assert f.pool("focus") == 0
    press(f, "Dodge")
    f.foe_misses()
    assert f.pool("focus") == 1


# Something on my hit against the right target.
def test_arc_primer():
    f = Fight([T + "lightning.ozone_reading_arc_primer"])
    mark(f, "Charged")
    press(f, "Ozone Reading & Arc Primer", FOE)
    assert marked(f, "Arc Primer")
    hp = f.foe.current_hp
    f._give(FOE, {"type": "damage", "flat": 5, "damage_types": ["lightning"], "applies_to": "target"})
    assert hp - f.foe.current_hp == 9 and not marked(f, "Arc Primer")


def test_comet_adept():
    f = Fight(["insight.comet-adept", "STARS_BASE_STARBOLT"], qi=5)
    mark(f, "Stellar Mark")
    press(f, "Starbolt", FOE)
    total = sum(x.payload["hp_damage"] for x in f.e.events if x.event_type == "DAMAGE_COMMITTED")
    assert 2000 - f.foe.current_hp == total and total > 0
    assert any(x.event_type == "MOVEMENT_COMMITTED" for x in f.e.events) and any(x.event_type == "PASSIVE_TRIGGERED" for x in f.e.events)


def test_absolute_exposure():
    name = EYE + "heaven_keeps_no_secret_from_the_patient_eye_absolute_exposure_assassination_mark"
    f = Fight([name])
    fill_uses(f)
    press(f, "Heaven Keeps No Secret from the Patient Eye", FOE)
    assert marked(f, "Analyzed")
    f.me_hits()
    assert any(x.event_type == "DAMAGE_ROLLED" and name in x.payload["reason"] for x in f.e.events)


def test_nightmare_feaster():
    f = Fight(["insight.nightmare-feaster", "tianxia.talent.dreams.nightmare_glimpse_nightmare"])
    mark(f, "Dream Seed")
    press(f, "Nightmare Glimpse", FOE)
    assert f.me.temporary_hp == 4


# Answers to what the foe or an ally does.
def test_burden_the_blade(monkeypatch):
    monkeypatch.setattr(h1_support, "foe_bundle", lambda cl: h1_support.bundle([], actor_id=FOE, cl=10, kit=SWORD_KIT))
    f = Fight([T + "earth.burden_the_blade_the_ground_keeps_score_burden#burden_the_blade"])
    lost = []
    for burdened in (False, True):
        f.e.state.current_actor_id, f.foe.action_available = FOE, True
        hp = f.me.current_hp
        script(f.e, [19, 6])
        if burdened:
            mark(f, "Burden Mark")
            f.e.typed_reaction_rows[ME] = [row for row in f.e.typed_reaction_rows[ME] if "burden_the_blade" in row["feature_id"]]
        use(f.e, "Jian (Straight Sword) attack", ME, actor_id=FOE)
        lost.append(hp - f.me.current_hp)
    assert lost == [lost[0], lost[0] // 2] and lost[0] and not marked(f, "Burden Mark")


def test_masters_presence():
    f = Fight([T + "warleader.core_shouts_morale_miracles#master_s_presence"])
    turn_start(f, ALLY)
    assert f.ally.temporary_hp == 4


def test_identify_rhythms():
    f = Fight([EYE + "research_talents_combat_payoffs_vs_analyzed_foes#identify_rhythms"])
    mark(f, "Analyzed")
    spec = {"attack_bonus": 5, "damage": DiceSpec(count=1, sides=4, modifier=0), "damage_type": "SLASHING", "reach_ft": 5}
    intent = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version, actor_id=FOE, target_ids=(ME,))
    f.me.reaction_available = True
    f.e.state.current_actor_id = FOE
    typed_reactions.on_attacked(f.e, f.foe, f.me, spec, intent)
    assert any(x.event_type == "REACTION_RESOLVED" for x in f.e.events)


def test_poise_marks_the_source():
    f = Fight(["insight.poise-tempered-presence"])
    fill_uses(f)
    f.save(ME, "WIS", success=True, condition="frightened")
    assert marked(f, "Beauty Mark")


def test_blood_reversal():
    f = Fight(["insight.legacy-blood-reversal", "BLOOD_BASE_BLOOD_THREAD"], qi=5)
    f.me.current_hp -= 20
    hp = f.me.current_hp
    press(f, "Blood Thread", FOE)
    assert f.me.current_hp - hp == 6 and f.pool("qi") <= 3


# Bonuses on my own moves.
def test_moving_target():
    f = Fight([T + "athletics.moving_target_motion"])
    ac = f.e._ac_modifier(f.me)
    f.e.state.current_actor_id = ME
    f.e._append_event("TURN_STARTED", "test", actor_id=ME, payload={})
    start = f.me.position
    moves = [c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Move to ")]
    away = lambda n: max(abs(int(v) - w) for v, w in zip(n[8:].split(","), (start.x, start.y)))
    press(f, max(moves, key=away))
    assert f.e._ac_modifier(f.me) == ac + 2


def test_seven_star_rhythm():
    f = Fight(["insight.seven-star-battle-rhythm", T + "stars.comets_anchors_seven_star_steps#seven_star_step"], qi=5)
    press(f, "Seven-Star Step")
    assert any("roll" in str(c).lower() for c in f.me.conditions.values())


def test_winter_tempered_body():
    f = Fight(["insight.winter-tempered-body", T + "ice.frost_sheathed_guard_bonus_action_30_ft_1_min_1_cp"], qi=5)
    press(f, "Frost-Sheathed Guard", ME)
    assert f.me.temporary_hp == 4 + 2 + 4


def test_burden_mark_adept_answers_a_spent_mark():
    f = Fight(["insight.burden-mark-adept"])
    mark(f, "Burden Mark")
    f._give(FOE, {"type": "spend_mark", "mark": "Burden Mark", "applies_to": "target"})
    assert any(x.event_type == "PASSIVE_TRIGGERED" for x in f.e.events)


@pytest.mark.parametrize("cl, extra", [(3, 1), (17, 2)], ids=["low", "high"])
def test_harmonic_weakness(cl, extra):
    f = Fight(["TAL_SOUND_HARMONIC_WEAKNESS"], cl=cl)
    f.foe.creature_types = ("Construct",)
    f.me_hits()
    assert marked(f, "Harmonic Weakness")
    hp = f.foe.current_hp
    press(f, "Unarmed Strike", FOE, dice=(15,) + (1,) * 8)
    thunder = sum(x.payload["hp_damage"] for x in f.e.events if x.event_type == "DAMAGE_COMMITTED" and "HARMONIC" in str(x.source_definition_id))
    assert thunder == extra, [(x.source_definition_id, x.payload) for x in f.e.events if x.event_type == "DAMAGE_COMMITTED"]


# An answer to a hit, limited by how the hit came about.
PAIR = "tianxia.talent.dual_wielding."
PAIRED = PAIR + "pair_talents_modify_or_replace_paired_strike#"


def own(f, kind, source, **match):
    """What this ability's own events of a kind say."""
    return [x for x in f.e.events if x.event_type == kind and source in f"{x.source_definition_id} {x.payload}"
            and all((x.payload or {}).get(k) == v for k, v in match.items())]


def paired(name, **pools):
    f = Fight(["TAL_DUAL_WIELDING_TWIN_WEAPON_TRAINING", name], kit=DAGGER_PAIR_KIT, **pools)
    f.me_hits("Bi Shou (Dagger) attack")
    assert not own(f, "PASSIVE_TRIGGERED", name) and not own(f, "RESOURCE_SPENT", "martial_focus")
    f.me_hits("Bi Shou (Dagger) (copy 2) Paired Strike")
    return f


def test_second_unarmed_hit_flows():
    f = Fight(["TAL_IRON_FIST_FLOWING_COMBINATION"], focus=0)
    counts = []
    for _ in range(2):
        f.me_hits("Unarmed Strike (Iron Fist)")
        counts.append((len(own(f, "DAMAGE_ROLLED", "FLOWING_COMBINATION")), f.pool("focus")))
    assert counts == [(0, 0), (1, 1)]


def test_paired_strike_answers():
    f = paired(PAIRED + "dancing_display")
    assert any("no_opportunity" in c for c in f.foe.conditions)
    f = paired(PAIRED + "dizzying_combination")
    assert own(f, "MODIFIER_APPLIED", "dizzying", target_field="speed_halved")
    f = paired(PAIR + "high_low_combination_expend_focus", focus=1)
    assert any("prone" in c for c in f.foe.conditions) and own(f, "RESOURCE_SPENT", "martial_focus")


def test_defensive_whirl_hampers_attacks_on_me_only():
    f = paired(PAIRED + "defensive_whirl", focus=1)
    seen = {}
    for who in (ALLY, ME, ME):
        f.foe_hits(who=who)
        seen.setdefault(who, []).append([x for x in f.e.events if x.event_type == "ATTACK_ROLLED" and x.actor_id == FOE][-1].payload["mode"])
    assert seen == {ALLY: ["NORMAL"], ME: ["DISADVANTAGE", "DISADVANTAGE"]}


def test_failed_shove_leaves_an_opening():
    f = Fight(["TAL_BRUTE_BREAK_DEFENSES"])
    press(f, "Shove: Prone", FOE, dice=(1, 1, 1))
    assert own(f, "MODIFIER_APPLIED", "BREAK_DEFENSES", value="ADVANTAGE")


def test_deadly_strike_needs_me_hidden():
    f = Fight(["TAL_THE_HIDDEN_EYE_DEADLY_STRIKE"], focus=1)
    f.me_hits()
    assert not own(f, "DAMAGE_COMMITTED", "DEADLY_STRIKE")
    f.e._apply_condition(f.me, HIDDEN, "test", ME, expires_on="END_OF_SCENE")
    f.me_hits()
    bonus = [x.payload["dice"] for x in own(f, "DAMAGE_ROLLED", "DEADLY_STRIKE")]
    assert 4 in [x.payload["hp_damage"] for x in own(f, "DAMAGE_COMMITTED", "DEADLY_STRIKE")] and [len(dice) for dice in bonus] == [4]


def test_waning_mark_uses_the_targets_senses_when_the_shot_was_fired():
    bow = {"item_id": "tianxia.mortal.weapon.gong_jian", "name": "gong_jian", "quantity": 1}
    for who, condition, expected in [(ME, HIDDEN, True), (ME, "condition:typed.deafened", False), (FOE, "condition:typed.deafened", True)]:
        f = Fight(["version.yin.waning_assassin"], kit={"starting_kit": {"items": [bow]}})
        f.foe.position = f.foe.position.model_copy(update={"x": 8})
        f.e._apply_condition(f.e.state.actors[who], condition, "test", who, expires_on="END_OF_SCENE")
        press(f, "Gong Jian (Bow and Arrow) attack", FOE)
        assert marked(f, "Waning Mark") is expected
        assert all(c.condition_id != HIDDEN for c in f.me.conditions.values())


def in_darkness(ids, button="Darkness", meld=None):
    f = Fight(ids)
    if meld:
        f.me_uses(meld, ME)
    f.me.resources["resource:core.qi"] = 5
    f.e.state.current_actor_id = ME
    f.e._append_event("TURN_STARTED", "test", actor_id=ME, payload={})
    f.me_uses(f"{button} at {f.me.position.x},{f.me.position.y}")
    return f


def test_dark_slaughter_only_inside_my_darkness_and_once():
    f = Fight(["TAL_DARK_DARK_SLAUGHTER"])
    f.me_hits()
    assert not own(f, "PASSIVE_TRIGGERED", "DARK_SLAUGHTER")
    f = in_darkness(["TAL_DARK_DARK_SLAUGHTER", "TAL_DARK_PERSISTENT_DARKNESS"], "Darkness + Persistent Darkness", "Meld: Dark Slaughter")
    f.me_hits()
    assert len(own(f, "PASSIVE_TRIGGERED", "DARK_SLAUGHTER")) == 1


def test_meridian_economy_returns_one_of_two():
    known = ["insight.meridian-economy", "TAL_DARK_DARK_SLAUGHTER"]
    assert in_darkness(known).pool("qi") == 5
    assert in_darkness(known, "Darkness + Persistent Darkness").pool("qi") == 4


# The Piercing Needle: Feint opens the foe, Fatal Thrust answers the hit, and asks for one owned Exploit.
NEEDLE = "tianxia.talent.the_piercing_needle."
EXPLOIT = NEEDLE + "exploit_talents_apply_1_exploit_per_fatal_thrust#"
THRUST = "THE_PIERCING_NEEDLE_BASE_FATAL_THRUST"


def needle(*exploits, feint=True, dice=(15, 15, 1, 1, 1, 1, 1, 1, 1, 1), **pools):
    f = Fight(["TAL_FENCING_FEINT", THRUST, *exploits], kit=DAGGER_PAIR_KIT, **pools)
    if feint:
        f.me_uses("Feint")
    press(f, "Bi Shou (Dagger) attack", dice=dice)
    return f


def thrusts(f):
    return [x.payload["expression"] for x in own(f, "DAMAGE_ROLLED", THRUST)]


def test_fatal_thrust_needs_an_opening():
    assert not thrusts(needle(EXPLOIT + "chest_strike", feint=False))
    f = needle(EXPLOIT + "chest_strike")
    assert thrusts(f) == ["3d6+0"] and len(own(f, "SAVE_ROLLED", THRUST)) == 1


def test_dice_added_to_my_hit_double_on_a_critical():
    assert thrusts(needle(dice=(20, 20, *[1] * 12))) == ["6d6+0"]


@pytest.mark.parametrize("exploit, happens", [
    (EXPLOIT + "hamstring", "speed_halved"),
    (EXPLOIT + "distracting_blades", "no_opportunity_attacks"),
    (NEEDLE + "sovereign_duelist_techniques#empty_hand_open_meridian", "healing_reduction"),
], ids=["hamstring", "distracting-blades", "empty-hand"])
def test_an_exploit_lands_with_fatal_thrust(exploit, happens):
    f = needle(exploit, focus=1)
    assert happens in str(f.foe.conditions) + str(f.foe.modifiers)


def test_an_exploit_i_cannot_pay_for_is_not_offered():
    soul = NEEDLE + "core_needle_arts#soul_strike"
    assert len(own(needle(soul, focus=1), "SAVE_ROLLED", THRUST)) == 1
    assert not own(needle(soul, focus=0), "SAVE_ROLLED", THRUST)


def test_an_art_that_strikes_far_does_not_lengthen_the_fighters_reach():
    f = Fight([NEEDLE + "core_needle_arts"], cl=12, kit=SWORD_KIT)
    assert any(row.range_ft == 30 for row in f.e.action_catalog.values() if row.source_definition_id.endswith("#vacuum_slice"))
    assert melee_reach(f.e, f.me) == 5


def test_a_barred_dash_is_not_offered_as_a_footwork_either():
    f = Fight(["tianxia.path.body_refining.feature.stomping_step"])
    names = lambda: {c.display_name for c in f.e.legal_candidates()}  # noqa: E731
    assert {"Stomping Step: Dash", "Stomping Step: Disengage"} <= names()
    f._give(ME, {"type": "condition", "condition": "no_dash"})
    assert names() & {"Stomping Step: Dash", "Stomping Step: Disengage", "Dash"} == {"Stomping Step: Disengage"}


def test_skewer_applies_two_exploits(monkeypatch):
    """Skewer costs one Martial Focus and asks for two of the others; it is not offered inside itself."""
    asked = []

    def answer(engine, intent, checkpoint, chooser, choice, options, **kw):
        if choice == "choice:needle.rider_step":  # Graceful Footwork: stay
            return []
        asked.append(options)
        skewer = [label for label in options if "skewer" in label]
        return skewer or list(options)[:kw["maximum"]]

    monkeypatch.setattr("combat.needle.ask", answer)
    f = needle(EXPLOIT + "skewer", EXPLOIT + "hamstring", EXPLOIT + "distracting_blades", focus=1)
    assert [len(options) for options in asked] == [3, 2] and f.pool("focus") == 0
    assert "speed_halved" in str(f.foe.conditions) + str(f.foe.modifiers) and "no_opportunity_attacks" in str(f.foe.conditions)


def test_captor_stops_at_one_and_gentle_shove_moves_an_ally_without_harm():
    f = Fight(['version.chains.merciful_captor_scripture', 'TAL_CHAINS_CHAIN_LASH_BASE'], cl=17, qi=30)
    f.foe.current_hp = 2
    f.me_hits('Chain Lash: Strike only')
    assert f.foe.current_hp == 1
    assert f.e._has_condition(f.foe, "bound") and f.e._effective_speed(f.foe) == f.foe.speed_ft - 10
    f.e.state.current_actor_id = FOE
    f.e._system_start_turn()
    script(f.e, [20, 20])
    use(f.e, "Escape source restraint", actor_id=FOE)
    assert not f.e._has_condition(f.foe, "bound")
    f = Fight(['version.brute.gentle_giant'], cl=17, qi=30)
    before, hp = f.ally.position, f.ally.current_hp
    f.me_uses('Gentle Giant', target=ALLY)
    assert f.ally.position != before and f.ally.current_hp == hp


def test_hidden_carrier_must_wait_and_sentinel_roots_only_after_dodge():
    from combat.mark_limits import count
    f = Fight(['version.disease.hidden_carrier_scripture', 'DISEASE_BASE_SOW_THE_FEVER_SEED'], cl=17, qi=30)
    f.me_hits('Sow the Fever Seed')
    assert marked(f, 'Contagion Token') and not count(f.e, f.me, f.foe, 'Contagion Token')
    assert any(c.data.get("hidden") and "Contagion Token" in c.data.get("label", "") for c in f.foe.conditions.values())
    f.e._system_start_turn()
    assert count(f.e, f.me, f.foe, 'Contagion Token') == 1
    f = Fight(['version.flowing_river.still_water_sentinel'], cl=17, qi=30)
    assert all(c.display_name != 'Still Water Sentinel' for c in f.e.legal_candidates())
    f.me_uses('Dodge')
    f.me_uses('Still Water Sentinel')
    assert f.e._effective_speed(f.me) == 0


def test_bonded_animal_keeps_its_bite_and_grows_into_independent_assault():
    version = ['version.beastmastery.beast_companion_tamer']
    choice = h1_support.compile_character(h1_support.sheet(version, cl=5), actor_id=ME,
                                          summon_plan={'beasts': ['cat', 'wolf']})
    assert choice['summon_options']['picked'] == ['cat']
    assert [b['actor_template']['display_name'] for b in choice['summons'] if b['summon']['group'].startswith('beast')] == ['Cat']
    f = Fight(version, cl=15)
    wolf = next(a for a in f.e.state.actors.values() if a.owner_id == ME)
    assert wolf.maximum_hp == 125 and wolf.summon['command'] == 'free'
    f.e.state.current_actor_id = wolf.entity_id
    f.e._system_start_turn()
    assert any(c.display_name == 'Companion Strike' for c in f.e.legal_candidates())
    script(f.e, [18, 18])
    use(f.e, 'Bite', FOE, actor_id=wolf.entity_id)
    assert f.foe.current_hp < f.foe.maximum_hp


def test_siege_burst_and_soul_lash_use_the_recipient_kind():
    f = Fight(['version.destruction.siege_bound_scripture', T + 'destruction.blast_shapes#calamity_form'])
    f.ally.creature_types = ('Construct',)
    script(f.e, [1] * 30)
    f.me_uses(next(c.display_name for c in f.e.legal_candidates() if 'burst at 3,6' in c.display_name))
    assert (f.ally.maximum_hp - f.ally.current_hp, f.foe.maximum_hp - f.foe.current_hp) == (7, 4)
    for kind, roll in [('Human', '3d6+2'), ('Ghost', '3d8+2')]:
        f = Fight(['version.chains.soul_shackle_scripture', 'TAL_CHAINS_CHAIN_LASH_BASE'])
        f.foe.creature_types = (kind,)
        f.me_hits('Chain Lash: Strike only')
        assert [x.payload['expression'] for x in f.e.events if x.event_type == 'DAMAGE_ROLLED'] == [roll]


def test_thrown_reach_and_free_blast_without_break():
    blast = 'TAL_DESTRUCTION_DESTRUCTIVE_BLAST'
    f = Fight(['version.destruction.hand_of_ruin_scripture', blast], kit=DAGGER_PAIR_KIT)
    f.foe.position = f.foe.position.model_copy(update={'x': f.me.position.x + 4})
    f.me_hits('Destructive Blast')
    assert f.foe.current_hp < f.foe.maximum_hp
    f = Fight(['version.destruction.slow_building_ruin_scripture', blast, T + 'destruction.blast_types#crushing_break'], qi=30)
    start = f.foe.position
    press(f, 'Destructive Blast + Crushing Break', FOE, (18, 18, *[1] * 16))
    assert f.foe.position == start and f.foe.current_hp < f.foe.maximum_hp


def test_blood_quench_charges_only_the_first_extended_temper_or_sequence():
    forge = T + "blacksmith.forge_fitted_weapon_forge_fitted_armor_temper#forge_fitted_armor"
    armor, sequence = "Fit Armor: Forge-Fitted Armor (1 minute)", "Tempering Sequence: Soften the workpiece"
    for first, second in ((armor, sequence), (sequence, armor)):
        f = Fight(["version.blacksmith.blood_quench_scripture", "BLACKSMITH_BASE_FIT_ARMOR",
                   "BLACKSMITH_BASE_TEMPER_THE_TOOL", T + "blacksmith.tempering_sequence_forge", forge], qi=30, kit=SWORD_KIT)
        start = f.me.current_hp
        for name in ("Temper the Tool", first, second):
            for _ in range(3):
                f._give(ME, {"type": "mark", "mark": "Forge Mark", "applies_to": "target", "stacking": "PB"})
            press(f, name, ME)
            assert f.me.current_hp == start - (0 if name == "Temper the Tool" else f.me.proficiency_bonus)


def test_contagion_is_placed_once_per_creature_each_turn():
    from combat.mark_limits import count
    from combat.turn_uses import reset_at_turn_start

    f = Fight(["DISEASE_BASE_SOW_THE_FEVER_SEED"], qi=10)
    f.me_hits("Sow the Fever Seed")
    f.me_hits("Sow the Fever Seed")
    assert count(f.e, f.me, f.foe, "Contagion Token") == 1
    reset_at_turn_start(f.e)
    f.me_hits("Sow the Fever Seed")
    assert count(f.e, f.me, f.foe, "Contagion Token") == 2
