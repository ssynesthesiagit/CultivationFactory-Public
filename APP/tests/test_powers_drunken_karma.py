"""Beauty, Destruction, Drunken Style, Karma, Music and Stars rows written as data: each one in a small fight."""
from combat import typed_reactions, zones
from combat.gate2_runtime_models import ActionIntent, RuntimeObjectState
from tests.foundation_fight import ALLY, FOE, ME, Fight, give, ready, script, use
from tests.h1_support import force_save
from tests.test_hit_rider_powers_2 import press
from tests.test_powers_answers import has, mark

T = "tianxia.talent."
D = T + "drunken_style."
FB = D + "the_floor_betrays_you_unreliable_center_borrowed_misfortune_no_beat_repeats"
CC = D + "crooked_cup_procession_thousand_mistake_parade_domain_upgrades"
LA = D + "laughing_at_certain_death_no_pattern_the_world_swings_wide_falling_upward"


def fight(ids, cl=10, **kw):
    kw.setdefault("focus", 1)
    f = Fight(ids, cl=cl, **kw)
    for who in (f.me, f.ally, f.foe):
        who.current_hp = 1; who.maximum_hp = 500; who.current_hp = 500
    return f


def lost(who):
    return 500 - who.current_hp


def buttons(f):
    ready(f.e)
    f.e.state.current_actor_id = ME
    return {c.display_name for c in f.e.legal_candidates()}


def floor_betrays():
    for marked, extra in ((True, 12), (False, 0)):
        f = fight([FB])
        if marked:
            mark(f, "Off-Rhythm")
        press(f, "Unarmed Strike")
        base = fight([])
        press(base, "Unarmed Strike")
        assert lost(f.foe) - lost(base.foe) == (3 if marked else 0)  # three d8, scripted as ones
        assert has(f, FOE, "prone") == marked and has(f, FOE, "drunken_dazed") == marked
        assert any(e.event_type == "RESOURCE_SPENT" and "martial_focus" in str(e.payload) for e in f.e.events) == marked


def borrowed_misfortune():
    for marked in (True, False):
        f = fight([FB], focus=0 if marked else 0)
        f.ally.team_id = "team:b"
        if marked:
            mark(f, "Off-Rhythm")
        f.e.state.current_actor_id = FOE
        typed_reactions.after_d20(f.e, f.foe, "attack", success=False, natural=1, other=f.me)
        assert has(f, ALLY, "off_rhythm") or has(f, ALLY, "off-rhythm"), "the other enemy is thrown off rhythm"
        assert f.me.resources.get("resource:core.martial_focus", 0) == (1 if marked else 0)


def parade():
    for inside in (True, False):
        f = fight([CC, D + "court_of_broken_rhythm_martial_domain"])
        f.ally.team_id = "team:b"
        if inside:
            press(f, next(n for n in buttons(f) if n.startswith("Court of Broken Rhythm")))
        mark(f, "Off-Rhythm")
        press(f, "Unarmed Strike", die=15)
        assert any("rhythm" in c.condition_id for c in f.ally.conditions.values()) == inside


def crooked_cup():
    f = fight([D + "crooked_cup_procession_thousand_mistake_parade_domain_upgrades", "TAL_DRUNKEN_STYLE_REELING_STEP"])
    press(f, "Reeling Step", die=1)
    assert any("passage" in c.condition_id for c in f.me.conditions.values())


def world_swings_wide():
    f = fight([LA, D + "court_of_broken_rhythm_martial_domain"])
    mark(f, "Off-Rhythm")
    press(f, next(n for n in buttons(f) if n.startswith("Court of Broken Rhythm")))
    before = (f.foe.position.x, f.foe.position.y)
    press(f, "The World Swings Wide")
    after = (f.foe.position.x, f.foe.position.y)
    assert max(abs(before[0] - after[0]), abs(before[1] - after[1])) == 3
    assert "The World Swings Wide" not in buttons(f)


def falling_leaf():
    f = fight([D + "falling_leaf_drop_sway_reaction"])
    f.me.reaction_available = True
    typed_reactions.on_attacked(f.e, f.foe, f.me, {"attack_bonus": 5, "range_ft": 60})
    assert has(f, ME, "prone")
    melee = fight([D + "falling_leaf_drop_sway_reaction"])
    typed_reactions.on_attacked(melee.e, melee.foe, melee.me, {"attack_bonus": 5, "reach_ft": 5})
    assert not has(melee, ME, "prone")


