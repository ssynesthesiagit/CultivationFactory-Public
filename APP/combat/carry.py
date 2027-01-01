"""What a Factory fighter carries during a fight.

The compiled bundle's ``carrying`` (combat/factory_compiler.py _carrying) lists the character's items and weights, its
capacity and its Speed. In a fight the load changes: an item dropped (Drop, free), a weapon knocked away or taken by
someone else, another's weapon picked up. ``refresh`` reweighs the load from the fight's own state -- the Disarmed and
"dropped" conditions, which are in the event log -- and keeps Speed in step: over capacity it is at most 5 feet (2024),
under it the character's own. The change is a condition (Encumbered / Unburdened) carrying the Speed difference, so a
saved fight replays it; during the creature's own turn the movement it has left changes by the difference at once.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any
from .weapon_delivery import delivery_kind, weapon_identity, available_weapons
from .read_queries import shared_query, fresh_reads

PREFIX = "condition:typed."
DROPPED = PREFIX + "dropped_item"
STORED = PREFIX + "stored_item"  # put away outside the world (a Hidden Treasury): with nobody and nowhere until retrieved
ARMOR_OFF = PREFIX + "armor_off"  # body armor taken off during the fight: it lies where its wearer took it off, until put on again
ENCUMBERED, UNBURDENED = PREFIX + "encumbered", PREFIX + "unburdened"


def carried_identity(engine: Any, actor_id: str) -> dict[str, Any] | None:
    """The original inventory rows, retired items included.

    Only for identity and retirement (which physical item a talent names, which row to retire). Load, options,
    possession and anything a player can use read `carrying_of` instead.
    """
    for bundle in getattr(engine, "typed_bundle_documents", ()) or ():
        if bundle.get("actor_id") == actor_id:
            return bundle.get("carrying")
    return None


def carrying_owner(engine: Any, actor_id: str) -> Any | None:
    """The actor whose conditions retire items from its inventory, or None.

    Retirement records are conditions on the inventory owner, so they are read through the actor state
    of a live fight. An engine that holds only compiled bundles (a compiled
    inventory under test) has no such state and nothing retired: the recorded rows are the inventory.
    """
    actors = getattr(getattr(engine, "state", None), "actors", None)
    return actors.get(actor_id) if actors is not None else None


def carrying_of(engine: Any, actor_id: str) -> dict[str, Any] | None:
    """Current inventory: items retired by `item_lifecycle` are projected out."""
    from .item_uses import carrying_view
    original = carried_identity(engine, actor_id)
    return carrying_view(original, carrying_owner(engine, actor_id)) if original is not None else None


@lru_cache(maxsize=None)
def _not_metal() -> frozenset[str]:
    return frozenset(json.loads((Path(__file__).resolve().parent / "rules" / "materials.json").read_text(encoding="utf-8"))["not_metal"])


def is_metal(item_id: Any) -> bool:
    """Whether this weapon, armour or Shield is made of metal (rules/materials.json names the ones that are not)."""
    return str(item_id or "").startswith(("tianxia.mortal.weapon.", "tianxia.mortal.armor.")) and item_id not in _not_metal()


def bears_metal(engine: Any, actor: Any, *, worn_only: bool = False) -> bool:
    """Whether it wears metal armour, carries a Shield or, unless ``worn_only``, holds a metal weapon."""
    from .armour import wielding_a_shield

    items = (carrying_of(engine, actor.entity_id) or {}).get("items") or []
    return wielding_a_shield(engine, actor) or any(
        is_metal(item.get("item_id")) and item.get("material_id") not in _not_metal() and (item.get("worn") or not worn_only and item.get("weapon_action")) for item in items)


def pounds(text: Any) -> float:
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def item_of(carrying: dict[str, Any] | None, *, key: str | None = None, weapon_action: str | None = None) -> dict[str, Any] | None:
    for item in (carrying or {}).get("items") or []:
        if (key and item.get("key") == key) or (weapon_action and item.get("weapon_action") == weapon_action.split("#")[0]):
            return item
    return None


def _condition_weight(engine: Any, owner_id: str, data: dict[str, Any]) -> float:
    carrying = carrying_of(engine, owner_id)
    item = item_of(carrying, key=data.get("item_key"), weapon_action=data.get("disables_action"))
    return pounds((item or {}).get("weight_lb"))


def owned_item_location(actor: Any, key: str) -> str | None:
    """Explicit journaled location on its original owner, or no override.

    Hand occupancy and shield permission read the same opt-in relocation record.
    ``carried`` reserves no hand; ``hand:<part>`` reserves exactly that part.
    Markerless saved equipment keeps its compiled default location.
    """
    from .item_uses import is_destroyed
    if is_destroyed(actor, key=key):
        return None
    return next((str(data['object_location']) for row in actor.conditions.values()
                 if (data := row.data or {}).get('item_key') == key
                 and data.get('held_by') == actor.entity_id and data.get('object_location')), None)


def clear_owned_item_location(engine: Any, actor: Any, key: str, source: str) -> dict[str, Any]:
    """Retire opt-in owned placement before ordinary Drop or Pick up.

    One physical object's location must transition rather than accumulate. Removal
    is journaled before the caller writes a ground record (Drop) or restores the
    compiled inventory (Pick up). Return only stable identity fields for the next
    record. Markerless equipment/transfer records retain their original behavior.
    """
    identity = {}
    for iid, row in list(actor.conditions.items()):
        data = row.data or {}
        if data.get('item_key') != key or data.get('held_by') != actor.entity_id or not data.get('object_location'):
            continue
        identity.update({field: data[field] for field in ('owner', 'object_id') if field in data})
        del actor.conditions[iid]
        engine._append_event('CONDITION_REMOVED', source, actor_id=actor.entity_id,
                             target_ids=(actor.entity_id,),
                             payload={'condition_id': row.condition_id, 'instance_id': iid})
    return identity


def lost_to_another_hand(actor: Any, key: str) -> bool:
    """Whether this item is out of the actor's hands: lying where it was dropped,
    or now in another creature's grasp (needle bind, open hand, a thief taking it).

    Used by ``combat/armour.py`` shield_ac_take_back to stop granting shield AC.
    ``weight`` separately accounts for all dropped and taken inventory rows.
    """
    from .item_uses import is_destroyed
    if is_destroyed(actor, key=key):
        return True
    location = owned_item_location(actor, key)
    if location is not None:
        return not location.startswith("hand:")
    return any((condition.data or {}).get("item_key") == key
               and ((condition.data or {}).get("dropped_at") or (condition.data or {}).get("held_by"))
               for condition in actor.conditions.values())


def weight(engine: Any, actor: Any) -> float:
    """Pounds carried now: the compiled load, less what it has dropped or had taken, plus weapons of others it holds."""
    carrying = carrying_of(engine, actor.entity_id)
    if carrying is None:
        return 0.0
    load = pounds(carrying.get("weight_lb"))
    for condition in actor.conditions.values():
        data = condition.data or {}
        if data.get("dropped_at") or data.get("held_by"):  # on the ground, or in someone else's hands
            # Explicit same-owner relocation keeps this object's weight on its
            # owner. Markerless historical transfer records retain their load.
            if not (data.get("object_location") and data.get("held_by") == actor.entity_id):
                load -= _condition_weight(engine, actor.entity_id, data)
    for other in engine.state.actors.values():
        if other.entity_id == actor.entity_id:
            continue
        for condition in other.conditions.values():
            if (condition.data or {}).get("held_by") == actor.entity_id:
                load += _condition_weight(engine, other.entity_id, condition.data)
    return max(0.0, load)


def capacity_lb(engine: Any, actor: Any, carrying: dict[str, Any]) -> int:
    """Effective capacity: the sealed pounds."""
    return max(0, int(carrying.get("capacity_lb") or 0))


def status(engine: Any, actor: Any) -> dict[str, Any] | None:
    carrying = carrying_of(engine, actor.entity_id)
    if carrying is None:
        return None
    load = weight(engine, actor)
    capacity = capacity_lb(engine, actor, carrying)
    return {"weight_lb": f"{load:g}", "capacity_lb": capacity, "over": load > capacity, "speed_ft": int(carrying.get("speed_ft") or 30)}


def overloaded_now(engine: Any, actor: Any) -> bool:
    """Whether the actor is over capacity right now: its live load, or an Encumbered marker."""
    load = status(engine, actor)
    return bool((load is not None and load['over']) or any(
        c.condition_id == ENCUMBERED for c in actor.conditions.values()))


def speed_limit(engine: Any, actor: Any, speed: int) -> int:
    """Final carrying restriction shared by walking and native mode queries.

    An imported already-overloaded template is already 5 feet and needs no
    Encumbered delta condition. The overload is read from the actor's own state
    (live load and markers). This query never changes inventory or refreshes a condition.
    """
    return min(speed, 5) if overloaded_now(engine, actor) else speed


def prior_speed_limit(engine: Any, actor: Any, speed: int, prior_overloaded: bool | None) -> int:
    """speed_limit, except that a prior overload state can be priced explicitly.

    Only refresh (and the Speed composition it calls) passes ``prior_overloaded``: the load the walking
    pool was granted under, which the live load has already changed. None reads the live state.
    """
    if prior_overloaded is None:
        return speed_limit(engine, actor, speed)
    return min(speed, 5) if prior_overloaded else speed


def refresh(engine: Any, actor: Any, source: str) -> None:
    """Keep Speed in step with the load: at most 5 feet over capacity, the character's own under it."""
    carrying = carrying_of(engine, actor.entity_id)
    if carrying is None or not carrying.get("speed_ft"):
        return
    now = status(engine, actor)
    target = min(int(carrying["speed_ft"]), 5) if now["over"] else int(carrying["speed_ft"])
    delta = target - int(carrying.get("template_speed_ft") or carrying["speed_ft"])
    wanted = ENCUMBERED if delta < 0 else UNBURDENED if delta > 0 else None
    # Speed before this load change is what the pool was granted under: the prior
    # Encumbered record, not the live load (which already reads over-capacity here).
    # Pricing it live made the change zero and left the walking pool at its
    # pre-overload value, so an overloaded creature kept a full-length move.
    load_markers = {c.condition_id for c in actor.conditions.values()}
    prior_over = (ENCUMBERED in load_markers or
                  (UNBURDENED not in load_markers and bool(carrying.get("over"))))
    from .speed_contributions import effective_speed
    with fresh_reads():
        speed_before = effective_speed(engine, actor, prior_overloaded=prior_over)
    for iid, condition in list(actor.conditions.items()):
        if condition.condition_id in (ENCUMBERED, UNBURDENED):
            if condition.condition_id == wanted and int((condition.data or {}).get("speed_delta", 0)) == delta:
                return
            del actor.conditions[iid]
            engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid})
    if wanted:
        engine._apply_condition(actor, wanted, source, actor.entity_id, expires_on="UNTIL_REMOVED",
                                data={"speed_delta": delta, "weight_lb": now["weight_lb"], "capacity_lb": now["capacity_lb"]})
    _adjust_this_turn(engine, actor, engine._effective_speed(actor) - speed_before, source)


