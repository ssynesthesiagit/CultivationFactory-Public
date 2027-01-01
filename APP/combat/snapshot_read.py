"""The fight as the pages draw it: read from its files without the writer lock, for looking only, never for acting."""
from dataclasses import dataclass

from . import paying, reaction_plan
from .gate3_storage import Gate3MatchStore


@dataclass
class PresentationSession:
    match_id: str
    engine: object


def load(combat, match_id):
    """The fight as it stands, or None while a step is being saved or an unfinished one has to be dropped first (the ordinary load does it)."""
    persistence = combat.persistence
    before = combat._fingerprint(match_id)
    store = Gate3MatchStore(persistence.userdata_root, match_id)
    _lock, genesis = persistence._load_lock_genesis(store)
    records, unfinished = store.read_journal()
    if unfinished:
        return None
    state, events, rolls, commanded = persistence.saved_position(store, genesis, records)
    engine = persistence._engine_from_loaded(state, events, rolls, commanded_cui_this_turn=commanded)
    from .zones import sync_walls
    sync_walls(engine)
    metadata = (combat._read_metadata(match_id) if combat._metadata_path(match_id).exists()
                else combat._metadata_readonly(match_id, state.model_dump(mode='json')))
    engine.typed_control_modes = dict(metadata.get('participant_control_modes') or {})
    reaction_plan.apply(engine, metadata.get('reaction_plans') or {}, metadata.get('reaction_quiet') or {})
    paying.refresh(engine, metadata.get('paying') or {}, engine.state.actors)
    if combat._fingerprint(match_id) != before:
        return None
    return PresentationSession(match_id, engine)


def picture(engine):
    """The engine as it stands, for drawing while the fight goes on: its own state and lists, the shared rules."""
    from copy import copy
    from .flight_decision import query_copy
    view = query_copy(engine)
    for name in ('actor_templates', 'actor_footprints', 'summon_records', 'typed_reaction_rows', 'typed_passive_rows'):
        setattr(view, name, copy(getattr(engine, name)))
    for name in ('_map_zones', '_bar_events'):
        view.__dict__.pop(name, None)  # worked out from the state and rewritten as it changes: the drawing makes its own
    view._cf_state_key = engine._cf_state_key
    return view
