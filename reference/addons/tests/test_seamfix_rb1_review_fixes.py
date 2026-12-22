"""RB1 fix pins: one regression per finding in the Sol review (SEAMFIX-trad-fate-read-thread-1RB1R).

Finding 1 (blocking): the bdiff comparison must run on the repaired scripts. The behaviour run is the bdiff tool itself
(outside the repo); the in-repo regression is test_bdiff_resource_keys_exist_on_owner in test_seamfix_f9r_review_fixes.py,
which fails on the pre-repair `resource:resonance` scripts.
Finding 2 (optional): a native REACTION_RESOLVED outside a recorded intent must not consume a predicted branch.
Finding 3 (optional): the printed rider text and the uncoded protected-fate clause are documented in the module.
Finding 4 (optional): the new read-the-thread tests must not reference private paths or private coordination.
"""
import re
from pathlib import Path

import pytest

import json

from combat import typed_executor
from combat.ext import fate_reader
from combat.ext.fate_reader import BRANCH
from tests.test_a2_group_traditions_2 import cold, held, use
from tests.test_riders_c8 import bundle
from tests.test_seamfix_trad_fate_read_thread import ME, FOE, fact_document, record, setup_scene

APP = Path(__file__).resolve().parents[1]
REACTION_SOURCE = 'system:combat.opportunity_attack'
READ = 'tianxia.tradition.spirit.fate_reader.feature.read_the_thread'
FIXTURES = APP / 'tests/fixtures/bdiff_read_thread'


@pytest.mark.parametrize('script', ['script-1.json', 'script-2.json'])
def test_repaired_bdiff_scripts_name_owner_resource(script):
    """Finding 1: both repaired scripts set the owner's real resonance resource, so bdiff setup can run."""
    owner = {r['resource_id'] for r in bundle([READ])['actor_template']['resources']}
    spec = json.loads((FIXTURES / script).read_text(encoding='utf-8'))
    named = {key for tweak in spec['tweaks'] for key in tweak.get('resources', {})}
    assert 'resource:core.resonance' in named
    assert named <= owner, sorted(named - owner)


def test_reaction_outside_an_intent_leaves_the_branch_held(tmp_path):
    s, t, m = setup_scene(tmp_path)
    doc = fact_document(s, m)
    for answer in doc['answers'].values():
        answer['predictions'] = [{'actor_id': FOE, 'kind': 'REACTION', 'source_definition_id': REACTION_SOURCE,
            'target_ids': [ME], 'aware_actor_ids': [FOE], 'description': 'Make an opportunity attack against the reader'}]
    record(s, t, m, doc)
    use(s, t, m, 'Read the Thread', picks=('danger',))
    use(s, t, m, 'Mark the Branch: record a prediction', picks=(FOE, '0'))
    engine = cold(tmp_path, m)
    assert held(engine.state.actors[FOE], BRANCH)
    engine._active_intent = None
    fate_reader.thread_reaction_occurs(engine, 'REACTION_RESOLVED', {
        'actor_id': FOE, 'source_definition_id': REACTION_SOURCE, 'target_ids': (ME,), 'payload': {'option_ids': ()}})
    assert held(engine.state.actors[FOE], BRANCH), 'the prediction was consumed without a recorded intent'
    assert not typed_executor.bears_mark(engine.state.actors[FOE], ME, 'Resonance')


def test_printed_clause_and_rider_status_are_documented_in_the_module():
    text = (APP / 'combat/ext/fate_reader.py').read_text(encoding='utf-8')
    assert 'Protected fate can reveal a branch rather than a certainty' in text
    assert 'documentation only' in text
    assert '"riders": []' in text


PRIVATE_MARKERS = ('LocalSources', '/home/', 'UserData', 'corkboard', 'factory-pipeline', 'Projects/', 'oldreports')


def test_new_seamfix_tests_reference_no_private_paths_or_coordination():
    this = Path(__file__).resolve()
    files = [p for p in sorted((APP / 'tests').glob('test_seamfix_*.py')) if p.resolve() != this]
    files += sorted((APP / 'tests/fixtures/bdiff_read_thread').glob('*.json'))
    hits = []
    for path in files:
        text = path.read_text(encoding='utf-8')
        for marker in PRIVATE_MARKERS:
            if re.search(re.escape(marker), text):
                hits.append(f'{path.name}: {marker}')
    assert not hits, hits
