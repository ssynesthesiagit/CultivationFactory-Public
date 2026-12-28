"""Shared later-hit data contract for the authority builder, factory_compiler and
typed_executor. Only the builder derives English; runtime consumers require the
sealed field. Code-built immediate extra_damage rows explicitly carry on_hit_bonus=None.
"""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

_ON_HIT_BONUS = re.compile(
    r"\b(?:once (?:per|each) turn,?\s*when|the (?:first|next) time)\s+(?:(?:during each of your turns|each turn),?\s*)?"
    r"you\s+(?:hit|deal damage|damage)\b|\bonce per turn when (?:you|it) hits?\b|\byour first\b[^.;]*\bhit each turn\b", re.I)
_FIRST_NAMED_HIT = re.compile(r"\byour first\s+(.+?)\s+hit each turn\b", re.I)
_ON_HIT_CLAUSE = re.compile(r"\b(?:hits?|deal damage|damage)\b(.*?)(?:,\s*(?:you|deal|add|it|the)\b|[.;]|$)", re.I)
_ON_HIT_BOUND = re.compile(r"\bwhen you (?:damage|hit) it\b", re.I)
_DAMAGE_TRIGGER = re.compile(r"\bdamage it\b|\bdeal damage\b|\bdamage (?:a|the|that) (?:creature|target)\b", re.I)
_PER_TURN = re.compile(r"\bonce (?:per|each) turn\b|\beach turn\b|\bduring each of your turns\b", re.I)
_NEXT = re.compile(r"\bthe (?:first|next) time\b", re.I)
_HIT = re.compile(r"\bhits?\b", re.I)


def derive_on_hit(effect: dict[str, Any]) -> dict[str, Any] | None:
    """Preserve the executor's old registration, trigger and limit readings exactly.

    trigger=damage also permits non-attack damage; both triggers permit hits.
    attach_to_attack is independent: prose may mention both hit and damage.
    clause retains the existing hit-qualification grammar, not a new interpreter.
    """
    raw = str(effect.get("evidence") or "")
    if not effect.get("deferred") or not _ON_HIT_BONUS.search(raw):
        return None
    evidence = " ".join(raw.split())
    named = _FIRST_NAMED_HIT.search(evidence)
    clause = named or _ON_HIT_CLAUSE.search(
        evidence.split("when", 1)[-1] if "when" in evidence.lower() else evidence)
    limit = None
    if _PER_TURN.search(evidence):
        limit = "once_per_own_turn" if "during each of your turns" in evidence.lower() else "once_per_turn"
    elif _NEXT.search(evidence):
        limit = "next"
    return {
        "trigger": "damage" if _DAMAGE_TRIGGER.search(evidence) else "hit",
        "limit": limit,
        "bound": bool(_ON_HIT_BOUND.search(evidence)),
        "named": bool(named),
        "clause": clause.group(1) if clause else "",
        "attach_to_attack": bool(_HIT.search(evidence)),
    }


