"""The Way of Unmaking's runtime: Black
Vein Strain and what it costs, Overdraw, Black Trace's Mark, and "cannot take Reactions
against you" (Sting, Saint-Body Rebuke).

mind wave-2 additions (owned characters other than Tabik Damu who also have Unmaking): Bitter Release (bigger Overdraw
damage against an already-hurting target), Wound That Refuses (a
healing lock on a Ruin Channel or Black Trace hit) and Last Inch Control (a save to trade a Black Vein Strain for
self-damage).

Ruin damage is Force here (the Aspect's default choice when a talent is learned). Self-damage from Unmaking is its own
type ("RUIN"), which nothing resists and Temporary HP does not absorb.
"""

from __future__ import annotations

from typing import Any

STRAIN = "resource:named.black_vein_strain"
OVERDRAW = "condition:typed.overdraw_ready"
NO_REACTIONS_AGAINST = "condition:typed.no_reactions_against"
TRACE_MARK = "Black Trace Mark"
BLACK_STAR = "condition:typed.state.black_star"
UNMAKING = "tianxia.aspect.unmaking"
_BANDS = ((1, 4), (5, 9), (10, 14), (15, 20))
_OVERDRAW_ADD = (3, 6, 10, 14)   # d6 of added Ruin damage by Realm
_OVERDRAW_SELF = (1, 2, 3, 4)    # d6 of self-damage by Realm, + PB
# Ruin Backlash leaves one of these on its bearer until the start of its next turn.
_BACKLASH_MARKS = [{"type": "choose_effects", "count": 1, "applies_to": "self", "name": "Ruin Backlash", "result": "is marked by the backlash", "options": [
    {"label": "You cannot regain HP", "effects": [{"type": "healing_reduction", "amount": "none", "applies_to": "self", "duration": "until_start_of_your_next_turn"}]},
    {"label": "You have no Reactions", "effects": [{"type": "reaction_denied", "applies_to": "self", "duration": "until_start_of_your_next_turn"}]},
    {"label": "Disadvantage on your next roll", "effects": [{"type": "roll_modifier", "applies_to": "self", "rolls": ["attack", "check", "save"], "mode": "DISADVANTAGE",
                                                            "consume": "next", "duration": "until_start_of_your_next_turn"}]}]}]
# "Bloodied, Restrained, Stunned, or Reaction-less targets" (Bitter Release, Tianxia Bible
# 02_aspects_of_the_dao/75_unmaking.md:58). Bloodied is read from hit points at the call site; Restrained and
# Stunned are named conditions; "Reaction-less" is read at the call site through the shared condition rules
# (any condition whose typed rule forbids Reactions: Incapacitated, Drowsy, Paralyzed, and the like in
# combat/rules/typed_conditions.json, or a reaction_denied datum), the same reading typed_reactions.can_react uses.
_BITTER_CONDITIONS = ("restrained", "stunned")


def realm_index(cl: int) -> int:
    return next((index for index, (low, high) in enumerate(_BANDS) if low <= cl <= high), len(_BANDS) - 1)


def self_damage(engine: Any, actor: Any, amount: int, source: str) -> None:
    if amount > 0 and actor.active:
        engine._commit_damage(actor, int(amount), "RUIN", source, actor.entity_id, None, reaction_depth=0,
                              source_flags=("bypass_temporary_hp",))


def cultivation_level(engine: Any, actor: Any) -> int:
    for action in engine.action_catalog.values():
        if action.owner_id == actor.entity_id:
            cl = (((action.parameters or {}).get("typed") or {}).get("numbers") or {}).get("cl")
            if cl:
                return int(cl)
    return 1


def gain_strain(engine: Any, actor: Any, amount: int, source: str, cl: int | None = None) -> None:
    if STRAIN in actor.resources and amount > 0:
        engine._gain_resource(actor, STRAIN, amount, source)  # Ruin Backlash follows the event (after_strain_gained)


def kinds(engine: Any, actor: Any) -> set[Any]:
    """The Unmaking talents this actor owns, by their compiled "unmaking" block kind (public: combat/ext/unmaking_*.py)."""
    return _kinds(engine, actor)


