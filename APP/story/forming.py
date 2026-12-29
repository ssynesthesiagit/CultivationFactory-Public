"""How a Foundation comes to somebody before Heaven's storm gives it its form: it shows itself, somebody says what it is, and it is proved.

From the third level on, what comes up on some ordinary day is now and then a sign in the character's own body (pace). What it is has to be asked for in a town. What
has a name can be proved in one of two errands (standing.take), and a Foundation that has been proved takes its form whole. One that has not takes it with a crack, which
stays in the body until days of treatment have closed it (scars.py). The great ones come to whoever the storm could not shake, and ask for no proof. The texts are in
foundations.md, and what each Foundation is and does stands in the Bible.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

from . import atlas, mortal, scars
from .world import DAY, clock_label

GREAT = ("Legendary", "Mythic")
FROM, GATE = 3, 5  # the level at which something begins to show, and the one that needs a form
MANY, SHOWS, OFFERS = 3, 6, 2  # so many show themselves to one person, one matter in so many is a sign, and so many are there to choose from after the storm for whoever knows of none
HARD = 12  # to find out what it is

SIGN = """Then something happens in {name}'s own body, on an ordinary day in the middle of ordinary business: {sign} Let it happen just so, close up, with other people there who see it. It is over in a breath, and nobody has done it to them. Nobody knows what it is, gives it a name or says what it may be good for; one of them would like to see it again, and another takes a step back. 100 to 140 words, in short paragraphs. Stop before {name}, who is "you", does anything about it."""
ASKED = """({name} spent an hour asking people in {place} who know something about bodies what this may be: {sign} {came} It is {when}. Write whom they went to and what was looked at, pressed or sniffed, and what was said, in the words that such a person would use.)"""
NAMED = "The last of them knows it for what it is: {named} What people say of it: {about} It is still forming, and nothing is sure about it before it has held once in earnest."
UNNAMED = "Nobody knows it. Two of them are quite certain, of two different things, and one of those would like to be paid for it."


@lru_cache(maxsize=1)
def texts() -> tuple[list[str], dict[str, dict]]:
    """What may be the matter with a proof, and for each Foundation how it shows itself, what is said of it, its proofs, what the storm makes of it, and the crack in it."""
    head, *parts = ("\n" + Path(__file__).with_name("foundations.md").read_text(encoding="utf-8")).split("\n## ")
    out = {}
    for part in parts:
        title, *rows = part.strip().splitlines()
        row = {key: [text for word, _, text in (line.partition(": ") for line in rows) if word == key] for key in ("Sign", "Named", "Proof", "Storm", "Crack")}
        proofs = [dict(zip(("title", "place", "hours", "about"), proof.split(" | "))) for proof in row["Proof"]]
        out[title] = {"sign": row["Sign"][0], "named": row["Named"][0], "storm": row["Storm"][0], "crack": row["Crack"][0].split(" | "), "proofs": [proof | {"hours": int(proof["hours"])} for proof in proofs]}
    return re.findall(r"^- (.+)$", head, re.M), out


def _mine(one: dict) -> list[dict]:
    return one["data"].get("forms", [])


def _left(one: dict, form: dict) -> list[dict]:
    """The proofs that have not been tried."""
    return [proof for proof in texts()[1][form["name"]]["proofs"] if proof["title"] not in one["data"].get("served", [])]


def _sign(one: dict, form: dict) -> str:
    return texts()[1][form["name"]]["sign"].format(name=one["name"])


def _crack(one: dict, name: str) -> str:
    """The crack that comes with a Foundation which has not been proved, and what it feels like."""
    return ". ".join(texts()[1][name]["crack"][:2]).format(name=one["name"])


def stirs(one: dict, bodies) -> dict | None:
    """The Foundation that shows itself now, if one does. Nothing new shows while something else still waits for its name or its proof."""
    if not FROM <= one["body"]["level"] < GATE or len(_mine(one)) == MANY or any(not form["proved"] and (not form["named"] or _left(one, form)) for form in _mine(one)) or mortal.chance.random() * SHOWS >= 1:
        return None
    return next((form | {"named": False, "proved": False} for form in bodies.forms(one) if form["grade"] not in GREAT and form["name"] not in [old["name"] for old in _mine(one)]), None)


def told(one: dict, form: dict) -> str:
    return SIGN.format(name=one["name"], sign=_sign(one, form))


def shows(one: dict, form: dict) -> dict:
    one["data"]["forms"] = [*_mine(one), form]
    return {"type": "got", "who": one["id"], "text": "Something is forming in your body, and you have no name for it. It stands under “You”"}


def _town(scene) -> bool:
    """Whether there are people to ask."""
    return bool(atlas.here(scene)) or not atlas.where(scene)


def _ready(scene, form: dict) -> bool:
    """Whoever has asked around for nothing asks again the next day."""
    return form.get("after", 0) <= scene.world.now


