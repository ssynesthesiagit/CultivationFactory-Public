from __future__ import annotations

import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable, Mapping

from app.core import sha256_json
from combat.typed_numbers import authority_mechanics
from factory_authoring.final_compiler.compile_character_v2 import BUCKETS
from factory_authoring.native_path_mechanics import native_path_binding
from factory_authoring.native_path_operations import expand_native_operation_cards


ACTION_CANDIDATES_SCHEMA = "TianxiaFoundry.Command4ActionAuthoringCandidates.v1"
ACTION_SURFACE_SCHEMA = "TianxiaFoundry.Command4CompleteActionSurface.v1"
ACTION_AUDIT_SCHEMA = "TianxiaFoundry.Command4ExecutableActionAudit.v1"
TALENT_COVERAGE_SCHEMA = "TianxiaFoundry.Command4TalentExecutionCoverage.v1"
ACTION_ALGORITHM_VERSION = "typed-activation-action-projection.v4"

_REQUIRED_FIELDS = (
    "action_id",
    "name",
    "bucket",
    "action_type",
    "timing",
    "cost",
    "range",
    "target",
    "roll_save_check",
    "effect",
    "failure",
    "duration",
    "limit",
    "counterplay",
    "source_packet_ids",
    "resource_costs",
    "resource_gains",
    "resource_requirements",
)

_RESOURCE_ID_ALIASES = {
    "banked heat": "RES_HEAT",
    "martial focus": "RES_MARTIAL_FOCUS",
    "qi": "RES_QI",
    "resolve": "RES_RESOLVE",
}

_RESOURCE_COST_TIMING = "When the action is declared and confirmed legal."
_RESOURCE_COST_CONDITION = "Always for a legal use of this action."
_RESOURCE_REQUIREMENT_CONDITION = "The resource must be available before the action resolves."
_AUTHENTICATED_IMMORTAL_SOURCE_TOKEN = object()
_CONSTRUCTED_IMMORTAL_RECORD_PREFIX = "tianxia.constructed.immortal_art."
# The two ordinary Talent record id styles. Every such Talent has a typed row in R1.
_TALENT_RECORD_PREFIXES = ("tianxia.talent.", "TAL_")


class _AuthenticatedConstructedImmortalSource:
    __slots__ = ("_proof", "_token")

    def __init__(self, proof: Mapping[str, Any], token: object) -> None:
        self._proof = deepcopy(dict(proof))
        self._token = token

    @property
    def proof(self) -> dict[str, Any]:
        return deepcopy(self._proof)


def _issue_authenticated_constructed_immortal_source(
    proof: Mapping[str, Any],
) -> _AuthenticatedConstructedImmortalSource:
    """Issue the producer's private server-controlled proof transport."""

    if not isinstance(proof, Mapping):
        raise TypeError("constructed Immortal Art proof must be a mapping")
    return _AuthenticatedConstructedImmortalSource(
        proof,
        _AUTHENTICATED_IMMORTAL_SOURCE_TOKEN,
    )


def _authenticated_constructed_immortal_binding(
    card: Mapping[str, Any],
    authority: Any,
    *,
    expected_project_id: str | None,
) -> dict[str, Any] | None:
    """Return a proof binding only for an internally issued authority value."""

    if not isinstance(authority, _AuthenticatedConstructedImmortalSource):
        return None
    if authority._token is not _AUTHENTICATED_IMMORTAL_SOURCE_TOKEN:
        return None
    if not isinstance(expected_project_id, str) or not expected_project_id.strip():
        return None
    proof = authority.proof
    binding = proof.get("constructed_immortal_source_binding")
    record_id = card.get("record_id")
    packet_ids = card.get("source_packet_ids")
    if (
        not isinstance(binding, Mapping)
        or not isinstance(record_id, str)
        or binding.get("record_id") != record_id
        or binding.get("project_id") != expected_project_id
        or proof.get("project_id") != expected_project_id
        or binding.get("record_hash") != card.get("record_hash")
        or binding.get("source") != card.get("source")
        or binding.get("name") != card.get("display_name")
        or binding.get("full_description") != card.get("full_description")
        or any(
            proof.get(key) != binding.get("source", {}).get(field)
            for key, field in (("path", "path"), ("anchor", "anchor"), ("sha256", "sha256"))
        )
        or proof.get("source_packet_ids") != packet_ids
        or not isinstance(packet_ids, list)
        or not packet_ids
        or len(packet_ids) != len(set(packet_ids))
    ):
        return None
    return deepcopy(dict(binding))


