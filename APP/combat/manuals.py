"""Martial manuals: books that teach finished techniques.

A technique out of a manual is an ability with some of its talents built in, and it is only that. Whoever has learned it does it exactly
as it is written: they can change nothing about it, and it teaches them neither the ability nor the talents it is made of. rules/manuals.json
holds the books. Here their techniques become abilities of their own for a fight (combat/factory_compiler.py): each is put together by itself,
out of its own parts, so that nothing else its user knows can reach it.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from rule_files import rule_json

LIBRARY = Path(__file__).resolve().parent / "rules" / "manuals.json"


@lru_cache(maxsize=1)
def books() -> dict[str, dict[str, Any]]:
    """Every manual by its id."""
    return {book["id"]: book for book in rule_json(LIBRARY)["manuals"]}


@lru_cache(maxsize=1)
def techniques() -> dict[str, dict[str, Any]]:
    """Every technique that a manual teaches, by its id, with the ``book`` it is in."""
    return {row["id"]: {**row, "book": book["id"], "aspect": book["aspect"]} for book in books().values() for row in book["techniques"]}


def dice(cl: int) -> int:
    """So many d6 are rolled for the manuals that somebody of this level owns."""
    return min((cl - 1) // 5, 3) + 1


def studied(rows: list[dict[str, Any]], keys: Iterable[str]) -> list[dict[str, Any]]:
    """The manuals somebody owns, with these techniques learned out of them too."""
    return [{**row, "learned": [*row["learned"], *(key for key in keys if techniques()[key]["book"] == row["id"])]} if "learned" in row else row for row in rows]


def learned(sheet: dict[str, Any]) -> list[str]:
    """The techniques a character has learned out of its manuals."""
    return [key for row in sheet.get("manuals") or [] for key in row["learned"]]


def contents(book: str) -> str:
    """What a manual is and the techniques in it."""
    row = books()[book]
    return "\n".join([row["about"], *[f"**{one['name']}.** {made_of(one['id'])}. {one['says']}" for one in row["techniques"]]])


def text(key: str) -> str:
    """What a technique does, in the printed words of the ability and the talents it is made of."""
    from .status_text import printed_rules

    design, printed = techniques()[key], printed_rules()
    lines = [[line for line in printed[part].strip().splitlines() if not line.startswith("#")] for part in (design["base"], *design.get("with", ()))]
    return "\n".join([design["says"], f"It is {made_of(key)}, always in this one way: nothing can be added to it or changed.", *[line for part in lines for line in part]])


def made_of(key: str) -> str:
    """The ability a technique is and what is built into it: "Darkness with Hungry Darkness"."""
    from .tabletop import _authority_index

    design, printed = techniques()[key], _authority_index()
    built = [*([design["option"]] if design.get("option") else ()), *(printed[talent]["name"] for talent in design.get("with", ()))]
    return printed[design["base"]]["name"] + (f" with {' and '.join(built)}" if built else "") + (f", dealing {design['damage'].title()} damage" if design.get("damage") else "")


def _dealing(value: Any, kind: str) -> Any:
    """The same rules with every damage whose type may be chosen dealt as ``kind``."""
    if isinstance(value, list):
        return [_dealing(row, kind) for row in value]
    if not isinstance(value, dict):
        return value
    fixed = {"damage_types": [kind]} if value.get("type") in ("damage", "extra_damage") and kind in (value.get("damage_types") or ()) else {}
    return {**{name: _dealing(row, kind) for name, row in value.items()}, **fixed}


def worlds(sheet: dict[str, Any], printed: dict[str, Any], cl: int) -> dict[str, dict[str, Any]]:
    """What each learned technique is made of, by the technique's id: its ability, with the one way to use it that the manual shows, and its
    talents. The ability goes by the technique's id here and in what its parts say of it, so no rule about the ability finds the technique.
    What can be done only while the technique lasts ("throw the pearl") stands beside it as "technique+step"."""
    from .factory_compiler import of_level, upgraded, while_active, with_added, with_repeats

    made = {}
    for key in learned(sheet):
        design = techniques()[key]
        parts = [design["base"], *design.get("with", ())]
        own = of_level({part: printed[part] for part in parts}, cl)
        own = upgraded(parts, with_added(parts, own, cl), cl)
        if design.get("option"):
            own[design["base"]]["options"] = [row for row in own[design["base"]]["options"] if row["label"] == design["option"]]
        ids, own = while_active(parts, own, cl)
        filled = with_repeats(ids, {**printed, **own})
        steps = "|".join(re.escape(part) + r"(?=\+)" for part in parts)
        own = json.loads(re.sub(rf'"(?:{re.escape(design["base"])}(?=["#])|{steps})', f'"{key}', json.dumps({part: filled[part] for part in ids})))
        own = _dealing(own, design["damage"]) if design.get("damage") else own
        made.update({at: own for at in own if at.split("+")[0] == key})
    return made


def _itself(at: str, own: dict[str, Any]) -> bool:
    """Whether this is the technique, or how it goes in some state, and not a step that comes after it."""
    return at in techniques() or own[at].get("form_of") == at.split("+")[0]


def records(made: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The learned techniques, and the steps that belong to them, as abilities by id."""
    done = {}
    for at, own in made.items():
        key = at.split("+")[0]
        done[at] = {**own[at], "text": text(key), **({"name": techniques()[key]["name"], "one_way": "option" in techniques()[key]} if _itself(at, own) else {"part_of": key})}
    return done


