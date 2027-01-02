"""Domains, wards, rescues and answers that change a defence, a roll or a pool.
One test per shared rule: what the printed text gives at its moment, and nothing at another."""
import pytest

from combat import armour, attack_provenance, concentration, cost_reductions, effect_cover, typed_reactions
from combat.gate2_runtime_models import ModifierInstance
from combat.typed_executor import condition_attack_penalty, condition_save_penalty, mark_capacity
from tests.foundation_fight import *
from tests.test_powers_fists_shields import KIT
from tests.test_powers_shots_chains import kit

FATE = "tianxia.talent.fate."
UNDO, SERENDIPITY = (FATE + "edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#" + x for x in ("undo_harm_edict", "serendipity_edict"))
MANDALA = FATE + "chain_of_misfortune_execration_word_name_in_red_ink_auspices#complete_mandala_auspice"
LEDGER = FATE + "court_of_the_heavenly_ledger_fate_domain"
AEGIS = "tianxia.talent.protection.sovereign_aegises_unbreakable_citadels#heaven_sheltering_aegis"
GROVE = "tianxia.talent.verdant_growth."
FEVER = "tianxia.talent.disease.court_of_the_crawling_fever_disease_domain"
VALLEY = "TAL_EARTH_VALLEY_THAT_RECEIVES_THE_ARMY"
STILLNESS = "tianxia.talent.pressure_points.sovereign_meridian_techniques#meridian_stillness_field"
WAR_SONG = "tianxia.talent.music.harmonic_meridian_opening_war_song#war_song"
YANG = "tianxia.talent.yang.yang_domain_court_of_unfinished_noon_domain"
YIN = "tianxia.talent.yin.yin_domain_court_of_waning_return_domain"
EMPTY = "tianxia.talent.void.court_of_the_empty_horizon_domain"
BLADES = "tianxia.talent.metal.sovereign_metal_techniques#domain_of_ten_thousand_blades"


def fight(*ids, **kw):
    return Fight(list(ids), **{"cl": 10, "qi": 30, "focus": 1, **kw})


def cast(f, name, target=None, dice=()):
    """Press the button; an area is laid on the square nearest me."""
    f.e.state.current_actor_id = ME
    ready(f.e)
    names = [c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(name)]
    if " at " in names[0]:
        def away(n):
            x, y = n.rsplit(" at ", 1)[1].split(",")[:2]
            return max(abs(int(x) - f.me.position.x), abs(int(y.split()[0]) - f.me.position.y))
        names = [min(names, key=away)]
    script(f.e, list(dice))
    use(f.e, names[0], target)
    return f


def strike(f, by, target, damage=10, die=15):
    """A real attack by anybody, with the answers to it."""
    a, t = f.e.state.actors[by], f.e.state.actors[target]
    f.e.state.current_actor_id = by
    script(f.e, [die, 4])
    spec = {"attack_bonus": 40, "damage": DiceSpec(count=1, sides=4, modifier=damage - 4), "damage_type": "SLASHING", "reach_ft": 5, "source_definition_id": "test:attack"}
    i = ActionIntent(intent_id="y", decision_id="d", candidate_id="c", state_version=f.e.state.state_version, actor_id=by, target_ids=(target,))
    f.e._active_intent = i
    typed_reactions.on_attacked(f.e, a, t, spec, i)
    with attack_provenance.resolving_defenses(f.e, spec):
        f.e._resolve_attack_spec(a, t, spec, i, source_definition_id="test:attack", attack_index=1)
    f.e._active_intent = None


def turn_start(f, who, dice=()):
    actor = f.e.state.actors[who]
    f.e.state.current_actor_id = who
    actor.turns_started += 1
    script(f.e, list(dice))
    typed_reactions.on_turn_start(f.e, actor)


def technique(f, who, dice=()):
    f.e.state.current_actor_id = who
    script(f.e, list(dice))
    typed_reactions.on_technique_start(f.e, f.e.state.actors[who], [], {"numbers": {"_cp_cost": 1}, "source": "test:technique"}, None)


