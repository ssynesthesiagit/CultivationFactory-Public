"""Public source-learning adapter contract, used by table advancement.

Acquisitions remain in the existing Aspect advancement rows. No engine source
adapter offers a learning choice, so there are no options and any submitted
choice is refused. This module neither grants talents nor interprets
individual source rules.
"""
from typing import Any

from .tabletop import TabletopError


def options(sheet: dict, talents: list[dict]) -> list[dict]:
    return []


def prepare(sheet: dict, sphere_id: str, choice: Any, talents: list[dict], *, gm: bool) -> dict | None:
    if choice is not None:
        raise TabletopError("TABLETOP_LEARNING_UNKNOWN", "This Aspect has no such learning choice.", 400)
    return None
