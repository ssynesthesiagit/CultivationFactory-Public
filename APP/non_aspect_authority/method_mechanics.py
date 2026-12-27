"""What a Method does: its share of each pool it feeds, as a formula, and the features of its circulation."""

from copy import deepcopy
from typing import Any

from .book import methods

METHOD_MECHANICS_SCHEMA = "TianxiaFoundry.MethodMechanicalAuthority.v1"
METHOD_MECHANICS_PACK_VERSION = "0.6.0-mechanics.1"


def compile_method_mechanics(method: dict[str, Any]) -> dict[str, Any]:
    """A Method of the book with one formula for every pool it feeds; creation and the table work them out."""
    return {
        "schema": METHOD_MECHANICS_SCHEMA,
        "method_id": method["method_id"],
        "per_path_resource_profiles": deepcopy(method["per_path_resource_profiles"]),
        "resource_modifiers": sorted(({
            "resource_id": row["resource_id"],
            "formula": {
                "schema_version": "TianxiaFoundry.SafeFormula.v1",
                "formula_id": f"ns1r.{method['method_id']}.{row['path_id'].lower()}.resource-delta.v1",
                "root": {"op": "multiply", "terms": [{"op": "constant", "value": row["delta_proficiency_bonus_units"]}, {"op": "pb"}]},
            },
        } for row in method["per_path_resource_profiles"]), key=lambda row: row["resource_id"]),
        "activation_min_cl": 1,
        "refill_current": False,
    }


def primary_id(sheet: dict[str, Any], fallback: str = "") -> str:
    method = sheet.get("method") or {}
    if fallback and not method.get("table_acquired"):
        return fallback  # Existing creation-authority state, until Grow records its own transition.
    if method.get("state") in ("active", "acquired") and method.get("record_id"):
        return str(method["record_id"])
    identity, cultivation = sheet.get("identity") or {}, sheet.get("cultivation") or {}
    value = identity.get("primary_method_id") or cultivation.get("primary_method_id") or cultivation.get("primary_method")
    return str((value.get("method_id") if isinstance(value, dict) else value) or fallback or "")


def owned_features(sheet: dict[str, Any]) -> list[dict[str, Any]]:
    """What the circulation of the Primary Method gives this character at their level."""
    method = methods().get(primary_id(sheet))
    return [row for row in method["features"] if row["cl"] <= int((sheet.get("identity") or {}).get("cultivation_level") or 1)] if method else []
