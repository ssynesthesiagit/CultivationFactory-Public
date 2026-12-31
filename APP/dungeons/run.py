"""A practice expedition. Draw the floor once and keep it with the party."""
import json
from random import Random
from secrets import token_hex

import path_keys
from combat import creatures, table_advance
from combat.gate5_service import FACTORY_ACTOR_PREFIX
from combat.land import make_map
from combat.tabletop import SingleTeamPresetStore, _atomic_write, to_battlefield
from creation import sheet
from story import arena, arts, dao, danger, mortal, roads

from . import DIFFICULTIES, PINS, STYLES, WRITTEN, discover, draft, events, foes, generate, plots, tokens
from .invent import kept


def routes(app):
    state = app.state
    STYLES.update(kept(state.combat.userdata_root))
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
            return _faces(state, _current(run, run["floor"]))
        return view(state, key)

    @app.post(base + "/{key}/act")
    def play(key: str, body: dict):
        return act(state, key, body["action"])


def _file(state, key):
    return state.combat.userdata_root / "dungeons" / (key + ".json")


def _save(state, run):
    _atomic_write(_file(state, run["id"]), json.dumps(run).encode())


def _heading(run):
    return {k: run[k] for k in ("id", "seed", "level", "style", "difficulty", "status")} | {"title": run["floor"]["title"]}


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
    return dict(fighters=fighters, teams=teams, party=party, level=max(1, min(20, level)), seed=token_hex(4),
                runs=[_heading(r) for r in runs], styles=[dict(id=k, **{f: t[f] for f in ("name", "color", "about", "ground", "land")},
                pins=dict(layout=t["layouts"], denizens=t["denizens"], place=t["places"],
                          lord=[one["name"] for one in t["lords"]], plot=t["plots"])) for k,t in STYLES.items()],
                companies={k: v["name"] for k,v in foes.DENIZENS.items()},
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


def start(state, options):
    if not all(options.get(k) for k in ("party", "level", "seed")):
        defaults = lobby(state)
        options = {**options, **{k: defaults[k] for k in ("party", "level", "seed") if not options.get(k)}}
    style = options.get("style") or Random(options["seed"]).choice(WRITTEN)
    if style == "invent":
        from story import models
        root = state.combat.userdata_root
        style = discover(models.chosen(root / "story"), options.get("wish", ""), options["seed"], root)
    table = state.agent_seats.table
    for pid, choice in options.get("who_plays", {}).items():
        table.buttons.save_player(pid, choice)
    portraits = table.token_urls(options["party"])
    run = dict(id=token_hex(8), style=style, seed=options["seed"], level=options["level"],
               size=options.get("size", 10), difficulty=options.get("difficulty", "standard"),
               party=[dict(_hero(state.combat, pid), portrait=portraits.get(pid)) for pid in options["party"]], status="exploring", match=None,
               seen=[], cover={}, searched=[], found=[], opened=[], rested=[], solved=[], loot=[], roll=None, message="")
    floor = run["floor"] = generate(style, run["seed"], run["level"], run["size"], run["difficulty"],
                                    **{k: options[k] for k in PINS if options.get(k)})
    tokens.prepare(state, floor)
    run["here"] = floor["entrance"]
    run["seen"].append(run["here"])
    _board(run, floor["rooms"][run["here"]])
    _save(state, run)
    return _show(state, run, floor)


def _doors(run, room):
    return events.doors(room, run["opened"], run)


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


def _current(run, floor):
    room = floor["rooms"][run["here"]]
    if run.get("watch"):
        return dict(room, foes=room["watch"][:run["watch"]])
    return room


def _board(run, room):
    plan = room["plan"]
    if "chamber" in plan:
        plan["chamber"]["doors"] = list(_doors(run, room))
    board = make_map(plan, int(room["id"]))
    run["cover"][room["id"]] = [[int(p["x"]), int(p["y"])] for p in board["props"]]
    return board


def _fight(state, run, room, solo=None):
    guests = {}
    for foe in room["foes"]:
        aid = FACTORY_ACTOR_PREFIX + f"guest-{foe['seed']}"
        if "build" in foe:
            guests[aid] = creatures.sheet(foe["build"])
        else:
            rules = state.creation.rules()
            guests[aid] = sheet.grown(rules, draft(rules, foe), aid)[0]
    party = [solo] if solo else _living(run)
    starts = {arena.actor(h): _starting(h) for h in party}
    rivals = [aid for aid, foe in zip(guests, room["foes"]) if foe.get("rival")]
    edge = run.pop("edge", -1 if run.get("curse") else 0)
    field = to_battlefield(_board(run, room))
    field["tabletop"]["dungeon_tokens"] = {aid: tokens.key(foe) for aid, foe in zip(guests, room["foes"])}
    field["tabletop"]["dungeon"] = dict(id=run["id"], room=room["name"])
    match = state.agent_seats.start_fight(
        who_plays={h["id"]: _player(state, h) for h in run["party"] if arena.actor(h) in starts},
        project_ids=[h["id"] for h in run["party"] if arena.actor(h) in starts], opponent_actor_ids=[k for k in guests if k not in rivals],
        neutral_actor_ids=rivals, relations=foes.feud(rivals),
        surprised=list(guests if edge > 0 else starts) if edge else [],
        starts=starts, guests=guests, battlefield=field, more_fights=True, display_name=room["name"],
        match_seed=f'{run["seed"]}-{room["id"]}')
    run.update(status="fighting", match=match["match_id"])


def _advance(run, floor, action):
    plot = floor["plot"]
    note = plots.advance(plot, run, action)
    run["status"] = plots.goal(plot, run)
    if run["status"] == "exploring":
        run["message"] = (run["message"] + " " + note).strip()
    if run["status"] == "won":
        run["loot"].append(floor["rooms"][floor["end"]]["find"])


def view(state, key):
    run = json.loads(_file(state, key).read_text())
    floor = run["floor"]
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
        fought = run["here"]
        watch = run.pop("watch", None)
        if won:
            _advance(run, floor, "solve" if watch else "fight")
        elif run["status"] == "exploring":
            run.update(here=run["from_room"],
                       message=f"Neither side could finish it. {result.reason} You fall back, and they hold the room.")
            if watch:
                run["solved"].remove(fought)
        _save(state, run)
    return _show(state, run, floor)


def _living(run):
    return [h for h in run["party"] if mortal.hp(h)]


def _check(run, hero, skill):
    run["roll"] = mortal.check(hero, skill, roads.hard(run["level"], hero))
    return run["roll"]["passed"]


def _search(run, room, rooms):
    run["searched"].append(room["id"])
    message = ""
    if _check(run, events.best(_living(run), "Perception", run["level"]), "Perception"):
        message = events.discover(room, rooms, run["found"], run["opened"])
        if room["stash"] and not room["challenge"]:
            run["loot"].append(room["stash"])
            message += " You found " + room["stash"] + "."
    run["message"] = message.strip() or "You find nothing more."


def _challenge(state, run, floor, room, action):
    out = events.attempt(room["challenge"], action, _living(run), lambda hero, skill: _check(run, hero, skill), run)
    run["solved"].append(room["id"])
    run["message"] = out["text"]
    if not out["rest"]:
        run["rested"].append(room["id"])
    if out["take"]:
        run["loot"].pop()
    for item in (out["give"], room["stash"] if out["success"] else ""):
        if item:
            run["loot"].append(item)
            run["message"] += " You found " + item + "."
    count, sides = danger.HARM["scratch"]
    for hero in out["hurt"]:
        loss, _ = mortal.roll(roads.harm(run["level"], hero) or f"{count}d{sides}")
        mortal.hurt(hero, loss)
        run["message"] += f" {hero['name']} takes {loss} damage."
    if not _living(run):
        run["status"] = "lost"
    elif out["fight"]:
        run["watch"] = 1 if out["solo"] else len(room["watch"])
        _fight(state, run, _current(run, floor), out["solo"])
    else:
        _advance(run, floor, "solve")


def act(state, key, action):
    run = json.loads(_file(state, key).read_text())
    floor = run["floor"]
    room = floor["rooms"][run["here"]]
    if action not in {a["id"] for a in _actions(run, room, floor["plot"])}:
        return _show(state, run, floor)
    run.update(message="", roll=None)
    move, _, what = action.partition(":")
    if move == "go":
        run["from_room"] = room["id"]
        run["here"] = _doors(run, room)[what]
        there = floor["rooms"][run["here"]]
        first = run["here"] not in run["seen"]
        if first:
            run["seen"].append(run["here"])
        _advance(run, floor, "move")
        if run["status"] == "exploring" and there["foes"] and run["here"] not in run["plot"]["cleared"]:
            _fight(state, run, there)
        elif first:
            _board(run, there)
            if there["kind"] == "secret":
                run["loot"].append(there["find"])
                run["message"] += " You find " + there["find"] + "."
    elif move == "search":
        _search(run, room, floor["rooms"])
    elif move == "rest":
        for hero in run["party"]:
            mortal.rest(hero, False)
        run.pop("curse", None)
        run["rested"].append(room["id"])
        run["message"] = "The party takes a short rest."
        _advance(run, floor, action)
    elif move == "plot":
        _advance(run, floor, action)
    else:
        _challenge(state, run, floor, room, action)
    _save(state, run)
    return _show(state, run, floor)


def _actions(run, room, plot):
    if run["status"] != "exploring":
        return []
    key = room["id"]
    actions = plots.actions(plot, run)
    if key not in run["searched"]:
        actions.append(dict(id="search", label="Search", detail=events.best(_living(run), "Perception", run["level"])["name"] + " · Perception"))
    if room["challenge"] and key not in run["solved"]:
        event = room["challenge"]
        actions.extend(events.choices(event, _living(run), event.get("key_room") in run["seen"],
                                      run["loot"][-1] if run["loot"] else ""))
    if (room["kind"] in ("rest", "secret") or key in run["solved"]) and key not in run["rested"] and key not in run.get("plot", {}).get("unsafe", ()):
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
        ch = r["plan"].get("chamber")
        barred = {d: True for d, opener in r.get("barred", {}).items() if opener not in run["seen"]}
        rooms.append(dict(id=key, name=r["name"], x=r["x"], y=r["y"], width=w, height=h, floor=r.get("floor", 0),
                          barred=barred, oneway=r.get("oneway", []),
                          outline=ch["outline"] if ch else [[0,0],[w,0],[w,h],[0,h]],
                          cover=run["cover"].get(key, []), hazards=ch["hazards"] if ch else [], exits={d: k if k in run["seen"] else None for d, k in _doors(run, r).items()}))
    party = [dict(id=h["id"], name=h["name"], who_plays=_player(state, h), hp=mortal.hp(h), max=h["body"]["hp"], pools=arts.left(h), portrait=h["portrait"],
                  used=[v[2] for v in h["data"].get("used_up", {}).values()]) for h in run["party"]]
    room = _current(run, floor)
    text = " ".join(filter(None, [floor["plot"]["opening"] if room["kind"] == "entrance" else "",
                                   room["text"], room["mark"]]))
    if room["key_text"]:
        text += " " + room["key_text"]
    if room["challenge"] and room["id"] not in run["solved"]:
        text += " " + room["challenge"]["text"]
    if room["foes"]:
        tokens.prepare(state, floor, room)
    return dict(**_heading(run), **_faces(state, room), match=run["match"], party=party, rooms=rooms, color=floor["color"], ground=floor["ground"], goal=plots.describe(floor["plot"], run),
                text=text, message=run["message"], loot=run["loot"], roll=run["roll"], actions=_actions(run, room, floor["plot"]))


def _faces(state, room):
    foes = room["foes"]
    if not foes:
        return dict(here=room["id"], foes=[], painting=False)
    table = state.agent_seats.table
    painting = tokens.painting(table, foes)
    faces = table.token_urls([tokens.key(f) for f in foes])
    return dict(here=room["id"], painting=painting,
                foes=[dict(name=f["name"], portrait=faces.get(tokens.key(f))) for f in foes])
