"""Run one paid Quench through the service under the current interpreter and print the persisted result.

Used by test_blacksmith_no_assert_side_effects.py with ``python -O`` (asserts stripped), so every check here is
explicit data, never an assert.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from combat.ext.blacksmith_forge import mark_count  # noqa: E402
from tests.worker2_support import fixture, reload, OWNER, FOE  # noqa: E402
from tests.test_a2_blacksmith_second_pass import QUENCH, die, setup, declare, press  # noqa: E402


class _Patch:
    def setitem(self, mapping, key, value):
        mapping[key] = value


def main():
    tmp = Path(tempfile.mkdtemp(prefix="blacksmith-opt-", dir=sys.argv[1] if len(sys.argv) > 1 else None))
    die(_Patch())
    combat, table, mid = fixture(tmp, [QUENCH], bundle_transform=setup(3))
    declare(combat, table, mid, "weapon")
    before = combat._load_session(mid).engine.state.actors[FOE].current_hp
    press(combat, table, mid, "Sword", FOE, picks={"choice:needle.blacksmith_quench": ["quench"]})
    e = reload(tmp, mid)
    print(json.dumps({
        "optimize": sys.flags.optimize,
        "marks": mark_count(e.state.actors[OWNER], OWNER),
        "reaction_available": e.state.actors[OWNER].reaction_available,
        "foe_damaged": e.state.actors[FOE].current_hp < before,
        "quench_resolved": sum(x.source_definition_id == QUENCH and x.event_type == "REACTION_RESOLVED" for x in e.events),
    }))


if __name__ == "__main__":
    main()
