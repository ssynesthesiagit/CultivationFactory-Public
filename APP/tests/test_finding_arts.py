"""A hidden opponent on the live fight grid, using the Factory actions and reactions."""
from app.api import create_app
from combat.table_advance import talent_status
from combat import senses, stealth, typed_executor
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.target_knowledge import can_see, located, personal_target
from creation.menus import jobs
from tests.h1_support import ALLY, FOE, ME, ROOT, bundle, finish_direct_setup, ready, script, use

ARTS = ["shield.ring_the_rim", "sound.clap_in_the_dark", "life.lend_a_heartbeat", "thread.pluck_the_line",
        "water.the_pool_counts_feet", "gravity.weigh_the_empty_sky", "warleader.borrow_the_scouts_eyes",
        "metal.a_bell_in_every_blade", "alchemy.flour_of_the_white_shell", "glass.silver_in_the_cut"]


def hide(e, a, name="hidden"):
    e._apply_condition(a, "condition:typed." + name, "test:conceal", a.entity_id, expires_on="UNTIL_REMOVED")


def fight(index):
    def kit(name):
        return {"starting_kit": {"items": [{"item_id": "tianxia.mortal." + name, "quantity": 1}]}}

    teams = {ME: "a", ALLY: "a", FOE: "b"}
    e = Gate4ControllerEngine(ROOT, match_seed="FIND", typed_bundles=(
        bundle("tianxia.talent." + ARTS[index], cl=15, kit=kit("armor.shield")),
        bundle([], actor_id=ALLY, cl=15), bundle([], actor_id=FOE, cl=15, kit=kit("weapon.jian"))),
        roster_setup={"primary_actor_ids": list(teams), "team_by_actor": teams,
                      "starting_positions": {ME: {"x": 3, "y": 6}, ALLY: {"x": 3, "y": 7}, FOE: {"x": 4, "y": 6}}})
    finish_direct_setup(e)
    e.state.current_slot_index = e.state.initiative_order.index(ME)
    me = ready(e)
    e._system_start_turn()
    ally, foe = e.state.actors[ALLY], e.state.actors[FOE]
    me.resources[senses.MARTIAL_FOCUS] = 1
    hide(e, foe)
    assert not located(e, me, foe)
    script(e, [2] * 80)
    return e, me, ally, foe


def aim(e, name, p):
    c = next(c for c in e.legal_candidates() if c.display_name.startswith(name + " at ") and c.destination == p)
    e.execute_intent(ActionIntent(intent_id="cast", decision_id=c.decision_id, candidate_id=c.candidate_id,
                                  state_version=c.state_version, actor_id=ME, destination=p, target_ids=c.target_ids))


def test_creation_and_training_offer_the_printed_arts(catalog_environment):
    menus = create_app(catalog_environment["settings"]).state.creation.rules().menus
    for art, level in zip(ARTS, [1, 1, 5, 1, 5, 10, 10, 15, 1, 5]):
        key = "tianxia.talent." + art
        row = menus.talents[key]
        assert key in menus.talents_of[row["aspect"]] and "find" in jobs(key)
        assert row["minimum"] == level and row["record"]["full_description"]
        assert talent_status(row["record"], {"cl": level, "aspects": {row["aspect"]}, "talents": set()})["legal"]


def test_shield_answers_a_miss_and_clap_gives_away_only_its_origin():
    e, me, ally, foe = fight(0)
    hide(e, foe, "invisible")
    e.state.current_actor_id = FOE
    foe.action_available = True
    use(e, "Unarmed Strike", ME, actor_id=FOE)
    assert can_see(e, me, foe) and not me.resources[senses.MARTIAL_FOCUS] and not me.reaction_available
    e, me, ally, foe = fight(1)
    hide(e, me, "invisible")
    use(e, "Clap in the Dark")
    assert can_see(e, me, foe)
    old = me.position
    me.position = old.model_copy(update={"x": 2})
    assert personal_target(e, foe, me).position == old
    e.end_turn()
    assert can_see(e, me, foe)  # the echo stays a minute


def test_heartbeat_lends_sight_and_exposes_the_lender_until_concentration_ends():
    e, me, ally, foe = fight(2)
    hide(e, me, "invisible")
    use(e, "Lend a Heartbeat", ALLY)
    assert can_see(e, ally, foe) and not can_see(e, me, foe)
    assert not senses.of(e, ally, seen=senses.cell_probe(foe.position)).get("blindsight")
    assert located(e, foe, me) and not can_see(e, foe, me)
    foe.creature_types = ("undead",)
    assert not can_see(e, ally, foe) and not located(e, foe, me)
    foe.creature_types = ()
    e._end_concentration(me, "test")
    assert not can_see(e, ally, foe) and not located(e, foe, me)


