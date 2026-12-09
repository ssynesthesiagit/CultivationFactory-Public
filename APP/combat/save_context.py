"""Ephemeral save geometry and bonus proposals used by native and typed saves."""
from copy import deepcopy
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class DamageSave:
    """The resolved save selecting this recipient's damage, never fight state.

    Shared by the typed executor and damage-response plug-ins such as Equipment.
    It can support any defense limited by save ability, outcome or area delivery.
    Unknown/legacy damage has no proposal; enclosing action geometry is not proof.
    """
    source_id: str
    actor_id: str
    target_id: str
    ability: str
    failed: bool
    area: bool
    action_name: str


_DAMAGE_SAVE = ContextVar("typed_damage_save", default=None)


@contextmanager
def damage_scope(ctx, subject):
    """Publish only this delivery's save; restore the parent on error or pause."""
    origin = ctx.origin_save or {}
    proposal = None
    if ctx.failed_save is not None and origin.get("ability"):
        from .ext import damage_delivery
        delivery = damage_delivery.frame(ctx.engine)
        actual_area = (delivery["identity"] == ctx.damage_source
                       and delivery["hazard"] == damage_delivery.AREA)
        proposal = DamageSave(ctx.damage_source, ctx.actor.entity_id, subject.entity_id,
                              str(origin["ability"]).upper(), bool(ctx.failed_save),
                              ctx.save_area is True or actual_area, ctx.action.display_name)
    token = _DAMAGE_SAVE.set((ctx.engine, proposal, ctx.save_damage_responses, ctx, subject.entity_id))
    try:
        yield
    finally:
        _DAMAGE_SAVE.reset(token)


def damage_save(engine, target_id, source_id, source_actor_id):
    """Pure exact-packet query; unrelated nested damage cannot borrow a save."""
    frame = _DAMAGE_SAVE.get()
    if frame is None or frame[0] is not engine:
        return None
    proposal = frame[1]
    if proposal is not None and (proposal.target_id, proposal.source_id, proposal.actor_id) == (
            target_id, source_id, source_actor_id):
        return proposal
    return None


def damage_response_state(engine, proposal, source_id):
    """A consumer's local budget/decline for this single recipient/save outcome.

    Shared across its split damage rows, never across recipients or saves.
    Equipment uses it to spend and roll once, and to carry only unused reduction.
    The caller owns the namespaced contents; no state survives the action.
    """
    frame = _DAMAGE_SAVE.get()
    if frame is None or frame[0] is not engine or frame[1] is not proposal:
        raise ValueError("No matching damage-save scope")
    return frame[2].setdefault(source_id, {})


def spatial_context(ctx):
    """Freeze the actual typed origin, never an unrelated active intent's aim."""
    from .action_geometry import point, record_for
    area = deepcopy(ctx.typed.get('area') or {})
    aim = ctx.damage_cache.get('_checkpoint_aim')
    secondary = ctx.save_geometry
    origin = None
    kind = 'unknown'
    cells = []
    if secondary is not None:
        # A secondary route has its own origin; never fall back to the caster.
        ids = secondary.get('origin_ids') or []
        for who in ids:
            actor = ctx.engine.state.actors.get(who)
            if actor is not None:
                cells.extend(ctx.engine._actor_volume(actor))
        if len(ids) == 1 and ids[0] in ctx.engine.state.actors:
            origin = ctx.engine.state.actors[ids[0]].position
            kind = 'actor'
        elif cells:
            kind = 'actors'
        area = deepcopy(secondary.get('area') or {})
    elif area.get('size_ft'):
        origin = point(ctx.engine, ctx.actor) if area.get('shape') in ('line', 'cone') else (aim or point(ctx.engine, ctx.actor))
        kind = 'point'
        cells = [(origin.x, origin.y, origin.z)]
    else:
        origin = point(ctx.engine, ctx.actor)
        kind = 'point' if record_for(ctx.engine, ctx.actor, ctx.source) else 'actor'
        cells = [(origin.x, origin.y, origin.z)] if kind == 'point' else list(ctx.engine._actor_volume(ctx.actor))
    return {'effect_origin': origin.model_dump(mode='json') if origin else None,
            'effect_origin_kind': kind, 'effect_origin_cells': [list(cell) for cell in sorted(set(cells))],
            'area': area or None, 'save_geometry': deepcopy(secondary)}


