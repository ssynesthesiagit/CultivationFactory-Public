"""One roll-modifier record: amount, scope, consume mode and expiry (ROLLMOD1).

The printed text each case uses is read from its Bible line, so the record's shape follows the
rulebook rather than a copy of it in the test. The real table case compiles the Instrument of Qi
feature and drives Resonant Note through TabletopService, then cold-reloads the saved fight.
"""
import importlib
import re
from pathlib import Path

from combat.ext.roll_modifiers import ROLL_RECORD, roll_modifiers
from tests import hunt36_support as H
from tests.h1_support import ME, duel

R = importlib.import_module("tests.r1i_service_support")

BIBLE = Path(__file__).resolve().parents[1] / "authority" / "bible"


def clause(path, needle, *, after=None):
    """The one Bible line that prints a clause, so every case names its source."""
    text = (BIBLE / path).read_text().splitlines()
    if after is not None:
        matches = [index for index, line in enumerate(text) if after in line]
        assert matches, (path, after)
        # The named section is the heading, not an earlier table-of-contents or progression
        # line that also names it (CL3 appears in Sound Cultivator's progression first).
        start = next((index for index in matches if text[index].startswith("#")), matches[0])
        # One printed clause lives in one heading's section: stop at the next heading so a
        # needle shared with a later ability cannot match twice.
        end = next((index for index in range(start + 1, len(text)) if text[index].startswith("#### ")),
                   len(text))
        text = text[start:end]
    lines = [line for line in text if needle in line]
    assert len(lines) == 1, (path, needle, lines)
    return lines[0]


def held(engine, creature, data, source="test:record"):
    engine._apply_condition(creature, ROLL_RECORD, source, creature.entity_id,
                            expires_on="UNTIL_REMOVED", data={"scope": {}, "expires": "", **data})


