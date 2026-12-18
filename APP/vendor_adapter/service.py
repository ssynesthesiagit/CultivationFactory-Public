"""Repo Factory adapter.

The pre-Bible Factory zip is gone. The adapter now points at the plain
source the zip used to supply, shipped in the repo under
``APP/factory_authoring/final_compiler/`` (validators, schemas, tools and
the v2 compiler). ``factory_root`` in the status/config dicts is the app
root (``APP/``); the plain-source home hangs off it as
``factory_authoring/final_compiler``.
"""

from __future__ import annotations

import importlib.util
import json
import time
import uuid
from pathlib import Path
from typing import Any

from app.core import (
    FACTORY_VERSION,
    Database,
    FoundryError,
    canonical_json,
    resolve_stored_data_path,
    stored_data_path,
    utcnow,
)

REQUIRED_ENTRYPOINTS = [
    "compile_character_v2.py",
    "validators/validate_item_integration_p2e.py",
    "validators/validate_semantic_requirements.py",
    "tools/seal_character_zip.py",
    "tools/run_command5.py",
    "tools/run_command6.py",
    "schemas/character_master_ledger.schema.json",
    "schemas/gm_character_view_model.schema.json",
]


def repo_factory_home(app_root: Path) -> Path:
    """The plain-source home under an app root."""
    return Path(app_root) / "factory_authoring" / "final_compiler"


class FactoryAdapter:
    def __init__(self, db: Database):
        self.db = db

    @property
    def config_path(self) -> Path:
        return self.db.settings.vendor_dir / "factory_adapter.json"

    @property
    def _home(self) -> Path:
        return repo_factory_home(self.db.settings.root_dir)

    def configure(self) -> dict[str, Any]:
        home = self._home
        missing = [rel for rel in REQUIRED_ENTRYPOINTS if not (home / rel).exists()]
        if missing:
            raise FoundryError("FACTORY_ENTRYPOINT_MISSING", "The repo Factory home is missing required entrypoints.", details={"missing": missing})
        root = self.db.settings.root_dir
        config = {
            "schema_version": "TianxiaFoundry.FactoryAdapter.v1",
            "factory_version": FACTORY_VERSION,
            "factory_root": stored_data_path(root, self.db.settings.data_dir),
            "configured_at": utcnow(),
            "required_entrypoints": REQUIRED_ENTRYPOINTS,
        }
        self.config_path.write_text(canonical_json(config), encoding="utf-8")
        return {**config, "factory_root": str(root)}

    def status(self) -> dict[str, Any]:
        if not self.config_path.exists():
            return {
                "configured": False,
                "factory_version": FACTORY_VERSION,
                "factory_root": str(self.db.settings.root_dir),
                "health": "NOT_CONFIGURED",
            }
        config = json.loads(self.config_path.read_text(encoding="utf-8"))
        data_dir = self.db.settings.data_dir
        if isinstance(config.get("factory_root"), str) and config["factory_root"]:
            config = {**config, "factory_root": str(resolve_stored_data_path(config["factory_root"], data_dir))}
        root = Path(config["factory_root"])
        home = repo_factory_home(root)
        issues = []
        if not root.exists():
            issues.append("factory root missing")
        for rel in REQUIRED_ENTRYPOINTS:
            if not (home / rel).exists():
                issues.append(f"missing entrypoint: {rel}")
        return {
            "configured": True,
            **config,
            "health": "READY" if not issues else "INVALID",
            "issues": issues,
        }

    def health_check(self, timeout_seconds: int = 90) -> dict[str, Any]:
        # ``timeout_seconds`` is kept for the old call signature; the check is
        # in-process (import validators, parse schemas) and has no subprocess
        # to time out.
        del timeout_seconds
        status = self.status()
        if not status.get("configured") or status.get("health") != "READY":
            raise FoundryError("FACTORY_ADAPTER_NOT_READY", "Configure the repo Factory home before running the health check.", details=status)
        home = repo_factory_home(Path(status["factory_root"]))
        run_id = str(uuid.uuid4())
        run_dir = self.db.settings.logs_dir / "vendor" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        stdout_path = run_dir / "stdout.log"
        stderr_path = run_dir / "stderr.log"
        started = utcnow()
        start_monotonic = time.monotonic()
        validators: list[str] = []
        errors: list[str] = []
        schemas_parsed = 0
        exit_code = 0
        try:
            for path in sorted((home / "validators").glob("validate_*.py")):
                spec = importlib.util.spec_from_file_location(f"tianxia_repo_validator_{path.stem}", path)
                if not spec or not spec.loader:
                    raise FoundryError("VALIDATOR_LOAD_FAILED", "Could not load a repo validator module.", details={"validator": str(path)})
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                validators.append(path.name)
            for path in sorted((home / "schemas").glob("*.json")):
                json.loads(path.read_text(encoding="utf-8"))
                schemas_parsed += 1
        except Exception as exc:  # noqa: BLE001 - reported as the health verdict below
            exit_code = 1
            errors.append(str(exc))
        duration_ms = int((time.monotonic() - start_monotonic) * 1000)
        stdout_path.write_text(
            "".join(f"validator imported: {name}\n" for name in validators) + f"schemas parsed: {schemas_parsed}\n",
            encoding="utf-8",
        )
        stderr_path.write_text("".join(f"error: {error}\n" for error in errors), encoding="utf-8")
        verdict = "PASS" if exit_code == 0 else "FAIL"
        details = {
            "factory_version": FACTORY_VERSION,
            "repo_factory_home": str(home),
            "validators_imported": validators,
            "schemas_parsed": schemas_parsed,
            "errors": errors,
            "capability_boundary": "HEALTH_CHECK_ONLY_REPO_VALIDATOR_IMPORT_AND_SCHEMA_PARSE",
        }
        ended = utcnow()
        command = ["repo-validators+schemas", str(home)]
        with self.db.connection() as conn:
            conn.execute(
                """INSERT INTO vendor_runs(run_id,operation,started_at,ended_at,duration_ms,exit_code,command_json,
                stdout_path,stderr_path,verdict,details_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    run_id,
                    "repo_validator_schema_health_check",
                    started,
                    ended,
                    duration_ms,
                    exit_code,
                    canonical_json(command),
                    stored_data_path(stdout_path, self.db.settings.data_dir),
                    stored_data_path(stderr_path, self.db.settings.data_dir),
                    verdict,
                    canonical_json(details),
                ),
            )
        return {
            "run_id": run_id,
            "verdict": verdict,
            "exit_code": exit_code,
            "duration_ms": duration_ms,
            "stdout_path": str(stdout_path),
            "stderr_path": str(stderr_path),
            "details": details,
        }

    def recent_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            rows = conn.execute("SELECT * FROM vendor_runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
            result = []
            for row in rows:
                item = dict(row)
                for key in ("stdout_path", "stderr_path"):
                    if isinstance(item.get(key), str) and item[key]:
                        item[key] = str(resolve_stored_data_path(item[key], self.db.settings.data_dir))
                item["command"] = json.loads(item.pop("command_json"))
                item["details"] = json.loads(item.pop("details_json"))
                result.append(item)
            return result
