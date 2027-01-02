"""An expedition, floor below floor. Each floor is drawn once and kept with the party."""
import json
from random import Random
from secrets import token_hex

import path_keys
from combat import table_advance
from combat.tabletop import SingleTeamPresetStore, _atomic_write
from story import arena, arts, dao, mortal, treasures

from . import DIFFICULTIES, PINS, STYLES, WRITTEN, bag, discover, events, foes, generate, jars, parties, plots, things, tokens
from .parties import after as _after, starting as _starting, current as _current, living as _living
from .invent import kept

TRACK = ("Quiet", 0), ("Stirring", 4), ("Searching", 8), ("Hunting", 11)
FULL, SEARCHING = 12, 8
TALK = (("Persuasion", "Ask to pass"), ("Deception", "Say that you belong here"), ("Intimidation", "Tell them to stand aside"))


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
            return _faces(state, run, run["floor"])
        return view(state, key)

    @app.post(base + "/{key}/act")
    def play(key: str, body: dict):
        return act(state, key, body["action"])


def _file(state, key):
    return state.combat.userdata_root / "dungeons" / (key + ".json")


def _save(state, run):
    _atomic_write(_file(state, run["id"]), json.dumps(run).encode())


def _heading(run):
    return {k: run[k] for k in ("id", "seed", "level", "style", "difficulty", "status", "depth")} | {"title": run["floor"]["title"]}