def walk_effect_containers(value: Any):
    """Walk nested typed data for the authority builder and saved-fight loader."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_effect_containers(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_effect_containers(child)


def seal_on_hit(mechanics: dict[str, dict]) -> None:
    """Builder boundary, after overlays: explicit reviewed fields (including null) win.

    Walk all containers, including modifier/options and custom effect branches.
    on_hit_bonus is deliberately distinct from the on_hit outcome-list key:
    existing branch walkers must not mistake trigger data for nested effects.
    """
    for value in walk_effect_containers(mechanics):
        if value.get("type") == "extra_damage" and "on_hit_bonus" not in value:
            value["on_hit_bonus"] = derive_on_hit(value)


def require_on_hit(effect: dict[str, Any], source: str) -> dict[str, Any] | None:
    """No runtime text fallback: an unsealed extra_damage is an authoring error."""
    if "on_hit_bonus" not in effect:
        raise ValueError(f"extra_damage missing required on_hit_bonus field (source {source})")
    value = effect["on_hit_bonus"]
    if value is None:
        return None
    if not isinstance(value, dict) or (
        value.get("trigger") not in ("hit", "damage")
        or value.get("limit", ...) not in (None, "next", "once_per_turn", "once_per_own_turn")
        or any(type(value.get(key)) is not bool for key in ("bound", "named", "attach_to_attack"))
        or not isinstance(value.get("clause"), str)
    ):
        raise ValueError(f"extra_damage invalid on_hit_bonus field (source {source})")
    return value


# Shared helpers used by riders_metal, next_damage_bonus and thread_lines.
EXPOSED = "condition:typed.exposed"

# This is bookkeeping, not a separately selectable beneficial condition.
# end_effect's public selection rules exclude the existing mark.* namespace.
SINGLETON = "condition:typed.mark.singleton_benefit:"
SINGLETON_HP = "singleton_temp_hp:"


def resistance_next(ctx: Any, eff: dict[str, Any]) -> None:
    """Grant the user (or the target) Resistance to one next qualifying damage packet, then consume all types.

    Iron-Bone uses this reusable self-buff; other typed self-buffs may use the
    same schema: damage_types plus the ordinary duration/expiry fields, and "from": "target" for only what
    that creature deals. Modifiers
    use damage_resistance_next, grouped by compiled source and source actor.
    typed_reactions weighs them without mutation and consumes the group only
    when a positive matching packet reaches defend, even if Resistance is ignored
    or Immunity prevents damage. Nonmatching/zero packets do not consume it.
    No owned typed action means no operation. Persistent state
    contains ordinary string modifiers; no new expiry or hook is introduced.
    """
    from .typed_executor import effect_expiry

    subject = ctx.actor if eff.get("applies_to") == "self" else ctx.target
    if not ctx.typed.get("source"):
        return
    for kind in dict.fromkeys(str(k).upper() for k in eff.get("damage_types") or []):
        ctx.engine._add_modifier(subject, ctx.source, "damage_resistance_next", "SET", kind,
                                 ctx.target.entity_id if eff.get("from") == "target" else "ALWAYS",
                                 expires_on=effect_expiry(ctx, eff, subject))


def remove_benefit_condition(engine: Any, actor: Any, condition: Any, reason: str) -> None:
    """Remove one instance for singleton benefits, Metal Canon, Thread and Sniper cleanup.

    Preserve unrelated conditions sharing its condition ID.
    """
    if actor.conditions.pop(condition.instance_id, None) is not None:
        engine._append_event("CONDITION_REMOVED", condition.source_definition_id,
                             actor_id=condition.source_actor_id, target_ids=(actor.entity_id,),
                             payload={"condition_id": condition.condition_id,
                                      "instance_id": condition.instance_id, "reason": reason})


def singleton_benefit(ctx: Any, eff: dict[str, Any]) -> None:
    """Replace one owned benefit across compiled choice/cost variants, then run its effects.

    Iron-Bone Internal Method uses this wrapper for its three choices. Any self
    benefit with the same printed singleton rule can reuse it. The source-bound
    mechanic ID is the group; only effects from the prior activation are ended.
    A provenance modifier records attributable temporary HP (integer only). Larger/equal
    pre-existing HP is kept; a later larger grant transfers ownership away.
    The marker's normal engine expiry also ends its attributable temporary HP.
    No matching owned mechanic means no operation.
    """
    from .typed_executor import effect_expiry, run_effects

    mechanic = str(eff.get("mechanic_id") or "")
    if not mechanic or ctx.typed.get("source") != mechanic:
        return
    actor, engine = ctx.actor, ctx.engine
    cid = SINGLETON + mechanic
    old = [c for c in actor.conditions.values() if c.condition_id == cid
           and c.source_actor_id == actor.entity_id]
    for state in old:
        remove_benefit_condition(engine, actor, state, "REPLACED")
        # A cast triggered inside another event does not re-enter event hooks.
        clear_singleton_hp(engine, actor, cid)
        for condition in list(actor.conditions.values()):
            if condition.instance_id != state.instance_id and condition.source_definition_id == state.source_definition_id \
                    and condition.source_actor_id == actor.entity_id:
                remove_benefit_condition(engine, actor, condition, "REPLACED")
        for mid, modifier in list(actor.modifiers.items()):
            if modifier.source_definition_id == state.source_definition_id and modifier.source_actor_id == actor.entity_id:
                del actor.modifiers[mid]
                engine._append_event("MODIFIER_REMOVED", state.source_definition_id, actor_id=actor.entity_id,
                                     target_ids=(actor.entity_id,), payload={"modifier_id": mid, "reason": "REPLACED"})
    before = actor.temporary_hp
    run_effects(ctx, list(eff.get("effects") or []))
    owned = actor.temporary_hp if actor.temporary_hp > before else 0
    if owned:
        engine._add_modifier(actor, ctx.source, SINGLETON_HP + cid, "SET", int(owned), "ALWAYS",
                             expires_on="UNTIL_REMOVED")
    engine._apply_condition(actor, cid, ctx.source, actor.entity_id,
                            expires_on=effect_expiry(ctx, eff, actor, condition=True),
                            data={"label": ctx.action.display_name})


def singleton_temp_hp(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Clear attributable HP when its marker is removed outside a nested event."""
    if event_type != "CONDITION_REMOVED":
        return
    payload = kwargs.get("payload") or {}
    cid = str(payload.get("condition_id") or "")
    if not cid.startswith(SINGLETON):
        return
    for target_id in kwargs.get("target_ids") or ():
        actor = engine.state.actors.get(target_id)
        if actor is not None:
            clear_singleton_hp(engine, actor, cid)