def test_next_attack_penalty_applies_once_and_survives_a_table_commit_and_reload(tmp_path):
    line = clause("03_paths_and_subpaths/02_qi_cultivation_subpaths.md", "next attack roll",
                  after="CL3 — Instrument of Qi")
    penalty = re.search(r"subtract `(\d+d\d+)`", line).group(1)
    assert "next attack roll" in line and "start of your next turn" in line
    combat, table, mid, _send, commit = R.fixture(
        tmp_path, ["tianxia.subpath.qi.sound_cultivator.feature.instrument_of_qi"], owner_dc=50, foe_score=1)
    commit(R.candidate(table, mid, "Instrument of Qi: Psychic", target=R.FOE))

    # The table's next read after a restart: a cold reload of the committed fight.
    engine = R.reload(tmp_path, mid)
    foe = engine.state.actors[R.FOE]
    records = [c for c in foe.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(records) == 1
    assert records[0].data["roll"] == "attack"
    assert records[0].data["amount"] == f"-{penalty}"
    assert records[0].data["consume"] == "next"

    first = roll_modifiers(engine, foe, "attack")
    assert len(first) == 1 and first[0]["amount"] <= -1
    assert not [c for c in foe.conditions.values() if c.condition_id == ROLL_RECORD]
    assert roll_modifiers(engine, foe, "attack") == []


def test_held_modifier_applies_while_held_and_stops_when_released():
    line = clause("02_aspects_of_the_dao/70_stars.md", "Cold Star Mantle")
    assert "+PB" in line.replace("**", "").replace("`", "") and "per turn" in line
    engine = duel([])
    holder = engine.state.actors[ME]
    held(engine, holder, {"roll": "damage", "amount": "pb", "consume": "held",
                          "damage_types": ["radiant", "force", "cold"], "once_per_turn": "cold_star_mantle"})
    assert [row["amount"] for row in roll_modifiers(engine, holder, "damage", damage_type="cold")] == [holder.proficiency_bonus]
    # The per-turn gate is spent, but the record is still held: a later turn reads it again.
    assert roll_modifiers(engine, holder, "damage", damage_type="cold") == []
    holder.turn_flags.clear()
    assert [row["amount"] for row in roll_modifiers(engine, holder, "damage", damage_type="cold")] == [holder.proficiency_bonus]
    assert roll_modifiers(engine, holder, "damage", damage_type="fire") == []
    engine._remove_condition(holder, ROLL_RECORD, "test:record")
    assert roll_modifiers(engine, holder, "damage", damage_type="cold") == []


def test_source_scoped_save_disadvantage_applies_only_against_that_source():
    line = clause("01_cultivators_handbook/06_spirit_awakening.md", "Opened Spirit")
    assert "Disadvantage" in line and "INT, WIS, or CHA save" in line
    engine = duel([])
    holder = engine.state.actors[ME]
    for source, scope in (("tianxia.path.spirit_awakening.feature.mind_spike", "tianxia.path.spirit_awakening"),
                          ("tianxia.talent.fire.white_hot_focus", "tianxia.talent.fire")):
        held(engine, holder, {"roll": "save", "mode": "DISADVANTAGE", "consume": "next",
                              "scope": {"source": scope}}, source=source)
    got = roll_modifiers(engine, holder, "save", "tianxia.path.spirit_awakening.feature.mind_spike")
    assert [row["mode"] for row in got] == ["DISADVANTAGE"]
    remaining = [c for c in holder.conditions.values() if c.condition_id == ROLL_RECORD]
    assert len(remaining) == 1 and remaining[0].source_definition_id == "tianxia.talent.fire.white_hot_focus"


def _cast_on(combat, table, mid, name, actor):
    """Commit an action, choosing the option that can affect the actor itself."""
    menu = table.state(mid)["menu"]
    group = next(g for g in menu["actions"] if name in g["label"])
    option = next(o for o in group["options"] if not o.get("target_ids") or actor in o["target_ids"])
    return H.send(combat, table, mid, option["candidate_id"])


def test_held_damage_bonus_reaches_the_damage_caller_once_per_turn(tmp_path):
    line = clause("02_aspects_of_the_dao/70_stars.md", "Cold Star Mantle")
    assert "PB" in line and "per turn" in line
    # Two Force packets in one activation (the mantle resists Cold, not Force): the real damage
    # path reads the held record for the first and the per-turn gate leaves the second alone.
    combat, table, mid = H.fight(
        tmp_path, ["tianxia.talent.stars.cold_star_mantle"], primary="Stamina", foe_ac=1,
        effects=[{"type": "damage", "flat": 5, "damage_types": ["force"], "applies_to": "self"},
                 {"type": "damage", "flat": 7, "damage_types": ["force"], "applies_to": "self"}])
    H.turn(combat, table, mid)
    _cast_on(combat, table, mid, "Cold Star Mantle", H.LEFT)
    engine = H.reload(combat, mid)
    left = engine.state.actors[H.LEFT]
    pb, before = left.proficiency_bonus, left.current_hp
    H.act(combat, table, mid, "Test setup")
    after = H.reload(combat, mid).state.actors[H.LEFT].current_hp
    assert before - after == (5 + pb) + 7


def test_empty_strike_disadvantage_waits_for_a_possession_save(tmp_path):
    line = clause("03_paths_and_subpaths/01_body_refining_subpaths.md",
                  "Disadvantage on its next saving throw", after="CL6 - Empty Strike")
    assert "possession" in line and "forced transformation" in line and "soul-affecting" in line
    combat, table, mid = H.fight(
        tmp_path, ["tianxia.subpath.body.kukishin.feature.empty_strike"], primary="Stamina", foe_ac=1,
        right_effects=[
            {"type": "save", "ability": "WIS", "dc": 1, "applies_to": "self", "save_categories": ["ordinary"],
             "on_fail": [], "on_success": []},
            {"type": "save", "ability": "WIS", "dc": 1, "applies_to": "self", "save_categories": ["possession"],
             "on_fail": [], "on_success": []}])
    H.turn(combat, table, mid)
    menu = table.state(mid)["menu"]
    group = next(g for g in menu["actions"] if "Unarmed Strike" in g["label"])
    attack = next(o["candidate_id"] for o in group["options"] if H.RIGHT in o.get("target_ids", ()))
    H.send(combat, table, mid, attack, pick=lambda option: "possession" in option["label"].lower())
    assert any(c.condition_id == ROLL_RECORD
               for c in H.reload(combat, mid).state.actors[H.RIGHT].conditions.values())
    H.act(combat, table, mid, "end")
    H.act(combat, table, mid, "Test setup")
    engine = H.reload(combat, mid)
    saves = [roll for roll in engine.rolls if str(roll.reason).startswith("SAVE") and roll.actor_id == H.RIGHT]
    assert [roll.mode for roll in saves[-2:]] == ["NORMAL", "DISADVANTAGE"]
    assert not any(c.condition_id == ROLL_RECORD
                   for c in engine.state.actors[H.RIGHT].conditions.values())
