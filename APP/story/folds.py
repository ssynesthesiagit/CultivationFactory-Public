"""Folds: pieces of land that lie folded into the ground, each with a law of its own that holds for everybody in it, and a clock of its own.

Somebody stumbles on one like on any other place on no map (hidden.py), with its depth thrown for this world. But nobody walks into it. There
is one thing that opens it, nobody knows what, and only the game master is told. Whoever wants to get in finds out: by sitting down before it
and watching, for as many tries as it takes, or by thinking of it themselves and doing it. From then on it is gone into like a far place
(roads.py). What the folds are is in ``creatures/demiplanes.json``, and what the Story adds to them in ``folds.md``.
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

from . import atlas, mortal, roads
from .world import DAY, HOUR, clock_label

HERE = Path(__file__).parent
OFTEN = 1 / 3  # how often a place on no map is one of them
MOUTH = """{name} has come upon something that is on no map and that nobody has ever spoken of: {title}, a piece of land that lies folded into the ground here. One sees into it as through warm air, and whoever walks towards it comes out behind it and has been nowhere. {about} Before it sits {who}. They found it two days ago, have not got in either, and tell what they have seen since then. Time runs in there by a clock of its own: {clock} Let that show in something that {who} has seen, and explain it nowhere. \
How one gets in, known to you alone: {entry} Let one small true piece of that show, among other things, in what can be seen here or in what {who} tells, and never say that it matters. What can be seen here is the only warning that anybody gets: leave nothing of the rest out, and make it neither milder nor worse. 170 words at most, in three paragraphs. Stop with {name}, who is "you", still outside, before they have said or done anything about it."""
FITS = """There is a place in a story that opens for one thing only, and nobody in the story knows what it is. You read what opens it and what somebody does before it. Do they do it, or what matters in it: YES or NO?

""" + "\n\n".join(f"What opens it: {entry}\nWhat they do: {does}\nAnswer: {answer}" for entry, does, answer in (
    ("Set a lit lamp on the lowest stair and blow it out.", "I put the lamp down on the last step and blow it out", "YES"),
    ("Set a lit lamp on the lowest stair and blow it out.", "I light a lamp and hold it up to see more", "NO"),
    ("Set a lit lamp on the lowest stair and blow it out.", "I sit down on the lowest stair and wait until something happens", "NO"),
    ("Say aloud what you have never told anybody.", "I tell the air about the brother I left on the ice, which I have told to nobody", "YES"),
    ("Say aloud what you have never told anybody.", "I say my name aloud, three times", "NO"),
    ("Walk through with your shoes on the wrong feet.", "I change my left shoe for my right one and walk in", "YES"),
    ("Walk through with your shoes on the wrong feet.", "I try everything: backwards, barefoot, singing", "NO"))) + "\n"


@lru_cache(maxsize=1)
def every() -> dict[str, dict]:
    """All of them, by name, as places on no map (atlas.read) with what is their own."""
    folds, text = json.loads((HERE.parent / "creatures" / "demiplanes.json").read_text(encoding="utf-8")), (HERE / "folds.md").read_text(encoding="utf-8")
    out = {}
    for key, way, hours, inside, keeper, law, lines, teaches in re.findall(r"^## (\w+)\n(.+) \| (\d+) \| (\d+)\n(.+)\n(.+)\n((?:- .+\n)+)Left there: (.+)", text, re.M):
        one = folds[key]
        out[one["name"]] = {"title": one["name"], "way": way, "hours": int(hours), "inside": "an hour" if inside == "1" else f"{inside} hours", "keeper": keeper, "law": law, "about": one["sign"], "lines": [one["hook"], *re.findall(r"^- (.+)$", lines, re.M)],
                            "teaches": teaches, "by": "over open country, to where the birds turn round", **{part: one[part] for part in ("origin", "entry", "clock", "exit", "custom")}}
    return out


@lru_cache(maxsize=1)
def _warns() -> dict[int, list[str]]:
    """What lies before the mouth, by how deep it goes at most."""
    return {int(level): re.findall(r"^- (.+)$", lines, re.M) for level, lines in re.findall(r"^(\d+)\n((?:- .+\n)+)", (HERE / "folds.md").read_text(encoding="utf-8"), re.M)}


def new(scene) -> dict | None:
    """One that nobody in this world has found, and if there still is one, nobody in any world. How deep it goes is thrown for it here."""
    if not (free := every().keys() - scene.world.setting("found", {}).keys()):
        return None
    one, level = every()[scene.world.fresh.unheard(sorted(free)) or mortal.chance.choice(sorted(free))], atlas.deep()
    return one | {"level": level, "about": f"{one['about']} {mortal.chance.choice(next(lines for most, lines in _warns().items() if level <= most))}"}


def _before(scene) -> dict | None:
    """The one that they stand before and cannot get into."""
    road = None if scene.leads or scene.stays else roads.alone(scene).get(scene.place["name"])
    return road if road and roads.shut(road, scene.actor) else None


def fits(scene, words: str, ask) -> tuple[str, str] | None:
    """Whether the player has thought of it themselves, and does it."""
    if (road := _before(scene)) and ask(FITS, f"What opens it: {road['entry']}\nWhat they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES":
        with scene.world.saving():
            _opens(scene, road)
        return "errand", road["title"]
    return None


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """Those that the player's own words may be about, to go there or to sit down before it (standing.meant)."""
    here = scene.place["name"]
    return {title + atlas.walks(words) * (title != here): ("fathom", f"{title} find open enter" * (title != here), "to sit down before it and find out how one gets in" + f", {atlas.long(atlas.away(scene, road))}" * (title != here))
            for title, road in roads.alone(scene).items() if roads.shut(road, scene.actor) and (title == here or roads.called(title, words))}


def fathom(scene, marks: list[dict], chosen: str) -> tuple[dict | None, str]:
    """They go there, if they are not there, and watch until they have it or have had enough."""
    title, foot = atlas.how(chosen)
    if not (road := roads.alone(scene).get(title)) or not roads.shut(road, scene.actor):
        return None, ""
    one, world, how = scene.actor, scene.world, ""
    if atlas.away(scene, road):
        far, by, went = atlas.sets_out(scene, marks, road, foot)
        scene.passes(world.now + far * DAY)
        how = f"It is {atlas.label(far)} away, {by}. {went} "
    scene.on_go(marks, title)
    asked = roads.riddle(road, one)
    roll = mortal.staked(mortal.check(one, asked["skill"], asked["dc"]), f"how one gets into {title}")
    world.set("clock", world.now + asked["hours"] * HOUR)
    head = f"{one['name']} has sat down before {title}. {how}{road['about']} They watch for {asked['hours']} hours, and it is {clock_label(world.now)}"
    if roll["passed"]:
        _opens(scene, road)
        marks.append({"type": "done", "text": f"What opens {title}: {road['entry']}"})
        return roll, f"({head}. Then {one['name']} has it. What opens it: {road['entry']} Tell what they had before their eyes the whole time, and how one thing after another falls into place until they know. They have not done it yet: stop there.)"
    roads.marked(scene, road, tried=road.get("tried", 0) + 1)
    return roll, f"({head}, and {one['name']} has not got it. What opens it, known to you alone: {road['entry']} Tell two things that they try, and how each of them leads past it and out behind it. One small true piece more has shown by the end, and nobody notices that it matters.)"


def _opens(scene, road: dict) -> None:
    """Whoever is there knows it from now on."""
    roads.marked(scene, road, knows=[*road.get("knows", []), *scene.ids])