def clear_singleton_hp(engine: Any, actor: Any, cid: str) -> None:
    """Derive remaining owned HP from the retained event log, including nested events.

    The engine suppresses recursive event hooks. Reading the event stream rather
    than updating ownership on each hook also covers damage/grants inside other
    hooks and survives persistent table reload. Stop at this modifier's creation;
    no earlier fight history contributes. Remove provenance before clearing HP.
    """
    from .state_events import is_retained_update

    for mid, modifier in list(actor.modifiers.items()):
        if modifier.target_field != SINGLETON_HP + cid:
            continue
        later = []
        for event in reversed(engine.events):
            if is_retained_update(event.event_type, event.payload or {}):
                continue
            if event.event_type == "MODIFIER_APPLIED" and event.payload.get("modifier_id") == mid:
                break
            if actor.entity_id in event.target_ids and event.event_type in ("TEMP_HP_GRANTED", "DAMAGE_COMMITTED"):
                later.append(event)
        else:
            # Without creation evidence ownership is unknown. Preserve the HP.
            later = None
        owned = int(modifier.value) if later is not None else 0
        for event in reversed(later or []):
            p = event.payload
            if event.event_type == "TEMP_HP_GRANTED" and int(p.get("after") or 0) > int(p.get("before") or 0):
                owned = 0
            elif event.event_type == "DAMAGE_COMMITTED":
                owned = max(0, owned - int(p.get("temporary_hp_absorbed") or 0))
        del actor.modifiers[mid]
        engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=actor.entity_id,
                             target_ids=(actor.entity_id,), payload={"modifier_id": mid, "reason": "BENEFIT_ENDED"})
        if owned:
            before = actor.temporary_hp
            actor.temporary_hp = max(0, before - owned)
            engine._append_event("TEMP_HP_GRANTED", modifier.source_definition_id,
                                 actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"offered": 0, "before": before, "after": actor.temporary_hp})


def expired_singleton_hp(engine: Any, actor: Any) -> None:
    """Expiry hooks run inside TURN events, where nested event hooks are suppressed.

    The standard duration sweep precedes this module's turn hook. Clear orphaned
    provenance markers after it, without introducing a new expiry token.
    """
    for holder in engine.state.actors.values():
        for modifier in list(holder.modifiers.values()):
            if modifier.target_field.startswith(SINGLETON_HP):
                cid = modifier.target_field.removeprefix(SINGLETON_HP)
                if not any(c.condition_id == cid for c in holder.conditions.values()):
                    clear_singleton_hp(engine, holder, cid)


