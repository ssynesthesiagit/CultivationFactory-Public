"""Powers that answer an act or shape an area: one table per shape, one row per ability.
Each row: what the printed text gives when its condition holds, and nothing when it does not."""
from combat.attack_provenance import resolving_defenses
from combat import needle, prefight, typed_executor, typed_reactions, zones
from combat.paid_relocation import preserve_pending, transaction
from combat.targeting import line_of_effect
from combat.typed_executor import mark_condition_id
from tests.foundation_fight import *
from tests.h1_support import ready, script, use
from tests.rider_sheet_support import SPIRIT_KIT

SWORD_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "name": "Jian", "quantity": 1},
                                        {"item_id": "tianxia.mortal.armor.shield", "name": "Shield", "quantity": 1}]}}
ARMOR_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.armor.lacquered_lamellar", "name": "Lacquered Lamellar", "quantity": 1}]}}
T = "tianxia.talent."


def qi(f):
    return f.me.resources["resource:core.qi"]


def mark(f, name, who=FOE):
    f.e._apply_condition(f.e.state.actors[who], mark_condition_id(name, ME), "test", ME, expires_on="UNTIL_REMOVED", data={})


def has(f, who, ending):
    return any(c.condition_id.split(".actor:")[0].endswith(ending) for c in f.e.state.actors[who].conditions.values())


def take(f, pred):
    c = next(c for c in f.e.legal_candidates() if c.actor_id == ME and pred(c))
    f.e.execute_intent(ActionIntent(intent_id="i%d" % len(f.e.events), decision_id=c.decision_id, candidate_id=c.candidate_id,
                                    state_version=c.state_version, actor_id=ME, target_ids=c.target_ids or (), destination=c.destination))


def test_shaped_areas():
    """The talent rides its Aspect's area: a foe starting inside saves, an ally does not; the price is paid once."""
    for ability, area, shape, price, condition, damages in [
            (T + "flowers.poison_blossom_beguiling_perfume_fragrances#poison_blossom", "Fragrance", "Poison Blossom", 4, "poisoned", True),
            (T + "dreams.half_waking_haze_1_cp", "Dreamscape", "Half-Waking Haze", 1, "drowsy", False)]:
        f = Fight([ability], cl=17, qi=20, focus=1)
        f.e.state.current_actor_id = ME; ready(f.e)
        foe, ally = f.e.state.actors[FOE], f.e.state.actors[ALLY]
        take(f, lambda c: c.display_name == f"Shape {area}: {shape}")
        before = qi(f)
        take(f, lambda c: c.display_name == f"{area} at {foe.position.x},{foe.position.y}")
        assert before - qi(f) == price, ability
        for who, inside in ((foe, True), (ally, False)):
            who.position = foe.position; who.current_hp = 1; who.maximum_hp = 500; who.current_hp = 500; who.conditions.clear()
            f.next_round(); f.e.state.current_actor_id = who.entity_id; script(f.e, [1] + [3] * 12)
            zones.on_turn_start(f.e, who)
            assert has(f, who.entity_id, condition) == inside, ability
            assert (who.current_hp < 500) == (inside and damages), ability


def dawnlit(met):
    f = Fight([T + "radiance.dawnlit_rebuke_mark_reaction_1_cp"], cl=7, qi=9)
    if met:
        mark(f, "Dawnmark")
    foe = f.e.state.actors[FOE]; foe.current_hp = foe.maximum_hp = 500; before = qi(f)
    script(f.e, [3, 3])
    typed_reactions.on_attacked(f.e, foe, f.e.state.actors[ALLY], {"attack_bonus": 5, "range_ft": None})
    return 500 - foe.current_hp, before - qi(f)


def reactive_defense(met):
    """Met: Dodge with a shield. Not met: the shield without Dodge, and Dodge without the shield."""
    def answered(dodge, kit):
        f = Fight([T + "shield.reactive_defense_counter"], cl=10, kit=kit)
        if dodge:
            f.e.state.current_actor_id = ME; ready(f.e); use(f.e, "Dodge")
        f.foe.current_hp = f.foe.maximum_hp = 500; f.foe.armor_class = 1
        f.foe_misses()
        return f.foe.current_hp < 500
    if met:
        return answered(True, SWORD_KIT)
    return answered(False, SWORD_KIT) or answered(True, {"starting_kit": {"items": SWORD_KIT["starting_kit"]["items"][:1]}})


def iron_rain(met):
    """Met: a ranged hit is halved. Not met: a melee hit is not."""
    f = Fight([T + "equipment.mountain_pattern_shell_iron_rain_readiness_guard#iron_rain_readiness"], cl=17, qi=9, kit=ARMOR_KIT)
    foe = f.e.state.actors[FOE]; f.me.current_hp = 60; before = qi(f)
    foe.position = foe.position.model_copy(update={"x": f.me.position.x + (6 if met else 1)})
    spec = {"attack_bonus": 40, "damage": DiceSpec(count=1, sides=4, modifier=46), "damage_type": "PIERCING",
            "reach_ft": 60 if met else 5, "source_definition_id": "test:attack", **({"range_ft": 60} if met else {})}
    i = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version,
                     actor_id=FOE, target_ids=(ME,))
    f.e.state.current_actor_id = FOE; script(f.e, [19, 5, 5, 5, 5, 4]); f.e._active_intent = i
    f.e._resolve_attack_spec(foe, f.me, spec, i, source_definition_id="test:attack", attack_index=1)
    f.e._active_intent = None
    return 60 - f.me.current_hp, before - qi(f)


