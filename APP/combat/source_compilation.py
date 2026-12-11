"""Source-effective passive compilation for native mixed-attainment characters.

Used by factory_compiler for the passive-trait compiler below
(``_compile_passive_traits``, formerly the ext passive_traits module). It remains a pure
transform with the entire ownership set, so prerequisites and combinations are
never hidden. Numeric variants run
only at character compilation, never during combat or menu enumeration.

The passive-trait rows it appends, and the runtime queries that read them
(forced movement, standing cost, effective size, climb capabilities, escape
modes), live below in this module.
"""
from collections.abc import Mapping
from copy import deepcopy
from typing import Any, Iterator


def compile_passives(rows, info, numbers_by_source):
    """Seal each feature's rows using its own numbers, preserving default rows.

    Existing pure hooks need not understand a new numeric-map API. Evaluate one
    isolated variant per distinct nondefault number set, then take only that
    variant's source-owned rows. The default pass controls unrelated/source-less
    rows. Preserve default order and retain newly admitted variant-only rows.
    """
    # _compile_passive_traits always returns a row list (never None).
    variants = []
    for source, numbers in numbers_by_source.items():
        if numbers == info["numbers"]:
            continue
        group = next((group for group in variants if group[0] == numbers), None)
        if group is None:
            group = (numbers, set())
            variants.append(group)
        group[1].add(source)
    if not variants:
        return _compile_passive_traits(rows, info)

    defaults = _compile_passive_traits(deepcopy(rows), deepcopy(info))
    replacements = {}
    for numbers, sources in variants:
        variant_info = deepcopy(info)
        variant_info["numbers"] = dict(numbers)
        compiled = _compile_passive_traits(deepcopy(rows), variant_info)
        for source in sorted(sources):
            replacements[source] = [row for row in compiled if row.get("feature_id") == source]

    # Replace in place rather than grouping all rows of a source together:
    # different providers can append interleaved rows whose priority matters.
    last = {row.get("feature_id"): index for index, row in enumerate(defaults)}
    remaining = {source: iter(replacement) for source, replacement in replacements.items()}
    result = []
    for index, row in enumerate(defaults):
        source = row.get("feature_id")
        if source not in replacements:
            result.append(row)
            continue
        replacement = next(remaining[source], None)
        if replacement is not None:
            result.append(replacement)
        if index == last[source]:
            result.extend(remaining[source])
    for source, replacement in remaining.items():
        if source not in last:
            result.extend(replacement)
    return result


# Passive traits (formerly the ext passive_traits module): source-agnostic,
# always-on traits carried by the existing passive bundle. An owned, reviewed
# feature-block spec may carry ``passive_traits`` alongside its ordinary block.
# The strict compile transform validates and copies those traits into
# ``typed_passives``; runtime queries read the retained bundle and, while a
# condition is held, the trait rows its data carries under ``passive_traits``.
# Missing traits do not change existing rows, actions, events or saved state. These
# traits have no conditional activation, replacement tiers or resource costs.
# Escape modes apply only to a supplied, live Grappled hold on the creature
# rolling, and only when that hold's source actor owns the compiled trait.

BLOCK = "passive_trait"
_FIELDS = {
    "forced_movement_reduction": frozenset({"kind", "distance_ft"}),
    "standing_cost": frozenset({"kind", "cost_ft"}),
    "effective_size": frozenset({"kind", "steps", "roles", "purposes"}),
    "grapple_escape_mode": frozenset({"kind", "mode", "checks", "saves"}),
    "movement_speed_grant": frozenset({"kind", "mode", "basis", "numerator", "denominator"}),
    "climb_capability": frozenset({
        "kind", "climb_virtual_wall", "climb_virtual_hold_condition",
        "climb_virtual_hold_turns", "climb_virtual_hold_label", "climb_ceiling",
        "climb_live_test", "climb_check_modes", "climb_check_abilities",
        "climb_check_choice_name", "climb_check_choice_source",
        "climb_without_check", "climb_as_difficult_ground", "requires_owned_ids",
    }),
}
_ROLES = frozenset({"act", "resist"})
_PURPOSES = frozenset({"forced", "shove", "grapple", "prone", "comparison", "brutal_shove", "overrun", "carrying", "wrestling"})
_MODES = frozenset({"ADVANTAGE", "DISADVANTAGE"})
_GRAPPLED = frozenset({"condition:typed.grappled", "condition:core.grappled"})


