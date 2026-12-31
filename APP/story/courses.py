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
CLASS = """(This afternoon at {place}, {teacher} teaches {title}. In this class: {class_}
{review}Then show the lesson from beginning to end, with {pupils} in the middle of it. {lesson}
What it shows, in what goes right and what goes wrong: {truth} Show how it feels when they first manage {gives}. {end} It is {when} now. Write just the class, in 180 to 240 words.)"""
WORK = """({name} spends an hour on what {teacher} set the class: {work} Show how they go about it. How well it was done comes out only when {teacher} looks at it next time. It is {when} now.)"""
SKILL = """Which one skill does the work set by a teacher call for most? Answer with its name. For directing qi itself say Cultivation.

Work: Bring a thumb joint carved to fit the doll.
Answer: Sleight of Hand

Work: Follow the doe home without being heard.
Answer: Stealth

Work: Draw a mark through a brick with a bare finger.
Answer: Cultivation"""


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
    """What each teacher will ask to see next time. No work is due after the last lesson."""
    return [{"name": name, "about": course["lessons"][had["set"]]["set"], "done": bool(had["work"])}
            for name, course in read(one["data"]["sect"]).items() if "work" in (had := _had(one, name))]


def cards(one: dict, masters: list[dict]) -> list[dict]:
    out = []
    for master in masters:
        if course := master.get("course"):
            name = master["name"]
            n = _had(one, name)["had"]
            out.append({"name": name, "about": master["about"], "way": master["way"], "place": master["place"],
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
    if not _pupils(scene, name):
        return name, "already attended"
    if world.named(name, "person")["state"]:
        return name, "teacher away"
    return name, "class ended at six" if now >= 18 * HOUR else ""


def afternoon(scene) -> str:
    name, closed = today(scene)
    return "" if closed else name


def _pupils(scene, name: str) -> list[dict]:
    key = scene.land["house"]
    last = len(read(key)[name]["lessons"])
    return [one for one in scene.living if sect.of(one) and one["data"]["sect"] == key and (had := _had(one, name)).get("day") != scene.world.now // DAY and had["had"] < last]


def work(scene, marks: list[dict], what: str, skill: str) -> str:
    one = scene.actor
    if not (name := next((row["name"] for row in due(one) if row["about"] == what and not row["done"]), "")):
        return ""
    _had(one, name)["work"] = skill
    scene.on_time(marks, "1 hour")
    marks.append({"type": "done", "text": f"Ready for {name}: {what}"})
    return WORK.format(name=one["name"], teacher=name, work=what, when=clock_label(scene.world.now))


def _review(scene, one: dict, teacher: dict, lesson: dict, skill: str, marks: list, rolls: list) -> str:
    world, who, pupil = scene.world, teacher["id"], one["id"]
    change, result = -2, "did none of the work"
    if skill:
        roll = mortal.staked(mortal.check(one, skill, 12), f"{teacher['name']} looks at {one['name']}'s work: {lesson['title']}")
        rolls.append((pupil, roll))
        change, result = (1, "did the work well") if roll["passed"] else (-1, "did the work badly")
        if roll["passed"]:
            scene.on_merit(marks, one["name"], "+1 merit", f"for {lesson['title']}")
    world.feels(who, pupil, change, f"{result} for {lesson['title']}")
    world.happened(f"{teacher['name']} saw that {one['name']} {result} for {lesson['title']}.", place=scene.place["id"], region=scene.party["region"], about=(who, pupil))
    return f"{one['name']} {result}. What was asked: {lesson['set']}"


def attend(scene, marks: list[dict], name: str) -> tuple[list, str]:
    """The class goes at the pace of the pupil who has had fewest lessons."""
    if not name or name != afternoon(scene):
        return [], ""
    world, pupils, teacher = scene.world, _pupils(scene, name), scene.world.named(name, "person")
    master = sect._own(scene.actor, name)
    course = master["course"]
    lessons = course["lessons"]
    at = min(_had(one, name)["had"] for one in pupils)
    lesson, rolls, review = lessons[at], [], []
    scene.on_go(marks, master["place"])
    world.change(teacher["id"], place=scene.place["id"])
    scene.learns(teacher["id"])
    world.set("clock", max(world.now, world.now // DAY * DAY + 13 * HOUR) + HOUR)
    for one in pupils:
        had = one["data"].setdefault("courses", {}).setdefault(name, {"had": 0})
        had["day"] = world.now // DAY
        if "work" in had:
            review.append(_review(scene, one, teacher, lessons[had["set"]], had.pop("work"), marks, rolls))
        if had["had"] == at:
            had["had"] += 1
            one["data"]["lesson"] = lesson["gives"]  # the next practice, as in a deep place
            marks.append({"type": "got", "who": one["id"], "text": f"{lesson['title']}: {lesson['gives']}"})
        if at + 1 < len(lessons):
            had.update(set=at, work="")
            marks.append({"type": "promise", "who": one["id"], "text": f"For {name}: {lesson['set']}"})
    first = f"First show how {name} takes up the work. {' '.join(review)} " if review else ""
    end = f"At the end {name} sets this for next time: {lesson['set']}" if at + 1 < len(lessons) else f"At the end {name} tells them in their own way that they have taught them all they have to teach."
    return rolls, CLASS.format(teacher=name, place=master["place"], class_=course["class"], pupils=listed(pupils), review=first, end=end, when=clock_label(world.now), **lesson)