def declared(f, who, attack_bonus, die):
    """A foe's attack declared and resolved, so "when attacked" answers get their moment; returns whether it hit."""
    target = f.e.state.actors[who]
    spec = {"attack_bonus": attack_bonus, "damage": DiceSpec(count=1, sides=4, modifier=0),
            "damage_type": "SLASHING", "reach_ft": 5, "source_definition_id": "test:attack"}
    i = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version,
                     actor_id=FOE, target_ids=(who,))
    f.e.state.current_actor_id = FOE; script(f.e, [die, die, 1]); f.e._active_intent = i
    typed_reactions.on_attacked(f.e, f.foe, target, spec, i)
    with resolving_defenses(f.e, spec):
        hit = f.e._resolve_attack_spec(f.foe, target, spec, i, source_definition_id="test:attack", attack_index=1)
    f.e._active_intent = None
    return bool(hit)


def edge(met):
    """An attack that would just hit misses against +1 AC."""
    f = Fight([T + "sword.edge_against_edge_hand_1_round"], cl=10, kit=SWORD_KIT)
    if met:
        mark(f, "Sword Intent")
    return declared(f, ME, f.me.armor_class - 10, 10)


def intercession(met):
    """My spirit's attacker rolls with Disadvantage; another ally's attacker does not."""
    f = Fight(SPIRIT_KIT + [T + "spirit_companions.spirit_intercession_reaction_within_30_ft"], cl=10, qi=20)
    f.e.state.current_actor_id = ME; ready(f.e)
    spirit = next(a for a in f.e.state.actors.values() if a.owner_id == ME)
    spirit.position = f.me.position.model_copy(update={"x": f.me.position.x + 1})
    f.foe.position = spirit.position.model_copy(update={"x": spirit.position.x + 1})
    n = len(f.e.events)
    declared(f, spirit.entity_id if met else ALLY, 8, 15)
    return next(e.payload.get("mode") for e in f.e.events[n:] if e.event_type == "ATTACK_ROLLED")


def missing_step(met):
    """An Off-Rhythm foe 25 feet off misses: I go to it, hit it and knock it Prone for Focus."""
    f = Fight([T + "drunken_style.heaven_trips_over_you_strike_from_the_missing_step#strike_from_the_missing_step"],
              cl=10, focus=1)
    if met:
        mark(f, "Off-Rhythm")
    foe = f.e.state.actors[FOE]; foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 5})
    foe.current_hp = foe.maximum_hp = 500; foe.armor_class = 1
    f.foe_misses()
    return (f.e._distance_actor_to_actor(f.me, foe) <= 5, 500 - foe.current_hp > 0, has(f, FOE, "prone"),
            f.me.resources["resource:core.martial_focus"])


def test_answers_to_an_act():
    """A Reaction or free answer fires on its printed moment, and only then."""
    for name, probe, met, unmet in [
            ("Dawnlit Rebuke: 2d8+2 for 1 Qi", dawnlit, (8, 1), (0, 0)),
            ("Reactive Defense: an attack after Dodge with a shield", reactive_defense, True, False),
            ("Iron Rain Readiness: ranged only", iron_rain, (19, 2), (50, 0)),
            ("Edge Against Edge: +1 AC", edge, False, True),
            ("Spirit Intercession: own spirit only", intercession, "DISADVANTAGE", "NORMAL"),
            ("Strike From the Missing Step", missing_step, (True, True, True, 0), (False, False, False, 1))]:
        assert probe(True) == met, (name, "met")
        assert probe(False) == unmet, (name, "not met")


def furnace(met):
    """A foe starting its turn beside me takes PB fire once, and Fire on me is halved."""
    f = Fight([T + "magma.volcanic_control_siege_arts#furnace_mantle"], cl=17)
    foe = f.e.state.actors[FOE]; foe.current_hp = foe.maximum_hp = 500
    if not met:
        foe.position = foe.position.model_copy(update={"x": f.me.position.x + 4})
    f.next_round(); f.e.state.current_actor_id = FOE
    typed_reactions.on_turn_start(f.e, foe); typed_reactions.on_turn_start(f.e, foe)
    burned, hp = 500 - foe.current_hp, f.me.current_hp
    f.foe_hits(20, "FIRE" if met else "SLASHING")
    return burned, hp - f.me.current_hp


def tiger_crane(met):
    """An unarmed hit lets me step 15 feet; a miss does not."""
    f = Fight([T + "iron_fist.tiger_crane_alternation_sequence"], cl=10)
    start = f.me.position
    original = needle.ask
    needle.ask = lambda engine, intent, cp, chooser, cid, options, **kw: \
        [o for o in options if (o == needle.cell_id(chooser.position)) != ("tiger_crane" in cp)][-1:]
    try:
        f.foe.armor_class = 10 if met else 40
        f._strike(15 if met else 2, "Unarmed Strike (Iron Fist)")
    finally:
        needle.ask = original
    return f.e.grid.distance_ft(start, f.me.position)


