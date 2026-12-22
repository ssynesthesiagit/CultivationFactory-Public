"""Opt-in offline before/after AI capture: python tests/prompt_ui_replay.py REF OUT SCRATCH.

Select historical Python/data Git blobs before imports, without a checkout or
engine patch. No live data, service, GUI, or network is used. SCRATCH must be a
fresh task directory. Compare complete captures, then inspect any differences;
do not remove fields to manufacture byte equality. Companion evidence records
the selected fixtures, hashes, measured differences and scope.

Also: python tests/prompt_ui_replay.py replay-saved BASE_CAPTURE BASE_SCRATCH
loads baseline-generated owner fights on disposable copies with current code.
python tests/prompt_ui_replay.py compare BEFORE AFTER verifies exact identities
and the allowlisted display-only differences (plain or gzip captures).
"""
import builtins
import gzip
import hashlib
import importlib.abc
import importlib.util
import io
import json
import os
from pathlib import Path
import pkgutil
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
ref, output, scratch = sys.argv[1:]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
# This current-tree diagnostic belongs to the capture harness, not the selected
# historical tests.* sources. Load it before GitLoader without importing tests;
# the provenance check below must still verify every combat/fixture module.
_assertion_spec = importlib.util.spec_from_file_location(
    '_prompt_ui_replay_assertions', ROOT / 'tests' / 'replay_assertions.py')
_assertion_module = importlib.util.module_from_spec(_assertion_spec)
_assertion_spec.loader.exec_module(_assertion_module)
assert_replay_equal = _assertion_module.assert_replay_equal

