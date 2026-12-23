"""What a cultivator can do with qi: the arts of their path and of their Aspect, read from the game's own record of the Bible.

The game master is told each art in a sentence or two and may invent none. The game knows what an art costs and what is left to
pay with. Waking brings the first arts. Every level brings another for nothing, and practice up to three more, for days and a roll.
"""
from __future__ import annotations

from functools import lru_cache
import re

from factory_authoring.record_display import record_display
from rule_files import rule_json
from . import dao, mortal
from .world import clock_label

RECORD = mortal.APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
PATHS = {  # what arts are paid with, the least of it at each level, and the arts the path itself brings: at which level, and in the words of a story
    "Body Refining": ("Stamina", 0, {
        "iron_fist": (1, "Bare hands and feet hit like iron tools and break bone, plank and brick."),
        "stomping_step": (1, "One stamp of the foot carries them across a room, or out of a crowd that had closed on them."),
        "stamina_guard": (2, "They harden where a blow lands, and it does less than it should.")}),
    "Qi Cultivation": ("Qi", 2, {
        "qi_sensing": (1, "Within ten paces they feel working qi, spirits, curses, seals, possession and qi spent in the last hour, and by looking closely tell its kind and whether it is above them. A foot of stone, an inch of metal or lead hides it."),
        "meridian_regulation": (2, "With a hand laid on, they flush poison or sickness from somebody's meridians.")}),
    "Spirit Awakening": ("Resonance", 2, {
        "spiritual_sense": (1, "Within three paces they know whatever is alive, dead and walking, or a spirit, even in the dark or behind their back, and whether something else sits inside it."),
        "mind_spike": (1, "A needle of the soul driven into a mind within sixty feet. It hurts, and leaves a mark they can feel."),
        "soul_gaze": (2, "They look at somebody and see how strong they are and how badly hurt, what they feel, and any curse, haunting or altered memory on them.")})}
PRACTISED = 3  # arts that practice can add at each level
NO_ART = re.compile(r"Training|Initiation|Affinity|Stat Block|Limits?$|DC$|Package|[:(]")  # headings among the arts of an Aspect that are none
TABLE = re.compile(r".*\||(Action|Bonus Action|Reaction|Range|Area|Cost|Duration|Target|Use Limit|Limit|Prerequisite|Mortal|Foundation|Core Formation|Nascent Soul|Immortal|CL \d+)\b(.* / |[^.]*$)")  # what is printed above and below what an art does
SAID = 45  # words the game master gets for an art


# What there is

@lru_cache(maxsize=None)
def _taught(aspect: str) -> tuple[list[str], list[str]]:
    """The records of an Aspect's first arts, and of those a mortal realm cultivator can still learn, as the Bible orders them."""
    key, first, more = "tianxia.aspect." + dao.aspects()[aspect]["key"], [], []
    ours = sorted((one for one in rule_json(RECORD)["mechanics"].values() if one.get("aspect_id") == key and one["kind"] in ("base_ability", "talent") and "split_of" not in one), key=lambda one: (one["source"]["line"], -one["source"]["end_line"]))
    page = (mortal.APP / ours[0]["source"]["path"]).read_text(encoding="utf-8").splitlines()
    end = 0
    for one in ours:
        line = one["source"]["line"]
        if one["kind"] == "base_ability" and not NO_ART.search(one["name"]) and line > end:  # what stands inside another art is a part of it
            first.append(one["mechanic_id"])
            end = one["source"]["end_line"]
        elif one["kind"] == "talent" and "Mortal Realm" in next(text for text in reversed(page[:line]) if text.startswith("## ")):
            more.extend(key for key in one.get("split_into") or [one["mechanic_id"]] if record_display(key))  # several printed under one heading are learned one by one
    return first, more


@lru_cache(maxsize=None)
def art(key: str) -> dict:
    """One art: its name, its price, what the player reads and what the game master is told."""
    one, text = rule_json(RECORD)["mechanics"][key], record_display(key)["text"]
    paid = [part["amount"] or 2 for part in (one.get("cost") or [[]])[0] if part["resource"] in ("cp", "qi", "stamina", "resonance")]
    told = {end: words for _, _, arts in PATHS.values() for end, (_, words) in arts.items()}
    return {"key": key, "name": one["name"], "cost": sum(paid), "level": one.get("min_cl") or 1, "text": text, "about": told.get(key.rpartition(".feature.")[2]) or _short(text, one["name"])}


def _short(text: str, name: str) -> str:
    """What an art does, out of the card it is printed on: no table, no brackets, and no more than a sentence or two."""
    text = re.sub(r"\s*\((?:[^()]|\([^()]*\))*\)|Make an? [\w ]*Cultivation Attack[.:]|\bHit:", "", text)
    lines = [re.sub(rf"^(?:- )?(?:\d\. )?(?:{re.escape(name)}\s*:\s*)?", "", line.strip()).strip() for line in text.splitlines()]
    whole = " ".join(line if line[-1] in ".:;," else line + "." for line in lines if line and line != name and not TABLE.match(line))
    out = []
    for sentence in re.split(r"(?<=[.;])\s+", re.sub(r"\s+", " ", whole)):
        if out and len(" ".join([*out, sentence]).split()) > SAID:
            break
        out.append(sentence)
    return re.sub(r"[\s,;:]*\b(or|and)?[\s.,;:]*$", "", " ".join(out)) + "."


# What this character has

def known(data: dict) -> list[dict]:
    """What the path and the Aspect brought by themselves, and what was learned since."""
    if not data["level"]:
        return []
    path = f"tianxia.path.{data['path'].lower().replace(' ', '_')}.feature."
    return [art(key) for key in (*(path + key for key, (level, _) in PATHS[data["path"]][2].items() if level <= data["level"]), *_taught(data["aspect"])[0], *data.get("arts", []))]


