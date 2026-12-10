"""A character's Path key ability: the legal choices and the one recorded pick.

Body Refining's key ability is Strength, Dexterity or Constitution, Qi
Cultivation's is Intelligence or Charisma, each chosen once; Spirit Awakening's
is Wisdom (Cultivator's Handbook, 03_paths_and_multipathing.md:7-9). The Path
index files own the options. A character's pick is recorded once, on its Path
acquisition (the Stage 2 event's details, then the sheet's Path row and, for the
primary Path, identity.key_ability). This module reads the options and the
recorded pick; nothing here chooses a key for a character.

Writers (Stage 2 acquisition, the creator's step, the table's Grow add-path)
call checked(); readers (projector, combat compiler, table, plug-ins) call
sheet_key(). Legality is checked where a key is written, not on every read.
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Mapping

from app.core import FoundryError

ABILITY_NAMES = {
    "STR": "Strength", "DEX": "Dexterity", "CON": "Constitution",
    "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma",
}
# The creator's bounded choice that records one pick per Path ID.
CHOICE_FIELD = "path_key_ability_by_path_id"
BODY_REFINING = "tianxia.path.body_refining"
_AUTHORITY = Path(__file__).resolve().parent / "non_sphere_authority" / "authority"


@lru_cache(maxsize=1)
def _paths() -> dict[str, dict[str, Any]]:
    master = json.loads((_AUTHORITY / "Tianxia_Path_Index_Master_P2A.json").read_text(encoding="utf-8"))
    codes = {name: code for code, name in ABILITY_NAMES.items()}
    paths = {}
    for row in master["paths"]:
        index = json.loads((_AUTHORITY / row["index_file"]).read_text(encoding="utf-8"))
        options = tuple(codes[name] for name in index["path_profile"]["key_ability"]["options"])
        paths[row["canonical_id"]] = {"name": row["display_name"], "options": options}
    return paths


def _path(path_id: Any) -> dict[str, Any]:
    path = _paths().get(path_id) if isinstance(path_id, str) else None
    if path is None:
        raise FoundryError("PATH_KEY_PATH_UNKNOWN", "This is not one of the three Paths, so it has no key ability.",
                           details={"path_id": path_id}, status_code=409)
    return path


def _list(codes: tuple[str, ...]) -> str:
    names = [ABILITY_NAMES[code] for code in codes]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def is_path(value: Any) -> bool:
    """Whether a value is one of the three Path IDs."""
    return isinstance(value, str) and value in _paths()


def key_options(path_id: str) -> tuple[str, ...]:
    """The ability codes a Path allows as its key ability, from the Path index."""
    return _path(path_id)["options"]


def path_name(path_id: str) -> str:
    return _path(path_id)["name"]


def ability_code(value: Any) -> str | None:
    """STR..CHA for an ability code or its full name; None for anything else."""
    if not isinstance(value, str):
        return None
    text = value.strip().casefold()
    return next((code for code, name in ABILITY_NAMES.items() if text in (code.casefold(), name.casefold())), None)


def _missing(path_id: Any) -> FoundryError:
    if path_id in _paths():
        message = (f"No key ability is recorded for {path_name(path_id)}. "
                   f"Choose {_list(key_options(path_id))} as its permanent key ability.")
    else:
        message = "No key ability is recorded for this character's Path."
    options = list(key_options(path_id)) if path_id in _paths() else []
    return FoundryError("PATH_KEY_ABILITY_MISSING", message,
                        details={"path_id": path_id, "options": options}, status_code=409)


def checked(path_id: str, value: Any = None) -> str:
    """For writers: the legal pick for a Path acquisition.

    Returns the value if the Path allows it, or a one-option Path's only option
    when nothing was picked; otherwise refuses in plain words.
    """
    options = key_options(path_id)
    if value in (None, ""):
        if len(options) == 1:
            return options[0]
        raise _missing(path_id)
    code = ability_code(value)
    if code not in options:
        raise FoundryError(
            "PATH_KEY_ABILITY_ILLEGAL",
            f"{ABILITY_NAMES.get(code, str(value))} is not a key ability {path_name(path_id)} allows. "
            f"Choose {_list(options)}.",
            details={"path_id": path_id, "key_ability": value, "options": list(options)}, status_code=409,
        )
    return code


def proposal_key(rows, path_id: str) -> str:
    """The key ability a Stage 2 proposal's path_acquisition row records for a Path."""
    row = next((row for row in rows or () if isinstance(row, Mapping) and row.get("kind") == "path_acquisition"
                and row.get("record_id") == path_id), {})
    return checked(path_id, (row.get("parameters") or {}).get("key_ability"))


