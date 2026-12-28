"""The peoples: who lives in a land besides humans, and what a hero is who comes from one of them.

What a people is, the Handbook prints (chapter 2, step 1, read by creatures/peoples.py). How many of them live in a land, and what one sees of somebody of them, stands in
peoples.md. No people has numbers of its own. What a hero was born as stands in one["data"]["born"]: their "people" and one thing that shows; the "likeness" of a
half-spirit; and a devil's "hunger", which anybody may have. A yao out of a demon house can be born with a Demonic Core, which is a Core like any other (cores.py).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

from creatures import beast, peoples

HALF, YAO, SKINS, WALKS = peoples.HALF_SPIRIT, peoples.YAO, "People of the Cast Skin", "Walking Spirit"
HOME = "jambudvipa"  # where all of them are at home
HOUSE = re.compile(r"^yao [^,]+, aged \d+, born in ")  # a demon house, whose children may have a Core from birth
KNOWN = "{name} is no human, and what they are is this: {people}. {text} What one sees or learns of it: {sign}. Whoever sees them sees what they are, unless they hide it, and it gives them no power beyond what stands here. How people take it is a matter of the land."
HUNGERS = """{name} is a devil: a hunger in them has learned to live on something of other people's, in their case this: {hunger}. What they live on instead: {leavings} That is their daily bread, and costs nobody anything. Whatever is freely given is a real gift and is gone for whoever gave it. To take it from somebody who does not want to give it would be the easy meal, and now and then one is within reach: let {name} smell it, and leave what they do to them. It is part of them, nobody else sits inside them, and it has nothing to do with a Demonic Core or with the arts of demonic cultivators."""

ASKS = {  # what the page about a hero has to say as well
    HALF: "one thing that their body remembers and nobody taught them, and what about it does not fit their life", YAO: "what of the animal or the plant still shows on them, and what that body could never do",
    WALKS: "what they were before they had a body, whose gift it grew around, how the family on their slip came to take them in, what pleases them, and what they cannot bear", SKINS: "who has one of their cast skins, and what its hands do all day",
    "The Unfallen": "what brought them down here, and what they tie to what"}
HUNGRY = "They are a devil, which is not a demon and has nothing to do with a Core: a hunger in them lives on this: {hunger}. {leavings}"
WORDLESS = "Like every spirit {name} has no words. Whatever the player lets {name} say or answer is one feeling with a thought folded into it, whole and at once: tell it as that, never as speech and never in quotation marks. Whoever is bound to {name}, or has loved them for long, gets all of it. Everybody else feels a push of it, guesses, and may guess wrong."
SENDS = " You have no words, like every spirit. Write what you feel and mean, and it goes over to whoever is near as one feeling with a thought in it. Whoever is close to you gets all of it, and the others have to guess."
CORED = "They were born in a demon house, with a stone below the breastbone that feeds on something, a Demonic Core. {does}"
SKIN = ("cast skin of last year", "An empty skin, whole down to the whorls of the thumb. Its hands do again and again, holding nothing, what they did last before the first rain. It cannot work or fight, and nobody is in it.")


@lru_cache(maxsize=1)
def _written() -> dict[str, dict[str, tuple[float, str, list[str]]]]:
    text = Path(__file__).with_name("peoples.md").read_text(encoding="utf-8")
    return {land: {name: (float(share), called, re.findall(r"^- (.+)$", signs, re.M)) for share, name, called, signs in re.findall(r"^## (\S+) \| (.+) \| (.+)\n((?:- .+\n?)+)", part, re.M)}
            for land, part in re.findall(r"^# (\w+)\n(.+?)(?=^# |\Z)", text, re.M | re.S)}


def drawn(dice, land: str, town: str, who: str) -> tuple[str, str]:
    """What somebody in this land is called whom nobody has met, and what one sees of it: most are human. In a town that belongs to a people, it is asked first who is one of them."""
    for rows in filter(None, (_written().get(re.sub(r"\W", "", town.lower())), _written()[land])):
        fell = dice.random() * 100
        for share, called, signs in rows.values():
            if (fell := fell - share) < 0:
                return called.format(who=who), dice.choice(signs) + ", "
    return who, ""


