"""Powers that answer an act or shape an area: one table per shape, one row per ability.
Each row: what the printed text gives when its condition holds, and nothing when it does not."""
from combat.attack_provenance import resolving_defenses
from combat import needle, typed_reactions, zones
from combat.typed_executor import mark_condition_id
from tests.foundation_fight import *
from tests.h1_support import ready, script, use
from tests.rider_sheet_support import SPIRIT_KIT

SWORD_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "name": "Jian", "quantity": 1},
                                        {"item_id": "tianxia.mortal.armor.shield", "name": "Shield", "quantity": 1}]}}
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
    f = Fight([T + "equipment.mountain_pattern_shell_iron_rain_readiness_guard#iron_rain_readiness"], cl=17, qi=9)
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
    f.e.state.current_actor_id = ME; ready(f.e); use(f.e, "Forge the Bond")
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
            ("Iron Rain Readiness: ranged only", iron_rain, (26, 2), (50, 0)),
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
    needle.ask = lambda engine, intent, cp, chooser, cid, options, **kw: [o for o in options if o != needle.cell_id(chooser.position)][-1:]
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
               "GLASS_BASE_CORE_REFRACTION_RESPONSES"], cl=10, qi=20)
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
