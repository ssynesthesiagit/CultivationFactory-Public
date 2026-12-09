"""Native activation provenance and settlement, shared by mutable techniques
and observers which learn only the activated source (never an actor's catalog).

``profile(engine, actor, action)`` returns source_id, source_cl, source_kind,
qi_powered and weapon_delivery. Explicit compiled provenance wins; resource
cost and canonical source namespaces are mechanical fallbacks. Unknown sources
remain unknown, rather than acquiring a category from their display name.
"""
from __future__ import annotations

from typing import Any

from .path_numbers import numbers_for_compile as path_numbers


def profile(engine, actor, action):
    typed = (action.parameters or {}).get('typed') or {}
    source = str(typed.get('option_of') or typed.get('source') or action.source_definition_id)
    explicit = typed.get('activation_profile') or {}
    kinds = (('tianxia.path.', 'Path'), ('tianxia.subpath.', 'Subpath'),
             ('tianxia.talent.', 'Sphere'), ('TAL_', 'Sphere'),
             ('tianxia.recorded_art.', 'Recorded'), ('tianxia.forged_technique.', 'Forged'),
             ('tianxia.immortal_art.', 'Immortal'), ('tianxia.item.', 'item'),
             ('tianxia.formation.', 'Formation'))
    category = explicit.get('source_kind') or ('Sphere' if typed.get('sphere') else '') or next((k for prefix, k in kinds if source.startswith(prefix)), '')
    numbers = typed.get('numbers') or {}
    level = explicit.get('source_cl', numbers.get('cl'))
    if level is None and category in ('Path', 'Subpath', 'Sphere', 'Recorded', 'Forged', 'Immortal'):
        level = known_level(engine, actor)
    qi = explicit.get('qi_powered', typed.get('qi_powered'))
    if type(qi) is not bool:
        qi = any(pool == 'resource:core.qi' and amount > 0 for pool, amount in action.costs) or source.startswith(
            ('tianxia.path.qi_cultivation.', 'tianxia.subpath.qi.'))
    return {'source_id': source, 'source_cl': int(level) if type(level) is int else 0,
            'source_kind': str(category), 'qi_powered': int(qi),
            'weapon_delivery': int(explicit.get('weapon_delivery') is True or typed.get('qi_weapon_delivery') is True)}


def row_of(engine: Any, actor_id: str, block: str, kind: str) -> dict[str, Any] | None:
    """The actor's compiled passive row of this block and kind, or None (the actor does not have the feature)."""
    return next((row for row in (getattr(engine, "typed_passive_rows", {}) or {}).get(actor_id, [])
                 if row.get("block") == block and row.get("kind") == kind), None)


def known_level(engine: Any, creature: Any) -> int | None:
    """A creature's Cultivation Level when it is a compiled Factory character (its bundle records it); None when this table does
    not track one (a monster is not given a CR here)."""
    for bundle in getattr(engine, "typed_bundle_documents", ()) or ():
        if bundle.get("actor_id") == creature.entity_id and bundle.get("cl") is not None:
            return int(bundle["cl"])
    return None


