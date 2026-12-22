from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core import Database, FoundryError, sha256_file
from projector.service import ProjectionService


class ProjectionVerifier:
    def __init__(self, db: Database, *, factory_root: Path):
        self.db = db
        self.factory_root = factory_root.resolve()
        self.projections = ProjectionService(db, factory_root=self.factory_root)

    def _projection_id(self, project_id: str) -> str:
        status = self.projections.status(project_id)
        if not status.get("eligible_for_command5"):
            raise FoundryError("PROJECTION_NOT_COMMAND5_ELIGIBLE", "Only a sealed READY projection may enter Command 5.", details=status)
        return status["projection_id"]

    def command6(self, project_id: str, *, command5_report: dict[str, Any], output_dir: Path) -> dict[str, Any]:
        """Build and audit the portable Character package from a Command 5 candidate."""
        from character_sheet.service import CharacterSheetService
        from factory_authoring.command5_profile import CHARACTER_GM_PROFILE, CharacterGMCommand5Profile
        from portable_character.service import PortableCharacterPackageService
        from project_store.service import ProjectStore

        projection_id = self._projection_id(project_id)
        _profile, profile_contract_sha = CharacterGMCommand5Profile(self.db, factory_root=self.factory_root).select_profile(CHARACTER_GM_PROFILE)
        candidate_zip = command5_report.get("candidate_zip")
        candidate_sha = command5_report.get("candidate_sha256")
        candidate = Path(candidate_zip).resolve() if candidate_zip else None
        diagnostics: list[dict[str, Any]] = []
        if command5_report.get("status") != "GM_MODEL_CANDIDATE_READY":
            diagnostics.append({"code": "CHARACTER_GM_COMMAND5_REQUIRED", "status": command5_report.get("status")})
        if not candidate or not candidate.is_file():
            diagnostics.append({"code": "CHARACTER_GM_CANDIDATE_MISSING"})
        elif candidate_sha != sha256_file(candidate):
            diagnostics.append({"code": "CHARACTER_GM_CANDIDATE_HASH_MISMATCH", "expected": candidate_sha, "actual": sha256_file(candidate)})
        if diagnostics:
            raise FoundryError("COMMAND6_CHARACTER_GM_PREFLIGHT_FAILED", "The Character/GM Command 6 preflight failed.", details=diagnostics)
        output_zip = (output_dir if output_dir.suffix.lower() == ".zip" else output_dir / "portable_character.zip").resolve()
        output_zip.parent.mkdir(parents=True, exist_ok=True)
        project_export_path = output_zip.parent / f"{project_id}.tianxia-project.zip"
        raw_project_export = self.db.settings.exports_dir / (project_export_path.stem + ".raw.zip")
        ProjectStore(self.db).export_project(project_id, filename=raw_project_export.name)
        PortableCharacterPackageService.canonicalize_project_export(raw_project_export, project_export_path)
        raw_project_export.unlink(missing_ok=True)
        projection_status = self.projections.status(project_id)
        projection_artifacts = {
            row["artifact_name"]: self.projections.artifact(project_id, row["artifact_name"])
            for row in projection_status.get("artifacts", [])
        }
        owner_sheet_path = Path(CharacterSheetService(self.db).sheet(project_id)["sheet_artifact"]["path"])
        package = PortableCharacterPackageService.build(
            candidate_zip=candidate, project_export=project_export_path, output_zip=output_zip,
            projection_artifacts=projection_artifacts, owner_sheet_path=owner_sheet_path,
        )
        report = {
            "schema_version": "TianxiaFoundry.Command6CharacterGMVerification.v1",
            "project_id": project_id, "projection_id": projection_id,
            "build_profile": CHARACTER_GM_PROFILE, "build_profile_contract_sha256": profile_contract_sha,
            "candidate_zip": str(candidate), "candidate_sha256": candidate_sha,
            "candidate_unchanged": sha256_file(candidate) == candidate_sha,
            "portable_character_zip": str(output_zip), "portable_character_sha256": package.get("sha256"),
            "portable_package_audit": package,
            "factory_clean_import_status": "PENDING_SEPARATE_CLEAN_IMPORT_PROOF",
            "native_or_interactive_acceptance": "NOT_RUN",
            "combat": "NOT_ATTEMPTED", "command5_rerun": False,
            "legacy_full_execution_acceptance": "DIAGNOSTIC_NOT_CLAIMED",
        }
        return report