def _validated_trait(value: Any, feature_id: str) -> dict[str, Any]:
    """Reject unexpressed constraints instead of silently granting a broad trait."""
    prefix = f"Invalid passive trait for {feature_id}"
    if not isinstance(value, dict):
        raise ValueError(f"{prefix}: each trait must be an object")
    kind = value.get("kind")
    if not isinstance(kind, str) or kind not in _FIELDS:
        raise ValueError(f"{prefix}: unsupported kind")
    if set(value) != _FIELDS[kind]:
        raise ValueError(f"{prefix}: fields must be {', '.join(sorted(_FIELDS[kind]))}")
    if kind in {"forced_movement_reduction", "standing_cost", "effective_size"}:
        field = {"forced_movement_reduction": "distance_ft", "standing_cost": "cost_ft", "effective_size": "steps"}[kind]
        minimum = 1 if field == "steps" else 0
        if type(value[field]) is not int or value[field] < minimum:
            raise ValueError(f"{prefix}: {field} must be an integer of at least {minimum}")
    if kind == "climb_capability":
        for field in ("climb_virtual_wall", "climb_ceiling",
                      "climb_without_check", "climb_as_difficult_ground"):
            if type(value[field]) is not bool:
                raise ValueError(f"{prefix}: {field} must be a boolean")
        if value["climb_live_test"] not in ("", "free_hand"):
            raise ValueError(f"{prefix}: climb_live_test must name a supported live test")
        hold_turns = value["climb_virtual_hold_turns"]
        if type(hold_turns) is not int or hold_turns < 0:
            raise ValueError(f"{prefix}: climb_virtual_hold_turns must be a nonnegative integer")
        hold_condition = value["climb_virtual_hold_condition"]
        if not isinstance(hold_condition, str) or not isinstance(value["climb_virtual_hold_label"], str):
            raise ValueError(f"{prefix}: virtual-hold condition and label must be strings")
        if hold_turns > 0 and not value["climb_virtual_wall"]:
            raise ValueError(f"{prefix}: a virtual-hold length requires the virtual wall")
        if hold_turns > 0 and not hold_condition.startswith("condition:"):
            raise ValueError(f"{prefix}: a virtual-hold length requires its condition id")
        if hold_turns == 0 and hold_condition:
            raise ValueError(f"{prefix}: a virtual-hold condition requires a positive hold length")
        if hold_turns > 0 and not value["climb_virtual_hold_label"]:
            raise ValueError(f"{prefix}: a virtual hold requires its player-facing label")
        for field, allowed in (("climb_check_modes", _MODES), ("climb_check_abilities", frozenset({"STR", "DEX"}))):
            choices = value[field]
            if (not isinstance(choices, list) or any(not isinstance(choice, str) or choice not in allowed for choice in choices)
                    or len(set(choices)) != len(choices)):
                raise ValueError(f"{prefix}: {field} must be a list of distinct supported values")
        for field in ("climb_check_choice_name", "climb_check_choice_source"):
            if not isinstance(value[field], str):
                raise ValueError(f"{prefix}: {field} must be a string")
        if bool(value["climb_check_choice_name"]) != bool(value["climb_check_choice_source"]):
            raise ValueError(f"{prefix}: a climbing choice name and source come together")
        requires = value["requires_owned_ids"]
        if (not isinstance(requires, list) or any(not isinstance(item, str) or not item for item in requires)
                or len(set(requires)) != len(requires)):
            raise ValueError(f"{prefix}: requires_owned_ids must be a list of distinct feature ids")
    if kind == "movement_speed_grant":
        if value["mode"] != "climb" or value["basis"] != "walk":
            raise ValueError(f"{prefix}: only walking-derived climb is supported")
        if any(type(value[key]) is not int or value[key] <= 0 for key in ("numerator", "denominator")):
            raise ValueError(f"{prefix}: ratio must contain positive integers")
    if kind == "effective_size":
        for field, allowed in (("roles", _ROLES), ("purposes", _PURPOSES)):
            choices = value[field]
            if (not isinstance(choices, list) or not choices
                    or any(not isinstance(choice, str) or choice not in allowed for choice in choices)
                    or len(set(choices)) != len(choices)):
                raise ValueError(f"{prefix}: {field} must be a nonempty list of distinct supported values")
    if kind == "grapple_escape_mode":
        if not isinstance(value["mode"], str) or value["mode"] not in _MODES:
            raise ValueError(f"{prefix}: mode must be ADVANTAGE or DISADVANTAGE")
        if type(value["checks"]) is not bool or type(value["saves"]) is not bool:
            raise ValueError(f"{prefix}: checks and saves must be booleans")
        if not value["checks"] and not value["saves"]:
            raise ValueError(f"{prefix}: at least one escape roll kind is required")
    return value


