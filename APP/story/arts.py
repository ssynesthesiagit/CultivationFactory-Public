"""What a cultivator can do with qi: the arts of their path, of their Aspects, and what they have learned, as their sheet has them.

The game master is told each art in a sentence or two and may invent none. The game knows what an art costs and what is left to
pay with. Waking brings the first arts. Every level brings another for nothing, and practice up to five more, for days and a roll.
"""
from __future__ import annotations

from functools import lru_cache
import re

from path_keys import POOLS, POOL_NAMES, CORE_IDS
from combat import manuals
from combat.factory_compiler import compile_character
from combat.body_variants import inward_line
from creation.ways import CLOSED
from creation_training_authority import CREATION_TRAINING_MAX_PER_CL as PRACTISED
from factory_authoring.record_display import record_display
from rule_files import rule_json
from . import dao, houses, mortal, scars
from .world import clock_label

RECORD = mortal.APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
TOLD = {name: text.rstrip("\n") for name, text in houses.parts(mortal.REGIONS.parent / "arts.md").items()}
CAME = {True: "and now it comes when they call it. Write the days in passing, what the practice did to the body and who complained of it, and then the first time it comes right",
        False: "and it will not come yet. Write the days in passing, what the practice did to the body and who has been watching, and then the best attempt, and how near it was"}
NO_ART = re.compile(r"Training|Initiation|Affinity|Stat Block|Limits?$|DC$|Package|illing Creature|[:(]")  # headings among the arts of an Aspect that are none
TABLE = re.compile(r".*\||(Requires|Concentration|Use limit):|(Action|Bonus Action|Reaction|Range|Area|Cost|Duration|Target|Use Limit|Limit|Prerequisite|Mortal|Foundation|Core Formation|Nascent Soul|Immortal|CL \d+)\b([^.]* / |[^.]*$)")  # what is printed above and below what an art does
SAID = 45  # words the game master gets for an art
HEADING = re.compile(r"(?!When |At the |[Tt]rigger: )(\S+ ){0,7}\S+(?<![.:;,])")  # a short line that is no sentence: a title in the middle of a card, or how often the art can be used


def titled(name: str) -> str:
    """The name of an art without what is printed behind it."""
    return re.sub(r" \*?\(.*?\)\*?", "", name)


@lru_cache(maxsize=1)
def explanations():
    """Each Way or path has its own names for what it teaches."""
    text = (mortal.REGIONS / "calling_arts.md").read_text(encoding="utf-8")
    owners = {"Way of " + row["name"]: key for key, row in dao.ACCESS.items()}
    owners.update({name: way["record"] for name, way in dao.every().items()})
    owners.update({path["name"]: key for key, path in dao.PATH_TABLE.items()})
    out = {}
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        title, _, lines = block.partition("\n")
        owner = owners[title.partition(" *")[0].strip()]
        for name, words in re.findall(r"^(.+?): (.+)$", lines, re.M):
            out[owner, name] = words
            for part in re.split(r", | & | — | - | \+ ", name):
                out.setdefault((owner, part), words)
    return out


