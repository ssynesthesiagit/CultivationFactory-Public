"""One post-resolution effect choice (choose_from) and its live-state menu (live_options).

effect_kinds maps the ``choose_effects`` row kind here. This is engine code, kept out of combat/ext/
so that directory does not grow (rule 6). The chooser is asked through the same choice transport as any other
choice (needle.ask), and the options come from the static rows or from the affected creature's live state.
"""
from __future__ import annotations

import json
from typing import Any


def choose_from(ctx: Any, spec: dict[str, Any]) -> None:
    """Ask (picked_options), then run what was picked."""
    from .typed_executor import run_effects

    for row in picked_options(ctx, spec):
        if row.get("_instance") is not None:
            from .effect_removal import remove_instance

            remove_instance(ctx, ctx.target, *row["_instance"])
        else:
            run_effects(ctx, json.loads(json.dumps(row.get("effects") or []).replace("$act", spec.get("act", ""))))


def picked_options(ctx: Any, spec: dict[str, Any]) -> list[dict[str, Any]]:
    """One post-resolution choice: **who** decides, and where the options come from.

    ``chooser``: ``"actor"`` (the creature taking the action; the default) or ``"target"`` (the creature the
    effect landed on). A chooser that is not the actor is asked through the same choice transport as its own
    choices: its controller answers for a player, or its AI decides, exactly as for any other choice.
    ``options``: static labeled effect bundles, unchanged from choose_effects. One with ``costs`` is offered only while the
    chooser can pay, and pays when picked; ``riders`` options are filled in by factory_compiler.offer_riders.
    ``options_from``: ``{"conditions": [...], "select": "any"}`` builds the menu from the affected creature's
    live state: end_effect.found selects the stored effects it names, and each selected instance is ended. ``count``, ``name``, ``result`` and ``preference_menu`` mean what they did before.
    ``allow_decline``: the printed "may" -- the chooser can pass and take nothing.
    A static option with nothing to act on is not offered. A chooser that is down (inactive or at 0 HP) is not asked at all.
    """
    from .needle import CHOICE, ask, checkpoint_id
    from .effect_eligibility import picks

    # A generic reaction's context (typed_reactions.triggered_context) has no typed source: its own feature id stands in
    # (rider lane C14: Smothering Mandate on Smother the Breath, Flaw Within the Golden Technique).
    if not (ctx.typed.get("source") or (ctx.typed.get("reaction_attack") and ctx.source)) or ctx.target is None:
        return []
    subject = ctx.target
    chooser = subject if spec.get("chooser", "actor") == "target" else ctx.actor
    if not chooser.active or chooser.current_hp <= 0:
        return []  # a down creature cannot be asked to choose
    entries: dict[str, dict[str, Any]] = {}
    for row in spec.get("options") or []:
        if nothing_to_act_on(ctx, subject, row.get("effects") or []):
            continue
        entries[str(row["label"])] = dict(row)
    entries = {label: row for label, row in entries.items() if _affords(chooser, row)}
    if spec.get("options_from"):
        for label, display, instance, effects in live_options(ctx, subject, spec["options_from"]):
            entries[label] = {"label": label, "display_label": display, "effects": effects, "_instance": instance}
    if not entries:
        return []
    count = min(len(entries), max(1, int(spec.get("count") or 1)))
    name = str(spec.get("name") or ctx.action.display_name)
    preferred = picks(ctx.engine, chooser, str(spec["preference_menu"])) if spec.get("preference_menu") else None
    # The question names the ability, the creature it landed on and what the printed moment was. A
    # Reaction's own name is not repeated as its own trigger, and "one" reads as one choice rather
    # than a count of options.
    against = subject.display_name
    moment = str(spec.get("result") or "succeeded")
    heading = f"{name}: " if ctx.action.display_name == name else f"{name} ({ctx.action.display_name}): "
    pick = "Choose one:" if count == 1 else f"Choose {count} of them:"
    decline = bool(spec.get("allow_decline"))
    picked = ask(ctx.engine, ctx.intent,
        checkpoint_id(ctx.engine, "effect_choices", chooser.entity_id, ctx.source, subject.entity_id),
        chooser, CHOICE + "effect_choices", list(entries), minimum=0 if decline else count, maximum=count, default_count=count,
        allow_decline=decline,
        name=name, target_id=subject.entity_id, preferred=preferred,
        labels={label: str(row["display_label"]) for label, row in entries.items() if row.get("display_label")},
        prompt=f"{heading}{against} {moment}. {pick}")
    used, rows = set(), []
    for label in picked:
        row = entries[label]
        if row.get("rider", label) in used or not _affords(chooser, row):
            continue  # the same talent paid another way, or the first pick spent what this one costs
        used.add(row.get("rider", label))
        for resource, amount in row.get("costs") or ():
            ctx.engine._spend_resource(chooser, resource, amount, row["rider"])
        rows.append(row)
    return rows


def nothing_to_act_on(ctx: Any, subject: Any, effects: list[dict[str, Any]]) -> bool:
    """Whether every effect of a menu option ends something the subject does not bear, disarms a creature with no weapon in hand,
    comes before a strike that is already made, fills a pool of its user that is full, or needs a Reaction that is spent."""
    from .effect_endings import found
    from .typed_executor import resolve_disarm_weapon

    def idle(effect: dict[str, Any]) -> bool:
        if effect.get("type") == "end_effect":
            return not found(ctx.engine, subject, effect)
        if ctx.target is not ctx.actor and effect.get("when") == "before":
            return True
        if effect.get("type") == "with_reaction":
            return not ctx.actor.reaction_available or all(map(idle, effect["effects"]))
        if effect.get("type") == "gain_resource" and effect.get("applies_to") == "self":
            pool = effect["resource_id"]
            return ctx.actor.resources.get(pool, 0) >= ctx.actor.resource_maximums.get(pool, 0)
        return effect.get("condition") == "disarmed" and resolve_disarm_weapon(ctx.engine, ctx.actor, subject)[1] is None
    return bool(effects) and all(map(idle, effects))


def _affords(chooser: Any, option: dict[str, Any]) -> bool:
    return all(chooser.resources.get(resource, 0) >= amount for resource, amount in option.get("costs") or ())


def live_options(ctx: Any, subject: Any, spec: dict[str, Any]) -> list[tuple[str, str, Any, list[dict[str, Any]]]]:
    """(id, display label, stored instance, effects) for each stored effect on the subject that spec selects.

    spec is end_effect's eligibility filter (conditions, categories, select, ...); found() does the selecting.
    """
    from .effect_endings import found, name as effect_name

    rows = found(ctx.engine, subject, spec)
    # First letter only: str.capitalize() would lowercase the rest of a multi-word label ("Speed ft" -> "Speed ft").
    def label(item, kind):
        text = effect_name(item, kind)
        return text[:1].upper() + text[1:]

    return [(str(key), label(item, kind), (kind, key, item), []) for kind, key, item in rows]
