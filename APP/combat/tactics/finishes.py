"""Chance a landed attack can remove the visible HP that remain."""
from __future__ import annotations

from bisect import bisect_left
from functools import lru_cache

from .calibration import category, family, model

# Threshold as a fraction of the expected damage of a successful technique.
# Estimates of a kill, unlike raw damage, are not censored by overkill.
THRESHOLDS = (0., .1, .2, .3, .4, .5, .6, .7, .8, .9, 1., 1.1, 1.2,
              1.3, 1.4, 1.5, 1.65, 1.8, 2., 2.3, 2.6, 3., 3.5, 4.5, 6., 9.)


def interval(ratio):
    return min(range(len(THRESHOLDS)), key=lambda i: abs(THRESHOLDS[i] - ratio))


def probability(curve, ratio):
    if not curve:
        return min(1., max(0., 1.85 - 1.35 * ratio))
    i = bisect_left(THRESHOLDS, ratio)
    if i == 0:
        return 1.
    if i == len(curve):
        return 0.
    u = (ratio - THRESHOLDS[i - 1]) / (THRESHOLDS[i] - THRESHOLDS[i - 1])
    return (curve[i - 1] + u * (curve[i] - curve[i - 1])) / 1000


@lru_cache(maxsize=4096)
def crossing(source, reach, attack, chance):
    kind = category(family(source), reach, attack, chance)
    return tuple(model().get("finishes", {}).get(kind, ()))