def perfect_entrance(met):
    f = Fight([T + "beauty.beloved_voice_perfect_entrance_imperial_face_unforgettable_face#perfect_entrance"], cl=17, qi=5 if met else 0)
    f.foe.conditions.clear(); f.ally.conditions.clear()  # the fight's own Initiative already fired it once
    typed_reactions.on_own_event(f.e, f.me, None, "initiative")
    return has(f, FOE, "beauty_mark"), has(f, ALLY, "beauty_mark"), qi(f)


def ten_angle(met):
    """Spending a Faultline Mark lets an ally within 30 feet shift 5 feet."""
    f = Fight([T + "glass.palace_lens_array_break_the_proud_weapon_ten_angle_refraction_testimony#ten_angle_refraction",
               "GLASS_BASE_CORE_REFRACTION_RESPONSES#turn_the_angle", "GLASS_BASE_TEMPER_GLASS_SURFACE"], cl=10, qi=20)
    f.me_uses("Temper Glass Surface", ME)  # the response needs a Glass Surface close by
    mark(f, "Faultline Mark")
    ally = f.e.state.actors[ALLY]; ally.position = f.me.position.model_copy(update={"y": f.me.position.y + (2 if met else 8)})
    start = ally.position
    f.foe_hits(30, die=15)
    return f.e.grid.distance_ft(start, ally.position)


def test_standing_triggers():
    """A passive acts by itself at its printed moment, with its printed number."""
    for name, probe, met, unmet in [
            ("Furnace Mantle", furnace, (4, 10), (0, 20)),
            ("Tiger-Crane Alternation", tiger_crane, 15, 0),
            ("Perfect Entrance", perfect_entrance, (True, False, 4), (False, False, 0)),
            ("Ten-Angle Refraction", ten_angle, 5, 0)]:
        assert probe(True) == met, (name, "met")
        assert probe(False) == unmet, (name, "not met")


FLOW, SHIELD = "TAL_FLOWING_RIVER_FLOWING_RESPONSE", "SHIELD_BASE_ACTIVE_DEFENSE"
BEND = T + "flowing_river.bend_the_blade_response_redirection"
MOUNTAIN = T + "flowing_river.return_the_mountain_to_the_mountain_river_that_carries_armies#return_the_mountain_to_the_mountain"
TURN = T + "shield.redirecting_shield_deflect_counter_expend_focus"
BOUNCE = T + "shield.core_shield_mastery#thousand_ricochet_scripture"
LAUGH = T + "drunken_style.afterimage_sway_laughing_qi_misdirection#laughing_qi_misdirection"


def switch_off(f, ability):
    """As the player's reaction plan does."""
    f.e.typed_reaction_rows[ME] = [row for row in f.e.typed_reaction_rows[ME] if row.get("feature_id") != ability]


def missed_blow(ids, at=(0, 1), others=(5,), marked=(), ac=10, reaction=True, **pools):
    """The foe's Unarmed Strike (11) misses me; its friends (one AC each) stand ``at`` this step from it. Returns what each lost."""
    f = Fight(ids, focus=1, kit=SWORD_KIT, **pools)
    switch_off(f, "TAL_DRUNKEN_STYLE_SWAYING_GUARD")
    friends = [f.e.state.actors[ALLY]]
    for n in range(1, len(others)):
        friends.append(friends[0].model_copy(deep=True, update={"entity_id": f"{ALLY}.{n}"}))
        f.e.state.actors[friends[n].entity_id] = friends[n]
    for n, (friend, armor) in enumerate(zip(friends, others)):
        friend.team_id, friend.armor_class = f.foe.team_id, armor
        friend.position = f.foe.position.model_copy(update={"x": f.foe.position.x + at[0] + n, "y": f.foe.position.y + at[1]})
    for name in marked:
        mark(f, name)
    f.me.armor_class, f.me.reaction_available, f.foe.action_available, f.e.state.current_actor_id = ac, reaction, True, FOE
    before = [friend.current_hp for friend in friends]
    script(f.e, (9,) + (4,) * 12)
    use(f.e, "Unarmed Strike", ME, actor_id=FOE)
    return f, [hp - friend.current_hp for hp, friend in zip(before, friends)], f.pool("focus")


def test_an_item_in_use_is_snatched_and_no_swing_is_turned():
    """Borrowed Treasure answers a swing or an item: with no attack to turn, the turned swing is not offered."""
    from combat.prepared_attack import act_begins

    f = Fight([T + "monkey_style.trickster_reversals_stances#borrowed_treasure"], cl=6)
    f.e.state.current_actor_id, f.e.roller._die = FOE, lambda sides, r=f.e.roller: (1, r.counter)
    act_begins(f.e, f.foe, "ACTION", "tianxia.treasure.consumable.146.news_sheet_dated_tomorrow")
    assert "REACTION_RESOLVED" in [e.event_type for e in f.e.events] and "ATTACK_RETARGETED" not in [e.event_type for e in f.e.events]
    assert not f.me.reaction_available


