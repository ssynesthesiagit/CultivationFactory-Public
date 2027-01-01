"""One floor per opening. The caller keeps time, people and actual treasure."""
import path_keys
from combat import creatures
from combat.gate5_service import FACTORY_ACTOR_PREFIX
from combat.land import make_map
from combat.tabletop import to_battlefield
from creation import sheet
from story import arena, arts, mortal, roads

from . import draft, events, foes, tokens

WALK, ATTEMPT, BATTLE = 5, 10, 10


def floor(plan, ground=None):
    """Give a cached drawing fresh progress. Ground maps room ids to combat.land plans."""
    rooms = {}
    for key, room in plan["rooms"].items():
        site = (ground or {}).get(key, room["plan"])
        if "chamber" in site:
            site = dict(site, chamber=site["chamber"].copy())
        rooms[key] = dict(room, plan=site)
    return dict(plan, rooms=rooms, opened=[], found=[], shut={}, solved=[], cleared=[], taken={}, parties=[])


def enter(floor, people, person):
    """Resolve Story ids once. Each person has id, name, body and data.project for the board."""
    party = band(floor, [person(i) for i in people])
    floor["parties"].append(party)
    return party


def band(floor, heroes):
    start = floor["entrance"]
    return dict(party=heroes, here=start, seen=[start], status="exploring",
                level=floor["level"], rested=[], searched=[], cover={}, message="", roll=None)


def living(party):
    return [h for h in party["party"] if mortal.hp(h)]


def present(floor, party):
    return [p for p in floor["parties"] if p["here"] == party["here"] and p["status"] != "lost"]


def result(floor, party, minutes=0, **details):
    return dict(elapsed=minutes, casualties=[], claims=[],
                witnesses=[h.get("id") for p in present(floor, party) for h in living(p)], **details)


def exits(floor, party, room):
    return events.doors(room, floor["opened"], dict(seen=party.get("seen", ()), shut=floor.get("shut", {})))


def doors(floor, party):
    room = floor["rooms"][party["here"]]
    ways = exits(floor, party, room)
    held = guarded(floor, room) and room["id"] not in party.get("passed", ())
    if held or room["challenge"] and party["here"] not in floor["solved"]:
        return {d: key for d, key in ways.items() if key in party["seen"]}
    return ways


def guarded(floor, room):
    return bool(room["foes"]) and room["id"] not in floor["cleared"] and room["id"] != floor.get("lured")


def move(floor, party, remaining, to):
    if (remaining < WALK or party["status"] != "exploring" or party.get("watch")
            or to not in doors(floor, party).values()):
        return result(floor, party)
    first = to not in party["seen"]
    party.update(from_room=party["here"], here=to)
    if first:
        party["seen"].append(to)
    return result(floor, party, WALK, first=first, guarded=guarded(floor, floor["rooms"][to]))


def claim(floor, party, which="find"):
    """A claim is a receipt. Only the caller makes or transfers an item."""
    out = result(floor, party)
    key = party["here"]
    room = floor["rooms"][key]
    slot = key + ":" + which
    if (party["status"] != "exploring" or len(present(floor, party)) != 1 or party.get("watch")
            or guarded(floor, room) or room["challenge"] and key not in floor["solved"]
            or not room[which] or slot in floor["taken"]):
        return out
    who = living(party)[0].get("id")
    floor["taken"][slot] = who
    out["claims"].append(dict(who=who, room=key, find=room[which]))
    return out


def check(party, hero, skill, more=0, edge=""):
    roll = party["roll"] = mortal.check(hero, skill, roads.hard(party["level"], hero) + more, edge) | {"who": hero["name"]}
    if not roll["passed"] and party.get("kindness"):
        party["kindness"] -= 1
        roll.update(passed=True, gift="An old kindness turns it to your side")
    return roll["passed"]


