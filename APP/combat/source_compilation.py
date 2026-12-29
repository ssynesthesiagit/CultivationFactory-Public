"""Source-effective passive compilation for native mixed-attainment characters.

Used by factory_compiler for the passive-trait compiler below
(``_compile_passive_traits``). It is a pure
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
from .typed_executor import is_active_typed_condition
from .event_filters import _in_state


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


# Passive traits: source-agnostic,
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
    "free_crawl": frozenset({"kind"}),  # crawling costs no extra movement
    "safe_fall": frozenset({"kind"}),  # no fall hurts it; "distance_ft": only one of at most this; "first": nor do the first so many feet of a longer one
    "hover_with_wings": frozenset({"kind"}),  # it Hovers while its own wings give it a Fly Speed
    "sees_own_areas": frozenset({"kind", "of"}),  # it sees through the areas it makes with abilities whose ids hold one of these words
    "crosses_creatures": frozenset({"kind"}),  # it moves through any creature's space, as Difficult Terrain; "hostile": "free": at no extra cost through an enemy's
    "walk_on_liquids": frozenset({"kind"}),  # water is ground it walks on, not something it swims
    "push_farther": frozenset({"kind", "distance_ft", "of"}),  # its pushes go this much farther; "of": "path_feature" (those of its Path and Subpath features) or "any"
    "size_protection_ignored": frozenset({"kind", "larger_by"}),  # a creature at most this much larger has no protection by its size against its Grapples, Shoves and forced movement
    "fall_damage_less": frozenset({"kind"}),  # "per_cl" or "amount" (a number or "pb") off the damage of a fall
    "slam_damage_less": frozenset({"kind"}),  # the same off the damage of being driven into something
    "readied_unpaid": frozenset({"kind"}),  # what it readies with a weapon is paid for only when it happens
    "drags_freely": frozenset({"kind", "in"}),  # what it drags costs it no movement; "in": only while it is in this state ("in_water")
    "lands_upright": frozenset({"kind"}),  # it lands on its feet from a fall while not Incapacitated
    "jump": frozenset({"kind"}),  # "standing_times": a standing jump keeps this many halves of its distance; "high_ft": it rises this high from any start
    "jump_by_dexterity": frozenset({"kind"}),  # its jumps are measured by Dexterity when that is higher
    "one_more": frozenset({"kind", "of", "costs"}),  # a second ability of an ``only_one`` family in one turn, at this cost
    "weapon_as_shield": frozenset({"kind"}),
    "bars_incorporeal": frozenset({"kind"}),  # no Incorporeal creature off its side passes through its space
    "opportunity_reach": frozenset({"kind", "ft", "group"}),
    "turn_reach": frozenset({"kind", "ft", "group"}),  # its melee attacks with these weapons reach this much farther on its own turn
    "range_reach": frozenset({"kind", "ft", "group"}),  # its ranged attacks with these weapons have this much more range
    "aspect_paid_reach": frozenset({"kind", "aspect", "pool", "ft"}),  # Aspect actions paid from pool reach this much farther
    "through_silence": frozenset({"kind", "aspect"}),  # Aspect techniques ignore Silence and Deafened
    "support_bonus": frozenset({"kind", "aspect", "pool", "once_group", "formula"}),  # once-per-turn bonus on Aspect damage reduction rolls
    "exchange_cost": frozenset({"kind", "pool", "amount", "minimum"}),
    "technique_cheaper": frozenset({"kind", "of", "amount", "minimum"}),  # one technique a turn costs less (cost_reductions.cheaper)
    "authority_contest": frozenset({"kind"}),
    "formation_node": frozenset({"kind"}),
    "twin_body_form": frozenset({"kind", "form"}),  # chosen unarmed/natural attack counts in Twin Weapons pairs while a hand is free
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
# "from_cl": the grant starts at this level; "hover_from_cl": from this level it also Hovers ("hover": settled when compiled).
# "stops_lower_cl": once per round, what a creature of a lower Cultivation Level does moves it 0 feet; "aspects": only what techniques of these do.
_OPTIONAL = {"opportunity_reach": frozenset({"answers"}), "jump": frozenset({"standing_times", "high_ft"}), "safe_fall": frozenset({"distance_ft", "first"}), "technique_cheaper": frozenset({"once", "pools", "nonstacking"}), "forced_movement_reduction": frozenset({"stops_lower_cl", "aspects", "from_cl"}), "crosses_creatures": frozenset({"hostile"}),
             "movement_speed_grant": frozenset({"from_cl", "hover_from_cl", "hover"}),
             "fall_damage_less": frozenset({"per_cl", "amount"}), "slam_damage_less": frozenset({"per_cl", "amount"})}
_ROLES = frozenset({"act", "resist"})
_PURPOSES = frozenset({"forced", "shove", "grapple", "prone", "comparison", "brutal_shove", "overrun", "carrying", "dragging", "wrestling", "living_weapon"})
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
    if set(value) - _OPTIONAL.get(kind, frozenset()) - {"self"} != _FIELDS[kind]:  # "self": a state of event_filters the creature must be in ("focused")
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
        if value["mode"] not in ("climb", "fly", "swim", "burrow") or value["basis"] != "walk" and type(value["basis"]) is not int:
            raise ValueError(f"{prefix}: a movement mode is a share of the walking Speed, or a number of feet")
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
    from .typed_reactions import block_specs, rules

    features = rules().get("features") or {}
    for feature_id in dict.fromkeys(owned_ids):
        record = (info.get("mechanics") or {}).get(feature_id)
        specs = [spec for spec in block_specs(record, features.get(feature_id)) if "passive_traits" in spec]
        picked = (record or {}).get("picked")
        if picked:  # what the character chose for this ability
            from character_creation.feature_choices import fill

            specs = fill(specs, picked)
        traits = [trait for spec in specs for trait in spec["passive_traits"]]
        seen: set[tuple[str | None, ...]] = set()
        for value in traits:
            trait = _validated_trait(value, feature_id)
            one = (trait["kind"], str(trait.get("self")), trait.get("mode"), trait.get("from_cl"), *trait.get("purposes", ()))
            if one in seen:
                raise ValueError(f"Invalid passive traits for {feature_id}: repeated kind {trait['kind']}")
            seen.add(one)
            if trait.get("from_cl", 0) > info["numbers"]["cl"]:
                continue
            if "hover_from_cl" in trait:
                trait = {**trait, "hover": trait["hover_from_cl"] <= info["numbers"]["cl"]}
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
    for row in engine.typed_passive_rows.get(actor.entity_id, ()):
        if row.get("block") in (BLOCK, "path_rider"):  # a feature block's trait, or a record's own ``path_passive`` row of that kind
            yield row["feature_id"], row

    for condition in actor.conditions.values():
        if is_active_typed_condition(condition):
            for value in condition.data.get("passive_traits", ()):
                yield condition.source_definition_id, value


def _traits(engine: Any, actor: Any, kind: str) -> Iterator[dict[str, Any]]:
    """Read retained passive rows and held-condition traits, never the current source map."""
    for feature_id, value in _trait_rows(engine, actor):
        if not isinstance(value, dict) or value.get("kind") != kind:
            continue
        # Bundle compilers may add display metadata such as name. Only the
        # documented trait config can affect a query; malformed rows are inert.
        if value.get("self") and not _in_state(engine, actor, actor, value["self"]):
            continue
        config = {key: value[key] for key in _FIELDS[kind] | _OPTIONAL.get(kind, frozenset()) if key in value}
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
    return max(speed_grants(engine, actor, ("climb",)), key=lambda row: row["climb_speed_ft"], default=None)


def speed_grants(engine: Any, actor: Any, modes: tuple[str, ...]) -> list[dict[str, int]]:
    """A "Fly Speed equal to your land Speed" and its like, for these ways of moving."""
    from .movement_speeds import land_speed_grant

    return [{**({f"{row['mode']}_speed_ft": row["basis"]} if row["basis"] != "walk" else
                land_speed_grant(engine, actor, row["mode"], row["numerator"], row["denominator"])),
             **({"flight_hover": 1} if row.get("hover") else {})}
            for row in _traits(engine, actor, "movement_speed_grant") if row["mode"] in modes]


def forced_distance(engine: Any, mover: Any, source: Any, distance_ft: int) -> int | None:
    """One standing change at every existing on_forced_movement checkpoint: the mover's traits, and what its conditions and
    the areas it stands in say (rule ``forced_movement_ft``: -15 = moved 15 feet less, 5 = 5 feet farther; ``forced_movement_half``: half as
    far; ``braced``:
    {"saved_ft": that much less after a save it made, "failed_half": half after any other}), which leaves the help of its own
    side alone (a free 5-foot step)."""
    from .typed_executor import condition_immune, condition_rules
    from .unmaking import cultivation_level

    if source is not None and source.team_id != mover.team_id and condition_immune(
            engine, mover, "forced_movement", cultivation_level(engine, source), source):
        return distance_ft
    action = engine.action_catalog.get(getattr(engine, "_active_action_source_id", None))
    aspect = ((action.parameters if action else {}).get("typed") or {}).get("aspect")
    traits = [row for row in _traits(engine, mover, "forced_movement_reduction") if aspect in row.get("aspects", (aspect,))]
    reduction = sum(row["distance_ft"] for row in traits)
    if any(row.get("stops_lower_cl") for row in traits) and source is not None and source.team_id != mover.team_id \
            and cultivation_level(engine, source) < cultivation_level(engine, mover) \
            and mover.turn_flags.get("once_per_round:forced_stop") != engine.state.round_number:  # once per round it does not move at all
        mover.turn_flags["once_per_round:forced_stop"] = engine.state.round_number
        return distance_ft
    if source is None or source.team_id != mover.team_id:
        rules = condition_rules(mover)
        reduction -= sum(rule.get("forced_movement_ft") or 0 for rule in rules)
        braced = [rule["braced"] for rule in rules if rule.get("braced")]
        if braced:
            save = next((event for event in reversed(engine.events) if event.event_type == "INTENT_ACCEPTED"
                         or event.event_type == "SAVE_ROLLED" and event.actor_id == mover.entity_id), None)
            made = save is not None and save.event_type == "SAVE_ROLLED" and save.payload["success"]
            reduction += max(rule.get("saved_ft", 0) if made else distance_ft // 2 if rule.get("failed_half") else 0 for rule in braced)
        if any(rule.get("forced_movement_half") for rule in rules):
            reduction += max(0, distance_ft - reduction) // 2
    return reduction or None


def has_trait(engine: Any, actor: Any, kind: str) -> bool:
    return any(True for _row in _traits(engine, actor, kind))


def sees_own_areas(engine: Any, actor: Any, source: Any) -> bool:
    """Whether this creature sees through what this ability of its makes (trait ``sees_own_areas``)."""
    return any(word in str(source) for row in _traits(engine, actor, "sees_own_areas") for word in row["of"])


def push_farther(engine: Any, actor: Any, source: Any) -> int:
    """How much farther a push by this creature goes (trait ``push_farther``)."""
    from .source_expressions import is_path_or_subpath_feature

    return sum(row["distance_ft"] for row in _traits(engine, actor, "push_farther")
               if row["of"] == "any" or is_path_or_subpath_feature(source))


def size_protection_ignored(engine: Any, actor: Any, subject: Any) -> bool:
    """Whether this creature's grip and shoves disregard how large the subject is (trait ``size_protection_ignored``)."""
    larger = engine._footprint(subject).width_cells - engine._footprint(actor).width_cells
    return any(larger <= row["larger_by"] for row in _traits(engine, actor, "size_protection_ignored"))


def stand_cost(engine: Any, actor: Any, normal_cost: int) -> int | None:
    """Quote movement only; posture owns eligibility, payment and condition removal."""
    from .typed_executor import condition_rules

    costs = [row["cost_ft"] for row in _traits(engine, actor, "standing_cost")]
    rules = condition_rules(actor, engine=engine)
    costs += [rule["standing_cost_ft"] for rule in rules if rule.get("standing_cost_ft") is not None]
    costs += [max(0, normal_cost - rule["stands_cheaper_ft"]) for rule in rules if rule.get("stands_cheaper_ft")]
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
    from .typed_executor import condition_rules

    if roll_kind == "checks" and any(rule.get("escape_checks") == mode for rule in condition_rules(escaper)):
        return mode  # Hammerlock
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
        if holder is not None and any(row[roll_kind] and row["mode"] == mode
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
