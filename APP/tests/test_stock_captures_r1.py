"""Six stock captures: this checkout against its replay base, byte for byte.

The base arm used to run in a second, externally supplied checkout
(``A2GTRA2_STOCK_BASELINE_APP``). It now runs through the shared replay
harness: ``tests.wall_height_stock_capture`` loads the base revision's
APP blobs for the base arm and the working tree for the head arm, and
``tests.replay_base`` resolves the base (the merge-base with mainline,
or the exact pin a release/public run supplies). No second checkout and
no repository-history reads in this file are needed; the seeds, the
strict encoded equality and the per-seed report are unchanged.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.replay_assertions import assert_replay_equal
from tests.replay_base import replay_base_or_skip

APP = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    'seed', ['LOCK5-A', 'LOCK5-B', 'LOCK5-C', 'GATE4-TEST', 'GATE4-AN-1', 'GATE4-LEE'])
def test_stock_capture(tmp_path, seed):
    base = replay_base_or_skip()
    captures = []
    for label in ('base', 'head'):
        command = [sys.executable, '-m', 'tests.wall_height_stock_capture',
                   str(tmp_path / label), seed]
        if label == 'base':
            command.append(base)
        result = subprocess.run(command, cwd=APP,
                                env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
                                capture_output=True, text=True, timeout=900)
        assert result.returncode == 0, result.stderr[-3000:]
        captures.append(json.loads(result.stdout.splitlines()[-1]))
    encoded = [json.dumps(c, sort_keys=True, separators=(',', ':')).encode() for c in captures]
    report = {'seed': seed, 'base': base, 'identical': encoded[0] == encoded[1],
              'base_sha256': hashlib.sha256(encoded[0]).hexdigest(),
              'head_sha256': hashlib.sha256(encoded[1]).hexdigest()}
    (tmp_path / (seed + '.json')).write_text(json.dumps(report, indent=2) + '\n')
    assert_replay_equal(encoded[0], encoded[1], report)
