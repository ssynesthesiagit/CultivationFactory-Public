"""The trades and offices of a land, kept beside whatever else a person is."""
from functools import cache
from pathlib import Path
from random import Random
import re

from . import danger, families, great, jungle, lessons, mortal, purse, sagas
from .world import DAY

JUDGE = """Which of these deeds does the player actually do? NO if unrelated, just asking or considering.
Start with LIFE and the number of the trade, then the deed. Example: LIFE 2 WORK.
JOIN takes up the work. WORK reports for duty. DO answers the task: give DO, the usual ability unless the
method uses another, then fair, hard or desperate, then plain, advantage for real help or a fitting tool,
or disadvantage for a hindrance. For example LIFE 1 DO DEX fair advantage.
CASE or END and the number for a decision matching one in spirit. For a different decision on the case
give OWN, its effect on their standing (-1, 0 or 1), then | and one sentence saying what changes.
Never choose an end without a clear decision. Use only the deeds shown."""
SUFFIX = {
    "DO": ' " " ("STR" | "DEX" | "CON" | "INT" | "WIS" | "CHA") (" fair" | " hard" | " desperate") (" plain" | " advantage" | " disadvantage")',
    "OWN": r' " " ("-1" | "0" | "1") " | " [^\n]+',
}
FALL = """Did the worker commit the specified breach in this passage? The dismissal rule is hypothetical.
Answer YES only if the deed or passage shows the worker actually committing that breach.
Answer NO if they fulfilled their duty, if someone else did it, or if it was only planned or alleged."""
INTENT = re.compile(r"\b(join|sign|start|hire|help|volunteer|work|job|shift|duty|report|want in|count me in|I.m in|accept|agree|yes|take|decide|choose|let|allow|refuse|try|do it)\b", re.I)


@cache
def every():
    lives = {}
    for file in sorted(Path(__file__).with_name("lives").glob("*.md")):
        title, *rows = file.read_text().strip().splitlines()
        life = dict(title=title[2:], steps=[], ends=[], people={})
        for row in filter(None, rows):
            if row.startswith("## "):
                name, count, pay = row.partition(". ")[2].split(" | ")
                step = dict(name=name, count=int(count), pay=int(pay), tasks=[], cases=[])
                life["steps"].append(step)
            elif row.startswith("- "):
                way, change = row[2:].split(" | ", 1)
                effect, gain = change.rsplit(" | ", 1)
                case["ways"].append((way, effect, int(gain)))
            else:
                key, text = row.split(": ", 1)
                if key == "Task":
                    task, ability, good, bad, gain = text.split(" | ")
                    step["tasks"].append((task, ability.upper()[:3], good, bad, int(gain)))
                elif key == "Case":
                    case = dict(text=text, ways=[])
                    step["cases"].append(case)
                elif key == "End":
                    life["ends"].append(text.split(" | ", 1))
                elif key in ("Rival", "Ally"):
                    who, town, power, mind = text.split(" | ")
                    name, role = who.split(", ", 1)
                    level, path = power.split()
                    life["people"][key] = (name, role, town, int(level), path, mind)
                elif key in ("Day", "May", "Falls"):
                    step[key] = text
                else:
                    life[key] = text
        life["towns"] = life["Towns"].split(", ")
        lives[life["title"]] = life
    return lives


def _lose(one, title, at):
    state = one["data"]["lives"][title]
    if not state["rank"]:
        del one["data"]["lives"][title]
    else:
        rank = state["rank"] - 1
        for key in ("task", "recent", "answered"):
            state.pop(key, None)
        state.update(rank=rank, count=every()[title]["steps"][rank]["count"], since=at, last=at)


def elapsed(scene):
    for one in scene.living:
        for title, state in list(one["data"].get("lives", {}).items()):
            while title in one["data"]["lives"] and state["last"] + 2 * purse.SEASON <= scene.listening:
                _lose(one, title, state["last"] + 2 * purse.SEASON)


def _case(world, life, state):
    turn, age = divmod(world.now - state["since"], purse.SEASON)
    if age >= 7 * DAY and turn != state.get("answered"):
        cases = life["steps"][state["rank"]]["cases"]
        first = Random(f"{world.seed} {life['title']} {state['rank']}").randrange(len(cases))
        return cases[(first + turn) % len(cases)]


def _ends(world, life, state):
    if state["rank"] == len(life["steps"]) - 1 and not world.setting("end of " + life["title"]):
        return life["ends"]
    return []


def _here(scene):
    land, town = scene.land["key"], families.town(scene)
    return [life for life in every().values() if life["Land"] == land and town in life["towns"]]


