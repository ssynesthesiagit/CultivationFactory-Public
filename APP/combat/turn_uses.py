"""Typed per-turn usage clocks shared by native turns and typed consumers.

Only explicitly per-turn namespaces participate. Ordinary owner-turn flags,
round counters and untyped historical modifier gates retain their clocks.
"""

PER_TURN_PREFIXES = ("typed_once_turn:", "once_per_turn:", "creature_kind_once:")


def current_turn_key(engine):
    """Stable scalar identity for the currently active creature turn."""
    state = engine.state
    return f"{state.round_number}:{state.current_slot_index}:{state.current_actor_id}"


def modifier_period(mechanic, modifier):
    """Preserve the printed owner-turn qualification, independent of ability ID."""
    import re
    if modifier.get('limit') != 'once_per_turn':
        return None  # old round/unspecified modifier records keep their existing gate
    trigger = str((mechanic.get('activation') or {}).get('trigger') or '').lower()
    return 'owner_turn' if re.search(r'\b(?:each of your turns|your turn|your own turn)\b', trigger) else 'turn'


def usage_explanations(typed, names=None, action_name='This action'):
    """Shared player-facing refresh wording for Table and sheet action descriptions."""
    rows = set()
    names = names or {}
    def visit(node, nested=False):
        if isinstance(node, list):
            for child in node:visit(child, nested)
        elif isinstance(node, dict):
            label = node.get('source_modifier_name') or names.get(node.get('source_modifier')) or node.get('name')
            if not label:
                kinds = node.get('damage_types') or []
                label = ' and '.join(str(k).replace('_',' ').title() for k in kinds) + ' damage' if kinds else 'This effect'
            label = label + ' bonus' if nested else action_name
            period = 'turn' if node.get('once_per_turn') else node.get('modifier_once_period') or node.get('once')
            if period in ('turn','owner_turn','round'):rows.add((label,period,nested))
            for key in ('effects','on_hit','on_miss','on_fail','on_success'):visit(node.get(key), True)
    visit(typed)
    wording = {'turn': "Once per turn: available again at the start of the next creature's turn.",
               'owner_turn': "Once on your turn only: available again at the start of your next turn.",
               'round': "Once per round: available again at the start of the next round."}
    text = ' '.join(f'{label}: {wording[period]}' for label,period,_ in sorted(rows))
    if rows and all(nested for _,_,nested in rows):
        text += ' The underlying action keeps its normal action and reaction rules.'
    return text


def reset_at_turn_start(engine):
    """Reset all creatures' typed per-turn uses, recording each changed key set.

Called before start-of-turn expiry/triggers, including skipped creature turns.
No matching flags means no event and no change. Keys are sorted for replay.
The historical once_per_turn:_round_ namespace belongs to the round clock;
retain it for old saves as well as current Initiative checkpoints.
"""
    for actor_id, actor in sorted(engine.state.actors.items()):
        keys = sorted(key for key in actor.turn_flags if key.startswith(PER_TURN_PREFIXES)
                      and not key.startswith('once_per_turn:_round_'))
        if not keys:
            continue
        for key in keys:
            del actor.turn_flags[key]
        engine._append_event("PER_TURN_USES_RESET", "system:combat.turn", actor_id=actor_id,
                             payload={"keys": keys, "turn_actor_id": engine.state.current_actor_id})


from typing import Any
from .hook_queries import actor_action

CONDITION = 'condition:typed.response_round'


def available(engine: Any, actor: Any, group: str) -> bool:
    return not any(c.condition_id == CONDITION and c.data.get('group') == group
                   and c.data.get('round') == engine.state.round_number for c in actor.conditions.values())


def groups(value: Any):
    if isinstance(value, dict):
        if value.get('type') == 'response_use' and value.get('group'):
            yield value['group']
        for child in value.values():
            yield from groups(child)
    elif isinstance(value, list):
        for child in value:
            yield from groups(child)


def consume(engine: Any, actor: Any, group: str, source: str, name: str = 'Response') -> None:
    """Commit one accepted allowance; callers own admission and other costs."""
    if not available(engine, actor, group):
        raise ValueError('This response has already been used this round')
    from .ext.condition_ownership import remove_instance
    for iid, c in list(actor.conditions.items()):
        if c.condition_id == CONDITION and c.data.get('group') == group:
            remove_instance(engine, actor, iid, source)
    engine._apply_condition(actor, CONDITION, source, actor.entity_id, expires_on='UNTIL_REMOVED',
        data={'group': group, 'round': engine.state.round_number,
              'label': f'{name}: already used this round'})


def use(ctx: Any, row: dict) -> None:
    consume(ctx.engine, ctx.actor, row['group'], ctx.source, row.get('name', 'Response'))


def reaction_allowed(engine: Any, actor: Any, row: dict) -> bool | None:
    return False if any(not available(engine, actor, group) for group in groups(row.get('effects') or [])) else None


def candidate_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
    return False if any(not available(engine, actor, group) for group in groups(typed.get('effects') or [])) else None


def clear_old_round(engine: Any, event: Any) -> None:
    """Retire stale display trackers when the next actual round begins."""
    if event.event_type != 'ROUND_STARTED':
        return
    from .ext.condition_ownership import remove_instance
    for actor in engine.state.actors.values():
        for iid, c in list(actor.conditions.items()):
            if c.condition_id == CONDITION and c.data.get('round') != engine.state.round_number:
                remove_instance(engine, actor, iid, 'system:response_round.expiry')


