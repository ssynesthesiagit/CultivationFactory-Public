"""Run one planned public Python shard or the requested Node tests."""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from public_test_results import file_results, first_line, junit_results, junit_seconds

SECONDS_FILE = Path(__file__).resolve().parent / 'file_seconds.json'   # {"APP/tests/x.py": seconds}
# What a file with no recorded cost is planned at (NR-0016, 2026-11-09): the first public run of the 987 files missing
# from the 2026-10-28 record (2e8cd65626) took a mean of 69.2 s (median 7.8, p90 175.5); measured with
# `first_run.py 2e8cd65626` over the collected runs' per-file seconds. The old fallback, the median recorded cost,
# priced them near 8 s, so a shard of new files ran past the job timeout.
UNRECORDED_S = 70.0


def load_seconds(path=SECONDS_FILE):
    """Recorded cost per file from the newest full run ({} when absent). Malformed data is an error."""
    try:
        data = json.loads(Path(path).read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or any(
        not isinstance(k, str) or type(v) not in (int, float) or not math.isfinite(v) or v < 0
        for k, v in data.items()
    ):
        raise ValueError('file_seconds.json must map file paths to finite non-negative seconds')
    return {k: float(v) for k, v in data.items()}


def costs(files, seconds=None):
    """{file: planned seconds}: its recorded cost, else UNRECORDED_S. The planner sizes the shard count from these."""
    seconds = seconds or {}
    return {p: seconds.get(p, UNRECORDED_S) for p in files}


def pack(files, count, seconds=None):
    """Longest-Processing-Time packing: list of `count` sorted file lists (one per shard).

    Files go in descending cost (ties by path) to the least-loaded shard (ties by fewer files, then index). A file with no
    recorded cost is UNRECORDED_S (costs). Same inputs always give the same shards, and every file lands on exactly
    one shard.
    """
    if count < 1:
        raise ValueError('invalid shard count')
    cost = costs(files, seconds)
    loads = [0.0] * count
    shards = [[] for _ in range(count)]
    for p in sorted(files, key=lambda p: (-cost[p], p)):
        i = min(range(count), key=lambda i: (loads[i], len(shards[i]), i))
        shards[i].append(p)
        loads[i] += cost[p]
    return [sorted(s) for s in shards]


def select(files, index, count, seconds=None):
    if not 0 <= index < count:
        raise ValueError('invalid shard')
    return pack(files, count, seconds)[index]


def parse_request(lines, qualified):
    """(files, ids) of a request: its files, sorted, and {file: ["tests/x.py::test", ...]} for the Python files asked by
    test id. A line is a qualified file, or a qualified .py file + "::" + a pytest node id (SHARDIDS1, Ino 2026-10-28:
    int/20261028b's representative runs ran 18 whole files, 55 min, for 25 ids). A file is asked whole or by id, never
    both."""
    qualified = set(qualified)
    if not lines or len(lines) != len(set(lines)):
        raise ValueError('test request must be a nonempty unique subset of qualified files')
    whole, ids = set(), {}
    for line in lines:
        path, sep, test = line.partition('::')
        if path not in qualified or (sep and (not test.strip() or not path.endswith('.py'))):
            raise ValueError('test request must be a nonempty unique subset of qualified files')
        if sep:
            ids.setdefault(path, []).append(line.removeprefix('APP/'))
        else:
            whole.add(path)
    if whole & set(ids):
        raise ValueError('test request asks a file both whole and by test id')
    return sorted(whole | set(ids)), ids


def requested(root):
    """(files, ids) for this snapshot: every qualified file when there is no request."""
    qualified = json.loads((root / 'PUBLIC_TEST_FILES.json').read_text())
    if len(qualified) != len(set(qualified)) or any(
        (not (p.startswith('APP/tests/')
              or (p.startswith('APP/static/') and p.endswith('.test.mjs'))))
        or '..' in Path(p).parts or not (root / p).is_file()
        for p in qualified
    ):
        raise ValueError('invalid or missing qualified test path')
    request = root / 'PUBLIC_TEST_REQUEST.txt'
    if not request.exists():
        return qualified, {}
    return parse_request([line.strip() for line in request.read_text().splitlines()
                          if line.strip() and not line.lstrip().startswith('#')], qualified)


def requested_files(root):
    return requested(root)[0]


# 2026-10-20 (sweep-20261020-full: 6 of 12 first-wave shards and the node job hit their job timeouts and uploaded
# nothing). Per-test limit and shard deadline, both under the workflow's job timeouts (pytest 90 min, node 60 min).
TEST_LIMIT_S = 1200          # slowest passing CI test seen ~26 min on loaded Tabik; GitHub runners are not slower
SHARD_DEADLINE_S = 80 * 60   # pytest stops here and the shard reports what ran (public_test_guard progress log)
NODE_FILE_LIMIT_S = 600


def _module_class(nodeid):
    """'tests/x.py::Cls::test_a' -> ('APP/tests/x.py', 'tests.x.Cls', 'test_a'), the junit classname/name pair."""
    parts = nodeid.split('::')
    module = parts[0].removesuffix('.py').replace('/', '.')
    return 'APP/' + parts[0], '.'.join([module, *parts[1:-1]]), parts[-1]


def progress_results(log, selected):
    """Recover results from public_test_guard's progress log when pytest produced no JUnit report.

    Only a done marker means the protocol finished, including teardown. A started test without one is an ERROR,
    even if its call already passed.
    """
    rank = {'PASS': 0, 'SKIP': 1, 'FAIL': 2, 'ERROR': 3}
    rows, started, finished = {}, [], set()
    try:
        lines = log.read_text().splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if 'collect' in row:          # collection records are read by collection_results, not test results
            continue
        if 'start' in row:
            started.append(row['start'])
            continue
        if 'done' in row:
            finished.add(row['done'])
            continue
        status = {'passed': 'PASS', 'skipped': 'SKIP'}.get(row.get('outcome'),
                                                         'FAIL' if row.get('when') == 'call' else 'ERROR')
        old = rows.get(row.get('nodeid'))
        if old is None or rank[status] > rank[old['status']]:
            rows[row.get('nodeid')] = {'status': status, 'error': row.get('error') or ''}
    for nodeid in started:
        if nodeid not in finished:
            rows[nodeid] = {'status': 'ERROR', 'error': 'the shard stopped while this test ran (deadline or a hang)'}
    tests = []
    for nodeid, row in rows.items():
        file, classname, name = _module_class(nodeid)
        if file in selected:
            tests.append({'file': file, 'test': '::'.join(filter(None, (classname, name))), **row})
    return tests


def collection_results(log, selected):
    """{file: {'outcome': ..., 'count': items, 'error': text}} from public_test_guard's collection records.

    A selected file with no record was never collected (a crashed or stopped shard): file_results keeps it NOT_RUN.
    A clean record with 0 items is a real result (EMPTY), not a lost one.
    """
    wanted = set(selected)
    rows = {}
    try:
        lines = log.read_text().splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        path = row.get('collect')
        if not path:
            continue
        file = path if path.startswith('APP/') else 'APP/' + path.removeprefix('./')
        if file in wanted:
            rows[file] = {'outcome': row.get('outcome'), 'count': row.get('count', 0),
                          'error': row.get('error') or ''}
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--index', type=int, default=0)
    parser.add_argument('--count', type=int, default=None)
    parser.add_argument('--node', action='store_true')
    a = parser.parse_args()
    if a.count is None:
        a.count = 1 if a.node else 19
    root = Path(__file__).resolve().parents[1]
    result = {'kind': 'node' if a.node else 'pytest', 'shard': a.index,
              'selected': [], 'tests': [], 'files': [], 'exit_code': 1, 'error': ''}
    scratch = Path('/var/tmp/public-test-pytest')
    xml = root / 'result.xml'
    try:
        files, ids = requested(root)
        files = [p for p in files if p.endswith(('.mjs', '.js') if a.node else '.py')]
        selected = select(files, a.index, a.count, load_seconds())
        result['selected'] = selected
        progress = root / 'progress.jsonl'
        progress.unlink(missing_ok=True)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(root / 'APP'), str(root / 'ci'))),
                   TIANXIA_R4V_TEST_INTEGRITY_KEY_HEX=os.urandom(32).hex(),
                   PUBLIC_TEST_LIMIT_S=str(TEST_LIMIT_S), PUBLIC_TEST_PROGRESS=str(progress))
        command = (['node', '--test', '--test-reporter=junit', '--test-reporter-destination=' + str(xml)]
                   if a.node else [sys.executable, '-m', 'pytest', '-q', '-p', 'public_test_guard', '--durations=25',
                                  '--continue-on-collection-errors',   # one file failing at import never erases a shard
                                  '--basetemp=' + str(scratch), '--junitxml=' + str(xml)])
        result['exit_code'] = 0
        # Node JUnit does not consistently provide source filenames. One
        # process per file preserves attribution for every nested testcase.
        groups = [[p] for p in selected] if a.node else ([selected] if selected else [])
        seconds = {}     # measured JUnit seconds per selected file (a file with no report records None)
        for group in groups:
            xml.unlink(missing_ok=True)
            try:
                code = subprocess.call([*command, *(a for p in group for a in ids.get(p, [p.removeprefix('APP/')]))],
                                       cwd=root / 'APP', env=env,
                                       timeout=NODE_FILE_LIMIT_S if a.node else SHARD_DEADLINE_S)
            except subprocess.TimeoutExpired:
                code = 124
                if a.node:              # one hung file must not cost the job (6 public node files hung 2026-10-20)
                    xml.unlink(missing_ok=True)
                    result['tests'].append({'file': group[0], 'test': group[0].removeprefix('APP/'), 'status': 'ERROR',
                                            'error': f'TestTimeout: node --test still running after {NODE_FILE_LIMIT_S} s'})
                    result['exit_code'] = result['exit_code'] or code
                    continue
                result['error'] = f'pytest stopped at the {SHARD_DEADLINE_S // 60}-min shard deadline'
            result['exit_code'] = result['exit_code'] or code
            if not a.node and not xml.exists():
                tests = progress_results(progress, group)
                result['tests'].extend(tests)
                result['error'] = ((result['error'] or 'Test process produced no JUnit report')
                                   + f'; {len(tests)} result(s) from the progress log')
                continue
            if xml.exists():
                tests = junit_results(xml, group)
                if a.node:
                    for test in tests:
                        test['file'] = group[0]
                result['tests'].extend(tests)
                for file, took in junit_seconds(xml, group, group[0] if a.node else None).items():
                    seconds[file] = seconds.get(file, 0.0) + took
            else:
                result['error'] = 'Test process produced no JUnit report'
        collected = {} if a.node else collection_results(progress, selected)
        result['files'] = file_results(selected, result['tests'], result['exit_code'], seconds, set(ids), collected)
        # A NOT_RUN row prints NOT_RUN (rerun, not red); FAIL/ERROR prints FAILED only when the runner did not
        # already name the red ids/errors: node writes JUnit only, and a crashed/stopped pytest writes no JUnit.
        not_run = False
        for row in result['files']:
            if row['status'] == 'NOT_RUN':
                not_run = True
                print('NOT_RUN', row['file'].removeprefix('APP/'), flush=True)
            elif row['status'] in ('FAIL', 'ERROR') and (a.node or not xml.exists()):
                print('FAILED', row['file'].removeprefix('APP/'), flush=True)
        # The pipe reads only a failed job's log: a shard with a NOT_RUN file must not exit 0, or it is never rerun.
        if not_run and result['exit_code'] == 0:
            result['exit_code'] = 1
        # pytest 5 ("no tests collected") is clean only when every selected file was collected and empty.
        if not a.node and result['exit_code'] == 5 and result['files'] and all(
                row['status'] == 'EMPTY' for row in result['files']):
            result['exit_code'] = 0
        if result['error'] and not result['exit_code']:
            result['exit_code'] = 1
    except Exception as exc:
        result['error'] = first_line(str(exc))
        result['exit_code'] = 1
    finally:
        (root / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
        if not a.node:
            shutil.rmtree(scratch, ignore_errors=True)
    return result['exit_code']


if __name__ == '__main__':
    raise SystemExit(main())
