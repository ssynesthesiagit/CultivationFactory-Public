"""Pure creature-recipient contract for native menus and attack declaration queries.

Activation (economy, resources, readiness, available weapons) is deliberately a
separate question. Pair and other ability-specific restrictions live in plug-ins.
"""
import copy
from dataclasses import replace
from typing import Any

from .relations import relation, ALLY, ENEMY
from .read_queries import pure


@pure
def allowed(engine, actor, target, action, *, allow_remembered=False):
    """Creature eligibility; candidate builders may explicitly bind a remembered aim.

    A rider's ordinary creature query never treats a remembered square as proof
    that the creature is there. Only a validated location candidate opts in.
    """
    from .target_knowledge import knowledge
    from .action_legality import deny, plugin_denial
    def reject(code, reason):
        deny(action.source_definition_id, code, reason, stage=1)
        return False
    from .targeting import reason as targeting_reason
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
    hostile = kind in {'HOSTILE_ENTITY', 'HOSTILE_ENTITY_OR_SELF'}
    if hostile:
        if relation(engine, actor, target) != ENEMY and not (kind == 'HOSTILE_ENTITY_OR_SELF' and target is actor):
            return reject('TARGET_RELATION', 'This action requires an enemy target.')
    elif kind == 'ALLY_OR_SELF':
        if relation(engine, actor, target) != ALLY:
            return reject('TARGET_RELATION', 'This action requires you or an ally as its target.')
    elif kind == 'ANY_CREATURE':
        pass  # team-neutral printed creature domain; ordinary restrictions still apply
    elif kind in {'SELF', 'SELF_OR_CELL'}:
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
                       and (c.data or {}).get('allows_harming_source') is not True
                       for c in actor.conditions.values()):
        return reject('CHARMED', 'You cannot use this harmful action against the creature charming you.')
    needs = action.parameters.get('target_requires_condition')
    if needs and not engine._has_condition(target, needs):
        return reject('TARGET_CONDITION', 'The target does not have the effect required by this action.')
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


# --- extra_targets (moved verbatim from combat/ext/extra_targets.py)
# More creatures than the one aimed at, "up to N creatures of your choice" (rider lane 3, 2026-09-29).
#
#   extra_targets  {"count": "pb" | "double_pb" | 3, "sight": true, "range_ft": 60, "within_ft_of_first": 10, "effects": [...]}
#
# "Target: Creatures of your choice up to your Proficiency Bonus ... Each target must be able to perceive you and must make a Wisdom saving throw" (Face That
# Halts the Army); "Creatures of your choice up to twice your Proficiency Bonus that can perceive you" (Beauty Beyond Form).  The table offers such an ability
# against one creature at a time (the one the user aims at); the existing bounded choice transport selects up to ``count`` creatures
# within ``range_ft`` (the ability's own range by default) that can perceive the user (``sight``, default on). Allies and the user are eligible
# unless ``who`` is "hostile"; ``area_only`` limits the choice to the compiled area; ``prefer``: "all_hostile" makes every eligible hostile
# creature (up to ``count``) the default pick instead of the aimed one alone. Each chosen creature receives the nested effects.
# The aimed creature is the default, not an instruction to affect additional creatures. A
# target that cannot perceive the user is left out (the aimed one too: nothing happens to it).  Nothing else about the effects changes, so each target
# makes its own saving throw.  ``within_ft_of_first`` additionally requires each chosen creature to stand within that many feet of the aimed creature
# (and never to be it), for a clause that picks the extra creature next to the first one rather than next to the user; the aimed creature keeps its
# own effects either way.  Inert without the key.
def _count(value: Any, numbers: dict[str, Any]) -> int:
    """A printed count through the one amount resolver; a plain number is itself, and at least one is chosen."""
    from .typed_amounts import formula_value

    if isinstance(value, int):
        return max(1, value)
    supplied = {**numbers, "pb": int(numbers.get("pb") or 2)}
    return max(1, int(formula_value(str(value), supplied)[0] or 1))


