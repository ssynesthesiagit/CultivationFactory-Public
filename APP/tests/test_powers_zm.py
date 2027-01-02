"""Answers shared by one technique, dice hung on a state, blows through objects, kept Credence, changed bodies and arms:
one test per shared rule built for them, each with what must not happen."""
import pytest

from combat.carry import weapon_grips
from combat import cost_reductions, effect_cover, event_filters, typed_executor, typed_reactions, zones
from tests.foundation_fight import *
from tests.test_powers_zb import marked


def fight(*names, cl=33, primary="Qi", **more):
    """I own every ability whose id ends with one of ``names`` (or begins with it: "JESTER_BASE") and have plenty in every pool."""
    f = Fight([key for key in mechanics() if key.endswith(tuple("." + name for name in names)) or key.startswith(names)], cl=cl, primary=primary, **more)
    for pool in f.me.resources:
        f.me.resources[pool] = f.me.resource_maximums[pool] = 50
    return f


def button(f, *words):
    ready(f.e)
    return next((c.display_name for c in f.e.legal_candidates() if c.actor_id == ME and all(word in c.display_name for word in words)), None)


def bears(f, who, name):
    return any(name in held.condition_id for held in f.e.state.actors[who].conditions.values())


@pytest.mark.parametrize("gift,paid,left", [(["the_other_half_of_the_wound"], 3, 37), ([], 0, 11)])
def test_one_price_answers_a_technique_for_everyone_it_catches(gift, paid, left):
    """Catches: the price taken once per ally, the second ally left out, or a turned save that heals nothing."""
    f = fight("yin_yang_cultivator.feature.reversal", "taiji_field", "ultimate_unity", *gift)
    f.me_uses("Taiji Field: Yin Rotation at 5,5")
    f.me_uses("Ultimate Unity")
    before, f.me.reaction_available = f.pool("harmony"), True
    second = f.ally.model_copy(deep=True, update={"entity_id": "ally2"})
    f.e.state.actors["ally2"] = second
    f.e._active_intent = f._intent(FOE, ALLY)
    f.e.state.current_actor_id = FOE
    script(f.e, [14] * 50)
    for who in (f.ally, second):
        who.current_hp, who.saving_throws["DEX"] = 27, 0
        ctx = typed_executor.Context(f.e, f.foe, next(iter(f.e.action_catalog.values())), f.e._active_intent, {"numbers": {"pb": 4, "save_dc": 15}}, [who], who, {})
        typed_executor.block_save(ctx, {"type": "save", "ability": "dex", "on_fail": [{"type": "damage", "applies_to": "target", "flat": 20, "damage_types": ["fire"]}],
                                        "on_success": [{"type": "half_damage", "applies_to": "target"}]})
    assert (before - f.pool("harmony"), second.current_hp) == (paid, left)


def test_a_die_hung_on_a_token_is_its_bearers_alone():
    """Catches: the token's die offered to another roller, asking a Reaction, or used twice."""
    f = fight("stake_the_ending", "borrowed_ending", primary="Resonance")
    f.e._apply_condition(f.me, "condition:typed.state.omen_held", "test", ME, expires_on="UNTIL_REMOVED")
    f.me.resources["resource:named.omen_die"] = 19
    f.foe_hits(85, who=ALLY)
    f.me.reaction_available = f.ally.reaction_available = False
    f.e._active_intent = f._intent(FOE, ALLY)
    script(f.e, [1] * 80)
    assert [force_save(f.e, who, "DEX").natural_result for who in (ME, ALLY, ALLY)] == [1, 19, 1]


def test_an_ability_may_start_from_an_object_set_up_before():
    """Catches: the far Anchor missing as a starting place, or standing after it was rung through."""
    f = fight("bell_of_the_empty_house", "purification_bell", "seal_of_binding", primary="Resonance")
    f.foe.creature_types = ("fiend",)
    script(f.e, [1] * 80)
    f.me_uses("Seal of Binding", FOE)
    f.me.position = f.me.position.model_copy(update={"x": 18})
    script(f.e, [1] * 80)
    before = f.foe.current_hp
    f.me_uses(button(f, "Purification Bell", "from Binding"))
    assert f.foe.current_hp < before
    assert button(f, "Purification Bell", "from Binding") is None


def test_a_wall_pays_in_place_of_the_mark():
    """Catches: the Aegis lost although the Ward could pay, or a Ward too weak to pay sparing it."""
    kept = []
    for lost in (0, 133):  # 32 HP left: one short of CL
        f = fight("spend_the_wall", "bulwark_succor", "PROTECTION_BASE")
        f.me_uses("Aegis: Armored Aegis + Persistent", ALLY)
        f.me_uses("Ward: Barrier Ward at 3,7")
        wall = zones.owned(f.e, f.me, "Barrier Ward")[0]
        effect_cover.mend(f.e, wall, -lost)
        f.me.reaction_available = True
        typed_reactions.on_attacked(f.e, f.foe, f.ally, {"source_definition_id": "test:attack", "reach_ft": 5}, f._intent(FOE, ALLY))
        kept.append(typed_executor.bears_mark(f.ally, ME, "Persistent Aegis"))
    assert kept == [True, False]


