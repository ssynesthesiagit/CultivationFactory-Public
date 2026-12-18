"""Area policy shared by candidate origins, collateral labels and risk previews.

Execution uses the real engine. Preview callers get a separate, read-only
engine/state projection built from target_knowledge's public actor view, so
remembered footprints never follow live hidden movement. No methods are patched.
"""
from copy import copy
import json
from pathlib import Path
import re

STAMP = 'area_knowledge_policy'
ORIGIN_AUTHORITY = 'area_origin_permissions'


def saved_policy(events):
    """Read the creation setting; an absent optional stamp means the zero policy."""
    for event in reversed(events):
        kind = event.event_type if hasattr(event, 'event_type') else event['event_type']
        if kind == 'MATCH_CREATED':
            payload = event.payload if hasattr(event, 'payload') else event.get('payload', {})
            value = payload.get(STAMP)
            if value is not None:
                if type(value) is not int or value not in (0, 1):
                    raise ValueError('The saved area targeting rules are invalid.')
                return value
    return 0


def enabled(engine):
    return _binding(engine, STAMP, saved_policy) == 1


def _binding(engine, name, reader):
    """Read a sealed event binding once per read-only enumeration revision.

    Shared by policy and origin-permission queries. Recorded changes, event-list
    replacement/appends and the next menu refresh it; outside enumeration the
    ordinary reader runs every time. Retain the list to prevent identity reuse.
    Errors never cache, and cached permission dictionaries stay private here.
    """
    from .read_queries import invariant_memo
    events = engine.events
    return invariant_memo(engine, ('area_binding', name, id(events), len(events)),
                          lambda: (events, reader(events)))[1]


# (resolved path, st_mtime_ns, st_size) -> binding for that file version. One
# entry: a changed file replaces it. Callers always receive a fresh copy.
_BINDINGS = {}


def printed_rules(source_root=None):
    """The printed rules through the one loader (combat/status_text.printed_rules).

    ``source_root`` is kept for callers that bind from a fight's source root;
    the loader reads the checkout's generated rules text, change-aware.
    """
    from . import status_text

    return status_text.printed_rules()


def origin_permissions_from_prose(prose):
    """Uncached scan of printed prose: sparse map of unseen-origin exceptions."""
    permissions = {}
    for source, text in prose.items():
        text = ' '.join(text.lower().split())
        seen = re.search(r'(?:point|square|space|location)[^.\n]{0,80}\byou can see\b', text)
        unseen = re.search(r'\b(?:anywhere within range|unseen (?:point|square|space)|'
                           r'(?:point|square|space)[^.]{0,60}whether or not you can see)\b', text)
        if unseen and not seen:
            permissions[source] = 0
    return permissions


def _nonfull_ids(source_root):
    """Mechanic ids whose typed coverage is not FULL, from the authority beside the rules text.

    FULL records never enter the prose scan: their typed actions carry any
    origin permission, and no FULL printed text grants an unseen origin.
    Returns None when the authority cannot be read (the scan then keeps today).
    """
    path = Path(source_root) / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json'
    try:
        mechanics = json.loads(path.read_text()).get('mechanics') or {}
    except (OSError, ValueError):
        return None
    return {mid for mid, row in mechanics.items()
            if isinstance(row, dict) and row.get('coverage') != 'FULL'}


def bind_origin_permissions(source_root):
    """Sparse source permission map: absent sources require sight by default.

    Values are saved integers; typed action overrides remain in saved bundles.
    Store only printed exceptions so new actions still use the owner's default.
    Computed once per rules_text.json version (path, mtime, size): every engine
    construction asks, and the prose is large. The stat runs before the read, so
    a file rewritten during the read is picked up by the next call.
    """
    from . import status_text

    path = status_text.RULES_TEXT_PATH.resolve()
    stat = path.stat()
    authority_path = Path(source_root) / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json'
    try:
        astat = authority_path.stat()
        authority_key = (str(authority_path), astat.st_mtime_ns, astat.st_size)
    except OSError:
        authority_key = None
    key = (str(path), stat.st_mtime_ns, stat.st_size, authority_key)
    if key not in _BINDINGS:
        _BINDINGS.clear()
        prose = printed_rules(source_root)
        allowed = _nonfull_ids(source_root)
        if allowed is not None:
            prose = {mid: text for mid, text in prose.items() if mid in allowed}
        _BINDINGS[key] = origin_permissions_from_prose(prose)
    return dict(_BINDINGS[key])


def saved_origin_permissions(events):
    """The creation binding is authoritative; never infer from prose on load."""
    for event in reversed(events):
        kind = event.event_type if hasattr(event, 'event_type') else event['event_type']
        if kind == 'MATCH_CREATED':
            payload = event.payload if hasattr(event, 'payload') else event.get('payload', {})
            if ORIGIN_AUTHORITY in payload:
                permissions = payload[ORIGIN_AUTHORITY]
                if not isinstance(permissions, dict) or any(
                        not isinstance(key, str) or type(value) is not int or value != 0
                        for key, value in permissions.items()):
                    raise ValueError('The saved area origin permissions are invalid.')
                return dict(permissions)
    raise ValueError('This fight has no saved area origin permissions.')


def requires_seen_origin(engine, action):
    """Owner LoS default, with typed/printed permission for an unseen origin.

    Explicit typed requires_seen_origin is authoritative. Text that allows a
    center anywhere within range (e.g. Darkness) keeps that permission. The
    general owner LoS ruling covers point areas whose text is silent about sight.
    """
    typed = action.parameters.get('typed') or {}
    if 'requires_seen_origin' in typed:
        return bool(typed['requires_seen_origin'])
    if typed.get('requires_seen_target') or action.parameters.get('requires_seen_target'):
        return True
    return bool(_binding(engine, ORIGIN_AUTHORITY, saved_origin_permissions).get(typed.get('source'), 1))


def origin_allowed(engine, actor, action, destination):
    """Square sight only; callers also enforce range and line of effect."""
    from .targeting import directional_area_aim
    if directional_area_aim(action):
        return True  # its cell chooses a direction, not a point origin
    from .senses import perceives_cell
    return (not enabled(engine) or not requires_seen_origin(engine, action) or
            perceives_cell(engine, actor, destination))


def preview_engine(engine, actor):
    """Pure knowledge projection; never pass this engine to execution.

    Cached per live state object and actor: every area square of one candidate
    menu asks for the same projection, so it is built once per state.
    """
    if not enabled(engine):
        return engine
    cache = engine.__dict__.setdefault('_cf_preview_views', {})
    key = (id(engine.state), actor.entity_id)
    hit = cache.get(key)
    if hit is not None and hit[0] is engine.state:
        return hit[1]
    from .target_knowledge import actors_for
    view = copy(engine)
    view.state = engine.state.model_copy(update={
        'actors': {other.entity_id: other for other in actors_for(engine, actor)}})
    cache.clear()
    cache[key] = (engine.state, view)
    return view


def record_area_knowledge_policy(engine):
    for event in engine.events:
        if event.event_type == 'MATCH_CREATED':
            event.payload[STAMP] = 1
            event.payload[ORIGIN_AUTHORITY] = bind_origin_permissions(engine.source_root)
            return
