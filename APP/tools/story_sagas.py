"""From APP run python -m tools.story_sagas to follow the same 900 days in three empty worlds."""
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from story import sagas
from story.world import DAY, World
from tests.story_play import Sheets


def run(folder, seed):
    world = World(folder)
    world.seed, world.bodies = seed, Sheets(folder)
    courses, marks, busy = defaultdict(list), Counter(), Counter()
    elapsed = idle = 0
    with world.saving():
        for day in range(901):
            world.set("clock", day * DAY)
            writes = world.db.total_changes
            before = perf_counter()
            sagas.go_on(world, day)
            took = perf_counter() - before
            elapsed += took
            if world.db.total_changes == writes:
                idle += took
            else:
                state = world.setting("sagas")
                for key, story in (state["live"] | state["ended"]).items():
                    if story["since"] == day:
                        act = sagas.book()[key]["acts"][story["act"]]
                        courses[key].append(f"{story['act']}@{day}")
                        marks.update(mark[0] for mark in act["marks"])
            if day:
                busy[len(state["live"])] += 1
    print(f"Seed {seed}: {len(state['ended'])} ended, {len(state['live'])} live, {len(state['waiting'])} waiting. {elapsed:.4f}s including {idle:.4f}s idle.")
    print("Days by live count", dict(sorted(busy.items())), "Marks", dict(marks))
    for key in sagas.book():
        print(key, " ".join(courses[key]) or "waiting")
    assert max(busy) <= 4
    world.db.close()


if __name__ == "__main__":
    sagas.book()
    with TemporaryDirectory(prefix="story-sagas-") as folder:
        for seed in (13, 37, 81):
            run(Path(folder) / str(seed), seed)
