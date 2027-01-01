"""Strict, default-inert removal of attack modes before cancellation.

Tokens remove benefits or named causes, never add the opposite roll mode.
Temporary typed strike provenance is scoped by attacker, target and source;
it is not saved on modifiers and never changes their historical wire shape.
"""
from contextlib import contextmanager

TOKENS = frozenset({'ADVANTAGE', 'DISADVANTAGE', 'ADVANTAGE:flanking', 'ADVANTAGE:unseen', 'DISADVANTAGE:invisible',
                    'DISADVANTAGE:blinded', 'DISADVANTAGE:obscured', 'DISADVANTAGE:dark', 'DISADVANTAGE:prone',
                    'DISADVANTAGE:long_range', 'DISADVANTAGE:weather',
                    'DISADVANTAGE:close',  # a ranged attack beside an enemy
                    'ADVANTAGE:hindered'})  # the target is Prone, Grappled or Restrained


def next_attack_marks(actor, target):
    return [(key, shot) for key, held in target.conditions.items()
            if (shot := held.data.get("next_attack")) and (shot["shooter"] == actor.entity_id
                or shot.get("shared") and held.source_actor_id == actor.entity_id)]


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


def presentation_modes(engine, actor, target):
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
    engine._attack_mode(actor, target, removed=tokens, contributions=modes, ranged=True)
    modes.update(mode for mode in zones.attack_modes(engine, actor, target)
                 if {'DISADVANTAGE': 'DISADVANTAGE:obscured', 'ADVANTAGE': 'ADVANTAGE:unseen'}[mode] not in tokens)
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


def _weapon_shot(engine, source_id):
    shot = engine.action_catalog.get(source_id)
    return bool(shot and ((shot.parameters or {}).get('typed') or {}).get('weapon'))


def crossing_cover(engine, actor, target, source_id=None):
    """(cover, AC) that areas give the target of a ranged attack whose path runs through them.

    A zone says it in its data: ``shot_cover`` rows {"cover": 2 or 5, "ac": n, "who": whom it shelters ("ally" of the
    zone's owner; anyone when left out), "weapon": only from a weapon's shots, "within_ft": how near the area the target must stand, "into": the shooter stands
    outside and the target inside, "with_posts": [n, less]: with fewer than n of its anchor posts left it gives only that much}.
    """
    from . import zones
    from .object_interaction import standing_posts
    from .zone_attack_geometry import path_distance_ft

    cover = ac = 0
    for zone in zones.typed_zones(engine):
        for row in (zone.trigger_profile or {}).get('shot_cover') or ():
            if not zones.continuous_rule_applies(engine, zone, target, {'who': row.get('who') or 'any', 'while': row.get('while')}):
                continue
            if row.get('weapon') and not _weapon_shot(engine, source_id):
                continue
            if row.get('into') and (zones.actor_inside_zone(engine, actor, zone) or not zones.actor_inside_zone(engine, target, zone)):
                continue
            if row.get('within_ft') and min(engine.grid.distance_ft(target.position, cell) for cell in zone.affected_cells) > row['within_ft']:
                continue
            if path_distance_ft(engine, zone, actor, target) <= 0:
                continue
            least, less = row.get('with_posts') or (0, 0)
            cover = max(cover, less if least and len(standing_posts(engine, zone.zone_id)) < least else int(row.get('cover') or 0))
            ac = max(ac, int(row.get('ac') or 0))
    return cover, ac


