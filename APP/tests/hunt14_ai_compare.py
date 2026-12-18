"""Opt-in paired AI capture: python tests/hunt14_ai_compare.py REF OUT INPUTS.

INPUTS is an existing portable-character snapshot, never live UserData. Historical
Python/data come directly from Git objects, avoiding a duplicate checkout. Only
source loading is adapted; combat methods and the real AI controller are intact.
Use --owners instead of INPUTS for bounded public synthetic owner fixtures,
or --critical for the seed-38 inscription critical (chosen by seeded d20 draws).
OUT retains full native/Factory events, rolls, accepted actions and final state.
Private captures belong outside the repository. No browser is used.
"""
import builtins
import copy
import hashlib
import importlib.abc
import importlib.util
import io
import json
from pathlib import Path
import pkgutil
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent


def audit_critical(baseline, head):
    """Validate the ENTIRE changed capture against the single intended correction.

    Seed 38's first attack is a critical. Its inscription gains one die; all
    later attack rolls shift one seeded draw and remain misses. No ignored fields.
    """
    seed = 'H14-inscription-38'
    before = json.loads(Path(baseline).read_bytes())
    after = json.loads(Path(head).read_bytes())
    assert list(before) == list(after) == [seed]
    expected = copy.deepcopy(before)
    row = expected[seed]
    bonus = row['rolls'][4]
    assert bonus['expression'] == '1d4+0' and bonus['counter_start'] == 5
    assert row['events'][6]['payload']['natural_result'] == 20

    def die(counter, sides):
        block = hashlib.sha256(seed.encode() + b'\x00' + counter.to_bytes(16, 'big')).digest()
        return int.from_bytes(block, 'big') % sides + 1

    bonus.update(expression='2d4+0', dice=[die(5, 4), die(6, 4)],
                 counter_end=7, total=die(5, 4) + die(6, 4))
    assert bonus['total'] == 3
    row['events'][10]['payload'] = {**bonus, 'critical': True}
    row['events'][11]['payload']['pending_damage'] += 1
    damage = row['events'][12]['payload']
    for key in ('hp_damage', 'reduced_to', 'rolled_or_pending_damage'):
        damage[key] += 1
    damage['remaining_hp'] -= 1
    for roll, event_index in zip(row['rolls'][5:], (41, 63, 87), strict=True):
        assert roll['mode'] == 'DISADVANTAGE' and roll['natural_result'] < 12
        start = roll['counter_start'] + 1
        dice = [die(start, 20), die(start + 1, 20)]
        natural = min(dice)
        assert natural < 12  # still misses AC 14 with +2
        roll.update(counter_start=start, counter_end=start + 2, dice=dice,
                    discarded=[max(dice)], natural_result=natural,
                    total=natural + roll['modifier'], roll_id=f'roll:{start:08d}')
        payload = row['events'][event_index]['payload']
        payload.update(roll)
        payload['modified_total'] = roll['total']
    row['state']['roll_counter'] += 1
    row['state']['actors']['actor:factory.h14-foe']['current_hp'] -= 1
    assert expected == after, 'difference beyond critical inscription and its seeded consequences'
    print('PASS: complete capture equals the exact critical-die correction and seeded consequences')


def compare(baseline, head):
    """Exact canonical bytes, with no field scrubbing or ignored differences."""
    paths = [Path(baseline), Path(head)]
    data = [json.loads(p.read_bytes()) for p in paths]
    assert data[0].keys() == data[1].keys(), 'fight inventory changed'
    different = []
    for seed, before in data[0].items():
        after = data[1][seed]
        raw = [json.dumps(row, sort_keys=True, separators=(',', ':')).encode() for row in (before, after)]
        identical = raw[0] == raw[1]
        if not identical:
            different.append(seed)
        print(json.dumps({'seed': seed, 'identical': identical,
                          'bytes': [len(x) for x in raw],
                          'sha256': [hashlib.sha256(x).hexdigest() for x in raw],
                          'counts': [{k: len(row[k]) for k in ('actions', 'events', 'rolls')} for row in (before, after)],
                          'changed_sections': [k for k in before if before[k] != after[k]]}, sort_keys=True))
    print(json.dumps({'complete_files_identical': paths[0].read_bytes() == paths[1].read_bytes(),
                      'file_sha256': [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths],
                      'different_fights': different}, sort_keys=True))
    return bool(different)