def _owned_zones_of(engine: Any, actor: Any, mechanic_ids: Any) -> list[Any]:
    """The actor's areas made by the listed abilities. Match the compiled mechanic source, not the action ID:
    damage/choice variants are one ability."""
    ids = set(mechanic_ids or [])
    found = []
    for zone in list(engine.state.zones.values()):
        action = engine.action_catalog.get(zone.source_definition_id) if zone.owner_id == actor.entity_id else None
        typed = (action.parameters or {}).get("typed") or {} if action else {}
        if typed.get("source") in ids:
            found.append(zone)
    return found


def replace_owned_zones(ctx: Any, eff: dict[str, Any]) -> None:
    """End this actor's zones from the listed mechanic IDs before creating a replacement.

    Used by Metal's Ten Thousand Blades singleton domain. Other singleton areas
    can use the same effect with their own ``mechanic_ids``. Removal uses
    zones.remove so terrain, inside conditions and events stay in sync. No
    listed IDs, or no matching owned zone, means no change.
    """
    from . import zones

    for zone in _owned_zones_of(ctx.engine, ctx.actor, eff.get("mechanic_ids")):
        zones.remove(ctx.engine, zone, "REPLACED")


def renamable_zones(engine: Any, actor: Any, eff: dict[str, Any]) -> list[Any]:
    return [zone for zone in _owned_zones_of(engine, actor, eff["mechanic_ids"])
            if zone.trigger_profile.get("name") != eff.get("name")]


def rename_zone(ctx: Any, eff: dict[str, Any]) -> None:
    """Turn the actor's standing area from the listed abilities into another printed kind of itself: same squares,
    same remaining duration and Concentration, new name. ``replaces``: the kinds it counted as and no longer does.
    ``set``: what else of the area is different now ({"obscured": "light"}). ``also`` in place of ``name``: one more name
    beside its own."""
    from .zones import _kinds, sync_inside

    for zone in renamable_zones(ctx.engine, ctx.actor, eff):
        named = {"talents": [*(zone.trigger_profile.get("talents") or []), eff["also"]]} if eff.get("also") else {"name": eff["name"]}
        zone.trigger_profile.update(**named, **(eff.get("set") or {}))
        if eff.get("replaces"):
            zone.trigger_profile["profile"] = {**(zone.trigger_profile.get("profile") or {}), "counts_as": [
                kind for kind in _kinds(zone.trigger_profile) if kind not in eff["replaces"]]}
        ctx.engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id,
                                 payload={"zone": zone.model_dump(mode="json")})
    sync_inside(ctx.engine, ctx.source)


# ------------------------------------------------------------------------------------------------ the attack's target
def remember_target(ctx: Any, target: Any) -> str | None:
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_rs_attack_target")
    ctx.engine._rs_attack_target = target.entity_id
    return None


def attack_target(engine: Any) -> Any:
    return engine.state.actors.get(getattr(engine, "_rs_attack_target", None) or "")


# ------------------------------------------------------------------------------------------------ expose


def exposed_bonus(ctx: Any, actor: Any) -> int | None:
    from .paid_relocation import preserve_pending
    preserve_pending(ctx.engine, "_rs_attack_target")
    engine = ctx.engine
    target = attack_target(engine)
    engine._rs_attack_target = None
    if target is None:
        return None
    total = 0
    for condition in list(target.conditions.values()):
        if condition.condition_id == EXPOSED:
            total += int((condition.data or {}).get("bonus") or 0)
            if (condition.data or {}).get("next", True):
                engine._remove_condition(target, condition.condition_id, ctx.source)
    return total or None


