"""The Story's pages and calls."""
from __future__ import annotations

from pathlib import Path
from threading import Lock

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import models, mortal
from .body import Bodies
from .table import Table

STATIC = Path(__file__).parent / "static"


def register_story_routes(app: FastAPI, *, settings, tabletop) -> None:
    opened: list[Table] = []
    lock = Lock()

    def table() -> Table:
        with lock:
            if not opened:
                opened.append(Table(Path(settings.data_dir) / "story", Bodies(app.state, tabletop)))
            return opened[0]

    app.mount("/story/static", StaticFiles(directory=STATIC), name="story-static")

    @app.get("/story", include_in_schema=False)
    def page():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/story")
    def home() -> dict:
        game = table()
        return {"regions": mortal.regions(), "lives": game.lives(), "backgrounds": [row["name"] for row in mortal.backgrounds()]}

    @app.get("/api/story/masters")
    def masters() -> dict:
        game = table()
        return {"chosen": game.model()["id"], "masters": [
            {"id": row["id"], "name": row["name"], "about": row["about"], "local": "url" in row, "ready": models.ready(row)} for row in models.listed(game.folder)]}

    @app.put("/api/story/masters")
    def choose(body: dict = Body()) -> dict:
        game = table()
        with game.world.saving():
            game.world.set("gm", body["id"])
        return {"chosen": game.model()["id"]}

    @app.get("/api/story/draw")
    def draw(region: str = "empire", background: str | None = None) -> dict:
        return mortal.draw(region, background, [row["name"] for row in table().world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")])

    @app.post("/api/story/lives")
    def begin(body: dict = Body()) -> dict:
        return table().begin(body["life"], body.get("party"), body.get("past"))

    @app.get("/api/story/lives/{player}")
    def see(player: int, before: int | None = None) -> dict:
        game = table()
        one = game.world.thing(player)
        if not one or one["kind"] != "player" or one["state"] == "gone":
            raise HTTPException(404, "That character is not in this world.")
        return game.view(one["data"]["party"], player, before)

    @app.delete("/api/story/lives/{player}")
    def delete(player: int) -> dict:
        table().delete(player)
        return {"ok": True}

    @app.post("/api/story/lives/{player}/turn")
    def turn(player: int, body: dict = Body()) -> dict:
        game = table()
        try:
            game.play(game.world.thing(player)["data"]["party"], player, body.get("text", "").strip(), body.get("kind", "you"))
        except ValueError as problem:
            raise HTTPException(409, str(problem)) from problem
        return {"ok": True}

    @app.get("/api/story/lives/{player}/live")
    def live(player: int, seen: int = 0) -> dict:
        game = table()
        return game.wait(game.world.thing(player)["data"]["party"], seen)

    @app.put("/api/story/things/{thing}/pin")
    def pin(thing: int, body: dict = Body()) -> dict:
        game = table()
        with game.world.saving():
            game.world.change(thing, pinned=int(bool(body.get("pinned"))))
        return {"ok": True}
