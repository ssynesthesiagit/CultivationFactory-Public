"""A resolving attack packet names its weapon by the catalogue action it came from (ITEMPROP1).

typed_executor.resolve_typed copies the catalogue typed to set its numbers, so object identity fails for the
packet that the attack path holds. packet_weapon takes that resolving action's source and looks it up directly;
equal weapons are never confused because no packet content is compared.
"""
from combat.equipment_properties import packet_weapon
from combat.gate2_runtime_models import ActionDefinition, EconomyKind
from tests.test_item_properties import WEAPON, engine_with


def packet_of(action):
    """The activation's copy of a catalogue typed: same content, new object, per-use numbers."""
    catalogue = action.parameters["typed"]
    return {**catalogue, "numbers": dict(catalogue["numbers"])}


def test_copied_packet_names_its_catalogue_weapon():
    engine, actor, action = engine_with(None)
    packet = packet_of(action)
    assert packet is not action.parameters["typed"]
    assert packet_weapon(engine, actor.entity_id, packet, action.source_definition_id) == WEAPON


def test_two_equal_weapons_each_name_themselves():
    engine, actor, action = engine_with(None)
    other = "action:typed.test.other_weapon"
    engine.action_catalog[other] = ActionDefinition(
        source_definition_id=other, display_name="Other weapon", owner_id=actor.entity_id,
        economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
        range_ft=500, parameters={"typed": dict(action.parameters["typed"])})
    packet = packet_of(action)
    assert packet_weapon(engine, actor.entity_id, packet, WEAPON) == WEAPON
    assert packet_weapon(engine, actor.entity_id, packet, other) == other


def test_no_catalogue_source_follows_only_explicit_delivery():
    engine, actor, action = engine_with(None)
    packet = packet_of(action)
    assert packet_weapon(engine, actor.entity_id, packet) is None
    delivery = "action:typed.test.delivered"
    assert packet_weapon(engine, actor.entity_id, {**packet, "delivered_by": delivery}) == delivery
