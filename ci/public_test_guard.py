"""pytest plugin for public CI shards: a per-test time limit and a progress log (2026-10-20).

sweep-20261020-full lost 6 of its first 12 pytest shards to the 90-minute job timeout. A cancelled job uploads nothing,
so every test in those shards went unreported, including the ones that had passed. With this plugin:
- a test still running after PUBLIC_TEST_LIMIT_S fails with TestTimeout and the shard carries on (SIGALRM in the
  main thread; a hang inside C code that the alarm cannot interrupt ends the process 120 s later, with every
  thread's stack on stderr);
- PUBLIC_TEST_PROGRESS records test starts, phase reports and a done marker after each completed protocol, so a
  killed shard can distinguish finished tests from interrupted ones (public_test_shard.progress_results), and one
  collection record per test file, so a file pytest collected nothing from is not mistaken for a lost result
  (public_test_shard.collection_results).
"""
import faulthandler
import json
import os
import signal

import pytest

LIMIT = float(os.environ.get('PUBLIC_TEST_LIMIT_S') or 0)
LOG = os.environ.get('PUBLIC_TEST_PROGRESS')


class TestTimeout(Exception):
    __test__ = False


def _alarm(signum, frame):
    raise TestTimeout(f'TestTimeout: still running after {LIMIT:.0f} s (public CI per-test limit; a hang?)')


def _log(row):
    if LOG:
        with open(LOG, 'a') as stream:
            stream.write(json.dumps(row) + '\n')


# Protocol exceptions are thrown at yield by a new-style wrapper.
@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    _log({'start': item.nodeid})
    old = None
    if LIMIT > 0:
        old = signal.signal(signal.SIGALRM, _alarm)
        signal.setitimer(signal.ITIMER_REAL, LIMIT)
        faulthandler.dump_traceback_later(LIMIT + 120, exit=True)
    try:
        result = yield
    finally:
        if LIMIT > 0:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)
            faulthandler.cancel_dump_traceback_later()
    _log({'done': item.nodeid})
    return result


def pytest_collectreport(report):
    """One record per collected test file: clean collection and its item count, or the collection error."""
    if not report.nodeid.endswith('.py'):
        return
    error = ''
    if report.failed and report.longrepr:
        lines = [line for line in str(report.longrepr).splitlines() if line.strip()]
        error = (lines[-1] if lines else '')[:500]
    _log({'collect': report.nodeid, 'outcome': report.outcome,
          'count': len(report.result or ()) if report.outcome == 'passed' else 0, 'error': error})


def pytest_runtest_logreport(report):
    if report.when == 'call' or report.outcome != 'passed':
        error = ''
        if report.failed and report.longrepr:
            lines = [line for line in str(report.longrepr).splitlines() if line.strip()]
            error = (lines[-1] if lines else '')[:500]
        _log({'nodeid': report.nodeid, 'when': report.when, 'outcome': report.outcome, 'error': error})
