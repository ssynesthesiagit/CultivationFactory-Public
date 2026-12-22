from __future__ import annotations

import json
import re
import shutil
import subprocess
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft202012Validator

from app.core import Database, FoundryError, canonical_json, resolve_stored_data_path, sha256_file, sha256_json, stored_data_path
from app.runtime import helper_python_executable
from non_aspect_authority.foundation_mechanics import has_acquired_foundation
from non_aspect_authority.method_mechanics import has_acquired_method
from character_sheet.service import CharacterSheetService
from factory_authoring.service import FactoryAuthoringWorkspaceService
from projector.service import ProjectionService
from project_store.service import ProjectStore

_FINAL_COMPILER_DIR = Path(__file__).resolve().parent / "final_compiler"
_GM_VIEW_MODEL_SCHEMA_PATH = _FINAL_COMPILER_DIR / "schemas" / "gm_character_view_model.schema.json"
_SEAL_CHARACTER_ZIP_PATH = _FINAL_COMPILER_DIR / "tools" / "seal_character_zip.py"
_BUILD_IDENTITY = {
    "schema_version": "HF05ZVK-R1F",
    "producer_release": "HF05ZVK-R1H",
    "compiler_version": "HF05ZVK-R1H.Compiler.Phase2I.v2-rulebook",
    "consumer": "HF05ZUI-R2K",
    "consumer_patch": "HF05ZUI-R2K.3",
}

BUILD_PROFILE_CONTRACT = "Tianxia_C2B3_Factory_Build_Profiles_R1.json"
GM_MODEL_PROFILE_SCHEMA = "Tianxia_C2B3_GM_Character_Model_Profile_R1.schema.json"
LEGACY_PROFILE = "LEGACY_FULL_EXECUTION"
CHARACTER_GM_PROFILE = "CHARACTER_GM_MODEL"
CHARACTER_GM_COMMAND4_PASS = "CHARACTER_GM_COMMAND_4_PROFILE_PASS"
_SERVER_COMPOSITE_GUIDANCE_SCHEMA = "TianxiaFoundry.ServerDerivedCompositeGuidance.v1"
GM_CANDIDATE_READY = "GM_MODEL_CANDIDATE_READY"

_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
_R1F_SEMANTIC_SCHEMA = "HF05ZVK-R1F.SemanticValidationReport.v1"
_R1F_SIGNATURE_SCHEMA = "HF05ZVK-R1F.SignatureLoadout.v1"

# The character view model has a fixed set of tabs.  Keep the
# machine-facing IDs here (rather than deriving them from display labels) so
# a source projection cannot silently collapse the separate Insights and
# Dao/I-Ching surfaces.
GM_SCREEN_TAB_CONTRACT = (
    ("overview-core-stats", "Overview / Core Stats"),
    ("leveling-ledger", "Leveling Ledger"),
    ("background-origin", "Background and Origin"),
    ("paths-subpaths", "Paths and Subpaths"),
    ("aspects-talents", "Aspects and Talents"),
    ("insights", "Insights"),
    ("actions", "Actions and Reactions"),
    ("forged-techniques", "Forged Techniques"),
    ("martial-manuals-recorded-arts", "Martial Manuals / Recorded Arts"),
    ("immortal-arts", "Immortal Arts"),
    ("foundation", "Foundation"),
    ("method", "Method"),
    ("companions-spirits", "Companions and Spirits"),
    ("equipment", "Equipment"),
    ("resources-states-suppression", "Resources, States, and Suppression"),
    ("dao-i-ching", "Dao / I-Ching"),
    ("diagnostics", "Diagnostics"),
)


def _advanced_surface(snapshot: dict[str, Any], surface: str) -> tuple[list[Any], dict[str, Any]]:
    """Read one source-backed advanced-art container without inventing rows."""

    aliases = {
        "recorded_arts": ("recorded_arts", "martial_manuals", "manuals"),
        "forged_techniques": ("forged_techniques", "forged"),
        "immortal_arts": ("immortal_arts", "immortal"),
    }[surface]
    containers: list[dict[str, Any]] = [snapshot]
    for key in ("advanced_systems", "advanced_arts", "source_containers", "source_records"):
        value = snapshot.get(key)
        if isinstance(value, dict):
            containers.append(value)
    none_state: dict[str, Any] | None = None
    for container in containers:
        for alias in aliases:
            if alias not in container:
                continue
            raw = container.get(alias)
            if isinstance(raw, list):
                if raw:
                    return deepcopy(raw), {}
                continue
            if not isinstance(raw, dict):
                continue
            for entry_key in ("entries", "records", "items", "arts", "manuals", "techniques"):
                entries = raw.get(entry_key)
                if isinstance(entries, list):
                    if entries:
                        return deepcopy(entries), {}
                    if isinstance(raw.get("state"), str):
                        none_state = deepcopy(raw)
                    break
            if isinstance(raw.get("state"), str):
                none_state = deepcopy(raw)
    explicit = snapshot.get("explicit_none_systems")
    if isinstance(explicit, dict):
        explicit_key = "manuals" if surface == "recorded_arts" else surface
        value = explicit.get(explicit_key)
        if isinstance(value, dict):
            none_state = deepcopy(value)
    if none_state is None:
        none_state = {
            "state": "not_projected" if surface == "immortal_arts" else "none",
            "source_backed": False if surface == "immortal_arts" else True,
        }
    return [], none_state


def _snapshot_current_cl(snapshot: dict[str, Any]) -> int:
    """Return the attained CL without treating a target/readiness CL as attained."""

    candidates: list[int] = []

    def add(value: Any) -> None:
        if type(value) is int and value >= 0:
            candidates.append(value)

    def explicitly_attained(row: dict[str, Any]) -> bool:
        """Accept only unambiguous completion markers on history rows."""
        if any(row.get(key) is True for key in ("attained", "is_attained", "completed", "is_completed")):
            return True
        return row.get("status") in {"attained", "completed", "complete"} or row.get("state") in {
            "attained",
            "completed",
            "complete",
        }

    for container in (
        snapshot,
        snapshot.get("identity"),
        snapshot.get("advancement_history"),
        snapshot.get("cultivation"),
    ):
        if not isinstance(container, dict):
            continue
        for key in ("current_cl", "cultivation_level", "attained_cl", "attained_cultivation_level"):
            add(container.get(key))
        for key in ("levels", "milestones", "attainment"):
            rows = container.get(key)
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                if not explicitly_attained(row):
                    continue
                for key in ("current_cl", "cultivation_level", "attained_cl", "effective_cl", "cl", "level"):
                    add(row.get(key))
    return max(candidates, default=0)


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical_json(value), encoding="utf-8", newline="\n")


def _write_build(out: Path, surfaces: Mapping[str, Any]) -> None:
    """One build's GM model files, with their manifest and checksums."""
    def dump(path: Path, value: Any) -> None:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def files() -> list[Path]:
        return [path for path in sorted(out.iterdir()) if path.is_file()]

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name, data in surfaces.items():
        dump(out / name, data)
    dump(out / "PACKAGE_MANIFEST.json", {**_BUILD_IDENTITY, "files": [
        {"path": path.name, "sha256": sha256_file(path), "bytes": path.stat().st_size} for path in files()]})
    (out / "SHA256SUMS.txt").write_text(
        "".join(f"{sha256_file(path)}  {path.name}\n" for path in files()), encoding="utf-8")


