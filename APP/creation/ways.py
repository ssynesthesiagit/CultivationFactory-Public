"""The cultivation journal of a character, as it is kept: the Aspects, versions of Aspects and arts that somebody has shown it, that it has read of, or that it has seen in a fight and worked out.

Gaining levels (climb.py) offers these and no others besides the arts of the Aspects it knows. The character sheet shows it (journal.py); what a character of the Story comes across, the Story writes down.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .drafts import Drafts

CLOSED = {"witnessed": "Seen in a fight", "heard": "Only heard of"}  # they know that it exists, and could not learn it
HOW = {"taught": "Shown by a teacher", "read": "Read in a manual", "slip": "From a jade slip", "mural": "From an old inscription", "core": "From the core of a beast",
       "site": "Understood in a place of power", "seen": "Worked out from a fight", **CLOSED}


class Ways:
    def __init__(self, folder: Path) -> None:
        self.kept = Drafts(folder)

    def _page(self, project_id: str) -> dict[str, Any]:
        return self.kept.get(project_id) or {"id": project_id, "ways": {}}

    def of(self, project_id: str) -> dict[str, dict[str, str]]:
        """By Aspect, version or art: how they came across it, and from whom or where."""
        return self._page(project_id)["ways"]

    def open(self, project_id: str) -> set[str]:
        """What they could learn."""
        return {key for key, row in self.of(project_id).items() if row["how"] not in CLOSED}

    def taught(self, project_id: str) -> set[str]:
        return {key for key, row in self.of(project_id).items() if row["how"] == "taught"}

    def write(self, project_id: str, key: str, how: str, source: str = "") -> None:
        self.kept.save({**self._page(project_id), "ways": {**self.of(project_id), key: {"how": how, "from": source}}})

    def strike(self, project_id: str, key: str) -> None:
        self.kept.save({**self._page(project_id), "ways": {each: row for each, row in self.of(project_id).items() if each != key}})

    def fight(self, project_id: str) -> dict[str, Any]:
        """The last fight on the board that has been read into the journal, and what of it can still be worked out."""
        return self._page(project_id).get("fight", {"match": "", "of": {}})

    def fought(self, project_id: str, match: str, of: dict[str, dict[str, Any]]) -> None:
        self.kept.save({**self._page(project_id), "fight": {"match": match, "of": of}})