def test_a_missed_attack_strikes_another():
    """The same roll, against the new target's own AC; nothing is paid when nobody can be struck."""
    for name, ids, setting, lost, focus in [
            ("Bend the Blade", [FLOW, BEND], {}, [1], 0),
            ("the roll does not beat its AC", [FLOW, BEND], {"others": (12,)}, [0], 0),
            ("nobody in reach", [FLOW, BEND], {"at": (3, 3)}, [0], 1),
            ("not missed because of Flowing Response", [FLOW, BEND], {"ac": 12, "reaction": False}, [0], 1),
            ("Return the Mountain", [FLOW, BEND, MOUNTAIN], {"at": (3, 3), "cl": 15}, [1 + 16], 0),
            ("half of it on a miss", [FLOW, BEND, MOUNTAIN], {"others": (30,), "cl": 15}, [1 + 8], 0),
            ("Redirecting Shield", [SHIELD, TURN], {}, [1], 0),
            ("one foe only", [SHIELD, TURN], {"others": (12, 5)}, [0, 0], 0),
            ("Thousand-Ricochet Scripture", [SHIELD, TURN, BOUNCE], {"others": (12, 5)}, [0, 1], 0),
            ("Laughing Qi Misdirection", [LAUGH], {"ac": 25, "marked": ("Off-Rhythm",)}, [1], 0),
            ("not Off-Rhythm", [LAUGH], {"ac": 25}, [0], 1)]:
        assert missed_blow(ids, **setting)[1:] == (lost, focus), name
    for name, attack, lost, qi in [  # an answer to a hit and to a miss does what it prints for each
            ("Conductor's Palm catches a projectile", {"attack_is_ranged": True, "range_ft": 60}, 30 - 14, 8),
            ("a melee hit is no projectile", {}, 30, 9),
            ("Conductor's Palm turns a miss", {"die": 2}, 0, 8)]:
        f = Fight([T + "metal.conductor_s_palm_reaction_1_cp"], cl=5, qi=9, kit=SWORD_KIT)
        friend, before = f.e.state.actors[ALLY], f.me.current_hp
        friend.team_id, friend.position = f.foe.team_id, f.me.position.model_copy(update={"x": f.me.position.x + 1})
        sword = next(action.source_definition_id for action in f.e.action_catalog.values() if "jian" in action.source_definition_id.lower())
        f.foe_hits(30, source=sword, **attack)
        assert (before - f.me.current_hp, f.pool("qi")) == (lost, qi), name


MIRROR, STEP = "tianxia.subpath.qi.mirror_cultivator.feature.qi_mirror", "tianxia.subpath.qi.divination_cultivator.feature.predictive_step"


def answered_roll(ability, ac, ranged):
    """The foe's attack totals 20. Returns whether it hits and whether the Reaction is spent."""
    f = Fight([ability], qi=4, kit=SWORD_KIT, cl=5)
    f.me.armor_class = ac
    before = f.me.current_hp
    f.foe_hits(5, die=15, reach=60 if ranged else 5, attack_bonus=5, attack_is_ranged=int(ranged))
    return f.me.current_hp < before, not f.me.reaction_available


def test_armor_after_the_roll_is_used_when_it_turns_the_hit():
    for name, ability, bonus, ranged in [("Active Defense", SHIELD, 2, False), ("Qi Mirror", MIRROR, 2, True), ("Predictive Step", STEP, 3, False)]:
        for case, ac, result in [("turns the hit", 21 - bonus, (False, True)), ("cannot turn it", 20 - bonus, (True, False)), ("missed anyway", 21, (False, False))]:
            assert answered_roll(ability, ac, ranged) == result, (name, case)


def test_half_damage_on_a_missed_attack():
    f = Fight([T + "berserker.the_blow_heaven_refused_to_receive"], cl=17, focus=1)
    f.foe.armor_class = 40
    f.e.state.current_actor_id = ME; ready(f.e)
    before = f.foe.current_hp
    script(f.e, (2,) + (4,) * 40)
    use(f.e, next(a.display_name for a in f.e.action_catalog.values() if "blow" in a.source_definition_id and a.owner_id == ME), FOE)
    assert before - f.foe.current_hp == 19 * 4 // 2  # half the 19d10, without the weapon die


DRUNK, RHYTHM = T + "drunken_style.", "TAL_DRUNKEN_STYLE_"
DRUNKEN = ["DRUNKEN_STYLE_BASE_DRUNKEN_MASTER_TRAINING", RHYTHM + "REELING_STEP", RHYTHM + "SWAYING_GUARD", RHYTHM + "BROKEN_RHYTHM_STRIKE"]


