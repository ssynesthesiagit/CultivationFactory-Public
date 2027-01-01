"""Martial manuals: books that teach finished techniques.

A technique out of a manual is an ability with some of its talents built in, and it is only that. Whoever has learned it does it exactly
as it is written: they can change nothing about it, and it teaches them neither the ability nor the talents it is made of. rules/manuals.json
holds the books, from a loose paper to the legacy of a fighter; a book that somebody has written in play is whole in the row of whoever
owns a copy (``"book"``). Here their techniques become abilities of their own for a fight (combat/factory_compiler.py): each is put together by itself,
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
#: So many manuals somebody can live by: the first technique out of each of them costs nothing.
ACTIVE = 5


@lru_cache(maxsize=1)
def _library() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    printed = {book["id"]: book for book in rule_json(LIBRARY)["manuals"]}
    return printed, _taught(printed.values())


def _taught(shelf: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {row["id"]: {"aspect": book["aspect"], **row, "book": book["id"], "cl": max(book["cl"], row.get("cl", 1))} for book in shelf for row in book["techniques"]}


def _written(sheet: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    return {row["id"]: row["book"] for row in (sheet or {}).get("manuals") or [] if "book" in row}


def books(sheet: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Every manual by its id, with those that somebody wrote and this character owns."""
    return {**_library()[0], **own} if (own := _written(sheet)) else _library()[0]


