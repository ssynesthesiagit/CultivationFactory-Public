"""Capture synthetic saved fights for the Qi Storage compatibility regression.

Run at the predecessor and revised commits with separate empty data directories:
    PYTHONPATH=. python tests/hunt48_capture.py /var/tmp/task/before
    PYTHONPATH=. python tests/hunt48_capture.py /var/tmp/task/after
Then use SOL33_PRECHANGE_SAVES=/var/tmp/task/before with the lane pytest file.
Canonical state/event/roll hashes in before.json also allow bounded AI comparisons.
No live saves, owner characters, browser, or running service are accessed.
"""
import argparse
import json
from pathlib import Path
from combat.canonical import canonical_sha256
from combat.gate5_service import CombatService
from tests.test_hunt48_qi_storage_talisman import _fight, _take
from tests.test_architecture_guards import test_ai_saved_state_is_canonical_after_commit_and_reload

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('directory', type=Path)
root = parser.parse_args().directory
if root.exists() and any(root.iterdir()):
    parser.error('Use an empty task-owned capture directory.')
root.mkdir(parents=True, exist_ok=True)
manifest = {}
for name, legacy in [('prechange-recorded', False), ('prechange-legacy', True)]:
    folder = root / name
    combat, table, mid = _fight(folder, qi_initial=0, legacy=legacy)
    assert _take(combat, table, mid, 'Qi Storage Talisman')['status'] == 'COMMITTED'
    session = combat._load_session(mid)
    assert session.verify()['status'] == 'PASS'
    assert session.mechanical.replay()['status'] == 'PASS'
    manifest[name] = {'match_id': mid, 'state': canonical_sha256(session.engine.state.model_dump(mode='json')),
                      'events': canonical_sha256([e.model_dump(mode='json') for e in session.engine.events])}
for seed in ['Q1-SAVED-1', 'Q1-SAVED-2', 'Q1-SAVED-3']:
    folder = root / seed
    test_ai_saved_state_is_canonical_after_commit_and_reload(folder, seed)
    combat = CombatService(Path(__file__).resolve().parents[1], folder)
    mid = json.loads(next((folder / 'Combat' / 'Matches').glob('*/MatchLock.json')).read_text())['match_id']
    session = combat._load_session(mid)
    assert session.verify()['status'] == 'PASS'
    assert session.mechanical.replay()['status'] == 'PASS'
    manifest[seed] = {'match_id': mid, 'state': canonical_sha256(session.engine.state.model_dump(mode='json')),
                      'events': canonical_sha256([e.model_dump(mode='json') for e in session.engine.events]),
                      'rolls': canonical_sha256([r.model_dump(mode='json') for r in session.engine.rolls])}
(root / 'before.json').write_text(json.dumps(manifest, indent=2))
print(json.dumps(manifest, indent=2))
