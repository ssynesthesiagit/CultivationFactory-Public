"""A plane that one relation cannot cross.

An area with ``divides`` {"what": ...} parts what is on either side of it for one kind of thing:

  qi       cultivation techniques and Remote Technique Origin
  sound    techniques that need a voice, and Thunder damage
  space    teleports and summons
  healing  healing, Temporary Hit Points, the end of a condition and Cultivation Points given back
  command  orders to companions and summons, and the areas and origins somebody controls
  effects  every effect
  ranged   ranged attacks, areas and techniques that reach beyond a touch

An area with ``edge`` is divided from the ground around it instead: it stops what its owner's enemies send in from outside; with "both", what anybody sends across it.

Whoever stands in the plane's own squares stands on neither side. Where ``contested``, a user whose Cultivation Level is not
below the owner's may carry one activation across with a Cultivation Check against the owner's save DC; with "equal" only an
equal needs that check and a higher one simply crosses.
"""
from __future__ import annotations

from typing import Any, Iterator
from .action_geometry import point
from .typed_executor import walk_effects
from .zones import typed_zones
from .control_flow import while_listing

HEALING = frozenset({"healing", "temp_hp", "remove_condition", "end_effect", "gain_resource", "stabilize"})
COMMANDS = frozenset({"bearer_action", "summon_takes", "with_reaction"})
ARRIVALS = frozenset({"summon", "teleport", "reaction_teleport", "swap_places"})


def between(engine: Any, actor: Any, start: Any, end: Any, *kinds: str) -> Iterator[Any]:
    from .terrain_occlusion import crossed_cells
    from .zones import hostile_to, typed_zones

    way = None
    for zone in typed_zones(engine):
        divides = zone.trigger_profile.get("divides") or {}
        if divides.get("what") not in kinds:
            continue
        if divides.get("edge"):
            inside = [(at.x, at.y) in {(cell.x, cell.y) for cell in zone.affected_cells} for at in (start, end)]
            if inside == [False, True] and hostile_to(engine, zone, actor) or divides["edge"] == "both" and inside[0] != inside[1]:
                yield zone
            continue
        way = set(crossed_cells(start, end)) - {(start.x, start.y), (end.x, end.y)} if way is None else way
        here = {(cell.x, cell.y) for cell in zone.affected_cells}
        if way & here and not here & {(start.x, start.y), (end.x, end.y)}:
            yield zone


def _voiced(action: Any, typed: dict[str, Any]) -> bool:
    from .speech import needs_voice
    from .typed_executor import damage_choices, walk_effects

    return needs_voice(action) or any("THUNDER" in damage_choices(row) for row in walk_effects(typed.get("effects")) if row.get("type") in ("damage", "extra_damage"))


def _relations(action: Any) -> list[str]:
    """The relations this whole ability lives by."""
    from .typed_executor import CP_POOLS

    typed = (action.parameters or {}).get("typed") or {}
    return ["effects", *(["qi"] if typed.get("aspect") or any(pool in CP_POOLS for pool, _amount in action.costs or ()) else []),
            *(["ranged"] if (action.range_ft or 0) > 5 or typed.get("area") else []), *(["sound"] if _voiced(action, typed) else [])]


def crosses(engine: Any, zone: Any, actor: Any, seen: dict[Any, bool] | None) -> bool:
    """Whether this user's activation goes through; ``seen`` is None while buttons are being listed, when nothing is rolled."""
    from .source_authority import effective_level
    from .source_expressions import cultivation_check, numbers_of
    from .zones import unharmed_by

    if unharmed_by(zone, actor):
        return True
    owner = engine.state.actors[zone.owner_id]
    contested, above = zone.trigger_profile["divides"].get("contested"), effective_level(engine, actor) - effective_level(engine, owner)
    if not contested or above < 0:
        return False
    if above and contested == "equal":
        return True
    if seen is None:
        return True
    key = ("divided", zone.zone_id)
    if key not in seen:
        seen[key] = cultivation_check(engine, actor, numbers_of(engine, actor), zone.trigger_profile["numbers"]["save_dc"],
                                      zone.source_definition_id, "Cultivation Check to cross " + zone.trigger_profile["name"], foe=zone)
    return seen[key]


def refused(ctx: Any, effect: dict[str, Any], subject: Any) -> bool | None:
    """An effect whose straight way to its subject passes a division it cannot cross."""
    if subject is ctx.actor or not any(zone.trigger_profile.get("divides") for zone in typed_zones(ctx.engine)):
        return None
    kinds = [*_relations(ctx.action), *(["healing"] if effect.get("type") in HEALING else ()), *(["command"] if effect.get("type") in COMMANDS else ())]
    for zone in between(ctx.engine, ctx.actor, point(ctx.engine, ctx.actor), subject.position, *kinds):
        if not crosses(ctx.engine, zone, ctx.actor, None if while_listing() else ctx.damage_cache):
            return False
    return None


def candidate_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """No button for what cannot reach its target, its landing place or, from a remote origin, the origin itself."""
    if action is None or not any(zone.trigger_profile.get("divides") for zone in typed_zones(engine)):
        return None
    start = point(engine, actor)
    kinds = _relations(action)
    ways = [(start, engine.state.actors[target].position, kinds) for target in candidate.target_ids if target in engine.state.actors and target != actor.entity_id]
    if start != actor.position:
        ways.append((actor.position, start, ["qi", "command"]))
    if candidate.destination and any(row.get("type") in ARRIVALS for row in walk_effects(((action.parameters or {}).get("typed") or {}).get("effects"))):
        ways.append((actor.position, candidate.destination, ["space"]))
    if any(not crosses(engine, zone, actor, None) for a, b, names in ways for zone in between(engine, actor, a, b, *names)):
        return False
    return None


def holds(engine: Any, actor: Any, destination: Any) -> bool:
    """Whether a division of space stops this teleport."""
    return any(not crosses(engine, zone, actor, {}) for zone in list(between(engine, actor, actor.position, destination, "space")))
