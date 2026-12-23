"""A Dao is what someone's deeds say about them. The trial reads it, the choices show where it pulls, and it changes with what they do.

An Aspect from the Bible gives it a truth and a shadow. The sentence is the character's own.
"""
from __future__ import annotations

from functools import lru_cache
import re

from factory_authoring import aspect_dao
from . import mortal

ASPECTS = mortal.APP / "authority" / "bible" / "02_aspects_of_the_dao"
PATHS = ("Body Refining", "Qi Cultivation", "Spirit Awakening")
FAR = 3  # times someone goes where their Dao pulls, between two nights, before its shadow starts to call
LONG = 60  # lines of the story one reading looks back over

READER = """You read what a person is from what they did. You are old, exact and hard to fool, and you take no side. Judge the deeds. What someone says about their own deeds is one more deed. Write plainly; no praise, no fortune-telling."""
READ = """{sheet}

WHAT {NAME} DID, as it was written down

{deeds}

THE WAYS A MORTAL CAN WAKE TO: name, the truth it rests on, what it turns into when it goes wrong

{ways}

Read {name}. Answer with four lines and nothing else.
DAO | one sentence to {name}, "you", 12 to 30 words: how they meet the world, as this showed it, true enough to sting
ASPECT | the way closest to what they did, its name copied from the list | one sentence to "you" that names a deed from it and what it has to do with this way
ASPECT | a second way, of a different nature, that also fits | the same
ASPECT | a third, the one they would not expect | the same"""

PULL = """
DAO is what {name}'s Dao pulls them to here: something only a person like this would do, as plain and concrete a deed as the others. Do not speak of the Dao or use its images. {name}'s Dao: {dao} The truth under it: {principle}"""
SHADOW = """
SHADOW is the same Dao gone wrong: a plain deed that is tempting here, and that someone else would pay for. What it turns into: {shadow}"""
AGAIN = """{sheet}

WHAT {NAME} DID SINCE THEIR DAO WAS LAST READ, as it was written down

{deeds}

Their Dao as it was read: {dao}
The truth it rests on: {principle} What it turns into when it goes wrong: {shadow}

{verdict} Answer with one line and nothing else.
DAO | one sentence to {name}, "you", 12 to 30 words: how they meet the world now, grown out of the old sentence, true enough to sting | one sentence to "you" that names the deed that changed it"""
VERDICTS = {
    "wrong": "{name} did what their Dao goes wrong as. Write how it has darkened them.",
    "further": "{name} followed their Dao again and again. Write how it has deepened, and what it asks of them now.",
    "against": "{name} mostly went other ways than their Dao. If they are the same person still, or did too little to tell, answer with the one word SAME. Else write what they are turning into."}

# The shapes a local model cannot write outside of. A text is one sentence.
TEXT = 'text ::= [^|\\n.!?—]+ [.!?]\n'
READ_SHAPE = 'root ::= "DAO | " text "\\n" way way way\nway ::= "ASPECT | " ({ways}) " | " text "\\n"\n' + TEXT
AGAIN_SHAPE = 'root ::= "DAO | " text " | " text{same}\n' + TEXT


def whole(hexagram: dict) -> list[int]:
    """The six lines from the bottom up."""
    trigrams = aspect_dao.authority()["trigrams"]
    return [*trigrams[hexagram["lower"]]["lines"], *trigrams[hexagram["upper"]]["lines"]]


@lru_cache(maxsize=1)
def aspects() -> dict[str, dict]:
    """The Aspects open to a new disciple, by name. Restricted, Secret and Forbidden ones have to be found in the story."""
    out = {}
    for file in sorted(ASPECTS.glob("*_*.md")):
        text = file.read_text(encoding="utf-8")
        kind = re.search(r"\*\*Type\*\* \| (.+?) \|", text)
        if not kind or re.search("Restricted|Secret|Forbidden|Non-Combat", kind[1]):
            continue
        name = re.sub(r"\s*\*.*", "", re.search(r"^# (.+)", text, re.M)[1])
        row = re.search(r"\*\*Paths\*\* \| (.+?) \|\s*$", text, re.M)[1].split("Conditional")[0]
        dao = aspect_dao.character_dao({"tianxia.aspect." + file.stem.split("_", 1)[1]: 0})
        layer, posture = dao["layers"][0], dao["posture"]
        out[name] = {
            "name": name, "key": file.stem.split("_", 1)[1], "principle": layer["reality_principle"], "shadow": layer["shadow"],
            "paths": [path for path in PATHS if path in row or "All Paths" in row],
            "lines": whole(dao["hexagram"]), "dark": whole(dao["excess"]["becomes"]),
            "nature": posture["natural"]["image"], "tested": posture["testing"]["image"]}
    return out


