"""Offline cross-revision evidence; never starts browsers, servers or models.

Compare the retained Q1 Dark/Fencing scenarios and three saved native AI fights.
The subprocess-only Git loader reads historical source/data without copying a
checkout or modifying engine classes. All disposable data lives under scratch.
Run with the owner's Python: this_file.py WORKTREE BASE NEW_SCRATCH.
"""
import builtins
import hashlib
import importlib.abc
import importlib.machinery
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

if __package__:
    from .replay_assertions import assert_replay_equal
else:
    from replay_assertions import assert_replay_equal


def raw(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def historical_source(worktree, revision):
    """Overlay only changed tracked files, in this evidence subprocess."""
    def git(*args):
        return subprocess.check_output(['git', '-C', str(worktree), *args])
    tree = set(git('ls-tree', '-r', '--name-only', revision, 'APP').decode().splitlines())
    changed = set(git('diff', '--name-only', revision, 'HEAD', '--', 'APP').decode().splitlines())
    blobs = {p: git('show', revision + ':' + p) for p in changed if p in tree}
    def relative(path):
        try:
            return str(Path(path).resolve().relative_to(worktree))
        except (ValueError, TypeError):
            return None
    original_open = builtins.open
    def baseline_open(file, mode='r', *args, **kwargs):
        rel = relative(file)
        if rel in blobs and not any(c in mode for c in 'wax+'):
            # CPython passes the literal 'locale' as the default-encoding sentinel (3.12+); BytesIO.decode rejects it.
            encoding = kwargs.get('encoding')
            encoding = 'utf-8' if encoding in (None, 'locale') else encoding
            return io.BytesIO(blobs[rel]) if 'b' in mode else io.StringIO(blobs[rel].decode(encoding))
        return original_open(file, mode, *args, **kwargs)
    builtins.open = baseline_open
    Path.open = lambda self, mode='r', *args, **kwargs: baseline_open(self, mode, *args, **kwargs)
    class GitSource(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            spec = importlib.machinery.PathFinder.find_spec(fullname, path)
            rel = relative(spec.origin) if spec and spec.origin else None
            if rel not in blobs or not rel.endswith('.py'):
                return None
            class Loader(importlib.machinery.SourceFileLoader):
                def get_code(self, fullname):
                    return compile(blobs[rel], spec.origin, 'exec')
            spec.loader = Loader(fullname, spec.origin)
            return spec
    sys.meta_path.insert(0, GitSource())
    return {p: hashlib.sha256(b).hexdigest() for p, b in blobs.items()}


def worker(worktree, revision, scratch, arm):
    root = worktree / 'APP'
    sys.path.insert(0, str(root))
    source = historical_source(worktree, revision) if revision != 'HEAD' else {}
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    from tests.test_auto_docket import _sheet, DARK

    def step(data, mid):
        service = CombatService(root, data)
        response = TabletopService(service, data).auto_step(mid, 0)
        assert response['status'] == 'COMMITTED', response['status']
        session = CombatService(root, data)._load_session(mid)
        assert session.mechanical.replay()['status'] == 'PASS'
        return session

    def capture(session):
        engine = session.engine
        return {'state': engine.state.model_dump(mode='json'),
                'events': [e.model_dump(mode='json') for e in engine.events],
                'rolls': [r.model_dump(mode='json') for r in engine.rolls]}

    if arm == 'create':
        for index in range(3):
            data = scratch / 'saved' / str(index)
            service = CombatService(root, data)
            catalog = service.catalog()
            modes = {p['runtime_entity_id']: 'LOCAL_AUTO' for p in catalog['projections'] if p.get('primary_combatant')}
            mid = service.create_match(encounter_id=catalog['encounters'][0]['stable_id'],
                display_name='Hunt29 saved AI control', match_seed=f'FIX29-SAVED-{index}',
                control_modes=modes, maximum_rounds=20)['match_id']
            for _ in range(4):
                session = step(data, mid)
            session.mechanical.explicit_snapshot()
        return {'historical_blobs': source}

    captures = {}
    for index in range(3):
        data = scratch / arm / 'native' / str(index)
        shutil.copytree(scratch / 'saved' / str(index), data)
        service = CombatService(root, data)
        mid = service.list_matches()[0]['match_id']
        session = service._load_session(mid)
        initial = hashlib.sha256(raw(capture(session))).hexdigest()
        steps = 0
        for _ in range(12):
            if session.engine.state.terminal_result is not None:
                break
            session = step(data, mid)
            steps += 1
        captures[f'FIX29-SAVED-{index}'] = {**capture(session), 'steps': steps, 'initial_sha256': initial}

    # Exact seeds and talent inputs from the retained R9i Q1 comparison.
    for seed in ('Q1-SAVED-1', 'Q1-SAVED-2', 'Q1-SAVED-3'):
        data = scratch / arm / seed
        talents = DARK if seed.endswith('1') else ['TAL_FENCING_FEINT', 'TAL_FENCING_EXPERT_FEINT', 'tianxia.talent.the_piercing_needle.exploit_talents_apply_1_exploit_per_fatal_thrust#face_strike']
        aspects = ['tianxia.aspect.dark'] if seed.endswith('1') else ['tianxia.aspect.fencing']
        for project in ('left', 'right'):
            folder = data / 'portable_characters' / project
            folder.mkdir(parents=True)
            with zipfile.ZipFile(folder / 'current.zip', 'w') as archive:
                archive.writestr('Tianxia_Owner_Character_Sheet_v1.json', json.dumps(_sheet(talents, aspects)))
        service = CombatService(root, data)
        mid = service.create_factory_match(project_ids=['left'], opponent_actor_ids=['actor:factory.right'],
            match_seed=seed, maximum_rounds=3)['match_id']
        for count in range(120):
            service.local_step(mid)
            service = CombatService(root, data)
            session = service._load_session(mid)
            assert session.mechanical.replay()['status'] == 'PASS'
            if session.engine.state.terminal_result:
                break
        else:
            raise AssertionError('AI fight did not terminate: ' + seed)
        captures[seed] = {**capture(session), 'steps': count + 1}

    # A controlled AI table action isolates the intended payment difference.
    from tests.hunt28_support import fixture, send, OWNER, FOE, reload
    for talent, label, price in [('tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts', 'Weight of the Mountain', 4),
                                 ('TAL_GRAVITY_EXTERNAL_WEIGHT_SHIFT', 'External Weight Shift', 1)]:
        combat, table, mid = fixture(scratch / arm / talent, [talent], cp=price)
        option = next(o for g in table.state(mid)['menu']['actions'] if g['label'].startswith(label)
                      for o in g['options'] if o['target_ids'] == [FOE])
        assert send(combat, table, mid, option['candidate_id'], True)['status'] == 'COMMITTED'
        engine = reload(combat, mid)
        captures[label] = {'remaining_qi': engine.state.actors[OWNER].resources['resource:core.qi'],
                          'events': [e.model_dump(mode='json') for e in engine.events],
                          'price': price, 'controlled_ai': True}
    return {'captures': captures, 'historical_blobs': source}


def compare(worktree, base, scratch):
    scratch.mkdir(parents=True, exist_ok=False)
    def run(revision, arm):
        result = subprocess.run([sys.executable, '-B', __file__, '--worker', str(worktree), revision, str(scratch), arm],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONHASHSEED': '0'}, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr[-6000:])
        return json.loads(result.stdout)
    try:
        run(base, 'create')
        old, new = run(base, 'base'), run('HEAD', 'head')
        evidence = {'base': base, 'head': subprocess.check_output(['git', '-C', str(worktree), 'rev-parse', 'HEAD']).decode().strip(),
                    'projection': 'Complete sorted compact JSON event/roll/state bytes; no fields excluded or rewritten',
                    'historical_blobs': old['historical_blobs'], 'unaffected': [], 'intended_differences': []}
        for seed, before in old['captures'].items():
            after = new['captures'][seed]
            a, b = raw(before), raw(after)
            row = {'scenario': seed, 'identical_bytes': a == b, 'base_sha256': hashlib.sha256(a).hexdigest(),
                   'head_sha256': hashlib.sha256(b).hexdigest(), 'base_bytes': len(a), 'head_bytes': len(b),
                   'base_events': len(before['events']), 'head_events': len(after['events']), 'replay': 'PASS at both revisions'}
            if 'remaining_qi' in before:
                # A lane's own intended difference is recorded, not asserted: what a scenario's expected change is
                # belongs to the lane reading this evidence, so a harness run never dies before printing its rows.
                row.update(base_remaining_qi=before['remaining_qi'], head_remaining_qi=after['remaining_qi'],
                           price=before.get('price'),
                           lane_invariant_holds=bool(before['remaining_qi'] == before['price'] and after['remaining_qi'] == 0))
                evidence['intended_differences'].append(row)
            else:
                assert_replay_equal(a, b, seed + ' unexpectedly changed')
                row.update(steps=before['steps'], rolls=len(before['rolls']))
                if 'initial_sha256' in before:
                    row['initial_sha256'] = before['initial_sha256']
                evidence['unaffected'].append(row)
        return evidence
    finally:
        shutil.rmtree(scratch)


if __name__ == '__main__':
    if sys.argv[1] == '--worker':
        print(json.dumps(worker(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), sys.argv[5])))
    else:
        print(json.dumps(compare(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])), indent=2))
