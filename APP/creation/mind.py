"""The AI designs a whole character: who they are and how they fight, then the arts that do it, then the person.

It is one conversation: three questions, and from level 5 on one more for the techniques they made themselves (creation/moves.py). The first begins with everything there is to choose from, always in the same words, so
that a local model has read it before the player has finished typing. Reading is cheap for it and writing is dear: it gets the
printed text of every art it may choose, and answers with names and a few sentences, a line for each thing, in a shape that holds only
what is allowed (creation/shaped.py). What is legal the rules say; what the player keeps is offered as the only choice.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from itertools import combinations, product
import json
import random
import re
from queue import Queue
from threading import Thread
from time import monotonic
from typing import Any, Callable, Iterator

from combat.busy import busy
from combat.realm_bands import realm_of
from combat.table_advance import base_ability_index
from creatures.peoples import HALF_SPIRIT
from factory_authoring import names, path_access
from factory_authoring.starting_kits import background_kit, item_definition, kit_places
from factory_authoring.treasure_weapons import chassis_options
from path_keys import key_options
from proficiency_bonus import ability_cap
from story import models

from . import core, gun, moves, raising, shaped, sheet
from .dice import EXTRA, Dice
from .menus import JOBS, POWERS, jobs
from .rows import ABILITIES, numbers, path_level
from .walk import POINTS, RISE_LEVELS, Walk

SYSTEM = """You design characters for Tianxia, a tabletop game of cultivators in an ancient, cruel, half-imaginary China. Its rules are close to D&D. A player gives you an idea. You turn it into one particular person whom that player will want to play tonight, and who is good in a fight in the way the idea promises.

WHAT MAKES A GOOD ONE
- Take the player at their word. Every thing they named has to be there: the weapon, the age, the vice, the mood. Where the idea is thin, invent something bold and particular. Where it contradicts itself, make that contradiction the point of the person.
- One thing they do every turn, and it is worth watching. Everything else helps it.
- They are a person with work, habits and people before they are a fighter. No chosen ones, no murdered clans, no lone avengers, unless the player asks for it.
- Write plainly, about things one can see and touch. Nothing exists that an ancient empire could not make by hand or by qi. Say what is, never what is not.

HOW A FIGHT WORKS
- The board has squares of 5 feet, a walk is 30 feet. Each turn brings one Action and one Bonus Action, each round one Reaction, and only one art that needs Concentration can run at a time.
- Arts are paid from a pool that grows with the level and the main ability. Attacks and saves of the arts use the main ability, so it is always the highest score.
{paths}

{dao}

THE BACKGROUNDS: the life before, its wealth, three abilities of which one or two rise, its skills, the art it leaves them and that art's Aspect, and the weapon it brings
{backgrounds}

THE ORIGIN INSIGHTS: what they knew about life before anybody taught them to fight
{origins}"""
ASPECTS = "THE ASPECTS, each with the paths it belongs to and what one does with it in play\n"
FAMILIES = """This person is a keeper of Gun: insects and worms, each of them one small law of the world become a living thing. They live in the keeper's body and do one thing each. The keeper alone can do next to nothing: what they can do is what their Gun do, and that is lopsided. Who owns nothing that heals does not heal. All that is called an art elsewhere is a Gun here.

THE FAMILIES OF GUN, and what those of each do
"""

DIRECTION = """Answer with these lines:
DEED | the idea once more in other plain words, as something one sees them do in a fight, in at most 20 words: who does what, and what comes of it
{dao}
CONCEPT | who this is, in one sentence of at most 35 words that a player would repeat to a friend: everything the idea names is in it, and it becomes one particular person with a trade, an oddity and something they want. Without a name, and without words from the game
PEOPLE | Human. Another only where the idea itself says that this is no ordinary human: {peoples}
PATH | {path}
WHY PATH | what in this person made them walk that path and no other, in at most 15 plain words
ABILITIES | all six from highest to lowest: the main ability of the path, then CON and DEX, because they are HP and AC and nobody lives long without them, then what this person is good at
BACKGROUND | the life they come from, and the art it left them. The main ability has to be one of its three: {lives}
WEAPON | what is in their hands when a fight begins: the weapon the idea names, or else the one their deed is done with. One that path and background allow of: {weapons}
FIGHTS | how they fight, in two short sentences: how near, how the deed and what is in their hands make a normal turn; then what they do when it goes badly. As somebody watching would tell it, without words from the game
ORIGIN | the Origin Insight that says most about this person
WHY ORIGIN | what that life and that Insight left in them, in at most 15 words
The character is level {level} of 20.
{more}THE PLAYER'S IDEA: {idea}"""

ARTS = """Now the arts. At level {level} this person has without choosing:
{given}

THE ARTS THEY CAN LEARN. A level in front says when an art can be learned first, "after" says what has to be learned before it.
{arts}
{more}
Choose what makes this one person good at the way of fighting you gave them. First the arts that do the one thing the idea promises, by what their text says. Then a blow or a bolt that uses the main ability, something for the Bonus Action, something for the Reaction. Then what makes those better.
Whoever fights has six jobs to do, and < > behind the name of an art says which of them it does: {jobs}. {lacks}Take more than one for the jobs that their way of fighting lives by: who hunts or kills by stealth moves and finds, who stands before others guards, who leads servants or heals helps, who fights hordes hurts many. At most two that need Concentration. Arts marked with the same "takes turns" work one at a time: two of one mark are plenty. Pass over arts that answer something they never do, and arts for crafting or travel unless the idea is about that.
Answer with these lines:
PLAN | what they do in the first round and in a normal round after it, in two short sentences that name the arts for the Action, the Bonus Action and the Reaction
{lines}"""

SHELF = """Now the Gun. A keeper of level {level} wakes Gun up to rank {rank}. Without any Gun this person has:
{given}

THE GUN THEY CAN OWN, by family, with the rank each is first seen at.
{gun}
{more}
Choose what makes this one person good at the way of fighting you gave them. First the Gun that do what the idea promises, by what their text says: each thing the idea names has a Gun here. Then a blow or a bolt of a high rank, something for the Bonus Action, something for the Reaction. Then what makes those better.
Whoever fights has six jobs to do, and < > behind the name of a Gun says which of them it does: {jobs}. One Gun for each job that the idea does not rule out, more for the jobs that their way of fighting lives by. At most two that need Concentration. Pass over Gun that answer something they never do.
Answer with these lines:
EACH | go through the idea from its first word to its last: every body, creature, weapon and trick in it, each followed by = and the two or three Gun from above that do it, with ; between them. All of these Gun come again further down, each of them in one line only and once
PLAN | what they do in the first round and in a normal round after it, in two short sentences that name the Gun for the Action, the Bonus Action and the Reaction
{lines}"""

