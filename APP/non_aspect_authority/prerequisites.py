"""Printed Aspect prerequisites for native Subpath/Tradition acquisition.

Shared by NonAspectAuthorityService.select_subpath (the persisted native
acquisition path) and combat/authority_projection.py (the combat compile
bridge). A Subpath whose printed requirement names an Aspect is admitted only
when the character supplies that exact Aspect; a name, tag or a loose effect
is not acquisition.

Void-Touched Cultivator prints "Required Aspect: Void, or an equivalent Secret
principle of absence". This build certifies only the Way of the Void: no separate
"equivalent Secret principle of absence" record exists, so an absent Void
Aspect is refused rather than silently admitted by name.
"""

PREREQUISITE_ASPECTS: dict[str, frozenset[str]] = {
    'tianxia.subpath.qi.void_touched_cultivator': frozenset({'tianxia.aspect.void'}),
}


def required_aspects(subpath_id: str) -> frozenset[str]:
    """The exact Aspects that admit this Subpath (empty: it has no printed Aspect gate)."""
    return PREREQUISITE_ASPECTS.get(subpath_id, frozenset())


def met(aspect_ids: object, subpath_id: str) -> bool:
    """True when one of the supplied Aspect record IDs satisfies the printed gate.

    An empty requirement is always met. A non-Aspect name, a tag or an unowned
    row in ``aspect_ids`` does not satisfy the gate: only canonical Aspect
    record IDs are read.
    """
    required = required_aspects(subpath_id)
    if not required:
        return True
    supplied = aspect_ids if isinstance(aspect_ids, (list, tuple, set, frozenset)) else ()
    return any(isinstance(row, str) and row in required for row in supplied)