def test_a_baited_attack():
    """Broken-Rhythm Strike misses by 4: a False Opening. The next attack against me has Advantage and makes the foe Off-Rhythm;
    each row: my other powers, my AC, Reaction left, then the modes of the foe's next two attacks, what they cost it and my Focus."""
    counter, wrong, lucky, sway = (DRUNK + name for name in (
        "accidental_counter_counter_reaction", "wrong_target_right_lesson_counter_expend_focus", "lucky_looking_miss_counter",
        "afterimage_sway_laughing_qi_misdirection"))
    for name, extra, reaction, modes, lost, focus in [
            ("False Opening", [], False, ["ADVANTAGE", "NORMAL"], 0, 0),
            ("Swaying Guard against an Off-Rhythm foe", [], True, ["NORMAL", "DISADVANTAGE"], 0, 0),
            ("Afterimage Sway", [sway], "once", ["NORMAL", "DISADVANTAGE"], 0, 0),
            ("Lucky-Looking Miss", [lucky], False, ["ADVANTAGE", "NORMAL"], 0, 1),
            ("Wrong Target, Right Lesson", [lucky, wrong], False, ["ADVANTAGE", "NORMAL"], 1, 0)]:
        f = Fight(DRUNKEN + extra, cl=5, focus=0, kit=SWORD_KIT)
        f.foe.armor_class, f.me.armor_class = 15, 30
        friend = f.e.state.actors[ALLY]
        friend.team_id, friend.armor_class, friend.position = f.foe.team_id, 5, f.foe.position.model_copy(update={"y": f.foe.position.y + 1})
        f.e.state.current_actor_id = ME; ready(f.e); script(f.e, (9,) + (4,) * 12)
        use(f.e, "Jian (Straight Sword) attack: Broken-Rhythm Strike", FOE)
        before, start = friend.current_hp, len(f.e.events)
        for n in range(2):
            f.foe.action_available, f.me.reaction_available, f.e.state.current_actor_id = True, bool(reaction) and (n == 0 or reaction is True), FOE
            script(f.e, (9, 9) + (4,) * 12)
            use(f.e, "Unarmed Strike", ME, actor_id=FOE)
        assert [x.payload["mode"] for x in f.e.events[start:] if x.event_type == "ATTACK_ROLLED" and x.target_ids[0] == ME] == modes, name
        assert (before - friend.current_hp, f.pool("focus"), has(f, FOE, "off_rhythm")) == (lost, focus, True), name


def test_off_rhythm_answers():
    """Against an Off-Rhythm foe: Broken-Rhythm Strike's extra die, the counter's Advantage."""
    for marked, damage, mode in [(True, 6 + 4, "ADVANTAGE"), (False, 6, "NORMAL")]:
        f = Fight(DRUNKEN[:1] + DRUNKEN[3:] + [DRUNK + "accidental_counter_counter_reaction"], cl=5, focus=0, kit=SWORD_KIT)
        f.me.armor_class = 30
        switch_off(f, RHYTHM + "SWAYING_GUARD")
        if marked:
            mark(f, "Off-Rhythm")
        f.foe.action_available, f.me.reaction_available, f.e.state.current_actor_id = True, True, FOE
        script(f.e, (9, 9) + (4,) * 12)
        use(f.e, "Unarmed Strike", ME, actor_id=FOE)
        assert [x.payload["mode"] for x in f.e.events if x.event_type == "ATTACK_ROLLED" and x.actor_id == ME] == [mode]
        f.e.state.current_actor_id = ME; ready(f.e); script(f.e, (15,) + (4,) * 12)
        before = f.foe.current_hp
        use(f.e, "Jian (Straight Sword) attack: Broken-Rhythm Strike", FOE)
        assert before - f.foe.current_hp == damage


def test_more_active_defenses():
    """Extensive Defense: every attack, and the Reaction stays. The Court: one more a round, and a foe it makes miss takes 2d8 and is pushed."""
    for name, hits, left, hurt in [("extensive_defense_focus_no_action", [False, False, False], True, 0),
                                    ("court_of_ten_thousand_turning_faces_domain", [False, False, True], False, 16)]:
        f = Fight([T + "shield." + name, SHIELD], cl=10, focus=1, kit=SWORD_KIT)
        f.me.armor_class, f.e.state.current_actor_id = 17, ME; ready(f.e)
        use(f.e, next(a.display_name for a in f.e.action_catalog.values() if name in a.source_definition_id), None)
        before, place, health = f.foe.current_hp, f.foe.position, [f.me.current_hp]
        for _ in range(3):
            f.foe.position, f.foe.action_available, f.e.state.current_actor_id = place, True, FOE
            script(f.e, (16,) + (4,) * 9)
            use(f.e, "Unarmed Strike", ME, actor_id=FOE)
            health.append(f.me.current_hp)
        assert [now < was for was, now in zip(health, health[1:])] == hits, name
        assert (f.me.reaction_available, before - f.foe.current_hp, f.pool("focus")) == (left, hurt, 0), name


WARDS = "PROTECTION_BASE_AEGIS", "PROTECTION_BASE_WARD"


def _walks_in(f, die):
    """The foe tries to walk to the squares nearest the fighter; where it stands afterwards."""
    f.e.state.current_actor_id = FOE
    script(f.e, [die] * 4)
    step = min((c for c in f.e.legal_candidates() if c.kind == "MOVE" and c.destination), key=lambda c: c.destination.x)
    use(f.e, step.display_name, actor_id=FOE)
    return f.foe.position


def _ward(f, name):
    here = f.me.position
    ready(f.e)
    ward = next(c for c in f.e.legal_candidates() if c.display_name.startswith(name) and (c.destination.x, c.destination.y) == (here.x, here.y))
    use(f.e, ward.display_name)
    return {(cell.x, cell.y) for zone in f.e.state.zones.values() for cell in zone.affected_cells}


