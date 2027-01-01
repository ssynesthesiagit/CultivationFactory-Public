"""One evented standing transition, shared by turn starts and explicit abilities."""

from typing import Any

SOURCE = 'system:combat.stand_up'
RESTRAINT = 'condition:typed.cannot_stand'


def may_stand(engine, actor):
    if any(c.data.get('cannot_stand') is True for c in actor.conditions.values()):
        return False
    return None


def cannot_stand(ctx, eff):
    target = ctx.target or ctx.actor
    ctx.engine._apply_condition(target, RESTRAINT, ctx.source, ctx.actor.entity_id,
        expires_on=eff['expires_on'], data={'cannot_stand': True, 'label': eff['label']})


def prone_conditions(actor):
    """Return conditions whose rule ends on standing, regardless of expiry.

    Typed conditions use the shared rule-instance reader (including inline
    rules and suppression). The character runtime's core conditions use the
    same named rules, without changing their serialized IDs or deadlines.
    """
    from .typed_executor import condition_rule_instances, rules
    instances = condition_rule_instances(actor)
    resolved = {condition.instance_id for condition, _rule in instances}
    table = rules()['conditions']
    for condition in actor.conditions.values():
        if (condition.condition_id.startswith('condition:core.') and condition.instance_id not in resolved
                and not condition.data.get('suppressed')):
            name = condition.condition_id.removeprefix('condition:core.')
            instances.append((condition, table.get(name, {})))
    return [condition for condition, rule in instances if rule.get('ends_on_stand_up')]


def walking_extra(engine, actor):
    """Condition-defined extra feet per foot walked; duplicate conditions do not stack."""
    from .source_compilation import has_trait
    from .typed_executor import condition_rules
    if has_trait(engine, actor, 'free_crawl'):
        return 0
    return max((int(row.get('walking_extra_cost', 0)) for row in condition_rules(actor)), default=0)


def allows_jumping(actor):
    """Pure condition restriction, independent of extra walking costs."""
    from .typed_executor import condition_rules
    return not any(row.get('no_jumping') for row in condition_rules(actor))


def _standing_cost_parts(engine, actor, *, cost=None, ignore_speed=False):
    """Return the standing base and additive burdens after pure eligibility checks."""
    from .movement_costs import standing_extra
    from .source_compilation import stand_cost
    if not prone_conditions(actor) or not actor.active or actor.life_state is not None:
        return None
    speed = engine._effective_speed(actor)
    if speed <= 0 and not ignore_speed:
        return None
    if may_stand(engine, actor) is False:
        return None
    if cost is not None:
        if type(cost) is not int or cost < 0:
            raise ValueError('standing cost must be a nonnegative integer')
        return cost, 0
    from .tempers import active
    base = 5 if 'Lame' in active(actor) else speed // 2
    answer = stand_cost(engine, actor, base)
    if answer is not None:
        if type(answer) is not int or answer < 0:
            raise ValueError('stand_cost must return None or a nonnegative integer')
        base = min(base, answer)
    extra = standing_extra(engine, actor) or 0
    if type(extra) is not int or extra < 0:
        raise ValueError('stand_extra_cost must return None or a nonnegative integer')
    return base, extra


def standing_cost(engine, actor, *, cost=None, ignore_speed=False, include_offers=True, check_budget=True):
    """Pure eligibility/cost query shared by offers and the standing transition.

    An explicit cost bypasses cost providers, not standing vetoes. ignore_speed
    permits standing at zero Speed; neither override bypasses the movement budget.
    Return None when ineligible, otherwise nonnegative integer feet (including 0).
    ``include_offers`` no longer changes the price (no engine rule offers a cheaper stand).
    """
    parts = _standing_cost_parts(engine, actor, cost=cost, ignore_speed=ignore_speed)
    if parts is None:
        return None
    total = sum(parts)
    return total if not check_budget or actor.movement_remaining_ft >= total else None


