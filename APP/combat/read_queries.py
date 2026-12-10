"""Call-local memoization for pure targeting and perception queries.

Shared by target_knowledge, targeting, senses, zones, area_safety previews and flight route searches.
An outer pure query
owns the frame; nested queries on the same engine share it. Nothing survives
the outer call, including exceptions. Execution, reactions and later candidate
queries never inherit answers from an earlier call. Providers must obey the
existing pure-query contract (no state/input mutations during a query).
"""
from contextvars import ContextVar
from contextlib import contextmanager
from functools import wraps

_FRAME = ContextVar('combat_read_queries', default=None)
_PASS = ContextVar('combat_enumeration_queries', default=None)
_PRESENTATION = ContextVar('combat_presentation_queries', default=None)
_SHARING_OFF = ContextVar('combat_sharing_off', default=False)
_FILES = ContextVar('combat_file_snapshot_scope', default=None)
_OBSERVATION = ContextVar('combat_observation_view', default=None)


@contextmanager
def observation_view(actor_id, permitted):
    """Name the observation view pure answers are being asked in.

    A decision pass now spans the knowledge-only AI projection and the live
    roster (gate5 enumeration, then the context and the AI-only veto). The
    projected inputs already separate most keys, but a query keyed only by the
    unchanged state and catalog -- a plug-in area list, a light source scan --
    would otherwise answer a knowledge view from a full-view entry, or the
    other way round. Every pass-wide answer therefore carries this token, so an
    entry is reused only inside one view. ``permitted`` is candidate_knowledge's
    prospective target cap (None keeps the creature's own knowledge) and
    ``actor_id`` names whose eyes are being asked: two creatures with the same
    cap still project different rosters.
    """
    token = _OBSERVATION.set((actor_id, permitted))
    try:
        yield
    finally:
        _OBSERVATION.reset(token)


def observation_scope():
    """The active observation view token, or None for the live full roster."""
    return _OBSERVATION.get()


@contextmanager
def sharing_off():
    """Run every sharing layer off: no primitive returns a stored value.

    Clears any frame already open for the duration and stops new frames opening.
    Because the switch is read where a frame opens, a consumer that bound a
    primitive at import time (``from .read_queries import memo``) obeys it too:
    ``memo`` finds no frame, ``enumeration_cache`` returns None and
    ``file_snapshot`` reads afresh. Used to compare one decision with and
    without sharing; never wraps execution or a recorded choice.
    """
    off = _SHARING_OFF.set(True)
    files = _FILES.set(None)
    frame = _FRAME.set(None)
    pass_token = _PASS.set(None)
    presentation = _PRESENTATION.set(None)
    try:
        yield
    finally:
        _PRESENTATION.reset(presentation)
        _PASS.reset(pass_token)
        _FRAME.reset(frame)
        _FILES.reset(files)
        _SHARING_OFF.reset(off)


@contextmanager
def presentation_pass(engine):
    """Share pure answers during one read-only snapshot projection.

    The caller must keep state, actors, catalog and map unchanged. Never wrap
    candidate generation, execution or speculative positions with this scope.
    Nothing survives the projection or an exception; other engines are isolated.
    Existing pure-query callers outside this explicit scope are unchanged.
    """
    if _SHARING_OFF.get():
        yield
        return
    owner = _PRESENTATION.set(engine)
    try:
        frame = _FRAME.get()
        if frame is not None and frame[0] is engine and not frame[2]:
            yield
            return
        token = _FRAME.set((engine, {}, False))
        try:
            yield
        finally:
            _FRAME.reset(token)
    finally:
        _PRESENTATION.reset(owner)


def presentation_active(engine):
    """Whether this exact engine owns the explicit immutable presentation scope."""
    return _PRESENTATION.get() is engine


def presentation_memo(engine, key, compute):
    """Memoize immutable geometry only inside an explicit presentation pass.

    Used by zone membership and terrain rays. Native AI, execution, candidate
    enumeration and ordinary pure calls retain their existing query lifetimes.
    """
    return memo(engine, key, compute) if presentation_active(engine) else compute()


def presentation_grid_memo(grid, key, compute):
    """The same opt-in seam for geometry APIs that receive a grid, not an engine."""
    engine = _PRESENTATION.get()
    if engine is None or getattr(engine, 'grid', None) is not grid:
        return compute()
    return presentation_memo(engine, ('grid', id(grid), key), lambda: (grid, compute()))[1]


@contextmanager
def read_frame(engine):
    """Open one read-only memo frame for a multi-step pure query.

    Use when one query visits many projected positions of the same creature
    (for example every flight route endpoint) and must share facts that do not
    depend on the position, such as condition rows or flight grants. A caller
    already inside a plain frame for this engine keeps it; a candidate pass'
    shot-scoped frame is not reused. Nothing survives the block.
    """
    if _SHARING_OFF.get():
        yield
        return
    frame = _FRAME.get()
    if frame is not None and frame[0] is engine and not frame[2]:
        yield
        return
    token = _FRAME.set((engine, {}, False))
    try:
        yield
    finally:
        _FRAME.reset(token)