def test_wards_wall_and_harden():
    f = Fight([*WARDS, "PROTECTION_BASE_ARMORED_AEGIS"], cl=10, qi=20)
    ready(f.e)
    use(f.e, "Aegis: Armored Aegis", ME)
    assert f.me.armor_class + f.e._ac_modifier(f.me) == 16  # the save DC; 14 without it
    f = Fight([*WARDS, "PROTECTION_BASE_BARRIER_WARD"], cl=10, qi=20)
    f.foe.position = f.foe.position.model_copy(update={"x": 10})
    _ward(f, "Ward: Barrier Ward at")
    f.e.state.current_actor_id = FOE
    offered = f.e.legal_candidates()
    assert any(c.display_name.startswith("Attack a wall section") for c in offered)
    assert not line_of_effect(f.e, f.foe, target=f.me)
    assert min(c.destination.x for c in offered if c.kind == "MOVE" and c.destination) > f.me.position.x


def test_an_edge_that_takes_a_save_to_cross():
    protection = T + "protection."
    for ability, name, kind, die, enters in (
            ("impedance_aegis_or_ward", "Impedance", "Humanoid", 1, False), ("impedance_aegis_or_ward", "Impedance", "Humanoid", 20, True),
            ("counter_magic_exclusion_wards#repel_spirit_kin", "Repel Undead", "Undead", 1, False),
            ("counter_magic_exclusion_wards#repel_spirit_kin", "Repel Undead", "Humanoid", 1, True)):
        f = Fight([*WARDS, protection + ability], cl=10, qi=20)
        f.foe.position, f.foe.creature_types = f.foe.position.model_copy(update={"x": 13}), (kind,)
        inside = _ward(f, f"Ward: {name} at")
        at = _walks_in(f, die)
        assert ((at.x, at.y) in inside) is enters, (name, kind, die)
        if not enters:  # and no other way in is offered this turn
            assert not any(c.kind == "MOVE" and c.destination and (c.destination.x, c.destination.y) in inside for c in f.e.legal_candidates())


def test_the_edge_goes_with_the_creature_it_protects():
    from combat.zones import follow

    for button, die, nearest in (("Aegis: Impedance", 1, 10), ("Aegis: Impedance", 20, 5), ("Aegis: Impedance, 10 ft", 1, 15)):
        f = Fight(["PROTECTION_BASE_AEGIS", T + "protection.impedance_aegis_or_ward"], cl=10, qi=20)
        ready(f.e)
        use(f.e, button, ALLY)
        f.ally.position = f.ally.position.model_copy(update={"x": 7, "y": 9})
        follow(f.e, f.ally)
        f.foe.position = f.foe.position.model_copy(update={"x": 11, "y": 9})
        script(f.e, [die] * 4)
        f.e.state.current_actor_id = FOE
        apart = lambda at: f.e.grid.distance_ft(at, f.ally.position)
        step = min((c for c in f.e.legal_candidates() if c.kind == "MOVE" and c.destination), key=lambda c: apart(c.destination))
        use(f.e, step.display_name, actor_id=FOE)
        assert apart(f.foe.position) == nearest, (button, die)


def test_shield_face_covers_one_side():
    shield = T + "shield."
    cover = shield + "flexible_cover_face_action_bonus_action_if_expending_focus"
    rampart = shield + "foundation_deflections_rescue_arts#moving_rampart"
    for owned, dx, dy, pivots, bonus, reaction in (
            ([], 1, 0, False, 5, False), ([], 1, 1, False, 5, False), ([], 0, -1, False, 0, False),
            ([], 0, -1, True, 5, False), ([rampart], 0, -1, True, 5, True)):
        f = Fight([cover, *owned], cl=12, qi=20, focus=1, kit=SWORD_KIT)
        ready(f.e)
        use(f.e, "Flexible Cover: East")
        here = f.me.position
        f.foe.position = here.model_copy(update={"x": here.x + dx, "y": here.y + dy})
        f.me.reaction_available = pivots
        f.e.state.current_actor_id = FOE
        script(f.e, [17] * 3)
        rolled = next(e for e in use(f.e, "Unarmed Strike", ME, actor_id=FOE) if e.event_type == "ATTACK_ROLLED")
        assert (rolled.payload["cover_bonus"], f.me.reaction_available) == (bonus, reaction), (owned, dx, dy)


W = "tianxia.talent.wrestling."
SLAM = W + "slam_talents_apply_via_establish_work_the_hold#"


