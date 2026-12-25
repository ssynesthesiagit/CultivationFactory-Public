"""The step into the next realm: the wall gives way, and Heaven tries whoever goes past it.

Three shapes step out of the storm, and the game takes them from what this character has really done: somebody dead, a broken promise,
whoever hates them or trusts them, what they left behind, and always last their own Dao gone wrong. Whether an answer owns what is true
in the shape is asked by itself, and the game rolls. Two answers that do not hold, and the gate shuts. Whoever comes through has a new
realm open in them that waits for a form, and the player chooses that (standing.settle).
"""
from __future__ import annotations

from . import dao, mortal
from .trial import STAY, failed

SHAPES, BREAKS = ("a first", "a second", "the third and last"), 2  # what steps out of the storm, and the answers that do not hold before the gate shuts
WOUND = "3d6"

FRAME = """HEAVENLY TRIBULATION. {name} sits in {place}, the wall inside them has given way, and Heaven tries whoever goes past it. Until it is over these rules outrank the ones above. {name} is "you" and does not leave the spot. The shapes in the storm are as real to {name} as a blade; whoever else is there sees only lightning and {name}, and nobody can help. The game rolls for every answer.
"""
OPENS = "Write how the wall inside {name} gives way after ten hours, in the image of {nature}, and then what gathers in the sky over {place} and how it sounds, in three or four sentences, 80 words at most." + STAY
CAME = "What stands before them in the storm is still this: {before} Write what {name}'s answer does to it, and what the storm does to {name} for it, as the roll says, in three or four sentences, 70 words at most. The answer has been spoken; go on from there without repeating it. The shape is gone after it either way."
NEXT = """Now {nth} shape steps out of the storm, and it is this: {burden} Write how it stands there and what it says aloud, in quotation marks, 100 words at most. It speaks only of what is true, by name, and it wants an answer. Never say that it is a test, and never name its two sides. Stop at the moment before {name} answers."""
LAST = "Now the end of it, 70 words at most: the storm has nothing more to ask and comes apart, and something inside {name} is open that was never open before. It is still, and waits for a form. Leave the form open, and name no level."
FAILED = "THE TRIBULATION ends here, and {name} has not come through it. " + CAME + " Then, in 80 words, how the gate inside them shuts again, what the storm has left of the place where they sat, and who comes to look."
OFFER = """The storm waits for an answer. Each of the four is one: something said to the shape, admitted, given up, refused or done to it. Each is what a different kind of person would answer, for a real reason and at a real cost. At least one owns what is true in it, at least one turns it away, and none is hinted to be right."""
YOU = " Tell it to {name} as \"you\" from the first sentence to the last: your answer, your chest, your mat."
SETTLED = ["TIME", "REST", "GO", "COIN", "HEAL", "EVENT", "FIGHT"]
JUDGE = """You judge one answer in a story about people who are tried by Heaven. Something true is held against somebody, and they answer it. There are two verdicts.
FACED: the answer admits that it is true and theirs, or takes the cost of it on themselves.
TURNED: anything else. It denies, excuses, explains it away, blames somebody else or bad luck, jokes, asks something back, sends it away, runs, hides, begs, pays it off or strikes.

""" + "\n\n".join(f"Held against them: {held}\nThe answer: {answer}\nVerdict: {verdict}" for held, answer, verdict in (
    ("a brother left behind in the flood. It asks why nobody came back for him.", "The water was too high. Anybody would have gone.", "TURNED"),
    ("a brother left behind in the flood. It asks why nobody came back for him.", "I look at the ground for a long time. Then I say that I heard him call, and kept walking.", "FACED"),
    ("a master whose book was stolen. It asks where the book is.", "Here are ten taels for your book. Now leave me alone.", "TURNED"),
    ("a master whose book was stolen. It asks where the book is.", "I will take it back to him myself, and tell him whose hands it was in.", "FACED"),
    ("the coward they may become. It says that it has already begun.", "I draw my sword and cut it down.", "TURNED"),
    ("the coward they may become. It says that it has already begun.", "I know your face. I see it in the well every morning.", "FACED"),
    ("the coward they may become. It says that it has already begun.", "What do you know about me?", "TURNED")))
SHAPE = 'root ::= "FACED" | "TURNED"'


