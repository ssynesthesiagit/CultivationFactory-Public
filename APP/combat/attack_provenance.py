"""Pure delivery descriptors shared by attack defense, tactical cover and wall cover.

Only the resolving packet (or an explicitly supplied catalogue action for a
preview) is authoritative. Range is never evidence of weapon delivery. These
immutable query values are transient and never enter a fight's saved state.
"""
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from types import MappingProxyType
from .weapon_delivery import delivery_kind, weapon_identity


def _freeze(value):
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return None


def describe(engine, actor, spec, source_id=None):
    """Describe the actual spec without d20_context, a scope, or any mutation."""
    source = source_id or spec.get('source_definition_id')
    delivering_source = spec.get('source_definition_id') or source
    action = engine.action_catalog.get(delivering_source)
    parameters = spec.get('parameters')
    if parameters is None:
        parameters = action.parameters if action else {}
    typed = spec.get('typed')
    if typed is None:
        typed = parameters.get('typed') or {}
    effect = (spec.get('checkpoint_context') or {}).get('effect')
    # Native actions may retain typed equipment metadata, but not a particular
    # effect: never substitute the first effect for the actual resolving one.
    delivery = delivery_kind(typed, effect, parameters)
    opportunity = typed.get('opportunity_of') or parameters.get('opportunity_of')
    explicit = any(typed.get(key) or parameters.get(key) for key in ('weapon_source_id', 'delivered_by', 'opportunity_of'))
    identity = weapon_identity(engine, delivering_source, typed, parameters) if delivery == 'weapon' or explicit else None
    return _freeze({'source_id': source, 'delivering_source_id': delivering_source, 'actor_id': actor.entity_id,
                    'parameters': parameters, 'typed': typed, 'effect': effect,
                    'ranged': spec.get('range_ft') is not None,
                    'range_ft': spec.get('range_ft'), 'reach_ft': spec.get('reach_ft'),
                    'delivery': delivery,
                    'weapon_source_id': str(identity).split('#', 1)[0] if identity else None,
                    'opportunity_of': opportunity})


def ranged_attacks(engine, actor):
    """Known possessed ranged attacks, independent of current turn economy.

    Disabled/dropped weapons are excluded. Mixed typed actions supply one
    descriptor per attack effect; no candidate generation or defense recursion.
    """
    disabled = {c.data.get('disables_action') for c in actor.conditions.values()}
    held = {c.data.get('disables_action') for a in engine.state.actors.values()
            for c in a.conditions.values() if c.data.get('held_by') == actor.entity_id}
    for source in actor.action_ids:
        action = engine.action_catalog.get(source)
        if action is None or action.range_ft is None or source.split('#', 1)[0] in disabled:
            continue
        required = action.parameters.get('requires_held_weapon')
        if required and required not in held:
            continue
        typed = action.parameters.get('typed') or {}
        # Catalogue range is also used for melee reach. Delivery follows the
        # actual typed packet; retain catalogue long range for threat distance.
        if action.resolution_kind == 'TYPED' and typed.get('range_ft') is None:
            continue
        effects = [e for e in typed.get('effects') or () if e.get('type') == 'attack']
        if action.resolution_kind != 'TYPED':
            effects = [None] if action.resolution_kind == 'ATTACK' else []
        for effect in effects:
            yield describe(engine, actor, {'parameters': action.parameters,
                'range_ft': action.range_ft, 'reach_ft': action.reach_ft,
                'checkpoint_context': {'effect': effect}}, source)




_CURRENT = ContextVar("resolved_typed_attack", default=None)


def current(engine):
    """Return this engine's active attack, or None outside typed resolution."""
    frame = _CURRENT.get()
    return frame if frame is not None and frame["engine"] is engine else None


def retarget(engine, previous, target):
    """Keep the active typed roll frame bound to a same-roll cover recipient."""
    from dataclasses import replace
    frame = current(engine)
    if frame is None or frame['target_id'] != previous.entity_id:
        return
    ctx = frame['context']
    snapshots = ctx.damage_cache.get('_marks_at_hit', {})
    if previous.entity_id in snapshots:
        from .typed_executor import bears_mark
        snapshots[target.entity_id] = {name: bears_mark(target, ctx.actor.entity_id, name)
                                       for name in snapshots[previous.entity_id]}
    frame['target_id'] = target.entity_id
    frame['context'] = replace(ctx, target=target, targets=[target])


def _finish_next_attack_damage(ctx, roll_id):
    """A rolled attack consumes the softened-next-attack benefit even if a defense cancels its damage."""
    if not roll_id:
        return
    from .condition_requirements import remove_instance
    from .gate4_engine import NEXT_ATTACK_DAMAGE, NEXT_ATTACK_DAMAGE_SEEN

    for held in list(ctx.actor.conditions.values()):
        if held.condition_id == NEXT_ATTACK_DAMAGE and held.data.get("attack_roll_id") == roll_id:
            remove_instance(ctx.engine, ctx.actor, held.instance_id, "system:next_attack_damage.consumed")
    remaining = [c.instance_id for c in ctx.actor.conditions.values()
                 if c.condition_id == NEXT_ATTACK_DAMAGE and c.data.get("attack_roll_id")]
    if remaining:
        ctx.actor.turn_flags[NEXT_ATTACK_DAMAGE_SEEN] = "|".join(remaining)
    else:
        ctx.actor.turn_flags.pop(NEXT_ATTACK_DAMAGE_SEEN, None)


