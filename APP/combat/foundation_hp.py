"""Foundation maximum-Hit-Point increase by stage, from saved mechanics tiers.

Creation/table resolution seals the printed Hit Point multiples by stage
(``hp_maximum_by_stage``, parsed from the Foundation authority text by
``non_sphere_authority.foundation_mechanics``) into the saved mechanics. This
module is the one place that turns a fighter's current Foundation stage into
the increase; consumers must not re-sum the initial stage's modifiers, which
is how the Refined increase used to be lost for every Foundation but one.
"""
from non_sphere_authority.foundation_mechanics import FOUNDATION_STAGE_ORDER

STAGE_ORDER = FOUNDATION_STAGE_ORDER


def foundation_hp_increase(mechanics, stage, pb):
    """Return the printed Foundation maximum-Hit-Point increase at ``stage``.

    Cumulative: the highest printed tier at or below the fighter's stage
    applies, so a Refined multiple also covers Perfected, and an Integrated
    rider covers stages above Integrated when no Refined multiple is printed.
    ``Unstable`` and unrecognized stages grant no stable increase, matching
    the initial mechanics resolver. Mechanics without tiers (legacy saved
    sheets) contribute 0 at every stage, so measuring the already-saved
    contribution by passing the mechanics' own initial stage adjusts nothing.
    """
    if not isinstance(mechanics, dict) or stage not in STAGE_ORDER:
        return 0
    tiers = mechanics.get("hp_maximum_by_stage") or {}
    for tier_stage in reversed(STAGE_ORDER[:STAGE_ORDER.index(stage) + 1]):
        multiple = tiers.get(tier_stage)
        if multiple is not None:
            return int(multiple) * int(pb)
    return 0
