"""What arts really do, measured over 5,712 fights (outcomes.json): how often each connects and how much of its harm gets through."""
from __future__ import annotations

from functools import lru_cache
from hashlib import blake2s
import json
from pathlib import Path
import re


def family(source: str) -> str:
    """Remove compiler instance IDs. Preserve the technique and its selected mode."""
    source = re.sub(r"^action:typed\.[0-9a-f]+\.", "", source)
    source = re.sub(r"^weapon\.held\.[0-9a-f]+_weapon_", "weapon.", source)
    source = re.sub(r"[._]copy\d+", "", source)
    source = re.sub(r"\+[0-9a-f]{8,}$", "", source)
    return source


def key(art: str) -> str:
    return blake2s(art.encode(), digest_size=8).hexdigest()


@lru_cache(maxsize=4096)
def signature(source: str) -> str:
    return key(family(source))


def category(art: str, reach: int, attack: bool, chance: float) -> str:
    if art.startswith("weapon."):
        return "weapon"
    if attack:
        return "ranged" if reach > 15 else "melee"
    return "save" if chance < 1 else "direct"


def distance_band(feet: int, reach: int) -> str:
    if feet <= 5:
        return "contact" if reach > 10 else "inside"
    if feet <= 15:
        return "near"
    if reach >= 120 and feet > reach / 3:
        return "far"
    return "apart" if feet > 60 else "middle"


def accuracy(info: dict, armor: int) -> float:
    bonus = info.get("attack_bonus")
    if bonus is None:
        return (info.get("hit_percent") or 65) / 100
    return max(.05, min(.95, (21 + bonus - armor) / 20))


@lru_cache(maxsize=1)
def model():
    return json.loads(Path(__file__).with_name("outcomes.json").read_text(encoding="utf-8"))


def predict(table, code, kind, band, armor, chance):
    """Estimate chance of dealing damage and its magnitude given a connection.

    Stored values are ratios to the sheet's prediction, in thousandths.
    Condition on reach and apparent armour, shrinking sparse splits to the
    broader delivery class. No person, map or opponent identifier is stored.
    """
    prior = table["delivery"].get(kind, (1000, 1000, 0))
    frequency, output, collateral = table["techniques"].get(code, prior)
    if band:
        broad = table["range"].get(kind + "/" + band, (1000, 1000))
        local = table["range"].get(code + "/" + band, broad)
        armor_adj = table["armor"].get(kind + "/" + str(armor // 3), (1000, 1000))
        frequency *= (broad[0] + local[0]) / 2000 * (armor_adj[0] / 1000) ** .5
        output *= (broad[1] + local[1]) / 2000 * (armor_adj[1] / 1000) ** .5
    probability = min(1., max(.01, chance * frequency / 1000))
    potency = min(2.4, max(.12, output / 1000 * chance / probability))
    return probability, potency, collateral / 1000


@lru_cache(maxsize=16384)
def forecast(source: str, reach: int, attack: bool, chance: float, feet: int, armor: int, situational=True):
    art = family(source)
    kind = category(art, reach, attack, chance)
    band = distance_band(feet, reach) if situational else None
    return predict(model(), signature(source), kind, band, armor, chance)