@lru_cache(maxsize=None)
def art(key: str, paths: tuple = (), insights: tuple = ()) -> dict:
    """One art: its name, its price and the pool ``of`` which alone it can be paid, what the player reads and what the game master is told. A Body Refiner's qi stays in the body, and the art works as their body has it."""
    mechanics = rule_json(RECORD)["mechanics"]
    if key not in mechanics:  # learned a second time, as a version of an Aspect lets one do
        return art(key.split("#")[0], paths, insights) | {"key": key}
    one, text, inward = mechanics[key], record_display(key)["text"], inward_line(key, paths, insights) or ""
    paid = [part for part in (one.get("cost") or [[]])[0] if part["resource"] in ("cp", *POOLS.values())]
    name = titled(one["name"])
    owner = one.get("aspect_id") or one.get("path_id")
    words = explanations().get((owner, name), "")
    for parts, form in ((name.split(" & "), "{1}"), (re.findall(r"^- ([^:(]+?)(?: \([^)]*\))?: ", text, re.M), "{0}: {1}")):  # several under one name
        if not words and all((owner, part) in explanations() for part in parts):
            words = "\n".join(form.format(part, explanations()[owner, part]) for part in parts)
    return {"key": key, "name": name, **({"plain": words} if words else {}), "cost": sum(part["amount"] or 2 for part in paid), "of": next((POOL_NAMES[CORE_IDS[part["resource"]]] for part in paid if part["resource"] != "cp"), ""), "aspect": one.get("aspect_id"), "text": f"{inward}\n{text}".strip(), "about": TOLD.get(key.rpartition(".feature.")[2]) or short(text, one["name"]), "inward": inward,
            "harms": any(part["type"] in ("attack", "save", "damage") for part in one.get("effects") or [])}


def printed(key: str) -> str:
    """What stands in the Bible about one of the forms that a path lets somebody choose, where it says anything about each."""
    return re.sub(r"^- [^:]+: ", "", plain(card["text"])).replace("\n- ", "\n") if (card := record_display(key)) else ""


def choice(feature: str, option: str) -> str:
    """What the Bible prints about one of the things that a feature or an art lets somebody choose; nothing where only the card of the whole tells it."""
    return printed(option) or printed(f"{feature.replace('.second_', '.')}#{option}")


def does(one: dict) -> str:
    """What it does, as the game master hears it."""
    return f"Through their own body, {one['inward'].partition(': ')[2].rstrip('.').replace('you', 'them')}: {one['about']}" if one.get("inward") else one["about"]


def plain(text: str) -> str:
    """The Bible's own print without its marks."""
    return re.sub(r"[*`]|^#+ ", "", text, flags=re.M)


def short(text: str, name: str) -> str:
    """What an art does, out of the card it is printed on: no table, no brackets, and no more than a sentence or two."""
    text = re.sub(r"\s*\((?:[^()]|\([^()]*\))*\)|Make an? [\w ]*Cultivation Attack[.:]|\bHit:", "", text)
    lines = [re.sub(rf"^(?:- )?(?:\d\. )?(?:{re.escape(name)}\s*:\s*)?", "", line.strip()).strip() for line in text.splitlines()]
    lines = [line for line in lines if line and line != name and not TABLE.match(line)]
    whole = " ".join(line if line[-1] in ".:;," else line + "." for at, line in enumerate(lines, 1) if at == len(lines) or not HEADING.fullmatch(line))
    out = []
    for sentence in re.split(r"(?<=[.;])\s+", re.sub(r"\s+", " ", whole)):
        if out and len(" ".join([*out, sentence]).split()) > SAID:
            break
        out.append(sentence)
    return re.sub(r"[\s,;:]*\b(or|and)?[\s.,;:]*$", "", " ".join(out)) + "."


def gist(about: str) -> str:
    """The first sentence of it, or as many as it takes until they say something."""
    said = re.split(r"(?<=[.;]) ", about)
    return next(start for end in range(1, len(said) + 1) if len((start := " ".join(said[:end])).split()) >= 8 or end == len(said))


# What this character has

def techniques(sheet, pools):
    """Use the fight buttons, including their built-in talents and their price."""
    if not (keys := manuals.learned(sheet)):
        return []
    actions = compile_character(sheet, actor_id="actor:me")["action_catalog"]
    prices = {source: row["costs"] for row in actions if (source := row["parameters"].get("typed", {}).get("source")) in keys}
    out = []
    for key in keys:
        move = manuals.techniques(sheet)[key]
        pool, cost = next(((POOL_NAMES[resource], amount) for resource, amount in prices.get(key, ()) if POOL_NAMES.get(resource) in pools), ("", 0))
        base = art(move["base"])
        out.append(dict(key=key, name=move["name"], aspect=move["aspect"], cost=cost, of=pool, harms=base["harms"],
                        text=manuals.text(key, sheet), about=f"{move['says']} {gist(base['about'])}"))
    return out


