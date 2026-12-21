from __future__ import annotations

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
CI_ROOT = REPOSITORY_ROOT / 'ci'
sys.path.insert(0, str(CI_ROOT))

import public_test_plan  # noqa: E402
import public_test_shard  # noqa: E402
from public_test_results import file_results, junit_seconds  # noqa: E402
from public_test_shard import load_seconds, pack, select  # noqa: E402



def files(n):
    return [f'APP/tests/test_{i:04d}.py' for i in range(n)]


def batch(n, seed=7, sigma=1.2):
    """Deterministic skewed costs (lognormal). sigma 1.0 keeps every file under the mean shard load at n=2144."""
    rng = random.Random(seed)
    return {p: round(rng.lognormvariate(4.0, sigma), 3) for p in files(n)}


class PackTests(unittest.TestCase):
    def test_union_equals_request_with_no_duplicates(self):
        request = files(301)
        for count in (1, 2, 7, 19, 80):
            shards = pack(request, count, batch(301))
            self.assertEqual(len(shards), count)
            flat = [p for shard in shards for p in shard]
            self.assertEqual(len(flat), len(set(flat)), count)
            self.assertEqual(sorted(flat), sorted(request), count)

    def test_select_matches_pack_for_each_index(self):
        request = files(120)
        seconds = batch(120)
        shards = pack(request, 9, seconds)
        for i in range(9):
            self.assertEqual(select(request, i, 9, seconds), shards[i])
        with self.assertRaises(ValueError):
            select(request, 9, 9, seconds)

    def test_deterministic_and_order_independent(self):
        request = files(200)
        seconds = batch(200)
        first = pack(request, 13, seconds)
        self.assertEqual(first, pack(request, 13, seconds))
        self.assertEqual(first, pack(list(reversed(request)), 13, seconds))

    def test_ties_go_to_lowest_index_and_path_order(self):
        # Equal costs: descending cost then path order, so the four files deal out round-robin.
        shards = pack(['APP/tests/b.py', 'APP/tests/a.py', 'APP/tests/d.py', 'APP/tests/c.py'], 2, {})
        self.assertEqual(shards, [['APP/tests/a.py', 'APP/tests/c.py'], ['APP/tests/b.py', 'APP/tests/d.py']])

    def test_largest_costs_spread_first(self):
        seconds = {'APP/tests/a.py': 100, 'APP/tests/b.py': 90, 'APP/tests/c.py': 80}
        shards = pack(list(seconds), 2, seconds)
        self.assertEqual(shards, [['APP/tests/a.py'], ['APP/tests/b.py', 'APP/tests/c.py']])

    def test_missing_file_takes_the_unrecorded_cost(self):
        # NR-0016: not the median recorded cost (25 here); new files' first runs average ~70 s
        known = {'APP/tests/a.py': 10, 'APP/tests/b.py': 20, 'APP/tests/c.py': 30, 'APP/tests/d.py': 1000}
        request = list(known) + ['APP/tests/new.py']
        priced = dict(known, **{'APP/tests/new.py': public_test_shard.UNRECORDED_S})
        self.assertEqual(pack(request, 3, known), pack(request, 3, priced))
        self.assertNotEqual(pack(request, 3, known), pack(request, 3, dict(known, **{'APP/tests/new.py': 25})))

    def test_no_known_costs_uses_equal_costs(self):
        self.assertEqual(pack(files(10), 3, {}), pack(files(10), 3, {p: 1.0 for p in files(10)}))

    def test_zero_cost_files_do_not_all_occupy_one_shard(self):
        # Rounded/skip-only JUnit timings can be zero. If this is removed,
        # 108 current zero-cost entries all occupy the first worker while
        # other workers perform no tests. Existing cost tests use >0 values.
        request = files(108)
        shards = pack(request, 5, {path: 0.0 for path in request})
        self.assertEqual([len(shard) for shard in shards], [22, 22, 22, 21, 21])
        self.assertEqual(sorted(path for shard in shards for path in shard), request)
        self.assertEqual(shards, pack(list(reversed(request)), 5, {path: 0.0 for path in request}))

    def test_lpt_balance_on_skewed_batch(self):
        seconds = batch(2144, sigma=1.0)
        shards = pack(files(2144), 80, seconds)
        loads = [sum(seconds[p] for p in shard) for shard in shards]
        mean = sum(loads) / len(loads)
        self.assertLessEqual(max(loads), 1.2 * mean)