def mark(f, name, who=FOE):
    f._give(who, {"type": "mark", "mark": name, "applies_to": "target", "duration": {"kind": "minutes", "amount": 1}})


def has(actor, name):
    return sum(name in str((c.condition_id, c.data)).lower().replace(" ", "_") for c in actor.conditions.values())


def saves(f, who, die, dc, *more):
    script(f.e, [die, *more])
    return f.e._roll_save(f.e.state.actors[who], "WIS", dc, "test:save").total


def rule(f, actor, **row):
    f.e._apply_condition(actor, "condition:typed.test", "test", FOE, expires_on="END_OF_SCENE", data={"rule": row})


# A ward that answers a wound inside it gives its Temporary HP before that wound, each creature once a round.
def test_an_area_softens_each_wound_once_a_round():
    f = cast(fight(UNDO), "Undo Harm")
    lost = []
    for by, who in ((FOE, ALLY), (FOE, ALLY), (ALLY, FOE)):
        actor = f.e.state.actors[who]
        before = actor.current_hp
        strike(f, by, who, 10)
        lost.append(before - actor.current_hp)
    f.next_round()
    before = f.ally.current_hp
    strike(f, FOE, ALLY, 10)
    assert (*lost, before - f.ally.current_hp) == (4, 10, 4, 4)


# Fate's dice change a roll only where that changes its outcome, on the right side, and once.
@pytest.mark.parametrize("ids, button, target, cl, who, rolls", [
    ([LEDGER], "Court of the Heavenly", None, 15, ALLY, [(10, 14, True), (10, 14, False)]),
    ([LEDGER], "Court of the Heavenly", None, 15, FOE, [(12, 14, False), (12, 10, True), (12, 10, False)]),
    ([SERENDIPITY], "Serendipity", None, 10, ALLY, [(10, 12, False), (10, 14, True), (10, 14, False)]),
    ([SERENDIPITY], "Serendipity", None, 10, FOE, [(10, 12, False)]),
    ([MANDALA], "Complete Mandala", ALLY, 10, ALLY, [(5, 40, False), (5, 14, True), (5, 14, False)]),
], ids=["ledger-ally", "ledger-foe", "serendipity-ally", "serendipity-foe", "mandala"])
def test_fate_moves_a_roll_only_when_it_matters(ids, button, target, cl, who, rolls):
    f = cast(fight(*ids, cl=cl), button, target)
    f.me.reaction_available = False  # Twist of Fate itself is not the question here
    moves = lambda: [e for e in f.e.events if e.event_type == "D20_REWRITTEN" and "TWIST_OF_FATE" not in e.source_definition_id]
    for die, dc, moved in rolls:
        before = len(moves())
        saves(f, who, die, dc, 3, 3, 3)
        assert (len(moves()) > before) == moved, (die, dc)
    if ids == [MANDALA]:  # the bearer's own Reaction pays, and the Auspice is over
        assert (f.ally.reaction_available, has(f.ally, "mandala")) == (False, 0)


# The Aegis holds its bearer at 1 HP once and gives its Temporary HP after the blow, to the one it saved.
@pytest.mark.parametrize("who", [ALLY, ME])
def test_the_aegis_saves_its_bearer_once(who):
    f = cast(fight(AEGIS), "Heaven-Sheltering Aegis", who)
    bearer, other = f.e.state.actors[who], f.e.state.actors[ME if who == ALLY else ALLY]
    ac = bearer.armor_class + f.e._ac_modifier(bearer)
    strike(f, FOE, who, 140)
    saved = bearer.current_hp, bearer.temporary_hp, other.temporary_hp
    strike(f, FOE, who, 140)
    assert (ac, saved, bearer.current_hp) == (18, (1, 25, 0), 0)


# Healing reaches the hurt allies only.
def test_grafts_and_spring_heal():
    f = fight(GROVE + "rooted_lineage_overgrowth_medicinal_grafts#graft_the_wound_shut")
    f.ally.current_hp = 20
    cast(f, "Graft", ALLY)
    assert 20 < f.ally.current_hp < 60
    f = fight(GROVE + "sovereign_grove_arts#spring_after_calamity", cl=15)
    f.ally.current_hp, f.me.current_hp, f.foe.current_hp = 20, 10, 100
    cast(f, "Spring After")
    assert (f.ally.current_hp - 20 == f.me.current_hp - 10 > 0, f.ally.temporary_hp, f.foe.current_hp) == (True, 20, 100)


