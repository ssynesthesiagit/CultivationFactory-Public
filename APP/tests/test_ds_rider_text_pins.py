"""Demon Seed GM reminders reach the committed fight log clean, with their printed rules intact.

The expected rule for each reminder is derived from the authority record the engine
loads (``kept_rule`` below), not copied into this file: the log filter must carry
every reminder's own rule through, and the raw event keeps the reviewed text.
"""
import json
from pathlib import Path

from tests.hunt15_support import LEFT, act, fight, reload, turn

REMINDER_PREFIX = ("River Keeper's Test setup: additional effect reminder. "
                   "Resolve only effects that the recorded outcomes have not already applied. Rule reminder:")


def kept_rule(rider: str) -> str:
    """The printed rule a reminder has to keep, read from the authority the engine loaded.

    The provenance note the reviewed row keeps beside the printed text is not the rule, and the card's own " ... " gap
    is written closed up by the log filter. This derives each reminder's own rule, so the filter check covers both
    reminders without pasting prose.
    """
    body = rider.split(" -- ")[0].strip().strip("'")
    return " ".join(body.split("...")[-1].split())


def test_hunt87_demon_seed_rider_is_clean_in_a_committed_table_feed(tmp_path):
    """hunt87 finding 1 at the level it showed: a reminder line in a played fight.

    A hand-played fight printed Demon Seed's reminder into the player's log naming
    the internal id ``condition:typed.stance.demon_seed`` and reporting that "the
    reaction/passive compiler ... has no generic precondition-on-condition hook".
    The row is read from the built authority the engine loads, so this fails if the
    data regresses, if the authority is not rebuilt, or if the log filter stops
    removing engine notes -- and it asserts the ruling survives, so deleting the
    reminder cannot pass. The raw event keeps the full text either way. Each
    reminder's kept rule is derived from its own rider above (the Overdraw saving
    throw, and Borrow the Monster's Shape's precondition with its GM story choice),
    so no printed sentence is copied here.
    """
    authority = json.loads((Path(__file__).resolve().parents[1] / "authority" /
                            "Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
    riders = authority["mechanics"]["TAL_DAEMONIC_CULTIVATION_DEMON_SEED"]["riders"]
    combat, table, mid = fight(tmp_path, ["POISON_BASE_DELIVER_THE_DOSE"],
                               effects=[{"type": "rider", "evidence": rider} for rider in riders])
    turn(table, mid, LEFT)
    assert act(table, mid, "Test setup")["status"] == "COMMITTED"
    engine = reload(combat, mid)
    assert [e.payload["rider"] for e in engine.events if e.event_type == "GM_RIDER"] == riders, (
        "the raw event must keep the reviewed text as evidence")
    lines = [row["summary"] for row in table.events(mid, 0)["events"] if row["event_type"] == "GM_RIDER"]
    assert len(lines) == 2, f"both Demon Seed reminders must reach the log, got {lines}"
    line = " ".join(lines)
    for junk in ("condition:typed", "compiler", "precondition-on-condition", "no generic"):
        assert junk not in line, f"engine note {junk!r} reached the player's fight log:\n{line}"
    # Each reminder must carry its own printed rule, not merely name the ability:
    # the Overdraw saving throw in the first, and Borrow the Monster's Shape's
    # precondition with its GM story choice in the second (its whole rider, since
    # it carries no provenance tail).
    for rider in riders:
        assert kept_rule(rider) in line, (
            f"the rule the GM is asked to apply is gone:\n{line}")
    for summary in lines:
        assert summary.startswith(REMINDER_PREFIX), summary