def view(scene):
    if scene.actor["state"]:
        return []
    rows, here = [], _here(scene)
    for title, state in scene.actor["data"].get("lives", {}).items():
        life, work = every()[title], ""
        step = life["steps"][state["rank"]]
        line = f"{step['name']} for {title} since day {1 + state['since'] // DAY} · {life['Counts']}: {state['count']}."
        if state["rank"] + 1 < len(life["steps"]) and life["steps"][state["rank"] + 1]["count"] - state["count"] <= 2:
            line += " People say another good spell of work should see you through."
        if "task" in state:
            line += " In hand: " + step["tasks"][state["task"]][0].partition(". ")[0].rstrip(".") + "."
        elif life in here and not great.busy(scene):
            work = f"I go to work as {step['name']} for {title}."
        if case := _case(scene.world, life, state):
            line += " Waiting for an answer: " + case["text"].partition(". ")[0].rstrip(".") + "."
        rows.append(dict(line=line, work=work))
    return rows


def page(scene):
    world, lines, passing = scene.world, [], []
    for life in _here(scene):
        title = life["title"]
        workers = [(one, state) for one in scene.living if (state := one["data"].get("lives", {}).get(title))]
        if not workers:
            passing.append(life["Begins"])
            continue
        if end := world.setting("end of " + title):
            lines.append("This holds for good: " + end)
        for one, state in workers:
            step = life["steps"][state["rank"]]
            lines.append(f"{one['name']} is known here as {step['name']} for {title}. {step['May']}")
            if one is scene.actor:
                lines.append(f"For you alone: {life['True']} {life['Shape']}")
                for role, person in state["people"].items():
                    who = world.thing(person)
                    if not who["state"] and world.town(who["place"]) == world.town(scene.place["id"]):
                        lines.append(f"{role}: {who['name']}. {who['hidden']}")
                if "task" in state:
                    lines.append("Unfinished work: " + step["tasks"][state["task"]][0])
                if case := _case(world, life, state):
                    lines.append("Bring this to them if it has not come up yet. Leave it open: " + case["text"])
                for deed, _ in _ends(world, life, state):
                    lines.append("Possible if they choose, never suggest: " + deed)
    if passing and not scene.leads and not great.busy(scene):
        day = world.now // DAY
        if not Random(f"{world.seed} {scene.place['id']} {day} {len(scene.lines)}").randrange(5):
            first = Random(f"{world.seed} {families.town(scene)}").randrange(len(passing))
            sight = passing[(first + day) % len(passing)]
            lines.append("Show in passing without offering it: " + ". ".join(sight.split(". ")[:2]).rstrip(".") + ".")
    return "\n".join(lines)


def _choices(scene, life):
    state = scene.actor["data"].get("lives", {}).get(life["title"])
    if not state:
        return {"JOIN": life["Begins"]}
    choices = {}
    step = life["steps"][state["rank"]]
    if "task" in state:
        task, ability, *_ = step["tasks"][state["task"]]
        choices["DO"] = f"{task} Usual ability {ability}"
    else:
        choices["WORK"] = step["name"] + ". " + step["Day"]
    if case := _case(scene.world, life, state):
        choices["OWN"] = case["text"]
        choices.update({f"CASE {i}": way[0] for i, way in enumerate(case["ways"], 1)})
    choices.update({f"END {i}": deed for i, (deed, _) in enumerate(_ends(scene.world, life, state), 1)})
    return choices


def meant(scene, words, ask):
    if scene.actor["state"] or scene.leads or great.busy(scene) or not (local := _here(scene)):
        return
    offers, lines, shapes = {}, [], ['"NO"']
    for i, life in enumerate(local, 1):
        choices = _choices(scene, life)
        offers[str(i)] = life["title"], choices
        lines.append(f"LIFE {i}: {life['title']}")
        for key, text in choices.items():
            lines.append(f"{key}: {text}")
            shapes.append(f'"LIFE {i} {key}"' + SUFFIX.get(key, ""))
    offered = "\n".join(lines)
    nouns = lessons._nouns(offered)
    if not (INTENT.search(words) or lessons._nouns(words) & nouns or
            (any({"DO", "OWN"} & c.keys() for _, c in offers.values()) and lessons._nouns(scene.last) & nouns)):
        return
    reply = ask(JUDGE, f"{offered}\nLast: {scene.last}\nPlayer: {words}\nAnswer:", "root ::= " + " | ".join(shapes))
    if (match := re.fullmatch(r"LIFE (\d+) (.+)", reply)) and match[1] in offers:
        title, choices = offers[match[1]]
        deed = match[2]
        if (deed in choices and deed not in SUFFIX or
                "DO" in choices and re.fullmatch(r"DO (STR|DEX|CON|INT|WIS|CHA) (fair|hard|desperate) (plain|advantage|disadvantage)", deed) or
                "OWN" in choices and re.fullmatch(r"OWN [+-]?[01] \| .+", deed)):
            return "livelihood", (title, deed, words)


