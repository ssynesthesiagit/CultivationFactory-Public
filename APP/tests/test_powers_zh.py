"""Held objects, arrays, falls and fate: one test per shared rule built for them, each with what must not happen."""
from combat import objects, senses, typed_executor
from tests.foundation_fight import *
from tests.test_powers_path_spirit import press

ARRAY, LINE = "FORMATIONS_BASE_SET_ARRAY", "FORMATIONS_BASE_KILLING_LINE"


def part(end):
    return next(key for key in mechanics() if key.endswith(end))


def array(*ends, cl=20):
    """A fight in which my array, with its pattern Killing Line, stands around us all."""
    f = Fight([ARRAY, LINE, *map(part, ends)], cl=cl, primary="Qi")
    for pool in f.me.resources:
        f.me.resources[pool] = f.me.resource_maximums.get(pool, 1)
    ready(f.e)
    c = next(c for c in f.e.legal_candidates() if c.display_name.startswith("Set Array") and "Killing" in c.display_name
             and c.destination and (c.destination.x, c.destination.y) == (4, 6))
    f.e.execute_intent(ActionIntent(intent_id="z", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=ME, target_ids=c.target_ids, destination=c.destination))
    return f


def run(f, who, *effects, by=ME):
    action, target = next(a for a in f.e.action_catalog.values() if a.owner_id == by), f.e.state.actors[who]
    intent = ActionIntent(intent_id="run", decision_id="run", candidate_id="run", state_version=f.e.state.state_version, actor_id=by, target_ids=(who,))
    typed_executor.run_effects(typed_executor.Context(f.e, f.e.state.actors[by], action, intent, {"numbers": {"pb": 4, "save_dc": 15, "cl": 20}}, [target], target, {}), list(effects))


def eye(f):
    return next(o for o in f.e.state.objects.values() if o.component.get("name") == "Array Eye")


def standing(f):
    return [z for z in f.e.state.zones.values() if z.active]


def test_an_object_about_to_break_is_answered_and_takes_its_area_along():
    """Catches: the answer never asked or asked for a blow that does not break it; the area or its Concentration outliving the object."""
    f = array("reinforced_nodes_node")
    assert eye(f).current_hp == 45
    for blow, left, answered in ((10, 35, False), (99, 1, True)):
        f.me.reaction_available = True
        objects.deal(f.e, f.foe, eye(f), [(blow, "FORCE")], "test:blow")
        assert (eye(f).current_hp, not f.me.reaction_available) == (left, answered)
    assert standing(f) and f.me.concentration
    objects.deal(f.e, f.foe, eye(f), [(99, "FORCE")], "test:blow")  # its Reaction is spent
    assert not standing(f) and f.me.concentration is None


def test_a_line_joins_every_marked_creature():
    """Catches: a line drawn for a single marked foe, or only to the first of several."""
    for foes, drawn in ((1, False), (2, True)):
        f = array("#nine_palaces_killing_array")
        if foes == 2:
            f.ally.team_id = f.foe.team_id
        f.ally.position = f.me.position.model_copy(update={"x": 5, "y": 8})
        press(f, "Killing Line", FOE, [18] * 40)
        lines = [z for z in standing(f) if len(z.affected_cells) < 9]
        assert bool(lines) is drawn
        if drawn:
            assert {(who.position.x, who.position.y) for who in (f.foe, f.ally)} <= {(c.x, c.y) for c in lines[0].affected_cells}


def test_a_sense_lent_for_a_round_ends():
    """Catches: a sense granted by an instant ability kept for good."""
    f = Fight([LINE], cl=20, primary="Qi")
    run(f, ALLY, {"type": "gain_sense", "sense": "truesight", "range_ft": 60, "applies_to": "ally", "duration": {"kind": "rounds", "amount": 1}})
    assert "truesight" in senses.of(f.e, f.ally)
    for _ in range(6):  # two rounds of three creatures
        who = f.e.deciding_actor().entity_id
        use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.actor_id == who and c.display_name.startswith("End ")), actor_id=who)
    assert "truesight" not in senses.of(f.e, f.ally)


def test_a_landing_is_answered_before_its_damage():
    """Catches: Meteoric Descent offered for a short drop, or its user hurt by the fall it slams with."""
    from combat import falling

    for height, slams in ((3, False), (8, True)):  # 15 and 40 feet
        f = Fight([part("#meteoric_descent")], cl=20, primary="Qi")
        f.me.position = f.me.position.model_copy(update={"z": height})
        before = f.foe.current_hp, f.me.current_hp
        script(f.e, [4] * 40)
        falling.settle(f.e)
        assert (f.foe.current_hp < before[0], f.me.current_hp == before[1]) == (slams, slams)


