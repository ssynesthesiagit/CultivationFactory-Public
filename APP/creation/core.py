"""Character creation as plain functions: what may be chosen, dice for the rest, and the live sheet."""
from __future__ import annotations

from typing import Any

from combat.realm_bands import TOP, realm_of

from . import gu, sheet
from .dice import Dice
from .forging import Forge
from .immortal import Workshop
from .menus import POWERS
from .rules import Rules
from .walk import Walk


def start(rules: Rules) -> dict[str, Any]:
    menus = rules.menus
    return {"levels": [{"level": cl, "realm": f"{realm_of(cl)} Realm"} for cl in range(1, TOP + 1)], "powers": POWERS, "lists": menus.lists}


def look(rules: Rules, draft: dict[str, Any]) -> dict[str, Any]:
    walk = _walk(rules, draft)
    return {**walk.look(), "sheet": sheet.show(rules, _whole(walk))}


def attempt(rules: Rules, draft: dict[str, Any]) -> dict[str, Any]:
    """Only the sheet a draft would have, to compare with: its numbers and the names of what it can do."""
    made = sheet.show(rules, _whole(_walk(rules, draft, quiet=True)))
    return {"sheet": {"summary": made["summary"], "buttons": [{"kind": row.get("kind"), "label": row["label"]} for row in made["buttons"]]}}


def _walk(rules: Rules, draft: dict[str, Any], **how: Any) -> Walk:
    walk = Walk(rules, rules.menus, draft, **how)
    if walk.keeper and draft["level"] >= 7 and sheet.made(draft, "joined"):
        walk.settle("joined", bench(walk))
    for kind, works in (("forged", sheet.forge), ("immortal", sheet.workshop)):
        if not walk.keeper and sheet.made(draft, kind) and sheet.ready(walk.choices):
            walk.settle(kind, works(rules, _whole(walk)))
    return walk


def bench(walk):
    land = None
    for cl in range(21, walk.level + 1):
        land = gu.growing(land, walk.choices, cl)
    return gu.Joined(walk.level, walk.draft["gu"], walk.have["talents"], land)


def _whole(walk: Walk) -> dict[str, Any]:
    return {**walk.draft, "choices": {**walk.assumed, **walk.choices}}


def forge(rules: Rules, draft: dict[str, Any], design: dict[str, Any] | None, job: str = "") -> dict[str, Any]:
    """The builder of Forged Techniques for the character of a draft."""
    return smith(rules, draft).answer(design, job=job, have=sheet.made(draft, "forged"))


def smith(rules: Rules, draft: dict[str, Any]) -> Forge:
    """Where the character of a draft forges, with what is still open in it assumed."""
    return sheet.forge(rules, _whole(Walk(rules, rules.menus, draft, quiet=True)))


def immortal(rules: Rules, draft: dict[str, Any], design: dict[str, Any] | None, job: str = "") -> dict[str, Any]:
    """The builder of Immortal Arts for the character of a draft."""
    return workshop(rules, draft).answer(design, job=job, have=sheet.made(draft, "immortal"))


def workshop(rules: Rules, draft: dict[str, Any]) -> Workshop:
    """Where the character of a draft raises its Immortal Arts, with what is still open in it assumed."""
    return sheet.workshop(rules, _whole(Walk(rules, rules.menus, draft, quiet=True)))


def reopened(rules: Rules, draft: dict[str, Any], chapters: list[str] | None = None) -> dict[str, Any]:
    """The draft with these chapters (or all) open again, to be chosen anew: what the player keeps stays."""
    chapter_of = {slot["slot"]: chapter for chapter, slots in Walk(rules, rules.menus, draft).chapters.items() for slot in slots}
    stays = lambda name, chapter: name in draft["kept"] or bool(chapters) and chapter not in chapters
    return {
        **draft,
        "choices": {slot: list(picks) for slot, picks in draft["choices"].items() if stays(slot, chapter_of.get(slot))},
        "designs": {kind: [design for design in designs if stays(design["name"], "arts")] if isinstance(designs, list) else designs for kind, designs in (draft.get("designs") or {}).items()},
        "story": {part: text for part, text in draft["story"].items() if text and stays(part, "idea" if part in ("concept", "fights") else "person")},
        **{part: draft.get(part, "") if stays(part, "person") else "" for part in ("name", "title")},
    }


def fill(rules: Rules, draft: dict[str, Any], chapters: list[str] | None = None, seed: Any = None) -> dict[str, Any]:
    """The dice choose the listed chapters anew; without a list they take what is open and leave the rest,
    also the empty places of a finished chapter that may stay empty."""
    dice, finished = Dice(seed), set()
    if chapters:
        draft = reopened(rules, draft, chapters)
    else:
        finished = {row["id"] for row in _walk(rules, draft).look()["chapters"] if row["done"]}
    walk = Walk(rules, rules.menus, dice.start(rules, draft), dice, chapters, finished)
    filled = {**draft, "choices": walk.choices, "story": dict(draft.get("story") or {})}
    crafts = lambda kind: not walk.keeper and sheet.ready(walk.choices) and (chapters and "arts" in chapters or kind not in (draft.get("designs") or {}))
    if draft["level"] >= 5 and "arts" not in finished and crafts("forged"):
        smith = sheet.forge(rules, filled)
        kept = [design for design in sheet.made(draft, "forged") if not smith.why_not(design)]
        filled["designs"] = {"motif": rules.menus.names[walk.choices["aspect"][0]], **(draft.get("designs") or {}), "forged": smith.compose(Dice.forged(draft["level"]), dice.random, kept)}
    if draft["level"] >= 15 and crafts("immortal"):
        works = sheet.workshop(rules, filled)
        kept = [design for design in sheet.made(draft, "immortal") if not works.why_not(design)][:works.places]
        filled["designs"] = {**(filled.get("designs") or {}), "immortal": works.compose(works.places, dice.random, kept)}
    if walk.keeper:
        designs = {}
        if draft["level"] >= 7:
            works = bench(walk)
            moves = [move for move in sheet.made(draft, "joined") if not works.why_not(move)][:works.places]
            if not moves and "joined" not in (draft.get("designs") or {}) and (not chapters or "arts" in chapters):
                moves = [works.shown(move) for move in works.suggestions(most=works.places)]
                moves = [{k: row[k] for k in ("name", "call", "lead", "supporters", "job", "picture", "idea")} for row in moves]
            designs["joined"] = moves
        filled["designs"] = designs
    if not chapters or "person" in chapters:
        dice.person(filled, rules.menus)
    return filled


def text(rules: Rules, record_id: str) -> dict[str, str]:
    return rules.menus.text(record_id)