def stand_up(engine, actor, *, source_id=SOURCE, cost=None, ignore_speed=False):
    """Stand once, remove all Prone instances, then publish STOOD_UP.

    Explicit abilities may supply a cost and ignore zero Speed, but cannot bypass
    a stand_allowed veto. Ordinary standing requires positive effective Speed.
    No eligible Prone, no allowance, or a veto makes no changes and emits no event.
    """
    parts = _standing_cost_parts(engine, actor, cost=cost, ignore_speed=ignore_speed)
    cost = None if parts is None else sum(parts)
    # Every path, including an explicit ability supplied cost, must fit the
    # actor's remaining movement before any conditions or events are changed.
    if cost is not None and actor.movement_remaining_ft < cost:
        cost = None
    if cost is None:
        return False
    conditions = prone_conditions(actor)
    before = actor.movement_remaining_ft
    actor.movement_remaining_ft -= cost
    for condition in conditions:
        del actor.conditions[condition.instance_id]
        engine._append_event('CONDITION_REMOVED', source_id, actor_id=actor.entity_id,
            target_ids=(actor.entity_id,), payload={'instance_id': condition.instance_id,
                'condition_id': condition.condition_id, 'checkpoint': 'STAND_UP'})
    engine._append_event('STOOD_UP', source_id, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
        payload={'movement_before': before, 'movement_after': actor.movement_remaining_ft, 'cost_ft': cost,
                 'log': f'{actor.display_name} stands up, spending {cost} feet of movement.'})
    from .typed_reactions import on_creature_event

    on_creature_event(engine, actor, "stood_up", source_id=source_id)
    return True