def test_crossing_consumes_the_line_and_remembers_only_that_step():
    e, me, ally, foe = fight(3)
    ally.position = me.position.model_copy(update={"x": 5})
    mark = typed_executor.mark_condition_id("Thread Line", ME)
    e._apply_condition(ally, mark, "test:line", ME, expires_on="UNTIL_REMOVED", data={"mark": "Thread Line"})
    at = foe.position
    hide(e, foe, "invisible")
    foe.position = at.model_copy(update={"y": 5})
    e.state.current_actor_id = FOE
    foe.movement_remaining_ft = 30
    c = next(c for c in e.legal_candidates() if c.kind == "MOVE" and c.destination == at)
    e.execute_intent(ActionIntent(intent_id="walk", decision_id=c.decision_id, candidate_id=c.candidate_id,
                                  state_version=c.state_version, actor_id=FOE, destination=at))
    assert not e._has_condition(ally, mark) and not can_see(e, me, foe)
    foe.position = at.model_copy(update={"y": 7})
    assert personal_target(e, me, foe).position == at and not located(e, me, foe)


def test_shared_ground_and_remote_airborne_locations_end_on_exit_or_landing():
    e, me, ally, foe = fight(4)
    aim(e, "The Pool Counts Feet", foe.position)
    assert located(e, me, foe) and located(e, ally, foe) and not can_see(e, ally, foe)
    ally.position = ally.position.model_copy(update={"z": 1})
    assert not located(e, ally, foe)
    foe.position = foe.position.model_copy(update={"x": 10})
    assert not located(e, me, foe)

    # A remote field can instead track only airborne enemies for its owner.
    e, me, ally, foe = fight(5)
    foe.fly_speed_ft = 30
    hide(e, foe, "invisible")
    foe.position = foe.position.model_copy(update={"x": 5, "z": 2})
    aim(e, "Weigh the Empty Sky", me.position.model_copy(update={"x": 10}))
    assert located(e, me, foe) and not can_see(e, me, foe) and not located(e, ally, foe)
    hp = foe.current_hp
    use(e, "Draw Down", FOE)
    assert foe.position.z == 0 and foe.current_hp == hp and not located(e, me, foe)


def test_scout_and_caller_speak_and_the_bearing_needs_live_sight():
    e, me, ally, foe = fight(6)
    hide(e, me)
    hide(e, ally)
    e._apply_condition(ally, senses.SENSE, "test:eyes", ALLY, expires_on="UNTIL_REMOVED",
                       data={"sense": "blindsight", "range_ft": 10})
    use(e, "Borrow the Scout's Eyes", ALLY)
    assert not stealth.hidden(me) and not stealth.hidden(ally)
    assert located(e, me, foe) and not can_see(e, me, foe)
    foe.position = foe.position.model_copy(update={"x": 9})
    assert not located(e, me, foe)


def test_ringing_blade_gives_both_positions_until_silenced():
    e, me, ally, foe = fight(7)
    hide(e, me, "invisible")
    use(e, "A Bell in Every Blade")
    assert located(e, me, foe) and located(e, ally, foe) and not can_see(e, me, foe)
    assert located(e, foe, me)
    hp = foe.current_hp
    use(e, "Silence a Ringing Item", FOE)
    assert foe.current_hp < hp and not located(e, ally, foe)


def test_powder_hits_friends_too_but_only_glass_damages_and_lights():
    from combat.lighting import LIGHT
    for i, name in [(8, "Flour of the White Shell"), (9, "Silver in the Cut")]:
        e, me, ally, foe = fight(i)
        hide(e, me, "invisible")
        hide(e, ally, "invisible")
        hide(e, foe, "invisible")
        hp = foe.current_hp
        aim(e, name, foe.position)
        assert can_see(e, me, foe) and can_see(e, ally, foe)
        assert can_see(e, foe, me) == (i == 8) and can_see(e, foe, ally) == (i == 8)
        assert e._has_condition(foe, LIGHT) == (i == 9)
        assert (foe.current_hp < hp) == (i == 9)


