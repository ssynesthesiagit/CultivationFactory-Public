"""Lazy CELL menus shared by the engine, table and automatic controllers.

The default query remains exhaustive. Service menus opt into one placeholder
per action/origin. A placeholder is bound through an ordinary persisted square
choice before paying or resolving the action. Exact-cell intents remain native.
"""

from contextlib import contextmanager
from contextvars import ContextVar

_QUERY = ContextVar('placement_menu_query', default=False)
_RANGE = ContextVar('placement_menu_range', default=None)
_PREVIEW_AIM = ContextVar('placement_menu_preview_aim', default=None)
CHOICE = 'choice:placement_menu.square'


def axes(grid, intent, levels):
    """Exact aims visit one square; on-demand ranges omit impossible coordinates."""
    if intent is None:
        bounded = _RANGE.get()
        frame = getattr(bounded[0], '_shot_geometry', None) if bounded is not None else None
        if (bounded is not None and bounded[0].grid is grid and frame is not None
                and not bounded[2].parameters.get('any_cell')
                and frame['actor_id'] == bounded[1].entity_id
                and frame['action'] is bounded[2]):
            engine, actor, action = bounded
            # Native distance is the minimum Chebyshev distance from the
            # activation volume. Special any_cell queries have no native
            # action frame and conservatively keep their complete axes.
            # Its x/y bounding box is a necessary, never sufficient, range
            # test. Retain every altitude and leave final legality native.
            volume = engine._effect_volume(actor)
            reach = max(0, int(action.range_ft or 0) // grid.square_size_ft)
            xs, ys = [p[0] for p in volume], [p[1] for p in volume]
            return (range(max(0, min(xs) - reach), min(grid.width, max(xs) + reach + 1)),
                    range(max(0, min(ys) - reach), min(grid.height, max(ys) + reach + 1)), levels)
        return range(grid.width), range(grid.height), levels
    pos = intent.destination
    if pos is None or not (0 <= pos.x < grid.width and 0 <= pos.y < grid.height and pos.z in levels):
        return (), (), ()
    return (pos.x,), (pos.y,), (pos.z,)


@contextmanager
def query():
    token = _QUERY.set(True)
    try:
        yield
    finally:
        _QUERY.reset(token)


@contextmanager
def exhaustive():
    """Nested native geometry queries must see concrete rows, in the same knowledge view."""
    token = _QUERY.set(False)
    try:
        yield
    finally:
        _QUERY.reset(token)


def representative(engine, actor, action, candidate, *, intent=None):
    """Return a legal placeholder, or None; absent query preserves enumeration."""
    if not _QUERY.get() or intent is not None:
        return None
    from .action_legality import vetoed as candidate_vetoed
    if candidate_vetoed(engine, actor, candidate, action):
        return None
    root = engine._candidate(candidate.kind, actor, action.source_definition_id,
        action.display_name + ' — choose a square', option_ids=candidate.option_ids,
        metadata={'placement_picker': True,
                  'placement_witness': candidate.destination.model_dump(mode='json')})
    return root


def exact(engine, root, position, *, cache=None):
    """Fresh authoritative candidates at any chosen cell, without menu caches.

    ``cache`` is an optional annotation-pass dictionary. Native identity ignores
    the issuing root and its option set, so several option roots of one ability
    ask the same exact-cell question; one read-only answer serves them all for
    the unchanged state. Execution and explicit aims never pass a cache. The
    cache omits the caller's knowledge view because one annotate() pass uses a
    single view for every root; do not share one cache across views.
    """
    from .gate2_runtime_models import ActionIntent
    from .canonical import canonical_sha256
    cache_key = None
    if cache is not None:
        import json
        origin = root.metadata.get('effect_origin')
        cache_key = (engine.state.state_version, engine.state.event_sequence, root.actor_id,
                     root.source_definition_id, str(root.kind),
                     json.dumps(origin, sort_keys=True, default=str),
                     position.x, position.y, position.z)
        if cache_key in cache:
            return cache[cache_key]
    identity = engine._candidate_identity(root.kind,
        engine.state.actors[root.actor_id], root.source_definition_id, (), position)
    # Preserve the origin sealed into the placeholder identity.
    origin = root.metadata.get('effect_origin')
    if origin:
        identity['effect_origin'] = origin
    cid = 'candidate:' + canonical_sha256(identity)[:24]
    hint = ActionIntent(intent_id='intent:placement-query', candidate_id=cid,
        decision_id=root.decision_id, state_version=root.state_version,
        actor_id=root.actor_id, target_ids=(), destination=position, option_ids=())
    from .action_legality import vetoed as candidate_vetoed
    actor = engine.state.actors[root.actor_id]
    action = engine.action_catalog[root.source_definition_id]
    # The unchanged-state placeholder has already passed the global turn,
    # loadout and action gates. Recheck this action's native costs, geometry and
    # engine cell gates without walking every unrelated action in its catalog.
    found = next((c for c in engine._action_candidates(actor, action, intent=hint)
                  if c.candidate_id == cid and c.destination == position
                  and not candidate_vetoed(engine, actor, c, action)), None)
    if cache_key is not None:
        cache[cache_key] = found
    return found


def cells(engine, root, *, origins=None):
    """Exhaustive legal second-stage choices, including represented altitudes.

    ``origins`` optionally batches roots of the same source; None keeps this
    root alone. Inside a caller's unchanged read-only candidate pass the pass
    is joined with its declared invariant caches; an ordinary picker owns a
    fresh scope. Every action/origin still has its separate geometry frame.
    """
    from .action_legality import action_vetoed, vetoed as candidate_vetoed
    from .read_queries import candidate_pass
    actor = engine.state.actors[root.actor_id]
    action = engine.action_catalog[root.source_definition_id]
    # Full authority is needed only for a picker or a sample miss. Native bulk
    # generation shares action/origin geometry instead of reinitializing it
    # at every cell. Disable only the presentation placeholder, retaining any
    # caller's observed-knowledge scope and the native altitude/range gates.
    token = _QUERY.set(False)
    range_token = _RANGE.set((engine, actor, action))
    try:
        with candidate_pass(engine):
            rows = engine._action_candidates(actor, action)
    finally:
        _RANGE.reset(range_token)
        _QUERY.reset(token)
    origins = (root.metadata.get('effect_origin'),) if origins is None else origins
    # Actor-and-ability vetoes do not vary across this action's squares: ask once.
    blocked = action_vetoed(engine, actor, action)
    for row in rows:
        if (row.destination is not None and row.metadata.get('effect_origin') in origins
                and not candidate_vetoed(engine, actor, row, action, action_blocked=blocked)):
            yield row


def native_rows(engine, candidates):
    """Expand an issued complete observed query for exact presentation scoring.

    Reuses all non-CELL candidates and expands each square-picker root with
    the same exhaustive native geometry/veto path used by the player picker.
    No AI placement sample or recommendation substitutes for a legal square.
    The caller must retain the query's observed-knowledge scope. Terrain is
    scoped exactly as in Gate4 native generation; source-level loadout/cost
    gates already admitted the root. Returns native candidate order, granting
    no cached execution authority.
    """
    from .movement_routes import ordered_candidates
    from .read_queries import candidate_pass
    from . import motion
    actor = engine.state.actors.get(engine.state.current_actor_id)
    rows, roots = [], {}
    for candidate in candidates:
        if candidate.metadata.get('placement_picker'):
            roots.setdefault(candidate.source_definition_id, []).append(candidate)
        else:
            rows.append(candidate)
    with candidate_pass(engine), motion.terrain_for(engine, actor):
        for batch in roots.values():
            # _action_candidates already visits all origins. Expand a source
            # once, rather than regenerate every origin for each root.
            rows.extend(cells(engine, batch[0],
                origins=tuple(root.metadata.get('effect_origin') for root in batch)))
    return ordered_candidates(rows)


def search(engine, root, context, *, budget=None, exact_cache=None):
    """Score a rotating, well-spread sample, then refine the best's neighbors.

    The sample is a ranking heuristic, not the legal choice set. On a miss,
    enumerate the legal set.
    Scores use the ordinary controller unchanged; exhaustive choices remain
    available through cells() and explicit aims through exact().

    ``exact_cache`` is the annotation pass's read-only exact-cell sharing (see
    exact()); None gives every probe its own fresh query. When the caller
    (annotate()) already owns one immutable candidate pass, search joins it, so
    the option roots of every ability share declared pass-invariant perception
    instead of reopening it per root. Nothing survives the pass.

    Optional deterministic work budget (see work_budget) bounds refinement AFTER
    obtaining an admitted seed at a known creature/witness. It never bounds legal enumeration: if no
    seed is admitted, retain the ordinary exhaustive fallback/impossibility
    proof. None preserves the original ordering and results exactly.
    """
    from .gate2_runtime_models import Position
    from .gate4_controller import LocalDeterministicController, _option_sets
    from .candidate_knowledge import query as observed
    actor = engine.state.actors[root.actor_id]
    action = getattr(engine, "action_catalog", {}).get(getattr(root, "source_definition_id", None))
    if action is not None and ((action.parameters.get("typed") or {}).get("area") or action.radius_ft):
        from .relations import relation, ENEMY
        # Ordinary harmful empty areas are already vetoed in probe(). With
        # no perceived/remembered enemy there can be no admissible hit. Avoid
        # rebuilding an exhaustive menu to rediscover that fact. Explicit
        # terrain/setup opt-ins and every cells()/exact() aim remain untouched.
        if (not action.parameters.get("ai_allow_empty_area") and not any(
                a.active and relation(context, actor, a) == ENEMY for a in context.actors)):
            return None
    levels = sorted({0, actor.position.z} | {a.position.z for a in context.actors})
    width, height = engine.grid.width, engine.grid.height
    count = width * height * len(levels)
    phase = engine.state.state_version % count
    indices = {(phase + i * count // min(32, count)) % count for i in range(min(32, count))}
    points = [Position(x=(i // len(levels)) % width,
                       y=i // (len(levels) * width), z=levels[i % len(levels)])
              for i in sorted(indices)]
    points += [a.position for a in sorted(context.actors, key=lambda a: a.entity_id)[:8]]
    points.append(Position.model_validate(root.metadata['placement_witness']))
    controller = LocalDeterministicController()
    from .gate4_controller import _deals_damage
    strike_available = any(_deals_damage(c) for c in context.legal_candidates)
    # Same necessary x/y range bound the lazy range query uses (axes()): a
    # sample or remembered creature square outside the acting volume's box
    # expanded by the printed range cannot be a legal aim, so its exact query
    # can only return no row. This is a filter, never an offer: every point
    # inside the box still goes through the native exact() gate.
    in_bounds = None
    if action is not None and not action.parameters.get('any_cell'):
        volume = engine._effect_volume(actor)
        reach = max(0, int(action.range_ft or 0) // engine.grid.square_size_ft)
        xs = [p[0] for p in volume]
        ys = [p[1] for p in volume]
        box = (min(xs) - reach, max(xs) + reach, min(ys) - reach, max(ys) + reach)
        in_bounds = lambda position: (box[0] <= position.x <= box[1]
                                      and box[2] <= position.y <= box[3])
    seen, scored = set(), []
    shared = next((c.metadata for c in context.legal_candidates if c.candidate_id == root.candidate_id), root.metadata)
    shared = {k: v for k, v in shared.items() if k not in {
        'placement_picker', 'placement_witness', 'placement_evaluation', 'expected_damage',
        'hostiles_in_area', 'empty_area', 'unavoidable_allies_in_area'}}
    def best_row():
        safe = [item for item in scored if item[2].metadata.get('hostiles_in_area')
                and not item[2].metadata.get('unavoidable_allies_in_area')]
        # Equal scores are common (one hostile in the area is worth the same from
        # any square that covers it), so the tie-break decides the recommendation.
        # It is the square itself, never the candidate id: a candidate id is a hash
        # of the decision identity (gate2_engine._candidate_identity embeds
        # decision_id and state_version), so the same board scored at the menu and
        # again at its execution checkpoint ranked the same tied squares in a
        # different order and recommended a different one (CLICKSTATE1: click play
        # and engine play placed the zone on different squares).
        return min(safe or scored, key=lambda item: (
            -item[0], item[2].destination.x, item[2].destination.y, item[2].destination.z))[2] if scored else None
    def probe(point, row=None):
        key = (point.x, point.y, point.z)
        if key in seen or not (0 <= point.x < width and 0 <= point.y < height):
            return
        seen.add(key)
        if row is None:
            if in_bounds is not None and not in_bounds(point):
                return  # outside the printed range: no native aim can exist here
            row = exact(engine, root, point, cache=exact_cache)
        if row is None:
            return
        from .gate2_engine import ai_candidate_vetoed
        action = engine.action_catalog[root.source_definition_id]
        if (ai_candidate_vetoed(engine, actor, row, action)
                or (row.metadata.get('empty_area') and not action.parameters.get('ai_allow_empty_area'))):
            return
        row = row.model_copy(update={'metadata': {**shared, **row.metadata}})
        scores = [controller._score_candidate(context, row, options, strike_available=strike_available)
                  for options in _option_sets(row)]
        scored.append((max(s.total for s in scores), row.candidate_id, row))
    from .read_queries import candidate_pass
    # One immutable ranking query: share only declared pass-invariant facts
    # across sampled aims, exactly as cells()/native_rows() do. Shot geometry
    # still owns each action/origin frame; nothing survives this search or is
    # reused by execution/the next decision. annotate() may already own the pass
    # for every root; candidate_pass joins it instead of reopening it.
    with observed(engine), candidate_pass(engine):
        if budget is not None:
            # Seed each legal root before refining any one root. These are
            # already projected creatures, not hidden battlefield positions.
            for point in [*(a.position for a in context.actors),
                          Position.model_validate(root.metadata['placement_witness'])]:
                probe(point)
        for point in points:
            if scored and budget is not None and not budget.step():
                break
            probe(point)
        if scored:
            best = best_row().destination
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    if budget is not None and not budget.step():
                        break
                    if 0 <= best.x + dx < width and 0 <= best.y + dy < height:
                        probe(Position(x=best.x + dx, y=best.y + dy, z=best.z))
        else:
            for row in cells(engine, root):
                probe(row.destination, row)
                if scored:
                    break  # First usable fallback; ranking need not find a global optimum.
    return best_row()


def annotate(engine, context, *, budget=None):
    """Attach previews, optionally bounding refinement; retain every legal root.

    Budget is transient, defaults to unbounded and never affects cells/exact.
    Each root still obtains an admitted seed or the exhaustive miss proof.
    """
    candidates = []
    # Option roots of one ability ask identical exact-cell questions; share the
    # read-only answers for this pass only. One immutable candidate pass spans
    # every root, so declared pass-invariant perception (who can see whom) is
    # worked out once for the decision instead of once per option.
    from .read_queries import candidate_pass
    exact_cache = {}
    with candidate_pass(engine):
        for root in context.legal_candidates:
            if root.metadata.get('placement_picker'):
                best = search(engine, root, context, budget=budget,
                              exact_cache=exact_cache)
                if best is None:
                    # A completed miss (or an ability-owned impossibility proof)
                    # is not a usable preview. Retain authority for explicit
                    # seats, while the local controller can distinguish AI
                    # admission.
                    candidates.append(root.model_copy(update={'metadata': {
                        **root.metadata, 'placement_ai_unavailable': True}}))
                    continue
                root = root.model_copy(update={'metadata': {**root.metadata,
                    **best.metadata, 'placement_ai_unavailable': False,
                    'placement_evaluation': best.model_dump(mode='json')}})
            candidates.append(root)
    return context.model_copy(update={'legal_candidates': tuple(candidates)})


def context_for_payload(engine, context, payload):
    """Immutably admit a freshly validated legacy exact-cell selection.

    ``target_ids`` and ``option_ids`` default to empty, exactly as
    ActionIntent and gate5_service._intent_from_payload treat them, so a
    submit without ``option_ids`` reaches the caller's stale-candidate
    rejection instead of raising KeyError here.
    """
    if payload.get('destination') is None or any(c.candidate_id == payload.get('candidate_id')
                                                for c in context.legal_candidates):
        return context
    from .gate2_runtime_models import ActionIntent, CandidateKind
    # target_ids/option_ids may be omitted (ActionIntent defaults both to (),
    # and gate5 reads them with .get): a missing key admits no candidate here
    # and the caller raises the stale-intent rejection, instead of a KeyError.
    hint = ActionIntent(intent_id='intent:exact-placement', **{
        **{key: payload[key] for key in ('candidate_id', 'decision_id', 'state_version', 'actor_id', 'destination')},
        'target_ids': payload.get('target_ids') or (), 'option_ids': payload.get('option_ids') or ()})
    # A candidate ID is the hash of its generation identity (kind, actor,
    # source, targets, destination, decision, state version, origin). If no
    # source/kind/origin identity hashes to the payload ID, no candidate
    # query can produce it: return the context unchanged and let the caller
    # raise the stale rejection, instead of running full and projected
    # candidate generation for an ID that was never issued.
    actor = engine.deciding_actor()
    if actor is None or not any(
            engine._identity_matches(hint, kind, actor, source)
            for source in engine.action_sources(actor)
            if engine.action_catalog.get(source) is not None
            for _ in engine._origin_scopes(actor, engine.action_catalog[source])
            for kind in CandidateKind):
        return context
    candidate = next((c for c in engine.candidates_for_intent(hint)
                      if c.candidate_id == hint.candidate_id and
                      engine.action_catalog.get(c.source_definition_id) is not None and
                      engine.action_catalog[c.source_definition_id].target_kind == 'CELL'), None)
    return (context.model_copy(update={'legal_candidates': (*context.legal_candidates, candidate)})
            if candidate is not None else context)


@contextmanager
def bind_preview_aim(executing_intent, bind):
    """Send the chosen Position to bind() during this disposable execution.

    Only this exact execution can bind the aim, including before a later
    reaction pauses the preview. Never mutate an executing/recorded intent:
    its identity and already-written journal PREPARE may depend on its bytes.
    """
    token = _PREVIEW_AIM.set((executing_intent, bind))
    try:
        yield
    finally:
        _PREVIEW_AIM.reset(token)


def resolve(engine, actor, action, root, intent):
    """Bind a placeholder through the existing saved player/model choice path."""
    if not root.metadata.get('placement_picker'):
        if intent.placement_destination is not None:
            raise ValueError('A placement aim requires a square-placement menu choice')
        return root, intent
    from .ext import needle
    from .control_modes import ai_controlled
    from .gate4_context import build_decision_context
    from .gate4_policy import PolicyLibrary
    def policy_for_actor():
        from .gate4_models import LocalControllerPolicy
        document = (getattr(engine, 'placement_policies', {}) or {}).get(actor.entity_id)
        return (LocalControllerPolicy.model_validate(document) if document is not None
                else PolicyLibrary(engine.source_root).for_actor(actor.entity_id)[0])
    if intent.placement_destination is not None:
        from .candidate_knowledge import query as observed
        from contextlib import nullcontext
        with observed(engine) if ai_controlled(engine, actor) else nullcontext():
            chosen = exact(engine, root, intent.placement_destination)
        if chosen is None:
            raise ValueError('The chosen placement square is not legal')
        return chosen, intent.model_copy(update={'destination': chosen.destination})
    # Enumerate only the selected ability, on demand, for every seat. Automatic
    # scoring orders this complete set; it never becomes the choice authority.
    from .candidate_knowledge import query as observed
    from contextlib import nullcontext
    with observed(engine) if ai_controlled(engine, actor) else nullcontext():
        rows = list(cells(engine, root))
    by_id = {needle.cell_id(c.destination, include_altitude=True): c for c in rows}
    if not by_id:
        raise ValueError('No legal placement remains for this action')
    preferred = []
    if rows:
        policy = policy_for_actor()
        # A recommendation uses only this creature's knowledge. Keep its full
        # observed menu for tactical comparisons (such as available strikes),
        # but score only the selected ability, without annotating every root.
        # This checkpoint runs after INTENT_ACCEPTED and any activation
        # reactions; a saved-state menu does not describe this observed state.
        # The complete by_id set above remains the square-choice authority.
        with query(), observed(engine):
            prepared = engine.legal_candidates()
        context = build_decision_context(engine, policy, for_ai=True,
                                         prepared_candidates=prepared, placement_previews=False)
        best = search(engine, root, context)
        if best is not None:
            preferred = [needle.cell_id(best.destination, include_altitude=True)]
        else:
            # LOCAL_AUTO has no explicit second-stage decision source. Its
            # reaction controller otherwise selects the first option even
            # with an empty Needle fallback. Explicit aims above and other
            # seats' complete journaled square choices retain their authority.
            modes = getattr(engine, 'typed_control_modes', {}) or {}
            mode = modes.get(actor.owner_id) or modes.get(actor.entity_id)
            if mode == 'LOCAL_AUTO':
                raise ValueError('Choose a legal square to use this action')
    selected = needle.ask(engine, intent, 'placement:' + intent.intent_id, actor,
        CHOICE, list(by_id), name=action.display_name,
        space_areas=area_previews(engine, actor, action, rows),
        preferred=preferred,
        labels={key: f'Square {row.destination.x}, {row.destination.y}' +
                (f', {row.destination.z * 5} feet above ground' if row.destination.z else ', at ground level')
                + (f' — {row.display_name.split(" — ", 1)[1]}' if ' — ' in row.display_name else '')
                for key, row in by_id.items()},
        prompt=f'Choose a square for {actor.display_name} to use {action.display_name}.',
        prompt_context={'source_definition_id': action.source_definition_id,
                        'action_name': action.display_name, 'affected_id': actor.entity_id})
    if not selected:
        raise ValueError('Choose a legal square to use this action')
    chosen = by_id[selected[0]]
    preview = _PREVIEW_AIM.get()
    if preview is not None and preview[0] is intent:
        preview[1](chosen.destination)
    return chosen, intent.model_copy(update={'destination': chosen.destination})


# Presentation of the engine's general lazy square-placement checkpoint.
def area_previews(engine, actor, action, rows):
    """Native footprints for the selected lazy action only, at its paused origin.

    Used by placement_menu.resolve; the eager root menu stays geometry-free.
    This is display data, never a source of legal aims or AI creature knowledge.
    """
    from .action_geometry import activate, point
    from .typed_executor import area_cells
    from .zones import wall_cells_for
    from .ext.needle import cell_id

    area = (action.parameters.get('typed') or {}).get('area') or {}
    if not area.get('size_ft'):
        return {}
    previews = {}
    for row in rows:
        if row.area is None:
            continue
        # resolve() runs before execution activates the selected origin. Scope
        # each native row explicitly, so relayed cones/lines start there too.
        with activate(engine, actor, action.source_definition_id, row.metadata.get('effect_origin')):
            cells = (wall_cells_for(engine, actor, row.destination, int(area['size_ft']),
                                    int(area.get('thick_ft') or 5)) if area.get('shape') == 'wall'
                     else area_cells(engine, point(engine, actor), row.destination, area))
        previews[cell_id(row.destination, include_altitude=True)] = [
            cell.model_dump(mode='json') for cell in cells]
    return previews


def choice_options(engine, intent, checkpoint, reactor_id, choice_id, context):
    from .ext.needle import option_spec
    return option_spec(choice_id, context, CHOICE)


def map_pick(engine, choice, context):
    if context.get('reaction_source_id') == CHOICE:
        import json
        areas = json.loads((context.get('choice_trigger') or {}).get('space_areas') or '{}')
        ids = {option['id'] for option in choice.get('options') or []}
        trigger = context.get('choice_trigger') or {}
        action = engine.action_catalog.get(trigger.get('source_definition_id'))
        label = trigger.get('action_name') or 'This ability'
        return {'prompt': (action.parameters.get('placement_prompt') if action else None)
                         or f'{label}: choose a square.',
                'instruction': 'Click any highlighted legal square for this ability.',
                'areas': {key: value for key, value in areas.items() if key in ids}}
    return None