def test_a_slam_follows_your_own_grapple():
    """Way of Wrestling: a Slam is a Bonus Action right after you Grapple, or free at the start of a turn you begin
    holding the creature; one a turn, never on a creature you do not hold."""
    def begin(f):
        f.e._append_event("TURN_STARTED", "test", actor_id=ME, payload={})
        f.e.state.round_number += 1
        f.e.state.current_actor_id = ME
        ready(f.e)
        script(f.e, [1] * 30)

    def slams(f):
        return sorted({c.display_name.split(": ")[-1] for c in f.e.legal_candidates() if c.display_name.endswith("the Hold")})

    rows = {SLAM + "hammerlock": "hammerlock", SLAM + "choke_hold": "choked", SLAM + "heel_tactics": "blinded",
            W + "suplexes_joint_locks_soul_clinching#joint_locking_scripture": "reaction_denied",
            W + "core_clinch_supremacy#meridian_crushing_clinch": "meridian_crushed_bonus", SLAM + "hard_whip": None}
    for slam, lands in rows.items():
        f = Fight([slam], cl=12, loud=False)
        f.me.resources["resource:core.martial_focus"] = 1
        begin(f)
        assert slams(f) == [], slam  # it holds nobody
        use(f.e, "Grapple", FOE)
        assert slams(f) == ["Establish the Hold"], slam
        begin(f)
        assert slams(f) == ["Work the Hold"], slam
        start = f.foe.position
        use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.display_name.endswith("the Hold")), FOE)
        assert f.me.bonus_action_available and slams(f) == [], slam  # free, and one a turn
        if lands:
            assert has(f, FOE, lands), slam
        else:  # Hard Whip lets go and throws: 20 feet from CL 11
            assert not has(f, FOE, "grappled") and f.e.grid.distance_ft(start, f.foe.position) == 20


def test_a_step_taken_back_leaves_what_was_pending_as_it_stood():
    """Every question to a player takes the step back first; what is kept beside the fight's state comes back whole, or is absent again."""
    e = Fight([]).e
    e.__dict__.pop("_typed_reaction_waived", None)
    e._typed_negated = {"hit": [1, None, "kept"]}
    try:
        with transaction(e, e.state.actors[ME], "test"):
            preserve_pending(e, "_typed_reaction_waived")
            preserve_pending(e, "_typed_negated")
            e._typed_reaction_waived = {}
            e._typed_negated["hit"].clear()
            raise InterruptedError
    except InterruptedError:
        pass
    assert "_typed_reaction_waived" not in e.__dict__ and e._typed_negated == {"hit": [1, None, "kept"]}


def test_a_choice_inside_a_choice_is_a_question_of_its_own(monkeypatch):
    f, asked = Fight([]), []
    monkeypatch.setattr(needle, "ask", lambda engine, intent, key, actor, kind, options, **kw: asked.append((key, options)) or options[:1])
    gain = lambda label: {"label": label, "effects": [{"type": "temp_hp", "flat": 3, "applies_to": "target"}]}
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, None, {"source": "test", "numbers": {"pb": 4}}, [f.me], f.me, {})
    typed_executor.run_effects(ctx, [{"type": "choose_effects", "name": "Outer", "count": 1, "options": [
        {"label": "One", "effects": [{"type": "choose_effects", "name": "Inner", "count": 1, "options": [gain("a"), gain("b")]}]}, gain("Two")]}])
    assert [options for _, options in asked] == [["One", "Two"], ["a", "b"]] and asked[0][0] != asked[1][0]


def test_every_question_reaches_the_player_whatever_it_is_called():
    f, put = Fight([]), []
    f.e.set_reaction_provider(lambda request: put.append(request["legal_option_ids"]) or (None, None))
    intent = ActionIntent(intent_id="i", decision_id="d", candidate_id="c", state_version=0, actor_id=ME)
    needle.ask(f.e, intent, "k1", f.me, "choice:any", ["a", "b"])
    assert needle.ask(f.e, intent, "k2", f.me, "choice:any", ["a"], required=True) == ["a"]
    assert put == [["a", "b"]]


def test_a_gift_laid_on_by_touch_answers_a_blow_from_afar():
    """Furnace Armor: the Touch is how the gift is given; the first Fire or Cold damage each round is less from any distance."""
    f = Fight(["tianxia.subpath.qi.cinder_heart_cultivator.feature.promethean_gift"], cl=20, qi=20)
    options = prefight.options([a for key, a in f.e.action_catalog.items() if "promethean_gift" in key], ME)
    pick = next(o["action_id"] for o in options if o["name"].endswith("Furnace Armor"))
    prefight.cast(f.e, f.me, {"prefight": {"options": options, "picks": [pick]}})
    f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 6})
    lost = []
    for _ in range(2):
        f.me.maximum_hp = f.me.current_hp = 300
        f.foe_hits(60, "FIRE")
        lost.append(300 - f.me.current_hp)
    assert lost == [60 - f.me.proficiency_bonus, 60]


def treasure_fight(*numbers, allies=(), **kit):
    from factory_authoring.treasure_catalog import authority
    purchases = {group: [r for r in authority()[group] if r[field].split('.')[3] in numbers]
                 for group, field in [('wondrous', 'treasure_id'), ('consumables', 'consumable_id')]}
    f = Fight([], cl=18, allies=allies, kit={"starting_kit": {"items": [], "resolved_treasure_purchases": purchases, **kit}})
    f.e.state.current_actor_id = ME
    ready(f.e)
    return f


def test_treasure_doll():
    f = treasure_fight('124')
    f.save(ME, 'WIS', False, 'cursed')
    assert not any(c.condition_id.endswith('.cursed') for c in f.me.conditions.values())
    f.next_round()
    f.save(ME, 'WIS', False, 'cursed')
    assert any(c.condition_id.endswith('.cursed') for c in f.me.conditions.values())


def test_treasure_incense():
    f = treasure_fight('040')
    f.me_uses('Imperial Heaven-Cleansing Incense')
    assert zones.owned(f.e, f.me, 'Heaven-Cleansing Incense')