def tracker_status_description(engine: Any, holder: Any, row: dict, data: dict) -> dict | None:
    """Say on the tracker card which response is spent, and when it comes back. Built from the stored label only."""
    if str(row.get('condition_id') or '') != CONDITION:
        return None
    label = str((data or {}).get('label') or '')
    name = label.removesuffix(': already used this round').strip() or 'Response'
    return {'text': f'{name} has already been used this round; it is available again when the next round begins.',
            'duration': 'until the next round begins'}



from typing import Any



_NICK_USED = "weapon_mastery_nick_extra_attack_used"


def _is_nick_extra(action: Any) -> bool:
    """A Nick weapon's off-hand attack, or an action compiled to replace one (typed.replaces_attack provenance)."""
    typed = (getattr(action, "parameters", {}) or {}).get("typed") or {}
    replaced = typed.get("replaces_attack") or {}
    if replaced:
        source, mastery = str(replaced.get("source_definition_id") or ""), replaced.get("mastery")
    else:
        source, mastery = str(getattr(action, "source_definition_id", "")), typed.get("mastery")
    return "#offhand" in source and mastery == "Nick"


def nick_extra_attack_available(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """All Nick off-hand buttons and their replacements share one Attack-action use during the actor's turn."""
    if _is_nick_extra(action) and actor.turn_flags.get(_NICK_USED):
        return False
    return None


def spend_nick_extra_attack(engine: Any, actor: Any, action: Any) -> None:
    """Spend the shared Nick use when its extra attack (or a replacement for it, attack roll or save) is made."""
    if _is_nick_extra(action):
        actor.turn_flags[_NICK_USED] = True
    return None


def choose_cleave_target(ctx: Any, effect: dict[str, Any], eligible_targets: list[Any], preferred_target_id: str) -> str | None:
    """Ask for the optional Cleave target; None for any other effect that uses this seam."""
    if effect.get("type") != "cleave":
        return None
    from .ext.needle import ask, checkpoint_id

    first = ctx.target
    options = [actor.entity_id for actor in eligible_targets]
    labels = {actor.entity_id: actor.display_name for actor in eligible_targets}
    picked = ask(
        ctx.engine, ctx.intent,
        checkpoint_id(ctx.engine, "cleave", ctx.actor.entity_id, first.entity_id, ctx.source),
        ctx.actor, "choice:needle.cleave", options, labels=labels,
        prompt=(f"After your {ctx.action.display_name} hits {first.display_name}, use Cleave to make one extra attack "
                "against a different creature within 5 feet of it and within your reach? Cleave works once per turn; "
                "declining keeps it for a later hit this turn. It costs no extra action or resource."),
        preferred=[preferred_target_id], allow_decline=True, automatic=True,
        target_id=first.entity_id, name="Cleave", feature_id=ctx.source,
        prompt_context={"source_definition_id": ctx.source, "action_name": ctx.action.display_name,
                       "action_actor_id": ctx.actor.entity_id, "affected_id": first.entity_id})
    return picked[0] if picked else ""


# A benefit "a creature can receive once per Long Rest" (riders lane 4, 2026-09-29: Meridian Stitch's CP restoration, Life-Line
# Stitch): the ability's typed effects carry a ``mark`` row flagged ``"once_per_creature": true`` that lasts until removed
# (the fight); a creature that already bears that mark, from anyone, is not a legal target of the ability again.
#
# The engine has no rests between fights, so the Long Rest is the fight -- the same reading combat/ext/qi_instability.py takes
# for Regulated Breathing's "once per short rest".  The mark is an ordinary condition (block_mark), so a saved fight replays it.
# Hooks: candidate_allowed (an action) and reaction_subject_allowed (a reaction row), which never turn a benefit on.
# ``once_per_caster`` scopes the same record to the acting cultivator instead of
# granting target-wide immunity; used by Empty-Lung Edict.
from typing import Any



def _walk(rows: Any):
    for row in rows or []:
        if isinstance(row, dict):
            yield row
            for value in row.values():
                if isinstance(value, list):
                    yield from _walk(value)


def limited_marks(effects: Any) -> list[str]:
    return [str(row["mark"]) for row in _walk(effects) if row.get("type") == "mark" and row.get("once_per_creature") and row.get("mark")]


def caster_marks(effects: Any) -> list[str]:
    return [str(row["mark"]) for row in _walk(effects) if row.get("type") == "mark" and row.get("once_per_caster") and row.get("mark")]


def _used(holder: Any, effects: Any, owner: Any) -> bool:
    from .typed_executor import mark_condition_id

    ids = {mark_condition_id(name, owner.entity_id) for name in caster_marks(effects)}
    return _received(holder, limited_marks(effects)) or any(c.condition_id in ids for c in holder.conditions.values())


def _received(holder: Any, names: list[str]) -> bool:
    from .typed_executor import mark_condition_id

    prefixes = tuple(mark_condition_id(name, "") for name in names)  # every owner's
    return any(condition.condition_id.startswith(prefixes) for condition in holder.conditions.values())


def action_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    effects = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("effects")
    if not limited_marks(effects) and not caster_marks(effects):
        return None
    for target_id in candidate.target_ids or ():
        holder = engine.state.actors.get(target_id)
        if holder is not None and _used(holder, effects, actor):
            return False
    return None


def once_reaction_allowed(engine: Any, reactor: Any, other: Any, row: dict[str, Any]) -> bool | None:
    return False if other is not None and _used(other, row.get("effects"), reactor) else None
