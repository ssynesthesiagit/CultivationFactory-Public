"""The routes of the character creation page, under /api/creation."""
from __future__ import annotations

import gc
import threading
import uuid
from typing import Any

from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse, StreamingResponse

from story import models

from . import advice, core, mind
from .drafts import Drafts
from .make import make
from .rules import Rules


class Creation:
    """The rules of the installed content, worked out when first needed and again after another content is installed."""

    def __init__(self, app_state: Any) -> None:
        self.state = app_state
        self.drafts = Drafts(app_state.settings.data_dir / "creation_drafts")
        self._lock, self._installed, self._rules = threading.Lock(), None, None

    def rules(self) -> Rules:
        with self._lock:
            with self.state.db.connection() as conn:
                installed = [tuple(row) for row in conn.execute("SELECT pack_id,version,lifecycle_state FROM content_packs ORDER BY pack_id,version")]
            if installed != self._installed:
                self._rules = Rules(self.state.db, self.state.non_aspect_authority, self.state.canonical_catalog)
                self._installed = installed
            self._rules.menus
            return self._rules

    def writer(self) -> dict[str, Any]:
        """The AI that designs characters."""
        return models.helper(self.state.settings.data_dir / "story")

    def warm(self) -> None:
        """Work out once, when the server starts, what every character reads, so that the first one is as quick as the next."""
        rules = self.rules()
        rules.training
        for path in rules.menus.paths:
            core.look(rules, core.fill(rules, {"level": 20, "power": "heroic", "choices": {"path": [path["id"]]}}, seed=1))
        gc.collect()
        gc.freeze()  # the rules stay as long as the server runs: the garbage collector need not walk them again

    def make(self, draft: dict[str, Any]) -> str:
        """A finished character from a draft; what is still open is rolled first."""
        rules = self.rules()
        filled = core.fill(rules, draft)
        with self.state.db.transaction(atomic=True):  # written to the disk once, at the end
            return make(self.state, rules, filled)


def routes(creation: Creation) -> APIRouter:
    router = APIRouter(prefix="/api/creation", tags=["creation"])
    drafts = creation.drafts

    @router.get("/start")
    def start() -> JSONResponse:
        mind.warm(creation.rules(), creation.writer())
        return JSONResponse({**core.start(creation.rules()), "drafts": drafts.list()})

    @router.post("/look")
    def look(draft: dict[str, Any] = Body(...), attempt: bool = Body(False, alias="try")) -> JSONResponse:
        if attempt:
            return JSONResponse(core.attempt(creation.rules(), draft))
        draft.setdefault("id", uuid.uuid4().hex)
        answer = {"id": draft["id"], **core.look(creation.rules(), draft)}
        needed = [row["done"] for row in answer["chapters"] if row["id"] != "idea"]
        if draft.get("idea") or draft.get("name") or draft.get("choices"):  # an empty one is not worth keeping
            drafts.save({**draft, "done": sum(needed), "of": len(needed)})
        return JSONResponse(answer)

    @router.post("/fill")
    def fill(draft: dict[str, Any] = Body(...), chapters: list[str] | None = Body(None)) -> dict[str, Any]:
        draft.setdefault("id", uuid.uuid4().hex)
        filled = core.fill(creation.rules(), draft, chapters)
        drafts.save(filled)
        return filled

    @router.post("/forge")
    def forge(draft: dict[str, Any] = Body(...), design: dict[str, Any] | None = Body(None), job: str = Body("")) -> dict[str, Any]:
        return core.forge(creation.rules(), draft, design, job)

    @router.post("/imagine")
    def imagine(draft: dict[str, Any] = Body(...), chapters: list[str] | None = Body(None), wish: str = Body("")) -> StreamingResponse:
        draft.setdefault("id", uuid.uuid4().hex)
        return StreamingResponse(mind.stream(creation.rules(), draft, creation.writer(), chapters=chapters, wish=wish, done=drafts.save), media_type="text/event-stream")

    @router.post("/immortal")
    def immortal(draft: dict[str, Any] = Body(...), design: dict[str, Any] | None = Body(None), job: str = Body("")) -> dict[str, Any]:
        return core.immortal(creation.rules(), draft, design, job)

    @router.post("/reword")
    def reword(design: dict[str, Any] = Body(...), before: dict[str, str] = Body(...)) -> dict[str, str]:
        """A technique or an Art after a change, said anew: what it is for and what is seen."""
        return advice.said_anew(design, before, creation.writer())

    @router.post("/make")
    def make_character(draft: dict[str, Any] = Body(..., embed=True)) -> dict[str, str]:
        project_id = creation.make(draft)
        if draft.get("id"):
            drafts.delete(draft["id"])
        return {"project_id": project_id, "name": creation.state.projects.get_project(project_id)["working_name"]}

    @router.get("/text/{record_id}")
    def text(record_id: str) -> dict[str, str]:
        return core.text(creation.rules(), record_id)

    @router.get("/drafts/{draft_id}")
    def draft(draft_id: str) -> dict[str, Any] | None:
        """None when it is made or deleted by now: the page then shows its start."""
        return drafts.get(draft_id)

    @router.delete("/drafts/{draft_id}")
    def delete(draft_id: str) -> dict[str, bool]:
        drafts.delete(draft_id)
        return {"deleted": True}

    return router
