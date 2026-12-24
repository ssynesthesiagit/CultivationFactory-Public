"""The local AI's advice for one choice of a level-up: what to take, and why, in one sentence."""
from __future__ import annotations

import json
from typing import Any
from urllib.request import urlopen

from combat.busy import busy
from story import models

from .climb import Climb
from .mind import WORDS, called, one_of, told

SYSTEM = """You advise a player of Tianxia, a tabletop game of cultivators in an ancient, half-imaginary China. Its rules are close to D&D: each turn brings one Action and one Bonus Action, each round one Reaction, and only one art that needs Concentration runs at a time. A character has gained a level and has one thing to choose. Choose what makes this one better at the way they already fight, and what they still lack."""
QUESTION = """THE CHARACTER, level {level}: {name}. {story}
Walks: {walks}. Aspects: {aspects}. Scores: {scores}
Knows: {arts}

THE CHOICE: {label}. {line}
{options}

Answer with these lines:
PICK | the one to take
WHY | why this one suits this character, to the player, in one plain sentence of at most 25 words that names something they already do"""


def state(qwen: dict[str, Any]) -> str:
    """ready, busy with somebody else, or asleep. A Qwen that rests wakes up for this question, which takes some seconds."""
    try:
        with urlopen(qwen["url"].removesuffix("/v1") + "/slots", timeout=20) as answer:
            return "busy" if any(slot["is_processing"] for slot in json.load(answer)) else "ready"
    except OSError:
        return "asleep"


def suggest(rules: Any, sheet: dict[str, Any], draft: dict[str, Any], slot: str) -> dict[str, Any]:
    """What to take on this screen. The rules of thumb answer while the AI cannot, and add what it leaves open."""
    walk = Climb(rules, sheet, draft)
    screen = next(row for row in walk.rows if row["slot"] == slot)
    qwen = models.qwen()
    ai = state(qwen)
    if ai != "ready":
        return {"picks": screen["best"], "why": "", "ai": ai}
    if len(screen["options"]) == 1:
        return {"picks": screen["best"], "why": "", "ai": ai}
    shown = {row["id"]: row for row in screen["options"]}
    offered = {shown[key]["name"]: key for key in screen["fits"]}
    with busy():
        answer = models.ask(qwen, SYSTEM, [question(rules, walk, sheet, draft, screen, offered)], limit=120, shape=f'root ::= "PICK | " {one_of(offered)} "\\nWHY | " said\n{WORDS}')
    pick, _, why = answer.removeprefix("PICK | ").partition("\nWHY | ")
    first = offered[pick]
    beside = [] if slot.startswith("rise:") and not first.endswith(":1") else [key for key in screen["best"] if key != first]
    return {"picks": [first, *beside[:len(screen["best"]) - 1]], "why": why.strip(), "ai": ai}


def question(rules: Any, walk: Climb, sheet: dict[str, Any], draft: dict[str, Any], screen: dict[str, Any], offered: dict[str, str]) -> str:
    names, lines = rules.menus.names, {row["id"]: row.get("line") or "" for row in screen["options"]}
    arts = called({key: names[key] for key in sorted(walk.have["talents"]) if key in rules.menus.talents})
    return QUESTION.format(
        level=draft["from"], name=sheet["identity"]["display_name"], story=" ".join(filter(None, [draft["story"].get("concept") or draft["idea"], draft["story"].get("fights")])),
        walks=", ".join([*(names[key] for key in walk.have["paths"]), *(names.get(key, "") for key in walk.subpaths)]),
        aspects=", ".join(names[key] for key in sorted(walk.have["aspects"])), scores=", ".join(f"{key} {value}" for key, value in walk.scores.items()),
        arts=", ".join(arts), label=screen["label"], line=screen["line"],
        options="\n".join(f"- {name}: {told(rules, key, 260) if key in names else lines[key]}" for name, key in offered.items()))