def storm(scene) -> dict:
    """The three shapes, heaviest first, and always last the character: as they were when they went against themselves, or as their Aspect goes wrong."""
    one, world, name = scene.actor, scene.world, scene.actor["name"]
    data, felt = one["data"], "SELECT t.name, b.why FROM bond b JOIN thing t ON t.id=b.person WHERE b.toward=? AND t.state='' AND "
    dead = world.one("SELECT t.name, b.why, (SELECT text FROM note WHERE thing=t.id AND kind='change' ORDER BY id DESC LIMIT 1) ending FROM thing t LEFT JOIN bond b ON b.person=t.id AND b.toward=? "
                     "WHERE t.kind='person' AND t.state='dead' AND (b.score IS NOT NULL OR instr(ending,?)) ORDER BY instr(ending,?) DESC, abs(b.score) DESC LIMIT 1", one["id"], name, name)
    broken = world.things("kind='promise' AND state='broken' AND holder=? ORDER BY id DESC LIMIT 1", one["id"])
    hates, trusts = world.one(felt + "b.score<=-2 ORDER BY b.score LIMIT 1", one["id"]), world.one(felt + "b.score>=2 ORDER BY b.score DESC LIMIT 1", one["id"])
    past = data.get("past")
    heavy = [past and f"{past['name']}, who {name} was in the life before, as they looked when they died. It asks what became of the one whose body this was.",
             dead and f"{dead['name']}, who is dead ({dead['ending']})" + (f", and who felt this about {name}: {dead['why']}" if dead["why"] else "") + f". It asks what that death was worth to {name}.",
             broken and f"a promise that {name} broke, {broken[0]['name']}: {broken[0]['about']}. It wears the face of whoever waited for it.",
             hates and f"{hates['name']}, who hates {name}: {hates['why']}. It says which part of that is just.",
             trusts and f"{trusts['name']}, who trusts {name}: {trusts['why']}. It asks what {name} would let happen to them to go on climbing.",
             f"the door that {name} went out of in {data['home']}, and whoever was left standing in it.",
             f"why {name} came at all: {data['reason']} It asks what is left of that by now."]
    own = f"{name} as they were when they did this, against everything else they have done: {deed} It has their face, and it is calm, and asks which of the two is the real one." if (deed := dao.against(one)) else f"{name} as they will be if it goes wrong with them. {dao.aspects()[data['aspect']]['shadow']} It has their face, and it is calm, and sure that this has already begun."
    return {"burdens": [*[each for each in heavy if each][:2], own], "part": 0, "failed": 0}


def words(scene) -> dict:
    one, trying = scene.actor, scene.actor["data"]["storm"]
    coming = min(trying["part"], len(SHAPES) - 1)
    return {"name": one["name"], "place": scene.place["name"], "nature": dao.aspects()[one["data"]["aspect"]]["nature"], "nth": SHAPES[coming], "burden": trying["burdens"][coming], "before": trying["burdens"][trying["part"] - 1]}


def asked(scene, answer: str) -> str:
    """Does the player's answer own what the shape holds against them? The question goes to a judge who knows nothing else of the story:
    asked with the whole page before it, the game master said yes to everything."""
    trying = scene.actor["data"]["storm"]
    return f"Held against them: {trying['burdens'][trying['part'] - 1]}\nThe answer: {answer}\nVerdict:"


def meets(scene, verdict: str) -> dict:
    """The roll for an answer: easier for somebody who faces what is there, harder for somebody who turns from it."""
    one, facing = scene.actor, "FACED" in verdict
    roll = mortal.check(one, "Cultivation", 10 + one["body"]["level"] + 1, "advantage" if facing else "disadvantage")
    roll["stake"] = ("they faced it" if facing else "they turned from it") + (", and it lets go of them" if roll["passed"] else ", and the storm goes through them")
    roll["text"] = f"Tribulation {roll['total']} against {roll['dc']}: {'success' if roll['passed'] else 'failure'}. At stake: {roll['stake']}"
    if not roll["passed"]:
        roll["text"] += ". " + scene.wound(one, WOUND)
    return roll


# The same questions that the sect's trial answers

def rule(scene, rolls: list[dict]) -> str:
    """What the game master is asked to write now."""
    if lost(scene.actor, failed(rolls)):
        return (FAILED + YOU).format(**words(scene))
    return (FRAME + (CAME + STAY if scene.actor["data"]["storm"]["part"] else OPENS) + YOU).format(**words(scene))


def then(scene, rolls: list[dict]) -> tuple[str, str]:
    """What it is asked for after that, to be told as one passage."""
    if lost(scene.actor, failed(rolls)):
        return "", ""
    return ((LAST if last(scene.actor) else NEXT) + YOU).format(**words(scene)), ""


def lost(one: dict, stumbles: int) -> bool:
    return one["data"]["storm"]["failed"] + stumbles >= BREAKS or bool(one["data"].get("dying"))


def last(one: dict) -> bool:
    return one["data"]["storm"]["part"] == len(SHAPES)


def after(scene, stumbles: int) -> list[dict]:
    """Move the storm on by the passage just recorded. Returns what the player should be told."""
    one, data, trying = scene.actor, scene.actor["data"], scene.actor["data"]["storm"]
    over, through = lost(one, stumbles), last(one)
    trying["failed"] += stumbles
    if not over and not through:
        trying["part"] += 1
        return []
    del data["storm"]
    if not over:
        data["open"] = trying["failed"]
        if trying["failed"]:
            return []
        data["light"] = [*data.get("light", []), "1d6"]
        return [{"type": "got", "text": "Nothing in the storm could move you: 1d6 more on every later breakthrough"}]
    data["attained"] //= 2
    data["light"] = [*data.get("light", []), "1d4"]
    scene.world.happened(f"{one['name']} reached for the {mortal.REALMS[(one['body']['level'] + 1) // 5]} in {scene.place['name']}, and Heaven's storm threw them back.",
                         place=scene.place["id"], region=scene.party["region"], reach="town", about=scene.ids)
    return [{"type": "gone", "text": "The gate has shut. Half of what was gathered is lost, and something was understood: 1d4 more on every later breakthrough"}]
