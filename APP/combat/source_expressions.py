"""Reviewed expression facts used by Foundation alignment at native compilation.

The input is owner-reviewed combat/rules/source_expressions/<policy>.json. A
fact binds an exact rules_text source, its full UTF-8 hash and a literal quote.
The policy itself is bound to its granting record in the same way. Missing facts
are unknown; an Aspect, name, damage type or player-supplied sheet flag is never
evidence. Receipts contain only strings and survive bundle sealing/replay.

This public helper is shared by expression policies; it registers no hooks and
confers no action, resource, Aspect access or numeric benefit by itself.
"""
import json

"""Small public helpers shared by the Aspects. Pure queries except ``cultivation_check``, which rolls and records one evented check.

- ``mechanic_of(action)``: the printed ability a compiled action resolves (its typed ``option_of`` or ``source``), "" for none.
- ``mechanic_at(engine, source_id)``: the same for a source id seen on an event or condition (a zone trigger id is resolved to
  its action by dropping the ``:suffix``).
- ``is_path_or_subpath_feature(record_id)``: whether a record id is one of a creature's own Path or Subpath features. Used by
  save_adjustments (Domain Manifestation's free Spiritual Pressure) and ability_lockout's Path filter.
- ``has_row(engine, actor_id, block)``: whether the creature's compiled bundle carries a feature row of that block
  (combat/rules/feature_blocks.d markers); fights compiled before the marker existed have none.
- ``escape_bonus(engine, actor)``: the better of Athletics or Acrobatics for an escape check (a Factory fighter's compiled escape
  bonus, else the better of its Strength and Dexterity modifiers).
- ``cultivation_check(engine, actor, numbers, dc, source, check_name, modes)``: a Cultivation Check (d20 + Proficiency Bonus + key
  ability modifier + check_bonus hooks, check_floor applied) against ``dc``, recorded as CHECK_ROLLED; True on success.
  ``numbers`` are the roller's own compiled numbers (a native creature without them rolls d20 + 0). ``modes`` are
  independent unresolved modes the printed text requires, combined with native check rules before drawing.
- ``cultivation_check_detail(...)``: the same check, returning ``(roll, success)`` for callers that report the total.
- ``combine_modes(modes)``: one d20 mode from unresolved modes; Advantage and Disadvantage cancel.
"""

from typing import Any


def mechanic_of(action: Any) -> str:
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {})
    return str(typed.get("option_of") or typed.get("source") or "")


# A Path record is filed under "tianxia.path.*" and a Subpath under "tianxia.subpath.*". The Spirit
# Awakening subpaths the owner's Path text names (Dream Eater, Echo-Step Disciple, ...) are filed
# under "tianxia.tradition.*", so all three namespaces are one creature's own Path/Subpath features.
PATH_SUBPATH_PARTS = (".path.", ".subpath.", ".tradition.")


def is_path_or_subpath_feature(record_id: Any) -> bool:
    """Whether ``record_id`` names one of a creature's own Path or Subpath features.

    Aspect talents ("TAL_*", "tianxia.talent.*"), Aspect records and Foundation base abilities are
    not one, however the same character uses them.
    """
    text = str(record_id or "")
    return any(part in text for part in PATH_SUBPATH_PARTS)


def mechanic_at(engine: Any, source_id: str) -> str:
    source = str(source_id or "")
    action = engine.action_catalog.get(source) or engine.action_catalog.get(source.split(":zone")[0].split(":own")[0].split("#")[0])
    return mechanic_of(action) if action is not None else ""


def numbers_of(engine: Any, actor: Any) -> dict[str, Any]:
    """Read the moved creature's own casting numbers, not the controller's.

    Void/other ability gates and typed_executor use these for subject
    teleportation. Only legacy subjects infer them from an action.
    """
    from .compiled_numbers import sealed_actor_numbers

    sealed = sealed_actor_numbers(engine, actor)
    if sealed is not None:
        return sealed
    for action_id in getattr(actor, "action_ids", ()) or ():
        action = engine.action_catalog.get(action_id)
        numbers = (((action.parameters or {}).get("typed") or {}).get("numbers") or {}) if action is not None else {}
        if numbers.get("save_dc") is not None:
            return dict(numbers)
    return {}


def combine_modes(modes: Any) -> str:
    """One d20 mode from unresolved check modes: any Advantage and any Disadvantage cancel, otherwise the
    single surviving kind names the mode and none (or both) is NORMAL. Used by every Cultivation Check caller."""
    modes = set(modes or ())
    if "ADVANTAGE" in modes and "DISADVANTAGE" not in modes:
        return "ADVANTAGE"
    if "DISADVANTAGE" in modes and "ADVANTAGE" not in modes:
        return "DISADVANTAGE"
    return "NORMAL"


def cultivation_check_detail(engine: Any, actor: Any, numbers: dict[str, Any], dc: int, source: str,
                             check_name: str = "Cultivation Check", modes: Any = None) -> tuple[Any, bool]:
    """``cultivation_check`` with the rolled check returned, for callers that report the total.

    ``modes`` are unresolved check modes ("ADVANTAGE"/"DISADVANTAGE") from the actor's own scoped check
    rules and the ``ability_check_mode`` hooks; native actor-wide rules always apply. Check
    bonuses and d20 floors always apply.
    """
    from .typed_executor import Context
    from .roll_checkpoints import floored
    from .typed_executor import _exhaustion_check_penalty

    action = engine.action_catalog.get(source) or next(iter(engine.action_catalog.values()))
    ctx = Context(engine, actor, action, None, {"numbers": dict(numbers)}, [actor], actor, {})
    modifier = int(numbers.get("pb") or 0) + int(numbers.get("key_mod") or 0) + sum(int(x) for x in (_exhaustion_check_penalty(ctx, actor),) if isinstance(x, int))
    roll = engine.roll_check(modifier=modifier, actor_id=actor.entity_id, reason=f"CHECK:{source}", skill=check_name, modes=modes or ())
    engine._record_roll(roll)
    roll = floored(engine, actor, roll, dc)
    success = roll.total >= dc
    engine._append_event("CHECK_ROLLED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                         payload={"actor": roll.model_dump(mode="json"), "dc": int(dc), "success": success, "check": check_name})
    return roll, success


def cultivation_check(engine: Any, actor: Any, numbers: dict[str, Any], dc: int, source: str, check_name: str = "Cultivation Check") -> bool:
    """A Cultivation Check (d20 + Proficiency Bonus + key ability modifier + check_bonus hooks, Advantage or
    Disadvantage when ``modes`` names one, check_floor applied) against ``dc``, recorded as CHECK_ROLLED; True on success.
    ``numbers`` are the roller's own compiled numbers (a native creature without them rolls d20 + 0).
    """
    return cultivation_check_detail(engine, actor, numbers, dc, source, check_name)[1]
