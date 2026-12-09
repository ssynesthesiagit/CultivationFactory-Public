"""Native collision stops also cover changes during leave-reach reactions."""
import pytest
from combat import typed_executor
from combat.forced_movement_rules import force_limit_cells
from combat.gate2_runtime_models import Position
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService
from combat.history_feed import format_history_feed
from tests import test_forced_movement_reactions as pushes
from tests.h1_support import ROOT
from tests.test_hunt33_contact import contact_table, MOVER, BLOCKER


@pytest.mark.parametrize('blocker_at',[(4,3),(4,2),(3,3)])
@pytest.mark.parametrize('invisible',[False,True])
def test_reaction_time_obstruction_stops_before_payment_and_records_contact(
        monkeypatch,tmp_path,blocker_at,invisible):
    service,table,mid=contact_table(tmp_path,monkeypatch,'L9-REACTION-COLLISION',(3,2),(10,2),False)
    engine=service._load_session(mid).engine
    c=next(c for c in engine.legal_candidates() if c.kind=='MOVE' and c.destination==Position(x=4,y=3))
    before=engine.state.actors[MOVER].movement_remaining_ft
    original=Gate4ControllerEngine._resolve_leave_reach
    # Model an evented reaction displacement at the real leave-reach boundary.
    # No candidate/step/collision function is replaced by this fixture.
    def displace(e,mover,previous,nxt,intent,**kwargs):
        original(e,mover,previous,nxt,intent,**kwargs)
        if mover.entity_id!=MOVER:return
        blocker=e.state.actors[BLOCKER]
        if not invisible:e._remove_condition(blocker,'condition:typed.invisible','test:reveal')
        old=blocker.position;blocker.position=Position(x=blocker_at[0],y=blocker_at[1])
        e._append_event('MOVEMENT_COMMITTED','test:reaction-step',actor_id=BLOCKER,
            payload={'destination':blocker.position.model_dump(mode='json'),
                'path':[old.model_dump(mode='json'),blocker.position.model_dump(mode='json')],'cost_ft':0})
    monkeypatch.setattr(Gate4ControllerEngine,'_resolve_leave_reach',displace)
    assert table.act(mid,c.candidate_id,c.decision_id,c.state_version,table.state(mid)['last_sequence'])['status']=='COMMITTED'
    loaded=CombatService(ROOT,tmp_path)._load_session(mid);e=loaded.engine;a=e.state.actors[MOVER]
    assert a.position==Position(x=3,y=2) and a.movement_remaining_ft==before
    event=next(ev for ev in reversed(e.events) if ev.event_type=='MOVEMENT_COMMITTED' and ev.actor_id==MOVER)
    assert event.payload['interrupted'] and event.payload['cost_ft']==0
    assert event.payload['path']==[{'x':3,'y':2}]
    if invisible:
        assert a.turn_flags['unseen_contact_cells']==[{'x':blocker_at[0],'y':blocker_at[1]}]
        assert e.state.observations[a.team_id][BLOCKER]==e.state.actors[BLOCKER].position
    assert not any(row.kind=='MOVE' and row.canonical_path==c.canonical_path for row in e.legal_candidates())
    feed=format_history_feed([ev.model_dump(mode='json') for ev in e.events],
        [r.model_dump(mode='json') for r in e.rolls],pre_state=None,post_state=e.state.model_dump(mode='json'),
        actor_names={k:v.display_name for k,v in e.state.actors.items()},
        definition_names={k:v.display_name for k,v in e.action_catalog.items()})
    notices=[row['summary'] for row in feed if 'Movement stopped' in row['summary']]
    assert notices and all('Not automated' not in text and 'skipped' not in text for text in notices)
    assert loaded.verify()['status']==loaded.mechanical.replay()['status']=='PASS'


