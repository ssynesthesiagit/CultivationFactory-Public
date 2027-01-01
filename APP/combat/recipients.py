"""Pure creature-recipient contract for native menus and attack declaration queries.

Activation (economy, resources, readiness, available weapons) is deliberately a
separate question. Pair and other ability-specific restrictions live in plug-ins.
"""
from types import SimpleNamespace

from .relations import relation, ALLY, ENEMY
from .read_queries import pure
from .target_knowledge import knowledge
from .action_legality import deny, plugin_denial
from .condition_names import condition_label
from .targeting import reason as targeting_reason


def _bears(engine, actor, target, wanted):
    """Whether a creature has the condition an action asks of its target; Bloodied and shadowed are read from where it stands."""
    if wanted == 'condition:typed.bloodied':
        from .effect_eligibility import is_bloodied
        return is_bloodied(target)
    if wanted == 'condition:typed.shadowed':
        from .motion import obscured
        return obscured(engine, target)
    if wanted.startswith('condition:typed.inside '):  # inside an area of the user's own
        from .event_filters import _in_state
        return _in_state(engine, actor, target, wanted.removeprefix('condition:typed.'))
    if wanted == 'condition:typed.incapacitated':  # Stunned, Paralyzed and the like include it
        from .needle import incapacitated
        return incapacitated(target)
    return engine._has_condition(target, wanted)


def passed_over(engine, actor, target):
    """Rule ``passed_over``: nothing hostile can be aimed at it; "friends": only while the other side sees a friend of it; "afar": from more than 10 feet away."""
    from .condition_requirements import condition_rules
    from .senses import perceives
    how = {rule.get('passed_over') for rule in condition_rules(target)}
    return True in how or 'afar' in how and engine._distance_actor_to_actor(actor, target) > 10 or 'friends' in how and any(
        one.active and one is not target and one.team_id == target.team_id and perceives(engine, actor, one) for one in engine.state.actors.values())


