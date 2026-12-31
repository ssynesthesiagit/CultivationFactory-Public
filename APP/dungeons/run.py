"""A practice expedition. Save only the recipe, the party's condition and what changed."""
import json
from secrets import choice, token_hex

import path_keys
from combat import creatures, table_advance
from combat.gate5_service import FACTORY_ACTOR_PREFIX
from combat.land import make_map
from combat.tabletop import SingleTeamPresetStore, _atomic_write, to_battlefield
from creation import sheet
from story import arena, arts, dao, danger, mortal, roads

from . import DIFFICULTIES, STYLES, draft, generate, tokens


def routes(app):
    state = app.state
    base = "/api/tabletop/dungeons"

    @app.get(base)
    def options():
        return lobby(state)

    @app.post(base)
    def begin(body: dict):
        return start(state, body)

    @app.get(base + "/{key}")
    def show(key: str, portraits: bool = False):
        if portraits:
            run = json.loads(_file(state, key).read_text())
            return _faces(state, _floor(run)["rooms"][run["here"]])
        return view(state, key)

    @app.post(base + "/{key}/act")
    def play(key: str, body: dict):
        return act(state, key, body["action"])


def _file(state, key):
    return state.combat.userdata_root / "dungeons" / (key + ".json")


def _save(state, run):
    _atomic_write(_file(state, run["id"]), json.dumps(run).encode())


def _heading(run):
    return {k: run[k] for k in ("id", "seed", "level", "style", "difficulty", "status")} | {"title": STYLES[run["style"]]["name"]}


