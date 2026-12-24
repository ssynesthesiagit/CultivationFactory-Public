from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.routing import APIRoute

from combat import fight_stream
from combat.ai_thinking import thinking

logger = logging.getLogger(__name__)

from app.core import (
    APP_STATUS,
    APP_VERSION,
    Database,
    FoundryError,
    Settings,
    configure_timing_logger,
    resolve_inside,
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
    CanonicalCreatorProjectionRequest,
    FoundationHandoffPrepareRequest,
    PackageRequest,
    PackageChallengeRequest,
    PackStateRequest,
    PackStateChallengeRequest,
    CombatFactoryLineupRequest,
    CombatFactoryMatchRequest,
    OwnerItemSpecRequest,
    OwnerItemChoicesRequest,
    CustomItemsImportRequest,
    CombatControllerModeRequest,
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
from character_sheet.service import CharacterSheetService
from content_packs.service import ContentPackManager
from project_store.service import ProjectStore
from contracts.registry import SchemaRegistry
from security.local_identity import BoundPrincipalProvider, PrincipalProvider, ProcessPrincipalProvider
from ai_provider.service import AIProviderService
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


_LOOPBACK_ORIGIN_HOSTS = {"127.0.0.1", "::1", "localhost", "testserver"}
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
    schema_registry = SchemaRegistry(settings.root_dir)
    character_sheets = CharacterSheetService(db)
    character_sheets.take_from_old_packages()
    ai_provider = AIProviderService(db, transport=ai_transport, secret_store=ai_secret_store)
    combat = CombatService(settings.root_dir, settings.data_dir, ai_provider=ai_provider, authority=non_aspect_authority,
                           refresh_character=character_sheets.refresh)
    product_readiness = ProductReadinessService(db)
    session_token = secrets.token_urlsafe(32)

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
    app.state.schema_registry = schema_registry
    app.state.character_sheets = character_sheets
    app.state.ai_provider = ai_provider
    app.state.combat = combat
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
            "catalog_ready": int(readiness["catalog"].get("record_count") or 0) > 0,
            "canonical_catalog_ready": readiness.get("canonical_catalog_authority", {}).get("ready", False),
            "character_creation_ready": readiness["character_creation"]["ready"],
            "portable_import_ready": readiness["portable_import"]["ready"],
            "native_windows_status": NATIVE_WINDOWS_STATUS,
            "blocking_reasons": readiness["blocking_reasons"],
            "readiness": readiness,
        }

    @app.get("/api/version")
    def version() -> dict[str, Any]:
        return {"foundry_version": APP_VERSION}

    @app.get("/api/character-library")
    def character_library() -> list[dict[str, Any]]:
        """Finished characters first, the latest changed on top, then the ones never finished."""
        archived = character_library_archives.archived_project_ids()
        finished = {row["project_id"]: row for row in combat.factory_characters()}
        cards = []
        for project in projects.list_projects():
            made = finished.get(project["project_id"])
            if project["project_id"] not in archived:
                cards.append({
                    "project_id": project["project_id"], "has_sheet": made is not None,
                    "name": made["display_name"] if made else project["working_name"] or project["project_id"],
                    "path": made and (made["path_summary"] or " · ".join(filter(None, (made["path"], made["subpath"])))),
                    "level": made and made["cultivation_level"],
                    "updated_at": made["edited_at"] if made else project["updated_at"],
                })
        cards.sort(key=lambda card: (card["has_sheet"], card["updated_at"]), reverse=True)
        return cards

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
                "has_sheet": character_sheets.path(archived["project_id"]).is_file(),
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

    @app.get("/api/characters/{project_id}/file")
    def character_file(project_id: str) -> Response:
        """The whole character as one file, to keep or to bring into another copy of the game."""
        name = combat._factory_installed_sheet(project_id)["identity"]["display_name"]
        return Response(projects.export_project(project_id), media_type="application/zip",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}.zip"})

    @app.post("/api/characters/import")
    async def character_import(request: Request) -> dict[str, Any]:
        package = io.BytesIO(await request.body())

        def bring_in() -> dict[str, Any]:
            imported = projects.import_project(package)
            character_sheets.make(imported["project_id"])
            return imported
        return await run_in_threadpool(bring_in)

    @app.get("/api/system/status")
    def system_status() -> dict[str, Any]:
        with db.connection() as conn:
            recent_errors = [dict(r) for r in conn.execute("SELECT created_at,code,message FROM recent_errors ORDER BY error_id DESC LIMIT 10")]
        readiness = product_readiness.report()
        return {
            "health": health(),
            "readiness": readiness,
            "build": readiness["build"],
            "project_store": readiness["project_store"],
            "producer_corpus": readiness["producer_corpus"],
            "catalog": readiness["catalog"],
            "canonical_catalog_authority": readiness.get("canonical_catalog_authority"),
            "native_windows": readiness["native_windows"],
            "ai_provider": ai_provider.status(),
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

        for warm in (app.state.creation.warm, character_library, fighters):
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