@pure
def allowed(engine, actor, target, action, *, allow_remembered=False):
    """Creature eligibility; candidate builders may explicitly bind a remembered aim.

    A rider's ordinary creature query never treats a remembered square as proof
    that the creature is there. Only a validated location candidate opts in.
    """
    def reject(code, reason):
        deny(action.source_definition_id, code, reason, stage=1)
        return False
    denial = targeting_reason(engine, actor, target, action)
    if denial:
        return reject('TARGET_SIGHT_OR_EFFECT', denial)
    known = knowledge(engine, actor, target, action)
    if known is None:
        return reject('TARGET_UNKNOWN', 'No known eligible target is available for this action.')
    remembered = known.mode == 'LAST_OBSERVED'
    if (remembered and not allow_remembered) or (not target.active and not remembered):
        return reject('TARGET_INACTIVE', 'This action requires an active, currently observed target.')
    kind = action.target_kind
    hostile = kind == 'HOSTILE_ENTITY'
    if hostile:
        if relation(engine, actor, target) != ENEMY:
            return reject('TARGET_RELATION', 'This action requires an enemy target.')
    elif kind == 'ALLY_OR_SELF':
        if target is actor and (action.parameters.get('typed') or {}).get('other_ally'):
            return reject('TARGET_RELATION', 'Choose another ally to move with you.')
        if relation(engine, actor, target) != ALLY:
            return reject('TARGET_RELATION', 'This action requires you or an ally as its target.')
    elif kind == 'ANY_CREATURE':
        pass  # team-neutral printed creature domain; ordinary restrictions still apply
    elif kind == 'SELF':
        if target is not actor:
            return reject('SELF_ONLY', 'This action affects only you.')
    else:
        return False  # cells, patterns and objects use their own targeting contracts
    from .targeting import in_range
    if not in_range(engine, actor, target, action, known):
        from .action_legality import explaining, range_reason
        plain = range_reason(engine, actor, action) if explaining() else None
        return reject('TARGET_RANGE', plain or 'No eligible target is within the action’s current reach or clear path.')
    harmful = hostile or action.parameters.get('harmful') is True
    if harmful and any(c.condition_id == 'condition:typed.charmed' and c.source_actor_id == target.entity_id
                       for c in actor.conditions.values()):
        return reject('CHARMED', 'You cannot use this harmful action against the creature charming you.')
    from .condition_requirements import condition_rules
    if harmful and any((safe := rule.get('no_harm_to', ())) == 'all' or target.entity_id in safe for rule in condition_rules(actor)):
        return reject('NO_HARM', 'You cannot aim a hostile action at this creature for now.')
    if harmful:
        from .living_sources import sole_foe
        if sole_foe(engine, actor) not in (None, target):
            return reject('NO_HARM', f'You can harm nobody but {sole_foe(engine, actor).display_name} for now.')
    if harmful and passed_over(engine, actor, target):
        return reject('PASSED_OVER', 'Nobody takes any notice of this creature for now: aim at somebody else.')
    reach = None
    for rule in condition_rules(actor):
        if 'target_within_ft' in rule:
            reach = rule['target_within_ft'] if reach is None else min(reach, rule['target_within_ft'])
        if (cut := rule.get('cost_cut')) and cut.get('same_target') and cut['same_target'] != target.entity_id:
            from .cost_reductions import quote
            costs, _ = quote(engine, actor, action.source_definition_id, action.costs, target_id=target.entity_id)
            if not engine._can_pay(actor, costs):
                return reject('COST', 'The stored discount applies only to the original target.')
    if reach is not None and engine._distance_actor_to_actor(actor, target) > reach:
        return reject('TARGET_RANGE', f'While held, you can affect only creatures within {reach} feet of you.')
    for effect in (action.parameters.get("typed") or {}).get("effects", []):
        if effect.get("type") == "charge_item" and not effect.get("shared"):
            from .item_charges import chargeable, can_see
            if not effect.get("touch") and not can_see(engine, actor, target):
                return reject('TARGET_CONDITION', 'The item must be visible.')
            if not chargeable(engine, actor, target, effect) and not (effect.get("touch") and chargeable(engine, actor, actor, effect)):
                return reject('TARGET_CONDITION', 'No matching item is in reach.')
    needs = action.parameters.get('target_requires_condition')
    if needs and not any(_bears(engine, actor, target, one) for one in ([needs] if isinstance(needs, str) else needs)):
        from .refusal_words import need
        wanted = [f"bear your {condition_label(one).removesuffix(' Mark')} mark" if '.mark.' in one else need(one.rpartition('.')[2])
                  for one in ([needs] if isinstance(needs, str) else needs)]
        return reject('TARGET_CONDITION', f'No creature in range will do: it must {" or ".join(dict.fromkeys(wanted))}.')
    from .zones import in_users_area
    if not in_users_area(engine, actor, target, action):
        return reject('TARGET_AREA', f"The target must be inside your {action.parameters['typed']['target_inside'].title()}.")
    larger = action.parameters.get('target_larger_by')
    if larger and engine._footprint(target).width_cells < engine._footprint(actor).width_cells + larger:
        return reject('TARGET_CONDITION', f'The target must be at least {larger} sizes larger than you.')
    typed = action.parameters.get('typed') or {}
    if typed.get('unarmed_option') and (most := typed['effects'][0].get('max_size_larger')) is not None:
        from .typed_executor import size_rank
        pair = SimpleNamespace(engine=engine, actor=actor)
        if size_rank(pair, target, 'subject', typed['effects'][0]) > size_rank(pair, actor, 'actor', typed['effects'][0]) + most:
            return reject('TARGET_CONDITION', 'You can grapple or shove a creature at most one size larger than you.')
    if action.parameters.get('target_mark_count'):
        from .mark_limits import count
        mark, number = action.parameters['typed']['target_requires_mark'], action.parameters['target_mark_count']
        marks = [mark] if isinstance(mark, str) else mark
        if sum(count(engine, actor, target, one) for one in marks) < number:
            from .mark_limits import paired
            if not any(paired(engine, actor, target, e['pair_marks']) for e in typed['effects'] if e.get('pair_marks')):
                return reject('TARGET_CONDITION', f'The target must bear {number} of your {" or ".join(marks)}s.')
    if action.parameters.get('target_requires_state'):
        from .event_filters import _in_state
        required = action.parameters['target_requires_state']
        for state in required if isinstance(required, list) else [required]:
            if _in_state(engine, actor, target, state):
                continue
            from .refusal_words import need
            return reject('TARGET_CONDITION', f'No creature in range will do: it must {need(state)}.')
    if action.parameters.get('needs_hold'):
        from .hold_position import hold_on
        held, wanted = hold_on(engine, actor, target), action.parameters['needs_hold']
        if held is None or wanted not in ('any', held):
            return reject('TARGET_CONDITION', {'new': 'Only right after you Grapple the creature, in the same turn.',
                                               'kept': 'Only at the start of your turn, before you move or act, on a creature you still hold.'}
                          .get(wanted, 'You must be Grappling the creature.'))
    if (action.parameters.get('typed') or {}).get('requires_hearing'):
        from .speech import can_hear_from
        if not can_hear_from(engine, actor, target, action.source_definition_id):
            return reject('TARGET_HEARING', 'This action requires a target that can hear it.')
    from .typed_executor import recipients as absence_recipients
    reply = absence_recipients(engine, actor, target, action)
    if reply is not None:
        if type(reply) is not bool:
            raise ValueError('recipient_allowed must return None or a boolean')
        if not reply:
            plugin_denial('recipient_unavailability', engine, actor, action, target)
            return False
    return True