def wound(party, heroes, by):
    """Blows that do not come out of a fight. Who falls, and to what."""
    fallen, blows = [], {}
    for hero in heroes:
        loss, _ = mortal.roll(roads.harm(party["level"], hero) or f"{1 + party['level'] // 4}d6")
        blows[hero["id"]] = hero, blows.get(hero["id"], (hero, 0))[1] + loss
    for hero, loss in blows.values():
        if mortal.hurt(hero, loss):
            fallen.append(dict(who=hero["id"], by=by))
        party["message"] += f" {hero['name']} takes {loss} damage."
    if not living(party):
        party["status"] = "lost"
    return fallen


def search(floor, party, remaining):
    room = floor["rooms"][party["here"]]
    if remaining < 60 or party["status"] != "exploring" or room["id"] in party["searched"]:
        return result(floor, party)
    out = result(floor, party, 60)
    message = ""
    if check(party, events.best(living(party), "Perception", party["level"]), "Perception"):
        party["searched"].append(room["id"])
        message = events.discover(room, floor["rooms"], floor["found"], floor["opened"])
        if room["stash"] and not room["challenge"]:
            out["claims"] = claim(floor, party, "stash")["claims"]
    party["message"] = message
    return out


def prize(floor, party, effect):
    claims = claim(floor, party, "stash")["claims"] if effect["success"] else []
    if effect["give"]:
        claims.insert(0, dict(who=living(party)[0].get("id"), room=party["here"], find=effect["give"]))
    return claims


def challenge(floor, party, remaining, action):
    key = party["here"]
    room = floor["rooms"][key]
    if remaining < ATTEMPT or party["status"] != "exploring" or not room["challenge"] or key in floor["solved"]:
        return result(floor, party)
    out = result(floor, party, ATTEMPT)
    effect = events.attempt(room["challenge"], action, living(party), lambda *roll: check(party, *roll), party, floor["shut"])
    floor["solved"].append(key)
    party["message"] = effect["text"]
    if not effect["rest"]:
        party["rested"].append(key)
    out.update({k: effect[k] for k in ("price", "failed")})
    if effect["fight"]:
        party["prize"] = {k: effect[k] for k in ("give", "success")}
    else:
        out["claims"] = prize(floor, party, effect)
    out["casualties"] = wound(party, effect["hurt"], room["name"])
    if party["status"] != "lost" and effect["fight"]:
        party["watch"] = room["watch"][:1] if effect["solo"] else room["watch"]
        if effect["solo"]:
            party["solo"] = effect["solo"]["id"]
    return out


def starting(hero):
    data = hero["data"]
    cp = {path_keys.CORE_IDS[path_keys.pool_key(name)]: n for name, n in arts.left(hero).items()}
    cp[arena.HIT_DICE] = hero["body"]["level"] - data.get("dice", 0)
    cp.update({k: use[0] for k, use in data.get("used_up", {}).items()})
    return dict(current_hp=mortal.hp(hero), cp=cp)


def after(hero, actor, uses):
    body, left = hero["body"], actor.resources
    spent = {name: n - left[path_keys.CORE_IDS[path_keys.pool_key(name)]] for name, n in body["pools"].items()}
    hero["data"].update(hurt=body["hp"] - max(0, actor.current_hp), spent=spent, used_up=uses,
                        dice=body["level"] - left.get(arena.HIT_DICE, body["level"]))


def current(run, floor):
    room = floor["rooms"][run["here"]]
    if run.get("watch"):
        return dict(room, foes=run["watch"], watch=run["watch"])
    return room


def board(floor, party, room):
    plan = room["plan"]
    if "chamber" in plan:
        plan["chamber"]["doors"] = list(exits(floor, party, room))
    drawn = make_map(plan, int(room["id"]))
    party["cover"][room["id"]] = [[int(p["x"]), int(p["y"])] for p in drawn["props"]]
    return drawn


