"""Words of the effect language that treasures brought in, each played once."""
import json

from combat.speed_contributions import effective_speed
from factory_authoring.owner_items import make_item
from tests import h1_support
from tests.foundation_fight import Fight, picking
from tests.h1_support import ALLY, FOE, ME, ready, script, use


def bought(name):
    tables = json.load(open("authority/Tianxia_Treasure_Catalog_Authority_R1.json"))
    row = next(row for row in tables["wondrous"] + tables["immortals"] if row["name"] == name)
    return {"starting_kit": {"items": [], "resolved_treasure_purchases": {"wondrous": [{**row, "attunement_slots": 1}]}}}


def wearing(name, cl=5, mids=(), **kw):
    return Fight(list(mids), cl=cl, kit=bought(name), **kw)


def put(actor, x, y):
    actor.position = actor.position.model_copy(update={"x": x, "y": y})


def life(actor, now, most):
    actor.current_hp = min(now, actor.maximum_hp)
    actor.maximum_hp = most
    actor.current_hp = now


def round_goes_by(f):
    for _ in range(3):
        use(f.e, "End turn", actor_id=f.e.state.current_actor_id)


def does(f, who, name, target=None):
    ready(f.e)
    f.e.state.current_actor_id = who
    use(f.e, name, target, actor_id=who)


def test_a_trap_strikes_with_the_weapon_and_no_creature_is_struck_more_than_its_limit_in_a_round():
    f = wearing("Courtyard Wraps")
    f.foe.current_hp = f.foe.maximum_hp = 200
    put(f.me, 4, 6), put(f.foe, 8, 6), put(f.ally, 0, 0)
    hung = ((5, 6), (5, 5), (5, 7))
    for x, y in hung:
        does(f, ME, f"Courtyard Wraps at {x},{y}")
    lost = []
    for x, y in hung:
        before = f.foe.current_hp
        does(f, FOE, f"Move to {x},{y}")
        lost.append(before - f.foe.current_hp)
    assert lost[0] > 0 and lost[1] > 0 and lost[2] == 0


def test_an_enemy_that_mistakes_the_wearer_for_a_friend_cannot_aim_at_them_until_it_sees_through_it():
    f = wearing("The Turncoat")
    put(f.me, 1, 6), put(f.foe, 2, 6), put(f.ally, 2, 7)

    def aims():
        ready(f.e)
        f.e.state.current_actor_id = FOE
        return {who for c in f.e.legal_candidates() if c.display_name == "Unarmed Strike" for who in c.target_ids}

    assert ME in aims()
    does(f, ME, "Turn the Coat")
    assert ME not in aims() and ALLY in aims()


def test_a_wound_is_opened_once_and_not_after_healing():
    f = wearing("The Second Surgeon's Knife")
    f.foe.current_hp = f.foe.maximum_hp = 200
    f.foe.armor_class = 1
    put(f.me, 4, 6), put(f.foe, 5, 6)

    def cut():
        before = f.foe.current_hp
        script(f.e, [10] * 9)
        does(f, ME, "The Second Surgeon's Knife", FOE)
        return before - f.foe.current_hp

    def hurt(amount):
        f._give(FOE, {"type": "damage", "flat": amount, "damage_types": ["fire"], "applies_to": "target"})

    hurt(11), hurt(7)
    assert [cut(), cut(), cut()] == [11, 7, 0]
    hurt(9), f.heal(FOE, 1)
    assert cut() == 0


def test_a_call_binds_everybody_around_and_goes_when_its_maker_does_harm():
    f = wearing("Fan of the One Not Fighting")
    put(f.me, 3, 6), put(f.foe, 4, 6)
    does(f, ME, "Hands to Yourselves")
    f.e.state.current_actor_id = FOE
    ready(f.e)
    assert not [c for c in f.e.legal_candidates() if c.display_name in ("Unarmed Strike", "Grapple", "Shove: Prone")]
    f.e.state.current_actor_id = ME
    round_goes_by(f)
    does(f, ME, "Stand Where You Are")
    assert f.e._effective_speed(f.foe) == 10
    round_goes_by(f)
    does(f, ME, "Unarmed Strike", FOE)
    assert not [c for c in f.e.legal_candidates() if c.display_name == "Put Up Your Steel"]


def test_who_mends_with_one_thing_only_mends_with_nothing_else_and_gives_the_wound_away():
    f = wearing("The Goldfish Doctor's Bowl")
    put(f.me, 3, 6), put(f.foe, 4, 6), put(f.ally, 3, 5)
    f.next_round()
    life(f.ally, 20, 60), life(f.foe, 60, 60)
    f._give(ALLY, {"type": "healing", "flat": 5, "applies_to": "target"})
    assert f.ally.current_hp == 20
    does(f, ME, "Lift a Wound Out", ALLY)
    lifted = f.ally.current_hp - 20
    script(f.e, [15] * 3)
    does(f, ME, "Tip the Wound into an Enemy", FOE)
    assert lifted > 0 and 60 - f.foe.current_hp == lifted


def test_nobody_in_the_book_falls_while_one_has_something_left_and_then_all_fall():
    f = wearing("Pay Book of the Ninth Company")
    put(f.me, 3, 6), put(f.ally, 3, 5)
    life(f.me, 20, 60), life(f.ally, 10, 60)
    fire = {"type": "damage", "damage_types": ["fire"], "applies_to": "target"}
    f._give(ALLY, {**fire, "flat": 15})
    assert (f.ally.current_hp, f.me.current_hp) == (1, 14)
    f._give(ME, {**fire, "flat": 50})
    assert (f.ally.current_hp, f.me.current_hp) == (1, 1)
    f._give(ALLY, {**fire, "flat": 1})
    assert (f.ally.current_hp, f.me.current_hp) == (0, 0)


def test_an_empty_turn_passes_and_whoever_hits_gives_one_turn_a_round_between_the_others():
    f = wearing("The Dawn Drummer's Apron")
    put(f.me, 3, 6), put(f.foe, 4, 6), put(f.ally, 0, 0)
    f.e.state.initiative_order[:] = [ME, FOE, ALLY]
    f.e.state.current_slot_index = 0
    does(f, ME, "Tie the Drum")
    use(f.e, "End turn")
    for _ in range(2):
        script(f.e, [19] * 5)
        f.foe.action_available = True
        does(f, FOE, "Unarmed Strike", ME)
    use(f.e, "End turn", actor_id=FOE)
    assert f.e.state.current_actor_id == ME and f.me.action_available and not f.me.bonus_action_available
    use(f.e, "End turn")
    assert f.e.state.current_actor_id == ALLY
    use(f.e, "End turn", actor_id=ALLY)
    assert f.e.state.current_actor_id == FOE and f.e.state.round_number == 2