def built_in(made: dict[str, dict[str, Any]], built: dict[str, dict[str, Any]], primary: str, pools: Any, foundation: Any) -> dict[str, dict[str, Any]]:
    """The techniques taken out of ``built``, each with its talents in it and at its full price."""
    from .factory_compiler import apply_modifiers

    done = {}
    for key, own in made.items():
        rows = {at: built.pop(at) for at in [at for at, row in built.items() if row["typed"].get("source") == key]}
        for row in rows.values():
            row["name"] = own[key]["name"] if _itself(key, own) else row["name"]
        apply_modifiers(rows, list(own), own, primary, pools, foundation_resource=foundation, option_index={key: list(rows)})
        for at, row in rows.items():
            full = max([row, *row.get("variants", ())], key=lambda one: sum(part.axis != "payment" for part in one["variant"].choices) if one.get("variant") else 0)
            typed = {name: value for name, value in full["typed"].items() if name not in ("variant_of", "modifier", "augments", "replacement", "option_of", "option_label")}
            done[at] = {**full, "name": row["name"], "action_id": row["action_id"], "typed": {**typed, "text": text(key.split("+")[0])}, "variants": [], "variant": None, "loadout": None}
    return done


def as_taught(made: dict[str, dict[str, Any]], actions: list[Any], aspect_names: dict[str, str], cost_of: Any, pool: str) -> list[Any]:
    """The techniques' actions under the names their manuals give them, with the areas they leave. An area keeps its printed name: that is
    how the rules of its technique find it ("while inside your Smoke Veil")."""
    from .factory_compiler import _zone_abilities
    from .zones import shape_costs, shaped_spec

    done = []
    for action in actions:
        key = action.parameters["typed"]["source"]
        design = techniques()[key.split("+")[0]]
        name, talents = design["name"] if _itself(key, made[key]) else action.display_name, design.get("with", ())
        action = _zone_abilities([action], made[key], list(made[key]), aspect_names, cost_of, pool)[0]
        typed, costs = action.parameters["typed"], dict(action.costs)
        if spec := typed.get("zone_spec"):
            shapes = [talent for talent in talents if talent in (spec.get("shapes") or {})]
            for resource, amount in shape_costs(spec, shapes).items():
                costs[resource] = costs.get(resource, 0) + amount
            spec, _ = shaped_spec(None, None, spec, free=shapes)
            typed = {**typed, "zone_spec": {**{at: value for at, value in spec.items() if at not in ("family", "shapes", "pair", "default_shape")}}}
        done.append(action.model_copy(update={"display_name": name, "costs": tuple(costs.items()), "parameters": {**action.parameters, "typed": typed}}))
    return done