def begin(state, floor, party, room, players, opponent=None):
    ours = [h for h in living(party) if "solo" not in party or party["solo"] == h["id"]]
    theirs = living(opponent) if opponent else []
    pack = [] if opponent else room["foes"]
    guests = {}
    for foe in pack:
        aid = FACTORY_ACTOR_PREFIX + f"guest-{foe['seed']}"
        if "picture" in foe:
            from creatures.residents import page
            guests[aid] = page(state.creation.rules(), foe)
        elif "build" in foe:
            guests[aid] = creatures.sheet(foe["build"])
        else:
            rules = state.creation.rules()
            guests[aid] = sheet.grown(rules, draft(rules, foe), aid)[0]
    starts = {arena.actor(h): starting(h) for h in ours + theirs}
    rivals = [aid for aid, foe in zip(guests, pack) if foe.get("rival")]
    enemies = [arena.actor(h) for h in theirs] or [k for k in guests if k not in rivals]
    edge = party.pop("edge", -1 if party.get("curse") else 0)
    field = to_battlefield(board(floor, party, room))
    if floor["style"].startswith("god_"):
        field["labyrinth"] = floor["style"].removeprefix("god_").title()
    elif pack and "divinity" in pack[0].get("build", pack[0]):
        field["labyrinth"] = pack[0].get("build", pack[0])["divinity"]["part"]
    field["tabletop"]["dungeon_tokens"] = {aid: tokens.key(foe) for aid, foe in zip(guests, pack)}
    if "id" in party:
        field["tabletop"]["dungeon"] = dict(id=party["id"], room=room["name"])
    match = state.agent_seats.start_fight(
        who_plays={h["data"]["project"]: players(h) for h in ours},
        project_ids=[h["data"]["project"] for h in ours], opponent_actor_ids=enemies,
        neutral_actor_ids=rivals, relations=foes.feud(rivals),
        surprised=(list(guests) or enemies) if edge > 0 else [arena.actor(h) for h in ours] if edge < 0 else [],
        starts=starts, guests=guests, battlefield=field, more_fights=True, display_name=room["name"],
        match_seed=f'{floor["seed"]}-{room["id"]}')
    return match["match_id"]


def finish(floor, party, engine, opponent=None):
    """Settle either a played board or an automatic encounter from the same final positions."""
    terminal = engine.state.terminal_result
    winner = terminal.winning_team_id
    out = result(floor, party, BATTLE, winner=winner, reason=terminal.reason)
    teams = [party, opponent] if opponent else [party]
    people = {arena.actor(h): h for p in teams for h in living(p)}
    actors = engine.state.actors
    down = [aid for aid, actor in actors.items() if actor.current_hp <= 0]
    strikes = {}
    if down:
        for hit in engine.events:
            if hit.event_type == "DAMAGE_COMMITTED" and hit.payload.get("hp_damage") and hit.payload["remaining_hp"] == 0:
                strikes.update(dict.fromkeys(hit.target_ids, hit.actor_id))

    def identity(aid):
        if aid in people:
            return people[aid]["id"]
        if aid in actors:
            return actors[aid].display_name

    for aid, hero in people.items():
        if aid in actors:
            after(hero, actors[aid], arena.uses(engine, aid))
    for aid in down:
        out["casualties"].append(dict(who=identity(aid), by=identity(strikes.get(aid))))
    for side, team in zip(arena.TEAMS, teams):
        if not living(team) or winner and winner != side:
            team["status"] = "lost"
    if not opponent:
        key = party["here"]
        watch = party.pop("watch", None)
        party.pop("solo", None)
        won = party.pop("prize", None)
        if winner == arena.TEAMS[0] and won:
            out["claims"] = prize(floor, party, won)
        elif winner == arena.TEAMS[0] and not watch:
            floor["cleared"].append(key)
        elif not winner and won:
            floor["solved"].remove(key)
    if not winner and party["status"] != "lost":
        party["here"] = party.get("from_room", floor["entrance"])
    return out


def fight(floor, party, remaining, state, opponent=None):
    """Play both sides locally. Pass a second party to contest the room instead of its guards."""
    room = current(party, floor)
    if (remaining < BATTLE or party["status"] != "exploring" or
            (opponent is None and not (party.get("watch") or guarded(floor, room))) or
            (opponent is not None and (opponent is party or opponent not in present(floor, party)))):
        return result(floor, party)
    mid = begin(state, floor, party, room, lambda h: "LOCAL_AUTO", opponent)
    session = state.combat._load_session(mid)
    while not session.engine.state.terminal_result:
        state.combat.local_step(mid, session=session, include_match=False)
    return finish(floor, party, session.engine, opponent)