def _kinds(engine: Any, actor: Any) -> set[Any]:
    from . import typed_reactions

    return {row.get("kind") for row in typed_reactions._rows(engine, actor.entity_id, "unmaking")}


def gain_strain_checked(ctx: Any, amount: int, source: str) -> None:
    """Last Inch Control: before gaining Strain, a Constitution save against your own Unmaking Save DC (once per turn).
    Success: take Proficiency-Bonus Ruin self-damage instead of the Strain. Failure: gain the Strain normally."""
    engine, actor = ctx.engine, ctx.actor
    if amount <= 0 or STRAIN not in actor.resources:
        return
    pb = int(ctx.numbers.get("pb") or 2)
    if not actor.resources[STRAIN] and "first_strain" in _kinds(engine, actor) and not actor.turn_flags.get("_round_first_strain") \
            and _instead_of_strain(ctx, amount, source, "first_strain", "Black Vein Initiate", f"Take {pb} Ruin damage instead of the Strain", "once per scene"):
        actor.turn_flags["_round_first_strain"] = True
        self_damage(engine, actor, pb, f"{source}.first_strain")
        return
    if "last_inch_control" in _kinds(engine, actor) and not actor.turn_flags.get("last_inch_control_used") and _instead_of_strain(
            ctx, amount, source, "last_inch_control", "Last Inch Control",
            f"Roll the Constitution save: on a success take {pb} Ruin damage instead of the Strain", "once per turn"):
        actor.turn_flags["last_inch_control_used"] = True
        dc = int(ctx.numbers.get("save_dc") or 10)
        roll = engine._roll_save(actor, "CON", dc, "passive:tianxia.talent.unmaking.last_inch_control_black_vein_1_turn")
        if roll is not None and roll.total >= dc:
            self_damage(engine, actor, pb, f"{source}.last_inch_control")
            return
    from .choice_presentation import resource_gain_scope

    with resource_gain_scope(ctx, source):
        gain_strain(engine, actor, amount, source, cultivation_level(engine, actor))


def _instead_of_strain(ctx: Any, amount: int, source: str, key: str, name: str, instead: str, limit: str) -> bool:
    """Whether the player takes the way out this talent offers ("you may"): a player is asked; the built-in AI does."""
    from .choice_presentation import action_context
    from .needle import CHOICE, ask, checkpoint_id

    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, key.upper(), source, ctx.actor.entity_id), ctx.actor,
                 CHOICE + key, ["roll", "strain"], labels={"roll": instead, "strain": f"Gain the {amount} Black Vein Strain"}, name=name,
                 prompt=f"{name}: {ctx.action.display_name} would give you {amount} Black Vein Strain ({limit}).",
                 prompt_context=action_context(ctx.engine, ctx.actor, ctx.source, ctx.actor))
    return (picked or ["roll"])[0] == "roll"


def backlash(engine: Any, actor: Any, source: str) -> None:
    """Ruin Backlash itself: 2d6 + Cultivation Level Ruin self-damage and one of its marks (the Strain reduction belongs to reaching 5 Strain)."""
    from .typed_reactions import _run_generic_effects, on_event

    self_damage(engine, actor, _roll(engine, actor, 2, 6, cultivation_level(engine, actor), f"RUIN_BACKLASH:{source}"), f"{source}.ruin_backlash")
    if actor.active:
        _run_generic_effects(engine, actor, actor, {"feature_id": f"{source}.ruin_backlash", "name": "Ruin Backlash"}, _BACKLASH_MARKS)
        on_event(engine, {"kind": "ruin_backlash", "actor": actor})


def after_strain_gained(engine: Any, actor: Any, source: str) -> None:
    """At 5 Black Vein Strain, from any source: Ruin Backlash, then 2 less Strain (Black Star Vessel keeps it)."""
    if actor.resources.get(STRAIN, 0) < 5:
        return
    backlash(engine, actor, source)
    if BLACK_STAR not in {c.condition_id for c in actor.conditions.values()}:
        engine._spend_resource(actor, STRAIN, 2, f"{source}.ruin_backlash")


def _roll(engine: Any, actor: Any, count: int, sides: int, bonus: int, reason: str) -> int:
    from .gate2_runtime_models import DiceSpec

    roll = engine.roller.roll(DiceSpec(count=count, sides=sides, modifier=bonus), actor_id=actor.entity_id, reason=reason)
    engine._record_roll(roll)
    return roll.total


