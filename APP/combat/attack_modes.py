"""Strict, default-inert removal of attack modes before cancellation.

Tokens remove benefits or named causes, never add the opposite roll mode.
Temporary typed strike provenance is scoped by attacker, target and source;
it is not saved on modifiers and never changes their historical wire shape.
"""
from contextlib import contextmanager

TOKENS = frozenset({'ADVANTAGE', 'ADVANTAGE:flanking', 'DISADVANTAGE:invisible',
                    'DISADVANTAGE:blinded', 'DISADVANTAGE:obscured', 'DISADVANTAGE:prone',
                    'DISADVANTAGE:long_range', 'DISADVANTAGE:weather'})


def typed_contribution(reply):
    """A legacy mode string, or an explicitly attributed typed contribution.

    Attribution is transient and enters native selective removal. It never
    changes a saved modifier's shape or guesses a cause from a source name.
    """
    if reply in ("ADVANTAGE", "DISADVANTAGE"):
        return reply, ""
    if isinstance(reply, dict):
        mode, cause = reply.get("mode"), reply.get("cause")
        if mode in ("ADVANTAGE", "DISADVANTAGE") and (f"{mode}:{cause}" in TOKENS or
                (not cause and all(isinstance(reply.get(k), str) for k in ('effect', 'why')))):
            return mode, cause
        raise ValueError("attack_mode requires a supported mode/cause contribution")
    return None


def presentation_modes(engine, actor, target, ranged=None):
    """Read-only actor/target contributions for targeting menu presentation.

    Reuse the resolver's condition/modifier query and strict owned removals,
    plus the sight contributions normally materialized during an attack.
    Return uncancelled modes so consumers can explain normal-roll cancellation.
    ``ranged=True`` previews a ranged shot (the remembered-square label), so
    zone-crossing penalties show; ``None`` keeps the prior unclassified query.
    This does not predict later action-specific penalties or reaction choices.
    No modifiers, events, dice or persistent state are created or consumed.
    """
    from . import zones
    tokens = removed(engine, actor, target)
    modes = set()
    engine._attack_mode(actor, target, removed=tokens, contributions=modes, ranged=ranged)
    modes.update(mode for mode in zones.attack_modes(engine, actor, target)
                 if not (mode == 'DISADVANTAGE' and 'DISADVANTAGE:obscured' in tokens))
    if 'ADVANTAGE' in tokens:
        modes.discard('ADVANTAGE')
    return frozenset(modes)


def roll_attack(engine, actor, target):
    """Capture the typed attack being resolved, if it belongs to this pair."""
    from .attack_provenance import current
    frame = current(engine)
    if frame and frame['actor_id'] == actor.entity_id and frame['target_id'] == target.entity_id:
        return (frame['source'], frame['effect'])
    return None


def removed(engine, actor, target, ranged=None, attack=None):
    """Pure query; None/empty replies preserve all existing contributions."""
    tokens = set()
    for reply in (owned_removals(engine, actor, target, ranged, attack),
                  area_rows(engine, actor, target, ranged, attack)):
        if reply is None:
            continue
        if not isinstance(reply, (list, tuple, set, frozenset)) or any(
                not isinstance(token, str) or token not in TOKENS for token in reply):
            raise ValueError('attack_mode_removed requires supported mode-removal tokens')
        tokens.update(reply)
    return frozenset(tokens)


@contextmanager
def strike(engine, actor, target, source, provenance, *, obscuration=None):
    old = getattr(engine, '_attack_mode_provenance', None)
    engine._attack_mode_provenance = (actor.entity_id, target.entity_id, source, dict(provenance), obscuration)
    try:
        yield
    finally:
        engine._attack_mode_provenance = old


def provenance_for(engine, actor, target, source):
    frame = getattr(engine, '_attack_mode_provenance', None)
    if not frame or frame[:3] != (actor.entity_id, target.entity_id, source):
        return {}
    # Resolution supplies the actual source, so a nested attack by the same
    # actor against the same target cannot borrow its parent's sight exception.
    return {**frame[3], '_obscuration': frame[4]} if len(frame) > 4 and frame[4] is not None else frame[3]


