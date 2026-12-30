"""The places that are on no map: a hall behind a wayside shrine, a second sky under a lake, the grave of somebody who has left something for whoever comes that far.

Nobody speaks of them, and nobody can set out for one. Somebody stumbles on one, on the long way from one town to another (crossing.py) or, once
in a great while, around the corner from where they are (pace.py). Which of them it is has nothing to do with who finds it, so most are far beyond
whoever does. What one sees at the mouth says as much, and nothing else does. From then on it lies in this world, for whoever knows of it, and is
gone into like a far place (roads.py), until somebody comes through it. One in three is a fold (folds.py). Of the rest, one in four goes room by room (``regions/*_deep.md`` and ``*_springs.md``),
and the others are in ``regions/*_hidden.md``.
"""
from __future__ import annotations

from . import atlas, folds, groves, mortal, roads, standing, tongues, veins, wilds

CORNER, DEEP = 1 / 40, 1 / 4
MOUTH = """{name} has come upon something that is on no map and that nobody has ever spoken of: {title}. Whoever wants to go in has to go {by}, and {name} has not done so: they stand outside, before the first step of it, and see through the opening what there is to see. {about} Before it sits {who}. They found it two days ago, have not dared to go in alone, and tell what they have seen go in and come out since then. \
Leave nothing out of what can be seen here, and make it neither milder nor worse. 120 to 180 words, in short paragraphs. Stop with {name}, who is "you", still outside, before they have said or done anything about it."""
SAT = "{looks} Found {title} before anybody else, and has sat before it since then"

ON = """Somebody is in a room in a story. Are they doing something meant to get them on, even if it comes to nothing? YES for an attempt to get through or to deal with what bars the way. NO for looking, talking, resting, waiting to see or trying some small thing to find out what it does.

""" + "\n\n".join(f"What bars the way: {stop}\nWhat they do: {does}\nAnswer: {answer}" for stop, does, answer in (
    ("Hot pans hang low over the steps.", "I look closely at the pans and count them", "NO"),
    ("A man sleeps across the sill with a knife in his lap.", "I step over the sleeper and hold my breath", "YES"),
    ("The bridge shakes under anybody who hurries.", "I ask Tan what her mother told her about this place", "NO"),
    ("Water stands in the passage up to the chin.", "I go on", "YES"),
    ("A goat eats every rope that is thrown across the gap.", "I give the goat my straw hat and tie the rope while it chews", "YES"),
    ("A woman with a net stands in the door.", "I sit down and wait until the lamp goes out", "NO"),
    ("The scale holds the gate shut until something dear lies on it.", "I put my mother's ring into the pan", "YES"))) + "\n"
INSIDE = "Whose place it was, to come out a little at a time: {whose} What holds in every room, known to you alone: {rule} Nobody there knows the rule or says it aloud. Show it only in what happens."
BEHIND = "Behind them, {title}: {see}"
ENTER = "Tell how they get in and show the mouth from inside."
HERE = "Here, {title}: {see} What bars the way: {stop}"
LOOK = "An hour goes by here. Answer what they do or ask truthfully out of what is here. Let one small true piece of the rule show at work. Nothing is lost, nobody is hurt and the room stays as it was. Stop there, unless they turn back and leave."
THROUGH = "Settle this room by what they do. Ways through: {through} Whoever thinks of one of these or another way that fits the rule gets through well. For whoever thinks of it and pays its price: {take} If they turn back, tell that instead."
HELD = "The roll has failed, and nobody gets out of this room now. Show exactly what the obstacle does to them, and what is different here after that, which somebody could make use of. Ways through, known to you alone: {through} Stop there, still in this room."
SEE = "If they go on, end as they come into {title}. Tell all of this in your own words, leaving out nothing that matters: {see} What bars the way: {stop} Show only as much of that as can be seen before anybody does anything, and stop there."
END = "Tell it through to its end, with what each of them has won or lost by it. Stop there; you will be asked for the rest."


def falls(chance: float) -> bool:
    return mortal.chance.random() < chance


def new(scene, at: list | None = None) -> dict:
    """One of this land that nobody has ever found, and who sits before it. If its way in names a town, that town is near."""
    land, near = scene.land["key"], atlas.near(scene, at)
    found = scene.world.setting("found", {})
    fits = lambda one: one["title"] not in found and atlas.fits(land, one["by"], near)
    one = falls(folds.OFTEN) and folds.new(scene)
    if not one and falls(DEEP):
        places = atlas.read(land, "deep") | atlas.read(land, "springs")
        if free := sorted(title for title in places if fits(places[title])):
            one = places[scene.world.fresh.unheard(free) or mortal.chance.choice(free)]
    one = one or scene.world.fresh.take(land, "hidden", fits)
    return {**one, "who": mortal.chance.choice(scene.strangers()).rpartition(", ")[0]}  # what they want is to go in


def mouth(scene, one: dict) -> str:
    return (folds.MOUTH if "entry" in one else MOUTH).format(**one, name=scene.actor["name"])


