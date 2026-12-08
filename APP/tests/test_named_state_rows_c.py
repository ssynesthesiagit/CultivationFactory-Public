"""Regression for NAMEDSTATE1C: the general state / if_state pair and the rows it retyped.

The pair is exercised on a real engine (set, read while it runs, and gone at the
printed time), and the rows that used to lose their printed lifetime are pinned
to the values that keep it.  The printed lines come from the pinned Bible.
"""
import json
import re
from pathlib import Path

from combat import typed_executor
from tests.h1_support import FOE, ME, duel

APP = Path(__file__).resolve().parents[1]
BIBLE = APP / "authority/bible"
AUTHORITY = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
STATE = "condition:typed.state."
MANTLE = "tianxia.talent.destruction.calamity_mantle"
JOINT_LOCK = "tianxia.subpath.body.mantis_style.feature.joint_lock"


def bible_line(relative, line_number):
    text = (BIBLE / relative).read_text(encoding="utf-8").splitlines()[line_number - 1]
    return re.sub(r"[*_]", "", text)


def authority():
    return json.loads(AUTHORITY.read_text())["mechanics"]


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def rows(mechanic_id, kind):
    return [row for row in walk(authority()[mechanic_id]) if row.get("type") == kind]


def ctx_for(engine, duration):
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    action = next(a for a in engine.action_catalog.values() if a.owner_id == ME)
    typed = {"effects": [], "riders": [], "duration": duration,
             "numbers": {"pb": 4, "cl": 10, "save_dc": 16, "attack_bonus": 5}}
    return typed_executor.Context(engine, me, action, None, typed, [foe], foe, {}), me, foe


def rounds(engine, count):
    for _ in range(count * len(engine.state.initiative_order)):
        engine.end_turn()


def modifiers(actor, field):
    return [m for m in actor.modifiers.values() if m.target_field == field]


def test_a_state_is_set_read_by_if_state_and_ends_at_the_printed_time():
    engine = duel([MANTLE])
    ctx, me, foe = ctx_for(engine, {"kind": "minutes", "amount": 1})
    typed_executor.run_effects(ctx, [
        {"type": "state", "name": "regression_probe", "applies_to": "self",
         "duration": {"kind": "minutes", "amount": 1}},
        {"type": "if_state", "names": ["regression_probe"], "effects": [
            {"type": "speed", "applies_to": "target", "flat": -10, "duration": "one_minute",
             "evidence": "while the state runs"}]},
    ])
    state = next(c for c in me.conditions.values() if c.condition_id == STATE + "regression_probe")
    assert state.expires_on == typed_executor.clock_expiry(engine, "minutes", 1)
    assert [m.value for m in modifiers(foe, "speed_ft")] == [-10]
    # An if_state of a state that is not running applies nothing.
    typed_executor.run_effects(ctx, [
        {"type": "if_state", "names": ["not_running"], "effects": [
            {"type": "speed", "applies_to": "target", "flat": -5, "duration": "one_minute",
             "evidence": "while the state runs"}]},
    ])
    assert [m.value for m in modifiers(foe, "speed_ft")] == [-10]
    # It ends at the printed time, not with the fight.
    rounds(engine, 9)
    assert any(c.condition_id == STATE + "regression_probe" for c in engine.state.actors[ME].conditions.values())
    rounds(engine, 1)
    assert not any(c.condition_id == STATE + "regression_probe" for c in engine.state.actors[ME].conditions.values())


def test_calamity_mantle_state_ends_when_concentration_ends():
    printed = bible_line("02_aspects_of_the_dao/17_destruction.md", 83)
    assert "Calamity Mantle" in printed
    mantle = authority()[MANTLE]
    engine = duel([MANTLE])
    ctx, me, _foe = ctx_for(engine, mantle["duration"])
    engine._start_concentration(me, ctx.source)
    typed_executor.run_effects(ctx, mantle["effects"])
    state = next(c for c in me.conditions.values() if c.condition_id == STATE + "calamity_mantle")
    assert state.expires_on == "CONCENTRATION_END"
    engine._end_concentration(me, "TEST")
    assert not any(c.condition_id == STATE + "calamity_mantle"
                   for c in engine.state.actors[ME].conditions.values())


