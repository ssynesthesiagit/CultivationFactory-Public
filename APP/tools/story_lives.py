"""Life events for the people in the Story.

The local model writes things that happen in a life: some belong to a background, some to a Dao, some to anybody. Each can be met
in four ways, so a few hundred of them make up any number of lives without the model (story/years.jsonl, used by the game). What
such people make of a moment is asked in story_moments.py, and story_mind.py learns it.

    python tools/story_lives.py prepare FOLDER            write the Daos and backgrounds down (needs the app's venv)
    python tools/story_lives.py run FOLDER                write the events

Every line is appended at once, and a new start goes on where the last one stopped. It waits while the Story is being played.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import random
import sqlite3
import sys
import time
import urllib.request

SERVER = "http://127.0.0.1:8187/v1/chat/completions"
WORLD = Path.home() / ".local/state/cultivation-factory/story/world.db"  # the live game: every turn adds lines
CALM = 600  # seconds without a turn before the graphics card is ours
AGES = {"child": "when they were a child", "young": "in their youth", "grown": "as a grown adult", "lately": "in the last few days"}
WANTED = {"background": {"child": 3, "young": 3, "grown": 3}, "dao": {"young": 1, "grown": 1}, "anybody": {"child": 12, "young": 12, "grown": 12, "lately": 100}}
WAYS = ("HARD", "SOFT", "SLY", "STUBBORN")

KNOW = "You know people: what they do when it costs something, not what they would say of themselves. The world is an ancient empire of peasants, clerks, soldiers and cultivators, corrupt and dark. No guns, nothing modern."
LATELY = (
    "a debt", "a death", "a betrayal", "an unexpected kindness", "something they stole", "an illness", "a win at someone's cost", "a humiliation", "a secret they learned", "a beating",
    "a promise they broke", "a piece of luck", "a stranger they let in", "a master who praised them", "a master who punished them", "hunger", "a fire", "a love that ended", "a child",
    "a lie that worked", "a lie that was found out", "someone they saved", "someone they left behind", "a crime they watched", "a journey", "a quarrel in the family", "an injury", "a gift they could not repay")
YEAR = """{who}
Write one thing that happened to such a person {age}. It has to do with: {what}. First the happening alone, as one short clause that begins with "When" and ends with a comma, without names. Then four ways they may have met it, each one short plain sentence that begins with "they" and ends with a full stop: what they did, to whom, and what came of it, so that a stranger could follow. HARD took or hurt. SOFT gave or yielded. SLY went around. STUBBORN would not move, or did what nobody expected. No moral."""
YEARS = 'root ::= "WHEN | When" (" " word)+ "," ' + " ".join(f'"\\n{way} | they" (" " word)+ "."' for way in WAYS) + "\nword ::= [a-zA-Z] [a-z'-]*"


played: dict = {}  # the newest line seen in the live game, and when it came


def calm() -> None:
    """Wait until nobody has played for a while."""
    while True:
        with closing(sqlite3.connect(f"file:{WORLD}?mode=ro", uri=True)) as world:
            newest = world.execute("SELECT max(id) FROM line").fetchone()[0]
        if played.setdefault("line", newest) != newest:
            played.update(line=newest, at=time.time())
        if time.time() - played.get("at", 0) > CALM:
            return
        time.sleep(5)


def ask(text: str, **more) -> dict:
    calm()
    body = {"model": "qwen4-35b-a3b", "messages": [{"role": "system", "content": KNOW}, {"role": "user", "content": text}],
            "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": True, **more}
    request = urllib.request.Request(SERVER, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as answer:
        return json.load(answer)["choices"][0]


def write(text: str, shape: str, tokens: int) -> list[str]:
    """The model's lines, without their labels. An answer that ran on until it was cut off is asked for again."""
    while (answer := ask(text, max_tokens=tokens, temperature=.9, grammar=shape))["finish_reason"] == "length":
        pass
    return [line.split("|")[-1].strip() for line in answer["message"]["content"].splitlines()]