def test_while_the_point_is_in_somebody_its_owner_harms_nobody_else_and_the_road_is_open_both_ways():
    f = wearing("The Point That Stayed In (Immortal)")
    put(f.me, 3, 6), put(f.foe, 4, 6)
    fire = {"type": "damage", "applies_to": "target", "flat": 5, "damage_types": ["fire"]}
    script(f.e, [19])
    does(f, ME, "The Cut", FOE)
    life(f.ally, 20, 20), life(f.foe, 60, 60)
    for who in (ALLY, FOE):
        f._give(who, fire)
    assert (f.ally.current_hp, f.foe.current_hp) == (20, 55)
    put(f.me, 3, 11)
    f.e.grid.blocked |= {(x, 9) for x in range(20)}
    does(f, ME, "Cut the Air", FOE)
    does(f, FOE, "Unarmed Strike", ME)


def test_one_kept_die_is_every_d20_of_its_keeper_and_can_be_lent_without_being_used_up():
    f = wearing("Dice of the One Throw")
    held = next(c for c in f.me.conditions.values() if c.data.get("every_d20"))
    f.e._update_condition_data(f.me, held, {**held.data, "stored_die": 4}, held.source_definition_id)
    roll = f.e.roller.d20(modifier=3, actor_id=ME, reason="ATTACK:any", mode="ADVANTAGE")
    assert (roll.total, roll.mode) == (7, "NORMAL")
    life(f.me, 30, 40)
    script(f.e, [19])
    does(f, FOE, "Unarmed Strike", ME)
    assert f.me.current_hp == 30 and not f.me.reaction_available
    assert next(c.data["stored_die"] for c in f.me.conditions.values() if c.data.get("every_d20")) == 4


def test_who_stands_between_two_is_struck_but_nobody_beside_either_and_the_button_is_shared_for_the_round():
    f = wearing("The Two-Man Saw")
    put(f.me, 1, 6), put(f.ally, 9, 6), put(f.foe, 5, 6)
    life(f.foe, 60, 60)
    does(f, ME, "Pull the Saw", ALLY)
    assert f.foe.current_hp < 60 and not f.ally.reaction_available
    ready(f.e)
    f.me.reaction_available = f.ally.bonus_action_available = True
    f.e.state.current_actor_id = ALLY
    assert not [c for c in f.e.legal_candidates() if c.display_name == "Pull the Saw"]
    f = wearing("The Two-Man Saw")
    put(f.me, 1, 6), put(f.ally, 6, 6), put(f.foe, 5, 6)
    life(f.foe, 60, 60)
    does(f, ME, "Pull the Saw", ALLY)
    assert f.foe.current_hp == 60


def test_the_weapon_stays_in_whom_it_hit_until_somebody_pulls_it_out(monkeypatch):
    sword = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "name": "jian", "quantity": 1}]}}
    monkeypatch.setattr(h1_support, "foe_bundle", lambda cl: h1_support.bundle([], actor_id=FOE, cl=cl, kit=sword))
    f = wearing("Jacket of the Archery Dummy (Saint)")
    put(f.me, 3, 6), put(f.foe, 4, 6), put(f.ally, 0, 0)
    life(f.me, 60, 60)
    blow = next(a.display_name for key, a in f.e.action_catalog.items() if a.owner_id == FOE and key.endswith(".weapon.jian"))
    speed = effective_speed(f.e, f.me)
    for name, target in (("Pull It Free", None), ("Throw It", FOE)):
        script(f.e, [19])
        f.foe.action_available = True
        does(f, FOE, blow, ME)
        hurt = f.me.current_hp
        f.foe.action_available = True
        assert effective_speed(f.e, f.me) == speed - 5 and blow not in {c.display_name for c in f.e.legal_candidates()}
        does(f, FOE if target is None else ME, name, target)
        assert f.me.current_hp < hurt and effective_speed(f.e, f.me) == speed


def test_two_on_one_cord_go_the_same_way():
    f = wearing("The Left-Hand Cord")
    put(f.me, 3, 6), put(f.ally, 3, 7), put(f.foe, 12, 2)
    does(f, ME, "Tie a Friend", ALLY)
    does(f, ME, "Move to 8,6")
    assert max(abs(f.ally.position.x - f.me.position.x), abs(f.ally.position.y - f.me.position.y)) == 1


def test_a_passenger_goes_where_its_carrier_goes_and_acts_right_after_it():
    f = wearing("One Wheelbarrow, One Passenger")
    put(f.me, 3, 6), put(f.ally, 3, 7), put(f.foe, 12, 2)
    does(f, ALLY, "Get In")
    ready(f.e)
    f.e.state.current_actor_id = ME
    offered = {c.display_name for c in f.e.legal_candidates()}
    assert "Dodge" in offered and "Unarmed Strike" not in offered
    does(f, ME, "Move to 6,6")
    assert f.ally.position == f.me.position
    f.e.state.current_actor_id = f.e.state.initiative_order[f.e.state.current_slot_index]
    while f.e.state.round_number < 2:
        use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
    order = f.e.state.initiative_order
    assert order.index(ALLY) == order.index(ME) + 1
    does(f, ALLY, "Climb Out")
    assert f.ally.position != f.me.position


def test_what_is_called_up_against_the_caller_fights_on_the_enemys_side():
    f = wearing("The Folded Field")
    f._give(ME, {"type": "summon", "group": "field_enemies", "applies_to": "self", "effects": [{"type": "goes_over"}]})
    assert f.foe.team_id in {a.team_id for a in f.e.state.actors.values() if a.summon}


def test_a_fall_sideways_hurts_the_faller_and_the_enemy_it_lands_on():
    f = wearing("The Mason's Plumb Line")
    put(f.me, 3, 6), put(f.foe, 8, 6), put(f.ally, 0, 0)
    life(f.me, 200, 200), life(f.foe, 200, 200)
    f.foe.saving_throws["DEX"] = -20
    does(f, ME, "Fall That Way")
    assert f.me.position.x == 7 and f.me.current_hp < 200 and f.foe.current_hp < 200
    prone = [who for who in (f.me, f.foe) if "condition:typed.prone" in {c.condition_id for c in who.conditions.values()}]
    assert prone == [f.foe]


def test_no_area_reaches_what_is_carried_in_an_arm():
    f = wearing("The Unhatched Egg")
    egg = next(a for a in f.e.state.actors.values() if a.summon)
    f._give(FOE, {"type": "zone", "applies_to": "self", "duration": "one_minute", "zone_spec": {
        "name": "Fire", "shape": "emanation", "size_ft": 30, "follows_owner": True, "duration": {"kind": "minutes", "amount": 1}, "triggers": [],
        "inside": [{"id": "fire", "name": "Fire", "who": "any", "rule": {"no_dash": True}}]}})
    burning = [who for who in f.e.state.actors.values() if any((c.data.get("rule") or {}).get("no_dash") for c in who.conditions.values())]
    assert f.me in burning and egg not in burning


def test_the_belt_works_only_for_who_owns_nothing_else():
    f = wearing("The Beggar King's Belt (Immortal)")
    life(f.foe, 500, 500)

    def blow():
        script(f.e, [15, 1])
        before = f.foe.current_hp
        does(f, ME, "Unarmed Strike", FOE)
        return before - f.foe.current_hp

    plain = blow()
    assert all("below immortal" == next(c.data["rule"]["items_suppressed"] for c in who.conditions.values() if c.condition_id.endswith("zone_effect")) for who in (f.foe, f.ally))
    f._give(ME, {"type": "state", "name": "coin_in_pocket", "applies_to": "self", "duration": "until_removed", "rule": {"items_suppressed": ["wondrous.0"]}})
    assert plain == blow() + 18


