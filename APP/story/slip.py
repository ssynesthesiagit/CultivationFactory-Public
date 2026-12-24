"""Who a mortal is, written by the game master before the life begins: out of the drawn slip, and out of whatever the player has said about them."""
from __future__ import annotations

from creation.mind import TEMPERS

from . import gm, models, mortal

FORM = """A player says who they want to play, somebody who comes to climb in the trial of the {sect}:
"{text}"

Fill in the slip of this character from the player's words. Write these six lines and nothing else:
NAME | the name that the player gives them, or none
SEX | woman or man, or none if the words do not tell
AGE | a number that fits the words, also where they only say young or old, or none if they do not tell
TRADE | the one that the words call for, or none if they do not tell: {trades}
FROM | the place where they grew up or lived, or none if the words do not tell
REASON | why they climb, in one sentence that begins with a verb and has no name in it, like "{reason}", or none if the words do not tell"""
SHAPE = """root ::= "NAME | " cell "\\nSEX | " ("woman" | "man" | "none") "\\nAGE | " ([1-9] [0-9] | "none") "\\nTRADE | " ({trades} | "none") "\\nFROM | " cell "\\nREASON | " (one | "none")
cell ::= [^|\\n]+""" + gm.ONE
WHO = """A player is making the character they will play: somebody who comes to climb in the trial of the {sect}. On their slip stands: {name}, {sex} of {age}, {trade}, from {home}. {reason} They carry: {carries}.
{said}
Write who this is, in five or six short sentences, 90 words at most, for the player to read and change. First what one sees of them, and one thing that one sees only from close by. Then how they are with people, and something they always do that comes from their trade or their home. Then what happened to them: the one day that changed their life, and who or what they left behind. Say {they} from the first word on, and never {name}. Every sentence states one plain fact that could be drawn or acted. They are a person with work, habits and people, and nobody special yet. Dice for what is still open, to be shown and never named: {temper}."""
SAID = """
THE PLAYER SAYS ABOUT THEM: "{text}"
All of this is true and all of it is in what you write, in the player's own words wherever they are good.
"""


def _filled(model: dict, life: dict, text: str, taken: list[str]) -> dict:
    """The drawn life as the player's words want it. Another trade brings its own training and gear."""
    land, trades = mortal.region(life["region"]), [row["name"] for row in mortal.backgrounds()]
    question = FORM.format(sect=land["sect"], text=text, trades=", ".join(trades), reason=life["reason"])
    answer = models.ask(model, gm.system(land), [question], heat=0.3, shape=SHAPE.replace("{trades}", " | ".join(f'"{trade}"' for trade in trades)))
    said = {tag.strip(): value.strip(' "') for tag, _, value in (line.partition("|") for line in answer.splitlines()) if value.strip() != "none"}
    if said.get("TRADE", life["background"]) != life["background"]:
        life = {**mortal.draw(life["region"], said["TRADE"], taken), **{key: life[key] for key in ("name", "hanzi", "meaning", "lean", "age")}}
    if (name := said.get("NAME", "")) and name.lower() in text.lower():  # a name of the model's own would only lose the one on the slip
        life = {**life, "name": name, "hanzi": "", "meaning": ""}
    return {**life, "lean": {"woman": "f", "man": "m"}.get(said.get("SEX"), life["lean"]), "age": int(said.get("AGE", life["age"])), "home": said.get("FROM", life["home"]), "reason": said.get("REASON", life["reason"])}


def written(model: dict, life: dict, text: str, taken: list[str]) -> dict:
    """The life with ``who`` written out."""
    if text:
        life = _filled(model, life, text, taken)
    land, woman = mortal.region(life["region"]), life["lean"] == "f"
    question = WHO.format(sect=land["sect"], name=life["name"], sex="a woman" if woman else "a man", they="she" if woman else "he", age=life["age"], trade=life["background"], home=life["home"], reason=life["reason"],
                          carries=", ".join(life["equipment"]), said=SAID.format(text=text) if text else "", temper=" and ".join(mortal.chance.sample(TEMPERS, 2))) + gm.PLAINLY
    return {**life, "who": models.ask(model, gm.system(land), [question], heat=0.8, shape='root ::= one (" " one)+' + gm.ONE).strip()}
