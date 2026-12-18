"""Six full stock captures against this branch's fork point on main.

Reviewed geometry changes may record an exact old/new SHA-256 pair in
``fixtures/loslines_stock_baseline.json``. Updating that file requires lead
acceptance, fresh full captures and attribution of the first changed decision;
never regenerate expectations automatically from a failing run. A difference
that does not match an exact reviewed pair fails with its first difference.

Private integration gate: full stock captures read project Git history.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zlib

import pytest
from tests.ai_stock_audit import compare_capture, stock_evidence_dir
from tests.roll_receipt_projection import without_roll_explanations as _without_roll_explanations
from tests.replay_base import replay_base_or_skip
from tests.replay_assertions import assert_replay_equal
from tests.test_save_reload_equivalence import STOCK_SEEDS, _bytes_of, _first_difference

APP = Path(__file__).resolve().parents[1]
REVIEWED_CAPTURES = json.loads(
    (Path(__file__).parent / 'fixtures/loslines_stock_baseline.json').read_text()
)['captures']


def _matches_reviewed_capture(comparison):
    """Accept only equality or one complete, explicitly reviewed hash pair."""
    if comparison['base_sha256'] == comparison['head_sha256']:
        return True
    expected = REVIEWED_CAPTURES.get(comparison['seed'])
    return expected is not None and all(
        comparison[key] == expected[key] for key in ('base_sha256', 'head_sha256')
    )


@pytest.mark.parametrize('seed', STOCK_SEEDS)
def test_six_stock_captures_equal_main(tmp_path, seed):
    base = replay_base_or_skip()
    captures = []
    evidence = stock_evidence_dir(tmp_path.parent)
    evidence.mkdir(parents=True, exist_ok=True)
    for arm in ('base', 'head'):
        command = [sys.executable, '-m', 'tests.wall_height_stock_capture', str(tmp_path / arm), seed]
        if arm == 'base':
            command.append(base)
        result = subprocess.run(command, cwd=APP, env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
                                text=True, capture_output=True, timeout=600)
        assert result.returncode == 0, result.stdout[-1500:] + result.stderr[-4000:]
        capture = json.loads(result.stdout.splitlines()[-1])
        encoded = _bytes_of(capture).encode()
        (evidence / f'{seed}-{arm}.json').write_bytes(encoded)
        captures.append(capture)
    before, after = captures
    # Roll-reason receipts (mode_sources) are display-only metadata by design
    # (combat/roll_reasons.py docstring): they never resolve a roll. Only that key
    # is dropped; every roll mode, total, choice and state field is still compared
    # byte-for-byte. tests/test_roll_receipt_stock_projection.py proves the projection.
    projected = [_without_roll_explanations(c) for c in captures]
    projected_encoded = [_bytes_of(c).encode() for c in projected]
    comparison = {'seed': seed, 'base': base, 'identical': projected_encoded[0] == projected_encoded[1],
                  'base_sha256': hashlib.sha256(projected_encoded[0]).hexdigest(),
                  'head_sha256': hashlib.sha256(projected_encoded[1]).hexdigest(),
                  'first_difference': _first_difference(projected[0], projected[1]),
                  'ignored_field': 'mode_sources (display-only roll-reason receipts; see roll_receipt_projection.py)'}
    (evidence / f'{seed}-comparison.json').write_text(json.dumps(comparison, indent=2) + '\n')
    if not _matches_reviewed_capture(comparison):
        decision_paths = [evidence / f'{seed}-{arm}-decisions.json' for arm in ('base', 'head')]
        decisions = [json.loads(path.read_text()) for path in decision_paths] if all(
            path.exists() for path in decision_paths) else None
        # Older/synthetic captures may not supply journals. Diagnostics must
        # never replace the strict equality failure with a missing-file error.
        diagnostic = (compare_capture(seed, *projected, *decisions) if decisions is not None
                      else {'seed': seed, 'decision_evidence': 'missing'})
        (evidence / f'{seed}-diagnostic.json').write_text(json.dumps(diagnostic, indent=2) + '\n')
        print('STOCK_FIRST_DECISION ' + json.dumps(diagnostic, sort_keys=True))
        # Remote jobs retain their log, not their scratch directory. Preserve
        # the exact captures AND committed decisions there on failure, so a
        # reviewer can attribute a divergence instead of guessing from a menu
        # byte offset. Compression keeps the pair within the queue's log cap.
        bundle = {'seed': seed, 'captures': captures, 'decisions': decisions}
        encoded_bundle = base64.b64encode(zlib.compress(_bytes_of(bundle).encode())).decode('ascii')
        print('STOCK_CAPTURE_BUNDLE ' + encoded_bundle)
        assert_replay_equal(projected_encoded[0], projected_encoded[1],
                            {'seed': seed, 'first_difference': comparison['first_difference']})
    assert before['state']['terminal_result'] and after['state']['terminal_result']


@pytest.mark.parametrize('seed', STOCK_SEEDS)
def test_reviewed_baseline_accepts_only_the_exact_pair(seed):
    expected = REVIEWED_CAPTURES[seed]
    comparison = {'seed': seed, **expected}
    assert _matches_reviewed_capture(comparison)
    assert not _matches_reviewed_capture({**comparison, 'head_sha256': '0' * 64})
    assert not _matches_reviewed_capture({**comparison, 'base_sha256': '0' * 64})
    assert not _matches_reviewed_capture({**comparison, 'seed': 'unreviewed'})
    assert not _matches_reviewed_capture({
        **comparison, 'base_sha256': expected['head_sha256'],
        'head_sha256': expected['base_sha256'],
    })
    assert _matches_reviewed_capture({
        **comparison, 'base_sha256': expected['head_sha256'],
    })

