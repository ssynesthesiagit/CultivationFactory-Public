"""One material, five facts: Harvest brings it in, Alchemy burns it, Formations buries it.

A Lot is ``{"name", "step" 1-6, "phase", "temper" -2..2, "virtue", "quality"}``.

What else is true of one Lot lies on the Lot itself, so that it goes wherever the Lot goes:
``sealed`` (the day until which it keeps, ``None`` for ever), ``shifted`` (its Temper has been
moved once), ``tag`` (the craft its first check has +1 in), ``packet`` (the name of the recipe
packet it is bound into) and ``seems`` (the facts its owner believes, until the Lot is used).

An act names a Lot by its place in ``record["lots"]`` and takes it out at once. Work in progress
holds the Lot itself, never a place in the list.
"""
from __future__ import annotations

GRADES = ("Common", "Uncommon", "Rare", "Very Rare", "Legendary", "Secret")  # step 1 to 6
PHASES = ("Wood", "Fire", "Earth", "Metal", "Water")  # each feeds the next and breaks the one after that
TEMPERS = {"Hot": 2, "Warm": 1, "Even": 0, "Cool": -1, "Cold": -2}
VIRTUES = ("Wakes", "Opens", "Shows", "Mends", "Feeds", "Carries", "Stills", "Binds", "Hides", "Kills", "Turns", "Hardens")  # the circle, from twelve o'clock
QUALITIES = ("Bruised", "Normal", "Pure", "Perfect")


def feeds(one: str, other: str) -> bool:
    return PHASES[(PHASES.index(one) + 1) % 5] == other


def breaks(one: str, other: str) -> bool:
    return PHASES[(PHASES.index(one) + 2) % 5] == other
