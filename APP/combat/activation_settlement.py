"""Native activation provenance and settlement, shared by mutable techniques
and observers which learn only the activated source (never an actor's catalog).

``profile(engine, actor, action)`` returns source_id, source_cl, source_kind,
and qi_powered. Explicit compiled provenance wins; resource
cost and canonical source namespaces are mechanical fallbacks. Unknown sources
remain unknown, rather than acquiring a category from their display name.
"""
from __future__ import annotations

from typing import Any



def profile(engine, actor, action):
    typed = (action.parameters or {}).get('typed') or {}
    source = str(typed.get('option_of') or typed.get('source') or action.source_definition_id)
    kinds = (('tianxia.path.', 'Path'), ('tianxia.subpath.', 'Subpath'),
             ('tianxia.talent.', 'Aspect'), ('TAL_', 'Aspect'),
             ('tianxia.recorded_art.', 'Recorded'), ('tianxia.forged_technique.', 'Forged'),
             ('tianxia.immortal_art.', 'Immortal'), ('tianxia.item.', 'item'),
             ('tianxia.formation.', 'Formation'))
    category = ('Aspect' if typed.get('aspect') else '') or next((k for prefix, k in kinds if source.startswith(prefix)), '')
    numbers = typed.get('numbers') or {}
    level = numbers.get('cl')
    if level is None and category in ('Path', 'Subpath', 'Aspect', 'Recorded', 'Forged', 'Immortal'):
        level = known_level(engine, actor)
    qi = typed.get('qi_powered')
    if type(qi) is not bool:
        qi = any(pool == 'resource:core.qi' and amount > 0 for pool, amount in action.costs) or source.startswith(
            ('tianxia.path.qi_cultivation.', 'tianxia.subpath.qi.'))
    return {'source_id': source, 'source_cl': int(level) if type(level) is int else 0,
            'source_kind': str(category), 'qi_powered': int(qi)}


def known_level(engine: Any, creature: Any) -> int | None:
    """A creature's Cultivation Level when it is a compiled Factory character (its bundle records it); None when this table does
    not track one (a monster is not given a CR here)."""
    for bundle in getattr(engine, "typed_bundle_documents", ()) or ():
        if bundle.get("actor_id") == creature.entity_id and bundle.get("cl") is not None:
            return int(bundle["cl"])
    return None


