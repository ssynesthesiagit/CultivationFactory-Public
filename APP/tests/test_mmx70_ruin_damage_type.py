"""A damage row whose printed text names a damage type commits that type (hunt 84 finding 1, MMX70).

A row whose print names a type was committed as UNTYPED:
``typed_executor._damage_roll`` reads an empty ``damage_types`` as "no type", so the committed packet had no type
for resistances, immunities or type-triggered riders to see. The same rows in "Ruin Wave" and "Severing Wave" left
*target* damage UNTYPED even though the Unmaking aspect's own rule is that Ruin damage lands as Force.

The rows are read from the generated authority the table actually ships (built from
``authority/typed_mechanics/reviewed_final.d``), and are run through the real engine's typed executor and damage
commit, so these tests fail on the base commit and pass with the reviewed rows that carry their type.
"""

import json
import re
from pathlib import Path

import pytest

from combat import typed_executor
from combat.gate2_runtime_models import ActionDefinition, EconomyKind
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_carry import KIT
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
ME = "actor:factory.ruin"

# The printed damage types a row may name. A row whose printed text names one of these but carries no type commits
# UNTYPED, which no resistance, immunity or type-triggered rider can see.
PRINTED_TYPES = ("Acid", "Blight", "Bludgeoning", "Cold", "Fire", "Force", "Ice", "Lightning", "Necrotic",
                 "Piercing", "Poison", "Psychic", "Radiant", "Ruin", "Slashing", "Thunder", "Void")

# Rows that name a type but still carry none, as the exact ``ability_id`` + row path the walker below builds.
# Each lost a *choice* between several printed types rather than a single one.
# Fixing those is separate work. The former Palace modifier exemption was
# removed with that modifier: its finite field plug-in preserves the hit's type.
#
# The guard matches these by equality, never by prefix, so exempting one recorded row cannot quietly exempt a
# row added beside it later (MMX70r review, finding 1: the old prefix match skipped whole abilities, and its
# "/options/0" keys never matched the walker's "/options[0]" at all).
OPEN_ROWS: dict[str, str] = {}

# The Unmaking rows this finding is about: Ruin damage is Force or Necrotic (Bible 75_unmaking.md:20) and lands as
# Force, Last Inch Control's printed Ruin self-damage (:63) included.
SELF_DAMAGE_ROWS = ("tianxia.talent.unmaking.last_inch_control_black_vein_1_turn",)
FORCE_ROWS = ("tianxia.talent.unmaking.foundation_ruin_anti_structure_arts#ruin_wave", "tianxia.talent.unmaking.third_fourth_ruin_forms#third_ruin_form_severing_wave")