def crossing_modes(engine, actor, target):
    """(mode, roll reason) contributions a zone's typed effects impose across it.

    A zone effect typed as a mode "on ranged attacks" with a ``distance_ft``
    threshold ("Ranged attacks passing through at least 10 feet ... have
    Disadvantage") applies when the centre-to-centre path travels at least
    that far through the zone's effective volume. The reason names the zone
    source action and its owner from the data, with the effect's own evidence
    sentence as the why when the row carries one. The printed canopy text
    exempts a shot that starts and ends inside the zone ("unless the attacker
    is inside the canopy and attacking a target inside the canopy"); the typed
    row has no field for that exception yet, so this seam applies it to any
    zone typed this way. Read from the zone source action's typed effects, so
    any zone typed this way gets the rule and no other zone changes.
    """
    from . import zones
    from .roll_reasons import effect_name, source
    from .zone_attack_geometry import path_distance_ft

    rows = []
    for zone in zones.typed_zones(engine):
        action = engine.action_catalog.get(zone.source_definition_id)
        typed = (action.parameters or {}).get('typed') or {} if action else {}
        zone_name = str((zone.trigger_profile or {}).get('name') or '')
        for effect in typed.get('effects') or []:
            if not isinstance(effect, dict) or effect.get('type') not in ('advantage', 'disadvantage'):
                continue
            if 'ranged' not in str(effect.get('on') or '').lower():
                continue
            distance = effect.get('distance_ft')
            if isinstance(distance, str) and distance.isdigit():
                distance = int(distance)
            if isinstance(distance, bool) or not isinstance(distance, int) or distance <= 0:
                continue
            if (zones.actor_inside_zone(engine, actor, zone)
                    and zones.actor_inside_zone(engine, target, zone)):
                continue
            if path_distance_ft(engine, zone, actor, target) < distance - 1e-9:
                continue
            mode = str(effect['type']).upper()
            label = effect_name(engine, zone.source_definition_id, zone_name or 'Attack geometry')
            evidence = effect.get('evidence')
            why = evidence if isinstance(evidence, str) and evidence.strip() else \
                f"ranged attack passes through at least {distance} feet of {zone_name or label}"
            row = (mode, source(engine, mode, effect=label,
                                owner=engine.state.actors.get(zone.owner_id), why=why))
            if row not in rows:
                rows.append(row)
    return tuple(rows)


def geometry_modes(engine, actor, target, ranged, *, provenance=None):
    """Pure (mode, cause, optional roll reason) contributions for attacks.

    Keep the reason with its cause until selective removal. Typed strikes can
    supply uncancelled sight modes after an owned sight exception. Native and
    portable attacks use the same sight, delivery and positioning rules.
    """
    from . import flanking, zones
    from .roll_reasons import source

    sight = (provenance or {}).get('_obscuration')
    if sight is None:
        sight = zones.attack_modes(engine, actor, target)
    result = [(mode, 'obscured' if mode == 'DISADVANTAGE' else '', None) for mode in sight]
    if ranged is True:
        result.extend((mode, '', reason) for mode, reason in crossing_modes(engine, actor, target))
    replies = ([flanking.rules()['melee_attack_mode']]
               if ranged is False and flanking.flanks(engine, actor, target) else [])
    for reply in replies:
        contribution = typed_contribution(reply)
        if contribution:
            reason = (source(engine, contribution[0], effect=reply['effect'],
                             owner=reply.get('owner'), why=reply.get('why'))
                      if isinstance(reply, dict) and reply.get('effect') else None)
            result.append((*contribution, reason))
    return tuple(result)


def condition_rows(actor, tokens, *, incoming, engine=None, masked=(), with_sources=False):
    """Remove only the named mode field; preserve all other condition rules.

    with_sources retains each (condition, row) pair for display attribution;
    the default remains the same plain rule rows.
    """
    from .typed_executor import condition_rules, is_active_typed_condition, rules
    rows = condition_rules(actor, engine=engine)
    disabled = engine is not None and any(row.get('disabled_if_incapacitated_or_speed_zero') for row in rows) and (
        engine._effective_speed(actor) <= 0 or any(row.get('no_actions') for row in rows))
    conditions = [c for c in actor.conditions.values()
                  if (is_active_typed_condition(c) or c.condition_id in (rules().get('condition_id_aliases') or {}))
                  and not (c.data or {}).get('suppressed')]
    result = []
    for condition, row in zip(conditions, rows, strict=True):
        if disabled and row.get('disabled_if_incapacitated_or_speed_zero'):
            continue
        if condition.instance_id in masked:
            continue
        field = None
        if incoming and condition.condition_id == 'condition:typed.invisible' and 'DISADVANTAGE:invisible' in tokens:
            field = 'attacked_with'
        elif not incoming and condition.condition_id == 'condition:typed.blinded' and 'DISADVANTAGE:blinded' in tokens:
            field = 'attacks_have'
        elif not incoming and condition.condition_id == 'condition:typed.prone' and 'DISADVANTAGE:prone' in tokens:
            field = 'attacks_have'
        if field and row.get(field) == 'DISADVANTAGE':
            row = {key: value for key, value in row.items() if key != field}
        result.append((condition, row) if with_sources else row)
    return result


