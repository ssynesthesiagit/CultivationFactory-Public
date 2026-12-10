"""Shared lookup: source_sphere(engine, source_id), the printed Aspect a condition or area's source belongs to, or "".

Used by combat/ext/ancestral_bloodline.py to read the Way of the Source of a saving throw's effect. The old Hidden Eye
awareness add-on (Magical Cognizance, Spirit-Trace Pursuit) is kept read-only in
reference/addons/combat/ext/eye_awareness.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

#: "an ongoing *magical* effect": a source whose printed mechanic belongs to a Cultivation Aspect. Ordinary
#: bookkeeping (a fall, a mark, an exhaustion clock) has no Aspect and is not a magical effect.
SPHERE_PREFIX = "tianxia.sphere."


def source_sphere(engine: Any, source_id: str) -> str:
    """The printed Aspect a source belongs to, or "" for one that is not a Cultivation effect.

    Resolves a condition or area's own ``source_definition_id`` through the action catalog to the mechanic that
    created it, then reads that mechanic's ``sphere_id`` from the typed authority -- the same lookup
    combat/ext/alchemy_riders.py uses to recognise its own printed talents. Nothing here names an ability: any
    Aspect's effect qualifies, which is what "an ongoing magical effect" asks for.
    """
    import json

    from ..factory_compiler import TYPED_AUTHORITY
    from ..source_expressions import mechanic_at

    mechanic = str(mechanic_at(engine, source_id) or "").split("#")[0]
    if not mechanic:
        return ""
    row = (json.loads(TYPED_AUTHORITY.read_bytes()).get("mechanics") or {}).get(mechanic) or {}
    sphere = str(row.get("sphere_id") or "")
    return sphere if sphere.startswith(SPHERE_PREFIX) else ""