def _compile_passive_traits(passives: list[dict[str, Any]], info: dict[str, Any]) -> list[dict[str, Any]]:
    """Append copied traits for reviewed owned IDs without mutating either input.

    The compiler supplies source/hash-gated ``owned_ids``. ``numbers`` is part
    of the shared context, but these traits accept literal typed numbers
    only. A malformed owned spec raises through the strict transform.
    """
    if not isinstance(passives, list):
        raise ValueError("compile_passives requires a passive-row list")
    owned_ids = info.get("owned_ids", [])
    if (not isinstance(owned_ids, (list, tuple))
            or any(not isinstance(feature_id, str) or not feature_id for feature_id in owned_ids)):
        raise ValueError("compile_passives requires a list of owned feature IDs")
    result = list(passives)
    if not owned_ids:
        return result
    from .typed_reactions import rules

    features = rules().get("features") or {}
    for feature_id in dict.fromkeys(owned_ids):
        spec = features.get(feature_id)
        if not isinstance(spec, dict) or "passive_traits" not in spec:
            continue
        traits = spec["passive_traits"]
        if not isinstance(traits, list):
            raise ValueError(f"Invalid passive traits for {feature_id}: expected a list")
        seen: set[str] = set()
        for value in traits:
            trait = _validated_trait(value, feature_id)
            if trait["kind"] in seen:
                raise ValueError(f"Invalid passive traits for {feature_id}: repeated kind {trait['kind']}")
            seen.add(trait["kind"])
            requires = trait.get("requires_owned_ids") or []
            if not set(requires).issubset(set(owned_ids)):
                continue  # a prerequisite clause, checked once here from the owned set
            result.append({"feature_id": feature_id, "block": BLOCK, **deepcopy(trait)})
    return result


def _trait_rows(engine: Any, actor: Any) -> Iterator[tuple[str, Any]]:
    """Every trait row in force on an actor: its retained bundle rows, then the rows a held
    condition carries in its data under "passive_traits".

    One pure reader for both sources. A condition's rows count only while that condition
    is held and active; the ordinary duration code ends it, so nothing here expires a
    trait itself. A trait with no duration is a bundle row, exactly as before.
    """
    actor_id = getattr(actor, "entity_id", None)
    if actor_id:
        for row in (getattr(engine, "typed_passive_rows", {}) or {}).get(actor_id, ()):
            if not isinstance(row, dict) or row.get("block") != BLOCK:
                continue
            feature_id = row.get("feature_id")
            if isinstance(feature_id, str) and feature_id:
                yield feature_id, row
    from .typed_executor import is_active_typed_condition

    for condition in (getattr(actor, "conditions", {}) or {}).values():
        if not is_active_typed_condition(condition):
            continue
        feature_id = str(getattr(condition, "source_definition_id", "") or "")
        if not feature_id:
            continue
        for value in (condition.data or {}).get("passive_traits") or ():
            yield feature_id, value


def _traits(engine: Any, actor: Any, kind: str) -> Iterator[dict[str, Any]]:
    """Read retained passive rows and held-condition traits, never the current source map."""
    for feature_id, value in _trait_rows(engine, actor):
        if not isinstance(value, dict) or value.get("kind") != kind:
            continue
        # Bundle compilers may add display metadata such as name. Only the
        # documented trait config can affect a query; malformed rows are inert.
        config = {key: value[key] for key in _FIELDS[kind] if key in value}
        try:
            yield {**_validated_trait(config, feature_id), "feature_id": feature_id}
        except ValueError:
            continue


def climb_capabilities(engine: Any, actor: Any) -> list[dict[str, Any]]:
    """Translate retained climb_capability rows into roof_movement's generic keys.

    A clause gated on another owned ability was already settled at compile
    time. A clause that depends on live state names that test in its row;
    ``free_hand`` is hand occupancy, and physical grips are withdrawn while
    it fails (a virtual wall the actor can still hold is untouched). The
    virtual-hold condition id, its length in owner turns and its source
    feature ride along for the native hold rule in roof_movement.
    """
    from .carry import free_hands

    rows: list[dict[str, Any]] = []
    for row in _traits(engine, actor, "climb_capability"):
        capability: dict[str, Any] = {}
        if row["climb_virtual_wall"]:
            capability["climb_virtual_wall"] = True
            capability["climb_virtual_hold_condition"] = row["climb_virtual_hold_condition"]
            capability["climb_virtual_hold_turns"] = row["climb_virtual_hold_turns"]
            capability["climb_virtual_hold_label"] = row["climb_virtual_hold_label"]
            capability["climb_virtual_hold_source"] = row["feature_id"]
        if row["climb_ceiling"]:
            capability["climb_ceiling"] = True
        if row["climb_live_test"] == "free_hand":
            capability["climb_physical_disabled"] = not bool(free_hands(engine, actor))
        if row["climb_check_modes"]:
            capability["climb_check_modes"] = list(row["climb_check_modes"])
        if row["climb_check_abilities"]:
            capability["climb_check_abilities"] = list(row["climb_check_abilities"])
        if row["climb_check_choice_name"]:
            capability["climb_check_choice_name"] = row["climb_check_choice_name"]
            capability["climb_check_choice_source"] = row["climb_check_choice_source"]
        if row["climb_without_check"]:
            capability["climb_without_check"] = True
        if row["climb_as_difficult_ground"]:
            capability["climb_as_difficult_ground"] = True
        rows.append(capability)
    return rows


