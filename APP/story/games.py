"""Games played for a stake or a favour, one throw at a time."""
from functools import cache
from pathlib import Path
from random import Random
import re

from . import feasts, houses, jungle, lessons, mortal, purse, sagas
from .world import DAY, named, plain

THINGS = re.compile(r"^A (?:hinge|marrow spoon|little square|little iron ring|paper ship|painted strip of hide)\b")
SIT = """Does the player sit down to play? Answer PLAY, the game number and the stake in copper (use the minimum unless specified). NO for watching, asking or anything else."""
MOVE = """Which move does the player describe? Answer MOVE and its number, CHEAT for cheating, LEAVE for conceding or declining, NO for anything else."""


@cache
def every():
    games = {}
    for head, rows, _ in houses.blocks(Path(__file__).with_name("games.md").read_text()):
        name, lands, where, stakes = head.split(" | ")
        g = games[name] = dict(feasts.fields(rows, "Move", "Tell", "Master"), name=name, lands=lands.split(", "),
                               where=where, stakes=list(map(int, stakes.split())))
        g["moves"] = {move: (skill, beats[6:].split(", "), seen) for move, skill, beats, seen in g["Move"]}
        g["masters"] = {who.split(", ")[0]: (who, home, int(edge), why) for who, home, edge, why in g["Master"]}
    return games


def resident(scene, name):
    for game in every().values():
        if name in game["masters"]:
            world = scene.world
            if found := world.one("SELECT id FROM thing WHERE kind='person' AND name=?", name):
                return world.thing(found["id"])
            who, home, _, why = game["masters"][name]
            return world.thing(world.add("person", name, f"{who}. Plays {game['name']} for {why}", place=sagas._place(world, home),
                                         region=home.split(", ")[0], data=dict(level=0, age=int(who.rsplit(", ", 1)[1]))))


def here(scene):
    land, town, world = scene.land["key"], sagas._town(scene), scene.world
    if town:
        yield from tables(world, land, town, plain(scene.place["name"] + " " + scene.place["about"]))


def ready(world, town, g):
    return Random(f"{world.seed} {town} {world.now // DAY} {g['name']}").randrange(3) == 0


def tables(world, land, town, at):
    for g in every().values():
        if land == "jungle" and town not in jungle.EDGE:
            g = g | {"stakes": [0, 0]}  # no coin inside
        if not {land, "everywhere"}.intersection(g["lands"]):
            continue
        if not re.search(rf"\b{plain(g['where'])}s?\b", at):
            continue
        master = next((n for n, (_, home, _, _) in g["masters"].items() if home == f"{land}, {town}"
                       and not world.one("SELECT 1 FROM thing WHERE name=? AND state IN ('gone','dead')", n)), "")
        yield g, master, bool(master) or ready(world, town, g)


def public(party, who, words):
    m = party.get("game")
    return "I make my choice." if m and m["friend"] and who == m["players"][0] and not m.get("invite") else words


def score(m):
    return f"{m['name']} · {m['names'][0]} {m['points'][0]} – {m['points'][1]} {m['names'][1]}"


def view(scene):
    if m := scene.party["data"].get("game"):
        moves = list(every()[m["name"]]["moves"])
        if m.get("invite"):
            moves = ["I accept.", "I decline."]
        return dict(score=score(m), moves=moves if scene.actor["id"] == m["turn"] else [],
                    beats={n: ", ".join(beats) for n, (_, beats, _) in every()[m["name"]]["moves"].items()})