# A domain strikes an enemy at the start of its turn (half on a success), never an ally, and never an unmarked one where it names a mark.
@pytest.mark.parametrize("mid, button, cl, named, failed, state", [
    (FEVER, "Court of the Crawling", 10, None, 28, "sickened"),
    (VALLEY, "Valley", 17, None, 40, "restrained"),
    (STILLNESS, "Meridian", 15, "Point", 8, None),
    (YANG, "Yang", 10, "Overkindled Mark", 24, None),
    (YIN, "Yin", 10, "Waning Mark", 24, None),
], ids=["fever", "valley", "stillness", "yang", "yin"])
def test_a_domain_strikes_at_the_start_of_a_turn(mid, button, cl, named, failed, state):
    f = cast(fight(mid, cl=cl), button)
    hp = f.ally.current_hp, f.foe.current_hp
    turn_start(f, ALLY, [1] + [4] * 12)
    if named:
        turn_start(f, FOE, [1] + [4] * 12)
        assert f.foe.current_hp == hp[1]
        mark(f, named)
        f.next_round()
    turn_start(f, FOE, ([] if named else [1]) + [4] * 12)
    assert (f.ally.current_hp, hp[1] - f.foe.current_hp) == (hp[0], failed)
    assert state is None or has(f.foe, state)


# The Stillness Field also answers a technique, of a marked enemy, once a round.
def test_a_technique_in_the_stillness_field():
    f = cast(fight(STILLNESS, cl=15), "Meridian")
    technique(f, FOE, [1, 4, 4])
    assert f.foe.current_hp == f.foe.maximum_hp
    mark(f, "Point")
    lost = []
    for _ in range(2):
        before = f.foe.current_hp
        technique(f, FOE, [1, 4, 4])
        lost.append(before - f.foe.current_hp)
    assert lost[0] > 8 and lost[1] == 0


# Held defences reach a real save and a real shot: the Ledger's +1, the Aegis's Advantage, the Canopy between archer and target.
def test_held_defences_reach_the_roll():
    def save(f, who):
        start = len(f.e.events)
        script(f.e, [10, 10])
        force_save(f.e, who, "WIS", dc=30, typed=True, condition="prone", forcer=FOE)
        roll = next(e.payload for e in f.e.events[start:] if e.event_type == "SAVE_ROLLED")
        return roll["total"] - roll["dc"], roll["mode"]
    f = fight(LEDGER, cl=15)
    f.me.reaction_available = False
    margin, ac = save(f, ALLY)[0], f.e._ac_modifier(f.ally)
    cast(f, "Court of the Heavenly")
    f.me.reaction_available = False
    assert (save(f, ALLY)[0] - margin, f.e._ac_modifier(f.ally) - ac, f.e._ac_modifier(f.foe)) == (1, 1, 0)
    f = cast(fight(AEGIS), "Heaven-Sheltering Aegis", ALLY)
    assert (save(f, ALLY)[1], save(f, ME)[1]) == ("ADVANTAGE", "NORMAL")
    f = fight(GROVE + "core_botanical_mastery#canopy_of_ten_thousand_leaves")
    f.foe.position = f.foe.position.model_copy(update={"x": f.me.position.x + 9})
    before = f.e._attack_mode(f.foe, f.ally, ranged=True)
    cast(f, "Canopy")
    assert (before, f.e._attack_mode(f.foe, f.ally, ranged=True), f.e._attack_mode(f.foe, f.ally, ranged=False)) == ("NORMAL", "DISADVANTAGE", "NORMAL")


# An enemy's natural 1 costs it 8d8 under the Heavenly Ledger; any other roll does not.
def test_a_natural_one_under_the_ledger():
    f = cast(fight(LEDGER, cl=15), "Court of the Heavenly")
    strike(f, FOE, ME, die=5)
    before = f.foe.current_hp
    f.e.state.current_actor_id = FOE
    f.foe.action_available, f.me.reaction_available = True, False
    script(f.e, [1, *[4] * 14])
    use(f.e, "Unarmed Strike", ME, actor_id=FOE)
    assert (before, before - f.foe.current_hp) == (f.foe.maximum_hp, 44)


