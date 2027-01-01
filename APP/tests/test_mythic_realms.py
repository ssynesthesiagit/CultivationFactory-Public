"""The realm gifts of Cultivation Levels 21 to 40 (combat/mythic.py): every Aspect has its six, and they work in a fight."""
from combat import mythic, typed_reactions
from combat.gate2_runtime_models import ActionIntent
from tests.foundation_fight import FOE, ME, Fight
from tests.h1_support import bundle, mechanics

ASPECT = "tianxia.aspect."


def _talents(aspect, count):
    rows = mythic.rules()["aspects"][aspect]
    own = [key for key in (rows.get("domain"), *rows["origin"].get("of", [])) if key]
    return own + [key for key, row in mechanics().items() if row.get("aspect_id") == ASPECT + aspect and row.get("kind") == "talent" and key not in own][:count - len(own)]


def _turn_of(engine, who):
    engine.state.current_slot_index = engine.state.initiative_order.index(who)
    engine.state.current_actor_id = who
    engine._system_start_turn()


def _lost(fight, act):
    before = fight.foe.current_hp
    act()
    return before - fight.foe.current_hp


def test_every_aspect_gives_its_six_gifts_at_level_40():
    for aspect in mythic.rules()["aspects"]:
        shown = [row["display_name"] for row in bundle(_talents(aspect, 8), cl=40)["realm_gifts"]]
        assert [name.rpartition(": ")[2] for name in shown[:6]] == list(mythic.GIFTS), aspect


def test_the_territory_spares_an_equal_and_one_walk_breaks_the_decree_once():
    fight = Fight(_talents("shadow", 8), cl=40)
    engine = fight.e
    assert not _lost(fight, lambda: _turn_of(engine, FOE))  # its turn starts in the Territory
    def walk():
        at = fight.foe.position
        step = next(c for c in engine.legal_candidates() if c.actor_id == FOE and c.destination and (c.destination.x, c.destination.y) == (at.x + 3, at.y))
        engine.execute_intent(ActionIntent(intent_id="walk", decision_id=step.decision_id, candidate_id=step.candidate_id, state_version=step.state_version,
                                           actor_id=FOE, target_ids=(), destination=step.destination))
    lost = _lost(fight, walk)
    assert 44 <= lost <= 440  # the Decree of level 40: 44d10, once for the fifteen feet


def test_the_territory_crushes_only_three_levels_below_and_leaves_others_the_domain():
    for foe_cl, least, most in ((38, 1, 24), (37, 25, 174)):  # the Domain's own 3d8, then 15d10 more
        fight = Fight(_talents("air", 8), cl=40, foe_cl=foe_cl, seed="b")
        assert least <= _lost(fight, lambda: _turn_of(fight.e, FOE)) <= most, foe_cl


def test_a_natural_five_makes_a_foe_of_the_jester_stumble():
    fight = Fight(_talents("jester", 8), cl=40)
    prone = []
    for natural in (6, 5):
        typed_reactions.after_d20(fight.e, fight.foe, "check", success=True, natural=natural, other=None)
        prone.append(any(row.condition_id == "condition:typed.prone" for row in fight.foe.conditions.values()))
    assert prone == [False, True]


def test_a_beast_steps_in_front_of_its_keeper_only_where_the_blow_can_reach_it():
    fight = Fight(_talents("beastmastery", 8), cl=40)
    beast = next(actor for actor in fight.e.state.actors.values() if actor.summon)
    Position = type(beast.position)
    fight.me.conditions, beast.conditions = {}, {}  # nobody rides it
    far = beast.position = Position(x=9, y=9)
    fight.me.position = Position(x=17, y=1)
    fight.foe_hits(1)
    assert beast.position == far  # nowhere beside its keeper does the foe's arm reach
    fight.me.position = Position(x=5, y=6)
    fight.foe_hits(1)
    assert fight.e._distance_actor_to_actor(beast, fight.foe) == 5


def test_dreams_requires_a_successful_wisdom_save_this_turn():
    for ability, dc, punished in [('WIS', 1, False), ('WIS', 50, True), ('DEX', 1, True)]:
        fight = Fight(_talents('dreams', 8), cl=31)
        fight.e._roll_save(fight.foe, ability, dc, 'test:save')
        loss = _lost(fight, lambda: typed_reactions.on_creature_event(fight.e, fight.foe, 'turn_end'))
        assert bool(loss) == punished


