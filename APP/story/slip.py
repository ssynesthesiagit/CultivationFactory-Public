"""The slip that a life begins with, and who the mortal on it is, written by the game master out of the slip and of whatever the player has said about them."""
from __future__ import annotations

from creation.mind import TEMPERS

from . import gm, models, mortal, peoples, pictures, treasures

CLERK = "You fill in a slip from what a player says about a character. You write down what the words say and make nothing up."
FORM = """A player says who they want to play, somebody who {comes}:
"{text}"

Fill in the slip of this character from the player's words. Write these eleven lines and nothing else:
NAME | the name that the player gives them, or none
SEX | woman or man, or none if the words do not tell
AGE | one number from 16 on that fits the words, like 17 or 58, or none if they do not tell or only say young
TRADE | the one that the words call for, or none if they do not tell: {trades}
FROM | the place they come from, or what kind of place it is, or none if the words do not tell
REASON | why they left home, in one sentence that begins with a verb and has no name in it, like "{reason}", or none if the words do not tell
FAMILY | every relative of theirs that the words tell of, called by their name where the words give one, a short sentence for each, and also if they have none; or none if the words tell of no family
NAMES | the own name of each of these relatives, without title and without the places and houses they belong to, with commas between; or none
PEOPLE | what they are, or none if the words do not tell: Human, Half-Spirit (a human with a spirit or a beast for a mother, a father or an ancestor), Yao (once an animal or a plant themselves, or born into a house where all are demons), Walking Spirit (a thing, a place, a sound or a custom that has become a person), People of the Cast Skin (who shed their whole skin once a year), The Unfallen (who live in the sky, and for whom weight is a matter of agreement)
SHOWS | for anybody who is not human, what the words say that they once were, or, for a Half-Spirit, what one sees of it on them, in three to ten words, like "who was a heron", "once a crossroads" or "with black feathers among the hair"; or none
LIKENESS | for a Half-Spirit, the one of these that is nearest to what the words say; or none for all the others: {likenesses}"""
SHAPE = """root ::= "NAME | " cell "\\nSEX | " ("woman" | "man" | "none") "\\nAGE | " ("1" [6-9] | [2-9] [0-9] | "none") "\\nTRADE | " ({trades} | "none") "\\nFROM | " cell "\\nREASON | " (one | "none") "\\nFAMILY | " (one (" " one)* | "none") "\\nNAMES | " cell "\\nPEOPLE | " ({peoples} | "none") "\\nSHOWS | " cell "\\nLIKENESS | " ({likenesses} | "none")
cell ::= [^|\\n]+""" + gm.ONE
WHO = """A player is making the character they will play: somebody who {comes}. On their slip stands: {name}, {sex} of {age}, {trade}, from {home}. {born}{reason} Their family, and there is nobody else: {kin} They carry: {carries}.
{said}
Write who this is, in {length}, for the player to read and change. Tell it like the back of a book that one wants to open, in everyday words, each sentence growing out of the one before: how they got through a day of their life, with what little there was and whom they had to be careful of, then the day they lost it and who had a hand in that, then what came along and gives them one chance, what they want from it and what it will cost them if it fails. Nobody speaks in it. One thing that one sees of them is enough, and it says something about them.{tells} Say {they} from the first word on, and never {name}. They are a person with work, habits and people, and nobody special yet. Whatever on the slip is odd or hard to understand you put plainly, or leave it out; what they carry is only named if it matters. Dice for what is still open, to be shown and never named: {temper}."""
SAID = """
THE PLAYER SAYS ABOUT THEM: "{text}"
All of this is true and all of it is in what you write, in the player's own words wherever they are good.
"""


