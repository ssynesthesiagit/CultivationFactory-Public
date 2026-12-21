"""Public CI shard guard (2026-10-20): a hung test fails alone and the shard reports; a killed shard still reports
what ran from the progress log. Runs pytest on synthetic fixtures in a temp dir; no network."""
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    sys.path.insert(0, str(ROOT / 'tools'))
    sys.path.insert(0, str(ROOT / 'ci'))
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_guarded(tmp_path, body, limit):
    tests = tmp_path / 'tests'
    tests.mkdir()
    (tests / 'test_fixture.py').write_text(body)
    progress = tmp_path / 'progress.jsonl'
    env = dict(os.environ, PYTHONPATH=str(ROOT / 'ci'), PUBLIC_TEST_LIMIT_S=str(limit),
               PUBLIC_TEST_PROGRESS=str(progress))
    # The inner run must be hermetic: a host job forwards the caller's PYTEST_ADDOPTS;
    # never inherit a caller's pytest filtering.
    env.pop('PYTEST_ADDOPTS', None)
    proc = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'public_test_guard', '-p', 'no:cacheprovider',
                           'tests/test_fixture.py'], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    return proc, progress


def test_a_hung_test_fails_with_test_timeout_and_the_rest_still_run(tmp_path):
    proc, progress = run_guarded(tmp_path, 'import time\n\n'
                                 'def test_hangs():\n    time.sleep(60)\n\n'
                                 'class TestAfter:\n    def test_runs(self):\n        assert True\n', limit=2)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    rows = [json.loads(line) for line in progress.read_text().splitlines()]
    # The guard's contract channel is the progress log (what the shard consumes), not pytest's
    # human stdout formatting: the hung test failed with TestTimeout there.
    hung = [r for r in rows if r.get('nodeid') == 'tests/test_fixture.py::test_hangs'
            and r.get('when') == 'call']
    assert hung and hung[0]['outcome'] == 'failed' and 'TestTimeout' in hung[0]['error'], \
        (rows, proc.stdout, proc.stderr)
    assert {'nodeid': 'tests/test_fixture.py::TestAfter::test_runs', 'when': 'call', 'outcome': 'passed',
            'error': ''} in rows
    assert rows[-1] == {'done': 'tests/test_fixture.py::TestAfter::test_runs'}


def test_a_shard_killed_in_teardown_reports_the_test_and_file_as_error(tmp_path):
    proc, progress = run_guarded(tmp_path, """\
import os
import signal

import pytest


@pytest.fixture
def killed_in_teardown():
    yield
    os.kill(os.getpid(), signal.SIGKILL)


def test_killed(killed_in_teardown):
    pass


def test_never_started():
    pass
""", limit=0)
    assert proc.returncode == -signal.SIGKILL, proc.stdout + proc.stderr

    shard = load('shard_guard_teardown', 'ci/public_test_shard.py')
    selected = ['APP/tests/test_fixture.py']
    tests = shard.progress_results(progress, selected)
    assert [(t['test'], t['status']) for t in tests] == [('tests.test_fixture::test_killed', 'ERROR')]
    assert shard.file_results(selected, tests, proc.returncode)[0]['status'] == 'ERROR'


def test_progress_results_rebuild_a_killed_shard_in_junit_form(tmp_path):
    shard = load('shard_guard', 'ci/public_test_shard.py')
    log = tmp_path / 'progress.jsonl'
    log.write_text('\n'.join(json.dumps(r) for r in (
        {'start': 'tests/test_a.py::test_ok'},
        {'nodeid': 'tests/test_a.py::test_ok', 'when': 'call', 'outcome': 'passed', 'error': ''},
        {'done': 'tests/test_a.py::test_ok'},
        {'start': 'tests/test_a.py::Cls::test_bad[1]'},
        {'nodeid': 'tests/test_a.py::Cls::test_bad[1]', 'when': 'call', 'outcome': 'failed', 'error': 'E boom'},
        {'nodeid': 'tests/test_a.py::Cls::test_bad[1]', 'when': 'teardown', 'outcome': 'passed', 'error': ''},
        {'done': 'tests/test_a.py::Cls::test_bad[1]'},
        {'start': 'tests/test_b.py::test_hung'},
    )) + '\n')
    selected = ['APP/tests/test_a.py', 'APP/tests/test_b.py', 'APP/tests/test_c.py']
    got = {(t['file'], t['test']): t['status'] for t in shard.progress_results(log, selected)}
    assert got == {('APP/tests/test_a.py', 'tests.test_a::test_ok'): 'PASS',
                   ('APP/tests/test_a.py', 'tests.test_a.Cls::test_bad[1]'): 'FAIL',
                   ('APP/tests/test_b.py', 'tests.test_b::test_hung'): 'ERROR'}
    files = {r['file']: r['status'] for r in shard.file_results(selected, shard.progress_results(log, selected), 1)}
    assert files == {'APP/tests/test_a.py': 'FAIL', 'APP/tests/test_b.py': 'ERROR', 'APP/tests/test_c.py': 'NOT_RUN'}


def test_node_shards_partition_and_default_to_one_shard():
    shard = load('shard_guard_node', 'ci/public_test_shard.py')
    files = [f'APP/tests/x{i}.test.mjs' for i in range(30)]
    assert shard.select(files, 0, 1) == sorted(files)
    assert sorted(p for i in range(4) for p in shard.select(files, i, 4)) == sorted(files)


def test_every_test_file_has_a_reason_row():
    app = ROOT / 'APP'
    files = [*app.glob('tests/**/test_*.py'), *app.glob('tests/**/*.test.mjs'), *app.glob('static/**/*.test.mjs')]
    rows = {line.split('\t')[0] for line in (app / 'tests/WHY.tsv').read_text().splitlines()}
    missing = sorted(set(f.relative_to(ROOT).as_posix() for f in files) - rows)
    assert not missing, f'add a row (file, what it guards, source) to APP/tests/WHY.tsv for: {missing}'