def pool(data: dict) -> tuple[str, int]:
    """What the arts of this path are paid with, and how much of it there is when nothing is spent."""
    name, least, _ = PATHS[data["path"]]
    return name, data["level"] * max(least, mortal.mod(data["abilities"][mortal.key(data)]))


def left(data: dict) -> int:
    return pool(data)[1] - data.get("spent", 0)


def called(one: dict, words: str) -> tuple[str, dict | None]:
    """The art that the player's words name: what the game master is told of it, and the art if it is to be paid for."""
    name, data = one["name"], one["data"]
    if not data["level"]:
        return "", None
    mine, others = ([each for each in some if re.search(rf"\b{re.escape(each['name'])}\b", words, re.I if " " in each["name"] else 0)] for some in (known(data), open_to(data)))
    if mine:
        this, (what, _) = max(mine, key=lambda each: len(each["name"])), pool(data)
        if this["cost"] > left(data):
            return f"({name} reaches for {this['name']} and has too little {what} left for it. It does not come, whoever is there sees that, and there is nothing to roll for.)", None
        return f"({name} uses {this['name']}{f', which takes {this["cost"]} {what}' if this['cost'] else ''}. What it does: {this['about']})", this if this["cost"] else None
    if others:
        return f"({name} has never learned {others[0]['name']}. Nothing answers but a warmth under the skin, whoever is there sees that, and there is nothing to roll for.)", None
    return "", None


def spend(data: dict, this: dict) -> list[dict]:
    data["spent"] = data.get("spent", 0) + this["cost"]
    return [{"type": "coin", "text": f"−{this['cost']} {pool(data)[0]} for {this['name']}"}]


def rest(data: dict, long: bool) -> None:
    """A night brings everything back. An hour brings back half of a body's strength, twice a day, or a little qi, once."""
    if long:
        data.update(spent=0, breaths=0)
    elif data["level"] and data.get("breaths", 0) < (2 if data["path"] == "Body Refining" else 1):
        data["breaths"] = data.get("breaths", 0) + 1
        data["spent"] = max(0, data.get("spent", 0) - (pool(data)[1] // 2 if data["path"] == "Body Refining" else data["level"]))


def sheet(data: dict) -> list[str]:
    """What the game master has to know."""
    (name, most), now = pool(data), left(data)
    return [f"{name} {now} of {most}." + ("" if now or not most else " It is spent: nothing that costs any will come before they have rested."),
            "Arts, which is all that they can do with qi (whoever offers the player one as a choice calls it by its name): " + " ".join(f"{one['name']}{' (costs ' + str(one['cost']) + ')' if one['cost'] else ''}: {one['about']}" for one in known(data))]


# Learning more

def free(data: dict) -> int:
    """How many arts may be taken for nothing: one for the trial and one for each level."""
    return min(data["level"] + 1 - len(data.get("arts", [])) + sum(data.get("practised", {}).values()), len(open_to(data)))


def open_to(data: dict) -> list[dict]:
    return [one for one in map(art, _taught(data["aspect"])[1]) if one["level"] <= data["level"] and one["key"] not in data.get("arts", [])]


def learn(scene, marks: list[dict], name: str) -> str:
    """Take an art that the level has brought. Nothing is told; it is simply there."""
    data = scene.actor["data"]
    data["arts"] = [*data.get("arts", []), next(one["key"] for one in open_to(data) if one["name"] == name)]
    marks.append({"type": "got", "text": f"{scene.actor['name']} knows how: {name}"})
    return ""


def practise(scene, marks: list[dict], name: str) -> tuple[dict, str]:
    """Days of practice, and a roll whether it was enough. Whoever failed needs half as long the next time."""
    one, data = scene.actor, scene.actor["data"]
    new, halves = next(each for each in open_to(data) if each["name"] == name), data.get("halves", {})
    days = halves.get(new["key"]) or max(2, mortal.roll("1d6")[0] + 2 - max(mortal.mod(data["abilities"][key]) for key in ("INT", "WIS")))
    scene.on_time(marks, f"{days} days")
    mortal.rest(data, True)
    rest(data, True)
    roll = mortal.check(data, "Cultivation", str(10 + len(data.get("arts", []))))
    if roll["passed"]:
        data["arts"] = [*data.get("arts", []), new["key"]]
        level = str(data["level"])
        data["practised"] = {**data.get("practised", {}), level: data.get("practised", {}).get(level, 0) + 1}
        marks.append({"type": "got", "text": f"{one['name']} knows how: {name}"})
        came = "and now it comes when they call it. Write the days in passing, what the practice did to the body and who complained of it, and then the first time it comes right"
    else:
        data["halves"] = {**halves, new["key"]: (days + 1) // 2}
        came = "and it will not come yet. Write the days in passing, what the practice did to the body and who has been watching, and then the best attempt, and how near it was"
    roll["stake"] = f"{name}, after {days} days of practice"
    roll["text"] = f"Cultivation {roll['total']} against {roll['dc']}: {'success' if roll['passed'] else 'failure'}. At stake: {roll['stake']}"
    return roll, f"({one['name']} practised {name} for {days} days, in the hours nobody else wanted, {came}. What it does: {new['about']} It is {clock_label(scene.world.now)}.)"


def view(data: dict) -> dict | None:
    if not data["level"]:
        return None
    name, most = pool(data)
    return {"pool": {"name": name, "left": left(data), "most": most}, "known": known(data), "free": free(data),
            "practice": PRACTISED - data.get("practised", {}).get(str(data["level"]), 0), "open": open_to(data)}