def lies(scene, one: dict, at: list, near: bool = False, land: str = "") -> int:
    """It is in the world from now on, on this spot of the map, or right beside where they are."""
    world, land, (name, looks) = scene.world, land or scene.land["key"], one["who"].split(", ", 1)
    place = roads.there(world, land, one)["id"]
    if near:
        world.change(place, place=world.town(scene.place["id"]))
    waits = world.add("person", name, SAT.format(looks=f"{looks.rstrip('.')}.", title=one["title"]), place=place, region=land, data={"level": standing.levels(scene, 1)[0]})
    world.set("found", world.setting("found", {}) | {one["title"]: {**one, "land": land, "at": at, "waits": waits}})
    return place


SHORT = "Go with a local guide"


def deeper(scene, key):
    """A side passage or a short commission reveals one place still off the map."""
    from random import Random
    land = scene.land["key"]
    choices = atlas.read(land, "deep")
    free = sorted(choices.keys() - scene.world.setting("found", {}).keys())
    if free:
        return choices[Random(f"{scene.world.seed} {key}").choice(free)] | {"who": scene.strangers()[0].rpartition(", ")[0]}


def commission(scene):
    if one := deeper(scene, scene.place["name"]):
        place = lies(scene, one, atlas.spot(scene))
        scene.learns(place)
        return one["title"]
    return ""


def corner(scene) -> tuple[str, dict, dict] | None:
    """Once in a great while the next matter is one of them: the text for the game master, the place, and what the world has to keep of it (pace._matter)."""
    if standing.of(scene) and falls(CORNER):
        one = new(scene)
        return f"In one sentence in passing show a way in nearby, {one['title']}: {one['about']} They can go there or leave it.", scene.place, {"hidden": one, "unasked": True}
    return None


def looking(on: dict, words: str, ask) -> bool:
    """They may take as long as they like to find out how the place works. Whoever deals with what bars the way is getting on, whether they say so or not."""
    return looking_at(on["is"]["rooms"][max(0, on["part"] - 1)]["stop"], words, ask)


def looking_at(stop, words, ask):
    return ask(ON, f"What bars the way: {stop}\nWhat they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "NO"


def passage(on: dict, look: bool = False) -> str:
    """The room they are in and those behind them, or the way in to the first. What the next one is like waits for the roll (``beyond``)."""
    place, part = on["is"], on["part"]
    rooms = place["rooms"]
    lines = [INSIDE.format(**place), *(BEHIND.format(**room) for room in rooms[:max(0, part - 1)])]
    lines += [HERE.format(**rooms[part - 1]), *[LOOK] * look] if part else [ENTER, SEE.format(**rooms[0])]
    return "\n".join(lines)


def beyond(on: dict, held: bool, find: str) -> str:
    """What becomes of an attempt to get on: they are held where they are, or come into the next room."""
    rooms, part = on["is"]["rooms"], on["part"]
    return (HELD if held else THROUGH + find + (SEE.format(**rooms[part]) if part < len(rooms) else END)).format(**rooms[part - 1])


SIGN = "Near {town}, {by}. Show only this and say nothing yet of what it means or where it leads. {sign}"


def trail(scene):
    """The nearest trail, picking up where this character left it. No name or point on the map until the last sign."""
    land, near, at = scene.land["key"], atlas.near(scene), atlas.spot(scene)
    taken = scene.world.setting("veins", {})
    choices = [site for site in veins.every(land).values() if site["kind"] == "hidden" and
               (site["town"] in near or wilds._near(land, at, site)) and not taken.get(site["title"], {}).get("owner")]
    seen = scene.actor["data"].get("signs_of_qi", {})
    return min(choices, key=lambda site: (-seen.get(site["title"], 0), atlas.away(scene, site)), default=None)


def leads(scene, words):
    if not scene.actor["data"].get("signs_of_qi") and not any(word in words.lower() for word in ("follow", "track", "look", "search", "trace", "qi", "rumour", "investigate", "inspect", "ask around", "buy a lead", "signs")):
        return {}
    if not (site := trail(scene)):
        return {}
    step = scene.actor["data"].get("signs_of_qi", {}).get(site["title"], 0)
    if step:
        return {"Follow the sign": ("trail", "", "act on what they saw: " + site["signs"][step - 1])}
    trail_only = {"Follow a beast or plant to the source of its qi": ("trail", "track follow plant beast trace", "")}
    if not tongues.follows(scene):
        return trail_only
    return trail_only | {"Ask about signs of qi": ("trail", "ask rumour signs", "")} | ({"Buy a lead": ("trail", "buy pay", "1 GT")} if scene.actor["data"]["coin"] >= 100 else {})


def sign(scene, marks, how):
    site = trail(scene)
    if not site:
        return ""
    if how == "Buy a lead":
        standing.pay(scene, marks, -1, "a lead", "GT")
    seen = scene.actor["data"].setdefault("signs_of_qi", {})
    step = seen.get(site["title"], 0)
    sign = site["signs"][step]
    scene.on_time(marks, "1 hour")
    if step == 2:
        del seen[site["title"]]
        return sign + " " + veins.arrive(scene, marks, site, groves.walk(scene, site))
    seen[site["title"]] = step + 1
    return f"{how}. " + SIGN.format(**site, sign=sign)
