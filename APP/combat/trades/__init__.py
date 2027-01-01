"""What a character owns and has done in Harvest, Alchemy and Formations.

It is one entry of kind "trades" among the character's items, so it goes wherever the items go: the table, a fight
and The Story.  ``{"lots": [...], "harvest": {...}, "alchemy": {...}, "formations": {...}}``.
"""
from __future__ import annotations


def of(items) -> dict:
    """The character's own record, made on first use (``items`` is the list that the item store saves)."""
    held = next((row for row in items if row["kind"] == "trades"), None)
    if held is None:
        held = {"item_uid": "trades", "kind": "trades", "name": "Trades", "record": {"lots": []}}
        items.append(held)
    return held["record"]


def coin(kit, record) -> int:
    """The character's money in Copper Cash: the kit's own, and what the trades have paid and earned since."""
    return (kit.get("coin_cc") or 0) + record.get("purse", {}).get("cc", 0)


def health(record, maximum, cl) -> list:
    """What the trades have done to the character's maximum HP: [(how much, why or until when)]. ``maximum``: without it."""
    harvest, alchemy, formations = (record.get(trade) or {} for trade in ("harvest", "alchemy", "formations"))
    day, furnace = harvest.get("day", 0), alchemy.get("furnace") or {}
    rows = [(-int(maximum * row["share"]), f"for {left} more day{'s' * (left > 1)}") for row in harvest.get("bled", ()) if (left := row["until"] - day) > 0]
    rows += [(row["max_hp"], "until you gain a level") for row in formations.get("payments", ()) if "max_hp" in row and row["cl"] == cl]
    if furnace.get("body"):
        rows.append((-cl * furnace["cracks"], "until your Cracks are mended"))
    rows.append((cl * (alchemy.get("impurity", 0) >= 3), "from Impurity"))
    return [row for row in rows if row[0]]


def maximum_hp(record, maximum, cl) -> int:
    """The character's maximum HP, in the Workshop and in a fight."""
    return max(1, maximum + sum(by for by, _ in health(record, maximum, cl)))
