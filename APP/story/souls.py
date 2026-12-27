"""Another life. A soul from the Foundation Realm or above comes round again, whole: it wakes in a young mortal who has died that night.

The new life starts as every life does, without qi and before the trial. What crosses over is what a soul can carry: all that the old
one knew or had heard of, what was understood from breakthroughs, dreams, and the pull of the old Dao until the trial gives a new one.
Things stay behind. Somebody in the Foundation Realm can hide them beforehand where only their own soul will look, and can write what
they know on a jade tablet, once in a life, which teaches whoever reads it.
"""
from __future__ import annotations

from . import dao, manuals, mortal, standing
from .world import clock_label, recaps

RETURNS = 5  # the first level of the Foundation Realm
TABLET = (("the first half", "5d100"), ("the rest", "10d100"))  # what a jade tablet teaches, in attainment points, as the Bible has it

WAKE = """Open a new life for a player whose last character is dead. Write four paragraphs, 150 to 230 words together, all of them to "you".
First, in two or three sentences, how you died as {past} ({how}, {place_then}): the last thing you saw.
Then, in two or three, your first breath in another body, which lay dead until now: cold, the wrong size, with somebody else's hands.
Then, in two or three, who you are from here on: {name}, {who}. You know {name}'s life the way one knows a story: what they left, why they came for the trial of the {sect}, and that its bell is struck at dawn at the {gate}.
Last, in two or three, {place} as you hear and smell it from where you lie with your eyes shut: how big and how loud it is, and who fills it.
Nobody has noticed yet, and nobody speaks to you."""
RISES = """Now you open your eyes, and somebody sees it. This is what they believe: {text} Write in four or five sentences, 60 to 100 words, who stands around you, what they are saying about you, and how it stops when the dead one looks at them and moves. The dead one is you, {name}, alive again; there is no other body here. End with what one of them says or does to you."""
ABOUT = """THE LIFE BEFORE, a secret between you and the player
{name} died {born}, and a moment later the soul of {past} opened {name}'s eyes. {name} is alive and is "you"; no corpse was left.
{past} was {what}, and died {when} at {place_then}: {how}. That much the town has heard, and it is true. {rest}
Let it show: once in a passage at most, when something here touches it, a smell, a grip or a turn of speech brings back a piece of that life. The arts and the rank died with {past}.
To everybody else this is {name}, who lay dead and sat up again. They speak to {name}, whose home, debts and friends are real, and they fear or pity {name}. The name of {past} means to them only a dead cultivator whom {name} never met, and a question about {past} strikes them as odd. Not one of them can guess who is in there, until {name} shows them what only {past} could know."""

JUDGE = """Somebody has hidden things in a secret spot and is near it now. You read what they do and answer one question: do they reach for the spot, YES or NO?

""" + "\n\n".join(f"The spot: {spot}\nWhat they do: {does}\nAnswer: {answer}" for spot, does, answer in (
    ("under the third floorboard by the stove", "I kneel by the stove and count the floorboards.", "YES"),
    ("under the third floorboard by the stove", "I warm my hands at the stove and ask her about the harvest.", "NO"),
    ("in the hollow of the old plum tree", "I look for the thing I left here.", "YES"),
    ("in the hollow of the old plum tree", "I make sure nobody is looking, then I reach into the hollow.", "YES"),
    ("in the hollow of the old plum tree", "I walk past the tree without looking at it.", "NO"),
    ("in the hollow of the old plum tree", "I sit down under the plum tree and wait for him.", "NO"),
    ("in the hollow of the old plum tree", "I hide behind the wall until she comes back alone, and then I hit her.", "NO")))
SHAPE = 'root ::= "YES" | "NO"'


def free(one: dict) -> bool:
    """Can this one's soul come round again? It does so once."""
    return one["state"] == "dead" and one["body"]["level"] >= RETURNS and "next" not in one["data"]


def cross(world, old: dict, who: int) -> None:
    """Let the new life have what the old one knew and had heard of."""
    world.change(old["id"], data={**old["data"], "next": who})
    world.db.execute("INSERT OR IGNORE INTO knows SELECT ?, thing FROM knows WHERE who=?", (who, old["id"]))
    world.db.execute("INSERT OR IGNORE INTO heard SELECT ?, event FROM (SELECT event FROM heard WHERE who=? UNION SELECT event FROM part WHERE thing=?)", (who, old["id"], old["id"]))


def carried(world, old: dict) -> dict:
    """What a soul keeps of the life before."""
    data = old["data"]
    return {"past": {"id": old["id"], "name": old["name"], "dao": dao.words(old), "aspect": data["aspect"], "level": world.bodies.of(old)["level"]}, "light": data.get("light", []), "lived": {way: weight / 2 for way, weight in data.get("lived", {}).items()}}


