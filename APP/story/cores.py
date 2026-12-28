"""A Core that forms in somebody who should have died.

A Demonic Core: a breakthrough goes as wrong as it can, and the body lives by closing around the one thing that it will not let go of. A Tennin Core: somebody has
given themselves up for another and gone down for it, and what they gave turns outward, in that moment or when they next fail at the wall before a level. Chance
alone decides, on a die that nobody hears of, and neither is ever held out to anybody. Nobody has more than one: a Demonic Core can turn into that of a Tennin where
it is, and never the other way. What a Core does is the Bible's (chapter 17, creatures/imprints.json), and a game master matches it with what has happened. It stands
in one["data"]["core"] from then on, and on the character's sheet (Bodies.bears), so fights have it too.
"""
from __future__ import annotations

from creatures import beast

from . import dao, mortal

DEMONIC, TENNIN = "demonic", "tennin"
NAMES = {DEMONIC: "Demonic Core", TENNIN: "Tennin Core"}

GAVE = """Somebody in a story has just gone down, dying or dead. You read what led to it and judge one thing: did they give themselves up for somebody else?
It is YES only if all of this is there. Somebody else would have died or come to grave harm. They themselves could have kept out of it, and stepped in for that one's sake. They asked and hoped for nothing in return: no pay, no glory, no revenge, no order that they had to follow. After YES say in one sentence, beginning with their name, what they gave and for whom.
Anything else is NO: they were attacked and fought back, they went after somebody, they did their duty for pay, they wanted to win, they were careless.

""" + "\n\n".join(f"What happened: {what}\nDid {name} give themselves up for somebody else? {said}" for what, name, said in (
    ("The rope over the gorge frays, and it bears one. Old Hu and Shen Lan both hang on it. > Shen Lan: I let go. (The fall does 9 damage. Shen Lan is dying.)", "Shen Lan", "YES Shen Lan let go of the rope so that it would hold for Old Hu."),
    ("Han Bo has waited in the lane and draws his knife. > Kuro: I hit him before he hits me. (Kuro takes 8 damage and is dying.)", "Kuro", "NO"),
    ("Two men drag the ferry girl to the water. They have not seen Batu behind the reeds. > Batu: I run at them and shout for her to get away. (Batu takes 11 damage and is killed.)", "Batu", "YES Batu left a safe hiding place and drew two killers away from the ferry girl."),
    ("The steward pays forty taels to whoever holds the bridge. > Mei Ruo: I hold it, and the forty are mine. (Mei Ruo is dying.)", "Mei Ruo", "NO"),
    ("The powder house burns, and the smith's boy is in it. > Ishana: I go in after him and push him out through the window. (The roof comes down on Ishana, who is dying.)", "Ishana", "YES Ishana went into the burning powder house and got the smith's boy out before themselves.")))
ROWS = {kind: {f"{row}.{cell}": f"{held['cue']}. {own['name']}: {own['rule']}" for row, held in beast.ROWS.items() if held["core"] == kind for cell, own in held["cells"].items()} for kind in NAMES}
PICK = """A Core is forming in somebody. It lets one miracle happen again and again, and which one it is grows out of what has happened to them. You read what has happened and a list, and choose the one row that fits it best: the place, the weather, their Way and their life count, and the row must make sense for a human body without claws, gills or wings.
{answer}

The rows:
"""
ANSWERS = {TENNIN: "Answer with the key of the row and nothing else.", DEMONIC: """In that moment there was one thing that they could not bear to lose and would not let go of. Say first what it was, in five to twelve words: a thing, a place, a sound, somebody's hand, out of what you have read and as something that one can see or hear. Call everybody they, never he or she. Then a bar, and the key of the row. The row says nothing about the thing, so do not use its words.
For example: the lamp that still burned in their mother's window | sun.hush
Or: their brother's hand on the other end of the rope | net.slip
Or: the hoofbeats of the grey mare coming home at night | hoof.brace"""}
HOLDS = {kind: PICK.format(answer=answer) + "\n".join(f"{key} | {row}" for key, row in ROWS[kind].items()) for kind, answer in ANSWERS.items()}

