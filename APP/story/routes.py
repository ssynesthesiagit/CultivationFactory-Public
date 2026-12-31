"""The Story's pages and calls."""
from __future__ import annotations

import base64
from concurrent.futures import Future
from pathlib import Path
import secrets
from subprocess import CalledProcessError
from threading import Lock

from app.static_build import stamp_source
from combat import portraits
from combat.busy import busy
from combat.tabletop import TabletopError
from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import eyes, friends, gm, models, mortal, own, peoples, sect, slip, tales, voice, writing
from .body import Bodies
from .table import Table
from .world import SPAN

STATIC = Path(__file__).parent / "static"


def register_story_routes(app: FastAPI, *, settings, tabletop) -> None:
    folder, opened, answers, lock = Path(settings.data_dir) / "story", [], {}, Lock()

    def worlds() -> list[Table]:
        with lock:
            if not opened:
                opened.extend(_open(number) for number in range(1 + len(list(folder.glob("worlds/*")))))
            return opened

    def _open(number: int) -> Table:
        return Table(folder, Bodies(app.state, tabletop), number)

    def table(thing: int) -> Table:
        """The world that something is in."""
        return worlds()[thing // SPAN]

    def once(body: dict, does):
        """A page that has not heard the answer, on a phone with a weak signal, asks again under the same number and gets that answer."""
        with lock:
            first, answer = body["once"] not in answers, answers.setdefault(body["once"], Future())
        if first:
            try:
                answer.set_result(does())
            except Exception as problem:
                answer.set_exception(problem)
        return answer.result()

    def living(project: str) -> str | None:
        """Who in The Story this character sheet belongs to: a player's character, until that life is deleted, or one of the world's people."""
        every = worlds() if folder.exists() else []
        return next((one["name"] for game in every for one in game.world.things("kind IN ('player','person') AND state!='gone'") if one["data"].get("project") == project), None)

    app.state.living_in_story = living

    app.mount("/story/static", StaticFiles(directory=STATIC), name="story-static")

    @app.get("/story", include_in_schema=False)
    def page():
        """The address of its code names the build, so that a page which is older than the game knows it (story.js, call)."""
        return HTMLResponse(stamp_source((STATIC / "index.html").read_text(encoding="utf-8"), app.state.static_build.build, ".html"))

    @app.get("/api/story")
    def home() -> dict:
        """The front page. There is always one world that nobody has been born in yet, with a month of its own behind it."""
        every = worlds()
        with lock:
            if all(game.world.things("kind='player'") for game in every):
                every.append(_open(len(every)))
        played = {tales.played(game.world) for game in every}
        return {"tales": [tale for tale in tales.every(folder) if tale["key"] not in played], "regions": sect.gates(), "worlds": [game.about() for game in reversed(every)], "lives": [life for game in reversed(every) for life in game.lives()],
                "backgrounds": [row["name"] for row in mortal.backgrounds()], "born": peoples.choices()}

    @app.get("/api/story/masters")
    def masters(world: int | None = None) -> dict:
        model = models.chosen(folder) if world is None else worlds()[world].model()
        return {"chosen": model["id"], "masters": [
            {"id": row["id"], "name": row["name"], "about": row["about"], "local": models.local(row), "ready": models.ready(row)} for row in models.listed(folder)]}

    @app.put("/api/story/masters")
    def choose(body: dict = Body()) -> dict:
        if "world" in body:
            world = worlds()[body["world"]].world
            with world.saving():
                world.set("master", body["id"])
        else:
            models.choose(folder, body["id"])
        return {"chosen": body["id"]}

    @app.get("/api/story/draw")
    def draw(region: str, background: str | None = None, world: int = 0) -> dict:
        worlds()[world].write(mortal.region(region)["key"])  # the first evening is not far
        return slip.drawn(worlds()[world].world, region, background)

    @app.post("/api/story/who")
    def describe(body: dict = Body()) -> dict:
        game = worlds()[body["world"]]
        model = game.model()
        try:
            with busy():
                return slip.written(model, body["life"], body["text"], game.world)
        except OSError as problem:
            raise HTTPException(503, models.silent(model, problem)) from problem

    @app.post("/api/story/face")
    def face(body: dict = Body()) -> dict:
        """Paint somebody as the player describes them. Nothing is kept."""
        look = (body.get("look") or "").strip()
        if not look:
            raise HTTPException(422, "Say how they look first.")
        seed, framing = secrets.randbelow(2**31), body["framing"]
        land = mortal.region(body["land"])["looks"]
        prompt = portraits.portrait_prompt(look, framing).replace("a mountain sect in ancient China", land)
        try:
            image = portraits.anima_generate(prompt, seed, framing=framing)
        except TabletopError as problem:
            raise HTTPException(503, str(problem)) from problem
        except (OSError, CalledProcessError) as problem:
            raise HTTPException(503, "Anima is not available. Try again.") from problem
        return {"image": "data:image/png;base64," + base64.b64encode(image).decode(), "seed": seed, "framing": framing}

    @app.post("/api/story/lives")
    def begin(body: dict = Body()) -> dict:
        return once(body, lambda: worlds()[body["world"]].begin(body["life"], body.get("party"), body.get("past"), body.get("face")))

    @app.post("/api/story/tales/{key}")
    def prepared(key: str, body: dict = Body()) -> dict:
        """Begin a prepared beginning, in the world that nobody has been born in yet."""
        return once(body, lambda: worlds()[home()["worlds"][0]["number"]].prepared(key))

    @app.get("/api/story/lives/{player}")
    def see(player: int, before: int | None = None) -> dict:
        game = table(player)
        one = game.world.thing(player)
        if not one or one["kind"] != "player" or one["state"] == "gone":
            raise HTTPException(404, "That character is not in this world.")
        return game.view(one["data"]["party"], player, before)

    @app.post("/api/story/lives/{player}/face")
    def keep_face(player: int, body: dict = Body()) -> dict:
        game = table(player)
        with game.world.turn, game.world.saving():
            game.face(player, body if body.get("picture") else None)
        return {"ok": True}

    @app.post("/api/story/lives/{player}/writing")
    def writing_page(player: int, body: dict = Body()):
        world = table(player).world
        one = gm.Scene(world, world.thing(player)["data"]["party"], player).actor
        return writing.offers(one, body.get("base"), body.get("with", []))

    @app.get("/api/story/lives/{player}/own")
    def make(player: int) -> list[dict]:
        """What their arts would make, for a technique of their own."""
        world = table(player).world
        return own.offers(gm.Scene(world, world.thing(player)["data"]["party"], player))

    @app.get("/api/story/lives/{player}/today")
    def today(player: int) -> dict:
        game = table(player)
        try:
            with busy():
                return game.today(player)
        except OSError as problem:
            raise HTTPException(503, models.silent(game.model(), problem)) from problem

    @app.delete("/api/story/lives/{player}")
    def delete(player: int) -> dict:
        table(player).delete(player)
        return {"ok": True}

    @app.post("/api/story/lives/{player}/players")
    def add(player: int, body: dict = Body()) -> dict:
        game = table(player)
        try:
            with busy():
                return once(body, lambda: friends.add(game, player, body["model"]))
        except ValueError as problem:
            raise HTTPException(409, str(problem)) from problem
        except OSError as problem:
            raise HTTPException(503, models.silent(game.model(), problem)) from problem

    @app.put("/api/story/lives/{player}/player")
    def control(player: int, body: dict = Body()) -> dict:
        friends.control(table(player), player, body["action"])
        return {"ok": True}

    @app.post("/api/story/lives/{player}/turn")
    def turn(player: int, body: dict = Body()) -> dict:
        game = table(player)
        try:
            if game.world.thing(player)["data"].get("played_by"):
                raise ValueError("Take this character over to play them yourself.")
            once(body, lambda: game.play(game.world.thing(player)["data"]["party"], player, body.get("text", "").strip(), body.get("kind", "you"), body.get("marked")))
        except ValueError as problem:
            raise HTTPException(409, str(problem)) from problem
        return {"ok": True}

    @app.get("/api/story/lives/{player}/live")
    def live(player: int, seen: int = 0) -> dict:
        game = table(player)
        return game.wait(game.world.thing(player)["data"]["party"], player, seen)

    @app.get("/api/story/lives/{player}/pictures/{name}")
    def picture(player: int, name: str):
        return FileResponse(table(player).world.folder / "pictures" / f"{name}.jpg", headers={"Cache-Control": "private, max-age=31536000"})

    @app.put("/api/story/lives/{player}/pictures")
    def paint(player: int, body: dict = Body()) -> dict:
        world = table(player).world
        with world.saving():
            world.set(f"pictures {player}", bool(body["on"]))
        return {"ok": True}

    @app.get("/api/story/lives/{player}/voice/{by}/{line}")
    def hear(player: int, by: str, line: int):
        """A passage read aloud: from its file, or while it is being spoken for the first time."""
        world = table(player).world
        row = world.one("SELECT * FROM line WHERE id=?", line)
        path = world.folder / "voice" / f"line-{line}-{by if row['who'] == player else f'{player}-{by}'}.mp3"
        if path.exists():
            return FileResponse(path, headers={"Cache-Control": "private, max-age=31536000"})
        if not voice.PYTHON.exists():
            raise HTTPException(503, "The voice cannot run now.")
        return StreamingResponse(voice.listen(player, path, eyes.reads(row, player, world.thing(player)["name"])["text"], by), media_type="audio/mpeg")

    @app.put("/api/story/things/{thing}/pin")
    def pin(thing: int, body: dict = Body()) -> dict:
        game = table(thing)
        with game.world.saving():
            game.world.change(thing, pinned=int(bool(body.get("pinned"))))
        return {"ok": True}