@contextmanager
def fresh_reads():
    """Run a query outside every memo and candidate-pass frame.

    For reading a prior state (for example the Speed a pool was granted under):
    a live reading memoised earlier in an open frame must not be returned, and
    the prior reading must not be cached for a later live read. Nothing is kept.
    Unlike sharing_off, a frame may open again inside the block, so this is the
    wrong tool for comparing one decision with and without sharing.
    """
    frame_token = _FRAME.set(None)
    pass_token = _PASS.set(None)
    try:
        yield
    finally:
        _PASS.reset(pass_token)
        _FRAME.reset(frame_token)


def _anchor(engine):
    """What a pass was opened on: the state and catalog objects and the state's revision.

    The objects themselves are held (not their ids), so a replaced state or
    catalog can never alias the one a pass was opened on.
    """
    state = getattr(engine, 'state', None)
    return (state, getattr(engine, 'action_catalog', None),
            getattr(state, 'state_version', None), getattr(state, 'event_sequence', None))


def _joinable(frame, engine):
    """Whether an open pass belongs to this engine on the very state it was opened on."""
    if frame is None or frame[0] is not engine or frame[3] is None:
        return False
    state, catalog, version, sequence = frame[3]
    current = getattr(engine, 'state', None)
    return (current is state and getattr(engine, 'action_catalog', None) is catalog
            and getattr(current, 'state_version', None) == version
            and getattr(current, 'event_sequence', None) == sequence)


@contextmanager
def candidate_pass(engine):
    """Scope one read-only decision pass: enumeration, AI context and choice.

    Re-entrant: a nested candidate_pass on the same engine, state object,
    catalog object, state_version and event_sequence joins the open pass and
    shares its caches (action_legality.observe, Gate4 legal_candidates, the
    service's decision scope in gate5_service, placement annotate/search,
    movement enumeration and flight_decision._assess all open one). Any other
    engine (a query copy, a projection) or any changed revision opens a fresh
    nested pass, exactly as before, and the outer one resumes afterwards. The
    caches are discarded when the outermost pass exits or raises; nothing
    reaches execution or saved state.
    Only queries inside a shot_geometry action/origin frame share memo answers;
    setup/loadout/terrain phases outside those frames remain independent.
    Explicit invariant_memo/file_snapshot consumers have separate pass-wide
    caches and must obey their narrower invariant-input contracts.
    Never wrap execution or keep this scope across a recorded choice.
    """
    if _SHARING_OFF.get():
        yield
        return
    outer = _PASS.get()
    if _joinable(outer, engine):
        if _FRAME.get() is outer[4]:
            yield
            return
        # Joined from inside another frame (a pure call or read_frame): use the
        # pass' own shot-scoped frame, as a fresh nested pass would.
        token = _FRAME.set(outer[4])
        try:
            yield
        finally:
            _FRAME.reset(token)
        return
    frame = (engine, {}, True)
    token = _FRAME.set(frame)
    pass_token = _PASS.set((engine, {}, {}, _anchor(engine), frame))
    try:
        yield
    finally:
        _PASS.reset(pass_token)
        _FRAME.reset(token)


@contextmanager
def projected_pass(engine, projection):
    """Give a pure engine projection its own cache within the caller's pass.

    Area-safety previews reuse one knowledge projection across placements.
    Its invariant queries cannot borrow the real engine's answers, but must
    not lose enumeration scope simply because the projection has a different
    identity. Keep a separate child frame for that exact object, owned by the
    outer pass; revisions still invalidate it via enumeration_cache. Without
    an outer pass this is inert. Never use this around execution/mutation.
    """
    frame = _PASS.get()
    cache = enumeration_cache(engine)
    if projection is engine or cache is None:
        yield
        return
    key = ('projected_pass', id(projection))
    # No anchor: a candidate_pass on the projection itself never joins this child.
    child = cache.setdefault(key, (projection, {}, frame[2], None, None))
    token = _PASS.set(child)
    try:
        yield
    finally:
        _PASS.reset(token)


def enumeration_cache(engine):
    """Transient cache for declared enumeration-invariant queries, or None.

    Unlike memo(), this spans action/origin frames. Consumers MUST be pure and
    include every temporarily projected input in their key, or depend only on
    unchanged catalog/map objects. Recorded changes and state replacement clear
    the cache. Unrecorded edits are observed by the next pass. No cache survives
    a menu, exception, transaction, reload, or crosses engine/preview identities.
    """
    frame = _PASS.get()
    if frame is None or frame[0] is not engine:
        return None
    state = engine.state
    revision = (id(state), state.state_version, state.event_sequence,
                id(engine.action_catalog))
    cache = frame[1]
    if cache.get('revision') != revision:
        cache.clear()
        cache['revision'] = revision
        # Retain identity-keyed inputs until invalidation: replacement followed
        # by collection must not let Python recycle a cached state/catalog ID.
        cache['state'] = state
        cache['catalog'] = engine.action_catalog
    return cache


