"""Characters made in the background, one after another: from a seed, by the local AI, or from choices somebody has made
already (the Story). A batch is kept as one small file under ``<data>/quick_builds``."""
from __future__ import annotations

import datetime
import json
import queue
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from app.power_band import DEFAULT_POWER_BAND
from creation_training_authority import CREATION_TRAINING_MAX_PER_CL as TRAINING_LIMIT

from . import core, mind

ENDED = {"finished", "failed", "ready", "needs_review", "interrupted"}
# The words of the creation form, and the slots of a draft they answer.
SELECTIONS = {"path_choice": "path", "background_choice": "background", "background_talent_choice": "background_talent", "origin_insight_choice": "origin"}
ANSWERS = {"method_choice": "method", "ordinary_talent:1": "talent:1", "starting_kit_option": "kit"}


def drafted(form: dict[str, Any], level: int, power: str) -> dict[str, Any]:
    """A draft from the words of the creation form."""
    answers = form.get("autogen_answers") or {}
    choices = {SELECTIONS[key]: picks for key, picks in (form.get("selections") or {}).items() if key in SELECTIONS}
    choices.update({ANSWERS[key]: picks for key, picks in answers.items() if key in ANSWERS})
    for slot in range(1, TRAINING_LIMIT + 1):
        if (key := f"creation_training:1:{slot}") in answers:
            choices.setdefault("training:1", []).extend(answers[key])
    for key, picks in answers.items():
        name, _, rest = key.partition(":")
        if name == "path_key_ability":
            choices[f"key:{rest}"] = picks
        elif name == "background_ability":
            choices[name] = [f"{ability}:{3 - len(picks)}" for ability in picks]
        elif name == "origin_skill":
            choices[name] = picks
        elif name == "starting_kit_choice":
            choices[f"kit:{rest}"] = [pick.rpartition("=")[2] for pick in picks]
    if form.get("ability_scores"):
        choices["scores"] = [f"{ability}:{score}" for ability, score in form["ability_scores"].items()]
    for name, field in (("aspect", "aspect_priority_ids"), ("aspect_talent", "talent_priority_ids")):
        if form.get(field):
            choices[name] = form[field][:1]
    concept = form.get("concept") or ""
    return {"level": level, "power": power, "idea": concept, "name": form.get("working_name") or "", "story": {"concept": concept}, "choices": choices, "kept": list(choices)}


class QuickBuilds:
    def __init__(self, creation: Any, folder: Path) -> None:
        self.creation, self.folder = creation, folder
        self._lock, self._waiting = threading.Lock(), queue.Queue()
        self._worker: threading.Thread | None = None
        for batch in self.list(limit=None):
            stopped = [item for item in batch["items"] if item["status"] not in ENDED]
            for item in stopped:
                item.update(status="interrupted", message="The Factory stopped while this character was waiting or being made.")
            if stopped:
                self._save(batch)

    def _save(self, batch: dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        with self._lock:
            (self.folder / f"{batch['batch_id']}.json").write_text(json.dumps(batch, ensure_ascii=False), encoding="utf-8")

    def list(self, limit: int | None = 20) -> list[dict[str, Any]]:
        with self._lock:
            paths = sorted(self.folder.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)[:limit]
            return [json.loads(path.read_text(encoding="utf-8")) for path in paths]

    def submit(self, *, items: list[dict[str, Any]], target_cl: int, power_band: str = DEFAULT_POWER_BAND, finalize: bool = True) -> dict[str, Any]:
        batch = {
            "batch_id": f"qb.{uuid.uuid4().hex[:12]}", "target_cl": target_cl, "power_band": power_band, "finalize": finalize,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "items": [{
                "route": item.get("route") or "seeded", "seed": item.get("seed") or uuid.uuid4().hex[:12], "concept": item.get("concept") or "", "form": item.get("form") or {},
                "status": "queued", "message": "", "project_id": None, "name": None, "seconds": None,
            } for item in items],
        }
        self._save(batch)
        self._waiting.put(batch)
        with self._lock:
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, name="quick-builds", daemon=True)
                self._worker.start()
        return batch

    def _work(self) -> None:
        while batch := self._waiting.get():
            for item in batch["items"]:
                item.update(status="building", message="Making the character.")
                self._save(batch)
                started = time.time()
                try:
                    self._make(batch, item)
                except Exception as error:  # noqa: BLE001 - shown with the character
                    item.update(status="failed", message=str(getattr(error, "message", None) or error))
                item["seconds"] = round(time.time() - started, 1)
                self._save(batch)

    def _make(self, batch: dict[str, Any], item: dict[str, Any]) -> None:
        rules = self.creation.rules()
        draft = {"id": uuid.uuid4().hex, **drafted({"concept": item["concept"], **item["form"]}, batch["target_cl"], batch["power_band"])}
        if item["route"] == "local_ai":
            draft = mind.imagine(rules, draft, lambda event: None, self.creation.writer())
        draft = core.fill(rules, draft, seed=item["seed"])
        item["name"] = draft["name"]
        if batch["finalize"]:
            item.update(project_id=self.creation.make(draft), status="finished", message="Finished and installed.")
        else:
            self.creation.drafts.save(draft)
            item.update(status="ready", message="Waits among the drafts of the creation page.")