def spend_cp(ctx: Any, amount: int, why: str) -> bool:
    """Pay ``amount`` CP from Qi, else Stamina (the pools a Factory character's CP comes from); False when it cannot."""
    for pool in ("resource:core.qi", "resource:core.stamina", "resource:core.resonance"):
        if int(ctx.actor.resources.get(pool, 0)) >= amount:
            ctx.engine._spend_resource(ctx.actor, pool, amount, why)
            return True
    return False


def _can_pay_cp(actor: Any, amount: int) -> bool:
    return any(int(actor.resources.get(pool, 0)) >= amount for pool in ("resource:core.qi", "resource:core.stamina", "resource:core.resonance"))


def optional_cp(ctx: Any, target: Any, name: str, amount: int, what: str) -> bool:
    """"You may spend N CP": a player is asked; the built-in AI spends it when it can. True when paid."""
    if not _can_pay_cp(ctx.actor, amount):
        return False
    from .choice_presentation import action_context
    from .needle import CHOICE, ask, checkpoint_id

    labels = {"use": f"Spend {amount} CP: {what}", "skip": f"Don't use {name}"}
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "UNMAKING_OPTION", name, ctx.source, target.entity_id), ctx.actor,
                 CHOICE + "unmaking_option", ["use", "skip"], labels=labels, name=name,
                 prompt=f"{name}: {ctx.action.display_name} hit {target.display_name}.",
                 prompt_context=action_context(ctx.engine, ctx.actor, ctx.source, target))
    return (picked or ["use"])[0] == "use" and spend_cp(ctx, amount, f"{ctx.source}.{name.lower().replace(' ', '_')}")


def my_unmaking_source(engine: Any, actor: Any, source_id: str | None) -> bool:
    """Whether a damage/modifier source is one of this actor's Unmaking talents (a catalog action of the Way of Unmaking, or a
    packet derived from one: "<action id>.overdraw", "wound_that_refuses:<actor id>")."""
    text = str(source_id or "")
    if text == f"wound_that_refuses:{actor.entity_id}":
        return True
    while text:
        action = engine.action_catalog.get(text) or next(  # an event line of a talent names the talent, not its button
            (row for row in engine.action_catalog.values() if row.owner_id == actor.entity_id and row.source_definition_id.endswith(f".{text}")), None)
        if action is not None:
            typed = (action.parameters or {}).get("typed") or {}
            return action.owner_id == actor.entity_id and typed.get("aspect") == UNMAKING
        if "." not in text:
            return False
        text = text.rsplit(".", 1)[0]
    return False


def _wound_that_refuses(ctx: Any, target: Any, kinds: set[Any]) -> None:
    """Wound That Refuses: after you damage a creature with Ruin Channel or Black Trace (including Unbound Trace), it
    cannot regain HP until the start of your next turn; if it already had healing denial from one of your Unmaking talents,
    until the end of your next turn instead."""
    if "wound_that_refuses" not in kinds or not ("RUIN_CHANNEL" in ctx.source or "BLACK_TRACE" in ctx.source):
        return
    already = any(m.target_field == "healing_reduction" and my_unmaking_source(ctx.engine, ctx.actor, m.source_definition_id)
                  for m in target.modifiers.values())
    until = f"END_OF_SOURCE_TURN_AT:{int(ctx.actor.turns_started) + 1}" if already else "START_OF_SOURCE_NEXT_TURN"
    ctx.engine._add_modifier(target, f"wound_that_refuses:{ctx.actor.entity_id}", "healing_reduction", "ADD", "none", "ALWAYS", expires_on=until)
    ctx.rider(f"Wound That Refuses: {target.display_name} cannot regain HP until the {'end' if already else 'start'} of your next turn"
              + (" (it already had healing denial from your Unmaking)." if already else "."))


def _action_events(engine: Any, source: str) -> list[Any]:
    """This action's own events so far (back to the intent that started it)."""
    found = []
    for event in reversed(engine.events):
        if event.event_type == "INTENT_ACCEPTED":
            break
        if event.source_definition_id == source:
            found.append(event)
    return list(reversed(found))