def select_sources(ref):
    """Load all APP Python, data and plug-in inventory from the same Git tree."""
    tree = subprocess.check_output(['git', '-C', str(REPO), 'ls-tree', '-rz', ref, 'APP'])
    entries = {}
    for row in tree.split(b'\0'):
        if row:
            meta, path = row.split(b'\t', 1)
            entries[path.decode()] = meta.split()[2].decode()
    cache = {}

    def relative(path):
        try:
            return Path(path).absolute().relative_to(REPO).as_posix()
        except (TypeError, ValueError):
            return None

    def blob(path):
        if path not in entries:
            raise FileNotFoundError(path)
        if path not in cache:
            cache[path] = subprocess.check_output(['git', '-C', str(REPO), 'cat-file', 'blob', entries[path]])
        return cache[path]

    real_open = builtins.open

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

    def provenance():
        local = {name: module for name, module in sys.modules.items()
                 if name == 'combat' or name.startswith('combat.')}
        assert all(isinstance(module.__spec__.loader, GitLoader) for module in local.values())
        return {'commit': subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', ref], text=True).strip(),
                'loaded_combat_modules': sorted(local),
                'git_blobs_read': {key: entries[key] for key in sorted(cache)}}

    return provenance


def capture(engine, actions=None):
    events = [x.model_dump(mode='json') for x in engine.events]
    return {'actions': actions if actions is not None else [e for e in events if e['event_type'] == 'INTENT_ACCEPTED'],
            'events': events, 'rolls': [x.model_dump(mode='json') for x in engine.rolls],
            'state': engine.state.model_dump(mode='json')}


