"""The afternoon classes. The house keeps the rota, each pupil keeps their place in each course.

The work set in class is judged when the teacher next sees it, not when the pupil does it. A pupil
who goes back over a lesson with a friend can hand work in, but is taught nothing twice.
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import houses, mortal, sect
from .world import DAY, HOUR, clock_label, listed, named

TALK = ("{name} has begun looking for help among the pupils.",
        "The pupils are talking of what {name} has asked them to do next.",
        "The pupils who took on work for {name} have come to the last and hardest part.")
PLAN = " Secret: {name} has reached the {step} of these three steps. {year} If it comes up, tell just what the pupils can see of this step, never the plan."
ASKS = re.compile(r"\?|\b(ask|tell|talk|speak|before|about|past|teachers)\b", re.I)
CLASS = """At {place}, {teacher} teaches {title}. {name} is "you". You finished the exercise in two hours and earned one merit. It is {when}.
{lesson}
You learned {gives}. In one short paragraph show the result and let {teacher} bring home the point in their own words.
The point of the lesson: {truth}"""


@lru_cache(maxsize=None)
def read(key: str) -> dict[str, dict]:
    """The teachers on a house's course page, with their lessons in order."""
    file = houses.FOLDER.parent / "courses" / f"{key}.md"
    out = {}
    if file.exists():
        said = lambda lines: {key.lower(): text for key, _, text in (line.partition(": ") for line in lines)}
        for name, rows, _ in houses.blocks(file.read_text(encoding="utf-8")):
            about, *lessons = "\n".join(rows).split("\n### ")
            out[name] = {**said(about.splitlines()), "lessons": [{"title": title, **said(lines)} for title, *lines in map(str.splitlines, lessons)]}
    return out


def year(world, land: dict, pupils: list[dict], length: int) -> None:
    """One year for the whole house, from the first admission. Catch up even after a long journey."""
    today, starts = world.now // DAY, {}
    for one in pupils:
        key = one["data"]["sect"]
        if key.partition("/")[0] == land["key"] and read(key) and (has := sect.of(one)):
            starts[key] = min(starts.get(key, today), has.get("joined", today))
    for key, began in starts.items():
        for offset, name in enumerate(read(key)):
            teacher = world.named(name, "person")
            if teacher["state"]:
                continue
            first, done = teacher["data"].get("term", (began, 0))
            for step in range(done, 3):
                day = first + step * length // 3 + offset + 1
                if day > today:
                    break
                world.happened(TALK[step].format(name=name), place=teacher["place"], region=land["key"], reach="town", about=[teacher["id"]], at=day * DAY)
                done += 1
            if teacher["data"].get("term") != [first, done]:
                world.change(teacher["id"], data=teacher["data"] | {"term": [first, done]})


def _plan(name: str, course: dict, step: int) -> str:
    return PLAN.format(name=name, step=("first", "second", "last")[step - 1], year=course["year"])


def news(scene, row: dict) -> str:
    """Tell the game master what the pupils are up to. The journal gets only the public event."""
    for name, course in read(scene.land["house"]).items():
        for step, text in enumerate(TALK, 1):
            if row["text"] == text.format(name=name):
                return row["text"] + _plan(name, course, step)
    return row["text"]


def here(scene, action: str) -> list[str]:
    """Only a conversation brings out a teacher's past and opinions of other people."""
    out = []
    if not (teachers := read(scene.land["house"])):
        return out
    for teacher in scene.people():
        name = teacher["name"]
        if not (course := teachers.get(name)):
            continue
        text = f"{name}: {course['manner']} Holds that: {course['holds']}"
        speaking = named(name, scene.last)
        if not action.startswith("(") and (speaking and named(name, scene.before()[0]) or ASKS.search(action) and (named(name, action) or speaking)):
            text += f" Before: {course['before']} Of the others: {course['of others']}"
        if taught := [one for one in scene.living if _had(one, name)["had"] == len(course["lessons"])]:
            text += f" Treat {listed(taught)} as having finished the course."
        if step := teacher["data"].get("term", [0, 0])[1]:
            text += _plan(name, course, step)
        out.append(text)
    return out