def _overdraw_rule(ctx: Any) -> dict[str, Any]:
    return next((row for row in ctx.typed.get("effects") or [] if isinstance(row, dict) and row.get("type") == "overdraw_rule"), {})


def _deeper(ctx: Any) -> dict[str, int]:
    """What its user's rule ``overdraw_more`` ({"dice": 2, "strain": 1}) adds to an Overdraw."""
    from .typed_executor import condition_rules

    return next((rule["overdraw_more"] for rule in condition_rules(ctx.actor) if rule.get("overdraw_more")), {"dice": 0, "strain": 0})


def _overdraw_targets(ctx: Any, target: Any) -> list[Any]:
    """Who takes the Overdraw damage: the damaged target, or the failed-save targets a technique names (Ruin Wave: one of them,
    the owner's pick; Third Ruin Form: every one)."""
    rule = _overdraw_rule(ctx)
    if not rule:
        return [target] if target.active else []
    failed = []
    for event in _action_events(ctx.engine, ctx.source):
        payload = event.payload or {}
        if event.event_type == "SAVE_ROLLED" and payload.get("success") is False:
            subject = ctx.engine.state.actors.get(event.actor_id or "")  # the creature that rolled the save
            if subject is not None and subject.active and subject.team_id != ctx.actor.team_id and subject not in failed:
                failed.append(subject)
    if rule.get("targets") == "every_failed_save" or len(failed) <= 1:
        return failed
    from .needle import CHOICE, ask, checkpoint_id

    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "OVERDRAW_TARGET", ctx.source), ctx.actor, CHOICE + "overdraw_target",
                 [subject.entity_id for subject in failed], labels={subject.entity_id: subject.display_name for subject in failed},
                 name="Overdraw", prompt=f"Overdraw: {ctx.action.display_name} -- choose the creature that failed its save to take the Overdraw damage.")
    chosen = (picked or [failed[0].entity_id])[0]
    return [subject for subject in failed if subject.entity_id == chosen]


def _execution_wanted(ctx: Any, target: Any) -> bool:
    from .choice_presentation import action_context
    from .needle import CHOICE, ask, checkpoint_id

    labels = {"execution": "Execution Through the Fault: spend 2 CP, add 10d8 Ruin damage instead of the Overdraw bonus, then Ruin Backlash",
              "overdraw": "Overdraw normally"}
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "EXECUTION", ctx.source, target.entity_id), ctx.actor, CHOICE + "execution",
                 ["execution", "overdraw"], labels=labels, name="Execution Through the Fault",
                 prompt=f"Execution Through the Fault: {ctx.action.display_name} damaged {target.display_name}, who is Bloodied.",
                 prompt_context=action_context(ctx.engine, ctx.actor, ctx.source, target))
    return (picked or ["execution"])[0] == "execution"


def after_use(ctx: Any, first_event: int) -> None:
    """After anything of an Unmaking talent ran (the technique itself, or what answers its hit): the first creature it damaged."""
    damaged = next((ctx.engine.state.actors.get(target_id) for event in ctx.engine.events[first_event:]
                    if event.event_type == "DAMAGE_COMMITTED" and event.actor_id == ctx.actor.entity_id and event.source_definition_id == ctx.source
                    and int((event.payload or {}).get("hp_damage") or 0) + int((event.payload or {}).get("temporary_hp_absorbed") or 0) > 0
                    for target_id in event.target_ids if target_id != ctx.actor.entity_id), None)
    if damaged is not None and ctx.actor.active and my_unmaking_source(ctx.engine, ctx.actor, ctx.source):
        after_unmaking_damage(ctx, damaged)