@contextmanager
def resolving(ctx, target, effect):
    frame = {"engine": ctx.engine, "actor_id": ctx.actor.entity_id,
             "target_id": target.entity_id, "source": ctx.source,
             "effect": effect, "roll_id": "", "context": ctx}
    token = _CURRENT.set(frame)
    try:
        yield frame
    finally:
        try:
            _finish_next_attack_damage(frame['context'], frame["roll_id"])
        finally:
            _CURRENT.reset(token)


def record_roll(engine, event_type, kwargs):
    if event_type == "ATTACK_ROLLED":
        capture_roll(engine, kwargs)


def capture_roll(engine, kwargs):
    """Bind the actual event to its scope, independent of hook import order."""
    frame = current(engine)
    if frame is None:
        return None
    payload = kwargs.get("payload") or {}
    if (kwargs.get("actor_id") == frame["actor_id"]
            and tuple(kwargs.get("target_ids") or ()) == (frame["target_id"],)
            and str(payload.get("reason") or "").rsplit(":", 1)[0] == "ATTACK:" + frame["source"]):
        frame["roll_id"] = str(payload["roll_id"])
        return frame
    return None


_SCOPES = ContextVar("attack_only_defenses", default=())


_PACKET = ContextVar("attack_defense_packet", default=None)


_DECLARATIONS = ContextVar("native_attack_defense_declarations", default=())


_LEGACY = ContextVar("portable_attack_defense_scopes", default=())


@contextmanager
def declaration_resolution(engine):
    """Bound portable declarations across normal resolution, cancellation and pause.

    character_runtime_adapter uses this for dispatch and direct/opportunity
    attacks. Nested resolutions preserve surviving parent frames without ever
    resurrecting a completed declaration. Only extension scratch is affected.
    """
    before = _DECLARATIONS.get()
    token = _LEGACY.set((*_LEGACY.get(), engine))
    try:
        yield
    finally:
        _DECLARATIONS.set(tuple(f for f in _DECLARATIONS.get()
                                if f[0] is not engine or any(f is parent for parent in before)))
        _LEGACY.reset(token)


def finish_portable_declaration(engine, actor, source, index):
    """attack_notifications ends one settled portable declaration before callbacks."""
    frames = _DECLARATIONS.get()
    own = [f for f in frames if f[0] is engine]
    if own:
        frame = own[-1]
        if frame[1:4] == (actor.entity_id, source, index):
            _DECLARATIONS.set(tuple(f for f in frames if f is not frame))


def declaration_spec(engine, actor, source, index):
    """Own declaration scratch until native or portable completion.

    attack_declaration calls this only when its caller supplies no typed spec.
    A native d20 scope or portable declaration_resolution must own the lifetime.
    Every declaration gets a frame, including ones granting nothing, so
    a nested attack shadows its parent's benefit. No private engine scope access.
    """
    native = engine.d20_context()
    scoped_native = bool(native and native.get("kind") == "attack"
                         and (native.get("actor_id"), native.get("source_id"), native.get("attack_index"))
                         == (actor.entity_id, source, index))
    if not scoped_native and engine not in _LEGACY.get():
        return None  # direct/unscoped declarations cannot grant an attack benefit
    spec = {}
    frame = (engine, actor.entity_id, source, index, len(_SCOPES.get()), spec, scoped_native)
    _DECLARATIONS.set((*_DECLARATIONS.get(), frame))
    return spec


def bind_native_roll(engine, event_type, kwargs):
    if event_type != "ATTACK_ROLLED":
        return
    frames = [f for f in _DECLARATIONS.get() if f[0] is engine]
    if not frames:
        return
    _, actor, source, index, depth, _spec, _native = frames[-1]
    payload = kwargs.get("payload") or {}
    if (len(_SCOPES.get()) == depth and kwargs.get("actor_id") == actor
            and payload.get("reason") in {f"ATTACK:{source}:{index}", f"ATTACK:{source}"}):
        bind_declared_roll(engine, actor, source, index, kwargs.get("target_ids") or (), str(payload["roll_id"]))


def bind_declared_roll(engine, actor_id, source, index, targets, roll_id):
    """Bind one actual roll to the pending declaration, without granting a defense.

    Native event delivery and the portable adapter use the same API; the latter
    standalone harness has no Gate4 event dispatcher. Confirmed packet metadata
    remains an independent prerequisite for every Resistance query.
    """
    frames = [f for f in _DECLARATIONS.get() if f[0] is engine]
    if frames:
        frame = frames[-1]
        if frame[1:5] == (actor_id, source, index, len(_SCOPES.get())):
            frame[5]["attack_roll_id"] = str(roll_id)
            frame[5]["attack_target_ids"] = tuple(targets)


