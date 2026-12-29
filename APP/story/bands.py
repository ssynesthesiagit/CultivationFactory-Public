"""The crews outside the towns, their camps, their people and their work."""
from __future__ import annotations

from functools import lru_cache
from random import Random
import re

from . import atlas, houses, mortal


@lru_cache(maxsize=None)
def every(land: str) -> dict[str, dict]:
    out = {}
    for block in re.split(r"^## ", (mortal.REGIONS / f"{land}_bands.md").read_text(encoding="utf-8"), flags=re.M)[1:]:
        head, *work = block.split("### ")
        title, what, *lines = head.strip().splitlines()
        kind, how, town, country, levels, boss = what.split(" | ")
        level, path = boss.split()
        one = {key.lower(): value for key, value in (line.split(": ", 1) for line in lines if line)}
        jobs = {}
        for name, (where, about), wrongs in houses.blocks("## " + "## ".join(work)):
            place, hours, danger = where.split(" | ")
            jobs[name] = {"title": name, "place": place, "hours": int(hours), "danger": int(danger), "about": about, "wrongs": wrongs}
        at = atlas.beside(land, atlas.towns(land)[town]["at"], Random(title), (40, 160))
        out[title] = one | {"title": title, "kind": kind, "force": how == "force", "town": town, "country": country, "levels": list(map(int, levels.split())), "level": int(level),
                            "path": {"body": "Body Refining", "qi": "Qi Cultivation", "spirit": "Spirit Awakening"}[path], "at": at, "jobs": jobs}
    return out
