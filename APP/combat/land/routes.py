"""The routes of the New-map window, under /api/land: a wish becomes a plan, a plan becomes a map. Nothing is kept."""
from __future__ import annotations

import random
from typing import Any

from fastapi import APIRouter, Body, Request

from app.core import FoundryError
from story import models
from . import DATA, build
from .plan import CHOICES, WINDOW, ask

router = APIRouter(prefix="/api/land", tags=["land"])


@router.get("")
def places() -> dict[str, Any]:
    return {"places": [{"id": name, "label": DATA["places"][name]["label"]} for name in WINDOW], "sizes": CHOICES["size"]}


@router.post("/plan")
def plan(request: Request, wish: str = Body(..., embed=True, max_length=600)) -> dict[str, Any]:
    try:
        return ask(wish, models.helper(request.app.state.settings.data_dir / "story"))
    except OSError as error:
        raise FoundryError("LAND_AI_OFF", "No AI answers.", status_code=503) from error
    except ValueError as error:
        raise FoundryError("LAND_NO_PLAN", "The AI's answer was no plan for a map. Try it once more.", status_code=503) from error


@router.post("/map")
def make(plan: dict[str, Any] = Body(..., embed=True)) -> dict[str, Any]:
    """Another map for the plan each time. An empty plan is a surprise."""
    return build(plan, random.randrange(100000))[0]
