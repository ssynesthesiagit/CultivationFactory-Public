"""Source-owned restrictions on standing: the generic ``cannot_stand`` effect and the ``stand_allowed`` seam.

The old Imperial Command add-on is kept read-only in reference/addons/combat/ext/prone_restraints.py (STRIPALL
2026-12-07).
"""
from . import effect, hook

RESTRAINT = 'condition:typed.cannot_stand'


@hook('stand_allowed')
def may_stand(engine, actor):
    if any(c.data.get('cannot_stand') is True for c in actor.conditions.values()):
        return False
    return None


@effect('cannot_stand')
def cannot_stand(ctx, eff):
    target = ctx.target or ctx.actor
    ctx.engine._apply_condition(target, RESTRAINT, ctx.source, ctx.actor.entity_id,
        expires_on=eff['expires_on'], data={'cannot_stand': True, 'label': eff['label']})
