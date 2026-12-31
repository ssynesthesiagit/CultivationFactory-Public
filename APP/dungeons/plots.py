"""An expedition's fixed plan lives on the floor. Only its progress belongs to the party."""
import json
from pathlib import Path

PARTS = json.loads(Path(__file__).with_suffix(".json").read_text())
PLOTS = PARTS["goals"]


def choose(rng, style, goal=""):
    """Only draw compatible hands. Pursuit needs a straight run, with no return leg."""
    from .foes import DENIZENS

    key = rng.choice(style["plots"])
    key = goal or key
    job = PLOTS[key]
    opponent = rng.choice(job["foils"])
    foil = PARTS["opponents"][opponent]
    pressure = rng.choice(job["pressures"])
    clock = PARTS["pressures"][pressure]
    truth = rng.choice([k for k in job["truths"] if k not in foil.get("exclude", ())])
    secret = PARTS["truths"][truth]
    turns = [k for k in secret["turns"]
             if not ("choices" in job and "choices" in PARTS["turns"][k])
             and not (clock.get("hunt") and "sign" in PARTS["turns"][k])]
    turn = rng.choice(turns)
    names = [n for group in style["denizens"] for n in DENIZENS[group]["names"]]
    return dict(job, key=key, lord=style["lord"], names_pool=names, token=rng.choice(style["finds"]),
                opponent=opponent, truth=truth, pressure=pressure, turn=turn, pack=foil["pack"],
                role=foil["role"] if job["role"] is None else job["role"],
                **{k: v for k, v in clock.items() if k != "lines"})


def _ways(rooms):
    return {r["id"]: {d: to for d, to in r["exits"].items()
                      if d not in r["hidden"] and d not in r.get("barred", {})} for r in rooms}


def deal(rng, plot, rooms, count, end, pack):
    """Deal only public rooms. Keep room IDs and their exits together when starting deep."""
    if plot.get("reverse"):
        rooms[0], rooms[end] = rooms[end], rooms[0]
        # The old entrance may be a hub. Daylight must not cut off the rest of the floor.
        ways = _ways(rooms)
        end = max(range(1, count), key=lambda i: len(_path(ways, rooms[0]["id"], rooms[i]["id"])))
    spread = plot["deal"].split()
    kinds = [spread[i % len(spread)] for i in range(count - 3)]
    rng.shuffle(kinds)
    for i, room in enumerate(rooms):
        room["kind"] = ("entrance" if i == 0 else "secret" if i >= count else
                        ("lord" if plot["role"] else "quiet") if i == end else
                        "battle" if i == pack else kinds.pop())
    if "clock" in plot:
        # Keep a rest on the public path, even on short floors with just one guard between doors.
        path = _path(_ways(rooms), rooms[0]["id"], rooms[end]["id"])
        on_path = [i for i, r in enumerate(rooms) if r["id"] in path[:-1]]
        shelters = [i for i, r in enumerate(rooms) if r["kind"] in ("rest", "challenge")]
        if not set(on_path).intersection(shelters):
            i = min(on_path, key=lambda j: j == pack)
            j = shelters[0]
            rooms[i]["kind"], rooms[j]["kind"] = rooms[j]["kind"], rooms[i]["kind"]
            if i == pack:
                pack = j
    return end, pack


def _path(ways, start, target, shut=None):
    # The public passages suffice even with every shortcut shut.
    paths = {start: []}
    queue = [start]
    for here in queue:
        if here == target:
            return paths[here]
        for to in ways[here].values():
            if to not in paths and (not shut or shut.get(here) != to):
                paths[to] = paths[here] + [to]
                queue.append(to)


