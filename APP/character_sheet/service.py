"""The owner sheet: the one file a finished character keeps, rebuilt from its events when the rules change."""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import os
import threading
import zipfile
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

from app.core import Database, FoundryError
from project_store.service import ProjectStore
from projector.service import ProjectionService

logger = logging.getLogger(__name__)


@functools.lru_cache(maxsize=2)
def _method_registry_rows(path_text: str, expected_sha256: str) -> dict[str, dict[str, Any]]:
    data = Path(path_text).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        return {}
    return {row["method_id"]: row for row in json.loads(data)["methods"] if isinstance(row, dict) and "method_id" in row}


def method_printed_entry(method: Mapping[str, Any]) -> dict[str, Any] | None:
    """Published owner-facing Method entry for creation and Grow. Display only.

    Read from the typed Method registry pinned by the record's own
    ``registry_sha256``.
    """

    mechanics = method.get("mechanics") or {}
    method_id = mechanics.get("method_id") or method.get("record_id")
    expected = mechanics.get("registry_sha256")
    if not isinstance(method_id, str) or not isinstance(expected, str):
        return None
    path = Path(__file__).resolve().parents[1] / "non_aspect_authority" / "authority" / "Tianxia_Methods_Typed_Registry_v0_6.json"
    try:
        row = _method_registry_rows(str(path), expected).get(method_id)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(row, dict):
        return None
    readable = row.get("owner_readable") or {}
    acquisition = row.get("acquisition") or {}

    def text(value: Any) -> str:
        return value.strip().rstrip(".") + "." if isinstance(value, str) and value.strip() else ""

    tier = acquisition.get("access_tier")
    fields = [
        ("Foundation relationship", readable.get("foundation_summary")),
    ]
    access = [
        ("Access", tier.replace("_", " ").capitalize() if isinstance(tier, str) else None),
    ]
    return {
        "description": text(readable.get("full_description")),
        "fields": [{"label": label, "text": text(value)} for label, value in fields if text(value)],
        "access": [{"label": label, "text": text(value)} for label, value in access if text(value)],
        "risks": [],
        "switching": [],
    }