def _had(one: dict, teacher: str) -> dict:
    return one["data"].get("courses", {}).get(teacher, {"had": 0})


def due(one: dict) -> list[dict]:
    """Optional exercises left from classes taken before the work was part of the lesson."""
    return [{"name": name, "about": course["lessons"][had["set"]]["set"], "done": bool(had["work"])}
            for name, course in read(one["data"]["sect"]).items() if "work" in (had := _had(one, name))]


def cards(one: dict, masters: list[dict]) -> list[dict]:
    out = []
    for master in masters:
        if course := master.get("course"):
            name = master["name"]
            row = _had(one, name)
            n = row["had"]
            out.append({"name": name, "about": master["about"], "way": master["way"], "place": master["place"],
                        "follow": row.get("follow", False), "next": course["lessons"][n]["gives"] if n < len(course["lessons"]) else "",
                        "manner": re.split(r"(?<=[.!?]) ", course["manner"], 1)[0] if n else "", "holds": course["holds"] if n >= 3 else "",
                        "lessons": [{"title": row["title"], "gives": row["gives"]} for row in course["lessons"][:n]], "finished": n == len(course["lessons"])})
    return out


def today(scene) -> tuple[str, str]:
    """The rota and the reason a pupil cannot take today's class, if any."""
    world, key = scene.world, scene.land["house"]
    day, now = divmod(world.now, DAY)
    if not (teachers := read(key)) or not sect.home(scene) or scene.leads:
        return "", ""
    name = list(teachers)[day % len(teachers)]
    if day < scene.actor["data"].get("school", 0):
        return name, "classes have not begun yet"
    if (had := _had(scene.actor, name)).get("day") == day or had["had"] == len(teachers[name]["lessons"]):
        return name, "already attended"
    if world.named(name, "person")["state"]:
        return name, "teacher away"
    return name, "class ended at six" if now >= 18 * HOUR else ""


def afternoon(scene) -> str:
    name, closed = today(scene)
    return "" if closed else name


def work(scene, marks: list[dict], what: str) -> str:
    one = scene.actor
    name = next(row["name"] for row in due(one) if row["about"] == what)
    _had(one, name).pop("work")
    scene.on_time(marks, "1 hour")
    scene.on_merit(marks, one["name"], "+1 merit", f"for {name}'s exercise")
    return f"({one['name']} has completed {name}'s exercise in an hour. Show what they learnt from it: {what})"


def attend(scene, marks: list[dict], choice: str) -> str:
    world, one = scene.world, scene.actor
    how, _, name = choice.rpartition(" | ")
    if how:
        course = one["data"].setdefault("courses", {}).setdefault(name, {"had": 0})
        course["follow"] = how == "follow"
        return f"({one['name']} will {how} {name}'s classes. Only a preference for their own timetable.)"
    if not name or name != afternoon(scene):
        return ""
    master, teacher = sect._own(one, name), world.named(name, "person")
    had = one["data"].setdefault("courses", {}).setdefault(name, {"had": 0})
    lesson = master["course"]["lessons"][had["had"]]
    scene.on_go(marks, master["place"])
    world.change(teacher["id"], place=scene.place["id"])
    world.set("clock", max(world.now, world.now // DAY * DAY + 13 * HOUR) + 2 * HOUR)
    scene.learns(teacher["id"])
    if had.pop("work", ""):
        scene.on_merit(marks, one["name"], "+1 merit", f"for the earlier work for {name}")
    had.update(day=world.now // DAY, had=had["had"] + 1)
    one["data"]["lesson"] = lesson["gives"]
    world.feels(teacher["id"], one["id"], 1, f"completed {lesson['title']}")
    world.happened(f"{one['name']} completed {lesson['title']} with {name}.", place=scene.place["id"], region=scene.party["region"], about=(teacher["id"], one["id"]))
    scene.on_merit(marks, one["name"], "+1 merit", f"for {lesson['title']} and its exercise")
    marks.append({"type": "got", "text": f"You learned {lesson['gives']}. Advantage on your next art practice."})
    return CLASS.format(name=one["name"], teacher=name, place=master["place"], when=clock_label(world.now), **lesson)