def test_a_creature_that_fights_on_at_zero_falls_when_the_time_ends():
    """Catches: Indomitable sparing its user for good, not keeping it on its feet, or spent on a blow its Held Harm takes whole."""
    f = Fight([part("indomitable_cl_7_1_lr_expend_focus")], cl=20, primary="Qi")
    for pool in f.me.resources:
        f.me.resources[pool] = f.me.resource_maximums.get(pool, 1)
    f.me.current_hp = 1
    standing = []
    for _ in range(9):
        who = f.e.deciding_actor().entity_id
        if who == FOE and not standing:
            f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 1})
            for kept in (200, 0):
                f.e.typed_passive_rows[ME] = [{"block": "held_harm", "feature_id": "test:store", "base": True, "per_cl": kept, "cl": 1}]
                f.foe.action_available = True
                script(f.e, [19] + [4] * 80)
                use(f.e, "Unarmed Strike", ME, actor_id=FOE)
                assert bool(f.me.current_hp) is bool(kept)
            standing.append((f.me.current_hp, f.me.active))
        if f.e.state.terminal_result or not f.me.active:
            break
        use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.actor_id == who and c.display_name.startswith("End ")), actor_id=who)
    assert standing == [(0, True)] and not f.me.active


def test_a_charmed_creatures_deed_is_its_masters():
    """Catches: the mark put on the creature that was made to do it, or on the wrong one when it acts on its own will or its master is out of reach."""
    clean = part("clean_hands_reaction_delayed_price_reaction_1_cp")
    for charmed, away, marked in ((True, 0, True), (False, 0, False), (True, 30, False)):
        f = Fight([clean], cl=20, primary="Qi")
        f.ally.team_id = f.foe.team_id
        if charmed:
            f.e._apply_condition(f.ally, "condition:typed.charmed", "test", FOE, expires_on="UNTIL_REMOVED", data={})
        f.foe.position = f.foe.position.model_copy(update={"x": f.foe.position.x + away})
        run(f, ME, {"type": "damage", "applies_to": "target", "damage_types": ["fire"], "dice": {"count": 2, "sides": 4}}, by=ALLY)
        assert [any("debt_imprint" in c.condition_id for c in who.conditions.values()) for who in (f.foe, f.ally)] == [marked, not marked]  # else Record the Deed marks the doer


def test_a_burden_weighs_as_much_as_the_marks_it_rests_on():
    """Catches: one mark's worth however many the creature bears."""
    f = Fight([LINE], cl=20, primary="Qi")
    mark = {"type": "mark", "mark": "Debt Imprint", "applies_to": "target", "stacking": {"cap": "PB"}}
    run(f, FOE, mark, mark, mark, {"type": "ongoing", "condition": "burden", "applies_to": "target", "duration": "one_minute", "per_mark": "Debt Imprint",
                                   "rule": {"attack_penalty": -1}, "speed_delta": -5})
    held = next(c.data for c in f.foe.conditions.values() if c.condition_id.endswith("burden"))
    assert (held["speed_delta"], held["rule"]["attack_penalty"]) == (-15, -3)


def test_a_cut_tether_sends_away_what_was_called():
    """Catches: the called creature staying, or its caller sent away in its place."""
    for of, aimed in (("target", None), (None, ALLY)):
        f = Fight([LINE], cl=20, primary="Qi", allies=["tianxia.talent.fire.firebird_avatar"])
        while f.e.deciding_actor().entity_id != ALLY:
            use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("End ")), actor_id=f.e.deciding_actor().entity_id)
        use(f.e, "Firebird Avatar", actor_id=ALLY)
        bird = next(who for who in f.e.state.actors.values() if who.summon)
        assert bird.active
        run(f, aimed or bird.entity_id, {"type": "sever_calls", "applies_to": "target", "of": of})
        assert not bird.active and f.ally.active


def drop(f, who, deed):
    before = f.e.state.actors[who].current_hp
    deed()
    return before - f.e.state.actors[who].current_hp


def turn_of(f, who):
    while f.e.deciding_actor().entity_id != who:
        now = f.e.deciding_actor().entity_id
        use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.actor_id == now and c.display_name.startswith("End ")), actor_id=now)


