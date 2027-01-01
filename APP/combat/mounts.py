"""Mounted combat: a mount is a larger token; its rider's token shares the space and sits on
top ... mounting and dismounting, controlled vs independent mounts, the rider moves with the mount, falling off when the mount
is knocked prone.

Rules and where each comes from
  * The Rider Package's steed is a Large beast the rider starts the fight on (owner: Rider Package / Skillful Riding, "while you
    ride a willing mount"; combat/rules/summons.json ``rider`` source). A Large creature is 2x2 squares (5.5e size table); the rider
    (1x1) shares its space: the two conditions below bind the pair, and the ``shared_occupancy`` hook is what tells the engine's
    collision and invariant checks that the pair may overlap (core: the rider's cells must lie inside the mount's).
  * Mounting and dismounting (5.5e core rules, Mounted Combat): "During your move, you can mount a creature that is
    within 5 feet of you or dismount. Doing so costs an amount of movement equal to half your Speed." (rounded down). The
    creature must be at least one size larger (a Large creature carries a Medium rider), so a rider who grows as big as the
    mount steps down. Cavalry Adept ("mount or dismount
    without spending movement", owner) is a Cultivation Insight the typed authority does not carry, so it is not automated.
  * Controlled and independent mounts (5.5e): a trained mount ridden under its rider's control keeps its own turn to the rider's
    (its initiative matches, it moves as directed, and only Dash, Disengage and Dodge are open to it); an untrained one is an
    independent mount that keeps its own initiative and acts as it likes. Mount Training (owner, Tamer) makes a Tame
    Creature a trained mount; the Rider Package's steed is trained (a reading: "willing mount").
  * The rider moves with the mount (owner's design; 5.5e): a controlled mount goes where its rider directs, so the rider's own
    move carries the mount the same way and the rider's Speed while mounted is the mount's; an independent mount's move carries
    its rider.
  * Falling off (5.5e): "If an effect moves your mount against its will while you're on it, you must succeed on a DC 10 Dexterity
    saving throw or fall off the mount, landing Prone in an unoccupied space within 5 feet of it. If you're knocked Prone while
    mounted, you must make the same save." A rider that is itself pushed, pulled or teleported off the mount's space is no
    longer mounted.
  * The mount's own actions (5.5e): under its rider's control it Dash, Disengages or Dodges once per turn, offered as
    Your mount: Dash / Your mount: Disengage / Your mount: Dodge; the rider's own Dash and Disengage stand down while so mounted.

What stays a reading (the sources are silent): the mounts a rider may pick are the four Large beasts in summons.json; an opportunity
attack aimed at a mounted pair is made against the rider only (5.5e lets the attacker choose either); a mount's route over
difficult terrain costs its rider's own path cost.
"""

from __future__ import annotations


from dataclasses import replace
from typing import Any, Sequence

from . import creature_attachment
from .zones import notice, note
from .speed_contributions import effective_speed
from .gate2_runtime_models import CandidateKind

MOUNTED = "condition:typed.mounted"  # on the rider; source_actor_id is the mount
CARRYING = "condition:typed.carrying"  # on the mount; source_actor_id is the rider
PRONE = "condition:typed.prone"
SRC = "system:combat.mounts"
BLOCK = "mounts"
DC_TO_STAY = 10  # 5.5e: DC 10 Dexterity saving throw to stay in the saddle



# ------------------------------------------------------------------------------------------------ who is riding whom
def _condition(actor: Any, condition_id: str) -> Any | None:
    for row in actor.conditions.values():
        if row.condition_id == condition_id:
            return row
    return None


def mount_of(engine: Any, rider: Any) -> Any | None:
    """The mount this creature is riding, when both halves of the bond are in place and the mount is on the map."""
    held = _condition(rider, MOUNTED)
    if held is None:
        return None
    mount = engine.state.actors.get(held.source_actor_id)
    if mount is None or not mount.active or not rider.active:
        return None
    back = _condition(mount, CARRYING)
    return mount if back is not None and back.source_actor_id == rider.entity_id else None


def rider_of(engine: Any, mount: Any) -> Any | None:
    held = _condition(mount, CARRYING)
    if held is None:
        return None
    rider = engine.state.actors.get(held.source_actor_id)
    if rider is None or not rider.active or not mount.active:
        return None
    back = _condition(rider, MOUNTED)
    return rider if back is not None and back.source_actor_id == mount.entity_id else None


def _mount_movement_spent(rider: Any, mount: Any) -> int:
    """Movement already spent with this controlled mount during the rider's current turn."""
    return max(0, int(rider.turn_flags.get(f"mount_movement_spent_ft:{mount.entity_id}") or 0))


def _spend_mount_movement(rider: Any, mount: Any, distance_ft: int) -> None:
    if distance_ft > 0:
        key = f"mount_movement_spent_ft:{mount.entity_id}"
        rider.turn_flags[key] = _mount_movement_spent(rider, mount) + int(distance_ft)


