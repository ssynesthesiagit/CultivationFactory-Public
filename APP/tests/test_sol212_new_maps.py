"""New shipped scenery uses the editor pipeline and real journaled fights."""

import pytest

from combat import object_rules
from combat.gate2_runtime_models import CandidateKind, Position
from combat.gate3_reducer import canonical_state_sha256
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from combat.typed_executor import _clear_line
from tests.test_builtin_arenas import _fight, ROOT
from tests.test_son198_object_catalog_engine import _install

IDS = ['builtin-willow-village-compound', 'builtin-emerald-canopy',
       'builtin-cloudwater-crossing', 'builtin-jade-sutra-hall']


def test_short_real_ai_fight_commit_cold_reload(tmp_path):
    map_id = IDS[0]
    combat, mid = _fight(tmp_path, 'battlefield:map.'+map_id, size=2, rounds=1)
    sealed = combat._load_session(mid).engine.battlefield_document
    table = TabletopService(combat,tmp_path)
    initial = table.state(mid)
    assert initial['map']['map_id'] == map_id
    # Table auto_step and CombatService.local_step commit via mechanical.execute_intent.
    assert table.auto_step(mid,initial['last_sequence'])['status'] == 'COMMITTED'
    for _ in range(180):
        if combat._load_session(mid).engine.state.terminal_result: break
        combat.local_step(mid)
    cold = CombatService(ROOT,tmp_path)._load_session(mid)
    assert cold.engine.state.terminal_result
    assert cold.engine.battlefield_document == sealed
    assert any(e.event_type == 'MOVEMENT_COMMITTED' for e in cold.engine.events)
    assert cold.mechanical.replay()['status'] == 'PASS'
    assert cold.mechanical.replay()['canonical_state_sha256'] == canonical_state_sha256(cold.engine.state)


@pytest.mark.parametrize('map_id', IDS)
def test_twelve_person_fight_has_all_twelve_legal_starts(tmp_path, map_id):
    combat,mid = _fight(tmp_path,'battlefield:map.'+map_id,size=6,rounds=1)
    engine = combat._load_session(mid).engine
    assert len(engine.state.actors) == 12
    positions = {(a.position.x,a.position.y) for a in engine.state.actors.values()}
    assert len(positions) == 12
    assert positions == {tuple(c) for side in combat.tabletop_maps.get(map_id)['starts'].values() for c in side}
    if map_id != IDS[0]: return  # one map is enough for the step and replay
    table=TabletopService(combat,tmp_path)
    state=table.state(mid)
    assert table.auto_step(mid,state['last_sequence'])['status'] == 'COMMITTED'
    assert CombatService(ROOT,tmp_path)._load_session(mid).mechanical.replay()['status']=='PASS'


def test_hall_wall_and_door_break_through_table_actions_and_reload(tmp_path):
    cell,origin,beyond = (14,6),(13,6),(15,6)
    # Real characters, existing map, ordinary weapon attack; no patched dice or state.
    for pid in ['left','right']: _install(tmp_path,pid)
    combat=CombatService(ROOT,tmp_path)
    doc=combat.tabletop_maps.get(IDS[0])
    target=next(o for o in doc['objects'] if (o['x'],o['y']) == cell)
    oid='object:map.'+str(target['id'])
    stats=object_rules.stats(target)
    assert (stats['hp'],stats['ac']) == (27,17)
    # Place the attacker next to the selected building section in an editor copy,
    # with that section nearly broken so the breach takes one hit.
    saved=combat.tabletop_maps.save({**doc,'map_id':'hall-break-test',
        'objects':[{**o,'hp':1} if o is target else o for o in doc['objects']],
        'starts':{'team1':[list(origin)],'team2':[[26,15]]}})
    left,right=FACTORY_ACTOR_PREFIX+'left',FACTORY_ACTOR_PREFIX+'right'
    mid=combat.create_factory_match(project_ids=['left'],opponent_actor_ids=[right],
        control_modes={left:'MANUAL',right:'MANUAL'},arena_id='battlefield:map.'+saved['map_id'],
        maximum_rounds=80,match_seed='SOL212-break-'+str(cell))['match_id']
    table=TabletopService(combat,tmp_path)
    engine=combat._load_session(mid).engine
    engine.legal_candidates()
    assert cell in engine.grid.blocked
    assert not engine.grid.line_of_sight(Position(x=origin[0],y=origin[1]),Position(x=beyond[0],y=beyond[1]))
    assert not _clear_line(engine,Position(x=origin[0],y=origin[1]),Position(x=beyond[0],y=beyond[1]))
    # Movement only: a directional cone/line aim may still name this square to choose its
    # direction (combat/targeting.py directional_area_aim); that is not entry into it.
    assert not any(c.kind==CandidateKind.MOVE and c.destination==Position(x=cell[0],y=cell[1]) for c in engine.legal_candidates())
    def act(cid):
        state=table.state(mid); menu=state['menu']
        result=table.act(mid,cid,menu['decision_id'],menu['state_version'],state['last_sequence'])
        assert result['status']=='COMMITTED'
    for _ in range(160):
        state=table.state(mid); menu=state['menu']
        engine=combat._load_session(mid).engine
        if engine.state.objects[oid].destroyed: break
        attacks=[c for c in engine.legal_candidates() if menu['actor_id']==left
                 and oid in (c.target_ids or ()) and 'Attack an object' in c.display_name and '+' not in c.display_name]
        act(attacks[0].candidate_id if attacks else menu['end_turn'])
    assert engine.state.objects[oid].destroyed
    assert any(e.event_type=='ATTACK_ROLLED' for e in engine.events)
    assert engine.state.objects[oid].current_hp == 0
    cold=CombatService(ROOT,tmp_path); loaded=cold._load_session(mid)
    loaded.engine.legal_candidates()
    assert loaded.engine.state.objects[oid].destroyed
    assert cell not in loaded.engine.grid.blocked
    assert loaded.engine.grid.line_of_sight(Position(x=origin[0],y=origin[1]),Position(x=beyond[0],y=beyond[1]))
    assert _clear_line(loaded.engine,Position(x=origin[0],y=origin[1]),Position(x=beyond[0],y=beyond[1]))
    # The adjacent section stays solid: a breach must not erase the whole hall.
    neighbor=(cell[0],cell[1]-1)
    assert neighbor in loaded.engine.grid.blocked
    cold_table=TabletopService(cold,tmp_path)
    for _ in range(3):
        state=cold_table.state(mid); menu=state['menu']
        loaded=cold._load_session(mid)
        if menu['actor_id']==left: break
        assert cold_table.act(mid,menu['end_turn'],menu['decision_id'],menu['state_version'],state['last_sequence'])['status']=='COMMITTED'
    move=next(c for c in loaded.engine.legal_candidates() if c.kind==CandidateKind.MOVE and c.destination==Position(x=cell[0],y=cell[1]))
    state=cold_table.state(mid);menu=state['menu']
    assert cold_table.act(mid,move.candidate_id,menu['decision_id'],menu['state_version'],state['last_sequence'])['status']=='COMMITTED'
    final=CombatService(ROOT,tmp_path)._load_session(mid)
    assert final.engine.state.actors[left].position==Position(x=cell[0],y=cell[1])
    assert final.mechanical.replay()['status']=='PASS'
