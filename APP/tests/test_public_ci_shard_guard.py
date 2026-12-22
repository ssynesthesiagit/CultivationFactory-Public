"""The public CI shard runner, run for real on small test files in a temp folder: a red, hung, killed or unrun file is
always named, never lost. No network."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'ci'))
import public_test_plan  # noqa: E402
import public_test_shard  # noqa: E402


def run_shard(root, files, *args, limit=None):
    """public_test_shard.py on FILES ({path: text}) in a snapshot of its own: (exit code, the lines the pipe reads,
    {file: result row})."""
    shutil.copytree(ROOT / 'ci', root / 'ci', ignore=shutil.ignore_patterns('__pycache__'))
    if limit:
        script = root / 'ci/public_test_shard.py'
        script.write_text(script.read_text().replace('TEST_LIMIT_S = 1200 ', f'TEST_LIMIT_S = {limit} '))
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    (root / 'PUBLIC_TEST_FILES.json').write_text(json.dumps(list(files)))
    env = {k: v for k, v in os.environ.items() if k not in ('PYTEST_ADDOPTS', 'NODE_TEST_CONTEXT')}
    done = subprocess.run([sys.executable, 'ci/public_test_shard.py', '--index', '0', '--count', '1', *args],
                          cwd=root, env=env, capture_output=True, text=True, timeout=120)
    named = {line.split(' - ')[0] for line in done.stdout.splitlines() if line.startswith(('FAILED ', 'ERROR ', 'NOT_RUN '))}
    rows = {r['file'].rpartition('/')[2]: r for r in json.loads((root / 'result.json').read_text())['files']}
    return done.returncode, named, rows


def test_a_shard_names_every_red_file_and_a_hung_test_fails_alone(tmp_path):
    code, named, rows = run_shard(tmp_path, {
        'APP/tests/test_a_broken.py': 'import no_such_module\n',
        'APP/tests/test_b_empty.py': '',
        'APP/tests/test_c_hangs.py': 'import time\n\ndef test_hangs():\n    time.sleep(60)\n',
        'APP/tests/test_d_ok.py': 'import time\n\ndef test_ok():\n    time.sleep(0.02)\n',
    }, limit=0.5)
    assert code == 1
    assert named == {'ERROR tests/test_a_broken.py', 'FAILED tests/test_c_hangs.py::test_hangs'}
    assert {f: r['status'] for f, r in rows.items()} == {
        'test_a_broken.py': 'ERROR', 'test_b_empty.py': 'EMPTY', 'test_c_hangs.py': 'FAIL', 'test_d_ok.py': 'PASS'}
    assert 'TestTimeout' in rows['test_c_hangs.py']['error']
    assert rows['test_d_ok.py']['seconds'] > 0


def test_a_killed_shard_keeps_what_ran_and_names_the_rest(tmp_path):
    code, named, rows = run_shard(tmp_path, {
        'APP/tests/test_a_ok.py': 'def test_ok():\n    pass\n',
        'APP/tests/test_b_red.py': 'def test_red():\n    assert False\n',
        'APP/tests/test_c_killed.py': 'import os\nimport pytest\n\n@pytest.fixture\ndef killed():\n    yield\n'
                                      '    os.kill(os.getpid(), 9)\n\ndef test_killed(killed):\n    pass\n',
        'APP/tests/test_d_never.py': 'def test_never():\n    pass\n',
    })
    assert code != 0
    assert named == {'FAILED tests/test_b_red.py', 'FAILED tests/test_c_killed.py', 'NOT_RUN tests/test_d_never.py'}
    assert rows['test_a_ok.py']['status'] == 'PASS'


def test_a_node_shard_names_the_red_file(tmp_path):
    test = "import {test} from 'node:test';\ntest('x', () => { if (%s) throw new Error('boom'); });\n"
    code, named, rows = run_shard(tmp_path, {'APP/static/ok.test.mjs': test % 'false',
                                             'APP/tests/red.test.mjs': test % 'true'}, '--node')
    assert code == 1
    assert named == {'FAILED tests/red.test.mjs'}
    assert rows['ok.test.mjs']['status'] == 'PASS'


def test_every_requested_file_runs_on_exactly_one_balanced_shard():
    files = [f'APP/tests/test_{i:03}.py' for i in range(300)]
    seconds = {p: float(i % 90) for i, p in enumerate(files[20:])}   # some cost nothing, 20 are not recorded yet
    count = public_test_plan.build_plan(files, seconds)['count']
    shards = public_test_shard.pack(files, count, seconds)
    assert sorted(p for shard in shards for p in shard) == files
    assert max(sum(public_test_shard.costs(s, seconds).values()) for s in shards) <= 1.2 * public_test_plan.SHARD_TARGET_S


def test_a_request_of_one_kind_plans_no_job_of_the_other():
    assert public_test_plan.build_plan(['APP/tests/a.test.mjs'], {})['count'] == 0
    plan = public_test_plan.build_plan(['APP/tests/test_a.py'], {'APP/tests/test_a.py': 0.0})
    assert (plan['count'], plan['node_count']) == (1, 0)


def test_every_test_file_has_a_reason_row():
    app = ROOT / 'APP'
    files = [*app.glob('tests/**/test_*.py'), *app.glob('tests/**/*.test.mjs'), *app.glob('static/**/*.test.mjs')]
    rows = {line.split('\t')[0] for line in (app / 'tests/WHY.tsv').read_text().splitlines()}
    missing = sorted(set(f.relative_to(ROOT).as_posix() for f in files) - rows)
    assert not missing, f'add a row (file, what it guards, source) to APP/tests/WHY.tsv for: {missing}'


def test_the_windows_build_lists_only_existing_tests():
    """A deleted test file still on the list stops the whole Windows build."""
    script = (ROOT / 'APP/packaging/windows_portable/Build-WindowsPortable.ps1').read_text()
    listed = re.findall(r'"(tests/[^":]+)', script[script.index('$FocusedTestNodes = @('):])
    assert listed and [t for t in listed if not (ROOT / 'APP' / t).is_file()] == []