def asked(scene, marks: list[dict], _) -> tuple[dict, str]:
    """Go round a town and find out what it is."""
    one = scene.actor
    form, name = next(form for form in _mine(one) if not form["named"]), one["name"]
    scene.on_time(marks, "1 hour")
    roll = mortal.check(one, max(("Medicine", "Cultivation", "Insight"), key=lambda skill: mortal.able(one, skill)[2]), HARD)
    if roll["passed"]:
        form["named"] = True
        marks.append({"type": "got", "who": one["id"], "text": f"It has a name: {form['name']}. What proves it stands under “You”"})
    else:
        form["after"] = scene.world.now + DAY
    came = NAMED.format(named=texts()[1][form["name"]]["named"], about=form["about"]) if roll["passed"] else UNNAMED
    return mortal.staked(roll, "to find out what is forming in them"), ASKED.format(name=name, place=scene.place["name"], sign=_sign(one, form), came=came, when=clock_label(scene.world.now))


def proofs(scene) -> dict[str, dict]:
    """The errands in which the character can prove what is forming in them, where there is a town around them. Every town has such places of its own."""
    one, town = scene.actor, atlas.here(scene).get("title", scene.land["map"]["town"])
    return {proof["title"]: proof | {"place": f"{proof['place']} of {town}", "who": "", "wrongs": texts()[0], "danger": 2, "own": "proof", "what": form["name"]} for form in _mine(one) if form["named"] and not form["proved"] for proof in _left(one, form)} if _mine(one) and _town(scene) else {}


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """What the player's own words may do about it (standing.meant)."""
    ask = {"Ask what is forming in them": ("name", "ask find out healer doctor physician teacher body sign strange happening", "an hour of asking around")} if any(not form["named"] and _ready(scene, form) for form in _mine(scene.actor)) and _town(scene) else {}
    return ask | {title: ("errand", f"{title} {proof['place']} prove proof", f"to prove the {proof['what']}") for title, proof in proofs(scene).items()}


def proven(scene, name: str, done: bool) -> list[dict]:
    """An errand that was to prove it is over."""
    one = scene.actor
    form = next(form for form in _mine(one) if form["name"] == name)
    form["proved"] = done
    if done:
        return [{"type": "got", "text": f"Proved, and it has held: {name}. It will take its form whole"}]
    return [{"type": "gone", "text": f"It has not held: {name}. " + ("There is one more way to prove it" if _left(one, form) else "It can take its form only with a crack")}]


def offered(one: dict, every: list[dict]) -> list[dict]:
    """What can take its form after the storm: a great one for whoever Heaven could not shake, then whatever has shown itself, the proved ones first, and something else for whoever knows of none or of one only."""
    mine = {form["name"]: form["proved"] for form in _mine(one)}
    great = [form for form in every if form["grade"] in GREAT and one["data"].get("open") == 0][:1]
    known = sorted((form for form in every if form["name"] in mine), key=lambda form: not mine[form["name"]])
    others = [form for form in every if form["grade"] not in GREAT and form["name"] not in mine][:max(0, OFFERS - len(known))]
    return [form | {"crack": "" if form in great or mine.get(form["name"]) else _crack(one, form["name"])} for form in [*great, *known, *others]]


def taken(one: dict) -> list[dict]:
    """It has taken its form, and whatever else was forming is gone. What was never proved has a crack in it."""
    form, proved = one["body"]["foundation"], [old["name"] for old in one["data"].pop("forms", []) if old["proved"]]
    if form["grade"] in GREAT or form["name"] in proved:
        return []
    crack, feels, treats = (text.format(name=one["name"]) for text in texts()[1][form["name"]]["crack"])
    return scars.leave(one, "form", 2, name=crack, kind="crack", path="any", touches=["Breakthrough", "Cultivation"], flares="-", feels=feels, treats=treats, worse="What was only there when something touched it is there all day now.")


def storms(one: dict) -> str:
    """What Heaven's storm makes of the Foundation that they stand on, or of the one that has come the furthest in them."""
    form = one["body"]["foundation"] or max(_mine(one), key=lambda form: (form["proved"], form["named"]), default=None)
    return texts()[1][form["name"]]["storm"] if form else ""


def sheet(one: dict) -> list[str]:
    """What the game master has to know."""
    return [f"The {form['name']} is forming in them and {'has held once in earnest' if form['proved'] else 'has not been proved yet'}. {form['about']} It showed itself like this: {_sign(one, form)}" if form["named"] else
            f"Something is forming in their body. Nobody around them knows what it is, and nobody may give it a name before the game does: {_sign(one, form)}" for form in _mine(one)]


def view(scene) -> dict:
    """What the player sees of it."""
    one, there = scene.actor, proofs(scene)
    shown = lambda proof: {key: proof[key] for key in ("title", "place", "hours")} | {"about": (text := proof["about"].format(name=one["name"], mate="whoever comes along"))[:1].upper() + text[1:], "here": proof["title"] in there}
    return {"town": _town(scene), "all": [{"sign": _sign(one, form), "named": form["named"], "proved": form["proved"], "ready": _ready(scene, form),
                                           **({key: form[key] for key in ("name", "about", "saying", "grade", "does")} | {"proofs": [] if form["proved"] else [shown(proof) for proof in _left(one, form)], "crack": _crack(one, form["name"])} if form["named"] else {})}
                                          for form in _mine(one)]}