def mounted_allowance(engine: Any, actor: Any, speed: int) -> int | None:
    """The controlled mount supplies the pool even during base-engine genesis."""
    mount = mount_of(engine, actor)
    if mount is None or not controlled(mount) or speed <= 0:
        return None
    # Use Gate4's complete effective Speed: mounted_speed replaces the rider's
    # base Speed, then all rider bonuses and reductions are composed around it.
    # Rebuilding that value from base speeds drops those contributions.
    feet = max(0, int(effective_speed(engine, actor)))
    actor.turn_flags[f"mount_movement_speed_ft:{mount.entity_id}"] = feet
    return feet


def mounted_speed_changed(ctx: Any) -> None:
    """Apply a rider's own technique's Speed change to the unspent mounted pool.

    Speed changes replace part of the initial allowance; they are not extra
    movement grants in the ledger. Keep movement already spent and Dash grants.
    Immobilization/restoration remains owned by movement_budget.
    """
    engine, actor = ctx.engine, ctx.actor
    mount = mount_of(engine, actor)
    if mount is None or not controlled(mount) or engine.state.current_actor_id != actor.entity_id:
        return
    key = f"mount_movement_speed_ft:{mount.entity_id}"
    speed = max(0, int(effective_speed(engine, actor)))
    previous = int(actor.turn_flags.get(key, speed))
    if speed <= 0 or previous <= 0 or speed == previous:
        return
    actor.turn_flags[key] = speed
    _grant(engine, actor, speed - previous, ctx.source, replacement=True)


def mounted_remaining(engine: Any, actor: Any) -> int | None:
    """Bound steering by this mount's spent ledger plus explicit extra grants.

    Restoration and replacing the pool on remount are not extra allowances.
    Dash and printed movement grants remain legal. Independent granted paths
    validate their own pool outside this ordinary-movement query.
    """
    mount = mount_of(engine, actor)
    if mount is None or not controlled(mount):
        return None
    mounted_speed_ft = max(0, int(effective_speed(engine, actor)))
    extra = 0
    for event in reversed(engine.events):
        if event.event_type == 'TURN_STARTED' and event.actor_id == actor.entity_id:
            break
        if event.actor_id != actor.entity_id:
            continue
        if event.event_type == 'MOVEMENT_GRANTED' and not event.payload.get('allowance_replaced'):
            extra += max(0, int(event.payload.get('distance_ft') or 0))
        elif event.event_type == 'INTENT_ACCEPTED':
            action = engine.action_catalog.get(event.source_definition_id)
            if action is not None and action.resolution_kind == 'DASH':
                extra += mounted_speed_ft
    return max(0, mounted_speed_ft + extra - _mount_movement_spent(actor, mount))


def controlled(mount: Any) -> bool:
    """5.5e: a trained mount is a Controlled Mount, any other an Independent one."""
    return bool((mount.summon or {}).get("trained"))


def _cells(engine: Any, actor: Any) -> set[tuple[int, int]]:
    """Its own squares: a rider's are the ones it sits on, inside the mount's (the space it fights from is the whole mount's: Gate2Engine._space)."""
    return set(engine._footprint(actor).occupied_cells(actor.position))


def _say(engine: Any, actor: Any, text: str) -> None:
    note(engine, SRC, actor, text)


def _walk_speed(engine: Any, actor: Any) -> int:
    """The creature's own base Speed: no Speed hooks (this mount's delta, Swift Movement, every other bonus).

    Gate2Engine._effective_speed is the composed Speed, which already includes the mounted delta; reading it here
    would count that delta twice (the rider's walk would fall to the mount's Speed). The base reading is the walk.
    """
    from .gate2_engine import Gate2Engine

    return int(Gate2Engine.base_speed(engine, actor))


def _cost(engine: Any, rider: Any) -> int:
    return _walk_speed(engine, rider) // 2  # 5.5e: half your Speed, rounded down


def turn_passes(engine: Any, mount: Any) -> bool:
    """A Controlled Mount takes no turn of its own while it carries its rider (the rider directs it: combat/summons.py)."""
    return rider_of(engine, mount) is not None and controlled(mount)


# ------------------------------------------------------------------------------------------------ shared space
def shared_space(engine: Any, left: Any, right: Any) -> dict[str, str] | None:
    from .typed_executor import absent

    for rider, mount in ((left, right), (right, left)):
        if mount_of(engine, rider) is mount and rider_of(engine, mount) is rider:
            return {"rider_id": rider.entity_id, "mount_id": mount.entity_id}
    if absent(left) or absent(right):  # one shut away only seems to stand in that square
        small, large = sorted((left, right), key=lambda one: len(engine._actor_cells(one)))
        return {"rider_id": small.entity_id, "mount_id": large.entity_id}
    return creature_attachment.shared(engine, left, right)


