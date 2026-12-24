from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import tempfile
import shutil
import threading
import time
from copy import deepcopy
from contextlib import nullcontext
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.routing import APIRoute

from combat import fight_stream
from combat.ai_thinking import thinking

logger = logging.getLogger(__name__)
_COMBAT_AC_FAILURES: set[tuple[str, str]] = set()
_COMBAT_AC_FAILURES_LOCK = threading.Lock()

from app.core import (
    APP_STATUS,
    APP_VERSION,
    Database,
    FoundryError,
    Settings,
    canonical_json,
    configure_timing_logger,
    resolve_inside,
    sha256_file,
    utcnow,
)
from app.static_build import BUILD_HEADER, StaticBuild
from app.models import (
    TabletopFeatureRequest,
    TabletopFactRequest,
    JourneyCreateRequest,
    JourneyActionRequest,
    CombatWorldFactRequest,
    JourneyAutoRequest,
    JourneyCombatRequest,
    JourneyResumeRequest,
    JourneyWorldFactRequest,
    JourneySceneEndRequest,
    JourneyAcquireSourceRequest,
    TabletopSeatRequest,
    TabletopPlaybackRequest,
    TabletopActRequest,
    TabletopSettingsRequest,
    TabletopCompositionRequest,
    TabletopRoutePreviewRequest,
    TabletopDestinationRequest,
    TabletopRouteCommitRequest,
    TabletopButtonsRequest,
    TabletopMapRequest,
    TabletopTeamPresetRequest,
    TabletopPoweringRequest,
    TabletopReactionsRequest,
    TabletopAspectsRequest,
    TabletopSummonsRequest,
    TabletopAbilityRequest,
    TabletopFeaturePicksRequest,
    TabletopLevelRequest,
    TabletopMethodRequest,
    TabletopInsightRequest,
    TabletopImmortalArtRequest,
    TabletopAdvanceRequest,
    TabletopNoteChangeRequest,
    TabletopNoteRequest,
    TabletopFactRequest,
    TabletopAdvanceRemoveRequest,
    TabletopAttunementRequest,
    TabletopEquipmentRequest,
    TabletopForgeRequest,
    TabletopNameRequest,
    TabletopTokenGenerateRequest,
    TabletopTokenRequest,
    TabletopStepRequest,
    AIAgentAnswerRequest,
    AIAgentClaimRequest,
    AIAgentRejectRequest,
    AIProviderConfigureRequest,
    AIProviderKeyRequest,
    AIProviderRunRequest,
    ApproveRequest,
    CreateProjectRequest,
    NS1RStateUpdateRequest,
    NS1RPrimaryMethodRequest,
    NS1RTargetCLRequest,
    NS1RAccessSourcesRequest,
    NS1RPathAttainmentRequest,
    NS1RAPAllocationRequest,
    NS1RResourceRequest,
    NS1RSubpathRequest,
    NS1RFoundationRequest,
    NS1RCompatibilityRequest,
    NS1RBackgroundValidationRequest,
    NS1RMigrationPreviewRequest,
    CanonicalCreatorProjectionRequest,
    DraftEventRequest,
    ExportRequest,
    OwnerArtifactStageRequest,
    OwnerArtifactSaveAsRequest,
    FoundationHandoffPrepareRequest,
    PackageRequest,
    PackageChallengeRequest,
    PackStateRequest,
    PackStateChallengeRequest,
    ProjectionBuildRequest,
    Stage1UserLocksRequest,
    Stage1ResponseRequest,
    Stage1ApproveCommitRequest,
    Stage2ProposalRequest,
    Stage2ApproveRequest,
    ApprovalChallengeRequest,
    Stage2CommitRequest,
    GMAuthoringRatificationChallengeRequest,
    GMAuthoringRatificationRequest,
    CombatResourceInitializationRequest,
    CombatPreEncounterDraftPreviewRequest,
    CombatPreEncounterDraftDiscardRequest,
    CombatCreateMatchRequest,
    CombatFactoryLineupRequest,
    CombatFactoryMatchRequest,
    OwnerItemSpecRequest,
    OwnerItemChoicesRequest,
    CustomItemsImportRequest,
    CombatControllerModeRequest,
    CombatFightPreflightRequest,
    CombatFightCreateRequest,
    CombatVisualUploadRequest,
    CombatPreviewRequest,
    CombatIntentSubmitRequest,
    CombatLocalRunRequest,
    CombatAIIntentValidateRequest,
    CombatAIIntentExecuteRequest,
)
from catalog.service import CatalogService
from canonical_catalog import CanonicalCatalogAuthorityService
from character_library_archive import CharacterLibraryArchiveService
from project_store.deletion_queue import ProjectDeletionQueue, hidden_project_ids, project_matches
from character_sheet import CharacterSheetService
from gm_export import GMCharacterExportService
from portable_character import PortableCharacterPackageService
from portable_character.service import MAX_ARCHIVE_BYTES
from factory_authoring import FactoryAuthoringWorkspaceService
from content_packs.service import ContentPackManager
from project_store.service import ProjectStore
from projector.service import ProjectionService, ARTIFACT_MEDIA
from vendor_adapter.service import FactoryAdapter
from contracts.registry import SchemaRegistry
from stage1.service import Stage1ClipboardService
from stage2.service import PROPOSAL_V2, Stage2AdvancementService
from security.local_identity import BoundPrincipalProvider, PrincipalProvider, ProcessPrincipalProvider
from ai_provider.service import AIProviderService
from character_creation.production_release import CharacterProductionReleaseAdapter
from foundation_adapter import (
    FoundationHandoffError,
    build_foundation_pack_plan,
    load_foundation_handoff,
    load_pinned_core_foundation_authorities,
    write_deterministic_foundation_pack,
)
from combat.gate5_service import DEFAULT_FACTORY_ARENA, CombatService, CombatServiceError
from product_bootstrap import NATIVE_WINDOWS_STATUS, ProductReadinessService
from non_aspect_authority import NonAspectAuthorityService
from path_method_authority import PATH_DISPLAY_NAMES


_LOOPBACK_ORIGIN_HOSTS = {"127.0.0.1", "::1", "localhost", "testserver"}
_OWNER_PATH_NAMES = dict(PATH_DISPLAY_NAMES)
def _invert_stamp(value: str) -> str:
    """Return a key that sorts an ISO-8601 stamp descending among its peers."""

    text = str(value or "")
    if not text:
        return "\uffff"
    # Invert every character so lexicographic ascending becomes newest-first.
    return "".join(chr(0x10FFFF - ord(ch)) for ch in text)


def _is_allowed_loopback_authority(authority: str) -> bool:
    """Accept a complete loopback authority with an optional valid port."""
    try:
        parsed = urlsplit("//" + authority)
        _ = parsed.port
        return (
            parsed.netloc == authority
            and parsed.hostname in _LOOPBACK_ORIGIN_HOSTS
            and parsed.username is None
            and parsed.password is None
            and not authority.endswith(":")
            and not any(char in authority for char in "/?#")
        )
    except ValueError:
        return False


def _is_allowed_loopback_origin(origin: str) -> bool:
    """Accept only a parsed HTTP Origin whose authority is loopback."""
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    return (
        parsed.scheme == "http"
        and _is_allowed_loopback_authority(parsed.netloc)
        and parsed.path == ""
        and not parsed.query
        and not parsed.fragment
    )


def _request_timing_message(request: Request, status: int, elapsed_ms: float) -> str:
    """Return the bounded request-timing line without query or body data."""

    return (
        f"request method={request.method} path={request.scope.get('path') or '/'} "
        f"status={int(status)} ms={float(elapsed_ms):.3f}"
    )




def _verified_completed_character_source(
    portable_characters: PortableCharacterPackageService,
    project_id: str,
) -> tuple[Path, dict[str, Any]]:
    """Return the current verified package without producing a new export."""
    try:
        result = portable_characters.verified_status(project_id)
    except (OSError, TypeError, ValueError, KeyError) as exc:
        raise FoundryError(
            "OWNER_ARTIFACT_COMPLETED_PACKAGE_NOT_CURRENT",
            "The verified completed Character package is unavailable or no longer current.",
            status_code=409,
        ) from exc
    if not isinstance(result, dict) or result.get("status") == "STALE":
        raise FoundryError(
            "OWNER_ARTIFACT_COMPLETED_PACKAGE_NOT_CURRENT",
            "The verified completed Character package is unavailable or no longer current.",
            details={"project_id": project_id, "status": result.get("status") if isinstance(result, dict) else None},
            status_code=409,
        )
    if result.get("project_id") != project_id:
        raise FoundryError(
            "OWNER_ARTIFACT_COMPLETED_PACKAGE_NOT_CURRENT",
            "The verified completed Character package is unavailable or no longer current.",
            details={"project_id": project_id, "reason": "PROJECT_ID_MISMATCH"},
            status_code=409,
        )
    package_path = result.get("package_path")
    package_sha256 = result.get("package_sha256")
    audit = result.get("audit")
    if not isinstance(package_path, str) or not package_path.strip() or not isinstance(package_sha256, str) or not isinstance(audit, dict):
        raise FoundryError(
            "OWNER_ARTIFACT_COMPLETED_PACKAGE_NOT_CURRENT",
            "The verified completed Character package is unavailable or no longer current.",
            details={"project_id": project_id, "reason": "VERIFICATION_EVIDENCE_INCOMPLETE"},
            status_code=409,
        )
    try:
        source = Path(package_path).resolve()
        audit_path = Path(audit.get("path") or "").resolve()
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        raise FoundryError(
            "OWNER_ARTIFACT_COMPLETED_PACKAGE_NOT_CURRENT",
            "The verified completed Character package is unavailable or no longer current.",
            status_code=409,
        ) from exc
    try:
        current_sha256 = sha256_file(source) if source.is_file() else None
    except OSError:
        current_sha256 = None
    audit_manifest = audit.get("manifest")
    if (
        not source.is_file()
        or current_sha256 != package_sha256
        or audit.get("valid") is not True
        or audit.get("sha256") != package_sha256
        or audit_path != source
        or not isinstance(audit_manifest, dict)
        or audit_manifest.get("project_id") != project_id
    ):
        raise FoundryError(
            "OWNER_ARTIFACT_COMPLETED_PACKAGE_NOT_CURRENT",
            "The verified completed Character package is unavailable or no longer current.",
            details={"project_id": project_id, "reason": "PACKAGE_IDENTITY_MISMATCH"},
            status_code=409,
        )
    return source, result


def build_seats(combat, data_dir, canonical_catalog, **runner_options):
    from agent_seats import SeatRunner
    from agent_seats.providers import ProviderRegistry
    from combat.tabletop_service import TabletopService

    table = TabletopService(combat, data_dir)
    table.prewarm_menus = True
    table.canonical_catalog = canonical_catalog
    return SeatRunner(table, registry=ProviderRegistry(os.environ.get("FACTORY_SEAT_PROVIDERS"), data_dir=data_dir), **runner_options)


def _tabletop(call):
    from combat.tabletop import TabletopError

    try:
        return call()
    except TabletopError as exc:
        raise FoundryError(exc.code, str(exc), status_code=exc.status_code) from exc


def match_routes(seats, *, route_class=APIRoute):
    app = APIRouter(route_class=route_class)
    tabletop = seats.table

    @app.post("/api/tabletop/matches/{match_id}/ambient")
    def tabletop_match_ambient(match_id: str, body: dict[str, Any]) -> dict[str, Any]:
        # No caller identity exists in this app, so this route does not check who is asking. The table owner's light
        # is kept out of fighter intents instead (combat/match_ambient.py validate_ambient_binding).
        return _tabletop(lambda: tabletop.set_match_ambient(match_id, body.get("ambient", body)))

    @app.get("/api/tabletop/matches/{match_id}/state")
    def tabletop_state(match_id: str, fog: bool = Query(False), fog_view: str | None = Query(None),
                       fog_actor_ids: list[str] = Query(default=[]), compact: bool = Query(False),
                       remembered_ids: list[str] | None = Query(default=None),
                       include_menu: bool | None = Query(default=None)) -> dict[str, Any]:
        from combat.table_text_pool import pack
        # Bounded: at most 400 remembered ids, each a short creature id.
        ids = None if remembered_ids is None else tuple(i[:128] for i in remembered_ids[:400])
        # A plain read is the snapshot (no legal choices built); compact reads keep the lazy menu the browser defers to.
        # include_menu=true returns the complete choices in one read.
        menu = compact if include_menu is None else include_menu
        def read():
            state = tabletop.state(match_id, fog=fog, fog_view=fog_view, include_menu=menu,
                                   fog_actor_ids=tuple(fog_actor_ids), compact_moves=compact, remembered_ids=ids, lazy=compact)
            return pack(state) if compact else state
        return _tabletop(read)

    @app.get('/api/tabletop/matches/{match_id}/action-options')
    def tabletop_action_options(match_id: str, source: str, decision_id: str, state_version: int) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.expand_action(match_id, source, decision_id, state_version))

    @app.post("/api/tabletop/matches/{match_id}/seat")
    def tabletop_set_seat(match_id: str, body: TabletopSeatRequest) -> dict[str, Any]:
        return _tabletop(lambda: seats.set_seat(match_id, body.actor_id, body.control, body.provider_id, body.style))

    @app.get("/api/tabletop/matches/{match_id}/seat-status")
    def tabletop_seat_status(match_id: str) -> dict[str, Any]:
        return _tabletop(lambda: seats.status(match_id))

    @app.post("/api/tabletop/matches/{match_id}/playback")
    def tabletop_playback(match_id: str, body: TabletopPlaybackRequest) -> dict[str, Any]:
        return _tabletop(lambda: seats.set_paused(match_id, body.paused))

    @app.get("/api/tabletop/matches/{match_id}/seat-decisions")
    def tabletop_seat_decisions(match_id: str, since: int = Query(0, ge=0), actor: list[str] = Query([])) -> dict[str, Any]:
        """What the computer's fighters decided and why, a built-in AI's and a model's alike; `actor` keeps these fighters only."""
        return _tabletop(lambda: {"decisions": thinking(
            tabletop._match_dir(match_id), seats.decisions(match_id, 100), since=since, actors=actor)})

    @app.get("/api/tabletop/matches/{match_id}/events")
    def tabletop_events(match_id: str, after: int = Query(0, ge=0)) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.events(match_id, after))

    @app.get("/api/tabletop/matches/{match_id}/summary")
    def tabletop_summary(match_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.summary(match_id))

    @app.post("/api/tabletop/matches/{match_id}/settings")
    def tabletop_settings(match_id: str, body: TabletopSettingsRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_settings(match_id, body.actor_id, body.sources, body.request_id))

    @app.post("/api/tabletop/matches/{match_id}/composition/preview")
    def tabletop_composition(match_id: str, body: TabletopCompositionRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.preview_composition(match_id, body.model_dump()))

    @app.post("/api/tabletop/matches/{match_id}/act")
    def tabletop_act(match_id: str, body: TabletopActRequest) -> dict[str, Any]:
        if body.composition is not None:
            return _tabletop(lambda: tabletop.commit_composition(match_id, body.composition.model_dump(),
                body.candidate_id, body.after, body.reactions, body.option_ids))
        read = body.menu_read.model_dump() if body.menu_read is not None else None
        def run():
            result = tabletop.act(match_id, body.candidate_id, body.decision_id, body.state_version, body.after, body.reactions,
                                  option_ids=body.option_ids, defer_menu=True, menu_read=read, gather=body.gather)
            state = result.get("state") if isinstance(result, dict) else None
            if read and read["compact"] and isinstance(state, dict) and state.get("menu"):
                # Encoded like the compact state read; the browser expands the response's table_texts.
                from combat.table_text_pool import pack
                packed = dict(pack(state))
                texts = packed.pop("table_texts", None)
                result = {**result, "state": packed, **({"table_texts": texts} if texts else {})}
            return result
        return _tabletop(run)

    @app.post('/api/tabletop/matches/{match_id}/placement/cancel')
    def tabletop_cancel_placement(match_id: str, body: TabletopActRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.cancel_placement(match_id, body.candidate_id,
                                                          body.decision_id, body.state_version,
                                                          body.pending_id))

    @app.post("/api/tabletop/matches/{match_id}/prepare")
    def tabletop_prepare(match_id: str, body: TabletopActRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.prepare_composition(match_id, body.composition.model_dump(),
            body.candidate_id, body.option_ids, after=body.after, reactions=body.reactions))

    @app.post('/api/tabletop/matches/{match_id}/movement-destination/preview')
    def tabletop_destination_preview(match_id: str, body: TabletopDestinationRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.preview_destination(match_id, body.decision_id, body.state_version,
            body.actor_id, body.destination, body.movement_mode))

    @app.post('/api/tabletop/matches/{match_id}/movement-path/preview')
    def tabletop_route_preview(match_id: str, body: TabletopRoutePreviewRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.preview_move_path(match_id, body.decision_id, body.state_version,
            body.actor_id, body.waypoints, body.movement_mode))

    @app.post('/api/tabletop/matches/{match_id}/movement-path/commit')
    def tabletop_route_commit(match_id: str, body: TabletopRouteCommitRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.commit_move_path(match_id, body.candidate_id, body.decision_id,
            body.state_version, body.actor_id, body.waypoints, body.after, body.movement_mode, body.reactions,
            defer_menu=True, menu_read=body.menu_read.model_dump() if body.menu_read is not None else None))

    @app.delete("/api/tabletop/matches/{match_id}")
    def tabletop_delete_match(match_id: str) -> dict[str, Any]:
        _tabletop(lambda: tabletop.delete_match(match_id))
        return {"deleted": match_id}

    @app.post("/api/tabletop/matches/{match_id}/automatic-run")
    def tabletop_automatic_run(match_id: str) -> dict[str, Any]:
        return _tabletop(lambda: seats.start(match_id))

    @app.post("/api/tabletop/matches/{match_id}/auto-step")
    def tabletop_auto_step(match_id: str, body: TabletopStepRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.auto_step(match_id, body.after, body.reactions, body.decision_id,
                                                   body.state_version, defer_menu=True))

    @app.post('/api/tabletop/matches/{match_id}/facts')
    def tabletop_record_fact(match_id: str, body: TabletopFactRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.record_fact(match_id, body.document,
                                                     expected_state_version=body.expected_state_version))

    return app


