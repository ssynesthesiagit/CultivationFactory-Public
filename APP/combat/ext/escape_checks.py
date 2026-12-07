"""Escape check resolver shared by grapples, bindings and granted escape options.

Callers supply the held instances and hazard scope, and retain their own removal
semantics. Modes, bonuses, evented roll, check floors and ally Auspice Release are
resolved once here. No state or ability-specific policy is stored by this helper.
"""
from __future__ import annotations

from typing import Any


def resolve_escape_save(engine: Any, escaper: Any, ability: str, dc: int, source: str,
                        grips: list[Any]) -> bool:
    """Roll a hold's printed escape save, then notify its settled escape outcome once."""
    from .passive_traits import escape_save_advantage, escape_save_disadvantage

    modes = {mode for mode in (escape_save_advantage(engine, escaper, grips),
                               escape_save_disadvantage(engine, escaper, grips))
             if mode in ("ADVANTAGE", "DISADVANTAGE")}
    result = engine._roll_save(escaper, str(ability).upper(), int(dc), source,
                               extra_mode=next(iter(modes)) if len(modes) == 1 else None)
    success = result.total >= int(dc)
    return success


def escape_hook_modes(engine: Any, escaper: Any, grips: list[Any],
                      ability: str | None = None, skill: str | None = None) -> set[str]:
    """Pure query combining unscoped and ability-scoped hold escape benefits.

    Unknown legacy mixed-skill checks pass None; scoped providers must decline
    rather than lend one ability's benefit to another. Opposing modes cancel at
    the roll. This query is also used when ranking automatic escape choices.
    """
    from .escape_options import assistance_mode
    from .passive_traits import escape_check_advantage, escape_check_disadvantage

    return {mode for mode in (assistance_mode(engine, escaper, grips),
                              escape_check_advantage(engine, escaper, grips),
                              escape_check_disadvantage(engine, escaper, grips))
            if mode in ("ADVANTAGE", "DISADVANTAGE")}


def resolve_escape_check(ctx: Any, effect: dict[str, Any], dc: int,
                         grips: list[Any], against: tuple[str, ...] = (), *, check_name: str = "",
                         target_id: str | None = None, source_id: str | None = None,
                         source_actor_id: str | None = None, check_ability: str | None = None,
                         check_skill: str | None = None, escape_hooks: bool = True) -> bool:
    """Resolve one check; ctx.actor rolls and callers remove their own holds.

    Explicit check_ability/check_skill keywords use that check's unresolved modes
    and hazard scope. Effect check_ability/check_skill fields are the fallback;
    checks without either retain legacy mixed-skill resolution.
    Optional metadata identifies a helped creature and the hold's origin; defaults
    preserve existing callers' roll scope and event payload exactly.
    Ordinary ability checks must set escape_hooks=False: benefits granted only
    for escaping a hold cannot contribute to those checks.
    """
    from .d20_floor import floored
    from .forged_exhaustion import _exhaustion_check_penalty
    from .scoped_checks import escape_modes, escape_skill_metadata
    from ..typed_executor import check_modes
    from copy import copy

    # A provider can request an explicit skill choice only for a mixed-skill
    # physical escape. No answer preserves the historical bonus/mode/event.
    ability = check_ability or effect.get("check_ability")
    if escape_hooks and not ability and not effect.get("check_ability"):
        answer = choose_escape_check(ctx, effect, dc, grips, against)
        if answer:
            ability, check_skill = answer["ability"], answer["skill"]
            effect = {**effect, "bonus": answer["bonus"]}
            against = tuple(answer.get("hazards", against))
    selected_skill = check_skill or effect.get("check_skill")
    skill = str(selected_skill or ability) if ability else "Athletics or Acrobatics"
    modes = (check_modes(ctx.actor, str(ability), selected_skill,
                         engine=ctx.engine, hazards=against) if ability else escape_modes(ctx.actor, effect, against, engine=ctx.engine))
    if escape_hooks:
        modes.update(escape_hook_modes(ctx.engine, ctx.actor, grips, ability, selected_skill))
    bonus_ctx = copy(ctx)
    bonus_ctx.check_ability = str(ability or "").upper()
    bonus_ctx.escape_hazards = against
    modifier = int(effect.get("bonus", ctx.numbers.get("escape_bonus") or 0)) + sum(value for value in (_exhaustion_check_penalty(bonus_ctx, ctx.actor),) if value is not None)
    target_id = ctx.actor.entity_id if target_id is None else target_id
    # The hold's originator is the pressure's source: an escape
    # check names that grip's originator in its roll context, so
    # roll hooks (foundation guards, surges) see who the escape
    # opposes. A caller that already names the source keeps it.
    originator = source_actor_id
    if originator is None:
        for grip in (grips or []):
            grip_actor = getattr(grip, "source_actor_id", None)
            if grip_actor and grip_actor != ctx.actor.entity_id:
                originator = grip_actor
                break
    with ctx.engine.d20_scope({"kind": "check", "actor_id": ctx.actor.entity_id,
                               "target_id": target_id, "source_id": ctx.source if source_id is None else source_id,
                               "source_actor_id": originator if originator is not None else ctx.actor.entity_id,
                               **({'ability': str(ability).upper()} if ability else {}),
                               "skill": skill, "dc": dc, "named": list(against), "reason": f"CHECK:{ctx.source}"}):
        roll = ctx.engine.roller.d20(modifier=modifier, actor_id=ctx.actor.entity_id,
                                     reason=f"CHECK:{ctx.source}", mode=modes.pop() if len(modes) == 1 else "NORMAL")
    ctx.engine._record_roll(roll)
    roll = floored(ctx.engine, ctx.actor, roll, dc)
    success = roll.total >= dc
    ctx.engine._append_event("CHECK_ROLLED", ctx.source, actor_id=ctx.actor.entity_id,
                             target_ids=(target_id,),
                             payload={"actor": roll.model_dump(mode="json"), "dc": dc, "success": success,
                                      **({"ability": ability, "skill": selected_skill} if ability else escape_skill_metadata(effect)),
                                      **({"check": check_name} if check_name else {})})
    return success




def seal_escape_choices(action, info):
    """Record both physical escape skill bonuses; never read a live sheet."""
    from copy import deepcopy
    from ..factory_compiler import _skill_bonus
    parameters = deepcopy(action.parameters or {})
    typed = parameters.get("typed") or {}
    if not any(row.get("type") in {"escape_grapple", "escape_binding", "trap_escape"}
               and not row.get("check_ability") for row in typed.get("effects", [])):
        return action
    typed["escape_check_choices"] = {
        ability: {"skill": skill, "bonus": _skill_bonus(info["owner_sheet"], skill, info["mods"].get(ability, 0))}
        for ability, skill in (("STR", "Athletics"), ("DEX", "Acrobatics"))}
    parameters["typed"] = typed
    return action.model_copy(update={"parameters": parameters})


def choose_escape_check(ctx, effect, dc, grips, hazards):
    """No provider asks for a physical-skill choice; None leaves a caller's legacy roll intact."""
    return None