def place(f, who, x, y):
    who.position = who.position.model_copy(update={"x": x, "y": y})


def diagram(*laws):
    f = Fight([part("heaven_and_earth_become_the_diagram")], cl=20, primary="Qi")
    for pool in f.me.resources:
        f.me.resources[pool] = f.me.resource_maximums.get(pool, 1)
    place(f, f.foe, 12, 6)
    ready(f.e)
    with picking(*laws):
        use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Heaven and Earth Become the Diagram")))
    return f


def test_an_inner_border_of_a_divided_area_counts_only_when_crossed():
    """Catches: a step inside one part, or into the area, taken for a crossing; or the crossing never answered."""
    f = diagram("Nine Palaces")
    turn_of(f, FOE)
    field = next(z for z in standing(f) if z.trigger_profile.get("parts"))
    from combat.joined_areas import part_at
    row = [(x, f.foe.position.y) for x in range(f.foe.position.x, -1, -1)]
    parts = {x: part_at(field, f.foe.position.model_copy(update={"x": x})) for x, _ in row}
    border = next(x for x, _ in row if parts[x] and parts.get(x - 1) and parts[x] != parts[x - 1])
    f.foe.movement_remaining_ft = 200
    for x, crossed in ((border, False), (border - 1, True)):
        seen = len(f.e.events)
        f.foe.position = f.foe.position.model_copy(update={"x": x + 1})
        script(f.e, [1] * 20)
        use(f.e, f"Move to {x},{f.foe.position.y}", actor_id=FOE)
        assert any(e.event_type == "CONDITION_APPLIED" and FOE in e.target_ids for e in f.e.events[seen:]) is crossed


def test_an_area_held_by_anchors_leans_on_its_maker_and_then_falls():
    """Catches: Concentration asked too early, the area standing on too few anchors, or falling with enough of them."""
    f = diagram("World Anchor")
    anchors = [o for o in f.e.state.objects.values()]
    assert len(anchors) == 9 and f.me.concentration is None
    left = 9
    for anchor in anchors[:7]:
        objects.deal(f.e, f.foe, anchor, [(999, "FORCE")], "test:blow")
        left -= 1
        assert (bool(standing(f)), f.me.concentration is not None) == (left >= 3, 3 <= left < 5), left


def test_a_buff_is_taken_to_the_chosen_ally():
    """Catches: the buff only ended, or landing on its taker."""
    f = Fight([LINE], cl=20, primary="Qi")
    run(f, FOE, {"type": "state", "name": "guarded", "label": "Guarded", "applies_to": "target", "duration": {"kind": "rounds", "amount": 10}, "rule": {"ac_bonus": 3}}, by=FOE)
    held = lambda who: any(c.condition_id.endswith("guarded") for c in f.e.state.actors[who].conditions.values())
    assert held(FOE)
    with picking("ally"):
        run(f, FOE, {"type": "end_effect", "applies_to": "target", "select": "beneficial", "count": "all", "on_success": "take", "to_ally_ft": 60})
    assert (held(FOE), held(ALLY), held(ME)) == (False, True, False)


def test_only_the_lowest_ability_saves_worse(monkeypatch):
    """Catches: Disadvantage on every save, or on none."""
    f = Fight([LINE], cl=20, primary="Qi")
    run(f, ME, {"type": "roll_modifier", "roll": "save", "consume": "until_expiry", "duration": "one_minute", "applies_to": "target", "mode": "DISADVANTAGE", "against": ["WEAKEST"]}, by=FOE)
    from combat import ability_checks
    monkeypatch.setattr(ability_checks, "ability_modifier", lambda actor, ability, **_: 4 if ability == "STR" else 0)
    for ability, failed in (("STR", False), ("DEX", True)):
        f.e._active_intent = f._intent(FOE, ME)
        script(f.e, [20, 1])
        force_save(f.e, ME, ability, dc=15, typed=True, condition="prone", forcer=FOE)
        assert any("prone" in c.condition_id for c in f.me.conditions.values()) is failed


