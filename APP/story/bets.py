"""Money at the tables of the great cities, or on a bout that others have in front of the player.

How good a side is goes by its levels, as the game's own fights turn out: one level more wins about seven times in ten, two nearly
nine. Whoever holds the stakes keeps a tenth. A bet is laid as the bout begins, with a press or in the player's own words. If it is a friend's bout, it waits for the friend all the same.
"""
from __future__ import annotations

import json
import re

from . import cities, jungle, mortal, standing
from .great import NUMBER
from .world import listed

KEEPS, BETTER = .9, 2.5  # the part of a stake that is played for, and how much likelier each level makes it to win
LAYS = re.compile(r"\b(bets?|betting|wagers?|stakes?|puts?|lays?|backs?)\b", re.I)
ASKED = "About to fight: {}, against {}\nWhat they do: {}\nAnswer:"
BETS = """Two sides in a story are about to fight, and somebody looks on. You read what that one does next and answer one question: what do they bet on, and how much? NOTHING if they do not bet, or name no sum.

""" + "\n\n".join(ASKED.format(one, other, does) + " " + answer for one, other, does, answer in (
    ("Shen Lan", "Brother Qi", "I put twenty merit on Shen Lan.", "Shen Lan wins | 20"), ("Cook Hu", "Wen Tao", "Five on the thin one, I say, and nod at Wen Tao", "Wen Tao wins | 5"),
    ("Shen Lan", "Brother Qi", "I slip Brother Qi ten merit so that they let Shen Lan win", "NOTHING"), ("Lu Shan", "Kuang Ren", "I ask who holds the bets", "NOTHING"),
    ("Cook Hu", "Shen Lan", "I bet a dozen gold that Shen Lan goes down first", "Shen Lan loses | 12"), ("Wen Tao", "Lu Shan", "I back Lu Shan with everything I have", "Lu Shan wins | 99999"),
    ("Cook Hu", "Shen Lan", "I tell them that I lost 30 on Shen Lan last week", "NOTHING"), ("Lu Shan", "Kuang Ren", "Two merit against Lu Shan", "Lu Shan loses | 2")))
STAKE = 'root ::= "NOTHING" | ({}) (" wins | " | " loses | ") [1-9] [0-9]? [0-9]? [0-9]? [0-9]?'
WON = " {name} had {stake} on {whom}, and is paid {gets} more than that. A line of the passage goes to that."
LOST = " {name} had {stake} on {whom}, and it is gone. A line of the passage goes to that."
BACK = " {name} had {stake} on {whom}, and gets that back, and nothing more."


def pays(sides: list[list[int]]) -> list[float]:
    """What comes back for each one that is laid on either side, by the levels of those who stand on it."""
    ours, foes = map(sum, sides)
    return [max(1.1, round(KEEPS * (1 + BETTER ** -more), 1)) for more in (ours - foes, foes - ours)]


def purse(scene) -> int:
    """What they could lay here."""
    return int(standing.has(scene)) if standing.of(scene) and not jungle.inside(scene) else 0


def view(scene, now: dict, levels: list[list[int]]) -> dict | None:
    """What may be laid here, and what it pays."""
    return {"unit": standing.of(scene)["unit"], "has": has, "pays": pays(levels)} if now["bout"] and (has := purse(scene)) else None


def said(scene, sides: list[str], words: str, ask) -> str:
    """The bet in the player's own words, as the page sends it: the side, and how much."""
    if not (LAYS.search(words) or NUMBER.search(words)) or not purse(scene):
        return ""
    what, _, much = ask(BETS, ASKED.format(*sides, words), STAKE.format(" | ".join(map(json.dumps, sides)))).partition(" | ")
    return f"bet {int(what in (f'{sides[1]} wins', f'{sides[0]} loses'))} {much}" if much else ""


def settle(scene, marks: list[dict], bet: list[int], sides: list[list[dict]], levels: list[list[int]], won: int | None) -> str:
    """The bout is over. Returns what the game master is told of the bet."""
    side, stake = bet
    stake = min(stake, purse(scene))
    words = {"name": scene.actor["name"], "stake": standing.says(scene, stake), "whom": listed(sides[side])}
    gets = round(stake * (pays(levels)[side] - 1), None if standing.of(scene)["unit"] == "merit" else 2)
    if won is None or won == side and not gets:  # what a tally or two on the better one wins is less than a tally
        return BACK.format(**words)
    standing.pay(scene, marks, gets if won == side else -stake, f"the bet on {words['whom']}")
    return (WON if won == side else LOST).format(gets=standing.says(scene, gets), **words)