BREAKS = """it went as wrong as it can. The whole passage is this one moment. What {name} had gathered turns round inside them and should kill them: write it in the image of {tested}, up close, until the heart stands still. Then the one thing that their body will not let go of: {held}. The current closes around that and sets as hard as a stone, below the breastbone, and the heart beats again. They live, hardly, and the level is as far away as before. Last comes the first sign that something hard and strange sits in them now and will stay. Nobody there has a name for it or knows what it is"""
TURNS = """it went as wrong as it can. The whole passage is this one moment. What {name} had gathered begins to tear them open and should kill them: write it in the image of {tested}, up close. But once before {gave} That was never paid back, and nobody was asked for it, and now it answers: the current, on its way out, finds that one moment, opens outward like a hand, and hurts no more. {heart}, and below the breastbone something is hard, pale and warm that was not there before. The level is as far away as before. Last comes the first small thing about somebody else there that {name} notices now and never did before. Nobody there has a name for it or knows what it is"""
SAVED = """It should have been the end of {name}. {gave} Now that nothing can take it back, what they gave does not run out of them: it turns outward, and sets as a hard, pale, warm knot below the breastbone. {heart}. Whoever {name} did it for is out of danger, and whoever did this to them stands there and does not strike again. {name} lives, with 1 HP, and the knot will stay."""
TELLS = " The last paragraph belongs to {name} alone and is the most important one: what should have been the end, how what they gave turns into something warm and hard below the breastbone, from what {name} feels and what the others see, and how whoever {name} did it for feels its warmth. Nobody there has a name for it or knows what it is."
HEARTS = {"": "The heart beats on", DEMONIC: "The stone that they carried until now turns inside out with it and is gone, with its hunger and all that it could do. The heart beats on"}

KNOWN = {
    DEMONIC: """{name} carries a Demonic Core, a stone below the breastbone. {formed} {does} They feel where the nearest thing is that it can feed on, and whether what comes at them is food. It gives them no qi and no level, it has nothing to do with devils and their arts, and to take it out would kill them. By the word that people use they are a demon now, though nobody sees it from outside; whoever reads a pulse feels it, and a talisman against demons turns red beside them. In the Empire hunters and clerks come for whoever is found out. In Jambudvipa a demon is a neighbour who pays taxes.""",
    TENNIN: """{name} carries a Tennin Core, a hard, pale, warm knot below the breastbone. {formed} {does} They know who near them is in danger or dying, and can give of their own life to others by touch. It gives them no qi and no level, and to take it out would kill them. In Yamato people call somebody like that a Tennin, look after them and expect them to stand between the village and the sea. Elsewhere hardly anybody has a word for it, and some take them for a spirit."""}


SLEEPS = " But {name} has no qi yet, and until it wakes the Core sleeps: it does none of this, and {name} feels it as one feels a pebble in a shoe, and is hungry when what it feeds on is near."


def nature(one: dict) -> str:
    """Which kind of Core they carry, if they do."""
    return beast.kind_of_core(one["data"].get("core", {}).get("id")) or ""


def _does(key: str) -> str:
    """The one thing that this Core does, as the Bible prints it."""
    own = beast.imprint(*key.split("."))
    feeds = f"It feeds on this: {own['link'][0].lower()}{own['link'][1:]}" if own["core"] == DEMONIC else own["link"]
    return f"{own['name']}: {own['rule']} {feeds} {own['limit']}"


def _forms(scene, one: dict, kind: str, what: str, ask) -> dict:
    """The Core that fits what has happened to them. The body lives by it, with a single hit point."""
    keys, thing = " | ".join(f'"{key}"' for key in ROWS[kind]), "[A-Za-z] [A-Za-z ,'-]{12,100} \" | \" " if kind == DEMONIC else ""
    held, _, key = ask(HOLDS[kind], f"{what}\n{'What they would not let go of, and the row' if thing else 'The row'}:", f"root ::= {thing}({keys})").rpartition(" | ")
    core = {"id": key if key in ROWS[kind] else mortal.chance.choice([*ROWS[kind]])} | ({"held": held.strip(" .") or "the next breath"} if thing else {})
    mortal.heal(one, 0)
    one["data"].update(core=core, hurt=one["body"]["hp"] - 1)
    scene.formed = one["id"]
    return core