# ------------------------------------------------------------------------------------------------ binding
def bind(engine: Any, rider: Any, mount: Any, *, why: str = "", rule: dict[str, Any] | None = None) -> None:
    engine._apply_condition(rider, MOUNTED, SRC, mount.entity_id, expires_on="UNTIL_REMOVED",
                            data={"mount": mount.entity_id, "label": f"Mounted on {mount.display_name}", **({"rule": rule} if rule else {})})
    engine._apply_condition(mount, CARRYING, SRC, rider.entity_id, expires_on="UNTIL_REMOVED",
                            data={"rider": rider.entity_id, "label": f"Carrying {rider.display_name}"})
    _say(engine, rider, why or f"{rider.display_name} rides {mount.display_name}.")


def start_bond(rider: Any, mount: Any) -> None:
    """The rider starts the fight in the saddle. Written straight into the two creatures before the match exists
    (combat/summons.py add_to_match): the fight is created by the base engine, whose events run no plug-in, and the saved
    starting state carries the bond, so a saved fight and its replay start the same way."""
    from .gate2_runtime_models import ConditionInstance

    for target, condition_id, source, data in (
            (rider, MOUNTED, mount, {"mount": mount.entity_id, "label": f"Mounted on {mount.display_name}"}),
            (mount, CARRYING, rider, {"rider": rider.entity_id, "label": f"Carrying {rider.display_name}"})):
        instance_id = f"condition-instance:{condition_id}:{target.entity_id}:0"
        target.conditions[instance_id] = ConditionInstance(
            instance_id=instance_id, condition_id=condition_id, source_definition_id=SRC, source_actor_id=source.entity_id,
            target_id=target.entity_id, applied_sequence=0, expires_on="UNTIL_REMOVED", data=data)


def unbind(engine: Any, rider: Any, mount: Any) -> None:
    engine._remove_condition(rider, MOUNTED, SRC)
    engine._remove_condition(mount, CARRYING, SRC)


