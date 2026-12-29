"""The Body Refining version of an Aspect's techniques: the Qi never leaves the body.

"Power and Elemental Aspects used through Body Refining express internally (touch, strikes, breath, aura, held weapons) unless a
Variant or Insight grants external projection" (Cultivator's Handbook, Martial Prowess and Aspects; 02_aspects_of_the_dao/
00_how_aspects_work.md says the same). A character whose only Path is Body Refining, and who has not taken the Insight that opens
the outward form of an Aspect, therefore uses every technique of it like this:

- one creature at a distance: touch;
- an area at a distance (sphere, cylinder): around the user, whom it helps but does not hurt. A lasting one moves with them, ground stays;
- a cube, a square or a wall: next to the user. A line or a cone runs out from them;
- a Reaction to somebody else: that one within reach. One that only guards the user still answers any distance.

Areas around the user, their own steps, auras, pushes and weapons are left alone. ``_OUTWARD``: what a variant's own line keeps."""

from __future__ import annotations

from typing import Any, Iterable

import path_keys
from factory_authoring import body_refining_variants
from factory_authoring.path_access import BODY, TYPED, access
from rule_files import rule_json

REACH = 5
BESIDE = "Your body's way: right beside you."
# Printed as "Vital Restoration" and "Biological / Spiritual Affliction", not as power Aspects; their Qi goes out all the same.
_SENT = ("tianxia.aspect.life", "tianxia.aspect.disease")
# "Gather Current range -10 ft" (Bellows Body).
_OUTWARD = {"AIR_BASE_GATHER_CURRENT": -10}
_OWN_STEPS = ("tianxia.talent.space.extended_fold_repeatable_twice",)  # lengthens the user's own step
_ROUND = ("sphere", "cylinder", "emanation")
_SENSES = ("read_creature", "gain_sense", "find_traps")
_LONGER = ("range_ft", "range_ft_by_cl", "add_range_ft", "add_range_ft_by_cl", "range_times")
_PICKS = ("extra_targets", "rider_targets", "choose_willing")
_ABOUT_YOU = {"hit", "attacked", "damaged", "missed", "critical_hit", "technique_targets", "save_forced", "drop_to_zero", "own_d20_fail",
              "own_save_succeeded", "starts_falling", "forced_moved"}


def _paths(owner_sheet: dict[str, Any]) -> set[str]:
    return set((owner_sheet.get("identity") or {}).get("path_ids") or (owner_sheet.get("path_and_subpath") or {}).get("path_record_ids") or [])


def path_synergies(owner_sheet: dict[str, Any], mechanics: dict[str, Any]) -> list[str]:
    """What each Aspect the character walks gives somebody of their Path (its "Path Synergies" lines). A Body Refiner who took the
    Insight that opens the outward form of an Aspect gave its body form up."""
    aspects = {str(key) for key in (owner_sheet.get("aspects_and_talents") or {}).get("aspect_record_ids") or []}
    paths = _paths(owner_sheet)
    return [key for key, row in mechanics.items() if row.get("kind") == "path_synergy" and row["aspect_id"] in aspects and row["path_id"] in paths
            and (not row.get("key_required") or row["key_required"] == path_keys.sheet_key(owner_sheet, row["path_id"]))
            and (not row.get("seated") or any(row["seated"] in owner_sheet["path_and_subpath"]["wheels"][place] for place in ("primary", "foundation")))
            and (row["path_id"] != BODY or body_refining_variants.selected(row["aspect_id"], owner_sheet)
                 or not body_refining_variants.default_variant(row["aspect_id"]))]


def inward_aspects(owner_sheet: dict[str, Any]) -> set[str]:
    """The power Aspects this character only uses through their body."""
    if _paths(owner_sheet) != {BODY}:
        return set()
    return {key for key, row in access().items() if (row.get("power", True) or key in _SENT) and BODY not in row.get("primary", [])
            and body_refining_variants.selected(key, owner_sheet)}


