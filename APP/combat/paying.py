"""Which pool of Cultivation Points pays what a character of two Paths uses.

The player picks the pool on the ability itself. While the character is compiled, a price in CP stays ``CP``: the ability, its
ways to pay and everything added to it are priced once, whichever pool pays. ``settle`` then writes the pool in and keeps the
prices it wrote over in the row's ``paid_by``, so another pool can be written in later, also in a fight that is going on. A
character of one Path never has a price in ``CP``.

The picks are {key: pool}. The key is the id of the ability, without its options and what is added to it. A fighter the
computer plays goes on to the next pool once the picked one cannot pay all of the ability, and to the fullest when none can.
"""
from __future__ import annotations

import copy
from typing import Any, Iterator

import path_keys

CP = "resource:core.cp"


def payers(mechanic: dict[str, Any], pools: Any) -> list[str]:
    """The pools that may pay the ability's CP: its own Path's for a Path feature, never nectar for an Aspect."""
    own = path_keys.POOLS.get(str(mechanic.get("path_id") or ""))
    if own in pools:
        return [own]
    return [pool for pool in pools if pool != "nectar" or not mechanic.get("aspect_id")] or ["qi"]


def once_each(ways: list[tuple[int, list[tuple[str, int]], str]], pools: Any) -> list[tuple[int, list[tuple[str, int]], str]]:
    """The ways to pay (number, costs, words), each price once: "3 Stamina or 3 CP" is 3 CP when the character has Stamina."""
    covered = {tuple(sorted((path_keys.CORE_IDS[pool] if name == CP else name, amount) for name, amount in costs)): (costs, words)
               for _number, costs, words in ways if any(name == CP for name, _ in costs) for pool in pools}
    kept: dict[tuple, tuple[int, list[tuple[str, int]], str]] = {}
    for number, costs, words in ways:
        costs, words = covered.get(tuple(sorted(costs)), (costs, words))
        kept.setdefault(tuple(sorted(costs)), (number, costs, words))
    return list(kept.values())


def settle(actions: list[Any], groups: list[list[dict[str, Any]]], short: str, picks: dict[str, str],
           pools: list[str]) -> tuple[list[Any], list[list[dict[str, Any]]]]:
    """The compiled actions, and the ``groups`` of answers and triggers, with every price in CP paid from the pool picked for its
    ability, else from the first that may pay. What was added to an ability, and a trigger of its own, go by its pick."""
    marks = {action.source_definition_id: {name: mark[name] for name in ("key", "pools")} for action in actions
             if (mark := (action.parameters.get("typed") or {}).get("paid_by"))}

    def settled(action):
        of = action.parameters.get("shape_of") or (action.parameters.get("typed") or {}).get("variant_of") \
            or (action.variant.base_key if action.variant else action.source_definition_id)
        row = _settled(action.model_dump(mode="json"), marks.get(of) or {"key": of, "pools": pools}, picks)
        return type(action).model_validate(row)

    return list(map(settled, actions)), [
        [_settled(copy.deepcopy(row), marks.get(f"action:typed.{short}.{row['feature_id']}") or {"key": f"reaction:typed.{row['feature_id']}", "pools": pools}, picks)
         for row in rows] for rows in groups]


def _settled(row: dict[str, Any], unsaid: dict[str, Any], picks: dict[str, str]) -> dict[str, Any]:
    """The row settled; ``unsaid`` is what it goes by when it does not say so itself."""
    places = [[list(path), price] for path, price in _places(row)]
    paid_by = _holder(row).pop("paid_by", unsaid)
    if places or "potency" in paid_by:
        _holder(row)["paid_by"] = {**paid_by, "at": places}
        _pay(row, _wanted(paid_by, picks))
    return row


def choices(*groups: Any) -> dict[str, list[Any]]:
    """{key: [the pools that may pay, its highest price]} of everything whose pool can be picked."""
    found: dict[str, list[Any]] = {}
    for holder in (_holder(row) for rows in groups for row in rows):
        if (paid_by := holder.get("paid_by")) and len(paid_by["pools"]) > 1:
            amounts = [amount for _path, price in paid_by["at"] if price != CP for name, amount in _pairs(price) if name == CP]
            found[paid_by["key"]] = [paid_by["pools"], max([*amounts, (found.get(paid_by["key"]) or [0, 0])[1]])]
    return found


def shown(row: dict[str, Any]) -> dict[str, Any] | None:
    """What the page needs to offer the choice, {key, pool, pools}; None when there is none."""
    paid_by = _holder(row).get("paid_by")
    return {name: paid_by[name] for name in ("key", "pool", "pools")} if paid_by and len(paid_by["pools"]) > 1 else None


def refresh(engine: Any, picked: dict[str, dict[str, str]], by_hand: Any) -> None:
    """The engine's prices, as the fight stands: ``picked`` are the picks made during it, {actor: picks}; the fighters that
    are not in ``by_hand`` are the computer's."""
    wanted = {}
    for bundle in engine.typed_bundle_documents:
        if paying := bundle.get("paying"):
            actor_id = bundle["actor_id"]
            picks = picked.get(actor_id, paying["picks"])
            wanted[actor_id] = picks if actor_id in by_hand else _by_computer(engine.state.actors[actor_id].resources, paying["choices"], picks)
    apply(engine, wanted)