def _adjust_this_turn(engine: Any, actor: Any, change: int, source: str) -> None:
    """Dropping or picking up gear during its own turn changes the movement it has left by the difference in Speed at once
    ("adjust the movement left this turn by the difference"), never below none."""
    speed_changed(engine, actor, change, source, reason='load')


def dropped(actor: Any, key: str) -> str | None:
    """The condition instance of an item it has dropped, if it has."""
    return next((iid for iid, condition in actor.conditions.items()
                 if condition.condition_id == DROPPED and (condition.data or {}).get("item_key") == key), None)


def item_location(engine: Any, owner: Any, item: dict[str, Any]) -> tuple[str | None, str]:
    """Bearer and location of an item from `carrying_of`, including replayed placements.

    A drop or handover overrides the admission location. The original owner is
    just the ledger anchor. "carried" includes items in someone's hands or pack;
    "worn" means the item is still on the body. A depleted or disabled item with
    no usable placement is "unavailable".
    """
    if quantity_exhausted(engine, owner, item):
        return None, "unavailable"
    key, weapon = item["key"], item.get("weapon_action")
    carrier, disabled = None, False
    for row in owner.conditions.values():
        data = row.data or {}
        disarmed = bool(weapon and data.get("disables_action") == weapon)
        if data.get("item_key") != key and not disarmed:
            continue
        if row.condition_id == DROPPED or data.get("dropped_at"):
            return None, "ground"
        if data.get("held_by") and not (disarmed and data["held_by"] == owner.entity_id):
            carrier = str(data["held_by"])
        disabled |= disarmed
    if carrier is not None:
        return carrier, "carried"
    if disabled:
        return None, "unavailable"
    return owner.entity_id, "worn" if item.get("worn") else "carried"


def holds(engine: Any, actor: Any, key: str) -> bool:
    """Whether the original owner currently has this item, worn or carried."""
    item = item_of(carrying_of(engine, actor.entity_id), key=key)
    return item is not None and item_location(engine, actor, item)[0] == actor.entity_id


def locked_weapons(engine: Any, actor: Any) -> set[str]:
    """Weapons a chain holds in this creature's hand (condition weapon_locked): neither dropped nor stowed."""
    return {row.data.get("weapon") for row in actor.conditions.values() if row.condition_id.endswith("weapon_locked")}


def can_drop(engine: Any, actor: Any, key: str) -> bool:
    """Ordinary Drop cannot doff body armour; loose and carried items can be dropped."""
    from .armour import is_worn_body_armor

    item = item_of(carrying_of(engine, actor.entity_id), key=key)
    if item is None:
        return False
    if item.get("weapon_action") in locked_weapons(engine, actor):
        return False
    bearer, location = item_location(engine, actor, item)
    return bearer == actor.entity_id and not (location == "worn" and is_worn_body_armor(item))


def item_carrier(engine: Any, owner: Any, key: str) -> str | None:
    """Current active bearer of an original inventory row, or None."""
    item = item_of(carrying_of(engine, owner.entity_id), key=key)
    if item is None:
        return None
    bearer, _ = item_location(engine, owner, item)
    carrier = engine.state.actors.get(bearer)
    return bearer if carrier is not None and carrier.active else None


def remaining_quantity(engine: Any, actor: Any, item: dict[str, Any]) -> int:
    """Remaining inventory units, shared by possession, weapon eligibility and consumable costs.

    Thrown-weapon spending (equipment_properties.thrown_remaining) may reduce the recorded quantity.
    This query does not mutate the compiled inventory or infer ownership from action labels.
    """
    from .equipment_properties import thrown_remaining

    recorded = item.get("quantity", 1)
    quantity = max(0, recorded) if type(recorded) is int else 1
    value = thrown_remaining(engine, actor, item)
    if type(value) is int:
        quantity = min(quantity, max(0, value))
    return quantity


def quantity_exhausted(engine: Any, actor: Any, item: dict[str, Any]) -> bool:
    """Consumption gate shared by holds and weapon_delivery; untouched legacy empty/unknown rows stay inert."""
    recorded = item.get("quantity", 1)
    return type(recorded) is int and recorded > 0 and remaining_quantity(engine, actor, item) <= 0


def barred_from_picking_up(actor: Any) -> bool:
    """"It cannot pick them up until ..." (a condition's rule "no_pick_up")."""
    from .typed_executor import condition_rules

    return any(rule.get("no_pick_up") for rule in condition_rules(actor))


def barred_from_drawing(actor: Any, weapon: str) -> bool:
    """"It cannot draw this weapon" (a condition's rule "no_draw"; the condition names the weapon)."""
    from .typed_executor import condition_rule_instances

    return any(rule.get("no_draw") and held.data.get("weapon") in (None, weapon) for held, rule in condition_rule_instances(actor))


def calls_within_ft(actor: Any) -> int:
    """How far away a weapon of its own can lie and still come back to it by itself (a condition's rule "calls_within_ft")."""
    from .typed_executor import condition_rules

    return min((rule["calls_within_ft"] for rule in condition_rules(actor) if "calls_within_ft" in rule), default=10 ** 6)


def can_pick_up(engine: Any, actor: Any, key: str) -> bool:
    from .item_uses import is_destroyed
    iid = dropped(actor, key)
    if iid is None or is_destroyed(actor, key=key) or barred_from_picking_up(actor):
        return False
    spot = actor.conditions[iid].data.get("dropped_at") or {}
    from .gate2_runtime_models import Position

    return engine.grid.distance_ft(actor.position, Position(x=int(spot.get("x", 0)), y=int(spot.get("y", 0)))) <= 5


def item_constraints(record: dict[str, Any]) -> dict[str, int]:
    """Preserve explicit source item permissions through native compilation.

    Factory inventory compilation supplies these existing flags to the public
    Scoundrel and Spirit forced-drop helpers and to Mantis's held-object menu.
    Only authored boolean/0/1 fields qualify; names and damage never classify an
    artifact or anatomy. Absent flags return {}, preserving old bundle bytes.
    """
    result={}
    for key in ('artifact','soul_bound','fused','protected','sealed','integrated','body_part'):
        if key not in record:continue
        value=record[key]
        if type(value) not in (bool,int) or value not in (0,1):
            raise ValueError('Explicit item constraints must be boolean or 0/1 fields')
        result[key]=int(value)
    return result


# Encumbered's native condition lifecycle, independent of any movement talent.
#
# Inventory changes use carry.refresh; direct typed condition applications must
# replace the already-granted allowance too. Both use the same live Speed and
# movement_budget.speed_changed contract, including cold event replay.
from .movement_budget import speed_changed


def encumbered_applied(engine, event):
    if event.event_type != 'CONDITION_APPLIED' or event.payload.get('condition_id') != ENCUMBERED:
        return
    for actor_id in event.target_ids:
        actor = engine.state.actors.get(actor_id)
        if actor is None:
            continue
        previous = actor.model_copy(update={'conditions': {
            iid: condition for iid, condition in actor.conditions.items()
            if iid != event.payload.get('instance_id')}})
        with fresh_reads():
            change = engine._effective_speed(actor) - engine._effective_speed(previous)
        # A real over-capacity load was already capped before the condition
        # landed: this difference is zero and refresh owns its prior-load delta.
        speed_changed(engine, actor, change, event.source_definition_id, reason='load')



def grip_unavailability(engine: Any, actor: Any, action: Any) -> str | None:
    """Explain a grip choice using the same occupancy as execution and hover."""
    grip = action.parameters.get("equipment_grip") if action is not None else None
    if not grip:
        return None
    weapon = grip["weapon"]
    if weapon not in available_weapons(engine, actor, include_busy=not grip["held"]):
        return "This weapon is not in your possession or cannot be used."
    ready = weapon in weapon_grips(engine, actor)
    if grip["held"]:
        if ready:
            return "This weapon is already in your hands."
        if barred_from_drawing(actor, weapon):
            return "You are forbidden to draw this weapon."
        if len(free_hands(engine, actor)) < grip["hands"]:
            return "Free a hand before drawing this weapon."
    elif not ready:
        return "This weapon is not in your hands."
    elif weapon in locked_weapons(engine, actor):
        return "This weapon is chained to your hand."
    return None


def explain_grip_choice(engine: Any, actor: Any, action: Any) -> str | None:
    """Lazy menu headers use the same grip decision as concrete candidates."""
    return grip_unavailability(engine, actor, action)


