"""Reading the files of a saved fight; one that this version cannot read is left as it is, for its owner to delete."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError


UNSUPPORTED_CODE = "COMBAT_SAVED_FIGHT_UNSUPPORTED"
UNSUPPORTED_MESSAGE = (
    "This fight was saved with an older version and can't continue — start a new one"
)
T = TypeVar("T", bound=BaseModel)


class UnsupportedSavedFight(ValueError):
    """This version cannot read the saved fight."""

    code = UNSUPPORTED_CODE

    def __init__(self, reason: str):
        super().__init__(UNSUPPORTED_MESSAGE)
        self.reason = reason


def read_saved_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UnsupportedSavedFight(f"{path.name}: {exc}") from exc


def read_saved_model(path: Path, model: type[T]) -> T:
    try:
        return model.model_validate(read_saved_json(path))
    except ValidationError as exc:
        raise UnsupportedSavedFight(f"{path.name}: {exc}") from exc
