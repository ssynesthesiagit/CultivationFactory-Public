"""The routes of the level-up page (static/level): one character's draft, its screens, advice, and the levels themselves."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body

import path_keys
from combat import table_advance
from combat.realm_bands import TOP
from story import models

from . import advice, climb, tide
from .drafts import Drafts
from .sheet import summed
from .ways import Ways

Made = dict[str, list[dict[str, Any]]] | None  # the arts it makes itself, by kind


class Leveling:
    def __init__(self, creation: Any, story: bool = False) -> None:
        self.creation, self.story = creation, story  # in the Story somebody learns only what they have come across; at the table, anything
        self.drafts = Drafts(creation.state.settings.data_dir / "level_drafts")
        self.ways = Ways(creation.state.settings.data_dir / "ways")

    @property
    def table(self) -> Any:
        return self.creation.state.agent_seats.table

    def stand(self, project_id: str) -> dict[str, Any]:
        """The character as it is: its base, its growth record, the sheet they make, and what it has come across of the Dao."""
        combat = self.table.combat
        return {"base": combat._factory_owner_sheet(project_id, apply_table=False), "saved": table_advance.normalized(self.table.buttons.get(project_id).get("advancement")),
                "sheet": combat._factory_owner_sheet(project_id), "ways": self.ways.open(project_id), "taught": self.ways.taught(project_id), "story": self.story}

    def draft(self, project_id: str, sheet: dict[str, Any], level: int, choices: dict[str, list[str]], designs: Made = None) -> dict[str, Any]:
        """A draft as the walk reads it, with what is remembered of how the character was made."""
        locks = self.creation.state.projects.get_project(project_id)["project"]["user_locks"]
        start, fires = table_advance.known(sheet)["cl"], climb.fires(sheet)
        if fires:
            level = max(start, fires[climb.fed(sheet, choices)])
        born = next((row["value"] for row in locks if row["field"] == "character_creation.draft"), {})
        return {"id": project_id, "from": start, "level": level, "choices": choices, "designs": designs or {}, "motif": (born.get("designs") or {}).get("motif", ""), "kept": [], "aspect": born.get("choices", {}).get("aspect"),
                "power": born.get("power", "heroic"), "idea": born.get("idea", ""), "story": born.get("story", {})}

    def walk(self, project_id: str, level: int, choices: dict[str, list[str]], designs: Made = None, dice: Any = None, *, quiet: bool = False) -> climb.Climb:
        """The way up to this level, with these choices on it."""
        now = self.stand(project_id)
        return climb.Climb(self.creation.rules(), now, self.draft(project_id, now["sheet"], level, choices, designs), dice, quiet=quiet)

    def look(self, project_id: str, level: int = 0, choices: dict[str, list[str]] | None = None, designs: Made = None, *, fill: bool = False) -> dict[str, Any]:
        """The screens up to this level. Without choices, the draft that was left, or else the next level."""
        now = self.stand(project_id)
        sheet, rules = now["sheet"], self.creation.rules()
        identity, start = sheet["identity"], table_advance.known(sheet)["cl"]
        fires = climb.fires(sheet)
        kept = self.drafts.get(project_id) if choices is None else {"level": level, "choices": choices, "designs": designs}
        if not kept or not fires and kept["level"] <= start:
            kept = {"level": start + 1, "choices": {}}
        who = {"id": project_id, "name": identity["display_name"], "from": start, "top": TOP, "ai": "ready" if models.ready(self.creation.writer()) else "asleep"}
        if tide.holds(sheet) or start >= TOP and not fires:
            return {**who, "level": start, "top": start}
        draft = self.draft(project_id, sheet, kept["level"], kept["choices"], kept.get("designs"))
        if fill:
            draft = climb.fill(rules, now, draft)
        seen = climb.look(rules, now, draft)
        if seen["choices"] or seen["designs"]:
            self.drafts.save({"id": project_id, "level": draft["level"], "choices": seen["choices"], "designs": seen["designs"]})
        else:
            self.drafts.delete(project_id)
        if fires:  # the page counts the levels of the Path that grows, one at a time
            path_id = climb.fed(sheet, seen["choices"])
            level = fires[path_id]
            return {**who, "name": f"{who['name']} · {path_keys.path_name(path_id)}", "from": level - 1, "level": level, "top": level, **seen}
        return {**who, "level": draft["level"], **seen}

    def sheets(self, project_id: str, level: int, choices: dict[str, list[str]], designs: Made = None) -> dict[str, Any]:
        """The numbers of the character before and after, as the table compiles them."""
        walk = self.walk(project_id, level, choices, designs, quiet=True)
        after, _ = climb.climbed(walk.rules, walk.now, walk)
        return {"before": summed(walk.sheet), "after": summed(after)}

    def suggest(self, project_id: str, level: int, choices: dict[str, list[str]], slot: str, designs: Made = None) -> dict[str, Any]:
        now = self.stand(project_id)
        return advice.suggest(self.creation.rules(), now, self.draft(project_id, now["sheet"], level, choices, designs), slot, self.creation.writer())

    def build(self, kind: str, project_id: str, level: int, choices: dict[str, list[str]], designs: Made, design: dict[str, Any] | None, job: str) -> dict[str, Any]:
        """The builder of Forged Techniques or Immortal Arts for the character with its new levels."""
        walk = self.walk(project_id, level, choices, designs, quiet=True)
        return (walk.smith() if kind == "forged" else walk.workshop()).answer(design, job=job, have=walk.have_made(kind))

    def rise(self, project_id: str, level: int, choices: dict[str, list[str]], designs: Made = None) -> dict[str, int]:
        """The levels themselves. What is still open is chosen first."""
        rules, buttons = self.creation.rules(), self.table.buttons
        with buttons.transaction(project_id):
            now = self.stand(project_id)
            draft = climb.fill(rules, now, self.draft(project_id, now["sheet"], level, choices, designs))
            walk = climb.Climb(rules, now, draft, quiet=True)
            buttons.save_advancement(project_id, climb.climbed(rules, now, walk)[1])
        self.drafts.delete(project_id)
        return {"level": walk.level}


def routes(leveling: Leveling) -> APIRouter:
    router = APIRouter(prefix="/api/tabletop/characters/{project_id}/advancement/leveling", tags=["leveling"])

    @router.post("/look")
    def look(project_id: str, level: int = Body(0), choices: dict[str, list[str]] | None = Body(None), designs: Made = Body(None)) -> dict[str, Any]:
        return leveling.look(project_id, level, choices, designs)

    @router.post("/fill")
    def fill(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...), designs: Made = Body(None)) -> dict[str, Any]:
        return leveling.look(project_id, level, choices, designs, fill=True)

    @router.post("/suggest")
    def suggest(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...), slot: str = Body(...), designs: Made = Body(None)) -> dict[str, Any]:
        return leveling.suggest(project_id, level, choices, slot, designs)

    @router.post("/joined")
    def joined(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...), designs: Made = Body(None),
               design: dict[str, Any] | None = Body(None), job: str = Body("")) -> dict[str, Any]:
        walk = leveling.walk(project_id, level, choices, designs, quiet=True)
        return walk.joined().answer(design, job=job, have=[*walk.sheet["path_and_subpath"].get("joined_moves", []), *walk.draft["designs"].get("joined", [])])

    @router.post("/forge")
    def forge(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...), designs: Made = Body(None),
              design: dict[str, Any] | None = Body(None), job: str = Body("")) -> dict[str, Any]:
        return leveling.build("forged", project_id, level, choices, designs, design, job)

    @router.post("/raise")
    def raise_art(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...), designs: Made = Body(None),
                  design: dict[str, Any] | None = Body(None), job: str = Body("")) -> dict[str, Any]:
        return leveling.build("immortal", project_id, level, choices, designs, design, job)

    @router.post("/sheets")
    def sheets(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...), designs: Made = Body(None)) -> dict[str, Any]:
        return leveling.sheets(project_id, level, choices, designs)

    @router.post("/rise")
    def rise(project_id: str, level: int = Body(...), choices: dict[str, list[str]] = Body(...), designs: Made = Body(None)) -> dict[str, int]:
        return leveling.rise(project_id, level, choices, designs)

    return router