def test_contact_includes_full_diagonal_side_footprint_but_not_uncontacted_cells(tmp_path,monkeypatch):
    from combat.footprints import ActorFootprintDefinition
    from combat.target_knowledge import movement_contact
    service,_,mid=contact_table(tmp_path,monkeypatch,'L9-LARGE-CONTACT',(3,2),(5,2),False)
    e=service._load_session(mid).engine;a=e.state.actors[MOVER]
    e.actor_footprints[MOVER]=ActorFootprintDefinition.rectangle(2,2,
        footprint_id='footprint:test.large',source_definition_id='test:large')
    e.actor_footprints[BLOCKER]=ActorFootprintDefinition.rectangle(2,1,
        footprint_id='footprint:test.wide',source_definition_id='test:wide')
    assert not e.grid.step_legal(a.position,Position(x=4,y=3),
        occupied_cells=e._occupied_cells_except(MOVER),footprint=e._footprint(a))
    assert movement_contact(e,a,Position(x=4,y=3))
    assert a.turn_flags['unseen_contact_cells']==[{'x':5,'y':2}]


def test_contact_does_not_locate_a_shared_occupancy_partner(tmp_path,monkeypatch):
    from combat.footprints import ActorFootprintDefinition
    from combat.target_knowledge import movement_contact
    from tests.test_lock_choices import install
    service,_,mid=contact_table(tmp_path,monkeypatch,'L9-SHARED-CONTACT',(3,2),(4,2),False)
    e=service._load_session(mid).engine;a=e.state.actors[MOVER]
    e.actor_footprints[BLOCKER]=ActorFootprintDefinition.rectangle(2,2,
        footprint_id='footprint:test.mount',source_definition_id='test:mount')
    install(monkeypatch,'shared_occupancy',lambda *args:{'rider_id':MOVER,'mount_id':BLOCKER})
    assert not movement_contact(e,a,Position(x=4,y=2))
    assert not a.turn_flags.get('unseen_contact_cells')


# Forced-movement collision outcomes (FORCEDMOVE2), folded here as one table: each row runs a
# scenario through the real engine. typed_executor.block_forced_movement reads a forced-movement
# row's on_collision after its move stops early; combat/forced_movement_rules holds the pure math.
# The Bible prints what happens when a pushed creature hits something:
# - 02_aspects_of_the_dao/12_brute.md:21  Impact Collision: a creature slams into a wall, object, Barrier or creature.
# - 03_paths_and_subpaths/01_body_refining_subpaths.md:214 (Overwhelming Blow), :2591 (Drag the Heavens)
# - 03_paths_and_subpaths/01_body_refining_subpaths.md:1854 and 02_aspects_of_the_dao/01_air.md:196 (perpendicular)
# - 02_aspects_of_the_dao/28_force.md:21  Force Limit: the largest creature size a Force talent can move.
BODY = "03_paths_and_subpaths/01_body_refining_subpaths.md"
AIR = "02_aspects_of_the_dao/01_air.md"
FORCE = "02_aspects_of_the_dao/28_force.md"
AN, REACTOR, LEE = pushes.AN, pushes.REACTOR, pushes.LEE
COLLISION_DAMAGE = {
    "type": "damage", "applies_to": "target", "flat": 2, "damage_types": ["bludgeoning"], "duration": "instant",
    "evidence": "If the target collides with a solid surface, it takes Bludgeoning damage.",
}


def _bible_line(path, line):
    """The printed rule, read from the Bible file itself rather than copied into this test."""
    return (ROOT / "authority" / "bible" / path).read_text(encoding="utf-8").splitlines()[line - 1]


def _collision_engine():
    engine = pushes._engine([])
    engine.grid.qi_hazard.clear()  # Isolate collision from damaging terrain.
    return engine


def _collision_context(engine, effect, *, target, numbers=None):
    pusher = engine.state.actors[AN]
    action = next(engine.action_catalog[a] for a in pusher.action_ids)
    typed = {"numbers": {"pb": 4, "cl": 10, "save_dc": 15, **(numbers or {})}, "effects": [effect]}
    return typed_executor.Context(engine, pusher, action, None, typed, [target], target, {})


