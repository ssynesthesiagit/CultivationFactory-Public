"""Shared object possession and transfer ledger: which objects a creature has, which it holds in a hand, and the one
transfer record per object that moves it into a hand, onto the ground or onto another creature.

Public helpers used by other plug-ins: ``object_id``, ``possessions``, ``held_possessions``, ``can_drop_held_object``,
``drop_held_object``, ``difficult_to_remove``, ``relocate_possession``; the ``transfer_object`` effect; the
``hand_occupants`` provider ``stolen_object_hands``; and ``scoundrel_options``, the option spec for the
"choice:scoundrel.*" menus this ledger asks (location and landing square). The old Scoundrel talent add-on is kept
read-only in reference/addons/combat/ext/scoundrel_riders.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

from . import effect, hook
from . import needle

EQUIPMENT_ID = "TAL_SCOUNDREL_STEAL_EQUIPMENT"
STEAL_ID = "TAL_SCOUNDREL_STEAL"  # the ability whose own check this menu rides; Cleaned Out / Switcheroo name it
CHOICE = "choice:scoundrel."
ADJACENT_FT = 5
TAKE, FALL, PLANT = "take", "fall", "plant"
REPOSITION = "reposition"  # the printed "take into a free hand" / "fall into an unoccupied space" / "plant"
DISARMED = "condition:typed.disarmed"


def _answering_for_itself(engine: Any, creature: Any) -> bool:
    """Whether nobody is answering for this creature, so its own controller picks (checklist 9: an AI actor decides)."""
    return (getattr(engine, "typed_control_modes", None) or {}).get(creature.entity_id) == "LOCAL_AUTO"


def _remove(engine: Any, creature: Any, iid: str, source: str, actor_id: str) -> None:
    """Take off exactly one condition instance, keeping its replay identity in the log (combat/ext/condition_events)."""
    from .condition_events import drop_condition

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
    from .item_lifecycle import identity
    return identity(owner_id, key)


def _record_identity(filed: Any, data: dict[str, Any]) -> str:
    """The identity a transfer record already names, or the one the creature it is filed on gives it."""
    return str(data.get("object_id") or "") or object_id(filed.entity_id, str(data.get("item_key") or ""))


def _handover_records(engine: Any, holder_id: str) -> list[tuple[Any, dict[str, Any]]]:
    """Every transfer record in the fight that says this creature has the object, as (creature filed on, record data).

    A record says who has the object; it stays filed on the creature whose bundle lists that object, which is what
    combat/carry.py reweighs from. Reading every creature's records is how a received object is found at all.
    """
    from .item_lifecycle import is_destroyed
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
    from .. import carry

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
    from . import hand_occupancy

    occupied = hand_occupancy.occupancy(engine, creature)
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
    return current is not None and not any(current.get(flag) for flag in
            ('artifact', 'soul_bound', 'fused', 'protected', 'sealed'))


def drop_held_object(engine: Any, holder: Any, item: dict[str, Any], *, source: str, by: Any) -> bool:
    """Drop one exact held identity at the holder's feet, including borrowed gear.

    Public forced-drop adapter for commands. Protection and real hand occupancy
    are rechecked; the ordinary transfer ledger owns identity and encumbrance.
    """
    from .. import carry
    from . import note

    identity = str(item.get("object") or "")
    current = next((row for row in held_possessions(engine, holder)
                    if row.get("object") == identity), None)
    if current is None or not can_drop_held_object(engine, holder, current):
        return False
    if not carry.operation_allowed(engine,by,holder,current,'drop',source):return False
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


@effect("transfer_object")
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
    from .. import carry
    from . import hand_occupancy
    from . import note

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
    if not carry.operation_allowed(engine,actor,victim,item,'transfer',ctx.source):return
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
        required = hand_occupancy.holding_hands(engine, str(item.get("weapon_action") or ""))
        place = ("an accessible carried location" if location == "carried" else
                 "an empty hand" if required == 1 else f"{required} empty hands")
        say = f"{ability}: {actor.display_name} {verb} {data['item_name']} in {place} on {ctx.target.display_name}."
    elif result == PLANT:
        data["held_by"] = ctx.target.entity_id
        condition_id = DISARMED
        say = (f"{ability}: {actor.display_name} plants {data['item_name']} in {ctx.target.display_name}'s hands "
               f"(\"plant one Tiny object in an accessible location on the target\").")
    elif result == FALL or not hand_occupancy.free_hands(engine, actor):
        spot = _landing_spot(ctx, actor, ability, feet=int(eff.get("landing_range_ft") or ADJACENT_FT),
                             object_id=identity if eff.get("landing_range_ft") else "")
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
        hand = hand_occupancy.free_hands(engine, actor)[0]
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
        from .equipment_hands import set_weapon_readiness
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


def _carried_location(ctx: Any, target: Any, item: dict[str, Any], *, requested: str | None = None) -> str | None:
    """Choose a free hand or an accessible carried location; no activation is implied."""
    from . import hand_occupancy
    hands = hand_occupancy.free_hands(ctx.engine, target)
    # Owned readiness uses the same resting-hand requirement as Draw. A
    # Two-Handed weapon rests in one hand, while a Paired weapon needs two.
    # Each offered part anchors the first grip; occupancy reserves the rest.
    required = hand_occupancy.holding_hands(ctx.engine, str(item.get("weapon_action") or ""))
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


@hook("hand_occupants")
def stolen_object_hands(engine: Any, actor: Any) -> dict[str, str] | None:
    """"take the object into a free hand": an ordinary object this creature is holding occupies that hand.

    The record of a stolen object lives on the creature whose bundle lists it (that is what combat/carry.py
    reweighs from), naming the hand the object went into, so every creature's records are read for the ones naming
    this one. There is only ever one record per object, so a hand is claimed by an object its holder really has.
    Only those records are answered, so no other character and no other source of gear is affected. A recorded
    hand that is no longer one of the creature's hands (a feature changed them) is not claimed, which leaves the
    object hand-less rather than blocking a hand it no longer has.
    """
    from . import hand_occupancy

    from .. import carry

    from .item_lifecycle import is_destroyed
    hands = hand_occupancy.hand_parts(engine, actor)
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
                  object_id: str = "") -> dict[str, Any] | None:
    """"cause the object to fall into an unoccupied space within your reach" / "one legal unoccupied space".

    Explicit object-radius landings use object_placement with a one-cell object
    footprint. Legacy reach menus retain their original Needle geometry and cap.
    Declining leaves the object where it was.
    """
    engine = ctx.engine
    if object_id:
        from ..object_placement import destinations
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
                        feature_id=EQUIPMENT_ID if ability == "Steal Equipment" else STEAL_ID,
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
    from .. import carry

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
    if iid is not None and iid in owner.conditions:
        old = owner.conditions.pop(iid)
        engine._append_event("CONDITION_REMOVED", source, actor_id=actor_id, target_ids=(owner.entity_id,),
                             payload={"condition_id": old.condition_id, "instance_id": iid})
    engine._apply_condition(owner, condition_id, source, actor_id, expires_on="UNTIL_REMOVED", data=data)


@hook("choice_options")
def scoundrel_options(engine: Any, intent: Any, checkpoint: str, reactor_id: str, choice_id: str,
                      context: dict[str, Any]) -> dict[str, Any] | None:
    """Every Scoundrel choice (id "choice:scoundrel.*"), through the shared Needle transport's own spec.

    Without it the table would present these menus as an ordinary Use/Pass window with no options, no labels and
    no bounds, which is what made them unanswerable. Default-inert for any other choice id.
    """
    return needle.option_spec(choice_id, context, CHOICE)


def relocate_possession(ctx, holder, item, path):
    """Public source-authorized physical relocation of one real carried identity.

    Soul-contract foreclosure and other item movers supply an adjacent-space
    route. The helper rechecks exact live possession and native full-volume
    geometry, moves the existing transfer record, and updates encumbrance.
    It grants no authority or reach itself, consumes no action, creates no item,
    and does nothing without an explicit caller. Source providers own artifact,
    authority, seal, distance and consent requirements before calling.
    """
    from .. import carry
    from ..gate2_runtime_models import Position
    engine=ctx.engine
    identity=str(item.get('object') or '')
    current=next((i for i in possessions(engine,holder) if i.get('object')==identity),None)
    if current is None or not path or path[0]!=holder.position:return False
    if not carry.operation_allowed(engine,ctx.actor,holder,current,'move',ctx.source):return False
    if any(not isinstance(p,Position) for p in path):raise ValueError('Item movement requires native positions.')
    occupied={cell for a in engine.state.actors.values() if a.active and a.entity_id!=holder.entity_id for cell in engine._actor_volume(a)}
    if any(not engine.grid.volume_step_legal(a,b,occupied_cells=occupied) for a,b in zip(path,path[1:])):
        return False
    if not engine.grid.volume_legal(path[-1],occupied_cells=occupied):return False
    key=str(current['key']);filed,iid=_transfer_record(engine,identity,key,holder)
    data={'item_key':key,'item_name':current.get('name') or 'Pledged item','owner':filed.entity_id,
          'object_id':identity,'dropped_at':path[-1].model_dump(mode='json')}
    if current.get('weapon_action'):data['disables_action']=current['weapon_action']
    _rehome(engine,filed,iid,data,source=ctx.source,actor_id=ctx.actor.entity_id,condition_id=carry.DROPPED)
    for actor in engine.state.actors.values():carry.refresh(engine,actor,ctx.source)
    # GM_RIDER (non-mutating, reducer-handled) keeps the saved journal reloadable; the kind travels in the payload.
    engine._append_event('GM_RIDER',ctx.source,actor_id=ctx.actor.entity_id,target_ids=(holder.entity_id,),
        payload={'plugin_event':'POSSESSION_RELOCATED','object_id':identity,'path':[p.model_dump(mode='json') for p in path],'item_name':data['item_name']})
    return True
