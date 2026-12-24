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


def reopened(rules: Rules, draft: dict[str, Any], chapters: list[str] | None = None) -> dict[str, Any]:
    """The draft with these chapters (or all) open again, to be chosen anew: what the player keeps stays."""
    chapter_of = {slot["slot"]: chapter for chapter, slots in Walk(rules, rules.menus, draft).chapters.items() for slot in slots}
    stays = lambda name, chapter: name in draft["kept"] or bool(chapters) and chapter not in chapters
    return {
        **draft,
        "choices": {slot: list(picks) for slot, picks in draft["choices"].items() if stays(slot, chapter_of.get(slot))},
        "story": {part: text for part, text in draft["story"].items() if text and stays(part, "idea" if part in ("concept", "fights") else "person")},
        **{part: draft.get(part, "") if stays(part, "person") else "" for part in ("name", "title")},
    }


def fill(rules: Rules, draft: dict[str, Any], chapters: list[str] | None = None, seed: Any = None) -> dict[str, Any]:
    """The dice choose the listed chapters anew; without a list they take what is open and leave the rest."""
    dice = Dice(seed)
    if chapters:
        draft = reopened(rules, draft, chapters)
    walk = Walk(rules, rules.menus, dice.start(rules, draft), dice, chapters)
    filled = {**draft, "choices": walk.choices, "story": dict(draft.get("story") or {})}
    if not chapters or "person" in chapters:
        dice.person(filled, rules.menus)
    return filled


def text(rules: Rules, record_id: str) -> dict[str, str]:
    return rules.menus.text(record_id)
