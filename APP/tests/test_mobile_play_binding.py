"""Phone Node/DOM regressions through the pytest queue; fake transport, no browser/model.

One row per former wrapper file (SDMERGE31 folded the five mobile-play
wrappers into this table). Modes:
- "test": node --test --test-isolation=none --test-reporter=tap <mjs>
- "import": node --input-type=module -e 'await import(...); ...' (Node 18
  lacks --test-isolation=none; child-process isolation cannot report
  assertions in the lane sandbox)

The env-gated lane desktop diff audit from the former node wrapper stays in
test_mobile_play_node.py: its git-diff form is not a Node row, and its
git-show logic must not make this file private-only.
"""
import json
import subprocess
from pathlib import Path

import pytest

from tests.stateload1_node_support import require_runtime_assets

# (id, mode, mjs sources, require_runtime_assets first)
ROWS = [
    ("stored_binding", "test", ("mobile_play_binding.test.mjs",), False),
    ("control_preferences", "test", ("mobile_play_control_preferences.test.mjs",), True),
    ("control_recovery", "test", ("mobile_play_control_recovery.test.mjs",), False),
    ("deferred_control", "test", ("mobile_play_deferred_control.test.mjs",), True),
    ("memory", "test", ("mobile_play_memory.test.mjs",), False),
    ("node_and_desktop_guard", "import",
     ("mobile_play.test.mjs", "mobile_play_desktop_guard.test.mjs"), False),
]


@pytest.mark.parametrize("label,mode,sources,needs_assets", ROWS, ids=[r[0] for r in ROWS])
def test_mobile_play_stored_binding(capsys, label, mode, sources, needs_assets):
    if needs_assets:
        require_runtime_assets()
    here = Path(__file__).parent
    if mode == "import":
        script = "; ".join(f"await import({json.dumps((here / name).as_uri())})" for name in sources)
        cmd = ["node", "--input-type=module", "-e", script]
    else:
        cmd = ["node", "--test", "--test-isolation=none", "--test-reporter=tap",
               str(here / sources[0])]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    with capsys.disabled():
        print(result.stdout)
    assert result.returncode == 0, result.stdout + result.stderr