def _lives(world, one: dict) -> list[int]:
    """Every life that this soul has had."""
    lives = [one["id"]]
    while past := world.thing(lives[-1])["data"].get("past"):
        lives.append(past["id"])
    return lives


def words(scene) -> dict:
    """The end of the life before, for the game master."""
    world, one = scene.world, scene.actor
    old = world.thing(one["data"]["past"]["id"])
    died, data = world.one("SELECT * FROM note WHERE thing=? AND kind='change' AND text LIKE 'Died: %' ORDER BY id DESC LIMIT 1", old["id"]), old["data"]
    return {"name": one["name"], "past": old["name"], "born": f"on {clock_label(one['at'])}", "how": died["text"].removeprefix("Died: "), "when": f"on {clock_label(died['at'])}", "place_then": world.thing(old["place"])["name"],
            "who": f"a {'woman' if one['data']['lean'] == 'f' else 'man'} of {one['data']['age']}, {one['data']['background']}",
            "what": f"a {'woman' if data['lean'] == 'f' else 'man'} of {data['age']}, {data['aspect']}, once at {mortal.rung(one['data']['past']['level'])}, and this is what that life came to: {dao.words(old)}"}


def page(scene) -> str:
    """What the game master has to know of the life before."""
    world, old = scene.world, scene.actor["data"]["past"]["id"]
    told = world.one(recaps(world.thing(old)) + " ORDER BY id DESC LIMIT 1")
    close = world.rows("SELECT t.name, t.state, b.score, b.why, (SELECT name FROM thing WHERE id=t.place) at FROM bond b JOIN thing t ON t.id=b.person WHERE b.toward=? AND t.kind='person' ORDER BY abs(b.score) DESC LIMIT 5", old)
    rest = [told and "How it went toward the end: " + told["text"],
            "What it is remembered for: " + " ".join(event["text"] for event in world.remembers(old, 5)),
            close and "Who mattered in it: " + "; ".join(f"{one['name']} ({one['state'] or 'at ' + (one['at'] or 'a place nobody knows')}), {mortal.signed(one['score'])}: {one['why']}" for one in close) + ".",
            "".join(f" Hidden for this life in {left['place']}, {left['about']}: {left['things']}.{'' if left['here'] else ' That is somewhere else, and none of it can be found where they are now.'}" for left in hidden(scene))]
    return ABOUT.format(**words(scene), rest=" ".join(each for each in rest if each))


def dream(scene) -> str:
    """A night in which the old life comes back: something that really happened in it."""
    past = scene.actor["data"]["past"]
    return f" In the night they were {past['name']} again, and this happened once more: {mortal.chance.choice(scene.world.remembers(past['id'], 40))['text']} Begin with that dream, in two sentences, from inside and a little wrong."


# What is left for the next life

def hidden(scene) -> list[dict]:
    """What this soul has hidden and not taken back, in this life or an earlier one."""
    world, out = scene.world, []
    for one in _lives(world, scene.actor):
        for left in world.things("kind='cache' AND state='' AND json_extract(data,'$.who')=? ORDER BY id", one):
            coin = [mortal.coins(left["data"]["coin"])] if left["data"]["coin"] else []
            out.append({"id": left["id"], "place": world.thing(left["place"])["name"], "here": left["place"] == scene.place["id"], "about": left["about"],
                        "things": ", ".join([*coin, *(item["name"] for item in scene.items(left["id"]))])})
    return out


def hide(scene, marks: list[dict], chosen: str) -> str:
    """Put things and coin away in this place. ``chosen``: the things, the gold taels, and where exactly."""
    world, one, place = scene.world, scene.actor, scene.place
    things, gold, where = (part.strip() for part in chosen.split("|", 2))
    coin, where = int(gold or 0) * mortal.COINS["GT"], (where[:1].lower() + where[1:]).rstrip(".")
    cache = world.add("cache", f"{one['name']}'s hiding place in {place['name']}", where, place=place["id"], region=scene.party["region"], data={"who": one["id"], "coin": coin})
    for item in things.split(","):
        if item:
            world.change(int(item), f"Hidden by {one['name']}", holder=cache)
    one["data"]["coin"] -= coin
    scene.on_time(marks, "1 hour")
    put = next(left["things"] for left in hidden(scene) if left["id"] == cache)
    marks.append({"type": "gave", "text": f"Hidden in {place['name']}, {where}: {put}"})
    return f"({one['name']} hides this in {place['name']}, {where}, for a life that has not begun yet: {put}. It takes an hour, and nobody sees it. Write how it is done, what the hands remember of each thing, and how the place looks as if nothing had happened.)"


