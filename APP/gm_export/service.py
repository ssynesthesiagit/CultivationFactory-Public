from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from app.core import Database, FoundryError, sha256_file
from character_sheet.service import CharacterSheetService
from portable_character.service import PortableCharacterPackageService


def _safe_stem(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "character").strip()).strip("._-")
    return cleaned[:96] or "character"


class GMCharacterExportService:
    def __init__(self, db: Database):
        self.db = db
        self.sheets = CharacterSheetService(db)
        self.portable = PortableCharacterPackageService(db)

    def status(self, project_id: str) -> dict[str, Any]:
        sheet = self.sheets.sheet(project_id, compact=True)
        available = sheet["gm_export"]["available"]
        status = {
            "project_id": project_id, "available": available, "label": sheet["gm_export"]["label"],
            "blockers": sheet["gm_export"]["blockers"], "sheet_build_status": sheet["build_status"],
        }
        if available:
            verified = self.portable.verified_status(project_id)
            status["combat"] = verified.get("combat", "NOT_ATTEMPTED")
            status["verified_package"] = {"path": verified["package_path"], "sha256": verified["package_sha256"]}
        return status

    def export(self, project_id: str, *, filename: str | None = None) -> dict[str, Any]:
        status = self.status(project_id)
        if not status["available"]:
            raise FoundryError("GM_CHARACTER_EXPORT_NOT_READY", "This character is not ready to be saved as a character file.", details=status, status_code=409)
        sheet = self.sheets.sheet(project_id, compact=True)
        output_name = filename or f"{_safe_stem(sheet['name'])}_{_safe_stem(project_id)}.zip"
        if Path(output_name).name != output_name or not output_name.lower().endswith(".zip"):
            raise FoundryError("GM_CHARACTER_EXPORT_FILENAME_INVALID", "Use a plain .zip filename.")
        export_dir = self.db.settings.exports_dir / "CharacterBuilder" / "Character_Files"
        export_dir.mkdir(parents=True, exist_ok=True)
        target = export_dir / output_name
        source = Path(status["verified_package"]["path"]).resolve()
        audit = self.portable.audit(source)
        shutil.copy2(source, target)
        return {
            "exported": True, "project_id": project_id, "path": str(target.resolve()), "filename": target.name,
            "sha256": sha256_file(target), "bytes": target.stat().st_size,
            "entry_count": audit["entry_count"], "checksum_count": audit["checksum_count"],
            "combat": "NOT_ATTEMPTED",
            "owner_message": "Character file saved.",
        }