# In a gambling house

COIN = re.compile(r"\b(silver|coppers?|cash|CC|ST|GT|one|two|three|four|five|six|seven|eight|nine|eleven|dozen|all|everything)\b", re.I)
PLAYS = """Somebody is in a gambling house. Which bet do they lay now, for how much, in which coin? Copy the game and bet from the table. CC is copper, ST silver, GT gold. An unnamed coin is copper. NOTHING if they name no sum, only ask or watch, or speak of an earlier bet.

On the table: Through the Breach: the red boat; Through the Breach: the black boat
What they do: Five silver on red.
Answer: Through the Breach: the red boat | 5 ST

On the table: A Service for Two: two cranes; A Service for Two: two carp
What they do: I ask what a gold on the carp would pay.
Answer: NOTHING

On the table: A Service for Two: two cranes; A Service for Two: two carp
What they do: I push ten towards the cranes.
Answer: A Service for Two: two cranes | 10 CC

On the table: The Crossing: left bank; The Crossing: right bank
What they do: Everything I have on the left bank.
Answer: The Crossing: left bank | ALL"""
LAID = 'root ::= "NOTHING" | ({}) " | " ("ALL" | [0-9]+ " " ("CC" | "ST" | "GT"))'


def tables(scene) -> list[dict]:
    return [] if jungle.inside(scene) else [one for one in cities.here(scene).get("tables", ()) if one["at"] == scene.place["name"]]


def page(scene) -> str:
    return "\n".join(f"{game['title']}, stakes {mortal.coins(game['low'])} to {mortal.coins(game['high'])}. {game['how']} For one, stake included: " + "; ".join(f"{what} pays {pay:g}" for what, pay, _ in game["bets"]) + ". Only the game settles a bet." for game in tables(scene))


def lays(scene, words: str, ask) -> str:
    """Settle a bet at the table where the character stands. These stakes always come out of their purse, never their merit."""
    if not (LAYS.search(words) or NUMBER.search(words) or COIN.search(words)) or not (games := tables(scene)):
        return ""
    bets = {f"{game['title']}: {what}": (game, what, pay, chance) for game in games for what, pay, chance in game["bets"]}
    laid = re.fullmatch(r"(.+) \| (ALL|\d+ (?:CC|ST|GT))", ask(PLAYS, f"On the table: {'; '.join(bets)}\nWhat they do: {words}\nAnswer:", LAID.format(" | ".join(map(json.dumps, bets)))))
    if not laid or laid[1] not in bets:  # no bet, or a game master who does not keep to the form
        return ""
    one, much = scene.actor, laid[2]
    game, what, pay, chance = bets[laid[1]]
    if much == "ALL":
        much = f"{one['data']['coin']} CC"
    count, unit = much.split()
    stake = int(count) * mortal.COINS[unit]
    if not game["low"] <= stake <= game["high"] or stake > one["data"]["coin"]:
        reason = f"stakes run from {mortal.coins(game['low'])} to {mortal.coins(game['high'])}" if not game["low"] <= stake <= game["high"] else f"{one['name']} has only {mortal.coins(one['data']['coin'])}"
        scene.marks.append({"type": "coin", "text": f"No bet: {reason}"})
        return f"(The dealer refuses {much} on {what} and says why: {reason}. No money changes hands.)"
    scene.on_coin(scene.marks, one["name"], f"-{stake} CC", f"on {what}")
    result = "loses the stake"
    if mortal.chance.random() * 100 < chance:
        paid = round(stake * pay)
        scene.on_coin(scene.marks, one["name"], f"+{paid} CC", f"from {game['title']}")
        result = f"wins and gets {mortal.coins(paid)} back, stake included"
    return f"(At {game['title']}, {one['name']} lays {much} on {what} and {result}. Show how it falls and the money changing hands.)"