def extra_targets(ctx: Any, row: dict[str, Any]) -> None:
    from . import stealth
    from .typed_executor import run_effects

    engine, actor = ctx.engine, ctx.actor
    # The already-aimed creature: the first real actor among the context's targets.  Some callers hand
    # ``ctx.target`` a fixture or non-actor entry, which would silently make every "within N feet of the
    # first target" test fail; falling through to the target list keeps those lanes working.
    first = next((subject for subject in (ctx.target, *(ctx.targets or ()))
                  if getattr(subject, "entity_id", None) in engine.state.actors), None)
    # Explicit zero means the already-resolved area supplies the bounds; absence keeps the action's range.
    reach = int(row.get("range_ft", ctx.action.range_ft) or 0)
    if row.get("action_reach"):
        from .attack_reach import maximum
        reach = int(maximum(engine, actor, ctx.action) or 0)
    sight = row.get("sight", True)
    # "Choose one additional creature within 10 feet of the target" (Nine-Needle Cascade): the extra
    # creature is picked relative to the already-aimed one, not to the user, so it gets its own,
    # independent distance test.  General: any "another creature near your first target" clause uses it.
    near_first = row.get("within_ft_of_first")
    # A clause that measures the extra creature from the already-aimed one ("within 10 feet of the
    # target") is not bounded by how far the extra creature stands from the user, so such a row turns
    # the user-distance test off with ``range_from_user: false``.  Absent, behaviour is unchanged.
    from_user = row.get("range_from_user", True)

    def eligible(other: Any) -> bool:
        from .effect_eligibility import resists, ability_id
        if row.get("exclude_self") and other is actor:
            return False
        if row.get("legal_recipient"):
            from .recipients import allowed
            if not allowed(engine, actor, other, ctx.action):
                return False
        if row.get("requires_perception") and other is not actor:
            from .senses import perceives

            if not perceives(engine, actor, other) or not engine._line_of_sight_actor_to_actor(actor, other):
                return False
        return other.active and (row.get("who") != "hostile" or other.team_id != actor.team_id) and not resists(actor.entity_id, other, ability_id(ctx), "immune") and (not from_user or not reach or engine._distance_actor_to_actor(actor, other) <= reach) and (
            not near_first or (first is not None and other is not first and engine._distance_actor_to_actor(first, other) <= int(near_first))) and (
            not sight or other is actor or (stealth.sees(engine, other, actor) and engine._line_of_sight_actor_to_actor(actor, other)))

    pool = list(ctx.targets) if row.get("area_only") else list(engine.state.actors.values())
    others = sorted((other for other in pool if eligible(other)),
                    key=lambda other: (engine._distance_actor_to_actor(actor, other), other.entity_id))
    from .ext import needle

    options = [other.entity_id for other in others]
    count = len(options) if row.get("count") == "any" else _count(row.get("count"), ctx.numbers)
    preferred = [first.entity_id] if first is not None and first.entity_id in options else [other.entity_id for other in others if other.team_id != actor.team_id][:1]
    default_count = None
    automatic = True
    default = "first"
    if row.get("prefer") == "hostile_or_decline":
        # An optional harmful rider may still target allies by player choice,
        # but the automatic controller declines when it has no enemy recipient.
        preferred = [other.entity_id for other in others if other.team_id != actor.team_id][:count]
        automatic = bool(preferred)
        default = "first" if preferred else "decline"
    if row.get("prefer") == "all_hostile":
        # "Make saber attacks against up to your Proficiency Bonus creatures within reach" (Circle-Cleaving Saber, rider lane C5): with
        # no answer the user takes every hostile creature it may, the aimed one first.
        preferred = list(dict.fromkeys([*preferred, *[other.entity_id for other in others if other.team_id != actor.team_id]]))[:count]
        default_count = len(preferred)
    side = row.get("automatic_recipients")
    automatic_ids = None
    if side in {"enemies", "allies", "allies_and_self"}:
        automatic_ids = [other.entity_id for other in others
                         if (other.team_id != actor.team_id if side == "enemies"
                             else other.team_id == actor.team_id and
                             (side == "allies_and_self" or other is not actor))]
    ids = needle.ask(engine, ctx.intent, needle.checkpoint_id(engine, "BEAUTY_TARGETS", ctx.source), actor,
                     "choice:needle.beauty_targets", options, labels={other.entity_id: other.display_name for other in others},
                     prompt=(str(row["choice_prompt"]).format(action=ctx.action.display_name, actor=actor.display_name,
                              first=first.display_name if first else "the original creature") if row.get("choice_prompt") else
                             f"{ctx.action.display_name}: {actor.display_name} chooses creatures affected by this action"),
                     name=str(row.get("choice_name") or ctx.action.display_name), preferred=preferred, minimum=0, maximum=count, allow_decline=True,
                     default_count=default_count, automatic=automatic, default=default, automatic_options=automatic_ids)
    chosen = [engine.state.actors[entity_id] for entity_id in ids if entity_id in options][:count]
    if chosen:
        run_effects(replace(ctx, targets=chosen, target=chosen[0] if len(chosen) == 1 else None), copy.deepcopy(row.get("effects") or []))