def after_unmaking_damage(ctx: Any, target: Any) -> None:
    """After an Unmaking talent damages a creature: Black Trace's Mark (+PB, spent) and Overdraw (once a turn, if chosen)."""
    from .typed_executor import condition_rules, mark_condition_id
    from .creature_types import matches
    from .typed_reactions import reaction_denied

    pb, cl = int(ctx.numbers.get("pb") or 2), int(ctx.numbers.get("cl") or 1)
    mark_id = mark_condition_id(TRACE_MARK, ctx.actor.entity_id)
    placed = next((c for c in target.conditions.values() if c.condition_id == mark_id), None)
    if placed is not None and placed.source_definition_id != ctx.source:  # not the Black Trace that just placed it
        ctx.engine._remove_condition(target, mark_id, ctx.source)
        ctx.engine._commit_damage(target, pb, "FORCE", f"{ctx.source}.black_trace_mark", ctx.actor.entity_id, None, reaction_depth=0)
    kinds = _kinds(ctx.engine, ctx.actor)
    if target.active:
        _wound_that_refuses(ctx, target, kinds)
    ready = any(c.condition_id == OVERDRAW for c in ctx.actor.conditions.values())
    bloodied = target.active and target.current_hp * 2 <= target.maximum_hp
    if ready and "execution" in kinds and bloodied and not ctx.actor.turn_flags.get("overdrawn") and _can_pay_cp(ctx.actor, 2) \
            and _execution_wanted(ctx, target):
        # Execution Through the Fault: against a Bloodied creature, 2 CP and 10d8 instead of the Overdraw bonus; Ruin Backlash.
        ctx.actor.turn_flags["overdrawn"] = True
        spend_cp(ctx, 2, f"{ctx.source}.execution_through_the_fault")
        added = _roll(ctx.engine, ctx.actor, 10, 8, 0, f"EXECUTION:{ctx.source}")
        ctx.engine._commit_damage(target, added, "FORCE", f"{ctx.source}.execution_through_the_fault", ctx.actor.entity_id, None, reaction_depth=0)
        backlash(ctx.engine, ctx.actor, ctx.source)
        if not target.active and ctx.actor.resources.get(STRAIN, 0) > 0:
            ctx.engine._spend_resource(ctx.actor, STRAIN, min(2, ctx.actor.resources[STRAIN]), f"{ctx.source}.execution_through_the_fault")
        elif target.active:
            # "If it does not reduce the target to 0 HP, you cannot regain HP until the end of your next turn."
            ctx.engine._add_modifier(ctx.actor, f"{ctx.source}.execution_through_the_fault", "healing_reduction", "ADD", "none", "ALWAYS",
                                     expires_on=f"END_OF_SOURCE_TURN_AT:{ctx.actor.turns_started + 1}")
        _devouring_dregs(ctx, not target.active, kinds)
        ctx.rider(f"Execution Through the Fault: +{added} Ruin damage, then Ruin Backlash.")
        return
    strain = _overdraw_strain(ctx, kinds, matches(target, ["construct"]))
    overdraw_to = _overdraw_targets(ctx, target) if strain else []
    if overdraw_to:
        index = realm_index(cl)
        added = _roll(ctx.engine, ctx.actor, _OVERDRAW_ADD[index] + _deeper(ctx)["dice"], 6, 0, f"OVERDRAW:{ctx.source}")
        for subject in overdraw_to:
            bonus = 0
            if "bitter_release" in kinds:
                # Bitter Release: +PB Ruin damage, or +2 x PB against a target that is Bloodied, Restrained, Stunned,
                # or Reaction-less (any condition that forbids Reactions under the shared typed condition rules).
                hurting = subject.current_hp * 2 <= subject.maximum_hp or any(
                    c.condition_id in {f"condition:typed.{name}" for name in _BITTER_CONDITIONS} for c in subject.conditions.values()) \
                    or reaction_denied(subject) \
                    or any(rule.get("no_reactions") for rule in condition_rules(subject))
                bonus = pb * (2 if hurting else 1)
                ctx.rider(f"Bitter Release: +{bonus} Ruin damage to {subject.display_name} ({'2x' if hurting else '1x'} Proficiency Bonus).")
            ctx.engine._commit_damage(subject, added + bonus, "FORCE", f"{ctx.source}.overdraw", ctx.actor.entity_id, None, reaction_depth=0)
        _pay_overdraw(ctx, strain)
        if _overdraw_rule(ctx).get("then_backlash"):
            backlash(ctx.engine, ctx.actor, ctx.source)
        for subject in overdraw_to:
            _devouring_dregs(ctx, not subject.active, kinds)
        ctx.rider(f"Overdraw: +{added} Ruin damage, at its cost.")
        from .typed_reactions import on_event

        on_event(ctx.engine, {"kind": "overdraw", "actor": ctx.actor, "subject": overdraw_to[0], "source_id": ctx.source})


