"""Complete-byte cross-revision AI controls using the existing offline loader.

No engine patches, checkout copies, GUI, services, owner data or live matches.
The eight hunt29 controls are unaffected by hunt31; full event/roll/state bytes
must match, including the already-fixed Gravity payments in both revisions.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from hunt29_replay_compare import raw
from replay_assertions import assert_replay_equal


def compare(worktree, base, scratch):
    scratch.mkdir(parents=True, exist_ok=False)
    script = Path(__file__).with_name('hunt29_replay_compare.py')
    def run(revision, arm):
        result = subprocess.run([sys.executable, '-B', str(script), '--worker', str(worktree), revision, str(scratch), arm],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONHASHSEED': '0'}, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr[-6000:])
        return json.loads(result.stdout)
    try:
        run(base, 'create')
        old, new = run(base, 'base'), run('HEAD', 'head')
        rows = []
        for scenario, before in old['captures'].items():
            after = new['captures'][scenario]
            a, b = raw(before), raw(after)
            assert_replay_equal(a, b, scenario + ' unexpectedly changed')
            rows.append({'scenario': scenario, 'identical_bytes': True, 'sha256': hashlib.sha256(a).hexdigest(),
                         'bytes': len(a), 'events': len(before['events']), 'replay': 'PASS at both revisions'})
        return {'base': base, 'head': subprocess.check_output(['git', '-C', str(worktree), 'rev-parse', 'HEAD']).decode().strip(),
                'projection': 'Complete sorted compact JSON event/roll/state bytes; no excluded fields', 'controls': rows}
    finally:
        shutil.rmtree(scratch)


if __name__ == '__main__':
    print(json.dumps(compare(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])), indent=2))