def lobby(state):
    combat = state.combat
    fighters = state.factory_characters()
    teams = SingleTeamPresetStore(combat.userdata_root / "team_presets").list()
    levels = {row["project_id"]: row["cultivation_level"] for row in fighters}
    files = sorted(_file(state, "").parent.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    runs = [run for p in files if "depth" in (run := json.loads(p.read_text()))]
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
    body = dict(level=have["cl"], pb=have["pb"], key=path_keys.sheet_key(page), hp=stats["hit_points"]["maximum"], scores=table_advance.current_scores(page),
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
    floor = generate(style, options["seed"], options["level"], options.get("size", 10), options.get("difficulty", "standard"),
                     heroes=len(options["party"]), **{k: options[k] for k in PINS if options.get(k)})
    heroes = [dict(_hero(state.combat, pid), portrait=portraits.get(pid)) for pid in options["party"]]
    run = dict(id=token_hex(8), size=floor["size"], party=heroes, depth=1, count=0, been=[], bag=json.loads(json.dumps(bag.EMPTY)))
    _enter(state, run, floor)
    _save(state, run)
    return _show(state, run, floor)


def _enter(state, run, floor):
    """The first step onto a floor. Only the heroes, their bag and what hangs over them come along from the last one."""
    for old in ("plot", "won", "landing", "stairs", "pedlar", "weak", "lured", "facing"):
        run.pop(old, None)
    run.update(parties.band(floor, run["party"]), floor=things.furnish(floor, run["depth"]), match=None, stir=0, hunts=0,
               **{k: floor[k] for k in ("style", "seed", "level", "difficulty")},
               **{k: [] for k in ("found", "opened", "solved", "passed", "refused", "glimpsed", "known", "offer")})
    tokens.prepare(state, floor)
    _board(run, floor["rooms"][run["here"]])


def _doors(run, room):
    return parties.exits(run, run, room)


def _floor(run, floor):
    """Use the original flat practice save. Its plot already records cleared fights."""
    return dict(floor, parties=[run], opened=run["opened"], solved=run["solved"], found=run.get("found"), shut=run.get("shut", {}),
                cleared=list(run.get("plot", {}).get("cleared", [])), lured=run.get("lured"), taken={})


def _board(run, room):
    return parties.board(run, run, room)


def _fight(state, run, room):
    match = parties.begin(state, run, run, room, lambda h: _player(state, h))
    run.update(status="fighting", match=match)


def _say(run, *words):
    run["message"] = " ".join(filter(None, [run["message"], *words]))


def _noise(run, amount):
    run["stir"] = max(0, min(FULL, run["stir"] + amount))


def _advance(state, run, floor, action):
    plot = floor["plot"]
    _say(run, plots.advance(plot, run, action))
    result = plots.goal(plot, run)
    if result == "lost":
        _out(state, run, "left")
        _say(run, "You get out by the skin of your teeth, with what you carry.")
    elif result == "won" and not run.get("won"):
        _landing(state, run, floor)


def _landing(state, run, floor):
    """The goal is done. The keeper's hoard lies open, and so does the way down."""
    dice = Random(f"{floor['seed']}/landing")
    level, grade = run["level"], treasures.carried(run["level"])
    end = floor["rooms"][floor["end"]]
    run.update(won=True, landing=run["here"], stairs=dice.choice(STYLES[floor["style"]]["stairs"]), offer=floor["hoard"])
    _say(run, "You find " + bag.add(state, run, [dict(curio=end["find"], worth=10 * level)]) + ", and behind it a hoard that is too heavy to carry. One piece, then.")
    if dice.randrange(2):
        wares = [treasures.draw(dice, grade - 1, kind) for kind in ("consumable", "wondrous")] + [bag.pill(dice, grade)]
        run["pedlar"] = [dict(price=3 * level, find=dict(provisions=1), label="Provisions for a night", text="Enough to camp once.")] + [
            dict(price=dice.randint(25, 45) * level, find=dict(treasure=item), label=bag.title(item), text=treasures.text(item)) for item in wares]


def _out(state, run, status):
    """Whoever walks out keeps what they have. What nobody was given goes to the first of them."""
    for item in run["bag"]["treasures"]:
        if not item["holder"]:
            bag.give(state, item, _living(run)[0])
    run["status"] = status
    _say(run, " ".join(jars.home(state, run)))


def _fallen(state, run):
    run["status"] = "lost"
    bag.lose(state, run)
    _say(run, "Nobody is left standing. What you found here stays here.")


def _spoils(run, pack):
    """What a beaten pack leaves: coin if they are people, and something of what their kind carries."""
    dice, level = Random(pack[0]["seed"]), run["level"]
    finds = [dict(curio=dice.choice(foes.DENIZENS[run["floor"]["denizens"]]["carries"]), worth=dice.randint(4 * level, 8 * level))]
    if any("path" in foe for foe in pack):
        finds.append(dict(coin=dice.randint(4 * level, 8 * level)))
        if not dice.randrange(3):
            finds.append(dict(provisions=1))
    return finds


def view(state, key):
    run = json.loads(_file(state, key).read_text())
    floor = run["floor"]
    if run["match"] and not state.combat._match_dir(run["match"]).is_dir():  # deleted from the saved fights before its end
        run.update(match=None, status="exploring", message="That fight was deleted. They still stand in your way.")
        if run.get("watch"):
            run["facing"] = "hunt"
        _save(state, run)
    elif run["match"] and arena.over(state.combat, run["match"]):
        engine = state.combat._load_session(run["match"]).engine
        pack, watch, prize, ambush = _current(run, floor)["foes"], run.get("watch"), run.get("prize"), run.pop("ambush", "")
        run.update(match=None, status="exploring", message="", roll=None)
        out = parties.finish(_floor(run, floor), run, engine)
        bag.settle(state, run, engine.state.actors)
        _say(run, jars.lotus(state, run, False))
        if ambush == "hunt":
            run["stir"] = 0
        else:
            _noise(run, 2)
        if run["status"] == "lost":
            _say(run, "Defeat. " + out["reason"])
            _fallen(state, run)
        elif out["winner"] == arena.TEAMS[0]:
            _say(run, "It is over, and you are still standing. They leave " + bag.add(state, run, _spoils(run, pack)) + ".")
            if caught := jars.catch(run, engine, Random(pack[0]["seed"])):
                _say(run, f"Still alive in them: {jars.names(caught)}. You jar them.")
            _collect(state, run, out)
            if ambush in floor["rooms"]:
                plots.progress(floor["plot"], run)["cleared"].append(ambush)
            if prize or not watch:
                _advance(state, run, floor, "solve" if prize else "fight")
        else:
            _say(run, f"Neither side could finish it. {out['reason']} You fall back.")
            if parties.guarded(_floor(run, floor), floor["rooms"][run["here"]]):
                run["facing"] = "seen"
        _hunted(run, floor)
        _save(state, run)
    return _show(state, run, floor)


def _collect(state, run, out):
    if out["claims"]:
        _say(run, "You find " + bag.add(state, run, [dict(curio=claim["find"], worth=6 * run["level"]) for claim in out["claims"]]) + ".")


def _hunted(run, floor):
    """At the end of the track they stand in the door, wherever the party is."""
    if run["stir"] < FULL or run["status"] != "exploring" or run.get("facing"):
        return
    run["hunts"] += 1
    dice, style = Random(f"{floor['style']}/{floor['seed']}/hunt/{run['hunts']}"), STYLES[floor["style"]]
    style = dict(style, lord=floor["lord"])
    pack, _ = foes.group(dice, style, floor["denizens"], floor["level"], floor["difficulty"], "hunters", len(run["party"]))
    run.update(watch=pack, ambush="hunt", facing="hunt")
    _say(run, "Too much noise, for too long. They have found you.")


def act(state, key, action):
    run = json.loads(_file(state, key).read_text())
    floor = run["floor"]
    room = floor["rooms"][run["here"]]
    if action not in _ids(_offers(run, floor)):
        return _show(state, run, floor)
    run.update(message="", roll=None)
    move, _, what = action.partition(":")
    DO[move](state, run, floor, room, what)
    if run["status"] == "lost":
        _fallen(state, run)
    _hunted(run, run["floor"])
    _save(state, run)
    return _show(state, run, run["floor"])


def _creep(run):
    """The best of them leads, and the clumsiest is heard."""
    party = _living(run)
    clumsy = min(mortal.able(hero, "Stealth")[2] for hero in party) < 0
    return parties.check(run, events.best(party, "Stealth", run["level"]), "Stealth", 0, "disadvantage" if clumsy else "")


def _go(state, run, floor, room, direction, creep=False):
    shared = _floor(run, floor)
    arrival = parties.move(shared, run, parties.WALK, _doors(run, room)[direction])
    if run.get("lured") == room["id"]:
        run.pop("lured")
    run.pop("facing", None)
    there = floor["rooms"][run["here"]]
    if arrival["first"]:
        _board(run, there)
        if there["kind"] == "secret":
            _say(run, "You find " + bag.add(state, run, [dict(curio=there["find"], worth=10 * run["level"])]) + ".")
    _advance(state, run, floor, "move")
    if run["status"] == "exploring" and parties.guarded(_floor(run, floor), there) and there["id"] not in run["passed"]:
        run["facing"] = "hidden" if creep and _creep(run) else "seen"
        talk = foes.DENIZENS[floor["denizens"]].get("talk")
        if run["facing"] == "hidden":
            _say(run, "You see them, and they do not see you.")
        else:
            _say(run, "A board creaks. All of them look round." if creep else "They look up.", talk if _talkers(floor, there) else "")


def _creep_in(state, run, floor, room, direction):
    _noise(run, 1)
    _go(state, run, floor, room, direction, creep=True)


def _slip(state, run, floor, room, direction):
    if _creep(run):
        run["passed"].append(room["id"])
        _go(state, run, floor, room, direction)
        run["passed"].remove(room["id"])
        _say(run, "Nobody saw you go.")
    else:
        run["facing"] = "seen"
        _say(run, "Halfway across somebody looks up.")


def _walk(state, run, floor, room, target):
    for step in _ways(run, floor)[target]:
        here = floor["rooms"][run["here"]]
        _go(state, run, floor, here, next(d for d, to in _doors(run, here).items() if to == step))
        if run["status"] != "exploring" or run.get("facing") or run["offer"]:
            return


def _ways(run, floor):
    """Every room that can be walked to through rooms where nobody stands in the way."""
    shared = _floor(run, floor)
    open_rooms = {k for k in run["seen"] if k in run["passed"] or not parties.guarded(shared, floor["rooms"][k])}
    links = {k: [to for to in _doors(run, floor["rooms"][k]).values() if to in open_rooms] for k in open_rooms}
    paths, queue = {run["here"]: []}, [run["here"]]
    for here in queue:
        for to in links.get(here, ()):
            if to not in paths:
                paths[to] = paths[here] + [to]
                queue.append(to)
    return paths


def _back(state, run, floor, room, what):
    if run.pop("facing") == "seen":
        _noise(run, 1)
    run["here"] = run["from_room"]
    _say(run, "You draw back.")


def _attack(state, run, floor, room, what):
    if run.pop("facing", "") == "hidden" or room["id"] == floor["end"] and run.get("weak") and not run.get("watch"):
        run["edge"] = 1
    _fight(state, run, _current(run, floor))


def _talk(state, run, floor, room, skill):
    if skill == "coin":
        run["bag"]["coin"] -= _toll(run)
    if skill == "coin" or parties.check(run, events.best(_living(run), skill, run["level"]), skill):
        run.pop("facing")
        run["passed"].append(room["id"])
        _say(run, "They let you through. They will watch your hands while you are in here.")
    else:
        run["refused"].append(room["id"])
        _say(run, "No. And now they have their weapons out.")


def _search(state, run, floor, room, what):
    _noise(run, 1)
    out = parties.search(_floor(run, floor), run, 60)
    run["message"] = run["message"] or "" if out["claims"] or room["id"] in run["searched"] else "You know that there is something, and you do not find it."
    _collect(state, run, out)


def _rest(state, run, floor, room, what):
    for hero in run["party"]:
        mortal.rest(hero, False)
    run.pop("curse", None)
    run["rested"].append(room["id"])
    _say(run, "You take a short rest. The place does not.")
    _say(run, jars.lotus(state, run, True))
    _noise(run, 3)
    _advance(state, run, floor, "rest")


def _plot(state, run, floor, room, what):
    _advance(state, run, floor, "plot:" + what)


def _challenge(state, run, floor, room, action):
    shared = _floor(run, floor)
    event = room["challenge"]
    out = parties.challenge(shared, run, parties.ATTEMPT, action)
    if shared["shut"]:
        run["shut"] = shared["shut"]
    else:
        run.pop("shut", None)
    bag.pay(run, event, out["price"])
    _collect(state, run, out)
    if out["failed"]:
        _noise(run, 2)
    if run["status"] == "lost":
        return
    if run.get("watch"):
        _fight(state, run, _current(run, floor))
    else:
        _advance(state, run, floor, "solve")


def _thing(state, run, floor, room, what):
    key, _, way = what.partition(":")
    thing = things.find(floor, key)
    effect = events.attempt(thing, way, _living(run), lambda *roll: parties.check(run, *roll), run, None)
    run["message"] = effect["text"]
    bag.pay(run, thing, effect["price"])
    _noise(run, effect["stir"])
    finds = []
    for name, _, value in (each.partition(":") for each in effect["effects"]):
        if name == "take":
            finds += thing["holds"]
            thing["holds"] = []
        elif name == "under":
            finds += thing["under"]
            thing["under"] = []
        elif name == "spoil":
            thing.update(holds=bag.halve(thing["holds"]), under=bag.halve(thing["under"]))
        elif name == "win":
            finds.append(dict(coin=3 * thing["stake"]))
        elif name in ("stir", "calm"):
            _noise(run, int(value) if name == "stir" else -int(value))
        elif name in ("fact", "show"):
            news = (things.tell if name == "fact" else things.show)(run, floor)
            if news:
                _say(run, news)
            else:
                finds.append(dict(coin=5 * floor["level"]))
        elif name == "tell":
            thing["known"] = True
            thing["notes"].append(f"It {thing['fact']}.")
            _say(run, f"It {thing['fact']}.")
        elif name == "unbar":
            things.unbar(floor, value)
        elif name == "uncover":
            run["opened"].append(value)
        elif name == "lure":
            run["lured"] = thing["pack"]
            _say(run, f"{floor['rooms'][thing['pack']]['name']} is empty now, until you have been in it.")
        elif name == "offer":
            run["offer"] = thing["three"]
        elif name == "wake":
            run.update(watch=[things.wakes(thing)], ambush="thing")
        elif name == "pounce":
            run.update(watch=floor["rooms"][thing["pack"]]["foes"], ambush=thing["pack"])
    if finds:
        _say(run, "You find " + bag.add(state, run, finds) + ".")
    if "stay" in effect["effects"]:
        thing.setdefault("tried", []).append(way)
    else:
        thing["done"] = True
    parties.wound(run, effect["hurt"], thing["name"])
    if run["status"] == "exploring" and run.get("watch"):
        _fight(state, run, _current(run, floor))


def _item(run, key):
    return next(item for item in run["bag"]["treasures"] if item["id"] == key)


def _give(state, run, floor, room, what):
    key, _, pid = what.partition(":")
    item, hero = _item(run, key), next(h for h in run["party"] if h["id"] == pid)
    bag.give(state, item, hero)
    _say(run, f"{hero['name']} has {treasures.the(item['name'])} now.")


def _use(state, run, floor, room, what):
    key, _, pid = what.partition(":")
    _say(run, bag.use(state, run, _item(run, key), next(h for h in run["party"] if h["id"] == pid)))


def _pick(state, run, floor, room, what):
    _say(run, "You take " + bag.add(state, run, [dict(treasure=run["offer"][int(what)])]) + ". The rest is out of reach now.")
    run["offer"] = []


def _buy(state, run, floor, room, what):
    ware = run["pedlar"].pop(int(what))
    run["bag"]["coin"] -= ware["price"]
    _say(run, "You buy " + bag.add(state, run, [ware["find"]]) + ".")


def _sell(state, run, floor, room, what):
    worth = _worth(run)
    run["bag"]["coin"] += worth
    run["bag"]["curios"] = []
    _say(run, f"The pedlar looks at each piece twice and counts out {worth} silver.")


def _worth(run):
    return sum(curio["worth"] for curio in run["bag"]["curios"])


def _camp(state, run, floor, room, what):
    run["bag"]["provisions"] -= 1
    for hero in run["party"]:
        mortal.rest(hero, True)
        hero["data"].pop("lotus", None)
    run.pop("curse", None)
    run["stir"] = 0
    _say(run, "You eat, you keep watch in turns, and you sleep. In the morning everybody is whole, and nobody is looking for you any more.")
    _say(run, " ".join(jars.night(state, run)))


def _next(run):
    """Every second floor is one level higher, the others one step harder."""
    steps = list(DIFFICULTIES)
    deeper = run["depth"] + 1
    harder = steps[min(len(steps) - 1, steps.index(run["difficulty"]) + deeper % 2)]
    return dict(level=min(20, run["level"] + (deeper % 2 == 0)), difficulty=harder)


def _deeper(state, run, floor, room, what):
    harder = _next(run)
    run["depth"] += 1
    seed = f"{run['seed'].partition('/')[0]}/{run['depth']}"
    run["been"] = [*run["been"], run["style"]][-6:]  # every land has at least seven places
    land = STYLES[run["style"]]["land"]
    style = Random(seed).choice([k for k in WRITTEN if STYLES[k]["land"] == land and k not in run["been"]])
    for curio in run["bag"]["curios"]:
        curio.pop("wanted", None)
    run["bag"]["keys"].clear()
    _enter(state, run, generate(style, seed, harder["level"], run["size"], harder["difficulty"], heroes=len(run["party"])))
    _say(run, f"Floor {run['depth']}. {STYLES[style]['about']}")


def _leave(state, run, floor, room, what):
    _out(state, run, "won" if run.get("won") else "left")
    has = run["bag"]
    _say(run, f"You walk out from floor {run['depth']} with {has['coin'] + _worth(run)} silver in coin and small things"
         + (", and with " + ", ".join(bag.title(item) for item in has["treasures"]) if has["treasures"] else "") + ".")


DO = dict(go=_go, creep=_creep_in, slip=_slip, walk=_walk, back=_back, attack=_attack, talk=_talk, search=_search, rest=_rest,
          plot=_plot, obstacle=_challenge, thing=_thing, give=_give, use=_use, pick=_pick, buy=_buy, sell=_sell, camp=_camp,
          deeper=_deeper, leave=_leave)


def _toll(run):
    return 12 * run["level"]


def _talkers(floor, room):
    return room["id"] != floor["end"] and "talk" in foes.DENIZENS[floor["denizens"]] and any("path" in foe for foe in room["foes"])


def _ids(offer):
    """Everything that can be clicked on the page, and so everything that may be done."""
    if isinstance(offer, dict) and "label" in offer:
        return {offer["id"]}
    return {key for each in (offer.values() if isinstance(offer, dict) else offer) if isinstance(each, (list, dict)) for key in _ids(each)}


def _offers(run, floor):
    room = floor["rooms"][run["here"]]
    offers = dict(actions=[], doors=[], things=[], offer=[], landing=[], walks=[], bag=_bag(run))
    if run["status"] != "exploring":
        return offers
    if run["offer"]:
        offers["offer"] = [dict(id=f"pick:{i}", label=bag.title(item), detail=treasures.text(item)) for i, item in enumerate(run["offer"])]
    elif run.get("facing"):
        offers.update(actions=_faced(run, floor, room), things=_things(run, floor, room))
    else:
        offers.update(actions=_actions(run, floor, room), doors=_door_rows(run, floor, room), things=_things(run, floor, room), landing=_stairs(run),
                      walks=[dict(id="walk:" + key, label=floor["rooms"][key]["name"], room=key) for key, way in _ways(run, floor).items() if way])
    return offers


def _bag(run):
    rows = []
    for item in run["bag"]["treasures"]:
        now = run["status"] == "exploring"
        rows.append(dict(name=bag.title(item), text=item["text"], holder=item["holder"],
                         give=[dict(id=f"give:{item['id']}:{h['id']}", label=h["name"]) for h in run["party"] if now and h["id"] != item["holder"]],
                         use=[dict(id=f"use:{item['id']}:{h['id']}", label=h["name"]) for h in run["party"] if now and bag.usable(item, h)]))
    return dict(run["bag"], curios=[dict(name=c["curio"], worth=c["worth"], wanted=c.get("wanted", False)) for c in run["bag"]["curios"]], treasures=rows,
                jars=jars.names(run["bag"].get("jars", [])))


def _skilled(run, key, label, skill, stir=0, detail=""):
    hero = events.best(_living(run), skill, run["level"])
    return dict(id=key, label=label, detail=" · ".join(filter(None, [hero["name"], skill, detail])), stir=stir)


def _faced(run, floor, room):
    facing = run["facing"]
    if facing == "hunt":
        return [dict(id="attack", label="Stand and fight", detail="They know where you are", stir=0)]
    if facing == "hidden":
        return [dict(id="attack", label="Fall on them", detail="They are surprised", stir=2),
                *(_skilled(run, f"slip:{d}", f"Slip past to the {d.lower()} door", "Stealth") for d, to in _doors(run, room).items() if to != run["from_room"]),
                dict(id="back", label="Leave unseen", detail="", stir=0)]
    actions = [dict(id="attack", label="Fight", detail="You know where it hurts" if room["id"] == floor["end"] and run.get("weak") else "", stir=2)]
    if _talkers(floor, room) and room["id"] not in run["refused"]:
        actions += [_skilled(run, f"talk:{skill}", label, skill) for skill, label in TALK]
        if run["bag"]["coin"] >= _toll(run):
            actions.append(dict(id="talk:coin", label="Pay them", detail=f"{_toll(run)} silver", stir=0))
    return actions + [dict(id="back", label="Step back", detail="", stir=1)]


def _hint(run, floor, room):
    """What gives away that something is hidden in here."""
    if room["id"] in run["searched"]:
        return ""
    if any(floor["rooms"][room["exits"][d]]["kind"] == "secret" and not floor["rooms"][room["exits"][d]]["requires"]
           and room["exits"][d] not in run["opened"] for d in room["hidden"] if room["kind"] != "secret"):
        return "A draught comes out of a wall that has no door."
    if room["clue"]:
        return "A corner of paper sticks out of a crack, too far in for a finger."
    return "One corner of the floor is much cleaner than the rest." if room["stash"] and not room["challenge"] else ""


def _actions(run, floor, room):
    key, held = room["id"], parties.guarded(_floor(run, floor), room)
    actions = plots.actions(floor["plot"], run)
    if held:
        return actions + [dict(id="attack", label="Fight them after all", detail="They hold this room", stir=2)]
    if _hint(run, floor, room):
        actions.append(_skilled(run, "search", "Search", "Perception", 1))
    if room["challenge"] and key not in run["solved"]:
        event = room["challenge"]
        actions += [dict(each, id="obstacle:" + each["id"]) for each in events.choices(event, _living(run), bag.purse(run, event))]
    if (room["kind"] in ("rest", "secret") or key in run["solved"]) and key not in run["rested"] and key not in run.get("plot", {}).get("unsafe", ()):
        actions.append(dict(id="rest", label="Take a short rest", detail="", stir=3))
    return actions


def _door_rows(run, floor, room):
    rows, shared = [], _floor(run, floor)
    for direction, to in parties.doors(shared, run).items():
        there = floor["rooms"][to]
        seen, dark = to in run["seen"], to not in run["seen"] or parties.guarded(shared, there) and to not in run["passed"]
        actions = [dict(id="go:" + direction, label="Go " + direction.lower(), detail="", stir=0)]
        if dark and run["stir"] < SEARCHING:
            actions.append(_skilled(run, "creep:" + direction, "Creep in", "Stealth", 1))
        rows.append(dict(direction=direction, name=there["name"] if seen or to in run["glimpsed"] else "", sign="" if seen else things.sign(run, there), actions=actions))
    return rows


def _things(run, floor, room):
    """Nobody puts a hand on anything while somebody stands beside it who minds."""
    held = bool(run.get("facing")) or parties.guarded(_floor(run, floor), room)
    rows = []
    for thing in room["things"]:
        ways = [] if held or thing.get("done") else events.choices(thing, _living(run), bag.purse(run, thing) | {"lure": parties.guarded(_floor(run, floor), floor["rooms"][thing["pack"]]) if "pack" in thing else False})
        rows.append({k: thing.get(k) for k in ("id", "kind", "name", "look", "close", "hint", "says", "wants", "notes")} | dict(
            done=bool(thing.get("done")), held=held, actions=[dict(way, id=f"thing:{thing['id']}:{way['id']}") for way in ways]))
    return rows


def _stairs(run):
    rows = []
    if run.get("won") and run["here"] == run["landing"]:
        harder = _next(run)
        rows.append(dict(id="deeper", label="Go deeper", detail=f"Floor {run['depth'] + 1} · Level {harder['level']} · {DIFFICULTIES[harder['difficulty']][0]}"))
        if run["bag"]["provisions"]:
            rows.append(dict(id="camp", label="Camp here", detail="Costs one night's provisions"))
        if "pedlar" in run:
            rows += [dict(id=f"buy:{i}", label="Buy " + ware["label"], detail=f"{ware['price']} silver · {ware['text']}", ware=True)
                     for i, ware in enumerate(run["pedlar"]) if ware["price"] <= run["bag"]["coin"]]
            if run["bag"]["curios"]:
                rows.append(dict(id="sell", label="Sell all small things", detail=f"{_worth(run)} silver", ware=True))
    if rows or run["here"] == run["floor"]["entrance"]:
        rows.append(dict(id="leave", label="Leave the dungeon", detail="You keep everything you carry"))
    return rows


def _player(state, hero):
    return state.agent_seats.table.buttons.get(hero["id"]).get("who_plays", "MANUAL")


def _hanging(run):
    """What hangs over the party, good and bad."""
    rows = []
    if run.get("edge"):
        rows.append("The next fight starts your way." if run["edge"] > 0 else "The next fight starts their way.")
    if run.get("curse"):
        rows.append("You are cursed. Every fight starts their way until you have rested.")
    if run.get("kindness"):
        rows.append("An old kindness watches over you. It will turn one failure into luck.")
    if run.get("weak"):
        rows.append("You know how to surprise the keeper.")
    return rows


def _show(state, run, floor):
    rooms = []
    for key in run["seen"] + [k for k in run["glimpsed"] if k not in run["seen"]]:
        r = floor["rooms"][key]
        w, h = r["plan"]["size"]
        ch = r["plan"].get("chamber")
        barred = {d: True for d, opener in r.get("barred", {}).items() if opener not in run["seen"]}
        seen = key in run["seen"]
        rooms.append(dict(id=key, name=r["name"], x=r["x"], y=r["y"], width=w, height=h, floor=r.get("floor", 0), glimpsed=not seen,
                          barred=barred if seen else {}, oneway=r.get("oneway", []) if seen else [],
                          outline=ch["outline"] if ch else [[0,0],[w,0],[w,h],[0,h]],
                          cover=run["cover"].get(key, []), hazards=ch["hazards"] if ch and seen else [], exits={d: k if k in run["seen"] else None for d, k in _doors(run, r).items()} if seen else {},
                          held=parties.guarded(_floor(run, floor), r), left=seen and sum(not t.get("done") for t in r["things"])))
    party = [dict(id=h["id"], name=h["name"], who_plays=_player(state, h), hp=mortal.hp(h), max=h["body"]["hp"], pools=arts.left(h), portrait=h["portrait"],
                  used=[v[2] for v in h["data"].get("used_up", {}).values()]) for h in run["party"]]
    room = _current(run, floor)
    text = " ".join(filter(None, [floor["plot"]["opening"] if room["kind"] == "entrance" else "",
                                   room["text"], room["mark"], room["key_text"]]))
    if room["challenge"] and room["id"] not in run["solved"]:
        text += " " + room["challenge"]["text"]
    if hint := _hint(run, floor, floor["rooms"][run["here"]]):
        text += " " + hint
    if room["foes"]:
        tokens.prepare(state, floor, room)
    return dict(**_heading(run), **_faces(state, run, floor), match=run["match"], party=party, rooms=rooms, color=floor["color"], ground=floor["ground"],
                goal=plots.describe(floor["plot"], run), text=text, message=run["message"], roll=run["roll"], facing=run.get("facing"),
                stir=dict(now=run["stir"], full=FULL, name=next(n for n, at in reversed(TRACK) if run["stir"] >= at), steps=[dict(name=n, at=at) for n, at in TRACK]),
                known=run["known"], hanging=_hanging(run), stairs=run.get("stairs", "") if run["here"] == run.get("landing") else "",
                pedlar="pedlar" in run and run["here"] == run.get("landing"), **_offers(run, floor))


def _faces(state, run, floor):
    room = _current(run, floor)
    foes = room["foes"]
    if not (run.get("watch") or parties.guarded(_floor(run, floor), room)):
        return dict(here=room["id"], foes=[], painting=False)
    table = state.agent_seats.table
    painting = tokens.painting(table, foes)
    faces = table.token_urls([tokens.key(f) for f in foes])
    return dict(here=room["id"], painting=painting,
                foes=[dict(name=f["name"], portrait=faces.get(tokens.key(f))) for f in foes])
