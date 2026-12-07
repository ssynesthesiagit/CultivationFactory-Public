"""STEPPASS1: one AI step shares one read-only decision pass.

Root cause pinned here: read_queries.candidate_pass was not re-entrant. A nested
pass on the same state (Gate4 legal_candidates inside action_legality.observe,
placement search inside annotate, the per-action queries of flight_decision's
_assess) threw the outer pass' caches away, and the AI context opened no pass at
all, so one step evaluated the same pure hooks on the same state many times.
A nested pass now joins an open pass on the same engine, state object, catalog
object, state_version and event_sequence; anything else still opens its own.
"""
from types import SimpleNamespace

from combat import read_queries


def _engine(version=1):
    return SimpleNamespace(state=SimpleNamespace(state_version=version, event_sequence=1),
                           action_catalog={})


def test_nested_pass_on_the_same_state_joins_the_outer_pass():
    engine = _engine()
    calls, reads = [], []

    def compute():
        calls.append(1)
        return object()

    def read_rules():
        reads.append(1)
        return 'rules'

    with read_queries.candidate_pass(engine):
        outer = read_queries.enumeration_cache(engine)
        first = read_queries.invariant_memo(engine, ('steppass1',), compute)
        # What Gate4 legal_candidates does inside action_legality.observe.
        with read_queries.candidate_pass(engine):
            assert read_queries.enumeration_cache(engine) is outer
            assert read_queries.invariant_memo(engine, ('steppass1',), compute) is first
            assert read_queries.file_snapshot(('steppass1', 'rules'), read_rules) == 'rules'
        # The nested pass' answers stay for the rest of the decision.
        assert read_queries.enumeration_cache(engine) is outer
        assert read_queries.file_snapshot(('steppass1', 'rules'), read_rules) == 'rules'
    assert calls == [1] and reads == [1]
    # Nothing outlives the outermost pass.
    assert read_queries.enumeration_cache(engine) is None


def test_nested_pass_never_joins_a_changed_or_different_state():
    engine = _engine()
    calls = []

    def compute():
        calls.append(1)
        return len(calls)

    with read_queries.candidate_pass(engine):
        outer = read_queries.enumeration_cache(engine)
        assert read_queries.invariant_memo(engine, ('steppass1',), compute) == 1
        engine.state.state_version += 1
        with read_queries.candidate_pass(engine):
            assert read_queries.enumeration_cache(engine) is not outer
            assert read_queries.invariant_memo(engine, ('steppass1',), compute) == 2
        assert read_queries.enumeration_cache(engine) is outer
    with read_queries.candidate_pass(engine):
        outer = read_queries.enumeration_cache(engine)
        # A replaced state object with the same numbers is a different state.
        engine.state = SimpleNamespace(state_version=engine.state.state_version, event_sequence=1)
        with read_queries.candidate_pass(engine):
            assert read_queries.enumeration_cache(engine) is not outer
    other = _engine()
    with read_queries.candidate_pass(engine):
        outer = read_queries.enumeration_cache(engine)
        # A query copy or projection is another engine: its own pass.
        with read_queries.candidate_pass(other):
            assert read_queries.enumeration_cache(other) is not None
            assert read_queries.enumeration_cache(engine) is None
        assert read_queries.enumeration_cache(engine) is outer
    with read_queries.sharing_off():
        with read_queries.candidate_pass(engine), read_queries.candidate_pass(engine):
            assert read_queries.enumeration_cache(engine) is None


def test_flight_assessment_runs_every_action_in_one_pass(monkeypatch):
    from combat import flight_decision, target_knowledge
    from tests.h1_support import ME, duel

    engine = duel([])
    view = flight_decision.query_copy(engine)
    own = view.state.actors[ME]
    attacks = flight_decision.attacks_of(view, own, own=True)
    assert attacks
    foes = tuple(a for a in view.state.actors.values() if a.entity_id != ME)
    enemy_attacks = {foe.entity_id: () for foe in foes}
    seen = []
    real = target_knowledge.can_see

    def counted(e, *args, **kwargs):
        if e is view:
            seen.append(read_queries.enumeration_cache(e))  # held, so ids cannot recycle
        return real(e, *args, **kwargs)

    monkeypatch.setattr(target_knowledge, 'can_see', counted)
    twice = (attacks[0], attacks[0])
    shared = flight_decision._assess(view, own, foes, twice, enemy_attacks, {})
    inside = [cache for cache in seen if cache is not None]
    # native_attack_candidates asks can_see inside its pass, once per action.
    assert len(inside) >= 2
    assert len({id(cache) for cache in inside}) == 1
    with read_queries.sharing_off():
        assert flight_decision._assess(view, own, foes, twice, enemy_attacks, {}) == shared


def test_ai_decision_shares_one_pass_from_enumeration_to_the_ai_veto(tmp_path, monkeypatch):
    from combat import ext
    from combat.gate4_controller import LocalDeterministicController
    from combat.gate5_service import CombatService
    from tests.h1_support import ROOT
    from tests.test_ai_flight_options import flyer_fight

    _, _, mid, _ = flyer_fight(tmp_path)
    combat = CombatService(ROOT, tmp_path)  # a cold service: nothing derived yet
    session = combat._load_session(mid)
    engine = session.engine
    seen = {'candidate_allowed': [], 'ai_candidate_allowed': []}

    def spy(point):
        def provider(e, actor, candidate, action):
            if e is engine:
                seen[point].append(read_queries.enumeration_cache(e))
            return None
        return provider

    ext.load_plug_ins()
    for point in seen:
        monkeypatch.setitem(ext._HOOKS, point, [*ext._HOOKS.get(point, ()), spy(point)])
    before = engine.state.model_dump(mode='json')
    shared = combat.ai_decision_context(session, progress_guard=True)
    assert seen['candidate_allowed'] and seen['ai_candidate_allowed']
    enumeration = seen['candidate_allowed'][0]
    assert enumeration is not None
    # The AI-only veto, asked while the context is built, reads the very pass
    # the legal enumeration filled (on main it ran with no pass at all).
    assert all(cache is enumeration for cache in seen['ai_candidate_allowed'])
    assert read_queries.enumeration_cache(engine) is None
    assert engine.state.model_dump(mode='json') == before

    # The same decision with every sharing layer off: same menu, same choice.
    cold_service = CombatService(ROOT, tmp_path)
    with read_queries.sharing_off():
        cold = cold_service.ai_decision_context(cold_service._load_session(mid), progress_guard=True)
    assert [c.model_dump(mode='json') for c in cold.legal_candidates] == [
        c.model_dump(mode='json') for c in shared.legal_candidates]
    controller = LocalDeterministicController()
    shared_choice = controller.choose_primary_action(shared)
    cold_choice = controller.choose_primary_action(cold)
    assert cold_choice.intent.candidate_id == shared_choice.intent.candidate_id
    assert cold_choice.intent.option_ids == shared_choice.intent.option_ids
