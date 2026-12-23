"""Drafts of characters not made yet, one small file each."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class Drafts:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def save(self, draft: dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / f"{draft['id']}.json").write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")

    def get(self, draft_id: str) -> dict[str, Any] | None:
        path = self.folder / f"{draft_id}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def delete(self, draft_id: str) -> None:
        (self.folder / f"{draft_id}.json").unlink(missing_ok=True)

    def list(self) -> list[dict[str, Any]]:
        """The newest first, with what a list of them shows."""
        rows = []
        for path in sorted(self.folder.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True):
            draft = json.loads(path.read_text(encoding="utf-8"))
            rows.append({"id": draft["id"], "name": draft.get("name") or "", "level": draft["level"], "idea": draft.get("idea") or "", "done": draft.get("done", 0), "of": draft.get("of", 1), "changed": path.stat().st_mtime})
        return rows
