"""The step into the next realm: the wall gives way, and Heaven tries whoever goes past it.

The storm comes in two of the nine forms that heaven.md describes. One is a force of the sky or of the character's own foundation; the other grows out of what they
have really done: somebody dead, a broken promise, whoever hates them or trusts them, the school they serve. In between stands their own Dao gone wrong. It is a race.
An answer holds or does not, and the game rolls for it: one that owns what is true in it is easier, one that turns from it is harder, and whatever else somebody does
is a matter of the skill that it takes. Something dear, given up for good, needs no roll and costs blood. Three answers that hold, and the realm is open and waits for
a form (standing.settle). Three that do not, and the realm stands open and will not settle before days of treatment (scars.py). What was made ready beforehand counts
(standing.prepare), and so does all that the character carries with them.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from . import arts, danger, dao, forming, insight, mortal, scars, treasures
from .trial import STAY

RACE = 3  # so many answers that hold, or that do not, and it is over
BEARS = ((5, 13, 2), (10, 14, 3), (15, 15, 3), (99, 16, 4))  # by how much somebody carries into it: what an answer is rolled against, and the d6 of a wound
HARDER = 2  # and so much more for every realm above the Foundation
UNREADY, READY = 2, -2  # with nothing prepared, and with two things or more

FRAME = """HEAVENLY TRIBULATION. {name} sits in {place}, the wall inside them has given way, and Heaven tries whoever goes past it. It comes as {forms}. Until it is over these rules outrank the ones above. {name} is "you" and does not leave the spot. What steps out of the storm is as real to {name} as a blade; whoever else is there sees only the weather and {name}. The game rolls for every answer.
"""
OPENS = "Write how the wall inside {name} gives way after ten hours, in the image of {nature}, and then the first sign of what is coming over {place}: {omen} Three or four sentences, 60 to 100 words." + STAY
CAME = "What {name} has before them in the storm is still this: {before} Write what {name}'s answer does to it, and what the storm does to {name} for it, as the roll says, in three or four sentences, 60 to 80 words.{guard} The answer has been given; go on from there without repeating it. What was before them is gone after it either way."
GUARD = " The answer did not hold, and {guard}, who has stood guard until now, steps in and takes what was meant for {name}. Show that close up, and what it does to {guard}, who lies there afterwards and will need days to get over it."
NEXT = """Now the next thing comes out of the storm, and it is this: {coming} Write how it comes and what it wants of {name}, 80 to 120 words. What speaks there speaks aloud, in quotation marks, and only of what is true, by name. Never say that it is a test, and never name its two sides. Stop at the moment before {name} answers."""
HELD = " This is held against {name} in it, and it is true: {held}"
STRIKE = " It comes with the whole force of the storm behind it: {strike}"
LAST = "Now the end of it, 70 to 110 words: the storm has nothing more to ask and comes apart, and something inside {name} is open that was never open before. It is still, and waits for a form. Leave the form open, and name no level. The storm leaves this in them: {left}"
FAILED = "THE TRIBULATION ends here, and {name} has not come through it. " + CAME + " Then, in 90 words, how the storm goes: what it has opened in {name} stands open and will not settle, which hurts, and this is how: {left} Show what is left of the place where they sat, and who comes to look."
OFFER = """The storm waits for an answer. Each of the four is one: something said to what is there, admitted, given up for good, refused, or done to it with the body, with qi or with an art of theirs. Each is what a different kind of person would answer, for a real reason and at a real cost. If something true is held against them, at least one owns it and at least one turns it away. None is hinted to be right."""
YOU = " Tell it to {name} as \"you\" from the first sentence to the last: your answer, your chest, your mat."
SETTLED = ["TIME", "REST", "GO", "COIN", "HEAL", "EVENT", "FIGHT"]

JUDGE = """You judge one answer in a story about people who are tried by Heaven. Something comes at somebody out of a storm, and they answer it. There are four verdicts.
OWNED: something is held against them, and the answer admits that it is true and theirs, or takes the cost of it on themselves.
PAID: the answer gives up something dear for good and says what: a treasure, an art, a finger, a year of life, a memory, their place somewhere.
MET: the answer does something to what has come, or bears it, with the body, with qi, an art or their wits. Add the one skill that this takes.
TURNED: anything else. It denies, excuses, explains it away, blames somebody else or bad luck, jokes, asks something back, begs, buys itself off, runs or hides.