def register_error_handlers(app, db):
    @app.exception_handler(FoundryError)
    async def foundry_error_handler(request: Request, exc: FoundryError):
        db.record_error(exc.code, exc.message, exc.details)
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())

    @app.exception_handler(CombatServiceError)
    async def combat_error_handler(_request: Request, exc: CombatServiceError):
        db.record_error(exc.diagnostic.code, exc.diagnostic.message, exc.diagnostic.as_dict())
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "REQUEST_SCHEMA_INVALID", "message": "Request body or parameters failed schema validation.", "details": exc.errors()}},
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception):
        db.record_error("UNEXPECTED_ERROR", str(exc))
        return JSONResponse(status_code=500, content={"error": {"code": "UNEXPECTED_ERROR", "message": "An unexpected local application error occurred.", "details": str(exc)}})


def create_app(
    settings: Settings | None = None,
    *,
    ai_transport: Any = None,
    ai_secret_store: Any = None,
    principal_provider: PrincipalProvider | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    timing_logger = configure_timing_logger(settings.logs_dir)
    db = Database(settings)
    db.migrate()
    # This existing additive schema setup normally runs in the provider
    # constructor. Finish it before snapshots so later construction cannot
    # invalidate the deletion backup's schema. It launches no provider work.
    from ai_provider.agent_bridge import AgentRequestBridge
    AgentRequestBridge(db).ensure_schema()
    # No publisher, cache warmer or HTTP handler exists yet. Process
    # synchronously here rather than in a later event alongside background work.
    deletion_queue = ProjectDeletionQueue(db)
    startup_deletions = deletion_queue.process_at_startup()
    catalog = CatalogService(db)
    non_aspect_authority = NonAspectAuthorityService(db)
    canonical_catalog = CanonicalCatalogAuthorityService(
        settings.root_dir, evidence_resolver=non_aspect_authority.resolve_evidence,
    )
    source_principal_provider = principal_provider or ProcessPrincipalProvider()
    principal = source_principal_provider.current_principal()
    principal_provider = BoundPrincipalProvider(principal)
    packs = ContentPackManager(db, principal_provider=principal_provider)
    projects = ProjectStore(db)
    character_library_archives = CharacterLibraryArchiveService(db)
    vendor = FactoryAdapter(db)
    projections = ProjectionService(db)
    schema_registry = SchemaRegistry(settings.root_dir)
    stage1 = Stage1ClipboardService(db)
    character_sheets = CharacterSheetService(db)
    gm_exports = GMCharacterExportService(db)
    portable_characters = PortableCharacterPackageService(db)
    factory_authoring = FactoryAuthoringWorkspaceService(
        db,
        principal_provider=principal_provider,
    )
    ai_provider = AIProviderService(db, transport=ai_transport, secret_store=ai_secret_store)
    stage2 = Stage2AdvancementService(db, principal_provider=principal_provider)
    production_release = CharacterProductionReleaseAdapter(db)
    combat = CombatService(settings.root_dir, settings.data_dir, ai_provider=ai_provider, authority=non_aspect_authority,
                           refresh_character=production_release.refresh)
    combatant_library = combat.combatant_library  # one cached install audit for the whole app (same roots)

    def _warm_combatant_inventory() -> None:
        try:
            combatant_library.inventory()
        except Exception:  # noqa: BLE001 - a warm-up only; the request path reports real errors
            pass

    threading.Thread(target=_warm_combatant_inventory, name="combatant-inventory-warm", daemon=True).start()
    product_readiness = ProductReadinessService(db)
    session_token = secrets.token_urlsafe(32)
    staged_owner_artifacts: dict[str, dict[str, Any]] = {}

    app = FastAPI(
        title="Tianxia Character Foundry",
        version=APP_VERSION,
        description="Local Tianxia Factory with deterministic character workflows and the Gate 5 persistent hybrid-combat vertical slice.",
    )
    app.state.settings = settings
    app.state.db = db
    app.state.project_deletion_queue = deletion_queue
    app.state.startup_deletions = startup_deletions
    app.state.catalog = catalog
    app.state.canonical_catalog = canonical_catalog
    app.state.packs = packs
    app.state.projects = projects
    app.state.character_library_archives = character_library_archives
    app.state.vendor = vendor
    app.state.projections = projections
    app.state.schema_registry = schema_registry
    app.state.stage1 = stage1
    app.state.character_sheets = character_sheets
    app.state.gm_exports = gm_exports
    app.state.portable_characters = portable_characters
    app.state.factory_authoring = factory_authoring
    app.state.ai_provider = ai_provider
    app.state.production_release = production_release
    app.state.stage2 = stage2
    app.state.combat = combat
    app.state.combatant_library = combatant_library
    app.state.product_readiness = product_readiness
    app.state.non_aspect_authority = non_aspect_authority
    app.state.session_token = session_token
    app.state.principal = principal
    app.state.principal_provider = principal_provider
    app.state.timing_logger = timing_logger

    app.state.character_builder_startup_cleanup = None
    app.state.character_builder_shutdown_cleanup = None

    @app.on_event("startup")
    def cleanup_abandoned_temporary_characters() -> None:
        app.state.character_builder_startup_cleanup = projects.cleanup_temporary_projects(
            reason="startup_after_interrupted_or_abandoned_builder"
        )
        _schedule_library_summary_fill()

    @app.on_event("shutdown")
    def cleanup_unfinished_temporary_characters() -> None:
        ai_provider.stop_local_runtime()
        app.state.character_builder_shutdown_cleanup = projects.cleanup_temporary_projects(
            reason="normal_factory_shutdown"
        )

    async def loopback_security(request: Request, call_next):
        started = time.perf_counter()
        response: Response | None = None
        try:
            authority = request.headers.get("host", "")
            if not _is_allowed_loopback_authority(authority):
                host = authority.split(":", 1)[0].lower()
                response = JSONResponse(status_code=403, content={"error": {"code": "NON_LOOPBACK_HOST", "message": "Only loopback requests are accepted.", "details": {"host": host}}})
                return response
            origin = request.headers.get("origin")
            if origin and not _is_allowed_loopback_origin(origin):
                response = JSONResponse(status_code=403, content={"error": {"code": "ORIGIN_REJECTED", "message": "Request origin is not permitted.", "details": {"origin": origin}}})
                return response
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
                token = request.headers.get("x-foundry-token")
                if token != session_token:
                    response = JSONResponse(status_code=403, content={"error": {"code": "CSRF_TOKEN_REQUIRED", "message": "A valid local session token is required for mutations.", "details": None}})
                    return response
            response = await call_next(request)
            return response
        except Exception:
            # ServerErrorMiddleware may handle the exception outside this
            # middleware; retain a bounded 500 timing record and re-raise.
            raise
        finally:
            status = response.status_code if response is not None else 500
            elapsed_ms = (time.perf_counter() - started) * 1000
            # The scope path excludes query strings without parsing a refused Host.
            if response is not None:
                response.headers.setdefault(BUILD_HEADER, static_build.build)
            timing_logger.info(_request_timing_message(request, status, elapsed_ms))

    register_error_handlers(app, db)

    @app.get("/api/session")
    def session() -> dict[str, Any]:
        return {"token": session_token, "bound_host": "127.0.0.1", "principal": principal.as_dict()}

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        readiness = product_readiness.report()
        return {
            "ok": True,
            "process_live": True,
            "version": APP_VERSION,
            "status": readiness["status"],
            "clean_root_bootstrap_lineage_status": readiness.get("clean_root_bootstrap_lineage_status"),
            "declared_checkpoint_status": APP_STATUS,
            "data_directory": str(settings.data_dir),
            "database": str(settings.db_path),
            "bound_host": "127.0.0.1",
            "database_ready": readiness["database"]["ready"],
            "producer_corpus_ready": readiness["producer_corpus"]["ready"],
            "factory_adapter_ready": readiness["factory_adapter"].get("health") == "READY",
            "catalog_ready": int(readiness["catalog"].get("record_count") or 0) > 0,
            "canonical_catalog_ready": readiness.get("canonical_catalog_authority", {}).get("ready", False),
            "character_creation_ready": readiness["character_creation"]["ready"],
            "portable_import_ready": readiness["portable_import"]["ready"],
            "combat_runtime_ready": readiness["combat_runtime"]["ready"],
            "native_windows_status": NATIVE_WINDOWS_STATUS,
            "blocking_reasons": readiness["blocking_reasons"],
            "readiness": readiness,
        }

    @app.get("/api/version")
    def version() -> dict[str, Any]:
        return {"foundry_version": APP_VERSION}

    # Per-project list caches (smoke test 2026-09-25: /api/characters took 151 s and
    # /api/character-library 25 s, re-reading every project's multi-megabyte records on each
    # call, and the builder page asked three times at once).  A project's row is rebuilt only
    # when one of its cheap change markers moves: project revision/update time, lifecycle, its
    # newest build run, its newest projection, or its per-project data folders.
    # /api/characters no longer caches built rows: it projects the durable library
    # summary (the same facts /api/character-library cards use), so a cold list is a
    # few indexed reads instead of a sheet build, a workflow recovery, and a portable
    # package audit per character.  The full sheet, workflow, and portable readiness
    # load for one character from /api/characters/{project_id}/sheet when it is opened.
    _library_cache_lock = threading.Lock()   # the builder's character library
    _library_identity_cache: dict[str, tuple[Any, Any]] = {}
    _library_summary_fill_lock = threading.Lock()
    _library_summary_fills: set[str] = set()
    _library_summary_worker_lock = threading.Lock()
    _library_summary_worker_active = False
    _project_dirs = ("portable_characters", "factory_workspaces", "character_sheets", "factory_candidates", "projects")

    def _project_fingerprints(connection: Any = None, project_id: str | None = None) -> dict[str, tuple]:
        with (nullcontext(connection) if connection is not None else projects.db.connection()) as conn:
            rows = conn.execute(
                """SELECT p.project_id, p.updated_at, p.revision, l.updated_at, l.persistence_state,
                          (SELECT max(r.updated_at) FROM character_creation_runs r WHERE r.project_id = p.project_id),
                          (SELECT count(*) FROM character_creation_runs r WHERE r.project_id = p.project_id),
                          (SELECT max(pr.created_at) FROM projection_runs pr WHERE pr.project_id = p.project_id),
                          (SELECT revision FROM project_library_source_revision v WHERE v.project_id = p.project_id)
                   FROM projects p LEFT JOIN character_builder_project_lifecycle l ON l.project_id = p.project_id
                   WHERE NOT EXISTS (SELECT 1 FROM project_deletion_requests q
                       WHERE q.project_id=p.project_id AND q.status IN ('queued','failed'))"""
                + (" AND p.project_id=?" if project_id is not None else ""),
                (project_id,) if project_id is not None else (),
            ).fetchall()
        stamps: dict[str, tuple] = {}
        for row in rows:
            project_id = str(row[0])
            marks = []
            for folder in _project_dirs:
                path = settings.data_dir / folder / project_id
                try:
                    marks.append(path.stat().st_mtime_ns)
                except OSError:
                    marks.append(None)
            try:
                marks.append((settings.data_dir / "portable_characters" / project_id / "current.json").stat().st_mtime_ns)
            except OSError:
                marks.append(None)
            stamps[project_id] = (tuple(row[1:]), tuple(marks))
        return stamps

    def _library_source_revisions(connection: Any = None) -> dict[str, int]:
        """Durable per-project source versions, advanced by every writer.

        /api/character-library and /api/characters both project the same saved
        state, so a caller that joins them can tell which row was read from the
        newer source and refuse to let an older read overwrite it.
        """
        with (nullcontext(connection) if connection is not None else projects.db.connection()) as conn:
            rows = conn.execute("SELECT project_id,revision FROM project_library_source_revision").fetchall()
        return {str(row[0]): int(row[1] or 0) for row in rows}

    @app.get("/api/characters")
    def characters_list() -> list[dict[str, Any]]:
        """Chooser summary rows only: the fields the character list reads.

        The list screen reads name, path/path_summary, target/current CL,
        lifecycle/updated_at, and source_revision from these rows (the durable
        library summary supplies name, target_cl, and paths).  It never read the
        full workflow or portable readiness that used to be built per row, so
        those load with the full sheet on open instead of for every character.
        current_cl/path_summary stay null here (as on /api/character-library
        rows): the card detail falls back to target_cl and the joined path.
        A stale or missing durable summary schedules the library's existing
        background fill and falls back to the project working name, exactly as
        the library cards' first paint does.
        """
        stamps = _project_fingerprints()
        fingerprints = {project_id: canonical_json(stamp) for project_id, stamp in stamps.items()}
        revisions = _library_source_revisions()
        with projects.db.connection() as conn:
            summaries = {
                row["project_id"]: row
                for row in conn.execute("SELECT * FROM project_library_summary")
            }
        if any(
            summaries.get(project_id) is None
            or summaries[project_id]["fingerprint"] != fingerprints[project_id]
            for project_id in stamps
        ):
            _schedule_library_summary_fill()
        rows: list[dict[str, Any]] = []
        for project in projects.list_projects():
            project_id = project.get("project_id")
            if not isinstance(project_id, str) or not project_id or project_id not in stamps:
                continue
            summary = summaries.get(project_id)
            fresh = summary is not None and summary["fingerprint"] == fingerprints[project_id]
            paths = json.loads(summary["paths_json"] or "[]") if fresh else []
            summary_name = summary["name"] if fresh else None
            working_name = project.get("working_name")
            rows.append({
                "project_id": project_id,
                "name": summary_name if working_name in (None, "", "AI-proposed character") and summary_name else working_name,
                "lifecycle": project.get("builder_lifecycle") or {},
                "current_cl": None,
                "target_cl": summary["target_cl"] if fresh else None,
                "path": ", ".join(paths) or None,
                "path_summary": None,
                "updated_at": project.get("updated_at"),
                "source_revision": revisions.get(project_id, 0),
            })
        rows.sort(key=lambda item: (str(item.get("name") or "").casefold(), item["project_id"]))
        return rows

    def _library_identity_from_rows(conn: Any, project_id: str) -> tuple[dict[str, Any], str | None, str | None, dict[str, Any]]:
        """Extract card facts once, only when the durable summary is stale."""
        identity: dict[str, Any] = {"name": None, "title": None, "target_cl": None, "background": None, "paths": [], "last_worked_at": None}
        run = conn.execute(
            """SELECT COALESCE(json_extract(accepted_descriptive_fields_json, '$.identity.name'), json_extract(owner_descriptive_fields_json, '$.identity.name')) AS name,
                      COALESCE(json_extract(accepted_descriptive_fields_json, '$.identity.title'), json_extract(owner_descriptive_fields_json, '$.identity.title')) AS title,
                      updated_at,
                      (SELECT MAX(completed_at) FROM character_creation_runs finalized
                       WHERE finalized.project_id = ? AND finalized.status = 'CLEAN_AND_FINALIZED'
                         AND finalized.completed_at IS NOT NULL) AS completed_at
               FROM character_creation_runs WHERE project_id=? ORDER BY updated_at DESC LIMIT 1""",
            (project_id, project_id),
        ).fetchone()
        completed = run["completed_at"] if run and isinstance(run["completed_at"], str) and run["completed_at"] else None
        if run:
            identity["name"] = run["name"] if isinstance(run["name"], str) and run["name"].strip() else None
            identity["title"] = run["title"] if isinstance(run["title"], str) and run["title"].strip() else None
            identity["last_worked_at"] = run["updated_at"]
        lock_fields: dict[str, Any] = {}
        for row in conn.execute(
            """SELECT json_extract(l.value, '$.field') AS field, l.value AS lock_json
               FROM projects p, json_each(p.project_json, '$.user_locks') l
               WHERE p.project_id=? AND json_extract(l.value, '$.field') IN ('target_cl', 'character.identity.display_name', 'character_sheet.locked_choices')""",
            (project_id,),
        ):
            try:
                value = json.loads(row["lock_json"]).get("value")
            except (TypeError, ValueError):
                continue
            lock_fields[row["field"]] = value
            if row["field"] == "target_cl" and type(value) is int:
                identity["target_cl"] = value
            elif row["field"] == "character.identity.display_name" and isinstance(value, str) and value.strip() and not identity["name"]:
                identity["name"] = value.strip()
            elif row["field"] == "character_sheet.locked_choices" and isinstance(value, dict):
                background = value.get("background_choice")
                if isinstance(background, list) and background and isinstance(background[0], str):
                    identity["background"] = background[0].rsplit(".", 1)[-1].replace("_", " ").title()
                paths = value.get("path_choice")
                if isinstance(paths, list):
                    identity["paths"] = [
                        _OWNER_PATH_NAMES.get(path_id, path_id.rsplit(".", 1)[-1].replace("_", " ").title())
                        for path_id in paths if isinstance(path_id, str)
                    ]
        return identity, completed, run["updated_at"] if run else None, lock_fields

    def _library_cached_facts(stamps: dict[str, tuple]) -> tuple[dict[str, str], dict[str, Any]]:
        completed_at_by_project: dict[str, str] = {}
        identity_by_project: dict[str, Any] = {}
        with projects.db.connection() as conn:
            stored = {row["project_id"]: row for row in conn.execute("SELECT * FROM project_library_summary")}
        for project_id, stamp in stamps.items():
            row = stored.get(project_id)
            if row is None or row["fingerprint"] != canonical_json(stamp):
                continue
            identity = {
                "name": row["name"], "title": row["title"], "target_cl": row["target_cl"],
                "background": row["background"], "paths": json.loads(row["paths_json"] or "[]"),
                "last_worked_at": row["last_worked_at"],
            }
            cached = (stamp, {"completed_at": row["completed_at"], "identity": identity})
            _library_identity_cache[project_id] = cached
            if cached[1]["completed_at"]:
                completed_at_by_project[project_id] = cached[1]["completed_at"]
            identity_by_project[project_id] = cached
        return completed_at_by_project, identity_by_project

    def _fill_library_summary(project_id: str, stamp: tuple) -> None:
        """Fill one stale card summary; concurrent callers share the in-flight project."""
        with _library_summary_fill_lock:
            if project_id in _library_summary_fills:
                return
            _library_summary_fills.add(project_id)
        try:
            # WAL read snapshots leave the writer free during large JSON extraction.
            # A changed source is retried; never publish facts under another version.
            for _attempt in range(3):
                with projects.db.connection() as conn:
                    conn.execute("BEGIN")
                    stamp = _project_fingerprints(conn, project_id).get(project_id)
                    if stamp is None:
                        return
                    fingerprint = canonical_json(stamp)
                    current = conn.execute(
                        "SELECT fingerprint FROM project_library_summary WHERE project_id=?", (project_id,)
                    ).fetchone()
                    if current is not None and current["fingerprint"] == fingerprint:
                        return
                    identity, completed, last_worked, lock_fields = app.state.library_summary_identity_reader(conn, project_id)
                if _publish_library_summary(project_id, stamp, identity, completed, last_worked, lock_fields):
                    return
            # Leave it pending under sustained mutation; the next poll retries.
        finally:
            with _library_summary_fill_lock:
                _library_summary_fills.discard(project_id)

    def _publish_library_summary(project_id: str, stamp: tuple, identity: dict[str, Any],
                                 completed: str | None, last_worked: str | None, lock_fields: dict[str, Any]) -> bool:
        fingerprint = canonical_json(stamp)
        paths_json = canonical_json(identity["paths"])
        lock_fields_json = canonical_json(lock_fields)
        with projects.db.transaction() as conn:
            if _project_fingerprints(conn, project_id).get(project_id) != stamp:
                return False
            current = conn.execute(
                "SELECT fingerprint FROM project_library_summary WHERE project_id=?", (project_id,)
            ).fetchone()
            if current is not None and current["fingerprint"] == fingerprint:
                return True
            conn.execute(
                """INSERT INTO project_library_summary(
                           project_id,fingerprint,name,title,target_cl,background,paths_json,
                           completed_at,last_worked_at,user_lock_fields_json,updated_at
                       ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(project_id) DO UPDATE SET
                           fingerprint=excluded.fingerprint,name=excluded.name,title=excluded.title,
                           target_cl=excluded.target_cl,background=excluded.background,
                           paths_json=excluded.paths_json,completed_at=excluded.completed_at,
                           last_worked_at=excluded.last_worked_at,
                           user_lock_fields_json=excluded.user_lock_fields_json,updated_at=excluded.updated_at""",
                (project_id, fingerprint, identity["name"], identity["title"], identity["target_cl"],
                 identity["background"], paths_json, completed, last_worked,
                 lock_fields_json, utcnow()),
            )
        return True

    def _fill_missing_library_summaries() -> None:
        stamps = _project_fingerprints()
        with projects.db.connection() as conn:
            stored = {row["project_id"]: row["fingerprint"] for row in conn.execute(
                "SELECT project_id,fingerprint FROM project_library_summary"
            )}
        for project_id, stamp in stamps.items():
            if stored.get(project_id) != canonical_json(stamp):
                try:
                    _fill_library_summary(project_id, stamp)
                except Exception:  # noqa: BLE001 - request reads remain available; next startup retries
                    continue
                time.sleep(0.01)  # yield between projects so request threads get prompt CPU and DB access

    app.state.fill_missing_character_library_summaries = _fill_missing_library_summaries
    app.state.library_summary_identity_reader = _library_identity_from_rows

    def _schedule_library_summary_fill() -> None:
        nonlocal _library_summary_worker_active
        with _library_summary_worker_lock:
            if _library_summary_worker_active:
                return
            _library_summary_worker_active = True

        def run() -> None:
            nonlocal _library_summary_worker_active
            try:
                _fill_missing_library_summaries()
            finally:
                with _library_summary_worker_lock:
                    _library_summary_worker_active = False

        worker = threading.Thread(target=run, name="character-library-summary-fill", daemon=True)
        app.state.character_library_summary_fill_thread = worker
        worker.start()

    app.state.schedule_character_library_summary_fill = _schedule_library_summary_fill

    def _has_sheet(project_id: str) -> bool:
        return (combat.combatant_library.install_root / project_id / "current.zip").is_file()

    @app.get("/api/character-library")
    def character_library() -> list[dict[str, Any]]:
        archived_project_ids = character_library_archives.archived_project_ids()
        # The true completion time and card identity are read from durable summaries.
        # Missing or stale summaries are scheduled for background refresh so this
        # request can still return the lightweight project card immediately.
        with _library_cache_lock:
            stamps = _project_fingerprints()
            revisions = _library_source_revisions()
            with projects.db.connection() as conn:
                known_fingerprints = {
                    row["project_id"]: row["fingerprint"]
                    for row in conn.execute("SELECT project_id,fingerprint FROM project_library_summary")
                }
            if any(known_fingerprints.get(project_id) != canonical_json(stamp) for project_id, stamp in stamps.items()):
                _schedule_library_summary_fill()
            completed_at_by_project, identity_by_project = _library_cached_facts(stamps)
            for stale_project_id in set(_library_identity_cache) - set(stamps):
                _library_identity_cache.pop(stale_project_id, None)
            cards = [
                project for project in projects.list_projects()
                if isinstance(project.get("project_id"), str) and project["project_id"]
                and project["project_id"] not in archived_project_ids
            ]
            compile_statuses = projects.compile_statuses([project["project_id"] for project in cards])
            result: list[dict[str, Any]] = []
            for project in cards:
                project_id = project["project_id"]
                build_status = compile_statuses.get(project_id) or project.get("status") or "NOT_STARTED"
                cached = identity_by_project.get(project_id)
                if cached is not None and cached[1]["identity"] is not None:
                    identity = cached[1]["identity"]
                else:
                    # Normal first paint can precede the background summary fill.
                    identity = {"name": None, "title": None, "target_cl": None, "background": None, "paths": [], "last_worked_at": None}
                    if cached is not None:
                        cached[1]["identity"] = identity
                working_name = project.get("working_name")
                generic_name = working_name in (None, "", "AI-proposed character")
                result.append({
                    "project_id": project_id,
                    "summary_pending": cached is None and project_id in stamps,
                    "source_revision": revisions.get(project_id, 0),
                    "completed_at": completed_at_by_project.get(project_id),
                    "name": (identity["name"] if generic_name and identity["name"] else working_name) or project_id,
                    "working_name": working_name,
                    "title": identity["title"],
                    "background": identity["background"],
                    "paths": identity["paths"],
                    "last_worked_at": identity["last_worked_at"] or project.get("updated_at"),
                    "lifecycle": project.get("builder_lifecycle") or {},
                    "build_status": build_status,
                    "target_cl": identity["target_cl"],
                    "current_cl": None,
                    "path": ", ".join(identity["paths"]) or None,
                    "updated_at": project.get("updated_at"),
                    "can_export_gm": False,
                    "has_sheet": _has_sheet(project_id),
                    "plain_summary": "Open the character sheet to inspect this saved project.",
                })
        # Owner request 2026-09-13: finished characters lead by completion date
        # (newest first); characters still in progress follow by recency; every
        # abandoned draft falls to the bottom.  Name breaks ties so the order is
        # stable between identical timestamps.
        def _library_order(row: dict[str, Any]) -> tuple[int, int, str, str]:
            stamp = str(row.get("completed_at") or row.get("last_worked_at") or row.get("updated_at") or "")
            if row.get("completed_at"):
                tier = 0
            elif str((row.get("lifecycle") or {}).get("persistence_state") or "") == "temporary":
                tier = 1
            else:
                tier = 2
            return (tier, 0 if stamp else 1, _invert_stamp(stamp), str(row.get("name") or "").casefold())

        result.sort(key=_library_order)
        return result

    @app.get("/api/character-library/archived")
    def archived_character_library() -> list[dict[str, Any]]:
        hidden = hidden_project_ids(db)
        projects_by_id = {
            str(project.get("project_id")): project
            for project in projects.list_projects()
            if isinstance(project, dict) and project.get("project_id")
        }
        result = []
        for archived in character_library_archives.list_archived():
            if archived["project_id"] in hidden:
                continue
            project = projects_by_id.get(archived["project_id"])
            result.append({
                **(project or {"project_id": archived["project_id"]}),
                "archived_at": archived["archived_at"],
                "has_sheet": _has_sheet(archived["project_id"]),
            })
        return result + deletion_queue.hidden_cards()

    @app.post("/api/character-library/{project_id}/archive")
    def archive_character_library_project(project_id: str) -> dict[str, Any]:
        return character_library_archives.archive(project_id)

    @app.post("/api/character-library/{project_id}/restore")
    def restore_character_library_project(project_id: str) -> dict[str, Any]:
        return character_library_archives.restore(project_id)

    @app.post("/api/character-library/{project_id}/delete-permanently")
    def delete_character_library_project(project_id: str, body: dict[str, Any]) -> dict[str, Any]:
        if body.get("confirm_project_id") != project_id:
            raise FoundryError("PROJECT_DELETE_CONFIRMATION_REQUIRED", "Confirm the exact character project before deleting it.", status_code=400)
        if name := app.state.living_in_story(project_id):
            raise FoundryError("PROJECT_LIVES_IN_STORY", f"{name} lives in The Story. A character you play is deleted there, and the people of the world stay.", status_code=409)
        return deletion_queue.request(project_id, requested_by=principal.principal_id, confirmation=body["confirm_project_id"])

    @app.post("/api/character-library/{project_id}/undo-delete")
    def undo_character_library_deletion(project_id: str) -> dict[str, Any]:
        return deletion_queue.undo(project_id)

    @app.get("/api/characters/{project_id}/sheet")
    def character_sheet_get(project_id: str) -> dict[str, Any]:
        production_release.refresh(project_id)
        result = character_sheets.sheet(project_id)
        # Display the same growth record as the table without altering either
        # the authenticated projection or the sealed portable install.
        from combat import table_advance

        growth = table_advance.normalized(tabletop.buttons.get(project_id).get("advancement"))
        if any(growth[key] for key in growth if key != "schema"):
            for key in ("owner_character_sheet", "display_owner_character_sheet"):
                if isinstance(result.get(key), dict):
                    result[key] = table_advance.apply(result[key], growth)
            adjusted = result.get("display_owner_character_sheet") or result.get("owner_character_sheet") or {}
            sections = result.get("sections") or {}
            section = sections.get("abilities_statistics") or {}
            result["sections"] = {**sections, "abilities_statistics": {
                **section, "data": adjusted.get("ability_scores_and_statistics", {})}}
        display_sheet = result.get("display_owner_character_sheet")
        if isinstance(display_sheet, dict):
            # Cached sheets may predate the acquisition caller. Derive pending
            # choices without altering the sealed artifact or choosing for its owner.
            from character_creation.feature_choices import project_acquisitions
            display_sheet = project_acquisitions(deepcopy(display_sheet))
            result["display_owner_character_sheet"] = display_sheet
        try:
            from combat.display_values import compiled_armor_class

            combat_ac = compiled_armor_class(project_id, tabletop)
        except Exception as exc:  # noqa: BLE001 -- keep sheet available but make unavailable AC explicit
            failure_key = (project_id, f"{type(exc).__name__}: {exc}")
            with _COMBAT_AC_FAILURES_LOCK:
                first_failure = failure_key not in _COMBAT_AC_FAILURES
                _COMBAT_AC_FAILURES.add(failure_key)
            if first_failure:
                logger.warning("Compiled AC unavailable for character %s: %s", project_id, exc)
            combat_ac = {"value": None, "tooltip": "AC from combat unavailable."}
        if isinstance(display_sheet, dict):
            display_stats = display_sheet.get("ability_scores_and_statistics")
            if isinstance(display_stats, dict):
                result["display_owner_character_sheet"] = {
                    **display_sheet, "ability_scores_and_statistics": {**display_stats, "combat_armor_class": combat_ac},
                }
        sections = result.get("sections") or {}
        abilities = sections.get("abilities_statistics") or {}
        data = dict(abilities.get("data") or {})
        data["combat_armor_class"] = combat_ac
        result["sections"] = {**sections, "abilities_statistics": {**abilities, "data": data}}
        try:  # manuals given at the table, shown beside the sealed ones (combat/tabletop_service.py table_manuals)
            result["table_manuals"] = tabletop.table_manuals(project_id)
        except Exception:  # noqa: BLE001 -- a display extra never blocks the sheet
            result["table_manuals"] = []
        return result

    @app.get("/api/characters/{project_id}/factory-workspace/status")
    def character_factory_workspace_status(project_id: str) -> dict[str, Any]:
        return factory_authoring.status(project_id)

    @app.post("/api/characters/{project_id}/factory-workspace/build")
    def character_factory_workspace_build(project_id: str) -> dict[str, Any]:
        return factory_authoring.build(project_id)

    @app.post("/api/characters/{project_id}/factory-workspace/gm-author")
    def character_factory_workspace_gm_author(project_id: str) -> dict[str, Any]:
        """Explicitly invoke local model GM authoring; build/status remain provider-free."""
        return factory_authoring.author_gm_tactical(project_id, ai_provider)

    @app.post("/api/characters/{project_id}/factory-workspace/gm-author/ratification-challenge")
    def character_factory_workspace_gm_ratification_challenge(
        project_id: str,
        body: GMAuthoringRatificationChallengeRequest,
    ) -> dict[str, Any]:
        return factory_authoring.issue_gm_authoring_ratification_challenge(project_id, body.ttl_seconds)

    @app.post("/api/characters/{project_id}/factory-workspace/gm-author/ratify")
    def character_factory_workspace_gm_ratify(
        project_id: str,
        body: GMAuthoringRatificationRequest,
    ) -> dict[str, Any]:
        return factory_authoring.ratify_gm_authoring(project_id, body.receipt_id, body.challenge_id, body.nonce)

    @app.get("/api/characters/{project_id}/factory-workspace/view")
    def character_factory_workspace_view(project_id: str) -> dict[str, Any]:
        return factory_authoring.view(project_id)

    @app.get("/api/characters/{project_id}/gm-export/status")
    def character_gm_export_status(project_id: str) -> dict[str, Any]:
        return gm_exports.status(project_id)

    @app.post("/api/characters/{project_id}/gm-export")
    def character_gm_export(project_id: str, body: ExportRequest) -> dict[str, Any]:
        result = gm_exports.export(project_id, filename=body.filename)
        result["download_url"] = f"/api/characters/{project_id}/gm-export/download?filename={result['filename']}"
        return result

    @app.get("/api/characters/{project_id}/gm-export/download")
    def character_gm_export_download(project_id: str, filename: str = Query(..., min_length=1, max_length=240)) -> FileResponse:
        character_sheets.sheet(project_id, compact=True)
        if Path(filename).name != filename or not filename.lower().endswith(".zip"):
            raise FoundryError("GM_CHARACTER_EXPORT_FILENAME_INVALID", "Use a plain .zip filename.")
        root = (settings.exports_dir / "CharacterBuilder" / "Character_Files").resolve()
        path = resolve_inside(root, filename)
        if not path.is_file():
            raise FoundryError("GM_CHARACTER_EXPORT_NOT_FOUND", "That character file was not found.", status_code=404)
        return FileResponse(path, media_type="application/zip", filename=path.name)

    @app.get("/api/system/status")
    def system_status() -> dict[str, Any]:
        with db.connection() as conn:
            recent_errors = [dict(r) for r in conn.execute("SELECT created_at,code,message FROM recent_errors ORDER BY error_id DESC LIMIT 10")]
        readiness = product_readiness.report()
        inventory = combatant_library.inventory().model_dump(mode="json")
        return {
            "health": health(),
            "readiness": readiness,
            "build": readiness["build"],
            "project_store": readiness["project_store"],
            "producer_corpus": readiness["producer_corpus"],
            "factory_adapter": readiness["factory_adapter"],
            "catalog": readiness["catalog"],
            "canonical_catalog_authority": readiness.get("canonical_catalog_authority"),
            "combat_runtime": readiness["combat_runtime"],
            "combatant_library": {
                "status": inventory.get("status"),
                "accepted_count": inventory.get("accepted_count"),
                "blocked_count": inventory.get("blocked_count"),
                "live_encounter": "NOT_ATTEMPTED",
            },
            "native_windows": readiness["native_windows"],
            "ai_provider": ai_provider.status(),
            "combat": combat.status(),
            "installed_content_packs": packs.list(),
            "recent_errors": recent_errors,
            "directories": {
                "data": str(settings.data_dir),
                "database": str(settings.db_path),
                "inbox": str(settings.inbox_dir),
                "exports": str(settings.exports_dir),
                "logs": str(settings.logs_dir),
                "backups": str(settings.backups_dir),
            },
            "packaging": {
                "version": APP_VERSION,
                "status": readiness["status"],
                "declared_checkpoint_status": APP_STATUS,
            },
        }

    # ------------------------------------------------------------------
    # Gate 5 Factory combat integration. All mutation routes remain behind
    # the application's existing loopback + x-foundry-token middleware.
    # ------------------------------------------------------------------
    @app.get("/api/combat/status")
    def combat_status() -> dict[str, Any]:
        return combat.status()

    @app.get("/api/combat/candidates")
    def combat_candidates() -> dict[str, Any]:
        inventory = combatant_library.inventory().model_dump(mode="json", by_alias=True)
        hidden = hidden_project_ids(db)
        inventory["accepted_candidates"] = [row for row in inventory["accepted_candidates"] if row["character_project_id"] not in hidden]
        inventory["blocked_candidates"] = [row for row in inventory["blocked_candidates"] if row.get("project_id") not in hidden]
        inventory["accepted_count"] = len(inventory["accepted_candidates"])
        inventory["blocked_count"] = len(inventory["blocked_candidates"])
        from combat.canonical import canonical_sha256
        inventory.pop("inventory_commitment_sha256")
        inventory["inventory_commitment_sha256"] = canonical_sha256(inventory)
        return inventory

    @app.get("/api/combat/candidates/{entry_id}")
    def combat_candidate(entry_id: str) -> dict[str, Any]:
        return combatant_library.candidate(entry_id).model_dump(mode="json", by_alias=True)

    @app.post("/api/combat/candidates/{entry_id}/resource-validation")
    def combat_candidate_resource_validation(entry_id: str, body: CombatResourceInitializationRequest) -> dict[str, Any]:
        return combatant_library.validate_resource_initialization(
            entry_id,
            qi_current=body.qi_current,
            martial_focus_current=body.martial_focus_current,
            provenance_kind=body.provenance_kind,
            provenance_id=body.provenance_id,
        ).model_dump(mode="json", by_alias=True)

    @app.post("/api/combat/pre-encounter-drafts/preview")
    def combat_pre_encounter_draft_preview(body: CombatPreEncounterDraftPreviewRequest) -> dict[str, Any]:
        return combatant_library.preview_draft(
            participants=[row.model_dump(mode="json") for row in body.participants],
            battlefield_id=body.battlefield_id,
            battlefield_provenance_kind=body.battlefield_provenance_kind,
            battlefield_provenance_id=body.battlefield_provenance_id,
        ).model_dump(mode="json", by_alias=True)

    @app.post("/api/combat/pre-encounter-drafts/discard")
    def combat_pre_encounter_draft_discard(body: CombatPreEncounterDraftDiscardRequest) -> dict[str, Any]:
        return combatant_library.discard_draft(body.draft_id)



    @app.post("/api/combat/new-fight/preflight")
    def combat_new_fight_preflight(body: CombatFightPreflightRequest) -> dict[str, Any]:
        return combat.preflight_new_fight(body.model_dump(mode="json"))

    @app.post("/api/combat/new-fight/create")
    def combat_new_fight_create(body: CombatFightCreateRequest) -> dict[str, Any]:
        return combat.create_confirmed_fight(body.model_dump(mode="json"))

    @app.get("/api/combat/catalog")
    def combat_catalog() -> dict[str, Any]:
        return combat.catalog()

    @app.get("/api/combat/visual-assets")
    def combat_visual_assets() -> dict[str, Any]:
        return combat.visual_assets()

    @app.post("/api/combat/setup-visuals/background")
    def combat_visual_background_upload(body: CombatVisualUploadRequest) -> dict[str, Any]:
        return combat.save_visual_upload(
            kind="background",
            actor_id=None,
            original_filename=body.original_filename,
            declared_media_type=body.media_type,
            data_base64=body.data_base64,
            calibration_mode=body.calibration_mode,
            playable_rect_pixels=(body.playable_rect_pixels.model_dump() if body.playable_rect_pixels else None),
        )

    @app.delete("/api/combat/setup-visuals/background")
    def combat_visual_background_reset() -> dict[str, Any]:
        return combat.reset_visual_upload(kind="background")

    @app.post("/api/combat/setup-visuals/tokens/{actor_id}")
    def combat_visual_token_upload(actor_id: str, body: CombatVisualUploadRequest) -> dict[str, Any]:
        return combat.save_visual_upload(
            kind="token",
            actor_id=actor_id,
            original_filename=body.original_filename,
            declared_media_type=body.media_type,
            data_base64=body.data_base64,
            calibration_mode="COVER_DECORATIVE",
            playable_rect_pixels=None,
        )

    @app.delete("/api/combat/setup-visuals/tokens/{actor_id}")
    def combat_visual_token_reset(actor_id: str) -> dict[str, Any]:
        return combat.reset_visual_upload(kind="token", actor_id=actor_id)

    @app.get("/api/combat/setup-visuals/assets/{stored_name}")
    def combat_visual_profile_asset(stored_name: str) -> FileResponse:
        path = combat.visual_profile_asset_path(stored_name)
        media_type = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}.get(path.suffix.lower(), "application/octet-stream")
        return FileResponse(path, media_type=media_type, filename=path.name)

    @app.get("/api/combat/matches")
    def combat_matches() -> list[dict[str, Any]]:
        hidden = hidden_project_ids(db)
        if not hidden:
            return combat.list_matches()
        # A deletion waits for an unfinished fight, so that fight stays in the list to be finished.
        hidden_matches = {name for matches in project_matches(db, hidden).values() for name, complete in matches if complete}
        # Bind directory names to logical IDs without loading a combat engine.
        from combat.gate3_storage import encode_match_directory_name
        return [row for row in combat.list_matches() if row["match_id"] not in hidden_matches
                and encode_match_directory_name(row["match_id"]) not in hidden_matches]

    @app.post("/api/combat/matches")
    def combat_match_create(body: CombatCreateMatchRequest) -> dict[str, Any]:
        return combat.create_match(**body.model_dump())

    @app.get("/api/combat/factory-characters")
    def combat_factory_characters() -> list[dict[str, Any]]:
        archived_project_ids = character_library_archives.archived_project_ids() | hidden_project_ids(db)
        rows = [row for row in combat.factory_characters() if row["project_id"] not in archived_project_ids]
        tokens = tabletop.token_urls([row["project_id"] for row in rows])  # the fighter picker's cards (read-only)
        return [{**row, "token_url": tokens[row["project_id"]]} if row["project_id"] in tokens else row for row in rows]

    @app.get("/api/combat/factory-arenas")
    def combat_factory_arenas() -> list[dict[str, Any]]:
        from combat.tabletop import arena_picker_name, arena_picker_order

        # The picker needs names, not battlefields: read the map list, convert nothing.
        arenas = [{**arena, "arena_id": key} for key, arena in combat.rule_arenas().items()] + combat.tabletop_maps.list()
        return [{"arena_id": arena["arena_id"], "display_name": arena_picker_name(arena),
                 "description": arena.get("description", "")}
                for arena in sorted(arenas, key=arena_picker_order)]

    @app.post("/api/combat/factory-matches")
    def combat_factory_match_create(body: CombatFactoryMatchRequest) -> dict[str, Any]:
        return combat.create_factory_match(**body.model_dump())

    @app.post("/api/combat/factory-matches/prepare", status_code=204)
    def combat_factory_match_prepare(body: CombatFactoryLineupRequest) -> None:
        combat.prepare_factory_match(body.project_ids)

    def journey_call(call):
        try:
            return call()
        except (ValueError, KeyError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post('/api/combat/journeys')
    def journey_create(body: JourneyCreateRequest):
        return journey_call(lambda: combat.create_journey(**body.model_dump()))

    @app.get('/api/combat/journeys/{journey_id}')
    def journey_get(journey_id: str, viewer_id: str | None = None):
        return journey_call(lambda: combat.journey_state(journey_id, viewer_id))

    @app.get('/api/combat/journeys/{journey_id}/menu/{actor_id}')
    def journey_menu(journey_id: str, actor_id: str):
        return journey_call(lambda: combat.journey_menu(journey_id, actor_id))

    @app.post('/api/combat/journeys/{journey_id}/act')
    def journey_act(journey_id: str, body: JourneyActionRequest):
        return journey_call(lambda: combat.journey_act(journey_id, **body.model_dump()))

    @app.post('/api/combat/journeys/{journey_id}/acquire-source')
    def journey_acquire_source(journey_id: str, body: JourneyAcquireSourceRequest):
        return journey_call(lambda: combat.journey_acquire_source(journey_id, **body.model_dump()))

    @app.post('/api/combat/journeys/{journey_id}/world-facts')
    def journey_world_fact(journey_id: str, body: JourneyWorldFactRequest):
        return journey_call(lambda: combat.journey_world_fact(journey_id, **body.model_dump()))

    @app.post('/api/combat/journeys/{journey_id}/end-scene')
    def journey_end_scene(journey_id: str, body: JourneySceneEndRequest):
        return journey_call(lambda: combat.journey_end_scene(journey_id, **body.model_dump()))

    @app.post('/api/combat/matches/{match_id}/world-facts')
    def combat_world_fact(match_id: str, body: CombatWorldFactRequest):
        return journey_call(lambda: combat.world_fact(match_id, **body.model_dump()))

    @app.post('/api/combat/journeys/{journey_id}/auto-step')
    def journey_auto(journey_id: str, body: JourneyAutoRequest):
        return journey_call(lambda: combat.journey_auto_step(journey_id, **body.model_dump()))

    @app.post('/api/combat/journeys/{journey_id}/combat')
    def journey_combat(journey_id: str, body: JourneyCombatRequest):
        return journey_call(lambda: combat.journey_start_combat(journey_id, **body.model_dump()))

    @app.post('/api/combat/journeys/{journey_id}/resume')
    def journey_resume(journey_id: str, body: JourneyResumeRequest):
        return journey_call(lambda: combat.journey_resume(journey_id, **body.model_dump()))

    @app.get("/api/combat/factory-prefight/{project_id}")
    def combat_factory_prefight(project_id: str) -> dict[str, Any]:
        """The buffs a character may start a fight with, and the AI's picks (owner 2026-09-29)."""
        return combat.factory_prefight_options(project_id)

    @app.get("/api/combat/matches/{match_id}")
    def combat_match_get(match_id: str) -> dict[str, Any]:
        return combat.get_match(match_id)

    @app.get("/api/combat/matches/{match_id}/presentation")
    def combat_match_presentation(match_id: str, boundary: int | None = Query(default=None, ge=0)) -> dict[str, Any]:
        return combat.presentation(match_id, boundary_index=boundary)

    @app.post("/api/combat/matches/{match_id}/controller-mode")
    def combat_match_controller_mode(match_id: str, body: CombatControllerModeRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.control(match_id, "controller", actor_id=body.actor_id,
                                                  controller_mode=body.controller_mode))

    @app.post("/api/combat/matches/{match_id}/pause")
    def combat_match_pause(match_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.control(match_id, "pause"))

    @app.post("/api/combat/matches/{match_id}/resume")
    def combat_match_resume(match_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.control(match_id, "resume"))

    @app.get("/api/combat/matches/{match_id}/decision")
    def combat_match_decision(match_id: str) -> dict[str, Any]:
        return combat.decision(match_id)

    @app.post("/api/combat/matches/{match_id}/preview")
    def combat_match_preview(match_id: str, body: CombatPreviewRequest) -> dict[str, Any]:
        payload = body.model_dump(mode="json")
        return combat.preview(match_id, payload["intent"], payload["reaction_decisions"])

    @app.post("/api/combat/matches/{match_id}/intent")
    def combat_match_intent(match_id: str, body: CombatIntentSubmitRequest) -> dict[str, Any]:
        payload = body.model_dump(mode="json")
        return combat.submit_intent(match_id, payload["intent"], payload["reaction_decisions"], payload["preview_id"])

    @app.post("/api/combat/matches/{match_id}/suggest")
    def combat_match_suggest(match_id: str) -> dict[str, Any]:
        return combat.suggest(match_id)

    @app.post("/api/combat/matches/{match_id}/local-step")
    def combat_match_local_step(match_id: str, body: TabletopStepRequest | None = None) -> dict[str, Any]:
        return _tabletop(lambda: combat.local_step(match_id, body.reactions if body else None))

    @app.post("/api/combat/matches/{match_id}/auto-step")
    def combat_match_auto_step(match_id: str, body: TabletopStepRequest | None = None) -> dict[str, Any]:
        return combat.auto_step(match_id, body.reactions if body else None)

    @app.post("/api/combat/matches/{match_id}/provider-step")
    def combat_match_provider_step(match_id: str, body: TabletopStepRequest | None = None) -> dict[str, Any]:
        return combat.provider_step(match_id, body.reactions if body else None)

    @app.post("/api/combat/matches/{match_id}/local-run")
    def combat_match_local_run(match_id: str, body: CombatLocalRunRequest) -> dict[str, Any]:
        return _tabletop(lambda: combat.local_run(match_id, maximum_steps=body.maximum_steps))

    @app.get("/api/combat/matches/{match_id}/dao-iching-audit")
    def combat_match_dao_iching_audit(match_id: str) -> dict[str, Any]:
        return combat.post_round_dao_iching_audit(match_id)

    @app.get("/api/combat/matches/{match_id}/final-summary")
    def combat_match_final_summary(match_id: str) -> dict[str, Any]:
        return combat.final_summary(match_id)

    @app.post("/api/combat/matches/{match_id}/snapshot")
    def combat_match_snapshot(match_id: str) -> dict[str, Any]:
        return combat.snapshot(match_id)

    @app.get("/api/combat/matches/{match_id}/history")
    def combat_match_history(match_id: str) -> dict[str, Any]:
        return combat.history(match_id)

    @app.get("/api/combat/matches/{match_id}/export")
    def combat_match_export(match_id: str) -> FileResponse:
        path = combat.export(match_id)
        return FileResponse(path, media_type="application/zip", filename=path.name)

    @app.get("/api/combat/matches/{match_id}/visual-assets/{filename}")
    def combat_match_visual_asset(match_id: str, filename: str) -> FileResponse:
        path = combat.match_visual_asset_path(match_id, filename)
        media_type = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}.get(path.suffix.lower(), "application/octet-stream")
        return FileResponse(path, media_type=media_type, filename=path.name)

    @app.get("/api/combat/matches/{match_id}/ai-frame")
    def combat_match_ai_frame(match_id: str) -> dict[str, Any]:
        return combat.ai_frame(match_id)

    @app.post("/api/combat/matches/{match_id}/ai-intent/validate")
    def combat_match_ai_validate(match_id: str, body: CombatAIIntentValidateRequest) -> dict[str, Any]:
        return combat.ai_validate(match_id, body.action_intent.model_dump(mode="json"), body.rationale)

    @app.post("/api/combat/matches/{match_id}/ai-intent/execute")
    def combat_match_ai_execute(match_id: str, body: CombatAIIntentExecuteRequest) -> dict[str, Any]:
        return combat.ai_execute(
            match_id,
            body.action_intent.model_dump(mode="json"),
            body.validation_token,
            body.rationale,
            reactions=body.reactions,
        )

    @app.get("/api/schemas/status")
    def schema_status() -> dict[str, Any]:
        return schema_registry.status()

    @app.get("/api/schemas/{schema_version}")
    def schema_get(schema_version: str) -> dict[str, Any]:
        try:
            return schema_registry.schema(schema_version)
        except KeyError:
            raise FoundryError("UNKNOWN_SCHEMA_VERSION", "No pinned runtime schema has that version.", details={"schema_version": schema_version}, status_code=404)

    @app.post("/api/ai-stage-responses/validate")
    def ai_stage_response_validate(body: dict[str, Any]) -> dict[str, Any]:
        # Legacy generic AIClipboard.v1 contract gate only. Stage 1 v2 uses the
        # dedicated blueprint-intent endpoints and never drafts Advancement Events.
        report = schema_registry.report(body, "TianxiaFoundry.AIClipboard.v1")
        return {"accepted_for_event_drafting": False, "bridge_implemented": False, **report}

    @app.get("/api/catalog/validation")
    def catalog_validation() -> dict[str, Any]:
        return catalog.validate_all_canonical()

    @app.get("/api/factory/status")
    def factory_status() -> dict[str, Any]:
        return vendor.status()

    @app.post("/api/factory/configure")
    def factory_configure() -> dict[str, Any]:
        return vendor.configure()

    @app.post("/api/factory/health-check")
    def factory_health_check() -> dict[str, Any]:
        return vendor.health_check()

    @app.get("/api/factory/runs")
    def factory_runs() -> list[dict[str, Any]]:
        return vendor.recent_runs()

    @app.get("/api/catalog/status")
    def catalog_status() -> dict[str, Any]:
        return {**catalog.status(), "sync": catalog.sync_status(settings.root_dir)}

    @app.post("/api/catalog/rebuild")
    def catalog_rebuild() -> dict[str, Any]:
        return catalog.rebuild_core(settings.root_dir)

    @app.get("/api/catalog/records")
    def catalog_records(
        q: str | None = None,
        content_type: str | None = None,
        authority: str | None = None,
        publication_state: str | None = None,
        pack_id: str | None = None,
        pack_version: str | None = None,
        minimum_cl_lte: int | None = None,
        include_test: bool = False,
        projection: str = Query("canonical", pattern="^(canonical|raw)$"),
        limit: int = Query(100, ge=1, le=2000),
        offset: int = Query(0, ge=0),
    ) -> dict[str, Any]:
        if projection == "raw":
            return catalog.search(q=q, content_type=content_type, authority=authority, publication_state=publication_state, pack_id=pack_id, pack_version=pack_version, minimum_cl_lte=minimum_cl_lte, include_test=include_test, limit=min(limit, 500), offset=offset)
        normalized_type = str(content_type or "aspect").strip().casefold()
        if normalized_type in {"aspect", "aspects"}:
            collection = canonical_catalog.list_aspects(q=q)
            records = [
                {
                    "record_id": row["canonical_aspect_id"], "display_name": row["display_name"],
                    "content_type": "aspect", "authority": "canonical", "publication_state": "published",
                    "description": row["short_description"], "full_description": row.get("full_description") or row["short_description"],
                    "source_reference": row["source_reference"], "aliases": row["aliases"],
                    "source_pack": row["source_pack"], "talent_count": row["talent_count"],
                    "creator_disposition": row["creator_disposition"], "prerequisite_summary": row["prerequisite_summary"],
                    "stable_id": row["stable_id"], "automatic_base_abilities": row["automatic_base_abilities"],
                }
                for row in collection["records"]
            ]
        elif normalized_type in {"talent", "talents"}:
            collection = canonical_catalog.list_talents(q=q)
            records = [
                {
                    "record_id": row["canonical_talent_id"], "display_name": row["display_name"],
                    "content_type": "talent", "authority": "canonical", "publication_state": "published",
                    "description": row["short_description"], "full_description": row["full_description"],
                    "source_reference": row["source_reference"], "owning_canonical_aspect_id": row["owning_canonical_aspect_id"],
                    "owning_canonical_aspect_name": row["owning_canonical_aspect_name"],
                    "acquisition_route": row["acquisition_route"], "selection_disposition": row["selection_disposition"],
                    "prerequisite_evaluation_status": row["prerequisite_evaluation_status"],
                    "stable_id": row["canonical_talent_id"],
                }
                for row in collection["records"]
            ]
        else:
            records = []
        total = len(records)
        return {"schema": "TianxiaFactory.CanonicalCatalogSearch.v1", "projection": "canonical_owner_facing", "count": total, "offset": offset, "limit": limit, "records": records[offset:offset + limit]}

    @app.get("/api/catalog/dependencies/{record_id:path}")
    def catalog_dependencies(record_id: str) -> dict[str, Any]:
        return catalog.dependencies(record_id)

    @app.get("/api/catalog/reverse-dependencies/{record_id:path}")
    def catalog_reverse_dependencies(record_id: str) -> dict[str, Any]:
        return catalog.reverse_dependencies(record_id)

    @app.get("/api/catalog/records/{record_id:path}")
    def catalog_record(record_id: str, all_versions: bool = False, projection: str = Query("canonical", pattern="^(canonical|raw)$")) -> dict[str, Any]:
        if projection == "raw":
            return catalog.get(record_id, include_all_versions=all_versions)
        resolved_aspect = canonical_catalog.resolve_aspect_id(record_id)
        if resolved_aspect:
            return canonical_catalog.get_aspect(record_id)
        return canonical_catalog.get_talent(record_id)

    @app.get("/api/catalog/canonical/status")
    def canonical_catalog_status() -> dict[str, Any]:
        return canonical_catalog.status()

    @app.get("/api/catalog/canonical/aspects")
    def canonical_aspects(q: str | None = None) -> dict[str, Any]:
        return canonical_catalog.list_aspects(q=q)

    @app.get("/api/catalog/canonical/aspects/{aspect_id:path}")
    def canonical_aspect_detail(aspect_id: str) -> dict[str, Any]:
        return canonical_catalog.get_aspect(aspect_id)

    @app.get("/api/catalog/canonical/talents")
    def canonical_talents(aspect_id: str | None = None, q: str | None = None) -> dict[str, Any]:
        return canonical_catalog.list_talents(aspect_id=aspect_id, q=q)

    @app.get("/api/catalog/canonical/talents/{talent_id:path}")
    def canonical_talent_detail(talent_id: str) -> dict[str, Any]:
        return canonical_catalog.get_talent(talent_id)

    @app.post("/api/catalog/canonical/creator-projection")
    def canonical_creator_projection(body: CanonicalCreatorProjectionRequest) -> dict[str, Any]:
        return canonical_catalog.creator_projection(
            target_cl=body.target_cl,
            acquired_aspect_ids=body.acquired_aspect_ids,
            background_aspect_ids=body.background_aspect_ids,
            free_talent_grants=body.free_talent_grants,
            ordinary_talent_ids=body.ordinary_talent_ids,
            existing_talent_ids=body.existing_talent_ids,
            path_ids=body.path_ids,
            subpath_or_tradition_ids=body.subpath_or_tradition_ids,
            method_ids=body.method_ids,
            foundation_or_feature_ids=body.foundation_or_feature_ids,
            character_feature_ids=body.character_feature_ids,
            structural_authority_ids=body.structural_authority_ids,
            equipment_evidence_ids=body.equipment_evidence_ids,
            acquisition_evidence_ids=body.acquisition_evidence_ids,
            project_id=body.project_id,
            character_id=body.character_id,
        )

    @app.get("/api/catalog/canonical/diagnostics")
    def canonical_catalog_diagnostics() -> dict[str, Any]:
        return canonical_catalog.diagnostics()

    @app.get("/api/content-packs")
    def content_pack_list() -> list[dict[str, Any]]:
        return packs.list()

    @app.get("/api/inbox")
    def inbox() -> list[dict[str, Any]]:
        return [{"name": p.name, "bytes": p.stat().st_size} for p in sorted(settings.inbox_dir.iterdir()) if p.is_file()]

    @app.post("/api/foundation-packs/prepare")
    def foundation_pack_prepare(body: FoundationHandoffPrepareRequest) -> dict[str, Any]:
        """Convert the pinned Foundation handoff into a deterministic native pack.

        Preparation deliberately does not install or trust the result.  The
        caller must review the exact archive digest and make a separate,
        explicit human-trust install request.
        """

        source = resolve_inside(settings.inbox_dir, body.package_name)
        output = resolve_inside(settings.inbox_dir, body.output_name)
        if output.suffix.lower() != ".zip":
            raise FoundryError(
                "FOUNDATION_OUTPUT_MUST_BE_ZIP",
                "The prepared Foundation Content Pack output must use a .zip filename.",
                details={"output_name": body.output_name},
            )
        if source == output:
            raise FoundryError(
                "FOUNDATION_OUTPUT_MUST_BE_DISTINCT",
                "The prepared Content Pack output must be distinct from the immutable handoff input.",
                details={"package_name": body.package_name, "output_name": body.output_name},
            )
        if output.exists():
            raise FoundryError(
                "FOUNDATION_OUTPUT_EXISTS",
                "The requested Foundation Content Pack output already exists; existing inbox files are never overwritten.",
                details={"output_name": body.output_name},
                status_code=409,
            )

        temporary_paths: list[Path] = []
        try:
            handoff = load_foundation_handoff(source)
            authorities = load_pinned_core_foundation_authorities(db)
            plan = build_foundation_pack_plan(
                handoff,
                authorize_stage_repairs=body.authorize_stage_repairs,
                core_foundation_authorities=authorities,
            )

            # Both builds occur inside the inbox.  The requested output is only
            # published after exact-byte determinism and native validation pass.
            for label in ("first", "second"):
                descriptor, raw_path = tempfile.mkstemp(
                    prefix=f".foundation_{label}_",
                    suffix=".zip",
                    dir=settings.inbox_dir,
                )
                os.close(descriptor)
                path = Path(raw_path)
                path.unlink()
                temporary_paths.append(path)
            first, second = temporary_paths
            first_report = write_deterministic_foundation_pack(plan, first)
            second_report = write_deterministic_foundation_pack(plan, second)
            first_bytes = first.read_bytes()
            second_bytes = second.read_bytes()
            if first_bytes != second_bytes:
                raise FoundryError(
                    "FOUNDATION_PACK_DETERMINISM_FAILED",
                    "Two clean Foundation Content Pack builds were not byte-identical.",
                    details={
                        "first_sha256": first_report["archive_sha256"],
                        "second_sha256": second_report["archive_sha256"],
                    },
                )

            validation = packs.validate(first)
            if not validation.get("valid"):
                raise FoundryError(
                    "FOUNDATION_NATIVE_PACK_VALIDATION_FAILED",
                    "The deterministic Foundation Content Pack failed native Content Pack validation.",
                    details={"issues": validation.get("issues", [])},
                )
            if validation.get("trust_state") != "quarantined" or validation.get("selectable") is not False:
                raise FoundryError(
                    "FOUNDATION_PREPARED_PACK_TRUST_STATE_INVALID",
                    "An uninstalled locally prepared Foundation pack must remain quarantined and unselectable pending exact human trust.",
                    details={
                        "trust_state": validation.get("trust_state"),
                        "selectable": validation.get("selectable"),
                    },
                )

            # Publish with an atomic no-replace hard link.  Rechecking via an
            # ordinary exists() call is not enough: a concurrent local request
            # could otherwise create the destination before os.replace and lose
            # its file.  Both paths are in the inbox and therefore on one volume.
            try:
                os.link(first, output)
            except FileExistsError as exc:
                raise FoundryError(
                    "FOUNDATION_OUTPUT_EXISTS",
                    "The requested Foundation Content Pack output appeared during preparation; it was not overwritten.",
                    details={"output_name": body.output_name},
                    status_code=409,
                ) from exc
            first.unlink()
            temporary_paths.remove(first)
            digest = first_report["archive_sha256"]
            semantic = plan.semantic_report
            replacement_count = len((plan.replacement_map or {}).get("replacements", []))
            return {
                "prepared": True,
                "output_name": output.name,
                "output_sha256": digest,
                "output_bytes": output.stat().st_size,
                "pack_id": plan.pack_id,
                "version": plan.version,
                "content_hash": first_report["content_hash"],
                "counts": semantic["counts"],
                "mechanic_counts": semantic["mechanic_counts"],
                "repair_count": len(semantic.get("repair_receipts", [])),
                "replacement_count": replacement_count,
                "deterministic_rebuild": {
                    "byte_identical": True,
                    "first_sha256": digest,
                    "second_sha256": second_report["archive_sha256"],
                },
                "native_validation": {
                    "valid": True,
                    "issue_count": len(validation.get("issues", [])),
                    "record_count": validation.get("record_count"),
                    "trust_state": validation.get("trust_state"),
                    "selectable": validation.get("selectable"),
                },
                "next_step_trust_instruction": {
                    "endpoint": "/api/content-packs/install",
                    "package_name": output.name,
                    "archive_sha256": digest,
                    "confirmation": "TRUST_LOCAL_CONTENT_PACK:" + digest,
                    "instruction": "Review this exact SHA-256, then install with a named human approver. Preparation itself grants no trust.",
                },
            }
        except FoundationHandoffError as exc:
            raise FoundryError(exc.code, str(exc), details=exc.details) from exc
        finally:
            for path in temporary_paths:
                path.unlink(missing_ok=True)

    @app.post("/api/content-packs/validate")
    def content_pack_validate(body: PackageRequest) -> dict[str, Any]:
        return packs.validate(resolve_inside(settings.inbox_dir, body.package_name))

    @app.post("/api/content-packs/exact-trust-challenge")
    def content_pack_exact_trust_challenge(body: PackageChallengeRequest) -> dict[str, Any]:
        package = resolve_inside(settings.inbox_dir, body.package_name)
        return packs.issue_exact_trust_challenge(package, ttl_seconds=body.ttl_seconds)

    @app.post("/api/content-packs/install")
    def content_pack_install(body: PackageRequest) -> dict[str, Any]:
        package = resolve_inside(settings.inbox_dir, body.package_name)
        validation = packs.validate(package)
        if validation.get("valid") and validation.get("authority") == "quarantined" and body.human_trust is None:
            raise FoundryError(
                "PACK_INSTALL_TRUST_REQUIRED",
                "Unsigned local Content Packs require exact-archive human trust before installation. Validation alone never installs or grants authority.",
                details={"package_name": body.package_name, "archive_sha256": validation.get("package_identity", {}).get("archive_sha256")},
            )
        if body.human_trust is not None and (not body.challenge_id or not body.nonce):
            raise FoundryError("APPROVAL_CHALLENGE_REQUIRED", "Exact Content Pack trust requires a one-time server challenge.", status_code=409)
        return packs.install(
            package, human_trust=body.human_trust.model_dump() if body.human_trust else None,
            challenge_id=body.challenge_id, nonce=body.nonce,
        )

    @app.get("/api/content-packs/{pack_id}/{version}")
    def content_pack_inspect(pack_id: str, version: str) -> dict[str, Any]:
        return packs.inspect(pack_id, version)

    @app.post("/api/content-packs/{pack_id}/{version}/lifecycle-challenge")
    def content_pack_lifecycle_challenge(pack_id: str, version: str, body: PackStateChallengeRequest) -> dict[str, Any]:
        return packs.issue_lifecycle_challenge(pack_id, version, body.state, superseded_by=body.superseded_by, ttl_seconds=body.ttl_seconds)

    def _require_pack_challenge(body: PackStateRequest) -> None:
        if not body.challenge_id or not body.nonce:
            raise FoundryError("APPROVAL_CHALLENGE_REQUIRED", "Content Pack lifecycle authority requires a one-time server challenge.", status_code=409)

    @app.post("/api/content-packs/{pack_id}/{version}/publish")
    def content_pack_publish(pack_id: str, version: str, body: PackStateRequest) -> dict[str, Any]:
        _require_pack_challenge(body)
        return packs.set_state(pack_id, version, "published", actor=body.actor or principal.display_name, challenge_id=body.challenge_id, nonce=body.nonce)

    @app.post("/api/content-packs/{pack_id}/{version}/supersede")
    def content_pack_supersede(pack_id: str, version: str, body: PackStateRequest) -> dict[str, Any]:
        _require_pack_challenge(body)
        return packs.set_state(pack_id, version, "superseded", actor=body.actor or principal.display_name, superseded_by=body.superseded_by, challenge_id=body.challenge_id, nonce=body.nonce)

    @app.post("/api/content-packs/{pack_id}/{version}/retire")
    def content_pack_retire(pack_id: str, version: str, body: PackStateRequest) -> dict[str, Any]:
        _require_pack_challenge(body)
        return packs.set_state(pack_id, version, "retired", actor=body.actor or principal.display_name, challenge_id=body.challenge_id, nonce=body.nonce)

    @app.delete("/api/content-packs/{pack_id}/{version}")
    def content_pack_uninstall(pack_id: str, version: str, body: PackStateRequest) -> dict[str, Any]:
        _require_pack_challenge(body)
        return packs.uninstall(pack_id, version, actor=body.actor or principal.display_name, challenge_id=body.challenge_id, nonce=body.nonce)


    @app.get("/api/non-aspect/authority/status")
    def non_aspect_authority_status() -> dict[str, Any]:
        return non_aspect_authority.authority_status()

    @app.get("/api/non-aspect/paths")
    def non_aspect_paths() -> dict[str, Any]:
        return non_aspect_authority.path_catalog()

    @app.get("/api/non-aspect/methods")
    def non_aspect_methods(project_id: str | None = None) -> dict[str, Any]:
        state = non_aspect_authority.get_state(project_id) if project_id else None
        return non_aspect_authority.method_catalog(state)

    @app.get("/api/non-aspect/foundations")
    def non_aspect_foundations() -> dict[str, Any]:
        return non_aspect_authority.foundation_catalog()

    @app.get("/api/non-aspect/backgrounds")
    def non_aspect_backgrounds() -> dict[str, Any]:
        return non_aspect_authority.background_catalog()

    @app.get("/api/non-aspect/subpaths")
    def non_aspect_subpaths(path_id: str | None = None) -> dict[str, Any]:
        return non_aspect_authority.subpath_catalog(path_id)

    @app.get("/api/non-aspect/projects/{project_id}/state")
    def non_aspect_project_state(project_id: str) -> dict[str, Any]:
        return non_aspect_authority.get_state(project_id)

    @app.put("/api/non-aspect/projects/{project_id}/state")
    def non_aspect_project_state_put(project_id: str, body: NS1RStateUpdateRequest) -> dict[str, Any]:
        return non_aspect_authority.save_state(project_id, body.state)

    @app.post("/api/non-aspect/projects/{project_id}/primary-method")
    def non_aspect_primary_method(project_id: str, body: NS1RPrimaryMethodRequest) -> dict[str, Any]:
        return non_aspect_authority.set_primary_method(project_id, body.method_id, body.evidence_ids)

    @app.post("/api/non-aspect/projects/{project_id}/target-cl")
    def non_aspect_target_cl(project_id: str, body: NS1RTargetCLRequest) -> dict[str, Any]:
        return non_aspect_authority.set_target_cl(project_id, body.target_cl)

    @app.post("/api/non-aspect/projects/{project_id}/access-sources")
    def non_aspect_access_sources(project_id: str, body: NS1RAccessSourcesRequest) -> dict[str, Any]:
        return non_aspect_authority.set_access_sources(project_id, body.evidence_ids)

    @app.post("/api/non-aspect/projects/{project_id}/path-attainment")
    def non_aspect_path_attainment(project_id: str, body: NS1RPathAttainmentRequest) -> dict[str, Any]:
        return non_aspect_authority.set_path_attainment(
            project_id, body.path_id, body.attainment,
            operation_mode=body.operation_mode, source_record_id=body.source_record_id,
        )

    @app.post("/api/non-aspect/projects/{project_id}/advancement")
    def non_aspect_advancement(project_id: str, body: NS1RAPAllocationRequest) -> dict[str, Any]:
        return non_aspect_authority.allocate_advancement(
            project_id, body.allocations, evidence_id=body.evidence_id, idempotency_key=body.idempotency_key,
        )

    @app.post("/api/non-aspect/projects/{project_id}/resource")
    def non_aspect_resource(project_id: str, body: NS1RResourceRequest) -> dict[str, Any]:
        return non_aspect_authority.set_resource(project_id, body.path_id, current=body.current, maximum=body.maximum)

    @app.post("/api/non-aspect/projects/{project_id}/subpath")
    def non_aspect_subpath(project_id: str, body: NS1RSubpathRequest) -> dict[str, Any]:
        return non_aspect_authority.select_subpath(project_id, body.path_id, body.selection_id, body.evidence_ids,
                                                  acquisition_choices=body.acquisition_choices, aspects=body.aspects)

    @app.post("/api/non-aspect/projects/{project_id}/foundation")
    def non_aspect_foundation(project_id: str, body: NS1RFoundationRequest) -> dict[str, Any]:
        return non_aspect_authority.select_foundation(project_id, body.foundation_id)

    @app.get("/api/non-aspect/projects/{project_id}/evidence")
    def non_aspect_project_evidence(project_id: str) -> dict[str, Any]:
        return non_aspect_authority.available_evidence(project_id)

    @app.get("/api/non-aspect/projects/{project_id}/ap-eligibility")
    def non_aspect_ap_eligibility(project_id: str, path_id: str | None = None) -> dict[str, Any]:
        return non_aspect_authority.ap_eligibility(project_id, path_id)

    @app.post("/api/non-aspect/compatibility/resolve")
    def non_aspect_compatibility(body: NS1RCompatibilityRequest) -> dict[str, Any]:
        return non_aspect_authority.resolve_compatibility(body.method_id, body.foundation_id, body.active_path_ids)

    @app.get("/api/non-aspect/projects/{project_id}/readiness")
    def non_aspect_readiness(project_id: str) -> dict[str, Any]:
        return non_aspect_authority.readiness(project_id)

    @app.post("/api/non-aspect/backgrounds/validate")
    def non_aspect_background_validate(body: NS1RBackgroundValidationRequest) -> dict[str, Any]:
        return non_aspect_authority.validate_background(body.background_id, selected_route_ids=body.selected_route_ids)

    @app.post("/api/non-aspect/migration/preview")
    def non_aspect_migration_preview(body: NS1RMigrationPreviewRequest) -> dict[str, Any]:
        return non_aspect_authority.migration_preview(body.legacy)

    # Items tab (owner 2026-09-24): make treasures and give them to characters.
    from factory_authoring import owner_items as owner_item_rules

    owner_item_store = owner_item_rules.OwnerItemStore(settings.data_dir / "owner_items")
    custom_item_library = owner_item_rules.CustomItemLibrary(settings.data_dir / "custom_items")

    @app.get("/api/items/custom")
    def items_custom() -> dict[str, Any]:
        return {"items": custom_item_library.items(), "instructions": owner_item_rules.CUSTOM_INSTRUCTIONS,
                "example": owner_item_rules.CUSTOM_EXAMPLE}

    @app.post("/api/items/custom")
    def items_custom_add(body: CustomItemsImportRequest) -> dict[str, Any]:
        added = custom_item_library.add(body.items, source=body.source)
        return {"added": added, "items": custom_item_library.items()}

    @app.delete("/api/items/custom/{custom_id}")
    def items_custom_remove(custom_id: str) -> dict[str, Any]:
        return {"items": custom_item_library.remove(custom_id)}

    @app.get("/api/items/catalog")
    def items_catalog() -> dict[str, Any]:
        return owner_item_rules.catalog()

    @app.post("/api/items/choices")
    def items_choices(body: OwnerItemChoicesRequest) -> dict[str, Any]:
        if body.kind == "weapon":
            return owner_item_rules.weapon_choices(body.chassis_id, body.grade, body.material_id, body.chosen_ids)
        return owner_item_rules.armour_choices(body.chassis_id, body.grade, body.material_id, body.chosen_ids)

    @app.post("/api/items/preview")
    def items_preview(body: OwnerItemSpecRequest) -> dict[str, Any]:
        return owner_item_rules.make_item(body.model_dump(), custom_item_library)

    @app.get("/api/items/characters")
    def items_characters() -> dict[str, Any]:
        finished = combat.factory_characters()
        finished_ids = {row["project_id"] for row in finished}
        archived = character_library_archives.archived_project_ids() | hidden_project_ids(db)
        # A light query on the projects table only: the full project list, or any
        # read of character_creation_runs columns (tens of MB of JSON per row),
        # takes seconds to minutes.  Quick Build knows the names it built.
        with db.connection() as conn:
            rows = conn.execute("SELECT project_id, working_name, created_at FROM projects ORDER BY created_at DESC").fetchall()
        quick_names = {item["project_id"]: item["name"] for batch in quick_builds.list(limit=200) for item in batch["items"]
                       if item.get("project_id") and item.get("name")}
        building = [
            {"project_id": row["project_id"], "display_name": quick_names.get(row["project_id"]) or row["working_name"] or row["project_id"][:8],
             "created_at": row["created_at"]}
            for row in rows
            if row["project_id"] not in finished_ids and row["project_id"] not in archived
        ]
        return {"finished": [row for row in finished if row["project_id"] not in archived], "building": building}

    @app.get("/api/items/owned/{project_id}")
    def items_owned(project_id: str) -> dict[str, Any]:
        return {"project_id": project_id, "items": owner_item_store.items(project_id)}

    @app.post("/api/items/owned/{project_id}")
    def items_give(project_id: str, body: OwnerItemSpecRequest) -> dict[str, Any]:
        entry = owner_item_store.give(project_id, body.model_dump(), custom_item_library)
        return {"project_id": project_id, "item": entry, "items": owner_item_store.items(project_id)}

    @app.delete("/api/items/owned/{project_id}/{item_uid}")
    def items_remove(project_id: str, item_uid: str) -> dict[str, Any]:
        return {"project_id": project_id, "items": owner_item_store.remove(project_id, item_uid)}

    @app.post("/api/items/owned/{project_id}/{item_uid}/equip")
    def items_equip(project_id: str, item_uid: str) -> dict[str, Any]:
        return {"project_id": project_id, "items": owner_item_store.equip(project_id, item_uid)}

    from creation.quick import QuickBuilds
    from creation.routes import Creation, routes as creation_routes

    app.state.creation = Creation(app.state)
    app.state.quick_builds = quick_builds = QuickBuilds(app.state.creation, settings.data_dir / "quick_builds")
    app.include_router(creation_routes(app.state.creation))

    @app.post("/api/projects")
    def project_create(body: CreateProjectRequest) -> dict[str, Any]:
        return projects.create_project(
            working_name=body.working_name,
            quality_target=body.quality_target,
            user_locks=body.user_locks,
            source_evidence=body.source_evidence,
        )

    @app.get("/api/projects")
    def project_list() -> list[dict[str, Any]]:
        archived_project_ids = character_library_archives.archived_project_ids()
        return [
            project for project in projects.list_projects()
            if project.get("project_id") not in archived_project_ids
        ]

    @app.get("/api/projects/{project_id}")
    def project_get(project_id: str) -> dict[str, Any]:
        return projects.get_project(project_id)

    @app.get("/api/projects/{project_id}/canonical")
    def project_canonical(project_id: str) -> dict[str, Any]:
        return projects.get_project(project_id)["project"]

    @app.get("/api/projects/{project_id}/read-models")
    def project_read_models(project_id: str) -> dict[str, Any]:
        return projects.read_models(project_id)

    @app.get("/api/projects/{project_id}/content-locks")
    def project_locks(project_id: str) -> list[dict[str, Any]]:
        return projects.get_project(project_id)["content_locks"]

    @app.get("/api/projects/{project_id}/catalog/effective")
    def project_effective_catalog(
        project_id: str,
        content_type: str | None = None,
        include_replaced: bool = False,
    ) -> dict[str, Any]:
        return catalog.effective_catalog(
            project_id,
            content_types={content_type} if content_type else None,
            include_replaced=include_replaced,
        )

    @app.get("/api/projects/{project_id}/events")
    def project_events(project_id: str) -> list[dict[str, Any]]:
        return projects.timeline(project_id)

    @app.post("/api/projects/{project_id}/draft-events")
    def project_append_draft(project_id: str, body: DraftEventRequest) -> dict[str, Any]:
        return projects.append_draft(project_id, body.model_dump())

    @app.post("/api/draft-events/{draft_id}/validate")
    def draft_validate(draft_id: str) -> dict[str, Any]:
        return projects.validate_draft(draft_id)

    @app.post("/api/draft-events/{draft_id}/approve")
    def draft_approve(draft_id: str, body: ApproveRequest) -> dict[str, Any]:
        return projects.approve_draft(draft_id, body.approved_by)

    @app.post("/api/draft-events/{draft_id}/commit")
    def draft_commit(draft_id: str) -> dict[str, Any]:
        return projects.commit_draft(draft_id)

    @app.post("/api/projects/{project_id}/replay")
    def project_replay(project_id: str) -> dict[str, Any]:
        return projects.replay(project_id)

    @app.get("/api/projects/{project_id}/event-chain")
    def project_chain(project_id: str) -> dict[str, Any]:
        return projects.verify_chain(project_id)

    @app.post("/api/projects/{project_id}/read-models/rebuild")
    def project_rebuild_read_models(project_id: str) -> dict[str, Any]:
        return projects.rebuild_read_models(project_id)

    @app.get("/api/projects/{project_id}/compatibility-projection")
    def compatibility_projection(project_id: str) -> dict[str, Any]:
        return projects.compatibility_projection_status(project_id)


    @app.post("/api/projects/{project_id}/stage1/user-locks")
    def stage1_user_locks(project_id: str, body: Stage1UserLocksRequest) -> dict[str, Any]:
        return projects.append_user_locks(project_id, body.locks)

    @app.post("/api/projects/{project_id}/stage1/prompt")
    def stage1_prompt_generate(project_id: str, insight_page: int | None = Query(None, ge=0)) -> dict[str, Any]:
        result = stage1.generate_prompt(project_id, insight_page=insight_page)
        # The prompt text already embeds the complete envelope. Returning the
        # envelope a second time doubled this owner-facing response to several
        # megabytes and could stall constrained browser bridges. The sealed
        # envelope remains available through Stage1ClipboardService/get_prompt.
        return {key: value for key, value in result.items() if key != "envelope"}

    @app.post("/api/owner-artifacts/stage")
    def owner_artifact_stage(body: OwnerArtifactStageRequest) -> dict[str, Any]:
        kind = body.artifact_kind
        if kind == "chat_request":
            prompt_id = body.prompt_id
            if not prompt_id:
                if not body.project_id:
                    raise FoundryError("OWNER_ARTIFACT_PROJECT_REQUIRED", "Select a character project first.", status_code=409)
                prompt_id = stage1.prepare_prompt(body.project_id)["prompt_id"]
            prompt = stage1.get_prompt(prompt_id)
            if body.project_id and prompt["project_id"] != body.project_id:
                raise FoundryError("OWNER_ARTIFACT_PROJECT_PROMPT_MISMATCH", "The Stage 1 request does not belong to the selected project.", status_code=409)
            result = stage1.save_prompt_file(prompt_id, zipped=True, reuse_existing=True)
            source = Path(result["path"]).resolve()
        elif kind == "project_backup":
            if not body.project_id:
                raise FoundryError("OWNER_ARTIFACT_PROJECT_REQUIRED", "Select a character project first.", status_code=409)
            result = projects.export_project(body.project_id, body.filename)
            source = Path(result["path"]).resolve()
        elif kind == "completed_character":
            if not body.project_id:
                raise FoundryError("OWNER_ARTIFACT_PROJECT_REQUIRED", "Select a completed character first.", status_code=409)
            source, result = _verified_completed_character_source(portable_characters, body.project_id)
        elif kind == "gm_character":
            if not body.project_id:
                raise FoundryError("OWNER_ARTIFACT_PROJECT_REQUIRED", "Select a completed character first.", status_code=409)
            result = gm_exports.export(body.project_id, filename=body.filename)
            source = Path(result["path"]).resolve()
        else:
            if not body.match_id:
                raise FoundryError("OWNER_ARTIFACT_MATCH_REQUIRED", "Select a legal saved fight first.", status_code=409)
            source = combat.export(body.match_id).resolve()
            result = {"match_id": body.match_id}
        if not source.is_file():
            raise FoundryError("OWNER_ARTIFACT_STAGE_FAILED", "The requested artifact was not produced.", status_code=500)
        artifact_id = secrets.token_urlsafe(18)
        staged_owner_artifacts[artifact_id] = {"path": source, "kind": kind, "created_at": utcnow()}
        return {"artifact_id": artifact_id, "artifact_kind": kind, "filename": source.name, "path": str(source), "bytes": source.stat().st_size, "sha256": sha256_file(source), "ready_for_save_as": True, "source_result": result}

    @app.post("/api/owner-artifacts/save-as")
    def owner_artifact_save_as(body: OwnerArtifactSaveAsRequest) -> dict[str, Any]:
        staged = staged_owner_artifacts.get(body.artifact_id)
        if not staged:
            raise FoundryError("OWNER_ARTIFACT_NOT_STAGED", "Stage the artifact again before saving it.", status_code=404)
        source = Path(staged["path"]).resolve()
        if not source.is_file():
            raise FoundryError("OWNER_ARTIFACT_SOURCE_MISSING", "The staged artifact is no longer available.", status_code=409)
        destination = Path(body.destination_path).expanduser().resolve()
        if destination.suffix.lower() != ".zip":
            raise FoundryError("OWNER_SAVE_AS_EXTENSION", "Choose a .zip destination.", status_code=400)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists() and not body.overwrite:
            raise FoundryError("OWNER_SAVE_AS_EXISTS", "A file already exists at that location. Choose another name or explicitly replace it.", details={"path": str(destination)}, status_code=409)
        temporary = destination.with_name(destination.name + ".tmp")
        shutil.copy2(source, temporary)
        os.replace(temporary, destination)
        return {"saved": True, "artifact_id": body.artifact_id, "artifact_kind": staged["kind"], "path": str(destination), "filename": destination.name, "bytes": destination.stat().st_size, "sha256": sha256_file(destination)}

    @app.post("/api/stage1/prompts/{prompt_id}/responses/validate")
    def stage1_response_validate(prompt_id: str, body: Stage1ResponseRequest) -> dict[str, Any]:
        return stage1.validate_response(prompt_id, body.response_text, prior_attempt_id=body.prior_attempt_id)

    @app.get("/api/stage1/attempts/{attempt_id}")
    def stage1_attempt_get(attempt_id: str) -> dict[str, Any]:
        return stage1._attempt_result(attempt_id)

    @app.post("/api/stage1/attempts/{attempt_id}/approve-commit")
    def stage1_approve_commit(attempt_id: str, body: Stage1ApproveCommitRequest) -> dict[str, Any]:
        return stage1.approve_and_commit(attempt_id, body.approved_by)

    @app.get("/api/projects/{project_id}/stage1/status")
    def stage1_project_status(project_id: str) -> dict[str, Any]:
        return stage1.project_status(project_id)

    @app.post("/api/projects/{project_id}/stage2/proposals")
    def stage2_proposal_create(project_id: str, body: Stage2ProposalRequest) -> dict[str, Any]:
        payload = body.model_dump()
        # Never infer a mechanical contract version.  Explicit v1 remains
        # available for legacy/migration callers, while new HF1 callers use v2.
        # Treating omission as v1 silently downgraded an otherwise v2-shaped
        # request into the weaker legacy compiler.
        if "schema_version" not in body.model_fields_set:
            raise FoundryError(
                "STAGE2_SCHEMA_VERSION_REQUIRED",
                "Stage 2 mechanical proposals must explicitly select the v2 HF1 contract.",
                status_code=422,
            )
        if body.schema_version != PROPOSAL_V2:
            raise FoundryError(
                "STAGE2_LEGACY_WRITE_DISABLED",
                "Legacy Stage 2 proposals are read-only; new mechanical proposals must use the v2 HF1 contract.",
                details={"supplied": body.schema_version, "required": PROPOSAL_V2},
                status_code=409,
            )
        payload["project_id"] = project_id
        return stage2.create_proposal(payload)

    @app.get("/api/projects/{project_id}/stage2/proposals")
    def stage2_proposal_list(project_id: str) -> list[dict[str, Any]]:
        return stage2.list_proposals(project_id)

    @app.get("/api/stage2/proposals/{proposal_id}")
    def stage2_proposal_get(proposal_id: str) -> dict[str, Any]:
        return stage2.get_proposal(proposal_id)

    @app.post("/api/stage2/proposals/{proposal_id}/validate")
    def stage2_proposal_validate(proposal_id: str) -> dict[str, Any]:
        return stage2.validate_proposal(proposal_id)

    @app.post("/api/stage2/proposals/{proposal_id}/approval-challenge")
    def stage2_proposal_approval_challenge(proposal_id: str, body: ApprovalChallengeRequest) -> dict[str, Any]:
        return stage2.issue_approval_challenge(proposal_id, ttl_seconds=body.ttl_seconds)

    @app.post("/api/stage2/proposals/{proposal_id}/approve")
    def stage2_proposal_approve(proposal_id: str, body: Stage2ApproveRequest) -> dict[str, Any]:
        if not body.challenge_id or not body.nonce:
            raise FoundryError("APPROVAL_CHALLENGE_REQUIRED", "Stage 2 approval requires a one-time exact-byte server challenge.", status_code=409)
        return stage2.approve_proposal(proposal_id, body.approved_by, challenge_id=body.challenge_id, nonce=body.nonce)

    @app.post("/api/stage2/proposals/{proposal_id}/commit")
    def stage2_proposal_commit(proposal_id: str, body: Stage2CommitRequest) -> dict[str, Any]:
        if not body.confirm_atomic_commit:
            raise FoundryError("STAGE2_ATOMIC_CONFIRMATION_REQUIRED", "Stage 2 commits are atomic and require explicit confirmation.")
        return stage2.commit_proposal(proposal_id)

    @app.get("/api/projects/{project_id}/stage2/status")
    def stage2_status(project_id: str) -> dict[str, Any]:
        return stage2.status(project_id)

    @app.post("/api/projects/{project_id}/stage2/rebuild")
    def stage2_rebuild(project_id: str) -> dict[str, Any]:
        return stage2.rebuild(project_id)

    @app.get("/api/projects/{project_id}/stage2/audit")
    def stage2_audit(project_id: str) -> dict[str, Any]:
        return stage2.audit(project_id)

    @app.get("/api/projects/{project_id}/stage2/ledger")
    def stage2_ledger(project_id: str) -> dict[str, Any]:
        return stage2.ledger(project_id)

    @app.get("/api/projects/{project_id}/stage2/artifacts/{artifact_name}")
    def stage2_artifact(project_id: str, artifact_name: str):
        media_type, data, _digest = stage2.artifact(project_id, artifact_name)
        return Response(content=data, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{artifact_name}"'})

    @app.get("/api/projects/{project_id}/stage2/quarantine/{artifact_name}")
    def stage2_quarantine_artifact(project_id: str, artifact_name: str):
        media_type, data, _digest = stage2.quarantine_artifact(project_id, artifact_name)
        return Response(content=data, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{artifact_name}"'})


    @app.get("/api/ai-provider")
    def ai_provider_status() -> dict[str, Any]:
        return ai_provider.status()

    @app.post("/api/ai-provider/configure")
    def ai_provider_configure(body: AIProviderConfigureRequest) -> dict[str, Any]:
        return ai_provider.configure(**body.model_dump())

    @app.post("/api/ai-provider/key")
    def ai_provider_key_set(body: AIProviderKeyRequest) -> dict[str, Any]:
        return ai_provider.set_api_key(body.api_key)

    @app.delete("/api/ai-provider/key")
    def ai_provider_key_delete() -> dict[str, Any]:
        return ai_provider.delete_api_key()

    @app.post("/api/stage1/prompts/{prompt_id}/ai-provider/run")
    def ai_provider_stage1_run(prompt_id: str, body: AIProviderRunRequest) -> dict[str, Any]:
        return ai_provider.run_stage1(prompt_id, idempotency_key=body.idempotency_key)

    @app.get("/api/ai-provider/runs/{run_id}")
    def ai_provider_run_get(run_id: str) -> dict[str, Any]:
        return ai_provider.get_run(run_id)

    # ---- Agent bridge: hand one authoring request to a harness-held agent ----
    # The agent receives exactly the OpenAI-compatible body the app would have
    # POSTed (system + user messages + response schema) and returns one JSON
    # object that the surface below validates through the same schema gate a
    # configured provider answer goes through.
    @app.get("/api/ai-provider/agent/status")
    def ai_provider_agent_status() -> dict[str, Any]:
        return ai_provider.agent_bridge_status()

    @app.get("/api/ai-provider/agent/requests")
    def ai_provider_agent_requests(
        state: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> dict[str, Any]:
        return ai_provider.agent_bridge.list_requests(state=state, limit=limit)

    @app.get("/api/ai-provider/agent/requests/{request_id}")
    def ai_provider_agent_request_get(request_id: str) -> dict[str, Any]:
        return ai_provider.agent_bridge.get(request_id)

    @app.post("/api/ai-provider/agent/requests/{request_id}/claim")
    def ai_provider_agent_request_claim(
        request_id: str,
        body: AIAgentClaimRequest,
    ) -> dict[str, Any]:
        return ai_provider.agent_bridge.claim(
            request_id,
            agent_id=body.agent_id,
            lease_seconds=body.lease_seconds,
        )

    @app.post("/api/ai-provider/agent/requests/{request_id}/answer")
    def ai_provider_agent_request_answer(
        request_id: str,
        body: AIAgentAnswerRequest,
    ) -> dict[str, Any]:
        return ai_provider.agent_bridge.answer(
            request_id,
            agent_id=body.agent_id,
            agent_model=body.agent_model,
            request_sha256=body.request_sha256,
            response_text=body.response_text,
            validator=lambda parsed, _request_id=request_id: ai_provider.agent_request_schema_errors(
                _request_id, parsed
            ),
        )

    @app.post("/api/ai-provider/agent/requests/{request_id}/reject")
    def ai_provider_agent_request_reject(
        request_id: str,
        body: AIAgentRejectRequest,
    ) -> dict[str, Any]:
        return ai_provider.agent_bridge.reject(
            request_id,
            agent_id=body.agent_id,
            reason=body.reason,
        )

    @app.get("/api/projects/{project_id}/ai-provider/runs")
    def ai_provider_runs_list(project_id: str, limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        return {"project_id": project_id, "runs": ai_provider.list_runs(project_id, limit=limit)}

    @app.get("/api/projects/{project_id}/projection/status")
    def projection_status(project_id: str) -> dict[str, Any]:
        return projections.status(project_id)

    @app.post("/api/projects/{project_id}/projection/build")
    def projection_build(project_id: str, body: ProjectionBuildRequest) -> dict[str, Any]:
        result = projections.build(project_id, force=body.force)
        result["builder_lifecycle"] = projects.mark_builder_completed(project_id, source="projection_build_completed")
        return result

    @app.get("/api/projects/{project_id}/projection/artifacts/{artifact_name}")
    def projection_artifact(project_id: str, artifact_name: str):
        path = projections.artifact(project_id, artifact_name)
        return FileResponse(path, media_type=ARTIFACT_MEDIA[artifact_name], filename=artifact_name)

    @app.post("/api/projects/{project_id}/export")
    def project_export(project_id: str, body: ExportRequest) -> dict[str, Any]:
        return projects.export_project(project_id, body.filename)

    @app.post("/api/projects/import")
    def project_import(body: PackageRequest) -> dict[str, Any]:
        return projects.import_project(resolve_inside(settings.inbox_dir, body.package_name))

    async def stage_portable_character_upload(request: Request) -> tuple[Path, dict[str, Any]]:
        original = request.headers.get("x-tianxia-filename", "character.zip")
        browser_name = Path(str(original).replace("\\", "/")).name
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", browser_name).strip("._-")[:96] or "character.zip"
        if not browser_name.lower().endswith(".zip") or not safe_stem.lower().endswith(".zip"):
            raise FoundryError("PORTABLE_CHARACTER_UPLOAD_EXTENSION", "Choose a .zip portable Character package.")
        declared_length = request.headers.get("content-length")
        if declared_length:
            try:
                if int(declared_length) > MAX_ARCHIVE_BYTES:
                    raise FoundryError("PORTABLE_CHARACTER_UPLOAD_TOO_LARGE", "The selected ZIP exceeds the 128 MB upload limit.")
            except ValueError:
                raise FoundryError("PORTABLE_CHARACTER_UPLOAD_LENGTH_INVALID", "The upload size header was invalid.")
        staging_root = settings.data_dir / "upload_staging"
        staging_root.mkdir(parents=True, exist_ok=True)
        target = staging_root / f"{secrets.token_hex(16)}-{safe_stem}"
        total = 0
        try:
            with target.open("xb") as handle:
                async for chunk in request.stream():
                    total += len(chunk)
                    if total > MAX_ARCHIVE_BYTES:
                        raise FoundryError("PORTABLE_CHARACTER_UPLOAD_TOO_LARGE", "The selected ZIP exceeds the 128 MB upload limit.")
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            if total == 0:
                raise FoundryError("PORTABLE_CHARACTER_UPLOAD_EMPTY", "The selected ZIP was empty.")
            audit = portable_characters.audit(target)
            return target, audit
        except Exception:
            target.unlink(missing_ok=True)
            raise

    @app.post("/api/characters/portable-preview")
    async def portable_character_preview_upload(request: Request) -> dict[str, Any]:
        target, audit = await stage_portable_character_upload(request)
        try:
            result = portable_characters.preview_for_factory(target, audit=audit)
            result["package"]["filename"] = Path(request.headers.get("x-tianxia-filename", "character.zip")).name
            return result
        finally:
            target.unlink(missing_ok=True)

    @app.post("/api/characters/portable-import-upload")
    async def portable_character_import_upload(request: Request) -> dict[str, Any]:
        target, _audit = await stage_portable_character_upload(request)
        try:
            result = portable_characters.import_into_factory(target)
            result["owner_message"] = (
                "Already installed — identical package" if result.get("status") == "ALREADY_INSTALLED_IDENTICAL"
                else "Character imported successfully."
            )
            return result
        finally:
            target.unlink(missing_ok=True)

    @app.post("/api/characters/import-portable")
    def portable_character_import(body: PackageRequest) -> dict[str, Any]:
        return portable_characters.import_into_factory(resolve_inside(settings.inbox_dir, body.package_name))

    @app.get("/api/contracts")
    def service_contracts() -> dict[str, Any]:
        return json.loads((settings.root_dir / "contracts/Service_API_Contracts.json").read_text(encoding="utf-8"))

    from story.routes import register_story_routes

    # ------------------------------------------------------------------
    # Tabletop (owner 2026-09-25): a local MapTool/Roll20-style table for
    # human-played combat; the engine still decides every rule.
    # ------------------------------------------------------------------
    from combat.tabletop import battlefield_as_map
    from app.fight_router import FightRouter

    seats = build_seats(combat, settings.data_dir, canonical_catalog)
    tabletop = seats.table
    app.state.agent_seats = seats
    fights = FightRouter(settings, ai_provider, seats, combat._match_dir)
    app.state.fight_router = fights
    app.add_event_handler("shutdown", fights.close)
    app.include_router(match_routes(seats, route_class=fights.route_class()))

    # Per-deploy stamps on table pages and modules, and the build id every response carries (see app/static_build.py).
    static_build = StaticBuild(settings.root_dir)

    @app.middleware("http")
    async def tabletop_revalidate(request: Request, call_next):
        # Every HTTP request for a match counts as a request, and a non-GET one as a player command (FIGHTACTIVE1:
        # polling is never play); internal service calls do not pass through this boundary.
        parts = request.url.path.split("/")
        if len(parts) >= 5 and parts[1:4] == ["api", "tabletop", "matches"]:
            tabletop.record_request(parts[4], command=request.method not in ("GET", "HEAD", "OPTIONS"))
        # The table's ES modules are served stamped with this deploy's build id, and browsers revalidate them
        # (a 304 when unchanged) so an update never runs half-stale code.
        served = static_build.response_for(request.url.path, method=request.method,
                                           if_none_match=request.headers.get("if-none-match"))
        if served is not None:
            return served
        response = await call_next(request)
        if request.url.path.startswith("/static/scene/") and request.url.query:  # the address carries the pictures' version
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif request.url.path.startswith(("/static/tabletop/", "/static/scene/", "/tabletop", "/story")):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    # Last registered middleware runs first: compression must also cover stamped assets returned by
    # tabletop_revalidate, and loopback_security (registered last, below) surrounds both.
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    @app.get("/tabletop", include_in_schema=False)
    def tabletop_page() -> Response:
        return static_build.response_for("/tabletop")  # the middleware serves it first; this keeps the route honest

    @app.get("/play", include_in_schema=False)
    def old_phone_page(request: Request) -> RedirectResponse:
        return RedirectResponse(f"/tabletop?{request.url.query}")  # links on phones keep working

    @app.get("/tabletop/sheet", include_in_schema=False)
    def tabletop_sheet_page() -> FileResponse:
        return FileResponse(settings.root_dir / "static" / "tabletop" / "sheet.html")

    @app.get("/tabletop/maps", include_in_schema=False)
    def tabletop_map_editor_page() -> FileResponse:
        return FileResponse(settings.root_dir / "static" / "tabletop" / "mapeditor.html")

    @app.get("/api/tabletop/activity")
    def tabletop_activity() -> list[dict[str, Any]]:
        return _tabletop(tabletop.activity)

    @app.get("/api/tabletop/providers")
    def tabletop_seat_providers() -> dict[str, Any]:
        return {"providers": seats.registry.public()}

    async def _fight_subscription(match_id: str, after: str = Query("0"),
                                  last_event_id: str | None = Header(None)):
        try:
            cursor = int(after if last_event_id is None else last_event_id)
            if cursor < 0:
                raise ValueError
        except ValueError as exc:
            raise HTTPException(422, "The stream cursor must be a non-negative journal position.") from exc

        # Request-scoped cleanup also covers a disconnect while sending a frame
        # or an error before the response body starts.
        combat._match_dir(match_id)  # Validate the ID without reading the journal.
        subscription = fight_stream.subscribe(match_id, after=cursor)
        try:
            yield subscription
        finally:
            subscription.close()

    @app.get("/api/tabletop/matches/{match_id}/stream", response_class=StreamingResponse)
    async def tabletop_stream(match_id: str, subscription: fight_stream.Subscription = Depends(_fight_subscription)):
        # Both reads keep the normal route's error mapping before headers are sent.
        catch_up = await fights.read(match_id, "events", {"after": subscription.after},
                                    lambda: _tabletop(lambda: tabletop.events(match_id, subscription.after)))
        if isinstance(catch_up, Response):
            return catch_up
        position = fight_stream.event_position(match_id, catch_up["last_sequence"])
        status = await fights.read(match_id, "seat-status", {}, lambda: _tabletop(lambda: seats.status(match_id)))
        if isinstance(status, Response):
            return status

        async def frames():
            cursor = position["last_sequence"]
            yield fight_stream.Message.from_payload("events", position).sse()
            yield fight_stream.Message.from_payload("seat-status", status).sse()

            while True:
                try:
                    message = await asyncio.wait_for(anext(subscription), fight_stream.HEARTBEAT_SECONDS)
                except TimeoutError:
                    yield ": hb\n\n"
                    continue
                except StopAsyncIteration:
                    return
                if message.event_id is not None:
                    if message.event_id <= cursor:
                        continue
                    cursor = message.event_id
                yield message.sse()

        return StreamingResponse(frames(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/tabletop/characters/{project_id}/settings")
    def tabletop_project_settings(project_id: str, body: TabletopSettingsRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_project_settings(project_id, body.sources))

    @app.get("/api/tabletop/team-presets")
    def tabletop_team_presets_list() -> dict[str, Any]:
        from combat.tabletop import TeamPresetStore

        return {"presets": TeamPresetStore(combat.userdata_root / "team_presets").list()}

    @app.post("/api/tabletop/team-presets")
    def tabletop_team_preset_save(body: TabletopTeamPresetRequest) -> dict[str, Any]:
        from combat.tabletop import TeamPresetStore

        return _tabletop(lambda: TeamPresetStore(combat.userdata_root / "team_presets").save(body.preset))

    @app.delete("/api/tabletop/team-presets/{name}")
    def tabletop_team_preset_delete(name: str) -> dict[str, Any]:
        from combat.tabletop import TeamPresetStore

        _tabletop(lambda: TeamPresetStore(combat.userdata_root / "team_presets").delete(name))
        return {"deleted": name}

    @app.get("/api/tabletop/saved-teams")
    def tabletop_saved_teams_list() -> dict[str, Any]:
        from combat.tabletop import SingleTeamPresetStore

        return {"teams": SingleTeamPresetStore(combat.userdata_root / "team_presets").list()}

    @app.post("/api/tabletop/saved-teams")
    def tabletop_saved_team_save(body: TabletopTeamPresetRequest) -> dict[str, Any]:
        from combat.tabletop import SingleTeamPresetStore

        return _tabletop(lambda: SingleTeamPresetStore(combat.userdata_root / "team_presets").save(body.preset))

    @app.delete("/api/tabletop/saved-teams/{name:path}")
    def tabletop_saved_team_delete(name: str) -> dict[str, Any]:
        from combat.tabletop import SingleTeamPresetStore

        _tabletop(lambda: SingleTeamPresetStore(combat.userdata_root / "team_presets").delete(name))
        return {"deleted": name}

    @app.get("/api/tabletop/maps")
    def tabletop_maps_list() -> dict[str, Any]:
        from combat.tabletop import arena_picker_name
        from combat.object_rules import editor_defaults

        maps = combat.tabletop_maps.list()
        builtin = [row for row in maps if row["builtin"]]
        builtin += [{"map_id": None, "arena_id": arena_id, "display_name": arena_picker_name(arena),
                    "width_squares": arena["width_squares"], "height_squares": arena["height_squares"], "builtin": True}
                   for arena_id, arena in combat.rule_arenas().items()]
        return {"maps": [row for row in maps if not row["builtin"]], "builtin": builtin,
                "default_arena_id": DEFAULT_FACTORY_ARENA, "object_defaults": editor_defaults()}

    def _checked_map(document: dict[str, Any]) -> dict[str, Any]:
        # What the map editor warns about (combat/tabletop.py map_warnings); a map with warnings still opens.
        from combat.tabletop import map_warnings

        warnings = map_warnings(document)
        return {**document, "warnings": warnings} if warnings else document

    @app.get("/api/tabletop/maps/{map_id}")
    def tabletop_map_get(map_id: str) -> dict[str, Any]:
        return _tabletop(lambda: _checked_map(combat.tabletop_maps.get(map_id)))

    @app.get("/api/tabletop/builtin-maps/{arena_id:path}")
    def tabletop_builtin_map(arena_id: str) -> dict[str, Any]:
        from combat.tabletop import MAP_PREFIX

        if arena_id.startswith(MAP_PREFIX):
            return _tabletop(lambda: _checked_map(combat.tabletop_maps.get(arena_id[len(MAP_PREFIX):])))
        arena = combat.factory_arena(arena_id)
        if arena is None:
            raise FoundryError("MAP_NOT_FOUND", "Unknown arena.", status_code=404)
        return battlefield_as_map(arena)

    @app.post("/api/tabletop/maps")
    def tabletop_map_save(body: TabletopMapRequest) -> dict[str, Any]:
        saved = _tabletop(lambda: _checked_map(combat.tabletop_maps.save(body.map)))
        tabletop.map_changed(saved["map_id"])
        return saved

    @app.delete("/api/tabletop/maps/{map_id}")
    def tabletop_map_delete(map_id: str) -> dict[str, Any]:
        _tabletop(lambda: combat.tabletop_maps.delete(map_id))
        tabletop.map_changed(map_id)
        return {"deleted": map_id}

    @app.post("/api/tabletop/map-assets")
    async def tabletop_map_asset_upload(request: Request) -> dict[str, Any]:
        data = await request.body()
        name = _tabletop(lambda: combat.tabletop_maps.save_asset(data, request.headers.get("content-type", "")))
        return {"asset": name, "url": f"/api/tabletop/map-assets/{name}"}

    from combat.land.routes import router as land_routes

    app.include_router(land_routes)

    @app.get("/api/tabletop/map-assets/{name}")
    def tabletop_map_asset(name: str) -> FileResponse:
        path = _tabletop(lambda: combat.tabletop_maps.asset_path(name))
        media = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}[path.suffix]
        return FileResponse(path, media_type=media, headers={"Cache-Control": "private, max-age=31536000, immutable"})

    @app.get("/api/names/generate")
    def generate_names(seed: str | None = None, dao: str | None = None, style: str | None = None, lean: str | None = None,
                       themes: str | None = None, count: int = 6) -> dict[str, Any]:
        """Seeded ancient-Chinese names by Dao type (owner 2026-09-27; factory_authoring/names.py). No seed draws a new
        one; the same seed and options always give the same names."""
        import secrets as _secrets

        from factory_authoring import names as _names

        chosen = (seed or "").strip()[:64] or "N-" + _secrets.token_hex(3).upper()
        rows = _names.suggestions(chosen, max(1, min(int(count), 12)), dao=dao, style=style, lean=lean,
                                  themes=_names.themes_for((themes or "").split(",")))
        return {"schema": "TianxiaFoundry.NameSuggestions.v1", "seed": chosen, "dao": _names.dao_key(dao), "names": rows,
                "daos": [{"key": key, "image": _names.data()["trigrams"][key]["image"]} for key in _names.TRIGRAMS],
                "styles": list(_names.data()["styles"])}

    @app.get("/api/tabletop/characters/{project_id}/sheet")
    def tabletop_character_sheet(project_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.sheet(project_id))

    @app.post("/api/tabletop/characters/{project_id}/buttons")
    def tabletop_character_buttons(project_id: str, body: TabletopButtonsRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_buttons(project_id, body.model_dump(mode="json")))

    @app.post("/api/tabletop/characters/{project_id}/reactions")
    def tabletop_character_reactions(project_id: str, body: TabletopReactionsRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_reactions(project_id, body.model_dump(mode="json")))

    @app.post("/api/tabletop/characters/{project_id}/aspects")
    def tabletop_character_aspects(project_id: str, body: TabletopAspectsRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_granted_aspects(project_id, body.granted_aspects))

    @app.get("/api/tabletop/characters/{project_id}/advancement")
    def tabletop_advancement(project_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.advancement(project_id, primary_method_id=_recorded_method(project_id)))

    @app.post("/api/tabletop/characters/{project_id}/learning-preview")
    def tabletop_learning_preview(project_id: str, body: TabletopAdvanceRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.learning_preview(project_id, body.record_id, body.learning_choices))

    @app.post("/api/tabletop/characters/{project_id}/advancement")
    def tabletop_advance(project_id: str, body: TabletopAdvanceRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.add_advancement(project_id, body.kind, body.record_id, gm=body.gm, source=body.source, learning_choices=body.learning_choices, learning=body.learning, feature_choices=body.feature_choices))

    @app.post("/api/tabletop/characters/{project_id}/advancement/method")
    def tabletop_method(project_id: str, body: TabletopMethodRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.change_method(project_id, body.model_dump(), primary_method_id=_recorded_method(project_id)))

    @app.post("/api/tabletop/characters/{project_id}/advancement/method/undo")
    def tabletop_method_undo(project_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.undo_method(project_id, primary_method_id=_recorded_method(project_id)))

    @app.post("/api/tabletop/characters/{project_id}/advancement/level")
    def tabletop_level(project_id: str, body: TabletopLevelRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.level_up(project_id, body.model_dump(), primary_method_id=_recorded_method(project_id)))

    @app.post("/api/tabletop/characters/{project_id}/features")
    def tabletop_character_feature(project_id: str, body: TabletopFeatureRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.acquire_feature(project_id, body.feature_id, body.source))

    def _recorded_method(project_id: str) -> str:
        # Grow overlays take precedence; the creation authority is only the initial fallback.
        from combat.table_method import primary_id
        sheet = combat._factory_owner_sheet(project_id)
        recorded = primary_id(sheet)
        if (sheet.get("method") or {}).get("table_acquired"):
            return recorded
        authority = getattr(app.state, "non_aspect_authority", None)
        if authority is None:
            return recorded
        try:
            state = authority.get_state(project_id, create_legacy_shell=False) or {}
        except FoundryError:
            # Portable installs may have no local creation project.
            return recorded
        return str(state.get("primary_method_id") or recorded)

    @app.post("/api/tabletop/characters/{project_id}/advancement/level/undo")
    def tabletop_level_undo(project_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.undo_level(project_id, primary_method_id=_recorded_method(project_id)))

    @app.post("/api/tabletop/characters/{project_id}/advancement/feature-picks")
    def tabletop_feature_picks(project_id: str, body: TabletopFeaturePicksRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.set_feature_picks(project_id, body.picks, primary_method_id=_recorded_method(project_id)))

    @app.post("/api/tabletop/characters/{project_id}/advancement/ability")
    def tabletop_advance_ability(project_id: str, body: TabletopAbilityRequest) -> dict[str, Any]:
        entry = {"type": "ability", "reason": body.reason, "changes": body.changes, "cl": body.cl, "note": body.note}
        return _tabletop(lambda: tabletop.add_ability(project_id, entry, gm=body.gm, primary_method_id=_recorded_method(project_id)))

    @app.post("/api/tabletop/characters/{project_id}/advancement/insight")
    def tabletop_advance_insight(project_id: str, body: TabletopInsightRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.add_insight(project_id, body.record_id, note=body.note, choice=body.choice, gm=body.gm))

    @app.post("/api/tabletop/characters/{project_id}/advancement/immortal-art")
    def tabletop_advance_immortal_art(project_id: str, body: TabletopImmortalArtRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.immortal_art(project_id, body.design.model_dump(), note=body.note,
                                                      proof=body.proof.model_dump() if body.proof else None, save=body.save))

    @app.post("/api/tabletop/characters/{project_id}/advancement/remove")
    def tabletop_advance_remove(project_id: str, body: TabletopAdvanceRemoveRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.remove_advancement(project_id, body.kind, body.record_id))

    # Notes on a finished character (owner 2026-10-17): kept in its table record, never in the sealed install.
    @app.get("/api/tabletop/characters/{project_id}/notes")
    def tabletop_notes(project_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.notes(project_id))

    @app.post("/api/tabletop/characters/{project_id}/notes")
    def tabletop_note_add(project_id: str, body: TabletopNoteRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.add_note(project_id, body.text))

    @app.post("/api/tabletop/characters/{project_id}/notes/edit")
    def tabletop_note_edit(project_id: str, body: TabletopNoteChangeRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.edit_note(project_id, body.id, body.text))

    @app.post("/api/tabletop/characters/{project_id}/notes/restore")
    def tabletop_note_restore(project_id: str, body: TabletopNoteChangeRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.restore_note(project_id, body.id))

    @app.post("/api/tabletop/characters/{project_id}/notes/delete")
    def tabletop_note_delete(project_id: str, body: TabletopNoteChangeRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.delete_note(project_id, body.id))

    @app.post("/api/tabletop/characters/{project_id}/forge")
    def tabletop_forge(project_id: str, body: TabletopForgeRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.forge(project_id, body.design.model_dump(), gm=body.gm, save=body.save, source=body.source))

    @app.get("/api/tabletop/summon-tokens/{kind}/{name}")
    def tabletop_summon_token(kind: str, name: str) -> FileResponse:
        path = _tabletop(lambda: tabletop.summon_token_path(kind, name))
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "max-age=3600"})

    @app.get("/api/tabletop/terrains")
    def tabletop_terrains() -> dict[str, Any]:
        """The named terrains a map may be painted with, and what each does in a fight (owner 2026-09-28, the map
        editor's Material brush; combat/rules/terrain.json). Also the ground catalog (combat/ground_text.py), so the
        editor's hover card describes a square in the same words the table does instead of guessing there.

        The wording is that same catalog's: ``terrain_reading`` is the one place a ground mechanic is
        described (OC13), so the brush can no longer drop the enter/start save the table's card keeps,
        nor assemble its own phrases from the rule's field names -- which is also where the latent
        ``rule["obscured"] + "ly obscured"`` misspelling of the heavy one lived."""
        from combat.ground_text import catalog as ground_catalog, terrain_reading
        from combat.zones import terrain_rules

        rows = []
        for name, rule in sorted((terrain_rules().get("terrains") or {}).items()):
            reading = terrain_reading(name, rule if isinstance(rule, dict) else {})
            rows.append({"name": name, "label": name.title(), "material": rule.get("material"), "color": rule.get("color"),
                         "difficult": rule.get("difficult"), "obscured": rule.get("obscured"), "move_through": rule.get("move_through"),
                         "does": " ".join(reading["lines"]), "reading": reading["lines"]})
        return {"schema": "TianxiaTabletopTerrains.v1", "terrains": rows, "ground": ground_catalog()}

    @app.get("/api/tabletop/conditions")
    def tabletop_conditions() -> dict[str, Any]:
        """What each condition does, for the table's hover (owner 2026-09-27; combat/condition_text.py)."""
        from combat.condition_text import all_conditions

        return {"schema": "TianxiaTabletopConditions.v1", "conditions": all_conditions()}

    @app.get("/api/tabletop/characters/{project_id}/token.png")
    def tabletop_token_image(project_id: str) -> FileResponse:
        path = _tabletop(lambda: tabletop.token_path(project_id))
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})

    @app.post("/api/tabletop/characters/{project_id}/token")
    def tabletop_token_save(project_id: str, body: TabletopTokenRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_token(project_id, body.data_base64, body.circle))

    @app.delete("/api/tabletop/characters/{project_id}/token")
    def tabletop_token_delete(project_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.delete_token(project_id))

    @app.post("/api/tabletop/characters/{project_id}/token/generate")
    def tabletop_token_generate(project_id: str, body: TabletopTokenGenerateRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.generate_token(project_id, body.look, body.seed, body.framing))

    @app.get("/api/tabletop/characters/{project_id}/picture.png")
    def tabletop_picture_image(project_id: str) -> FileResponse:
        path = _tabletop(lambda: tabletop.picture_path(project_id))
        return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})

    @app.post("/api/tabletop/characters/{project_id}/picture")
    def tabletop_picture_save(project_id: str, body: TabletopTokenRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_picture(project_id, body.data_base64))

    @app.delete("/api/tabletop/characters/{project_id}/picture")
    def tabletop_picture_delete(project_id: str) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.delete_picture(project_id))

    @app.post("/api/tabletop/characters/{project_id}/attunement")
    def tabletop_attunement(project_id: str, body: TabletopAttunementRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_attunement(project_id, body.attuned))

    @app.post("/api/tabletop/characters/{project_id}/equipment")
    def tabletop_equipment(project_id: str, body: TabletopEquipmentRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_left_behind(project_id, body.left_behind))

    @app.post("/api/tabletop/characters/{project_id}/name")
    def tabletop_character_name(project_id: str, body: TabletopNameRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_display_name(project_id, body.display_name))

    @app.post("/api/tabletop/characters/{project_id}/summons")
    def tabletop_character_summons(project_id: str, body: TabletopSummonsRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_summons(project_id, body.model_dump(mode="json")))

    @app.post("/api/tabletop/characters/{project_id}/powering")
    def tabletop_character_powering(project_id: str, body: TabletopPoweringRequest) -> dict[str, Any]:
        return _tabletop(lambda: tabletop.save_powering(project_id, body.model_dump(mode="json")))

    register_story_routes(app, settings=settings, tabletop=tabletop)

    def _warm_list_caches() -> None:
        # Fill the per-project list caches once at startup so the first visit to the
        # builder or Character Sheets after a restart is not a multi-minute wait.
        def fighters() -> None:
            # Brings every finished character up to the installed rules and loads what a fighter is compiled from.
            for row in combat.factory_characters():
                combat.factory_prefight_options(row["project_id"])

        for warm in (app.state.creation.warm, character_library, characters_list, fighters):
            try:
                warm()
            except Exception:  # noqa: BLE001 - a warm-up only; the request path reports real errors
                pass

    if os.environ.get("TIANXIA_WARM_LIST_CACHES") == "1":  # set by packaging/linux/run-factory.sh
        threading.Thread(target=_warm_list_caches, name="list-cache-warm", daemon=True).start()

    static_dir = settings.root_dir / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        return Response(status_code=204)

    # Starlette runs the last registered middleware first.
    app.middleware("http")(loopback_security)
    return app