@pytest.mark.parametrize("again,left", [("Challenge", 0), ("Pursuit", None)])
def test_a_missed_deed_pays_only_for_the_same_word(again, left):
    """Catches: the Credence of a miss gone, or kept for another word."""
    f = fight("finish_what_you_started", "deed_follows_word", cl=23, primary="Resonance")
    f.me.resources["resource:named.credence"] = 2
    script(f.e, [1] * 40)
    f.me_uses("Deed Follows Word: Challenge, 2 Credence", FOE)
    assert f.pool("credence") == 0
    name = f"Deed Follows Word: {again}, 2 Credence"
    assert (button(f, name) is None) is (left is None)
    if left is not None:
        script(f.e, [1] * 40)
        f.me_uses(name, FOE)
        assert f.pool("credence") == left


def test_a_kept_deed_leaves_paid_reactions_alone():
    """Catches: a price that is only cheaper for a named ability, asked of a reaction, which stopped the reaction."""
    f = fight("finish_what_you_started", "deed_follows_word", "unspoken_intention_made_visible", cl=23, primary="Resonance")
    f.me.resources["resource:named.credence"] = 2
    script(f.e, [1] * 40)
    f.me_uses("Deed Follows Word: Challenge, 2 Credence", FOE)
    source = next(key for key in mechanics() if key.endswith("unspoken_intention_made_visible"))
    assert cost_reductions.next_cut(f.e, f.me, source) is None


@pytest.mark.parametrize("cl", [20, 40])
def test_the_ground_bears_again_after_a_minute(cl):
    """Catches: a pause that grows with the technique's own duration (a day at level 36)."""
    f = fight("TAL_EARTH_THE_WORLD_RESTS_ON_MY_PALM", cl=cl)
    f.me_uses("The World Rests on My Palm: The Ground Bears the Innocent")
    f.ally.maximum_hp = f.ally.current_hp = 5000

    def bearing():
        f.foe_hits(150, "SLASHING", who=ALLY)
        return bears(f, ALLY, "ground_rests"), bears(f, ALLY, "ground_bears_it")

    assert bearing() == (True, False)
    f.e.state.current_actor_id = ME
    until = f.me.turns_started + 10
    while f.me.turns_started < until:
        assert bears(f, ALLY, "ground_rests")
        use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
    assert not bears(f, ALLY, "ground_rests") and bears(f, ALLY, "ground_bears_it")


def test_a_repainted_beast_keeps_its_wounds():
    """Catches: a new form that arrives unhurt, or beside the old one."""
    f = fight("wet_paint", "living_painting")
    f.me_uses("Living Painting: Tiger")
    beasts = lambda: [one for one in f.e.state.actors.values() if one.active and one.summon]
    old, = beasts()
    old.current_hp = 41
    with picking("Serpent"):
        f.me_uses("Command Living Painting")
    new, = beasts()
    assert (new.current_hp, new.position, new.entity_id != old.entity_id) == (41, old.position, True)


@pytest.mark.parametrize("opened,other", [("Painted Landscape: Mountain Pass at 8,8", "Imperial Tiger"), ("Guardian Beast: Imperial Tiger", "Mountain Pass")])
def test_the_beast_and_its_landscape_stand_together(opened, other):
    """Catches: the aura around the beast pushing the landscape off the board, or staying behind when the beast is repainted."""
    f = fight("the_beast_belongs_in_the_landscape", "masterpiece_scroll")
    areas = lambda: {zone.trigger_profile["name"]: zone.trigger_profile.get("anchor_id") for zone in f.e.state.zones.values() if zone.active}
    with picking(other):
        f.me_uses("Masterpiece Scroll: " + opened)
    assert "tiger" in areas()["Guardian Aura"] and "Painted Landscape" in areas()
    with picking("Repaint and command", "Heaven Crane"):
        f.me_uses("Compose the Scene")
    assert "crane" in areas()["Guardian Aura"] and "Painted Landscape" in areas()
    f.e._end_concentration(f.me, "TEST")
    assert not {"Guardian Aura", "Painted Landscape"} & set(areas())