def year(who: str, age: str, what: str) -> tuple[str, list[str]]:
    """One thing that happened, and the four ways it may have been met."""
    when, *met = write(YEAR.format(who=who, age=AGES[age], what=what), YEARS, 400)
    return when, met


def sentences(years: list[dict]) -> list[str]:
    """The same years, each met in one way drawn by the dice."""
    return [f"{one['when']} {random.choice(one['met'])}" for one in years]


def way(dao: dict, wrong: bool) -> str:
    """A Dao in the words the game uses for it too (story/mind.py)."""
    return (f"Their Dao has gone wrong. What it was: {dao['principle']} What it is now: {dao['shadow']}" if wrong else
            f"Their Dao, the way they truly meet the world: {dao['principle']} Gone wrong it would become: {dao['shadow']}")


def person(pool: dict, years: list[dict]) -> dict:
    """Somebody with a background, a Dao, older years that go with both, and some last days."""
    dao, back, age = random.choice(pool["daos"]), random.choice(pool["backgrounds"]), random.choice((9, 15, 19, 24, 31, 38, 46, 57, 70))
    wrong = random.random() < 1 / 3
    lived = {"child": 1 if age < 15 else 2, "young": 0 if age < 15 else 1, "grown": 0 if age < 24 else 1 if age < 38 else 2}
    older = []
    for stage, count in lived.items():
        older += random.sample([one for one in years if one["age"] == stage and one["of"] in (back["name"], dao["name"], "")], count)
    lately = random.sample([one for one in years if one["age"] == "lately"], random.randint(1, 4))
    return {"dao": dao["name"], "wrong": wrong, "back": back["name"], "told": [f"{back['text']} {age} years old.", way(dao, wrong), *sentences(older), *sentences(lately)]}


def lines(file: Path) -> list[dict]:
    return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []


def keep(file: Path, row: dict) -> None:
    with file.open("a") as out:
        out.write(json.dumps(row, ensure_ascii=False) + "\n")


def run(folder: Path) -> None:
    pool = json.loads((folder / "pool.json").read_text())
    years = lines(folder / "years.jsonl")
    have = Counter((one["of"], one["age"]) for one in years)
    whose = [("anybody", "", "An ordinary person of the empire, any trade."), *(("background", back["name"], f"What a person's life began as: {back['text']}") for back in pool["backgrounds"]),
             *(("dao", dao["name"], f"What rules a person's life, whether they know it or not: {dao['principle']} When it goes wrong: {dao['shadow']} The happening is one where this shows. Do not name it.") for dao in pool["daos"])]
    for kind, name, who in whose:
        for age, count in WANTED[kind].items():
            about = random.sample(LATELY * 4, count)
            for what in about[have[name, age]:]:
                when, met = year(who, age, what)
                years.append({"of": name, "age": age, "when": when, "met": met})
                keep(folder / "years.jsonl", years[-1])


def prepare(folder: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from factory_authoring import aspect_dao
    from story import dao, mortal
    daos = []
    for file in sorted(dao.ASPECTS.glob("*_*.md")):
        if "**Type** |" in file.read_text(encoding="utf-8"):  # the first file explains the others
            layer = aspect_dao.character_dao({"tianxia.aspect." + file.stem.split("_", 1)[1]: 0})["layers"][0]
            daos.append({"name": file.stem.split("_", 1)[1], "principle": layer["reality_principle"], "shadow": layer["shadow"]})
    backgrounds = [{"name": row["name"], "text": mortal.raised(row)} for row in mortal.backgrounds()]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pool.json").write_text(json.dumps({"daos": daos, "backgrounds": backgrounds}, ensure_ascii=False, indent=1))
    print(len(daos), "Daos,", len(backgrounds), "backgrounds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job", choices=("prepare", "run"))
    parser.add_argument("folder", type=Path)
    given = parser.parse_args()
    prepare(given.folder) if given.job == "prepare" else run(given.folder)