def crossed_areas(engine, actor, target):
    """The areas, each with its ``shots`` row, that say something about a shot from one creature to the other.

    A zone says it in its data: ``shots`` {"mode", "resist": the damage types such a shot's target resists, "who": whose
    shots ("hostile" to the zone's owner; anyone's when left out), "feet": how much of the area the path must cross (any at
    all when left out), "spares_inside": a shot that starts and ends inside is spared, "weapon": only a weapon's shots,
    "by_sight": who sees through the area, or by a sense that needs no sight, is not hindered}. A shooter with the rule word ``clear_shot`` is not hindered by
    its own side's areas.
    """
    from . import senses, zones
    from .zone_attack_geometry import path_distance_ft

    shooting = [zone for zone in zones.typed_zones(engine) if (zone.trigger_profile or {}).get('shots')]
    if not shooting:
        return
    from .targeting import through_solid
    from .typed_executor import condition_rules
    clear = any(rule.get('clear_shot') for rule in condition_rules(actor, engine=engine))
    frame = getattr(engine, '_attack_mode_provenance', None)
    shot = engine.action_catalog.get(frame[2]) if frame else None  # none: a preview of no attack in particular
    if shot and through_solid(shot):
        return
    for zone in shooting:
        rule = zone.trigger_profile['shots']
        if rule.get('weapon') and shot and not ((shot.parameters or {}).get('typed') or {}).get('weapon'):
            continue
        maker = engine.state.actors.get(zone.owner_id)
        if clear and maker and maker.team_id == actor.team_id:
            continue
        if not zones.continuous_rule_applies(engine, zone, actor, {'who': rule.get('who') or 'any'}):
            continue
        if rule.get('spares_inside') and zones.actor_inside_zone(engine, actor, zone) \
                and zones.actor_inside_zone(engine, target, zone):
            continue
        crossed = path_distance_ft(engine, zone, actor, target)
        if crossed <= 0 or crossed < int(rule.get('feet') or 0) - 1e-9:
            continue
        if rule.get('by_sight') and (zones.sees_through(engine, zone, actor) or senses.pierces_wall(engine, zone, actor, target)):
            continue
        yield zone, rule


def crossing_modes(engine, actor, target):
    """(mode, roll reason) that areas give a ranged attack whose path runs through them (crossed_areas)."""
    from .roll_reasons import effect_name, source

    rows = []
    for zone, rule in crossed_areas(engine, actor, target):
        if not rule.get('mode'):
            continue
        name = str(zone.trigger_profile.get('name') or '')
        row = (rule['mode'], source(engine, rule['mode'], effect=effect_name(engine, zone.source_definition_id, name),
                                    owner=engine.state.actors.get(zone.owner_id), why=f"the shot passes through {name}"))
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
    if ('DISADVANTAGE' in sight
            and 'DISADVANTAGE:dark' in removed(engine, actor, target, ranged, roll_attack(engine, actor, target))
            and 'DISADVANTAGE' not in zones.attack_modes(engine, actor, target, lit=True)):  # only dim light or darkness
        sight = tuple(mode for mode in sight if mode != 'DISADVANTAGE')
    result = [(mode, 'obscured' if mode == 'DISADVANTAGE' else 'unseen', None) for mode in sight]
    if ranged is True:
        result.extend((mode, '', reason) for mode, reason in crossing_modes(engine, actor, target))
    result.extend(owned_modes(engine, actor, target, ranged))
    for held in actor.conditions.values():
        if mode := (held.data.get("rule") or {}).get("against_bearer"):
            from .item_charges import stores
            if stores(engine, engine.state.actors[held.source_actor_id], target):
                result.append((mode, "", None))
    from .creature_attachment import attack_mode

    result.extend((mode, '', None) for mode in (attack_mode(engine, actor, target),) if mode)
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


def condition_rows(actor, tokens, *, incoming, engine=None, masked=()):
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
        if condition.instance_id in masked or row.get('own_turn_only') and engine is not None and engine.state.current_actor_id != actor.entity_id:
            continue
        field = None
        if incoming and condition.condition_id in ('condition:typed.invisible', 'condition:typed.hidden') and 'DISADVANTAGE:invisible' in tokens:
            field = 'attacked_with'
        elif not incoming and condition.condition_id == 'condition:typed.blinded' and 'DISADVANTAGE:blinded' in tokens:
            field = 'attacks_have'
        elif not incoming and condition.condition_id == 'condition:typed.prone' and 'DISADVANTAGE:prone' in tokens:
            field = 'attacks_have'
        elif not incoming and condition.condition_id in ('condition:typed.invisible', 'condition:typed.hidden') and 'ADVANTAGE:unseen' in tokens:
            row = {key: value for key, value in row.items() if key != 'attacks_have'}
        elif incoming and condition.condition_id.rpartition('.')[2] in ('prone', 'grappled', 'restrained') and 'ADVANTAGE:hindered' in tokens:
            row = {key: value for key, value in row.items() if not (key.startswith('attacked') and value == 'ADVANTAGE')}
        if field and row.get(field) == 'DISADVANTAGE':
            row = {key: value for key, value in row.items() if key != field}
        result.append((condition, row))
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