# War Song: allies hit at +2 and each ally's hit rings once a turn, an enemy's never.
def test_war_song_rings_once_a_turn():
    f = cast(fight(WAR_SONG), "War Song")
    lost = []
    for by, who in ((ALLY, FOE), (ALLY, FOE), (FOE, ALLY)):
        actor = f.e.state.actors[who]
        before = actor.current_hp + actor.temporary_hp
        strike(f, by, who, 10)
        lost.append(before - actor.current_hp - actor.temporary_hp)
    assert lost[0] > 10 and lost[1:] == [10, 10]
    assert [condition_attack_penalty(actor) for actor in (f.ally, f.foe)] == [2, 0]


# Yin marks the attacker and the caster of a technique, each once a round; Yang marks the ally who hits. Both raise the Mark Limit.
def test_yin_and_yang_mark_who_acts():
    f = fight(YIN, "YIN_BASE_MARK_THE_WANING#mark_the_waning")
    limit = mark_capacity(ctx_of(f), "Waning Mark", f.foe)
    cast(f, "Yin")
    assert mark_capacity(ctx_of(f), "Waning Mark", f.foe) == limit + 2
    strike(f, FOE, ALLY)
    marked = [e.target_ids for e in f.e.events if e.event_type == "CONDITION_APPLIED" and "waning_mark" in str(e.payload)]
    assert set(marked) == {(FOE,)}  # and spent at once on the blow
    f = cast(fight(YANG, "YANG_BASE_KINDLE_THE_RISING"), "Yang")
    strike(f, FOE, ALLY)
    assert not has(f.foe, ".kindled_mark") + has(f.ally, ".kindled_mark")
    strike(f, ALLY, FOE)
    assert (has(f.ally, ".kindled_mark"), has(f.foe, ".kindled_mark")) == (1, 0)


def ctx_of(f):
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    return typed_executor.Context(f.e, f.me, action, None, {"numbers": {"pb": 4, "key_mod": 2, "save_dc": 16}}, [f.foe], f.foe, {})


# Half Cover from a condition is +2 AC and +2 to Dexterity saves, for allies in the area only.
@pytest.mark.parametrize("mid, button, cl", [(VALLEY, "Valley", 17), (GROVE + "core_botanical_mastery#canopy_of_ten_thousand_leaves", "Canopy", 10)])
def test_cover_inside_an_area(mid, button, cl):
    f = cast(fight(mid, cl=cl), button)
    assert (effect_cover.granted(f.e, FOE, f.ally), effect_cover.granted(f.e, ME, f.foe)) == (2, 0)
    totals = []
    for ability in ("DEX", "WIS"):
        script(f.e, [10])
        totals.append(f.e._roll_save(f.ally, ability, 30, "test:save").total - f.ally.saving_throws.get(ability, 0))
    assert totals == [12, 10]


# "Take PB less damage" counts once per blow; the Valley's once a round, the Void's only against a supernatural area.
def test_an_area_reduces_damage_by_pb():
    f = cast(fight(VALLEY, cl=17), "Valley")
    lost = []
    for _ in range(2):
        before = f.ally.current_hp
        strike(f, FOE, ALLY, 20)
        lost.append(before - f.ally.current_hp)
    f = cast(fight(EMPTY, cl=15), "Court of the Empty")
    before = f.ally.current_hp
    strike(f, FOE, ALLY, 20)
    lost.append(before - f.ally.current_hp)
    area = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.display_name == "Court of the Empty Horizon")
    lost.append(typed_reactions.defend(f.e, f.ally, 20, "FIRE", area.source_definition_id, FOE))
    assert lost == [16, 20, 20, 16]