if ref == 'compare':
    def read_capture(path):
        data = Path(path).read_bytes()
        return json.loads(gzip.decompress(data) if str(path).endswith('.gz') else data)

    def encoded(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()

    def changed_paths(a, b, path=''):
        if type(a) != type(b):
            return [path]
        if isinstance(a, dict):
            return ([path + '/' + key for key in a.keys() ^ b.keys()]
                    + [p for key in a.keys() & b.keys() for p in changed_paths(a[key], b[key], path + '/' + key)])
        if isinstance(a, list):
            if len(a) != len(b):
                return [path + '/length']
            return [p for i, (x, y) in enumerate(zip(a, b)) for p in changed_paths(x, y, path + '/' + str(i))]
        return [] if a == b else [path]

    before, after = read_capture(output), read_capture(scratch)
    assert before.keys() == after.keys()
    checks = {}
    for seed, a in before.items():
        b = after[seed]
        paths = sorted(changed_paths(a, b))
        if seed.startswith('GATE4-'):
            assert_replay_equal(encoded(a), encoded(b), (seed, paths))
        else:
            assert seed.startswith('PROMPTUI-AI-ELBOW-')
            assert paths == sorted('/reaction_requests/' + str(i) + '/choice_trigger/' + key
                                   for i in range(2) for key in ('name', 'feature_id', 'space_positions')), (seed, paths)
            for request in b['reaction_requests']:
                trigger = request['choice_trigger']
                assert trigger['name'] == 'Elbow in the Door'
                assert trigger['feature_id'] == 'TAL_IRON_FIST_ELBOW_IN_THE_DOOR'
                positions = json.loads(trigger['space_positions'])
                assert positions and all(position['cells'] for position in positions.values())
        checks[seed] = {
            'status': 'PASS', 'before_bytes': len(encoded(a)), 'after_bytes': len(encoded(b)),
            'before_sha256': hashlib.sha256(encoded(a)).hexdigest(), 'after_sha256': hashlib.sha256(encoded(b)).hexdigest(),
            'changed_paths': paths, 'identical_outputs': sorted(key for key in a if a[key] == b[key]),
            'actions': len(a['actions']), 'events': len(a['events']), 'rolls': len(a['rolls']),
            'reactions': len(a['reaction_requests']),
        }
    assert len(checks) == 5
    summary = Path(output).parent / 'comparison.json'
    summary.write_text(json.dumps(checks, indent=2, sort_keys=True) + '\n')
    print('PASS: 3 complete native captures byte-identical; 2 owner captures differ only in 6 allowlisted display fields each. ' + str(summary))
    sys.exit(0)

commit = subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', 'HEAD' if ref in ('workspace', 'replay-saved') else ref], text=True).strip()

if ref not in ('workspace', 'replay-saved'):
    tree = subprocess.check_output(['git', '-C', str(REPO), 'ls-tree', '-rz', ref, 'APP'])
    entries = {}
    for row in tree.split(b'\0'):
        if row:
            meta, path = row.split(b'\t', 1)
            entries[path.decode()] = meta.split()[2].decode()
    cache = {}

    def relative(path):
        try:
            return Path(os.fspath(path)).absolute().relative_to(REPO).as_posix()
        except (TypeError, ValueError):
            return None

    def blob(path):
        if path not in entries:
            raise FileNotFoundError(path)
        if path not in cache:
            cache[path] = subprocess.check_output(['git', '-C', str(REPO), 'cat-file', 'blob', entries[path]])
        return cache[path]

    real_open, real_io_open = builtins.open, io.open

    def source_open(path, mode='r', buffering=-1, encoding=None, errors=None, newline=None, closefd=True, opener=None):
        key = relative(path)
        if key and key.startswith('APP/') and 'r' in mode and '+' not in mode:
            raw = io.BytesIO(blob(key))
            return raw if 'b' in mode else io.TextIOWrapper(raw, encoding=encoding or 'utf-8', errors=errors, newline=newline)
        return real_open(path, mode, buffering, encoding, errors, newline, closefd, opener)

    builtins.open = io.open = source_open
    real_glob = Path.glob
    Path.glob = lambda self, pattern: (p for p in real_glob(self, pattern)
                                      if not (relative(p) or '').startswith('APP/') or relative(p) in entries)

    class GitLoader(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, fullname, path=None, target=None):
            stem = 'APP/' + fullname.replace('.', '/')
            for key, package in ((stem + '/__init__.py', True), (stem + '.py', False)):
                if key in entries:
                    spec = importlib.util.spec_from_loader(fullname, self, origin=str(REPO / key), is_package=package)
                    spec.has_location = True
                    if package:
                        spec.submodule_search_locations = [str(REPO / stem)]
                    return spec
            return None

        def create_module(self, spec):
            return None

        def exec_module(self, module):
            exec(compile(blob(relative(module.__file__)), module.__file__, 'exec'), module.__dict__)

    sys.meta_path.insert(0, GitLoader())
    real_iter = pkgutil.iter_modules

    def git_modules(path=None, prefix=''):
        if path and len(path) == 1 and relative(path[0]) == 'APP/combat/ext':
            for key in sorted(entries):
                if key.startswith('APP/combat/ext/') and key.count('/') == 3 and key.endswith('.py') and not key.endswith('__init__.py'):
                    yield pkgutil.ModuleInfo(None, prefix + Path(key).stem, False)
        else:
            yield from real_iter(path, prefix)

    pkgutil.iter_modules = git_modules

from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate4_context import build_decision_context, build_reaction_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_policy import PolicyLibrary
from combat.gate4_persistence import Gate4Persistence
from tests.test_riders_lane2 import A, ME, FOE, ELBOW, IRON_FIST, STRIKE

if ref == 'replay-saved':
    baseline = json.loads(Path(output).read_text())
    copy_root = Path(scratch).with_name('scratch-historical-replay')
    assert not copy_root.exists(), 'refuse to reuse a scratch directory'
    shutil.copytree(scratch, copy_root)
    checks = {}
    for seed, row in baseline.items():
        if not seed.startswith('PROMPTUI-AI-ELBOW-'):
            continue
        persistence = Gate4Persistence(ROOT, copy_root / seed)
        loaded = persistence.load_match(row['state']['match_id'])
        assert_replay_equal(loaded.engine.state.model_dump(mode='json'), row['state'], seed)
        assert_replay_equal([x.model_dump(mode='json') for x in loaded.engine.events], row['committed_events'], seed)
        assert_replay_equal([x.model_dump(mode='json') for x in loaded.engine.rolls], row['rolls'], seed)
        assert loaded.mechanical.replay()['status'] == 'PASS'
        assert_replay_equal([json.loads(line) for line in loaded.controller_journal_path.read_text().splitlines()], row['controller_journal'], seed)
        checks[seed] = 'PASS: baseline save loaded; events, rolls, state, controller journal identical; replay PASS'
    assert len(checks) == 2
    print(json.dumps(checks, sort_keys=True))
    sys.exit(0)

results = {}
controller, policies = LocalDeterministicController(), PolicyLibrary(ROOT)

def capture(engine, *, session=None, owner_policy=None):
    actions, primary_records, requests, reaction_records = [], [], [], []

    def react(request):
        policy, _ = policies.for_actor(request['reactor_id'])
        choice = controller.choose_reaction(build_reaction_context(engine, policy, request))
        record = choice.record.model_dump(mode='json', by_alias=True)
        requests.append(request)
        reaction_records.append(record)
        return choice.decision, record

    engine.set_reaction_provider(react)
    for step in range(150):
        if engine.state.terminal_result:
            break
        policy, _ = policies.for_actor(engine.state.current_actor_id)
        if owner_policy is not None and engine.state.current_actor_id == ME:
            policy = owner_policy
        choice = controller.choose_primary_action(build_decision_context(engine, policy, for_ai=True))
        actions.append(choice.intent.model_dump(mode='json'))
        primary_records.append(choice.record.model_dump(mode='json', by_alias=True))
        if session is None:
            engine.execute_intent(choice.intent)
        else:
            session.submit_intent(choice.intent, primary_decision_record=choice.record, reaction_provider=react)
    assert engine.state.terminal_result, 'bounded AI fight did not complete'
    row = {'actions': actions, 'primary_records': primary_records, 'reaction_requests': requests,
           'reaction_records': reaction_records, 'events': [x.model_dump(mode='json') for x in engine.events],
           'rolls': [x.model_dump(mode='json') for x in engine.rolls], 'state': engine.state.model_dump(mode='json')}
    if session:
        assert session.mechanical.replay()['status'] == 'PASS'
        loaded = session.persistence.load_match(session.match_id)
        assert_replay_equal(loaded.engine.state.model_dump(mode='json'), row['state'], seed)
        # Persistence enriches raw events with transaction/state annotations.
        # Retain BOTH forms intact; compare committed events across revisions.
        row['committed_events'] = [x.model_dump(mode='json') for x in loaded.engine.events]
        assert_replay_equal([x.model_dump(mode='json') for x in loaded.engine.rolls], row['rolls'], seed)
        row['replay_status'] = 'PASS'
        row['controller_journal'] = [json.loads(line) for line in session.controller_journal_path.read_text().splitlines()]
    return row

for seed in ('GATE4-TEST', 'GATE4-AN-1', 'GATE4-LEE'):
    engine = Gate4ControllerEngine(ROOT, match_seed=seed, maximum_rounds=3)
    assert not engine.typed_actor_ids
    results[seed] = capture(engine)

scratch = Path(scratch)
assert not scratch.exists(), 'refuse to reuse a scratch directory'
scratch.mkdir(parents=True)
for seed in ('PROMPTUI-AI-ELBOW-1', 'PROMPTUI-AI-ELBOW-2'):
    bundles = []
    for actor in (ME, FOE):
        # Same established lane-2 compiler harness, no weapons so the actual
        # primary controller chooses Iron Fist rather than a stronger axe.
        bundle = compile_character(A._sheet(IRON_FIST if actor == ME else None,
                                           [ELBOW] if actor == ME else [], {'starting_kit': {'items': []}}), actor_id=actor)
        bundle['actor_template'].update(armor_class=0, maximum_hp=400,
                                       initiative_bonus=100 if actor == ME else -100)
        for action in bundle['action_catalog']:
            if action['display_name'] == STRIKE:
                action['parameters']['typed']['numbers']['attack_bonus'] = 100
        bundle.pop('bundle_sha256', None)
        bundle['bundle_sha256'] = canonical_sha256(bundle)
        bundles.append(bundle)
    persistence = Gate4Persistence(ROOT, scratch / seed)
    session = persistence.create_match(match_seed=seed, maximum_rounds=2, typed_bundles=tuple(bundles),
        roster_setup={'primary_actor_ids': [ME, FOE], 'team_by_actor': {ME: 'team:a', FOE: 'team:b'},
                      'starting_positions': {ME: {'x': 3, 'y': 6}, FOE: {'x': 4, 'y': 6}}})
    # Explicit fixture policy prioritizes the relevant strike over the generic
    # fallback's repeated movement. The controller still scores all candidates
    # and chooses every action and reaction; no supplied intent/answer or patch.
    strike_id = next(key for key, action in session.engine.action_catalog.items() if action.display_name == STRIKE)
    owner_policy = policies.fallback().model_copy(update={
        'policy_id': 'policy:test.promptui.elbow', 'action_priorities': {strike_id: 100}})
    results[seed] = capture(session.engine, session=session, owner_policy=owner_policy)
    assert any(r['reaction_source_id'] == 'choice:needle.iron_elbow' for r in results[seed]['reaction_requests']), 'must exercise automatic spatial choice'

Path(output).write_text(json.dumps(results, sort_keys=True, separators=(',', ':')) + '\n')
provenance = {'commit': commit, 'ref': ref}
if ref != 'workspace':
    local_modules = {name: module for name, module in sys.modules.items() if name == 'combat' or name.startswith('combat.') or name.startswith('tests.')}
    assert all(isinstance(module.__spec__.loader, GitLoader) for module in local_modules.values())
    provenance.update(loaded_modules=sorted(local_modules), git_blobs_read={key: entries[key] for key in sorted(cache)})
Path(output + '.provenance.json').write_text(json.dumps(provenance, sort_keys=True, indent=2) + '\n')
print(json.dumps({seed: {'actions': len(row['actions']), 'events': len(row['events']), 'rolls': len(row['rolls']),
                         'reactions': len(row['reaction_requests']), 'replay': row.get('replay_status')}
                  for seed, row in results.items()}, sort_keys=True))