def test_a_weapon_rule_changes_the_blow_and_not_other_harm():
    """Catches: weapon damage left whole, or a technique's damage halved with it."""
    burn = {"type": "damage", "applies_to": "target", "damage_types": ["fire"], "flat": 10}
    got = []
    for rule in ({}, {"weapon_damage_halved": True}):
        f = Fight([LINE], cl=20, primary="Qi")
        if rule:
            run(f, FOE, {"type": "ongoing", "condition": "blunted", "applies_to": "self", "duration": "one_minute", "rule": rule}, by=ME)
        got.append((drop(f, FOE, f.me_hits), drop(f, FOE, lambda: run(f, FOE, burn))))
    assert got[1] == (got[0][0] // 2, got[0][1])


def test_a_slowing_takes_the_greater_of_two_losses():
    """Catches: a slow creature only halved, or a fast one losing only the flat part."""
    from combat.speed_contributions import effective_speed
    for speed, left in ((60, 30), (20, 5)):
        f = Fight([LINE], cl=20, primary="Qi")
        f.foe.speed_ft = speed
        run(f, FOE, {"type": "speed", "applies_to": "target", "halved": True, "duration": "one_minute", "at_least": 15})
        assert effective_speed(f.e, f.foe) == left


def test_a_least_armor_class_is_a_floor():
    """Catches: the bonus alone for a lightly protected creature, or the floor lowering a well protected one."""
    for own, now in ((8, 13), (18, 20)):
        f = Fight([LINE], cl=20, primary="Qi")
        f.me.armor_class = own
        run(f, ME, {"type": "ac_bonus", "applies_to": "self", "flat": 2, "duration": "one_minute", "minimum_ac": "13"})
        assert f.me.armor_class + int(f.e._ac_modifier(f.me)) == now


def test_a_chosen_ally_stands_up():
    """Catches: the user raised in the ally's place."""
    f = Fight([LINE], cl=20, primary="Qi")
    for who in (f.me, f.ally):
        f.e._apply_condition(who, "condition:typed.prone", "test", FOE, expires_on="UNTIL_REMOVED")
    run(f, ALLY, {"type": "stand_up", "applies_to": "target"})
    assert [any("prone" in c.condition_id for c in who.conditions.values()) for who in (f.me, f.ally)] == [True, False]


def test_an_item_is_put_away_and_comes_back():
    """Catches: a stored weapon that still strikes, one that never returns to the hand, a computer player putting its own away, or an axe drawn as a saber."""
    from combat import carry
    from tests.equipment_sheet_support import AXE, _kit
    f = Fight([part("feature.hidden_treasury")], cl=20, primary="Qi", kit={"starting_kit": _kit(AXE)})
    swings = lambda: any("Fu" in c.display_name and c.target_ids == (FOE,) for c in f.e.legal_candidates())
    ready(f.e)
    assert swings()
    assert [bool(carry.handling(f.e, f.me, {"ways": ["stow"], "with": [word]})) for word in ("axe", "saber")] == [True, False]
    for button, armed in (("Store Item", False), ("Retrieve Item", True)):
        ready(f.e)
        with picking("Fu"):
            use(f.e, button)
        ready(f.e)
        assert swings() is armed


def test_an_area_lessened_deals_less_until_the_next_turn_ends():
    """Catches: damage behind a failed save left whole, or lessened for the rest of the fight."""
    from combat import area_safety
    f = array("reinforced_nodes_node")
    zone, action = standing(f)[0], next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    area_safety.weaken(typed_executor.Context(f.e, f.me, action, None, {"numbers": {"cl": 20}}, [], None, {}), zone)
    for turns, less in ((0, 20), (1, 20), (2, 0)):
        f.me.turns_started += turns and 1
        rows = [{"type": "save", "on_fail": [{"type": "damage", "flat": 30}]}]
        area_safety.weakened(f.e, zone, rows)
        assert rows[0]["on_fail"][0]["flat"] == 30 - less


def test_an_immunity_taken_away_is_one_kind_only():
    """Catches: the lost Immunity still held, or another one lost with it."""
    f = Fight([LINE], cl=20, primary="Qi")
    f.e.typed_passive_rows[FOE] = [{"block": "defense", "kind": "immunity", "damage_types": ["FIRE", "COLD"], "feature_id": "test:immune"}]
    run(f, FOE, {"type": "ongoing", "condition": "named", "applies_to": "target", "duration": "one_minute", "rule": {"immunity_lost": ["FIRE"]}})
    for kind, hurt in (("cold", False), ("fire", True)):
        assert bool(drop(f, FOE, lambda: run(f, FOE, {"type": "damage", "applies_to": "target", "damage_types": [kind], "flat": 10}))) is hurt
