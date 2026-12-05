"""How a hand-written test character records its Path key abilities.

A character's key for each Path is a recorded, permanent choice among that Path's allowed abilities
(owner ruling 2026-11-27: the Body key is STR, DEX or CON; the Qi key is INT or CHA). Nothing reads a
default for a sheet that lacks one. A test sheet records its keys here, through the rule an acquisition
uses (path_keys.acquisition_key), so no test file carries a key rule of its own.
"""
from path_keys import ability_code, acquisition_key, canonical_path_id, path_key_options, sheet_path_ids

BODY = "tianxia.path.body_refining"
QI = "tianxia.path.qi_cultivation"
# The pick of a test character whose test does not turn on which allowed key it holds.
PICKS = {BODY: "CON", QI: "INT"}


def path_key(path, pick=None):
    """The key a test character records for ``path`` (a Path id or its display name).

    ``pick`` is the character's choice; without one the shared pick stands in. Either is checked against
    the Path's own options, and a Path with one option takes it.
    """
    path_id = canonical_path_id(path)
    options = path_key_options(path_id)
    return acquisition_key(path_id, {"key_ability_options": options}, pick or PICKS.get(path_id))


def take_path(sheet, path, pick=None):
    """Make ``path`` (a Path id or its display name) the first Path of a built ``sheet``; return the sheet.

    A test that builds a sheet on one Path and then moves it to another calls this, so the Path and its key
    change together. The key the sheet already records stays when the new first Path allows it; otherwise
    the sheet records ``pick`` or the shared pick, as path_key gives it.
    """
    identity = sheet["identity"]
    identity["path"] = path
    primary, _ = sheet_path_ids(sheet)
    if pick is not None or ability_code(identity.get("key_ability")) not in path_key_options(primary):
        identity["key_ability"] = path_key(primary, pick)
    return sheet


def record_path_keys(sheet, picks=None):
    """Record a key for every Path ``sheet`` owns that has none yet; return the sheet.

    The primary Path's key is identity.key_ability. Every other Path keeps its key on its own row, in the
    list path_keys.sheet_key reads; a missing row is added in the shape level-up writes. A key that is
    already recorded is left alone. The identity and Path blocks are replaced, not edited in place, so a
    sheet built by spreading a shared constant never writes into that constant.
    """
    picks = picks or {}
    primary, path_ids = sheet_path_ids(sheet)
    identity = dict(sheet.get("identity") or {})
    block = sheet.get("path_and_subpath")
    block = dict(block) if isinstance(block, dict) else {}
    in_block = bool(block.get("paths"))
    rows = [dict(row) if isinstance(row, dict) else row
            for row in (block.get("paths") or identity.get("paths") or [])]
    level = identity.get("cultivation_level")
    for path_id in path_ids:
        if path_id == primary:
            if ability_code(identity.get("key_ability")) is None:
                identity["key_ability"] = path_key(path_id, picks.get(path_id))
            continue
        row = next((row for row in rows if isinstance(row, dict) and row.get("path_id") == path_id), None)
        if row is None:
            row = {"path_id": path_id, "effective_cl": level if type(level) is int else 1}
            rows.append(row)
        if ability_code(row.get("key_ability")) is None:
            row["key_ability"] = path_key(path_id, picks.get(path_id))
    sheet["identity"] = identity
    if rows and (in_block or not identity.get("paths")):
        block["paths"] = rows
        sheet["path_and_subpath"] = block
    elif rows:
        identity["paths"] = rows
    return sheet