def invariant_memo(engine, key, compute, *, observation=True):
    """Memoize one explicitly invariant query within candidate_pass only.

    The answer is scoped to the observation view it was asked in (see
    observation_view), unless the caller proves it cannot depend on that view
    (``observation=False``: the catalog index, typed rules and file snapshots
    read unchanged saved state or editable files, never a projected roster).
    Never caches errors. Mutable results are private to the pure pass; consumers
    must copy containers before exposing them or use immutable query results.
    """
    cache = enumeration_cache(engine)
    if cache is None:
        return compute()
    if observation:
        key = (_OBSERVATION.get(), key)
    if key not in cache:
        cache[key] = compute()
    return cache[key]


def shared_query(engine, key, compute, *, refs=()):
    """Share one pure answer across a candidate pass, else within the pure frame.

    Some facts (Speed, flight capability, zone membership) do not depend on the
    action or origin frame at all, but candidate enumeration asks them for every
    square and every option root. Inside a candidate pass this uses the
    pass-wide invariant cache; otherwise it uses the ordinary ``memo`` frame, and
    with neither it simply computes. Consumers must include every projected
    input in ``key`` and pass any projected objects in ``refs``.
    """
    if enumeration_cache(engine) is not None:
        return invariant_query(engine, key, compute, refs=refs)
    return memo(engine, key, compute)


def invariant_query(engine, key, compute, *, refs=()):
    """Share one pure answer across every action/origin frame in a candidate pass.

    ``invariant_memo`` is enough when a query depends only on saved state and the
    catalog. Perception also depends on which creature objects are projected
    where, so callers pass those objects in ``refs`` and include their projected
    positions and identity in ``key``. Holding the objects keeps a short-lived
    projection's identity from being recycled inside the pass. Outside a
    candidate pass, or after a recorded state change, the query computes afresh.
    Consumers must be pure and must name every projected input in ``key``.
    The answer is also scoped to the observation view it was asked in: an entry
    computed for the full roster is never handed to a knowledge-only view.
    """
    cache = enumeration_cache(engine)
    if cache is None:
        return compute()
    for obj in refs:
        cache.setdefault(('invariant_ref', id(obj)), obj)
    key = (_OBSERVATION.get(), key)
    if key not in cache:
        cache[key] = compute()
    return cache[key]


@contextmanager
def file_snapshot_scope():
    """Let ``file_snapshot`` read each editable source once for a whole request.

    Entered around one fight setup (gate5_service.create_factory_match) and one
    table request (tabletop_service); neither is a candidate pass, yet both ask
    the same rules files thousands of times. Inside, each key is computed once
    and shared, also across the passes the request opens; a nested scope reuses
    the outer one. Nothing outlives the scope or an exception, so an edit made
    afterwards is seen by the next read. Inert under ``sharing_off``, which also
    hides an open scope. Only source files belong here, never fight state.
    """
    if _SHARING_OFF.get() or _FILES.get() is not None:
        yield
        return
    token = _FILES.set({})
    try:
        yield
    finally:
        _FILES.reset(token)


def file_snapshot(key, compute):
    """Read editable source once per file_snapshot_scope, enumeration or presentation.

    Outside every explicit scope the reader retains its file-change checks.
    Files cannot change the rules halfway through a single menu. Path identity
    belongs in the key so isolated fixtures and changed reader paths stay apart.
    """
    files = _FILES.get()
    if files is not None:
        if key not in files:
            files[key] = compute()
        return files[key]
    frame = _PASS.get()
    if frame is None:
        engine = _PRESENTATION.get()
        if engine is not None:
            return presentation_memo(engine, ('file_snapshot', key), compute)
        return compute()
    cache = frame[2]
    if key not in cache:
        cache[key] = compute()
    return cache[key]


def pure(function):
    """Give one synchronous pure query a fresh, context-local memo frame."""
    @wraps(function)
    def query(engine, *args, **kwargs):
        frame = _FRAME.get()
        if (frame is not None and frame[0] is engine
                and (not frame[2] or getattr(engine, '_shot_geometry', None) is not None)):
            return function(engine, *args, **kwargs)
        if _SHARING_OFF.get():
            return function(engine, *args, **kwargs)
        token = _FRAME.set((engine, {}, False))
        try:
            return function(engine, *args, **kwargs)
        finally:
            _FRAME.reset(token)
    return query


def memo(engine, key, compute):
    """Reuse a derived value only inside an active pure call on this engine.

    Keys include the queried actor objects, not just IDs: projected footprints
    with the same ID are different inputs. Mutable containers must be copied
    by the consumer before handing them to its caller.
    """
    frame = _FRAME.get()
    if frame is None or frame[0] is not engine:
        return compute()
    cache = frame[1]
    state = getattr(engine, 'state', None)
    key = (getattr(state, 'state_version', None), getattr(state, 'event_sequence', None), key)
    if frame[2]:
        shot = getattr(engine, '_shot_geometry', None)
        if shot is None:
            return compute()
        # The engine creates a fresh shot frame for every action/origin. Hold
        # it alive to prevent id recycling, and invalidate on recorded changes.
        cache.setdefault(('shot_frame', id(shot)), shot)
        key = (id(shot), key)
    if key not in cache:
        cache[key] = compute()
    return cache[key]