def page(scene):
    lines = [f"{one['name']} has earned {prize}" for one in scene.living for prize in one["data"].get("prizes", [])]
    if m := scene.party["data"].get("game"):
        g = every()[m["name"]]
        stake = f"Stake each: {m['stake']} copper." if m["stake"] else "Play for what was agreed, without money."
        lines.append(f"{score(m)}. {stake} {g['Rounds']}. Stop before the next choice.")
        if not m["friend"]:
            lines.append(f"Show {m['names'][1]} doing this now without explaining it: {m['sign']}")
    elif offer := next(((g, who) for g, who, ready in here(scene) if ready), None):
        g, who = offer
        low, high = g["stakes"]
        stakes = f" for {low} to {high} copper" if high else ""
        lines.append(f"In passing: {who or 'Somebody'} wants an opponent at {g['name']}{stakes}. {g['Played']}")
    elif town := sagas._town(scene):
        dice = Random(f"{scene.world.seed} {town} {scene.world.now // DAY} players")
        if not dice.randrange(4):
            land = scene.land["key"]
            local = [g for g in every().values() if {land, "everywhere"}.intersection(g["lands"])]
            hosts = [g for g in local if any(home == f"{land}, {town}" for _, home, _, _ in g["masters"].values())]
            g = dice.choice(hosts or local)
            if hosts or ready(scene.world, town, g):
                lines.append(f"Someone passes on the way to play {g['name']} at the {g['where']}.")
    return "\n".join(lines)


def meant(scene, words, ask):
    if m := scene.party["data"].get("game"):
        if scene.actor["id"] not in m["players"]:
            return
        if re.search(r"\b(concede|quit|decline|give up|walk away|leave the game)\b", words, re.I):
            return "game", "LEAVE"
        if scene.actor["id"] != m["turn"]:
            return "game", "WAIT"
        if m.get("invite"):
            return "game", "ACCEPT" if re.search(r"\b(yes|I accept|I agree|deal|count me in|I.m in)\b", words, re.I) else "WAIT"
        g = every()[m["name"]]
        for move in g["moves"]:
            if plain(words) == plain(move):
                return "game", move
        if (re.search(r"\b(cheat|trick|rig|hide|slip|secretly|palm|switch|play|use|try|take|move|make|throw|choose|trace|fold)\b", words, re.I)
                or lessons._nouns(words) & lessons._nouns(g["Cheat"] + " " + " ".join(row[3] for row in g["Move"]))
                or any(plain(move) in plain(words) for move in g["moves"])):
            moves = [f"{i}. {n}: {seen}" for i, (n, _, _, seen) in enumerate(g["Move"])]
            reply = ask(MOVE, "\n".join([*moves, g["Cheat"], "Player: " + words]), 'root ::= "NO" | "LEAVE" | "CHEAT" | "MOVE " [0-9]')
            if (r := re.match(r"MOVE (\d+)\b", reply)) and int(r[1]) < len(moves):
                return "game", list(g["moves"])[int(r[1])]
            if reply in ("LEAVE", "CHEAT"):
                return "game", reply
        if m["friend"]:
            return "game", "WAIT"
    elif re.search(r"\b(play|sit|challenge|stake|game|round|deal me in|take .+ on)\b", words, re.I):
        friend = next((one for one in scene.living if one != scene.actor and named(one["name"], words)), None)
        options = [(g, master) for g, master, ready in here(scene) if ready or friend]
        if options:
            lines = [f"{i}. {g['name']}, {g['stakes']} copper, {who or 'a local'}" for i, (g, who) in enumerate(options)]
            reply = ask(SIT, "\n".join([*lines, scene.last, "Player: " + words]), 'root ::= "NO" | "PLAY " [0-9]+ " " [0-9]+')
            if (r := re.match(r"PLAY (\d+) (\d+)\b", reply)) and int(r[1]) < len(options):
                return "game", (*options[int(r[1])], friend, int(r[2]))


def plan(m, g):
    dice = mortal.chance
    temper, move, sign = g["Tell"][m["temper"]] if dice.randrange(3) else dice.choice(g["Tell"])
    m.update(move=move, sign=sign, cheats=bool(re.search("sly|crook|greed|bold|desperate|shifty|reckless", temper, re.I) and not dice.randrange(4)))


def sit(scene, marks, g, master, friend, stake):
    one, name = scene.actor, g["name"]
    low, high = g["stakes"]
    if not low <= stake <= high or not purse.charge(scene, marks, stake, "CC", name):
        return f"No game. They need {low} to {high} copper each, and must be able to pay."
    m = scene.party["data"]["game"] = dict(name=name, players=[one["id"]], names=[one["name"], friend["name"] if friend else master or "The local"],
                                          turn=one["id"], points=[0, 0], stake=stake, friend=bool(friend), edge=0)
    if friend:
        m.update(invite=True, turn=friend["id"])
        m["players"].append(friend["id"])
        return f"Wait for {friend['name']} to accept the stake of {stake} copper or decline."
    why = ""
    if master:
        person = resident(scene, master)
        scene.world.learns(scene.ids, person["id"])
        m.update(master=person["id"], edge=g["masters"][master][2])
        why = person["about"] + " " + " ".join(scene.world.notes(person["id"], "fact", 1))
    m["temper"] = mortal.chance.randrange(len(g["Tell"]))
    plan(m, g)
    return f"Show how to play. {g['Played']} {why} {g['Told']}"


