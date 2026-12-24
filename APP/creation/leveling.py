"""The routes of the level-up page (static/level): one character's draft, its screens, advice, and the levels themselves."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body

from combat import table_advance
from story import models

from . import advice, climb
from .drafts import Drafts
from .sheet import summed

TOP = 20


class Leveling:
    def __init__(self, creation: Any) -> None:
        self.creation = creation
        self.drafts = Drafts(creation.state.settings.data_dir / "level_drafts")

    @property
    def table(self) -> Any:
        return self.creation.state.agent_seats.table

    def stand(self, project_id: str) -> dict[str, Any]:
        """The character as it is: its base, its growth record, and the sheet they make."""
        combat = self.table.combat
        return {"base": combat._factory_owner_sheet(project_id, apply_table=False), "saved": table_advance.normalized(self.table.buttons.get(project_id).get("advancement")),
                "sheet": combat._factory_owner_sheet(project_id)}

    def draft(self, project_id: str, sheet: dict[str, Any], level: int, choices: dict[str, list[str]]) -> dict[str, Any]:
        """A draft as the walk reads it, with what is remembered of how the character was made."""
        locks = self.creation.state.projects.get_project(project_id)["project"]["user_locks"]
        born = next((row["value"] for row in locks if row["field"] == "character_creation.draft"), {})
        return {"id": project_id, "from": table_advance.known(sheet)["cl"], "level": level, "choices": choices, "kept": [], "aspect": born.get("choices", {}).get("aspect"),
                "power": born.get("power", "heroic"), "idea": born.get("idea", ""), "story": born.get("story", {})}

    def look(self, project_id: str, level: int = 0, choices: dict[str, list[str]] | None = None, *, fill: bool = False) -> dict[str, Any]:
        """The screens up to this level. Without choices, the draft that was left, or else the next level."""
        now = self.stand(project_id)
        sheet, rules = now["sheet"], self.creation.rules()
        identity, start = sheet["identity"], table_advance.known(sheet)["cl"]
        kept = self.drafts.get(project_id) if choices is None else {"level": level, "choices": choices}
        if not kept or kept["level"] <= start:
            kept = {"level": start + 1, "choices": {}}
        who = {"id": project_id, "name": identity["display_name"], "from": start, "top": TOP, "ai": "ready" if models.ready(models.qwen()) else "asleep"}
        if start >= TOP:
            return {**who, "level": start}
        draft = self.draft(project_id, sheet, kept["level"], kept["choices"])
        if fill:
            draft = climb.fill(rules, sheet, draft)
        seen = climb.look(rules, now["base"], now["saved"], sheet, draft)
        if seen["choices"]:
            self.drafts.save({"id": project_id, "level": draft["level"], "choices": seen["choices"]})
        else:
            self.drafts.delete(project_id)
        return {**who, "level": draft["level"], **seen}

    def sheets(self, project_id: str, level: int, choices: dict[str, list[str]]) -> dict[str, Any]:
        """The numbers of the character before and after, as the table compiles them."""
        now, rules = self.stand(project_id), self.creation.rules()
        walk = climb.Climb(rules, now["sheet"], self.draft(project_id, now["sheet"], level, choices), quiet=True)
        after, _ = climb.climbed(rules, now["base"], now["saved"], walk, project_id)
        return {"before": summed(now["sheet"]), "after": summed(after)}

    def suggest(self, project_id: str, level: int, choices: dict[str, list[str]], slot: str) -> dict[str, Any]:
        sheet = self.table.combat._factory_owner_sheet(project_id)
        return advice.suggest(self.creation.rules(), sheet, self.draft(project_id, sheet, level, choices), slot)

    def rise(self, project_id: str, level: int, choices: dict[str, list[str]]) -> dict[str, int]:
        """The levels themselves. What is still open is chosen first."""
        rules, buttons = self.creation.rules(), self.table.buttons
        with buttons.transaction(project_id):
            now = self.stand(project_id)
            draft = climb.fill(rules, now["sheet"], self.draft(project_id, now["sheet"], level, choices))
            walk = climb.Climb(rules, now["sheet"], draft, quiet=True)
            buttons.save_advancement(project_id, climb.climbed(rules, now["base"], now["saved"], walk, project_id)[1])
        self.drafts.delete(project_id)
        return {"level": level}


def routes(leveling: Leveling) -> APIRouter:
    router = APIRouter(prefix="/api/tabletop/characters/{project_id}/advancement/leveling", tags=["leveling"])

    @router.post("/look")
    def look(project_id: str, level: int = Body(0), choices: dict[str, list[str]] | None = Body(None)) -> dict[str, Any]:
        return leveling.look(project_id, level, choices)

    @router.post("/fill")
    def fill(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...)) -> dict[str, Any]:
        return leveling.look(project_id, level, choices, fill=True)

    @router.post("/suggest")
    def suggest(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...), slot: str = Body(...)) -> dict[str, Any]:
        return leveling.suggest(project_id, level, choices, slot)

    @router.post("/sheets")
    def sheets(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...)) -> dict[str, Any]:
        return leveling.sheets(project_id, level, choices)

    @router.post("/rise")
    def rise(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...)) -> dict[str, int]:
        return leveling.rise(project_id, level, choices)

    return router
