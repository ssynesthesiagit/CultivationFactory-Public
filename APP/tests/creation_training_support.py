"""Synthetic creation-training builders shared by focused tests."""

from __future__ import annotations

from creation_training_authority import (
    CREATION_TRAINING_CONTRACT_SCHEMA,
    CREATION_TRAINING_MAX_PER_CL,
    CREATION_TRAINING_ASPECT_KIND,
    CREATION_TRAINING_TALENT_KIND,
)


def _route(
    record_id: str,
    *,
    content_type: str,
    choice_type: str,
    owning_aspect_id: str | None = None,
    minimum_cl: int = 1,
    prerequisites: list[dict] | None = None,
    bonus_talent_eligible: bool = True,
) -> dict:
    return {
        "record_id": record_id,
        "content_type": content_type,
        "choice_type": choice_type,
        "source_route": "published_legal_teaching_route" if content_type == "aspect" else "recorded_self_training",
        "source_record_id": owning_aspect_id or record_id,
        "source_provenance": {
            "record_id": record_id,
            "source_id": f"source.{record_id}",
            "source_hash": "a" * 64,
            "source_anchor": f"rules:{record_id}",
            "source_path": "synthetic_rules.md",
        },
        "owning_aspect_id": owning_aspect_id,
        "bonus_talent_eligible": bonus_talent_eligible,
        "minimum_cl": minimum_cl,
        "realm_rules": {},
        "prerequisites": prerequisites or [],
        "incompatibilities": [],
        "access_category": "Open",
    }


def _contract(*, target_cl: int = 3, required: int | None = None, routes: dict | None = None) -> dict:
    return {
        "schema": CREATION_TRAINING_CONTRACT_SCHEMA,
        "version": 1,
        "target_cl": target_cl,
        "power_band": "rival/boss" if required == 3 else "standard",
        "max_choices_per_cl": CREATION_TRAINING_MAX_PER_CL,
        "required_choices_per_cl": required,
        "bonus_rule": "new_aspect_one_same_aspect_talent_without_slot_cost",
        "construction_mode": "published_route_success_without_rolls",
        "records": routes or {},
        "rule_ids": ["Q06", "RAW-079", "RAW-081"],
    }


def _menu_fixture(*, target_cl: int = 3, required: int | None = None) -> tuple[dict, dict, dict]:
    routes = {
        "aspect.a": _route("aspect.a", content_type="aspect", choice_type="new_aspect"),
        "aspect.z": _route("aspect.z", content_type="aspect", choice_type="new_aspect"),
        "aspect.future": _route("aspect.future", content_type="aspect", choice_type="new_aspect", minimum_cl=5),
        "talent.a": _route("talent.a", content_type="talent", choice_type="known_aspect_talent", owning_aspect_id="aspect.a"),
        "talent.zbonus": _route("talent.zbonus", content_type="talent", choice_type="known_aspect_talent", owning_aspect_id="aspect.z"),
        "talent.chain": _route(
            "talent.chain",
            content_type="talent",
            choice_type="known_aspect_talent",
            owning_aspect_id="aspect.z",
            prerequisites=[{"operator": "requires", "target_id": "talent.zbonus"}],
        ),
        "talent.future": _route("talent.future", content_type="talent", choice_type="known_aspect_talent", owning_aspect_id="aspect.z", minimum_cl=5),
    }
    rows = {
        record_id: {"choice_id": record_id, "name": record_id}
        for record_id in routes
    }
    typed_authority = {
        "aspect_priorities": {
            "stage2_authority_by_choice": {
                record_id: {
                    "authority_complete": True,
                    "allowed_kinds": [CREATION_TRAINING_ASPECT_KIND],
                    "allowed_channels": ["creation-training-published-aspect"],
                }
                for record_id in routes
                if record_id.startswith("aspect.")
            }
        },
        "advancement_skeleton": {
            "stage2_authority_by_choice": {
                record_id: {
                    "authority_complete": True,
                    "allowed_kinds": [
                        CREATION_TRAINING_TALENT_KIND,
                        *(["new_aspect_bonus_talent_acquisition"] if record_id in {"talent.a", "talent.zbonus"} else []),
                    ],
                    "allowed_channels": [
                        "creation-training-known-aspect-talent",
                        *(["new-aspect-bonus"] if record_id in {"talent.a", "talent.zbonus"} else []),
                    ],
                }
                for record_id in routes
                if record_id.startswith("talent.")
            }
        },
    }
    envelope = {
        "creation_training_contract": _contract(target_cl=target_cl, required=required, routes=routes),
        "choices_by_slot": {
            "aspect_priorities": {key: rows[key] for key in routes if key.startswith("aspect.")},
            "advancement_skeleton": {key: rows[key] for key in routes if key.startswith("talent.")},
        },
        "allowed_choices_by_slot": {
            "aspect_priorities": [key for key in routes if key.startswith("aspect.")],
            "advancement_skeleton": [key for key in routes if key.startswith("talent.")],
        },
        "typed_choice_authority_by_slot": typed_authority,
    }
    request = {
        "request_sha256": "b" * 64,
        "owner_planning_preferences": {
            "aspect_priority_ids": ["aspect.z"],
            "talent_priority_ids": ["talent.chain"],
        },
    }
    return request, envelope, routes