class SecondsTests(unittest.TestCase):
    def test_load_seconds_validates_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / 'good.json'
            good.write_text(json.dumps({'APP/tests/a.py': 1.5, 'APP/tests/b.py': 3}))
            self.assertEqual(load_seconds(good), {'APP/tests/a.py': 1.5, 'APP/tests/b.py': 3.0})
            self.assertEqual(load_seconds(Path(tmp) / 'absent.json'), {})
            for bad in ('[]', '{"APP/tests/a.py": -1}', '{"APP/tests/a.py": "x"}', '{"APP/tests/a.py": true}'):
                path = Path(tmp) / 'bad.json'
                path.write_text(bad)
                with self.assertRaises(ValueError, msg=bad):
                    load_seconds(path)

    def test_junit_seconds_sums_per_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            xml = Path(tmp) / 'r.xml'
            xml.write_text(
                '<testsuite>'
                '<testcase classname="tests.test_a" name="t1" time="1.25"/>'
                '<testcase classname="tests.test_a" name="t2" time="2.75"/>'
                '<testcase classname="tests.test_b" name="t3" time="nan"/>'
                '</testsuite>')
            got = junit_seconds(xml, ['APP/tests/test_a.py', 'APP/tests/test_b.py'])
            # a case with unparseable time still attributes its file, at 0 seconds
            self.assertEqual(got, {'APP/tests/test_a.py': 4.0, 'APP/tests/test_b.py': 0.0})

    def test_node_single_file_counts_every_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            xml = Path(tmp) / 'r.xml'
            xml.write_text('<testsuite><testcase name="x" time="0.5"/><testcase name="y" time="0.25"/></testsuite>')
            self.assertEqual(junit_seconds(xml, ['APP/tests/t.mjs'], 'APP/tests/t.mjs'), {'APP/tests/t.mjs': 0.75})

    def test_file_results_records_seconds_and_unknown_when_not_run(self):
        rows = file_results(['APP/tests/a.py', 'APP/tests/b.py'],
                            [{'file': 'APP/tests/a.py', 'test': 't', 'status': 'PASS', 'error': ''}], 0,
                            {'APP/tests/a.py': 3.2104})
        self.assertEqual(rows[0], {'file': 'APP/tests/a.py', 'status': 'PASS', 'error': '', 'seconds': 3.21, 'whole': True})
        # no JUnit report: unknown (null), never 0 (Wang 2026-10-25: 0 made the unfinished files look free)
        self.assertEqual(rows[1], {'file': 'APP/tests/b.py', 'status': 'NOT_RUN', 'error': '', 'seconds': None, 'whole': False})

    def test_file_results_collection_records_separate_empty_lost_and_error(self):
        selected = ['APP/tests/empty.py', 'APP/tests/lost.py', 'APP/tests/lost_items.py', 'APP/tests/broken.py']
        collected = {'APP/tests/empty.py': {'outcome': 'passed', 'count': 0, 'error': ''},
                     'APP/tests/lost_items.py': {'outcome': 'passed', 'count': 3, 'error': ''},
                     'APP/tests/broken.py': {'outcome': 'failed', 'count': 0, 'error': 'ImportError: no module'}}
        rows = file_results(selected, [], 0, {}, (), collected)
        # a clean collection with no items is a result; no record (or items but no test rows) is still lost
        self.assertEqual([row['status'] for row in rows], ['EMPTY', 'NOT_RUN', 'NOT_RUN', 'ERROR'])
        self.assertEqual(rows[0]['seconds'], None)
        self.assertEqual(rows[3]['error'], 'ImportError: no module')

    def test_shard_pytest_exit_5_is_clean_only_when_every_selected_file_is_empty(self):
        for selected, expected_exit in ((['APP/tests/test_empty.py'], 0),
                                        (['APP/tests/test_empty.py', 'APP/tests/test_lost.py'], 5)):
            with self.subTest(selected=selected), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / 'ci').mkdir()
                (root / 'APP' / 'tests').mkdir(parents=True)
                for name in selected:
                    (root / name).write_text('')
                (root / 'PUBLIC_TEST_FILES.json').write_text(json.dumps(selected))

                def call(argv, **kw):                 # the guard logged one clean empty collection; pytest exits 5
                    (root / 'progress.jsonl').write_text(json.dumps(
                        {'collect': 'tests/test_empty.py', 'outcome': 'passed', 'count': 0, 'error': ''}) + '\n')
                    (root / 'result.xml').write_text('<testsuite/>')
                    return 5
                with mock.patch.object(public_test_shard, '__file__', str(root / 'ci' / 'public_test_shard.py')), \
                     mock.patch.object(public_test_shard.subprocess, 'call', side_effect=call), \
                     mock.patch.object(public_test_shard.shutil, 'rmtree'), \
                     mock.patch.object(public_test_shard, 'load_seconds', return_value={}), \
                     mock.patch.object(sys, 'argv', ['public_test_shard.py', '--index', '0', '--count', '1']):
                    public_test_shard.main()
                result = json.loads((root / 'result.json').read_text())
                self.assertEqual(result['exit_code'], expected_exit)
                self.assertEqual({row['file']: row['status'] for row in result['files']},
                                 {name: 'EMPTY' if name.endswith('test_empty.py') else 'NOT_RUN' for name in selected})

    def test_the_shard_records_the_seconds_it_measured(self):
        # The measured seconds reach result.json (they were collected and then dropped, so every file recorded 0).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'ci').mkdir()
            (root / 'APP' / 'tests').mkdir(parents=True)
            for name in ('test_a.py', 'test_b.py'):
                (root / 'APP' / 'tests' / name).write_text('')
            (root / 'PUBLIC_TEST_FILES.json').write_text(json.dumps(['APP/tests/test_a.py', 'APP/tests/test_b.py']))

            def call(argv, **kw):                         # pytest ran test_a only, then the shard stopped
                (root / 'result.xml').write_text(
                    '<testsuite><testcase classname="tests.test_a" name="t" time="2.5"/></testsuite>')
                return 1
            with mock.patch.object(public_test_shard, '__file__', str(root / 'ci' / 'public_test_shard.py')), \
                 mock.patch.object(public_test_shard.subprocess, 'call', side_effect=call), \
                 mock.patch.object(public_test_shard.shutil, 'rmtree'), \
                 mock.patch.object(public_test_shard, 'load_seconds', return_value={}), \
                 mock.patch.object(sys, 'argv', ['public_test_shard.py', '--index', '0', '--count', '1']):
                public_test_shard.main()
            rows = {r['file']: r['seconds'] for r in json.loads((root / 'result.json').read_text())['files']}
            self.assertEqual(rows, {'APP/tests/test_a.py': 2.5, 'APP/tests/test_b.py': None})

            # SHARDNOTRUN1: requested() qualifies Node UI tests under APP/static, but a plain static module is not one.
            (root / 'APP' / 'static' / 'x').mkdir(parents=True)
            (root / 'APP' / 'static' / 'x' / 'y.test.mjs').write_text('')
            (root / 'APP' / 'static' / 'x' / 'y.mjs').write_text('')
            (root / 'PUBLIC_TEST_FILES.json').write_text(json.dumps(['APP/static/x/y.test.mjs']))
            self.assertEqual(public_test_shard.requested_files(root), ['APP/static/x/y.test.mjs'])
            (root / 'PUBLIC_TEST_FILES.json').write_text(json.dumps(['APP/static/x/y.mjs']))
            with self.assertRaises(ValueError):
                public_test_shard.requested_files(root)


    def test_only_a_file_asked_whole_whose_cases_ran_is_priced_whole(self):
        # FILESECS20261109 (Ino 2026-11-09): the 11-09 refresh priced test_auto13_weather.py at 1.29 s (main: 2460.6 s),
        # one of 94 slow files 20x+ too cheap, from runs that asked a few test ids or stopped at a collection error.
        # Rule 17: (a) breaks if an id-narrowed or errored file's seconds are marked whole (the builder would price it);
        # (b) the test above has neither; (c) changes with file_results/the shard's request.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'ci').mkdir()
            (root / 'APP' / 'tests').mkdir(parents=True)
            names = ('test_a.py', 'test_ids.py', 'test_broken.py')
            for name in names:
                (root / 'APP' / 'tests' / name).write_text('')
            (root / 'PUBLIC_TEST_FILES.json').write_text(json.dumps([f'APP/tests/{n}' for n in names]))
            (root / 'PUBLIC_TEST_REQUEST.txt').write_text(
                'APP/tests/test_a.py\nAPP/tests/test_broken.py\nAPP/tests/test_ids.py::test_one\n')
            ran = []

            def call(argv, **kw):
                ran.extend(argv)
                (root / 'result.xml').write_text(
                    '<testsuite><testcase classname="tests.test_a" name="t" time="2.5"/>'
                    '<testcase classname="tests.test_ids" name="test_one" time="0.5"/>'
                    '<testcase classname="tests.test_broken" name="" time="0.01"><error message="ImportError"/></testcase>'
                    '</testsuite>')
                return 1
            with mock.patch.object(public_test_shard, '__file__', str(root / 'ci' / 'public_test_shard.py')), \
                 mock.patch.object(public_test_shard.subprocess, 'call', side_effect=call), \
                 mock.patch.object(public_test_shard.shutil, 'rmtree'), \
                 mock.patch.object(public_test_shard, 'load_seconds', return_value={}), \
                 mock.patch.object(sys, 'argv', ['public_test_shard.py', '--index', '0', '--count', '1']):
                public_test_shard.main()
            rows = {r['file']: (r['status'], r['whole']) for r in json.loads((root / 'result.json').read_text())['files']}
            self.assertIn('tests/test_ids.py::test_one', ran)
            self.assertEqual(rows, {'APP/tests/test_a.py': ('PASS', True), 'APP/tests/test_ids.py': ('PASS', False),
                                    'APP/tests/test_broken.py': ('ERROR', False)})


