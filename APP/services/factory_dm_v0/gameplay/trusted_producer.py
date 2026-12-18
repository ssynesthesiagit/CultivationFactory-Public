"""Audit exact package bytes with the running installation's level-0 producer."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any


_APP_ROOT = Path(__file__).resolve().parents[3]


LEVEL0_AUTHORITY_MEMBER = "Mortal_Level0_Authority.json"
LEVEL0_SCHEMA = "TianxiaFoundry.MortalLevel0Export.v1"
PORTABLE_SCHEMA = "TianxiaFoundry.PortableCharacterPackage.v1"
LEVEL0_SOURCE_ID = "PHB"
LEVEL0_SOURCE_SHA256 = "f2bb2eeba55a4b8b8630e02fbcb35d21ac80d2efb7ad4a9e91642522f82d7fe7"
LEVEL0_SOURCE_LOCATOR = "Cultivator's Handbook v0.7 lines 324-345"
AUTHORITY_PACK_PATH = "catalog/typed_authority/C1A_Canonical_Typed_Authority_Pack_v1.json"


class TrustedProducerError(ValueError):
    def __init__(self, code: str, **details: Any) -> None:
        self.code = code
        self.details = details
        message = code if not details else f"{code}: {json.dumps(details, sort_keys=True, default=str)}"
        super().__init__(message)


def _require(condition: bool, code: str, **details: Any) -> None:
    if not condition:
        raise TrustedProducerError(code, **details)


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _fresh_audit(path: Path) -> dict[str, Any]:
    """Run the producer audit in a clean interpreter namespace."""

    worker = (
        "import json, sys, tempfile, zipfile\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[2])\n"
        "from portable_character.service import PortableCharacterPackageService\n"
        "from portable_character.level0 import build_mortal_level0_package, validate_mortal_level0_starter\n"
        "package = Path(sys.argv[1])\n"
        "report = PortableCharacterPackageService.audit(package)\n"
        "semantic = {'valid': False}\n"
        "try:\n"
        "    with zipfile.ZipFile(package) as zf:\n"
        "        authority = json.loads(zf.read('Mortal_Level0_Authority.json'))\n"
        "    identity = authority['identity']\n"
        "    raw_base = authority['base_abilities']\n"
        "    ordered_base = {name: raw_base[name] for name in ('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA')}\n"
        "    background = authority['background_record']['canonical_record_id']\n"
        "    origin = authority['origin_record']['canonical_record_id']\n"
        "    validate_mortal_level0_starter(name=identity['display_name'], base_abilities=ordered_base, background_ability=authority['background_ability'], background_id=background, origin_insight_id=origin)\n"
        "    with tempfile.TemporaryDirectory(prefix='level0-semantic-') as temp:\n"
        "        derived_path = Path(temp) / 'derived.zip'\n"
        "        build_mortal_level0_package(derived_path, character_id=authority['character_id'], display_name=identity['display_name'], base_abilities=ordered_base, background_ability=authority['background_ability'])\n"
        "        with zipfile.ZipFile(derived_path) as zf:\n"
        "            derived_authority = json.loads(zf.read('Mortal_Level0_Authority.json'))\n"
        "    semantic = {'valid': True, 'derived_authority': derived_authority}\n"
        "except Exception as exc:\n"
        "    semantic = {'valid': False, 'error_code': getattr(exc, 'code', None) or exc.__class__.__name__, 'error': str(exc)[:500]}\n"
        "report['level0_semantics'] = semantic\n"
        "print(json.dumps(report, sort_keys=True, separators=(',', ':'), default=str))\n"
    )
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", worker, str(path), str(_APP_ROOT)],
        cwd=str(_APP_ROOT), env=env, capture_output=True, text=True, check=False,
    )
    _require(result.returncode == 0, "PRODUCER_AUDIT_WORKER_FAILED", stderr=result.stderr[-2000:])
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise TrustedProducerError("PRODUCER_AUDIT_WORKER_OUTPUT_INVALID") from exc
    _require(isinstance(report, dict), "PRODUCER_AUDIT_WORKER_OUTPUT_INVALID")
    return report


def _json_member(zf: zipfile.ZipFile, name: str) -> dict[str, Any]:
    try:
        value = json.loads(zf.read(name))
    except (KeyError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise TrustedProducerError("LEVEL0_PACKAGE_MEMBER_INVALID", member=name) from exc
    _require(isinstance(value, dict), "LEVEL0_PACKAGE_MEMBER_INVALID", member=name)
    return value


def _assert_semantics(
    *,
    report: dict[str, Any],
    authority: dict[str, Any],
    manifest: dict[str, Any],
    model: dict[str, Any],
    owner_sheet: dict[str, Any],
) -> str:
    semantic = report.get("level0_semantics") if isinstance(report, dict) else None
    _require(isinstance(semantic, dict) and semantic.get("valid") is True,
             "LEVEL0_CREATOR_SEMANTICS_INVALID",
             error_code=(semantic or {}).get("error_code"),
             error=(semantic or {}).get("error"))
    derived_authority = semantic.get("derived_authority")
    _require(isinstance(derived_authority, dict), "LEVEL0_CREATOR_DERIVED_AUTHORITY_MISSING")
    _require(
        set(authority) == set(derived_authority),
        "LEVEL0_AUTHORITY_FIELDS_UNSUPPORTED",
        missing=sorted(set(derived_authority) - set(authority)),
        extra=sorted(set(authority) - set(derived_authority)),
    )
    _require(authority == derived_authority, "LEVEL0_DERIVED_AUTHORITY_MISMATCH")
    _require(authority.get("schema") == LEVEL0_SCHEMA, "LEVEL0_AUTHORITY_SCHEMA_UNSUPPORTED")
    _require(manifest.get("schema_version") == PORTABLE_SCHEMA, "PORTABLE_PACKAGE_SCHEMA_UNSUPPORTED")
    _require(manifest.get("build_profile") == "MORTAL_LEVEL0_SOURCE_VALIDATED", "LEVEL0_BUILD_PROFILE_MISSING")
    _require(
        manifest.get("level0_authority") == {
            "path": LEVEL0_AUTHORITY_MEMBER,
            "schema": LEVEL0_SCHEMA,
            "authoritative": True,
        },
        "LEVEL0_AUTHORITY_BINDING_INVALID",
    )
    _require(
        manifest.get("source_producer") == {
            "id": "TianxiaFoundry.MortalLevel0PackageService",
            "route": "completed_level0_mortal",
        },
        "LEVEL0_PRODUCER_BINDING_INVALID",
    )
    _require(authority.get("exporter") == {"id": "TianxiaFoundry.MortalLevel0PackageService", "version": 1}, "LEVEL0_EXPORTER_BINDING_INVALID")
    ident = authority.get("identity")
    stage = authority.get("stage")
    _require(isinstance(ident, dict) and ident.get("cultivation_level") == 0, "LEVEL0_IDENTITY_INVALID")
    _require(stage == {"level": 0, "route": "sect_trial_pending", "state": "completed_level0"}, "LEVEL0_STAGE_INVALID")
    _require(authority.get("binding") == {"faction_id": "party", "location_id": "mortal-start"}, "LEVEL0_BINDING_INVALID")
    abilities = authority.get("abilities")
    _require(isinstance(abilities, dict) and set(abilities) == {"STR", "DEX", "CON", "INT", "WIS", "CHA"}, "LEVEL0_ABILITIES_INVALID")
    _require(all(type(value) is int and 1 <= value <= 30 for value in abilities.values()), "LEVEL0_ABILITIES_INVALID")
    hp = authority.get("hp")
    _require(isinstance(hp, dict) and hp.get("formula") == "6 + CON modifier", "LEVEL0_HP_FORMULA_INVALID")
    _require(hp.get("current") == hp.get("maximum") == max(1, 6 + ((abilities["CON"] - 10) // 2)), "LEVEL0_HP_INVALID")
    die = authority.get("hit_dice")
    _require(die == {"sides": 6, "maximum": 1, "remaining": 1}, "LEVEL0_HIT_DICE_INVALID")
    _require(authority.get("speed") == {"walking_ft": 30}, "LEVEL0_SPEED_INVALID")
    paths = authority.get("paths")
    _require(isinstance(paths, dict), "LEVEL0_PATHS_INVALID")
    _require(paths.get("selected") == [] and paths.get("pools") == [] and paths.get("cultivation_permissions") == [], "LEVEL0_PATHS_ACTIVE")
    _require(isinstance(paths.get("attainment"), dict) and set(paths["attainment"]) == {
        "tianxia.path.body_refining", "tianxia.path.qi_cultivation", "tianxia.path.spirit_awakening",
    } and all(value == 0 for value in paths["attainment"].values()), "LEVEL0_PATH_ATTAINMENT_INVALID")
    background = authority.get("background_record")
    origin = authority.get("origin_record")
    _require(isinstance(background, dict) and background.get("canonical_record_id") == "tianxia.background.abandoned_orphan", "LEVEL0_BACKGROUND_INVALID")
    _require(isinstance(origin, dict) and origin.get("canonical_record_id") == "tianxia.origin_insight.street_hardened", "LEVEL0_ORIGIN_INVALID")
    _require(authority.get("source") == {
        "source_id": LEVEL0_SOURCE_ID,
        "source_hash": LEVEL0_SOURCE_SHA256,
        "locator": LEVEL0_SOURCE_LOCATOR,
    }, "LEVEL0_SOURCE_INVALID")
    _require(authority.get("authority_pack", {}).get("path") == AUTHORITY_PACK_PATH, "LEVEL0_AUTHORITY_PACK_INVALID")
    pack_path = _APP_ROOT / AUTHORITY_PACK_PATH
    _require(pack_path.is_file() and not pack_path.is_symlink(), "LEVEL0_AUTHORITY_PACK_MISSING", path=str(pack_path))
    pack_hash = _sha256_bytes(pack_path.read_bytes())
    _require(pack_hash == authority["authority_pack"]["sha256"], "LEVEL0_AUTHORITY_PACK_HASH_MISMATCH")
    for field in ("identity", "stage", "abilities", "hp", "hit_dice", "speed", "paths", "background_origin"):
        if field in model and field in authority:
            expected = authority[field]
            if field == "background_origin":
                expected = {"background_id": background["canonical_record_id"], "origin_insight_ids": [origin["canonical_record_id"]], "exceptions": []}
            _require(model[field] == expected, "LEVEL0_MODEL_AUTHORITY_MISMATCH", field=field)
    _require(owner_sheet.get("identity") == ident and owner_sheet.get("stage") == stage, "LEVEL0_OWNER_SHEET_MISMATCH")
    return pack_hash


def audit_exact_package(package_path: str | Path) -> dict[str, Any]:
    """Run the installed producer audit against one stable package byte sequence."""

    path = Path(package_path).resolve()
    _require(path.is_file() and not path.is_symlink(), "PORTABLE_EXPORT_PATH_INVALID", path=str(path))
    before = path.stat()
    package_bytes = path.read_bytes()
    after = path.stat()
    _require((before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns), "PORTABLE_EXPORT_CHANGED_DURING_READ")
    package_sha256 = _sha256_bytes(package_bytes)
    report = _fresh_audit(path)
    _require(report.get("valid") is True, "PORTABLE_EXPORT_AUDIT_FAILED")
    _require(report.get("sha256") == package_sha256, "PORTABLE_EXPORT_AUDIT_HASH_MISMATCH")
    _require(report.get("checksum_manifest", {}).get("coverage_status") == "EXACT", "PORTABLE_EXPORT_CHECKSUM_COVERAGE_INVALID")
    with zipfile.ZipFile(io.BytesIO(package_bytes)) as zf:
        authority = _json_member(zf, LEVEL0_AUTHORITY_MEMBER)
        manifest = _json_member(zf, "PACKAGE_MANIFEST.json")
        model = _json_member(zf, "Tianxia_GM_Character_Model_v2.json")
        owner_sheet = _json_member(zf, "Tianxia_Owner_Character_Sheet_v1.json")
    authority_pack_sha256 = _assert_semantics(
        report=report,
        authority=authority,
        manifest=manifest,
        model=model,
        owner_sheet=owner_sheet,
    )
    final = path.stat()
    _require((final.st_ino, final.st_size, final.st_mtime_ns) == (before.st_ino, before.st_size, before.st_mtime_ns), "PORTABLE_EXPORT_CHANGED_AFTER_AUDIT")
    return {
        "package_bytes": package_bytes,
        "package_sha256": package_sha256,
        "audit": report,
        "manifest": manifest,
        "authority": authority,
        "authority_pack_sha256": authority_pack_sha256,
    }


def audit_exact_package_bytes(package_bytes: bytes) -> dict[str, Any]:
    """Re-audit persisted package bytes through the isolated producer worker."""

    _require(isinstance(package_bytes, bytes) and package_bytes, "PORTABLE_EXPORT_BYTES_REQUIRED")
    with tempfile.TemporaryDirectory(prefix="gameplay-portable-audit-") as temp:
        path = Path(temp) / "package.zip"
        path.write_bytes(package_bytes)
        result = audit_exact_package(path)
        _require(result["package_sha256"] == _sha256_bytes(package_bytes), "PORTABLE_EXPORT_BYTES_HASH_MISMATCH")
        return result
