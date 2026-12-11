"""A held item's properties are read only while it is held (ITEMPROP1, F17 item_property).

The printed source is the Bible's Tempered Equipment line: a weapon that counts as
magical and gains +1/2 PB to hit and damage while the Mandate holds it.
"""
from pathlib import Path

from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, ConditionInstance, EconomyKind
from combat.equipment_properties import held_item, held_properties

ROOT = Path(__file__).resolve().parents[1]
BIBLE = ROOT / "authority/bible/02_aspects_of_the_dao/38_imbuement.md"
WEAPON = "action:typed.test.weapon"
IMPLEMENT = "tianxia.mortal.weapon.dao"
PB = 4


def temper_line():
    """The printed Tempered Equipment line, read from the Bible."""
    line = next(row for row in BIBLE.read_text(encoding="utf-8").splitlines() if "Tempered Equipment" in row)
    assert "counts as magical" in line and "+½ PB" in line
    return line


def engine_with(properties):
    engine = Gate2Engine(ROOT, match_seed="ITEMPROP1")
    actor = engine.state.actors[engine.state.current_actor_id]
    typed = {
        "effects": [{"type": "attack", "attack_kind": "weapon",
                     "on_hit": [{"type": "damage", "weapon_damage": True}]}],
        "numbers": {"pb": PB, "attack_bonus": 100, "save_dc": 10, "key_mod": 2},
        "weapon": {"damage": {"count": 1, "sides": 8, "modifier": 0}, "damage_type": "SLASHING",
                   "implement_id": IMPLEMENT},
        "mundane": True, "duration": {"kind": "instant"},
    }
    action = ActionDefinition(source_definition_id=WEAPON, display_name="Test weapon", owner_id=actor.entity_id,
                              economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                              range_ft=500, parameters={"typed": typed})
    engine.action_catalog[WEAPON] = action
    actor.action_ids = (*actor.action_ids, WEAPON)
    if properties is not None:
        actor.conditions["test:item-property"] = ConditionInstance(
            instance_id="test:item-property", condition_id="condition:typed.item_property",
            source_definition_id="test:item-property", source_actor_id=actor.entity_id,
            target_id=actor.entity_id, applied_sequence=0,
            data={"item_properties": [{"item": WEAPON, "properties": properties}]})
    return engine, actor, action


def attack(engine):
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == WEAPON)
    intent = ActionIntent(intent_id="test:item", decision_id=candidate.decision_id,
                          candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                          actor_id=candidate.actor_id, target_ids=candidate.target_ids,
                          destination=candidate.destination)
    engine.execute_intent(intent)
    return engine


def event_modifier(engine, kind):
    event = next(e for e in engine.events if e.event_type == kind and e.source_definition_id == WEAPON)
    return int(event.payload["modifier"])


def damage_total(engine):
    event = next(e for e in engine.events if e.event_type == "DAMAGE_ROLLED" and e.source_definition_id == WEAPON)
    return int(event.payload["total"])


def test_held_properties_follow_the_printed_temper_line():
    assert "counts as magical" in temper_line()
    engine, actor, action = engine_with({"magical": True, "attack_bonus": "half_pb", "damage_bonus": "half_pb"})
    item = held_item(engine, actor, action.parameters["typed"], WEAPON)
    assert held_properties(actor, item) == {"magical": True, "attack_bonus": "half_pb", "damage_bonus": "half_pb"}
    actor.equipment_readiness[WEAPON] = 0  # stowed: no longer held
    stowed = held_item(engine, actor, action.parameters["typed"], WEAPON)
    assert held_properties(actor, stowed or item) == {}
    actor.equipment_readiness.pop(WEAPON)
    actor.conditions["test:dropped"] = ConditionInstance(
        instance_id="test:dropped", condition_id="condition:typed.dropped_item",
        source_definition_id="test:dropped", source_actor_id=actor.entity_id,
        target_id=actor.entity_id, applied_sequence=1,
        data={"disables_action": WEAPON, "item_key": "kit:dao", "dropped_at": {"x": 0, "y": 0}})
    assert held_item(engine, actor, action.parameters["typed"], WEAPON) is None


def test_attack_reads_the_held_property_bonus():
    plain, _, _ = engine_with(None)
    attack(plain)
    bound, _, _ = engine_with({"magical": True, "attack_bonus": "half_pb", "damage_bonus": "half_pb"})
    attack(bound)
    assert event_modifier(bound, "ATTACK_ROLLED") == event_modifier(plain, "ATTACK_ROLLED") + PB // 2
    # The damage bonus lands once: the same seeded damage roll is PB//2 higher, not twice that.
    assert damage_total(bound) == damage_total(plain) + PB // 2
    from combat.typed_executor import Context
    from combat.equipment_properties import held_property_value
    actor = bound.state.actors[bound.state.current_actor_id]
    action = bound.action_catalog[WEAPON]
    ctx = Context(bound, actor, action, None, action.parameters["typed"], [])
    assert held_property_value(ctx, "damage_bonus") == PB // 2


def test_item_property_effect_records_the_property_as_condition_data():
    from combat.typed_executor import Context, run_effects

    engine, actor, action = engine_with(None)
    ctx = Context(engine, actor, action, None, action.parameters["typed"], [])
    run_effects(ctx, [{"type": "item_property",
                       "properties": {"magical": True, "attack_bonus": "half_pb", "magic_channels": ["attack"]}}])
    item = held_item(engine, actor, ctx.typed, WEAPON)
    assert held_properties(actor, item) == {"magical": True, "attack_bonus": "half_pb", "magic_channels": ["attack"]}
    stored = next(c for c in actor.conditions.values() if c.condition_id == "condition:typed.item_property")
    assert stored.data["item_properties"][0]["item"] == WEAPON