# The Void domain and Hollowed: Temporary HP does not land and no cost is lowered.
def test_void_denies_temporary_hp_and_lower_costs():
    f = cast(fight(EMPTY, cl=15), "Court of the Empty")
    f.temp(FOE, 9)
    f.temp(ALLY, 9)
    assert (f.foe.temporary_hp, f.ally.temporary_hp) == (0, 9)
    f = fight(EMPTY)
    f.me.modifiers["cheaper"] = ModifierInstance(modifier_id="cheaper", source_definition_id="test", source_actor_id=ME, target_id=ME, target_field="cost_reduction:resource:core.qi", operation="ADD", value=1, applies_to="ALWAYS")
    costs = [cost_reductions.apply(f.e, f.me, (("resource:core.qi", 3),), "")]
    rule(f, f.me, no_cost_reduction=True)
    costs.append(cost_reductions.apply(f.e, f.me, (("resource:core.qi", 3),), ""))
    assert costs == [(("resource:core.qi", 2),), (("resource:core.qi", 3),)]


# The Hollow Deepens: once a turn one step more, and the minute starts again; Void Meridian Seal goes to the third step at once.
# What the hollow brought with it goes with it, and at the third step the last paid technique is out of reach.
def test_the_hollow_deepens():
    from combat.action_availability import paid_techniques
    touch, seal = "tianxia.talent.void.hollow_touch_action_60_ft_2_cp_stamina", "tianxia.talent.void.core_void_nullification#void_meridian_seal"
    f = fight("TAL_VOID_VOID_NEEDLE", touch, seal)
    def now():
        held = {c.condition_id[16:]: c for c in f.foe.conditions.values()}
        return len(f.foe.conditions), held["hollowed"].data["count"], int(held["hollowed"].expires_on.split(":")[1]), condition_save_penalty(f.foe), typed_reactions.can_react(f.e, f.foe)
    seen = []
    for name, die in (("Hollow Touch", 1), ("Void Needle: Empty Vitality", 15), ("Hollow Touch", 1)):
        cast(f, name, FOE, [die] + [4] * 12); cast(f, "Hollow Touch", FOE, [1] + [4] * 12)  # the second of a turn goes no deeper
        seen.append(now())
        turns(f)
        f.me.resources.update(f.me.resource_maximums)
    assert seen == [(3, 1, 11, 0, True), (4, 2, 12, -2, True), (4, 3, 13, -2, False)]
    f._give(FOE, {"type": "remove_condition", "condition": "hollowed", "applies_to": "target"})
    assert [c.data["label"] for c in f.foe.conditions.values()] == ["Cannot gain temporary hit points"]  # the Needle's own
    cast(f, "Void Meridian Seal", FOE, [1])
    assert next(c for c in f.foe.conditions.values() if c.condition_id.endswith("hollowed")).data["count"] == 3
    f._give(ME, {"type": "condition", "condition": "hollowed", "applies_to": "target", "duration": "one_minute", "deep": 3})
    assert [name for name, _ in paid_techniques(f.e, f.me)] == [touch]


# Turbulence shakes a caster's Concentration.
def test_turbulent_concentration():
    f = fight("TAL_QIWEAVING_TURBULENT_FIELD")
    assert not concentration.save_contributions(f.e, f.foe)
    f.e._apply_condition(f.foe, "condition:typed.turbulent", "test", ME, expires_on="END_OF_SCENE")
    assert concentration.save_contributions(f.e, f.foe) == {"DISADVANTAGE"}


# Disadvantage on the "next" check waits for a check it names and is then used up.
def test_the_next_check_is_used_up():
    f = fight("POISON_BASE_INGRAIN_THE_TOXIN", "POISON_BASE_DELIVER_THE_DOSE")
    for _ in range(2):
        cast(f, "Deliver the Dose", FOE, [19, 3, 3, 1, 1, 1])
    cast(f, "Ingrain the Toxin: Clouded Senses", FOE, [1, 1])
    held = []
    for ability, skill in (("STR", "Athletics"), ("WIS", "Perception")):
        f.e._append_event("CHECK_ROLLED", "test", actor_id=FOE, target_ids=(FOE,), payload={"ability": ability, "skill": skill})
        held.append(any(c.condition_id == "condition:typed.check_mode" for c in f.foe.conditions.values()))
    assert held == [True, False]


