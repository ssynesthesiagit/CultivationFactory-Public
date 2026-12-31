"""The slip that a life begins with, and who the mortal on it is, written by the game master out of the slip and of whatever the player has said about them."""
from __future__ import annotations

from creation.mind import TEMPERS

from . import gm, houses, models, mortal, peoples, pictures, treasures

CLERK = "You fill in a slip from what a player says about a character. You write down what the words say and make nothing up."
TEXT = houses.parts(mortal.REGIONS.parent / "slip.md")
FORM = TEXT["FORM"].rstrip("\n")
SHAPE = """root ::= "NAME | " cell "\\nSEX | " ("woman" | "man" | "none") "\\nAGE | " ("1" [6-9] | [2-9] [0-9] | "none") "\\nTRADE | " ({trades} | "none") "\\nFROM | " cell "\\nREASON | " (one | "none") "\\nFAMILY | " (one (" " one)* | "none") "\\nNAMES | " cell "\\nPEOPLE | " ({peoples} | "none") "\\nSHOWS | " cell "\\nLIKENESS | " ({likenesses} | "none")
cell ::= [^|\\n]+""" + gm.ONE
WHO = TEXT["WHO"].rstrip("\n")
SAID = TEXT["SAID"].rstrip("\n") + "\n"


def drawn(world, region: str, background: str | None = None) -> dict:
    """A mortal drawn at random, with the odd thing that they bring from home."""
    taken = [row["name"] for row in world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")]
    life = mortal.draw(region, background, taken)
    wears = life["equipment"][0] if "remains" in mortal.region(region) else pictures.wears(life["background"])
    return {**life, "wears": wears, "keepsake": treasures.keepsake(world), "start": "trial", "signs": peoples.signs(mortal.chance, mortal.region(region)["key"])}


def _comes(life: dict) -> str:
    land = mortal.region(life["sect"])
    return {"trial": f"comes to take the trial of the {land['sect']}", "town": f"has no power of any kind, wants no {land['order']} over them, and is looking for a way to gain power on their own",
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
    if "FAMILY" in said:
        life = {**life, "kin": said["FAMILY"], "kin_names": [name.strip() for name in said.get("NAMES", "").split(",") if name]}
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
    question = WHO.format(comes=_comes(life), name=life["name"], sex="a woman" if woman else "a man", they="she" if woman else "he", age=life["age"], trade=life["background"], home=life["home"], born=born, tells=tells, length="two or three sentences, plus what the player asked for" if text else "two short sentences, 25 to 40 words", reason=life["place"] if life["start"] == "school" else life["reason"] + f" {life['against']}" * (life["start"] == "town"), kin=life["kin"],
                          carries=", ".join([*life["equipment"], f"{odd['name']} ({odd['text']})"]), said=SAID.format(text=text) if text else "", temper=" and ".join(mortal.chance.sample(TEMPERS, 2)))
    return {**life, "who": models.ask(model, gm.system(land), [question], heat=0.8, shape='root ::= one (" " one)+' + gm.ONE).strip()}
