"""What people live by and how they receive a fellow believer."""
from functools import cache
from random import Random
import re

from . import families, houses, lessons, manuals
from .world import DAY, named

HERE = manuals.HERE

ARGUE = """Is the player disputing a belief with one of these people? Reply ARGUE and the person's number or NO.
A question that challenges it counts. Merely talking to them or seeing a custom does not."""
DEED = """Answer YES and the number of the outcome that actually happened, or NO. Judge deeds, never intentions, claims or hypothetical talk.
Only count a victory if people witnessed the argument and the other side conceded. Being won over requires the player's own assent."""


@cache
def every():
    out = {}
    for head, lines, _ in houses.blocks((HERE / "creeds.md").read_text()):
        name, kind = head.split(" | ")
        row = dict(line.split(": ", 1) for line in lines)
        row["kind"] = kind
        row["Argues"] = [line[8:] for line in lines if line.startswith("Argues: ")]
        row["Join"] = row["Join"].split(" | ")
        row["Where"] = row["Where"].split("; ")
        out[name] = row
    return out


@cache
def keepers():
    return {row["Keeper"]: name for name, row in every().items() if "Keeper" in row}


@cache
def local(land, town):
    return [name for name, row in every().items() if town and (land in row["Where"] or f"{land}, {town}" in row["Where"])]


def here(scene):
    return local(scene.land["key"], families.town(scene))


def daily(scene):
    dice = Random(f"{scene.world.seed} {scene.place['name']} {scene.world.now // DAY}")
    if not dice.randrange(5) and (names := here(scene)):
        return every()[dice.choice(names)]["Daily"]
    return ""


def belief(scene, person):
    """What they believe: settled where they are first met, and it goes with them."""
    if name := keepers().get(person["name"]):
        return name
    data = person["data"]
    if "creed" not in data and "beast" not in data:
        names, dice = here(scene), Random(f"{scene.world.seed} {person['name']}")
        words = {word.rstrip("s") for word in lessons._nouns(person["about"])}
        kin = [name for name in names if words & {w.rstrip("s") for w in lessons._nouns(every()[name]["Who"])}]
        data["creed"] = dice.choice(kin or names) if names and not dice.randrange(2 if kin else 4) else ""
        scene.world.change(person["id"], data=data)
    return data.get("creed", "")


def voice(scene, person):
    if name := belief(scene, person):
        row = every()[name]
        argument = row["Argues"][scene.world.now // DAY % len(row["Argues"])]
        return f" {person['name']} follows {name}. {row['Daily']} If pressed: {argument}"
    return ""


def choose(ask, prompt, verb, cases, text):
    if cases:
        lines = "\n".join(f"{i}. {desc}" for i, (_, desc) in enumerate(cases))
        shape = "root ::= \"NO\" | " + " | ".join(f'"{verb} {i}"' for i in range(len(cases)))
        reply = ask(prompt, f"{lines}\n{text}\nAnswer:", shape)
        if (m := re.match(rf"{verb} (\d+)\b", reply)) and int(m[1]) < len(cases):
            return cases[int(m[1])][0]


def page(scene, words, ask):
    data, party = scene.actor["data"], scene.party["data"]
    lines = [data.pop("parting", "")]
    for name in data.get("creeds", {}):
        if name in here(scene):
            _, help_, cost = every()[name]["Join"]
            lines.append(f"Fellows of {name} here must honour this: {help_}. Hold {scene.actor['name']} to this: {cost}")
    cases = []
    for person in scene.people():
        if named(person["name"], words + " " + scene.last) and (name := belief(scene, person)):
            row = every()[name]
            if re.search("argu|disagree|wrong|convince|belief|believe|faith|debate|dispute", words, re.I) or lessons._nouns(words) & lessons._nouns(name + " " + row["Holds"]):
                cases.append(((person, name), f"{person['name']}, {name}: {row['Holds']}"))
    if chosen := choose(ask, ARGUE, "ARGUE", cases, f"Last: {scene.last}\nPlayer: {words}"):
        person, name = chosen
        party["debating"] = [person["id"], name]
        row = every()[name]
        lines.append(f"{person['name']} argues: {row['Holds']} {' '.join(row['Argues'])} Private: {row['Breaks']} {row['True']} Never decide the player's answer.")
    return "".join(line + "\n" for line in lines if line)


def judge(scene, ask):
    data, said = scene.actor["data"], scene.before()[1]
    spoken, cases = lessons._nouns(said), []
    if debate := scene.party["data"].get("debating"):
        who, name = debate
        rival = scene.world.thing(who)["name"]
        cases.extend([(("won", name), f"The player won against {rival} in public."), (("agreed", name), f"{rival} won the player over.")])
    mine = data.get("creeds", {})
    for name in dict.fromkeys([*mine, *here(scene)]):
        deed, _, cost = every()[name]["Join"]
        kind, test = ("leave", f"Broke with {name} or violated this rule: {cost}") if name in mine else ("join", deed)
        if spoken & lessons._nouns(test + " " + name) or (kind == "leave" and re.search("renounce|forsake|quit", said, re.I)):
            cases.append(((kind, name), test))
    return choose(ask, DEED, "YES", cases, f"Player: {said}\nPassage: {scene.last}")


def settle(scene, verdict):
    data, world = scene.actor["data"], scene.world
    debate = scene.party["data"].pop("debating", None)
    if not verdict:
        return
    kind, name = verdict
    if kind == "join":
        data.setdefault("creeds", {})[name] = " ".join(scene.before()[1].split())
    if kind == "leave":
        del data["creeds"][name]
        data["parting"] = f"Show what follows leaving {name}: " + every()[name]["Leave"]
    town = world.town(scene.began["id"])
    for person in world.things("kind='person' AND state='' AND region=?", scene.land["key"]):
        if world.town(person["place"]) == town and belief(scene, person) == name:
            change = -1 if kind in ("won", "leave") else 1
            if kind in ("won", "agreed") and person["id"] == debate[0]:
                change *= 2
            world.feels(person["id"], scene.actor["id"], change, name)
