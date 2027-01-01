"""What a character's "Use my Reaction by" setting means for its rows: the one place that marks them.

A plan is Auto (empty), Ask me ({"ask": true}) or My order ({"order": [ids, most important first], "off": [ids]}), and
may pick a "Choose one" reaction's option ({"options": {id: index}}). The marks are ``ask`` (the player is asked, Use or
Pass, while playing this character; under AI control it reacts as Auto), ``held_back`` (set to off) and ``priority``
(its rank); combat/typed_reactions.py and combat/d20_rewrite.py follow them. Auto leaves the rows without a mark.

A character is compiled with its saved plan. A plan saved during a fight is kept in the fight's metadata beside who
controls each fighter, and :func:`apply` marks the running engine's rows again. Recorded steps are read, not played
again, so an older step never changes.
"""
from __future__ import annotations

from typing import Any

_MARKS = ("ask", "held_back", "priority")


def player_decision(row: dict[str, Any]) -> bool:
    """Whether using this reaction row is up to the player: it takes the Reaction, has a price or is optional.
    A free trigger just happens; a count of uses is a limit, not a price."""
    if row.get("free") or row.get("block") == "save_rescue" and not row.get("reaction", True):
        return bool(row.get("optional") or row.get("cost")
                    or any(cost["amount"] and not cost["resource_id"].startswith("resource:uses.") for cost in row.get("costs") or ()))
    return True


def _names(reactions: list[dict[str, Any]], passives: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """The rows a plan governs, by ability: the reactions, and the optional paid triggers among the passives."""
    names: dict[str, list[dict[str, Any]]] = {}
    for row in [*(row for row in passives if row["block"] == "on_event" and row.get("optional")), *reactions]:
        if row.get("feature_id") and player_decision(row):
            names.setdefault(row["feature_id"], []).append(row)
    return names


def setting(plan: dict[str, Any], key: str) -> str:
    """What the plan says about one ability: ask, off or auto."""
    if plan.get("ask"):
        return "ask"
    return "off" if key in (plan.get("off") or []) and key not in (plan.get("order") or []) else "auto"


def ranking(plan: dict[str, Any], names: Any) -> list[str]:
    """My order over these reactions, the unlisted ones last; empty when the plan has no order of its own."""
    order = [key for key in dict.fromkeys(plan.get("order") or []) if key in names]
    if plan.get("ask") or not order and all(setting(plan, key) == "auto" for key in names):
        return []
    return order + [key for key in names if key not in order and setting(plan, key) != "off"]


def mark(reactions: list[dict[str, Any]], passives: list[dict[str, Any]],
         plan: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Both lists with the plan's marks, in place of any earlier plan's. The rows given are left as they are."""
    names = _names(reactions, passives)
    order = ranking(plan, names)
    options = plan.get("options") or {}
    governed = {id(row) for rows in names.values() for row in rows}

    def marked(row: dict[str, Any]) -> dict[str, Any]:
        rewrite = row.get("block") == "d20_rewrite"  # asked about, but neither ranked nor set to off
        if not rewrite and id(row) not in governed:
            return row
        key = row["feature_id"]
        row = {name: value for name, value in row.items() if name not in _MARKS}
        if setting(plan, key) == "ask":
            row["ask"] = True
        elif not rewrite and setting(plan, key) == "off":
            row["held_back"] = True
        elif not rewrite and order:
            row["priority"] = order.index(key)
        picked = next((mode for mode in row.get("reaction_modes") or [] if mode["index"] == options.get(key)), None)
        if picked and row["option"] != picked["index"]:
            row.update(option=picked["index"], effects=picked["effects"])
        return row

    return [marked(row) for row in reactions], [marked(row) for row in passives]


def apply(engine: Any, plans: dict[str, dict[str, Any]]) -> None:
    """The plans saved during this fight, on the running engine. A summoned creature is asked about as its owner is."""
    if plans == getattr(engine, "reaction_plans", {}):
        return
    engine.reaction_plans = plans
    for actor_id in list(engine.typed_reaction_rows):
        owner = (engine.summon_records.get(actor_id) or {}).get("owner")
        plan = plans.get(owner or actor_id)
        if plan is not None:
            engine.typed_reaction_rows[actor_id], engine.typed_passive_rows[actor_id] = mark(
                engine.typed_reaction_rows[actor_id], engine.typed_passive_rows[actor_id],
                {"ask": plan.get("ask")} if owner else plan)