def _workers(world, life):
    title, land = life["title"], life["Land"]
    if people := world.setting("workers " + title):
        return people
    rows = life["people"]
    cast = {name: (who, f"{land}, {town}", level, path, "", mind)
            for name, who, town, level, path, mind in rows.values()}
    ids = sagas.people(world, title, world.now, cast)
    people = {role: ids[row[0]] for role, row in rows.items()}
    world.set("workers " + title, people)
    return people


def resident(scene, name):
    for life in every().values():
        for role, row in life["people"].items():
            if name == row[0]:
                return scene.world.thing(_workers(scene.world, life)[role])


def _effect(scene, title, effect):
    world = scene.world
    for change in effect.split(" ; "):
        if change.startswith("World: "):
            sagas.mark(world, "life " + title, *change[7:].split(" | "))
        else:
            world.happened(change, place=scene.place["id"], region=scene.land["key"], reach="town", about=[scene.actor["id"]])
    return effect


def act(scene, marks, choice):
    title, reply, words = choice
    world, one = scene.world, scene.actor
    life, states = every()[title], one["data"].setdefault("lives", {})
    if reply == "JOIN":
        states[title] = dict(rank=0, count=0, since=world.now, last=world.now, people=_workers(world, life))
        return None, f"They are taken on as {life['steps'][0]['name']}. {life['Begins']}"
    state = states[title]
    step = life["steps"][state["rank"]]
    if reply == "WORK":
        recent = state.get("recent", [])
        held = {s["task"] for other in scene.living if (s := other["data"].get("lives", {}).get(title)) and s["rank"] == state["rank"] and "task" in s}
        pool = [i for i in range(len(step["tasks"])) if i not in recent]
        state["task"] = i = Random(f"{world.seed} {title} {one['id']} {world.now}").choice([i for i in pool if i not in held] or pool)
        state["recent"] = (recent + [i])[-2:]
        return None, "Set this before them and stop for how they do it: " + step["tasks"][i][0]
    if reply.startswith("END"):
        deed, effect = _ends(world, life, state)[int(reply.split()[1]) - 1]
        world.set("end of " + title, deed)
        return None, f"Done for good: {deed}. Show the effects: {_effect(scene, title, effect)}"
    roll = None
    if reply.startswith("DO"):
        _, ability, ease, edge = reply.split()
        _, _, good, bad, gain = step["tasks"][state.pop("task")]
        roll = mortal.staked(scene.check(ability, danger.EASE[ease], edge, words=words), step["name"])
        scene.passes(world.now + 3 * DAY)
        pay = purse.earned(scene, marks, state, step["pay"], 3, step["name"])
        wages = "They shared salt." if jungle.inside(scene) else f"Pay settled, {pay} copper."
        result = f"Three days pass. {wages} {good if roll['passed'] else bad}"
        if not roll["passed"]:
            gain = 0
    else:
        case = _case(world, life, state)
        state["answered"] = (world.now - state["since"]) // purse.SEASON
        if reply.startswith("OWN"):
            verdict, effect = reply.split(" | ", 1)
            gain = int(verdict.split()[1])
            world.happened(effect, place=scene.place["id"], region=life["Land"], reach="town", about=[one["id"]])
        else:
            _, effect, gain = case["ways"][int(reply.split()[1]) - 1]
            _effect(scene, title, effect)
        result = "Show what changes: " + effect
    state.update(count=max(0, state["count"] + gain), last=world.now)
    rank = max(i for i, row in enumerate(life["steps"]) if row["count"] <= state["count"])
    if rank != state["rank"]:
        state.update(rank=rank, since=world.now)
        for key in ("answered", "recent", "task"):
            state.pop(key, None)
        result += f" Someone from {life['title']} comes to name them {life['steps'][rank]['name']} before witnesses."
    return roll, result


def falls(scene, passage, ask):
    one, losses = scene.actor, []
    for title, state in list(one["data"].get("lives", {}).items()):
        if every()[title]["Land"] != scene.land["key"]:
            continue
        step = every()[title]["steps"][state["rank"]]
        deed = scene.before()[1]
        if lessons._nouns(step["Falls"]) & lessons._nouns(deed + " " + passage):
            reply = ask(FALL, f"Worker: {one['name']}, {step['name']} for {title}\nDismissal rule: {step['Falls']}\nDeed: {deed}\nPassage: {passage}\nAnswer:", 'root ::= "YES" | "NO"')
            if re.fullmatch("YES", reply):
                _lose(one, title, scene.world.now)
                losses.append(dict(type="done", text=f"{one['name']} has lost the place of {step['name']}."))
    return losses
