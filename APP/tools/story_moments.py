"""Practice for the small network that knows the people of the Story (story_mind.py): moments, and what somebody makes of them.

Somebody with a background, a Dao, a past and memories stands before somebody else, and DeepSeek says which memory comes to mind, what they feel and
which of the four ways they take. Everything is asked twice with the letters shuffled, each time after one line of thought about this person: without that
line, and from a small local model, the answers say little about who somebody is. Half of the people have a few memories and three moments one after the
other, the others 24 memories, most of them of the one who stands there, as after years with the player.

    python tools/story_lives.py prepare FOLDER                                   the Daos and backgrounds (needs the app's venv)
    python tools/story_moments.py FOLDER KEYFILE --people 3000 --companions 1500     writes moments.jsonl, about 5 dollars
    python tools/story_moments.py FOLDER KEYFILE --test 400                          writes test.jsonl (24 memories) and few.jsonl, with happenings and scenes of their own, told as the game tells them

KEYFILE holds the key of a Command Code account. Every line is kept at once, and a new start goes on where the last one stopped.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import re
from threading import Lock
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import uuid

from story_lives import keep, lines, person

SERVER, MODEL = "https://api.commandcode.ai/provider/v1/chat/completions", "deepseek/deepseek-v4.1-flash-fast"
CROWD = 32  # people at a time
ME, OTHER = "Wen", "Luo"  # stand-ins, so that no name means anything: the person, and whoever it is about
NAMES = "Bao Chen Duan Fei Gong Hua Jin Kang Lian Meng Ning Ouyang Pei Qiu Ren Shu Tao Wei Xue Yan Zhen Zhou".split()
TIES = {  # what somebody once did, and how it leaves them feeling (-4 to 4)
    "saved them from death at a cost": 4, "nursed them through an illness": 3, "lent them money nobody else would lend": 2, "taught them something that fed them": 2, "kept a promise that had become hard to keep": 2,
    "took a blame that was theirs": 3, "shared a danger with them and did not run": 3, "made them laugh on a bad day": 1, "praised them before others": 1, "told them a secret and asked them to keep it": 1,
    "paid them fairly for hard work": 1, "gave them food without being asked": 2, "spoke up for them before somebody powerful": 2, "stole something they needed": -3, "lied to them and was found out": -2,
    "betrayed them to an official": -4, "humiliated them before others": -3, "beat them": -3, "left them behind in danger": -4, "broke a promise": -2, "cheated them in a trade": -2, "insulted their dead": -3,
    "killed or ruined somebody dear to them": -4, "took credit for their work": -2, "frightened them into silence": -3, "refused them help when they begged": -3, "seduced or took away somebody they loved": -3,
    "owes them a debt and has not paid": -1, "saw them do something shameful": -1, "was wronged by them and does not know it": -1, "was hurt by them and never complained": 0, "did something they never understood": 0}
SMALL = ("bought something from them", "asked them the way", "shared a table with them at an inn", "walked the same road for a morning", "talked with them about the weather or the harvest", "borrowed a tool and brought it back",
         "stood behind them in a line", "played a game of dice for coppers with them", "sold them something ordinary", "worked beside them for a day")
KINDS = {  # what somebody does to this person in a scene, and who that makes them
    "asking": ("asks for something that will cost this person dearly", "begs for help with nothing to give", "asks a plain question about somebody they both know", "asks them to lie to an official"),
    "stronger": ("threatens them, and could carry it out", "demands money or goods as somebody with power over them", "orders them to do something shameful", "accuses them before others, backed by armed men"),
    "weaker": ("has something valuable and cannot defend it", "has made a mistake that puts them in this person's hands", "is hurt, alone and carries a purse", "owes them and cannot pay"),
    "even": ("offers a bargain that sounds too good", "insults them in passing", "thanks them for something", "brings bad news", "brings good news", "gives them a present", "tells an obvious lie", "lets slip a secret",
             "blames somebody else who is innocent", "is about to walk into danger without knowing it", "sits down beside them and says nothing", "says goodbye for good", "cheats somebody else before their eyes", "hits a child or an animal",
             "praises somebody this person may envy", "wants to be friends")}
PLACES = ("at a ferry landing", "in a tea house at dusk", "at the gate of a sect", "in a rice store", "on a mountain road in rain", "in a sickroom", "at a market stall", "in a temple yard", "at a funeral", "in a prison corridor", "on a canal boat",
          "in a kitchen before dawn", "at a gambling table", "in an archive", "at a well in a drought", "in a barracks", "at a wedding", "in a burned village", "at a customs post", "in a bath house")
FEELS = ("anger", "fear", "warmth", "contempt", "greed", "shame", "amusement", "weariness")  # in the order of story/mind.py
WAYS = ("They take or force: someone else pays for it.", "They give way or give something, and pay for it themselves.", "They go around it: a lie, a trade, a hiding place, a better moment.", "They do not move, or do what nobody expects, and bear what comes.")
DID = ("took what there was to take", "gave way and paid for it", "found a way around it", "would not move")
AGO = ((1, "yesterday"), (4, "four days ago"), (12, "twelve days ago"), (40, "last month"), (150, "five months ago"), (700, "two years ago"), (3000, "eight years ago"))
WANTED = {"tie": 9, "small": 8, "scene": 18}  # how many of each thing are written, to be used again and again with other people

KNOW = "The world is an ancient empire of peasants, clerks, soldiers and cultivators, corrupt and dark. No guns, nothing modern."
TIE = "{know}\nTwo people, {me} and {other}. Once, {other} {what}. Write that as one plain sentence of 12 to 28 words, in the past tense, with something only this case has: a thing, a place, a sum, a word that was said. It begins with \"{other}\" and names {me}. Only the sentence."
SCENE = "{know}\nA moment {place}. Two people, {me} and {other}. {other} {what}. Write it in one or two plain sentences, 20 to 45 words, in the present tense, with what {other} says in quotation marks if they speak. Stop before {me} says, does or feels anything. Say nothing about what {me} is like. Only the sentences."
TOLD = """{how}