def reached(scene, does: str, ask) -> tuple[str, str] | None:
    """What was hidden here, as the kind of turn that takes it back, if the player's own words reach for it. Told as a story alone, the things would be found and stay hidden as well."""
    return next((("unearth", left["id"]) for left in hidden(scene) if left["here"] and "YES" in ask(JUDGE, f"The spot: {left['about']}\nWhat they do: {does}\nAnswer:", SHAPE)), None)


def unearth(scene, marks: list[dict], which: str) -> str:
    """Take back what was hidden here."""
    world, one = scene.world, scene.actor
    left, cache = next(each for each in hidden(scene) if each["id"] == int(which)), world.thing(int(which))
    for item in scene.items(cache["id"]):
        world.change(item["id"], f"Found again by {one['name']}", holder=one["id"])
        world.learns([one["id"]], item["id"])
    one["data"]["coin"] += cache["data"]["coin"]
    world.change(cache["id"], state="gone")
    marks.append({"type": "got", "text": f"{one['name']} now carries: {left['things']}"})
    scene.on_time(marks, "1 hour")
    mine = cache["data"]["who"] == one["id"]
    return (f"({one['name']} goes to where {'they' if mine else one['data']['past']['name']} hid something on {clock_label(cache['at'])}, {left['about']}, and it is all still there: {left['things']}. "
            f"Write how they get to it, what the time has done to it, and what it is like to hold it{'' if mine else ' with other hands, which close around it as if they had never let go'}.)")


def inscribe(scene, marks: list[dict]) -> str:
    """Write a life's knowledge on a jade tablet."""
    world, one = scene.world, scene.actor
    one["data"]["tablet"] = True
    name = f"{one['name']}'s jade tablet"
    world.learns([one["id"]], world.add("item", name, f"What {one['name']} understood on the way to {mortal.rung(one['body']['level'])}, pressed into green jade. It is read with the forehead, and only by somebody with qi.",
                                        holder=one["id"], region=scene.party["region"], data={"by": one["id"], "read": {}}))
    marks.append({"type": "got", "text": f"{one['name']} now carries: {name}"})
    scene.on_time(marks, "10 hours")
    return (f"({one['name']} has sat for ten hours with a piece of green jade against the forehead and pressed into it everything they have understood up to {mortal.rung(one['body']['level'])}: {dao.words(one)} It is {clock_label(world.now)}. "
            "Write what it takes to put it into the stone, the one thing they nearly left out, and how the jade looks now.)")


def tablets(scene) -> list[dict]:
    """The jade tablets in the character's hands that still have something to teach them, once they have qi and room for more."""
    one, who = scene.actor, str(scene.actor["id"])
    if not 0 < one["body"]["level"] < standing.TOP or not any(standing.room(one).values()):
        return []
    return [{"id": item["id"], "name": item["name"], "part": TABLET[done][0], "dice": TABLET[done][1]} for item in scene.items(scene.actor["id"])
            if "by" in item["data"] and item["data"]["by"] != scene.actor["id"] and (done := item["data"]["read"].get(who, 0)) < len(TABLET)]


def learn(scene, marks: list[dict], which: str) -> str:
    """Read half of a jade tablet."""
    world, one = scene.world, scene.actor
    tablet, item = next(each for each in tablets(scene) if each["id"] == int(which)), manuals.owes(scene, marks, world.thing(int(which)))
    read, by = item["data"]["read"], world.thing(item["data"]["by"])
    world.change(item["id"], data={**item["data"], "read": {**read, str(one["id"]): read.get(str(one["id"]), 0) + 1}})
    marks += standing.gain(one, mortal.roll(tablet["dice"])[0])
    scene.on_time(marks, "10 hours")
    voice = "It is their own voice, heard from outside" if by["id"] in _lives(world, one) else f"The voice in it is {by['name']}'s, {by['data']['aspect']}"
    return (f"({one['name']} has sat for ten hours with {item['name']} against the forehead and read {tablet['part']} of it. {voice}, and what it comes back to is this: {dao.words(by)} It is {clock_label(world.now)}. "
            f"Write what it is like to be taught that way, one thing in it that nobody else would have said, and what of it the body has already begun to do, in the image of {dao.aspects()[one['data']['aspect']]['nature']}.)")


def view(scene) -> dict:
    """What the player sees of all this."""
    one = scene.actor
    past = one["data"].get("past")
    end = words(scene) if past else {}
    return {"returns": free(one), "leaves": one["state"] == "" and one["body"]["level"] >= RETURNS, "tablet": "tablet" not in one["data"], "hidden": hidden(scene), "tablets": tablets(scene),
            "past": past and {**past, "way": dao.aspects()[past["aspect"]], "end": f"Died in {end['place_then']} {end['when']}."}}