def checkpoint_results(results, tokens):
    """A checkpoint cannot reintroduce a prohibited Advantage contribution."""
    if 'ADVANTAGE' not in tokens:
        return results
    return [{key: value for key, value in row.items() if key != 'mode'}
            if isinstance(row, dict) and row.get('mode') == 'ADVANTAGE' else row for row in results]


def disadvantage_alternatives(answers, initial_mode):
    """Declaration responses may replace redundant Disadvantage with a penalty.

    ``disadvantage_penalty`` is a nonpositive integer, meaningful only alongside
    ``mode=DISADVANTAGE``. The pre-checkpoint mode decides every substitution.
    Input responses are never mutated; absent the field this is inert.
    """
    out, penalty = [], 0
    for answer in answers:
        if not isinstance(answer, dict) or 'disadvantage_penalty' not in answer:
            out.append(answer)
            continue
        value = answer['disadvantage_penalty']
        if type(value) is not int or value > 0 or answer.get('mode') != 'DISADVANTAGE':
            raise ValueError('disadvantage_penalty requires DISADVANTAGE and a nonpositive integer')
        reply = {k: v for k, v in answer.items() if k != 'disadvantage_penalty'}
        if initial_mode == 'DISADVANTAGE':
            penalty += value
            reply.pop('mode', None)
        out.append(reply)
    return out, penalty


def chosen(engine, source, spec=None):
    """Explicit accepted-attacker choice contributions, before cancellation.

    A sealed action may declare chosen_attack_modes in its parameters when
    selecting that action intentionally accepts those modes. A per-strike
    choice provider instead writes the same field to the resolved attack spec
    ONLY after acceptance. Typed attack effects forward their own field there.
    These are real contributions, not labels on inferred condition origins.
    Empty/missing is inert. Journal the returned strings on ATTACK_ROLLED;
    cancelled choices remain choices. Callers must never mark enemy-imposed
    penalties, automatic conditions, or an unaccepted optional branch as chosen.
    """
    action = engine.action_catalog.get(source)
    values = [((action.parameters or {}).get('chosen_attack_modes') if action else None),
              (spec or {}).get('chosen_attack_modes')]
    result = set()
    for value in values:
        if value is None:
            continue
        if not isinstance(value, (list, tuple, set, frozenset)) or any(
                mode not in {'ADVANTAGE', 'DISADVANTAGE'} for mode in value):
            raise ValueError('chosen_attack_modes requires Advantage/Disadvantage contributions')
        result.update(value)
    return frozenset(result)


def spend_incoming_advantage(engine, actor, target):
    """Spend the one incoming next-attack Advantage grant on this target's attack roll.

    Every writer grants Advantage on "the next attack roll against it", so the next roll spends it
    whatever its settled mode, including a roll cancelled to NORMAL. Disadvantage and sustained
    sources are not spent here. Called once per real attack roll, right after the roll is made.
    """
    for mid, modifier in list(target.modifiers.items()):
        if modifier.target_field == "incoming_attack_mode" and modifier.value == "ADVANTAGE":
            del target.modifiers[mid]
            engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id,
                                 actor_id=actor.entity_id, target_ids=(target.entity_id,),
                                 payload={"modifier_id": mid, "reason": "CONSUMED"})
            return mid
    return None