def known(one: dict) -> list[dict]:
    """What the path and the Aspects brought by themselves, and what was learned since."""
    path = lambda key: key.startswith("tianxia.path.")
    own = [art(key, *one["body"]["walks"]) for key in one["body"]["arts"] if (key.rpartition(".feature.")[2] in TOLD if path(key) else key.startswith("tianxia.") or not NO_ART.search(rule_json(RECORD)["mechanics"][key]["name"]))]
    return list({each["name"]: each for each in own + one["body"]["own"] + one["body"]["raised"] + one["body"].get("techniques", [])}.values())


def held(one: dict) -> set[str]:
    """The Ways, the versions of Ways and the arts that are theirs."""
    has = one["body"]
    return {*(move["key"] for move in has.get("techniques", ())), *has["learned"], *(row["id"] for row in has["versions"]), *has["arts"]}


def met(one: dict) -> set[str]:
    """What else stands open to them in their cultivation journal (journal.py)."""
    return {key for key, row in one["body"]["met"].items() if row["how"] not in CLOSED}


def form(one: dict) -> list[dict]:
    """What the Foundation does for them, for whoever stands on one that is not strained."""
    return [] if scars.strain(one) else (one["body"].get("foundation") or {}).get("does", [])


def open_to(one: dict) -> list[dict]:
    return [art(key, *one["body"]["walks"]) | {"asks": one["body"]["asks"].get(key, [])} for key in one["body"]["open"]]


def left(one: dict) -> dict[str, int]:
    """What is left in each of their pools. Every path of theirs has one."""
    return {pool: most - one["data"].get("spent", {}).get(pool, 0) for pool, most in one["body"]["pools"].items()}


def pays(one: dict, this: dict) -> str:
    """The pool that an art is paid from: its own, or the fullest of theirs, as in a fight. Nothing where too little is left."""
    has = {pool: now for pool, now in left(one).items() if this.get("of") in ("", None, pool)} or left(one)
    pool = max(has, key=has.get)
    return pool if this["cost"] <= has[pool] else ""


def price(one: dict, this: dict) -> str:
    """What an art costs, with its pool where that could be another."""
    return f"{this['cost']} {this['of']}" if this.get("of") and len(one["body"]["pools"]) > 1 else str(this["cost"])


def _named(some: list[dict], words: str) -> list[dict]:
    return [each for each in some if re.search(rf"\b{re.escape(each['name'])}\b", words, re.I if " " in each["name"] else 0)]


def harms(one: dict, words: str) -> bool:
    """Do the player's words name an art that is there to harm somebody?"""
    return any(each["harms"] for each in _named(known(one), words))


def called(one: dict, words: str) -> tuple[str, dict | None]:
    """The art that the player's words name: what the game master is told of it, and the art if it is to be paid for."""
    name = one["name"]
    mine, others = _named(known(one), words), _named(open_to(one), words)
    if mine:
        this = max(mine, key=lambda each: len(each["name"]))
        if not (pool := pays(one, this)):
            return f"({name} reaches for {this['name']} and has too little {this.get('of') or ' or '.join(one['body']['pools'])} left for it. It does not come, whoever is there sees that, and there is nothing to roll for.)", None
        return f"({name} uses {this['name']}{f', which takes {this["cost"]} {pool}' if this['cost'] else ''}. What it does: {does(this)})", this if this["cost"] else None
    if others:
        return f"({name} has never learned {others[0]['name']}. Nothing answers but a warmth under the skin, whoever is there sees that, and there is nothing to roll for.)", None
    return "", None


