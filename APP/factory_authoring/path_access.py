"""A Path may learn its primary and open Aspects, plus conditional routes whose requirements it meets."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from path_keys import ASPECTS, BODY_REFINING as BODY, PATHS
from rule_files import rule_json

APP = Path(__file__).resolve().parents[1]
TYPED = APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"


@lru_cache(maxsize=1)
def _mechanics() -> dict[str, dict[str, Any]]:
    rows = rule_json(TYPED)["mechanics"]
    return {key: {"aspect_id": row.get("aspect_id")} for key, row in rows.items()}


def access() -> dict[str, Any]:
    return ASPECTS


def mechanic(talent_id: str) -> dict[str, Any] | None:
    return _mechanics().get(talent_id)


def lessons_only(paths):
    return bool(paths) and all(PATHS[p]["index"]["path_profile"].get("lessons_only") for p in paths)


def first_gu(choices, seed):
    """Deal three Wild Gu of the clan's two families and a fourth from any family. The first is the Heart."""
    from random import Random
    rng = Random(seed)
    data = rule_json(TYPED)
    wild = {k: v["family"] for k, v in data["living_aspects"].items()
            if data["mechanics"][v["base"]]["grade"] == 1 and not v.get("access")}
    clan = choices.get("clan_families") or rng.sample(sorted(set(wild.values())), 2)
    bred = [k for k in wild if wild[k] in clan]
    tempers = PATHS[choices["path"][0]]["index"]["tempers"]
    return [{"kind": key, "grade": "Wild", "heart": i == 0, "awake": True, "temper": rng.choice(tempers)}
            for i, key in enumerate([*rng.choices(bred, k=3), rng.choice(list(wild))])]


def can_learn(aspect_id: str, paths: Iterable[str], owned_ids: Iterable[str] = (), *, taught: bool = False) -> bool:
    paths = set(paths)
    if lessons_only(paths):
        return aspect_id in rule_json(TYPED)["living_aspects"]
    if aspect_id not in ASPECTS or not paths:
        return True
    owned = set(owned_ids)
    for key in paths & PATHS.keys():
        path = PATHS[key]
        if aspect_id in path["primary"] or aspect_id in path["open"]:
            return True
        if aspect_id in path["conditional"]:
            route = path["conditional"][aspect_id]
            if not isinstance(route, dict) or (taught and route.get("teacher")) or owned.intersection(route.get("any_owned_record_ids", ())):
                return True
    return False


def blocked(choice_id: str, paths: Iterable[str], aspect_of_route: dict[str, str] | None = None,
            owned_ids: Iterable[str] = (), learned: Iterable[str] = ()) -> str | None:
    """Why this choice is not for a character of these Paths, or None."""
    paths = set(paths)
    if not paths:
        return None
    aspect_id = (aspect_of_route or {}).get(choice_id) or (choice_id if choice_id in access() else None)
    row = None if aspect_id else mechanic(choice_id)
    if row is not None:
        aspect_id = row.get("aspect_id")
    # The Background and Sect Trial already granted access to this Aspect.
    if aspect_id in learned and any(PATHS[key]["index"]["path_profile"].get("background_access") for key in paths):
        return None
    if aspect_id and not can_learn(aspect_id, paths, owned_ids):
        return f"{access()[aspect_id]['name']} is not an Aspect your Path can learn"
    return None