def spend_shared_next_attack(engine, actor, target):
    """"The first foe attacking an ally has Disadvantage": one grant shared by every recipient of one use.

    The first real attack roll against any recipient spends it for all of them.
    Only rows carrying the activation's application identity group together: native
    NEXT_ATTACK grants written without one (application_id None) are single-target
    grants spent by spend_incoming_advantage, never this shared spend.
    """
    used = {modifier.application_id for modifier in target.modifiers.values()
            if modifier.target_field == "incoming_attack_mode" and modifier.applies_to == "NEXT_ATTACK"
            and modifier.application_id and not modifier.consumed}
    for holder in (engine.state.actors.values() if used else ()):
        for mid, modifier in list(holder.modifiers.items()):
            if (modifier.target_field == "incoming_attack_mode" and modifier.applies_to == "NEXT_ATTACK"
                    and not modifier.consumed and modifier.application_id in used):
                del holder.modifiers[mid]
                engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=actor.entity_id,
                                     target_ids=(holder.entity_id,), payload={"modifier_id": mid, "reason": "CONSUMED"})


def consume_targeted_next_attack(engine, actor, target):
    """Remove next-roll modes against this recipient; return removed IDs as a tuple.

    Native Gate2Engine._resolve_attack_packet calls immediately after a real
    roll, before damage or hit aftermath can grant/use a fresh benefit.
    typed_executor._use_vex calls at its existing post-result consumption phase
    (and when replacing Vex). Both Advantage and Disadvantage are spent even if
    cancellation/removal made the settled mode NORMAL. Other recipients,
    non-NEXT_ATTACK modifiers and absent benefits are untouched. No state is
    added; each removal uses the existing replayable MODIFIER_REMOVED event.
    """
    removed = []
    for mid, modifier in list(actor.modifiers.items()):
        if (modifier.target_field != "attack_mode_vs"
                or modifier.applies_to != "NEXT_ATTACK"
                or modifier.value not in (f"ADVANTAGE:{target.entity_id}", f"DISADVANTAGE:{target.entity_id}")):
            continue
        del actor.modifiers[mid]
        engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=actor.entity_id,
                             target_ids=(actor.entity_id,), payload={"modifier_id": mid, "reason": "CONSUMED"})
        removed.append(mid)
    return tuple(removed)


BLOCK = 'attack_mode_removal'


def compile_removal(block, spec, row, numbers):
    if block == BLOCK:
        return [{**row, **{key: value for key, value in spec.items() if key not in {'why', 'resource'}},
                 'keeps_compiling': True}]


def owned_removals(engine, attacker, target, ranged, attack=None):
    from .typed_executor import bears_mark, condition_rule_instances
    tokens = []
    for owner, defensive in ((attacker, False), (target, True)):
        for row in getattr(engine, 'typed_passive_rows', {}).get(owner.entity_id, ()):
            if row.get('block') != BLOCK or row.get('held_back'):
                continue
            if bool(row.get('defensive')) != defensive:
                continue
            if row.get('ranged') is not None and (ranged is None or bool(row['ranged']) != ranged):
                continue
            if row.get('range_ft') is not None and engine._distance_actor_to_actor(attacker, target) > row['range_ft']:
                continue
            if row.get('mark') and not bears_mark(attacker if defensive else target, owner.entity_id, row['mark']):
                continue
            tokens.extend(row.get('remove') or ())
    if target is not None and any(row.get('no_advantage_against_source') and held.source_actor_id == target.entity_id
                                  for held, row in condition_rule_instances(attacker)):
        tokens.append('ADVANTAGE')
    return tokens or None


def area_rows(engine, attacker, target, ranged, attack=None):
    """Zone data qualifies the attacker in the area and optionally the recipient."""
    from . import relations, zones
    tokens = []
    for zone in zones.typed_zones(engine):
        if not zone.active or not zones.actor_inside_zone(engine, attacker, zone):
            continue
        action = engine.action_catalog.get(zone.source_definition_id)
        typed = (action.parameters.get('typed') or {}) if action else {}
        rule = next((row[BLOCK] for row in typed.get('effects') or ()
                     if row.get('type') == 'zone' and isinstance(row.get(BLOCK), dict)), None)
        if not rule or (rule.get('ranged') is not None and rule['ranged'] != ranged):
            continue
        owner = engine.state.actors.get(zone.owner_id)
        if rule.get('who') == 'hostile' and (owner is None or
                relations.relation(engine, owner, attacker) != relations.ENEMY):
            continue
        if rule.get('against') == 'ally' and (owner is None or target is None or
                relations.relation(engine, owner, target) != relations.ALLY):
            continue
        tokens.extend(rule.get('remove') or ())
    return tokens or None
