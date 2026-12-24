"""The Chapter 11 flanking rule, shared by actual attacks and AI projections.

Use occupied grid cells, not the creatures' anchors or bounding rectangles.
The native exact effect ray enumerates only cells whose interior the line
enters. At its transitions we read outward sides of the footprint boundary.
"""
from functools import lru_cache
from itertools import pairwise
import json
from pathlib import Path

from . import relations, senses, target_knowledge, typed_reactions
from .movement_passage import incapacitated
from .space import effect_ray


@lru_cache(maxsize=1)
def rules():
    return json.loads((Path(__file__).resolve().parents[1] / 'combat/rules/flanking.json').read_text())


def _side(a, b, occupied):
    """Outward normal of an edge shared by two orthogonal neighbors, if exposed."""
    if a in occupied and b not in occupied:
        return b[0] - a[0], b[1] - a[1]
    if b in occupied and a not in occupied:
        return a[0] - b[0], a[1] - b[1]
    return None


def _boundary_sides(a, b, occupied):
    ax, ay = a
    bx, by = b
    if ax == bx or ay == by:
        side = _side(a, b, occupied)
        return {side} if side else set()
    # A diagonal ray step crosses an exact corner. The two cells grazed
    # there contribute their exposed sides but not their interior.
    return {side for mid in ((ax, by), (bx, ay))
            for side in (_side(a, mid, occupied), _side(mid, b, occupied)) if side}


def _opposite_sides(a, b, occupied):
    entry = ()
    ray = ((x, y) for x, y, _ in effect_ray(a, b))
    for previous, current in pairwise(ray):
        sides = _boundary_sides(previous, current, occupied)
        if not sides:
            continue
        if previous in occupied and any((-x, -y) in sides for x, y in entry):
            return True
        # Even if both cells are occupied, a boundary corner separates the
        # two stretches: its point is not in the interior of the footprint.
        entry = sides if current in occupied else ()
    return False


def _opposite(a, b, occupied, bottom, top):
    left, right = a[:2], b[:2]
    if left in occupied or right in occupied:
        return (left in occupied and right in occupied
                and min(a[2], b[2]) < bottom and max(a[2], b[2]) > top)
    return _opposite_sides(left, right, occupied)


def _reach(engine, actor):
    return typed_reactions.physical_melee_reach(engine, actor) or 5


def _adjacent_cells(engine, space, feet, enemy_space):
    """Occupied cells from which a flanker with this reach can hit the enemy in melee."""
    if enemy_space.intersection(space):
        return ()
    return tuple(cell for cell in space if any(
        engine.grid.distance_ft(cell, enemy_cell) <= feet for enemy_cell in enemy_space))


def _eligible(engine, actor):
    return (senses.is_creature(actor) and actor.active and engine._on_battlefield(actor)
            and not incapacitated(actor))


def flanks(engine, attacker, target, *, allies=None):
    """Pure current-position query. AI may restrict partners to its known roster."""
    return bool(flanking_squares(engine, attacker, target, (attacker.position,), allies=allies))


def flanking_squares(engine, attacker, target, squares, *, allies=None):
    """Which of these squares would let the attacker flank the target now."""
    if (not senses.is_creature(target) or not _eligible(engine, attacker)
            or relations.relation(engine, attacker, target) != relations.ENEMY
            or any((c.data or {}).get('cannot_be_flanked') for c in target.conditions.values())):
        return []

    enemy_space = frozenset(engine._actor_volume(target))
    occupied = {(x, y) for x, y, _ in enemy_space}
    bottom = min(z for _, _, z in enemy_space)
    top = max(z for _, _, z in enemy_space)
    feet = _reach(engine, attacker)
    partners = None  # each partner's cells beside the target, worked out once for all squares
    found = []
    for square in squares:
        cells = _adjacent_cells(engine, engine._actor_volume(attacker, square), feet, enemy_space)
        if not cells:
            continue
        if partners is None:
            partners = [(ally, _adjacent_cells(engine, engine._actor_volume(ally), _reach(engine, ally), enemy_space))
                        for ally in (engine.state.actors.values() if allies is None else allies)
                        if senses.is_creature(ally) and ally.entity_id != attacker.entity_id
                        and relations.relation(engine, attacker, ally) == relations.ALLY]
        there = attacker if square == attacker.position else attacker.model_copy(update={'position': square})
        if any(any(_opposite(a, b, occupied, bottom, top) for a in cells for b in ally_cells)
               and _eligible(engine, ally) and target_knowledge.can_see(engine, there, target)
               and target_knowledge.can_see(engine, ally, target) for ally, ally_cells in partners):
            found.append(square)
    return found
