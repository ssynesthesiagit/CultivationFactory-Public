"""Heavenly Body F3 review fixes: no duplicate activation/admission scaffolding in
the Heavenly Body plug-in, and Heaven-Rejecting Marrow's timing prompt respects a
fixed save outcome.
"""
import inspect
from types import SimpleNamespace

from combat import activation_settlement, feature_access
from combat.ext import heavenly_rejection as hr
from combat.ext.foundation_combat import feature
from tests.path_key_support import path_key

MARROW = feature('integrity', 'heaven_rejecting_marrow')


def test_heavenly_body_borrows_the_shared_activation_provenance():
    """One home for provenance: the plug-in asks combat.activation_settlement.profile.

    Native provenance and settlement live in that shared module (see the seam note
    in combat/ext/__init__.py). Heavenly Body's source observer only queries it, so
    this plug-in must not grow a second origin schema whose categories could drift.
    """
    from combat.ext import heavenly_body_source

    assert callable(activation_settlement.profile)
    for name in ('profile', 'receipt', 'settle', 'source_kind'):
        assert not hasattr(heavenly_body_source, name)
    assert 'from ..activation_settlement import profile' in inspect.getsource(heavenly_body_source)


def test_feature_access_has_no_unwired_admission_path(monkeypatch):
    from combat.factory_compiler import compile_character

    # A synthetic two-path policy with the same shape as a Foundation's. The real Heavenly Body
    # record is private, so this public test checks the one admission path without it.
    SOURCE = 'fixture.two_path_feature'
    POLICY = {'display_name': 'Two-Path Fixture',
              'paths': ['tianxia.path.body_refining', 'tianxia.path.qi_cultivation'],
              'minimum_cl': 5, 'classification': 'Foundation', 'source_kinds': ['foundation_installation']}
    real_policy = feature_access.policy
    monkeypatch.setattr(feature_access, 'policy', lambda fid: POLICY if fid == SOURCE else real_policy(fid))

    calls = []
    admit = feature_access.admit

    def observe(ids, sheet, diagnostics):
        admitted = admit(ids, sheet, diagnostics)
        calls.append((list(ids), list(admitted)))
        return admitted

    monkeypatch.setattr(feature_access, 'admit', observe)
    unknown = 'fixture.unregistered_feature'
    document = {
        'identity': {'cultivation_level': 1, 'path_ids': ['tianxia.path.body_refining'], 'key_ability': path_key('tianxia.path.body_refining')},
        'ability_scores_and_statistics': {
            'abilities': [{'ability': a, 'score': 10, 'modifier': 0}
                          for a in ('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA')],
            'primary_resource': {'name': 'Stamina', 'maximum': 10},
            'armor_class': {'base_value': 10}, 'hit_points': {'maximum': 10},
            'speed': {'walking_ft': 30},
        },
        'path_and_subpath': {'path_feature_record_ids': [SOURCE, unknown]},
        'feature_access': {SOURCE: {'kind': 'foundation_installation',
                                    'reference': 'fixture', 'classification': 'Foundation',
                                    'authority': 'GM'}},
    }
    bundle = compile_character(document, actor_id='actor:fixture')
    assert len(calls) == 1
    assert SOURCE in calls[0][0] and SOURCE not in calls[0][1]
    assert unknown in calls[0][0] and unknown in calls[0][1]
    assert any('Feature unavailable: This feature requires CL 5.' in note
               for note in bundle['diagnostics']['notes'])
    assert callable(feature_access.acquire)

    # Admission uses effective CL on an owned eligible path, not an unowned one.
    document['identity'].update(cultivation_level=5, effective_path_cls={
        'tianxia.path.body_refining': 4, 'tianxia.path.qi_cultivation': 5})
    calls.clear()
    bundle = compile_character(document, actor_id='actor:fixture')
    assert len(calls) == 1 and SOURCE not in calls[0][1]
    assert any('Unavailable under the current effective Path CL.' in note
               for note in bundle['diagnostics']['notes'])

    document['identity']['path_ids'].append('tianxia.path.qi_cultivation')
    calls.clear()
    compile_character(document, actor_id='actor:fixture')
    assert len(calls) == 1 and SOURCE in calls[0][1]
    assert unknown in calls[0][1]


def run_rejection(monkeypatch, declared):
    asked = {}

    def ask(engine, intent, checkpoint, target, kind, options, **kw):
        asked.update(options=list(options), prompt=kw['prompt'], automatic=kw['automatic'])
        return []

    monkeypatch.setattr(hr, 'row_of', lambda engine, aid, block, key: {'pb': 2, 'x': 1})
    monkeypatch.setattr(hr, 'available', lambda *a: True)
    monkeypatch.setattr(hr, 'payable', lambda *a, **k: True)
    monkeypatch.setattr(hr, 'declared_outcome', lambda engine, target, roll: declared)
    monkeypatch.setattr(hr, 'held', lambda target, key: SimpleNamespace(data={'feature': MARROW}))
    monkeypatch.setattr(hr, 'vessel_ready', lambda engine, target: False)
    monkeypatch.setattr(hr, 'roll_names', lambda named: set())
    monkeypatch.setattr(hr, 'checkpoint_id', lambda *a: 'checkpoint')
    monkeypatch.setattr(hr, 'ask', ask)
    monkeypatch.setattr('combat.ext.heavenly_body_source.bodily_source', lambda *a: False)
    engine = SimpleNamespace(state=SimpleNamespace(actors={}), action_catalog={})
    roll = SimpleNamespace(roll_id='r1', total=5, natural_result=None)
    target = SimpleNamespace(entity_id='owner', display_name='Owner')
    result = hr.rejection(engine, target, 'CON', 14, roll, 'save:test', 'before_outcome', {})
    assert result is None
    return asked


def test_fixed_success_offers_no_marrow_wait_and_no_failure_claim(monkeypatch):
    asked = run_rejection(monkeypatch, 'success')
    assert asked['options'] == ['use']
    assert asked['automatic'] is False
    assert 'already fixed as a success' in asked['prompt']
    assert 'declared a failure' not in asked['prompt']
    assert 'may wait' not in asked['prompt']


def test_declared_failure_keeps_marrow_wait_before_consequences(monkeypatch):
    asked = run_rejection(monkeypatch, 'failure')
    assert asked['options'][0] == 'wait'
    assert asked['automatic'] is True
    assert 'may wait for Heaven-Rejecting Marrow' in asked['prompt']


def test_unforced_roll_keeps_marrow_wait(monkeypatch):
    asked = run_rejection(monkeypatch, None)
    assert asked['options'][0] == 'wait'
    assert 'may wait for Heaven-Rejecting Marrow' in asked['prompt']
