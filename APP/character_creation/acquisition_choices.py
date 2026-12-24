"""Source-defined acquisition choices, shared by the builder and combat compilation.

A choice is owner input, never a grant. A sealed project snapshot transports it;
the consumer must independently verify that the character acquired the parent
feature. Void-Touched Cultivator's permanent Void Scar is the first entry: it is
chosen once when the Secret Law is acquired, and it can only be changed by the
major story procedure its printed text names.
"""
import json
from pathlib import Path

from app.core import FoundryError

FIELD = "character.choices.acquisition"
DEFINITIONS = Path(__file__).resolve().parents[1] / "combat/rules/acquisition_choices.json"


def definitions() -> dict[str, dict]:
    return json.loads(DEFINITIONS.read_text(encoding="utf-8"))


def _valid_value(definition: dict, value: object) -> bool:
    if definition.get("value_type") == "text":
        return (isinstance(value, str) and value == value.strip()
                and 1 <= len(value) <= int(definition.get("maximum_length", 500))
                and all(ord(char) >= 32 for char in value))
    return isinstance(value, str) and value in (definition.get("options") or [])


def validate(selected_record_ids, selections, *, require_complete=True) -> dict[str, str]:
    """Validate exact options for the selected parents; never choose for an owner."""
    offered = {key: row for key, row in definitions().items()
               if row["parent_id"] in selected_record_ids}
    supplied = selections or {}
    if not isinstance(supplied, dict) or set(supplied) - set(offered):
        raise FoundryError("ACQUISITION_CHOICE_UNOWNED", "Choose only for a selected feature.")
    missing = [row for key, row in offered.items() if key not in supplied]
    if require_complete and missing:
        raise FoundryError("ACQUISITION_CHOICE_REQUIRED",
                           "Choose the feature's starting option before acquiring it.",
                           details={"choices": missing})
    for key, value in supplied.items():
        if not _valid_value(offered[key], value):
            raise FoundryError("ACQUISITION_CHOICE_INVALID",
                               "Choose one of the printed options.",
                               details={"choice": offered[key]})
    return dict(supplied)


def for_acquisition(project: dict, parent_id: str) -> dict[str, str]:
    """Bind a native builder acquisition event to its already recorded owner choices.

    A parent proposed after blueprint creation without its choice blocks the
    grant and presents the exact choice instead of inventing a default. Other
    parents' choices are neither granted nor copied into this event.
    """
    wanted = {key for key, row in definitions().items() if row["parent_id"] == parent_id}
    if not wanted:
        return {}
    rows = [row.get("value") for row in project.get("user_locks", []) if row.get("field") == FIELD]
    values = rows[0] if len(rows) == 1 and isinstance(rows[0], dict) else {}
    return validate([parent_id], {key: values[key] for key in wanted if key in values})