JOINED = """Now what several of their Gun do at once. One Gun leads, and its call is made. Up to {limit} others join, and each adds its part and more dice. Each of these moves works once in a scene, so it is what people tell of afterwards.{before}

WHO CAN LEAD
{leads}

WHO CAN JOIN
{joins}

Make {count}. First what the idea names and nothing above does yet, then another job in a fight for each. The Gun of one move serve one picture: what one sees is one thing, not several beside each other.
Answer with these lines:
{lines}"""
JOIN = """LEAD {n} | the Gun that leads move {n}
WITH {n} | who joins it, with ; between them
SEEN {n} | in one sentence of at most 18 words, what one sees when all of them act at once. Stop before it lands
NAME {n} | two to five plain words for what is seen, as those would say it who saw it and lived. No name of a Gun, no two built alike"""

PERSON = """Now the person, in plain words and in particulars, without words from the game. Nothing you have said before is said again.
Answer with these lines:
{lines}"""
# One sentence for the player, up to three of them, and a title. Only signs that every page can show, so that the model stays in English.
WORDS = r'''said ::= [A-Z] [ "-)+-\-/->@-{}~]{25,330} [.!?]
told ::= said (" " said)? (" " said)?
title ::= [A-Z] [a-zA-Z'\-]{0,16} " " [a-zA-Z' \-]{2,28}
'''
WEIGHT = (9, 4, 3.5, 1.5, 1, 1)  # what a point of modifier is worth, by the place of the ability in the order


