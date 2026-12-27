"""The local AI makes a character's own techniques: as the last question of its conversation in creation (creation/mind.py), and at a new level (creation/advice.py).

The server lays out good designs for different purposes (creation/forging.py). The model takes the one that is
most like this person, may turn one piece of it into another, and says what it is for, what one sees and what it is called.
"""
from __future__ import annotations

import json
import random
from string import ascii_uppercase
from typing import Any

from . import core
from .dice import Dice

QUESTION = """Now the {techniques} this person worked out alone. Nobody taught them, nobody else has them, and who has seen one tells of it. Everything about them comes out of this one life: the trade, the oddity, the day that changed it.{before}

{tasks}

Take the sketch for each technique that does what this person does in every fight, or what they do when it goes badly. Every part of it has to serve one idea, the image you name first: a change turns one thing into another, so take one only where the new thing belongs to that image more than the old one, else take nothing. Then say it in plain words, without words from the game and without numbers. Tell only what the sketch you took does once your change is made, not what another sketch or the thing you gave away would do: whoever reads it will use it in a fight and expect that.
Answer with these lines:
IMAGE | the one thing out of this person's life that all their techniques are made of, in at most ten words: a tool, a gesture, a sound, a place, an animal, a saying
{lines}"""
SAID = """WHY {n} | in one sentence of at most 16 words, what they made it for and which trick of their trade or their past is in it. Claim no effect that the sketch does not name
SEEN {n} | in one sentence of at most 18 words, the gesture itself: what hand, weapon, foot or voice does, and what it looks or sounds like; for each technique another gesture. Stop before it lands: what it does to anybody is told elsewhere"""
LINES = f"""SKETCH {{n}} | the sketch for technique {{n}}
CHANGE {{n}} | what is different about it
{SAID}
NAME {{n}} | two to five words as this person would call it: from what is seen, or a dry joke, or a line people know. No name of an art, no number, no two names built alike"""
ANEW = """A technique of this character has just been changed. It is called {name}, and this was said of it before:
- What it is for: {idea}
- What is seen: {picture}

THE SKETCH, as it is now, made of {made_of}:
{lines}
Said plainly, it is this now: {plain}

Say both once more about the same person, in the same voice and out of the same image, so that they fit the sketch as it is now. Whoever knew it before has to hear what is new in it, and what was true only before the change goes. Use plain words of your own, without words from the game and without numbers.
Answer with these lines:
WHY 1 | in one sentence of at most 20 words, what they made it for and which trick of their trade or their past is in it. Claim no effect that the sketch does not name
SEEN 1 | in two or three short sentences, together at most 40 words: the gesture itself, what it looks or sounds like, and what becomes of whoever it touches. Each thing that is said plainly above has its place in them"""


SYSTEM = """You make the techniques of a character in Tianxia, a tabletop game of cultivators in an ancient, half-imaginary China. Each technique is one idea out of this one life; two of the same person do different jobs."""


def make(one: Any) -> None:
    """Ask for the techniques this character still has to make, and put each into the draft when its last line is written."""
    made = list((one.draft.get("designs") or {}).get("forged", []))
    count = Dice.forged(one.draft["level"]) - len(made)
    if count <= 0:
        return

    def got(design: dict[str, Any]) -> None:
        made.append(design)
        one.draft["designs"] = {**(one.draft.get("designs") or {}), "forged": list(made)}
        one.tell({"chapter": "arts", "say": "", "choices": {}, "story": {}, "designs": one.draft["designs"]})

    question, shape, take = asked(core.smith(one.rules, one.draft), count, list(made), got, lambda said: one.draft.update(designs={**(one.draft.get("designs") or {}), "motif": said}))
    one.ask(question, shape, take, {}, 700)


def asked(smith: Any, count: int, kept: list[dict[str, Any]], got: Any, image: Any = lambda said: None, motif: str = "") -> tuple[str, str, dict[str, Any]]:
    """The question for ``count`` techniques, the shape of its answer, and what to do with each line of that. ``got`` is given each technique."""
    tasks = smith.choices(count, random.Random(), kept)
    told, shape, take, now = [], ['"IMAGE | " image'], {"IMAGE": image}, {}
    taken = {str(word).replace("_", " ") for design in kept for word in design["choices"].values()}

    def finish(name: str) -> None:
        got({**now["design"], "idea": now["why"], "picture": now["seen"], "name": name})

    for number, sketches in enumerate(tasks, 1):
        named = dict(zip(ascii_uppercase, sketches))
        turns = {letter: {"nothing": design, **smith.turns(design, random.Random(), [*kept, *(other for row in tasks for other in row if row is not sketches)], taken)} for letter, design in named.items()}
        taken |= {said.split(" instead of ")[0] for ways in turns.values() for said in ways} - {"nothing"}
        told.append(f"TECHNIQUE {number}\n" + "\n".join(
            f"- {letter}, {smith.table['jobs'][design['job']]['aim']}: {", ".join(smith.made_of(design))}. {' '.join(smith.text(design))}" + (f"\n  Changes: {'; '.join(smith.change(design, *turn) for turn in list(turns[letter].items())[1:])}." if len(turns[letter]) > 1 else "") for letter, design in named.items()))
        ways = " | ".join(f'"{letter}\\nCHANGE {number} | " ({" | ".join(map(json.dumps, turns[letter]))})' for letter in named)
        shape.append(f'"SKETCH {number} | " ({ways})')
        shape += [f'"WHY {number} | " said', f'"SEEN {number} | " said', f'"NAME {number} | " title']
        take.update({f"SKETCH {number}": lambda letter, turns=turns: now.update(turns=turns[letter]), f"CHANGE {number}": lambda said: now.update(design=now["turns"][said]),
                     f"WHY {number}": lambda said: now.update(why=said), f"SEEN {number}": lambda said: now.update(seen=said), f"NAME {number}": finish})
    count = len(tasks)
    before = "".join(f"\nThey already have {design['name']}: {design['picture']}" for design in kept) + (f"\nWhat all of these are made of: {motif}" if motif else "")
    return (QUESTION.format(techniques=f"{count} techniques" if count > 1 else "technique", before=before, tasks="\n\n".join(told), lines="\n".join(LINES.format(n=n) for n in range(1, count + 1))),
            ' "\\n" '.join(shape) + '\nimage ::= [a-zA-Z] [a-zA-Z ,\'-]{6,80}', take)