def spend(scene, this: dict) -> list[dict]:
    """The qi that an art takes. Much of it at once goes through old injuries, and the last of a pool leaves the body exhausted."""
    one, burdens = scene.actor, this.get("burdens", ())
    pool, spent = pays(one, this), one["data"].get("spent", {})
    one["data"]["spent"] = {**spent, pool: spent.get(pool, 0) + this["cost"]}
    marks = [{"type": "coin", "text": f"−{this['cost']} {pool} for {this['name']}"}] + (scars.flares(one) if this["cost"] >= scars.MUCH else []) + ([] if left(one)[pool] else scars.emptied(one))
    if "debt_created" in burdens:
        scene.on_promise(marks, one["name"], f"For {this['name']} they owe Fate safe passage for the next lost traveller, without payment.")
    if "fate_scar" in burdens and all(mark["from"] != "fate_scar" for mark in one["data"].get("marks", ())):  # it stays as it is, however often they bend fate
        marks += scars.leave(one, "fate_scar", name="Fate Scar", kind="scar", path="any", touches=["Stealth"], flares="-", feels="A line across the palm shows where fate was bent.")
    if "memory_offering" in burdens:
        scene.world.db.execute("DELETE FROM heard WHERE who=?1 AND event=(SELECT max(event) FROM heard WHERE who=?1)", (one["id"],))
    if "higher_authority_notice" in burdens:
        scene.world.happened(f"A divine office took note of {one['name']} using {this['name']} at {scene.place['name']}.", place=scene.place["id"], region=scene.party["region"], about=[one["id"]])
    return marks


def taken(one: dict, before: list[dict]) -> str:
    """What the game master should show when somebody takes a version of a Way."""
    return "".join(f" They now follow {row['name']} of the {row['group']}. Show how it feels different in them. {row['line']}" for row in one["body"]["versions"] if row not in before)


def recovery(one: dict) -> str:
    """How much of each pool an hour's rest can bring back."""
    out = ["A night's rest with meditation restores it all. So do two hours of cultivation, once between nights."]
    for path in one["body"]["paths"].values():
        pool = path["pool"]
        if pool in ("Stamina", "Chakra Points"):
            out.append(f"An hour's rest restores {one['body']['pools'][pool] // 2} {pool}, twice a day.")
        else:
            out.append(f"The first hour's rest of the day restores {path['level']} {pool}.")
    return " ".join(out)


def pools(one: dict) -> str:
    return " ".join(f"{pool} {now} of {one['body']['pools'][pool]}." + ("" if now or not one["body"]["pools"][pool] else " It is spent: nothing that costs any will come before they have rested.") for pool, now in left(one).items())


def sheet(one: dict) -> list[str]:
    """What the game master has to know."""
    has = one["body"]
    return [pools(one),
            "Arts, which is all that they can do with qi, each in short (whoever offers the player one as a choice calls it by its name): " + " ".join(f"{each['name']}{f' (costs {price(one, each)})' if each['cost'] else ''}: {gist(does(each))}" for each in known(one)),
            *(f"They follow {row['name']} of the {row['group']}." for row in has["versions"]),
            *([f"Their Foundation, the {has['foundation']['name']}: {has['foundation']['about']} " + (f"It is strained, and none of its powers answers until this is mended: {silent}." if (silent := scars.strain(one)) else " ".join(f"{each['name']}: {each['about']}" for each in form(one)))] if has["foundation"] else []),
            *(f"Insight, {name}: {short(plain(text), name)}" for name, text in has["insights"])]