def deeds(scene, since: int) -> str:
    """What was done from line ``since`` on, as the story told it."""
    lines = scene.world.rows("SELECT * FROM line WHERE party=? AND id>=? AND kind IN ('gm','you','roll') ORDER BY id DESC LIMIT ?", scene.party["id"], since, LONG)
    return "\n\n".join(map(scene.said, reversed(lines)))


def reading(scene) -> tuple[str, str]:
    """The question that turns the climber's deeds into a Dao, and the shape of its answer."""
    one = scene.actor
    ways = [f"{way['name']}: {way['principle']} Goes wrong as: {way['shadow']}" for way in aspects().values()]
    mortal.chance.shuffle(ways)  # so that no way is favoured for standing first
    return (READ.format(name=one["name"], NAME=one["name"].upper(), sheet=scene.sheet(one), deeds=deeds(scene, one["data"]["climb"]["from"]), ways="\n".join(ways)),
            READ_SHAPE.format(ways=" | ".join(f'"{name}"' for name in aspects())))


def read(answer: str) -> dict:
    """The Dao and the ways named in the reader's answer."""
    rows = [[part.strip(" *`") for part in line.split("|")] for line in answer.splitlines()]
    dao = next((row[1] for row in rows if row[0] == "DAO" and len(row) > 1), "")
    ways = {row[1]: row[2] for row in rows if row[0] == "ASPECT" and len(row) > 2 and row[1] in aspects()}
    if not dao or not ways:
        raise ValueError("the reading came out blank. Ask for it again.")
    return {"dao": dao, "ways": [{"name": name, "why": why} for name, why in ways.items()]}


def pulls(one: dict) -> list[str]:
    """What each of the four choices is. A Dao takes one of them, and its shadow another once the character has gone far."""
    if not one["data"].get("dao"):
        return ["CHOICE"] * 4
    return ["CHOICE", "CHOICE", "DAO", "SHADOW"] if sum(one["data"]["leaned"].values()) >= FAR else ["CHOICE", "CHOICE", "CHOICE", "DAO"]


def four(one: dict) -> tuple[str, str]:
    """The four choices to ask for, and the shape of the answer."""
    kinds, data = pulls(one), one["data"]
    asked = "\n".join(f"{kind} | I ..." for kind in kinds)
    if "DAO" in kinds:
        asked = (asked + PULL + (SHADOW if "SHADOW" in kinds else "")).format(**{**aspects()[data["aspect"]], "name": one["name"], "dao": data["dao"]})
    return asked, "root ::= " + ' "\\n" '.join(f'"{kind} | I " deed' for kind in kinds) + "\ndeed ::= [^\\n.,;:—]+"


def lean(one: dict, offered: dict, text: str) -> None:
    """Remember that the player took what the Dao, or its shadow, offered."""
    for pulled in ("dao", "shadow"):
        one["data"]["leaned"][pulled] += text == offered.get(pulled)


def way(one: dict) -> str:
    """Where the choices since the last reading led."""
    leaned = one["data"]["leaned"]
    return "wrong" if leaned["shadow"] else "further" if leaned["dao"] >= FAR else "against"


def again(scene) -> tuple[str, str]:
    """The question what the Dao has become, after a night, and the shape of its answer."""
    one = scene.actor
    words = {**aspects()[one["data"]["aspect"]], "name": one["name"]}
    return (AGAIN.format(**words, NAME=one["name"].upper(), sheet=scene.sheet(one), dao=one["data"]["dao"], deeds=deeds(scene, one["data"]["read"]), verdict=VERDICTS[way(one)].format(**words)),
            AGAIN_SHAPE.format(same=' | "SAME"' if way(one) == "against" else ""))


def turned(answer: str) -> dict | None:
    """The new sentence and the deed behind it, or None if the Dao is as it was."""
    row = next(([part.strip(" *`") for part in line.split("|")] for line in answer.splitlines() if line.strip(" *`").startswith("DAO")), [])
    return {"dao": row[1], "why": row[2]} if len(row) > 2 else None