def _overdraw_strain(ctx: Any, kinds: set[Any], splinters: bool) -> int:
    """The Strain an Overdraw costs now: 1 for the turn's first, 2 for the second Splintering Trace allows against what it splinters,
    0 when there is none to make."""
    from .needle import CHOICE, ask, checkpoint_id

    if not any(c.condition_id == OVERDRAW for c in ctx.actor.conditions.values()):
        return 0
    if not ctx.actor.turn_flags.get("overdrawn"):
        return 1
    if not splinters or "splintering_trace" not in kinds or "BLACK_TRACE" not in ctx.source or ctx.actor.turn_flags["overdrawn"] == 2:
        return 0
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "SPLINTERING_TRACE", ctx.source), ctx.actor, CHOICE + "splintering_trace", ["overdraw", "skip"],
                 labels={"overdraw": "Overdraw a second time this turn, for 2 Black Vein Strain", "skip": "Don't Overdraw again"}, name="Splintering Trace")
    return 2 if (picked or ["skip"])[0] == "overdraw" else 0


def _pay_overdraw(ctx: Any, strain: int) -> None:
    ctx.actor.turn_flags["overdrawn"] = strain
    dice = _OVERDRAW_SELF[realm_index(int(ctx.numbers.get("cl") or 1))]
    self_damage(ctx.engine, ctx.actor, _roll(ctx.engine, ctx.actor, dice, 6, int(ctx.numbers.get("pb") or 2), f"OVERDRAW_SELF:{ctx.source}"), f"{ctx.source}.overdraw")
    gain_strain_checked(ctx, strain + _deeper(ctx)["strain"], f"{ctx.source}.overdraw")


def overdraw_object(ctx: Any, obj: Any, dice: dict[str, int] | None = None) -> None:
    """Overdraw against an object an Unmaking talent just damaged; ``dice`` is the talent's own Overdraw against it."""
    from . import objects

    obj = ctx.engine.state.objects.get(obj.object_id, obj)  # a section of a raised wall is its own
    kinds = _kinds(ctx.engine, ctx.actor)
    if obj.destroyed or not my_unmaking_source(ctx.engine, ctx.actor, ctx.source):
        return
    strain = _overdraw_strain(ctx, kinds, True)
    if not strain:
        return
    dice = dice or {"count": _OVERDRAW_ADD[realm_index(int(ctx.numbers.get("cl") or 1))], "sides": 6}
    bonus = int(ctx.numbers.get("pb") or 2) if "bitter_release" in kinds else 0
    added = _roll(ctx.engine, ctx.actor, dice["count"] + _deeper(ctx)["dice"], dice["sides"], bonus, f"OVERDRAW:{ctx.source}")
    result = objects.deal(ctx.engine, ctx.actor, obj, [(added, "FORCE")], f"{ctx.source}.overdraw")
    _pay_overdraw(ctx, strain)
    _devouring_dregs(ctx, bool(result.get("destroyed")), kinds)


def _devouring_dregs(ctx: Any, destroyed: bool, kinds: set[Any]) -> None:
    """Devouring Dregs: an Overdraw that drops a creature to 0 HP or shatters an object removes 1 Black Vein Strain, or with none, 1 Crack."""
    if "devouring_dregs" not in kinds or not destroyed:
        return
    from .item_uses import mend_crack

    if ctx.actor.resources.get(STRAIN, 0) > 0:
        ctx.engine._spend_resource(ctx.actor, STRAIN, 1, f"{ctx.source}.devouring_dregs")
        ctx.rider("Devouring Dregs: 1 Black Vein Strain removed.")
    elif mend_crack(ctx.engine, ctx.actor, source=ctx.source):
        ctx.rider("Devouring Dregs: 1 Crack cleared.")


def reactions_denied_against(reactor: Any, other: Any | None) -> bool:
    return other is not None and any(c.condition_id == NO_REACTIONS_AGAINST and (c.data or {}).get("against") == other.entity_id
                                     for c in reactor.conditions.values())