def trains(scene, marks: list[dict], what: str, dc: int, edge: str = "", days: int = 0) -> tuple[dict, str]:
    """Days with one thing, and a roll whether it was enough. Whoever failed needs half of that for every further try. ``days``: as many as it takes, where that is known. Without a ``what`` nothing is kept of it."""
    one, data, has = scene.actor, scene.actor["data"], scene.actor["body"]
    halves = data.get("halves", {})
    days = days or halves.get(what) or max(2, mortal.roll("1d6")[0] + has["pb"] - max(mortal.mod(has["scores"][key]) for key in ("INT", "WIS")))
    scene.on_time(marks, f"{days} days")
    mortal.rest(one, True)
    roll = mortal.check(one, "Cultivation", dc, edge)
    data["halves"] = {key: left for key, left in halves.items() if key != what} | ({} if roll["passed"] or not what else {what: halves.get(what, (days + 1) // 2)})
    return roll, "a day" if days == 1 else f"{days} days"


def counts(one: dict) -> None:
    """One of the arts that practice can add at each level."""
    level, done = str(one["body"]["level"]), one["data"].get("practised", {})
    one["data"]["practised"] = {**done, level: done.get(level, 0) + 1}


def spare(one: dict) -> int:
    """How many arts practice can still add at this level."""
    return PRACTISED - one["data"].get("practised", {}).get(str(one["body"]["level"]), 0)


def practise(scene, marks: list[dict], chosen: str) -> tuple[dict, str]:
    """An art of a Way of their own, by themselves. What stands in their journal about it helps, and so does a book on that Way, if they know that it is whole (manuals.py)."""
    one, data, (name, _, which) = scene.actor, scene.actor["data"], chosen.partition("=")
    new, shown = next(each for each in open_to(one) if each["name"] == name), data.get("lesson")  # by the master of a school who has their signboard back
    helps = next((book["name"] for key, missing in one["body"].get("books", {}).items() for book in [one["body"].get("written", {}).get(key) or manuals.books()[key]] for move in book["techniques"] if move["id"] != missing
                  and any(new["key"] in (part, part.split("#")[0]) for part in (move["base"], *move.get("with", ())))), "")
    aid = f"what stands in their journal about it, from {one['body']['met'][new['key']]['from']}" if new["key"] in met(one) else helps or next((f"a book that lay open beside them all that time: {item['name']}" for item in scene.items(one["id"]) if (book := item["data"].get("treasure", {})).get("aspect") == new["aspect"] and book["teaches"] != "techniques" and book["state"] == "whole" and item["data"].get("known")), "")
    roll, counted = trains(scene, marks, new["key"], 10 + one["body"]["learned"][new["aspect"]], "advantage" if shown or aid else "", int(bool(shown)))
    if roll["passed"]:
        data.pop("lesson", None)
        scene.world.bodies.learn(one, f"{new['key']}={which}")
        counts(one)
        marks.append({"type": "got", "text": f"{one['name']} knows how: {name}"})
    mortal.staked(roll, f"{name}, after {counted} of practice")
    helped = f" What helped them most is what they were taught: {shown}." if shown else f" What helped them most is {aid}." if aid else ""
    return roll, f"({one['name']} practised {name} for {counted}, in the hours nobody else wanted, {CAME[roll['passed']]}. What it does: {does(new)}{helped} It is {clock_label(scene.world.now)}.)"


def used(one: dict, now: int) -> list[str]:
    """The powers that they have used up, and when they will be there again."""
    return [f"{name} (back after {'a week' if back == 'week' else f'a {back}'})" for left, back, name, _ in mortal.uses(one, now).values() if not left]


def view(one: dict, now: int) -> dict | None:
    has = one["body"]
    if not has["pools"]:
        return None
    return {"recovery": recovery(one), "pools": [{"name": pool, "left": has_left, "most": has["pools"][pool]} for pool, has_left in left(one).items()], "used": used(one, now), "method": {key: dao.method(one)[key] for key in ("name", "text", "holds", "rises", "does")}, "known": known(one), "versions": has["versions"], "open": open_to(one), "foundation": has["foundation"] and has["foundation"] | {"silent": scars.strain(one)},
            "insights": [{"name": name, "text": plain(text)} for name, text in has["insights"]],
            "lesson": one["data"].get("lesson"), "practice": spare(one)}
