from __future__ import annotations

import json
import logging
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

from app.core import Database, FoundryError, sha256_file, sha256_json
from catalog.service import CatalogService
from factory_authoring import FactoryAuthoringWorkspaceService
from factory_authoring.command5_profile import CharacterGMCommand5Profile
from gm_export import GMCharacterExportService
from portable_character import PortableCharacterPackageService
from projector.service import ProjectionService
from projector.verification import ProjectionVerifier
from stage2 import Stage2AdvancementService

logger = logging.getLogger(__name__)
_REFRESH_LOCK = threading.Lock()


class CharacterProductionReleaseAdapter:
    """Bounded adapter over the established Command 5/6 release route."""

    def __init__(self, db: Database):
        self.db = db
        self.portable = PortableCharacterPackageService(db)
        self.gm_export = GMCharacterExportService(db)

    _LOCATION_ROOT_FIELDS = {
        "artifact_path",
        "build",
        "build_manifest_path",
        "candidate_zip",
        "deep_audit_path",
        "factory_root",
        "fixture_path",
        "gm_model_path",
        "gm_view_model_path",
        "package_path",
        "portable_character_zip",
        "seal_path",
        "workspace",
        "workspace_path",
    }
    _LOCATION_PATHS = {
        ("command5", "workspace"), ("command5", "build"), ("command5", "candidate_zip"),
        ("command5", "gm_model_path"), ("command5", "gm_view_model_path"),
        ("command5", "deep_audit_path"), ("command5", "build_manifest_path"),
        ("command6", "candidate_zip"), ("command6", "portable_character_zip"),
        ("portable_audit", "path"), ("registration", "package_path"),
        ("gm_export", "path"),
        ("factory_authoring", "workspace_path"),
        ("authority_readiness", "factory", "factory_root"),
        ("authority_readiness", "factory", "fixture_path"),
    }
    _TIMESTAMP_ROOT_FIELDS = {"created_at", "updated_at", "verified_at"}
    _TIMESTAMP_PATHS = {
        ("command5", "created_at"), ("command6", "created_at"),
        ("portable_audit", "verified_at"), ("registration", "verified_at"),
    }
    _EXECUTION_LOG_ROOT_FIELDS = {"seal_run", "stdout", "stderr"}
    _EXECUTION_LOG_PATHS = {
        ("command5", "seal_run"),
    }

    @classmethod
    def _is_location_path(cls, parent: tuple[str, ...], key: str) -> bool:
        path = (*parent, key.casefold())
        return (not parent and key.casefold() in cls._LOCATION_ROOT_FIELDS) or path in cls._LOCATION_PATHS

    @classmethod
    def _is_timestamp_path(cls, parent: tuple[str, ...], key: str) -> bool:
        path = (*parent, key.casefold())
        return (not parent and key.casefold() in cls._TIMESTAMP_ROOT_FIELDS) or path in cls._TIMESTAMP_PATHS

    @classmethod
    def _is_execution_log_path(cls, parent: tuple[str, ...], key: str) -> bool:
        path = (*parent, key.casefold())
        return (not parent and key.casefold() in cls._EXECUTION_LOG_ROOT_FIELDS) or path in cls._EXECUTION_LOG_PATHS

    @classmethod
    def _stable(cls, value: Any, *, _context: tuple[str, ...] = ()) -> Any:
        """Project release evidence without erasing mechanical identity.

        This projection deliberately does not use a recursive global blacklist:
        IDs, selected IDs, build values, source package keys, and fields nested
        under mechanics/content/identity remain identity-bearing.  Only known
        process locations, timestamps, and execution-log envelopes are omitted
        from the receipt identity.
        """
        if isinstance(value, dict):
            context = tuple(str(part).casefold() for part in _context)
            semantic_context = bool(
                set(context)
                & {"identity", "mechanics", "content", "model", "stats", "cultivation", "paths", "talents", "insights", "actions", "features", "readiness"}
            )
            normalized: dict[str, Any] = {}
            for key, item in sorted(value.items()):
                key_text = str(key)
                key_folded = key_text.casefold()
                path = (*context, key_folded)
                if cls._is_timestamp_path(context, key_text):
                    continue
                if cls._is_location_path(context, key_text):
                    continue
                if cls._is_execution_log_path(context, key_text) and not semantic_context:
                    continue
                if key_folded == "id" and "package_identity" in context:
                    continue
                if key_folded == "path" and not (set(context) & {"identity", "mechanics", "cultivation", "paths"}):
                    continue
                normalized[key_text] = cls._stable(item, _context=(*_context, key_text))
            return normalized
        if isinstance(value, list):
            return [cls._stable(item, _context=_context) for item in value]
        return value

    def readiness(self) -> dict[str, Any]:
        root = self.db.settings.root_dir
        catalog = CatalogService(self.db).status()
        checks = {
            "repo_catalog_built": bool(
                root.is_dir()
                and int(catalog.get("record_count") or 0) > 0
                and int(catalog.get("installed_pack_count") or 0) > 0
            ),
            "command5_command6_route": bool(
                callable(getattr(CharacterGMCommand5Profile, "command5", None))
                and callable(getattr(ProjectionVerifier, "command6", None))
            ),
            "portable_audit_registration": all(
                callable(getattr(self.portable, name, None))
                for name in ("audit", "register_verified")
            ),
        }
        return {
            "schema": "TianxiaFoundry.CharacterProductionAuthorityReadiness.v1",
            "ready": all(checks.values()),
            "checks": checks,
            # Downstream services still take a factory_root argument; it is
            # now the repo app root, never an extracted zip tree.
            "factory": {"factory_root": str(root)},
        }

    def refresh(self, project_id: str) -> None:
        """Rebuild a finished character's files from its events when the installed rules are not the ones they show.

        A character whose picks the installed rules no longer hold keeps the files it has.
        """
        pointer = self.db.settings.data_dir / "portable_characters" / project_id / "current.json"
        projections = ProjectionService(self.db)
        with _REFRESH_LOCK:
            if (
                not pointer.is_file()
                or json.loads(pointer.read_text(encoding="utf-8")).get("installed_rules_sha256")
                == projections.projects.installed_rules_sha256()
            ):
                return
            try:
                provenance = json.loads(projections.artifact(project_id, "Projection_Provenance_Map.json").read_text(encoding="utf-8"))
                projections._build_for_character_creation(
                    project_id, stage2_service=Stage2AdvancementService(self.db),
                    choice_snapshot=provenance["typed_choice_snapshot"], force=True,
                )
                with tempfile.TemporaryDirectory(prefix="tianxia-refresh-") as output:
                    built = self.compile(project_id, output_root=Path(output), register=True)
                candidates = self.db.settings.data_dir / "factory_candidates" / project_id
                for earlier in candidates.iterdir():
                    if earlier.is_dir() and earlier.name != built["gm_model_sha256"]:
                        shutil.rmtree(earlier)
            except FoundryError as exc:
                logger.info("Character %s keeps its earlier files: %s %s", project_id, exc.code, exc.message)

    def compile(
        self,
        project_id: str,
        *,
        output_root: Path,
        register: bool = False,
    ) -> dict[str, Any]:
        readiness = self.readiness()
        if not readiness["ready"]:
            raise FoundryError("CG1_PRODUCTION_AUTHORITY_NOT_READY", "The production release authority is not ready.", details=readiness)
        vendor = readiness["factory"]
        factory_root = Path(vendor["factory_root"])
        profile_service = CharacterGMCommand5Profile(self.db, factory_root=factory_root)
        authoring = FactoryAuthoringWorkspaceService(self.db).build(project_id)
        command5 = profile_service.command5(
            project_id,
            output_root=output_root / "command5",
        )
        verifier = ProjectionVerifier(self.db, factory_root=factory_root)
        command6 = verifier.command6(project_id, command5_report=command5, output_dir=output_root / "portable")
        package = Path(command6["portable_character_zip"])
        audit = self.portable.audit(package)
        registration = None; gm_export = None
        if register:
            registration = self.portable.register_verified(project_id, package=package)
            gm_export = self.gm_export.export(project_id)
        package_sha256 = sha256_file(package)
        receipt = {
            "schema": "TianxiaFoundry.CharacterProductionReleaseReceipt.v1",
            "project_id": project_id,
            "authority_readiness": readiness,
            "factory_authoring": authoring,
            "command5": command5,
            "gm_model_sha256": command5.get("candidate_sha256"),
            "command6": command6,
            "portable_zip_sha256": package_sha256,
            "portable_audit": audit,
            "registration": registration,
            "gm_export": gm_export,
        }
        receipt["production_artifact_identity"] = sha256_json(self._stable({
            key: receipt[key]
            for key in (
                "project_id", "authority_readiness", "factory_authoring",
                "command5", "gm_model_sha256", "command6",
                "portable_zip_sha256", "portable_audit",
            )
        }))
        return receipt
