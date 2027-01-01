"""A birth or a later find, independent of Path, Core and Foundation."""
import json
from pathlib import Path

from .realm_bands import REALMS

BODIES = {row["id"]: row for row in json.loads(Path(__file__).with_name("rules").joinpath("spiritual_bodies.json").read_text())}


def options():
    for mastered in (False, True):
        for key, row in BODIES.items():
            yield {"id": key + (":mastered" if mastered else ""), "name": row["name"] + (" (mastered)" if mastered else ""),
                   "group": "After the ordeal" if mastered else "By birth or discovery",
                   "line": row["always"] + " " + row["price"]}


def abilities(being, cl, hp):
    """Resolve the rows at the current level before the fight is sealed."""
    key = being["spiritual_body"]
    row = BODIES[key]
    realm = sum(cl >= level for _, level in REALMS)
    mastered = being["mastered"]
    price = 1 if mastered else realm
    values = {"$hp": hp, "$cost": price, "$double": 2 * price, "$reach": 5 * realm, "$length": realm * (2 if cl >= 21 else 1),
              "$return": realm * 5 if cl >= 15 else 5, "$economy": "BONUS_ACTION" if cl >= 21 else "ACTION",
              "$flight": 10 * realm + (10 if cl >= 21 else 5), "$ten": 10 * realm, "$eight": 8 * realm}

    def resolve(value):
        if isinstance(value, list):
            return [resolve(v) for v in value if not isinstance(v, dict) or v.get("from", 1) <= cl]
        if isinstance(value, dict):
            return {k: resolve(v) for k, v in value.items() if k != "from"}
        return values.get(value, value)

    result = {}
    for part, text in (("trait", "always"), ("price", "price"), ("gift", "gift"), ("drink", "drink"), ("sound", "gift")):
        if part != "trait" and part not in row["rules"]:
            continue
        source = f"spiritual.{key}.{part}"
        data = resolve(row["rules"].get(part, {}))
        if part == "trait":
            data["effects"] = [{"type": "on_event", "event": "initiative", "by": "self", "effects": [
                {"type": "state", "name": row["name"], "label": row["always"], "applies_to": "self", "duration": "until_end_of_scene"}]}]
        if loss := data.pop("healing_loss", 0):
            # The first point always comes through. All amounts share one round limit.
            data["effects"] = [{"type": "on_event", "event": "healing_offered", "on": "self", "by": "other",
                                "to": "subject", "limit": "once_per_round", "least": n + 1,
                                **({"below": n + 2} if n < loss else {}),
                                "effects": [{"type": "healing_reduction", "pending_gain": True, "formula": str(n)}]}
                               for n in range(loss + 1)]
        for stage in data.pop("stages", []):
            data.update(stage)
        result[source] = {"mechanic_id": source, "kind": "spiritual_body", "aspect_id": None,
                          "name": row["name"] if part == "gift" else f"{row['name']} ({part})",
                          "text": row[text], "activation": {"economy": "passive"}, "range": {"kind": "self"},
                          "duration": {"kind": "instant"}, "cost": [], "effects": [], **data}
        if part == "gift":
            result[source]["use_limit"] = "twice_per_scene" if mastered else "once_per_scene"
    return result
