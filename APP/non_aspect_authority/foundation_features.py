"""Foundation Feature blocks by stage, from the playable Foundations catalog (owner 2026-09-25).

A finished character's owner sheet carries ``foundation.mechanics.source_passives``
(numeric bonuses already applied at creation, see ``foundation_mechanics.py``) but
not the Foundation's other printed features, and combat never sees them either.
This module reads each Foundation's pinned Bible entry (Book 4) through
``foundation_mechanics.py`` and returns every printed feature bullet,
tagged with the stage group it is printed under, for the typed mechanics
authority and the combat compiler.
"""
from __future__ import annotations

import re
from typing import Any

from . import foundation_mechanics as _fm

# One progression for every Foundation. The catalog's shared "Integrated or
# Intermediate Expressions" heading uses Intermediate for the same tier.
# Latent has no currently printed feature blocks; Unstable is not a stable tier.
STAGE_ORDER = ("Latent", "Common Expression", "Awakened", "Integrated", "Refined", "Perfected")
_STAGE_ALIASES = {"Intermediate": "Integrated"}


def _slug(value: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", value.lower())).strip("_")


def feature_id(foundation_id: str, name: str) -> str:
    return f"foundation.{foundation_id}.{_slug(name)}"


def foundation_feature_blocks(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Every printed feature of one Foundation record, tagged by stage.

    Features come from the pinned Bible entry through
    ``foundation_mechanics.foundation_bible_features``; the stage is the
    printed group heading. Scope bullets are compatibility statements and
    are not feature blocks (decided in that helper).
    """
    return [
        {
            "name": feature["name"],
            "stage": feature["stage"],
            "fields": {"Available At": feature["stage"] or "", "Effect": feature["text"]},
        }
        for feature in _fm.foundation_bible_features(record)
    ]


def features_for_stage(foundation_id: str, stage: str | None) -> list[dict[str, Any]]:
    """Every feature available at or below ``stage`` (cumulative), catalog order.

    An unrecognized or unstable stage (e.g. a Foundation's alternate "Unstable"
    initial state) grants none, matching how the initial-mechanics layer already
    treats an unstable Foundation as unable to claim its stable benefits.
    """
    if not isinstance(stage, str):
        return []
    stage = _STAGE_ALIASES.get(stage, stage)
    if stage not in STAGE_ORDER:
        return []
    record = _fm.verified_foundation_records().get(foundation_id)
    if record is None:
        return []
    allowed = STAGE_ORDER[: STAGE_ORDER.index(stage) + 1]
    return [
        {**feature, "id": feature_id(foundation_id, feature["name"])}
        for feature in foundation_feature_blocks(record) if feature["stage"] in allowed
    ]


def iter_all_features() -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """(foundation_id, record, feature) for every printed feature of every verified Foundation."""
    return [
        (foundation_id, record, feature)
        for foundation_id, record in sorted(_fm.verified_foundation_records().items())
        for feature in foundation_feature_blocks(record)
    ]
