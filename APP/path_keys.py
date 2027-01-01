"""Path rules indexed by canonical ID. A character's chosen key lives on its acquisition and sheet."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Mapping

from app.core import FoundryError
from rule_files import rule_json

ABILITY_NAMES = {
    "STR": "Strength", "DEX": "Dexterity", "CON": "Constitution",
    "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma",
}


APP = Path(__file__).resolve().parent
ASPECTS = rule_json(APP / "authority/Tianxia_Aspect_Path_Access_R1.json")["aspects"]


def path_table(root: Path) -> dict[str, dict[str, Any]]:
    """Join each published Path index to its chassis and Aspect routes without changing the signed index."""
    authority = root / "non_aspect_authority/authority"
    master = rule_json(authority / "Tianxia_Path_Index_Master_P2A.json")
    codes = {name: code for code, name in ABILITY_NAMES.items()}
    paths = {}
    for row in master["paths"]:
        key = row["canonical_id"]
        index = rule_json(authority / row["index_file"])
        profile = index["path_profile"]
        # The index omits long rests and some weapon training. Read the printed chassis.
        chapter = (root / row["source"]["factory_path"]).read_text(encoding="utf-8")
        chassis = dict(re.findall(r"^\| \*\*(.+?)\*\* \| (.+?) \|$", chapter, re.M))
        paths[key] = {
            "name": row["display_name"], "introduction": row["introduction"], "compact": key.rsplit(".", 1)[1].upper(),
            "resource_id": row["resource_id"], "points": row["resource_name"],
            "pool": row["resource_id"].rsplit(".", 1)[1], "hit_die": int(profile["hit_die"][1:]),
            "options": tuple(codes[name] for name in profile["key_ability"]["options"]),
            "recovery": chassis["Recovery"], "armor": profile["armor_training"],
            "weapons": re.split(r"[;·] ", chassis["Armor & Weapons"])[1], "skills": profile["skills"],
            "subpath_levels": tuple(cl for feature in index["features"]
                                    if feature["feature_kind"] in ("subpath_selection", "subpath_feature_slot")
                                    for cl in feature["granted_at_cl"]),
            "primary": {aid for aid, entry in ASPECTS.items() if key in entry["primary"]},
            "open": {aid for aid, entry in ASPECTS.items() if key in entry["open"]},
            "conditional": {aid: entry["conditional"][key] for aid, entry in ASPECTS.items() if key in entry["conditional"]},
            "index": index, "index_file": row["index_file"],
        }
    return paths


PATHS = path_table(APP)
BY_NAME = {row["name"]: key for key, row in PATHS.items()}
BY_SHORT_NAME = {name.split()[0]: key for name, key in BY_NAME.items()}
COMPACT_TO_CANONICAL = {row["compact"]: key for key, row in PATHS.items()}
BY_RESOURCE = {row["resource_id"]: key for key, row in PATHS.items()}
BODY_REFINING = BY_SHORT_NAME["Body"]
QI_CULTIVATION = BY_SHORT_NAME["Qi"]
# Existing characters spend Qi first, then the other Paths in publication order.
POOLS = {key: PATHS[key]["pool"] for key in (QI_CULTIVATION, *PATHS)}
CORE_IDS = {pool: "resource:core." + pool for pool in POOLS.values()}
CP_POOLS = tuple(CORE_IDS.values())
POOL_NAMES = {CORE_IDS[pool]: PATHS[key]["points"] for key, pool in POOLS.items()}
POOL_KEYS = {row["points"].lower(): row["pool"] for row in PATHS.values()}


def pool_key(name: str) -> str:
    return POOL_KEYS.get(name.lower(), name.lower())


QI_SOURCES = (QI_CULTIVATION + ".", "tianxia.subpath.qi.")


def subpath_due(path_id: str, cl: int) -> bool:
    levels = PATHS[path_id]["subpath_levels"]
    return bool(levels) and cl >= levels[0]


def _path(path_id: Any) -> dict[str, Any]:
    path = PATHS.get(path_id) if isinstance(path_id, str) else None
    if path is None:
        raise FoundryError("PATH_KEY_PATH_UNKNOWN", "This is not a known Path, so it has no key ability.",
                           details={"path_id": path_id}, status_code=409)
    return path


def _list(codes: tuple[str, ...]) -> str:
    names = [ABILITY_NAMES[code] for code in codes]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def is_path(value: Any) -> bool:
    """Whether a value is a known Path ID."""
    return isinstance(value, str) and value in PATHS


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
    if path_id in PATHS:
        message = (f"No key ability is recorded for {path_name(path_id)}. "
                   f"Choose {_list(key_options(path_id))} as its permanent key ability.")
    else:
        message = "No key ability is recorded for this character's Path."
    options = list(key_options(path_id)) if path_id in PATHS else []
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


def event_key(event: Mapping[str, Any]) -> str:
    """The key ability a path_acquisition Advancement Event records in its details."""
    details = (event.get("advancement") or {}).get("details") or {}
    return checked((event.get("subject") or {}).get("record_id"), details.get("key_ability"))


def _primary_path_id(sheet: Mapping[str, Any]) -> Any:
    identity = sheet.get("identity") or {}
    block = sheet.get("path_and_subpath") or {}
    ids = list(identity.get("path_ids") or block.get("path_record_ids") or [])
    return (block.get("path_record_id") or identity.get("path_id") or (ids[0] if ids else None)
            or BY_NAME.get(identity.get("path")))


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
    if target in PATHS and len(key_options(target)) == 1:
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