def event_key(event: Mapping[str, Any]) -> str:
    """The key ability a path_acquisition Advancement Event records in its details."""
    details = (event.get("advancement") or {}).get("details") or {}
    return checked((event.get("subject") or {}).get("record_id"), details.get("key_ability"))


def _primary_path_id(sheet: Mapping[str, Any]) -> Any:
    identity = sheet.get("identity") or {}
    block = sheet.get("path_and_subpath") or {}
    ids = list(identity.get("path_ids") or block.get("path_record_ids") or [])
    by_name = {path["name"]: path_id for path_id, path in _paths().items()}
    return (block.get("path_record_id") or identity.get("path_id") or (ids[0] if ids else None)
            or by_name.get(identity.get("path")))


def _path_rows(sheet: Mapping[str, Any]):
    for rows in ((sheet.get("path_and_subpath") or {}).get("paths"), (sheet.get("identity") or {}).get("paths")):
        if isinstance(rows, Mapping):
            rows = rows.values()
        for row in rows or []:
            if isinstance(row, Mapping):
                yield row


def sheet_key(sheet: Mapping[str, Any], path_id: str | None = None) -> str:
    """For readers: the key ability a sheet records for a Path (default: its primary Path).

    Reads the Path row's key_ability (path_and_subpath.paths, then
    identity.paths), or identity.key_ability for the primary Path. With nothing
    recorded, a one-option Path (Spirit Awakening) has its only option; any
    other Path raises PATH_KEY_ABILITY_MISSING.
    """
    primary = _primary_path_id(sheet)
    target = path_id or primary
    value = next((row.get("key_ability") for row in _path_rows(sheet)
                  if target is not None and row.get("path_id") == target and row.get("key_ability")), None)
    if value is None and target == primary:
        value = (sheet.get("identity") or {}).get("key_ability")
    if value:
        code = ability_code(value)
        if code is None:
            raise FoundryError("PATH_KEY_ABILITY_ILLEGAL", "The recorded key ability is not one of the six abilities.",
                               details={"path_id": target, "key_ability": value}, status_code=409)
        return code
    if target in _paths() and len(key_options(target)) == 1:
        return key_options(target)[0]
    raise _missing(target)


def _held_path_ids(sheet: Mapping[str, Any]) -> list[str]:
    identity = sheet.get("identity") or {}
    block = sheet.get("path_and_subpath") or {}
    held = [_primary_path_id(sheet), *(identity.get("path_ids") or block.get("path_record_ids") or []),
            *(row.get("path_id") for row in _path_rows(sheet))]
    return [path_id for path_id in dict.fromkeys(held) if is_path(path_id)]


def feature_key(sheet: Mapping[str, Any], path_id: str) -> str:
    """The key ability a Path's own feature uses ("your Body Refining key ability").

    The Path's recorded key. A synthetic sheet that grants the feature without
    holding its Path has no key for that Path, so the feature uses the sheet's
    own recorded key (sheet_key).
    """
    return sheet_key(sheet, path_id) if path_id in _held_path_ids(sheet) else sheet_key(sheet)


def recorded_keys(sheet: Mapping[str, Any]) -> dict[str, str]:
    """{path_id: key} for every Path the sheet holds whose key it records (or that has one option).

    Formula contexts pass this as path_key_abilities. A held Path with no
    recorded pick is left out, so a formula that needs its key fails with a
    FormulaError instead of taking a default.
    """
    keys = {}
    for path_id in _held_path_ids(sheet):
        try:
            keys[path_id] = sheet_key(sheet, path_id)
        except FoundryError as exc:
            if exc.code != "PATH_KEY_ABILITY_MISSING":
                raise
    return keys