def escape_stage(grips: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """Return the current layer of holds an escape attempt can end.

    A pin sits on top of a grapple: an escape ends pins first, leaving the
    grapple for a later attempt. Shared by ordinary and feature-granted escapes.
    """
    pins = [(iid, condition) for iid, condition in grips
            if condition.condition_id.rsplit(".", 1)[-1] == "pinned"]
    return pins or grips


HOLDS = ("grappled", "restrained", "pinned", "bound")
PHYSICAL, SPIRITUAL = {"STR", "DEX", "CON"}, {"INT", "WIS", "CHA"}


def is_hold(condition_id: str) -> bool:
    """A grip, restraint, pin or Chains Bound, for escape reporting only."""
    name = str(condition_id or "").rsplit(".", 1)[-1]
    return name in HOLDS


def how_for(ability: Any, holder: Any, by: Any = None) -> str:
    """The printed kind of escape for a check or save made with ``ability``: another creature doing it is outside help."""
    if by is not None and holder is not None and getattr(by, "entity_id", by) != getattr(holder, "entity_id", holder):
        return "outside_assistance"
    return "spiritual" if str(ability or "").upper()[:3] in SPIRITUAL else "physical"


def movement_how(payload: Any) -> str:
    """The kind of escape for a hold that a MOVEMENT_COMMITTED broke (its payload): teleport, forced, or its own move."""
    payload = payload or {}
    return "teleportation" if payload.get("teleport") else "forced_movement" if payload.get("forced") else "physical"


def _hold(condition: Any) -> dict[str, str]:
    out = {"instance_id": str(condition.instance_id), "condition_id": str(condition.condition_id),
           "source": str(condition.source_definition_id or ""), "owner": str(condition.source_actor_id or "")}
    # A Substantial Phantasm hold names its figment, so a Study that frees the creature can recognize that exact image.
    if zone := str((getattr(condition, "data", None) or {}).get("figment_zone") or ""):
        out["figment_zone"] = zone
    return out


def escaped(engine: Any, holder: Any, held: Any, how: str, *, by: Any = None, source: str = "", way: str = "",
            object_id: str = "") -> None:
    """Report that ``holder`` got out of ``held`` (hold instances only are reported; others are ignored)."""
    if holder is None:
        return
    holds = [_hold(c) for c in held or () if c is not None and is_hold(c.condition_id)]
    if not holds:
        return
    record = {"holder": holder.entity_id, "by": str(getattr(by, "entity_id", by) or holder.entity_id), "how": str(how),
              "way": str(way), "object": str(object_id or ""), "source": str(source or holds[0]["source"]),
              "at": {"x": int(holder.position.x), "y": int(holder.position.y)}, "holds": holds}
    from .save_adjustments import on_repeat_success

    on_repeat_success(engine, record)
    from .typed_reactions import on_event

    on_event(engine, {"kind": "escaped", "actor": holder, "subject": engine.state.actors.get(holds[0]["owner"], holder), "source_id": record["source"]})


def stayed_held(engine: Any, holder: Any, grips: Any, source: str) -> None:
    """The event "escape_failed": ``holder`` rolled to get out of a hold and did not; the subject is whoever holds it."""
    from .typed_reactions import on_creature_event

    owner = next((engine.state.actors.get(c.source_actor_id) for c in grips or () if is_hold(c.condition_id)), None)
    if owner is not None:
        on_creature_event(engine, holder, "escape_failed", target=owner, source_id=source)


# ---------------------------------------------------------------------- the engine's own end-of-turn repeat saves
def _applied(engine: Any, instance_id: str) -> Any | None:
    """The CONDITION_APPLIED event of a (now removed) instance: who applied it and with what."""
    for event in reversed(engine.events):
        if event.event_type == "CONDITION_APPLIED" and (event.payload or {}).get("instance_id") == instance_id:
            return event
    return None


def _save_ability(engine: Any, holder_id: str, sequence: int) -> str:
    for event in reversed(engine.events):
        if event.sequence >= sequence:
            continue
        if event.event_type == "SAVE_ROLLED" and event.actor_id == holder_id:
            payload = event.payload or {}  # the roll: reason "SAVE:<source>:<ABILITY>"
            return str(payload.get("ability") or str(payload.get("reason") or "").rsplit(":", 1)[-1])
        if event.event_type in ("TURN_STARTED", "INTENT_ACCEPTED"):
            break
    return ""


def _repeat_save(engine: Any, event_type: str, kwargs: Any) -> None:
    """A hold ended by its end-of-turn repeat save (gate2 rolls it; its removal event says ``repeat_save``)."""
    if event_type != "CONDITION_REMOVED":
        return
    payload = kwargs.get("payload") or {}
    if not payload.get("repeat_save") or not is_hold(str(payload.get("condition_id") or "")):
        return
    targets = tuple(kwargs.get("target_ids") or ())
    holder = engine.state.actors.get(targets[0] if targets else "")
    applied = _applied(engine, str(payload.get("instance_id") or ""))
    if holder is None or applied is None:
        return
    from types import SimpleNamespace

    event = kwargs.get("originating_event")
    sequence = int(getattr(event, "sequence", 0) or engine.state.event_sequence)
    gone = SimpleNamespace(instance_id=str(payload.get("instance_id")), condition_id=str(payload.get("condition_id")),
                           source_definition_id=applied.source_definition_id, source_actor_id=applied.actor_id)
    escaped(engine, holder, [gone], how_for(_save_ability(engine, holder.entity_id, sequence + 1), holder),
            by=holder, source=applied.source_definition_id, way="repeat_save")


BODY_PART_PREFIX = "body:"


def _physical_grapple(ctx: Any, effect: dict[str, Any]) -> bool:
    if effect.get("grappling_part") or (effect.get("condition_data") or {}).get("grappling_part"):
        return True
    typed = getattr(ctx, "typed", {}) or {}
    return typed.get("unarmed_option") == "grapple"


def _holds(engine: Any, actor: Any, *, one_hand: str = "") -> list[tuple[Any, Any]]:
    """With one_hand (action label), take the occupants of one chosen gripping hand."""
    from .carry import physical_holds
    from .save_context import pick
    holds = physical_holds(engine, actor)
    if one_hand and holds:
        parts = {grip.data["grappling_part"] for _, grip in holds}
        labels = {p["id"]: p["label"] for p in _parts(engine, actor) if p["id"] in parts}
        chosen = pick(engine, actor, "grip", one_hand, list(labels), subject=actor, labels=labels, optional=False)
        return [(who, grip) for who, grip in holds if grip.data["grappling_part"] in chosen]
    return holds


def _parts(engine: Any, actor: Any) -> list[dict[str, str]]:
    from .carry import hand_parts
    return [{"id": part, "label": part.removeprefix("hand:").replace("_", " ").title() + " hand"}
             for part in hand_parts(engine, actor)]


def _free_parts(engine: Any, actor: Any, subject: Any) -> list[dict[str, str]]:
    """A rule ``per_hand: {size: Huge, count: 2, holds: size Large}`` allows sharing a hand."""
    from .carry import occupancy, free_hands
    from .dynamic_size import current_category
    from .event_filters import _in_state
    from .typed_executor import condition_rules
    occupied = occupancy(engine, actor)
    hands = free_hands(engine, actor, occupied=occupied)
    for rule in condition_rules(actor) if occupied else ():
        cap = rule.get("per_hand")
        if cap and current_category(engine, actor) == cap["size"] and _in_state(engine, actor, subject, cap["holds"]):
            for who, grip in _holds(engine, actor):
                hand = grip.data["grappling_part"]
                if len(occupied[hand]) < cap["count"] and _in_state(engine, actor, who, cap["holds"]):
                    hands += (hand,)
    return [part for part in _parts(engine, actor) if part["id"] in hands
            or part["id"].startswith(BODY_PART_PREFIX) and part["id"] not in occupied]


def _choose_part(ctx: Any, subject: Any, effect: dict[str, Any]) -> str | None:
    engine, actor = ctx.engine, ctx.actor
    explicit = effect.get("grappling_part") or (effect.get("condition_data") or {}).get("grappling_part")
    parts = _free_parts(engine, actor, subject)
    if isinstance(explicit, str):
        return explicit if any(part["id"] == explicit for part in parts) else None
    if not parts:
        return None
    held = {grip.data["grappling_part"] for _, grip in _holds(engine, actor)}
    if len(parts) == 1 or not any(part["id"].startswith(BODY_PART_PREFIX) or part["id"] in held for part in parts):
        return parts[0]["id"]  # empty hands are all alike
    from .save_context import pick
    labels = {part["id"]: part["label"] for part in parts}
    return pick(engine, actor, "grapple_part", ctx.action.display_name, list(labels), subject=subject, labels=labels,
                preferred=list(labels)[:1], optional=False, intent=ctx.intent, choose="Choose the gripping hand or body part.")[0]


def hide_grapple_without_part(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is None or (action.parameters.get("typed") or {}).get("unarmed_option") != "grapple":
        return None
    return False if not _free_parts(engine, actor, engine.state.actors[candidate.target_ids[0]]) else None


def record_grappling_part(ctx: Any, subject: Any, effect: dict[str, Any]) -> dict[str, Any] | bool | None:
    if effect.get("condition") != "grappled" or not _physical_grapple(ctx, effect):
        return None
    part = _choose_part(ctx, subject, effect)
    if part is None:
        return False

    return {"data": {"grapple_source": "physical", "grappling_part": part}}


def _remove_part_holds(engine: Any, actor: Any, unavailable: set[str] | None, reason: str) -> None:
    for target, row in _holds(engine, actor):
        if unavailable is not None and (row.data or {}).get("grappling_part") not in unavailable:
            continue
        target.conditions.pop(row.instance_id, None)
        engine._append_event("CONDITION_REMOVED", row.source_definition_id, actor_id=actor.entity_id,
                             target_ids=(target.entity_id,), payload={"condition_id": row.condition_id,
                             "instance_id": row.instance_id, "reason": reason})


def maintains_on_incapacity(engine: Any, actor: Any) -> bool:
    """Pure public exception query shared by physical-hold lifecycle consumers.

    Removing an inactive/dead holder still ends its holds. An active holder may
    preserve them through Incapacitated, without gaining actions or reactions.
    """
    if not actor.active:
        return False
    return False


def release_holds_on_incapacity(engine: Any, actor: Any, event: dict[str, Any]) -> None:
    if not maintains_on_incapacity(engine, actor):
        _remove_part_holds(engine, actor, None, "GRAPPLER_INCAPACITATED")


def reconcile_body_eligibility(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type != "CONDITION_APPLIED":
        return
    payload = kwargs.get("payload") or {}
    condition_id = payload.get("condition_id")
    if condition_id not in {"condition:typed.prone", "condition:typed.restrained"}:
        return
    for actor_id in kwargs.get("target_ids") or ():
        actor = engine.state.actors.get(actor_id)
        if actor is not None:
            reconcile_feature_parts(engine, actor)


def reconcile_feature_parts(engine: Any, actor: Any) -> None:
    eligible = {part["id"] for part in _parts(engine, actor)}
    held_body_parts = {(row.data or {}).get("grappling_part") for _, row in _holds(engine, actor)}
    _remove_part_holds(engine, actor, {part for part in held_body_parts
                                      if isinstance(part, str) and part.startswith(BODY_PART_PREFIX)
                                      and part not in eligible},
                       "MAINTAINING_PART_UNAVAILABLE")