def shape(rng, plot, dungeon):
    """Plan the public walk through the reveal, its consequences and any return trip."""
    rooms = dungeon["rooms"]
    start, end = dungeon["entrance"], dungeon["end"]
    ways = _ways(rooms.values())
    names = {k: r["name"] for k, r in rooms.items()}
    fights = [k for k, r in rooms.items() if r["foes"]]
    candidates = [k for k, r in rooms.items() if k not in (start, end) and r["kind"] != "secret"]
    pending = [k for k in fights if k != end] if plot.get("hold") else rng.sample(candidates, plot.get("posts", 0))
    posts, path = [], [start]
    while pending:
        leg = min((_path(ways, path[-1], k) for k in pending), key=len)
        path.extend(leg)
        posts.append(path[-1])
        pending.remove(path[-1])
    path.extend(_path(ways, path[-1], end))
    # A named waypoint means even a shortcut can't skip the evidence.
    first = [k for k in dict.fromkeys(path) if k in candidates]
    reveal = min(first, key=lambda k: abs(2 * path.index(k) - len(path) + 1))
    stations = [k for k in first if k in posts or k == reveal]
    foil = PARTS["opponents"][plot["opponent"]]
    secret = PARTS["truths"][plot["truth"]]
    turn = PARTS["turns"][plot["turn"]]
    pressure = PARTS["pressures"][plot["pressure"]]
    if "sign" in turn:
        free = [k for k in candidates if k not in stations]
        stop = rng.choice([k for k in free if k not in path[:path.index(reveal)]] or free)
        # Keep the old stops in order. Don't walk past a job only to walk back to it.
        legs = stations + [end]

        def extra(i):
            a, b = legs[i - 1:i + 1]
            return len(_path(ways, a, stop)) + len(_path(ways, stop, b)) - len(_path(ways, a, b))

        stations.insert(min(range(stations.index(reveal) + 1, len(legs)), key=extra), stop)
    route = []
    here = start
    for k in stations + [end] + ([start] if "carry" in plot else []):
        route.extend(_path(ways, here, k))
        here = k

    actors = [f["name"] for r in rooms.values() for f in r["foes"] + r.get("watch", [])] + list(names.values())
    pool = dict.fromkeys(n for n in plot.pop("names_pool") if all(n not in a for a in actors))
    client, rival = rng.sample(list(pool), 2)
    keeper = rooms[end]["foes"][0]["name"] if end in fights else plot["lord"]
    places = [names[k] for k in posts]
    cast = dict(client=client, rival=rival, keeper=keeper, lord=plot["lord"], token=plot["token"],
                stake=plot["stake"], place=dungeon["title"], start=names[start], end=names[end],
                posts=" and ".join(places) if len(places) < 3 else ", ".join(places[:-1]) + " and " + places[-1])
    if "sign" in turn:
        cast["stop"] = names[stop]

    def say(*parts):
        return " ".join(s.format(**cast) for s in parts if s)

    plot["opening"] = say(plot["opening"], foil["move"], plot.get("warning"))
    plot["goal"] = say(plot["goal"])
    if "discovery" in plot:
        plot["discovery"] = say(plot["discovery"])
    if "carry" in plot:
        plot["carry"] = say(plot["carry"])
    plot["revelation"] = say(secret["truth"], turn["twist"])
    plot["ask"] = say(turn["ask"])
    plot["lines"] = [say(foil["trace"])] + [say(s) for s in plot["lines"]]
    for i, line in enumerate(pressure.get("lines", [])):
        plot["lines"].insert(2*i + 1, say(line))
    if "clock" in plot:
        plot["loss"] = say(plot["loss"])
        margin = max(3, len(route) // 2 + 1)
        plot.update(limit=len(route) + margin, rest=margin // 2 + 1)
    if "choices" in turn:
        plot["choices"] = turn["choices"]
        plot["outcomes"] = [say(s) for s in turn["outcomes"]]
    if "choices" in plot:
        plot["choices"] = [[say(a), say(b)] for a, b in plot["choices"]]
    plot["endings"] = [say(s, turn.get("outcome")) for s in plot["endings"]]
    for room in rooms.values():
        room["mark"] = ""
    rooms[end]["mark"] = say(plot["mark"], foil["guarded" if end in fights else "mark"])
    reports = {}
    for i, k in enumerate(posts):
        rooms[k]["mark"] = say(plot["sign"])
        reports[k] = say(plot["post"][i % len(plot["post"])])
    rooms[reveal]["mark"] = say(rooms[reveal]["mark"], secret["clue"])
    if "sign" in turn:
        rooms[stop]["mark"] = say(turn["sign"])
        reports[stop] = say(turn["post"])
        plot["stop"] = stop
    plot.update(start=start, end=end, names=names, ways=ways, route=route, stations=stations,
                reveal=reveal, reports=reports, cast=cast, fights=fights,
                challenges=[k for k, r in rooms.items() if r["challenge"]],
                secrets=[k for k, r in rooms.items() if r["kind"] == "secret"])
    dungeon["plot"] = plot
    return plot


def _next(plot, state):
    if state.get("carrying"):
        return plot["start"]
    return next((k for k in plot["stations"] if k not in state.get("done", ())), plot["end"])


def _ready(plot, state, here):
    return ((here not in plot["fights"] or here in state["cleared"]) and
            (here not in plot["challenges"] or here in state["solved"]))


def goal(plot, run):
    return run.get("plot", {}).get("result", "exploring")


def actions(plot, run):
    """Explicit decisions are offered only after the room is safe."""
    state = run.get("plot", {})
    if not state.get("deciding") or goal(plot, run) != "exploring":
        return []
    return [dict(id=f"plot:{i}", label=label, detail=detail)
            for i, (label, detail) in enumerate(plot["choices"])]


def describe(plot, run):
    state = run.get("plot", {})
    if goal(plot, run) != "exploring":
        return state["ending"]
    here = run["here"]
    target = _next(plot, state)
    text = [plot["carry"] if state.get("carrying") else plot["goal"]]
    if plot["reveal"] in state.get("done", ()) and plot.get("stop") not in state["done"]:
        text.append(plot["ask"])

    if target != here and here not in plot["secrets"]:
        first = _path(plot["ways"], here, target, run.get("shut"))[0]
        direction = next(d for d, k in plot["ways"][here].items() if k == first)
        text.append(f'{direction} toward {plot["names"][target]}.')
    if "clock" in plot:
        left = plot["limit"] - state.get("time", 0)
        unit = "move" if left == 1 else "moves"
        text.append(f'{plot["clock"]} · {left} {unit} left. A rest costs {plot["rest"]}.')
    if here in state.get("unsafe", ()):
        text.append(plot["unsafe"])
    if state.get("hunter"):
        text.append(f'The hunter is in {plot["names"][state["hunter"]]}.')
    return " ".join(text)


def _tick(plot, state, action, here):
    state["time"] += 1 if action == "move" else plot["rest"]
    turn = state["time"]
    route = plot["route"]
    if "unsafe" in plot and action == "move":
        if state["previous"] not in state["unsafe"]:
            state["unsafe"].append(state["previous"])
        state["previous"] = here
    if plot.get("hunt"):
        # Two doors of lead. A long halt lets the hunter catch up.
        if action == "move":
            state["trail"].append(here)
        lead = 1 if state["rested"] else 2
        state["hunter"] = state["trail"][-(lead + 1):][0]
    if plot.get("rivals"):
        ahead = min(len(route) - 1, 1 + turn * (len(route) - 1) // plot["limit"])
        swept = [k for k in dict.fromkeys(route[:ahead])
                 if k != plot["end"] and k in plot["fights"] and k not in state["cleared"]]
        if swept:
            state["cleared"].extend(swept)
            return "The rivals have cleared " + " and ".join(plot["names"][k] for k in swept) + "."
    return ""


def advance(plot, run, action="move"):
    """Call on arrival, rest, fight won, challenge resolved or a plot choice. Return new prose."""
    state = run.setdefault("plot", dict(time=0, previous=plot["start"], trail=[plot["start"]], cleared=[], solved=[],
                                        done=[], unsafe=[], line=0, rested=False))
    if goal(plot, run) != "exploring":
        return ""
    here = run["here"]
    notes = []
    if action == "move":
        if "discovery" in plot and here in plot["secrets"] and not state.get("secret"):
            notes.append(plot["discovery"])
            state["secret"] = True
        state["deciding"] = False
    elif action == "rest":
        state["rested"] = True
    elif action == "fight":
        state["cleared"].append(here)
    elif action == "solve":
        state["solved"].append(here)
    met_hunter = state.get("hunter") == here
    if action in ("move", "rest") and "clock" in plot:
        notes.append(_tick(plot, state, action, here))
    ending = None
    if "clock" in plot and (state["time"] > plot["limit"] or met_hunter or state.get("hunter") == here):
        state.update(result="lost", ending=plot["loss"])
        notes.append(state["ending"])
    elif action.startswith("plot:"):
        ending = int(action.split(":")[1])
    elif _ready(plot, state, here) and here == _next(plot, state):
        if here in plot["stations"]:
            state["done"].append(here)
            if here in plot["reports"]:
                notes.append(plot["reports"][here])
            if here == plot["reveal"]:
                notes.extend([plot["revelation"], plot["ask"]])
        elif here == plot["end"] and "carry" in plot:
            state["carrying"] = True
            notes.append(plot["carry"])
        elif "choices" in plot:
            state["deciding"] = True
        else:
            ending = 0
    if ending is not None:
        choice = ending
        if "bonus" in plot:
            bonus = {"secret": state.get("secret", False),
                     "swift": not state["rested"], "clear": all(k in state["cleared"] for k in plot["fights"]),
                     "early": state["time"] < len(plot["route"]) + 2}
            ending = int(bonus[plot["bonus"]])
        text = plot["endings"][ending]
        if "outcomes" in plot:
            text += " " + plot["outcomes"][choice]
        state.update(result="won", ending=text)
        notes.append(text)
    elif (action == "move" and here != plot["end"] and not state.get("carrying")
          and not any(notes) and state["line"] < len(plot["lines"])):
        notes.append(plot["lines"][state["line"]])
        state["line"] += 1
    return " ".join(filter(None, notes))