# ------------------------------------------------------------------------------------------------ aspect_check
def _check_boost(ctx: Any, name: str, boost: dict[str, Any]) -> int:
    """``boost``: {"plus": 2, "max_formula": "pb"}: each further CP adds this much to the check, up to the most."""
    from .needle import CHOICE, ask, checkpoint_id
    from .resource_costs import of

    engine, actor, plus = ctx.engine, ctx.actor, int(boost["plus"])
    most, pool = int(ctx.numbers.get(boost["max_formula"]) or 0), of(actor, at_least=1)
    steps = min(-(-most // plus), int(actor.resources.get(pool, 0))) if pool else 0
    if steps <= 0:
        return 0
    labels = {str(cp): f"{cp} CP: +{min(plus * cp, most)}" if cp else "No CP" for cp in range(steps + 1)}
    paid = int(ask(engine, ctx.intent, checkpoint_id(engine, "check_boost", ctx.source), actor, CHOICE + "check_boost", list(labels),
                   labels=labels, preferred=["0"], name=ctx.action.display_name, prompt=f"{name}: spend CP to add to the roll?")[0])
    if paid:
        engine._spend_resource(actor, pool, paid, ctx.source)
    return min(plus * paid, most)


def roll_aspect(ctx: Any, name: str, dc: int, check: dict[str, Any] | None = None, against: Any = None) -> Any:
    """The user's Aspect check (d20 + PB + key modifier), rolled and written to the log; ``total`` decides. ``check`` adds
    "area" (what the area it is made against is called), "advantage", a flat "bonus" or "pb", "double_pb_from_cl" and "boost"; a condition rule's check_mode and check_bonus
    (combat/roll_checkpoints.py) name the check they change ({"Qiweaving Check": "pb"})."""
    from .roll_checkpoints import floored
    from .typed_executor import _exhaustion_check_penalty

    engine, actor, numbers, check = ctx.engine, ctx.actor, ctx.numbers or {}, check or {}
    pb = int(numbers.get("pb") or 0)
    bonus = int(check["fixed"]) if check.get("fixed") is not None else pb + int(numbers.get("key_mod") or 0)  # a printed "+7"
    bonus += sum(int(x) for x in (_exhaustion_check_penalty(ctx, actor),) if isinstance(x, int))
    bonus += pb if check.get("bonus") == "pb" else int(check.get("bonus") or 0)
    if subject := against or ctx.target:
        from .typed_executor import condition_rule_instances
        bonus += max((rule["bonus"] for held, rule in condition_rule_instances(subject)
                      if rule.get("aids_check") == name and held.source_actor_id == actor.entity_id), default=0)
    if check.get("double_pb_from_cl") and int(numbers.get("cl") or 0) >= int(check["double_pb_from_cl"]):
        bonus += 2 * pb
    if against is not None:  # the same incoming roll records as an attack, on the subject of the check
        from .roll_modifiers import roll_modifiers
        bonus -= sum(row["amount"] for row in roll_modifiers(engine, against, "checked", ctx.source, target=actor.entity_id, check=name))
    if check.get("boost"):
        bonus += _check_boost(ctx, name, check["boost"])
    reason = f"CHECK:{ctx.source}:{name}"
    with engine.d20_scope({"kind": "check", "actor_id": actor.entity_id, "target_id": ctx.target.entity_id if ctx.target else None,
                           "source_id": ctx.source, "source_actor_id": actor.entity_id, "dc": dc, "reason": reason, "named": check.get("area") or ()}):
        roll = engine.roll_check(modifier=bonus, actor_id=actor.entity_id, reason=reason, skill=name,
                                 modes=(("ADVANTAGE",) if check.get("advantage") else ()) + (("DISADVANTAGE",) if check.get("disadvantage") else ()))
    engine._record_roll(roll)
    roll = floored(engine, actor, roll, dc)
    engine._append_event("CHECK_ROLLED", ctx.source, actor_id=actor.entity_id, target_ids=((against or actor).entity_id,),
                         payload={"actor": roll.model_dump(mode="json"), "dc": dc, "success": roll.total >= dc, "skill": name})
    return roll


def trigger_dc(ctx: Any, source: Any) -> int:
    """A check against the incoming technique, or its user's DC for an ordinary blow or push."""
    from .effect_endings import cultivation_dc
    from .event_filters import in_flight

    incoming = in_flight(ctx.engine)
    if incoming and incoming.actor is source and incoming.numbers.get("save_dc"):
        return incoming.numbers["save_dc"]
    return cultivation_dc(ctx.engine, source)


def aspect_check(ctx: Any, eff: dict[str, Any]) -> None:
    from . import typed_executor

    engine, actor = ctx.engine, ctx.actor
    numbers = ctx.numbers or {}
    if eff.get("dc_of") == "ac" and ctx.target is not None:
        dc = int(ctx.target.armor_class) + engine._ac_modifier(ctx.target)
    elif eff.get("dc_of") == "hit":
        dc = engine._typed_pending_attack["total"]
    elif eff.get("dc_of") == "trigger":
        dc = trigger_dc(ctx, ctx.target)
        # A returned effect uses the DC it was checked against, not the responder's.
        ctx = replace(ctx, typed={**ctx.typed, "numbers": {**numbers, "save_dc": dc}})
    elif eff.get("dc_of") == "save_dc":
        dc = int(numbers.get("save_dc") or 10)
    elif eff.get("dc_of") == "target_save_dc":
        # "against the target's Save DC": the target
        # creature's own Cultivation Save DC, the way Eight-Gate Diagnosis reads it. A target the table has no compiled
        # numbers for has no Save DC, so the printed check stays with the GM rather than rolling against a number invented here.
        from .source_expressions import numbers_of

        target_dc = numbers_of(engine, ctx.target).get("save_dc") if ctx.target is not None else None
        if target_dc is None:
            ctx.rider(f"{eff.get('name') or 'Check'}: {ctx.target.display_name if ctx.target is not None else 'the target'}"
                      " has no Cultivation Save DC on the table, so the GM makes this check by hand.")
            return
        dc = int(target_dc)
    elif eff.get("dc_of") == "maker":  # the Save DC of whoever put the named "condition" on the target
        from .source_expressions import numbers_of

        held = next(held for held in ctx.target.conditions.values() if held.condition_id == f"condition:typed.{eff['condition']}")
        dc = int(numbers_of(engine, engine.state.actors[held.source_actor_id])["save_dc"])
    elif eff.get("dc_of") == "cr" and ctx.target is not None:  # "DC = 10 + 1/2 CR": a creature built by level has its level as its CR
        from .source_expressions import numbers_of

        dc = 10 + int(numbers_of(engine, ctx.target).get("cl") or 0) // 2
    else:
        dc = int(eff.get("dc") or 10)
    roller = ctx
    if eff.get("roller") == "target":  # that creature makes the check, with its own numbers
        from .source_expressions import numbers_of

        roller = replace(ctx, actor=ctx.target, typed={**ctx.typed, "numbers": numbers_of(engine, ctx.target)})
    roll = roll_aspect(roller, str(eff.get("name") or "Check"), dc, eff.get("check"))
    success = roll.total >= dc
    rows = list(eff.get("on_success" if success else "on_failure") or [])
    if success and roll.total - dc >= 5:
        rows = [*(eff.get("before_by_5") or []), *(eff.get("instead_by_5") or rows), *(eff.get("on_success_by_5") or [])]
    if roll.total - dc >= 10:
        rows += list(eff.get("on_success_by_10") or [])
    if dc - roll.total >= 5:
        rows += list(eff.get("on_failure_by_5") or [])
    if rows:
        typed_executor.run_effects(ctx, [dict(row) for row in rows])
    if success and eff.get("success_choices"):
        typed_executor.run_effects(ctx, [{"type": "choose_effects",
            "name": str(eff.get("choice_name") or eff.get("name") or ctx.action.display_name),
            "count": int(eff.get("success_choices_by_5") or 1) if roll.total - dc >= 5 else 1,
            "options": list(eff["success_choices"])}])