class PlanTests(unittest.TestCase):
    def test_full_run_allocates_only_nonempty_python_shards(self):
        # A full snapshot can contain fewer Python files than MAX_SHARDS.
        # Empty jobs cost runner startup without covering any test. The
        # expected artifacts must still name every populated shard exactly.
        node = ['APP/tests/view.test.mjs']
        for full in (False, True):
            plan = public_test_plan.build_plan(node, full=full, seconds={})
            self.assertEqual(plan['count'], 0)
            self.assertEqual(plan['matrix']['include'], [])
            self.assertEqual(public_test_plan.planned_artifacts(plan),
                             {('node', i) for i in range(plan['node_count'])})
        request = files(2)
        plan = public_test_plan.build_plan(request + node, full=True, seconds={})
        self.assertEqual(plan['count'], len(request))
        self.assertEqual(sorted(p for shard in pack(request, plan['count'], {}) for p in shard), request)

    def test_plan_needs_node_follows_packed_shards(self):
        request = files(40)
        seconds = batch(40)
        plan = public_test_plan.build_plan(request, full=False, seconds=seconds)
        shards = pack(request, plan['count'], seconds)
        self.assertEqual([e['needs_node'] for e in plan['matrix']['include']], [bool(s) for s in shards])
        self.assertTrue({('pytest', i) for i in range(plan['count'])} <= public_test_plan.planned_artifacts(plan))

        # A listed Node-dependent file marks exactly its packed shard.
        plan = public_test_plan.build_plan(request, seconds=seconds, node_files=[request[1]])
        self.assertEqual([e['needs_node'] for e in plan['matrix']['include']], [request[1] in s for s in shards])


class UnknownSeconds(unittest.TestCase):
    def test_files_with_no_seconds_are_spread_not_stacked(self):
        # Files a shard timeout left NOT_RUN have no seconds (unknown): packed at the median, one per shard.
        measured = {p: float(10 + i) for i, p in enumerate(files(8))}
        slow = [f'APP/tests/slow_{i}.py' for i in range(4)]
        shards = pack(list(measured) + slow, 4, measured)
        self.assertEqual(sorted(sum(p in shard for p in slow) for shard in shards), [1, 1, 1, 1])


if __name__ == '__main__':
    unittest.main()
