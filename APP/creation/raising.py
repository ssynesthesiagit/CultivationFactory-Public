"""The local AI chooses and names a character's Immortal Arts, among good ones that the workshop has put together for it."""
from __future__ import annotations

import random
from typing import Any, Callable

from combat import immortal

from .immortal import FIRST, JOBS, Workshop

QUESTION = """Now what the Dao makes of these arts. From level 15 a cultivator's own art is raised by a Dao into something nobody else in the world has. This person has {count}.
{before}
WHAT IT CAN BE. Each is raised from an art they have; the number is what you answer with. "Or" is the same with one thing changed.
{offers}

Choose what continues this person's own way of fighting, with what they are known for, and could belong to nobody else. It is one idea: what it is raised from, what the Dao adds and what it asks in return belong together, and its name, its idea and its look say that same thing. Tell only what the line of your number does, not what another line adds: whoever reads it will press it in a fight and expect that.
Answer with one line{each}:
ART1 | its number | its name | its idea | its look
- The name: two to five words as this person would call it: out of what is seen, or a dry joke, or a saying from their life. No name of an art or a Dao, no two names built alike.
- The idea: one sentence of at most {idea} words, as this person would tell it to a friend: what they do to whom with it, and what it asks of them, but only where it asks something. No numbers, no words from the game and no names of the arts it comes from.
- The look: one sentence of at most {look} words, what somebody standing there sees when it happens."""


SYSTEM = """You raise the arts of a character in Tianxia, a tabletop game of cultivators in an ancient, half-imaginary China, to Immortal Arts. Each is one idea out of this one life; two of the same person do different jobs."""


def told(shop: Workshop, design: dict[str, Any]) -> tuple[str, str]:
    """One Art that could be, as the model reads it: what it is raised from, and what that adds and asks."""
    source = shop.source(design)
    dao, factors, burdens = immortal.pieces(design)
    said = lambda parts: " ".join(immortal.spoken(part["says"], design, source, shop.who) for part in parts)
    does = shop.gives(design["source"])
    return (f"{source['name']} ({does if len(does) < 170 else does[:170].rpartition(';')[0] or does[:170].rpartition(' ')[0]}), raised by the Dao of {dao['name']}",
            f"It adds: {said(factors)}" + (f" It asks: {said(burdens)}" if burdens else ""))


def asked(shop: Workshop, have: list[dict[str, Any]], motif: str, forged: list[dict[str, Any]], show: Callable[[list[dict[str, Any]]], None]) -> tuple[str, str, dict[str, Any], int] | None:
    """The question for the Arts still to be made, the shape of its answer, what to do with each line of that, and how long it may be.
    The model chooses them and says them in its own words. ``show`` gets all the character has whenever one is finished."""
    dice, count = random.Random(), shop.places - len(have)
    fresh, jobs = shop.tasks(have)
    apart, places = list(have), []  # for each place the Arts it can have: no job twice, no source twice
    for at in range(count):
        offered = []
        for job in fresh[at::count]:
            offered += shop.best(job, dice, apart=[*apart, *offered], count=2 if count > 3 else 3)
        for job in jobs:  # a job twice only when there is no other
            offered = offered or shop.best(job, dice, apart=apart, count=2)
        apart += offered
        if offered:
            places.append({f"{at * 10 + number}{letter}": made for number, design in enumerate(offered[:4], 1) for letter, made in zip(["", "b", "c"], [design, *shop.swapped(design, dice, 1 if count > 3 else 2, {part for each in apart for part in each["factors"]})])})
    if not places:
        return None
    texts = []
    for at, offered in enumerate(places, 1):
        texts.append(f"\nFOR ART{at}")
        for key, design in offered.items():
            source, more = told(shop, design)
            texts.append(f"{key}. {JOBS[design['job']][0]}. {source}. {more}" if key.isdigit() else f"{key}. Or, raised from the same art, it adds only this instead: {more.removeprefix('It adds: ')}")
    shape, take, made = [], {}, []
    for at, offered in enumerate(places, 1):

        def raised(said: str, offered: dict[str, Any] = offered) -> None:
            key, name, idea, picture = (part.strip() for part in said.split(" | "))
            made.append({**offered[key], "name": name, "idea": idea, "picture": picture})
            show([*have, *made])

        take[f"ART{at}"] = raised
        shape.append(f'"ART{at} | " ({" | ".join(chr(34) + key + chr(34) for key in offered)}) " | " title " | " said " | " said')
    count, (idea, look) = len(places), (14, 12) if len(places) > 2 else (20, 25)
    before = "\n".join(filter(None, [f"The image all their arts share: {motif}" if motif else "", "The techniques they made before, whose names are taken: " + "; ".join(f"{each['name']}: {each['idea']}" for each in forged) if forged else ""]))
    return (QUESTION.format(count="one" if count == 1 else f"{count}, each for another moment of the fight", before=before, offers="\n".join(texts), idea=idea, look=look,
                            each=f", and then the same for {', '.join(f'ART{at}' for at in range(2, count + 1))}" if count > 1 else ""),
            ' "\\n" '.join(shape), take, 160 * count)