def test_death_cancels_recovery_before_hp_is_committed():
    fight = Fight(_talents('death', 8), cl=31)
    fight.foe.current_hp -= 100
    loss = _lost(fight, lambda: fight._give(FOE, {'type': 'healing', 'applies_to': 'target', 'flat': 30}))
    assert 34 <= loss <= 340
    receipt = next(e for e in fight.e.events if e.event_type == 'HEALING_APPLIED')
    assert receipt.payload['offered'] == 0


def test_harvest_strips_the_second_benefit_and_not_the_first():
    from combat.effect_endings import found

    fight = Fight(_talents('harvesting_gathering', 8), cl=31)
    for label, punished in [('First', False), ('Second', True)]:
        loss = _lost(fight, lambda: fight.e._apply_condition(
            fight.foe, 'condition:typed.timed_trait', label, FOE, expires_on='TURN_END',
            data={'label': label, 'rule': {'ac': 2}}))
        assert bool(loss) == punished
        assert len(found(fight.e, fight.foe, {'select': 'beneficial'})) == 1


def test_hunger_feeds_on_an_unrestrained_foes_elemental_damage_without_striking_it():
    fight = Fight(_talents('hunger', 8), cl=31)
    fight.me.current_hp -= 60
    before = fight.me.current_hp
    loss = _lost(fight, lambda: typed_reactions.on_event(fight.e, {
        'kind': 'damaged', 'actor': fight.foe, 'subject': fight.me, 'damage_type': 'fire', 'amount': 10}))
    assert not loss and fight.me.current_hp > before


def test_force_permits_five_feet_against_the_heading_and_stars_remembers_the_first_leg():
    for aspect, turn in [('force', (1, 0)), ('stars', (0, 1))]:
        fight = Fight(_talents(aspect, 8), cl=40)
        engine = fight.e
        _turn_of(engine, FOE)
        fight.foe.turn_flags["disengaged"] = True
        def walk(dx, dy):
            at = fight.foe.position
            step = next(c for c in engine.legal_candidates() if c.actor_id == FOE and c.destination
                        and (c.destination.x, c.destination.y, c.destination.z) == (at.x + dx, at.y + dy, at.z))
            engine.execute_intent(ActionIntent(intent_id=step.candidate_id, decision_id=step.decision_id,
                candidate_id=step.candidate_id, state_version=step.state_version, actor_id=FOE,
                target_ids=(), destination=step.destination))
        assert _lost(fight, lambda: walk(1, 0)) == 0
        assert _lost(fight, lambda: walk(*turn)) > 0


def test_the_formation_step_can_land_in_the_dao_body_without_a_territory():
    fight = Fight(_talents("formations", 8), cl=22)
    before = fight.me.position
    fight.me_uses("Array Step")
    assert 0 < fight.e.grid.distance_ft(before, fight.me.position) <= 30


def test_overlapping_territories_answer_each_hit_once_without_answering_each_other():
    from tests.h1_support import Gate4ControllerEngine, ROOT, finish_direct_setup

    owners = [f"actor:factory.fire{i}" for i in range(8)]
    targets = ["actor:factory.left", "actor:factory.right"]
    ids = owners + targets
    sheets = tuple(bundle(["FIRE_BASE_IGNITE"] if i in owners else [], actor_id=i, cl=31) for i in ids)
    engine = Gate4ControllerEngine(ROOT, match_seed="overlap", typed_bundles=sheets, roster_setup={
        "primary_actor_ids": ids, "team_by_actor": {i: "team:a" if i in owners else "team:b" for i in ids},
        "starting_positions": {i: {"x": 3 + j % 5, "y": 6 + j // 5} for j, i in enumerate(ids)}})
    for actor in engine.state.actors.values():
        actor.maximum_hp = actor.current_hp = 5000
    finish_direct_setup(engine)
    for target in targets:
        start = len(engine.events)
        engine._commit_damage(engine.state.actors[target], 1, "FIRE", "test:fire", owners[0], None, reaction_depth=0)
        hits = [e for e in engine.events[start:] if e.event_type == "DAMAGE_COMMITTED" and target in e.target_ids]
        assert [e.actor_id for e in hits[1:]] == owners
