"""Reviewed ability ports must coexist with the canonical rider authority."""
import json
from pathlib import Path

import pytest


def test_mercy_before_marrow_with_marrow_imported_first(tmp_path):
    """Import order cannot spend a rescue before an accepted nonlethal strike.

    Run the real table commit/reload regression with Marrow registered before
    automatic plug-in discovery, as another plug-in or test consumer may do.
    """
    import os
    import subprocess
    import sys

    result = subprocess.run([
        sys.executable, '-B', '-c',
        'from combat.ext import riders_metal; import pytest; '
        'raise SystemExit(pytest.main(__import__("sys").argv[1:]))',
        '-p', 'no:cacheprovider', '--basetemp=' + str(tmp_path / 'marrow-first'),
        '-q', '--tb=short',
        'tests/test_lock7_merciful.py::test_accepted_mercy_prevents_redundant_iron_marrow_save',
        'tests/test_lock7_merciful.py::test_accepted_mercy_covers_centerline_without_a_redundant_marrow_save',
    ], cwd=Path(__file__).resolve().parents[1],
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'),
        capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr










