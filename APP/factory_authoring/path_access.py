"""Which Paths may learn which Aspects (what a body's Qi may reach: combat/body_variants.py).

authority/Tianxia_Aspect_Path_Access_R1.json holds each Aspect's printed Primary / Secondary / Rare Path lines. A Path
not listed cannot learn the Aspect (Ash lists Qi Cultivation and Spirit Awakening only). Conditional routes map a Path id to true for an un-gated printed route, or to a gate dict carrying any_owned_record_ids (the Venom Body Method/Scripture unlock); can_learn treats every non-dict route as a free route.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from rule_files import rule_json

APP = Path(__file__).resolve().parents[1]
ACCESS = APP / "authority" / "Tianxia_Aspect_Path_Access_R1.json"
TYPED = APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
BODY = "tianxia.path.body_refining"


@lru_cache(maxsize=1)
def _mechanics() -> dict[str, dict[str, Any]]:
    rows = rule_json(TYPED)["mechanics"]
    return {key: {"aspect_id": row.get("aspect_id")} for key, row in rows.items()}


def access() -> dict[str, Any]:
    return rule_json(ACCESS)["aspects"]


def mechanic(talent_id: str) -> dict[str, Any] | None:
    return _mechanics().get(talent_id)


def can_learn(aspect_id: str, paths: Iterable[str], owned_ids: Iterable[str] = ()) -> bool:
    entry = access().get(aspect_id)
    paths = set(paths)
    if entry is None or not paths:
        return True  # an unknown Aspect, or no Path chosen yet: nothing to check
    if paths & {*entry["primary"], *entry["open"]}:
        return True
    owned = set(owned_ids)
    return any(path in paths and (not isinstance(route, dict) or
               bool(owned.intersection(route.get("any_owned_record_ids", ()))))
               for path, route in entry["conditional"].items())


def blocked(choice_id: str, paths: Iterable[str], aspect_of_route: dict[str, str] | None = None,
            owned_ids: Iterable[str] = ()) -> str | None:
    """Why this choice is not for a character of these Paths, or None."""
    paths = set(paths)
    if not paths:
        return None
    aspect_id = (aspect_of_route or {}).get(choice_id) or (choice_id if choice_id in access() else None)
    row = None if aspect_id else mechanic(choice_id)
    if row is not None:
        aspect_id = row.get("aspect_id")
    if aspect_id and not can_learn(aspect_id, paths, owned_ids):
        return f"{access()[aspect_id]['name']} is not an Aspect your Path can learn"
    return None