def _landing(engine: Any, rider: Any, mount: Any, *, fear_legal: bool = False) -> Any | None:
    """The nearest free square within 5 feet of the mount (5.5e), preferring where the rider already is."""
    from .gate2_runtime_models import Position

    around = _cells(engine, mount)
    taken = engine._occupied_cells_except(rider.entity_id) | around
    reach = {(x + dx, y + dy) for x, y in around for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    free = [cell for cell in reach if engine.grid.in_bounds(cell) and cell not in engine.grid.blocked and cell not in taken]
    if not free:
        return None
    here = rider.position
    free.sort(key=lambda cell: (engine.grid.distance_ft(cell, here), cell[1], cell[0]))
    if fear_legal:
        from .gate2_runtime_models import Position
        free = [cell for cell in free if _fear_legal(engine, rider, Position(x=cell[0], y=cell[1]))]
    if not free:
        return None
    best = free[0]
    return Position(x=best[0], y=best[1])


def _fear_legal(engine: Any, actor: Any, destination: Any) -> bool:
    from .voluntary_movement import path_allowed
    return path_allowed(engine, actor, [actor.position, destination])


def _saddle_destination(engine: Any, rider: Any, mount: Any) -> Any | None:
    """Select the nearest footprint cell allowed by visible Frightened sources."""
    from .gate2_runtime_models import Position
    inside = sorted(_cells(engine, mount), key=lambda cell: (engine.grid.distance_ft(cell, rider.position), cell[1], cell[0]))
    return next((Position(x=x, y=y) for x, y in inside
                 if _fear_legal(engine, rider, Position(x=x, y=y))), None)


def dismount(engine: Any, rider: Any, mount: Any, *, fall: bool = False, why: str = "") -> None:
    """The rider leaves the saddle: a fall lands it Prone in the nearest free square within 5 feet of the mount."""
    if fall:
        # The rider's cells only stop counting as shared once the bond is gone, so find the square first.
        spot = _landing(engine, rider, mount)
    else:
        spot = None
    unbind(engine, rider, mount)
    if fall:
        if spot is None:  # nowhere to land: it stays where it is, still in the mount's space; nothing legal to do but keep the bond
            bind(engine, rider, mount, why=f"{rider.display_name} has no room to fall clear and stays in the saddle.")
            return
        _move(engine, rider, spot, why=SRC, extra={"thrown_from": mount.entity_id})
        engine._apply_condition(rider, PRONE, SRC, mount.entity_id, expires_on="STAND_UP")
    _say(engine, rider, why or f"{rider.display_name} dismounts from {mount.display_name}.")


def outgrown(engine: Any, rider: Any, width: int) -> None:
    """A mount is at least one size larger than its rider (5.5e): whoever grows as big as theirs steps down beside it first."""
    mount = mount_of(engine, rider)
    if mount is None or width < engine._footprint(mount).width_cells:
        return
    spot = _landing(engine, rider, mount)
    if spot is not None:
        unbind(engine, rider, mount)
        _move(engine, rider, spot, why=SRC, extra={"dismounting": mount.entity_id}, forced=False)
        _say(engine, rider, f"{rider.display_name} grows too big for {mount.display_name} and steps down.")


def _move(engine: Any, actor: Any, destination: Any, *, why: str, extra: dict[str, Any] | None = None,
          forced: bool = True, path: Sequence[Any] | None = None) -> None:
    """Place a creature (evented: the replay reducer sets ``position`` from MOVEMENT_COMMITTED).

    Single-creature relocations -- mounting, dismounting, a fall and being carried --
    go through here. These calls reconcile the
    moved creature's areas. Without it an aura the rider or mount owns stayed on the square it was cast
    on when the pair moved as a unit; normal movement gets the same call from
    ``combat/typed_reactions.on_moved_geometry``. ``forced`` keeps the printed
    distinction: a pushed/placed creature enters zones but does not make a "moving more than 10 feet
    through" save, while movement the creature chose (mounting, dismounting, a step taken as
    a Reaction) is willing movement and both counts towards that threshold and asks the save.
    ``path`` records the whole route when the movement is more than one straight step,
    so the terrain's cumulative distance is read from the real walk. A carried creature's route is its
    mover's own shifted onto its side of the pair (``_carried_route``), and it inherits the mover's
    ``forced``: a mount walking where its rider directed it moved by choice, exactly as its rider did."""
    from . import zones

    start = _relocate(engine, actor, destination, why=why, extra=extra, forced=forced, path=path)
    zones.on_moved(engine, actor, start, destination, forced=forced)


def _relocate(engine: Any, actor: Any, destination: Any, *, why: str, extra: dict[str, Any] | None = None, forced: bool = True,
              path: Sequence[Any] | None = None) -> Any:
    """Record placement and return the old square; the caller must reconcile zone movement.

    Normally used by ``_move`` via ``_relocate``.
    """
    start = actor.position
    actor.position = destination
    route = list(path) if path else [start, destination]
    engine._append_event("MOVEMENT_COMMITTED", why, actor_id=actor.entity_id,
                         payload={"destination": destination.model_dump(mode="json"),
                                  "path": [point.model_dump(mode="json") for point in route],
                                  "cost_ft": 0, "forced": forced, **(extra or {})})
    return start


def _fits(engine: Any, mount: Any, anchor: Any) -> bool:
    return engine.grid.placement_legal(anchor, footprint=engine._footprint(mount), occupied_cells=engine._occupied_cells_except(mount.entity_id))


def _shifted(anchor: Any, dx: int, dy: int, dz: int = 0) -> Any | None:
    """The place ``dx, dy, dz`` from ``anchor`` as a Position (None when it falls off the map's corner: Position is never negative)."""
    from .gate2_runtime_models import Position

    x, y, z = anchor.x + dx, anchor.y + dy, anchor.z + dz
    return Position(x=x, y=y, z=z) if min(x, y, z) >= 0 else None


def _delta(payload: dict[str, Any], mover: Any) -> tuple[int, int, int]:
    from .gate2_runtime_models import Position

    path = [Position(**row) for row in payload.get("path") or [] if isinstance(row, dict)]
    start = path[0] if path else mover.position
    return mover.position.x - start.x, mover.position.y - start.y, mover.position.z - start.z


def _carried_route(payload: dict[str, Any], carried_start: Any) -> list[Any] | None:
    """The squares the carried creature actually walked: the mover's own recorded route, each square
    shifted onto the carried creature's side of the pair, so a per-step rule (terrain the pair walks
    through) reads the real walk instead of one hop from where it started to where it stopped. The
    carried creature has not moved yet, so its current square is where its own route begins. None when
    the mover recorded no route, which leaves ``_move`` its straight start-to-end pair."""
    from .gate2_runtime_models import Position

    points = [Position(**row) for row in payload.get("path") or [] if isinstance(row, dict)
              and "x" in row and "y" in row]
    if len(points) < 2:
        return None
    start = points[0]
    offset = (carried_start.x - start.x, carried_start.y - start.y, carried_start.z - start.z)
    route = [place for point in points if (place := _shifted(point, *offset)) is not None]
    return route if len(route) >= 2 else None


# ------------------------------------------------------------------------------------------------ the fall save
def _fall_save(engine: Any, rider: Any, reason: str) -> bool:
    """5.5e: a DC 10 Dexterity saving throw to stay in the saddle. True when the rider fell."""
    roll = engine._roll_save(rider, "DEX", DC_TO_STAY, SRC)
    if roll is None:
        return False
    fell = roll.total < DC_TO_STAY
    _say(engine, rider, f"{rider.display_name} {'fails' if fell else 'makes'} the DC {DC_TO_STAY} Dexterity save to stay mounted ({reason}): "
                        f"{roll.total}.")
    return fell


# ------------------------------------------------------------------------------------------------ events
def on_event(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    creature_attachment.committed_position(engine, event_type, kwargs)
    if event_type == "MOVEMENT_COMMITTED":
        _on_moved(engine, kwargs)
    elif event_type in ("ENTITY_DEFEATED", "SUMMON_DISMISSED"):
        actor = engine.state.actors.get(kwargs.get("actor_id") or "")
        if actor is not None and not actor.active:
            _on_gone(engine, actor)


def on_prone_applied(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Handle root and companion Prone events; actors without a mount bond are inert."""
    if event_type != "CONDITION_APPLIED":
        return
    payload = kwargs.get("payload") or {}
    if payload.get("condition_id") != PRONE or payload.get("retained_instance_update"):
        return
    for target_id in kwargs.get("target_ids") or ():
        _on_prone(engine, engine.state.actors.get(target_id))


def _on_gone(engine: Any, actor: Any) -> None:
    """A rider that falls in battle or a mount that dies or leaves ends the bond; the survivor is on its feet where it stands."""
    for condition_id in (MOUNTED, CARRYING):
        held = _condition(actor, condition_id)
        if held is None:
            continue
        other = engine.state.actors.get(held.source_actor_id)
        engine._remove_condition(actor, condition_id, SRC)
        if other is not None:
            engine._remove_condition(other, CARRYING if condition_id == MOUNTED else MOUNTED, SRC)
            if other.active:
                _say(engine, other, f"{actor.display_name} is out of the fight: {other.display_name} is no longer mounted.")


def _on_prone(engine: Any, target: Any) -> None:
    """5.5e: a mount knocked Prone, or a rider knocked Prone while mounted, makes the save or falls."""
    if target is None:
        return
    rider = mount_of(engine, target) and target or rider_of(engine, target)
    if rider is None:
        return
    mount = mount_of(engine, rider)
    if mount is None:
        return
    if _fall_save(engine, rider, "knocked Prone"):
        if _cells(engine, rider) <= _cells(engine, mount):
            dismount(engine, rider, mount, fall=True, why=f"{rider.display_name} is thrown from {mount.display_name} and lands Prone.")
        else:  # already moving out of the saddle's square: it comes off where it is
            unbind(engine, rider, mount)
            _say(engine, rider, f"{rider.display_name} is thrown from {mount.display_name}.")


def _on_moved(engine: Any, kwargs: dict[str, Any]) -> None:
    payload = kwargs.get("payload") or {}
    if any(payload.get(key) for key in ("carried_by", "thrown_from", "overrun", "mounting", "dismounting")):
        return  # what this plug-in itself moved
    mover = engine.state.actors.get(kwargs.get("actor_id") or "")
    if mover is None or not mover.active:
        return
    mount = mount_of(engine, mover)
    if mount is not None and controlled(mount) and not (payload.get("forced") or payload.get("teleport")):
        _spend_mount_movement(mover, mount, int(payload.get("cost_ft") or 0))
    delta = _delta(payload, mover)
    forced = bool(payload.get("forced")) or bool(payload.get("teleport"))
    if mount is not None:  # the mover is a rider
        if not any(delta):
            return
        anchor = None if forced or not controlled(mount) else _shifted(mount.position, *delta)  # the mount goes where its rider directs
        if anchor is None or not _fits(engine, mount, anchor):
            # It was moved, walked off a mount it does not steer, or went where its mount cannot follow: off the mount's back it rides no more.
            if mover.position.z != mount.position.z or not _cells(engine, mover) <= _cells(engine, mount):
                unbind(engine, mover, mount)
                _say(engine, mover, f"{mover.display_name} leaves {mount.display_name}'s back.")
            return
        _move(engine, mount, anchor, why=SRC, extra={"carried_by": mover.entity_id}, forced=forced,
              path=_carried_route(payload, mount.position))
        return
    rider = rider_of(engine, mover)
    if rider is None or not any(delta):
        return
    if payload.get("forced") and not payload.get("teleport"):
        if _fall_save(engine, rider, f"{mover.display_name} was moved against its will"):
            _move_rider_off(engine, rider, mover)
            return
    place = _shifted(rider.position, *delta)
    if place is None:
        unbind(engine, rider, mover)
        return
    _move(engine, rider, place, why=SRC, extra={"carried_by": mover.entity_id}, forced=forced,
          path=_carried_route(payload, rider.position))


def _move_rider_off(engine: Any, rider: Any, mount: Any) -> None:
    dismount(engine, rider, mount, fall=True, why=f"{rider.display_name} is thrown from {mount.display_name} and lands Prone.")


# ------------------------------------------------------------------------------------------------ speed and the menu
def mounted_crawling_cost(engine: Any, actor: Any, mode: str) -> int | None:
    """A controlled Prone mount crawls: each foot costs one extra foot.

    Charge the rider's movement pool that carries this pair. Terrain remains
    additive, and standing/dismounting removes the surcharge on the next query.
    An independent mount pays through its own movement, not the rider's.
    """
    if mode != "walk":
        return None
    mount = mount_of(engine, actor)
    if mount is None or not controlled(mount) or _condition(mount, PRONE) is None:
        return None
    return engine.grid.square_size_ft


def mounted_base(engine: Any, actor: Any):
    """Supply the controlled mount's walking base; the shared composer owns rider adjustments."""
    mount = mount_of(engine, actor)
    if mount is None or not controlled(mount):
        return None
    return int(effective_speed(engine, mount)), SRC, f"Riding {mount.display_name}"


def mounted_speed(engine: Any, actor: Any) -> int | None:
    """A rider steering a controlled mount moves at the mount's Speed (5.5e).  What lowers the rider's own Speed (a slowing
    effect on the rider) still applies on top of the mount's, and a mount that cannot move (grappled) carries a rider that
    cannot either."""
    mount = mount_of(engine, actor)
    if mount is None or not controlled(mount):
        return None
    walk = _walk_speed(engine, actor)
    theirs = int(effective_speed(engine, mount))  # includes the mount's modifiers even during base-engine genesis
    from .speed_contributions import SpeedContribution

    delta = max(0, theirs + walk - actor.speed_ft) - walk if theirs > 0 else -walk
    return SpeedContribution([(SRC, f"Riding {mount.display_name}", delta)])


def _route_ok(engine: Any, rider: Any, mount: Any, path: Any) -> bool:
    """Every step of the rider's route must also be a legal step for the mount's whole footprint."""
    steps = list(path)
    if len(steps) < 2:
        return True
    occupied = engine._occupied_cells_except(mount.entity_id)
    footprint = engine._footprint(mount)
    dx, dy = mount.position.x - rider.position.x, mount.position.y - rider.position.y
    for a, b in zip(steps, steps[1:]):
        if (a.x, a.y) != (b.x, b.y) and not engine.grid.step_legal((a.x + dx, a.y + dy), (b.x + dx, b.y + dy), occupied_cells=occupied, footprint=footprint):
            return False
    return True


DASH_ID, DISENGAGE_ID = "system:combat.dash", "system:combat.disengage"


def offered(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:

    mount = mount_of(engine, actor)
    if candidate.kind == CandidateKind.MOVE:
        if mount is None:
            return None
        if not controlled(mount):
            return False  # an independent mount goes where it likes; the rider only comes along
        from .movement_speeds import speed
        mode = candidate.metadata.get("movement_mode")
        if mode in ("fly", "climb") and not speed(engine, mount, mode):
            return False  # the rider's own wings and hands do not lift its mount
        return _route_ok(engine, actor, mount, candidate.canonical_path)
    if candidate.source_definition_id in (DASH_ID, DISENGAGE_ID):
        return False if mount is not None and controlled(mount) else None  # the mount's own Dash / Disengage stand in (below)
    role = ((getattr(action, "parameters", None) or {}).get("mount_role")) if action is not None else None
    if not role:
        return None
    return _role_open(engine, actor, mount, candidate, role, action)


def _spent(actor: Any, flag: str) -> bool:
    return bool(actor.turn_flags.get(flag))


def _role_open(engine: Any, actor: Any, mount: Any, candidate: Any, role: str, action: Any) -> bool:
    target = engine.state.actors.get(candidate.target_ids[0]) if candidate.target_ids else None
    if role == "up":
        if mount is not None or target is None or target is actor or not target.active or rider_of(engine, target) is not None:
            return False
        if (target.summon or {}).get("owner") != actor.entity_id or not (target.summon or {}).get("mountable"):
            return False
        if len(_cells(engine, actor)) >= len(_cells(engine, target)):
            return False  # 5.5e: at least one size larger
        return _walk_speed(engine, actor) > 0 and actor.movement_remaining_ft >= _cost(engine, actor)
    if role == "down":
        return mount is not None and actor.movement_remaining_ft >= _cost(engine, actor)
    if mount is None or not controlled(mount):
        return False  # only a Controlled Mount takes the rider's directions
    if role in ("dash", "disengage", "dodge"):
        return not _spent(actor, "mount_action_used")
    return False


def offered_ai(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    return None


def fear_allows_saddle_choice(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """Willing saddle placement may not bring a frightened rider closer to a visible source."""
    effects = ((getattr(action, "parameters", {}) or {}).get("typed") or {}).get("effects") or []
    kinds = {str(row.get("type")) for row in effects if isinstance(row, dict)}
    definition_id = str(getattr(action, "source_definition_id", "")
                        or getattr(candidate, "source_definition_id", ""))
    if "mount_up" in kinds or definition_id.endswith(".mount.up"):
        mount = engine.state.actors.get(candidate.target_ids[0]) if candidate.target_ids else None
        if mount is None:
            return None
        destination = _saddle_destination(engine, actor, mount)
        if destination is None:
            return False
    elif "mount_down" in kinds or definition_id.endswith(".mount.down"):
        mount = mount_of(engine, actor)
        if mount is None:
            return None
        destination = _landing(engine, actor, mount, fear_legal=True)
        if destination is None:
            return False
    else:
        return None
    return _fear_legal(engine, actor, destination)


# ------------------------------------------------------------------------------------------------ the actions
_MOUNT_MOVES = {"dash": "takes the Dash action: you have that much more movement.",
                "disengage": "takes the Disengage action: its movement this turn provokes no Opportunity Attacks.",
                "dodge": "takes the Dodge action until the start of its next turn."}


def mount_description(row: dict[str, Any]) -> str | None:
    effects = ((row.get("parameters") or {}).get("typed") or {}).get("effects") or []
    kinds = {eff.get("type") for eff in effects}
    if "mount_up" in kinds:
        return "During your move, mount a willing creature within 5 feet that is at least one size larger than you. This costs half your Speed in movement, with no action or cultivation point cost. You move with your mount while riding it."
    if "mount_down" in kinds:
        return "During your move, dismount into an adjacent legal space. This costs half your Speed in movement, with no action or cultivation point cost. You no longer move with the mount."
    for effect in effects:
        if said := _MOUNT_MOVES.get(effect.get("type") == "mount_do" and effect.get("do")):
            return f"Once per turn your controlled mount {said} This costs no action of yours."
    return None


def mount_actions(info: dict[str, Any]) -> list[Any] | None:
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    short, actor_id, numbers = info["short"], info["actor_id"], info["numbers"]

    def make(key: str, name: str, role: str, effects: list[dict[str, Any]], *, kind: str = "SELF", reach: int | None = None,
             economy: Any = EconomyKind.NONE, **parameters: Any) -> ActionDefinition:
        return ActionDefinition(
            source_definition_id=f"action:typed.{short}.mount.{key}", display_name=name, owner_id=actor_id, economy=economy,
            resolution_kind="TYPED", target_kind=kind, range_ft=reach,
            parameters={"typed": {"effects": effects, "numbers": numbers, "duration": {"kind": "instant"},
                                  "source": f"mounts.{key}"},
                        "expected_damage": 0, "player_only": True, "mount_role": role, **parameters})

    return [make("up", "Mount", "up", [{"type": "mount_up"}], kind="ALLY_OR_SELF", reach=5),
            make("down", "Dismount", "down", [{"type": "mount_down"}], requires_condition=MOUNTED),
            *(make(key, name, role, [{"type": "mount_do", "do": what}], requires_condition=MOUNTED)
              for key, name, role, what in (("dash", "Your mount: Dash", "dash", "dash"),
                                           ("disengage", "Your mount: Disengage", "disengage", "disengage"),
                                           ("dodge", "Your mount: Dodge", "dodge", "dodge")))]


def compile_mount_block(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    if block != BLOCK:
        return None
    return [{**row, "block": BLOCK, "kind": spec.get("kind"), "pb": int(numbers.get("pb") or 2),
             **({'round_receipt': 1} if spec.get('round_receipt') else {})}]


def _target(ctx: Any) -> Any | None:
    return ctx.target or next(iter(ctx.targets or []), None)


def _grant(engine: Any, actor: Any, delta: int, source: str, *, replacement: bool = False) -> None:
    before = actor.movement_remaining_ft
    actor.movement_remaining_ft = max(0, before + delta)
    engine._append_event("MOVEMENT_GRANTED", source, actor_id=actor.entity_id, payload={"distance_ft": actor.movement_remaining_ft - before,
        **({'allowance_replaced': True} if replacement else {})})


def mount_up(ctx: Any, eff: dict[str, Any]) -> None:
    engine, rider, mount = ctx.engine, ctx.actor, _target(ctx)
    ridden = mount_of(engine, rider)
    if mount is None or mount is ridden or (ridden is not None and not eff.get("free")) or (
            mount.summon is not None and not mount.summon.get("mountable")):
        return
    if ridden is not None:  # from one saddle to the next
        unbind(engine, rider, ridden)
    cost = 0 if eff.get("free") else _cost(engine, rider)
    # The mount's space holds the rider's: it steps into the nearest square of the mount's footprint.
    spot = _saddle_destination(engine, rider, mount)
    if spot is None:
        notice(ctx, f"{rider.display_name} is too frightened to mount {mount.display_name}.")
        return
    rider.movement_remaining_ft = max(0, rider.movement_remaining_ft - cost)
    engine._append_event("MOVEMENT_GRANTED", ctx.source, actor_id=rider.entity_id, payload={"distance_ft": -cost})
    if spot != rider.position:
        # 5.5e "During your move, you can mount a creature that is within 5 feet of you": the rider chose this
        # step, so it is willing movement -- it counts towards a terrain's "more than 10 feet through" save.
        _move(engine, rider, spot, why=ctx.source, extra={"mounting": mount.entity_id}, forced=False)
    bind(engine, rider, mount, why=f"{rider.display_name} climbs onto {mount.display_name}." if eff.get("free") else
         f"{rider.display_name} mounts {mount.display_name} (half of its Speed: {cost} ft).")
    if controlled(mount):
        # A Controlled Mount moves as its rider directs, on its own Speed (5.5e).
        remaining = max(0, int(engine._effective_speed(mount)) - _mount_movement_spent(rider, mount))
        _grant(engine, rider, remaining - rider.movement_remaining_ft, ctx.source, replacement=True)


def mount_down(ctx: Any, eff: dict[str, Any]) -> None:
    engine, rider = ctx.engine, ctx.target if eff.get("applies_to") == "target" else ctx.actor
    mount = mount_of(engine, rider)
    if mount is None:
        return
    if rider is not ctx.actor:
        dismount(engine, rider, mount, fall=True)
        return
    cost = _cost(engine, rider)
    spot = _landing(engine, rider, mount, fear_legal=True)
    if spot is None:
        if _landing(engine, rider, mount) is None:
            ctx.rider(f"{rider.display_name} has no free square beside {mount.display_name} to dismount to.")
        else:
            notice(ctx, f"{rider.display_name} is too frightened to dismount toward the source of fear.")
        return
    if not _fear_legal(engine, rider, spot):
        notice(ctx, f"{rider.display_name} is too frightened to dismount toward the source of fear.")
        return
    walk = _walk_speed(engine, rider)
    pool = max(0, min(rider.movement_remaining_ft, walk) - cost)
    unbind(engine, rider, mount)
    # Dismounting is ordinary movement the rider chose ("During your move, you can ... dismount"), so its
    # feet count towards a named terrain's "moving more than 10 feet through" save and it can ask that save.
    _move(engine, rider, spot, why=ctx.source, extra={"dismounting": mount.entity_id}, forced=False)
    _grant(engine, rider, pool - rider.movement_remaining_ft, ctx.source)
    _say(engine, rider, f"{rider.display_name} dismounts from {mount.display_name} (half of its Speed: {cost} ft).")


def climb_in(ctx: Any, eff: dict[str, Any]) -> None:
    """The target gets into the user's creature of that group within 5 ft and is carried along ("rule": what it has inside); "out": it gets out again."""
    from .summons import nearest

    engine, rider = ctx.engine, ctx.target
    held = mount_of(engine, rider)
    if held is not None:
        spot = _landing(engine, rider, held)
        dismount(engine, rider, held)
        if spot is not None:
            _move(engine, rider, spot, why=ctx.source, extra={"dismounting": held.entity_id}, forced=False)
        return
    shell = nearest(engine, ctx.actor, eff["summon"], rider, 5)
    if shell is None or rider_of(engine, shell) is not None:
        return
    _move(engine, rider, shell.position, why=ctx.source, extra={"mounting": shell.entity_id}, forced=False)
    bind(engine, rider, shell, why=f"{rider.display_name} gets into {shell.display_name}.", rule=eff.get("rule"))


def _mount_turn(ctx: Any, bonus: bool) -> Any | None:
    mount = mount_of(ctx.engine, ctx.actor)
    if mount is None:
        return None
    ctx.actor.turn_flags["mount_bonus_used" if bonus else "mount_action_used"] = True
    return mount


def mount_do(ctx: Any, eff: dict[str, Any]) -> None:
    from .typed_executor import run_effects

    engine, rider = ctx.engine, ctx.actor
    mount = _mount_turn(ctx, bool(eff.get("bonus")))
    if mount is None:
        return
    what = str(eff["do"])
    if what == "attack":  # its own effects are the mount's act, on the ability's target ("your mount may Attack, to Shove")
        run_effects(replace(ctx, actor=mount), eff["effects"])
    elif what == "dash":
        _grant(engine, rider, int(engine._effective_speed(rider)), ctx.source)
        rider.turn_flags["dash_used"] = True
        notice(ctx, f"{mount.display_name} takes the Dash action: {rider.display_name} has that much more movement.")
    elif what == "disengage":
        rider.turn_flags["disengaged"] = True
        notice(ctx, f"{mount.display_name} takes the Disengage action: its movement this turn provokes no Opportunity Attacks.")
    else:
        engine._remove_condition(mount, "condition:core.dodge", ctx.source)
        engine._apply_condition(mount, "condition:core.dodge", ctx.source, mount.entity_id, expires_on="START_OF_SELF_NEXT_TURN")
        notice(ctx, f"{mount.display_name} takes the Dodge action.")
    if what != "attack":
        from .typed_reactions import on_own_event

        on_own_event(engine, mount, None, "own_action", action=what)