def far(reach: Any, ft: int = REACH) -> bool:
    return isinstance(reach, dict) and (reach.get("kind") in ("sight", "unlimited") or (reach.get("feet") or 0) > ft or bool(reach.get("feet_by_cl")))


def _helps(node: Any) -> bool:
    """Whether an area is there for the user's own side: a healing mist is for the one who breathes it out as well."""
    if isinstance(node, dict):
        return node.get("applies_to") == "allies_in_area" or node.get("type") in ("healing", "temp_hp") or _helps(list(node.values()))
    return isinstance(node, list) and any(map(_helps, node))


def _area(area: dict[str, Any], lasting: bool, effects: list[Any]) -> dict[str, Any]:
    ground = bool(area.get("terrain"))
    out = {"follows_owner": lasting and not ground, **area, "centered_on_self": True}
    if area.get("include_self") or _helps(effects):
        return out
    for effect in effects:
        if not effect.get("triggers") and effect.get("applies_to") == "creatures_in_area":
            effect["applies_to"] = "other_creatures_in_area"
    return {**out, "exclude_self": True}


def _reach(area: dict[str, Any] | None) -> dict[str, Any]:
    """How far away the middle of an area may lie so that it still begins at the user."""
    if not area or area.get("shape") in (*_ROUND, "cone", "line"):
        return {"kind": "self"} if area else {"kind": "touch", "feet": REACH}
    sizes = area.get("size_ft_by_cl") or [[1, 40, area["size_ft"]]]
    bands = [[low, high, -(-(size / 2 + 2.5) // 5) * 5] for low, high, size in sizes]
    return {"kind": "feet", "feet": int(bands[0][2]), "feet_by_cl": [[low, high, int(feet)] for low, high, feet in bands]}


def _effects(node: Any) -> Any:
    if isinstance(node, list):
        return [_effects(row) for row in node]
    if not isinstance(node, dict):
        return node
    out = {key: _effects(value) for key, value in node.items() if key != "range_for"}  # a state's longer range for some techniques
    if out.get("attack_kind") == "cultivation_ranged":
        out["attack_kind"] = "cultivation_melee"
    if out.get("type") in _PICKS and out.get("choose") is not False and (out.get("range_ft") or 0) > REACH:
        out["range_ft"] = REACH
        out.pop("range_ft_by_cl", None)
    return out


def _modifier(row: dict[str, Any]) -> dict[str, Any]:
    out = {key: _effects(value) if key == "effects" else value for key, value in row.items() if key not in _LONGER}
    if row.get("options"):  # "+30 feet" is no choice here
        out["options"] = [{**one, "modifier": _modifier(one["modifier"])} if one.get("modifier") else one for one in row["options"]
                          if not any(key in (one.get("modifier") or {}) for key in _LONGER)]
    size, laid_on = row.get("area_size_ft"), row.get("target_kind")
    area = {"shape": row.get("area_shape") or "sphere", "size_ft": size, "size_ft_by_cl": row.get("area_size_ft_by_cl")} if size else None
    if laid_on or area and area["shape"] not in _ROUND:  # it lies on the one who is touched, or begins at the user
        reach = [[1, 40, REACH]] if laid_on else _reach(area).get("feet_by_cl") or area["size_ft_by_cl"] or [[1, 40, size]]
        out.update(target_kind=laid_on or "CELL", range_ft_by_cl=reach, inward_line=_line(None if laid_on else area),
                   area_place={"centered_on_self": False, "follows_owner": False})
    elif area:
        out["area_stays"] = True
    return out


def _line(area: dict[str, Any] | None) -> str:
    if not area:
        return "Your body's way: by touch."
    if area["shape"] in _ROUND:
        return "Your body's way: around you" + (", and it moves with you." if area.get("follows_owner") else ".")
    return "Your body's way: out from you." if area["shape"] in ("cone", "line") else BESIDE


def _inward(row: dict[str, Any]) -> dict[str, Any]:
    from .factory_compiler import _is_self_teleport

    if (plus := _OUTWARD.get(row.get("mechanic_id"))) is not None:
        reach = row["range"]
        return {**row, "range": {**reach, "feet": reach["feet"] + plus,
                                 "feet_by_cl": [[low, high, feet + plus] for low, high, feet in reach.get("feet_by_cl") or []]}}
    effects = [effect for effect in row.get("effects") or [] if isinstance(effect, dict)]
    if row.get("weapon_delivery") or effects and all(effect.get("type") in _SENSES for effect in effects):
        return row
    out = {**{key: _effects(value) if key in ("effects", "answers") else value for key, value in row.items()}, "inward": True}
    if row.get("modifier"):
        out["modifier"] = _modifier(row["modifier"])
    if (row.get("activation") or {}).get("economy") == "reaction":
        return out
    if far(row.get("range")) and (effects or not row.get("options")) and not any(_is_self_teleport(effect) for effect in effects):
        area = row.get("area") if (row.get("area") or {}).get("size_ft") else None
        if not (area and area.get("centered_on_self")):
            out["range"] = _reach(area)
        if area and area.get("shape") in _ROUND:
            out["area"] = _area(area, (row.get("duration") or {}).get("kind") not in (None, "instant"), out["effects"])
        if out["range"] != row["range"]:
            out["inward_line"] = _line(out["area"] if area else None)
    if row.get("options"):  # each with what it does not say itself taken from the whole
        shared = {key: row[key] for key in ("range", "area", "duration") if row.get(key)}
        ways = [_inward({**shared, "effects": [], **option}) for option in row["options"]]
        out["options"] = [way for at, way in enumerate(ways) if all(
            {**way, "label": ""} != {**other, "label": ""} for other in ways[:at])]  # "melee reach or 60 feet" is one way now
        out.setdefault("inward_line", next((way["inward_line"] for way in ways if way.get("inward_line")), None))
    return out


def reaction_reach(row: dict[str, Any], kind: str, feet: int | None) -> int | None:
    """How near the one a Reaction answers has to be: for a body's Qi within reach, unless the user themselves is meant."""
    return min(feet, REACH) if feet and row.get("inward") and kind not in _ABOUT_YOU else feet


def reach_of_rules(passives: list[dict[str, Any]], mechanics: dict[str, Any]) -> list[dict[str, Any]]:
    """The same for what an ability does to somebody else's roll; an aura keeps its size."""
    def near(row: dict[str, Any]) -> dict[str, Any]:
        record = mechanics.get(row.get("feature_id")) or {}
        if not record.get("inward") or (record.get("area") or {}).get("centered_on_self") or not row.get("rules"):
            return row
        return {**row, "rules": [{**rule, "range_ft": REACH} if (rule.get("range_ft") or 0) > REACH else rule for rule in row["rules"]]}
    return [near(row) for row in passives]


def inward(ids: list[str], mechanics: dict[str, Any], owner_sheet: dict[str, Any]) -> dict[str, Any]:
    """The records with this character's Body Refining versions built in."""
    aspects = inward_aspects(owner_sheet)
    return {**mechanics, **{key: _inward(mechanics[key]) for key in ids if (mechanics.get(key) or {}).get("aspect_id") in aspects
                            and key not in _OWN_STEPS}} if aspects else mechanics


def inward_line(talent_id: str, path_ids: Iterable[str], insight_ids: Iterable[str] = ()) -> str | None:
    """How somebody of these Paths uses a technique through their body, in words; None: as it is printed."""
    row = rule_json(TYPED)["mechanics"].get(talent_id)
    sheet = {"identity": {"path_ids": list(path_ids)}, "aspects_and_talents": {"cultivation_insight_record_ids": list(insight_ids)}}
    return _inward(row).get("inward_line") if row and row.get("aspect_id") in inward_aspects(sheet) else None