@pytest.mark.parametrize("primary,names,called,laid,area", [
    ("Qi", ("kite_cultivator.feature.spirit_kite", "signal_formation"), "Spirit Kite", "Signal Formation", "Signal Formation"),
    ("Resonance", ("borrowed_reflection", "world_behind_the_glass"), "Borrowed Reflection at 4,4", "Around your Reflection Double", "World Behind the Glass"),
])
def test_an_area_laid_on_an_older_creature_ends_with_its_own_concentration(primary, names, called, laid, area):
    """Catches: the area left around a kite or a double, which stays, after the Concentration that holds the area has ended."""
    f = fight(*names, primary=primary)
    f.me_uses(called)
    f.me_uses(button(f, laid))
    areas = lambda: [zone for zone in f.e.state.zones.values() if zone.active and zone.trigger_profile["name"] == area]
    assert ".summon." in areas()[0].trigger_profile["anchor_id"]
    f.e._end_concentration(f.me, "TEST")
    assert not areas()


@pytest.mark.parametrize("stowed,drawn,first,kept", [("gun", "tie_bian", "Stow", 1), ("tie_bian", "tie_jian", "Stow", 0), ("gun", "tie_bian", "Draw", 1)])
def test_the_method_of_the_weapon_put_away_serves_one_hit_with_another_family(stowed, drawn, first, kept):
    """Catches: no Method remembered in the exchange, whichever way round it goes, one remembered for a weapon of the same family, or one that serves two hits."""
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + arm, "name": arm, "quantity": 1} for arm in (stowed, drawn)]}}
    f = fight("the_tool_you_put_away", "WEAPONS_BASE", kit=kit)
    remembered = lambda: sum("stored_method" in held.condition_id for held in f.me.conditions.values())
    with picking(*sorted(("Stow " + stowed, "Draw " + drawn), key=lambda pick: not pick.startswith(first))):
        f.me_uses("Ready the Implement: Swap kit")
    new, = weapon_grips(f.e, f.me)
    assert (new.endswith("." + drawn), remembered()) == (True, kept)
    f.me_hits(f.e.action_catalog[new].display_name)
    assert not remembered()


@pytest.mark.parametrize("target,asked", [(ME, False), (ALLY, True)])
def test_someone_else_may_play_the_fool(target, asked):
    """Catches: the prank still played on whoever strikes its author, or by an ally who has not the Reaction for it."""
    f = fight("the_understudy", "punchlines_prop_counters#banquet_escape", "JESTER_BASE")
    f.me_uses("Set the Scene: Strike the Fool", FOE)
    here, f.me.reaction_available, f.ally.reaction_available = f.ally.position, True, True
    f.e.state.current_actor_id = FOE
    typed_reactions.on_attacked(f.e, f.foe, f.e.state.actors[target], {"source_definition_id": "test:attack", "reach_ft": 5}, f._intent(FOE, target))
    assert (f.ally.position != here) is asked


@pytest.mark.parametrize("gift,where,lost", [
    ("a_court_of_different_faces", "Pressure Lance at 7,6", (True, False)),
    ("undying_prima_materia", "Pressure Lance at 7,6 from Quicksilver Body 1 (15 ft east, 15 ft north of you)", (False, False)),
])
def test_a_line_spares_the_body_it_starts_from(gift, where, lost):
    """Catches: a Body struck by the line drawn from it, or the user's own line lost when it leaves from every Body too."""
    f = fight(gift, "undying_prima_materia", "divide_the_immortal_embryo", "tianxia.talent.water.living_current_water_pressure#pressure_lance", "WATER_BASE")
    f.me_uses("Undying Prima Materia")
    f.me_uses(button(f, "Divide the Immortal Embryo"))
    body = next(one for one in f.e.state.actors.values() if one.summon)
    for who, spot in ((f.me, (3, 6)), (f.foe, (6, 6)), (f.ally, (12, 11)), (body, (6, 3))):
        who.position = who.position.model_copy(update=dict(zip("xy", spot)))
    before = f.foe.current_hp, body.current_hp
    script(f.e, [5] * 90)
    f.me_uses(where)
    assert (f.foe.current_hp < before[0], body.current_hp < before[1]) == lost


def test_a_line_from_a_foes_space_strikes_that_foe():
    """Catches: the foe spared like a Body of one's own."""
    f = fight("the_ruin_underfoot", "DESTRUCTION_BASE")
    marked(f, "Ruin Trace", 1, FOE)
    before = f.foe.current_hp
    f.me_uses(button(f, "The Ruin Underfoot at 10,6 from"))
    assert f.foe.current_hp < before


