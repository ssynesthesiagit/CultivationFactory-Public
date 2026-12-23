"""Character creation as plain functions: what may be chosen, dice for the rest, and the live sheet."""
from __future__ import annotations

from typing import Any

from combat.realm_bands import realm_of

from . import sheet
from .dice import Dice
from .menus import POWERS
from .rules import Rules
from .walk import Walk


def start(rules: Rules) -> dict[str, Any]:
    menus = rules.menus
    return {"levels": [{"level": cl, "realm": f"{realm_of(cl)} Realm"} for cl in range(1, 21)], "powers": POWERS, "lists": menus.lists}


def look(rules: Rules, draft: dict[str, Any]) -> dict[str, Any]:
    walk = Walk(rules, rules.menus, draft)
    return {**walk.look(), "sheet": _sheet(rules, walk)}


def attempt(rules: Rules, draft: dict[str, Any]) -> dict[str, Any]:
    """Only the sheet a draft would have, to compare with: its numbers and the names of what it can do."""
    made = _sheet(rules, Walk(rules, rules.menus, draft, quiet=True))
    return {"sheet": {"summary": made["summary"], "buttons": [{"kind": row.get("kind"), "label": row["label"]} for row in made["buttons"]]}}


def _sheet(rules: Rules, walk: Walk) -> dict[str, Any]:
    return sheet.show(rules, {**walk.draft, "choices": {**walk.assumed, **walk.choices}})


def fill(rules: Rules, draft: dict[str, Any], chapters: list[str] | None = None, seed: Any = None) -> dict[str, Any]:
    """The draft with every open choice taken by dice; what is chosen already stays."""
    dice = Dice(seed)
    walk = Walk(rules, rules.menus, dice.start(rules, draft), dice, chapters)
    filled = {**draft, "choices": walk.choices, "story": dict(draft.get("story") or {})}
    if not chapters or "person" in chapters:
        dice.person(filled, rules.menus)
    return filled


def text(rules: Rules, record_id: str) -> dict[str, str]:
    return rules.menus.text(record_id)