def _collision_push(engine, effect, target=REACTOR, numbers=None):
    typed_executor.block_forced_movement(
        _collision_context(engine, effect, target=engine.state.actors[target], numbers=numbers), effect)


def _has(actor, condition):
    return any(c.condition_id.endswith("." + condition) for c in actor.conditions.values())


def _wall_case():
    """Bible 12_brute.md:21: a creature slammed into a wall stops there and its collision resolves once."""
    engine = _collision_engine()
    engine.grid.blocked.add((7, 6))  # the pushed creature (5,6) can reach 6,6 and no further
    target = engine.state.actors[REACTOR]
    before = target.current_hp
    _collision_push(engine, {"type": "forced_movement", "applies_to": "target", "distance_ft": 10,
                             "direction": "away", "on_collision": [COLLISION_DAMAGE]})
    assert (target.position.x, target.position.y) == (6, 6)
    assert target.current_hp == before - 2  # exactly one collision, not one per asked square


def _creature_save_case():
    """Bible 01_body_refining_subpaths.md:214: the second creature makes a Dexterity saving throw; on a failure both
    take the damage, on a success only the original target does."""
    assert "the second creature makes a Dexterity saving throw" in _bible_line(BODY, 214)
    effect = {"type": "forced_movement", "applies_to": "target", "distance_ft": 10, "direction": "away",
              "on_collision": [
                  COLLISION_DAMAGE,
                  {"type": "save", "ability": "dex", "dc": "technique_save_dc", "applies_to": "collided_creature",
                   "on_fail": [{"type": "damage", "applies_to": "collided_creature", "flat": 3,
                                "damage_types": ["bludgeoning"], "duration": "instant"}],
                   "on_success": []}]}
    engine = _collision_engine()
    engine.state.actors[LEE].position = Position(x=7, y=6)  # in the pushed creature's way
    hit = engine.state.actors[LEE]
    before = hit.current_hp
    _collision_push(engine, effect, numbers={"save_dc": 60})  # no d20 beats it: the save fails
    assert hit.current_hp == before - 3
    engine = _collision_engine()
    engine.state.actors[LEE].position = Position(x=7, y=6)
    hit = engine.state.actors[LEE]
    before, pushed_before = hit.current_hp, engine.state.actors[REACTOR].current_hp
    _collision_push(engine, effect, numbers={"save_dc": 0})  # every d20 beats it: the save succeeds
    assert hit.current_hp == before  # a second creature avoids the damage on a successful save
    assert engine.state.actors[REACTOR].current_hp == pushed_before - 2  # the original target still took its share


def _no_obstacle_case():
    engine = _collision_engine()
    target = engine.state.actors[REACTOR]
    before = target.current_hp
    _collision_push(engine, {"type": "forced_movement", "applies_to": "target", "distance_ft": 10,
                             "direction": "away", "on_collision": [COLLISION_DAMAGE]})
    assert (target.position.x, target.position.y) == (7, 6)
    assert target.current_hp == before


def _both_row_case():
    """applies_to "both": the printed collision damage that both creatures take."""
    engine = _collision_engine()
    engine.state.actors[LEE].position = Position(x=7, y=6)
    pushed, hit = engine.state.actors[REACTOR], engine.state.actors[LEE]
    before = pushed.current_hp, hit.current_hp
    _collision_push(engine, {"type": "forced_movement", "applies_to": "target", "distance_ft": 10, "direction": "away",
                             "on_collision": [{"type": "damage", "applies_to": "both", "flat": 1,
                                               "damage_types": ["bludgeoning"], "duration": "instant"}]})
    assert (pushed.current_hp, hit.current_hp) == (before[0] - 1, before[1] - 1)