def _near_giver(engine, held, target):
    reach = held.data.get("rule", {}).get("next_near_source")
    giver = engine.state.actors.get(held.source_actor_id)
    return reach and giver and target.team_id != giver.team_id and engine._distance_actor_to_actor(giver, target) <= reach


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
    for held in list(actor.conditions.values()):
        if _near_giver(engine, held, target):
            engine._remove_condition_instance(actor, held.instance_id, held.source_definition_id)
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


def owned_modes(engine, attacker, target, ranged):
    """What standing abilities give an attack: a block "attack_mode" with a ``mode`` (Advantage by default), ``by`` (whose
    attack: a relation of event_filters, default "self"), ``melee`` true, and the states ``self`` (the owner's own) and
    ``target`` (event_filters)."""
    from .event_filters import _in_state, _related
    from .roll_reasons import effect_name, source
    from .typed_executor import bears_mark, condition_rule_instances

    rows = []
    for held, rule in condition_rule_instances(target):
        if rule.get("disadvantage_from") == attacker.entity_id:
            rows.append(("DISADVANTAGE", "", source(engine, "DISADVANTAGE", effect=held.data["label"], owner=target)))
        if mode := rule.get("attacked_mode"):
            rows.append((mode, "", source(engine, mode, effect=held.data["label"], owner=target)))
    if engine.state.zones:
        from .formation_laws import hinders
        rows += [("DISADVANTAGE", "", source(engine, "DISADVANTAGE", effect=name, owner=target)) for name in hinders(engine, attacker, target)]
    for held, rule in condition_rule_instances(attacker):  # {"state": "not crowded 5", "mode": "ADVANTAGE"}: its attacks on a creature in that state
        if _near_giver(engine, held, target) or (rule.get("advantage_against_mark") and
                bears_mark(target, held.source_actor_id, rule["advantage_against_mark"])):
            rows.append(("ADVANTAGE", "", source(engine, "ADVANTAGE", effect=held.data["label"], owner=attacker)))
        if rule.get("disadvantage_against_others") and target.entity_id != held.source_actor_id:
            rows.append(("DISADVANTAGE", "", source(engine, "DISADVANTAGE", effect=held.data["label"], owner=attacker)))
        if rule.get('attacks_against') and _in_state(engine, attacker, target, rule['attacks_against']['state']):
            mode = rule['attacks_against']['mode']
            rows.append((mode, '', source(engine, mode, effect=(held.data or {}).get('label') or '', owner=attacker)))
    for owner in engine.state.actors.values():
        for row in getattr(engine, 'typed_passive_rows', {}).get(owner.entity_id, ()):
            if (row.get('block') == MODE and owner.active and _related(engine, owner, attacker, row.get('by', 'self'))
                    and not (row.get('melee') and ranged is not False)
                    and not (row.get('self') and not _in_state(engine, owner, owner, row['self']))
                    and not (row.get('target') and not _in_state(engine, owner, target, row['target']))):
                mode = row.get('mode', 'ADVANTAGE')
                rows.append((mode, '', source(engine, mode, effect=effect_name(engine, row['feature_id'], row.get('name') or ''), owner=owner)))
    return rows


BLOCK = 'attack_mode_removal'
MODE = 'attack_mode'
# {"abilities" ("key": its technique ability), "weapon": words, "mark": on the target, "while": a state of the user}: those
# weapons may use one of these abilities instead
ABILITY = 'attack_ability'


def compile_removal(block, spec, row, numbers):
    if block in (BLOCK, MODE, ABILITY, 'save_damage_scale') and numbers['cl'] >= spec.get('from_cl', 0):  # the last: typed_reactions._offer_save_damage_scale
        return [{**row, 'key_mod': numbers.get('key_mod', 0), **{key: value for key, value in spec.items() if key not in {'why', 'resource'}},
                 'keeps_compiling': True}]