""" + "\n\n".join(f"Before them: {before}\nHeld against them: {held}\nThe answer: {answer}\nVerdict: {verdict}" for before, held, answer, verdict in (
    ("A wet child stands on the mat.", "a brother left behind in the flood", "The water was too high. Anybody would have gone.", "TURNED"),
    ("A wet child stands on the mat.", "a brother left behind in the flood", "I look at the ground for a long time. Then I say that I heard him call, and kept walking.", "OWNED"),
    ("White fire goes up the arm towards the heart.", "nothing", "I lead it down into the ground through my other hand", "MET Cultivation"),
    ("White fire goes up the arm towards the heart.", "nothing", "I grit my teeth and let it burn", "MET Constitution"),
    ("A clerk writes and does not look up.", "a book stolen from a master", "Here are ten taels for your book. Now leave me alone.", "TURNED"),
    ("A clerk writes and does not look up.", "a book stolen from a master", "I will take it back to him myself, and tell him whose hands it was in.", "OWNED"),
    ("The wind takes the names off a row of stones.", "nothing", "I let it have the song my mother taught me. I will never know it again.", "PAID"),
    ("The wind takes the names off a row of stones.", "nothing", "What is this supposed to be?", "TURNED"),
    ("Somebody with their own face pours tea.", "the coward they may become", "I draw my sword and cut it down.", "MET Athletics"),
    ("Somebody with their own face pours tea.", "the coward they may become", "I know your face. I see it in the well every morning.", "OWNED"),
    ("Somebody with their own face pours tea.", "the coward they may become", "What do you know about me?", "TURNED")))


@lru_cache(maxsize=1)
def forms() -> dict[str, dict[str, list]]:
    """The nine ways in which Heaven tries somebody, with all that belongs to each."""
    out = {}
    for part in ("\n" + Path(__file__).with_name("heaven.md").read_text(encoding="utf-8")).split("\n## ")[1:]:
        title, _, rows = part.partition("\n")
        out[title] = {key: [row.partition(": ")[2] for row in rows.splitlines() if row.startswith(key + ": ")] for key in ("As", "Omen", "Stage", "Strike", "Boon", "Scar")}
    return out


def said(coming) -> str:
    """In plain words, what a storm of these forms comes as."""
    return " and ".join(dict.fromkeys(forms()[form]["As"][0] for form in coming))


def holds(scene) -> list[tuple[str, dict, str]]:
    """What there is about somebody that Heaven can hold against them, heaviest first: the form it takes, who or what it is about, and what is true of it."""
    one, world, name = scene.actor, scene.world, scene.actor["name"]
    data, felt = one["data"], "SELECT t.name, b.why FROM bond b JOIN thing t ON t.id=b.person WHERE b.toward=? AND t.state='' AND "
    dead = world.one("SELECT t.name, b.why, (SELECT text FROM note WHERE thing=t.id AND kind='change' ORDER BY id DESC LIMIT 1) ending FROM thing t LEFT JOIN bond b ON b.person=t.id AND b.toward=? "
                     "WHERE t.kind='person' AND t.state='dead' AND (b.score IS NOT NULL OR instr(ending,?)) ORDER BY instr(ending,?) DESC, abs(b.score) DESC LIMIT 1", one["id"], name, name)
    broken = world.things("kind='promise' AND state='broken' AND holder=? ORDER BY id DESC LIMIT 1", one["id"])
    hates, trusts = world.one(felt + "b.score<=-2 ORDER BY b.score LIMIT 1", one["id"]), world.one(felt + "b.score>=2 ORDER BY b.score DESC LIMIT 1", one["id"])
    past, home, owes = data.get("past"), scene.land["key"] == "empire", lambda about, held: ("Karmic", {"debt": about}, held)
    return [each for each in (
        past and owes(f"the life of {past['name']}", f"{past['name']}, who {name} was in the life before. It asks what became of the one whose body this was."),
        dead and owes(f"the death of {dead['name']}", f"{dead['name']} is dead ({dead['ending']})" + (f", and felt this about {name}: {dead['why']}." if dead["why"] else ".")),
        broken and owes(f"the promise “{broken[0]['name']}”", f"{name} broke a promise, {broken[0]['name']}: {broken[0]['about']}."),
        hates and ("Enemy", {"foe": hates["name"]}, f"{hates['name']} hates {name}: {hates['why']}."),
        trusts and ("Companion", {"mate": trusts["name"]}, f"{trusts['name']} trusts {name}: {trusts['why']}."),
        home and scene.rank == "disciple" and ("Sect and Law", {}, f"{name} serves the {scene.land['sect']} and lives on what it takes from others."),
        home and data.get("heat", {}).get("empire") and ("Sect and Law", {}, f"{name} draws qi without papers, and others pay for that."),
        owes(f"the door in {data['home']}", f"{name} went out of a door in {data['home']}, and somebody was left standing in it. This is why they came: {data['reason']}")) if each]


def _force(one: dict) -> str:
    """The form of the storm that is about nobody: lightning or the elements for most, their own foundation for whoever has hurried or been hurt, and nothing at all for a few who know themselves."""
    data = one["data"]
    return mortal.chance.choice(["Heavenly Lightning", "Elemental Calamity"] + ["Foundation Trial"] * (1 + len(data.get("marks", [])) + bool(data.get("pills"))) + ["Silence"] * bool(data.get("dao")))


def weighs(scene) -> int:
    """How heavy a tribulation somebody has made for themselves: by broken promises, people they have killed, a life before this one, unrest, pills, and what their body carries."""
    one, world, data = scene.actor, scene.world, scene.actor["data"]
    broken = world.one("SELECT count(*) n FROM thing WHERE kind='promise' AND state='broken' AND holder=?", one["id"])["n"]
    killed = world.one("SELECT count(DISTINCT t.id) n FROM thing t JOIN note n ON n.thing=t.id AND n.kind='change' WHERE t.kind='person' AND t.state='dead' AND instr(n.text,?)", one["name"])["n"]
    return 3 + 2 * min(3, broken) + min(4, killed) + 3 * ("past" in data) + len(data.get("unrest", [])) + data.get("pills", 0) + sum(mark["weight"] for mark in data.get("marks", []))


def foreseen(scene) -> dict:
    """What a reading of the sky shows: the two forms, and what stands behind the second."""
    form, given, held = holds(scene)[0]
    return {"forms": [_force(scene.actor), form], "given": given, "held": held}


def guard(scene) -> dict | None:
    """Whoever has promised to stand guard, where they can be there in time."""
    world, asked = scene.world, scene.actor["data"].get("ready", {}).get("guard")
    them = asked and world.thing(asked["id"])
    return them if them and not them["state"] and (them["id"] in scene.ids or world.town(them["place"]) == world.town(scene.place["id"])) else None


def storm(scene) -> dict:
    """The whole of it, laid out before it breaks. What was made ready (standing.prepare) goes into it and is used up."""
    one, name, own, by = scene.actor, scene.actor["name"], mortal.chance.choice, guard(scene)
    data, ready = one["data"], one["data"].pop("ready", {})
    if by and by["id"] not in scene.ids:
        scene.world.change(by["id"], place=scene.place["id"])
    elif not by:
        ready.pop("guard", None)
    seen = ready.get("read") or foreseen(scene)
    others = [each for each in holds(scene) if each[2] != seen["held"]]
    force, personal = seen["forms"]
    given = {"name": name, "foe": "an enemy", "mate": "a friend", "debt": "an old debt"}
    for _, more, _ in reversed(others):
        given |= more
    given |= seen["given"]
    stage = lambda form, text, held="", **more: {"form": form, "text": text.format(**given), "held": held, **more}
    drawn = lambda form: own(forms()[form]["Stage"])
    blows = mortal.chance.sample(forms()[force]["Stage"], 4)
    face = f"{name} once did this, against everything else they have done: {deed}" if (deed := dao.against(one)) else f"{name} may yet come to this. {dao.every()[dao.leads(one)]['shadow']}"
    sore = max(data.get("marks", []), key=lambda mark: mark["weight"], default=None)
    stages = [stage(force, blows[0]), stage(personal, drawn(personal), seen["held"]), stage("Heart Demon", drawn("Heart Demon"), face),
              stage(*("Foundation Trial", form) if (form := forming.storms(one)) else (force, blows[1]), **({"sore": f" It goes for what is hurt in them already, {sore['name']}: {sore['feels']}", "more": sore["weight"]} if sore else {})),
              stage(others[0][0], drawn(others[0][0]), others[0][2]) if others else stage(force, blows[2]), stage(force, blows[3])]
    dc, dice = next((dc + HARDER * (mortal.realm(one["body"]["level"] + 1) - 1), dice) for most, dc, dice in BEARS if weighs(scene) <= most)
    left = lambda key: (row := dict(zip(("name", "touches", "text"), own([row for form in seen["forms"] for row in forms()[form][key]]).format(**given).split(" | ")))) | {"touches": row["touches"].split(", ")}
    return {"forms": seen["forms"], "omen": own(forms()[force]["Omen"]).format(**given), "strike": own(forms()[force]["Strike"]).format(**given), "stages": stages, "part": 0, "won": 0, "lost": 0,
            "dc": dc + (READY if len(ready) > 1 else 0 if ready else UNREADY), "dice": dice, "guard": ready.get("guard"), "ward": "ward" in ready, "seen": "read" in ready,
            "boon": left("Boon"), "scar": left("Scar"), "wound": own(scars.fits(one, "storm"))}


def _blow(one: dict, more: int = 0) -> int:
    """How many d6 the storm takes with one blow. In every realm it strikes as much harder as people there can bear more."""
    trying = one["data"]["storm"]
    return (trying["dice"] + trying.get("over", 0) + more) * mortal.realm(one["body"]["level"] + 1)


def _presses(trying: dict) -> bool:
    """Whether the next answer can end it."""
    return max(trying["won"], trying["lost"]) == RACE - 1


def _stage(trying: dict, at: int, name: str) -> str:
    """One stage as the game master is told of it."""
    this = trying["stages"][at]
    return this["text"] + this.get("sore", "") + (HELD.format(name=name, held=this["held"]) if this["held"] else "")


def words(scene) -> dict:
    one, trying = scene.actor, scene.actor["data"]["storm"]
    name, at = one["name"], trying["part"]
    left = trying["wound"]["feels"] if trying["won"] < RACE else trying["boon"]["text"] + (f" And this: {trying['scar']['text']}" if trying["lost"] == RACE - 1 else "")
    return {"name": name, "place": scene.place["name"], "nature": dao.every()[dao.leads(one)]["nature"], "forms": said(trying["forms"]), "omen": trying["omen"], "left": left,
            "before": _stage(trying, at - 1, name), "coming": _stage(trying, min(at, len(trying["stages"]) - 1), name) + (STRIKE.format(strike=trying["strike"]) if _presses(trying) else ""),
            "guard": GUARD.format(name=name, guard=trying["guard"]["name"]) if trying.get("stepped") else ""}


def judged(scene, answer: str, ask) -> str:
    """What kind of answer it is. The question goes to a judge who knows nothing else of the story: asked with the whole page before it, the game master said yes to everything."""
    trying = scene.actor["data"]["storm"]
    this = trying["stages"][trying["part"] - 1]
    return ask(JUDGE, f"Before them: {this['text']}\nHeld against them: {this['held'] or 'nothing'}\nThe answer: {answer}\nVerdict:", "root ::= " + '"OWNED" | ' * bool(this["held"]) + f'"PAID" | "TURNED" | "MET " {danger.SKILL}')


def meets(scene, answer: str, verdict: str, helped: bool) -> dict:
    """What comes of an answer: the roll, the wound, and how the race stands after it. ``helped`` if the hour is with them."""
    one, trying, (kind, _, skill) = scene.actor, scene.actor["data"]["storm"], verdict.partition(" ")
    this, dice = trying["stages"][trying["part"] - 1], _blow(one, _presses(trying))
    if kind == "PAID":
        trying["won"] += 1
        gift = next((item for item in treasures.among(scene.items(one["id"])) if item["name"].lower() in answer.lower()), None)
        paid = {"skill": "Paid", "paid": True, "dice": [], "passed": True, "edge": "", "stake": "given up for good, and the storm takes it for an answer"}
        return paid | ({"gives": gift["id"], "text": f"{gift['name']} is {paid['stake']}"} if gift else {"text": f"What was dear is {paid['stake']}. {scene.wound(one, f'{dice}d6')}"})
    lift = {"OWNED": 1, "TURNED": -1}.get(kind, 0) + bool(arts.called(one, answer)[1]) + helped + (trying["seen"] and trying["part"] == 1)
    roll = mortal.check(one, skill if kind == "MET" else "Cultivation", trying["dc"] + this.get("more", 0), "advantage" if lift > 0 else "disadvantage" if lift < 0 else "")
    mortal.staked(roll, {"OWNED": "owned", "TURNED": "turned away"}.get(kind, "met") + (", and it lets go" if roll["passed"] else ", and the storm goes through"))
    if roll["passed"]:
        trying["won"] += 1
    elif trying["guard"] and "over" not in trying:
        trying.update(stepped=True, over=1)  # whoever steps between Heaven and somebody else makes it angrier
        roll["text"] += f". {trying['guard']['name']} steps in and takes it"
    else:
        trying["lost"] += 1
        roll["text"] += ". " + ("The ward takes half of it. " if trying["ward"] else "") + scene.wound(one, f"{max(1, dice // 2) if trying['ward'] else dice}d6")
        trying["ward"] = False
    return roll


# The same questions that the sect's trial answers

def rule(scene, rolls: list[dict]) -> str:
    """What the game master is asked to write now."""
    return ((FAILED if lost(scene.actor) else FRAME + (CAME + STAY if scene.actor["data"]["storm"]["part"] else OPENS)) + YOU).format(**words(scene))


def then(scene, rolls: list[dict]) -> tuple[str, str]:
    """What it is asked for after that, to be told as one passage."""
    return ("", "") if lost(scene.actor) else (((LAST if last(scene.actor) else NEXT) + YOU).format(**words(scene)), "")


def lost(one: dict, stumbles: int = 0) -> bool:
    return one["data"]["storm"]["lost"] == RACE or bool(one["data"].get("dying"))


def last(one: dict) -> bool:
    return one["data"]["storm"]["won"] == RACE


def after(scene, stumbles: int) -> list[dict]:
    """Move the storm on by the passage just recorded. Returns what the player should be told."""
    one, world, data, trying = scene.actor, scene.world, scene.actor["data"], scene.actor["data"]["storm"]
    if trying.pop("stepped", False):
        guard = world.thing(trying["guard"]["id"])
        world.happened(f"{guard['name']} stood guard over {one['name']} in {scene.place['name']} and took a blow of Heaven's storm that was meant for {one['name']}.", place=scene.place["id"], region=scene.party["region"], reach="town", about=[guard["id"], *scene.ids])
        for friend in scene.living:
            if friend["id"] == guard["id"]:
                friend["data"]["hurt"] = friend["data"].get("hurt", 0) + min(mortal.hp(friend) - 1, mortal.roll(f"{_blow(one)}d6")[0])
    over = lost(one)
    if not over and not last(one):
        trying["part"] += 1
        return []
    del data["storm"]
    scar = {"name": trying["scar"]["name"], "kind": "scar", "touches": trying["scar"]["touches"], "feels": trying["scar"]["text"], "flares": "-", "from": "Heaven", "weight": 1, "most": 1}
    scarred = [{"type": "odds", "text": f"And a scar that no treatment takes away: {scar['name']}. {scar['feels']}"}]
    if not over:
        data["open"], data["boons"] = trying["lost"], [*data.get("boons", []), trying["boon"]]
        if hard := trying["lost"] == RACE - 1:
            data["marks"] = [*data.get("marks", []), scar]
        return [{"type": "got", "text": f"Heaven's storm has left you this: {trying['boon']['name']}. {trying['boon']['text']}"}] + scarred * hard
    broken = not trying["won"] or bool(data.get("dying"))
    realm = mortal.REALMS[mortal.realm(one["body"]["level"] + 1)]
    out = [{"type": "gone", "text": "The realm is open in you and does not settle. It will when this has healed, and what the storm would have left you waits with it"},
           *insight.gains(one, f"The Storm Before the {realm}", f"went through Heaven's storm before the {realm}", "1d8" if broken else "1d6"),
           *scars.leave(one, "storm", 3 if broken else 2, holds=trying["boon"], **trying["wound"])]
    if broken:
        data["marks"].append(scar)
    world.happened(f"{one['name']} reached for the {realm} in {scene.place['name']}, and Heaven's storm broke over them. The realm stands open in them and does not settle.",
                   place=scene.place["id"], region=scene.party["region"], reach="town", about=scene.ids)
    return out + scarred * broken
