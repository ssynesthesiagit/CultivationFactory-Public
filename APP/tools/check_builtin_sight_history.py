#!/usr/bin/env python3
"""Audit a *historical* builtin map compiler against today's physical-art manifest.

Run from APP: python tools/check_builtin_sight_history.py --compiler-revision REV [--json].

This is the one place that reads a past revision out of Git: REV's
combat/tabletop.py is loaded into an isolated module (never replacing a
production module or writing a second checkout) and handed to the same audit
as tools/check_builtin_sight.py, so the two never disagree about the manifest,
the marker probe or the exit code.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import types

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from tools.check_builtin_sight import audit_maps, report  # noqa: E402


def historical_compiler(revision):
    """REVISION's map compiler, read from Git into a module of its own."""
    original = types.ModuleType('combat._sight_audit_baseline')
    original.__package__ = 'combat'
    code = subprocess.check_output(['git', 'show', revision + ':APP/combat/tabletop.py'], cwd=APP, text=True)
    exec(compile(code, revision + ':APP/combat/tabletop.py', 'exec'), original.__dict__)
    return original.to_battlefield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--compiler-revision', required=True,
                        help='Compare a historical map compiler to the current physical-art manifest')
    args = parser.parse_args()
    return report(audit_maps(compiler=historical_compiler(args.compiler_revision)), args.json)


if __name__ == '__main__':
    raise SystemExit(main())