def techniques(sheet: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Every technique of these manuals by its id, with the ``book`` it is in, its Aspect, and the level it is written for."""
    return {**_library()[1], **_taught(own.values())} if (own := _written(sheet)) else _library()[1]


def ways(book: dict[str, Any]) -> list[str]:
    """The Aspects a manual teaches of, its own first."""
    return list(dict.fromkeys([book["aspect"], *(row.get("aspect", book["aspect"]) for row in book["techniques"])]))


def kind(book: dict[str, Any]) -> str:
    """What sort of book it is and how much it teaches: "Half a book, 2 techniques"."""
    many = len(book["techniques"])
    return f"{ {'paper': 'A loose paper', 'slip': 'A jade slip', 'half': 'Half a book', 'legacy': 'The legacy of a fighter'}.get(book.get('form'), 'A book')}, {many} technique{'s' * (many > 1)}"


def dice(cl: int) -> int:
    """So many d6 are rolled for the manuals that somebody of this level owns."""
    return min((cl - 1) // 5, 3) + 1


def studied(rows: list[dict[str, Any]], keys: Iterable[str]) -> list[dict[str, Any]]:
    """The manuals somebody owns, with these techniques learned out of them too."""
    return [{**row, "learned": [*row["learned"], *(key for key in keys if techniques()[key]["book"] == row["id"])]} if "learned" in row else row for row in rows]


def price(opened: set[str], books: list[str]) -> int:
    """How many of these techniques take the place of an extra art, for somebody who has learned out of the ``opened`` books already."""
    return len(books) - min(max(ACTIVE - len(opened), 0), len(set(books) - opened))


def learned(sheet: dict[str, Any]) -> list[str]:
    """The techniques a character has learned out of its manuals."""
    return [key for row in sheet.get("manuals") or [] for key in row["learned"]]


def contents(book: str, sheet: dict[str, Any] | None = None) -> str:
    """What a manual is and the techniques in it."""
    row = books(sheet)[book]
    return "\n".join([row["about"], *([f"By {row['by']}. {row['fights']}"] if row.get("fights") else []), *[f"**{one['name']}.** {made_of(one['id'], sheet)}. {one['says']}" for one in row["techniques"]]])


def text(key: str, sheet: dict[str, Any] | None = None) -> str:
    """What a technique does, in the printed words of the ability and the talents it is made of."""
    from .status_text import printed_rules

    design, printed = techniques(sheet)[key], printed_rules()
    lines = [[line for line in printed[part].strip().splitlines() if not line.startswith("#")] for part in (design["base"], *design.get("with", ()))]
    return "\n".join([design["says"], f"It is {made_of(key, sheet)}, always in this one way: nothing can be added to it or changed.", *[line for part in lines for line in part]])


def made_of(key: str, sheet: dict[str, Any] | None = None) -> str:
    """The ability a technique is and what is built into it: "Darkness with Hungry Darkness"."""
    from .tabletop import _authority_index

    design, printed = techniques(sheet)[key], _authority_index()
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
        design = techniques(sheet)[key]
        parts = [design["base"], *design.get("with", ())]
        own = of_level({part: printed[part] for part in parts}, cl)
        own = upgraded(parts, with_added(parts, own, cl), cl)
        if design.get("option"):
            base = own[design["base"]]
            base["options"] = [row for row in base["options"] if row["label"] == design["option"]]
            # A fixed form cannot switch into a state it explicitly replaces.
            excluded = {name for option in base["options"] for effect in option.get("effects", ()) for name in effect.get("ends", ())}
            if excluded and base.get("while_active"):
                base["while_active"] = [step for step in base["while_active"] if not any(
                    effect.get("type") == "state" and effect["name"] in excluded for effect in step["effects"])]
        ids, own = while_active(parts, own, cl)
        filled = with_repeats(ids, {**printed, **own})
        steps = "|".join(re.escape(part) + r"(?=\+)" for part in parts)
        own = json.loads(re.sub(rf'"(?:{re.escape(design["base"])}(?=["#])|{steps})', f'"{key}', json.dumps({part: filled[part] for part in ids})))
        own = _dealing(own, design["damage"]) if design.get("damage") else own
        made.update({at: own for at in own if at.split("+")[0] == key})
    return made


def _itself(at: str, own: dict[str, Any], sheet: dict[str, Any]) -> bool:
    """Whether this is the technique, or how it goes in some state, and not a step that comes after it."""
    return at in techniques(sheet) or own[at].get("form_of") == at.split("+")[0]


def records(sheet: dict[str, Any], made: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The learned techniques, and the steps that belong to them, as abilities by id."""
    done = {}
    for at, own in made.items():
        key = at.split("+")[0]
        done[at] = {**own[at], "text": text(key, sheet), **({"name": techniques(sheet)[key]["name"], "one_way": "option" in techniques(sheet)[key]} if _itself(at, own, sheet) else {"part_of": key})}
    return done


def built_in(sheet: dict[str, Any], made: dict[str, dict[str, Any]], built: dict[str, dict[str, Any]], primary: str, pools: Any, foundation: Any) -> dict[str, dict[str, Any]]:
    """The techniques taken out of ``built``, each with its talents in it and at its full price."""
    from .factory_compiler import apply_modifiers

    done = {}
    for key, own in made.items():
        rows = {at: built.pop(at) for at in [at for at, row in built.items() if row["typed"].get("source") == key]}
        for row in rows.values():
            row["name"] = own[key]["name"] if _itself(key, own, sheet) else row["name"]
        apply_modifiers(rows, list(own), own, primary, pools, foundation_resource=foundation, option_index={key: list(rows)})
        for at, row in rows.items():
            full = max([row, *row.get("variants", ())], key=lambda one: sum(part.axis != "payment" for part in one["variant"].choices) if one.get("variant") else 0)
            typed = {name: value for name, value in full["typed"].items() if name not in ("variant_of", "modifier", "augments", "replacement", "option_of", "option_label")}
            done[at] = {**full, "name": row["name"], "action_id": row["action_id"], "typed": {**typed, "text": text(key.split("+")[0], sheet)}, "variants": [], "variant": None, "loadout": None}
    return done


def as_taught(sheet: dict[str, Any], made: dict[str, dict[str, Any]], actions: list[Any], aspect_names: dict[str, str], cost_of: Any, pool: str) -> list[Any]:
    """The techniques' actions under the names their manuals give them, with the areas they leave. An area keeps its printed name: that is
    how the rules of its technique find it ("while inside your Smoke Veil")."""
    from .factory_compiler import _zone_abilities
    from .zones import shape_costs, shaped_spec

    done = []
    for action in actions:
        key = action.parameters["typed"]["source"]
        design = techniques(sheet)[key.split("+")[0]]
        name, talents = design["name"] if _itself(key, made[key], sheet) else action.display_name, design.get("with", ())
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