def drawn(world, region: str, background: str | None = None) -> dict:
    """A mortal drawn at random, with the odd thing that they bring from home."""
    taken = [row["name"] for row in world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")]
    life = mortal.draw(region, background, taken)
    wears = life["equipment"][0] if "remains" in mortal.region(region) else pictures.wears(life["background"])
    return {**life, "wears": wears, "keepsake": treasures.keepsake(world), "start": "trial", "signs": peoples.signs(mortal.chance, mortal.region(region)["key"])}


def _comes(life: dict) -> str:
    land = mortal.region(life["sect"])
    return {"trial": f"comes to take the trial of the {land['sect']}", "town": f"has no power of any kind, wants no {land['order']} over them, and asks from town to town how a body is woken without one",
            "school": f"comes to the {land['sect']} as a new pupil whose place is paid for, without a trial", "road": f"belongs to no {land['order']}, came by a little power on the road some months ago, and wanders"}[life["start"]]


def _filled(model: dict, life: dict, text: str, world) -> dict:
    """The drawn life as the player's words want it. Another trade brings its own training and gear."""
    land, trades = mortal.region(life["sect"]), [row["name"] for row in mortal.backgrounds()]
    kinds = {"trades": trades, **{kinds: [one["id"] for one in peoples.choices()[kind]] for kinds, kind in (("peoples", "people"), ("likenesses", "likeness"))}}
    reason = "place" if life["start"] == "school" else "reason"
    question = FORM.format(comes=_comes(life), text=text, trades=", ".join(trades), likenesses=", ".join(kinds["likenesses"]), reason=life[reason])
    shape = SHAPE
    for kind, names in kinds.items():
        shape = shape.replace(f"{{{kind}}}", " | ".join(f'"{name}"' for name in names))
    answer = models.ask(model, CLERK, [question], heat=0.3, shape=shape)
    said = {tag.strip(): value.strip(' "') for tag, _, value in (line.partition("|") for line in answer.splitlines()) if value.strip() != "none"}
    if said.get("TRADE", life["background"]) != life["background"]:
        life = {**drawn(world, life["sect"], said["TRADE"]), **{key: life[key] for key in ("name", "hanzi", "meaning", "lean", "age", "start", "keepsake", "signs", "born", "core") if key in life}}
    if (name := said.get("NAME", "")) and name.lower() in text.lower():  # a name of the model's own would only lose the one on the slip
        life = {**life, "name": name, "hanzi": "", "meaning": ""}
    if "FAMILY" in said:  # a home or a reason that tells of a family of its own gives way to theirs
        fits = mortal.births(life["sect"], life["background"])
        life = {**life, "kin": said["FAMILY"], "kin_names": [name.strip() for name in said.get("NAMES", "").split(",") if name],
                **{key: mortal.plain(fits[key]) for key in ("home", "reason") if any(told and one == life[key] for one, *told in fits[key])}}
    if "SHOWS" in said:
        said["SHOWS"] = said["SHOWS"][:1].lower() + said["SHOWS"][1:].rstrip(".")
    if (people := said.get("PEOPLE", life.get("born", {}).get("people"))) != life.get("born", {}).get("people"):
        shows = {"likeness": said.get("LIKENESS") or mortal.chance.choice(kinds["likenesses"])} | ({"sign": said["SHOWS"]} if "SHOWS" in said else {}) if people == peoples.HALF else {"sign": said.get("SHOWS") or life["signs"][people]} if people in life["signs"] else {}
        life = {**{key: value for key, value in life.items() if key != "core"}, "born": {key: value for key, value in life.get("born", {}).items() if key == "hunger"} | ({"people": people} | shows if shows else {})}
    return {**life, "lean": {"woman": "f", "man": "m"}.get(said.get("SEX"), life["lean"]), "age": int(said.get("AGE", life["age"])), "home": said.get("FROM", life["home"]), reason: said.get("REASON", life[reason])}


def written(model: dict, life: dict, text: str, world) -> dict:
    """The life with ``who`` written out."""
    if text:
        life = _filled(model, life, text, world)
    land, woman, odd = mortal.region(life["sect"]), life["lean"] == "f", life["keepsake"]
    born, tells = peoples.asks(life)
    question = WHO.format(comes=_comes(life), name=life["name"], sex="a woman" if woman else "a man", they="she" if woman else "he", age=life["age"], trade=life["background"], home=life["home"], born=born, tells=tells, length="seven to nine short sentences, 110 to 160 words" if tells else "five or six short sentences, 70 to 110 words", reason=life["place"] if life["start"] == "school" else life["reason"] + f" {life['against']}" * (life["start"] == "town"), kin=life["kin"],
                          carries=", ".join([*life["equipment"], f"{odd['name']} ({odd['text']})"]), said=SAID.format(text=text) if text else "", temper=" and ".join(mortal.chance.sample(TEMPERS, 2))) + gm.PLAINLY
    return {**life, "who": models.ask(model, gm.system(land), [question], heat=0.8, shape='root ::= one (" " one)+' + gm.ONE).strip()}