def lobby(state):
    combat = state.combat
    fighters = state.factory_characters()
    teams = SingleTeamPresetStore(combat.userdata_root / "team_presets").list()
    levels = {row["project_id"]: row["cultivation_level"] for row in fighters}
    files = sorted(_file(state, "").parent.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    runs = [json.loads(p.read_text()) for p in files]
    party = [one["id"] for one in runs[0]["party"]] if runs else [m["pid"] for m in teams[0]["members"]] if teams else list(levels)[:4]
    party = [pid for pid in party if pid in levels] or list(levels)[:4]
    level = round(sum(levels[pid] for pid in party) / len(party)) if party else 1
    return dict(fighters=fighters, teams=teams, party=party, level=max(1, min(20, level)), style=choice(list(STYLES)), seed=token_hex(4),
                runs=[_heading(r) for r in runs], styles=[dict(id=k, **{f: t[f] for f in ("name", "color", "about", "ground")}) for k, t in STYLES.items()],
                difficulties=[dict(id=k, name=d[0], about=d[1]) for k, d in DIFFICULTIES.items()])


def _hero(combat, pid):
    page = combat._factory_owner_sheet(pid)
    stats, have = page["ability_scores_and_statistics"], table_advance.known(page)
    pool = stats["primary_resource"]
    levels = table_advance.path_levels(page)
    body = dict(level=have["cl"], pb=have["pb"], hp=stats["hit_points"]["maximum"], scores=table_advance.current_scores(page),
                skills={row["skill"]: row["bonus"] for row in stats["skills"]}, die=max(dao.PATH_TABLE[k]["hit_die"] for k in have["paths"]),
                paths={k: dict(level=levels[k], pool=dao.PATH_TABLE[k]["points"]) for k in have["paths"]},
                pools={row["name"]: row.get("max", row.get("maximum")) for row in pool.get("definitions") or [pool]})
    return dict(id=pid, name=page["identity"]["display_name"], body=body, data={"project": pid})


def _floor(run):
    return generate(run["style"], run["seed"], run["level"], run["size"], run["difficulty"])


def start(state, options):
    if not all(options.get(k) for k in ("party", "level", "style", "seed")):
        defaults = lobby(state)
        options = {**options, **{k: defaults[k] for k in ("party", "level", "style", "seed") if not options.get(k)}}
    table = state.agent_seats.table
    for pid, choice in options.get("who_plays", {}).items():
        table.buttons.save_player(pid, choice)
    portraits = table.token_urls(options["party"])
    run = dict(id=token_hex(8), style=options["style"], seed=options["seed"], level=options["level"],
               size=options.get("size", 10), difficulty=options.get("difficulty", "standard"),
               party=[dict(_hero(state.combat, pid), portrait=portraits.get(pid)) for pid in options["party"]], status="exploring", match=None,
               seen=[], cover={}, searched=[], opened=[], rested=[], solved=[], loot=[], roll=None, message="")
    floor = _floor(run)
    tokens.prepare(state, floor)
    run["here"] = floor["entrance"]
    run["seen"].append(run["here"])
    _save(state, run)
    return _show(state, run, floor)


def _doors(run, room):
    return {d: key for d, key in room["exits"].items() if d not in room["hidden"] or room["id"] in run["opened"]}


def _starting(hero):
    data = hero["data"]
    cp = {path_keys.CORE_IDS[path_keys.pool_key(name)]: n for name, n in arts.left(hero).items()}
    cp[arena.HIT_DICE] = hero["body"]["level"] - data.get("dice", 0)
    cp.update({k: use[0] for k, use in data.get("used_up", {}).items()})
    return dict(current_hp=mortal.hp(hero), cp=cp)


def _after(hero, actor, uses):
    body, left = hero["body"], actor.resources
    spent = {name: n - left[path_keys.CORE_IDS[path_keys.pool_key(name)]] for name, n in body["pools"].items()}
    hero["data"].update(hurt=body["hp"] - max(0, actor.current_hp), spent=spent, used_up=uses,
                        dice=body["level"] - left.get(arena.HIT_DICE, body["level"]))


def _fight(state, run, room):
    guests = {}
    for foe in room["foes"]:
        aid = FACTORY_ACTOR_PREFIX + f"guest-{foe['seed']}"
        if "build" in foe:
            guests[aid] = creatures.sheet(foe["build"])
        else:
            rules = state.creation.rules()
            guests[aid] = sheet.grown(rules, draft(rules, foe), aid)[0]
    starts = {arena.actor(h): _starting(h) for h in run["party"] if mortal.hp(h) > 0}
    plan = room["plan"]
    plan["chamber"]["doors"] = list(_doors(run, room))
    board = make_map(plan, int(room["id"]))
    # The ordinary map builder may add cover when a sight line is too open.
    run["cover"][room["id"]] = [[int(p["x"]), int(p["y"])] for p in board["props"]]
    field = to_battlefield(board)
    field["tabletop"]["dungeon_tokens"] = {aid: tokens.key(foe) for aid, foe in zip(guests, room["foes"])}
    field["tabletop"]["dungeon"] = dict(id=run["id"], room=room["name"])
    match = state.agent_seats.start_fight(
        who_plays={h["id"]: _player(state, h) for h in run["party"] if arena.actor(h) in starts},
        project_ids=[h["id"] for h in run["party"] if arena.actor(h) in starts], opponent_actor_ids=list(guests),
        starts=starts, guests=guests, battlefield=field, more_fights=True, display_name=room["name"],
        match_seed=f'{run["seed"]}-{room["id"]}')
    run.update(status="fighting", match=match["match_id"])


def view(state, key):
    run = json.loads(_file(state, key).read_text())
    floor = _floor(run)
    if run["match"] and arena.over(state.combat, run["match"]):
        engine = state.combat._load_session(run["match"]).engine
        for hero in run["party"]:
            aid = arena.actor(hero)
            if aid in engine.state.actors:
                _after(hero, engine.state.actors[aid], arena.uses(engine, aid))
        result = engine.state.terminal_result
        won = result.winning_team_id == arena.TEAMS[0]
        standing = any(map(mortal.hp, run["party"]))
        run.update(match=None, status="exploring" if standing and (won or not result.winning_team_id) else "lost",
                   message="The room is clear." if won else f"Defeat. {result.reason}")
        if run["status"] == "exploring" and not won:
            run["seen"].remove(run["here"])
            run.update(here=next(k for k in reversed(run["seen"]) if k in floor["rooms"][run["here"]]["exits"].values()),
                       message=f"Neither side could finish it. {result.reason} You fall back, and they hold the room.")
        if won and run["here"] == floor["end"]:
            run.update(status="won", message="The keeper falls. You have won the dungeon.")
            run["loot"].append(floor["rooms"][run["here"]]["find"])
        _save(state, run)
    return _show(state, run, floor)


def _best(run, skill):
    return max((h for h in run["party"] if mortal.hp(h)), key=lambda h: mortal.able(h, skill)[2] - roads.hard(run["level"], h))


def _check(run, skill):
    hero = _best(run, skill)
    run["roll"] = mortal.check(hero, skill, roads.hard(run["level"], hero))
    return hero


def _search(run, room):
    run["searched"].append(room["id"])
    _check(run, "Perception")
    found = []
    if run["roll"]["passed"]:
        if room["stash"]:
            found.append("You found " + room["stash"] + ".")
            run["loot"].append(room["stash"])
        if room["hidden"]:
            run["opened"].append(room["id"])
            found.append("A passage opens to the " + room["hidden"][0].lower() + ".")
        if room["clue"]:
            run["opened"].append(room["reveals"])
            found.append(room["clue"])
    run["message"] = " ".join(found) or "You find nothing more."


def act(state, key, action):
    run = json.loads(_file(state, key).read_text())
    floor = _floor(run)
    room = floor["rooms"][run["here"]]
    if action not in {a["id"] for a in _actions(run, room)}:
        return _show(state, run, floor)
    run.update(message="", roll=None)
    move, _, what = action.partition(":")
    if move == "go":
        run["here"] = _doors(run, room)[what]
        there = floor["rooms"][run["here"]]
        if run["here"] not in run["seen"]:
            run["seen"].append(run["here"])
            if there["foes"]:
                _fight(state, run, there)
            elif there["kind"] == "secret":
                run["loot"].append(there["find"])
                run["opened"].extend([there["id"], *there["exits"].values()])
                run["message"] = "A concealed way through. You find " + there["find"] + "."
    elif move == "search":
        _search(run, room)
    elif move == "rest":
        for hero in run["party"]:
            mortal.rest(hero, False)
        run["rested"].append(room["id"])
        run["message"] = "The party takes a short rest."
    elif move == "try":
        hero = _check(run, what)
        run["solved"].append(room["id"])
        if run["roll"]["passed"]:
            run["message"] = room["challenge"]["answer"] + " You can rest here now."
            run["loot"].append("Supplies from " + room["name"])
        else:
            count, sides = danger.HARM["scratch"]
            loss, _ = mortal.roll(roads.harm(run["level"], hero) or f"{count}d{sides}")
            mortal.hurt(hero, loss)
            run["rested"].append(room["id"])
            run["message"] = f"{hero['name']} takes {loss} damage breaking through. The supplies are lost."
            if not any(map(mortal.hp, run["party"])):
                run["status"] = "lost"
    _save(state, run)
    return _show(state, run, floor)


def _actions(run, room):
    if run["status"] != "exploring":
        return []
    key = room["id"]
    actions = []
    if key not in run["searched"]:
        actions.append(dict(id="search", label="Search", detail=_best(run, "Perception")["name"] + " · Perception"))
    if room["challenge"] and key not in run["solved"]:
        for skill in room["challenge"]["skills"]:
            actions.append(dict(id="try:" + skill, label=skill, detail=_best(run, skill)["name"] + " · Risk injury for a rest"))
    if (room["kind"] in ("rest", "secret") or key in run["solved"]) and key not in run["rested"]:
        actions.append(dict(id="rest", label="Take a short rest"))
    for direction, to in _doors(run, room).items():
        if room["challenge"] and key not in run["solved"] and to not in run["seen"]:
            continue
        actions.append(dict(id="go:" + direction, label="Go " + direction.lower()))
    return actions


def _player(state, hero):
    return state.agent_seats.table.buttons.get(hero["id"]).get("who_plays", "MANUAL")


def _show(state, run, floor):
    rooms = []
    for key in run["seen"]:
        r = floor["rooms"][key]
        w, h = r["plan"]["size"]
        ch = r["plan"]["chamber"]
        rooms.append(dict(id=key, name=r["name"], x=r["x"], y=r["y"], width=w, height=h, outline=ch["outline"],
                          cover=run["cover"].get(key, ch["cover"]), hazards=ch["hazards"], exits={d: k if k in run["seen"] else None for d, k in _doors(run, r).items()}))
    party = [dict(id=h["id"], name=h["name"], who_plays=_player(state, h), hp=mortal.hp(h), max=h["body"]["hp"], pools=arts.left(h), portrait=h["portrait"],
                  used=[v[2] for v in h["data"].get("used_up", {}).values()]) for h in run["party"]]
    room, t = floor["rooms"][run["here"]], STYLES[run["style"]]
    text = (t["about"] + " " if room["kind"] == "entrance" else "") + room["text"]
    if room["challenge"] and room["id"] not in run["solved"]:
        text += " " + room["challenge"]["text"] + " Choose a skill to get through or turn back."
    if room["foes"]:
        tokens.prepare(state, floor, room)
    return dict(**_heading(run), **_faces(state, room), match=run["match"], party=party, rooms=rooms, color=t["color"], ground=t["ground"],
                text=text, message=run["message"], loot=run["loot"], roll=run["roll"], actions=_actions(run, room))


def _faces(state, room):
    foes = room["foes"]
    if not foes:
        return dict(here=room["id"], foes=[], painting=False)
    table = state.agent_seats.table
    painting = tokens.painting(table, foes)
    faces = table.token_urls([tokens.key(f) for f in foes])
    return dict(here=room["id"], painting=painting,
                foes=[dict(name=f["name"], portrait=faces.get(tokens.key(f))) for f in foes])