def test_the_empty_scabbard_lends_each_weapon_near_it_for_one_blow_a_round():
    from combat.factory_compiler import compile_character

    def kit(items=(), bought=()):
        return {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + item, "name": item, "quantity": 1} for item in items],
                                 "resolved_treasure_purchases": {"wondrous": list(bought)}}}

    row = next(row for row in json.load(open("authority/Tianxia_Treasure_Catalog_Authority_R1.json"))["wondrous"] if row["name"] == "The Empty Scabbard")
    foe = h1_support.bundle([], actor_id=FOE, cl=10, kit=kit(["jian"]))
    me = compile_character(h1_support.sheet([], cl=10, kit=kit(bought=[{"name": row["name"], "treasure_id": row["treasure_id"], "attunement_slots": 1}])),
                           actor_id=ME, held_weapons=[{**weapon, "holder": "Foe"} for weapon in foe["weapons"]])
    engine = h1_support.Gate4ControllerEngine(h1_support.ROOT, match_seed="H1", typed_bundles=(me, foe), roster_setup={
        "primary_actor_ids": [ME, FOE], "surprised": [], "team_by_actor": {ME: "team:a", FOE: "team:b"},
        "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}})
    h1_support.finish_direct_setup(engine)
    owner = engine.state.actors[FOE]
    life(owner, 200, 200)

    def borrowed():
        ready(engine)
        engine.state.current_actor_id = ME
        return [c.display_name for c in engine.legal_candidates() if c.display_name.startswith("Foe's")]

    sword, = borrowed()
    put(owner, 12, 6)
    assert not borrowed()
    put(owner, 4, 6)
    script(engine, [15, 4, 4, 4])
    use(engine, sword, FOE, actor_id=ME)
    assert owner.current_hp < 200 and not borrowed()
    from combat.weapon_delivery import ready_weapons
    assert list(ready_weapons(engine, owner))


def test_who_harms_nobody_deals_no_damage_and_still_moves_people():
    f = wearing("The Ferryman's Pole")
    life(f.foe, 200, 200)
    f.foe.saving_throws["STR"] = -20
    script(f.e, [15, 6])
    does(f, ME, "Unarmed Strike", FOE)
    assert f.foe.current_hp == 200
    does(f, ME, "Over You Go", FOE)
    assert f.e.grid.distance_ft(f.foe.position, f.me.position) > 10
    ready(f.e)
    f.e.state.current_actor_id = ALLY
    assert not [c for c in f.e.legal_candidates() if "Coin" in c.display_name]


def test_a_swarm_loses_one_body_to_a_blow_and_shares_its_space():
    f = wearing("A Coat with Twenty Rats in It")
    life(f.foe, 200, 200)
    does(f, ME, "Button the Coat")
    each, full = f.me.maximum_hp // 20, f.me.maximum_hp
    script(f.e, [15, 6])
    does(f, FOE, "Unarmed Strike", ME)
    assert full - f.me.current_hp >= each and f.me.resources["resource:item.a_coat_with_twenty_rats_in_it"] == 19
    f.e.state.current_actor_id = ME
    assert [c for c in f.e.legal_candidates() if c.kind == "MOVE" and c.destination == f.foe.position]
    f.foe.position = f.me.position
    does(f, ME, "Bite")
    assert f.foe.current_hp < 200
def states(actor):
    return {c.condition_id.split(".", 1)[-1] for c in actor.conditions.values()}


def gives(f, by, who, effect):
    from combat import typed_executor
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == by)
    target = f.e.state.actors[who]
    ctx = typed_executor.Context(f.e, f.e.state.actors[by], action, None, {"numbers": {"pb": 4, "save_dc": 15, "cl": 10}}, [target], target, {})
    typed_executor.run_effects(ctx, [{"applies_to": "target", **effect}])


def put_on(f, who, by, condition):
    gives(f, by, who, {"type": "condition", "condition": condition, "duration": "one_minute"})


def begin_turn(f):
    f.next_round()
    f.e.state.current_actor_id = ME
    f.e.state.current_slot_index = f.e.state.initiative_order.index(ME)
    f.e._system_start_turn()


def test_a_climber_rides_in_its_hosts_space_under_the_rule_of_its_climb():
    f = wearing("The Flea-Trainer's Ring", cl=10)
    does(f, ME, "In Its Coat", FOE)
    assert (f.me.position.x, f.me.position.y) == (f.foe.position.x, f.foe.position.y) and "state.flea_in_its_coat" in states(f.foe)
    does(f, ME, "Move to 2,6")
    assert "state.flea_in_its_coat" not in states(f.foe)


def test_a_step_aside_makes_the_hit_miss_only_onto_ground_not_yet_stood_on():
    f = wearing("The Shirt Without a Crease", cl=15)
    full = f.me.current_hp
    trod = {(f.me.position.x, f.me.position.y)}
    for _ in range(3):
        f.foe_hits(20)
        assert f.me.current_hp == full and (f.me.position.x, f.me.position.y) not in trod
        trod.add((f.me.position.x, f.me.position.y))
        put(f.foe, f.me.position.x + 1, f.me.position.y)


def test_waiting_damage_falls_in_one_sum_and_goes_with_the_one_who_dealt_it():
    f = wearing("The Busy Man's Waistcoat", cl=10)
    full = f.me.current_hp
    f.foe_hits(5), f.foe_hits(6)
    assert f.me.current_hp == full
    begin_turn(f)
    use(f.e, "End turn", actor_id=ME)
    assert f.me.current_hp == full - 11
    f.foe_hits(7)
    f.foe.current_hp = 1
    ready(f.e)
    f.me_hits()
    assert not f.foe.active and not any("not_now." in name or "held_harm" in name for name in states(f.me) - {"state.not_now"})


def test_a_condition_a_foe_gave_is_handed_on_to_whoever_is_nearest():
    f = wearing("The Bathhouse Towel")
    put(f.ally, 9, 9)
    put_on(f, ME, FOE, "poisoned")
    f.player_uses("towel")
    script(f.e, [1] * 4)
    begin_turn(f)
    assert "poisoned" not in states(f.me) and "poisoned" in states(f.foe)


def test_what_the_same_effect_takes_from_the_maximum_adds_up():
    f = wearing("Belt With Five Holes Left", cl=15)
    full, most = f.me.maximum_hp, []
    for _ in range(3):
        f.me.current_hp = 1
        f.foe_hits(30)
        most.append(full - f.me.maximum_hp)
        f.next_round()
    assert most == [15, 30, 45] and f.me.active


def test_a_bet_on_a_blow_knows_near_from_far():
    f = wearing("The Bookmaker's Money Belt", cl=10)
    near = next(row for row in f.e.typed_reaction_rows[ME] if row["feature_id"].endswith("#near"))
    far = next(row for row in f.e.typed_reaction_rows[ME] if row["feature_id"].endswith("#far"))
    from combat import event_filters, prepared_attack
    blow = next(a for a in f.e.action_catalog.values() if a.owner_id == FOE and a.display_name == "Unarmed Strike")
    event = {"actor": f.foe, "subject": f.foe, "source_id": None, **prepared_attack._blow(f.e, f.foe, blow, f._intent(FOE, ME))}
    assert event_filters.fits(f.e, f.me, near["where"], event) and not event_filters.fits(f.e, f.me, far["where"], event)


def test_a_reactions_own_state_holds_beside_the_item_it_belongs_to():
    f = wearing("The Bottle With One More in It", cl=10)
    row = next(row for row in f.e.typed_reaction_rows[ME] if row["feature_id"].endswith("#many"))
    assert "marked 6 Cup" in row["where"]["self"] and len(row["where"]["self"]) == 2


def test_what_is_aimed_at_one_of_three_falls_on_another():
    f = wearing("The Conjuror's Three Cups", cl=10)
    begin_turn(f)
    does(f, ME, "Where Is He Now?", ALLY)
    before = f.me.current_hp, f.ally.current_hp
    for _ in range(3):
        ready(f.e)
        f.foe_hits(5)
    assert f.foe.current_hp == f.foe.maximum_hp and f.me.current_hp < before[0] and f.ally.current_hp < before[1]


def test_what_closes_its_ears_neither_harms_nor_is_harmed_by_that_one():
    from combat.effect_eligibility import shut_out
    f = wearing("The Hermit's Ear-Flaps", cl=10)
    for chosen in (True, False, True):  # never the same one twice running
        begin_turn(f)
        assert shut_out(f.e, f.foe, f.me) is shut_out(f.e, f.me, f.foe) is chosen and not shut_out(f.e, f.ally, f.me)
        use(f.e, "End turn", actor_id=ME)


def test_a_condition_a_foe_gave_goes_over_to_whoever_begins_its_turn_near():
    f = wearing("The Yellow Flag", cl=10)
    put_on(f, ALLY, FOE, "poisoned")
    script(f.e, [1] * 4)
    f.next_round()
    f.e.state.current_actor_id = FOE
    f.e.state.current_slot_index = f.e.state.initiative_order.index(FOE)
    f.e._system_start_turn()
    assert "poisoned" in states(f.foe)


def test_the_same_damage_again_rings_louder_and_another_kind_is_a_wrong_note():
    f = wearing("The Bell-Founder's Tuning Fork", cl=10)
    lost = []
    for kind in ("FIRE", "FIRE", "COLD", "FIRE"):
        now = f.me.current_hp
        f.foe_hits(10, kind)
        lost.append(now - f.me.current_hp)
        f.e.state.current_actor_id = FOE
        use(f.e, "End turn", actor_id=FOE)
    assert lost[0] == lost[2] == lost[3] == 10 < lost[1]


DOWNBURST = "tianxia.talent.air.downburst_seal_storm"


def test_each_rung_counts_as_a_level_until_the_fall_turns_them_round():
    from combat.source_authority import effective_level
    f = wearing("The Ladder That Leans on Nothing", cl=15)
    own = effective_level(f.e, f.me)
    begin_turn(f)
    does(f, ME, "One Rung Up")
    begin_turn(f), begin_turn(f)
    assert effective_level(f.e, f.me) == own + 2
    put_on(f, ME, FOE, "prone")
    assert effective_level(f.e, f.me) == own - 2


def test_the_dearest_technique_is_lost_for_the_rest_of_the_fight():
    from combat.action_availability import paid_techniques
    f = wearing("The Censor's Scissors", cl=15, mids=["tianxia.talent.air.downburst_seal_storm"])
    dearest = paid_techniques(f.e, f.me)[0][0]
    gives(f, FOE, ME, {"type": "ability_lockout", "pick": "dearest", "duration": "until_long_rest"})
    begin_turn(f), begin_turn(f)
    assert dearest not in dict(paid_techniques(f.e, f.me))


def test_a_straight_run_counts_in_dice_of_five_feet():
    f = wearing("Stone in the Left Shoe", cl=15)
    put(f.me, 1, 6), put(f.foe, 8, 6), put(f.ally, 0, 0)
    begin_turn(f)
    f.foe.reaction_available, before = False, (f.me.current_hp, f.foe.current_hp)
    does(f, ME, "Move to 7,6")
    assert before[0] - f.me.current_hp == 18
    script(f.e, [15] + [5] * 20)
    use(f.e, "Unarmed Strike", FOE, actor_id=ME)
    assert before[1] - f.foe.current_hp >= 30


def test_only_the_one_kind_of_damage_in_the_letter_kills():
    f = wearing("The Letter You Haven't Opened", cl=20)
    rules = [(c.data or {}).get("rule") or {} for c in f.me.conditions.values()]
    deadly = next(rule["dies_of"] for rule in rules if "dies_of" in rule)
    f.foe_hits(5000, "FIRE" if deadly != "FIRE" else "COLD")
    assert f.me.current_hp == 1
    life(f.me, 100, 100)
    f.foe_hits(10, deadly)
    assert f.me.current_hp == 80


def test_where_there_is_no_distance_a_fist_reaches_across_the_field():
    f = wearing('The Milestone Marked "Here"', cl=20)
    put(f.me, 1, 1), put(f.foe, 12, 9)
    begin_turn(f)
    does(f, ME, "Here")
    before = f.foe.current_hp
    f.me_hits()
    assert f.foe.current_hp < before


def test_the_friend_pays_for_a_technique_that_costs_its_user_nothing():
    f = wearing("Receipt, Paid in Full", cl=20, mids=[DOWNBURST])
    put(f.me, 3, 6), put(f.ally, 0, 0), put(f.foe, 9, 9)
    before = f.ally.current_hp, dict(f.me.resources)
    begin_turn(f)
    does(f, ME, "Downburst Seal at 9,9")
    assert f.ally.current_hp < before[0] and f.me.resources == before[1]


def test_a_button_may_spend_the_marks_that_it_lays_itself():
    f = wearing("The Cradle With a Cloth Over It", cl=20)
    life(f.foe, 400, 400)
    for _ in range(4):
        begin_turn(f)
        does(f, ME, "Jog It On")
    assert f.foe.current_hp < 400


def test_healing_stops_at_the_hit_points_a_rule_names():
    f = wearing("Robe With Forty-One Holes")
    life(f.me, 60, 90)
    f.foe_hits(25)
    f._give(ME, {"type": "healing", "flat": 60, "applies_to": "self"})
    assert f.me.current_hp == 41


def test_the_healer_serves_the_whole_die_from_their_own_hit_points():
    f = wearing("Rice Ladle of a Thin Kitchen")
    life(f.me, 50, 60), life(f.ally, 5, 90)
    does(f, ME, "Serve Your Own Portion")
    f._give(ALLY, {"type": "healing", "dice": {"count": 3, "sides": 8}, "applies_to": "target"})
    assert (f.ally.current_hp, f.me.current_hp) == (29, 44)


def test_a_second_rising_while_the_blood_burns_is_paid_with_hit_points():
    from tests.test_chakra_methods import fight

    f = fight(cl=9, moves=["sink_the_heel", "tigers_mark"], also=["first_breath", "open_palm", "rising_and_falling", "burning_blood"], kit=bought("Bellows With a Patched Lung"))
    life(f.me, 20, 60)
    does(f, ME, "Sink the Heel")
    assert f.me.current_hp == 20
    does(f, ME, "Tiger's Mark: Mark")
    assert f.me.current_hp == 15


def test_falling_shelters_every_ally_near():
    from tests.test_chakra_methods import fight

    f = fight(cl=9, moves=["sink_the_heel", "tigers_mark"], also=["first_breath", "open_palm", "rising_and_falling"], kit=bought("Wash Line Between Two Roofs"))
    does(f, ME, "Tiger's Mark: Mark")
    put(f.me, 3, 6)
    does(f, ME, "Sink the Heel")
    assert f.ally.temporary_hp > 0 == f.me.temporary_hp


def test_a_friend_strikes_with_the_sword_that_is_held_out_to_them():
    f = wearing("Sword Carried for Somebody Else")
    life(f.foe, 400, 400)
    put(f.me, 3, 6), put(f.ally, 6, 6), put(f.foe, 7, 6)
    script(f.e, [15] + [8] * 4 + [1] * 10)
    does(f, ME, "Take It", ALLY)
    assert 400 - f.foe.current_hp > 32


def test_applause_makes_every_die_of_the_next_hit_its_highest_and_only_of_that_one():
    f = wearing("Hired Applause")
    life(f.foe, 400, 400)
    put(f.me, 3, 6), put(f.ally, 6, 6), put(f.foe, 7, 6)
    does(f, ALLY, "Grab an improvised weapon")
    does(f, ME, "Bravo", ALLY)
    lost = []
    for _ in range(2):
        f.ally.action_available, before = True, f.foe.current_hp
        script(f.e, [15] * (2 if not lost else 1) + [1] * 10)
        does(f, ALLY, "Improvised weapon attack", FOE)
        lost.append(before - f.foe.current_hp)
    assert lost[0] - lost[1] == 3


def test_attacks_from_below_are_harder_against_who_wears_the_highest_thing():
    f = wearing("Weathercock Worn as a Crown")
    put(f.me, 6, 6), put(f.foe, 7, 6)
    modes = []
    for height in (0, 1):
        f.me.position = f.me.position.model_copy(update={"z": height})
        modes.append(f.e._attack_mode(f.foe, f.me))
    assert modes == ["NORMAL", "DISADVANTAGE"]


def test_a_technique_is_paid_now_and_let_go_when_the_enemy_moves():
    f = Fight(["FIRE_TAL_SCORCHING_RAY_ART"], cl=10, qi=12, kit=bought("Mantis Kept in a Writing Box"))
    life(f.foe, 400, 400)
    put(f.me, 3, 6), put(f.foe, 9, 6)
    ready(f.e)
    before = f.pool("qi")
    does(f, ME, "Patience, Paid For")
    assert f.pool("qi") < before and f.foe.current_hp == 400
    f.player_uses("mantis")
    script(f.e, [15, 5, 5] * 6)
    does(f, FOE, "Move to 9,5")
    assert f.foe.current_hp < 400


def test_who_is_carried_in_the_back_cannot_be_aimed_at():
    f = wearing("Stage Horse for Two Actors")
    put(f.me, 6, 6), put(f.ally, 6, 7), put(f.foe, 7, 6)
    with picking("You are the back"):
        does(f, ME, "Who's the Front?", ALLY)
    ready(f.e)
    f.e.state.current_actor_id = FOE
    assert {who for c in f.e.legal_candidates() if c.display_name == "Unarmed Strike" for who in c.target_ids} == {ALLY}


def test_a_turn_is_taken_before_the_enemy_that_was_next_once_for_each():
    f = wearing("Rope of the Audience Curtain")
    f.e.state.initiative_order = type(f.e.state.initiative_order)([ALLY, FOE, ME])
    f.e.state.current_actor_id = ALLY
    f.player_uses("rope")
    turns = []
    for _ in range(6):
        use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
        turns.append(f.e.state.current_actor_id)
    assert turns == [ME, FOE, ALLY, FOE, ME, ALLY]


CAGE, PRISON = "tianxia.talent.magma.volcanic_control_siege_arts", "tianxia.talent.metal.core_metal_supremacy"


def holds(f, who, *names, target=FOE):
    """It casts these Concentration techniques, and the target fails every save."""
    who.resource_maximums["resource:core.qi"] = who.resources["resource:core.qi"] = 40
    for name in names:
        ready(f.e)
        who.action_available = who.bonus_action_available = True
        script(f.e, [1])
        does(f, who.entity_id, name, target)


def held(actor):
    from combat.concentration import held as others

    return len([*others(actor), *([actor.concentration] if actor.concentration else [])])


def test_who_sits_on_the_cushion_holds_two_more_and_no_blow_breaks_them():
    f = Fight([CAGE, PRISON], cl=10, qi=12, kit=bought("Cushion With the Dent Still in It"))
    life(f.me, 200, 200), life(f.foe, 400, 400)
    does(f, ME, "She Never Got Up")
    holds(f, f.me, "Obsidian Cage", "Loadstone Prison")
    script(f.e, [1, 1])
    f.foe_hits(90)
    assert held(f.me) == 2
    ready(f.e)
    does(f, ME, "Stand Up")
    assert held(f.me) == 0


def test_the_hammer_asks_for_all_the_damage_and_everything_held_falls():
    f = Fight([], cl=10, primary="Stamina", stamina=8, kit=bought("Neighbour's Hammer at Dawn"), allies=[CAGE, PRISON])
    f.ally.team_id = f.foe.team_id
    life(f.ally, 200, 200), life(f.me, 200, 200)
    holds(f, f.ally, "Obsidian Cage", "Loadstone Prison", target=ME)
    put(f.foe, 10, 10), put(f.me, 3, 6), put(f.ally, 4, 6)
    before = held(f.ally)
    script(f.e, [15, 15, 1, 1, 1])  # the cage holds the striker: two dice
    does(f, ME, "Unarmed Strike", ALLY)
    assert (before, held(f.ally), f.pool("stamina")) == (2, 0, 7)


def test_the_technique_an_enemy_loses_to_the_tune_goes_on_as_mine():
    f = Fight(["tianxia.path.spirit_awakening.feature.mind_spike"], cl=12, kit=bought("Jaw Harp With a Tune You Can't Stand"), allies=[CAGE])
    f.me.resource_maximums["resource:core.resonance"] = f.me.resources["resource:core.resonance"] = 10
    f.ally.team_id = f.foe.team_id
    life(f.ally, 200, 200)
    holds(f, f.ally, "Obsidian Cage", target=ME)
    script(f.e, [1, 5, 5, 5, 18, 2, 1, 1])
    does(f, ME, "Mind Spike", ALLY)
    assert (held(f.ally), held(f.me)) == (0, 1) and f.pool("resonance") < 10


def test_what_the_puppet_holds_ends_when_the_puppet_falls():
    f = Fight([CAGE], cl=10, qi=12, kit=bought("Finger Puppet That Pays Attention"))
    life(f.me, 200, 200)
    holds(f, f.me, "Obsidian Cage")
    ready(f.e)
    does(f, ME, "You Go and Fight")
    script(f.e, [1, 1])
    f.foe_hits(90)
    assert held(f.me) == 1
    f.foe_hits(200, who=next(a.entity_id for a in f.e.state.actors.values() if a.summon and a.active))
    assert held(f.me) == 0


def test_one_wheel_nailed_shut_lets_another_move_twice_a_round():
    from tests.test_chakra_methods import fight

    f = fight(cl=9, moves=["sink_the_heel", "halt", "tigers_mark"], also=["first_breath", "open_palm", "rising_and_falling"], kit=bought("Shutters for a House With Seven Windows"))
    ready(f.e)
    does(f, ME, "Nail One Shut")
    names = {c.display_name for c in f.e.legal_candidates()}
    assert "Sink the Heel" in names and not any(n.startswith("Tiger's Mark") for n in names)
    may = []
    for _ in range(3):
        ready(f.e)
        f.me.bonus_action_available = True
        may.append("Sink the Heel" in {c.display_name for c in f.e.legal_candidates()})
        if may[-1]:
            does(f, ME, "Sink the Heel")
    assert may == [True, True, False]


def test_nobody_far_away_can_aim_past_the_festival_giant():
    from combat.recipients import passed_over

    f = Fight([], cl=5, primary="Stamina", stamina=8, kit=bought("Shoes of the Man Inside the Festival Giant"))
    put(f.me, 6, 6), put(f.ally, 6, 8)
    does(f, ME, "Look at Me!")
    past = []
    for x in (8, 12):
        put(f.foe, x, 8)
        past.append((bool(passed_over(f.e, f.foe, f.ally)), bool(passed_over(f.e, f.foe, f.me))))
    assert past == [(False, False), (True, False)]


def test_movement_left_over_is_kept_and_walks_out_of_an_attack():
    f = wearing("Surveyor's Tape, Wound Tight")
    put(f.me, 5, 6), put(f.foe, 6, 6), put(f.ally, 0, 0)
    does(f, ME, "End turn")
    before = f.me.current_hp
    script(f.e, [19] * 4)
    does(f, FOE, "Unarmed Strike", ME)
    assert f.me.current_hp == before and (f.me.position.x, f.me.position.y) != (5, 6)


def test_the_damage_dealt_last_comes_again_from_a_field_of_its_own():
    f = Fight(["ASH_BASE_CINDER_BRAND", "ASH_TAL_RUINOUS_ASH"], cl=10, kit=bought("Bellows for a Dead Fire"))
    life(f.foe, 200, 200), put(f.foe, 6, 6)
    script(f.e, [20] + [1] * 6)
    with picking("remnant", "leave"):
        does(f, ME, "Cinder Brand", FOE)
    dealt = 200 - f.foe.current_hp
    script(f.e, [1] * 4)
    does(f, ME, "Bellows for a Dead Fire at 5,5")
    assert 200 - f.foe.current_hp == 2 * dealt > 0


def test_a_blow_passes_through_the_bodies_between_to_the_last_one():
    f = wearing("Rack of Five Hanging Stones")
    put(f.me, 3, 6), put(f.ally, 4, 6), put(f.foe, 5, 6)
    life(f.ally, 60, 60), life(f.foe, 60, 60)
    script(f.e, [15] + [1] * 4)
    does(f, ME, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Unarmed Strike from") and FOE in c.target_ids), FOE)
    assert f.ally.current_hp == 60 > f.foe.current_hp and f.foe.position.x == 7


def test_a_technique_it_was_scratched_with_does_nothing_to_it_again():
    f = Fight([], cl=16, kit=bought("The Village Inoculator's Scab Box"), allies=["FIRE_BASE_IGNITE"])
    f.ally.team_id = "team:b"
    put(f.me, 3, 6), put(f.ally, 5, 6), put(f.foe, 9, 9)
    life(f.me, 200, 200)
    for left in (200, None):
        before = f.me.current_hp
        f.ally.action_available = True
        script(f.e, [15] + [4] * 4)
        does(f, ALLY, "Ignite: Push Target", ME)
        assert (f.me.current_hp < before - 15) if left else f.me.current_hp == before


def test_a_fallen_friend_stands_up_with_the_life_of_an_undead_servant():
    f = Fight(["tianxia.talent.death.corpse_servant_corpse_command"], cl=10, kit=bought("Coffin-Bearer's Shoulder Pad"))
    servant = next(a for a in f.e.state.actors.values() if a.display_name.startswith("Corpse Servant"))
    left = servant.current_hp
    f._give(ALLY, {"type": "damage", "flat": 900, "damage_types": ["fire"], "applies_to": "target"})
    assert f.ally.current_hp == left and sum(a.active for a in f.e.state.actors.values() if a.display_name.startswith("Corpse Servant")) == 3


def test_an_array_lies_around_its_guests_and_shrinks_when_one_falls():
    f = Fight(["FORMATIONS_BASE_COMBAT_ARRAY", "FORMATIONS_BASE_KILLING_LINE"], cl=12, kit=bought("Place Cards From a Wedding That Went Badly"))
    put(f.me, 3, 6), put(f.ally, 7, 6), put(f.foe, 12, 12)
    does(f, ME, "Hand Out the Cards")
    ready(f.e)
    use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Set Array: Killing Line")), actor_id=ME)
    size = lambda: sum(len(zone.affected_cells) for zone in f.e.state.zones.values() if zone.active)
    assert size() == 45
    f._give(ALLY, {"type": "damage", "flat": 900, "damage_types": ["fire"], "applies_to": "target"})
    assert size() == 25


def test_held_harm_waits_on_the_mat_and_lands_at_once_when_it_is_left():
    f = Fight(["GUARDIAN_BASE_INTERPOSE"], cl=3, kit=bought("Doormat of a Porter Who Never Sat Down"))
    put(f.me, 3, 6), put(f.foe, 12, 12), put(f.ally, 3, 9)
    does(f, ME, "Doormat of a Porter Who Never Sat Down")
    life(f.me, 100, 100)
    f._give(ME, {"type": "damage", "flat": 15, "damage_types": ["fire"], "applies_to": "target"})
    round_goes_by(f)
    assert f.me.current_hp == 100
    does(f, ME, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Move to")))
    assert f.me.current_hp == 85


def test_two_creatures_exchange_their_armor_class_until_one_falls():
    from combat.gate2_engine import ac_now

    f = wearing("Two Luggage Labels")
    put(f.me, 3, 6), put(f.foe, 4, 6), put(f.ally, 3, 8)
    f.foe.armor_class = 19
    both = lambda: (ac_now(f.e, f.ally), ac_now(f.e, f.foe))
    was = both()
    script(f.e, [2])
    with picking("Armor Class"):
        does(f, ME, "Two Luggage Labels", FOE)
    assert both() == was[::-1] != was
    f._give(ALLY, {"type": "damage", "flat": 900, "damage_types": ["fire"], "applies_to": "target"})
    assert both()[1] == was[1]


def test_a_blow_through_one_pane_comes_out_beside_another():
    f = Fight([], cl=12, kit=bought("Glazier's Frame, Three Panes Left"))
    f.ally.team_id = "team:b"
    put(f.me, 3, 6), put(f.foe, 5, 6), put(f.ally, 9, 9)
    does(f, ME, "Stand the Panes Up")
    panes = [zone.center for zone in f.e.state.zones.values()]
    assert len(panes) == 3
    put(f.foe, panes[0].x, panes[0].y), put(f.me, panes[0].x - 1, panes[0].y)
    script(f.e, [15] + [3] * 5)
    with picking("Factory character"):
        does(f, FOE, "Unarmed Strike", ME)
    assert any(event.event_type == "ATTACK_RETARGETED" and ALLY in event.target_ids for event in f.e.events)


def test_a_technique_cut_to_five_feet_misses_whoever_stands_farther_off():
    f = Fight(["INK_BASE_PRESS_MARK"], cl=16, kit=bought("Erratum Slip"), allies=["FIRE_BASE_IGNITE"])
    f.ally.team_id = "team:b"
    put(f.me, 3, 6), put(f.ally, 5, 6), put(f.foe, 12, 12)
    f._give(ALLY, {"type": "mark", "mark": "Ink Mark", "applies_to": "target", "duration": {"kind": "until_removed"}})
    before = f.me.current_hp
    script(f.e, [15] + [4] * 4)
    with picking("far"):
        does(f, ALLY, "Ignite: Push Target", ME)
    assert f.me.current_hp == before


def test_one_square_of_fire_is_lifted_out_of_its_field_and_burns_whom_it_is_served_to():
    from combat.terrain_patches import create_patch

    f = Fight([], cl=6, kit=bought("Baker's Peel"))
    put(f.me, 3, 6), put(f.foe, 5, 6), put(f.ally, 3, 12)
    field = [f.me.position.model_copy(update={"x": 2, "y": y}) for y in (5, 6)]
    create_patch(f.e, owner_id=FOE, source="system:test", center=field[1], radius_ft=0, cells=field, effect={"terrain": "lava lake"}, numbers={"pb": 4, "save_dc": 15, "cl": 9})
    button = lambda word: next(c.display_name for c in f.e.legal_candidates() if word in c.display_name)
    does(f, ME, button("Oven"))
    assert [len(zone.affected_cells) for zone in f.e.state.zones.values() if zone.active] == [1]
    before = f.foe.current_hp
    does(f, ME, button("Serve"), FOE)
    assert f.foe.current_hp < before and sum(len(zone.affected_cells) for zone in f.e.state.zones.values() if zone.active) == 2


def test_a_technique_left_unfinished_costs_half_and_another_hand_finishes_it():
    f = Fight(["FIRE_BASE_IGNITE"], cl=15, kit=bought("Hoop of the Lazy Bride"), allies=["FIRE_BASE_IGNITE"])
    put(f.me, 3, 6), put(f.foe, 6, 6), put(f.ally, 3, 8)
    had = dict(f.me.resources)
    with picking("Ignite"):
        does(f, ME, next(c.display_name for c in f.e.legal_candidates() if "Finish" in c.display_name))
    assert sum(had.values()) - sum(f.me.resources.values()) == 1
    assert any("nfinish" in (row.data.get("label") or "") for row in f.me.conditions.values())


def test_a_blow_that_misses_the_climber_tries_the_one_it_hangs_on():
    f = Fight([], cl=6, kit=bought("Coconut Picker's Ankle Loop"))
    put(f.me, 3, 6), put(f.foe, 4, 6), put(f.ally, 3, 12)
    does(f, ME, next(c.display_name for c in f.e.legal_candidates() if "Tree" in c.display_name), FOE)
    f.me.armor_class, f.foe.armor_class = 25, 5
    mine, its = f.me.current_hp, f.foe.current_hp
    script(f.e, [8] + [3] * 6)
    does(f, FOE, "Unarmed Strike", ME)
    assert f.me.current_hp == mine and f.foe.current_hp < its


def test_only_the_doctors_own_blows_wait_and_exertion_makes_them_double():
    f = Fight([], cl=15, kit=bought("Fingerstall of the Doctor Who Did Say"))
    put(f.me, 3, 6), put(f.foe, 4, 6), put(f.ally, 3, 12)
    f.foe.current_hp = f.foe.maximum_hp = 300
    script(f.e, [18] + [3] * 12)
    with picking("Use", "Fingerstall"):
        does(f, ME, "Unarmed Strike", FOE)
    waiting = sum(row.data["amount"] for row in f.foe.conditions.values() if row.data.get("only") == ME)
    assert waiting and f.foe.current_hp == 300
    with picking("Exert"):
        for _ in range(3):
            if f.e.state.current_actor_id != FOE:
                use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
    assert f.foe.current_hp == 300 - 2 * waiting


def test_a_broken_wall_is_paid_for_in_full():
    from combat.effect_cover import damage_section, stats

    f = Fight(["PROTECTION_BASE_BARRIER_WARD"], cl=12, kit=bought("Breakages Must Be Paid For"))
    put(f.me, 3, 6), put(f.foe, 6, 6), put(f.ally, 3, 12)
    f.foe.current_hp = f.foe.maximum_hp = 300
    does(f, ME, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Ward: Barrier Ward at 5,")))
    wall = next(zone for zone in f.e.state.zones.values() if stats(zone))
    f.e.state.current_actor_id = FOE
    damage_section(f.e, wall, wall.affected_cells[0], 500, "system:test", "FORCE")
    assert f.foe.current_hp == 300 - stats(wall)["hp"]


def test_a_stunned_hero_on_strings_is_walked_to_the_enemy_and_strikes():
    f = Fight([], cl=12, kit=bought("Cross for Smaller Hands"))
    put(f.me, 3, 6), put(f.foe, 7, 6), put(f.ally, 3, 12)
    f._give(ALLY, {"type": "mark", "mark": "Holds the Cross", "applies_to": "target", "duration": {"kind": "until_end_of_scene"}})
    f._give(ME, {"type": "condition", "condition": "stunned", "applies_to": "target", "duration": "until_removed"})
    before = f.foe.current_hp
    f.e.state.current_actor_id = FOE
    script(f.e, [15, 15] + [3] * 8)
    for _ in range(3):
        if f.e.state.current_actor_id != ME:
            use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
    assert f.me.position.x == 6 and f.foe.current_hp < before


def my_turn(f):
    while f.e.state.current_actor_id != ME:
        use(f.e, "End turn", actor_id=f.e.state.current_actor_id)


def test_two_measured_creatures_are_five_feet_apart_for_a_sword():
    f = Fight([], cl=12, kit=bought("Tailor's Tape With One Number"))
    put(f.me, 1, 2), put(f.foe, 10, 10), put(f.ally, 1, 12)
    with picking("Factory character"):
        does(f, ME, "It Says Five Feet", FOE)
    apart = f.e._distance_actor_to_actor
    assert (apart(f.me, f.foe), apart(f.ally, f.foe)) == (5, 45)


def test_a_slow_bolt_takes_the_first_creature_in_its_way():
    f = Fight([], cl=15, kit=bought("Crossbow of the Unhurried Postman"))
    put(f.me, 1, 6), put(f.foe, 15, 6), put(f.ally, 12, 6)
    does(f, ME, "It Will Get There", FOE)
    friend, foe = f.ally.current_hp, f.foe.current_hp
    for _ in range(2):
        use(f.e, "End turn", actor_id=ME)
        my_turn(f)
    assert f.ally.current_hp < friend and f.foe.current_hp == foe


def test_a_long_spear_misses_who_is_too_near_and_meets_who_comes_nearer():
    f = Fight([], cl=6, kit=bought("Bamboo That Nobody Told to Stop"))
    put(f.me, 3, 6), put(f.foe, 4, 6), put(f.ally, 3, 12)
    offered = lambda: any(c.display_name.startswith("Bamboo") and "attack" in c.display_name for c in f.e.legal_candidates())
    assert not offered()
    put(f.foe, 6, 6)
    assert offered()
    put(f.foe, 8, 6)
    while f.e.state.current_actor_id != FOE:
        use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
    since = len(f.e.events)
    use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Move to 7,6")), actor_id=FOE)
    assert any(e.event_type == "ATTACK_ROLLED" and e.actor_id == ME for e in f.e.events[since:])


def test_a_proud_sword_hurts_only_the_toughest_enemy():
    f = Fight([], cl=15, kit=bought("The Sword With Standards"))
    put(f.me, 3, 6), put(f.foe, 4, 6), put(f.ally, 3, 7)
    f.ally.team_id = "team:b"
    life(f.foe, 200, 200)
    for other, hurt in ((FOE, True), (ALLY, False)):
        had = f.e.state.actors[other].current_hp
        script(f.e, [17] + [3] * 8)
        does(f, ME, "The Sword With Standards attack", other)
        assert (f.e.state.actors[other].current_hp < had) is hurt


JIAN = [{"item_id": "tianxia.mortal.weapon.jian", "name": "Jian", "quantity": 1}]


def test_a_late_shadow_strikes_whoever_stands_there_now():
    f = Fight([], cl=15, kit={"starting_kit": {**bought("The Shadow Who Overslept")["starting_kit"], "items": JIAN}})
    put(f.me, 3, 6), put(f.foe, 4, 6), put(f.ally, 3, 12)
    does(f, ME, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Jian") and "attack" in c.display_name), FOE)
    use(f.e, "End turn", actor_id=ME)
    my_turn(f)
    put(f.foe, 9, 9), put(f.ally, 4, 6)
    friend = f.ally.current_hp
    script(f.e, [18] + [3] * 8)
    use(f.e, "End turn", actor_id=ME)
    assert f.ally.current_hp < friend


def test_dice_that_show_their_highest_number_are_a_weapons_too():
    f = Fight([], cl=5, kit={"starting_kit": {"items": JIAN}})
    put(f.me, 3, 6), put(f.foe, 4, 6)
    f._give(ME, {"type": "state", "name": "mine", "applies_to": "self", "rule": {"highest_dice": True}})
    strike = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.display_name.startswith("Jian") and a.display_name.endswith("attack"))
    weapon = strike.parameters["typed"]["weapon"]["damage"]
    had = f.foe.current_hp
    script(f.e, [15] + [1] * 8)
    does(f, ME, strike.display_name, FOE)
    assert had - f.foe.current_hp == weapon["count"] * weapon["sides"] + weapon["modifier"]


def test_every_highest_die_brings_two_more_and_an_added_one_burns_its_roller():
    f = Fight([], cl=5)
    life(f.foe, 100, 100), life(f.me, 50, 60)
    f._give(ME, {"type": "state", "name": "more", "applies_to": "self", "rule": {"maximums_add": {"dice": 2, "one_burns": "FIRE"}}})
    script(f.e, [6, 6, 2, 3, 1, 4])  # 6, then 6 and 2, then 3 and a 1, which burns for 4
    f._give(FOE, {"type": "damage", "applies_to": "target", "dice": {"count": 1, "sides": 6}, "damage_types": ["bludgeoning"]})
    assert (f.foe.current_hp, f.me.current_hp) == (100 - 18, 46)


def test_a_pruned_creature_is_smaller_and_grows_back():
    f = Fight([], cl=5)
    sizes = [f.foe.transformed_size_category]
    f._give(FOE, {"type": "state", "name": "pruned", "applies_to": "target", "rule": {"sizes_smaller": 2}})
    sizes.append(f.foe.transformed_size_category)
    f._give(FOE, {"type": "end_effect", "applies_to": "target", "conditions": ["state.pruned"]})
    assert sizes + [f.foe.transformed_size_category] == [None, "Tiny", None]


def test_a_blow_goes_through_the_hole_to_whoever_stands_behind():
    f = Fight([], cl=15, kit=bought("The Hole From a Copper Coin"))
    put(f.foe, 2, 6), put(f.me, 3, 6), put(f.ally, 5, 6)
    life(f.me, 50, 90)
    friend = f.ally.current_hp
    script(f.e, [19] + [3] * 8)
    does(f, FOE, "Unarmed Strike", ME)
    assert f.me.current_hp == 50 and f.ally.current_hp < friend


def test_molehills_bite_where_no_trap_is_set():
    f = Fight([], cl=4, kit=bought("Sack of Seven Molehills"))
    put(f.me, 1, 6), put(f.foe, 11, 6), put(f.ally, 0, 0)
    does(f, ME, "Sack of Seven Molehills")
    hill = min((z.center for z in f.e.state.zones.values() if z.active), key=lambda c: -c.x)
    put(f.foe, hill.x + 1, hill.y)
    had = f.foe.current_hp
    script(f.e, [2] + [3] * 6)
    with picking("It was this one"):
        does(f, FOE, f"Move to {hill.x},{hill.y}")
    assert f.foe.current_hp < had


def test_a_hit_with_disadvantage_is_a_critical_hit_for_who_sees_backwards():
    f = Fight([], cl=5, kit={"starting_kit": {"items": JIAN}})
    put(f.me, 3, 6), put(f.foe, 4, 6)
    f._give(ME, {"type": "state", "name": "backwards", "applies_to": "self", "rule": {"critical_with_disadvantage": True, "rolls": [{"rolls": ["attack"], "mode": "DISADVANTAGE"}]}})
    strike = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.display_name.startswith("Jian") and a.display_name.endswith("attack"))
    weapon = strike.parameters["typed"]["weapon"]["damage"]
    had = f.foe.current_hp
    script(f.e, [18, 17] + [1] * 8)
    does(f, ME, strike.display_name, FOE)
    assert had - f.foe.current_hp == 2 * weapon["count"] + weapon["modifier"]


def test_a_fight_starts_with_a_named_weapon_that_was_found_and_it_strikes():
    name = "The Coffin-Maker's Hammer"
    e = h1_support.duel([], owner_items=[make_item({"kind": "wondrous", "item_name": name})])
    use(e, f"{name} attack", FOE)
    assert e.state.actors[FOE].current_hp < 2000
