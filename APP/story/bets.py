"""Money on a bout that others have in front of the player, in what they pay with at home.

How good a side is goes by its levels, as the game's own fights turn out: one level more wins about seven times in ten, two nearly
nine. Whoever holds the stakes keeps a tenth. A bet is laid as the bout begins, with a press or in the player's own words. If it is a friend's bout, it waits for the friend all the same.
"""
from __future__ import annotations

import json
import re

from . import standing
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
    return int(standing.has(scene)) if standing.of(scene) else 0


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
