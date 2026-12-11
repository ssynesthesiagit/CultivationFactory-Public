"""One post-resolution effect choice (choose_from) and its live-state menu (live_options).

combat/ext/effect_choices.choose_effects delegates here. This is engine code, kept out of combat/ext/
so that directory does not grow (rule 6). The chooser is asked through the same choice transport as any other
choice (needle.ask), and the options come from the static rows or from the affected creature's live state.
"""
from __future__ import annotations

from typing import Any


def choose_from(ctx: Any, spec: dict[str, Any]) -> None:
    """One post-resolution choice: **who** decides, and where the options come from.

    ``chooser``: ``"actor"`` (the creature taking the action; the default) or ``"target"`` (the creature the
    effect landed on). A chooser that is not the actor is asked through the same choice transport as its own
    choices: its controller answers for a player, or its AI decides, exactly as for any other choice.
    ``options``: static labeled effect bundles, unchanged from choose_effects.
    ``options_from``: ``{"query": "conditions"}`` builds the menu from the affected creature's live state:
    it reads the same stored-effect fields as end_effect.found (conditions, categories, select, ...) and ends
    the selected instance. ``count``, ``name``, ``result`` and ``preference_menu`` mean what they did before.
    ``allow_decline`` (or ``optional``): the printed "may" -- the chooser can pass and take nothing.
    A static option whose effects are only end_effect rows matching nothing the subject bears is not
    offered: picking it could only report that there is nothing to end. A chooser that is down
    (inactive or at 0 HP) is not asked at all.
    """
    from .typed_executor import run_effects
    from .ext.needle import CHOICE, ask, checkpoint_id
    from .ext.menus import picks

    subject = ctx.target if ctx.target is not None else ctx.actor
    chooser = subject if str(spec.get("chooser") or "actor") == "target" else ctx.actor
    if not chooser.active or chooser.current_hp <= 0:
        return  # a down creature cannot be asked to choose
    entries: dict[str, dict[str, Any]] = {}
    for row in spec.get("options") or []:
        effects = row.get("effects") or []
        if effects and all(effect.get("type") == "end_effect" for effect in effects):
            from .ext.end_effect import found

            if not any(found(ctx.engine, subject, effect) for effect in effects):
                continue  # nothing for this option to end on the subject (e.g. Stand from Prone when not Prone)
        entries[str(row["label"])] = dict(row)
    for label, display, instance, effects in live_options(ctx, subject, spec.get("options_from") or {}):
        entries[label] = {"label": label, "display_label": display, "effects": effects, "_instance": instance}
    if not entries:
        return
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
    decline = bool(spec.get("allow_decline") or spec.get("optional"))
    picked = ask(ctx.engine, ctx.intent,
        checkpoint_id(ctx.engine, "effect_choices", chooser.entity_id, ctx.source, subject.entity_id),
        chooser, CHOICE + "effect_choices", list(entries), minimum=0 if decline else count, maximum=count,
        allow_decline=decline,
        name=name, target_id=subject.entity_id, preferred=preferred,
        labels={label: str(row["display_label"]) for label, row in entries.items() if row.get("display_label")},
        prompt=f"{heading}{against} {moment}. {pick}")
    for label in picked:
        row = entries[label]
        instance = row.get("_instance")
        if instance is not None:
            from .ext.end_effect import remove_instance

            kind, key, item = instance
            remove_instance(ctx, subject, kind, key, item)
        else:
            run_effects(ctx, [dict(effect) for effect in row.get("effects") or []])


def live_options(ctx: Any, subject: Any, spec: dict[str, Any]) -> list[tuple[str, str, Any, list[dict[str, Any]]]]:
    """(id, display label, stored instance or None, effects) for one options_from query on ``subject``.

    Shared helper module: choose_from is its only consumer today; another choice transport may use it when
    it needs the same live-state menu.
    """
    query = str(spec.get("query") or "")
    if not query:
        return []
    from .ext.end_effect import found, name as effect_name

    if query != "conditions":
        raise ValueError(f"Unknown options_from query: {query}")
    eligibility = {key: value for key, value in spec.items() if key not in {"query", "effects"}}
    if "select" not in eligibility:
        eligibility["select"] = "any"
    rows = found(ctx.engine, subject, eligibility)
    # First letter only: str.capitalize() would lowercase the rest of a multi-word label ("Speed ft" -> "Speed ft").
    def label(item, kind):
        text = effect_name(item, kind)
        return text[:1].upper() + text[1:]

    return [(str(key), label(item, kind), (kind, key, item), []) for kind, key, item in rows]
