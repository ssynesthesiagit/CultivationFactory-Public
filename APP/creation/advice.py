"""The AI's advice for one choice of a level-up: what to take, and why, in one sentence."""
from __future__ import annotations

import json
from random import Random
from typing import Any
from urllib.request import urlopen

from combat.busy import busy
from story import models

from . import moves, raising, shaped
from .climb import Climb
from .mind import WORDS, called, one_of, told

SYSTEM = """You advise a player of Tianxia, a tabletop game of cultivators in an ancient, half-imaginary China. Its rules are close to D&D: each turn brings one Action and one Bonus Action, each round one Reaction, and only one art that needs Concentration runs at a time. A character has gained a level and has one thing to choose. Choose what makes this one better at the way they already fight, and what they still lack."""
PERSON = """THE CHARACTER, level {level}: {name}. {story}
Walks: {walks}. Aspects: {aspects}. Scores: {scores}
Knows: {arts}"""
QUESTION = """THE CHOICE: {label}. {line}
{options}

Answer with these lines:
PICK | the one to take
WHY | why this one suits this character, to the player, in one plain sentence of at most 25 words that names something they already do"""


def state(model: dict[str, Any]) -> str:
    """ready, busy with somebody else, or asleep. A Qwen that rests wakes up for this question, which takes some seconds."""
    if not models.local(model):
        return "ready" if models.ready(model) else "asleep"
    try:
        with urlopen(model["url"].removesuffix("/v1") + "/slots", timeout=20) as answer:
            return "busy" if any(slot["is_processing"] for slot in json.load(answer)) else "ready"
    except OSError:
        return "asleep"


def suggest(rules: Any, now: dict[str, Any], draft: dict[str, Any], slot: str, model: dict[str, Any]) -> dict[str, Any]:
    """What to take on this screen. The rules of thumb answer while the AI cannot, and add what it leaves open."""
    walk = Climb(rules, now, draft)
    ai = state(model)
    if ai == "ready":
        try:
            return {**suggested(rules, walk, draft, slot, model), "ai": ai}
        except OSError:
            ai = "asleep"
    return {**suggested(rules, walk, draft, slot, None), "ai": ai}


def suggested(rules: Any, walk: Climb, draft: dict[str, Any], slot: str, model: dict[str, Any] | None) -> dict[str, Any]:
    screen = next(row for row in walk.rows if row["slot"] == slot)
    if slot in ("forged", "immortal"):
        made = (techniques if slot == "forged" else arts)(walk, person(rules, walk, draft), model)
        return {"designs": made, "why": made[0]["idea"] if model else ""}
    if not model or len(screen["options"]) == 1:
        return {"picks": screen["best"], "why": ""}
    shown = {row["id"]: row for row in screen["options"]}
    offered = {shown[key]["name"]: key for key in screen["fits"]}
    with busy():
        answer = shaped.ask(model, SYSTEM, [person(rules, walk, draft) + "\n\n" + question(rules, screen, offered)], limit=120, shape=f'root ::= "PICK | " {one_of(offered)} "\\nWHY | " said\n{WORDS}')
    pick, _, why = answer.removeprefix("PICK | ").partition("\nWHY | ")
    first = offered[pick]
    beside = [] if slot.startswith("rise:") and not first.endswith(":1") else [key for key in screen["best"] if key != first]
    return {"picks": [first, *beside[:len(screen["best"]) - 1]], "why": why.strip()}


def techniques(walk: Climb, person: str, model: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The Forged Techniques of these levels, made as in creation; without the AI, those the server would make."""
    smith, kept, made = walk.smith(), walk.have_made("forged"), []
    count = min(max(1, walk.due()), smith.places - len(kept))
    if not model:
        return smith.compose(len(kept) + count, Random(), kept)[len(kept):]
    asked, shape, take = moves.asked(smith, count, kept, made.append, motif=walk.draft["motif"])
    answered(model, moves.SYSTEM, f"{person}\n\n{asked}", shape, take, 700)
    return made


def arts(walk: Climb, person: str, model: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The Immortal Arts of these levels, in the same way."""
    shop, kept, made = walk.workshop(), walk.have_made("immortal"), []
    if not model:
        return shop.compose(shop.places, Random(), kept)[len(kept):]
    asked, shape, take, limit = raising.asked(shop, kept, walk.draft["motif"], walk.have_made("forged"), lambda all_: made.append(all_[-1]))
    answered(model, raising.SYSTEM, f"{person}\n\n{asked}", shape, take, limit)
    return made


def answered(model: dict[str, Any], system: str, asked: str, shape: str, take: dict[str, Any], limit: int) -> None:
    with busy():
        answer = shaped.ask(model, system, [asked], limit=limit, shape=f"root ::= {shape}\n{WORDS}")
    for line in answer.split("\n"):
        tag, _, said = line.partition(" | ")
        take[tag](said)


def said_anew(design: dict[str, Any], before: dict[str, str], model: dict[str, Any]) -> dict[str, str]:
    """What a changed technique is for and what one sees of it, in the voice of what was said of it ``before``. Nothing while the AI cannot answer."""
    words: dict[str, str] = {}
    if state(model) == "ready":
        asked = moves.ANEW.format(name=design["name"], made_of=", ".join(design["made_of"]), lines="\n".join(design["lines"]), plain=f"{design['own']['idea']} {design['own']['picture']}", **before)
        take = {"WHY 1": lambda said: words.update(idea=said), "SEEN 1": lambda said: words.update(picture=said)}
        answered(model, moves.SYSTEM, asked, '"WHY 1 | " said "\\nSEEN 1 | " told', take, 200)
    return words


def question(rules: Any, screen: dict[str, Any], offered: dict[str, str]) -> str:
    names, lines = rules.menus.names, {row["id"]: row.get("line") or "" for row in screen["options"]}
    return QUESTION.format(label=screen["label"], line=screen["line"], options="\n".join(f"- {name}: {told(rules, key, 260) if key in names else lines[key]}" for name, key in offered.items()))


def person(rules: Any, walk: Climb, draft: dict[str, Any]) -> str:
    names = rules.menus.names
    arts = called({key: names[key] for key in sorted(walk.have["talents"]) if key in rules.menus.talents})
    return PERSON.format(
        level=draft["from"], name=walk.sheet["identity"]["display_name"], story=" ".join(filter(None, [draft["story"].get("concept") or draft["idea"], draft["story"].get("fights")])),
        walks=", ".join([*(names[key] for key in walk.have["paths"]), *(names.get(key, "") for key in walk.subpaths)]),
        aspects=", ".join(names[key] for key in sorted(walk.have["aspects"])), scores=", ".join(f"{key} {value}" for key, value in walk.scores.items()),
        arts=", ".join(arts))
