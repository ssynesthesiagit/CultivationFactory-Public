"""Lazy CELL menus shared by the engine, table and automatic controllers.

The default query remains exhaustive. Service menus opt into one placeholder
per action/origin. A placeholder is bound through an ordinary persisted square
choice before paying or resolving the action. Exact-cell intents remain native.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from .gate2_runtime_models import ActionIntent, Position
from .canonical import canonical_sha256
from .action_legality import action_vetoed, target_vetoed, square_vetoed, vetoed as candidate_vetoed
from .effect_rows import walk_effects
import json

_QUERY = ContextVar('placement_menu_query', default=False)
_RANGE = ContextVar('placement_menu_range', default=None)
_SQUARES = ContextVar('placement_menu_squares', default=None)
_PREVIEW_AIM = ContextVar('placement_menu_preview_aim', default=None)
_FOES_ONLY = ContextVar('placement_menu_foes_only', default=False)
CHOICE = 'choice:placement_menu.square'


def foes_only():
    """Whether a square asked about now is of no use when its area catches no enemy (see search())."""
    return _FOES_ONLY.get()


@contextmanager
def _searching(action):
    parameters = action.parameters if action is not None else {}
    may_stand_empty = (action is None or not parameters.get('ai_empty_area_filter', True)
                       or ((parameters.get('typed') or {}).get('zone_spec') or {}).get('wall'))  # effect_cover.tactical
    token = _FOES_ONLY.set(not may_stand_empty)
    try:
        yield
    finally:
        _FOES_ONLY.reset(token)


@contextmanager
def aiming(engine, actor, action):
    """The native square loop draws its range from the current effect origin."""
    token = _RANGE.set((engine, actor, action))
    try:
        yield
    finally:
        _RANGE.reset(token)


def axes(grid, intent, levels):
    """An exact aim visits one square. An any_cell menu visits the whole board."""
    if intent is None:
        return range(grid.width), range(grid.height), levels
    pos = intent.destination
    if pos is None or not (0 <= pos.x < grid.width and 0 <= pos.y < grid.height and pos.z in levels):
        return (), (), ()
    return (pos.x,), (pos.y,), (pos.z,)


def _bounds(grid, volume, action):
    """The effect volume's box expanded by range. Exact volume distance stays a native gate."""
    reach = max(0, int(action.range_ft or 0) // grid.square_size_ft)
    xs, ys = [p[0] for p in volume], [p[1] for p in volume]
    return (range(max(0, min(xs) - reach), min(grid.width, max(xs) + reach + 1)),
            range(max(0, min(ys) - reach), min(grid.height, max(ys) + reach + 1)))


def _possible_hits(engine, actor, action, sample):
    """Only for AI probes that discard misses. Test the shape before sight, cover and risk.

    Use the preview's observed volumes. Obstacles and recipient rules can only narrow the shape.
    """
    from .action_geometry import point
    from .area_knowledge import preview_engine
    from .candidate_knowledge import roster
    from .relations import relation, ENEMY
    from .spatial_areas import actor_positions
    from .typed_executor import _in_shape
    area = (action.parameters.get('typed') or {}).get('area') or {}
    if (action.resolution_kind != 'TYPED' or not area.get('size_ft') or area.get('shape') == 'wall'
            or 'cell_placement' in action.parameters or not action.parameters.get('ai_empty_area_filter', True)):
        return sample
    view = preview_engine(engine, actor)
    vertex = point(view, actor)
    cells = [cell for other in roster(engine) if other.active and relation(view, actor, other) == ENEMY
             for cell in actor_positions(view, other)]
    return [aim for aim in sample if any(map(_in_shape(view, vertex, aim, area), cells))]


def squares(grid, intent, levels):
    """The chosen square, a sample, or rows in map order until the menu finds a witness."""
    asked, bound = _SQUARES.get(), _RANGE.get()
    if intent is None and asked is not None:
        sample = [position for position in asked if position.z in levels]
        if bound and foes_only():
            return _possible_hits(*bound, sample)
        return sample
    if intent is not None or bound is None:
        xs, ys, zs = axes(grid, intent, levels)
        return (Position(x=x, y=y, z=z) for y in ys for x in xs for z in zs)
    engine, actor, action = bound
    volume = engine._effect_volume(actor)
    xs, ys = _bounds(grid, volume, action)
    if _QUERY.get():
        if action.parameters.get('object_area') and not engine.state.objects:
            return ()
        ground = ((action.parameters.get('typed') or {}).get('area') or {}).get('on_own')
        if ground and action.radius_ft is not None:
            from .zones import owned
            # Only the columns of the caster's field can witness this menu.
            columns = {(c.y, c.x) for zone in owned(engine, actor, ground) for c in zone.affected_cells}
            return (Position(x=x, y=y, z=z) for y, x in sorted(columns) if x in xs and y in ys for z in levels)
    # The native loop already checks sight and line of effect. A menu often
    # stops at its first legal square, so never probe the rest of its row.
    return (Position(x=x, y=y, z=z) for y in ys for x in xs for z in levels)


@contextmanager
def only_at(positions):
    """The native square loop looks at these squares alone."""
    token = _SQUARES.set(positions)
    try:
        yield
    finally:
        _SQUARES.reset(token)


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


# What an area leaves where it is aimed, or brings there: its height counts, whomever it strikes.
_PLACED = {'zone', 'summon', 'bound_object', 'terrain_patch', 'linger_area', 'move_to_aim', 'teleport'}


def reaching(action, rows):
    """An aim at a square is an aim at whoever is there, however high: the heights of one square that strike the same
    creatures are one aim, and one that strikes nobody is none where another strikes somebody."""
    typed = action.parameters.get('typed') or {}
    if not (typed.get('area') or {}).get('size_ft') or any(row.get('type') in _PLACED for row in walk_effects(typed.get('effects'))):
        return rows
    aims = {}
    for row in rows:
        aims.setdefault((_spot(row.destination)[:2], tuple(row.metadata.get('creatures_in_area') or ())), row)
    struck = {square for square, caught in aims if caught}
    return [row for (square, caught), row in aims.items() if caught or square not in struck]


def representative(engine, actor, action, candidate, *, intent=None):
    """Stop a menu search at a legal placeholder or a refusal common to all squares."""
    if not _QUERY.get() or intent is not None:
        return None
    # Every square has the same target ids and area flag. Keep one real row for the
    # normal filter to reject and explain when none of them can pass.
    if action_vetoed(engine, actor, action) or target_vetoed(engine, actor, candidate, action):
        return candidate
    if action.parameters.get('wall_attack'):
        from .effect_cover import stats
        from .zones import typed_zones
        from .read_queries import shared_query
        # Without an attackable section every square has the same refusal.
        if not shared_query(engine, ('attackable_wall',), lambda: any(stats(z) for z in typed_zones(engine))):
            return candidate
    if square_vetoed(engine, actor, candidate, action):
        return None
    return engine._candidate(candidate.kind, actor, action.source_definition_id,
        action.display_name + ' — choose a square', option_ids=candidate.option_ids,
        metadata={'placement_picker': True,
                  'placement_witness': candidate.destination.model_dump(mode='json')})


def exact(engine, root, position):
    """The fresh, authoritative candidate at one chosen square, or None."""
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
    actor = engine.state.actors[root.actor_id]
    action = engine.action_catalog[root.source_definition_id]
    # The unchanged-state placeholder has already passed the global turn,
    # loadout and action gates. Recheck this action's native costs, geometry and
    # engine cell gates without walking every unrelated action in its catalog.
    return next((c for c in engine._action_candidates(actor, action, intent=hint)
                 if c.candidate_id == cid and c.destination == position
                 and not candidate_vetoed(engine, actor, c, action)), None)


def _spot(position):
    return position.x, position.y, position.z


def _origin(candidate):
    return json.dumps(candidate.metadata.get('effect_origin'), sort_keys=True, default=str)


def _rows_at(engine, root, points, held):
    """{square: legal row} of this placeholder at the points. ``held`` keeps every ability's rows for one read-only pass:
    the roots of one ability (its options, its origins) ask about the same squares."""
    asked, found = held.setdefault(root.source_definition_id, (set(), {}))
    fresh = [point for point in points if _spot(point) not in asked]
    if fresh:
        asked.update(map(_spot, fresh))
        for row in cells(engine, root, squares=fresh):
            found[_origin(row), _spot(row.destination)] = row
    origin = _origin(root)
    return {_spot(point): found.get((origin, _spot(point))) for point in points}


def cells(engine, root, *, squares=None):
    """Exhaustive legal second-stage choices, including represented altitudes.

    ``squares`` asks about these squares only, from every origin of the ability; None is every square from this
    root's origin. Inside a caller's unchanged read-only candidate pass the pass
    is joined with its declared invariant caches; an ordinary picker owns a
    fresh scope. Every action/origin still has its separate geometry frame.
    """
    from .read_queries import candidate_pass
    actor = engine.state.actors[root.actor_id]
    action = engine.action_catalog[root.source_definition_id]
    # Full authority is needed only for a picker or a sample miss. Native bulk
    # generation shares action/origin geometry instead of reinitializing it
    # at every cell. Disable only the presentation placeholder, retaining any
    # caller's observed-knowledge scope and the native altitude/range gates.
    token = _QUERY.set(False)
    squares_token = _SQUARES.set(squares)
    try:
        with candidate_pass(engine):
            rows = engine._action_candidates(actor, action)
    finally:
        _SQUARES.reset(squares_token)
        _QUERY.reset(token)
    origin = root.metadata.get('effect_origin')
    # Actor-and-ability vetoes do not vary across this action's squares: ask once.
    blocked = action_vetoed(engine, actor, action)
    for row in rows:
        if (row.destination is not None and (squares is not None or row.metadata.get('effect_origin') == origin)
                and not candidate_vetoed(engine, actor, row, action, action_blocked=blocked)):
            yield row


def search(engine, root, context, *, budget=None, held=None):
    """Score every known creature's square and a rotating, well-spread sample, then the best one's neighbours.

    The sample is a ranking heuristic, not the legal choice set: an area that
    catches nothing from any of these squares is not worth using this turn.
    Scores use the ordinary controller unchanged; exhaustive choices remain
    available through cells() and explicit aims through exact().

    ``held`` are the rows annotate()'s one read-only pass has already looked up (see _rows_at); the option roots of an
    ability ask about the same squares.

    Optional deterministic work budget (see work_budget) bounds the search after
    the known creatures' squares; it never bounds the legal choices.
    """
    from .gate4_controller import LocalDeterministicController, _option_sets
    from .candidate_knowledge import query as observed
    actor = engine.state.actors[root.actor_id]
    action = getattr(engine, "action_catalog", {}).get(getattr(root, "source_definition_id", None))
    # Native any_cell offers mark every square empty unless the ability opts out.
    # probe() discards all of them without scoring or spending the work budget.
    if (action is not None and action.parameters.get('any_cell') and action.resolution_kind == 'TYPED'
            and action.parameters.get('ai_empty_area_filter', True)):
        return None
    if action is not None and ((action.parameters.get("typed") or {}).get("area") or action.radius_ft):
        from .relations import relation, ENEMY
        # Ordinary harmful empty areas are already passed over in probe(). With
        # no perceived/remembered enemy there can be no admissible hit. Avoid
        # rebuilding an exhaustive menu to rediscover that fact. Explicit
        # terrain/setup opt-ins and every cells()/exact() aim remain untouched.
        if not any(a.active and relation(context, actor, a) == ENEMY for a in context.actors):
            return None
    levels = sorted({0, actor.position.z} | {a.position.z for a in context.actors})
    width, height = engine.grid.width, engine.grid.height
    count = width * height * len(levels)
    phase = engine.state.state_version % count
    indices = {(phase + i * count // min(32, count)) % count for i in range(min(32, count))}
    points = [Position(x=(i // len(levels)) % width,
                       y=i // (len(levels) * width), z=levels[i % len(levels)])
              for i in sorted(indices)]
    ground = action and ((action.parameters.get('typed') or {}).get('area') or {}).get('on_own')
    if ground:  # aimed only at a field of its own: nothing else is worth looking at
        from .zones import owned
        points = [Position(x=c.x, y=c.y, z=z) for zone in owned(engine, actor, ground) for c in zone.affected_cells for z in levels]
    controller = LocalDeterministicController()
    from .gate4_controller import _deals_damage
    strike_available = any(_deals_damage(c) for c in context.legal_candidates)
    xs, ys = range(width), range(height)
    if action is not None and not action.parameters.get('any_cell'):
        xs, ys = _bounds(engine.grid, engine._effect_volume(actor), action)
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
        # different order and recommended a different one (click play
        # and engine play placed the zone on different squares).
        return min(safe or scored, key=lambda item: (
            -item[0], item[2].destination.x, item[2].destination.y, item[2].destination.z))[2] if scored else None
    held = {} if held is None else held
    def probe(points, *, bounded=True):
        """Score the squares not looked at yet; the squares of a bounded look are weighed while the budget lasts."""
        points = [p for p in points if 0 <= p.x < width and 0 <= p.y < height]
        bounded = bounded and budget is not None
        # Once a score exists, the remaining checkpoints bound the exact
        # prefix we can inspect, including repeats and out-of-range aims.
        if bounded and scored:
            points = points[:budget.left]
        new = [p for p in points if _spot(p) not in seen and p.x in xs and p.y in ys]
        rows = _rows_at(engine, root, new, held)
        for point in points:
            if bounded and scored and not budget.step():
                return
            row = None if _spot(point) in seen else rows.get(_spot(point))
            seen.add(_spot(point))
            if row is None or row.metadata.get('empty_area') or ai_candidate_vetoed(engine, actor, row, action):
                continue
            row = row.model_copy(update={'metadata': {**shared, **row.metadata}})
            # What an area does to its enemies counts for each one caught, as its damage already does.
            each = row.model_copy(update={'metadata': {**row.metadata, 'rider_utility': row.metadata.get('rider_utility', 0) * max(1, row.metadata.get('hostiles_in_area', 0))}})
            scores = [controller._score_candidate(context, each, options, strike_available=strike_available)
                      for options in _option_sets(row)]
            scored.append((max(s.total for s in scores), row.candidate_id, row))
    from . import field_pickups
    from .gate2_engine import ai_candidate_vetoed
    from .read_queries import candidate_pass
    # One immutable ranking query: share only declared pass-invariant facts
    # across sampled aims, exactly as cells()/native_rows() do. Shot geometry
    # still owns each action/origin frame; nothing survives this search or is
    # reused by execution/the next decision. annotate() may already own the pass
    # for every root; candidate_pass joins it instead of reopening it.
    with observed(engine), candidate_pass(engine), _searching(action):
        # These are already projected creatures, not hidden battlefield positions.
        probe([*(a.position for a in context.actors), *field_pickups.aims(actor, action),
               Position.model_validate(root.metadata['placement_witness'])], bounded=False)
        probe(points)
        if scored:
            best = best_row().destination
            probe([Position(x=best.x + dx, y=best.y + dy, z=best.z) for dy in range(-2, 3) for dx in range(-2, 3)
                   if best.x + dx >= 0 and best.y + dy >= 0])
    return best_row()


def annotate(engine, context, *, budget=None):
    """Attach previews, optionally bounding refinement; retain every legal root.

    Budget is transient, defaults to unbounded and never affects cells/exact.
    Every root is still tried at each known creature's square.
    """
    candidates = []
    # Option roots of one ability ask about the same squares; share the
    # read-only rows for this pass only. One immutable candidate pass spans
    # every root, so declared pass-invariant perception (who can see whom) is
    # worked out once for the decision instead of once per option.
    from .read_queries import candidate_pass
    held = {}
    with candidate_pass(engine):
        for root in context.legal_candidates:
            if root.metadata.get('placement_picker'):
                best = search(engine, root, context, budget=budget,
                              held=held)
                if best is None:
                    # A miss is not a usable preview. Retain authority for explicit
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
    if not root.metadata.get('placement_picker') and intent.placement_destination is None:
        return root, intent
    from . import needle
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
    from .gate2_engine import whereabouts

    def reached(row):
        names = [engine.state.actors[who].display_name for who in row.metadata.get('creatures_in_area') or ()]
        return f": reaches {', '.join(names)}" if names else ''
    selected = needle.ask(engine, intent, 'placement:' + intent.intent_id, actor,
        CHOICE, list(by_id), name=action.display_name,
        space_areas=area_previews(engine, actor, action, rows),
        preferred=preferred,
        labels={key: whereabouts(actor, row.destination).capitalize() + reached(row)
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
    from .area_projection import cells as area_cells
    from .zones import wall_cells_for
    from .needle import cell_id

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


def map_pick(engine, choice, context):
    if context.get('reaction_source_id') == CHOICE:
        import json
        areas = json.loads((context.get('choice_trigger') or {}).get('space_areas') or '{}')
        ids = {option['id'] for option in choice.get('options') or []}
        trigger = context.get('choice_trigger') or {}
        label = trigger.get('action_name') or 'This ability'
        return {'prompt': f'{label}: choose a square.',
                'instruction': 'Click any highlighted legal square for this ability.',
                'areas': {key: value for key, value in areas.items() if key in ids}}
    return None