def damage_geometry(engine, target_id, source_id, source_actor_id):
    """Exact source, recipient and entire delivery cells for final_damage readers.

    Typed packets use their own context; confirmed native attacks use their
    attack provenance. Unknown deliveries return None. A nested unrelated
    packet never borrows the enclosing action's geometry. Sound dampening is
    the first consumer; other source-zone defenses can use this same query.
    """
    from .attack_provenance import current
    frame = _DAMAGE_SAVE.get()
    ctx = None
    if frame and frame[0] is engine:
        candidate = frame[3]
        if (frame[4], candidate.damage_source, candidate.actor.entity_id) == (target_id, source_id, source_actor_id):
            ctx = candidate
    if ctx is None:
        attack = current(engine)
        if attack and (attack['target_id'], attack['source'], attack['actor_id']) == (target_id, source_id, source_actor_id):
            ctx = attack['context']
    target = engine.state.actors.get(target_id)
    source = engine.state.actors.get(source_actor_id)
    if target is None or source is None:
        return None
    recipient = list(engine._actor_volume(target))
    from .ext.damage_delivery import frame as delivery_frame, AREA, TRAP
    delivery = delivery_frame(engine)
    if delivery['identity'] == source_id and delivery['hazard'] in (AREA, TRAP):
        from .zones import typed_zones
        zone = next((z for z in typed_zones(engine) if z.zone_id == delivery['area']), None)
        if zone is None:
            return None
        # A delayed field/mechanism emits from its own live region, not from
        # the creator's current body. Preserve that exact source provenance
        # instead of guessing a point from the action that originally made it.
        return {'source_cells': [], 'recipient_cells': recipient, 'area_cells': [],
                'source_zone_id': zone.zone_id}
    if ctx is None:
        hit = engine.damage_context()
        if hit is None or (hit.target_id, hit.source_id, hit.attacker_id) != (target_id, source_id, source_actor_id):
            return None
        return {'source_cells': list(engine._actor_volume(source)), 'recipient_cells': recipient, 'area_cells': []}
    geometry = spatial_context(ctx)
    origin = geometry['effect_origin']
    source_cells = [tuple(cell) for cell in geometry['effect_origin_cells']]
    if not source_cells:
        return None
    area = geometry['area'] or {}
    cells = []
    if area.get('size_ft'):
        from .space import position
        from .typed_executor import area_cells
        if origin is None:
            return None  # multiple secondary origins need their own explicit geometry
        vertex = position((origin['x'], origin['y'], origin.get('z', 0)))
        aim = ctx.damage_cache.get('_checkpoint_aim') or vertex
        cells = [(p.x, p.y, p.z) for p in area_cells(engine, vertex, aim, area, include_altitude=True)]
        if not cells:
            return None
    return {'source_cells': source_cells, 'recipient_cells': recipient, 'area_cells': cells}


# Target-owned typed saving-throw choices (Technique-Closing Point and future choice saves).
#
# Only save rows with target_choice=True opt in. The ordinary checkpoint transport
# asks manual/Ask-me defenders, even on an AI source's turn; AI defenders use the
# highest base saving-throw modifier as a deterministic preference. This is an AI
# heuristic, not a forecast of conditional bonuses, modes or later reactions.
# No roll, reaction resource or one-use modifier is consumed while choosing.
# choice_text may name "{actor}" (the creature using the action) and "{subject}" (the creature asked).
# Shared helper module: shi_pressure_points uses has_target_choice to enroll
# defenders of authority-backed seals for the service's AI-step choice probe.
from typing import Any



def has_target_choice(effects: list[dict[str, Any]]) -> bool:
    """Pure opt-in query shared with shi_pressure_points for its authority-backed seal rows."""
    def contains(value: Any) -> bool:
        if isinstance(value, dict):
            return bool(value.get("type") == "save" and value.get("target_choice")) or any(
                contains(child) for child in value.values())
        return isinstance(value, (list, tuple)) and any(contains(child) for child in value)

    return contains(effects)


from .catalog_queries import catalog_matches


def potential_targets(engine: Any) -> tuple[str, ...]:
    """Enroll potential defenders for AI-step probes; actual checkpoints decide who is asked."""
    if not catalog_matches(engine, f"{__name__}.potential_targets", lambda action:
               has_target_choice((action.parameters.get("typed") or {}).get("effects") or [])):
        return ()
    return tuple(engine.state.actors)


def target_choice(ctx: Any, subject: Any, effect: dict[str, Any], options: list[str]) -> str | None:
    if not effect.get("target_choice") or len(options) < 2:
        return None
    from .ext.needle import CHOICE, ask, checkpoint_id

    names = {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution",
             "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}
    name = str(effect.get("name") or ctx.action.display_name)
    preferred = max(options, key=lambda option: subject.saving_throws.get(option, 0))
    selected = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "save_choice", ctx.source, subject.entity_id),
                   subject, CHOICE + "save_choice", options, preferred=[preferred],
                   labels={option: f"{names.get(option, option)} saving throw ({subject.saving_throws.get(option, 0):+d})"
                           for option in options}, name=name, target_id=subject.entity_id,
                   prompt=f"{name} after {ctx.actor.display_name}'s {ctx.action.display_name} affects "
                          f"{subject.display_name}. Choose your saving throw; this choice costs no action or resource. "
                          + str(effect.get("choice_text") or "").replace("{actor}", ctx.actor.display_name)
                          .replace("{subject}", subject.display_name))
    return selected[0] if selected else preferred