class CharacterGMCommand5Profile:
    @staticmethod
    def _canonicalize_candidate_zip(candidate: Path) -> None:
        """Remove host filesystem timestamps from the pinned sealer's ZIP."""
        canonical = candidate.with_suffix(".canonical.zip")
        with zipfile.ZipFile(candidate, "r") as source, zipfile.ZipFile(
            canonical, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
        ) as destination:
            for original in sorted(source.infolist(), key=lambda item: item.filename):
                info = zipfile.ZipInfo(original.filename, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = original.external_attr
                info.flag_bits = original.flag_bits & 0x800
                destination.writestr(info, source.read(original.filename))
        canonical.replace(candidate)

    """Character/GM branch of the existing Command 5 lifecycle.

    Legacy omission remains routed by ProjectionVerifier through the legacy
    Command 5 path. This class only assembles and audits the explicit
    CHARACTER_GM_MODEL profile; it never performs Command 6 or GM export.
    """

    def __init__(self, db: Database, *, factory_root: Path):
        self.db = db
        self.factory_root = factory_root.resolve()
        self.projects = ProjectStore(db)
        self.projections = ProjectionService(db, factory_root=self.factory_root)
        self.sheets = CharacterSheetService(db)
        self.workspaces = FactoryAuthoringWorkspaceService(db)

    @property
    def _contracts_dir(self) -> Path:
        return Path(__file__).resolve().parent / "contracts"

    def build_profiles(self) -> tuple[dict[str, Any], str]:
        return self.workspaces._verify_sealed_json(
            self._contracts_dir / BUILD_PROFILE_CONTRACT,
            expected_schema="TianxiaFoundry.FactoryBuildProfiles.v1",
            error_prefix="FACTORY_BUILD_PROFILE",
        )

    def select_profile(self, profile_id: str | None) -> tuple[dict[str, Any], str]:
        contract, contract_sha = self.build_profiles()
        selected = profile_id or contract.get("default_profile_id")
        profile = (contract.get("profiles") or {}).get(selected)
        if not isinstance(profile, dict):
            raise FoundryError(
                "FACTORY_BUILD_PROFILE_UNKNOWN",
                "The requested Factory build profile is not supported.",
                details={"requested": selected, "supported": sorted((contract.get("profiles") or {}).keys())},
            )
        return deepcopy(profile), contract_sha

    def _model_schema(self) -> tuple[dict[str, Any], str]:
        path = self._contracts_dir / GM_MODEL_PROFILE_SCHEMA
        sidecar = path.with_suffix(path.suffix + ".sha256")
        if not path.is_file() or not sidecar.is_file():
            raise FoundryError("GM_MODEL_PROFILE_SCHEMA_MISSING", "The Character/GM model profile schema is missing.")
        digest, declared = sidecar.read_text(encoding="utf-8").strip().split(None, 1)
        actual = sha256_file(path)
        if digest.lower() != actual or declared.strip().lstrip("*") != path.name:
            raise FoundryError("GM_MODEL_PROFILE_SCHEMA_STALE", "The Character/GM model profile schema checksum is stale.")
        return json.loads(path.read_text(encoding="utf-8")), actual

    def _workspace_identity(self, project_id: str) -> tuple[dict[str, Any], Path, dict[str, Any]]:
        status = self.workspaces.status(project_id)
        if status.get("workspace_status") != "FACTORY_COMMAND_1_TO_4_WORKSPACE_COMPLETE" or not status.get("available"):
            raise FoundryError("CHARACTER_GM_WORKSPACE_NOT_READY", "The deterministic C2B.2 Command 1-4 workspace is required.", details=status)
        root = Path(str(status.get("workspace_path") or ""))
        if root.is_symlink():
            raise FoundryError("CHARACTER_GM_WORKSPACE_SYMLINK", "The sealed Factory workspace root must not be a symbolic link.")
        manifest = json.loads((root / "Workspace_Manifest.json").read_text(encoding="utf-8"))
        if manifest.get("workspace_status") != "FACTORY_COMMAND_1_TO_4_WORKSPACE_COMPLETE":
            raise FoundryError("CHARACTER_GM_WORKSPACE_STATUS_INVALID", "The Factory workspace status is not complete.")
        return status, root, manifest

    @staticmethod
    def _all_cards(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
        cards = [row for rows in (snapshot.get("selected_record_sections") or {}).values() for row in (rows or []) if isinstance(row, dict)]
        cards.sort(key=lambda row: (int(row.get("acquisition_cl") or 0), str(row.get("section") or ""), str(row.get("record_id") or "")))
        return cards

    @staticmethod
    def _display_actions(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
        by_id = {str(row.get("record_id")): row for row in CharacterGMCommand5Profile._all_cards(snapshot)}
        rows = []
        for index in snapshot.get("owner_facing_action_feature_index") or []:
            card = by_id.get(str(index.get("record_id")))
            if not card:
                continue
            execution = (card.get("capabilities") or {}).get("combat_execution") or "UNSUPPORTED"
            rows.append({
                "record_id": card.get("record_id"),
                "display_name": card.get("display_name"),
                "category": card.get("timing_or_category") or index.get("timing_or_category") or "Feature",
                "acquisition_cl": card.get("acquisition_cl"),
                "acquisition_route": card.get("acquisition_route"),
                "one_line_description": card.get("one_line_description"),
                "full_description": card.get("full_description"),
                "source": deepcopy(card.get("source")),
                "source_packet_ids": deepcopy(card.get("source_packet_ids") or []),
                "capabilities": deepcopy(card.get("capabilities") or {}),
                "combat_execution_status": execution,
                "display_only_not_execution_authority": True,
                "stable_id": card.get("record_id"),
            })
        return rows

    @staticmethod
    def _action_surface(workspace_root: Path, display_actions: list[dict[str, Any]]) -> dict[str, Any]:
        action_surface_path = workspace_root / "Command_4/Complete_Action_Surface.json"
        if action_surface_path.is_file():
            action_surface = json.loads(action_surface_path.read_text(encoding="utf-8"))
            if not isinstance(action_surface, dict) or not isinstance(action_surface.get("actions"), list):
                raise FoundryError(
                    "CHARACTER_GM_ACTION_SURFACE_INVALID",
                    "The post-workspace Command 4 action surface is not a JSON object with an actions array.",
                )
            return action_surface
        # Historical C2B.2 workspaces predate the post-workspace producer.
        # Preserve their display-only surface without granting authority.
        return {
            "schema_version":"TianxiaFoundry.CharacterGMDisplayActionSurface.v1",
            "status":"LEGACY_DISPLAY_ONLY_FALLBACK",
            "actions":deepcopy(display_actions),
            "execution_authority":False,
            "global_combat_readiness":False,
            "unresolved":[],
        }

    @staticmethod
    def _display_actions_from_surface(action_surface: Mapping[str, Any]) -> list[dict[str, Any]]:
        """Project executable action records into the GM display action shape.

        An executable surface is the only source of executable action
        mechanics.  Keep its complete fields intact, while adding the small display-only envelope required by the Command 5
        model contract.  Procedures remain in their separate surface ledger.
        """

        actions = action_surface.get("actions")
        if not isinstance(actions, list):
            raise FoundryError(
                "CHARACTER_GM_ACTION_SURFACE_INVALID",
                "The reviewed action surface actions value must be a list.",
            )
        projected: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in actions:
            if not isinstance(raw, Mapping):
                raise FoundryError(
                    "CHARACTER_GM_ACTION_SURFACE_INVALID",
                    "A reviewed action surface row is not an object.",
                )
            record_id = raw.get("record_id")
            name = raw.get("name") or raw.get("display_name")
            if not isinstance(record_id, str) or not record_id.strip() or record_id in seen:
                raise FoundryError(
                    "CHARACTER_GM_ACTION_SURFACE_INVALID",
                    "Reviewed action surface rows require unique nonblank record IDs.",
                )
            if not isinstance(name, str) or not name.strip():
                raise FoundryError(
                    "CHARACTER_GM_ACTION_SURFACE_INVALID",
                    "Reviewed action surface rows require a nonblank name.",
                )
            seen.add(record_id)
            row = deepcopy(dict(raw))
            row.update(
                {
                    "display_name": name,
                    "category": row.get("bucket") or row.get("action_type") or "Action",
                    "one_line_description": row.get("effect") or name,
                    "full_description": row.get("effect") or row.get("full_description") or name,
                    "source": deepcopy(row.get("mechanics_source") or row.get("source_packet_ids") or []),
                    "capabilities": {
                        "combat_execution": "SUPPORTED",
                        "gm_display": "SUPPORTED",
                        "ai_policy": "BLOCKED_BY_DEPENDENCY",
                    },
                    "combat_execution_status": "SUPPORTED",
                    "display_only_not_execution_authority": True,
                    "stable_id": record_id,
                }
            )
            projected.append(row)
        return projected

    def validate_command4(
        self,
        project_id: str,
        *,
        profile_id: str = CHARACTER_GM_PROFILE,
    ) -> dict[str, Any]:
        profile, profile_contract_sha = self.select_profile(profile_id)
        if profile.get("profile_id") != CHARACTER_GM_PROFILE:
            raise FoundryError("CHARACTER_GM_PROFILE_REQUIRED", "Character/GM Command 4 validation requires the explicit CHARACTER_GM_MODEL profile.")
        project = self.projects.get_project(project_id)["project"]
        sheet_response = self.sheets.sheet(project_id)
        snapshot = sheet_response.get("owner_character_sheet") or {}
        workspace_status, workspace_root, manifest = self._workspace_identity(project_id)
        diagnostics: list[dict[str, Any]] = []
        readiness = sheet_response.get("readiness") or {}
        if readiness.get("advancement") != "ADVANCEMENT_READY": diagnostics.append({"code":"CHARACTER_GM_ADVANCEMENT_NOT_READY"})
        if readiness.get("character_sheet") != "CHARACTER_SHEET_READY": diagnostics.append({"code":"CHARACTER_GM_SHEET_NOT_READY"})
        gm_export = sheet_response.get("gm_export")
        if not isinstance(gm_export, Mapping) or gm_export.get("available") is not False:
            diagnostics.append({"code":"CHARACTER_GM_EXPORT_MUST_REMAIN_BLOCKED"})
        if manifest.get("project_id") != project_id or manifest.get("project_revision") != project.get("revision"):
            diagnostics.append({"code":"CHARACTER_GM_WORKSPACE_PROJECT_IDENTITY_MISMATCH"})
        if manifest.get("character_sheet_sha256") != sheet_response.get("sheet_artifact", {}).get("sha256"):
            diagnostics.append({"code":"CHARACTER_GM_WORKSPACE_SHEET_STALE"})
        required = [
            "Command_4/Training_Sources.json",
            "Command_4/Dao_I_Ching_GM_Authoring.json", "Command_4/Descriptive_AI_Behavior.json",
            "Validation/C2B2_Workspace.validation.json",
        ]
        for rel in required:
            if not (workspace_root / rel).is_file(): diagnostics.append({"code":"CHARACTER_GM_AUTHORING_ARTIFACT_MISSING","path":rel})
        training = json.loads((workspace_root / "Command_4/Training_Sources.json").read_text(encoding="utf-8")) if (workspace_root / "Command_4/Training_Sources.json").is_file() else {}
        dao = json.loads((workspace_root / "Command_4/Dao_I_Ching_GM_Authoring.json").read_text(encoding="utf-8")) if (workspace_root / "Command_4/Dao_I_Ching_GM_Authoring.json").is_file() else {}
        ai = json.loads((workspace_root / "Command_4/Descriptive_AI_Behavior.json").read_text(encoding="utf-8")) if (workspace_root / "Command_4/Descriptive_AI_Behavior.json").is_file() else {}
        selected_ids = {str(row.get("record_id")) for row in self._all_cards(snapshot)}
        required_training_ids = set(manifest.get("required_training_source_coverage") or [])
        if not required_training_ids:
            workspace_profile, _workspace_profile_sha = self.workspaces._workspace_profile()
            required_training_ids = set(workspace_profile.get("required_training_source_coverage") or [])
        covered = [str(record) for row in training.get("training_sources") or [] for record in row.get("record_ids") or []]
        if set(covered) != required_training_ids or len(covered) != len(set(covered)):
            diagnostics.append({"code":"CHARACTER_GM_TRAINING_COVERAGE_INVALID","missing":sorted(required_training_ids-set(covered)),"extra":sorted(set(covered)-required_training_ids)})
        gm_profile = manifest.get("gm_authoring_profile") or {}
        gm_classification = gm_profile.get("classification")
        gm_authorship = manifest.get("gm_authorship") or gm_profile.get("authorship")
        gm_binding = None
        if gm_classification == "ACTUAL_GM_AUTHORING" or manifest.get("gm_artifact_binding") is not None:
            try:
                verified_gm = self.workspaces._load_gm_authoring(
                    project_id,
                    project_revision=int(project.get("revision")),
                    snapshot=snapshot,
                )
                gm_binding = verified_gm.get("binding") if isinstance(verified_gm, Mapping) else None
                if gm_classification == "ACTUAL_GM_AUTHORING" and not isinstance(gm_binding, Mapping):
                    diagnostics.append({"code": "CHARACTER_GM_ACTUAL_ARTIFACT_UNVERIFIED"})
            except FoundryError as exc:
                diagnostics.append({"code": "CHARACTER_GM_ACTUAL_ARTIFACT_UNVERIFIED", "cause": exc.code})
        actual_gm_ready = (
            gm_classification == "ACTUAL_GM_AUTHORING"
            and isinstance(gm_binding, Mapping)
            and gm_binding.get("verified") is True
            and gm_binding.get("owner_ratified") is True
            and gm_binding.get("source_record_ids") == sorted(selected_ids)
            and isinstance(manifest.get("gm_artifact_binding"), Mapping)
            and all(manifest["gm_artifact_binding"].get(field) == gm_binding.get(field) for field in (
                "receipt_id", "receipt_sha256", "artifact_sha256", "profile_sha256",
                "source_snapshot_sha256", "selected_record_content_sha256", "owner_decision_id",
            ))
        )
        provisional_gm = gm_classification == "PROVISIONAL_GM_GUIDANCE" or (
            isinstance(gm_authorship, Mapping) and gm_authorship.get("status") == "PROVISIONAL"
        )
        if provisional_gm:
            # Owner ruling 2026-09-13: project-derived (provisional) GM
            # guidance does not gate the character.  A build that passes the
            # inner gates proceeds; model-authored guidance and owner
            # ratification remain an optional later step (Characters →
            # Factory and GM readiness) and still gate the GM export.
            gm_guidance_status = "PROVISIONAL"
        elif gm_classification == "ACTUAL_GM_AUTHORING" and not actual_gm_ready:
            diagnostics.append({"code":"CHARACTER_GM_ACTUAL_AUTHORING_NOT_RATIFIED"})
        elif gm_classification == "OWNER_RATIFIED_GM_AUTHORING" and gm_authorship is not None and not actual_gm_ready:
            diagnostics.append({"code":"CHARACTER_GM_AUTHORED_BINDING_NOT_RATIFIED"})
        elif gm_classification not in {"OWNER_RATIFIED_GM_AUTHORING", "ACTUAL_GM_AUTHORING"}:
            diagnostics.append({"code":"CHARACTER_GM_AUTHORING_CLASSIFICATION_INVALID"})
        if not provisional_gm:
            gm_guidance_status = "ACTUAL" if actual_gm_ready else "OWNER_RATIFIED" if gm_classification == "OWNER_RATIFIED_GM_AUTHORING" else "UNRATIFIED"
        allowed_dao_classifications = {"OWNER_RATIFIED_GM_AUTHORING"}
        if actual_gm_ready:
            allowed_dao_classifications.add("ACTUAL_GM_AUTHORING")
        if provisional_gm:
            allowed_dao_classifications.add("PROVISIONAL_GM_GUIDANCE")
        if dao.get("classification") not in allowed_dao_classifications or (dao.get("dao") or {}).get("mechanical_effects") != [] or (dao.get("i_ching") or {}).get("mechanical_effects") != []:
            diagnostics.append({"code":"CHARACTER_GM_DAO_ICHING_CLASSIFICATION_INVALID"})
        if ai.get("not_executable_controller_policy") is not True or ai.get("controller_policy_registered") is True:
            diagnostics.append({"code":"CHARACTER_GM_AI_POLICY_EXECUTABLE_CLAIM"})
        if any((row.get("capabilities") or {}).get("combat_execution") not in {"SUPPORTED","NOT_APPLICABLE"} and not row.get("display_only_not_execution_authority") for row in self._all_cards(snapshot)):
            diagnostics.append({"code":"CHARACTER_GM_DISPLAY_PROMOTED_TO_EXECUTION"})
        result = {
            "schema_version":"TianxiaFoundry.CharacterGMCommand4ProfileValidation.v1",
            "project_id":project_id,"project_revision":project.get("revision"),"build_profile":profile,
            "build_profile_contract_sha256":profile_contract_sha,
            "character_gm_command4_status":CHARACTER_GM_COMMAND4_PASS if not diagnostics else "CHARACTER_GM_COMMAND_4_PROFILE_FAIL",
            "legacy_full_command4_status":"BLOCKED_NOT_RUN_COMBAT_EXECUTION_INCOMPLETE",
            "workspace_id":workspace_status.get("workspace_id"),"workspace_sha256":workspace_status.get("workspace_sha256"),
            "character_sheet_sha256":sheet_response.get("sheet_artifact",{}).get("sha256"),
            "selected_record_count":len(selected_ids),"training_coverage_count":len(set(covered)),
            "gm_guidance_status":gm_guidance_status,
            "command5_invoked":False,"command6_invoked":False,"gm_export_available":False,
            "diagnostics":diagnostics,"valid":not diagnostics,
        }
        if diagnostics:
            raise FoundryError("CHARACTER_GM_COMMAND4_BLOCKED", "The Character/GM Command 4 profile failed validation.", details=result)
        return result

    @staticmethod
    def _typed_none(snapshot: dict[str, Any], name: str) -> dict[str, Any]:
        if name == "equipment" and isinstance(snapshot.get("equipment"), list) and snapshot["equipment"]:
            return deepcopy(snapshot["equipment"])
        selected_method = snapshot.get("method") or {}
        if name == "method" and has_acquired_method(selected_method):
            return deepcopy(selected_method)
        selected_foundation = snapshot.get("foundation") or {}
        if name == "foundation" and has_acquired_foundation(selected_foundation):
            return deepcopy(selected_foundation)
        return deepcopy((snapshot.get("explicit_none_systems") or {}).get(name) or {"state":"none","source_backed":True})

    @staticmethod
    def _master_surface(master: Mapping[str, Any] | None, name: str, fallback: Any) -> Any:
        """Use a non-empty Command 2 surface when it is explicitly present.

        The owner sheet remains the fallback for legacy/incomplete projections,
        but a Command 2 record (including a typed-none record) is the
        authoritative mechanical value for Command 5.  Empty or absent master
        fields do not create a new claim and therefore retain the fallback.
        """

        if isinstance(master, Mapping) and name in master:
            value = master.get(name)
            if isinstance(value, Mapping) and value:
                return deepcopy(dict(value))
            if isinstance(value, list):
                return deepcopy(value)
        return deepcopy(fallback)

    @staticmethod
    def _merge_snapshot_display_fields(
        master_value: Any,
        snapshot_value: Any,
        *,
        name: str,
    ) -> Any:
        """Carry validated owner-sheet display details onto master mechanics.

        The Character Master Ledger remains authoritative for the selected
        Method/Foundation state and mechanics.  Its rows intentionally contain
        acquisition identity but may omit the long display description and
        exact source aliases that were already authenticated while building the
        owner sheet.  Merge those display-only fields only after checking the
        shared record identity and source locator.
        """

        if not isinstance(master_value, Mapping) or not master_value:
            return deepcopy(master_value)
        result = deepcopy(dict(master_value))
        if name == "foundation":
            snapshot_acquired = has_acquired_foundation(snapshot_value)
            master_acquired = has_acquired_foundation(result)
        elif name == "method":
            snapshot_acquired = has_acquired_method(snapshot_value)
            master_acquired = has_acquired_method(result)
        else:
            snapshot_acquired = (
                isinstance(snapshot_value, Mapping)
                and snapshot_value.get("state") == "acquired"
                and bool(snapshot_value.get("record_id"))
            )
            master_acquired = (
                result.get("state") == "acquired"
                and bool(result.get("record_id"))
            )
        if not snapshot_acquired:
            return result
        if not master_acquired:
            return result

        display_payload_fields = (
            "full_description",
            "full_description_source",
            "source",
            "source_path",
            "source_anchor",
            "source_hash",
        )
        has_display_enrichment = any(
            field in snapshot_value
            and snapshot_value.get(field) not in (None, "", {}, [])
            for field in display_payload_fields
        )
        if not has_display_enrichment:
            # Older acquired snapshots contain only the selected record's
            # identity and state.  They do not authenticate a new display
            # claim, so preserve the canonical master row unchanged.
            return result
        if (
            not isinstance(result.get("record_id"), str)
            or not isinstance(snapshot_value.get("record_id"), str)
            or result.get("record_id") != snapshot_value.get("record_id")
        ):
            raise FoundryError(
                "CHARACTER_GM_SELECTED_RECORD_DISPLAY_INVALID",
                f"The master {name} record identity differs from the authenticated owner-sheet selection.",
                details={"surface": name, "master_record_id": result.get("record_id"), "snapshot_record_id": snapshot_value.get("record_id")},
            )

        master_record_hash = result.get("record_hash")
        snapshot_record_hash = snapshot_value.get("record_hash")
        if (
            not isinstance(master_record_hash, str)
            or not master_record_hash.strip()
            or not isinstance(snapshot_record_hash, str)
            or not snapshot_record_hash.strip()
            or master_record_hash != snapshot_record_hash
        ):
            raise FoundryError(
                "CHARACTER_GM_SELECTED_RECORD_DISPLAY_INVALID",
                f"The master {name} record hash is not exactly bound to the authenticated owner-sheet selection.",
                details={
                    "surface": name,
                    "master_record_id": result.get("record_id"),
                    "master_record_hash": master_record_hash,
                    "snapshot_record_hash": snapshot_record_hash,
                },
            )

        identity_fields = ("record_id", "display_name")
        for field in identity_fields:
            master_identity = result.get(field)
            snapshot_identity = snapshot_value.get(field)
            if master_identity is not None and snapshot_identity is not None and master_identity != snapshot_identity:
                raise FoundryError(
                    "CHARACTER_GM_SELECTED_RECORD_DISPLAY_INVALID",
                    f"The master {name} identity differs from the authenticated owner-sheet selection.",
                    details={"surface": name, "field": field, "master": master_identity, "snapshot": snapshot_identity},
                )

        def source_identity(row: Mapping[str, Any]) -> dict[str, str]:
            source = row.get("source")
            if isinstance(source, Mapping):
                # The Foundation mechanics registry seals its locator as
                # ``authority``/``authority_sha256`` and the projector carries
                # that object onto the master row.  The owner-sheet card maps
                # the same locator to ``path``/``sha256`` with the canonical
                # ``foundation:<id>`` anchor (non_aspect_authority.service), so
                # read both shapes and compare one identity.
                path = source.get("path")
                if path is None:
                    path = source.get("authority")
                sha256 = source.get("sha256")
                if sha256 is None:
                    sha256 = source.get("source_hash")
                if sha256 is None:
                    sha256 = source.get("file_sha256")
                if sha256 is None:
                    sha256 = source.get("authority_sha256")
                anchor = source.get("anchor")
                record_id = row.get("record_id")
                if (
                    anchor is None
                    and name == "foundation"
                    and source.get("authority") is not None
                    and isinstance(record_id, str)
                    and record_id.strip()
                ):
                    anchor = f"foundation:{record_id}"
                identity = {
                    "path": str(path) if path is not None else "",
                    "anchor": str(anchor) if anchor is not None else "",
                    "sha256": str(sha256) if sha256 is not None else "",
                }
            else:
                identity = {
                    "path": str(row.get("source_path")) if row.get("source_path") is not None else "",
                    "anchor": str(row.get("source_anchor")) if row.get("source_anchor") is not None else "",
                    "sha256": str(row.get("source_hash")) if row.get("source_hash") is not None else "",
                }
            aliases = {"source_path": "path", "source_anchor": "anchor", "source_hash": "sha256"}
            for alias, key in aliases.items():
                if alias in row and row.get(alias) is not None and str(row.get(alias)) != identity[key]:
                    raise FoundryError(
                        "CHARACTER_GM_SELECTED_RECORD_DISPLAY_INVALID",
                        f"The selected {name} source aliases disagree with its source identity.",
                        details={"surface": name, "field": alias, "record_id": row.get("record_id")},
                    )
            return identity

        snapshot_source = source_identity(snapshot_value)
        if any(not snapshot_source[key].strip() for key in ("path", "anchor", "sha256")):
            raise FoundryError(
                "CHARACTER_GM_SELECTED_RECORD_DISPLAY_INVALID",
                f"The selected owner-sheet {name} lacks complete source identity.",
                details={"surface": name, "record_id": snapshot_value.get("record_id")},
            )
        master_source = source_identity(result)
        master_source_present = isinstance(result.get("source"), Mapping) or any(
            field in result for field in ("source_path", "source_anchor", "source_hash")
        )
        if master_source_present and any(not master_source[key].strip() for key in ("path", "anchor", "sha256")):
            raise FoundryError(
                "CHARACTER_GM_SELECTED_RECORD_DISPLAY_INVALID",
                f"The master {name} source identity is incomplete.",
                details={"surface": name, "record_id": result.get("record_id")},
            )
        if any(master_source[key] and master_source[key] != snapshot_source[key] for key in master_source):
            raise FoundryError(
                "CHARACTER_GM_SELECTED_RECORD_DISPLAY_INVALID",
                f"The master {name} source identity differs from the authenticated owner-sheet selection.",
                details={"surface": name, "record_id": result.get("record_id")},
            )

        snapshot_display_only = snapshot_value.get("display_only_not_execution_authority", None)
        if "display_only_not_execution_authority" in snapshot_value:
            if not isinstance(snapshot_display_only, bool):
                raise FoundryError(
                    "CHARACTER_GM_SELECTED_RECORD_DISPLAY_INVALID",
                    f"The selected {name} display authority flag is not boolean.",
                    details={"surface": name, "record_id": result.get("record_id")},
                )
            if "display_only_not_execution_authority" in result:
                master_display_only = result.get("display_only_not_execution_authority")
                if not isinstance(master_display_only, bool) or master_display_only != snapshot_display_only:
                    raise FoundryError(
                        "CHARACTER_GM_SELECTED_RECORD_DISPLAY_INVALID",
                        f"The master {name} display authority boundary conflicts with the authenticated owner-sheet selection.",
                        details={
                            "surface": name,
                            "record_id": result.get("record_id"),
                            "master_display_only_not_execution_authority": master_display_only,
                            "snapshot_display_only_not_execution_authority": snapshot_display_only,
                        },
                    )
            elif snapshot_display_only:
                # A true display-only marker is safe to add when the legacy
                # master omitted the optional marker.  Never copy false into
                # an unmarked master, since that could imply execution
                # authority that the canonical row did not establish.
                result["display_only_not_execution_authority"] = True

        display_fields = (
            "full_description",
            "full_description_source",
            "source",
            "source_path",
            "source_anchor",
            "source_hash",
        )
        for field in display_fields:
            if field in snapshot_value:
                result[field] = deepcopy(snapshot_value[field])
        return result

    @staticmethod
    def _display_resource_container(snapshot: Mapping[str, Any]) -> dict[str, Any]:
        """Return a consumer-safe derived equipment/resources/states shape."""

        equipment = CharacterGMCommand5Profile._typed_none(dict(snapshot), "equipment")
        resources_raw = (snapshot.get("ability_scores_and_statistics") or {}).get("primary_resource")
        resources: list[Any] = []
        if isinstance(resources_raw, list):
            resources = deepcopy(resources_raw)
        elif isinstance(resources_raw, Mapping):
            resources = [deepcopy(resources_raw)]
        elif resources_raw not in (None, ""):
            resources = [resources_raw]
        states_raw = snapshot.get("states")
        states: list[Any] = deepcopy(states_raw) if isinstance(states_raw, list) else []
        result: dict[str, Any] = {
            "equipment": deepcopy(equipment if isinstance(equipment, list) else []),
            "resources": resources,
            "states": states,
            "states_status": "PENDING_COMBAT_EXECUTION",
        }
        if isinstance(equipment, Mapping) and equipment.get("state") in {"none", "not_applicable", "not_selected"}:
            result["equipment_none_state"] = deepcopy(dict(equipment))
        if isinstance(resources_raw, Mapping):
            result["resource_source_map"] = deepcopy(dict(resources_raw))
        return result

    def _models(self, *, project: dict[str, Any], sheet_response: dict[str, Any], workspace_root: Path, workspace_status: dict[str, Any], profile: dict[str, Any], profile_contract_sha: str, command4: dict[str, Any], master: Mapping[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        snapshot = deepcopy(sheet_response["owner_character_sheet"])
        actions = self._display_actions(snapshot)
        training = json.loads((workspace_root / "Command_4/Training_Sources.json").read_text(encoding="utf-8"))
        dao = json.loads((workspace_root / "Command_4/Dao_I_Ching_GM_Authoring.json").read_text(encoding="utf-8"))
        ai = json.loads((workspace_root / "Command_4/Descriptive_AI_Behavior.json").read_text(encoding="utf-8"))
        recorded_arts, recorded_none_state = _advanced_surface(snapshot, "recorded_arts")
        forged_techniques, forged_none_state = _advanced_surface(snapshot, "forged_techniques")
        immortal_arts, immortal_none_state = _advanced_surface(snapshot, "immortal_arts")
        current_cl = _snapshot_current_cl(snapshot)
        if current_cl < 15:
            # Immortal Arts are not an available surface before their sealed
            # minimum CL.  Keep the source rows out of every consumer-facing
            # array and publish the typed lock state instead.
            immortal_arts = []
            immortal_none_state = {
                "state": "locked_by_minimum_cl",
                "source_backed": True,
                "minimum_cl": 15,
                "current_cl": current_cl,
            }
        elif not immortal_arts:
            # At/above the unlock point, an absent source entry is an
            # explicit none/not-acquired result, never an implicit omission.
            if not isinstance(immortal_none_state, dict) or immortal_none_state.get("state") in {
                None,
                "not_projected",
                "missing",
                "locked_by_minimum_cl",
            }:
                immortal_none_state = {
                    "state": "none",
                    "source_backed": True,
                    "minimum_cl": 15,
                    "current_cl": current_cl,
                }
        paths_subpaths = deepcopy(snapshot.get("path_and_subpath") or {})
        insights = {
            "cultivation_insight_record_ids": deepcopy((snapshot.get("aspects_and_talents") or {}).get("cultivation_insight_record_ids") or []),
            "cultivation_insight_occurrences": deepcopy((snapshot.get("aspects_and_talents") or {}).get("cultivation_insight_occurrences") or []),
        }
        auth = snapshot.get("authority_and_artifact_identity") or {}
        metadata = {
            "build_profile":CHARACTER_GM_PROFILE,"build_profile_version":profile.get("profile_version"),"build_profile_contract_sha256":profile_contract_sha,
            "candidate_status":GM_CANDIDATE_READY,"project_id":project["project_id"],"project_revision":project["revision"],
            "event_count":auth.get("event_count"),"event_head_hash":auth.get("event_head_hash"),"content_lock_hash":auth.get("content_lock_hash"),
            "typed_choice_snapshot_sha256":auth.get("typed_choice_snapshot_sha256"),
             "projection_id":auth.get("projection_id"),"character_sheet_sha256":sheet_response["sheet_artifact"]["sha256"],
             "workspace_id":workspace_status.get("workspace_id"),"workspace_sha256":workspace_status.get("workspace_sha256"),
             "consumer_verification":"NOT_ATTEMPTED","gm_export_available":False,"command6_status":"NOT_RUN",
             "combat":"NOT_ATTEMPTED","combat_execution":"NOT_ATTEMPTED",
             "combat_runtime":"NOT_CLAIMED","combat_sheet":"NOT_CLAIMED",
             "combat_ready_semantics":"NOT_CLAIMED","encounter":"NOT_ATTEMPTED",
             "controller_selection":"NOT_ATTEMPTED","encounter_setup_required":True,
             "current_resource_requirements":{"current_qi_required":False,"current_martial_focus_required":False},
             "current_qi_required":False,"current_martial_focus_required":False,
             "opponent_team_completion_required":True,"battlefield_choice":"NOT_ATTEMPTED",
             "battlefield_owner_choice_committed":False,"token_placement":"NOT_ATTEMPTED",
             "token_placement_committed":False,"initiative":"NOT_ATTEMPTED",
             "initiative_attempted":False,"cpk1_schemas_registered":False,
        }
        authoritative_foundation = self._merge_snapshot_display_fields(
            self._master_surface(master, "foundation", self._typed_none(snapshot, "foundation")),
            snapshot.get("foundation"),
            name="foundation",
        )
        authoritative_method = self._merge_snapshot_display_fields(
            self._master_surface(master, "method", self._typed_none(snapshot, "method")),
            snapshot.get("method"),
            name="method",
        )
        gm_model = {
            "schema_version":"Tianxia_GM_Character_Model_v1","metadata":metadata,
            "identity":deepcopy(snapshot.get("identity")),"stats":deepcopy(snapshot.get("ability_scores_and_statistics")),
            "leveling_ledger":deepcopy((snapshot.get("advancement_history") or {}).get("levels") or []),
            "background_origin":deepcopy(snapshot.get("background_and_origin")),
            # Keep the historical combined projection for older consumers, but
            # publish independent path and insight surfaces below and in tabs.
            "paths_subpaths_insights": {**deepcopy(paths_subpaths), **deepcopy(insights)},
            "paths_subpaths": deepcopy(paths_subpaths),
            "insights": deepcopy(insights),
            "aspects_talents":deepcopy(snapshot.get("aspects_and_talents")),
            "actions":actions,
            "recorded_arts":deepcopy(recorded_arts),
            "recorded_arts_none_state":deepcopy(recorded_none_state or {"state":"not_applicable","source_backed":True}),
            "foundation":authoritative_foundation,"method":authoritative_method,
            "dao_i_ching":{"dao":deepcopy(dao.get("dao")),"i_ching":deepcopy(dao.get("i_ching"))},
            # Preserve the source-shaped C2B.3 container in the Command 5 v1
            # model.  R2K consumer normalization is derived later in
            # ``_surfaces`` (and in the portable package's v2/view roots); the
            # source model must retain typed-none/resource/state authority.
            "equipment_resources_states":{"equipment":self._typed_none(snapshot,"equipment"),"resources":{"qi_maximum":(snapshot.get("ability_scores_and_statistics") or {}).get("primary_resource")},"states":{"status":"PENDING_COMBAT_EXECUTION","typed_definitions":[]}},
            "spirit_companions":{"state":"none","source_backed":True,"entries":[]},
            "forged_techniques":deepcopy(forged_techniques),
            "forged_techniques_none_state":deepcopy(forged_none_state or {"state":"not_applicable","source_backed":True}),
            "immortal_arts":deepcopy(immortal_arts),
            "immortal_arts_none_state":deepcopy(immortal_none_state or {"state":"not_applicable","source_backed":True}),
            "training_sources":deepcopy(training.get("training_sources") or []),"ai_behavior":deepcopy(ai),
            "diagnostics":{"valid":True,"gm_screen_consumer_verification":"NOT_ATTEMPTED","combat_execution_pending":True,"display_only_record_count":sum(1 for row in actions if row["display_only_not_execution_authority"]),"no_false_combat_claim":True},
             "capability_readiness":{"advancement":"ADVANCEMENT_READY","character_sheet":"CHARACTER_SHEET_READY","gm_tactical_authoring":"COMPLETE","character_gm_command4":CHARACTER_GM_COMMAND4_PASS,"gm_model_candidate":GM_CANDIDATE_READY,"gm_screen_consumer":"NOT_ATTEMPTED","combat":"NOT_ATTEMPTED","combat_execution":"NOT_ATTEMPTED","combat_runtime":"NOT_CLAIMED","combat_sheet":"NOT_CLAIMED","combat_ready_semantics":"NOT_CLAIMED","encounter":"NOT_ATTEMPTED","controller_selection":"NOT_ATTEMPTED","encounter_setup_required":True,"current_resource_requirements":{"current_qi_required":False,"current_martial_focus_required":False},"current_qi_required":False,"current_martial_focus_required":False,"opponent_team_completion_required":True,"battlefield_choice":"NOT_ATTEMPTED","battlefield_owner_choice_committed":False,"token_placement":"NOT_ATTEMPTED","token_placement_committed":False,"initiative":"NOT_ATTEMPTED","initiative_attempted":False},
            "provenance":{"character_sheet":deepcopy(snapshot.get("section_provenance")),"command4_profile_validation_sha256":sha256_json(command4),"workspace_manifest_sha256":workspace_status.get("manifest_sha256"),"selected_record_identity_index":deepcopy(snapshot.get("selected_record_identity_index"))},
        }
        # The repo GM view model schema requires "composites"; composite
        # playbooks were removed 2026-10-13, so it is always an empty list.
        view = {
            "schema_version":"Tianxia_GM_Character_View_Model_v2","identity":deepcopy(gm_model["identity"]),"core_stats":deepcopy(gm_model["stats"]),
            "leveling_ledger":deepcopy(gm_model["leveling_ledger"]),"background_origin":deepcopy(gm_model["background_origin"]),"aspects_talents":deepcopy(gm_model["aspects_talents"]),
            "paths_subpaths":deepcopy(gm_model["paths_subpaths"]),"insights":deepcopy(gm_model["insights"]),
            "actions":deepcopy(actions),"composites":[],"forged_techniques":deepcopy(gm_model["forged_techniques"]),"forged_techniques_none_state":deepcopy(gm_model["forged_techniques_none_state"]),"preserved_forged_expressions":[],"emergency_technique_seeds":[],"martial_manuals":deepcopy(gm_model["recorded_arts"]),"recorded_arts_none_state":deepcopy(gm_model["recorded_arts_none_state"]),"immortal_arts":deepcopy(gm_model["immortal_arts"]),"immortal_arts_none_state":deepcopy(gm_model["immortal_arts_none_state"]),"spirit_companions":deepcopy(gm_model["spirit_companions"]),
            "foundation":deepcopy(gm_model["foundation"]),"method":deepcopy(gm_model["method"]),"dao_i_ching":deepcopy(gm_model["dao_i_ching"]),"equipment_resources_states":deepcopy(gm_model["equipment_resources_states"]),
            "diagnostics":[{"code":"GM_SCREEN_CONSUMER_VERIFICATION_PENDING","severity":"notice"},{"code":"COMBAT_EXECUTION_PENDING","severity":"notice","display_only_records":sum(1 for row in actions if row["display_only_not_execution_authority"])}],
            "validation":{"status":GM_CANDIDATE_READY,"build_profile":CHARACTER_GM_PROFILE,"schema_valid":True,"consumer_verification":"NOT_ATTEMPTED","gm_export_available":False},
            "metadata":deepcopy(metadata),"paths_subpaths_insights":deepcopy(gm_model["paths_subpaths_insights"]),"training_sources":deepcopy(gm_model["training_sources"]),"ai_behavior":deepcopy(ai),"capability_readiness":deepcopy(gm_model["capability_readiness"]),"provenance":deepcopy(gm_model["provenance"]),
        }
        display_rows = []
        tab_values = {
            "overview-core-stats": {"identity":gm_model["identity"],"stats":gm_model["stats"]},
            "leveling-ledger": gm_model["leveling_ledger"],
            "background-origin": gm_model["background_origin"],
            "paths-subpaths": gm_model["paths_subpaths"],
            "aspects-talents": gm_model["aspects_talents"],
            "insights": gm_model["insights"],
            "actions": gm_model["actions"],
            "forged-techniques": gm_model["forged_techniques"],
            "martial-manuals-recorded-arts": gm_model["recorded_arts"],
            "immortal-arts": gm_model["immortal_arts"],
            "foundation": gm_model["foundation"],
            "method": gm_model["method"],
            "companions-spirits": gm_model["spirit_companions"],
            "equipment": gm_model["equipment_resources_states"].get("equipment"),
            "resources-states-suppression": gm_model["equipment_resources_states"],
            "dao-i-ching": gm_model["dao_i_ching"],
            "diagnostics": gm_model["diagnostics"],
        }
        for tab_id, label in GM_SCREEN_TAB_CONTRACT:
            display_rows.append({"tab_id":tab_id,"tab":tab_id,"label":label,"value":deepcopy(tab_values[tab_id]),"structured":True,"source_model":"Tianxia_GM_Character_Model_v1"})
        tabs = {"schema_version":"TianxiaFoundry.CharacterGMTabCoverage.v1","status":"COMPLETE_CHARACTER_GM_PROFILE","rows":display_rows,"required_tabs":[tab_id for tab_id, _label in GM_SCREEN_TAB_CONTRACT]}
        return gm_model, view, tabs

    @staticmethod
    def _pinned_view_validation_payload(view: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
        """Adapt the retired empty playbook slot for the GM view schema.

        Current exports deliberately omit composite playbooks. The repo
        schema still requires their array, so validate a copy with an
        empty slot. Never create playbooks, mutate the export, or relax any
        other required field. An explicitly supplied value is still validated.
        """
        if "composites" not in view and "composites" in schema.get("required", []) and schema.get("properties", {}).get("composites", {}).get("type") == "array":
            return {**view, "composites": []}
        return view


    def _validate_models(self, gm_model: dict[str, Any], view: dict[str, Any], tabs: dict[str, Any]) -> dict[str, Any]:
        model_schema, model_schema_sha = self._model_schema()
        model_errors = sorted(error.message for error in Draft202012Validator(model_schema).iter_errors(gm_model))
        schema_path = _GM_VIEW_MODEL_SCHEMA_PATH
        view_schema = json.loads(schema_path.read_text(encoding="utf-8"))
        view_errors = sorted(error.message for error in Draft202012Validator(view_schema).iter_errors(self._pinned_view_validation_payload(view, view_schema)))
        diagnostics: list[dict[str, Any]] = []
        for message in model_errors: diagnostics.append({"code":"GM_MODEL_PROFILE_SCHEMA_ERROR","message":message})
        for message in view_errors: diagnostics.append({"code":"GM_VIEW_MODEL_SCHEMA_ERROR","message":message})
        serialized = canonical_json({"gm_model":gm_model,"view":view,"tabs":tabs})
        for token in ("[object Object]","TBD","TODO","placeholder"):
            if token.casefold() in serialized.casefold(): diagnostics.append({"code":"GM_CANDIDATE_FORBIDDEN_PLACEHOLDER","token":token})
        action_ids = [row.get("record_id") for row in gm_model.get("actions") or []]
        if len(action_ids) != len(set(action_ids)): diagnostics.append({"code":"GM_CANDIDATE_ACTION_ARRAY_DUPLICATE"})
        if any(row.get("display_only_not_execution_authority") is not True and row.get("combat_execution_status") not in {"SUPPORTED","NOT_APPLICABLE"} for row in gm_model.get("actions") or []):
            diagnostics.append({"code":"GM_CANDIDATE_FALSE_EXECUTION_CLAIM"})
        expected_tabs = [tab_id for tab_id, _label in GM_SCREEN_TAB_CONTRACT]
        actual_tabs = [row.get("tab_id") for row in tabs.get("rows") or [] if isinstance(row, dict)]
        if actual_tabs != expected_tabs or tabs.get("required_tabs") != expected_tabs:
            diagnostics.append({"code":"GM_CANDIDATE_TAB_CONTRACT_INVALID","expected":expected_tabs,"actual":actual_tabs})
        if diagnostics:
            raise FoundryError("CHARACTER_GM_COMMAND5_AUDIT_FAILED", "The Character/GM model candidate failed schema or deep-audit validation.", details={"diagnostics":diagnostics})
        return {"schema_version":"TianxiaFoundry.CharacterGMCommand5DeepAudit.v1","valid":True,"status":"PASS_CHARACTER_GM_COMMAND_5_AUDIT","gm_model_profile_schema_sha256":model_schema_sha,"view_model_schema_sha256":sha256_file(schema_path),"tab_count":len(tabs.get("rows") or []),"action_display_count":len(action_ids),"array_preservation":True,"placeholder_leakage":False,"false_combat_claim":False,"consumer_verification":"NOT_ATTEMPTED"}

    @staticmethod
    def _feature_coverage_projection(master: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        """Project feature coverage from the sealed master ledger only.

        Path and Subpath features are allocated in ``features``; a Cultivation
        Insight the character took at CL4/CL8/CL12/CL16/CL19 is allocated in
        ``cultivation_insight_occurrences`` (mirrored by ``insights``), so the
        Insights tab is projected from those rows.  Without them the tab read
        "no coverage" for every character who did take an Insight.
        """

        if not isinstance(master, Mapping):
            return [], [], [], []
        path_rows: list[dict[str, Any]] = []
        subpath_rows: list[dict[str, Any]] = []
        features = master.get("features")
        for feature in features if isinstance(features, list) else []:
            if not isinstance(feature, Mapping):
                continue
            feature_id = feature.get("feature_id") or feature.get("canonical_index_id") or feature.get("id")
            if not isinstance(feature_id, str) or not feature_id:
                continue
            category = str(feature.get("category") or "").casefold()
            row = CharacterGMCommand5Profile._coverage_row(
                feature_id,
                feature,
                display_name=feature.get("display_name") or feature.get("name"),
                acquisition_cl=feature.get("gained_at_cl") or feature.get("acquired_at_character_cl"),
            )
            (subpath_rows if "subpath" in category else path_rows).append(row)
        # A Cultivation Insight the character took at CL4/CL8/CL12/CL16/CL19 is
        # allocated in ``cultivation_insight_occurrences`` (mirrored by
        # ``insights``), never in ``features``, so the Insights coverage needs its
        # own source.  It used to be projected as a hard-coded empty list, which
        # reported "no coverage" even for a character who really had an Insight.
        occurrences = master.get("cultivation_insight_occurrences")
        if not isinstance(occurrences, list):
            occurrences = master.get("insights")
        insight_rows: list[dict[str, Any]] = []
        for insight in occurrences if isinstance(occurrences, list) else []:
            if not isinstance(insight, Mapping):
                continue
            insight_id = insight.get("insight_id") or insight.get("canonical_insight_id") or insight.get("id")
            if not isinstance(insight_id, str) or not insight_id:
                continue
            insight_rows.append(
                CharacterGMCommand5Profile._coverage_row(
                    insight_id,
                    insight,
                    display_name=insight.get("name") or insight.get("display_name"),
                    acquisition_cl=insight.get("gained_at_cl") or insight.get("acquisition_cl"),
                )
            )
        return path_rows, subpath_rows, insight_rows, []

    @staticmethod
    def _coverage_row(
        group_id: str,
        ledger_row: Mapping[str, Any],
        *,
        display_name: Any = None,
        acquisition_cl: Any = None,
    ) -> dict[str, Any]:
        """One source-backed coverage row, shared by every coverage section.

        ``group_id`` names the printed Path feature, Subpath feature or Insight
        the row covers.  The ledger's own display fields are carried through so
        the row still reads as plain text after the character sheet projects the
        coverage document; only the printed source ids are added.
        """
        packet_ids = ledger_row.get("source_packet_ids")
        if not isinstance(packet_ids, list):
            packet_ids = []
        row: dict[str, Any] = {
            "feature_group_id": group_id,
            "expected_feature_ids": [group_id],
            "covered_feature_ids": [group_id],
            "coverage_status": "source_backed",
            "source_packet_ids": deepcopy(packet_ids),
            "source": "Character_Master_Ledger.json",
        }
        if isinstance(display_name, str) and display_name:
            row["display_name"] = display_name
        if isinstance(acquisition_cl, int):
            row["acquisition_cl"] = acquisition_cl
        return row

    @staticmethod
    def _signature_loadout_projection(action_surface: Any) -> tuple[dict[str, Any], bool]:
        """Derive Signature_Loadout solely from the reviewed action surface."""

        if not isinstance(action_surface, Mapping) or action_surface.get("execution_authority") is not True:
            return {"schema": _R1F_SIGNATURE_SCHEMA, "actions": [], "status": "NOT_PROVEN"}, False
        actions = action_surface.get("actions")
        loadout_ids = action_surface.get("signature_loadout_record_ids")
        if not isinstance(actions, list) or not isinstance(loadout_ids, list) or not 10 <= len(loadout_ids) <= 14 or len(loadout_ids) != len(set(loadout_ids)):
            return {"schema": _R1F_SIGNATURE_SCHEMA, "actions": [], "status": "INVALID"}, False
        by_record = {row.get("record_id"): row for row in actions if isinstance(row, Mapping) and isinstance(row.get("record_id"), str)}
        if len(by_record) != len(actions) or any(record_id not in by_record for record_id in loadout_ids):
            return {"schema": _R1F_SIGNATURE_SCHEMA, "actions": [], "status": "INVALID"}, False
        rows = []
        for priority, record_id in enumerate(loadout_ids, 1):
            row = by_record[record_id]
            rows.append({
                "action_id": row.get("action_id"),
                "record_id": record_id,
                "priority": priority,
                "name": row.get("name"),
                "source_packet_ids": deepcopy(row.get("source_packet_ids") or []),
            })
        if any(not isinstance(row.get("action_id"), str) or not row["action_id"] for row in rows):
            return {"schema": _R1F_SIGNATURE_SCHEMA, "actions": [], "status": "INVALID"}, False
        return {
            "schema": _R1F_SIGNATURE_SCHEMA,
            "character_id": action_surface.get("project_id"),
            "actions": rows,
            "status": "SOURCE_BOUND",
            "execution_authority": False,
        }, True

    @staticmethod
    def _semantic_report(
        master: Any,
        packets: Any,
        coverage: Any,
        diagnostics: Any,
        action_surface: Any,
        signature: Mapping[str, Any],
        signature_proven: bool,
    ) -> dict[str, Any]:
        ledger_sha = sha256_json(master)
        packets_sha = sha256_json(packets)
        proven = (
            isinstance(master, Mapping)
            and isinstance(packets, Mapping)
            and isinstance(coverage, Mapping)
            and coverage.get("required_provenance_complete") is True
            and coverage.get("unproven_required_nodes") == []
            and coverage.get("blocked_required_sections") == []
            and isinstance(diagnostics, Mapping)
            and diagnostics.get("valid") is True
            and diagnostics.get("diagnostics") == []
            and isinstance(action_surface, Mapping)
            and action_surface.get("execution_authority") is True
            and action_surface.get("global_combat_readiness") is False
            and action_surface.get("unresolved") == []
            and signature_proven
        )
        if not proven:
            return {
                "schema": _R1F_SEMANTIC_SCHEMA,
                "schema_version": _R1F_SEMANTIC_SCHEMA,
                "verdict": "BLOCKED_NOT_PROVEN",
                "release_ready": False,
                "counts": {"critical": 1, "high": 0, "warning": 0},
                "issues": [{"severity": "critical", "code": "SEMANTIC_AUTHORITY_NOT_PROVEN", "message": "The complete source-bound Command 4 action surface is not available."}],
                "ledger_sha256": ledger_sha,
                "rules_packets_sha256": packets_sha,
                "signature_loadout": deepcopy(signature.get("actions") or []),
            }
        return {
            "schema": _R1F_SEMANTIC_SCHEMA,
            "schema_version": _R1F_SEMANTIC_SCHEMA,
            "verdict": "PASS_HF05ZVK_R1F_SEMANTIC_VALIDATION",
            "release_ready": True,
            "counts": {"critical": 0, "high": 0, "warning": 0},
            "issues": [],
            "ledger_sha256": ledger_sha,
            "rules_packets_sha256": packets_sha,
            "signature_loadout": deepcopy(signature.get("actions") or []),
            "build_mode": "production",
        }

    def _surfaces(self, *, project: dict[str, Any], sheet_response: dict[str, Any], workspace_root: Path, workspace_status: dict[str, Any], profile: dict[str, Any], profile_contract_sha: str, command4: dict[str, Any]) -> dict[str, Any]:
        master = json.loads(self.projections.artifact(project["project_id"], "Character_Master_Ledger.json").read_text(encoding="utf-8"))
        gm_model, view, tabs = self._models(project=project,sheet_response=sheet_response,workspace_root=workspace_root,workspace_status=workspace_status,profile=profile,profile_contract_sha=profile_contract_sha,command4=command4,master=master)
        action_surface = self._action_surface(workspace_root, gm_model["actions"])
        if action_surface.get("execution_authority") is True:
            # An executable surface owns the complete action records; the
            # owner-sheet index is only a display fallback for the
            # non-authoritative one.  Project its actions into the
            # consumer envelope before every model/tab audit is derived.
            surface_actions = self._display_actions_from_surface(action_surface)
            gm_model["actions"] = deepcopy(surface_actions)
            view["actions"] = deepcopy(surface_actions)
            gm_model["diagnostics"]["display_only_record_count"] = len(surface_actions)
            for diagnostic in view.get("diagnostics") or []:
                if isinstance(diagnostic, Mapping) and "display_only_records" in diagnostic:
                    diagnostic["display_only_records"] = len(surface_actions)
            for tab in tabs.get("rows") or []:
                if isinstance(tab, dict) and tab.get("tab_id") == "actions":
                    tab["value"] = deepcopy(surface_actions)
        audit = self._validate_models(gm_model, view, tabs)
        snapshot = sheet_response["owner_character_sheet"]
        projections = {name:json.loads(self.projections.artifact(project["project_id"],name).read_text(encoding="utf-8")) for name in ("Rules_Selection_Packets.json","Projection_Provenance_Map.json","Projection_Coverage_Report.json","Projection_Diagnostics.json")}
        projections["Character_Master_Ledger.json"] = master
        packets = projections["Rules_Selection_Packets.json"]
        coverage = projections["Projection_Coverage_Report.json"]
        projection_diagnostics = projections["Projection_Diagnostics.json"]
        signature, signature_proven = self._signature_loadout_projection(action_surface)
        path_coverage, subpath_coverage, insight_coverage, companion_coverage = self._feature_coverage_projection(master)
        # Keep the v1 source model's typed container intact.  Only the
        # consumer-facing sidecars receive the array-safe representation.
        display_ers = self._display_resource_container(snapshot)
        semantic = self._semantic_report(master, packets, coverage, projection_diagnostics, action_surface, signature, signature_proven)
        surfaces: dict[str, Any] = {
            "C2B3_Build_Profile.json":{"schema_version":"TianxiaFoundry.FactoryBuildProfileSelection.v1","profile":profile,"profile_contract_sha256":profile_contract_sha,"default_legacy_behavior_preserved":True},
            "C2B3_Character_GM_Command_4_Validation.json":command4,
            "Tianxia_GM_Character_Model_v1.json":gm_model,
            "Tianxia_GM_Character_View_Model_v2.json":view,
            "GM_Screen_Display_Rows.json":{"schema_version":"TianxiaFoundry.CharacterGMDisplayRows.v1","rows":deepcopy(tabs["rows"])},
            "Character_Master_Ledger.json":projections["Character_Master_Ledger.json"],
            "Rules_Selection_Packets.json":projections["Rules_Selection_Packets.json"],
            "Projection_Provenance_Map.json":projections["Projection_Provenance_Map.json"],
            "Projection_Coverage_Report.json":projections["Projection_Coverage_Report.json"],
            "Projection_Diagnostics.json":projections["Projection_Diagnostics.json"],
            "Tianxia_Owner_Character_Sheet_v1.json":snapshot,
            "Leveling_Ledger.json":{"schema_version":"TianxiaFoundry.CharacterGMLevelingLedger.v1","levels":deepcopy(gm_model["leveling_ledger"])},
            "Background_Origin_Ledger.json":{"schema_version":"TianxiaFoundry.CharacterGMBackgroundOrigin.v1","background_origin":deepcopy(gm_model["background_origin"])},
            "Selected_Aspects.json":{"schema_version":"TianxiaFoundry.CharacterGMSelectedAspects.v1","aspects":deepcopy((snapshot.get("selected_record_sections") or {}).get("aspects") or [])},
            "Talent_Source_Ledger.json":{"schema_version":"TianxiaFoundry.CharacterGMTalentSources.v1","background_talents":deepcopy((snapshot.get("selected_record_sections") or {}).get("background_talent") or []),"learned_talents":deepcopy((snapshot.get("selected_record_sections") or {}).get("talents") or [])},
            "Complete_Action_Surface.json":deepcopy(action_surface),
            "Manual_Lineage_Record.json":{"schema_version":"TianxiaFoundry.CharacterGMTrainingSources.v1","training_sources":deepcopy(gm_model["training_sources"])},
            "Martial_Arts_and_Manuals.json":{"schema_version":"TianxiaFoundry.CharacterGMManuals.v1","none_state":deepcopy(gm_model["recorded_arts_none_state"]),"manuals":deepcopy(gm_model["recorded_arts"])},
            "Foundation_Detail_Ledger.json":{"schema_version":"TianxiaFoundry.CharacterGMFoundation.v1","foundation":deepcopy(gm_model["foundation"])},
            "Cultivation_Method_Profile.json":{"schema_version":"TianxiaFoundry.CharacterGMMethod.v1","method":deepcopy(gm_model["method"])},
            "Dao_IChing_Combat_Profile.json":{"schema_version":"TianxiaFoundry.CharacterGMDaoIChing.v1","dao":deepcopy(gm_model["dao_i_ching"].get("dao")),"i_ching":deepcopy(gm_model["dao_i_ching"].get("i_ching")),"dao_i_ching":deepcopy(gm_model["dao_i_ching"]),"classification":"GM_GUIDANCE_ONLY","execution_authority":False},
            "Equipment_Ledger.json":{"schema_version":"TianxiaFoundry.CharacterGMEquipment.v1","equipment":deepcopy(display_ers.get("equipment") or []),"none_state":deepcopy(display_ers.get("equipment_none_state")),"source":"Character_Master_Ledger.json"},
            "Feature_Coverage_Manifest.json":{"schema_version":"TianxiaFoundry.FeatureCoverageManifest.v1","source_of_truth":"Character_Master_Ledger.json","path_feature_coverage":deepcopy(path_coverage),"subpath_feature_coverage":deepcopy(subpath_coverage),"insight_coverage":deepcopy(insight_coverage),"companion_coverage":deepcopy(companion_coverage),"item_coverage":[]},
            "Insight_Execution_Coverage.json":{"schema_version":"TianxiaFoundry.InsightExecutionCoverage.v1","coverage":deepcopy(insight_coverage),"source":"Character_Master_Ledger.json"},
            "Companion_Execution_Coverage.json":{"schema_version":"TianxiaFoundry.CompanionExecutionCoverage.v1","coverage":deepcopy(companion_coverage),"companions":[],"source":"Character_Master_Ledger.json"},
            "Source_CL_and_Realm_Suppression.json":{"schema_version":"TianxiaFoundry.SourceCLRealmSuppression.v1","character_cl":(master.get("character") or {}).get("cl") if isinstance(master.get("character"), Mapping) else None,"status":"SOURCE_EXPLICIT_NONE","rule_exports":[],"source":"Character_Master_Ledger.json"},
            "State_Effect_Registry.json":{"schema_version":"TianxiaFoundry.StateEffectRegistry.v1","states":deepcopy(display_ers.get("states") or []),"status":"SOURCE_EXPLICIT_NONE" if not display_ers.get("states") else "SOURCE_PROJECTED","source":"Character_Master_Ledger.json"},
            "Forged_Techniques.json":{"schema_version":"TianxiaFoundry.CharacterGMForgedTechniques.v1","none_state":deepcopy(gm_model["forged_techniques_none_state"]),"forged_techniques":deepcopy(gm_model["forged_techniques"])},
            "Immortal_Arts.json":{"schema_version":"TianxiaFoundry.CharacterGMImmortalArts.v1","none_state":deepcopy(gm_model["immortal_arts_none_state"]),"immortal_arts":deepcopy(gm_model["immortal_arts"])},
            "Semantic_Validation_Report.json":semantic,
            "Signature_Loadout.json":signature,
            "C2B3_Character_GM_Live_Render_Seal.json":{"schema_version":"TianxiaFoundry.CharacterGMLiveRenderSeal.v1","status":"PASS_STATIC_CHARACTER_GM_RENDER_SEAL","evidence_boundary":"static_character_gm_candidate","consumer_verification":"NOT_ATTEMPTED","tab_manifest_sha256":sha256_json(tabs),"gm_model_sha256":sha256_json(gm_model),"view_model_sha256":sha256_json(view),"array_preservation":True,"readable_structured_values":True},
            "C2B3_Character_GM_Deep_Audit.json":audit,
        }
        return surfaces

    def _command5_build_from_source(
        self,
        project_id: str,
        *,
        output_root: Path,
        profile: dict[str, Any],
        profile_contract_sha: str,
        command4: dict[str, Any],
        project: dict[str, Any],
        sheet_response: dict[str, Any],
        workspace_status: dict[str, Any],
        sealed_workspace: Path,
    ) -> dict[str, Any]:
        if output_root.exists():
            if output_root.is_symlink():
                raise FoundryError("CHARACTER_GM_COMMAND5_OUTPUT_INVALID", "The Command 5 output root must not be a symbolic link.")
            shutil.rmtree(output_root)
        workspace = output_root / "workspace"
        shutil.copytree(sealed_workspace, workspace)
        build = workspace / "Build"
        surfaces = self._surfaces(
            project=project,
            sheet_response=sheet_response,
            workspace_root=sealed_workspace,
            workspace_status=workspace_status,
            profile=profile,
            profile_contract_sha=profile_contract_sha,
            command4=command4,
        )
        _write_build(build, surfaces)
        candidate = output_root / "candidate.zip"
        seal_tool = _SEAL_CHARACTER_ZIP_PATH
        # The sealer receives absolute inputs, so launch it from the stable
        # application root rather than a potentially long workspace path.
        completed = subprocess.run(
            [
                str(helper_python_executable()),
                str(seal_tool),
                "--build",
                str(build),
                "--output",
                str(candidate),
                "--classification",
                "COMMAND_5_GM_SCREEN_CANDIDATE_READY",
            ],
            cwd=self.db.settings.root_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        if completed.returncode != 0 or not candidate.is_file():
            raise FoundryError(
                "CHARACTER_GM_COMMAND5_SEAL_FAILED",
                "The deterministic candidate sealer failed.",
                details={"exit_code": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr},
            )
        self._canonicalize_candidate_zip(candidate)
        model_path = build / "Tianxia_GM_Character_Model_v1.json"
        view_path = build / "Tianxia_GM_Character_View_Model_v2.json"
        audit_path = build / "C2B3_Character_GM_Deep_Audit.json"
        manifest_path = build / "PACKAGE_MANIFEST.json"
        report = {
            "schema_version": "TianxiaFoundry.CharacterGMCommand5Verification.v1",
            "project_id": project_id,
            "projection_id": self.projections.status(project_id).get("projection_id"),
            "status": GM_CANDIDATE_READY,
            "build_profile": profile,
            "build_profile_contract_sha256": profile_contract_sha,
            "character_gm_command4": command4,
            "legacy_full_command4_status": "BLOCKED_NOT_RUN_COMBAT_EXECUTION_INCOMPLETE",
            "workspace": str(workspace),
            "build": str(build),
            "candidate_zip": str(candidate),
            "candidate_sha256": sha256_file(candidate),
            "gm_model_path": str(model_path),
            "gm_model_sha256": sha256_file(model_path),
            "gm_view_model_sha256": sha256_file(view_path),
            "deep_audit_sha256": sha256_file(audit_path),
            "build_manifest_sha256": sha256_file(manifest_path),
            "command6_status": "NOT_RUN",
            "gm_export_available": False,
            "combat_execution": "NOT_ATTEMPTED",
            "seal_run": {"exit_code": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr},
        }
        candidate_root = self.db.settings.data_dir / "factory_candidates" / project_id
        candidate_root.mkdir(parents=True, exist_ok=True)
        durable = candidate_root / report["candidate_sha256"]
        if durable.exists():
            if durable.is_symlink():
                raise FoundryError("CHARACTER_GM_COMMAND5_OUTPUT_INVALID", "The durable Command 5 candidate path must not be a symbolic link.")
            shutil.rmtree(durable)
        shutil.copytree(output_root, durable)
        durable_build = durable / "workspace" / "Build"
        pointer = {
            **report,
            "workspace": str(durable / "workspace"),
            "build": str(durable_build),
            "candidate_zip": str(durable / "candidate.zip"),
            "gm_model_path": str(durable_build / "Tianxia_GM_Character_Model_v1.json"),
            "gm_view_model_path": str(durable_build / "Tianxia_GM_Character_View_Model_v2.json"),
            "deep_audit_path": str(durable_build / "C2B3_Character_GM_Deep_Audit.json"),
            "build_manifest_path": str(durable_build / "PACKAGE_MANIFEST.json"),
        }
        stored_pointer = {
            **pointer,
            **{
                key: stored_data_path(pointer[key], self.db.settings.data_dir)
                for key in ("workspace", "build", "candidate_zip", "gm_model_path", "gm_view_model_path", "deep_audit_path", "build_manifest_path")
                if key in pointer
            },
        }
        _write_json(candidate_root / "current.json", stored_pointer)
        with self.db.transaction() as conn:
            projection_id = report["projection_id"]
            conn.execute(
                "UPDATE projection_runs SET command5_status=?,candidate_sha256=?,diagnostics_json=? WHERE projection_id=?",
                (GM_CANDIDATE_READY, report["candidate_sha256"], canonical_json([]), projection_id),
            )
            conn.execute("UPDATE projects SET compile_status=? WHERE project_id=?", (GM_CANDIDATE_READY, project_id))
        return pointer

    def command5(self, project_id: str, *, output_root: Path) -> dict[str, Any]:
        profile, profile_contract_sha = self.select_profile(CHARACTER_GM_PROFILE)
        # Command 4 validates the sealed workspace, then Command 5 consumes it.
        command4 = self.validate_command4(project_id, profile_id=CHARACTER_GM_PROFILE)
        project = self.projects.get_project(project_id)["project"]
        sheet_response = self.sheets.sheet(project_id)
        workspace_status, sealed_workspace, _manifest = self._workspace_identity(project_id)
        return self._command5_build_from_source(
            project_id,
            output_root=output_root,
            profile=profile,
            profile_contract_sha=profile_contract_sha,
            command4=command4,
            project=project,
            sheet_response=sheet_response,
            workspace_status=workspace_status,
            sealed_workspace=sealed_workspace,
        )

    def status(self, project_id: str) -> dict[str, Any]:
        path = self.db.settings.data_dir / "factory_candidates" / project_id / "current.json"
        if not path.is_file():
            return {"project_id":project_id,"status":"NOT_ATTEMPTED","build_profile":None,"gm_export_available":False,"command6_status":"NOT_RUN"}
        payload = json.loads(path.read_text(encoding="utf-8"))
        data_dir = self.db.settings.data_dir
        payload = {
            **payload,
            **{
                key: str(resolve_stored_data_path(payload[key], data_dir))
                for key in ("workspace", "build", "candidate_zip", "gm_model_path", "gm_view_model_path", "deep_audit_path", "build_manifest_path")
                if isinstance(payload.get(key), str) and payload[key]
            },
        }
        candidate = Path(str(payload.get("candidate_zip") or ""))
        model = Path(str(payload.get("gm_model_path") or ""))
        stale = not candidate.is_file() or sha256_file(candidate) != payload.get("candidate_sha256") or not model.is_file() or sha256_file(model) != payload.get("gm_model_sha256")
        if stale:
            return {**payload,"status":"STALE","gm_export_available":False,"blockers":["The Character/GM candidate or model hash is stale."]}
        return {**payload,"blockers":[],"gm_export_available":False}