def end_native_declaration(engine, context):
    """Drop only the completed native declaration's scratch, even on abort/pause."""
    if context.get("kind") != "attack" or (context.get("spec") or {}).get("declaration_done"):
        return
    frames = _DECLARATIONS.get()
    own = [f for f in frames if f[0] is engine]
    if own:
        frame = own[-1]
        if frame[6] and frame[1:4] == (context.get("actor_id"), context.get("source_id"), context.get("attack_index")):
            # The native end callback exposes its actual transient resolver spec.
            # Preserve an opted-in grant for explicitly attributed deferred hit
            # packets (Multi-Ray), without keeping a global pending benefit.
            if frame[5].get("attack_only_resistance"):
                context["spec"].setdefault("attack_only_resistance", []).extend(frame[5]["attack_only_resistance"])
            _DECLARATIONS.set(tuple(f for f in frames if f is not frame))


def grant_resistance(spec, recipient, source):
    """Grant all-damage Resistance to this recipient for this declared attack only.

    Bodyguard uses this public API. Other rescuing/defensive abilities may use it
    without changing the engine: the transient spec, never a turn flag, owns it.
    """
    spec.setdefault("attack_only_resistance", []).append((recipient.entity_id, source))


@contextmanager
def packet_defenses(engine, spec):
    """Carry a typed on-hit packet's own spec; restore the parent on any exit.

    Used by typed_executor._deal and Destructive Blast. None carries no prior packet spec.
    Provenance is independently checked by packet_resistances, including during
    nested attacks, saves and non-attack damage. No fight state is changed.
    """
    token = _PACKET.set((engine, spec))
    try:
        yield
    finally:
        _PACKET.reset(token)


def packet_resistances(engine, target, damage_type, typed, source_actor_id):
    """Pure Resistance rows for exactly the confirmed packet's declared attack."""
    provenance = engine.damage_context()
    if provenance is None or provenance.target_id != target.entity_id or provenance.attacker_id != source_actor_id:
        return None
    # The public native d20 query intentionally exposes only scalar metadata.
    # Typed resolver scopes own the full spec; native declarations bind an
    # actual roll event and require the independently confirmed packet below.
    specs = [f[1] for f in _SCOPES.get() if f[0] is engine]
    carried = _PACKET.get()
    if carried is not None and carried[0] is engine:
        specs.append(carried[1])
    for spec in specs:
        resolved = spec.get("resolved_attack_context") if spec else None
        # Round 23 distinguishes primary and on-hit rider packets. Both belong
        # to this attack when every identity/roll field matches; a component
        # label must not discard its attack-only defense. Separate sources,
        # targets, rolls and nested attacks still cannot inherit the benefit.
        if (resolved is not None and replace(provenance, component=resolved.component) == resolved
                and any(who == target.entity_id for who, _source in spec.get("attack_only_resistance", []))):
            return [{"kind": "resistance", "damage_types": [str(damage_type or "").upper()]}]
    frames = [f for f in _DECLARATIONS.get() if f[0] is engine]
    if frames:
        _, actor, source, index, _depth, spec, _native = frames[-1]
        if (actor == provenance.attacker_id and source == provenance.source_id and index == provenance.attack_index
                and spec.get("attack_roll_id") == provenance.roll_id
                and spec.get("attack_target_ids") == (provenance.target_id,)
                and any(who == target.entity_id for who, _source in spec.get("attack_only_resistance", []))):
            return [{"kind": "resistance", "damage_types": [str(damage_type or "").upper()]}]
    return None


def grant(spec, recipient, source, amount):
    """Record an integer AC benefit for this attack, without changing fight state."""
    spec.setdefault("attack_only_ac", []).append((recipient.entity_id, source, int(amount)))


def _install(frame):
    engine, spec, ids = frame
    for who, source, amount in spec.get("attack_only_ac", []):
        actor = engine.state.actors[who]
        before = set(actor.modifiers)
        engine._add_modifier(actor, source, "armor_class", "ADD", amount, "SELF", expires_on="CONSUMED")
        ids.extend((who, mid) for mid in set(actor.modifiers) - before)


def _remove(frame):
    engine, _, ids = frame
    for who, mid in ids:
        actor = engine.state.actors[who]
        modifier = actor.modifiers.pop(mid, None)
        if modifier is not None:
            engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id,
                                 actor_id=who, target_ids=(who,),
                                 payload={"modifier_id": mid, "reason": "ATTACK_SCOPE_ENDED"})
    ids.clear()


@contextmanager
def resolving_defenses(engine, spec):
    """Apply only this attack's AC until its resolver returns or unwinds."""
    parents = [frame for frame in _SCOPES.get() if frame[0] is engine and frame[2]]
    for parent in parents:
        _remove(parent)
    frame = (engine, spec, [])
    token = _SCOPES.set((*_SCOPES.get(), frame))
    try:
        _install(frame)
        yield
    finally:
        _remove(frame)
        _SCOPES.reset(token)
        for parent in parents:
            _install(parent)
