"""DMGREPLACE1: one general standing damage-dice override runs in fights.

The Bible is law: a printed "X damage becomes 6d12", "deal at least 1d10",
"change the d6s to d8s" is one rule -- while it lasts, the named damage
packet's dice are the printed ones. These tests read the printed line from
the Bible file and hold the engine to it:

- Fire-Sovereign Incarnation's "Ignite damage becomes 6d12" replaces the dice
  of Ignite's damage roll in a real fight (a typed damage_dice_override row,
  stored by its block handler, read by the one pure fold).
- Heavy Weapon Body's "change the extra damage dice from d6s to d8s" turns a
  d6 extra-damage packet into d8s through the same pure fold (its row is read
  from the typed authority, not written here).

The fight fixture scores every ability 14 (modifier +2) at CL 15
(Proficiency Bonus 4), which is what the compiled rows carry.
"""
import json
import re
from pathlib import Path
from types import SimpleNamespace

from combat.ext.damage_dice_override import encode, fold, payload
from combat.gate2_runtime_models import DiceSpec
from tests.worker2_support import FOE, OWNER, candidate, fixture, reload, settle, turn

ROOT = Path(__file__).resolve().parents[1]
BIBLE = json.loads((ROOT / "authority/typed_mechanics/rules_text.json").read_text(encoding="utf-8"))
AUTHORITY = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]

FIRE_SOVEREIGN = "tianxia.talent.fire.fire_sovereign_incarnation"
HEAVY_WEAPON_BODY = "tianxia.talent.gravity.heavy_weapon_body"


def _printed_dice(mechanic_id: str, phrase: str) -> tuple[int, int]:
    """The dice the Bible line prints ("Ignite damage becomes 6d12" -> (6, 12))."""
    line = next(text for text in BIBLE[mechanic_id].splitlines() if phrase in text)
    found = re.search(r"(\d+)d(\d+)", line)
    assert found, line
    return int(found.group(1)), int(found.group(2))


def _rolls(engine, actor_id: str) -> list[dict]:
    return [e.payload for e in engine.events if e.event_type == "DAMAGE_ROLLED" and e.actor_id == actor_id]


def test_fire_sovereign_replaces_ignite_damage_dice_in_a_fight(tmp_path):
    """"Ignite damage becomes 6d12": the attack's own damage roll carries the printed dice."""
    count, sides = _printed_dice(FIRE_SOVEREIGN, "Ignite damage becomes")
    combat, table, mid = fixture(
        tmp_path, ["FIRE_BASE_IGNITE", FIRE_SOVEREIGN], cl=15,
        ally_position={"x": 2, "y": 6}, foe_position={"x": 5, "y": 6}, seed="DMGREPLACE1")
    settle(table, mid, candidate(combat, mid, "Fire-Sovereign Incarnation").candidate_id)
    rolls: list[dict] = []
    for _attempt in range(6):
        settle(table, mid, candidate(combat, mid, "Ignite: Push Target", target=FOE).candidate_id)
        rolls = _rolls(reload(tmp_path, mid), OWNER)
        if rolls:
            break
        turn(table, mid, FOE)
        turn(table, mid, OWNER)
    assert rolls, "Ignite never rolled damage"
    expressions = [str(roll.get("expression", "")) for roll in rolls]
    assert any(expression.startswith(f"{count}d{sides}") for expression in expressions), expressions


def test_heavy_weapon_body_changes_extra_damage_dice_from_d6_to_d8():
    """"change the extra damage dice from d6s to d8s": the same fold resizes each die."""
    line = next(text for text in BIBLE[HEAVY_WEAPON_BODY].splitlines() if "d6s to d8s" in text)
    assert "d6s to d8s" in line
    row = AUTHORITY[HEAVY_WEAPON_BODY]["modifier"]["effects"][0]
    assert row["type"] == "damage_dice_override"
    data = payload(row)
    assert data["mode"] == "increase" and data["die_size"] == 8 and data["from_sides"] == 6
    actor = SimpleNamespace(entity_id="actor:test", conditions={}, modifiers={
        "m1": SimpleNamespace(target_field="damage_dice_override", operation="ADD", value=encode(data))})
    ctx = SimpleNamespace(engine=SimpleNamespace(typed_passive_rows={}), actor=actor,
                          action=SimpleNamespace(display_name="Weighted Strike"), source="action:test.weighted_strike",
                          numbers={"cl": 15, "pb": 4, "key_mod": 2})
    assert fold(ctx, DiceSpec(count=2, sides=6, modifier=0), {"type": "extra_damage"}, []) == DiceSpec(count=2, sides=8, modifier=0)