def require_free_hands(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is not None:
        grip = action.parameters.get("equipment_grip")
        if grip:
            return grip_unavailability(engine, actor, action) is None
        typed = action.parameters.get("typed") or {}
        replaced = (typed.get('replaces_attack') or {}).get('source_definition_id')
        if replaced:
            parent = engine.action_catalog.get(replaced)
            if parent is not None and weapon_allowed(engine, actor, parent) is False:
                return False
        if typed.get("unarmed_option"):
            return None  # the option itself is unarmed; attack_allowed checks any weapon follow-ups
        for row in typed.get("effects") or []:
            if row.get("type") in {"pickup_item", "recover_weapon", "take_weapon"}:
                if not supports_grips(engine, actor):
                    return None
                weapon = row.get("weapon")
                if row["type"] == "take_weapon":
                    # Match the executor's deterministic first nearby item.
                    nearby = engine._dropped_weapons_near(actor)
                    if nearby:
                        owner, iid = nearby[0]
                        weapon = owner.conditions[iid].data.get("disables_action")
                if row["type"] == "pickup_item":
                    item = item_of(carrying_of(engine, actor.entity_id), key=row.get("item")) or {}
                    weapon = item.get("weapon_action")
                base = engine.action_catalog.get(weapon)
                return len(free_hands(engine, actor)) >= (resting_hands(base) if base else 1)
    return weapon_allowed(engine, actor, action) if action is not None else None


def explain_weapon_hands(engine: Any, actor: Any, candidate: Any, action: Any) -> str | None:
    """Explain the same physical-weapon gate, without relaxing Two-Handed."""
    if action is None or not supports_grips(engine, actor):
        return None
    typed = action.parameters.get("typed") or {}
    replaced = (typed.get("replaces_attack") or {}).get("source_definition_id")
    parent = engine.action_catalog.get(replaced) if replaced else None
    checked = parent if parent is not None and weapon_allowed(engine, actor, parent) is False else action
    if weapon_allowed(engine, actor, checked) is not False or pair_attack(checked):
        return None  # A paired follow-up needs its pair, not a spare attacking hand.
    requirement = weapon_requirement(engine, checked)
    if requirement is None:
        return None
    identity, count = requirement
    base = engine.action_catalog.get(identity)
    name = base.display_name.removesuffix(" attack") if base else "this weapon"
    if identity not in available_weapons(engine, actor):
        return f"Cannot attack with {name}: it is not currently usable or in your possession."
    ready = weapon_grips(engine, actor)
    if identity not in ready:
        return f"Draw {name} before attacking with it (no Action)."
    capacity = weapon_capacity(engine, actor, identity)
    if capacity < count:
        others = [engine.action_catalog[key].display_name.removesuffix(" attack")
                  for key in ready if key != identity]
        remedy = (f"Stow or drop {', '.join(others)} to free a hand."
                  if others else "Free a hand by releasing a hold or putting away other held equipment.")
        return (f"{name} needs {count} hands to attack; only {capacity} "
                f"{'is' if capacity == 1 else 'are'} available. {remedy}")
    return "Your held equipment leaves no legal grip for this attack."


def attack_equipment_action(ctx: Any) -> Any:
    """Effective weapon metadata for the attack gate and versatile-die query.

    This is a read-only projection, used only inside attack hooks.
    """
    # The parent Grapple/Shove is unarmed; its Extra Attack follow-ups use
    # their own physical weapon and need the hands left after that maneuver.
    typed = {**ctx.typed}
    typed.pop('unarmed_option', None)
    return ctx.action.model_copy(update={'parameters': {**ctx.action.parameters, 'typed': typed}})


def require_attack_hands(ctx: Any, target: Any, effect: dict[str, Any]) -> bool | None:
    from .weapon_delivery import is_weapon_hit
    if not is_weapon_hit(ctx, effect) or effect.get("floats"):  # a floating weapon needs no hand
        return None
    # A Grapple/Shove action can retain weapon Extra Attacks. Check each actual
    # packet, even though its opening unarmed option needs no weapon grip.
    return weapon_allowed(ctx.engine, ctx.actor, attack_equipment_action(ctx), effect=effect)


def versatile_grip_die(ctx: Any, dice: Any) -> Any:
    """The die a Versatile attack uses with the hands actually free, in either direction.

    Uses hand_occupancy.versatile_die_sides, the shared public model, so the runtime answer always agrees
    with what the compiler chose for this character. Only the grip-dependent die size changes: a technique
    or ability that printed ten weapon dice still rolls ten, only against a different-sized die. A
    technique that printed its own die is not weapon damage and keeps it (hand_occupancy.weapon_damage_dice).
    """
    if dice is None:
        return None
    if not weapon_damage_dice(ctx):
        return None
    sides = versatile_die_sides(ctx.engine, ctx.actor, attack_equipment_action(ctx))
    return None if sides is None or sides == int(dice.sides) else dice.model_copy(update={"sides": sides})


def grip_actions(info: dict[str, Any]) -> list[Any]:
    from .action_variants import choice, with_variant
    """Explicit equipment choices; the existing table spends no actions on drawing/stowing.

    One Draw/Stow pair per physical weapon: its alternative attack modes are the same object,
    so they are not separate gear choices.
    """
    import hashlib
    from .weapon_delivery import physical_weapon_id
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    group = next((t["once_group"] for a in info["actions"] if (t := a.parameters.get("typed")) and t.get("once_group")
                  and any(e["type"] == "handle_item" and "draw" in e["ways"] for e in t["effects"])), None)
    out = []
    for action in info["actions"]:
        typed = action.parameters.get("typed") or {}
        if (".weapon." not in action.source_definition_id or not typed.get("weapon")
                or physical_weapon_id(action.source_definition_id, action.parameters) != action.source_definition_id):
            continue
        hands = resting_hands(action)
        name = action.display_name.removesuffix(" attack")
        for held, verb in ((0, "Stow"), (1, "Draw")):
            grip = {"weapon": action.source_definition_id, "held": held, "hands": hands}
            out.append(with_variant(ActionDefinition(
                source_definition_id=f"action:typed.{info['short']}.equipment_grip."
                                     + hashlib.sha256(action.source_definition_id.encode()).hexdigest()[:10] + "." + verb.lower(),
                display_name=f"{verb} {name} ({'uses' if held else 'frees'} {hands} hand{'s' if hands != 1 else ''}; no Action)",
                owner_id=info["actor_id"], economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
                parameters={"equipment_grip": grip, "expected_damage": 0,
                            **({"once_a_turn": True, "blocked_by_turn_flag": f"typed_once_turn:{group}"} if group else {}),
                            "description": f"{verb} {name}: {'ready it for weapon attacks' if held else 'put it away; you cannot attack with it until you draw it again'}. "
                                           f"{'Uses' if held else 'Frees'} {hands} hand{'s' if hands != 1 else ''} until you {'stow' if held else 'draw'} it. Costs no Action or resource.",
                            "typed": {"numbers": info["numbers"], "effects": [{"type": "equipment_grip", **grip}]}}), action.source_definition_id, name, [choice("grip", verb.lower(), verb)]))
    return out


def ai_grip_choice(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """Permit automatic gear changes only toward a usable attack; never Draw/Stow loops."""
    rows = (action.parameters.get("typed") or {}).get("effects") or () if action is not None else ()
    grip = {"held": False} if rows and all(row.get("type") == "handle_item" for row in rows) else \
        action.parameters.get("equipment_grip") if action is not None else None
    if not grip:
        return None
    ready = weapon_grips(engine, actor)
    if any(weapon_allowed(engine, actor, engine.action_catalog[weapon]) for weapon in ready):
        return False
    if not grip["held"]:
        return True
    base = engine.action_catalog[grip["weapon"]]
    requirement = weapon_requirement(engine, base)
    properties = (base.parameters["typed"]["weapon"].get("properties") or "").lower()
    count = 1 if "versatile" in properties and "two-handed" not in properties else requirement[1]
    return not ready and weapon_capacity(engine, actor, grip["weapon"]) >= count


def set_weapon_readiness(engine: Any, actor: Any, weapon: str, held: bool, *,
                         source: str, source_actor_id: str, hand: str | None = None) -> None:
    """Journal readiness for Draw/Stow and same-owner object relocation.

    Possession remains separate: a stored owned weapon is available to Draw,
    while only a drawn weapon contributes its physical grip and can attack.
    Consumers must establish possession before calling this mutation.
    """
    if not held:
        from .item_charges import retire
        if item := item_of(carrying_of(engine, actor.entity_id), weapon_action=weapon):
            retire(engine, object_id(actor.entity_id, item["key"]), source, shared_only=True)
    readiness = dict(actor.equipment_readiness)
    readiness[weapon] = hand if held and hand else int(held)
    name = engine.action_catalog[weapon].display_name.removesuffix(" attack")
    verb = "draws" if held else "stows"
    log = None if source == "system:starting_equipment" else actor.display_name + " " + verb + " " + name + "."
    actor.equipment_readiness = readiness
    engine._append_event("EQUIPMENT_READINESS_SET", source, actor_id=actor.entity_id,
                         target_ids=(actor.entity_id,),
                         payload={"readiness": readiness, **({"log": log} if log else {})})


def starting_equipment(bundle: dict[str, Any], info: dict[str, Any]) -> dict[str, Any] | None:
    """Seal a legal, reproducible loadout through the existing compilation hook."""
    from .gate2_runtime_models import ActionDefinition
    from .starting_loadout import saved_choices, select_loadout
    carrying = bundle.get("carrying")
    if carrying is None:
        return None
    actions = [ActionDefinition.model_validate(row) for row in bundle["action_catalog"]]
    preferences = saved_choices(info["owner_sheet"], info["kit"], info["owner_items"])
    # The compiler publishes each physical weapon's exact inventory key. Use
    # it rather than guessing action suffixes (given weapons and copies differ).
    weapon_items = {row["row"]["inventory_key"]: row["owner_action"] for row in bundle.get("weapons") or []}
    carrying = {**carrying, "items": [{**item, **({"weapon_action": weapon_items[item["key"]]}
                                               if item["key"] in weapon_items else {})}
                                     for item in carrying.get("items") or []]}
    plan = select_loadout(actions, carrying, bundle["actor_id"], preferences)
    return {**bundle, "carrying": {**carrying, "starting_loadout": {**plan, "preferences": preferences}}}


def ready_starting_equipment(engine: Any) -> None:
    """Journal initial grips once at genesis; cold loads restore their saved overrides.

    Inert without a freshly compiled starting_loadout. No selection happens on
    turn start, drop, or recovery, so a stowed spare never draws itself.
    """
    from .starting_loadout import physical_weapons, select_loadout
    from .item_uses import is_destroyed
    source = "system:starting_equipment"
    for actor in engine.state.actors.values():
        carrying = carrying_of(engine, actor.entity_id) or {}
        sealed = carrying.get("starting_loadout")
        if (sealed is None or actor.equipment_readiness
                or any(event.source_definition_id == source and event.actor_id == actor.entity_id
                       and event.payload.get("starting_equipment") == 1 for event in engine.events)):
            continue
        actions = [action for action in owned_actions(engine, actor.entity_id)
                   if not is_destroyed(actor, weapon=action.source_definition_id)]
        plan = select_loadout(actions, carrying, actor.entity_id, sealed.get("preferences") or (),
                              hands=len(hand_parts(engine, actor)))
        readiness = {action.source_definition_id: int(action.source_definition_id in plan["weapons"])
                     for action in physical_weapons(actions, actor.entity_id)}
        actor.equipment_readiness = readiness
        for item in carrying.get("items") or []:
            if not item.get("shield") or item["key"] in plan["held_items"]:
                continue
            if owned_item_location(actor, item["key"]) is None:
                engine._apply_condition(actor, "condition:typed.shield_equipped", source, actor.entity_id,
                                        expires_on="UNTIL_REMOVED",
                                        data={"item_key": item["key"], "item_name": item["name"],
                                              "owner": actor.entity_id, "held_by": actor.entity_id,
                                              "object_location": "carried", "label": item["name"] + " carried"})
        for item in carrying.get("items") or []:
            if item.get("shield") or item["key"] not in plan["held_items"]:
                continue
            part = next(iter(free_hands(engine, actor)), None)
            if part and owned_item_location(actor, item["key"]) is None:
                engine._apply_condition(actor, "condition:typed.held_object", source, actor.entity_id,
                                        expires_on="UNTIL_REMOVED",
                                        data={"item_key": item["key"], "item_name": item["name"],
                                              "owner": actor.entity_id, "held_by": actor.entity_id,
                                              "object_location": "hand:" + part, "hand": part,
                                              "label": item["name"] + " held"})
        if physical_weapons(actions, actor.entity_id) or carrying.get("items"):
            engine._append_event("EQUIPMENT_READINESS_SET", source, actor_id=actor.entity_id,
                                 target_ids=(actor.entity_id,),
                                 payload={"readiness": readiness, "log": actor.display_name + ": " + plan["note"],
                                          "starting_equipment": 1})


def change_grip(ctx: Any, row: dict[str, Any]) -> None:
    """A draw and a stow of one turn, whichever came first, form one exchange. ``on_change`` on either end answers a change of family."""
    from .typed_executor import run_effects

    engine, actor, weapon = ctx.engine, ctx.actor, row["weapon"]
    set_weapon_readiness(engine, actor, weapon, bool(row["held"]), source=ctx.source, source_actor_id=actor.entity_id)
    drawn = actor.turn_flags.setdefault("drawn", {})
    if row["held"]:
        drawn[engine.action_catalog[weapon].parameters["typed"]["weapon"]["key"]] = None
    grips = actor.turn_flags.setdefault("grips", {})
    grips["draw" if row["held"] else "stow"] = weapon, row.get("on_change")
    if len(grips) == 2:
        del actor.turn_flags["grips"]
        (old, stowing), (new, drawing) = grips["stow"], grips["draw"]
        drawn[engine.action_catalog[new].parameters["typed"]["weapon"]["key"]] = old
        effects = stowing or drawing
        if effects and len({engine.action_catalog[key].parameters["typed"]["weapon"]["weapon_family"] for key in (old, new)}) == 2:
            ctx.damage_cache["exchange"] = (old, new)
            run_effects(ctx, effects)


def handling(engine: Any, actor: Any, row: dict[str, Any]) -> dict[str, str]:
    """{"<way>|<item key>": its name on the button} for each thing ``actor`` could do now with one item of its own, in one of
    the row's ``ways``: "draw" and "stow" a weapon or Shield, "store" and "retrieve" (``slots_by_cl``, ``pounds_by_cl``),
    "don" (from within reach, or ``within_ft``) and "doff" body armor, "release" a weapon it is proficient with or a Shield to float
    ``as`` its Armament or another such thing, "call" that back or let it "fall"; only weapons that suit ``with``, if it is given.
    ``release_area``: only attuned equipment, including implements, each as its own area (e.g. {"shape": "sphere", "size_ft": 0})."""
    from . import armour
    from .event_filters import suits
    from .gate2_runtime_models import Position
    from .typed_amounts import by_cl
    from .unmaking import cultivation_level

    level, ways, found = {"cl": cultivation_level(engine, actor)}, row["ways"], {way: {} for way in ("draw", "retrieve", "don", "call", "fall", "stow", "store", "doff", "release")}
    off = {held.data["item_key"]: held.data["dropped_at"] for held in actor.conditions.values() if held.condition_id == ARMOR_OFF}
    away = {held.data["item_key"]: held.data.get("floats") for held in actor.conditions.values() if held.condition_id == STORED}
    grips, room = weapon_grips(engine, actor), len(free_hands(engine, actor))
    for item in (carrying_of(engine, actor.entity_id) or {}).get("items") or []:
        key, weapon = item["key"], item.get("weapon_action")
        if row.get("with") and not (weapon and suits(engine.action_catalog[weapon].parameters["typed"], set(row["with"]))):
            continue
        if key in away:
            if not away[key]:
                found["retrieve"][key] = f"Retrieve {item['name']}"
            elif away[key]["as"] == row.get("as"):
                found["call"][key], found["fall"][key] = f"Call {item['name']}", f"{item['name']} falls"
            continue
        if key in off:
            if engine.grid.distance_ft(actor.position, Position(**off[key])) <= row.get("within_ft", 5):
                found["don"][key] = f"Put on {item['name']}"
            continue
        if armour.is_worn_body_armor(item) and holds(engine, actor, key):
            found["doff"][key] = f"Take off {item['name']}"
            continue
        if not holds(engine, actor, key):
            continue
        if weapon in grips or item.get("shield") and armour.can_equip(engine, actor, key, "doff"):
            if can_drop(engine, actor, key):
                found["stow"][key] = f"Stow {item['name']}"
        elif weapon and room >= resting_hands(engine.action_catalog[weapon]) and not barred_from_drawing(actor, weapon) \
                or item.get("shield") and armour.can_equip(engine, actor, key, "don"):
            found["draw"][key] = f"Draw {item['name']}"
        if row.get("release_area") and not item.get("attuned"):
            continue
        if "release" in ways and can_drop(engine, actor, key) and (
                item.get("shield") or weapon and (row.get("release_area") or engine.action_catalog[weapon].parameters["typed"].get("proficient"))
                or row.get("release_area") and not weapon and not item.get("body_slot")):
            found["release"][key] = f"Release {item['name']}"
        if "store" in ways and (row.get("exchange_spent") or len(away) < by_cl(row["slots_by_cl"], level, 0)) and can_drop(engine, actor, key) \
                and pounds(item.get("weight_lb")) <= by_cl(row["pounds_by_cl"], level, 0):
            found["store"][key] = f"Store {item['name']}"
    return {f"{way}|{key}": label for way, rows in found.items() if way in ways for key, label in rows.items()}


def handle_item(ctx: Any, row: dict[str, Any]) -> None:
    """One item changes place as part of an ability, the holder's pick of the row's ways (:func:`handling`); ``any`` lets it name
    several at once, or none ("the items already in your Treasury"). ``kit`` lets the holder change each item once, freeing hands as it goes. The computer only takes things to hand, never puts them away."""
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_amounts import by_cl
    from .typed_executor import _reweigh, default_subjects
    from .unmaking import cultivation_level

    engine = ctx.engine
    for subject in default_subjects(ctx, row):
        changed = set()
        choices = handling(engine, subject, row)
        if row.get('exchange_spent'):
            # Take the retrieval menu before storing: the outgoing item cannot answer its own exchange.
            outgoing = next((item['key'] for item in carrying_of(engine, subject.entity_id)['items']
                             if 'store|' + item['key'] in choices and item['item_id'].endswith('.' + ctx.typed['spent'].split('.')[-1])), None)
            if not outgoing:
                continue
            choices = {key: label for key, label in choices.items() if key.startswith('retrieve|')}
        if not choices:
            continue
        while choices:
            most = by_cl(row["slots_by_cl"], {"cl": cultivation_level(engine, subject)}, 0) if row.get("any") else 1
            if row.get("release_area") and row["release_area"].get("moves_ft") and "release" in row["ways"]:
                most -= sum((c.data.get("floats") or {}).get("as") == row["as"] for c in subject.conditions.values())
                if not most:
                    break
            optional = bool(row.get("any") or row.get("kit"))
            picked = ask(engine, ctx.intent, checkpoint_id(engine, "handle_item", ctx.source, subject.entity_id), subject, CHOICE + "handle_item",
                         list(choices), labels=choices, minimum=int(not optional), maximum=min(most, len(choices)), default_count=most if row.get("release_area") else int(not row.get("any")),
                         allow_decline=optional, automatic_options=[choice for choice in choices if choice.startswith(("draw|", "retrieve|", "don|", "call|", "fall|", "release|"))],
                         prompt=row["as"] if row.get("release_area") else f"{ctx.action.display_name}: {'choose what you put into it before the fight.' if row.get('any') else 'choose the item.'}")
            for way, key in (choice.split("|", 1) for choice in picked):
                if row.get('exchange_spent'):
                    _handle(ctx, subject, 'store', outgoing, row)
                _handle(ctx, subject, way, key, row)
                if row.get("attune"):
                    from .item_uses import attune
                    attune(ctx, {"store": outgoing, "retrieve": key})
                changed.add(key)
            if not row.get("kit") or not picked:
                break
            choices = {way: name for way, name in handling(engine, subject, row).items() if way.split("|", 1)[1] not in changed}
        _reweigh(ctx)


def _handle(ctx: Any, subject: Any, way: str, key: str, row: dict[str, Any]) -> None:
    from . import armour

    engine = ctx.engine
    item = item_of(carrying_of(engine, subject.entity_id), key=key)
    weapon = item.get("weapon_action")
    if way == "doff":
        engine._apply_condition(subject, ARMOR_OFF, ctx.source, subject.entity_id, expires_on="UNTIL_REMOVED", unavoidable=True, data={
            "item_key": key, "item_name": item["name"], "dropped_at": subject.position.model_dump(mode="json"),
            "ac_lost": armour.body_armor_ac(engine, subject), "label": f"{item['name']} is off"})
    elif way == "don":
        _remove(engine, subject, next(iid for iid, held in subject.conditions.items() if held.condition_id == ARMOR_OFF and held.data["item_key"] == key),
                ctx.source, ctx.actor.entity_id)
    elif way in ("store", "release"):
        floats = {"as": row.get("as"), "weapon": weapon, "ac": armour.compiled_shield_bonus(engine, subject) if item.get("shield") else 0} if way == "release" else None
        if weapon in weapon_grips(engine, subject):
            set_weapon_readiness(engine, subject, weapon, False, source=ctx.source, source_actor_id=ctx.actor.entity_id)
        identity = clear_owned_item_location(engine, subject, key, ctx.source)
        expires = "UNTIL_REMOVED"
        if area := row.get("release_area"):
            from . import zones
            from .typed_executor import duration_expiry

            profile = {"counts_as": row["as"], "item": item["item_id"], "key": key, "floats": floats}
            identity["lends_origin"] = {"type": "origin_choice", "area": item["name"], "of": [item["item_id"], key], "moves_ft": area.get("moves_ft")}
            zones._create(ctx, {**area, "name": item["name"], "profile": profile}, subject.position)
            expires = duration_expiry(engine, area["duration"], source=subject, holder=subject)
        engine._apply_condition(subject, STORED, ctx.source, subject.entity_id, expires_on=expires, unavoidable=True, data={
            **identity, "item_key": key, "item_name": item["name"], "held_by": "stored", "floats": floats, "label": f"{item['name']} {'floats on its own' if floats else 'is stored away'}",
            **({"disables_action": weapon} if weapon else {})})
    elif way in ("retrieve", "call", "fall"):
        if row.get("release_area"):
            from . import zones
            for zone in zones.owned(engine, subject, row["as"]):
                if zone.trigger_profile["profile"]["key"] == key:
                    zones.remove(engine, zone, "RECALLED")
        _remove(engine, subject, next(iid for iid, held in subject.conditions.items() if held.condition_id == STORED and held.data["item_key"] == key),
                ctx.source, ctx.actor.entity_id)
        if way == "fall" or weapon and len(free_hands(engine, subject)) < resting_hands(engine.action_catalog[weapon]) or not free_hands(engine, subject):
            lay_down(engine, subject, item, ctx.source)  # with no free hand it appears in the space beside its owner
        elif weapon:
            set_weapon_readiness(engine, subject, weapon, True, source=ctx.source, source_actor_id=ctx.actor.entity_id)
    elif weapon and subject is ctx.actor:
        change_grip(ctx, {**row, "weapon": weapon, "held": way == "draw"})
    elif weapon:
        set_weapon_readiness(engine, subject, weapon, way == "draw", source=ctx.source, source_actor_id=ctx.actor.entity_id)
    else:
        armour.place_shield(engine, subject, key, "don" if way == "draw" else "doff", ctx.source)


def floating(ctx: Any, name: str) -> dict[str, Any]:
    """The item at the chosen origin or the one floating as ``name``: its "weapon" (the id of that attack) and a Shield's "ac"."""
    from .action_geometry import here

    for area in here(ctx.engine, ctx.actor):
        if item := (area.trigger_profile.get("profile") or {}).get("floats"):
            return item
    return next((held.data["floats"] for held in ctx.actor.conditions.values()
                 if held.condition_id == STORED and (held.data.get("floats") or {}).get("as") == name), {})


def floating_blow(ctx: Any, effect: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    """An attack whose damage row names a floating item ("floats": "domain_armament") is made with the real weapon released as it:
    the higher of both dice, the weapon's damage types and enhancement, and what the weapon itself does on a hit.
    An "attack_kind" of weapon is that weapon's normal attack."""
    from dataclasses import replace
    from .typed_amounts import effect_dice

    rows = effect.get("on_hit") or []
    row = next((row for row in rows if row.get("floats")), None)
    weapon = floating(ctx, row["floats"]).get("weapon") if row else None
    if not weapon:
        return ctx, effect
    typed, own = ctx.engine.action_catalog[weapon].parameters["typed"], effect_dice(row, ctx.numbers)
    blade = typed["weapon"]
    dice = max(own, {key: blade["damage"][key] for key in ("count", "sides")}, key=lambda dice: dice["count"] * (dice["sides"] + 1))
    swing = next(one for one in typed["effects"] if one["type"] == "attack")
    if effect["attack_kind"] == "weapon":  # the weapon's own normal attack, Extra Attack included
        return (replace(ctx, typed={**ctx.typed, "weapon": blade, "weapon_source_id": weapon, "numbers": typed["numbers"]}),
                {**swing, "floats": row["floats"]})
    blow = {**row, "dice": dice, "dice_by_cl": None, "types_from": None, "flat": int(row.get("flat") or 0) + int(typed.get("magic_bonus") or 0),
            "damage_types": [kind.lower() for kind in blade.get("damage_types") or [blade["damage_type"]]]}
    return replace(ctx, typed={**ctx.typed, "weapon_source_id": weapon}), {**effect, "on_hit": [
        *(blow if one is row else one for one in rows), *(one for one in swing.get("on_hit") or [] if one.get("item_property"))]}


def lay_down(engine: Any, actor: Any, item: dict[str, Any], source: str) -> None:
    """The item lies at its owner's feet until it is picked up; a weapon can't attack meanwhile."""
    key = item["key"]
    data = {**clear_owned_item_location(engine, actor, key, source), "item_key": key, "item_name": item.get("name"),
            "dropped_at": actor.position.model_dump(mode="json")}
    if item.get("weapon_action"):
        data["disables_action"] = item["weapon_action"]  # the engine offers its "Pick up" within reach
    from .item_charges import retire
    retire(engine, object_id(actor.entity_id, key), source, shared_only=True)
    engine._apply_condition(actor, DROPPED, source, actor.entity_id, expires_on="UNTIL_REMOVED", data=data)
    from .zones import sync_inside
    sync_inside(engine, source)  # what lasts only while it is borne is over



import re
from .catalog_queries import catalog_fact, owned_actions

HANDS = ("hand:left", "hand:right")
GRAPPLED = "condition:typed.grappled"


def supports_grips(engine: Any, actor: Any) -> bool:
    """Opt into managed grips for catalogs compiled with the equipment policy.

    Historical bundles are immutable and have no Draw/Stow actions. Preserve
    their original weapon policy instead of imposing an unmanageable loadout.

    The catalog does not change during a fight, so the answer is a constant
    per actor: it is precomputed once in the catalog_queries index and read in
    O(1), instead of scanning every owned action on every candidate check.
    """
    return catalog_fact(engine, 'supports_grips', _supports_grips).get(actor.entity_id, False)


def _supports_grips(catalog):
    """Owners whose actions opt into managed grips (see supports_grips)."""
    return {action.owner_id: True for action in catalog.values()
            if action.parameters.get("equipment_grip")
            or action.parameters.get("equipment_hands_model") == 1}


def resting_hands(action: Any) -> int:
    """Physical grips restored by drawing, recovering or taking this weapon."""
    properties = ((action.parameters.get("typed") or {}).get("weapon") or {}).get("properties") or ""
    return 2 if re.search(r"\bPaired\b(?! Method)", properties, re.I) else 1


def holding_hands(engine: Any, identity: str) -> int:
    """How many hands this weapon needs in order to be *held*, not to be swung.

    The grip you rest the object in is ``resting_hands`` on the weapon's own action, and it is the same for
    everything that carries it (a Two-Handed or Versatile weapon is held in one hand and needs its second
    hand only to attack, as this module's docstring states). ``weapon_requirement`` is deliberately not used
    here: that answers the harder question of swinging it, which is a separate legality check for anything
    that attacks with a caught object. Default-inert: an id this fight's catalog does not hold takes one hand,
    the ordinary case, rather than refusing a catch it cannot price.
    """
    action = engine.action_catalog.get(identity)
    return resting_hands(action) if action is not None else 1


def weapon_grips(engine: Any, actor: Any) -> dict[str, int]:
    """Readied physical weapons, with persisted Draw/Stow overriding legacy defaults."""
    return shared_query(engine, ('weapon_grips', id(actor)),
                        lambda: _weapon_grips(engine, actor), refs=(actor,))


def _default_grips(engine: Any, actor: Any) -> set[str]:
    """The weapons in hand while nothing was chosen: refined gear first, in catalog order, as many as the hands hold beside a Shield.

    Read from the original gear, not from what is left of it: dropping a weapon must not spontaneously draw a stowed spare, and
    a destroyed Shield's hand stays a default readied hand."""
    from factory_authoring.starting_kits import item_definition
    from .starting_loadout import treasure_weapon
    from .weapon_delivery import _own_and_borrowed
    items = (carried_identity(engine, actor.entity_id) or {}).get("items") or []
    by_weapon = {item["weapon_action"]: item for item in items if item.get("weapon_action")}
    remaining = max(0, len(hand_parts(engine, actor)) - sum(
        (item_definition(str(item.get("item_id") or "")) or {}).get("armor_category") == "shield" for item in items))
    defaults = set()
    own, _borrowed = catalog_fact(engine, 'own_and_borrowed_weapons', _own_and_borrowed).get(actor.entity_id, ((), {}))
    for _number, action in sorted(own, key=lambda row: not treasure_weapon(row[1], by_weapon)):
        n = resting_hands(action)
        if ".weapon." in action.source_definition_id and (action.parameters.get("typed") or {}).get("weapon") and n <= remaining:
            defaults.add(action.source_definition_id)
            remaining -= n
    return defaults


def _weapon_grips(engine: Any, actor: Any) -> dict[str, int]:
    if not supports_grips(engine, actor):
        return {}  # Default-inert for historical catalogs, not a bundle migration.
    defaults = catalog_fact(engine, ('default_grips', actor.entity_id), lambda catalog: _default_grips(engine, actor))
    choices = actor.equipment_readiness
    out = {}
    for identity, action in available_weapons(engine, actor, include_busy=True).items():
        if ".weapon." not in identity:
            continue
        # Taken equipment is explicitly held through held_by, not an initial kit default.
        ready = choices.get(identity, int(identity in defaults or bool(action.parameters.get("requires_held_weapon"))))
        if ready:
            out[identity] = resting_hands(action)
    return out


def physical_row(engine: Any, row: Any) -> bool:
    if (row.data or {}).get("grapple_source") == "physical" or (row.data or {}).get("grappling_part"):
        return True
    action = engine.action_catalog.get(row.source_definition_id)
    typed = ((action.parameters or {}).get("typed") or {}) if action is not None else {}
    return typed.get("unarmed_option") == "grapple"


def physical_holds(engine: Any, actor: Any) -> list[tuple[Any, Any]]:
    return [(target, row) for target in engine.state.actors.values() for row in target.conditions.values()
            if row.condition_id == GRAPPLED and row.source_actor_id == actor.entity_id and physical_row(engine, row)]


def hand_parts(engine: Any, actor: Any) -> tuple[str, ...]:
    return tuple(HANDS)


def occupancy(engine: Any, actor: Any, *, grips: dict[str, int] | None = None) -> dict[str, tuple[str, ...]]:
    """Map each part to occupants; overflow uses occupied:overflow:N keys.

    Weapon occupant ids are their base actions, shield ids are inventory keys,
    and hold ids are condition instance ids. Consumers may reuse only the
    delivering weapon's own resting grip, never another item's or a hold's.
    """
    from factory_authoring.starting_kits import item_definition

    hands = hand_parts(engine, actor)
    occupied: dict[str, list[str]] = {}
    def place(who, part=None):
        key = part or next((p for p in hands if p not in occupied), f"occupied:overflow:{len(occupied)}")
        occupied.setdefault(key, []).append(who)

    for held in actor.conditions.values():
        for _ in range(((held.data or {}).get("rule") or {}).get("hands_busy", 0)):
            place("hold:" + held.instance_id)
    for _, row in sorted(physical_holds(engine, actor), key=lambda item: (item[1].applied_sequence, item[1].instance_id)):
        place("hold:" + row.instance_id, (row.data or {}).get("grappling_part"))
    extra = stolen_object_hands(engine, actor)
    for part, who in (extra.items() if isinstance(extra, dict) else ()):
        place(str(who), str(part))
    from .armour import orbiting
    for item in (carrying_of(engine, actor.entity_id) or {}).get("items") or []:
        if (item_definition(str(item.get("item_id") or "")) or {}).get("armor_category") == "shield" \
                and holds(engine, actor, item["key"]) and not orbiting(engine, actor):  # a floating shield leaves both hands free
            location = owned_item_location(actor, item["key"])
            if location is None:
                place("shield:" + item["key"])
            elif location.startswith("hand:"):
                place("shield:" + item["key"], location.removeprefix("hand:"))
    explicit = {weapon: part for weapon, part in actor.equipment_readiness.items()
                if isinstance(part, str) and part in hands}
    ready = weapon_grips(engine, actor) if grips is None else grips
    # Reserve explicit equipment parts before allocating deterministic defaults.
    for identity in sorted(ready, key=lambda key: key not in explicit):
        for index in range(ready[identity]):
            place("weapon:" + identity, explicit.get(identity) if index == 0 else None)
    return {part: tuple(owners) for part, owners in occupied.items()}


def free_hands(engine: Any, actor: Any, *, occupied: dict[str, tuple[str, ...]] | None = None) -> tuple[str, ...]:
    occupied = occupancy(engine, actor) if occupied is None else occupied
    if any(part.startswith("occupied:overflow:") for part in occupied):
        return ()
    return tuple(part for part in hand_parts(engine, actor) if part not in occupied)


def weapon_requirement(engine: Any, action: Any, *, effect: dict[str, Any] | None = None) -> tuple[str, int] | None:
    """Resolve variants, weapon-delivered talents and opportunity copies, including legacy metadata."""
    typed = (action.parameters or {}).get("typed") or {}
    weapon_packet = effect is not None and delivery_kind(typed, effect, action.parameters) == 'weapon'
    if not weapon_packet and (typed.get('source') == 'unarmed_strike' or typed.get('unarmed_option')):
        return None  # Unarmed attacks/options do not need the maneuver's original ranged weapon held.
    identity = weapon_identity(engine, action.source_definition_id, typed, getattr(action, 'parameters', None), owner_id=getattr(action, 'owner_id', None))
    base = engine.action_catalog.get(identity)
    weapon = typed.get("weapon") or ((base.parameters.get("typed") or {}).get("weapon") if base else None)
    if not weapon or ".weapon." not in identity:
        return None
    properties = weapon.get("properties") or ""
    requirement = int(action.parameters.get("requires_hands") or 1)
    if re.search(r"\bTwo-Handed(?: Method)?\b", properties, re.I):
        requirement = 2
    requirement = max(requirement, resting_hands(base or action))
    versatile = re.search(r"Versatile \(?(\d+)d(\d+)", properties, re.I)
    damage = weapon.get("damage") or {}
    if versatile and int(damage.get("sides") or 0) == int(versatile.group(2)):
        requirement = 2
    if pair_attack(action):
        requirement = max(2, requirement)
    return identity, requirement


def pair_attack(action: Any) -> bool:
    """Extra Light attacks and their compiled Answering-Weapon variants."""
    typed = action.parameters.get("typed") or {}
    return (typed.get("pair_role") == "answer" or "#offhand" in action.source_definition_id
            or bool(action.parameters.get("following_strike")))


def weapon_capacity(engine: Any, actor: Any, identity: str, *, occupied: dict[str, tuple[str, ...]] | None = None) -> int:
    """Hands available to this weapon after all other physical occupants."""
    occupied = occupancy(engine, actor) if occupied is None else occupied
    own = "weapon:" + identity
    slots = hand_parts(engine, actor)
    blocked = sum(1 for p, owners in occupied.items()
                  if p in slots or p.startswith(("hand:", "occupied:overflow:"))
                  for owner in owners if owner != own)
    return max(0, len(slots) - blocked)


def _versatile_printed_sides(engine: Any, action: Any) -> tuple[int, int] | None:
    """This weapon's printed ``(ordinary, two_handed)`` die sides, or None when it is not Versatile.

    Read from the catalog item, never from the action's own die: that die was already grip-selected at
    compilation, so it cannot say what the other printed grip is.
    """
    from types import SimpleNamespace

    from .weapon_delivery import delivered_weapon_item

    item = delivered_weapon_item(SimpleNamespace(engine=engine, action=action, typed=(action.parameters.get("typed") or {})))
    properties = str(item.get("properties") or "")
    if "versatile" not in properties.lower() or re.search(r"\bTwo-Handed\b", properties, re.I):
        return None
    ordinary = re.search(r"(\d+)d(\d+)", str(item.get("damage") or ""))
    two_handed = re.search(r"Versatile \(?(\d+)d(\d+)", properties, re.I)
    if not ordinary or not two_handed:
        return None
    return int(ordinary.group(2)), int(two_handed.group(2))




def weapon_damage_dice(ctx: Any) -> bool:
    """True when this attack's dice are the weapon's own damage, so a grip may resize them.

    A Versatile grip changes which printed die the weapon swings with. A technique that printed
    its own die instead (Close Haft Strike's level-table die, whatever weapon delivers it) is not
    weapon damage and keeps the die its row names. Damage taken from the weapon's damage --
    including a technique that adds a flat bonus on top of it -- still is, and follows the grip.

    The answer is the executor's own, via Context.weapon_damage_dice: a technique's printed die can
    be numerically identical to the weapon's (both 1d8), so no comparison of the dice can decide it.
    Default False outside a typed attack, where nothing is a weapon die.

    Used by equipment_hands.versatile_grip_die, the one place a grip rewrites a die.
    """
    return bool(getattr(ctx, "weapon_damage_dice", False))


def versatile_die_sides(engine: Any, actor: Any, action: Any) -> int | None:
    """The die sides a Versatile attack should use with the hands actually free right now.

    The two-handed die unless a shield takes the other hand. Both printed dice are
    read from the catalog weapon, never from the action's own (already grip-selected) die, so this
    resolves in either direction: a weapon compiled one-handed returns to its two-handed die when the
    hand frees up, and one compiled two-handed falls back when an occupant takes the other hand. Only the
    die size changes; the die count stays whatever the technique or ability printed.

    Default-inert: a catalog without the managed-grip policy marker (every historical bundle) returns
    None, so its compiled die is authoritative and no saved fight changes.
    """
    if not supports_grips(engine, actor):
        return None
    printed = _versatile_printed_sides(engine, action)
    requirement = weapon_requirement(engine, action)
    if printed is None or printed[0] == printed[1] or requirement is None:
        return None
    return printed[1] if weapon_capacity(engine, actor, requirement[0]) >= 2 else printed[0]


def weapon_allowed(engine: Any, actor: Any, action: Any, *, effect: dict[str, Any] | None = None) -> bool | None:
    if not supports_grips(engine, actor):
        return None
    if (action.parameters.get("typed") or {}).get("body_twin") and pair_attack(action):
        return bool(free_hands(engine, actor)) and any("offhand:body" in (engine.action_catalog[k].parameters["typed"].get("opens") or ()) for k in weapon_grips(engine, actor))
    requirement = weapon_requirement(engine, action, effect=effect)
    if requirement is None:
        return None
    identity, count = requirement
    if identity not in available_weapons(engine, actor):
        return False  # Occupying a grip does not make a bound weapon usable.
    ready = weapon_grips(engine, actor)
    if identity not in ready:
        return False
    occupied = occupancy(engine, actor, grips=ready)
    if any(p.startswith("occupied:overflow:") for p in occupied):
        return False
    # An off-hand/Light attack needs the pair in both hands, not one spare
    # hand reused after stowing the lead weapon. Ordinary attacks can reuse
    # their own resting grip and genuinely empty hands.
    typed = action.parameters.get("typed") or {}
    if pair_attack(action):
        if free_hands(engine, actor) and any((t := engine.action_catalog[k].parameters.get("typed")) and t.get("body_twin")
                                            and set(t.get("opens", ())).intersection(typed.get("uses", ())) for k in actor.action_ids):
            return True
        grips = [owners for p, owners in occupied.items() if p in hand_parts(engine, actor)]
        if sum(len(owners) == 1 and owners[0].startswith("weapon:") for owners in grips) < count:
            return False
        answer = engine.action_catalog.get(identity + "#offhand")
        uses = set(typed.get("uses") or ((answer.parameters.get("typed") or {}).get("uses") if answer else []) or [])
        return any(uses.intersection((weapon.parameters.get("typed") or {}).get("opens") or [])
                   for key, weapon in available_weapons(engine, actor).items() if key in ready)
    properties = (typed.get("weapon") or {}).get("properties") or ""
    flexible = "versatile" in properties.lower() and not re.search(r"\bTwo-Handed\b", properties, re.I)
    return weapon_capacity(engine, actor, identity, occupied=occupied) >= (1 if flexible else count)


from . import needle

CHOICE = "choice:scoundrel."
ADJACENT_FT = 5
TAKE, FALL, PLANT = "take", "fall", "plant"
REPOSITION = "reposition"  # the printed "take into a free hand" / "fall into an unoccupied space" / "plant"
DISARMED = "condition:typed.disarmed"


def _answering_for_itself(engine: Any, creature: Any) -> bool:
    """Whether nobody is answering for this creature, so its own controller picks (checklist 9: an AI actor decides)."""
    return (getattr(engine, "typed_control_modes", None) or {}).get(creature.entity_id) == "LOCAL_AUTO"


def _remove(engine: Any, creature: Any, iid: str, source: str, actor_id: str) -> None:
    """Take off exactly one condition instance, keeping its replay identity in the log (combat/penalty_instances)."""
    from .penalty_instances import drop_condition

    drop_condition(engine, creature, iid, source)


# ------------------------------------------------------------------- Steal: which object, and what happens to it
def object_id(owner_id: str, key: str) -> str:
    """One object's own name for the rest of the fight: whose bundle lists it, and the item it is there.

    Two fighters carrying the same thing are two objects, and an item key alone cannot say which: this table's bundles
    list a key, a name, a weight and whether the item is worn or a weapon, so the bundle a thing sits in is the only
    identity it has. That bundle never changes while the object's record exists (the record is what moves the object
    out of that creature's possession, not out of its bundle), so this stays the same through every handover -- and a
    fight saved before records carried it still works, because a record is filed on exactly that creature.
    """
    from .item_uses import identity
    return identity(owner_id, key)


def _record_identity(filed: Any, data: dict[str, Any]) -> str:
    """The identity a transfer record already names, or the one the creature it is filed on gives it."""
    return str(data.get("object_id") or "") or object_id(filed.entity_id, str(data.get("item_key") or ""))


def _handover_records(engine: Any, holder_id: str) -> list[tuple[Any, dict[str, Any]]]:
    """Every transfer record in the fight that says this creature has the object, as (creature filed on, record data).

    A record says who has the object; it stays filed on the creature whose bundle lists that object, which is what
    combat/carry.py reweighs from. Reading every creature's records is how a received object is found at all.
    """
    from .item_uses import is_destroyed
    return [(creature, dict(row.data or {}))
            for creature in sorted(engine.state.actors.values(), key=lambda row: row.entity_id)
            for row in creature.conditions.values()
            if (row.data or {}).get("held_by") == holder_id
            and not is_destroyed(creature, key=str((row.data or {}).get("item_key") or ""),
                                 weapon=str((row.data or {}).get("disables_action") or ""))]


def possessions(engine: Any, creature: Any) -> list[dict[str, Any]]:
    """Every item creature actually has on it right now, from its own bundle and from anything handed to it.

    An item lying on the ground or in someone else's hands is not here, and a weapon another creature has taken
    or knocked away is named by the action that no longer works -- both read from the conditions combat/carry.py
    reweighs from, so this is the same current possession the load sees. An item received from another creature
    is here too, so a thief can go on planting what they just took.

    A received object keeps its own identity through every handover: the record names the creature whose bundle
    lists it (``owner``) and the object's own name, so a pack planted in a stranger's hands is still that pack
    even though the stranger never carried it, and the load can still weigh it. Every row carries that identity as
    ``object``, so a creature holding two of the same thing (its own pack and the pack it took) is shown both: two
    identical items are two objects, and a record for one of them is never read as the other.
    """
    from . import carry

    gone = {_record_identity(creature, row.data or {}) for row in creature.conditions.values()
            if (row.data or {}).get("dropped_at") or (row.data or {}).get("held_by")}
    # Only a real weapon identity can be "disabled": an ordinary object has no weapon action, and treating its empty
    # identity as disabled would hide every ordinary thing on the creature.
    disabled = {str((row.data or {}).get("disables_action") or "").split("#")[0]
                for row in creature.conditions.values() if (row.data or {}).get("disables_action")}
    held = [{**dict(item), "object": object_id(creature.entity_id, str(item.get("key") or ""))}
            for item in ((carry.carrying_of(engine, creature.entity_id) or {}).get("items") or [])
            if str(item.get("key") or "") and object_id(creature.entity_id, str(item.get("key") or "")) not in gone
            and (not str(item.get("weapon_action") or "")
                 or str(item.get("weapon_action")).split("#")[0] not in disabled)]
    seen = {str(row.get("object") or "") for row in held}
    for filed, data in _handover_records(engine, creature.entity_id):
        key, identity = str(data.get("item_key") or ""), _record_identity(filed, data)
        if not key or identity in seen:
            continue
        source = engine.state.actors.get(str(data.get("owner") or "")) or filed
        item = carry.item_of(carry.carrying_of(engine, source.entity_id), key=key)
        held.append({**(dict(item) if item is not None
                          else {"key": key, "name": str(data.get("item_name") or "object"), "kind": "item"}),
                     "object": identity, "worn": False,
                     **({"location": data["object_location"]} if data.get("object_location") else {})})
        seen.add(identity)
    return held


def held_possessions(engine: Any, creature: Any) -> list[dict[str, Any]]:
    """Current possessions whose exact physical identity occupies a hand.

    Equipment occupants name owned shields/weapon actions, while transferred
    objects name their recorded part. A bare inventory key in that part cannot
    admit a different owner's copy, or a copy recorded in storage. This is a
    pure query over the public equipment model and the existing transfer ledger.
    """
    from . import carry

    occupied = carry.occupancy(engine, creature)
    hands = {value for occupants in occupied.values() for value in occupants}
    recorded = {}
    for filed, data in _handover_records(engine, creature.entity_id):
        part, key = str(data.get('hand') or ''), str(data.get('item_key') or '')
        if f'object:{key}' in occupied.get(part, ()):
            recorded[_record_identity(filed, data)] = part
    out = []
    for item in possessions(engine, creature):
        if item.get('name') == item.get('item_id'):
            from factory_authoring.starting_kits import item_definition
            item = {**item, 'name': (item_definition(str(item['item_id'])) or {}).get('name') or 'held item'}
        identity = str(item['object'])
        owned = identity == object_id(creature.entity_id, str(item['key']))
        if (identity in recorded or (owned and
                (f"weapon:{item.get('weapon_action')}" in hands or f"shield:{item['key']}" in hands))):
            out.append(item)
    return out


def can_drop_held_object(engine: Any, holder: Any, item: dict[str, Any]) -> bool:
    """Pure native forced-drop admission over exact current held identity.

    Reuses this operation's existing explicit item protections. No state,
    events, consent or new permissions are created by a menu query.
    """
    identity = str(item.get('object') or '')
    current = next((row for row in held_possessions(engine, holder)
                    if row.get('object') == identity), None)
    if any(c.data.get("stamp") and c.data.get("object") == identity and c.data.get("protected")
           for maker in engine.state.actors.values() for c in maker.conditions.values()):
        return False
    return current is not None and not any(current.get(flag) for flag in
            ('artifact', 'soul_bound', 'fused', 'protected', 'sealed'))


def drop_held_object(engine: Any, holder: Any, item: dict[str, Any], *, source: str, by: Any) -> bool:
    """Drop one exact held identity at the holder's feet, including borrowed gear.

    Public forced-drop adapter for commands. Protection and real hand occupancy
    are rechecked; the ordinary transfer ledger owns identity and encumbrance.
    """
    from . import carry
    from .history_feed import note

    identity = str(item.get("object") or "")
    current = next((row for row in held_possessions(engine, holder)
                    if row.get("object") == identity), None)
    if current is None or not can_drop_held_object(engine, holder, current):
        return False
    key = str(current["key"])
    filed, iid = _transfer_record(engine, identity, key, holder)
    data = {"item_key": key, "item_name": current.get("name") or "object",
            "owner": filed.entity_id, "object_id": identity,
            "dropped_at": holder.position.model_dump(mode="json")}
    if current.get("weapon_action"):
        data["disables_action"] = current["weapon_action"]
    _rehome(engine, filed, iid, data, source=source, actor_id=by.entity_id,
            condition_id=carry.DROPPED)
    for creature in engine.state.actors.values():
        carry.refresh(engine, creature, source)
    note(engine, source, by, f"{holder.display_name} drops {data['item_name']} at its feet.", (holder.entity_id,))
    return True


def difficult_to_remove(engine: Any, item: dict[str, Any]) -> bool:
    """"securely fastened, worn tightly, or held in two hands": what makes the printed Steal check Disadvantage.

    An item its wearer has on is fastened or worn tightly, and a two-handed weapon is held in two hands. This
    table has no fastener flag, so an object that is "similarly difficult to remove" for some other reason stays
    the GM's, exactly as before.
    """
    if item.get("worn"):
        return True
    action = engine.action_catalog.get(str(item.get("weapon_action") or ""))
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    return "two-handed" in str((typed.get("weapon") or {}).get("properties") or "").lower()


def _is_that_object(item: dict[str, Any], chosen_object: str) -> bool:
    """Whether a menu answer is this object: by its own identity, or by the bare item key an older answer carries."""
    return str(item.get("object") or "") == chosen_object or str(item.get("key") or "") == chosen_object


def transfer_object(ctx: Any, eff: dict[str, Any]) -> None:
    """The printed Steal result for one chosen object: into a hand, onto the ground, or into the target's hands.

    One record per object, all of it this table's own, so a handover moves in one event and a saved fight replays
    it. The record stays filed on the creature whose bundle lists the object -- that is what combat/carry.py
    reweighs from, and it is what gives the object its name and weight -- and says where the object went:

      into a hand   ``held_by`` naming the thief and the hand it went into, which is what
                    ``stolen_object_hands`` reports to the shared hand model -- "take the object into a free
                    hand" is a hand, so it occupies one;
      onto the ground  ``combat/carry.py`` DROPPED with ``dropped_at``, the same record the table's own Drop
                    uses, so the object lies in that square until somebody picks it up and its weight leaves
                    the creature that carried it;
      planted        ``held_by`` naming the target, on the thief's own record, for the object out of the thief's
                    own hands.

    A second theft or a planting of an object that is already away from its owner re-uses that same record
    (``_transfer_record``) instead of filing another one, so one object never has two homes at once and a
    creature that no longer holds it never keeps claiming it. ``owner`` and ``item_name`` carry the object's own
    identity with the record, so a planted object is still that object in somebody else's hands, and ``object_id``
    (``object_id``) says which object the record follows when two fighters carry the same thing -- without it a
    second identical object would take the first one's record, and the first object would lose its name and its
    place. The row names the object it moves (``object``), so the object chosen is the object moved.

    A weapon also carries the action it disables, which is how the table stops offering the victim that weapon.
    """
    from . import carry
    from . import carry
    from .history_feed import note

    engine, actor = ctx.engine, ctx.actor
    key, result = str(eff.get("item") or ""), str(eff.get("as") or TAKE)
    identity = str(eff.get("object") or "")
    ability = str(eff.get("ability") or "Steal")
    victim = actor if str(eff.get("from") or "victim") == "thief" else ctx.target
    if not key or victim is None or not victim.active:
        return
    item = next((row for row in possessions(engine, victim) if _is_that_object(row, identity or key)), None)
    if item is None:
        return
    # The one record following THIS object, wherever it is filed -- never another object's record for the same key.
    filed, iid = _transfer_record(engine, identity or str(item.get("object") or ""), key, victim)
    identity = identity or str(item.get("object") or "") or object_id(filed.entity_id, key)
    data = {"item_key": key, "item_name": str(item.get("name") or "object"), "owner": filed.entity_id,
            "object_id": identity}
    if result == REPOSITION or (result == PLANT and eff.get("object_locations")):
        location = _carried_location(ctx, ctx.target, item, requested=eff.get("object_location"))
        if location is None:
            return
        data["held_by"] = ctx.target.entity_id
        data["object_location"] = location
        if location.startswith("hand:"):
            data["hand"] = location.removeprefix("hand:")
        condition_id = DISARMED
        verb = "plants" if result == PLANT else "repositions"
        required = carry.holding_hands(engine, str(item.get("weapon_action") or ""))
        place = ("an accessible carried location" if location == "carried" else
                 "an empty hand" if required == 1 else f"{required} empty hands")
        if eff.get("from") == "thief" and result == PLANT:
            say = f"{ability}: {actor.display_name} hands {data['item_name']} to {ctx.target.display_name}."
        else:
            say = f"{ability}: {actor.display_name} {verb} {data['item_name']} in {place} on {ctx.target.display_name}."
    elif result == PLANT:
        data["held_by"] = ctx.target.entity_id
        condition_id = DISARMED
        say = f"{ability}: {actor.display_name} puts {data['item_name']} in {ctx.target.display_name}'s hands."
    elif result == FALL or not carry.free_hands(engine, actor):
        spot = _landing_spot(ctx, actor, ability, feet=int(eff.get("landing_range_ft") or ADJACENT_FT),
                             object_id=identity if eff.get("landing_range_ft") else "",
                             feature_id=ctx.source)
        if spot is None:
            # "cause the object to fall into an unoccupied space within your reach": no square was chosen, so the
            # printed result did not happen. Say so instead of quietly handing over nothing.
            ctx.rider(f"{ability}: {item.get('name') or 'The object'} stays with {victim.display_name}: "
                      f"\"cause the object to fall into an unoccupied space within your reach\" needs a square, "
                      f"and none was chosen.")
            return
        data["dropped_at"] = spot
        condition_id = carry.DROPPED
        say = (f"{ability}: {actor.display_name} takes {data['item_name']} from {victim.display_name} and lets it fall "
               f"in the square at {spot.get('x')},{spot.get('y')}.")
    else:
        hand = carry.free_hands(engine, actor)[0]
        data["held_by"] = actor.entity_id
        data["hand"] = hand
        condition_id = DISARMED
        say = f"{ability}: {actor.display_name} takes {data['item_name']} from {victim.display_name} into a free hand."
    if item.get("weapon_action") and not (data.get("held_by") == filed.entity_id
                                          and (data.get("hand") or data.get("object_location"))):
        data["disables_action"] = str(item["weapon_action"])
    if iid is not None and data.get("held_by") == filed.entity_id and not data.get("object_location"):
        original = carry.item_of(carry.carrying_of(engine, filed.entity_id), key=key)
        if original and original.get("worn"):
            # A returned garment is carried, not automatically put back on.
            data["object_location"] = f"hand:{data['hand']}" if data.get("hand") else "carried"
        else:
            # Home at its compiled location; no override is needed.
            _remove(engine, filed, iid, ctx.source, actor.entity_id)
            note(engine, ctx.source, actor,
                 f"{ability}: {actor.display_name} puts {data['item_name']} into {filed.display_name}'s hands.", (victim.entity_id,))
            carry.refresh(engine, filed, ctx.source)
            carry.refresh(engine, actor, ctx.source)
            return
    if item.get("weapon_action") and data.get("held_by") == filed.entity_id and data.get("object_location"):
        from .carry import set_weapon_readiness
        # Owned weapons use the public equipment model, not the lost-weapon
        # ledger. The shared model reserves all of its resting grips (two for
        # Paired weapons); ordinary objects and weapons held by someone else
        # still use the transfer hand record.
        hand = data.pop("hand", None)
        held = bool(hand)
        set_weapon_readiness(engine, filed, str(item["weapon_action"]), held,
                             source=ctx.source, source_actor_id=actor.entity_id, hand=hand)
    _rehome(engine, filed, iid, data, source=ctx.source, actor_id=actor.entity_id, condition_id=condition_id)
    note(engine, ctx.source, actor, say, (victim.entity_id, ctx.target.entity_id))
    for who in {actor.entity_id, victim.entity_id, ctx.target.entity_id}:
        who_creature = engine.state.actors.get(who)
        if who_creature is not None:
            carry.refresh(engine, who_creature, ctx.source)
    if victim is not actor:
        from .typed_reactions import on_event

        on_event(engine, {"kind": "stole", "actor": actor, "subject": victim, "source_id": ctx.source})


def _carried_location(ctx: Any, target: Any, item: dict[str, Any], *, requested: str | None = None) -> str | None:
    """Choose a free hand or an accessible carried location; no activation is implied."""
    from . import carry
    hands = carry.free_hands(ctx.engine, target)
    # Owned readiness uses the same resting-hand requirement as Draw. A
    # Two-Handed weapon rests in one hand, while a Paired weapon needs two.
    # Each offered part anchors the first grip; occupancy reserves the rest.
    required = carry.holding_hands(ctx.engine, str(item.get("weapon_action") or ""))
    if len(hands) < required:
        hands = ()
    options = ["carried", *[f"hand:{part}" for part in hands]]
    if requested is not None:
        # A parent choice may already have selected both object and location.
        # Validate against the same live hands; never ask twice or fall back
        # to a different location when the selected one is no longer legal.
        return requested if requested in options else None
    labels = {"carried": f"An accessible pocket, pouch, sleeve or other carried location on {target.display_name}"}
    hand_label = (f"An empty hand of {target.display_name}" if required == 1 else
                  f"{required} empty hands of {target.display_name}")
    labels.update({f"hand:{part}": hand_label for part in hands})
    chosen = needle.ask(ctx.engine, ctx.intent,
        needle.checkpoint_id(ctx.engine, "STEAL_LOCATION", target.entity_id, item.get("object")),
        ctx.actor, CHOICE + "steal_location", options, labels=labels,
        minimum=1, maximum=1, allow_decline=False,
        name=ctx.action.display_name, target_id=target.entity_id,
        prompt=f"{ctx.action.display_name}: choose another accessible location for {item.get('name') or 'this object'} "
               f"on {target.display_name}. It remains carried by that creature. No extra cost; "
               "placing it does not activate or use it.")
    return chosen[0] if chosen and chosen[0] in options else None


def stolen_object_hands(engine: Any, actor: Any) -> dict[str, str] | None:
    """"take the object into a free hand": an ordinary object this creature is holding occupies that hand.

    The record of a stolen object lives on the creature whose bundle lists it (that is what combat/carry.py
    reweighs from), naming the hand the object went into, so every creature's records are read for the ones naming
    this one. There is only ever one record per object, so a hand is claimed by an object its holder really has.
    Only those records are answered, so no other character and no other source of gear is affected. A recorded
    hand that is no longer one of the creature's hands (a feature changed them) is not claimed, which leaves the
    object hand-less rather than blocking a hand it no longer has.
    """
    from . import carry

    from . import carry

    from .item_uses import is_destroyed
    hands = carry.hand_parts(engine, actor)
    out: dict[str, str] = {}
    for other in sorted(engine.state.actors.values(), key=lambda row: row.entity_id):
        for row in other.conditions.values():
            data = row.data or {}
            part, key = str(data.get("hand") or ""), str(data.get("item_key") or "")
            if is_destroyed(other, key=key, weapon=str(data.get("disables_action") or "")):
                continue
            if data.get("held_by") == actor.entity_id and part in hands and part not in out:
                item = carry.item_of(carry.carrying_of(engine, other.entity_id), key=key)
                # An owned relocated shield has one shield occupant, allocated
                # by hand_occupancy from this same authoritative location.
                if other.entity_id == actor.entity_id and (item or {}).get("shield") \
                        and carry.owned_item_location(actor, key) is not None:
                    continue
                out[part] = f"object:{key}"
    return out or None


def _landing_spot(ctx: Any, actor: Any, ability: str = "Steal", *, feet: int = ADJACENT_FT,
                  object_id: str = "", feature_id: str = "") -> dict[str, Any] | None:
    """"cause the object to fall into an unoccupied space within your reach" / "one legal unoccupied space".

    Explicit object-radius landings use object_placement with a one-cell object
    footprint. Legacy reach menus retain their original Needle geometry and cap.
    Declining leaves the object where it was.
    """
    engine = ctx.engine
    if object_id:
        from .object_placement import destinations
        cells = {cell: engine.grid.distance_ft(actor.position, cell)
                 for cell in destinations(engine, actor, feet)}
    else:
        cells = {cell: cost for cell, cost in needle.free_cells(engine, actor, feet).items()
                 if cell != actor.position}
    if not cells:
        return None
    ordered = sorted(cells, key=lambda cell: (cells[cell], cell.y, cell.x))
    if not object_id:
        ordered = ordered[:16]
    options = [needle.cell_id(cell) for cell in ordered]
    labels = {needle.cell_id(cell): f"Let it fall at {cell.x},{cell.y} ({cells[cell]} feet away)" for cell in ordered}
    chosen = needle.ask(engine, ctx.intent or getattr(engine, "_active_intent", None),
                        needle.checkpoint_id(engine, "STEAL_SPOT", actor.entity_id, *([object_id] if object_id else [])), actor,
                        CHOICE + "steal_spot", options, labels=labels, minimum=1, maximum=1, allow_decline=True,
                        default="decline", name=f"{ability}: where it falls",
                        feature_id=feature_id,
                        target_id=actor.entity_id, automatic=_answering_for_itself(engine, actor),
                        prompt=f"{ability}: the object must end up in an unoccupied square within {feet} feet of you. "
                               f"Choose which square it falls into.")
    return needle.position_of(chosen[0]).model_dump(mode="json") if chosen else None


def _transfer_record(engine: Any, identity: str, key: str, victim: Any) -> tuple[Any, str | None]:
    """The one record already following THIS object, and the creature it is filed on: (creature, instance id).

    An object is recorded on the creature whose bundle lists it, so a handover MOVES that record's "held_by"
    rather than filing a second one: one object, one record, however many hands it has passed through. The
    record that moves is the one that names this object (``object_id``, or the identity the creature it is filed
    on gives a record written before that field existed). Another object of the same kind is a different record
    and is never touched -- two identical packs in one fight are two objects, and a thief's own pack must not
    take the record of the pack they took. (victim, None) means this object has no record yet, and one is filed
    on the creature it came off, which is the bundle that lists it.
    """
    from . import carry

    rows = [(creature, iid, row.data or {}) for creature in sorted(engine.state.actors.values(),
                                                                   key=lambda row: row.entity_id)
            for iid, row in creature.conditions.items()
            if str((row.data or {}).get("item_key") or "") == key
            and ((row.data or {}).get("held_by") or (row.data or {}).get("dropped_at"))
            and _record_identity(creature, row.data or {}) == identity]
    if not rows:
        return victim, None
    for creature, iid, _data in rows:
        if carry.item_of(carry.carrying_of(engine, creature.entity_id), key=key) is not None:
            return creature, iid
    return rows[0][0], rows[0][1]


def _rehome(engine: Any, owner: Any, iid: str | None, data: dict[str, Any], *, source: str, actor_id: str,
            condition_id: str = DISARMED) -> None:
    """Record an item's new holder or square as its own removal and its own application, so a saved fight replays it."""
    from .item_charges import retire
    retire(engine, _record_identity(owner, data), source, shared_only=True)
    if iid is not None and iid in owner.conditions:
        old = owner.conditions.pop(iid)
        engine._append_event("CONDITION_REMOVED", source, actor_id=actor_id, target_ids=(owner.entity_id,),
                             payload={"condition_id": old.condition_id, "instance_id": iid})
    engine._apply_condition(owner, condition_id, source, actor_id, expires_on="UNTIL_REMOVED", data=data)