def _resource_transaction(resource_id: str, amount: int) -> dict[str, Any]:
    return {
        "resource_id": resource_id,
        "amount": amount,
        "timing": _RESOURCE_COST_TIMING,
        "condition": _RESOURCE_COST_CONDITION,
    }


def _resource_requirement(transaction: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "resource_id": transaction["resource_id"],
        "minimum": transaction["amount"],
        "condition": _RESOURCE_REQUIREMENT_CONDITION,
    }


def _action_bucket(value: Any, *, from_typed_economy: bool = False) -> str | None:
    """Map R1 activations or validate already-classified buckets against the compiler."""
    if not isinstance(value, str):
        return None
    if from_typed_economy:
        if value == "passive":
            return None  # R1 passives do not activate; native operations can use this bucket.
        if value == "ritual":
            value = "procedure"
    return value if value in BUCKETS else None


def _canonical_action_type(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    folded = "_".join(value.strip().casefold().replace("_", " ").replace("-", " ").split())
    return _action_bucket("procedure" if folded == "ritual_procedure" else folded)


def _canonical_resource_id(value: str) -> str:
    normalized = " ".join(value.strip().casefold().replace("_", " ").replace("-", " ").split())
    alias = _RESOURCE_ID_ALIASES.get(normalized)
    if alias:
        return alias
    slug = re.sub(r"[^A-Z0-9]+", "_", normalized.upper()).strip("_")
    return f"RES_{slug}"


def _stable_action_id(record_id: str) -> str:
    return f"action.{sha256_json({'record_id': record_id})[:24]}"


def _sorted_cards(cards: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    result = [deepcopy(dict(card)) for card in cards if isinstance(card, Mapping)]
    result.sort(
        key=lambda row: (
            row.get("acquisition_cl") if type(row.get("acquisition_cl")) is int else 0,
            str(row.get("record_id") or ""),
        )
    )
    return result


def _typed_payment(alternatives: Any) -> list[dict[str, Any]]:
    """Preserve alternative groups; non-numeric payments are display text, not transactions."""
    options = []
    for group in alternatives or []:
        labels, transactions = [], []
        for part in group:
            resource = part.get("resource")
            amount = part.get("amount")
            formula = part.get("amount_formula")
            if resource == "text":
                if part.get("text"):
                    labels.append(part["text"])
                continue
            if not resource:
                continue
            name = resource.replace("_", " ").title() if resource not in {"cp", "hp"} else resource.upper()
            if type(amount) is int and amount >= 0:
                labels.append(f"{amount} {name}")
                if amount:
                    transactions.append(_resource_transaction(_canonical_resource_id(resource), amount))
            elif formula:
                quantity = "your proficiency bonus in" if formula == "pb" else formula
                labels.append(f"{quantity} {name}")
        options.append({
            "label": " + ".join(labels) or "None",
            "resource_costs": transactions,
            "resource_requirements": [_resource_requirement(row) for row in transactions],
        })
    return options


def _payment_projection(cost: Any, options: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    base = _typed_payment(cost)
    default = base[0] if base else {"resource_costs": [], "resource_requirements": []}
    alternatives = [{**row, "default": index == 0} for index, row in enumerate(base)] if len(base) > 1 else []
    for option in options:
        for price in _typed_payment(option.get("cost")):
            alternatives.append({
                **price, "label": f"{option['label']} ({price['label']})",
                "option_label": option["label"], "default": False,
            })
    return {
        "cost": " or ".join(price["label"] for price in base) or "None",
        "resource_costs": default["resource_costs"],
        "resource_requirements": default["resource_requirements"],
        "resource_gains": [],
        "resource_cost_options": alternatives,
    }


def _words(value: Any) -> str:
    return value.replace("_", " ") if isinstance(value, str) else ""


def _measure(value: Any) -> str:
    if not isinstance(value, Mapping):
        return value or ""
    if value.get("text") or value.get("evidence"):
        return value.get("text") or value["evidence"]
    kind = value.get("kind")
    if kind in {"feet", "ranged"} and value.get("feet") is not None:
        long_range = f" (long range {value['long_feet']} feet)" if value.get("long_feet") else ""
        return f"{value['feet']} feet{long_range}"
    shape = value.get("shape")
    if value.get("size_ft") is not None:
        dimension = "-foot-radius" if shape in {"sphere", "cylinder", "circle"} else "-foot"
        detail = f"{value['size_ft']}{dimension} {_words(shape)}"
        if value.get("width_ft"):
            detail += f", {value['width_ft']} feet wide"
        if value.get("height_ft"):
            detail += f", {value['height_ft']} feet high"
        return detail
    return _words(kind or shape)


def _duration_text(value: Mapping[str, Any]) -> str:
    if value.get("text"):
        return value["text"]
    kind = _words(value.get("kind"))
    amount = value.get("amount")
    if amount is not None:
        kind = f"{amount} {kind.rstrip('s') if amount == 1 else kind}"
    if value.get("concentration") and kind != "concentration":
        return f"Concentration, up to {kind}" if kind else "Concentration"
    return kind.capitalize()


def _effect_text(effects: Iterable[Mapping[str, Any]]) -> str:
    descriptions = []
    for effect in effects:
        if effect.get("evidence"):
            descriptions.append(effect["evidence"])
        elif effect.get("terrain"):
            terrain = effect["terrain"]
            descriptions.append("Creates " + (", ".join(terrain) if isinstance(terrain, list) else _words(terrain)) + ".")
        elif effect.get("type") == "linger_area":
            descriptions.append("Continues for the remaining duration without concentration.")
        elif effect.get("type") == "half_damage":
            descriptions.append("Takes half damage.")
        if effect.get("on_fail"):
            descriptions.append(_effect_outcome_text(effect["on_fail"]))
    return " ".join(dict.fromkeys(filter(None, descriptions)))


def _effect_outcome_text(outcome: Any) -> str:
    return outcome if isinstance(outcome, str) else _effect_text(outcome or [])


def _structured_fields_from_typed(record_id: str, card: Mapping[str, Any]) -> dict[str, Any]:
    """Project R1 (or a separately authenticated non-R1 binding), never display prose."""
    mechanic = authority_mechanics().get(record_id)
    for key in ("native_operation_source_binding", "constructed_forged_source_binding", "constructed_immortal_source_binding") if mechanic is None else ():
        binding = card.get(key)
        if isinstance(binding, Mapping):
            kind = _canonical_action_type(binding.get("action_type"))
            if kind:
                fields = binding.get("action_fields") or {}
                payment = _payment_projection(binding.get("action_cost"))
                if key == "native_operation_source_binding":
                    payment["cost"] = binding.get("printed_cost")
                return {
                    **fields, **payment,
                    "action_type": kind, "timing": fields.get("timing") or binding.get("printed_timing") or _words(kind),
                }
    activation = mechanic.get("activation") if mechanic else None
    if not isinstance(activation, Mapping):
        return {}
    economy = activation.get("economy")
    bucket = _action_bucket(economy, from_typed_economy=True)
    if bucket is None:
        return {}
    effects = mechanic.get("effects") or []
    options = [row for row in mechanic.get("options") or [] if row.get("label")]
    payment = _payment_projection(mechanic.get("cost"), options)
    checks = []
    for row in effects:
        if row.get("type") == "save":
            ability = {"str": "Strength", "dex": "Dexterity", "con": "Constitution",
                       "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma"}.get(row.get("ability"))
            checks.append(f"{ability} saving throw" if ability else "Saving throw")
        elif row.get("type") == "attack":
            checks.append("Attack roll")
    area = _measure(mechanic.get("area"))
    summaries = [_effect_text(effects), *(mechanic.get("riders") or [])]
    for option in options:
        prices = " or ".join(price["label"] for price in _typed_payment(option.get("cost")))
        label = f"{option['label']} ({prices})" if prices else option["label"]
        summary = _effect_text(option.get("effects") or [])
        summaries.append(f"{label}: {summary}" if summary else label)
    return {
        "action_type": bucket,
        "timing": activation.get("trigger") or _words(economy).capitalize(),
        **payment,
        "range": _measure(mechanic.get("range")),
        "area": area,
        "target": _measure(mechanic.get("target")) or area,
        "roll_save_check": "; ".join(dict.fromkeys(checks)),
        "effect": "\n".join(dict.fromkeys(value for value in summaries if isinstance(value, str) and value)),
        "failure": " ".join(filter(None, (_effect_outcome_text(row.get("on_success")) for row in effects))),
        "duration": _duration_text(mechanic.get("duration") or {}),
        "limit": mechanic.get("use_limit"),
        "counterplay": mechanic.get("counterplay"),
    }


def _candidate(
    card: Mapping[str, Any],
    *,
    expected_project_id: str | None = None,
    authenticated_constructed_immortal_source: Any = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    record_id = card.get("record_id")
    description = card.get("full_description")
    classification = _structured_fields_from_typed(record_id, card) if isinstance(record_id, str) else {}
    if not classification and (card.get("_source_authority_error") or {}).get("code") != "LOCKED_MECHANICS_SOURCE_NOT_FOUND":
        return None, None
    action_type = classification.get("action_type")
    bucket = action_type
    missing: list[str] = []
    diagnostics: list[dict[str, Any]] = []
    semantic_sources: dict[str, str] = {}
    source_error = card.get("_source_authority_error")
    authenticated_binding: dict[str, Any] | None = None

    if not isinstance(record_id, str) or not record_id.strip():
        missing.append("record_id")
        record_id = ""
    else:
        record_id = record_id.strip()
    if record_id.startswith(_CONSTRUCTED_IMMORTAL_RECORD_PREFIX):
        authenticated_binding = _authenticated_constructed_immortal_binding(
            card,
            authenticated_constructed_immortal_source,
            expected_project_id=expected_project_id,
        )
        if authenticated_binding is None:
            source_error = {
                "code": "COMMAND4_IMMORTAL_SOURCE_AUTHORITY_MISSING",
                "message": "The Immortal Art source requires server-rederived project and acquisition proof.",
            }
        else:
            source_error = None
    if isinstance(source_error, Mapping):
        missing.append("unambiguous_locked_mechanics_source")
        diagnostics.append(deepcopy(dict(source_error)))
    if not isinstance(card.get("display_name"), str) or not card.get("display_name", "").strip():
        missing.append("name")
    timing = classification.get("timing")
    if classification:
        for field in ("action_type", "bucket", "timing"):
            semantic_sources[field] = "structured:activation"
    else:
        missing.extend(("action_type", "bucket", "timing"))

    values: dict[str, Any] = {
        "action_id": _stable_action_id(record_id) if record_id else None,
        "record_id": record_id or None,
        "name": card.get("display_name"),
        "bucket": bucket,
        "action_type": bucket,
        "action_type_label": action_type,
        "timing": timing,
        **{
            field: deepcopy(classification.get(field))
            for field in ("cost", "range", "target", "area", "roll_save_check", "effect",
                          "failure", "duration", "limit", "counterplay", "resource_costs",
                          "resource_gains", "resource_requirements", "resource_cost_options")
        },
        "source_packet_ids": sorted({
            str(value) for value in (card.get("source_packet_ids") or [])
            if isinstance(value, str) and value
        }),
    }
    if classification:
        semantic_sources.update({
            field: "structured:mechanics" for field in _REQUIRED_FIELDS if field in classification
        })
    if "native_operation_source_binding" in card:
        missing.extend(field for field in ("range", "target", "effect", "duration") if not values[field])
    if not values["source_packet_ids"]:
        missing.append("source_packet_ids")
    missing = list(dict.fromkeys(missing))

    values.update({
        "full_description": deepcopy(description),
        "one_line_description": deepcopy(card.get("one_line_description")),
        "source": deepcopy(card.get("source")),
        "source_packet_ids": deepcopy(values["source_packet_ids"]),
        "record_hash": deepcopy(card.get("record_hash")),
        "parent_sphere_id": card.get("parent_sphere_id"),
        "acquisition": {
            "acquisition_cl": deepcopy(card.get("acquisition_cl")),
            "acquisition_route": deepcopy(card.get("acquisition_route")),
        },
        "semantic_sources": semantic_sources,
        "missing_fields": missing,
        "executable": not missing,
        "execution_authority": not missing,
        "display_only_not_execution_authority": bool(missing),
        "algorithm": ACTION_ALGORITHM_VERSION,
        "diagnostics": diagnostics,
        "mechanics_source": deepcopy(card.get("mechanics_source")),
        **({"native_source_binding": deepcopy(card["native_source_binding"])} if "native_source_binding" in card else {}),
        **({key: deepcopy(card.get(key)) for key in ("native_operation_source_binding", "acquisition_parent_record_id", "acquisition_parent_record_hash")} if "native_operation_source_binding" in card else {}),
        **({"constructed_immortal_source_binding": authenticated_binding} if authenticated_binding is not None else {}),
        **({"constructed_forged_source_binding": deepcopy(card["constructed_forged_source_binding"])} if "constructed_forged_source_binding" in card else {}),
    })
    unresolved = None
    if missing:
        unresolved = {
            "record_id": record_id or None,
            "action_id": values.get("action_id"),
            "missing_fields": missing,
            "diagnostics": diagnostics,
            "status": "NON_EXECUTABLE_AMBIGUOUS_SOURCE" if isinstance(source_error, Mapping) and source_error.get("code") in {
                "LOCKED_MECHANICS_OWNER_MISMATCH", "LOCKED_MECHANICS_SOURCE_AMBIGUOUS_OR_OWNER_INVALID"
            } else "NON_EXECUTABLE_INCOMPLETE_EXPLICIT_ACTION",
        }
    return values, unresolved


_OWNER_KEYS = (
    "owning_canonical_sphere_id",
    "owning_sphere_id",
    "sphere_id",
)


def _resolved_sphere_owner(value: Mapping[str, Any] | None) -> str | None:
    """Return one unambiguous owner from the sealed row's recognized aliases."""

    if not isinstance(value, Mapping):
        return None
    owners = {
        str(value[key]).strip()
        for key in _OWNER_KEYS
        if isinstance(value.get(key), str) and value.get(key, "").strip()
    }
    return next(iter(owners)) if len(owners) == 1 else None


def _locked_record_id(value: Mapping[str, Any]) -> str | None:
    return next(
        (
            value.get(key)
            for key in ("canonical_talent_id", "canonical_record_id", "record_id", "choice_id")
            if isinstance(value.get(key), str) and value.get(key, "").strip()
        ),
        None,
    )


def _locked_talents(projection_provenance: Mapping[str, Any] | None):
    """Look up the selected talents in the sealed choice locks."""
    snapshot = (projection_provenance or {}).get("typed_choice_snapshot")
    records = {}
    ambiguous = set()
    locks = snapshot.get("typed_locks") if isinstance(snapshot, Mapping) else None
    for lock in locks or []:
        value = lock.get("value") if isinstance(lock, Mapping) else None
        if not isinstance(value, Mapping):
            continue
        for row in value.get("talent_dispositions") or []:
            if not isinstance(row, Mapping) or not (record_id := _locked_record_id(row)):
                continue
            if _resolved_sphere_owner(row) is None or records.setdefault(record_id, row) != row:
                ambiguous.add(record_id)
    return records, ambiguous


def _typed_source_identity(record_id: str, mechanic: Mapping[str, Any]) -> dict[str, str]:
    return {"record_id": record_id, "typed_row_sha256": sha256_json(mechanic)}


def _owns_packet_record(
    record_id: str, parent_id: str | None, mechanic: Mapping[str, Any],
    packet_ids: list[str] | None, packets: Mapping[str, Mapping[str, Any]],
) -> bool:
    owners = {record_id}
    if mechanic.get("kind") == "base_ability" and parent_id and parent_id == mechanic.get("sphere_id"):
        owners.add(parent_id)
    return bool(packet_ids) and all(
        packets.get(packet_id, {}).get("record_id") in owners for packet_id in packet_ids
    )


def _enrich_cards(
    cards: list[dict[str, Any]],
    projection_provenance: Mapping[str, Any] | None,
    packets: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    talents, ambiguous = _locked_talents(projection_provenance)
    mechanics = authority_mechanics()
    enriched: list[dict[str, Any]] = []
    for original in cards:
        card = deepcopy(original)
        record_id = card.get("record_id")
        mechanic = mechanics.get(record_id) if isinstance(record_id, str) else None
        locked = talents.get(record_id) if isinstance(record_id, str) else None
        stated_owners = {card[key] for key in (*_OWNER_KEYS, "parent_sphere_id") if card.get(key)}
        code = None
        if isinstance(record_id, str) and record_id in ambiguous:
            code = "LOCKED_MECHANICS_SOURCE_AMBIGUOUS_OR_OWNER_INVALID"
        elif mechanic is None:
            # No typed row. The card stays in as an unresolved action only when its record is of a kind
            # whose mechanics are typed: a Talent (sealed lock or record id), an Aspect base ability, or
            # a constructed art. Any other selected record (Aspect, Path, Background...) is no action.
            if not (locked or (isinstance(record_id, str) and record_id.startswith(_TALENT_RECORD_PREFIXES))
                    or card.get("section") == "sphere_automatic_components"
                    or card.get("constructed_immortal_source_binding") or card.get("constructed_forged_source_binding")):
                enriched.append(card)
                continue
            code = "LOCKED_MECHANICS_SOURCE_NOT_FOUND"
        elif (stated_owners and stated_owners != {mechanic.get("sphere_id")}) or (
            locked is not None and _resolved_sphere_owner(locked) != mechanic.get("sphere_id")
        ):
            code = "LOCKED_MECHANICS_OWNER_MISMATCH"
        elif locked is None and not _owns_packet_record(
            record_id, card.get("parent_sphere_id"), mechanic, card.get("source_packet_ids"), packets
        ):
            code = "LOCKED_MECHANICS_OWNER_MISMATCH"
        card.pop("mechanics_source", None)
        if code:
            card["_source_authority_error"] = {"code": code}
        else:
            if locked:
                for key, source_key in (("full_description", "full_description"), ("one_line_description", "short_description")):
                    text = locked.get(source_key)
                    if isinstance(text, str) and text.strip():
                        card[key] = text.strip()
            card["mechanics_source"] = _typed_source_identity(record_id, mechanic)
        enriched.append(card)
    return enriched


def produce_action_documents(
    selected_record_cards: Iterable[Mapping[str, Any]],
    *,
    project_id: str | None = None,
    project_revision: int | None = None,
    projection_provenance: Mapping[str, Any] | None = None,
    native_authority_root: Path | None = None,
    acquisition_packets: Iterable[Mapping[str, Any]] = (),
    _authenticated_constructed_immortal_sources: Mapping[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Project the selected records with a structured action economy."""

    materialized = _sorted_cards(selected_record_cards)
    materialized = _enrich_cards(
        materialized, projection_provenance, {p["packet_id"]: p for p in acquisition_packets}
    )
    if native_authority_root is not None:
        for card in materialized:
            record_id = card.get("record_id")
            binding = native_path_binding(native_authority_root, record_id) if isinstance(record_id, str) else None
            if binding is not None:
                # Retain the source-required blocker until Command4 independently
                # validates this binding. Do not promote display text to authority.
                card["native_source_binding"] = binding
                mechanic = authority_mechanics().get(record_id)
                if mechanic is not None:
                    card["mechanics_source"] = _typed_source_identity(record_id, mechanic)
                card["_source_authority_error"] = {"code": "NATIVE_SOURCE_REQUIRES_ACQUISITION_PROOF"}
        materialized = [
            operation
            for card in materialized
            for operation in expand_native_operation_cards(native_authority_root, card)
        ]
    candidates: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    duplicate_ids: list[str] = []
    authenticated_sources = (
        _authenticated_constructed_immortal_sources
        if isinstance(_authenticated_constructed_immortal_sources, Mapping)
        else {}
    )
    for card in materialized:
        record_id = card.get("record_id")
        if isinstance(record_id, str) and record_id in seen_ids:
            duplicate_ids.append(record_id)
        if isinstance(record_id, str):
            seen_ids.add(record_id)
        candidate, issue = _candidate(
            card,
            expected_project_id=project_id,
            authenticated_constructed_immortal_source=(
                authenticated_sources.get(record_id)
                if isinstance(record_id, str)
                else None
            ),
        )
        if candidate is None:
            continue
        candidates.append(candidate)
        if issue is not None:
            unresolved.append(issue)
    if duplicate_ids:
        unresolved.append({
            "record_id": None,
            "missing_fields": ["unique_record_id"],
            "diagnostics": [{"code": "ACTION_RECORD_DUPLICATE", "record_ids": sorted(set(duplicate_ids))}],
            "status": "NON_EXECUTABLE_DUPLICATE_RECORD",
        })
        for candidate in candidates:
            if candidate.get("record_id") in duplicate_ids:
                candidate["missing_fields"] = list(dict.fromkeys([*candidate.get("missing_fields", []), "unique_record_id"]))
                candidate["executable"] = False
                candidate["execution_authority"] = False
                candidate["display_only_not_execution_authority"] = True

    executable = [deepcopy(row) for row in candidates if row.get("executable") is True]
    eligible_count = len(candidates)
    action_authority = bool(eligible_count and len(unresolved) == 0 and len(executable) == eligible_count)
    if not eligible_count:
        status = "NO_EXPLICIT_ACTION_RECORDS"
    elif action_authority:
        status = "ACTION_SURFACE_READY"
    else:
        status = "ACTION_SURFACE_PARTIAL"
    identity = {}
    if isinstance(project_id, str):
        identity["project_id"] = project_id
    if type(project_revision) is int:
        identity["project_revision"] = project_revision
    provenance = {
        "algorithm": ACTION_ALGORITHM_VERSION,
        "selected_record_count": len(materialized),
        "eligible_record_count": eligible_count,
        "project_identity": identity,
        "workspace_authority": "C2B2_INPUT_ONLY",
    }
    candidate_document = {
        "schema_version": ACTION_CANDIDATES_SCHEMA,
        "status": status,
        "candidate_status": "CANDIDATE_NON_AUTHORITATIVE",
        "mechanical_authority": True,
        "execution_authority": action_authority,
        "global_combat_readiness": False,
        **identity,
        "candidates": deepcopy(candidates),
        "unresolved": deepcopy(unresolved),
        "provenance": provenance,
    }
    surface = {
        "schema_version": ACTION_SURFACE_SCHEMA,
        "status": status,
        "candidate_status": "CANDIDATE_NON_AUTHORITATIVE",
        "mechanical_authority": True,
        "execution_authority": action_authority,
        "global_combat_readiness": False,
        "workspace_authority": "C2B2_INPUT_ONLY",
        **identity,
        "actions": [row for row in executable if row["action_type"] != "procedure"],
        "procedures": [row for row in executable if row["action_type"] == "procedure"],
        "unresolved": deepcopy(unresolved),
        "provenance": provenance,
    }
    audit = {
        "schema_version": ACTION_AUDIT_SCHEMA,
        "status": status,
        "candidate_status": "CANDIDATE_NON_AUTHORITATIVE",
        "mechanical_authority": True,
        "execution_authority": action_authority,
        "global_combat_readiness": False,
        "executable_actions_created": len(executable),
        "display_records_promoted": len(executable),
        "eligible_explicit_action_records": eligible_count,
        "unresolved_records": deepcopy(unresolved),
        "legacy_pinned_command4_validation": "NOT_RUN",
        "blocking_for_c2b2": False,
        **identity,
    }
    coverage = {
        "schema_version": TALENT_COVERAGE_SCHEMA,
        "status": status,
        "candidate_status": "CANDIDATE_NON_AUTHORITATIVE",
        "mechanical_authority": True,
        "execution_authority": action_authority,
        "global_combat_readiness": False,
        "records": [
            {
                "record_id": row.get("record_id"),
                "action_id": row.get("action_id"),
                "eligible": True,
                "executable": row.get("executable") is True,
                "missing_fields": deepcopy(row.get("missing_fields") or []),
            }
            for row in candidates
        ],
        "combat_execution_complete": action_authority,
        "legacy_pinned_command4_validation": "NOT_RUN",
        **identity,
    }
    return {
        "Action_Authoring_Candidates.json": candidate_document,
        "Complete_Action_Surface.json": surface,
        "Executable_Action_Audit.json": audit,
        "Talent_Execution_Coverage_Audit.json": coverage,
    }


class Command4ActionProducer:
    """Small stateless adapter for the post-workspace action projection."""

    @staticmethod
    def produce(
        selected_record_cards: Iterable[Mapping[str, Any]],
        *,
        project_id: str | None = None,
        project_revision: int | None = None,
        projection_provenance: Mapping[str, Any] | None = None,
        native_authority_root: Path | None = None,
        acquisition_packets: Iterable[Mapping[str, Any]] = (),
        _authenticated_constructed_immortal_sources: Mapping[str, Any] | None = None,
    ) -> dict[str, dict[str, Any]]:
        return produce_action_documents(
            selected_record_cards,
            project_id=project_id,
            project_revision=project_revision,
            projection_provenance=projection_provenance,
            native_authority_root=native_authority_root,
            acquisition_packets=acquisition_packets,
            _authenticated_constructed_immortal_sources=_authenticated_constructed_immortal_sources,
        )


__all__ = [
    "ACTION_AUDIT_SCHEMA",
    "ACTION_CANDIDATES_SCHEMA",
    "ACTION_SURFACE_SCHEMA",
    "ACTION_ALGORITHM_VERSION",
    "Command4ActionProducer",
    "produce_action_documents",
]