def _by_computer(left: dict[str, int], offered: dict[str, list[Any]], picks: dict[str, str]) -> dict[str, str]:
    held = {pool: left.get(path_keys.CORE_IDS[pool], 0) for pools, _most in offered.values() for pool in pools}
    return {key: next((pool for pool in sorted(pools, key=lambda pool: pool != picks.get(key)) if held[pool] >= most), max(pools, key=held.get))
            for key, (pools, most) in offered.items()}


def apply(engine: Any, picks: dict[str, dict[str, str]]) -> None:
    """These picks, {actor: picks}, on the running engine. A copy the engine made of an ability, such as a technique set aside
    for later, keeps the price it was made with."""
    if picks == getattr(engine, "paying", {}):
        return
    engine.paying = picks
    catalog = dict(engine.action_catalog)
    for bundle in engine.typed_bundle_documents:
        if (mine := picks.get(bundle["actor_id"])) is None:
            continue
        for name in (action["source_definition_id"] for action in bundle["action_catalog"]):
            if _changes(paid_by := (catalog[name].parameters.get("typed") or {}).get("paid_by"), mine):
                row = catalog[name].model_dump(mode="json", exclude_none=True)
                _pay(row, _wanted(paid_by, mine))
                catalog[name] = type(catalog[name]).model_validate(row)
        for rows in (engine.typed_reaction_rows, engine.typed_passive_rows):
            rows[bundle["actor_id"]] = [_repaid(row, mine) for row in rows[bundle["actor_id"]]]
    engine.action_catalog = catalog


def _repaid(row: dict[str, Any], picks: dict[str, str]) -> dict[str, Any]:
    if _changes(row.get("paid_by"), picks):
        row = copy.deepcopy(row)
        _pay(row, _wanted(row["paid_by"], picks))
    return row


def _wanted(paid_by: dict[str, Any], picks: dict[str, str]) -> str:
    pick = picks.get(paid_by["key"])
    return pick if pick in paid_by["pools"] else paid_by["pools"][0]


def _changes(paid_by: dict[str, Any] | None, picks: dict[str, str]) -> bool:
    return paid_by is not None and _wanted(paid_by, picks) != paid_by["pool"]


def _holder(row: dict[str, Any]) -> dict[str, Any]:
    """Where the row says who pays it: an action among its rules, an answer or a trigger on the row itself."""
    return row["parameters"].get("typed") or {} if "parameters" in row else row


def _pay(row: dict[str, Any], pool: str) -> None:
    holder = _holder(row)
    paid_by = holder["paid_by"] = {**holder["paid_by"], "pool": pool}
    for path, price in paid_by["at"]:
        place = row
        for step in path[:-1]:
            place = place[step]
        place[path[-1]] = paid(price, path_keys.CORE_IDS[pool])
    if "potency" in paid_by:  # {pool: what it adds}, e.g. Qi Technique Potency
        holder["numbers"] = {**{name: value for name, value in holder["numbers"].items() if name != "potency"},
                             **({"potency": paid_by["potency"][pool]} if pool in paid_by["potency"] else {})}


def _priced(row: Any) -> bool:
    return (isinstance(row, (list, tuple)) and len(row) == 2 and isinstance(row[0], str) and isinstance(row[1], int)
            or isinstance(row, dict) and row.keys() == {"resource_id", "amount"})


def _places(value: Any, path: tuple = ()) -> Iterator[tuple[tuple, Any]]:
    """Every price in ``value`` that names CP: where it stands and what stands there."""
    if isinstance(value, dict):
        if CP in value:
            yield path, value
        for key, part in value.items():
            yield from _places(part, (*path, key))
    elif isinstance(value, (list, tuple)):
        if value and all(map(_priced, value)):
            if any(CP in (row.values() if isinstance(row, dict) else row) for row in value):
                yield path, value
        else:
            for at, part in enumerate(value):
                yield from _places(part, (*path, at))
    elif value == CP:
        yield path, value


def _pairs(price: Any) -> Any:
    """(resource, amount) of a price, in each of the forms one is written in."""
    return price.items() if isinstance(price, dict) else ((row["resource_id"], row["amount"]) if isinstance(row, dict) else row for row in price)


def paid(price: Any, pool: str) -> Any:
    """The price with the resource ``pool`` for CP. What one resource pays twice is one amount."""
    if price == CP:
        return pool
    total: dict[str, int] = {}
    for name, amount in _pairs(price):
        name = pool if name == CP else name
        total[name] = total.get(name, 0) + amount
    if isinstance(price, dict):
        return total
    return [{"resource_id": name, "amount": amount} if isinstance(price[0], dict) else [name, amount] for name, amount in total.items() if amount]