class CharacterSheetService:
    def __init__(self, db: Database):
        self.db = db
        self.projects = ProjectStore(db)
        self.projections = ProjectionService(db)
        self._refreshing = threading.Lock()

    def path(self, project_id: str) -> Path:
        return self.db.settings.data_dir / "character_sheets" / f"{project_id}.json"

    def make(self, project_id: str, *, path_record: Any = None) -> dict[str, Any]:
        """Build the character's sheet from its events under the installed rules and keep it."""
        built = self.projections.reduce(project_id, path_record=path_record)
        project = self.projects.get_project(project_id)["project"]
        sheet = self._build_snapshot(project, built.ledger, built.rules_selection_packets, built.project_display_contract)
        sheet["installed_rules_sha256"] = self.projects.installed_rules_sha256()
        sheet["changed_at"] = project["updated_at"]  # the file is also rewritten when the rules change
        self.write(project_id, sheet)
        return sheet

    def write(self, project_id: str, sheet: dict[str, Any]) -> None:
        path = self.path(project_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        beside = path.with_suffix(".new")
        beside.write_text(json.dumps(sheet, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(beside, path)

    def take_from_old_packages(self) -> None:
        """A character an earlier version kept as a package gets its sheet. The old folders stay, so that version can still start."""
        with self.db.connection() as conn:
            here = {row[0] for row in conn.execute("SELECT project_id FROM projects")}
        for package in (self.db.settings.data_dir / "portable_characters").glob("*/current.zip"):
            if package.parent.name in here and not self.path(package.parent.name).is_file():
                with zipfile.ZipFile(package) as archive:
                    self.write(package.parent.name, json.loads(archive.read("Tianxia_Owner_Character_Sheet_v1.json")))

    def refresh(self, project_id: str) -> None:
        """Rebuild a finished character's sheet when the installed rules are not the ones it shows.

        A character whose picks the installed rules no longer hold keeps the sheet it has.
        """
        with self._refreshing:
            path = self.path(project_id)
            if not path.is_file() or json.loads(path.read_text(encoding="utf-8")).get("installed_rules_sha256") == self.projects.installed_rules_sha256():
                return
            try:
                self.make(project_id)
            except FoundryError as exc:
                logger.info("Character %s keeps its earlier sheet: %s %s", project_id, exc.code, exc.message)

    @classmethod
    def _creation_feature_choices(cls, project: dict[str, Any], path_feature_ids: list[str]) -> dict[str, Any]:
        """The Defensive Discipline (and other build) picks recorded at creation, in the compiler's grant shape."""
        from character_creation.feature_choices import resolve as resolve_feature_choices

        picks = cls._user_locks(project).get("character_sheet.feature_choices") or {}
        if not picks:
            return {}
        # Creation locks can outlive a Path change. Project only choices owned by the current sheet;
        # the resolver still validates the options for those features and all incoming creation requests.
        picks = {source: choice for source, choice in picks.items() if source in path_feature_ids}
        return resolve_feature_choices([{"canonical_id": row, "display_name": row} for row in path_feature_ids], picks, required=False)

    @staticmethod
    def _user_locks(project: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for item in project.get("user_locks") or []:
            if isinstance(item, dict) and isinstance(item.get("field"), str):
                result[item["field"]] = item.get("value")
        return result

    @staticmethod
    def _owner_lock_rows(project: dict[str, Any]) -> list[dict[str, Any]]:
        rows = [dict(item) for item in project.get("user_locks") or [] if isinstance(item, dict)]
        rows.sort(key=lambda item: (int(item.get("created_revision") or 0), str(item.get("lock_id") or "")))
        return rows

    @staticmethod
    def _build_record_cards(packets: dict[str, Any], contract: dict[str, Any]) -> list[dict[str, Any]]:
        """One card per chosen or granted record, with the text the Bible prints for it."""
        from combat.status_text import printed_rules
        from non_aspect_authority.subpath_excerpts import resolve_bible

        cards: list[dict[str, Any]] = []
        for rule in contract["rules"]:
            record_id, name = rule["record_id"], str(rule.get("display_name") or rule["record_id"])
            full = str(rule.get("full_description") or "").strip()
            if not full:
                full = (printed_rules().get(record_id) or "").strip()
            if not full:
                printed = resolve_bible(record_id, str(rule.get("display_name") or ""))
                full = printed[0].strip() if printed else ""
            full = full or "Read this record in its printed rules."
            one_line = str(rule.get("one_line_description") or "").strip() or next(
                (line.strip().lstrip("#").strip() for line in full.splitlines() if line.strip() and not line.lstrip().startswith("#")), name)
            acquired, source = rule.get("acquisition_source") or {}, rule.get("source") or {}
            cards.append({
                "record_id": record_id,
                "record_hash": rule.get("record_hash"),
                "display_name": rule.get("display_name"),
                "section": rule.get("section"),
                "subsection": rule.get("subsection"),
                "acquisition_cl": acquired.get("target_cl"),
                "acquisition_route": acquired.get("advancement_kind"),
                "source_packet_ids": list(acquired.get("packet_ids") or []),
                "timing_or_category": rule.get("display_timing_or_category"),
                "one_line_description": one_line,
                "full_description": full,
                "source": {"path": source.get("path") or "", "anchor": source.get("anchor") or "", "sha256": source.get("source_hash") or ""},
                "parent_aspect_id": rule.get("parent_aspect_id"),
                "automatic_component_flags": deepcopy(rule.get("automatic_component_flags") or {}),
            })
        cards.sort(key=lambda item: (
            str(item["section"] or ""),
            -1 if item["acquisition_cl"] is None else int(item["acquisition_cl"]),
            str(item["display_name"] or "").casefold(),
            item["record_id"],
        ))
        return cards

    @staticmethod
    def _skills(core: dict[str, Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        multipliers = core.get("skill_proficiency_multipliers") or {}
        bonuses = core.get("skills") or {}
        sources = core.get("skill_sources") or {}
        ability_map = core.get("skill_ability_map") or {}
        for skill in sorted(set(bonuses) | set(multipliers) | set(sources), key=str.casefold):
            multiplier = int(multipliers.get(skill) or 0)
            rows.append({
                "skill": skill,
                "ability": ability_map.get(skill),
                "bonus": bonuses.get(skill),
                "proficiency": "expertise" if multiplier >= 2 else "proficient" if multiplier == 1 else "untrained",
                "proficiency_multiplier": multiplier,
                "sources": sorted(str(value) for value in sources.get(skill) or []),
            })
        return rows

    @staticmethod
    def _card_groups(cards: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for card in cards:
            groups.setdefault(str(card.get("section") or "other"), []).append(card)
        return {key: groups[key] for key in sorted(groups)}

    @staticmethod
    def _levels_with_earned_feature_occurrences(
        levels: Any,
        occurrences: list[dict[str, Any]],
    ) -> list[Any]:
        """Join automatic Path occurrences to their actual level event.

        Subpath rows are deliberately excluded: a late Subpath acquisition is
        shown in the occurrence collection at its real acquisition event and
        must not be backdated onto an older printed threshold in Leveling.
        """

        by_acquisition_event: dict[str, list[dict[str, Any]]] = {}
        for occurrence in occurrences:
            if not isinstance(occurrence, dict) or occurrence.get("parent_kind") != "path":
                continue
            event = occurrence.get("acquisition_event")
            event_id = occurrence.get("acquisition_event_id")
            if (
                not isinstance(event, dict)
                or event.get("kind") != "level_advance"
                or not isinstance(event_id, str)
                or event.get("event_id") != event_id
            ):
                continue
            by_acquisition_event.setdefault(event_id, []).append(deepcopy(occurrence))

        if not isinstance(levels, list):
            return []
        enriched: list[Any] = []
        for level in levels:
            if not isinstance(level, dict):
                enriched.append(deepcopy(level))
                continue
            row = deepcopy(level)
            event_id = row.get("event_id")
            row["earned_feature_occurrences"] = deepcopy(
                by_acquisition_event.get(event_id, []) if isinstance(event_id, str) else []
            )
            enriched.append(row)
        return enriched

    def _publish_worn_armour(self, snapshot: dict[str, Any], ledger: dict[str, Any]) -> None:
        """Publish the Armor Class and Speed this character actually fights with.

        The sheet published only the unarmored calculation and the unpenalized Speed, so a character
        wearing heavy armour read an Armor Class and a Speed the table never used (AUDIT9b NEW-1,
        NEW-2).  ``combat.armour`` is the single reader of both equipment slots; this asks it the same
        question the compiler asks about the same published document, so the sheet and the fight use
        one derivation and cannot drift apart.

        The projection's own ``armor_class.base_value``/``value`` and ``speed.walking_ft`` are left
        exactly as they are: this document is what the compiler reads on the next compile, where
        ``_ac_basis`` recovers the unarmored basis from those AC fields and the Strength penalty is
        subtracted from ``walking_ft``.  The numbers a fight would use are published beside them as
        ``effective_value`` and ``effective_walking_ft``, with a plain sentence for each, alongside
        ``unarmored_value`` -- what the character would have with no armour and no Shield.

        The starting kit is read from the ledger's own equipment rows, which is where the compiler
        reads it from too; the compiler's equipment-normalization hook only re-keys thrown weapons and
        touches no armour number.  A sheet that records no starting kit publishes nothing here, and the
        fight is unchanged for such a character.
        """
        from combat import armour

        kit = next((row.get("starting_kit") for row in ledger.get("equipment") or []
                    if isinstance(row, dict) and row.get("starting_kit")), None)
        if not isinstance(kit, dict):
            return
        facts = armour.sheet_facts(snapshot, kit)
        statistics = snapshot["ability_scores_and_statistics"]
        statistics["armor_class"].update({
            "effective_value": facts["armor_class"],
            # The real unarmored total, for the "is the armour worth it?" comparison. ``base_value``
            # cannot be shown as "unarmored": it is the chosen calculation before the standing bonuses
            # are folded in, so it is not what the character would have without their armour.
            "unarmored_value": facts["unarmored"],
            "worn": facts["worn"],
            "worn_armor": facts["armor_name"],
            "worn_note": facts["armor_note"],
        })
        statistics["speed"].update({
            "effective_walking_ft": facts["speed_ft"],
            "worn_note": facts["speed_note"],
        })

    def _publish_starting_loadout(self, snapshot: dict[str, Any]) -> None:
        """The Factory/Grow sheet previews the same equipment policy as a new match."""
        if not snapshot.get("equipment"):
            return
        from combat.factory_compiler import compile_character
        bundle = compile_character(snapshot, actor_id="actor:factory.sheet_preview")
        snapshot["starting_loadout"] = deepcopy(bundle["carrying"]["starting_loadout"])

    def _build_snapshot(
        self, project: dict[str, Any], ledger: dict[str, Any], packets: dict[str, Any], contract: dict[str, Any],
    ) -> dict[str, Any]:
        cards = self._build_record_cards(packets, contract)
        cards_by_id = {card["record_id"]: card for card in cards}
        groups = self._card_groups(cards)
        character = deepcopy(ledger.get("character") or {})
        core = deepcopy(ledger.get("core_stats") or {})
        background_origin = deepcopy(ledger.get("background_origin") or {})
        owner_locks = self._owner_lock_rows(project)
        owner_lock_values = {
            row.get("field"): row.get("value")
            for row in owner_locks
            if isinstance(row.get("field"), str)
        }
        final_display_name = owner_lock_values.get("character.identity.final_display_name")
        final_concept = owner_lock_values.get("character.identity.final_concept")
        if isinstance(final_display_name, dict):
            final_display_name = final_display_name.get("value")
        if isinstance(final_concept, dict):
            final_concept = final_concept.get("value")
        if isinstance(final_display_name, str) and final_display_name.strip():
            character["name"] = final_display_name.strip()
        if isinstance(final_concept, str) and final_concept.strip():
            character["concept"] = final_concept.strip()

        title = character.get("title")
        title_status = character.get("title_status") or ("SELECTED" if title else "OPTIONAL_OMITTED_BY_OWNER")
        ability_scores = core.get("ability_scores") or {}
        ability_modifiers = core.get("ability_modifiers") or {}
        ability_rows = [
            {"ability": ability, "score": ability_scores.get(ability), "modifier": ability_modifiers.get(ability)}
            for ability in ("STR", "DEX", "CON", "INT", "WIS", "CHA")
        ]
        ac_generation = core.get("ac_generation") or {}
        chosen_ac = next(
            (row for row in ac_generation.get("alternatives_considered") or []
             if row.get("calculation_id") == ac_generation.get("calculation_id")),
            None,
        )
        ac_calculation = (
            f"{chosen_ac['display_name']}: {core.get('ac_base')} base AC. {ac_generation.get('rule', '')}".strip()
            if chosen_ac else
            "See the Armor Class calculation."
        )
        conditional_ac = "; ".join(
            f"{row.get('display_name') or row['feature_id']}: "
            f"{('+' + str(row['bonus']) + ' AC; ') if row.get('bonus') is not None else ''}"
            f"{row.get('condition') or 'Requires its printed activation and conditions.'}"
            for row in ac_generation.get("conditional_bonus_sources") or []
        ) or "No conditional AC bonus is included in this value."
        background = background_origin.get("background") or {}
        origin = background_origin.get("origin_insight") or {}
        background_card = cards_by_id.get(str(background.get("background_id")))
        origin_card = cards_by_id.get(str(origin.get("origin_insight_id")))
        path_rows = deepcopy(ledger.get("path_selections") or [])
        subpath_rows = deepcopy(ledger.get("subpaths") or [])
        path_cards = [
            cards_by_id[str(row.get("path_id"))]
            for row in path_rows
            if isinstance(row, dict) and row.get("path_id") in cards_by_id
        ]
        path_card = cards_by_id.get(str(character.get("path_id"))) or (path_cards[0] if path_cards else None)
        primary_path_id = str((path_card or {}).get("record_id") or character.get("path_id") or "")
        subpath_cards = [
            cards_by_id[str(row.get("subpath_id"))]
            for row in subpath_rows
            if isinstance(row, dict) and row.get("subpath_id") in cards_by_id
        ]
        primary_subpath_row = next(
            (
                row for row in subpath_rows
                if isinstance(row, dict) and str(row.get("owning_path_id") or "") == primary_path_id
            ),
            None,
        )
        subpath_card = cards_by_id.get(str((primary_subpath_row or {}).get("subpath_id"))) if primary_subpath_row else None
        earned_feature_occurrences = deepcopy(contract["earned_feature_occurrences"])
        method_projection = deepcopy(ledger.get("method") or {})
        foundation_projection = deepcopy(ledger.get("foundation") or {})

        canonical_allocations = []
        for packet in sorted(packets.get("packets") or [], key=lambda row: int(row.get("sequence") or 0)):
            canonical_allocations.append({
                "sequence": packet.get("sequence"),
                "target_cl": packet.get("target_cl"),
                "advancement_kind": packet.get("advancement_kind"),
                "record_id": packet.get("record_id"),
                "display_name": packet.get("display_name"),
                "event_id": packet.get("event_id"),
                "event_hash": packet.get("event_hash"),
                "packet_id": packet.get("packet_id"),
                "stage2_rule_id": packet.get("stage2_rule_id"),
            })

        trained_choices = [
            deepcopy(choice)
            for level in (ledger.get("advancement") or {}).get("levels") or []
            for choice in level.get("trained_choices") or []
            if isinstance(choice, dict)
        ]
        advancement_levels = self._levels_with_earned_feature_occurrences(
            (ledger.get("advancement") or {}).get("levels") or [],
            earned_feature_occurrences,
        )

        snapshot: dict[str, Any] = {
            "schema_version": "TianxiaFoundry.OwnerCharacterSheet.v1",
            "identity": {
                "display_name": character.get("name"),
                "title": title,
                "title_status": title_status,
                "concept": character.get("concept"),
                "species": character.get("species"),
                "creature_type": character.get("creature_type"),
                "size": character.get("size"),
                "cultivation_level": character.get("cl"),
                "realm": character.get("realm"),
                "realm_display": f"{character.get('realm')} Realm" if character.get("realm") else None,
                "path": character.get("path"),
                "path_id": character.get("path_id"),
                "paths": deepcopy(path_rows),
                "path_ids": [row.get("path_id") for row in path_rows if isinstance(row, dict) and row.get("path_id")],
                "key_ability": character.get("key_ability"),
                "proficiency_bonus": character.get("pb"),
            },
            "ability_scores_and_statistics": {
                "abilities": ability_rows,
                "armor_class": {
                    "value": core.get("ac_active"),
                    "base_value": core.get("ac_base"),
                    "generation": deepcopy(ac_generation),
                    "calculation": ac_calculation,
                    "formula_trace": deepcopy((core.get("ac_generation") or {}).get("trace")),
                    "conditional_note": conditional_ac,
                },
                "initiative": {
                    "bonus": core.get("initiative_bonus"),
                    "check": "1d20 + initiative bonus",
                    "ability": "DEX",
                    "formula_trace": deepcopy((core.get("initiative_generation") or {}).get("trace")),
                },
                "speed": {"walking_ft": core.get("speed_ft"), "generation": deepcopy(core.get("speed_generation"))},
                "hit_points": {"maximum": core.get("hp_max"), "build_state_current": core.get("hp_current"), "progression": deepcopy(core.get("hp_generation"))},
                "primary_resource": {
                    "name": core.get("primary_resource_name"),
                    "maximum": core.get("primary_resource_max"),
                    "build_state_current": core.get("primary_resource_current"),
                    "definitions": deepcopy(ledger.get("resources") or []),
                },
                "technique_attack_bonus": core.get("technique_attack_bonus"),
                "technique_save_dc": core.get("save_dc"),
                "skills": self._skills(core),
            },
            "background_and_origin": {
                "background": background,
                "background_record_id": background_card.get("record_id") if background_card else None,
                "origin_insight": origin,
                "origin_record_id": origin_card.get("record_id") if origin_card else None,
                "background_talent_record_id": next(
                    (row.get("talent_id") for row in ledger.get("talents") or [] if row.get("acquisition_type") == "background_talent"),
                    None,
                ),
            },
            "path_and_subpath": {
                "path": next(
                    (row for row in path_rows if isinstance(row, dict) and row.get("path_id") == primary_path_id),
                    path_rows[0] if path_rows else None,
                ),
                "path_record_id": path_card.get("record_id") if path_card else None,
                "paths": deepcopy(path_rows),
                "path_record_ids": [card["record_id"] for card in path_cards],
                "subpaths": deepcopy(subpath_rows),
                "subpath": primary_subpath_row,
                "subpath_record_id": subpath_card.get("record_id") if subpath_card else None,
                "subpath_record_ids": [card["record_id"] for card in subpath_cards],
                "bindings": [
                    {
                        "path_id": row.get("owning_path_id"),
                        "subpath_id": row.get("subpath_id"),
                        "source_packet_ids": deepcopy(row.get("source_packet_ids") or []),
                    }
                    for row in subpath_rows
                    if isinstance(row, dict)
                ],
                "path_feature_record_ids": [card["record_id"] for card in groups.get("path_features", [])],
                "feature_build_choices": self._creation_feature_choices(
                    project, [card["record_id"] for card in groups.get("path_features", [])]),
                "advancement_feature_record_ids": [card["record_id"] for card in groups.get("advancement_features", [])],
                "source_granted_subpath_feature_record_ids": [
                    row.get("feature_id") for row in ledger.get("features") or [] if row.get("category") == "subpath_feature"
                ],
                "earned_feature_occurrences": earned_feature_occurrences,
            },
            "aspects_and_talents": {
                "aspect_record_ids": [card["record_id"] for card in groups.get("aspects", [])],
                "learned_talent_record_ids": [card["record_id"] for card in groups.get("talents", [])],
                "cultivation_insight_record_ids": [card["record_id"] for card in groups.get("insights", [])],
                "cultivation_insight_occurrences": deepcopy(ledger.get("cultivation_insight_occurrences") or []),
                "automatic_aspect_component_receipts": deepcopy(ledger.get("automatic_aspect_component_receipts") or []),
                "automatic_aspect_components": deepcopy(ledger.get("automatic_aspect_components") or []),
                "trained_choices": trained_choices,
                "automatic_aspect_component_record_ids": sorted({
                    str(row.get("component_id"))
                    for row in ledger.get("automatic_aspect_components") or []
                    if isinstance(row, dict) and row.get("component_id")
                }),
                "background_talent_record_id": next(
                    (row.get("talent_id") for row in ledger.get("talents") or [] if row.get("acquisition_type") == "background_talent"),
                    None,
                ),
            },
            "advancement_history": {
                "event_count": (ledger.get("advancement") or {}).get("event_count"),
                "levels": advancement_levels,
                "canonical_allocations": canonical_allocations,
                "all_owner_locks": owner_locks,
            },
            "explicit_none_systems": deepcopy(ledger.get("typed_none") or {}),
            **({"equipment": deepcopy(ledger["equipment"])} if isinstance(ledger.get("equipment"), list) and ledger["equipment"] else {}),
            "forged_techniques": deepcopy(ledger.get("forged_techniques")),
            "recorded_arts": deepcopy(ledger.get("recorded_arts")),
            "immortal_arts": deepcopy(ledger.get("immortal_arts")),
            "training_sources": deepcopy(ledger.get("training_sources") or []),
            "method": method_projection,
            "foundation": foundation_projection,
            "selected_record_sections": groups,
        }
        # Talent learning uses the same source-bound choice route as Path
        # acquisition. New sheets ask here; missing legacy answers are not guessed.
        from character_creation.feature_choices import project_acquisitions
        project_acquisitions(snapshot)
        self._publish_worn_armour(snapshot, ledger)
        self._publish_starting_loadout(snapshot)
        return snapshot