def main():
    ref, destination, inputs = sys.argv[1:]
    output, inputs = Path(destination).resolve(), Path(inputs).resolve()
    assert '.local/state' not in str(inputs), 'use the retained audit snapshot, not live data'
    scratch = output.parent / ('scratch-' + output.stem)
    assert not scratch.exists(), 'refusing to overwrite existing scratch'
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    provenance = select_sources(ref)
    from combat.gate4_engine import Gate4ControllerEngine
    from combat.gate4_context import build_decision_context, build_reaction_context
    from combat.gate4_controller import LocalDeterministicController
    from combat.gate4_policy import PolicyLibrary
    from combat.gate5_service import CombatService

    results = {}
    owner_only = inputs.name in {'--owners', '--critical'}
    for seed in (() if owner_only else ('GATE4-TEST', 'GATE4-AN-1', 'GATE4-LEE')):
        engine = Gate4ControllerEngine(ROOT, match_seed=seed, maximum_rounds=3)
        assert not engine.typed_actor_ids
        controller, policies = LocalDeterministicController(), PolicyLibrary(ROOT)

        def react(request):
            policy, _ = policies.for_actor(request['reactor_id'])
            choice = controller.choose_reaction(build_reaction_context(engine, policy, request))
            return choice.decision, choice.record.model_dump(mode='json')

        engine.set_reaction_provider(react)
        actions = []
        for _ in range(150):
            if engine.state.terminal_result:
                break
            policy, _ = policies.for_actor(engine.state.current_actor_id)
            choice = controller.choose_primary_action(build_decision_context(engine, policy, for_ai=True))
            actions.append(choice.intent.model_dump(mode='json'))
            engine.execute_intent(choice.intent)
        assert engine.state.terminal_result
        results[seed] = capture(engine, actions)
        print(seed, len(engine.events), flush=True)

    if owner_only:
        # Public synthetic owners, real seeded dice and unchanged default AI.
        # No forced rolls, selected controller, patched combat method or state.
        from combat.factory_compiler import compile_character
        from tests.h1_support import sheet
        kit = {'starting_kit': {'items': [], 'resolved_treasure_weapon': {
            'chassis': {'item_id': 'test.mountainblade', 'name': 'Mountainblade',
                        'damage': '1d10 Slashing', 'properties': ''},
            'refinement_bonus': 0, 'enchantments': [{'name': 'Mountain-Weight Inscription',
                'text': 'Whenever you hit with the weapon, the target takes an additional 1d4 force damage.'}]}}}
        cases = {
            'inscription': ([], kit),
            'form-exploit': (['tianxia.talent.unmaking.first_second_ruin_forms#second_ruin_form_black_palm_vessel',
                'tianxia.path.body_refining.feature.iron_fist', 'tianxia.talent.iron_fist.form_talents_apply_1_form_per_unarmed_strike'], None),
            'hidden': (['tianxia.subpath.qi.ninpo_adept.feature.hidden_strike', 'TAL_VOID_VOID_NEEDLE'], None),
        }
        if inputs.name == '--critical':
            cases = {'inscription': cases['inscription']}
        for topic, (mids, equipment) in cases.items():
            indices = [38] if inputs.name == '--critical' else range(16 if topic == 'inscription' else 4)
            for index in indices:
                seed = f'H14-{topic}-{index}'
                docs = [sheet(mids, cl=18, primary='Stamina', kit=equipment), sheet([], cl=18, primary='Stamina')]
                for doc in docs:
                    doc['ability_scores_and_statistics']['hit_points']['maximum'] = 1000
                ids = ['actor:factory.h14-owner', 'actor:factory.h14-foe']
                bundles = [compile_character(doc, actor_id=actor) for doc, actor in zip(docs, ids)]
                engine = Gate4ControllerEngine(ROOT, match_seed=seed, maximum_rounds=4,
                    typed_bundles=tuple(bundles), roster_setup={'primary_actor_ids': ids,
                    'team_by_actor': {ids[0]: 'team:a', ids[1]: 'team:b'},
                    'starting_positions': {ids[0]: {'x': 3, 'y': 6}, ids[1]: {'x': 4, 'y': 6}}})
                controller, policies = LocalDeterministicController(), PolicyLibrary(ROOT)

                def react(request):
                    policy, _ = policies.for_actor(request['reactor_id'])
                    choice = controller.choose_reaction(build_reaction_context(engine, policy, request))
                    return choice.decision, choice.record.model_dump(mode='json')

                engine.set_reaction_provider(react)
                actions = []
                for _ in range(150):
                    if engine.state.terminal_result:
                        break
                    policy, _ = policies.for_actor(engine.state.current_actor_id)
                    choice = controller.choose_primary_action(build_decision_context(engine, policy, for_ai=True))
                    actions.append(choice.intent.model_dump(mode='json'))
                    engine.execute_intent(choice.intent)
                assert engine.state.terminal_result, seed
                results[seed] = capture(engine, actions)
                print(seed, len(engine.events), flush=True)

    # Same sorted-id sampling and RR seeds as auto-tools/rr_ai.py, using only
    # retained inputs. Service setup and all primary/reaction choices are native.
    pointers = [] if owner_only else sorted(p for p in inputs.glob('*/current.zip') if not p.parent.name.startswith('c951e936'))
    ids = [p.parent.name for p in pointers]
    names = {}
    for p in pointers:
        with zipfile.ZipFile(p) as archive:
            names[p.parent.name] = json.loads(archive.read('Tianxia_Owner_Character_Sheet_v1.json'))['identity']['display_name']
    pairs = [(ids[i], ids[(i * 7 + 3) % len(ids)]) for i in range(0, len(ids), 4)][:10]
    manifest = []
    try:
        for i, (a, b) in enumerate(pairs):
            if a == b:
                continue
            user = scratch / str(i)
            for pid in (a, b):
                target = user / 'portable_characters' / pid
                target.mkdir(parents=True)
                shutil.copy2(inputs / pid / 'current.zip', target / 'current.zip')
            service = CombatService(ROOT, user)
            seed = f'RR-{i}'
            mid = service.create_factory_match(project_ids=[a], opponent_actor_ids=['actor:factory.' + b],
                                               match_seed=seed, maximum_rounds=4)['match_id']
            for step in range(400):
                state = (service.local_step(mid).get('match') or {}).get('state') or {}
                if state.get('terminal_result'):
                    break
            session = service._load_session(mid)
            assert session.engine.state.terminal_result, f'{seed} did not complete'
            assert session.mechanical.replay()['status'] == 'PASS'
            results[seed] = capture(session.engine)
            manifest.append({'seed': seed, 'participants': [names[a], names[b]], 'project_ids': [a, b]})
            print(seed, names[a], 'vs', names[b], len(session.engine.events), flush=True)
            shutil.rmtree(user)
    finally:
        if scratch.exists():
            shutil.rmtree(scratch)
    output.write_text(json.dumps(results, sort_keys=True, separators=(',', ':')) + '\n')
    Path(str(output) + '.provenance.json').write_text(json.dumps({**provenance(), 'factory_fights': manifest}, sort_keys=True, indent=2) + '\n')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--audit-critical']:
        audit_critical(*sys.argv[2:])
        raise SystemExit(0)
    if sys.argv[1:2] == ['--compare']:
        raise SystemExit(compare(*sys.argv[2:]))
    main()