@pytest.mark.parametrize("poisoned", [False, True])
def test_a_struck_skin_burns_an_affliction_away_only_where_there_is_one(poisoned):
    """Catches: a new Cast-Off Self shed from nothing, one after another, or none for a real affliction."""
    f = fight("leave_the_skin_standing", "burn_away_the_lesser_self", "molt_the_mortal_name", primary="Resonance", cl=23, foe_cl=1)
    f.save(ME, "WIS", success=False, condition="frightened")
    with picking("Frightened", "USE", "Poisoned"):
        f.me_uses("Burn Away the Lesser Self")
        if poisoned:
            f.save(ME, "WIS", success=False, condition="poisoned")
        f.foe_hits(60)
    assert bears(f, ME, "cast_off") is poisoned and not bears(f, ME, "poisoned")


@pytest.mark.parametrize("stands", [True, False])
def test_a_shell_left_behind_hatches_at_the_next_turn(stands):
    """Catches: the shell gone before it can hatch, one that hatches though it was destroyed, or one that stays afterwards."""
    f = fight("the_shell_hatches", "brood_substitution", "internal_brood", cl=23)
    f.foe_hits(20)
    shell = next(one for one in f.e.state.actors.values() if one.summon)
    assert shell.active
    if not stands:
        f.e._defeat(shell, "test")
    f.e.state.round_number, f.e.state.current_actor_id, f.foe.saving_throws["CON"] = f.e.state.round_number + 1, ME, -30
    f.e._system_start_turn()
    assert bears(f, FOE, "infested") is stands and not shell.active


@pytest.mark.parametrize("cut", ["Arm", "Leg"])
def test_a_foe_still_cut_by_precision_strike_makes_the_answer_free(cut):
    """Catches: a cut that only lowers the Speed not counted as an effect the foe still suffers."""
    f = fight("the_instant_before", "karate.feature.precision_strike", primary="Stamina")
    f.foe.saving_throws["CON"] = -30
    with picking(cut):
        f.me_hits()
    assert event_filters._in_state(f.e, f.me, f.foe, "affected by precision_strike")


def test_ready_and_plain_equipment_buttons_share_one_change():
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.gun", "name": "gun", "quantity": 1}]}}
    f = fight("WEAPONS_BASE", kit=kit)
    f.me_uses(button(f, "Stow Gun"))
    assert not button(f, "Draw Gun") and not button(f, "Draw or stow")
    f.me_uses("Ready the Implement: Swap kit")
    assert not f.me.bonus_action_available


def test_half_of_what_it_deals_is_kept_and_falls_on_it_when_it_shakes_the_hold_off():
    """Catches: a held state that never offers its save, the kept half lost, or half damage for a blow after it has ended."""
    f = fight("half_now_half_later", cl=10)
    f.e.typed_reaction_rows[ME] = []
    marked(f, "Waning Mark", 1, FOE)
    script(f.e, [1] * 9)
    f.me_uses("Half Now, Half Later", FOE)
    mine, its = f.me.current_hp, f.foe.current_hp
    f.foe_hits(24)
    assert mine - f.me.current_hp == 12
    f.e.state.current_actor_id, f.e.state.current_slot_index = FOE, f.e.state.initiative_order.index(FOE)
    script(f.e, [20] * 3)
    use(f.e, "End turn", actor_id=FOE)
    assert (its - f.foe.current_hp, bears(f, FOE, "half_its_blows")) == (12, False)
    f.foe_hits(24)
    assert mine - f.me.current_hp == 36


def test_whoever_breaks_a_law_of_the_street_is_judged_its_writer_too():
    """Catches: an act heard only when it strikes, its price forgotten, or an act that costs no CP judged."""
    f = fight("the_law_of_this_street", "the_wave_comes_home", cl=15)
    f.me_uses(button(f, "The Law of This Street", "No Qi", " at 3,6"))
    script(f.e, [1] * 30)
    mine, its = f.me.current_hp, f.foe.current_hp
    f.me_uses("Unarmed Strike", FOE)
    assert f.me.current_hp == mine
    f.me_uses(button(f, "The Wave Comes Home"))
    assert f.me.current_hp < mine and f.foe.current_hp == its


@pytest.mark.parametrize("left,blows", [(99, 2), (1, 1)])
def test_a_second_blow_after_the_first_leaves_the_fallen_alone(left, blows):
    """Catches: what answers a settled strike finishing off an enemy that has just fallen."""
    f = fight("mantis_style.feature.rapid_pincer", cl=10)
    f.foe.current_hp = left
    f.me_hits()
    assert sum(e.event_type == "ATTACK_ROLLED" for e in f.e.events) == blows


def test_a_wave_carries_whoever_it_catches_to_its_far_end():
    """Catches: everybody pushed the same way instead of to the end of the line."""
    f = fight("the_wave_comes_home", cl=5)
    script(f.e, [1] * 30)
    line = next(c for c in f.e.legal_candidates() if c.display_name.startswith("The Wave Comes Home") and c.destination and c.destination.y == 6 and c.destination.x > 4)
    f.me_uses(line.display_name)
    assert f.foe.position.x - f.me.position.x >= 5