def _told(one: dict, core: dict) -> dict:
    """What the player reads at the moment that it forms."""
    kind = nature(one)
    return {"type": "done" if kind == TENNIN else "odds", "text": f"You should have died. There is a {NAMES[kind]} in you now, and it stays: {_does(core['id'])}", "who": one["id"]}


def saved(scene, marks: list[dict], how: str, ask) -> str:
    """The character has just gone down. If they gave themselves up for somebody else, it may be answered at once; if not, it is kept until they next fail at a wall.
    ``how`` is what they did and what came of it. Returns what the game master is told on top of it."""
    one = scene.actor
    if not scene.fell or nature(one) == TENNIN:
        return ""
    before = "\n".join(scene.said(line) for line in [line for line in scene.lines if line["kind"] in ("you", "gm")][-3:])
    gave = ask(GAVE, f"What happened: {before}\n{how}\nDid {one['name']} give themselves up for somebody else?", 'root ::= "NO" | "YES " [A-Z] [^\\n]{15,200}').partition("YES ")[2].strip()
    if not gave:
        return ""
    if mortal.chance.randint(1, 20) < 20:
        one["data"]["gave"] = gave
        return ""
    heart, scene.fell = HEARTS[nature(one)], ""
    core = _forms(scene, one, TENNIN, f"{before}\n{how}\n{gave}", ask) | {"gave": gave}
    one["data"]["core"] = core
    marks.append(_told(one, core))
    return SAVED.format(name=one["name"], gave=gave, heart=heart)


def breaks(scene, marks: list[dict], roll: dict, severe: bool, ask) -> str:
    """An attempt at a level has failed. Returns what came of it instead of a common failure: for somebody who once gave themselves up, one time in twenty, and where a
    bad fall was a 1 on the die, one time in twenty as well, the Core that keeps them alive. "" for all the others."""
    one, way = scene.actor, dao.every()[dao.leads(scene.actor)]
    was, gave = nature(one), one["data"].pop("gave", "")
    kind = TENNIN if gave and was != TENNIN and mortal.chance.randint(1, 20) == 20 else DEMONIC if severe and roll["kept"] == 1 and not was and mortal.chance.randint(1, 20) == 1 else ""
    if not kind:
        return ""
    against = dao.against(one)
    what = gave or f"{one['name']}, {one['data']['background']} from {one['data']['home']}, sat in {scene.place['name']} and tried to reach the next level on the Way of {way['nature']}. It nearly killed them. Why they once left home: {one['data']['reason']}" + (f" What stands against them: {against}." if against else "") + "".join(f" They once {each['from']}." for each in one["data"].get("light", [])[-2:])
    core = _forms(scene, one, kind, what, ask) | ({"gave": gave} if gave and kind == TENNIN else {})
    one["data"]["core"] = core
    marks.append(_told(one, core))
    return (TURNS if kind == TENNIN else BREAKS).format(name=one["name"], tested=way["tested"], gave=gave, held=core.get("held"), heart=HEARTS[was])


def sheet(one: dict) -> list[str]:
    """What the game master has to know of it."""
    core = one["data"].get("core")
    if not core:
        return []
    formed = f"It formed because {core['gave']}" if "gave" in core else f"It formed when a breakthrough should have killed them and they would not let go of this: {core['held']}." if "held" in core else "They were born with it, a child of a demon house."
    return [KNOWN[nature(one)].format(name=one["name"], formed=formed, does=_does(core["id"])) + SLEEPS.format(name=one["name"]) * (not one["body"]["level"])]


def view(one: dict) -> dict | None:
    """What the player reads of it: what it does alone, and what all of its kind do."""
    if not (core := one["data"].get("core")):
        return None
    kind, has, (name, _, text) = nature(one), one["body"], _does(core["id"]).partition(": ")
    return {"kind": NAMES[kind], "name": name, "text": text, "action": beast.imprint(*core["id"].split("."))["action"], "sleeps": not has["level"],
            "from": core.get("gave") or (f"A breakthrough should have killed you, and you held on to this: {core['held']}." if "held" in core else "You were born with it, a child of a demon house."),
            "shares": [{"name": each, "text": does} for each, does in beast.core_features(kind, has["pb"], has["die"], has["scores"]["CON"]).items()]}
