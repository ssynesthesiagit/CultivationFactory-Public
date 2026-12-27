"""Source-bound inputs for initial Foundation mechanics.

This layer resolves installation state; it does not award advancement, grant
Path access, execute a feature, or infer a resource conversion. Numeric effects
must subsequently enter the causal calculator, not a second sheet calculator.
"""
from copy import deepcopy
from collections.abc import Mapping
import re
from typing import Any

from app.core import FoundryError, canonical_json, sha256_json
from character_creation.path_attainment import CANONICAL_PATH_IDS
from non_aspect_authority.book import FOUNDATIONS_BOOK, foundations as verified_foundation_records
from non_aspect_authority.subpath_excerpts import bible_section


FOUNDATION_INITIAL_STATE_SCHEMA = "TianxiaFoundry.InitialFoundationState.v1"
FOUNDATION_INITIAL_MECHANICS_SCHEMA = "TianxiaFoundry.InitialFoundationMechanics.v1"
FOUNDATION_MECHANICS_PACK_VERSION = "0.4C-mechanics.1"
INITIAL_FOUNDATION_MECHANICS_POLICY = {
    "schema": "TianxiaFoundry.InitialFoundationMechanicsPolicy.v1",
    "record_version": FOUNDATION_MECHANICS_PACK_VERSION,
    "acquisition_cl": 5,
    "active_expressions": "supported_selected_paths",
    "refill_current": False,
    "stage_advancement_inferred_from_cl": False,
}
_CANONICAL_PATHS = {
    "BODY_REFINING": "tianxia.path.body_refining",
    "QI_CULTIVATION": "tianxia.path.qi_cultivation",
    "SPIRIT_AWAKENING": "tianxia.path.spirit_awakening",
}


# One progression for every Foundation; each page prints the stage it starts at.
STAGE_ORDER = ("Awakened", "Integrated", "Refined", "Perfected")


def stage_at(stage: str | None, cl: int) -> str | None:
    """The stage a Foundation has reached: the one it started with, Refined from Core Formation (CL 10), Perfected from
    Nascent Soul (CL 15). It is worked out wherever it is needed and never stored."""
    if stage is None or cl < 10:
        return stage
    return "Perfected" if cl >= 15 else "Refined"


def _invalid(reason: str, **details: Any) -> FoundryError:
    return FoundryError(
        "NS1R_INITIAL_FOUNDATION_AUTHORITY_INVALID",
        "Initial Foundation state requires its exact published source and explicit choices.",
        details={"reason": reason, **details}, status_code=409,
    )


def foundation_bible_section(record: Mapping[str, Any]):
    """The record's pinned Bible entry (Book 4), found by its catalog heading."""
    return bible_section(FOUNDATIONS_BOOK, f"{record['catalog_number']}. {record['display_name']}")


def _bible_subsections(text: str) -> dict[str, str]:
    """Bodies of one Bible entry's ``###`` subsections, keyed by heading."""
    parts = re.split(r"^### (.+)$", text, flags=re.MULTILINE)[1:]
    return {parts[index].strip(): parts[index + 1] for index in range(0, len(parts) - 1, 2)}


def foundation_summary(record: Mapping[str, Any]) -> str:
    """First prose paragraph of the Bible entry: the printed summary.

    Display helper: a record with no Bible entry reads as empty so callers
    fall back to the display name instead of failing.
    """
    try:
        text = foundation_bible_section(record).text
    except (KeyError, TypeError, ValueError):
        return ""
    body: list[str] = []
    for line in text.splitlines()[1:]:
        if not body and (line.startswith("**Grade:**") or line.lstrip().startswith(">") or not line.strip()):
            continue
        if line.startswith("### "):
            break
        if line.strip():
            body.append(line.strip())
        elif body:
            break
    return " ".join(body)


def foundation_opening(record: Mapping[str, Any]) -> str:
    """What its page says before the rules: what it is, does, looks like and costs."""
    return foundation_bible_section(record).text.split("\n### ")[0].split("\n", 1)[1].strip()


def foundation_in_short(record: Mapping[str, Any]) -> str:
    """What it does for its bearer in a fight, in plain words: the line of a list."""
    return re.search(r"^- \*\*In Short:\*\* (.+)$", foundation_bible_section(record).text, re.M)[1]


