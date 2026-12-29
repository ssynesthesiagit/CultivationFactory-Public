"""The deep places that stay open to the people who have come through, as long as they keep the peace."""
from __future__ import annotations

from . import atlas, hidden, pace, roads, wilds
from .world import clock_label, listed

HERE = "The last room of {title}, {room[title]}: {room[see]} The host lives here: {keeper}. The breath here gives twice as much to {path}: {air} The peace: {peace} What grows: {grows}"
FIRST = "Now the host receives {all} here, teaches {name} {teaches} and gives them {what}. Tell it close up. Let the host put the peace to them in their own words. All are welcome to stay or come back while they keep it. End here. "
BACK = "({who} came back to {title}, {way}. {how} It is {when}. The way in is open all the way to the last room. Tell how the host receives them. Whoever has come with them is welcome under the same peace. {met})"
FOUND = "It has already begun: {found} Show what is happening and stop before anybody answers it."
STAKE = "What has begun here: {found} If they see it through well the place is safe. If they fail or abandon it all who came lose it for good."
PEACE = """Has the guest done what ends the welcome? Judge deeds, including what they actually tell others, not thoughts, questions or intentions. Answer BROKEN or KEPT. Only if the host has already welcomed a barred guest back in the story, answer BACK.

Peace: No selling the fruit.
Before: Three pears lie at my feet.
Deed: I ask what pears sell for in town.
Answer: KEPT

Peace: Whoever tells the way is barred.
Before: A merchant asks for directions.
Deed: I draw her the path to the Red Pool.
Answer: BROKEN

Peace: No iron in the water.
Before: The host goes to bed.
Deed: I wash my sword in the pool.
Answer: BROKEN

Peace: No iron in the water.
Before: The host hands you the key again and invites you to stay.
Deed: I thank him and take the key.
Answer: BACK"""
SHUT = "({name} has broken the peace of {title}. {peace} The host, {host}, has shut the way against them. {act} No roll or plea can undo this.)"
OUTCOME = """Have the guests saved the place or lost it? Judge what happened, not what they meant to do. Answer SAFE, LOST or OPEN if it is still in doubt.

The company have burnt the last orchard. Answer: LOST
They are still at the gates and have sent for help. Answer: OPEN
The last hunter has left with his snares. Answer: SAFE"""


def room(one: dict) -> str:
    path, air = one["breath"]
    return HERE.format(**one, room=one["rooms"][-1], path="everybody" if path == "any" else f"those on the path of {path}", air=air)


def here(scene) -> dict:
    return atlas.found(scene)[scene.place["name"]] if scene.place["data"].get("spring") else {}


def page(scene) -> str:
    one = here(scene)
    if not one:
        return ""
    return room(one) + (" " + STAKE.format(**one) if "visitors" in scene.party["data"] else "")


def known(scene) -> dict[str, dict]:
    return {title: one for title, one in atlas.found(scene).items() if scene.actor["id"] in one.get("welcome", ())}


def open_to(scene, one: dict) -> bool:
    return set(scene.ids).isdisjoint((*one.get("barred", ()), *one.get("lost", ())))


def view(scene) -> list[dict]:
    return [{key: one[key] for key in ("title", "at", "by", "peace", "grows")} | atlas.told(scene, one) |
            {"host": one["keeper"].partition(" | ")[0], "about": one["rooms"][-1]["see"], "here": title == scene.place["name"], "shut": not open_to(scene, one)} for title, one in known(scene).items()]


def receive(scene, one: dict) -> None:
    """The first time through, the last room becomes a place to live in, not a door back to town."""
    world, place = scene.world, scene.place
    host = place["data"]["keeper"]
    world.change(host, place=place["id"])
    world.change(place["id"], place=None, about=one["rooms"][-1]["see"], data=place["data"] | {"spring": True})
    scene.place = world.thing(place["id"])
    _welcome(scene, one)


def _welcome(scene, one: dict) -> None:
    host = scene.place["data"]["keeper"]
    guests = [each["id"] for each in scene.living]
    scene.world.learns(guests, host)
    roads.marked(scene, one, welcome=sorted(set(one.get("welcome", ())) | set(guests)), visits=one.get("visits", 0) + 1, host=host)
    scene.world.happened(f"{listed(scene.living)} came to {one['title']} and were received under its peace.", place=scene.place["id"], region=one["land"], about=[host, *guests])