def other_ability(ctx, target):
    """How much better the best ability an "attack_ability" row offers is than the one this weapon attack uses."""
    from .ability_checks import ability_modifier
    from .event_filters import suits
    from .typed_executor import active, bears_mark

    weapon = ctx.typed.get("weapon")
    offered = [row["key_mod"] if ability == "key" else ability_modifier(ctx.actor, ability, engine=ctx.engine) for row in ctx.engine.typed_passive_rows.get(ctx.actor.entity_id, ())
               if row.get("block") == ABILITY and weapon and suits(ctx.typed, set(row["weapon"]))
               and (not row.get("mark") or bears_mark(target, ctx.actor.entity_id, row["mark"]))
               and (not row.get("while") or active(ctx.engine, ctx.actor, row["while"])) for ability in row["abilities"]]
    return max(0, max(offered) - int(weapon["ability_modifier"])) if offered else 0


def _live(engine, attacker, target, ranged, source=None):
    """The removal rows of both sides that hold for this attack."""
    from .event_filters import _in_state, path_near, suits
    from .typed_executor import active, bears_mark
    from .typed_reactions import _typed
    for owner, defensive in ((attacker, False), (target, True)):
        for row in getattr(engine, 'typed_passive_rows', {}).get(owner.entity_id, ()):
            if row.get('block') != BLOCK or row.get('held_back'):
                continue
            if bool(row.get('defensive')) != defensive:
                continue
            if row.get('while_state') and active(engine, owner, row['while_state']) is None:
                continue
            if row.get('ranged') is not None and (ranged is None or bool(row['ranged']) != ranged):
                continue
            if row.get('with') and not suits(_typed(engine, source), set(row['with'])):  # only when the attack is made with it
                continue
            if row.get('while') and f"condition:typed.state.{row['while']}" not in {held.condition_id for held in owner.conditions.values()}:
                continue
            if row.get('self') and not _in_state(engine, owner, owner, row['self']):
                continue
            if row.get('range_ft') is not None and engine._distance_actor_to_actor(attacker, target) > row['range_ft']:
                continue
            if row.get('while') and active(engine, owner, row['while']) is None:
                continue
            if row.get('self') and not _in_state(engine, owner, owner, row['self']):
                continue
            if row.get('path_near') and not path_near(engine, owner, attacker, target, row['path_near']):
                continue
            if row.get('subject') and not _in_state(engine, owner, target, row['subject']):  # "against a target inside your ..."
                continue
            if row.get('mark') and not bears_mark(attacker if defensive else target, owner.entity_id, row['mark']):
                continue
            if row.get('limit') and owner.turn_flags.get('mode_removed:' + row['feature_id']):
                continue
            yield row


def used(engine, attacker, target, ranged, token):
    """The attack was rolled without this mode: a row that removes it once per turn ("limit") has been used."""
    for row in _live(engine, attacker, target, ranged):
        if row.get('limit') and token in row['remove']:
            attacker.turn_flags['mode_removed:' + row['feature_id']] = True


def owned_removals(engine, attacker, target, ranged, attack=None):
    """An attack’s remove_modes (['DISADVANTAGE:prone']) cancels just those contributions on its own roll."""
    from .typed_executor import condition_rule_instances
    tokens = [token for row in _live(engine, attacker, target, ranged, (attack or (None,))[0]) for token in row.get('remove') or ()]
    effect = (attack or ('', {}))[1] or {}
    tokens.extend(effect.get('remove_modes') or ())
    if target is not None:
        for held, rule in condition_rule_instances(target):
            if rule.get("deny_incoming_advantage"):
                tokens.append("ADVANTAGE")
            if reach := rule.get("reveal_to_team_ft"):
                viewer = engine.state.actors[held.source_actor_id]
                if attacker.team_id == viewer.team_id and engine._distance_actor_to_actor(attacker, viewer) <= reach:
                    tokens.append("DISADVANTAGE:invisible")
    if effect.get('ignores_disadvantage'):  # this one attack says so itself
        tokens.append('DISADVANTAGE')
    if target is not None and any(row.get('no_advantage') or row.get('no_advantage_against_source') and held.source_actor_id == target.entity_id
                                  for held, row in condition_rule_instances(attacker)):
        tokens.append('ADVANTAGE')
    if target is not None and any(row.get('no_unseen_advantage') and held.source_actor_id in engine.state.actors
                                  and engine.state.actors[held.source_actor_id].team_id == target.team_id
                                  for held, row in condition_rule_instances(attacker)):
        tokens.append('ADVANTAGE:unseen')
    if target is not None and any(row.get('unseen_foes_gain_nothing') for _held, row in condition_rule_instances(target)):
        tokens.append('ADVANTAGE:unseen')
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