def foundation_resource_rules(record: Mapping[str, Any]) -> tuple[str, dict[str, str], str]:
    """(resource name, rules, subsection text) from the Bible Resource bullets."""
    body = _bible_subsections(foundation_bible_section(record).text).get("Resource", "")
    fragments: dict[str, list[str]] = {}
    order: list[str] = []
    current: str | None = None
    for line in body.splitlines():
        top = re.match(r"^- \*\*(.+?):\*\* (.*)$", line)
        nested = re.match(r"^  - (.+)$", line)
        if top:
            current = top.group(1)
            order.append(current)
            fragments.setdefault(current, []).append(top.group(2).strip())
        elif nested and current:
            fragments[current].append(nested.group(1).strip())
        elif line.strip() and current and not line.startswith("-"):
            fragments[current].append(line.strip())
    if len(order) != len(set(order)):
        raise _invalid("duplicate_resource_rule")
    rules: dict[str, str] = {}
    for key, values in fragments.items():
        present = [value for value in values if value]
        if key != "Name" and present:
            rules[key] = present[0] if len(present) == 1 else ", ".join(present)
    return fragments.get("Name", [""])[0], rules, body


def foundation_bible_features(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Printed feature bullets of the Bible entry, grouped by stage tier.

    A bullet whose name declares Scope states compatibility scope, not a
    feature block; those bullets are left out here, decided once for every
    Foundation.
    """
    body = _bible_subsections(foundation_bible_section(record).text).get("Features", "")
    out: list[dict[str, Any]] = []
    stage: str | None = None
    for line in body.splitlines():
        group = re.match(r"^- \*\*(.+?):\*\*\s*$", line)
        if group:
            stage = group.group(1)
            continue
        feature = re.match(r"^  - \*\*(.+?):\*\* (.+)$", line)
        if feature:
            out.append({"name": feature.group(1), "stage": stage, "text": feature.group(2).strip()})
        elif out and line.strip() and not line.startswith("-"):
            out[-1]["text"] += " " + line.strip()
    return [row for row in out if "Scope" not in row["name"]]


def _verified_record(foundation: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(foundation, dict):
        raise _invalid("source_shape")
    expected = verified_foundation_records().get(foundation.get("foundation_id"))
    if expected is None or canonical_json(expected) != canonical_json(foundation):
        raise _invalid("source_record_mismatch", foundation_id=foundation.get("foundation_id"))
    return expected


def initial_foundation_options(
    foundation: dict[str, Any], selected_path_ids: list[str],
) -> dict[str, Any]:
    """The stage it starts at and all supported active Path expressions."""
    foundation = _verified_record(foundation)
    if (
        not isinstance(selected_path_ids, list) or not selected_path_ids
        or any(not isinstance(path_id, str) or path_id not in CANONICAL_PATH_IDS for path_id in selected_path_ids)
        or len(selected_path_ids) != len(set(selected_path_ids))
    ):
        raise _invalid("selected_paths")
    supported = {_CANONICAL_PATHS[path] for path in foundation["compatible_path_ids"]}
    active = sorted(supported & set(selected_path_ids))
    if not active:
        raise _invalid("no_supported_active_expression", foundation_id=foundation["foundation_id"])
    return {
        "foundation_id": foundation["foundation_id"],
        "stage": foundation["stage"],
        "active_expression_path_ids": active,
        "unsupported_active_path_ids": sorted(set(selected_path_ids) - supported),
        "dormant_expression_path_ids": sorted(supported - set(selected_path_ids)),
        "source": deepcopy(foundation["source"]),
    }


def resolve_initial_foundation_state(foundation: dict[str, Any], selected_path_ids: list[str]) -> dict[str, Any]:
    """The state a new Foundation starts in, never a CL upgrade."""
    options = initial_foundation_options(foundation, selected_path_ids)
    resource_name, rules, _ = foundation_resource_rules(foundation)
    return {
        "schema": FOUNDATION_INITIAL_STATE_SCHEMA,
        "foundation_id": options["foundation_id"],
        "stage": options["stage"],
        "stage_origin": "published_initial_stage",
        "active_expression_path_ids": options["active_expression_path_ids"],
        "unsupported_active_path_ids": options["unsupported_active_path_ids"],
        "dormant_expression_path_ids": options["dormant_expression_path_ids"],
        "resource": {
            "resource_id": "foundation.resource." + options["foundation_id"],
            "name": resource_name, "initial_current": 0, "maximum": 1,
            "rules": rules,
            "execution_authority": False,
        },
        "source": options["source"],
        "refill_current": False,
        "grants_path_attainment": False,
        "awards_stage_advancement": False,
    }


def foundation_passive_definitions(foundation: dict[str, Any]) -> dict[str, Any]:
    """Normalize printed passive inputs, retaining every condition verbatim.

    These are definitions, not evaluated character values. In particular a
    conditional speed benefit cannot become unconditional movement, a Path
    resource modifier cannot be copied into every pool, and a later stage's
    replacement must not be added once per character level.
    """
    foundation = _verified_record(foundation)
    rows = []
    for feature in foundation_bible_features(foundation):
        name = feature["name"]
        effect = feature["text"]
        fields = {"Available At": feature["stage"] or "", "Effect": effect}
        numeric = []
        normalized = effect.casefold()
        patterns = (
            ("hp_maximum", r"^(?:base: )?(?:your )?(?:maximum (?:hit points|hp)|hit point maximum) increases? by (twice )?(?:your )?(?:proficiency bonus|pb)"),
            ("path_resource_maximum", r"^(?:base: )?(?:your )?maximum (?:path resource|cp) increases? by (twice )?(?:your )?(?:proficiency bonus|pb)"),
        )
        for statistic, pattern in patterns:
            match = re.match(pattern, normalized)
            if match:
                units = 2 if match[1] else 1
                numeric.append({
                    "statistic": statistic,
                    "formula": {
                        "schema_version": "TianxiaFoundry.SafeFormula.v1",
                        "formula_id": f"foundation.{foundation['foundation_id']}.{statistic}.base.v1",
                        "root": {"op": "multiply", "terms": [{"op": "constant", "value": units}, {"op": "pb"}]},
                    },
                    "scope": "one_character_maximum" if statistic == "hp_maximum" else "supported_path_resource",
                })
        # Movement remains a conditional definition. The entire source trigger,
        # availability, effect and limit travel with it for causal evaluation.
        if re.search(r"\b(?:walking speed|your speed) increases by 5 (?:ft|feet)", normalized):
            numeric.append({
                "statistic": "speed_ft",
                "formula": {
                    "schema_version": "TianxiaFoundry.SafeFormula.v1",
                    "formula_id": f"foundation.{foundation['foundation_id']}.speed_ft.base.v1",
                    "root": {"op": "constant", "value": 5},
                },
                "scope": "source_condition_required",
            })
        # The Bible's passive frame states its numeric increase in the
        # feature paragraph itself; a paragraph with none is an action.
        if not numeric:
            continue
        rows.append({
            "name": name, "source_fields": fields, "numeric_base_definitions": numeric,
            "source_feature_sha256": sha256_json({"name": name, "fields": fields}),
            "execution_authority": False,
        })
    return {
        "schema": "TianxiaFoundry.FoundationPassiveDefinitions.v1",
        "foundation_id": foundation["foundation_id"],
        "source": deepcopy(foundation["source"]),
        "passives": rows,
        "numeric_definitions_are_not_evaluated_values": True,
        "stage_advancement_inferred_from_cl": False,
    }


def resolve_initial_foundation_mechanics(
    foundation: dict[str, Any], selected_path_ids: list[str], *,
    cl: int = INITIAL_FOUNDATION_MECHANICS_POLICY["acquisition_cl"],
) -> dict[str, Any]:
    """Compile source formulas eligible at the stage this Foundation has reached at ``cl`` from its initial stage.

    This does not apply bonuses to a character. Stage2 must bind the selected
    version, acquisition, stage and supported Paths before using these formulas
    in its existing calculators. Conditional effects keep their complete source
    fields instead of becoming unconditional numeric bonuses.
    """
    initial = resolve_initial_foundation_state(foundation, selected_path_ids)
    definitions = foundation_passive_definitions(foundation)
    chosen = stage_at(initial["stage"], cl)
    rank = STAGE_ORDER.index(chosen)
    result = {
        "schema": FOUNDATION_INITIAL_MECHANICS_SCHEMA,
        "foundation_id": initial["foundation_id"],
        "initial_state": initial,
        "resource_modifiers": [], "hp_maximum_modifiers": [], "statistic_modifiers": [],
        "conditional_modifiers": [],
        "source_passives": deepcopy(definitions["passives"]),
    }
    path_resources = {
        "tianxia.path.body_refining": "tianxia.resource.stamina",
        "tianxia.path.qi_cultivation": "tianxia.resource.qi",
        "tianxia.path.spirit_awakening": "tianxia.resource.resonance",
    }

    def availability(fields: dict[str, str], statistic: str) -> str:
        requirement = fields.get("Available At", "").split(";", 1)[0].strip()
        if rank < STAGE_ORDER.index(requirement):
            return "unavailable"
        if statistic == "speed_ft" and re.search(
            r"while .*?(?:armor|restraints|footwork)", fields.get("Effect", ""), re.IGNORECASE,
        ):
            return "condition_required"
        return "available"

    for passive in definitions["passives"]:
        fields = passive["source_fields"]
        for definition in passive["numeric_base_definitions"]:
            statistic = definition["statistic"]
            modifier = {
                **deepcopy(definition),
                "source_feature_sha256": passive["source_feature_sha256"],
                "source_fields": deepcopy(fields),
                "feature_name": passive["name"],
                "availability": availability(fields, statistic),
            }
            formula = modifier["formula"]
            formula["formula_id"] = (
                f"foundation.{initial['foundation_id']}.{statistic}.initial."
                f"{chosen.lower().replace(' ', '-')}.v1"
            )
            if modifier["availability"] != "available":
                result["conditional_modifiers"].append(modifier)
            elif statistic == "hp_maximum":
                # One character maximum contribution, independent of how many
                # compatible Path expressions are currently selected.
                result["hp_maximum_modifiers"].append(modifier)
            elif statistic == "path_resource_maximum":
                for path_id in initial["active_expression_path_ids"]:
                    result["resource_modifiers"].append({
                        **deepcopy(modifier), "path_id": path_id, "resource_id": path_resources[path_id],
                    })
            else:
                result["statistic_modifiers"].append(modifier)
    return result


def verified_initial_foundation_record_source(record):
    """Verify the installed payload after the caller proves its locked source."""
    from contracts.canonical import canonical_record_hash

    factory = (record.get("compatibility") or {}).get("factory") or {}
    authority = factory.get("stage2_authority") or {}
    mechanics = authority.get("initial_foundation_mechanics")
    if mechanics is None:
        if (record.get("content_binding") or {}).get("pack_version") == FOUNDATION_MECHANICS_PACK_VERSION:
            raise _invalid("missing_installed_mechanics")
        return None
    if not isinstance(mechanics, dict):
        raise _invalid("installed_mechanics_shape")
    source = record.get("non_aspect_foundation") or (factory.get("raw_projection") or {}).get("non_aspect_foundation")
    source = _verified_record(source)
    if (
        record.get("record_id") != source["foundation_id"]
        or record.get("content_type") != "foundation"
        or (record.get("content_binding") or {}).get("pack_id") != "tianxia.non_aspect.authority"
        or (record.get("content_binding") or {}).get("pack_version") != FOUNDATION_MECHANICS_PACK_VERSION
        or record.get("record_hash") != canonical_record_hash(record)
        or (record.get("publication") or {}).get("status") != "published"
        or not (record.get("selected_authority") is True or (factory.get("raw_projection") or {}).get("selected_authority") is True)
        or authority.get("authority_complete") is not True
        or authority.get("allowed_kinds") != ["foundation_acquisition"]
        or authority.get("allowed_channels") != ["foundation-selection"]
        or authority.get("foundation_id") != source["foundation_id"]
        or authority.get("rule_id") != f"ns1r.{source['foundation_id']}.initial-foundation-mechanics.v1"
        or mechanics.get("schema") != FOUNDATION_INITIAL_MECHANICS_SCHEMA
        or canonical_json(mechanics.get("passive_definitions")) != canonical_json(foundation_passive_definitions(source))
        or mechanics.get("refill_current") is not False
        or mechanics.get("stage_advancement_inferred_from_cl") is not False
        or authority.get("minimum_cl") != 5
    ):
        raise _invalid("installed_record_mechanics_mismatch")
    return source


def initial_foundation_mechanics_for_record(record, selected_path_ids, *, cl=INITIAL_FOUNDATION_MECHANICS_POLICY["acquisition_cl"]):
    """Consume only a source-proved record of the supported installed version."""
    source = verified_initial_foundation_record_source(record)
    if source is None:
        return None
    return resolve_initial_foundation_mechanics(source, selected_path_ids, cl=cl)


def installed_foundation_state(mechanics, record_id, event_id):
    initial = deepcopy(mechanics["initial_state"])
    initial["resource"]["current"] = initial["resource"]["initial_current"]
    initial["resource"]["rule_descriptions"] = [
        {"name": name, "description": description}
        for name, description in sorted(initial["resource"]["rules"].items())
    ]
    return {
        **initial, "record_id": record_id, "event_id": event_id,
        "state": "active", "status": "active",
        "expression_record_id": None, "path_id": None,
        "mechanics_schema": mechanics["schema"],
    }
