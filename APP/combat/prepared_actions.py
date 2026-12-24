"""Opt-in supplemental catalog actions and the Ready declaration record.

Supplemental actions use their own economy through the normal candidate gates.
No engine provider offers or resolves Ready options (STRIPALL); ``prepare`` and
``PreparedOption`` remain for Gate 2 and holders of the prepared condition.
"""
from pydantic import Field, JsonValue

from .state_events import remember_recorded_event
from .models import StrictModel

SOURCE = "system:combat.ready"
CONDITION = "condition:typed.prepared_action"


class PreparedOption(StrictModel):
    option_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    trigger: str = Field(min_length=1)
    data: dict[str, JsonValue] = Field(default_factory=dict)
    automatic_use: bool = False


def additional_sources(engine, actor):
    """The supplemental catalog actions offered beyond the actor's own, once each, in order."""
    from .terrain_patches import offer_clear_action
    from .object_interaction import offer_doors
    from .action_text import _offered as offer_escape
    from .typed_executor import affected_actions
    from .terrain_patches import offer_repair
    from . import blessings, borrowed_abilities
    from .zones import lent_actions
    seen = set(actor.action_ids)
    out = []
    for source_ids in (offer_clear_action(engine, actor), offer_doors(engine, actor), offer_escape(engine, actor),
                       offer_regain(engine, actor), affected_actions(engine, actor), offer_repair(engine, actor),
                       blessings.offered(engine, actor), borrowed_abilities.offered(engine, actor), lent_actions(engine, actor)):
        for source_id in source_ids or ():
            if source_id not in seen:
                seen.add(source_id)
                out.append(source_id)
    return out


def candidates(engine, actor, *, sources=None, intent=None):
    """Supplemental discovery, optionally restricted to selected source IDs.

    ``intent`` carries an exact-choice query's identity hints through to each
    supplemental action's own generator, so an End Turn (or any other) binding
    query never builds unrelated actions' targets or areas.
    """
    offered = []
    for source_id in additional_sources(engine, actor):
        if sources is not None and source_id not in sources:
            continue
        offered.extend(engine._action_candidates(actor, engine.action_catalog[source_id], intent=intent))
    return offered


def prepare(engine, actor, candidate):
    option = PreparedOption.model_validate(candidate.metadata["prepared"])
    if not actor.active or not actor.action_available or actor.entity_id != engine.state.current_actor_id:
        raise ValueError("Ready requires an Action on your turn")
    actor.action_available = False
    engine._remove_condition(actor, CONDITION, SOURCE)
    engine._apply_condition(actor, CONDITION, option.source_id, actor.entity_id,
                            expires_on="START_OF_SELF_NEXT_TURN", data=option.model_dump(mode="json"))


def on_event(engine, event):
    # Gate 2 passes the exact recorded event here before Gate 4 extension delivery.
    # No engine Ready trigger provider remains (STRIPALL): remembering the event is
    # all that is left, and a damage packet still repeats that at its settlement.
    remember_recorded_event(engine, event)
    from .hit_settlement import after_damage
    if event.event_type == 'DAMAGE_COMMITTED':
        after_damage(engine, lambda: on_event(engine, event))


# ---- folded from combat/ext/martial_focus_action.py ----
from .history_feed import note

REGAIN = 'system:martial_focus.regain'
FOCUS = 'resource:core.martial_focus'
HELD = 'You already hold Martial Focus.'
NO_POOL = 'You have no Martial Focus to regain.'


def _has_pool(actor) -> bool:
    return actor.resource_maximums.get(FOCUS, 0) > 0


def _below_max(actor) -> bool:
    return actor.resources.get(FOCUS, 0) < actor.resource_maximums.get(FOCUS, 0)


def install_regain(engine):
    from .gate2_runtime_models import ActionDefinition
    # The initial roster during saved-fight reconstruction can differ from the
    # loaded state. Install the definition independently; offer_regain gates actors.
    engine.action_catalog[REGAIN] = ActionDefinition(
        source_definition_id=REGAIN, display_name='Regain Martial Focus', owner_id='*',
        economy='ACTION', resolution_kind='TYPED', target_kind='SELF', parameters={
            'typed': {'effects': [{'type': 'martial_focus_regain'}], 'numbers': {}, 'riders': []},
            'description': 'Spend your Action to regain 1 Martial Focus. You must be below your maximum.'})


def offer_regain(engine, actor):
    if REGAIN not in engine.action_catalog or not actor.active or not _has_pool(actor):
        return []
    return [REGAIN]


def regain_allowed(engine, actor, candidate, action):
    if action is None or action.source_definition_id != REGAIN:
        return None
    return bool(_has_pool(actor) and _below_max(actor))


def regain_refused(engine, actor, candidate, action):
    if action is None or action.source_definition_id != REGAIN:
        return None
    if not _has_pool(actor):
        return NO_POOL
    return None if _below_max(actor) else HELD


def regain_header_refused(engine, actor, action):
    # A compact-menu header is offered before candidate_allowed runs; this source-wide refusal explains it.
    if action is None or action.source_definition_id != REGAIN:
        return None
    if not _has_pool(actor):
        return NO_POOL
    return None if _below_max(actor) else HELD


def regain(ctx, row):
    engine, actor = ctx.engine, ctx.actor
    if not _has_pool(actor) or not _below_max(actor):
        ctx.rider(HELD if _has_pool(actor) else NO_POOL)
        return
    before = actor.resources.get(FOCUS, 0)
    engine._gain_resource(actor, FOCUS, 1, ctx.source)
    if actor.resources.get(FOCUS, 0) > before:
        note(engine, ctx.source, actor, f'{actor.display_name} regains 1 Martial Focus.')