# An answer that asks where the target stands: Slag Grasp holds an enemy fast only on Molten Terrain.
@pytest.mark.parametrize("molten", [False, True])
def test_a_hit_reads_the_ground_under_its_target(molten):
    f = fight("tianxia.talent.magma.slag_grasp_1_cp_on_magma_hit_or_action_60_ft_for_1_cp_against_a_grounded_foe", "TAL_MAGMA_MAGMA_GLOB",
              "tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp")
    if molten:
        cast(f, "Molten Ground")
    speed = f.e._effective_speed(f.foe)
    cast(f, "Magma Glob", FOE, [15, 4, 4, 1, 5])
    assert has(f.foe, "restrained") == molten
    assert molten or speed - f.e._effective_speed(f.foe) == 15


# A shield made useless gives its AC back; the blades of the domain fly only while it is up.
def test_the_ten_thousand_blades():
    f = fight(BLADES, cl=15, kit=KIT)
    f.e.typed_passive_rows[ME].append({"block": "shield_ac", "amount": 2})
    assert armour.shield_ac_take_back(f.e, f.me) is None
    rule(f, f.me, shield_useless=True)
    assert armour.shield_ac_take_back(f.e, f.me) == -2

    def volleys():
        f.e.state.current_actor_id = ME
        ready(f.e)
        return any(c.display_name.startswith("Blade Volleys") for c in f.e.legal_candidates())
    before = volleys()
    cast(f, "Domain of Ten")
    assert (before, volleys()) == (False, True)


# A vault needs 10 feet of movement first: then the next blow has Advantage and the extra dice.
def test_the_vault_needs_a_run():
    seen = []
    for vault in (False, True):
        f = fight("tianxia.talent.monkey_style.vaulting_strike_opener_link", kit=KIT)
        f.foe.position = f.foe.position.model_copy(update={"x": f.me.position.x + 3})
        f.e.state.current_actor_id = ME
        ready(f.e)
        assert not any(c.display_name.startswith("Vaulting Strike") for c in f.e.legal_candidates())
        f.me_uses(f"Move to {f.me.position.x + 2},{f.me.position.y}")
        if vault:
            cast(f, "Vaulting Strike")
        start = len(f.e.events)
        cast(f, "Bi Shou (Dagger) attack", FOE, [15, 15, 3, 3, 3, 3] if vault else [15, 3])
        seen.append((next(e.payload["mode"] for e in f.e.events[start:] if e.event_type == "ATTACK_ROLLED"), f.foe.maximum_hp - f.foe.current_hp))
    assert [mode for mode, _ in seen] == ["NORMAL", "ADVANTAGE"] and seen[1][1] - seen[0][1] == 9


# Every step away is too far for a sword that stays where it is: the chase is what brings it into reach.
@pytest.mark.parametrize("squares_off,chased", [(4, True), (1, False)])
def test_the_red_trail_follows_a_foe_that_leaves(squares_off, chased):
    f = Fight(["tianxia.talent.sabers.red_trail_pursuit_pursuit_reaction_when_a_foe_you_hit_this_round_moves_away_0_cp"], cl=12, kit=kit("dao"))
    f.foe.current_hp = f.foe.maximum_hp = 300
    f.me_hits("Dao (Saber / Broadsword) attack")
    f.foe.position, f.me.reaction_available = f.me.position.model_copy(update={"x": f.me.position.x + 2}), True
    f.e.state.current_actor_id, f.foe.movement_remaining_ft = FOE, 60
    before = f.foe.current_hp
    script(f.e, [12] * 40)
    step = next(c for c in f.e.legal_candidates() if c.display_name.startswith("Move") and (c.destination.x, c.destination.y) == (f.me.position.x + squares_off, f.me.position.y))
    f.e.execute_intent(ActionIntent(intent_id="walk", decision_id=step.decision_id, candidate_id=step.candidate_id, state_version=step.state_version,
                                    actor_id=FOE, target_ids=step.target_ids, destination=step.destination))
    assert (f.foe.current_hp < before) is chased is not f.me.reaction_available
