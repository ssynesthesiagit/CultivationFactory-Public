"""AUDIT3 printed-text data fixes: the confirmed typed-data mismatches now carry the printed value.

Each test names the printed rule it holds the data to, so a regression says which
printed sentence the typed record has stopped matching.

Three levels are used, and the difference matters:

* **Executed** -- a character owning the ability is put in a real duel
  (``tests.h1_support.duel``), the dice are scripted, and the ability is taken
  from the menu.  This is the level the two claims that are about *behaviour*
  are held to: that Myriad-Venom Sovereign actually spends its 10 Qi and is
  refused when the Qi is short, and that Sword Array Field actually rolls 3d8
  below CL17 and 4d8 at CL17.  A cost that is stored but never charged, or a
  CL table the executor ignores, fails here.
* **Compiled action** -- ``combat.factory_compiler.compile_character`` output is
  inspected.  Used for the header fields (range, area), which are what the
  table measures a target with.
* **Record data** -- only for text a player reads that the engine does not
  charge (a pill's refinement cost).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from combat.factory_compiler import RESOURCE_IDS, compile_character
from factory_authoring.typed_mechanics import dice_for_cl
from tests.h1_support import FOE, ME, duel, give, ready, script, sheet, use

ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))

QI = "tianxia.subpath.qi"
VENOM = f"{QI}.venomous_poison_cultivator.feature"
SWORDS = f"{QI}.ten_thousand_sword_array_cultivator.feature"
YINYANG = f"{QI}.yin_yang_cultivator.feature"

def _record(record_id: str) -> dict:
    return AUTHORITY["mechanics"][record_id]


def _compiled(record_id: str, *, cl: int = 17) -> dict:
    """The action a character owning ``record_id`` actually gets, or a failure explaining why not.

    This is the level the bug was reported at: what the engine hands the player.
    """
    doc = sheet([record_id], cl=cl, primary="Stamina")
    doc["ability_scores_and_statistics"]["hit_points"]["maximum"] = 1000
    bundle = compile_character(doc, actor_id="actor:test.audit_printed_text_fixes")
    actions = [action for action in (bundle.get("action_catalog") or [])
               if record_id in json.dumps(action, default=str)]
    assert actions, (
        f"{record_id} compiled to no action at CL{cl}, so it cannot be checked at the action level. "
        f"Diagnostics: {json.dumps(bundle.get('diagnostics'), default=str)}."
    )
    return next(action for action in actions if not action["display_name"].startswith("Command "))  # not a summon's own button


def _typed(action: dict) -> dict:
    return (action.get("parameters") or {}).get("typed") or {}


def _walk_rows(rows: list) -> list[dict]:
    """Every nested effect row, so a check does not depend on list depth."""
    found: list[dict] = []
    for row in rows or []:
        if isinstance(row, dict):
            found.append(row)
            for value in row.values():
                if isinstance(value, list):
                    found.extend(_walk_rows(value))
    return found


# ------------------------------------------------------- execution: a real duel, real dice


def _button(engine, ability_name: str):
    """The menu button the engine offers for ``ability_name``, or None.

    The engine appends the aimed-at square to the label ("Sword Array Field at
    6,6"), so the button is matched on the ability's printed name and the
    candidate's own destination is handed back to the engine.
    """
    return next((c for c in engine.legal_candidates()
                 if c.actor_id == ME and c.display_name.startswith(ability_name)), None)


def _at_table(record_id: str, *, cl: int, qi: int, seed: str = "AUDIT3"):
    """``record_id``'s owner standing at the table with exactly ``qi`` Qi, turn open."""
    engine = duel([record_id], cl=cl, primary="Qi", seed=seed)
    give(engine, ME, qi=qi)
    ready(engine)
    return engine


def _rolls(events) -> list[dict]:
    return [e.payload for e in events if e.event_type == "DAMAGE_ROLLED"]


def test_myriad_venom_sovereign_spends_ten_qi_when_it_is_actually_used():
    """"**Cost:** 10 Qi" -- the Qi has to leave the pool, not just sit in the record.

    The ability is taken from a real duel menu, so this fails if the compiled
    cost is dropped, if the resource is wired to the wrong pool, or if the
    engine stops charging the action at all.
    """
    record_id = f"{VENOM}.myriad_venom_sovereign"
    engine = _at_table(record_id, cl=10, qi=10)
    button = _button(engine, "Myriad-Venom Sovereign")
    assert button is not None, "with 10 Qi the ability should be offered on the menu"

    events = use(engine, button.display_name)

    assert engine.state.actors[ME].resources[RESOURCE_IDS["qi"]] == 0
    assert [(e.payload.get("resource_id"), e.payload.get("amount")) for e in events
            if e.event_type == "RESOURCE_SPENT"] == [
                (RESOURCE_IDS["qi"], 10), (f"resource:uses.{button.source_definition_id.split('#')[0]}", 1)]
    assert not engine.state.actors[ME].action_available, "using the action should spend the action itself"


def test_myriad_venom_sovereign_is_refused_when_the_ten_qi_are_not_there():
    """The same cost, seen from the other side: one Qi short, the action is not playable.

    This is the half of the claim that a stored-cost assertion cannot see --
    a cost the engine records but does not enforce would still let the player
    cast it for free.
    """
    record_id = f"{VENOM}.myriad_venom_sovereign"
    engine = _at_table(record_id, cl=10, qi=9)

    assert _button(engine, "Myriad-Venom Sovereign") is None, (
        "at 9 Qi the ability must not be offered; the printed cost is 10 Qi"
    )
    assert engine.state.actors[ME].resources[RESOURCE_IDS["qi"]] == 9
    assert engine.state.actors[ME].action_available, "being unable to pay must not burn the turn's action"


@pytest.mark.parametrize("cl, dice_expression, damage", [
    (10, "3d8+0", 24),
    (16, "3d8+0", 24),
    (17, "4d8+0", 32),
])
def test_sword_array_field_rolls_3d8_below_cl17_and_4d8_at_cl17(cl: int, dice_expression: str, damage: int):
    """"**Failed Save:** `3d8` ... Damage becomes `4d8` at CL17." -- the dice the engine actually rolls.

    The save is forced to fail (a scripted 1 against DC 16) and every damage
    die is scripted to 8, so 3d8 lands 24 and 4d8 lands 32.  The asserted
    ``expression`` is the engine's own dice string, so this fails if the CL
    table stops reaching the roller -- not merely if the record changes.
    """
    record_id = f"{SWORDS}.sword_array_field"
    engine = _at_table(record_id, cl=cl, qi=5)
    foe_pos = engine.state.actors[FOE].position
    button = next(
        (c for c in engine.legal_candidates()
         if c.actor_id == ME and c.display_name.startswith("Sword Array Field")
         and c.destination == foe_pos),
        None,
    )
    assert button is not None, f"the 5 Qi action should be offered at CL{cl}"

    # Printed clock: "when it enters for the first time during a turn or starts there" (no save on cast).
    cast_events = use(engine, button.display_name)
    assert [e for e in cast_events if e.event_type == "SAVE_ROLLED"] == []
    assert any(z.active and foe_pos in z.affected_cells for z in engine.state.zones.values())

    # d20 = 1 (a failed save) when the foe starts its turn in the field, then one scripted 8 per damage die.
    script(engine, [1, *([8] * (4 if cl >= 17 else 3))])
    events = use(engine, "End turn")

    saves = [e.payload for e in events if e.event_type == "SAVE_ROLLED"]
    assert [s["success"] for s in saves] == [False], f"the save was meant to fail, got {saves}"
    assert [r["expression"] for r in _rolls(events)] == [dice_expression]
    assert [e.payload["hp_damage"] for e in events if e.event_type == "DAMAGE_COMMITTED"] == [damage]


# ------------------------------------------------------- the costs that were never charged


def test_printed_qi_cost_is_charged_on_the_compiled_action():
    """"**Cost:** 10 Qi" -- the ability was free in the engine because the record dropped the cost.

    Checked on the compiled action, i.e. the cost the player is actually asked
    to pay, not only on the stored record.
    """
    record_id, qi = f"{VENOM}.myriad_venom_sovereign", 10
    assert _record(record_id)["cost"] == [[{"resource": "qi", "amount": qi, "amount_formula": None}]]
    charged = [amount for resource, amount in _compiled(record_id)["costs"]
               if resource == RESOURCE_IDS["qi"]]
    assert charged == [qi], f"expected the compiled action to charge {qi} Qi, got {charged}"
    palm = _compiled(f"{YINYANG}.balanced_flow")  # Restorative Palm: "**Action**", "**Cost:** 2 Qi"
    assert [amount for resource, amount in palm["costs"] if resource == RESOURCE_IDS["qi"]] == [2]


# ------------------------------------------------------- the header fields the model pass dropped


def test_myriad_venom_sovereign_measure_is_the_printed_range_and_area():
    """"**Range:** 120 feet", "**Area:** 40-foot-radius, 40-foot-high cylinder" -- on the compiled action."""
    action = _compiled(f"{VENOM}.myriad_venom_sovereign")
    assert action["range_ft"] == 120
    assert action["radius_ft"] == 40
    area = _typed(action)["area"]
    assert area["shape"] == "cylinder" and area["size_ft"] == 40


def test_venomous_incarnation_is_aimed_at_the_printed_thirty_feet():
    """"**Range:** 30 feet" -- the compiled action's reach, not just the stored field."""
    assert _compiled(f"{VENOM}.venomous_incarnation")["range_ft"] == 30


def test_world_as_canvas_area_is_the_printed_sixty_foot_aspect():
    """"60-ft sphere": the area the table measures and the cutting ground are the same."""
    action = _compiled("tianxia.talent.ink.world_as_canvas_heaven_sealing_writ_grand_scriptures#world_as_canvas")
    assert action["radius_ft"] == 60
    area = _typed(action)["area"]
    assert area["shape"] == "sphere" and area["size_ft"] == 60
    zone = next(row for row in _walk_rows(_typed(action)["effects"])
                if row.get("type") == "zone")
    assert zone["distance_ft"] == 60


# ------------------------------------------------------- the CL tables the model pass dropped


def test_ruin_tempered_armament_bonus_damage_grows_with_cl():
    """"deal +1 Destruction Die (+2 at CL 10)"; the die is a d8."""
    action = _compiled("tianxia.talent.destruction.blast_shapes#ruin_tempered_armament", cl=17)
    effect = next(row for row in _walk_rows(_typed(action)["effects"]) if row.get("type") == "extra_damage")
    for cl, expected in ((2, 1), (9, 1), (10, 2), (19, 2)):
        dice = dice_for_cl(effect["dice_by_cl"], cl)
        assert (dice["count"], dice["sides"]) == (expected, 8)


# ------------------------------------------------------- the refinement CP the cost dropped


@pytest.mark.parametrize(
    "record_id, cp",
    [("tianxia.talent.alchemy.heaven_defying_resurrection_pills_legendary_recipes#heaven_defying", 20), ("tianxia.talent.alchemy.heaven_defying_resurrection_pills_legendary_recipes#resurrection_pill", 25)],
)
def test_pill_cost_keeps_the_printed_refinement_cp(record_id: str, cp: int):
    """"Refinement Cost: N CP paid across the refinement" -- the number must not be dropped.

    Cost text, not a charge: the print pays it across a 30-day refinement, not
    on activation, so it is shown and not enforced.
    """
    parts = _record(record_id)["cost"][0]
    assert all(part["resource"] == "text" for part in parts)
    assert f"{cp} CP" in " ".join(str(part.get("text", "")) for part in parts)