def _line(people: str) -> str:
    """What a player reads of a people."""
    return peoples.peoples()[people]["line"] + SENDS * (people == WALKS)


def choices() -> dict[str, list[dict]]:
    """What a hero may be born as, for the page where a life begins: the peoples, whose likeness a half-spirit carries, a yao's Core from birth, and a devil's hunger."""
    listed = lambda rows: [{"id": name, "name": name, "text": text} for name, text in rows.items()]
    return {"people": listed({name: _line(name) for name in peoples.peoples()}), "likeness": listed(peoples.likenesses()), "hunger": listed(peoples.hungers()),
            "core": [{"id": f"{row}.{cell}", "name": own["name"], "text": own["rule"]} for row, held in beast.ROWS.items() if held["core"] == "demonic" for cell, own in held["cells"].items()]}


def signs(dice, land: str) -> dict[str, str]:
    """For every people what a hero of it was or shows, and the house of a yao who is born with a Core. What shows of a half-spirit comes with the likeness that they carry."""
    of = {name: (_written()[land].get(name) or _written()[HOME][name])[2] for name in _written()[HOME] if name != HALF}
    return {name: dice.choice(signs).split(", ")[0] for name, signs in ({**of, "house": [sign for sign in _written()[HOME][YAO][2] if sign.startswith("born in ")]}).items()}


def chosen(data: dict) -> dict[str, list[str]]:
    """What the creation of the game is told of it, for the character's sheet."""
    return {key: [data["born"][key]] for key in ("people", "likeness", "hunger") if key in data.get("born", {})}


def called(one: dict) -> str:
    """What the hero is: a woman, or a half-spirit woman. Somebody who is neither woman nor man has the kind of body they are in there instead."""
    lean, born = one["data"]["lean"], one["data"].get("born", {})
    who = {"f": "woman", "m": "man"}.get(lean, f"{lean} (who is called “it”)")
    return _written()[HOME][born["people"]][1].format(who=who) if "people" in born else who


def shows(born: dict) -> str:
    """What one sees of them."""
    return born["sign"] if "sign" in born else peoples.likenesses()[born["likeness"]].split(". ")[0] if "likeness" in born else ""


def sheet(one: dict) -> list[str]:
    """What the game master has to know of it."""
    born, out = one["data"].get("born", {}), []
    if "people" in born:
        text = peoples.peoples()[born["people"]]["line"] + (f" The likeness they carry is that of {born['likeness']}: {peoples.likenesses()[born['likeness']]} It is part of their own soul, and nobody else sits inside them." if "likeness" in born else "")
        out.append(KNOWN.format(name=one["name"], people=called(one), text=text, sign=shows(born)))
        out += [WORDLESS.format(name=one["name"])] * (born["people"] == WALKS)
    if "hunger" in born:
        out.append(HUNGERS.format(name=one["name"], hunger=born["hunger"][0].lower() + born["hunger"][1:], leavings=peoples.hungers()[born["hunger"]].partition(": ")[2]))
    return out


def asks(life: dict) -> tuple[str, str]:
    """What whoever writes the page about a new hero is told of it, and what they have to say about it."""
    born, core = life.get("born", {}), life.get("core")
    told = [*([(f"What they are: {called({'data': life})}. {peoples.peoples()[born['people']]['line']} What one sees or learns of it: {shows(born)}.", ASKS[born["people"]])] if "people" in born else []),
            *([(CORED.format(does=beast.imprint(*core["id"].split("."))["rule"]), "what fed that stone when they were an infant")] if core else []),
            *([(HUNGRY.format(hunger=born["hunger"][0].lower() + born["hunger"][1:], leavings=peoples.hungers()[born["hunger"]]), "what their hunger does to them, and who knows of it")] if "hunger" in born else [])]
    return "".join(f"{fact} " for fact, _ in told), " Then a sentence more for each of these: " + "; ".join(tell for _, tell in told) + "." if told else ""


def view(one: dict) -> list[dict]:
    """What the player reads of it on their sheet."""
    born = one["data"].get("born", {})
    return [{"kind": kind, "name": f"{name}, {born['sign']}" if kind == "People" and "sign" in born else name, "text": _line(name) if kind == "People" else words} for kind, name, words in peoples.told(born)]