def bent_reed():
    f = fight([D + "bent_reed_recovery_sway_reaction"])
    f.me.reaction_available = True
    f.save(ME, "DEX", success=False, on_fail=[{"type": "condition", "condition": "prone", "applies_to": "target"}])
    assert not has(f, ME, "prone")


def theft_of_balance():
    f = fight([D + "false_fall_empty_cup_drunken_monkey_broken_gourd"])
    mark(f, "Off-Rhythm")
    press(f, next(n for n in buttons(f) if "Theft of Balance" in n))
    assert lost(f.foe) == 0 and has(f, FOE, "prone") and has(f, FOE, "reaction_denied")


def too_foolish():
    for marked in (True, False):
        f = fight(["TAL_DRUNKEN_STYLE_TOO_FOOLISH_TO_PIN"], score=10)
        if marked:
            mark(f, "Off-Rhythm")
        f.e.state.current_actor_id = FOE
        script(f.e, [1, 20])
        from tests.h1_support import force_save
        force_save(f.e, ME, "STR", dc=15, typed=True, condition="grappled", forcer=FOE, on_fail=[{"type": "condition", "condition": "grappled", "applies_to": "target"}])
        assert has(f, ME, "grappled") != marked


def laughing_and_certainty():
    for ability, hp_lost in ((LA, 0), (D + "the_step_heaven_could_not_predict", 0)):
        f = fight([ability], cl=17)
        f.next_round()
        f.foe_hits(24, die=19, attack_bonus=5 if ability == LA else 40)
        assert lost(f.me) == hp_lost, ability
        assert f.me.resources["resource:core.martial_focus"] == 0, ability


DRUNKEN = [floor_betrays, borrowed_misfortune, parade, crooked_cup, world_swings_wide, falling_leaf, bent_reed,
           theft_of_balance, too_foolish, laughing_and_certainty]


def test_drunken_style():
    for row in DRUNKEN:
        row()


DS = T + "destruction."
CAT = DS + "catastrophe_engine_ruin_that_remembers_tactical_ruin"
BLAST = "TAL_DESTRUCTION_DESTRUCTIVE_BLAST"


def blast(f, name="Destructive Blast"):
    before = lost(f.foe)
    ready(f.e)
    f.e.state.current_actor_id = ME
    c = next(c for c in f.e.legal_candidates() if c.display_name == name and FOE in c.target_ids)
    script(f.e, [18, 18] + [1] * 40)  # the foe stands next to the caster, so the ranged attack rolls twice
    f.e.execute_intent(ActionIntent(intent_id="t", decision_id=c.decision_id, candidate_id=c.candidate_id,
                                    state_version=c.state_version, actor_id=ME, target_ids=c.target_ids))
    return lost(f.foe) - before


def pool(f, key="resource:core.qi"):
    return f.me.resources[key]


def deepen_the_calamity():
    # every damage die rolls 1, so the difference from a plain blast is the number of extra dice
    for cl, label, extra, cp in ((5, "Deepen the Calamity", 2, 1), (8, "Deepen the Calamity: Overcharge (3 CP)", 3, 3),
                                 (12, "Deepen the Calamity: Overcharge (5 CP)", 4, 5),
                                 (20, "Deepen the Calamity: Overcharge (8 CP)", 7, 8)):
        ids = [BLAST, "DESTRUCTION_BASE_DEEPEN_THE_CALAMITY"]
        plain = blast(fight(ids, cl=cl, qi=30))
        f = fight(ids, cl=cl, qi=30)
        assert blast(f, "Destructive Blast + " + label) - plain == extra, cl
        assert pool(f) == 30 - cp, cl


def ruin_that_remembers():
    ids = [BLAST, CAT + "#ruin_that_remembers", DS + "blast_types#staggering_break"]
    f = fight(ids, cl=10, qi=30)
    plain = blast(f)
    assert pool(f) == 28, "a trace is left"
    f.me.resources["resource:core.qi"] = 1
    assert blast(f) == plain + 3, "three more dice, and no Qi for a new trace"
    assert blast(f) == plain and pool(f) == 1, "the trace is gone"


def chain_reaction():
    for foe_hp, hurt in ((1, True), (500, False)):
        f = fight([BLAST, CAT, CAT + "#calamity_chain_reaction"], cl=10, qi=30)
        f.ally.team_id = "team:b"
        f.foe.current_hp = foe_hp
        blast(f)
        assert (lost(f.ally) > 0) == hurt, foe_hp


