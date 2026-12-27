"""Fights where no player is: a great day that none of them has gone to, a war that goes on without them, somebody who goes after a beast, a killing in the night.

No dice decide them. Whatever comes to blows among the people of a land is written down here, and the table has the game fight it out like any
other fight (arena.py), one after the other, beside whatever is being played. Only then does it have an end, which is dated back to its own day.
What has not been fought when the game stops is fought when it starts again.
"""
from __future__ import annotations

from . import mind


def begins(world, kind: str, land: dict, place: int, rings: list[list[list[dict]]], at: int, **more) -> None:
    """In each ring one side of all those in it is left in the end. ``kind`` says what becomes of it (table.ENDS), out of ``more``."""
    for one in sum(sum(rings, []), []):
        world.change(one["id"], data={**one["data"], "level": mind.level(one)})
    world.set("afar", [*waiting(world), {"kind": kind, "land": land["key"], "place": place, "rings": [[[one["id"] for one in side] for side in ring] for ring in rings], "at": at, **more}])


def waiting(world) -> list[dict]:
    return world.setting("afar", [])


def down(fought: dict) -> list[list[int]]:
    """Who of either side had nothing left when it was over."""
    return [[one["id"] for one in side if fought["each"][one["id"]]["hp"] <= 0] for side in fought["sides"]]
