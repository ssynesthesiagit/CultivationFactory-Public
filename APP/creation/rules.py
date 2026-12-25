"""The installed rules a new character is made from, worked out once per process."""
from __future__ import annotations

import json
from functools import cached_property, lru_cache
from typing import Any

from app.core import Database
from canonical_catalog.service import CanonicalCatalogAuthorityService
from creation_training_authority import build_creation_training_contract
from non_aspect_authority.service import NonAspectAuthorityService

from .menus import Menus


class Rules:
    def __init__(self, db: Database, authority: NonAspectAuthorityService, catalog: CanonicalCatalogAuthorityService) -> None:
        self.db, self.authority, self.catalog = db, authority, catalog
        # What the event compiler reads, by record id. The same for every character.
        self.compiled: dict[str, dict[str, Any] | None] = {}
        self.forge: tuple[str, Any] = ("", None)  # the character asked about last, and where it forges its techniques
        self.workshop: tuple[str, Any] = ("", None)  # the same for its Immortal Arts

    @cached_property
    def records(self) -> dict[str, dict[str, Any]]:
        with self.db.connection() as conn:
            return {
                row[0]: json.loads(row[1])
                for row in conn.execute(
                    "SELECT c.record_id,c.data_json FROM catalog_records c JOIN content_packs k"
                    " ON k.pack_id=c.pack_id AND k.version=c.pack_version WHERE k.lifecycle_state='published'"
                )
            }

    @cached_property
    def menus(self) -> Menus:
        return Menus(self)

    @lru_cache(maxsize=None)
    def path(self, path_id: str) -> dict[str, Any]:
        return self.authority.project_locked_path_catalog_record(path_id)

    def record(self, record_id: str) -> dict[str, Any]:
        return self.path(record_id) if record_id in self.authority.path_profiles else self.records[record_id]

    def training_route(self, record_id: str) -> dict[str, Any]:
        return self.training["records"][record_id]

    def origin_channel(self, origin_id: str) -> str:
        """One Origin Insight is published with a channel of its own."""
        authority = self.records[origin_id]["compatibility"]["factory"].get("stage2_authority") or {}
        return (authority.get("allowed_channels") or ["origin-insight-selection"])[0]

    def background_route(self, choices: dict[str, list[str]]) -> dict[str, str]:
        talent_id = choices["background_talent"][0]
        options = self.authority.background_route_authority[choices["background"][0]]["route_options"]
        route = next(option for option in options if option["background_talent_choice_id"] == talent_id)
        return {key: route[key] for key in ("background_route_record_id", "background_aspect_choice_id", "background_talent_choice_id")}

    def proficiency_row(self, record_id: str) -> dict[str, Any]:
        """The printed text and source a starting proficiency is read from."""
        record = self.records[record_id]
        return {"record_id": record_id, "summary": record.get("summary"), "source": record.get("source")}

    @cached_property
    def training(self) -> dict[str, Any]:
        """How each Aspect, Talent and Recorded Art is learned during creation."""
        return build_creation_training_contract(
            self.records, target_cl=1, power_band=None, canonical_talent_resolver=self.catalog.resolve_talent_id,
        )