def test_counts_as_magical_only_while_held():
    from combat.typed_reactions import _counts_as_mundane

    engine, actor, action = engine_with({"magical": True})
    typed = action.parameters["typed"]
    assert _counts_as_mundane(engine, typed, actor.entity_id, WEAPON) is False
    actor.equipment_readiness[WEAPON] = 0
    assert _counts_as_mundane(engine, typed, actor.entity_id, WEAPON) is True
    plain, plain_actor, plain_action = engine_with(None)
    assert _counts_as_mundane(plain, plain_action.parameters["typed"], plain_actor.entity_id,
                             plain_action.source_definition_id) is True


def test_item_property_with_no_named_weapon_grants_no_weapon():
    # An infusion bonus action names no weapon packet; with two weapons in
    # hand the printed "one chosen weapon" grant must not land on every
    # weapon held ("*"), so the clause stays a GM rider on its evidence.
    from combat.typed_executor import Context, run_effects

    engine, actor, action = engine_with(None)
    other = "action:typed.test.other_weapon"
    engine.action_catalog[other] = ActionDefinition(
        source_definition_id=other, display_name="Other test weapon", owner_id=actor.entity_id,
        economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
        range_ft=500, parameters={"typed": action.parameters["typed"]})
    actor.action_ids = (*actor.action_ids, other)
    infusion = ActionDefinition(
        source_definition_id="action:typed.test.infusion", display_name="Test infusion",
        owner_id=actor.entity_id, economy=EconomyKind.BONUS_ACTION, resolution_kind="TYPED",
        target_kind="HOSTILE_ENTITY", range_ft=0,
        parameters={"typed": {"effects": [], "numbers": {"pb": PB}, "duration": {"kind": "instant"}}})
    engine.action_catalog[infusion.source_definition_id] = infusion
    ctx = Context(engine, actor, infusion, None, infusion.parameters["typed"], [])
    run_effects(ctx, [{"type": "item_property", "properties": {"magical": True},
                       "evidence": "the weapon counts as magical"}])
    assert not any(c.condition_id == "condition:typed.item_property" for c in actor.conditions.values())
    for source in (WEAPON, other):
        item = held_item(engine, actor, action.parameters["typed"], source)
        assert held_properties(actor, item) == {}
    riders = [e.payload["rider"] for e in engine.events if e.event_type == "GM_RIDER"]
    assert "the weapon counts as magical" in riders


def test_reviewed_item_rows_carry_no_unhandled_effects():
    # Rows left over from stripped add-ons must reach the table only through
    # an engine block: Spear-Light Infusion's magical clause is its
    # item_property effect, and the vessel mandate options state each
    # property in that same effect (mandate_option is the inert wrapper
    # the stripped mandate system left; its children are what would run).
    import json

    from combat.effect_kinds import EFFECTS
    from combat.typed_executor import BLOCKS

    handled = set(BLOCKS) | set(EFFECTS)

    def leaf_types(node):
        found = []
        if isinstance(node, dict):
            if node.get("type") and node["type"] != "mandate_option":
                found.append(node["type"])
            for value in node.values():
                found.extend(leaf_types(value))
        elif isinstance(node, list):
            for value in node:
                found.extend(leaf_types(value))
        return found

    martial = json.loads((ROOT / "authority/typed_mechanics/reviewed_final.d/martial.json").read_text())["mechanics"]
    spear_types = leaf_types(martial["TAL_SPEAR_SPEAR_LIGHT_INFUSION"]["effects"])
    assert "bind_spear_weapon" not in spear_types
    assert "item_property" in spear_types
    assert set(spear_types) <= handled
    riders = json.loads((ROOT / "authority/typed_mechanics/reviewed_final.d/riders_c5.json").read_text())["mechanics"]
    tempered = riders["tianxia.talent.imbuement.tempered_equipment"]
    tempered_types = leaf_types(tempered["effects"])
    assert "vessel_rule" not in tempered_types
    assert set(tempered_types) <= handled
    options = {o["label"]: o for o in tempered["effects"]}
    suppress = options["Suppress Temper (weapon)"]
    assert "attack_vessels" not in suppress
    assert [e["type"] for e in suppress["effects"]] == ["item_property"]
    sharpen_types = leaf_types(riders["tianxia.talent.imbuement.sharpen_and_dull"]["effects"])
    assert "vessel_rule" not in sharpen_types
    assert set(sharpen_types) <= handled


def test_rider_fallback_never_prints_an_effect_type():
    # A clause with no printed evidence must not print its internal effect
    # type to the player as a GM rider; its summary, or a plain line, stands
    # in instead.
    from combat.typed_executor import Context, run_effects

    engine, actor, action = engine_with(None)
    ctx = Context(engine, actor, action, None, action.parameters["typed"], [])
    run_effects(ctx, [{"type": "unhandled_probe"}])
    run_effects(ctx, [{"type": "unhandled_probe", "summary": "the weapon counts as silvered"}])
    riders = [e.payload["rider"] for e in engine.events if e.event_type == "GM_RIDER"]
    assert "unhandled_probe" not in riders
    assert "This part is left to the GM" in riders
    assert "the weapon counts as silvered" in riders
