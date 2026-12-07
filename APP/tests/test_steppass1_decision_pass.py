"""STEPPASS1: one AI step shares one read-only decision pass.

Root cause pinned here: read_queries.candidate_pass was not re-entrant. A nested
pass on the same state (Gate4 legal_candidates inside action_legality.observe,
placement search inside annotate, the per-action queries of flight_decision's
_assess) threw the outer pass' caches away, and the AI context opened no pass at
all, so one step evaluated the same pure hooks on the same state many times.
A nested pass now joins an open pass on the same engine, state object, catalog
object, state_version and event_sequence; anything else still opens its own.

Step 1 (STEPPASS1F2) pins two more cold-menu costs on the same pass: the 65
candidate rules stop at the first refusal when no explanation query is active,
and supports_grips reads its per-actor answer from the catalog index instead
of scanning every owned action on every candidate check.
"""
from types import SimpleNamespace

from combat import read_queries
from combat.gate2_runtime_models import Position


def _engine(version=1):
    actor = SimpleNamespace(entity_id='actor:a', position=Position(x=1, y=1))
    return SimpleNamespace(state=SimpleNamespace(state_version=version, event_sequence=1,
                                                 current_actor_id='actor:a', pending_resolution=None,
                                                 actors={'actor:a': actor}),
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
    from combat import action_legality
    from combat.ext import ai_restraint
    from combat.gate4_controller import LocalDeterministicController
    from combat.gate5_service import CombatService
    from tests.h1_support import ROOT
    from tests.test_ai_flight_options import flyer_fight

    _, _, mid, _ = flyer_fight(tmp_path)
    combat = CombatService(ROOT, tmp_path)  # a cold service: nothing derived yet
    session = combat._load_session(mid)
    engine = session.engine

    # Observe through the seams the decision itself calls: the candidate
    # rules during enumeration (action_legality.vetoed) and the AI restraint
    # during the context filter (ext.ai_restraint.restraint). Both are looked
    # up per call, and monkeypatch restores them afterwards.
    seen = {'vetoed': [], 'restraint': []}
    real_vetoed, real_restraint = action_legality.vetoed, ai_restraint.restraint

    def counted_vetoed(e, *args):
        if e is engine:
            seen['vetoed'].append(read_queries.enumeration_cache(e))
        return real_vetoed(e, *args)

    def counted_restraint(e, *args):
        if e is engine:
            seen['restraint'].append(read_queries.enumeration_cache(e))
        return real_restraint(e, *args)

    monkeypatch.setattr(action_legality, 'vetoed', counted_vetoed)
    monkeypatch.setattr(ai_restraint, 'restraint', counted_restraint)
    before = engine.state.model_dump(mode='json')
    shared = combat.ai_decision_context(session, progress_guard=True)
    assert seen['vetoed'] and seen['restraint']
    enumeration = seen['vetoed'][0]
    assert enumeration is not None
    # The AI-only veto, asked while the context is built, reads the very pass
    # the legal enumeration filled (on main it ran with no pass at all).
    assert all(cache is enumeration for cache in seen['restraint'])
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


def test_build_decision_context_owns_or_joins_one_decision_pass():
    """Every context caller (Gate 5 and the ones outside it) now gets a pass."""
    from combat import gate4_context
    from combat.gate4_context import build_decision_context
    from combat.gate4_policy import PolicyLibrary
    from tests.h1_support import ME, ROOT, duel

    engine = duel([])
    policy, _ = PolicyLibrary(ROOT).for_actor(ME)
    inside = []
    real = gate4_context._decision_context

    def counted(*args, **kwargs):
        inside.append(read_queries.enumeration_cache(args[0]))
        return real(*args, **kwargs)

    gate4_context._decision_context = counted
    try:
        # A bare caller, exactly like gate4_cli/gate4_runner/ai_lookahead: the
        # context opens its own pass and closes it before returning.
        context = build_decision_context(engine, policy, for_ai=True)
        assert inside and inside[0] is not None
        assert read_queries.enumeration_cache(engine) is None
        assert context.legal_candidates
        # A caller that already owns the pass (a real Gate 5 step) joins it.
        inside.clear()
        with read_queries.candidate_pass(engine):
            outer = read_queries.enumeration_cache(engine)
            build_decision_context(engine, policy, for_ai=True)
            assert inside == [outer]
            assert read_queries.enumeration_cache(engine) is outer
        assert read_queries.enumeration_cache(engine) is None
    finally:
        gate4_context._decision_context = real


def test_knowledge_view_never_reuses_a_full_roster_answer():
    """One pass spans the AI projection and the live roster: keys are scoped."""
    from combat.candidate_knowledge import query
    from combat.read_queries import candidate_pass, invariant_query

    engine = _engine()
    calls = []

    def compute(label):
        def run():
            calls.append(label)
            return label
        return run

    with candidate_pass(engine):
        # The live roster (no observation view).
        assert invariant_query(engine, ('shared_fact',), compute('full')) == 'full'
        assert invariant_query(engine, ('shared_fact',), compute('full')) == 'full'
        assert calls == ['full']
        # The same state and catalog, asked inside a knowledge-only view: the
        # projected roster can differ, so the answer must not be borrowed.
        with query(engine, perceived_actor_ids=()):
            assert invariant_query(engine, ('shared_fact',), compute('observed')) == 'observed'
        assert calls == ['full', 'observed']
        # Back in the live view the original answer is still the right one.
        assert invariant_query(engine, ('shared_fact',), compute('full')) == 'full'
        assert calls == ['full', 'observed']
    # A decision pass' catalog facts are roster-independent by construction.
    from combat import catalog_queries
    with candidate_pass(engine):
        first = catalog_queries.catalog_fact(engine, 'probe', lambda catalog: object())
        with query(engine, perceived_actor_ids=()):
            assert catalog_queries.catalog_fact(engine, 'probe', lambda catalog: object()) is first


def test_catalog_facts_are_reused_outside_a_pass_and_see_in_place_edits():
    """The persistent catalog index: cheap to ask again, never stale.

    Re-asking revalidates the catalog and the parameters the fact was built from
    (a walk of identity plus one comparison) instead of rebuilding the fact, and
    an in-place parameter edit on the same action object still drops it.
    """
    from combat import catalog_queries
    from tests.h1_support import duel

    engine = duel([])
    action = next(iter(engine.action_catalog.values()))
    calls = []

    def readers(catalog):
        calls.append(1)
        return frozenset(key for key, row in catalog.items()
                         if 'steppass1_probe' in row.parameters)

    first = catalog_queries.catalog_fact(engine, 'steppass1_probe', readers, parameters=True)
    assert catalog_queries.catalog_fact(engine, 'steppass1_probe', readers, parameters=True) is first
    assert calls == [1]
    # Same action object, no new state revision: a contents-only edit still
    # rebuilds, because the fact keeps a private copy of the parameters it read.
    action.parameters['steppass1_probe'] = True
    try:
        changed = catalog_queries.catalog_fact(engine, 'steppass1_probe', readers, parameters=True)
        assert calls == [1, 1]
        assert changed != first and action.source_definition_id in changed
    finally:
        action.parameters.pop('steppass1_probe', None)


def test_vetoed_stops_at_the_first_denial_without_an_observer(monkeypatch):
    """Step 1: with no explanation query, later rules are never asked.

    On main every one of the 65 rules ran on every candidate even after the
    first refusal. Under observe() all rules still run, because a later rule
    can replace the recorded refusal reason at a higher stage.
    """
    from combat import action_legality

    calls = []

    def rule(name, reply):
        def run(*args):
            calls.append(name)
            return reply
        return run

    monkeypatch.setattr(action_legality, '_candidate_rules',
                        lambda: (rule('deny', False), rule('second', None), rule('third', False)))
    engine = _engine()
    assert action_legality.vetoed(engine, None, None, None) is True
    assert calls == ['deny']

    calls.clear()
    with action_legality.observe(engine):
        assert action_legality.vetoed(engine, None, None, None) is True
    assert calls == ['deny', 'second', 'third']

    calls.clear()
    monkeypatch.setattr(action_legality, '_candidate_rules',
                        lambda: (rule('first', None), rule('second', None)))
    assert action_legality.vetoed(engine, None, None, None) is False
    assert calls == ['first', 'second']


def test_supports_grips_reads_the_catalog_index():
    """Step 1: supports_grips is one indexed lookup, same answer as the scan.

    On main it scanned every owned action (~1,050) on each of ~9,356 checks
    in one cold menu. The answer is a constant per actor in the per-catalog
    index, kept honest by a parameter snapshot.
    """
    from combat.catalog_queries import owned_actions
    from combat.ext.hand_occupancy import supports_grips

    def action(owner, parameters):
        return SimpleNamespace(owner_id=owner, parameters=dict(parameters))

    plain = action('actor:free', {})
    engine = SimpleNamespace(state=SimpleNamespace(state_version=1, event_sequence=1),
                             action_catalog={'a:grip': action('actor:gripped', {'equipment_grip': True}),
                                             'a:model': action('actor:modelled', {'equipment_hands_model': 1}),
                                             'a:plain': plain})

    def old_scan(owner):
        return any(a.parameters.get("equipment_grip") or a.parameters.get("equipment_hands_model") == 1
                   for a in owned_actions(engine, owner))

    for owner in ('actor:gripped', 'actor:modelled', 'actor:free', 'actor:absent'):
        actor = SimpleNamespace(entity_id=owner)
        assert supports_grips(engine, actor) == old_scan(owner)
    # An in-place parameter edit (compile hooks do this) is still seen.
    plain.parameters['equipment_hands_model'] = 1
    assert supports_grips(engine, SimpleNamespace(entity_id='actor:free')) is True