def visit(scene, marks, one, far, by, how):
    scene.on_go(marks, one["title"])
    _welcome(scene, one)
    met = ""
    if one["visits"] >= 2 and "disturbed" not in one and hidden.falls(1 / 8):
        roads.marked(scene, one, disturbed=True)
        scene.party["data"]["visitors"] = {"title": one["title"], "guests": [each["id"] for each in scene.living]}
        met = FOUND.format(**one)
    pace.begins(scene, {"behind": STAKE.format(**one)} if met else {})
    return BACK.format(title=one["title"], who=listed(scene.living), way=f"in {atlas.label(far)}, {by}" if far else "a few steps away", how=how, when=clock_label(scene.world.now), met=met)


def deed(scene, words: str, ask) -> dict | None:
    """Only the guest's own deed counts, even when the guest has gone to another land."""
    who = scene.actor["id"]
    for title, one in scene.world.setting("found", {}).items():
        if who not in one.get("welcome", ()) and who not in one.get("barred", ()):
            continue
        if scene.place["name"] != title and not roads.called(title, words):
            continue
        answer = ask(PEACE, f"Peace of {title}: {one['peace']}\nBefore: {scene.last[-400:]}\nDeed at {scene.place['name']}: {words}\nAnswer:", 'root ::= "KEPT" | "BROKEN" | "BACK"')
        if answer == "BROKEN" and who in one["welcome"] or answer == "BACK" and who in one.get("barred", ()):
            return one


def _outside(scene, marks, one):
    if scene.place["name"] == one["title"]:
        title = f"Outside {one['title']}"
        wilds._place(scene, title, one["about"], one["at"], one["by"])
        scene.on_go(marks, title)


def peace(scene, marks, one):
    who, name = scene.actor["id"], scene.actor["name"]
    welcome, barred = one["welcome"], one.get("barred", [])
    if who in barred:
        roads.marked(scene, one, welcome=[*welcome, who], barred=[guest for guest in barred if guest != who])
        return f"({name} is welcome at {one['title']} again, under the same peace.)"
    roads.marked(scene, one, welcome=[guest for guest in welcome if guest != who], barred=[*barred, who])
    scene.world.feels(one["host"], who, -3, "broke the peace of my home")
    act = "Show how the host puts them outside." if scene.place["name"] == one["title"] else "Tell what they have done, not what happens far away."
    _outside(scene, marks, one)
    marks.append({"type": "gone", "text": f"The peace of {one['title']} is broken"})
    return SHUT.format(title=one["title"], peace=one["peace"], host=scene.world.thing(one["host"])["name"], name=name, act=act)


def outcome(scene, story: str, ask) -> str:
    if matter := scene.party["data"].get("visitors"):
        if scene.place["name"] != matter["title"]:
            return "LOST"
        return ask(OUTCOME, f"What began: {here(scene)['found']}\nWhat happened: {story}\nAnswer:", 'root ::= "SAFE" | "LOST" | "OPEN"')
    return ""


def settle(scene, result: str) -> list[dict]:
    if result not in ("LOST", "SAFE"):
        return []
    matter = scene.party["data"].pop("visitors")
    guests, title = matter["guests"], matter["title"]
    one, marks = scene.world.setting("found")[title], []
    scene.party["data"].pop("behind", None)
    if result == "LOST":
        roads.marked(scene, one, lost=guests, welcome=[who for who in one["welcome"] if who not in guests], barred=[who for who in one.get("barred", ()) if who not in guests])
        _outside(scene, marks, one)
        return [*marks, {"type": "gone", "text": f"{title} is lost for good"}]
    for who in guests:
        scene.world.feels(one["host"], who, 3, "saved my home")
    scene.world.happened(f"{listed([scene.world.thing(who) for who in guests])} saved {title}.", place=scene.place["id"], region=one["land"], about=[one["host"], *guests])
    return [{"type": "done", "text": f"{title} is safe"}]
