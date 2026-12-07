"""Shared chosen cloud observers (the choose_zone_viewers effect).

choose_zone_viewers may follow any native zone creation. It records a selected
observer roster on that exact zone; only automatic owners narrow it to allies.
No ambient source/name inference or mutable global state is used.

The old add-on (Alchemical Cultivator's Explosive Pill smoke aims and nonbreather venom save) is kept read-only in
reference/addons/combat/ext/qi_subpaths_2.py (STRIPALL 2026-12-07).
"""
import copy
from . import effect, hook


def viewer_choices(ctx):
    from .. import zones
    from ..target_knowledge import located
    from ..targeting import line_of_effect
    from ..relations import relation
    from .needle import ask, checkpoint_id, CHOICE
    automatic = zones.uses_default_shape(ctx.engine, ctx.actor)
    pool = [s for s in ctx.engine.state.actors.values() if s.active and s is not ctx.actor
            and located(ctx.engine, ctx.actor, s) and line_of_effect(ctx.engine, ctx.actor, target=s)
            and (not automatic or relation(ctx.engine, ctx.actor, s) == 'ALLY')]
    allies = [s.entity_id for s in pool if relation(ctx.engine, ctx.actor, s) == 'ALLY']
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'cloud_viewers', ctx.source),
        ctx.actor, CHOICE+'cloud_viewers', [s.entity_id for s in pool],
        labels={s.entity_id:s.display_name for s in pool}, minimum=0, maximum=len(pool),
        allow_decline=True, preferred=allies, default_count=len(allies),
        prompt=f'{ctx.action.display_name}: choose creatures who can see through your smoke as Lightly Obscured for one minute while you maintain Concentration. You also gain this benefit.') if pool else []
    return [ctx.actor.entity_id, *picked]


@hook('before_target_reactions')
def choose_before_smoke(ctx):
    if any(r.get('type') == 'choose_zone_viewers' for r in ctx.typed.get('effects') or []):
        ctx.damage_cache['chosen_cloud_viewers'] = viewer_choices(ctx)


@effect('choose_zone_viewers')
def choose_viewers(ctx, row):
    from .. import zones
    zone = next((z for z in reversed(zones.typed_zones(ctx.engine))
                 if z.owner_id == ctx.actor.entity_id and z.source_definition_id == ctx.source), None)
    if zone is None:
        raise ValueError('Choose cloud observers requires a zone created by this activation')
    selected = ctx.damage_cache.get('chosen_cloud_viewers')
    if selected is None:
        raise ValueError('Choose cloud observers requires the pre-creation choice')
    profile = copy.deepcopy(zone.trigger_profile)
    profile['lightly_obscured_viewer_ids'] = list(selected)
    zone.trigger_profile = profile
    ctx.engine._append_event('ZONE_CREATED', ctx.source, actor_id=ctx.actor.entity_id,
                            payload={'zone':zone.model_dump(mode='json')})