def _mechanics():
    return json.loads(AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


def _damage_rows(node, path=""):
    """Every damage row under a mechanic, as (path, row) pairs."""
    if isinstance(node, dict):
        if node.get("type") == "damage":
            yield path, node
        for key, value in node.items():
            yield from _damage_rows(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _damage_rows(value, f"{path}[{index}]")


def _names_a_type(row) -> bool:
    evidence = str(row.get("evidence") or "")
    if re.search(r"\buntyped\b", evidence, re.I):
        return False  # the row says so itself
    return any(re.search(rf"\b{word}\b", evidence) for word in PRINTED_TYPES)


def _offender_key(ability_id, path):
    """The one string a row is known by, built the same way every time."""
    return ability_id + (path if path else "/effects")


def _untyped_damage_offenders(mechanics):
    """Every damage row whose printed text names a type but which carries none, as sorted report lines.

    ``OPEN_ROWS`` is consulted with ``in`` (equality), never ``startswith``, so an exemption covers exactly the
    recorded row and nothing else.
    """
    offenders = []
    for ability_id, mechanic in mechanics.items():
        for path, row in _damage_rows(mechanic):
            if row.get("damage_types") or not _names_a_type(row):
                continue
            if _offender_key(ability_id, path) in OPEN_ROWS:
                continue
            offenders.append(f"{_offender_key(ability_id, path)}: {row.get('evidence')!r}")
    return sorted(offenders)


def test_a_damage_row_naming_a_type_carries_it_to_the_committed_damage():
    """The general guard: no row's printed type is dropped, so nothing commits UNTYPED behind a resistance's back."""
    offenders = _untyped_damage_offenders(_mechanics())
    assert not offenders, "printed damage type not carried to the committed damage:\n" + "\n".join(offenders)


@pytest.mark.parametrize("ability_id", SELF_DAMAGE_ROWS)
def test_unmaking_self_damage_commits_as_force(ability_id):
    """The Bible prints "take PB Ruin self-damage"; Ruin lands as Force."""
    engine, actor, action = _engine_with(ability_id)
    typed = _typed(ability_id)
    # "Last Inch Control" is a save the caster makes about itself, so the caster is the save's subject.
    # Its printed success branch pays PB Ruin self-damage instead of gaining Strain (the failure branch gains the
    # Strain and deals nothing), so force the success here: an unbeatable DC the other way round.
    target = actor
    if ability_id == "tianxia.talent.unmaking.last_inch_control_black_vein_1_turn":
        typed = {**typed, "numbers": {**typed["numbers"], "save_dc": -99}}
    typed_executor.run_effects(typed_executor.Context(engine, actor, action, None, typed, [target], target),
                               typed["effects"])
    committed = [e for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and actor.entity_id in (e.target_ids or ())]
    assert committed, f"{ability_id} committed no self-damage"
    assert [str(e.payload.get("damage_type")) for e in committed] == ["FORCE"] * len(committed)
    assert all(int(e.payload.get("hp_damage") or 0) > 0 for e in committed)


def test_last_inch_control_failure_branch_deals_no_self_damage():
    """Last Inch Control (Bible 75_unmaking.md:63): the PB Ruin self-damage is paid on a successful Con
    save only; the failure branch gains the Strain and deals nothing. ``_typed`` carries save_dc 99, so
    the caster's save fails here."""
    engine, actor, action = _engine_with("tianxia.talent.unmaking.last_inch_control_black_vein_1_turn")
    typed = _typed("tianxia.talent.unmaking.last_inch_control_black_vein_1_turn")
    typed_executor.run_effects(typed_executor.Context(engine, actor, action, None, typed, [actor], actor),
                               typed["effects"])
    committed = [e for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and actor.entity_id in (e.target_ids or ())]
    assert not committed, "Last Inch Control dealt self-damage on its failed save"


@pytest.mark.parametrize("ability_id", FORCE_ROWS)
def test_ruin_wave_damage_lands_as_force_and_force_resistance_halves_it(ability_id):
    """A target's Ruin damage lands as Force, so a creature resistant to Force is actually protected by it."""
    plain = _run_wave(ability_id, resistant=False)
    assert plain, f"{ability_id} committed no damage to the target"
    assert {str(e.payload.get("damage_type")) for e in plain} == {"FORCE"}

    guarded = _run_wave(ability_id, resistant=True)
    assert {str(e.payload.get("damage_type")) for e in guarded} == {"FORCE"}
    # ``typed_reactions.defend`` halves with ``amount //= 2``, so the halved total is the plain total floored,
    # not merely something smaller.
    assert _hp_damage(guarded) == _hp_damage(plain) // 2, (
        f"Force resistance did not halve Ruin damage: {_hp_damage(plain)} became {_hp_damage(guarded)}")


def _hp_damage(events):
    return sum(int(event.payload.get("hp_damage") or 0) for event in events)


def _typed(ability_id) -> dict:
    mechanic = _mechanics()[ability_id]
    return {
        "effects": mechanic["effects"],
        "riders": mechanic.get("riders") or [],
        "numbers": {"cl": 15, "pb": 4, "save_dc": 99, "attack_bonus": 9, "key_mod": 4},  # 99: the target fails its save
        "duration": mechanic.get("duration") or {"kind": "instant"},
        "source": ability_id,
    }


def _engine_with(ability_id):
    """A real engine with a real caster and a real opponent, carrying the shipped typed row for ``ability_id``."""
    sheet = {**SHEET, "equipment": [{"starting_kit": KIT}],
             "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.unmaking"],
                                     "learned_talent_record_ids": [ability_id]}}
    from combat.factory_compiler import compile_character

    bundle = compile_character(sheet, actor_id=ME)
    engine = Gate4ControllerEngine(ROOT, match_seed="RUIN", typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE],
                                                 "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6},
                                                                        FOE: {"x": 4, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    actor = engine.state.actors[ME]
    action = ActionDefinition(source_definition_id=f"action:typed.test.{ability_id}",
                              display_name=ability_id, owner_id=actor.entity_id, economy=EconomyKind.ACTION,
                              resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=60,
                              parameters={"typed": _typed(ability_id)})
    engine.action_catalog[action.source_definition_id] = action
    return engine, actor, action


def _run_wave(ability_id, *, resistant):
    engine, actor, action = _engine_with(ability_id)
    target = next(a for a in engine.state.actors.values() if a.entity_id != actor.entity_id)
    if resistant:
        engine._add_modifier(target, "fixture:force_resistance", "damage_resistance", "set", "FORCE",
                             "damage_types", expires_on="UNTIL_REMOVED")
    typed = _typed(ability_id)
    typed_executor.run_effects(
        typed_executor.Context(engine, actor, action, None, typed, [target], target), typed["effects"])
    return [e for e in engine.events
            if e.event_type == "DAMAGE_COMMITTED" and target.entity_id in (e.target_ids or ())]