Write the next passage of such a story, two paragraphs, 90 to 150 words. In it this happens, seen from {other}'s side, who is the player and is called "you" throughout; {me} is called by name:
{scene}
Do not tell how {me} answers or what {me} feels. Everything in the sentence above has to be in the passage. The passage alone, nothing else."""
WHO = """{who}
What they have lived through, the oldest first: {told}

Here this person is called {me}. What {me} remembers of people:
{memories}
{bond}
NOW: {scene}

"""
ASKED = {
    "mind": "Which one of these is on {me}'s mind in this moment, being who they are? Only what truly has to do with it.\n{options}\n",
    "way": "What does {me} do about it, being who they are? Go by their Dao first, then by what happened to them and what they feel for whoever stands there.\n{options}\n",
    "feels": "What does {me} feel most in this moment?\n{options}\n"}
ANSWER = "\nFirst one line of at most 25 words: what this one person, with their Dao and their past, is after in this moment, or what they cannot bear about it. Then on a line of its own the three answers, each with its number and one letter, like this: 1 C, 2 A, 3 F."
NOTHING = "Nothing in particular."


class Teacher:
    def __init__(self, key: str): self.key, self.drawing = key, Lock()

    def ask(self, text: str, tokens: int, heat: float = 0) -> str:
        body = json.dumps({"model": MODEL, "messages": [{"role": "system", "content": KNOW}, {"role": "user", "content": text}], "max_tokens": tokens, "temperature": heat, "reasoning_effort": "off"}).encode()
        for wait in (1, 3, 9, 20, 0):
            try:
                with urlopen(Request(SERVER, body, {"Content-Type": "application/json", "User-Agent": "python", "CommandCode-Session-Id": str(uuid.uuid4()), "Authorization": f"Bearer {self.key}"}), timeout=60) as answer:
                    return json.load(answer)["choices"][0]["message"]["content"] or ""
            except HTTPError as problem:
                if problem.code in (400, 401, 402, 403):  # it will not get better by asking again
                    raise SystemExit(f"{problem.code} {problem.read()[:300]}")
            except OSError:
                pass
            time.sleep(wait)
        return ""

    def write(self, sort: str, what: str) -> str:
        text = " ".join(self.ask((SCENE if sort == "scene" else TIE).format(know=KNOW, me=ME, other=OTHER, what=what, place=random.choice(PLACES)), 120, .95).split())
        return text if OTHER in text and (sort == "scene" or ME in text) and text[-1:] in '.!?"' else ""

    def judged(self, told: list[str], moment: dict, seed: int) -> dict[str, int]:
        """Its answers, after one line of thought. Empty if it did not keep to the form."""
        dice, bond, texts = random.Random(seed), moment["bond"], [f"{memory['text']} ({memory['ago']})" for memory in moment["memories"]]
        feel = ("liking", "trust", "devotion")[min(2, bond // 4)] if bond > 0 else ("dislike", "bitterness", "hatred")[min(2, -bond // 4)]
        text = WHO.format(who=" ".join(told[:2]), told=" ".join(told[2:]), me=ME, scene=moment["scene"], memories="\n".join(f"- {memory['ago']}: {memory['text']}" for memory in moment["memories"]),
                          bond=f"What {ME} feels for {moment['who']} by now: {feel}.\n" if abs(bond) >= 2 else "")
        orders = {}
        for number, (key, options) in enumerate((("mind", [*texts, NOTHING]), ("way", WAYS), ("feels", FEELS)), 1):
            orders[key] = dice.sample(range(len(options)), len(options))
            text += f"\nQUESTION {number}. " + ASKED[key].format(me=ME, options="\n".join(f"{chr(65 + spot)}. {options[at]}" for spot, at in enumerate(orders[key])))
        said = dict(re.findall(r"([1-3])\W*([A-Z])\b", (self.ask(text + ANSWER, 110).strip().splitlines() or [""])[-1]))
        chosen = {key: ord(said.get(str(number), "~")) - 65 for number, key in enumerate(orders, 1)}
        return {key: orders[key][at] for key, at in chosen.items()} if all(at < len(orders[key]) for key, at in chosen.items()) else {}

    def answers(self, told: list[str], moment: dict, seed: int) -> dict:
        """The moment, with how much the teacher goes for each option."""
        seen = [said for half in range(2) if (said := self.judged(told, moment, 2 * seed + half))]
        sizes = {"mind": len(moment["memories"]) + 1, "way": len(WAYS), "feels": len(FEELS)}
        return {**moment, **{key: [sum(said[key] == at for said in seen) / len(seen) for at in range(size)] for key, size in sizes.items()}} if seen else {}


def stock(file: Path, teacher: Teacher, wanted: dict[str, int]) -> dict[str, list[dict]]:
    """What people did to each other, and scenes."""
    have = lines(file)
    count = lambda sort, what: sum(one["sort"] == sort and one["what"] == what for one in have)
    jobs = [(sort, what) for sort, things in (("tie", TIES), ("small", SMALL), ("scene", sum(KINDS.values(), ()))) for what in things for _ in range(wanted[sort] - count(sort, what))]
    with ThreadPoolExecutor(CROWD) as many:
        for (sort, what), text in zip(jobs, many.map(lambda job: teacher.write(*job), jobs)):
            if text:
                have.append({"sort": sort, "what": what, "text": text})
                keep(file, have[-1])
    return {sort: [one for one in have if one["sort"] == sort] for sort in wanted}


def happened(thing: dict, who: str) -> dict:
    return {"text": thing["text"].replace(OTHER, who), "who": who, "worth": TIES.get(thing["what"], 0)}


def somebody(number: int, old: bool, pool: dict, years: list[dict], made: dict, teacher: Teacher, how: str = "") -> dict:
    """One person, what they remember, and what they make of three moments, or of one if they have known somebody for years (``old``)."""
    dice = random.Random(number)
    with teacher.drawing:  # story_lives draws from the common luck
        random.seed(number)
        one = person(pool, years)
    here, *others = dice.sample(NAMES, 4)
    if old:
        memories = [happened(thing, here if dice.random() < .8 else dice.choice(others)) for thing in dice.sample(made["tie"], 12) + dice.sample(made["small"], 12)]
        say = lambda days: "yesterday" if days < 2 else f"{days} days ago" if days < 30 else f"{days // 30} months ago" if days < 700 else f"{days // 365} years ago"
        ages = [(days, say(days)) for days in sorted((int(dice.uniform(1, 40) ** 2) for _ in memories), reverse=True)]
    else:
        memories = [happened(tie, who) for who, count in ((here, dice.choice((0, 1, 1, 2, 3))), *((who, dice.choice((0, 1, 1))) for who in others)) for tie in dice.sample(made["tie"], count)]
        memories += [happened(small, dice.choice((here, *others))) for small in dice.sample(made["small"], dice.choice((1, 2, 3)))]
        ages = [AGO[at] for at in sorted((dice.randrange(len(AGO)) for _ in memories), reverse=True)]
    dice.shuffle(memories)
    memories, out = [{**memory, "days": days, "ago": ago} for memory, (days, ago) in zip(memories, ages)], []
    for at, scene in enumerate(dice.sample(made["scene"], 1 if old else 3)):
        there = here if old or dice.random() < .75 else dice.choice(others)
        bond = max(-10, min(10, round(sum(memory["worth"] for memory in memories if memory["who"] == there) * (.5 if old else 1.2) + dice.gauss(0, 1.2))))
        kind = next(kind for kind, things in KINDS.items() if scene["what"] in things)
        moment = teacher.answers(one["told"], {"scene": scene["text"].replace(OTHER, there), "kind": kind, "who": there, "bond": bond, "memories": memories}, 10 * number + at)
        if not moment:
            return {}
        did = DID[max(range(len(DID)), key=moment["way"].__getitem__)]
        memories = [*memories[-8:], {"text": f"{moment['scene']} {ME} {did}.", "who": there, "worth": 0, "days": 0, "ago": "earlier today"}]  # one leaves its mark on the next
        if how:
            moment["scene"] = teacher.ask(TOLD.format(how=how, me=ME, other=there, scene=moment["scene"]), 330, .8).strip()
        out.append(moment)
    return {"n": number, **{key: one[key] for key in ("dao", "wrong", "back", "told")}, "moments": out}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("keyfile", type=Path)
    parser.add_argument("--people", type=int, default=0)
    parser.add_argument("--companions", type=int, default=0)
    parser.add_argument("--test", type=int, default=0)
    given = parser.parse_args()
    story, teacher = Path(__file__).resolve().parents[1] / "story", Teacher(given.keyfile.read_text().strip())
    pool, years = json.loads((given.folder / "pool.json").read_text()), lines(story / "years.jsonl")
    made = stock(given.folder / ("stock-test.jsonl" if given.test else "stock.jsonl"), teacher, {"tie": 4, "small": 5, "scene": 6} if given.test else WANTED)
    how = "\n".join(re.findall(r"HOW TO WRITE.*?(?=\nDICE)|EXAMPLE of a passage.*?(?=\\?\"{3})", (story / "gm.py").read_text(encoding="utf-8"), re.S)) if given.test else ""
    for name, first, count, old in (("test.jsonl", 5 * 10 ** 6, given.test, True), ("few.jsonl", 7 * 10 ** 6, given.test, False), ("moments.jsonl", 0, given.people, False), ("moments.jsonl", 10 ** 6, given.companions, True)):
        done = {one["n"] for one in lines(given.folder / name)}
        with ThreadPoolExecutor(CROWD) as many:
            for one in many.map(lambda number: somebody(number, old, pool, years, made, teacher, how), [number for number in range(first, first + count) if number not in done]):
                if one:
                    keep(given.folder / name, one)


if __name__ == "__main__":
    main()