def staggering_break():
    for ruinous in (True, False):
        ids = [BLAST, DS + "blast_types#staggering_break"]
        f = fight(ids + [DS + "blast_type_refinements#ruinous_interruption"] * ruinous, cl=10)
        blast(f, "Destructive Blast + Staggering Break")
        assert has(f, FOE, "reaction_denied") == ruinous


DESTRUCTION = [deepen_the_calamity, ruin_that_remembers, chain_reaction, staggering_break]


def test_destruction():
    for row in DESTRUCTION:
        row()


def beautiful_warning():
    f = fight(["BEAUTY_BASE_ADORN_THE_MOMENT", T + "beauty.courtly_grace_shared_spotlight_beautiful_warning#beautiful_warning"])
    typed_reactions.on_own_event(f.e, f.me, None, "initiative")
    assert any("beauty_mark" in c.condition_id for c in f.foe.conditions.values()), "one enemy is marked as the fight starts"
    assert any(c.condition_id in ("condition:typed.check_mode", "condition:typed.next_attack_ac") for c in f.me.conditions.values()), "Adorn is free"


BEAUTY = [beautiful_warning]


def test_beauty():
    for row in BEAUTY:
        row()


MU = T + "music."


def soul_stirring_refrain():
    from tests import h1_support

    plain, axe = h1_support.bundle, {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}
    h1_support.bundle = lambda mids, actor_id=ME, **kw: plain(mids, actor_id, **({"kit": axe} if actor_id == ALLY else {}), **kw)
    try:
        f = fight([MU + "core_concertos_heart_sound_palace#soul_stirring_refrain"], cl=10, qi=30)
    finally:
        h1_support.bundle = plain
    f.foe.position = f.foe.position.model_copy(update={"y": 7, "x": f.ally.position.x + 1})  # beside the ally
    before = lost(f.foe)
    press(f, "Soul-Stirring Refrain", die=18)
    assert pool(f) == 26 and not f.ally.reaction_available, "4 CP, and the ally spends its Reaction"
    assert lost(f.foe) > before, "the armed ally beside the foe attacks"


def refrain_beside_a_barrel():
    """The ally's Water Lash may strike objects too; the Refrain asks for a creature, and a barrel in reach is none."""
    f = fight([MU + "core_concertos_heart_sound_palace#soul_stirring_refrain"], cl=10, qi=30, allies=["WATER_BASE_WATER_LASH"])
    here = f.ally.position
    f.foe.position = here.model_copy(update={"x": here.x + 2})
    f.e.state.objects["barrel"] = RuntimeObjectState(object_id="barrel", object_kind="barrel", position=here.model_copy(update={"y": here.y + 2}),
                                                     unattended=True, flammable=False, component={}, ac=10, current_hp=20, maximum_hp=20)
    press(f, "Soul-Stirring Refrain", die=18)
    assert lost(f.foe) and f.e.state.objects["barrel"].current_hp == 20


def unbroken_rhythm():
    f = fight([MU + "choruses_echoes_counter_harmonies#unbroken_rhythm"], cl=10)
    assert any(r.get("concentration") == "music" for r in f.e.typed_passive_rows[ME])


MUSIC = [soul_stirring_refrain, refrain_beside_a_barrel, unbroken_rhythm]


def test_music():
    for row in MUSIC:
        row()


def fate_deferred():
    fate = T + "karma.reversal_of_due_fortune_fate_deferred_great_oath_red_thread_network#fate_deferred"
    for who in (ME, ALLY):
        f = fight([fate], cl=10, qi=30)
        hurt = f.me if who == ME else f.ally
        f.foe_hits(24, who=who)
        assert lost(hurt) == 0 and pool(f) == 25, who
        assert any("deferred_damage" in c.condition_id for c in hurt.conditions.values()), who


def star_soul_guidance():
    guide = T + "stars.comets_anchors_seven_star_steps#star_soul_guidance"
    for condition, rerolled in (("charmed", True), ("prone", False)):
        f = fight([guide], cl=10, qi=30)
        f.e.state.current_actor_id = FOE
        script(f.e, [2, 18] + [1] * 20)
        force_save(f.e, ALLY, "WIS", typed=True, condition=condition)
        assert (pool(f) == 27) == rerolled, condition
        assert any(condition in c.condition_id for c in f.ally.conditions.values()) != rerolled, condition


KARMA = [fate_deferred]
STARS = [star_soul_guidance]


def test_karma():
    for row in KARMA:
        row()


def test_stars():
    for row in STARS:
        row()
