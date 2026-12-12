"""Batch explanations preserve exact refusals and one Table query after reload."""
import copy

from combat import action_legality
from combat.gate2_runtime_models import ActionDefinition, EconomyKind
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.h1_support import duel, ME, ROOT
from tests.iron_fist_support import answering_iron_fist
from tests.menu_identity import action_group
from tests.test_factory_live_match import _install

SOURCE = 'test:availability'
QI = 'resource:core.qi'


def fixture(*, parameters=None, costs=(), target='SELF', economy=EconomyKind.ACTION):
    engine = duel([])
    action = ActionDefinition(source_definition_id=SOURCE, display_name='Test action', owner_id=ME,
        economy=economy, resolution_kind='TYPED', target_kind=target, range_ft=5,
        costs=costs, parameters=parameters or {})
    engine.action_catalog[SOURCE] = action
    engine.state.actors[ME].action_ids += (SOURCE,)
    return engine, engine.state.actors[ME]


def table_match(tmp_path):
    for side in ("left", "right"):
        _install(tmp_path, side)
    combat = CombatService(ROOT, tmp_path)
    combat.tabletop_maps.save({"display_name": "Lock2 yard", "width_squares": 12, "height_squares": 8,
        "walls": [], "starts": {"team1": [[3, 4]], "team2": [[4, 4]]}})
    modes = {FACTORY_ACTOR_PREFIX + side: "MANUAL" for side in ("left", "right")}
    view = combat.create_factory_match(project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"],
        control_modes=modes, arena_id="battlefield:map.lock2-yard", match_seed="LOCK2-TABLE-READY")
    return combat, TabletopService(combat, tmp_path), view["match_id"]


def act(table, mid, source):
    state = table.state(mid)
    menu = state["menu"]
    group = action_group(menu, source)
    cid = group["options"][0]["candidate_id"]
    return answering_iron_fist(lambda answers: table.act(mid, cid, menu["decision_id"], menu["state_version"],
                                                         state["last_sequence"], answers))()


def test_batch_matches_independent_queries_and_refreshes_after_resource_change():
    engine, actor = fixture(costs=((QI, 2),))
    actor.resources[QI] = 1
    original = engine.action_catalog[SOURCE]
    for source, parameters in [('test:restricted', {'requires_condition': 'condition:test.absent'}),
                               ('test:free', {})]:
        engine.action_catalog[source] = original.model_copy(update={
            'source_definition_id': source, 'costs': (), 'parameters': parameters})
        actor.action_ids += (source,)
    sources = (SOURCE, 'test:restricted', 'test:free', 'test:missing')
    before = copy.deepcopy(engine.__dict__)
    answers = engine.action_availabilities(actor.entity_id, sources)
    assert answers == {source: engine.action_availability(actor.entity_id, source) for source in sources}
    assert answers[SOURCE]['code'] == 'COST'
    assert answers['test:restricted']['code'] == 'REQUIRES_CONDITION'
    assert answers['test:free'] == {'available': True, 'reason': None}
    assert answers['test:missing']['code'] == 'NOT_OWNED'
    assert engine.state == before['state'] and engine.events == before['events'] and engine.rolls == before['rolls']
    assert engine.roller.counter == before['roller'].counter
    for key in before:
        if 'cache' in key or key == '_augment_families':
            assert engine.__dict__[key] == before[key]
    actor.resources[QI] = 2
    assert engine.action_availabilities(actor.entity_id, sources)[SOURCE]['available']


def test_table_reloaded_explanations_build_candidates_once(tmp_path, monkeypatch):
    _, table, mid = table_match(tmp_path)
    assert act(table, mid, 'system:combat.hold_position')['status'] == 'COMMITTED'
    fresh = CombatService(ROOT, tmp_path)
    engine = fresh._load_session(mid).engine
    before = engine.state.model_dump(mode='json'), list(engine.events), list(engine.rolls), engine.roller.counter
    builds = 0
    original = Gate4ControllerEngine.legal_candidates

    def counted(self, *args, **kwargs):
        nonlocal builds
        builds += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Gate4ControllerEngine, 'legal_candidates', counted)
    state = TabletopService(fresh, tmp_path).state(mid)
    assert len(state['unavailable_reasons']) >= 2
    assert builds == 1
    assert (engine.state.model_dump(mode='json'), engine.events, engine.rolls, engine.roller.counter) == before
    assert fresh._load_session(mid).verify()['status'] == 'PASS'


def test_empty_batch_does_not_inspect_or_copy_an_engine():
    assert action_legality.query_many(object(), 'actor:unused', ()) == {}


def test_observed_refusals_are_reused_only_for_the_exact_candidate_state(monkeypatch):
    """Diagnostics share the checked pass but cannot outlive a state/catalogue edit."""
    engine, actor = fixture(costs=((QI, 2),))
    actor.resources[QI] = 1
    with action_legality.observe(engine) as observations:
        candidates = engine.legal_candidates()
    action_legality.remember(engine, candidates, observations)
    generate = type(engine).legal_candidates
    calls = []

    def counted(self):
        calls.append(True)
        return generate(self)

    monkeypatch.setattr(type(engine), 'legal_candidates', counted)
    before = copy.deepcopy(engine.state)
    answer = engine.action_availability(actor.entity_id, SOURCE)
    assert answer['code'] == 'COST' and calls == []
    answer['reason'] = 'caller mutation'
    assert engine.action_availability(actor.entity_id, SOURCE)['reason'] != 'caller mutation'
    assert engine.state == before

    actor.resources[QI] = 2
    assert engine.action_availability(actor.entity_id, SOURCE)['available']
    assert len(calls) == 1
    with action_legality.observe(engine) as observations:
        candidates = engine.legal_candidates()
    action_legality.remember(engine, candidates, observations)
    engine.action_catalog[SOURCE] = engine.action_catalog[SOURCE].model_copy(update={'costs': ((QI, 3),)})
    assert engine.action_availability(actor.entity_id, SOURCE)['code'] == 'COST'
    assert len(calls) == 3