def finish(scene, marks, m, side):
    world, g = scene.world, every()[m["name"]]
    del scene.party["data"]["game"]
    winner = m["names"][side]
    if side < len(m["players"]):
        scene.on_coin(marks, winner, f"+{m['stake'] * (1 if m.get('invite') else 2)} CC", m["name"])
    if m.get("invite"):
        return "The invitation lapses. The stake is returned."
    told = f"{score(m)}. {winner} wins."
    if not side and "master" in m:
        world.note(m["master"], f"Lost at {m['name']} to {winner}.")
        key = "prize " + m["name"]
        if not world.setting(key):
            world.set(key, scene.actor["id"])
            scene.actor["data"].setdefault("prizes", []).append(g["Prize"])
            if item := THINGS.match(g["Prize"]):
                scene.on_item(marks, item[0], g["Prize"], winner)
            told += " Give them " + g["Prize"]
    return told


def act(scene, marks, choice):
    party, one = scene.party["data"], scene.actor
    if "game" not in party:
        return None, sit(scene, marks, *choice)
    m = party["game"]
    g, side = every()[m["name"]], m["players"].index(one["id"])
    if choice == "WAIT":
        return None, "No move yet. Leave the score and the players in place."
    if choice == "LEAVE":
        return None, finish(scene, marks, m, 0 if m.get("invite") else 1 - side)
    if choice == "ACCEPT":
        if not purse.charge(scene, marks, m["stake"], "CC", m["name"]):
            return None, finish(scene, marks, m, 0)
        del m["invite"]
        m["turn"] = m["players"][0]
        return None, "Both stakes are down. Let them choose in secret. " + g["Played"]
    if m["friend"] and not side:
        m.update(move=choice, turn=m["players"][1])
        return None, "The first choice is made in secret. Wait for the other."
    other = next((p for p in scene.living if p["id"] == m["players"][0]), None) if side else None
    theirs, moves = m["move"], g["moves"]
    if choice == "CHEAT" or theirs == "CHEAT" or m.get("cheats"):
        how, sign, caught = g["Cheat"].split(" | ")
        cheat = choice == "CHEAT"
        opposing = "Perception" if cheat else "Sleight of Hand"
        dc = 12 + (mortal.able(other, opposing)[2] if other else m["edge"])
        roll = mortal.staked(mortal.check(one, "Sleight of Hand" if cheat else "Perception", dc), "the trick")
        won = roll["passed"]
        trickster = m["names"][side if cheat else 1 - side]
        text = f"{trickster} cheats: {how}. " + (f"Caught: {sign}. {caught}" if cheat != won else "Nobody notices.")
    else:
        skill, beats, seen = moves[choice]
        ability, counters, shown = moves[theirs]
        dc = mortal.chance.randint(1, 20) + (mortal.able(other, ability)[2] if other else m["edge"])
        lead = (theirs in beats) - (choice in counters)
        roll = mortal.staked(mortal.check(one, skill, dc - 5 * lead), "the round")
        won, text = roll["passed"], f"{one['name']} plays {choice}: {seen} {m['names'][1-side]} plays {theirs}: {shown}"
    win = side if won else 1 - side
    m["points"][win] += 1
    text += f" {m['names'][win]} takes the round. "
    rounds, rule = g["Rounds"].split(", ")
    limit = 2 if rule == "first to 2" else int(rounds) // 2 + 1
    if sum(m["points"]) == int(rounds) or rule != "most" and max(m["points"]) == limit:
        return roll, text + finish(scene, marks, m, m["points"].index(max(m["points"])))
    m["turn"] = m["players"][0]
    if not m["friend"]:
        plan(m, g)
    return roll, text