def movement_speed_grant(engine: Any, actor: Any) -> dict[str, int] | None:
    """Compose the strongest retained walking-derived climb grant."""
    from .movement_speeds import land_speed_grant

    grants = [land_speed_grant(engine, actor, row["mode"], row["numerator"], row["denominator"])
              for row in _traits(engine, actor, "movement_speed_grant")]
    return max(grants, key=lambda row: row["climb_speed_ft"], default=None)


def forced_distance(engine: Any, mover: Any, source: Any, distance_ft: int) -> int | None:
    """One standing reduction at every existing on_forced_movement checkpoint."""
    reduction = sum(row["distance_ft"] for row in _traits(engine, mover, "forced_movement_reduction"))
    return reduction or None


def stand_cost(engine: Any, actor: Any, normal_cost: int) -> int | None:
    """Quote movement only; posture owns eligibility, payment and condition removal."""
    costs = [row["cost_ft"] for row in _traits(engine, actor, "standing_cost")]
    return min(costs) if costs else None


def size_steps(engine: Any, actor: Any, role: str, purposes: Any) -> int | None:
    """Both role and an explicitly requested comparison purpose must match."""
    requested = set(purposes or ())
    steps = sum(row["steps"] for row in _traits(engine, actor, "effective_size")
                if role in row["roles"] and requested.intersection(row["purposes"]))
    return steps or None


def is_grapple(hold: Any) -> bool:
    """Shared physical Grappled predicate; mere restraint is not a Grapple."""
    if getattr(hold, "condition_id", None) in _GRAPPLED:
        return True
    rule = (getattr(hold, "data", None) or {}).get("rule")
    if not isinstance(rule, dict):
        return False
    # Custom holds can carry the complete base Grappled rule, as the shared
    # escape-options reader already recognizes. Mere restraint is insufficient.
    from .typed_executor import rules

    base = rules()["conditions"]["grappled"]
    return bool(base) and all(rule.get(key) == value for key, value in base.items())


def _escape_mode(engine: Any, escaper: Any, grips: Any, roll_kind: str, mode: str) -> str | None:
    """A holder's trait affects only that holder's actual, selected Grappled hold."""
    actor_id = getattr(escaper, "entity_id", None)
    conditions = getattr(escaper, "conditions", {}) or {}
    actors = getattr(getattr(engine, "state", None), "actors", {}) or {}
    supplied = grips.values() if isinstance(grips, Mapping) else (grips or ())
    for grip in supplied:
        hold = conditions.get(getattr(grip, "instance_id", None))
        if (hold is None or getattr(hold, "target_id", None) != actor_id
                or getattr(hold, "source_actor_id", None) != getattr(grip, "source_actor_id", None)
                or getattr(hold, "condition_id", None) != getattr(grip, "condition_id", None)
                or not is_grapple(hold)):
            continue
        holder = actors.get(hold.source_actor_id)
        if any(row[roll_kind] and row["mode"] == mode
               for row in _traits(engine, holder, "grapple_escape_mode")):
            return mode
    return None


# Keep the two modes as separate replies so an Advantage from this module and
# a Disadvantage from any other provider still combine by the shared rules.
def escape_check_advantage(engine: Any, escaper: Any, grips: Any) -> str | None:
    return _escape_mode(engine, escaper, grips, "checks", "ADVANTAGE")


def escape_check_disadvantage(engine: Any, escaper: Any, grips: Any) -> str | None:
    return _escape_mode(engine, escaper, grips, "checks", "DISADVANTAGE")


def escape_save_advantage(engine: Any, escaper: Any, grips: Any) -> str | None:
    return _escape_mode(engine, escaper, grips, "saves", "ADVANTAGE")


def escape_save_disadvantage(engine: Any, escaper: Any, grips: Any) -> str | None:
    return _escape_mode(engine, escaper, grips, "saves", "DISADVANTAGE")
