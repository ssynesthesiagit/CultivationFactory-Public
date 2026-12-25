"""Map lights an ability has put out, recorded as a fight event: the replay reducer puts them into state.ambient_override."""
from __future__ import annotations

from typing import Any

AMBIENT_EVENT = "AMBIENT_SET"


def merge_ambient(current: dict[str, Any], delta: dict[str, Any]) -> dict[str, Any]:
    return {"put_out": [*(current.get("put_out") or ()), *delta["put_out"]]}
