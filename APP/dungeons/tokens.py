"""Paint seeded guests in walking order. The table can open before the painter does."""
from collections import deque
from functools import partial
import logging
import subprocess
import threading

from combat import fight_stream, portraits
from creatures import beast

from story import mortal
from . import draft


def key(foe):
    # The same roll can buy a different body on another difficulty.
    form = foe.get("build", {}).get("template", "")
    if "picture" in foe:
        return f"guest-resident-{foe['seed']}"
    kind = foe.get("animal") or mortal.slug(foe["path"])  # the seed tells two of a Path apart; a file name has room for 64 letters
    return f"guest-{kind}-{foe['seed']}-{foe['level']}" + ("-" + form if form else "")


def nearby(plan):
    rooms = plan["rooms"]
    seen, todo = set(), deque([plan["entrance"]])
    while todo:
        here = todo.popleft()
        if here not in seen:
            seen.add(here)
            yield from rooms[here]["foes"]
            todo.extend(rooms[here]["exits"].values())


# Give pack mates different silhouettes and values even when their species is the same.
COATS = ("jet black, icy blue highlights", "snow white, glowing gold highlights",
         "deep russet with cream stripes", "slate grey with a white blaze")
POSES = ("facing the viewer", "side view, facing left", "dynamic pose facing right", "three-quarter view")
FACES = ("a bearded man with iron grey hair", "a stern woman with black braids",
         "a young man with an auburn topknot", "a woman with short silver hair")


def prompt(state, place, foe, variant):
    if "picture" in foe:
        subject = f"{foe['picture']}, centered, clear silhouette. {foe['sign']}."
    elif "build" in foe:
        made = beast.build(**foe["build"])
        body = made["body"]
        element = made.get("cultivation", {}).get("dao", {}).get("verb", "").partition(".")[0]
        mark = portraits.LOOKS["templates"].get(foe["build"].get("template"), COATS[variant % len(COATS)])
        pose = POSES[variant % len(POSES)]
        if "gun" in foe["build"]:
            mark += ", glowing insects crawling in and out of its coat"
        if "Fly " in body["speed"]:
            pose += ", flying with both wings spread wide"
        aura = element.replace("_", " ") + " aura" if element else "wild"
        subject = (f"no humans, animal focus, full body, {body['name']}. A {body['size']} {body['name']}, "
                   f"{pose}, {mark}. Dungeon {foe['role']}, {aura}. The whole animal fills the center, "
                   f"its entire silhouette clearly visible.")
    else:
        choices = draft(state.creation.rules(), foe)["choices"]
        path = portraits.LOOKS["paths"][mortal.slug(foe["path"])].split(",")[0]
        clothes = portraits.LOOKS["backgrounds"][choices["background"][0].split(".")[-1]].split(",")[0]
        aspect = (foe["aspect"] or "beetle").removeprefix("Way of ").lower()
        role = "regal master with an ornate crown" if foe["role"] == "lord" else "martial disciple"
        subject = (f"anime illustration, bust portrait of an adult {role}, {FACES[variant % len(FACES)]}, "
                   f"{path}, wearing {clothes}. Luminous {aspect} markings on the cheeks and embroidered "
                   f"{aspect} patterns on the collar. Entire head centered, framed from hair to shoulders.")
    return (f"masterpiece, best quality, score_7, safe, solo, painterly fantasy game art, dramatic rim light, "
            f"dark mood. {subject} Behind the subject, {place}, dim and blurred, filling the background to every edge.")


_pending = {}
_lock = threading.Lock()
_worker = None


def _jobs():
    while True:
        with _lock:
            if not _pending:
                return
            path, job = next(iter(_pending.items()))
        try:
            yield job
        finally:
            with _lock:
                _pending.pop(path, None)


def _paint():
    global _worker
    while True:
        with _lock:
            if not _pending:
                _worker = None
                return
            first = next(iter(_pending))
        try:
            portraits.paint_batch(_jobs())
        except (OSError, subprocess.SubprocessError, portraits.TabletopError):
            logging.exception("Could not start Anima for %s", first)
            with _lock:
                _pending.pop(first, None)


def _ready(table, name):
    for match in fight_stream.subscribed_matches():
        section = table._map_section(match) or {}
        if name in section.get("dungeon_tokens", {}).values():
            fight_stream.publish_changed(match)


def prepare(state, plan, room=None):
    global _worker
    table = state.agent_seats.table
    store = table._token_store()
    variants = {}
    with _lock:
        for foe in (room["foes"] if room and room.get("watch") else nearby(plan)):
            group = (foe.get("animal"), foe.get("build", {}).get("template"))
            variant = variants.setdefault(group, foe["seed"])
            variants[group] += 1
            if room is not None and foe not in room["foes"]:
                continue
            name = key(foe)
            path = store.path(name)
            if not path.is_file():
                look = partial(prompt, state, plan["look"], foe, variant)
                _pending.setdefault(path, (store, name, foe["seed"], look, partial(_ready, table)))
        if _pending and _worker is None:
            _worker = threading.Thread(target=_paint, daemon=True, name="dungeon-portraits")
            _worker.start()


def painting(table, foes):
    store = table._token_store()
    with _lock:
        return any(store.path(key(foe)) in _pending for foe in foes)
