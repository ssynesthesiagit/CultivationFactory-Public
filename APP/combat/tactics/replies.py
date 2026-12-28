"""How much damage a visible enemy may return after one turn at this distance."""
from __future__ import annotations

from bisect import bisect_left
from functools import lru_cache
from pathlib import Path
import json

LIMITS = (5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 75, 80, 85, 90, 95, 105, 120, 150, 200, 10000)


def band(feet):
    return LIMITS[min(bisect_left(LIMITS, feet), len(LIMITS) - 1)]


def style(reach):
    return "opening" if not reach else "close" if reach <= 10 else "short" if reach <= 35 else "long"


@lru_cache(maxsize=1)
def learned():
    return json.loads(Path(__file__).with_name("replies.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1024)
def reply(feet, nearest, observed):
    """One-turn exposure and closing odds, with a prior for sparse situations.

    Return lost life as a fraction of full HP, the probability that the
    opponent ends within 35/90 feet, and its average forward progress.
    """
    data = learned()["bands"]
    suffix = f"/{int(nearest)}/{band(feet)}"
    general = data.get("any" + suffix) or data.get(f"any/1/{band(feet)}")
    if general is None:
        return .05, float(feet <= 65), float(feet <= 120), min(25, feet)
    specific = data.get(style(observed) + suffix, general)
    weight = specific[0] / (specific[0] + 140)
    mean = [a + weight * (b - a) for a, b in zip(general, specific)]
    return mean[2] / 1000, mean[3] / 1000, mean[4] / 1000, mean[5]



# The only learned quantities below are counts of how much life was lost
# in the opponent's next turn. The zero outcome is a bucket of its own.
LOSS = (0., .05, .12, .2, .3, .42, .55, .7, .85, 1.)


def bucket(fraction):
    if fraction <= 0:
        return 0
    return min(range(1, len(LOSS)), key=lambda i: abs(LOSS[i] - fraction))


def company(gap):
    return bisect_left((10, 20, 30, 50, 5000), gap)


def together(feet, gap):
    return f"{bisect_left((15, 35, 60, 90, 120), feet)}/{company(gap)}"


def shared_loss(feet, gap):
    """Expected HP fraction lost on turns in which a second ally was also hit."""
    return learned()["joint"].get(together(feet, gap), 0.)


def situations(feet, nearest, observed, strongest, hurt, gap=10000):
    """Condition on things a fighter can actually have seen during play."""
    distance = bisect_left((5, 15, 35, 60, 90, 120, 150), feet)
    peak = bisect_left((0, .09, .19, .35), strongest)
    base = f"{int(nearest)}/{distance}"
    detail = f"{base}/{style(observed)}/{peak}"
    final = f"{detail}/{int(hurt)}"
    return ("all", base, f"{base}/{style(observed)}", detail, final, f"{final}/g{company(gap)}")


def distribution(rows, keys):
    """Back off to the wider group for rare encounters."""
    prior = rows["all"]
    n = sum(prior)
    probability = [v / n for v in prior]
    for key in keys[1:]:
        if key in rows:
            total = 85 + sum(rows[key])
            probability = [(85 * p + count) / total for p, count in zip(probability, rows[key])]
    return tuple(probability)


@lru_cache(maxsize=4096)
def forecast(keys):
    return distribution(learned()["loss"], keys)


def lethal(curve, fraction):
    """Smooth within each loss bucket. Deterministic, with no access to the next roll."""
    if fraction > 1:
        return 0.
    return sum(p * min(1., max(0., .55 + (damage - fraction) / (.055 + .12 * damage)))
               for p, damage in zip(curve[1:], LOSS[1:]))
