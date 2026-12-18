"""Compare saved public stock AI fights under historical and current sources.

Creates saves with the historical interpreter, copies them separately, then
continues both with local deterministic AI. Full state/event/roll bytes are
compared. Scratch is discarded; no owner saves or retained UserData are used.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

if __package__:
    from .replay_assertions import assert_replay_equal
else:
    from replay_assertions import assert_replay_equal


def raw(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def worker(worktree, revision, scratch, arm):
    sys.path.insert(0, str(worktree / 'APP'))
    from tests.git_source_overlay import load_git_sources
    if revision != 'HEAD':
        load_git_sources(worktree, revision)
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    captures = {}
    for i in range(3):
        data = scratch / arm / str(i)
        if arm != 'saved':
            shutil.copytree(scratch / 'saved' / str(i), data)
        service = CombatService(worktree / 'APP', data)
        if arm == 'saved':
            catalog = service.catalog()
            modes = {p['runtime_entity_id']: 'LOCAL_AUTO' for p in catalog['projections'] if p.get('primary_combatant')}
            mid = service.create_match(encounter_id=catalog['encounters'][0]['stable_id'],
                match_seed=f'CW2r1-HISTORICAL-{i}', display_name='Public historical AI control',
                control_modes=modes, maximum_rounds=20)['match_id']
        else:
            mid = service.list_matches()[0]['match_id']
        def capture(session):
            return {'state': session.engine.state.model_dump(mode='json'),
                    'events': [e.model_dump(mode='json') for e in session.engine.events],
                    'rolls': [r.model_dump(mode='json') for r in session.engine.rolls]}
        session = service._load_session(mid)
        initial = hashlib.sha256(raw(capture(session))).hexdigest()
        steps = 0
        for _ in range(4 if arm == 'saved' else 12):
            if session.engine.state.terminal_result:
                break
            result = TabletopService(service, data).auto_step(mid, 0)
            assert result['status'] == 'COMMITTED', result
            service = CombatService(worktree / 'APP', data)
            session = service._load_session(mid)
            assert session.mechanical.replay()['status'] == 'PASS'
            steps += 1
        captures[f'CW2r1-HISTORICAL-{i}'] = {**capture(session), 'steps': steps, 'initial_sha256': initial}
    return {'captures': captures}


def compare(worktree, base, scratch):
    scratch.mkdir(parents=True, exist_ok=False)
    def run(revision, arm):
        result = subprocess.run([sys.executable, '-B', __file__, '--worker', str(worktree), revision, str(scratch), arm],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONHASHSEED': '0'}, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr[-5000:])
        return json.loads(result.stdout)
    try:
        run(base, 'saved')
        old, new = run(base, 'base'), run('HEAD', 'head')
        rows = []
        for name, before in old['captures'].items():
            after = new['captures'][name]; a, b = raw(before), raw(after)
            assert_replay_equal(a, b, name + ' unexpectedly changed')
            rows.append({'scenario': name, 'identical_bytes': True, 'sha256': hashlib.sha256(a).hexdigest(),
                         'bytes': len(a), 'steps': before['steps'], 'events': len(before['events']),
                         'rolls': len(before['rolls']), 'initial_sha256': before['initial_sha256']})
        return {'base': base, 'head': subprocess.check_output(['git', '-C', str(worktree), 'rev-parse', 'HEAD']).decode().strip(),
                'projection': 'Complete canonical JSON state/events/rolls; no fields excluded or rewritten.',
                'replay': 'PASS after every continuation at both revisions', 'unaffected': rows}
    finally:
        shutil.rmtree(scratch)


if __name__ == '__main__':
    if sys.argv[1] == '--worker':
        print(json.dumps(worker(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), sys.argv[5])))
    else:
        print(json.dumps(compare(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])), indent=2))