def test_seek_before_walking_then_strike_the_new_square():
    from combat.daoheart.controller import DaoheartController
    from combat.tactics import TacticsController
    from tests.test_sol175_search import context

    for player in (TacticsController(), DaoheartController()):
        e, me, _, foe = fight(1)
        hide(e, foe, "invisible")
        foe.position = foe.position.model_copy(update={"y": 5})
        before = context(e)
        assert before.search_move_candidate_id
        cast = player.choose_primary_action(before).intent
        assert next(c.display_name for c in before.legal_candidates if c.candidate_id == cast.candidate_id) == "Clap in the Dark"
        e.execute_intent(cast)
        after = context(e)
        assert personal_target(e, me, foe).position == foe.position
        strike = player.choose_primary_action(after).intent
        assert FOE in strike.target_ids
        e.execute_intent(strike)
        assert any(event.event_type == "ATTACK_ROLLED" and FOE in event.target_ids for event in e.events)


def test_no_search_when_a_living_enemy_is_already_located():
    from combat.daoheart.controller import DaoheartController
    from combat.tactics import TacticsController
    from tests.test_sol175_search import context

    e, me, _, foe = fight(1)
    e._apply_condition(me, senses.SENSE, "test:eyes", ME, expires_on="UNTIL_REMOVED",
                       data={"sense": "blindsight", "range_ft": 10})
    assert located(e, me, foe)
    ctx = context(e)
    art = next(c for c in ctx.legal_candidates if c.display_name == "Clap in the Dark")
    for player in (TacticsController(), DaoheartController()):
        scores = player.choose_primary_action(ctx).record.scored_alternatives
        assert next(s.total for s in scores if s.candidate_id == art.candidate_id) <= 0


def test_close_on_a_distant_report_before_spending_a_short_sense():
    from combat.daoheart.controller import DaoheartController
    from combat.target_knowledge import learn
    from tests.test_sol175_search import context

    e, me, _, foe = fight(1)
    hide(e, foe, "invisible")
    foe.position = foe.position.model_copy(update={"x": 11})
    learn(e, [me], foe)
    # Same report, different unseen moves. One would put the enemy in range already.
    walks = []
    for x in (8, 12):
        foe.position = foe.position.model_copy(update={"x": x})
        ctx = context(e)
        walk = DaoheartController().choose_primary_action(ctx).intent
        assert walk.candidate_id == ctx.search_move_candidate_id
        walks.append(walk.destination)
    assert walks[0] == walks[1]
    e.execute_intent(walk)
    ctx = context(e)
    cast = DaoheartController().choose_primary_action(ctx).intent
    assert next(c.display_name for c in ctx.legal_candidates if c.candidate_id == cast.candidate_id) == "Clap in the Dark"
    e.execute_intent(cast)
    assert me.action_available and located(e, me, foe)


def test_a_bonus_search_keeps_the_action_to_strike_after_walking():
    from combat.daoheart.controller import DaoheartController
    from combat.target_knowledge import learn
    from tests.test_sol175_search import context

    e, me, _, foe = fight(1)
    hide(e, foe, "invisible")
    learn(e, [me], foe)
    foe.position = foe.position.model_copy(update={"y": 5})
    me.movement_remaining_ft = 0
    player = DaoheartController()
    ctx = context(e)
    cast = player.choose_primary_action(ctx).intent
    assert next(c.display_name for c in ctx.legal_candidates if c.candidate_id == cast.candidate_id) == "Clap in the Dark"
    e.execute_intent(cast)
    assert FOE in player.choose_primary_action(context(e)).intent.target_ids


def test_hidden_focus_asks_whether_an_enemy_can_see_you_not_whether_you_took_the_hide_action():
    """It worked after a successful Hide only: nobody in the dark, invisible or out of sight could use it."""
    from tests.foundation_fight import Fight

    f = Fight(["tianxia.talent.the_hidden_eye.hidden_focus_120_ft"], focus=0)
    offered = lambda: "Hidden Focus" in {c.display_name for c in f.e.legal_candidates()}
    f.e.state.current_actor_id = ME
    ready(f.e)
    assert not offered()  # the foe beside you sees you
    for name in ("invisible", "hidden"):
        hide(f.e, f.me, name)
        assert offered()
        held = [key for key, row in f.me.conditions.items() if row.condition_id == "condition:typed." + name]
        f.me.conditions.pop(held[0])
        assert not offered()
    hide(f.e, f.foe, "unconscious")
    assert offered() and "Hide" in {c.display_name for c in f.e.legal_candidates()}
    f.foe.conditions.clear()
    hide(f.e, f.me, "invisible")
    f.me_uses("Hidden Focus", ME)
    assert f.me.resources[senses.MARTIAL_FOCUS] == 1
