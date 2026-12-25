"""The slip that a life begins with, and who the mortal on it is, written by the game master out of the slip and of whatever the player has said about them."""
from __future__ import annotations

from creation.mind import TEMPERS

from . import gm, models, mortal, treasures

CLERK = "You fill in a slip from what a player says about a character. You write down what the words say and make nothing up."
FORM = """A player says who they want to play, somebody who {comes}:
"{text}"

Fill in the slip of this character from the player's words. Write these eight lines and nothing else:
NAME | the name that the player gives them, or none
SEX | woman or man, or none if the words do not tell
AGE | a number that fits the words, also where they only say young or old, or none if they do not tell
TRADE | the one that the words call for, or none if they do not tell: {trades}
FROM | the place they come from, or what kind of place it is, or none if the words do not tell
REASON | why they came for the trial, in one sentence that begins with a verb and has no name in it, like "{reason}", or none if the words do not tell
FAMILY | every relative of theirs that the words tell of, called by their name where the words give one, a short sentence for each, and also if they have none; or none if the words tell of no family
NAMES | the own name of each of these relatives, without title and without the places and houses they belong to, with commas between; or none"""
SHAPE = """root ::= "NAME | " cell "\\nSEX | " ("woman" | "man" | "none") "\\nAGE | " ([1-9] [0-9] | "none") "\\nTRADE | " ({trades} | "none") "\\nFROM | " cell "\\nREASON | " (one | "none") "\\nFAMILY | " (one (" " one)* | "none") "\\nNAMES | " cell
cell ::= [^|\\n]+""" + gm.ONE
WHO = """A player is making the character they will play: somebody who {comes}. On their slip stands: {name}, {sex} of {age}, {trade}, from {home}. {reason} Their family, and there is nobody else: {kin} They carry: {carries}.
{said}
Write who this is, in five or six short sentences, 90 words at most, for the player to read and change. First what one sees of them, and one thing that one sees only from close by. Then how they are with people, and something they always do that comes from their trade or their home. Then what happened to them: the one day that changed their life, and who or what they left behind. Say {they} from the first word on, and never {name}. Every sentence states one plain fact that could be drawn or acted. They are a person with work, habits and people, and nobody special yet. Dice for what is still open, to be shown and never named: {temper}."""
SAID = """
THE PLAYER SAYS ABOUT THEM: "{text}"
All of this is true and all of it is in what you write, in the player's own words wherever they are good.
"""


def drawn(world, region: str, background: str | None = None) -> dict:
    """A mortal drawn at random, with the odd thing that they bring from home."""
    taken = [row["name"] for row in world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")]
    return {**mortal.draw(region, background, taken), "keepsake": treasures.keepsake(world), "start": "trial"}


def _comes(life: dict) -> str:
    sect = mortal.region(life["region"])["sect"]
    return {"trial": f"comes to take the trial of the {sect}", "town": f"came for the trial of the {sect}, will not take it after all, and asks in a low voice for another way to qi",
            "road": f"set out for the trial of the {sect} once and never took it, and who has come by a little qi on the road since and wanders"}[life["start"]]


def _filled(model: dict, life: dict, text: str, world) -> dict:
    """The drawn life as the player's words want it. Another trade brings its own training and gear."""
    land, trades = mortal.region(life["region"]), [row["name"] for row in mortal.backgrounds()]
    question = FORM.format(comes=_comes(life), text=text, trades=", ".join(trades), reason=life["reason"])
    answer = models.ask(model, CLERK, [question], heat=0.3, shape=SHAPE.replace("{trades}", " | ".join(f'"{trade}"' for trade in trades)))
    said = {tag.strip(): value.strip(' "') for tag, _, value in (line.partition("|") for line in answer.splitlines()) if value.strip() != "none"}
    if said.get("TRADE", life["background"]) != life["background"]:
        life = {**drawn(world, life["region"], said["TRADE"]), **{key: life[key] for key in ("name", "hanzi", "meaning", "lean", "age", "keepsake")}}
    if (name := said.get("NAME", "")) and name.lower() in text.lower():  # a name of the model's own would only lose the one on the slip
        life = {**life, "name": name, "hanzi": "", "meaning": ""}
    if "FAMILY" in said:  # a home or a reason that tells of a family of its own gives way to theirs
        fits = mortal.births(life["region"], life["background"])
        life = {**life, "kin": said["FAMILY"], "kin_names": [name.strip() for name in said.get("NAMES", "").split(",") if name],
                **{key: mortal.plain(fits[key]) for key in ("home", "reason") if any(told and one == life[key] for one, *told in fits[key])}}
    return {**life, "lean": {"woman": "f", "man": "m"}.get(said.get("SEX"), life["lean"]), "age": int(said.get("AGE", life["age"])), "home": said.get("FROM", life["home"]), "reason": said.get("REASON", life["reason"])}


def written(model: dict, life: dict, text: str, world) -> dict:
    """The life with ``who`` written out."""
    if text:
        life = _filled(model, life, text, world)
    land, woman, odd = mortal.region(life["region"]), life["lean"] == "f", life["keepsake"]
    question = WHO.format(comes=_comes(life), name=life["name"], sex="a woman" if woman else "a man", they="she" if woman else "he", age=life["age"], trade=life["background"], home=life["home"], reason=life["reason"] + f" {life['against']}" * (life["start"] == "town"), kin=life["kin"],
                          carries=", ".join([*life["equipment"], f"{odd['name']} ({odd['text']})"]), said=SAID.format(text=text) if text else "", temper=" and ".join(mortal.chance.sample(TEMPERS, 2))) + gm.PLAINLY
    return {**life, "who": models.ask(model, gm.system(land), [question], heat=0.8, shape='root ::= one (" " one)+' + gm.ONE).strip()}