def _perpendicular_case():
    """Bible 01_body_refining_subpaths.md:1854 and 01_air.md:196: pushed perpendicular to the line."""
    assert "perpendicular to the line" in _bible_line(AIR, 196)
    for start, expected in (((6, 7), (6, 9)), ((6, 5), (6, 3))):
        engine = _collision_engine()
        target = engine.state.actors[REACTOR]
        engine.state.actors[AN].position = Position(x=2, y=6)
        target.position = Position(x=start[0], y=start[1])
        ctx = _collision_context(engine, {}, target=target)
        ctx.typed["_area_aim"] = (10, 6)  # the line runs east from its user at 2,6
        typed_executor._push(ctx, target, 10, pull=False, perpendicular=True)
        assert (target.position.x, target.position.y) == expected


def _force_limit_bands_case():
    """Bible 28_force.md:21 at each realm edge: Mortal 1-4 Large, Foundation 5-9 Huge, Core Formation 10-14
    Gargantuan, Nascent Soul 15+ any size. The bands come from one table (combat/realm_bands.py)."""
    for cl, limit in ((1, 2), (4, 2), (5, 3), (9, 3), (10, 4), (14, 4), (15, None), (20, None)):
        assert force_limit_cells(cl) == limit


def _capped_push_case():
    """Bible 28_force.md:21: Mortal Large, Foundation Huge, Core Formation Gargantuan, Nascent Soul any size."""
    assert "Force Limit" in _bible_line(FORCE, 21) and "Large" in _bible_line(FORCE, 21)
    for cl, moved in ((4, False), (10, True)):
        engine = _collision_engine()
        target = engine.state.actors[REACTOR]
        target.transformed_size_category = "Huge"  # three squares wide
        _collision_push(engine, {"type": "forced_movement", "applies_to": "target", "distance_ft": 5,
                                 "direction": "away", "force_limit": True}, numbers={"cl": cl})
        assert ((target.position.x, target.position.y) == (6, 6)) is moved


def _pull_to_caster_case():
    """A pull's own caster is not an obstruction (forced_movement_collision hook): the route stops in front of AN, so AN takes
    no collision damage and is not knocked Prone. REACTOR starts 3 squares off, and the 6-square pull runs into AN's square."""
    engine = _collision_engine()
    engine.state.actors[REACTOR].position = Position(x=8, y=6)
    before = engine.state.actors[AN].current_hp
    effect = {"type": "forced_movement", "direction": "toward", "applies_to": "target", "distance_ft": 30, "flat": 0,
              "on_collision": [{**COLLISION_DAMAGE, "applies_to": "collided_creature"},
                               {"type": "condition", "collision": "any", "applies_to": "collided_creature",
                                "condition": "prone", "evidence": "and fall Prone"},
                               {"type": "save", "ability": "dex", "dc": "technique_save_dc",
                                "applies_to": "collided_creature", "on_fail": [], "on_success": []}]}
    _collision_push(engine, effect, target=REACTOR)
    assert (engine.state.actors[REACTOR].position.x, engine.state.actors[REACTOR].position.y) == (5, 6)
    assert engine.state.actors[AN].current_hp == before and not _has(engine.state.actors[AN], "prone")
    # A save with no damage would still mean the caster counted as the collision: it rolled none.
    assert not [event for event in engine.events if event.event_type == "SAVE_ROLLED" and event.actor_id == AN]


COLLISION_CASES = [
    pytest.param(_wall_case, id="wall"),
    pytest.param(_creature_save_case, id="creature-save"),
    pytest.param(_no_obstacle_case, id="no-obstacle"),
    pytest.param(_both_row_case, id="both-row"),
    pytest.param(_perpendicular_case, id="perpendicular"),
    pytest.param(_force_limit_bands_case, id="force-limit-bands"),
    pytest.param(_capped_push_case, id="capped-push"),
    pytest.param(_pull_to_caster_case, id="pull-to-caster"),
]


@pytest.mark.parametrize("case", COLLISION_CASES)
def test_forced_movement_collision(case):
    case()