def value(scores: dict[str, int], order: list[str]) -> float:
    return sum(weight * ((scores[key] - 10) // 2) + scores[key] / 100 for weight, key in zip(WEIGHT, order))


def raises(keys) -> list[dict[str, int]]:
    """+2 to one ability or +1 to two of them."""
    return [{key: 2} for key in keys] + [{one: 1, two: 1} for one, two in combinations(keys, 2)]


def spend(order: list[str], background: list[str], rises: list[int], insights: int = 0) -> tuple[dict[str, int], dict[str, int], list[dict[str, int]]]:
    """The 27 points, the background's increase and the increases at later levels that serve this order of abilities best,
    where ``insights`` more points come to the main ability."""
    best = None
    for bought in product(POINTS, repeat=6):
        if list(bought) != sorted(bought, reverse=True) or sum(map(POINTS.get, bought)) != 27:
            continue
        base = dict(zip(order, bought))
        for first in raises(background):
            scores, later = {key: base[key] + first.get(key, 0) + insights * (key == order[0]) for key in base}, []
            for cl in rises:
                able = [up for up in raises(order) if all(scores[key] + more <= ability_cap(cl) for key, more in up.items())]
                later.append(max(able, key=lambda up: value({key: scores[key] + up.get(key, 0) for key in scores}, order)))
                scores = {key: scores[key] + later[-1].get(key, 0) for key in scores}
            if best is None or value(scores, order) > best[0]:
                best = value(scores, order), base, first, later
    return best[1:]


def called(names: dict[str, str]) -> dict[str, str]:
    """Record ids by what the arts are called: by the first name of one that is printed as several, where that is its own."""
    first = {key: re.split(r"\s*(?:[,*(&/]|\bSutra of\b)", name)[0].strip() or name for key, name in names.items()}
    often = Counter(first.values())
    return {first[key] if often[first[key]] == 1 else re.sub(r"[*|]", "", name): key for key, name in names.items()}


def short(name: str) -> str:
    return re.sub(r"^Way of (?:the )?", "", name)


def english(name: str) -> str:
    """A weapon by the word a player would use, its own name behind it: Straight Sword (Jian)."""
    own, _, word = name.partition(" (")
    return f"{word.rstrip(')')} ({own})" if word else name


def arms(path_id: str, background_id: str, level: int) -> dict[str, dict[str, list[str]]]:
    """What can be in hand when a fight begins, by name, with the choices of gear that put it there."""
    def ways(places: list[tuple[str, int | None]]) -> list[dict[str, list[str]]]:
        return [{"kit": ["option_a"], **({} if number is None else {f"kit:{place}": [str(number)]})} for place, number in places]

    if level > 1:
        weapons = [(row, [{"treasure_weapon": [row["item_id"]]}]) for row in chassis_options()]
    else:
        weapons = [(item_definition(key), [{**way, "wielded": [key]} for way in ways(places)]) for key, places in kit_places(background_id, path_id).items()]
    found = {english(row["name"]): min(places, key=len) for row, places in weapons}
    for shield in (way for places in kit_places(background_id, path_id, category="shield").values() for way in ways(places)):
        for row, places in weapons:
            both = [{**shield, **place} for place in places if all(place.get(slot, picks) == picks for slot, picks in shield.items())]
            if both and "Two-Handed" not in (row["properties"] or ""):
                found[f"{english(row['name'])} and a Shield"] = min(both, key=len)
    return {**found, "bare hands": {"wielded": ["unarmed"], **({"treasure_weapon": []} if level > 1 else {})}}


def plain(text: str) -> str:
    """Printed text in as few words as it can be read in."""
    text = re.sub(r"\*\*Ability Increase \(Level Selection\):.*|^#+ .*$|[*`]|\((?:Cultivation Level|if already)[^)]*\)|Requires: .*|Access Category: .*", "", text, flags=re.M)
    return re.sub(r"\s*\n\s*(?:- )?", " / ", text.strip()).strip(" /")


def one_of(options) -> str:
    return "(" + " | ".join(json.dumps(one, ensure_ascii=False) for one in options) + ")"


@lru_cache(maxsize=1)
def lists(rules: Any) -> dict[str, Any]:
    """Everything the first question chooses from, by the names the model reads."""
    menus = rules.menus
    paths = [{**path, "keys": key_options(path["id"])} for path in menus.paths]
    aspects = "\n".join(f"{short(one['name'])} [{', '.join(name.split()[0] for name in one['group'].split(', '))}]: {one['line']}" for one in menus.aspects)
    lives, backgrounds = {}, []
    for one in menus.backgrounds:
        printed = rules.records[one["id"]]["summary"].replace("*", "")
        abilities, skills = (re.search(word + r": ([^|\n]+)", printed)[1].strip() for word in ("Abilities", "Skills"))
        arts: dict[str, list[str]] = {}
        routes = menus.routes(one["id"])
        art_of = {key: art for art, key in called({route["canonical_talent_id"]: menus.names[route["canonical_talent_id"]] for route in routes}).items()}
        for route in routes:
            art = art_of[route["canonical_talent_id"]]
            arts.setdefault(short(route["background_aspect_name"]), []).append(art)
            lives[f"{one['name']} | {art}"] = {"abilities": abilities.split(", "), "background": [one["id"]],
                                               "background_aspect": [route["background_aspect_choice_id"]], "background_talent": [route["background_talent_choice_id"]]}
        entries = background_kit(one["id"])["entries"]
        brings = {entries[int(place.rpartition(":")[2])]["printed"] for ways in kit_places(one["id"], menus.paths[0]["id"]).values() for place, _ in ways if place.startswith("background")}
        backgrounds.append(f"{one['name']} ({one['line'].split('.')[0].lower()}): {abilities}; {skills}; " + ", ".join(f"{' or '.join(names)} of {aspect}" for aspect, names in arts.items())
                           + (f"; {', '.join(sorted(brings))}" if brings else ""))
    kin = [(one["name"], {"people": [one["id"]]}, one["line"]) for one in menus.peoples if one["id"] != HALF_SPIRIT]
    kin += [(f"{HALF_SPIRIT}: {one['name']}", {"people": [HALF_SPIRIT], "likeness": [one["id"]]}, one["line"]) for one in menus.likenesses]
    systems = {name: SYSTEM.format(paths="\n".join(f"- {p['name']}: main ability {' or '.join(p['keys'])}. {p['line']}" for p in walked), dao=dao, backgrounds="\n".join(backgrounds),
                                   origins="\n".join(f"{one['name']}: {one['line']}" for one in menus.origins))
               for name, walked, dao in (("system", paths, ASPECTS + aspects), ("keeper", [p for p in paths if p["id"] == gun.PATH], FAMILIES + "\n".join(f"{one['name']}: {one['line']}" for one in gun.families())))}
    return {
        "paths": paths, "aspects": {short(one["name"]): one["id"] for one in menus.aspects}, "lives": lives, "origins": {one["name"]: one["id"] for one in menus.origins},
        "peoples": {name: choices for name, choices, _ in kin}, "kin": "; ".join(f"{name} ({line.split('.')[0].lower()})" for name, _, line in kin[1:]),
        "families": [one["name"] for one in gun.families()], **systems,
    }


class Wishes(Dice):
    """Takes what the model wrote down, in its order, wherever a choice is open and the rules allow it. The rest is rolled."""

    def __init__(self, wishes: list[str]) -> None:
        super().__init__(random.random())
        self.wishes = list(dict.fromkeys(wishes))

    def pick(self, walk: Walk, name: str, options: list[dict], needs: int, optional: bool) -> list[str]:
        legal = {one["id"] for one in options}
        picked = [one for one in self.wishes if one in legal][:needs]
        self.wishes = [one for one in self.wishes if one not in picked]
        return picked + super().pick(walk, name, [one for one in options if one["id"] not in picked], needs - len(picked), optional)

    def train(self, walk: Walk, cl: int) -> str | None:
        known = [walk.menus.talents[key]["option"] for key in walk.near() if walk.why_talent(key) is None]
        wish = next((one for one in self.wishes if (walk.why_talent if one in walk.menus.talents else walk.why_aspect)(one) is None), None)
        if len(known) < 2 and wish not in walk.menus.names.keys() - walk.menus.talents.keys():
            # The last art they could learn stays for the talent of the level, which comes after these.
            fresh = [one for one in walk.menus.aspects if walk.why_aspect(one["id"]) is None]
            return self.one(fresh, lambda one: self._aspect(walk, "", one))["id"]
        if wish is None:
            return self.one(known, lambda one: self._talent(walk, "", one))["id"]
        self.wishes.remove(wish)
        return wish


def told(rules: Any, record_id: str, limit: int = 420) -> str:
    """The printed text of one thing, as short as the model can use it."""
    text = plain(rules.menus.text(record_id)["text"])
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


class Character:
    """One character in the making: the draft, what has been said about it, and who hears of each choice."""
    system = "system"
    walks = "one the Aspect belongs to, or another where the idea needs it"

    def __init__(self, rules: Any, draft: dict, tell: Callable[[dict], Any], row: dict, chapters: list[str] | None, wish: str):
        self.rules, self.tell, self.row, self.wish, self.before = rules, tell, row, wish, draft
        self.talk: list[str] = []
        self.second: list[str] = []  # an Aspect learned later, the first of the wishes for the arts
        self.later: list[str] = []  # those for when the arts of the first two run out
        self.draft = core.reopened(rules, draft, chapters)
        self.fixed = frozenset(self.draft["choices"])

    def put(self, chapter: str, choices: dict[str, list[str]]) -> None:
        choices = {name: picks for name, picks in choices.items() if name not in self.fixed}
        self.draft["choices"].update(choices)
        self.tell({"chapter": chapter, "say": "", "choices": choices, "story": {}})

    def why(self, chapter: str) -> Callable[[str], None]:
        return lambda said: self.tell({"chapter": chapter, "say": said, "choices": {}, "story": {}})

    def write(self, chapter: str, part: str, text: str, done: bool = True) -> None:
        person = part in ("name", "title")
        if done:
            (self.draft if person else self.draft["story"])[part] = text
        self.tell({"chapter": chapter, "say": "", "choices": {}, "story": {} if person else {part: text}, **({part: text} if person else {})})

    def open(self) -> dict[str, dict]:
        """The places of the draft that still wait for a choice."""
        self.walk = Walk(self.rules, self.rules.menus, self.draft)
        return {slot["slot"]: {**slot, "chapter": chapter} for chapter, slots in self.walk.chapters.items() for slot in slots if "designs" not in slot and len(slot["picked"]) < slot["needs"]}

    def grant(self, wishes: list[str], chapters: list[str] | None = None) -> None:
        """Put the wishes where the rules allow them, and let the dice take what is still open in these chapters."""
        walk = Walk(self.rules, self.rules.menus, self.draft, Wishes(wishes), chapters)
        self.put(chapters[0] if chapters else "body", {name: picks for name, picks in walk.choices.items() if self.draft["choices"].get(name) != picks})

    def ask(self, question: str, shape: str, take: dict[str, Callable[[str], None]], texts: dict[str, tuple[str, str]], limit: int, **habits: Any) -> None:
        """Ask, and act on each line of the answer as soon as it is written. ``texts`` are the lines the player reads as they grow."""
        done, last = 0, 0.0

        def heard(answer: str) -> None:
            nonlocal done, last
            lines = answer.split("\n")
            for line in lines[done:-1]:
                tag, _, said = line.partition(" | ")
                self.write(*texts[tag], said) if tag in texts else take[tag](said)
                done += 1
            tag, _, said = lines[-1].partition(" | ")
            if said and tag in texts and monotonic() - last > 0.25:
                last = monotonic()
                self.write(*texts[tag], said, False)

        answer = shaped.ask(self.row, lists(self.rules)[self.system], [*self.talk, question], heard, limit=limit, shape=f"root ::= {shape}\n{WORDS}", **habits)
        heard(answer + "\n")
        self.talk += [question, answer]

    def dao(self, ways: dict[str, str]) -> tuple[str, str, dict[str, Callable[[str], None]]]:
        """The Aspects, each way followed by the life and the paths it leaves open: the shape of these lines, what they ask for, and who hears the answer."""
        known, picks, groups = lists(self.rules)["aspects"], self.draft["choices"], {}
        for name, aspect in known.items():
            paths = tuple(rule for key, rule in ways.items() if path_access.can_learn(aspect, [key], taught=True))
            if paths and picks.get("aspect", [aspect]) == [aspect]:
                groups.setdefault(paths, []).append(name)
        others = 0 if "training:1" in picks else 1 + self.draft["level"] // 8
        later = f' "\\nSECOND | " {' "; " '.join([one_of(known)] * others)}' if others else ""

        def second(name: str) -> None:
            learned = dict.fromkeys(known[one] for one in name.split("; "))
            self.second, self.later = (rest := [one for one in learned if [one] != picks["aspect"]])[:1], rest[1:]

        asks = "ASPECT | the Aspect whose line lets one do that very thing. What they do counts, not where or in what mood: who calls wolves out of the snow needs an Aspect of beasts, not of ice"
        if others:
            asks += f"\nSECOND | {'an Aspect' if others == 1 else f'{others} different Aspects'} they learned later, with ; between them: what else the idea names, or what helps the first do its work"
        return (" | ".join(f'"ASPECT | " {one_of(names)}{later} life ({" | ".join(paths)})' for paths, names in groups.items()), asks,
                {"ASPECT": lambda name: self.put("dao", {"aspect": [known[name]]}), "SECOND": second})

    def direct(self) -> None:
        """Who they are, how they fight, and the choices that everything else hangs on."""
        known, picks, story = lists(self.rules), self.draft["choices"], self.draft["story"]
        same = lambda slot, one: picks.get(slot, [one]) == [one]
        main = next((picks[name][0] for name in picks if name.startswith("key:")), "")
        order = sorted(ABILITIES, key=lambda one: (one != main, -numbers(picks["scores"])[one])) if "scores" in picks else None
        if order and {"concept", "fights"} <= story.keys() and {"path", "aspect", "background", "background_talent", "origin"} <= picks.keys():
            self.order = order
            self.talk = ["Go on with this character.\n" + self.so_far(self.draft), "PLAN | " + story["fights"]]
            return
        lives = {name: life for name, life in known["lives"].items() if all(same(slot, life[slot][0]) for slot in ("background", "background_talent"))}
        text = lambda part, shape: json.dumps(" ".join(story[part].split())) if part in story else shape
        peoples = [name for name, one in known["peoples"].items() if all(same(slot, picked[0]) for slot, picked in one.items())]
        ways, rules, weapons, raising = {}, [], {}, {}
        for number, path in enumerate(path for path in known["paths"] if same("path", path["id"])):
            mains = []
            for main in path["keys"]:
                if same(f"key:{path['id']}", main):
                    # The lives that raise the main ability, by the weapons they could begin with.
                    raised = {name: life for name, life in lives.items() if main in life["abilities"]} or lives
                    raising[main] = dict.fromkeys(name.partition(" | ")[0] for name in raised)
                    armed: dict[tuple, list[str]] = {}
                    for name, life in raised.items():
                        carried = arms(path["id"], life["background"][0], self.draft["level"])
                        fits = [weapon for weapon, choices in carried.items() if all(same(slot, picked) for slot, chosen in choices.items() for picked in chosen)]
                        armed.setdefault(tuple(fits or carried), []).append(name)
                        weapons.update(carried)
                    rules.append(f"life{number}{main} ::= " + " | ".join(f'{one_of(whose)} "\\nWEAPON | " {one_of(held)}' for held, whose in armed.items()))
                    mains.append(f'({json.dumps(", ".join(order)) if order else json.dumps(main) + ' ", " ability' * 5} "\\nBACKGROUND | " life{number}{main})')
            ways[path["id"]] = f"path{number}"
            rules.append(f'path{number} ::= "{path["name"]}\\nWHY PATH | " said "\\nABILITIES | " ({" | ".join(mains)})')
        origins = [name for name, one in known["origins"].items() if same("origin", one)]
        routes, dao, hears = self.dao(ways)
        rules.append(f'life ::= "\\nCONCEPT | " {text("concept", "said")} "\\nPEOPLE | " {one_of(peoples)} "\\nPATH | "')
        shape = (f'"DEED | " said "\\n" ({routes}) '
                 f'"\\nFIGHTS | " {text("fights", "told")} "\\nORIGIN | " {one_of(origins)} "\\nWHY ORIGIN | " said\nability ::= {one_of(ABILITIES)}\n' + "\n".join(rules))
        here: dict[str, Any] = {}

        def path(name: str) -> None:
            here["path"] = next(one for one in known["paths"] if one["name"] == name)
            self.put("path", {"path": [here["path"]["id"]]})

        def abilities(said: str) -> None:
            self.order = list(dict.fromkeys([*said.split(", "), *ABILITIES]))
            self.put("path", {f"key:{here['path']['id']}": [self.order[0]]})

        def life(name: str) -> None:
            here["life"] = {slot: picks for slot, picks in known["lives"][name].items() if slot != "abilities"}
            self.put("origin", here["life"])
            self.score()

        self.ask(DIRECTION.format(idea=self.draft["idea"] or "none. Surprise them", more=self.more(), level=self.draft["level"], peoples=known["kin"], weapons=", ".join(weapons), lives="; ".join(f"{main} for {', '.join(names)}" for main, names in raising.items()),
                                  dao=dao, path=self.walks),
                 shape, {"DEED": self.why("dao"), **hears, "PEOPLE": lambda name: self.put("origin", known["peoples"][name]),
                         "PATH": path, "WHY PATH": self.why("path"), "ABILITIES": abilities, "BACKGROUND": life,
                         "WEAPON": lambda name: self.put("gear", arms(here["path"]["id"], here["life"]["background"][0], self.draft["level"])[name]),
                         "ORIGIN": lambda name: self.put("origin", {"origin": [known["origins"][name]]}), "WHY ORIGIN": self.why("origin")},
                 {"CONCEPT": ("idea", "concept"), "FIGHTS": ("idea", "fights")}, 500)

    def score(self) -> None:
        """The numbers that serve the order of abilities, once it is known which levels raise them."""
        picks = self.draft["choices"]
        if "scores" in self.fixed:
            return
        rises = {f"rise:{cl}": cl for cl in RISE_LEVELS if cl <= self.draft["level"] and f"rise:{cl}" not in self.fixed and ":" in picks.get(f"rise:{cl}", [":"])[0]}
        more = sum(picks[name] == [f"{self.order[0]}:1"] for name in picks if name.startswith("rise_ability:"))
        bought, first, later = spend(self.order, self.rules.menus.background_abilities(picks["background"][0]), list(rises.values()), more)
        listed = lambda gains: [f"{key}:{number}" for key, number in gains.items()]
        self.put("body", {"scores": listed(bought), "background_ability": listed(first), **{name: listed(gains) for name, gains in zip(rises, later)}})

    def given(self) -> str:
        """What the path and the Aspect bring along by themselves."""
        picks, menus = self.draft["choices"], self.rules.menus
        keys = [key for cl in range(1, self.draft["level"] + 1) for row in path_level(self.rules, picks, cl) for key in row["automatic_feature_record_ids"]
                if not re.search("subpath|ability_score", key)]
        lines = {menus.text(key)["name"]: told(self.rules, key, 300) for key in keys}
        base = {}
        for aspect in dict.fromkeys(self.aspects()):
            for key in (key for key in base_ability_index().get(aspect, []) if "#" not in key and key in self.walk.have["talents"]):
                shown = menus.text(key)
                base.setdefault(shown["text"], f"{shown['name']} ({short(menus.names[aspect])}): {told(self.rules, key, 700)}")
        return "\n".join([*(f"- {name}: {text}" for name, text in lines.items()), *(f"- {text}" for text in base.values())])

    def aspects(self) -> list[str]:
        picks, talents = self.draft["choices"], self.rules.menus.talents
        trained = [one for name, chosen in picks.items() if name.startswith("training:") for one in chosen if one not in talents]
        home = next(route["canonical_aspect_id"] for route in self.rules.menus.routes(picks["background"][0]) if route["background_talent_choice_id"] == picks["background_talent"][0])
        return [*picks["aspect"], home, *self.second, *trained]

    def reach(self) -> tuple[list[str], dict[str, str]]:
        """The arts this character can have learned by now, and what has to come before some of them."""
        walk, waits, got = self.walk, {}, []
        for aspect in self.second:
            walk.learn_aspect(aspect)
        while True:
            found = {key: walk.why_talent(key) for key in walk.near() if key not in walk.have["talents"]}
            waits.update({key: why for key, why in found.items() if why and key not in waits})
            ready = [key for key, why in found.items() if why is None]
            if not ready:
                return got, waits
            got += ready
            walk.have["talents"].update(ready)

    def schools(self, path_id: str, legal: list[dict]) -> list[dict]:
        """A dozen schools: those that go with the Aspects first, then others by lot. All of them would take four seconds to read."""
        mine = {short(self.rules.menus.names[one]) for one in self.aspects()}
        goes_with = {row["canonical_id"]: len(mine & {short(name) for name in [*row["identity"].get("aspect_synergies", ()), *row["identity"].get("aspect_lean", ())]})
                     for row in self.rules.authority.subpath_catalog(path_id)["records"]}
        return sorted(legal, key=lambda one: (-goes_with[one["id"]], random.random()))[:12]

    def branches(self) -> tuple[dict[str, dict], list[str], list[str], list[str], dict[str, Callable[[str], None]], Callable[[], None]]:
        """What hangs on the path: the school, the method, the foundation and the gains of later levels. Gives the open places, the printed texts,
        the lines asked for, their shapes, who hears each, and what puts the gains into the draft in the end."""
        menus = self.rules.menus
        waiting = self.open()
        # Open the Wheels before asking which Foundation can sit on one of them.
        openings = [name for name, slot in waiting.items() if slot.get("told") == "open_wheels"]
        if openings:
            wheels = random.sample(waiting[openings[0]]["options"], len(openings))
            self.put("path", {name: [wheel["id"]] for name, wheel in zip(openings, wheels)})
            waiting = self.open()
        more, lines, shape, take = [], [], ['"PLAN | " told'], {"PLAN": self.why("arts")}

        def one_choice(tag: str, slot: dict, title: str, hint: str) -> None:
            offered = [one for one in slot["options"] if one.get("legal", True)]
            if tag == "SCHOOL":
                offered = self.schools(slot["slot"].partition(":")[2], offered)
            options = {one["name"]: one["id"] for one in offered}
            more.append(f"\n{title}\n" + "\n".join(f"- {one['name']}: {one['line']}" + (f" {told(self.rules, one['id'], 200)}" if tag == "SCHOOL" else "") for one in offered))
            lines.append(f"{tag} | {hint}")
            shape.append(f'"{tag} | " {one_of(options)}')
            take[tag] = lambda name: self.put(slot["chapter"], {slot["slot"]: [options[name]]})

        for name, slot in waiting.items():
            if name.startswith("subpath:"):
                one_choice("SCHOOL", slot, "THE SCHOOLS OF THIS PATH", "the school whose way of fighting is theirs")
            elif name == "method":
                one_choice("METHOD", slot, "THE METHODS OF GATHERING POWER", "the method that feeds this way of fighting")
            elif name == "foundation":
                one_choice("FOUNDATION", slot, "THE FOUNDATIONS", "what they built their power on at level 5")
        insights = {(one := {**menus.insights[key]["option"], **state})["name"]: one for key, state in self.walk.lists().get("insights", {}).items() if "cl" in state and self.order[0] in (menus.insight_rise(key) or {}).get("allowed_abilities", ())}
        gains: list[str] = []
        rises = [cl for cl in RISE_LEVELS if f"rise:{cl}" in waiting]
        if rises:
            more.append("\nWHAT A HIGHER LEVEL CAN BRING INSTEAD OF BETTER SCORES\n" + "\n".join(f"- {name}:{' [level ' + str(one['cl']) + ']' if one['cl'] > 4 else ''} {told(self.rules, one['id'], 260)}" for name, one in insights.items()))
            lines.append(f"GAINS | for the levels {', '.join(map(str, rises))}: better scores, or the name of one of these. Better scores come first unless one of these makes their every turn better")
            shape.append('"GAINS | " ' + ' "; " '.join(one_of(["better scores", *(title for title, one in insights.items() if one["cl"] <= cl)]) for cl in rises))
            take["GAINS"] = lambda said: gains.extend(said.split("; "))

        def risen() -> None:
            used: set[str] = set()
            for cl, said in zip(rises, gains):
                if said in insights and said not in used:
                    used.add(said)
                    self.put("arts", {f"rise:{cl}": [insights[said]["id"]], f"rise_ability:{cl}": [f"{self.order[0]}:1"]})
            self.score()

        return waiting, more, lines, shape, take, risen

    def arts(self) -> None:
        """The arts, the school and the later gains, chosen together with their printed texts in view."""
        menus, level = self.rules.menus, self.draft["level"]
        waiting, more, lines, shape, take, risen = self.branches()
        free = sum(name.startswith(("aspect_talent", "talent:", "bonus:")) for name in waiting) + sum(min(EXTRA[self.draft["power"]][1], slot["needs"]) - len(slot["picked"]) for name, slot in waiting.items() if name.startswith("training:"))
        reach, waits = self.reach()
        lacks = Dice.lacks(self.walk)
        by_name = called({key: menus.names[key] for key in reach})
        printed: dict[str, list[str]] = {}
        for name, key in sorted(by_name.items(), key=lambda item: menus.talents[item[1]]["minimum"]):
            kind = menus.talents[key]["kind"]
            printed.setdefault(menus.talents[key]["aspect"], []).append(f"- {name}:{' [' + waits[key].rstrip('.') + ']' if key in waits else ''}{f' [{kind}, takes turns]' if kind else ''}{f' <{", ".join(done)}>' if (done := jobs(key)) else ''} {told(self.rules, key)}")
        learned: list[str] = []
        count = min(free + 2, len(by_name), 42) if free else 0
        if count:
            lines.append(f"ARTS | the names of {count} different arts from this list, none that they have without choosing, with ; between them, in the order they are learned. The last two are spares")
            shape.append('"ARTS | " ' + ' "; " '.join(["art"] * count))
            take["ARTS"] = lambda said: learned.extend(said.split("; "))
        if len(shape) == 1:
            return
        self.ask(ARTS.format(level=level, given=self.given(), jobs="; ".join(f"{job}: {does}" for job, does in JOBS.items()),
                             lacks=f"Nothing they have yet does these: {', '.join(lacks)}. Take one art for each of them as soon as the list has one. " if lacks else "", more="\n".join(more), lines="\n".join(lines),
                             arts="\n".join(f"{short(menus.names[aspect])}\n" + "\n".join(rows) for aspect, rows in printed.items())),
                 ' "\\n" '.join(shape) + (f"\nart ::= {one_of(by_name)}" if count else ""), take, {}, 900,
                 presence_penalty=1.5, repeat_last_n=400)  # looks back over this answer only, so that no art is named again and again
        risen()
        chosen = list(dict.fromkeys(by_name[name] for name in learned))
        # What nobody does yet and the answer left out: one art in four is kept for it.
        for job in [job for job in lacks if not any(job in jobs(key) for key in chosen[:free])][:free // 4]:
            if able := [key for key in reach if job in jobs(key) and key not in waits]:
                chosen.insert(max(0, free - 2), able[0])
        kinds = [menus.talents[key]["kind"] for key in chosen]
        spare = [key for at, key in enumerate(chosen) if kinds[at] and kinds[:at].count(kinds[at]) >= 2]
        self.grant([*self.second, *(key for key in chosen if key not in spare), *self.later, *spare], ["arts"])

    def own(self) -> None:
        """The techniques they worked out alone, and the arts of an Immortal."""
        if self.draft["level"] >= 5:
            moves.make(self)
        if self.draft["level"] >= 15:
            self.immortal()

    def immortal(self) -> None:
        """What the Dao makes of the arts they have by now."""
        shop = core.workshop(self.rules, self.draft)
        kept = [design for design in sheet.made(self.draft, "immortal") if not shop.why_not(design)][:shop.places]

        def show(made: list[dict]) -> None:
            self.draft["designs"] = {**(self.draft.get("designs") or {}), "immortal": made}
            self.tell({"chapter": "arts", "say": "", "choices": {}, "story": {}, "designs": {"immortal": made}})

        if asked := raising.asked(shop, kept, (self.draft.get("designs") or {}).get("motif", ""), sheet.made(self.draft, "forged"), show):
            question, shape, take, limit = asked
            self.ask(question, shape, take, {}, limit)

    def person(self) -> None:
        """What they carry, what they learned, and who they are to those who meet them."""
        draft, picks = self.draft, self.draft["choices"]
        if "kit" not in picks:
            self.put("gear", {"kit": ["option_a"]})
        waiting, lines, shape, take, texts = self.open(), [], [], {}, {}
        gear = [slot for name, slot in waiting.items() if name.startswith("kit:")]
        if gear:
            lines.append("GEAR | what they carry, one for each choice in this order with ; between them, fitting what they do every turn: " + "; ".join(f"{slot['label']}: {', '.join(one['name'] for one in slot['options'])}" for slot in gear))
            shape.append('"GEAR | " ' + ' "; " '.join(one_of(one["name"] for one in slot["options"]) for slot in gear))
            take["GEAR"] = lambda said: self.put("gear", {slot["slot"]: [next(one["id"] for one in slot["options"] if one["name"] == name)] for slot, name in zip(gear, said.split("; "))})
        trained = [slot for name, slot in waiting.items() if name.startswith(("skills:", "origin_skill"))]
        skills = {one["name"]: one["id"] for slot in trained for one in slot["options"] if one.get("legal", True)}
        wanted = sum(slot["needs"] - len(slot["picked"]) for slot in trained)
        learned: list[str] = []
        if wanted:
            lines.append(f"SKILLS | {wanted + 2} different skills this life needs, with ; between them, the most important first: {', '.join(skills)}")
            shape.append('"SKILLS | " ' + ' "; " '.join([one_of(skills)] * (wanted + 2)))
            take["SKILLS"] = lambda said: learned.extend(said.split("; "))
        named = re.search(r"\b(?:named|called|name is)\s+((?:[A-Z][\w'-]+ ?){1,3})", draft["idea"])
        offered = [named[1].strip()] if named else [row["name"] for row in names.suggestions(random.random(), 8, dao="Gun" if path_access.gun_only(picks["path"]) else self.rules.menus.names[picks["aspect"][0]])]
        for tag, part, hint, form in (
            ("NAME", "name", f"the one that fits: {', '.join(offered)}", one_of(offered)),
            ("TITLE", "title", "what people call them behind their back, two to four words", "title"),
            ("LOOKS", "looks", "two sentences of at most 25 words each: what one sees first, then something one sees only from close by", 'told'),
            ("MANNER", "manner", "two sentences of at most 25 words each: how they talk to strangers, and a thing they always do", 'told'),
            ("PAST", "past", "three sentences of at most 25 words each: where they come from, the one day that changed their life, and who or what they are after now", 'told'),
        ):
            if not (draft if part in ("name", "title") else draft["story"]).get(part):
                lines.append(f"{tag} | {hint}")
                shape.append(f'"{tag} | " {form}')
                texts[tag] = ("person", part)
        if shape:
            self.ask(PERSON.format(lines="\n".join(lines)), ' "\\n" '.join(shape), take, texts, 700)
        self.grant([skills[name] for name in learned])

    def so_far(self, draft: dict) -> str:
        story, names_of = draft["story"], self.rules.menus.names
        own = [design["name"] for design in (draft.get("designs") or {}).get("forged", [])]
        return "THE CHARACTER SO FAR: " + "\n".join(filter(None, [draft["idea"], story.get("concept"), story.get("fights"), ", ".join(names_of[one] for picks in draft["choices"].values() for one in picks if one in names_of), ", ".join(own)]))

    def more(self) -> str:
        """What the player says about the character so far, or a few things to begin from where the idea leaves everything open."""
        if self.wish:
            return self.so_far(self.before) + f"\nWHAT THE PLAYER SAYS TO THAT: {self.wish}\nChange what this asks for and leave the rest as it is.\n"
        roll, temper = random.choice, " and ".join(random.sample(TEMPERS, 2))
        lives = ", ".join(random.sample([one["name"] for one in self.rules.menus.backgrounds], 3))
        if self.draft["idea"]:
            return f"Dice for what the idea leaves open, to be shown and never said: {temper}; a life like {lives}. What the idea names stays as it is: a smith stays a smith.\n"
        return f"Begin from {roll(('a woman', 'a man'))} of {random.randint(16, 75)}, {temper}, on the path of {roll([path['name'] for path in lists(self.rules)['paths']])}, with a life like {lives}.\n"


class Keeper(Character):
    """A keeper of Gun: families in the place of Aspects, Gun in the place of arts."""
    system = "keeper"
    walks = "Gun"

    def dao(self, ways: dict[str, str]) -> tuple[str, str, dict[str, Callable[[str], None]]]:
        count = 3 + (self.draft["level"] >= 9) + (self.draft["level"] >= 17)
        return (f'"FAMILIES | " {' "; " '.join([one_of(lists(self.rules)["families"])] * count)} life {ways[gun.PATH]}',
                f"FAMILIES | the {count} families of Gun whose lines do what the idea names, with ; between them, the most important first. What they do counts, not in what mood: who calls wolves out of the snow needs Gun that command beasts, not Gun of ice. Each thing the idea names has its family here",
                {"FAMILIES": lambda said: setattr(self, "families", list(dict.fromkeys(said.split("; "))))})

    def aspects(self) -> list[str]:
        return []

    def clan(self) -> None:
        """The clan breeds their own families, as far as any clan does."""
        if slot := self.open().get("clan_families"):
            bred = [one["id"] for one in slot["options"]]
            own = [family for family in self.families if family in bred][:slot["needs"]]
            self.put("dao", {"clan_families": own + random.sample([one for one in bred if one not in own], slot["needs"] - len(own))})

    def shelf(self, rank: int) -> list[dict]:
        """The Gun of their families and of the clan's, and for each job nobody there does a few of other families."""
        rows = [row for row in gun.kinds() + gun.immortals() if row["rank"] <= rank]
        families = {*self.families, *self.draft["choices"]["clan_families"]}
        near = [row for row in rows if row["group"] in families]
        done = {job for row in near for job in row["jobs"]}
        for job in JOBS.keys() - done:
            able = [row for row in rows if job in row["jobs"]]
            near += random.sample(able, min(5, len(able)))
        return near

    def arts(self) -> None:
        """All their Gun, each asked for with the others of its rank, the school and the later gains, with the printed texts in view."""
        level = self.draft["level"]
        self.clan()
        waiting, more, lines, shape, take, risen = self.branches()
        rank = gun.rank_at(level)
        shelf = self.shelf(rank)
        shape.insert(0, '"EACH | " told')
        take["EACH"] = str  # only for the model itself: it finds the Gun of every part before it chooses
        places: dict[str, tuple[list[dict], dict[str, dict]]] = {}  # the open places of one line, and the Gun that fit them
        for name, slot in waiting.items():
            kind, top = name.partition(":")[0], gun.rank_at(slot.get("level", 1))
            if kind == "heart":
                tag, fit = "HEART", [row for row in shelf if row["rank"] == min(top, gun.MORTAL)]
            elif kind == "clan_gun":
                tag, fit = "CLAN", [row for row in shelf if row["rank"] == 1 and row["group"] in self.draft["choices"]["clan_families"]]
            elif kind == "gun":
                tag, fit = f"RANK {min(top, gun.MORTAL)}", [row for row in shelf if row["rank"] <= min(top, gun.MORTAL)]
            elif kind == "immortal_gun":
                tag, fit = f"RANK {top}", [row for row in shelf if gun.MORTAL < row["rank"] <= top]
            elif kind in ("field", "laws"):  # of the land inside them
                tag, fit = kind.upper(), slot["options"]
                if tag not in places:
                    more.append(f"\n{'WHAT THE FIELDS OF THEIR INNER LAND CAN BE' if kind == 'field' else 'THE LAWS THEY CAN GIVE IT'}\n" + "\n".join(f"- {row['name']}: {row['line']}" for row in fit))
            else:
                continue
            places.setdefault(tag, ([], {row["name"]: row for row in fit}))[0].append(slot)
        says = {"HEART": f"of rank {min(rank, gun.MORTAL)}, no other, bound to their heart, awake at all times: what the idea names first{', then another thing it names' if level >= gun.SECOND_HEART else ''}", "CLAN": f"of rank 1 from {' and '.join(self.draft['choices']['clan_families'])}, which their clan breeds"}
        rules = []
        for number, (tag, (slots, fit)) in enumerate(places.items()):
            count = sum(slot["needs"] - len(slot["picked"]) for slot in slots)
            lines.append(f"{tag} | {count} {'of these' if tag in ('FIELD', 'LAWS') else 'different Gun ' + (says.get(tag) or f'of rank {tag[-1]}, lower ones only where nothing of this rank fits them')}, with ; between them, the most important first")
            shape.append(f'"{tag} | " ' + ' "; " '.join([f"gun{number}"] * count))
            rules.append(f"gun{number} ::= {one_of(fit)}")
            take[tag] = lambda said, slots=slots, fit=fit: self.fill(slots, [fit[name] for name in said.split("; ")], list(fit.values()))
        if not places:
            return
        within = {row["id"] for row in shelf}
        if moves := [move for move in gun.moves() if all(len(within.intersection(need["of"])) >= need["count"] for need in move["needs"])]:
            names = self.rules.menus.names
            more.append("\nMOVES OF SEVERAL GUN, which a keeper has as soon as the Gun for one are there\n" + "\n".join(
                f"- {move['name']} ({' + '.join(f'{need['count']} of ' * (len(need['of']) > 1) + ', '.join(names[key] for key in need['of'] if key in within) for need in move['needs'])}): {move['line']}" for move in moves))
        families: dict[str, list[str]] = {}
        for row in sorted(shelf, key=lambda row: row["rank"]):
            families.setdefault(row["group"], []).append(f"- {row['name']} [rank {row['rank']}]{f' <{', '.join(row['jobs'])}>' if row['jobs'] else ''}: {row['line']}")
        self.ask(SHELF.format(level=level, rank=rank, given=self.given(), jobs="; ".join(f"{job}: {does}" for job, does in JOBS.items()), more="\n".join(more), lines="\n".join(lines),
                              gun="\n".join(f"{family}\n" + "\n".join(rows) for family, rows in families.items())),
                 ' "\\n" '.join(shape) + "\n" + "\n".join(rules), take, {}, 1400, presence_penalty=1.5, repeat_last_n=400)
        risen()
        self.grant([*self.draft["choices"].get("heart", []), *self.families], ["dao", "arts"])

    def own(self) -> None:
        """Moves of several Gun: the written ones that theirs are enough for, and up to three of their own."""
        self.open()
        bench = core.bench(self.walk)
        made = (self.draft.get("designs") or {}).get("joined", [])
        made += [bench.design({"written": key}) for key in bench.written if key not in {move.get("written") for move in made}][:bench.places - len(made)]
        self.joined(made)
        count = min(bench.places - len(made), 3)
        if count <= 0 or not bench.limit:
            return
        leads = {bench.name(i): i for i in bench.leads[:16]}
        joins = {bench.name(i): i for i in sorted(range(len(bench.stock)), key=lambda i: -bench.stock[i]["rank"])[:40]}
        now, take, shape = {}, {}, []

        def join(said: str) -> None:
            for name in said.split("; "):  # whoever the lead cannot take stays away
                move = {**now["move"], "supporters": [*now["move"]["supporters"], joins[name]]}
                if not bench.why_not(move):
                    now["move"] = move

        def finish(name: str) -> None:
            if now["move"]["supporters"]:
                made.append(bench.design({**now["move"], "name": name, "picture": now["seen"]}))
                self.joined(made)

        for n in range(1, count + 1):
            shape += [f'"LEAD {n} | " {one_of(leads)}', f'"WITH {n} | " with{' ("; " with)?' * (bench.limit - 1)}', f'"SEEN {n} | " said', f'"NAME {n} | " title']
            take.update({f"LEAD {n}": lambda said: now.update(move={"lead": leads[said], "supporters": []}), f"WITH {n}": join,
                         f"SEEN {n}": lambda said: now.update(seen=said), f"NAME {n}": finish})
        before = "".join(f"\nThey already have {move['name']}: {' '.join(bench.shown(move)['lines'])}" for move in made)
        self.ask(JOINED.format(limit=bench.limit, before=before, count=f"{count} moves" if count > 1 else "one move", lines="\n".join(JOIN.format(n=n) for n in range(1, count + 1)),
                               leads="\n".join(f"- {name}: {bench.call(i)}" for name, i in leads.items()), joins="\n".join(f"- {name}: {bench.part(i)}" for name, i in joins.items())),
                 ' "\\n" '.join(shape) + f"\nwith ::= {one_of(joins)}", take, {}, 700)

    def joined(self, made: list[dict]) -> None:
        self.draft["designs"] = {**(self.draft.get("designs") or {}), "joined": list(made)}
        self.tell({"chapter": "arts", "say": "", "choices": {}, "story": {}, "designs": self.draft["designs"]})

    def fill(self, slots: list[dict], chosen: list[dict], others: list[dict]) -> None:
        """Each Gun once, into the places of its line in the order of the levels. For one named twice comes another of their families, the highest first."""
        owned = {key for picks in self.draft["choices"].values() for key in picks}
        random.shuffle(others)
        others.sort(key=lambda row: (row.get("group") not in self.families, -row.get("rank", 0)))
        fresh = [key for key in dict.fromkeys(row["id"] for row in [*chosen, *others]) if key not in owned]
        for slot in slots:
            count = slot["needs"] - len(slot["picked"])
            self.put(slot["chapter"], {slot["slot"]: [*slot["picked"], *fresh[:count]]})
            fresh = fresh[count:]


IDEAS = """You write the ideas on the first page where a player makes a character for Tianxia, a tabletop game of cultivators in an ancient, cruel, half-imaginary China. The player taps one, and a whole person grows out of it.

You get four rolls of the dice. Write one idea for each, as a player says it to a friend in one breath: first who it is, then how they fight.
- 5 to 12 plain, easy words. The friend knows at once what kind of fighter this is: what is in their hands, or what they have power over.
- Who it is, is a trade, an age or a fault that everybody knows. Take it from the roll and say it in your own words: a registry debtor is a clerk who owes money.
- One small thing in it is odd, funny or sad, and nobody has seen it before. It is a fact, not a comparison.
- No names, no ages in numbers, no chosen ones, no revenge, no destiny, nothing sexual, and nothing that only the rules call so.
- The level says how large the deed is: at 1 one good trick, from 15 on something that changes a battlefield. A rival or boss is somebody one does not want to meet.
- Each is built another way: "A calligrapher whose ink wasps sting", "Lost both hands, throws knives anyway", "The tax collector's widow, still collecting, now with a spear". Never write about these three.

Answer with four lines, each the number of its roll, " | " and the idea, without a full stop."""


def ideas(rules: Any, level: int, power: str, model: dict) -> list[str]:
    """Four people to begin from, each written out of its own roll, so that no two visits offer the same."""
    menus, roll = rules.menus, random.choice
    rolls = [f"{number}. {roll(('a woman', 'a man'))}, {', '.join(random.sample((f'{random.randint(16, 75)} years old', roll(TEMPERS), 'once ' + life['name'].lower()), 2))}; in a fight: {way['line']}"
             for number, (life, way) in enumerate(zip(random.sample(menus.backgrounds, 4), random.sample(menus.aspects, 4)), 1)]
    asked = "\n".join([f"Level {level}, {realm_of(level)} Realm, {next(row['name'] for row in POWERS if row['id'] == power).lower()}.", *rolls])
    shape = "root ::= " + ' "\\n" '.join(f'"{number} | " idea' for number in range(1, 5)) + "\nidea ::= [A-Z] [a-zA-Z' ,\\-]{20,110}"
    return re.findall(r"^\W*\d+\W+(.+?)\.?$", models.ask(model, IDEAS, [asked], limit=220, heat=0.9, shape=shape), re.M)


TEMPERS = ("patient", "greedy", "vain", "tender", "stubborn", "merry", "bitter", "curious", "lazy", "devout", "jealous", "generous", "sly", "blunt", "restless",
           "fussy", "homesick", "reckless", "shy", "loud", "sentimental", "suspicious", "dreamy", "strict")


def imagine(rules: Any, draft: dict, tell: Callable[[dict], Any], model: dict, *, chapters: list[str] | None = None, wish: str = "") -> dict:
    """Design the character of this draft, or these chapters of it. ``tell`` hears of every choice when it is made."""
    keeper = draft["choices"].get("path") == [gun.PATH] or not draft["choices"].get("path") and re.search(r"\bgu(?: keeper| master| path| cultivator)?\b", draft["idea"], re.I)
    one = (Keeper if keeper else Character)(rules, draft, tell, model, chapters, wish)
    if keeper:
        one.put("path", {"path": [gun.PATH]})
    one.direct()
    one.arts()
    one.person()
    if not chapters or "arts" in chapters:
        one.own()
    return one.draft


def stream(rules: Any, draft: dict, model: dict, *, done: Callable[[dict], Any], **how: Any) -> Iterator[str]:
    """The same as server-sent events, one for each choice, and the whole draft at the end."""
    events: Queue = Queue()

    def work() -> None:
        try:
            with busy():
                made = imagine(rules, draft, events.put, model, **how)
                done(made)
            events.put({"draft": made})
        except OSError:
            events.put({"error": f"{model['name']} is not answering. The dice still work."})
        finally:
            events.put(None)

    Thread(target=work, daemon=True).start()
    while (event := events.get()) is not None:
        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
