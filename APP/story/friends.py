"""Players who take one turn of their own after a human's passage."""
from __future__ import annotations

import re

from . import models, slip
from .world import DAY

PLAYER = """You play {name}. You know only what is on your own page. You have wants of your own. Talk to people or act for yourself. Never direct another player or tell what happens next.
Give just the number of one choice, or one sentence starting with I, at most 25 words. No explanation."""
MOVE = r'''root ::= "I " word (" " word){0,23} [.!?]
word ::= [^ .!?\n]+'''


def players(folder) -> dict:
    """Only local models and the plan for playing with friends."""
    return {row["id"]: row for row in models.listed(folder) if models.local(row) or row["id"] == "deepseek-friends"}


def card(one: dict) -> dict:
    return {key: one["data"][key] for key in ("played_by", "resting") if key in one["data"]}


def add(game, beside: int, model: str) -> dict:
    """Draw and introduce a new player in the same way as a friend joining from the front page."""
    host = game.world.thing(beside)
    if game._held(host, False) and not host["data"].get("school"):
        raise ValueError("Finish this first. Nobody can join you here.")
    row = players(game.folder)[model]
    if not models.ready(row):
        raise ValueError(f"{row['name']} is not ready.")
    house = host["data"]["sect"]
    life = slip.drawn(game.world, house if house.partition("/")[0] == host["region"] else host["region"])
    for key in ("bought", "rise", "rises"):
        del life[key]
    life["start"] = "school" if host["data"].get("school", 0) > game.world.now // DAY else "trial" if host["data"]["trial"] == "waiting" else "town"
    life = slip.written(game.model(), life, "", game.world)
    return game.begin({**life, "played_by": model}, host["data"]["party"])


def control(game, player: int, action: str) -> None:
    """Let the player rest, bring them back or keep playing the same character yourself."""
    party = game.world.thing(player)["data"]["party"]
    with game._seat(party), game.world.turn, game.world.saving():
        data = game.world.thing(player)["data"]
        if action == "take":
            data.pop("played_by", None)
            data.pop("resting", None)
        else:
            data["resting"] = action == "rest"
        game.world.change(player, data=data)
    game._show(party)


def page(view: dict) -> tuple[str, list[str]]:
    """Just the character's slip, belongings, last eight passages and current choices."""
    you = view["you"]
    story = [line for line in view["lines"] if line["kind"] == "gm"][-8:]
    moves = (story[-1]["data"] or {}).get("choices", [])
    sights = [line["text"] for line in view["lines"] if line["id"] > story[-1]["id"] and (line["data"] or {}).get("type") == "sight"]
    lines = [f"{you['name']}, {you['age']}, {you['background']} from {you['home']}. {you['who']} {you['reason']}",
             f"{view['clock']}, {view['place']['name']}. {you['purse']}. Carrying: " + ", ".join(item["name"] for item in you["items"]),
             *(line["text"] for line in story), *sights, you["tells"]]
    if you["question"]:
        lines.append(you["question"]["text"])
    lines += [f"{i}. {move}" for i, move in enumerate(moves, 1)]
    return "\n\n".join(filter(None, lines)), moves


def move(model: dict, view: dict) -> tuple[str, str]:
    """Write a move, or make the same choices the page fills in for a waking."""
    if offer := view["offer"]:
        way = offer["ways"][0]
        path = way["paths"][0]
        opens = way["opens"][path]
        home = next(h for h in offer["homes"] if h["id"] in opens["homes"])
        first = next(art for art in opens["firsts"] if art != home["art"])
        second = next(art for art in (*opens["arts"], *home["arts"][path]) if art not in (home["art"], first))
        return "vow", " | ".join((way["name"], path, way["scriptures"][path][0]["id"], next(iter(offer["kits"][path])), home["id"], first, second, ""))
    if fight := view["fight"]:
        return "fight", str(fight["friend"]) if fight["waits"] and fight["friend"] in fight["joins"] else ""
    story, moves = page(view)
    shape = MOVE.replace('::= "I "', f'::= [1-{len(moves)}] "." | "I "') if moves else MOVE
    answer = models.ask(model, PLAYER.format(name=view["you"]["name"]), [story], limit=90, shape=shape).strip()
    if answer.rstrip(".").isdigit() and 1 <= int(answer.rstrip(".")) <= len(moves):
        return "you", moves[int(answer.rstrip(".")) - 1]
    return "you", " ".join(re.split(r'(?<=[.!?])\s', answer, 1)[0].split()[:25])


def follow(game) -> None:
    """One turn per active player in this world, in order, after the people at the table."""
    for one in game.world.things("kind='player' AND state='' AND json_extract(data,'$.played_by') IS NOT NULL"):
        if not one["data"].get("resting"):
            game.friends.submit(reply, game, one["id"])


def reply(game, player: int) -> None:
    """Let people go first, including anyone who took the character over while the model was thinking."""
    def ready():
        with game.changed:
            game.changed.wait_for(lambda: not game.seated and not any(game.next.values()) and not any(v["busy"] for v in game.live.values()))
        one = game.world.thing(player)
        data = one["data"]
        if not one["state"] and data.get("played_by") and not data.get("resting"):
            return data

    if data := ready():
        try:
            kind, text = move(players(game.folder)[data["played_by"]], game.view(data["party"], player))
            if data := ready():
                game.play(data["party"], player, text, kind)
        except OSError:
            control(game, player, "rest")