def test_joint_lock_restraint_keeps_its_printed_duration():
    printed = bible_line("03_paths_and_subpaths/01_body_refining_subpaths.md", 448)
    assert "until the start of your next turn" in printed
    restrained = [row for row in rows(JOINT_LOCK, "condition") if row.get("condition") == "restrained"]
    assert len(restrained) == 1
    assert restrained[0]["duration"] == "until_start_of_next_turn"
    # until_escape would replace the printed duration with UNTIL_REMOVED
    # (combat/typed_executor.py block_condition).
    assert "until_escape" not in restrained[0]


def test_press_mark_reaches_a_willing_target_without_a_save():
    printed = bible_line("02_aspects_of_the_dao/39_ink.md", 39)
    assert "willing ally" in printed and "Dexterity save if unwilling" in printed
    effects = authority()["INK_BASE_PRESS_MARK"]["effects"]
    assert [row["type"] for row in effects] == ["choose_willing"]
    willing = effects[0]
    assert willing["unwilling_save"]["ability"] == "dex"
    assert [row["type"] for row in willing["effects"]] == ["mark"]
    assert willing["effects"][0]["mark"] == "Ink Mark"


def test_retyped_rows_name_ids_and_anchors_the_table_knows():
    # A Dream Morsel is the table resource resource:named.dream_morsel
    # (tests/test_mgr_t14_ling_trad_nightmare_touch.py), never a bare name.
    morsel = [row for row in rows("tianxia.tradition.spirit.dream_eater.feature.nightmare_touch", "gain_resource")
              if row.get("evidence", "").startswith("If the target was sleeping")]
    assert [row["resource_id"] for row in morsel] == ["resource:named.dream_morsel"]
    # Domain Pressure's Frightened ends with YOUR next turn (END_OF_MARKER_NEXT_TURN),
    # not the target's (combat/rules/typed_conditions.json durations).
    frightened = [row for row in rows("tianxia.path.spirit_awakening.feature.domain_pressure", "condition")
                  if row.get("condition") == "frightened"]
    assert [row["duration"] for row in frightened] == ["until_end_of_your_next_turn"]


def test_shut_the_heaven_gate_failed_and_successful_save_rows():
    printed = bible_line("02_aspects_of_the_dao/51_pressure_points.md", 120)
    assert "Shut the Heaven Gate" in printed
    assert "Stunned" in printed and "4d10" in printed
    mechanic = "tianxia.talent.pressure_points.shut_the_heaven_gate"
    assert not rows(mechanic, "pp_heaven_gate")
    stunned = [row for row in rows(mechanic, "condition") if row.get("condition") == "stunned"]
    assert stunned and stunned[0]["applies_to"] == "target"
    shocked = [row for row in rows(mechanic, "extra_damage") if row.get("damage_types") == ["force"]]
    assert shocked and shocked[0]["dice"] == {"count": 4, "sides": 10}
    dazed = [row for row in rows(mechanic, "condition") if row.get("condition") == "pp_dazed"]
    assert dazed and dazed[0]["applies_to"] == "target"


def test_clinging_anchor_augment_carries_its_printed_concentration():
    # NAMEDSTATE1CF2: the augment's variant duration comes from its modifier (factory_compiler _optional_variant_fields),
    # not from Impact's instant duration, so the modifier must carry the printed Concentration, up to 1 minute.
    # Only then does the failed-save Pressure Anchor mark (duration kind concentration, typed_executor block_mark) end with it.
    text = json.loads((APP / "authority/typed_mechanics/rules_text.json").read_text(encoding="utf-8"))
    assert "Concentration, up to 1 minute" in text["TAL_FORCE_CLINGING_ANCHOR"]
    clinging = authority()["TAL_FORCE_CLINGING_ANCHOR"]
    assert clinging["modifier"]["duration"] == {"kind": "minutes", "amount": 1, "concentration": True}
    failed = [effect for effect in clinging["modifier"]["effects"] if effect.get("type") == "save"][0]["on_fail"]
    assert [row["duration"] for row in failed if row.get("type") == "mark"] == [{"kind": "concentration"}]


def test_pp_dazed_has_a_rules_entry_so_its_label_resolves():
    # NAMEDSTATE1CF2: Shut the Heaven Gate's pp_dazed used to fall through as "Condition not in the rules file".
    # NAMEDSTATE1CF3: conditions live under the file's "conditions" table (the engine reads rules()["conditions"][name]);
    # the earlier lookup at the top level raised KeyError, which is why the node was red on the tip.
    rules = json.loads((APP / "combat/rules/typed_conditions.json").read_text(encoding="utf-8"))["conditions"]
    assert rules["pp_dazed"]["no_reactions"] is True
    assert "Shut the Heaven Gate" in rules["pp_dazed"]["_rule"]