def test_treasure_banner():
    f = treasure_fight('152')
    f.me_uses('Storm-Gathering Banner: Gather Storm: Thunderstorm')
    storm, = zones.owned(f.e, f.me, 'Thunderstorm')
    assert storm.trigger_profile['obscured'] == 'light'
    take(f, lambda c: 'Call Lightning' in c.display_name)
    from combat.effect_cover import _damage
    _damage(f.e, storm, storm.center, 5, 'attack', 'slashing')
    assert not zones.owned(f.e, f.me, 'Thunderstorm')


def test_treasure_board():
    from combat.effect_cover import mend, hit_points_left
    f = treasure_fight('216', '217', '224')
    for name in ['Heaven Gate', 'Earth Gate']:
        take(f, lambda c: c.display_name.startswith(name))
        f.next_round(); f.e.state.current_actor_id = ME; ready(f.e)
    a, b = zones.owned(f.e, f.me, 'trigram gate')
    assert not any('Array Control' in c.display_name for c in f.e.legal_candidates())
    mend(f.e, a, -30)
    before = hit_points_left(b, b.center)
    f.me_uses('Rotating Trigram Command Board: Array Control')
    assert hit_points_left(b, b.center) == before - 25 and a.trigger_profile['wall_damage'] == 5


def test_treasure_ring():
    from tests.test_treasure_weapons import HEIR, _full_weapon, resolve_treasure_weapon
    sword = resolve_treasure_weapon(target_cl=18, background_id=HEIR, **_full_weapon(HEIR, 18))
    f = treasure_fight('213', resolved_treasure_weapon=sword)
    f.me_uses('Three-Star Command Ring: Sword-Orbit Command: Release')
    assert zones.owned(f.e, f.me, 'Linked sword')
    f.foe.position = type(f.me.position)(x=9, y=6)
    take(f, lambda c: "Sword-Orbit Command: Strike" in c.display_name and FOE in c.target_ids)
    assert any(e.event_type == "ATTACK_ROLLED" for e in f.e.events)
    assert zones.owned(f.e, f.me, "Linked sword")[0].center != f.me.position
    f.next_round()
    f.me_uses('Three-Star Command Ring: Sword-Orbit Command: Call')
    assert not zones.owned(f.e, f.me, 'Linked sword')


def test_incense_contests_imperial_magic_and_cannot_remove_immortal_magic(monkeypatch):
    from combat.area_safety import resists_cleansing
    from factory_authoring.treasure_catalog import authority
    f = treasure_fight('040')
    f.me_uses('Imperial Heaven-Cleansing Incense')
    zone, = zones.owned(f.e, f.me, 'Heaven-Cleansing Incense')
    action = f.e.action_catalog[zone.source_definition_id]
    typed = action.parameters['typed']
    ctx = typed_executor.Context(f.e, f.me, action, None, typed, [f.me], f.me, {})
    cleanse = next(r for r in typed['effects'] if r['type'] == 'end_areas')
    incense = next(r for r in authority()["consumables"] if r["consumable_id"] == typed["source"])
    for grade, roll, remains in [('Imperial', 1, False), ('Imperial', 20, True), ('Immortal', 1, True)]:
        monkeypatch.setitem(incense, "grade", grade)
        script(f.e, [roll])
        assert resists_cleansing(ctx, cleanse, zone, f.me) == remains


def test_doll_spares_the_wearer_from_a_tagged_curse():
    from tests.h1_support import give, use
    f = treasure_fight('124', allies=['tianxia.talent.fate.words#jinxed_name'])
    f.ally.team_id = f.foe.team_id
    f.e.state.current_actor_id = ALLY
    f.ally.action_available = True
    give(f.e, ALLY, qi=6)
    use(f.e, 'Jinxed Name', ME, actor_id=ALLY)
    assert not f.me.resources['resource:item.doll_that_answers_for_you']
    assert not any(c.condition_id.endswith('.jinxed_name') for c in f.me.conditions.values())


def test_coated_weapon_spends_the_same_three_hits_on_objects_and_creatures():
    from tests.test_powers_wc_body import wall
    f = treasure_fight('090', **SWORD_KIT["starting_kit"])
    wall(f, 2, 500)
    f.me_uses('Imperial Heaven-Splitting Weapon Oil')
    for _ in range(2):
        ready(f.e)
        script(f.e, [15, 2])
        take(f, lambda c: 'wall6' in c.target_ids)
    f.me_hits('Jian (Straight Sword) attack')
    assert not any(m.target_field == 'typed_on_hit' for m in f.me.modifiers.values())
    assert f.e.state.objects['wall6'].current_hp <= 500 - 128


def test_a_miss_spends_the_ammunition_on_that_bow():
    f = treasure_fight('083', items=[{"item_id": "tianxia.mortal.weapon.duan_gong", "name": "Duan Gong", "quantity": 1}])
    f.me_uses('Thunderburst Ammunition')
    assert any(m.target_field == 'typed_on_hit' for m in f.me.modifiers.values())
    script(f.e, [1, 1])
    f.me_uses('Duan Gong (Shortbow) attack', FOE)
    assert not any(m.target_field == 'typed_on_hit' for m in f.me.modifiers.values())
