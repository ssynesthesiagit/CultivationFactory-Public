"""The same fighter keeps a recognizable way of fighting across maps and reloads."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from hashlib import blake2s

from ..gate4_controller import posture_weights, stress_reason
from .calibration import signature


@lru_cache(maxsize=8192)
def preference(actor, technique):
    """Personal affinity for an art only breaks relatively close decisions."""
    pair = (actor + "|" + signature(technique)).encode()
    return (blake2s(pair, digest_size=1).digest()[0] / 127.5 - 1) * .065


@dataclass(frozen=True, slots=True)
class Bearing:
    posture: str
    stress: str | None
    bands: tuple[tuple[int, int], ...]
    pressure: float
    finish: float
    guard: float
    help: float
    control: float
    thrift: float
    cover: float
    focus: float
    shade: int
    reach: float
    sweep: float
    side: float

    @classmethod
    def read(cls, ctx):
        policy = ctx.policy
        change = stress_reason(ctx)
        weights = posture_weights(ctx, change)
        bands = (policy.stress_range_bands_ft if change else None) or policy.preferred_range_bands_ft
        posture = (policy.posture_labels or {}).get("stress" if change else "default", "")
        tactics = policy.tactic_weights
        # A fighter's habits endure even among pupils of the same school. No
        # match seed, menu order, candidate ID, dice or display name enters here.
        identity = blake2s(ctx.active_actor_id.encode(), person=b"tianxia").digest()
        habit = [v / 127.5 - 1 for v in identity]

        def lean(field, middle, i, span=.065):
            return min(1.8, max(.45, 1 + (weights.get(field, middle) - middle) * span + .12 * habit[i]))

        return cls(
            posture, change, tuple(bands) or ((5, 30),),
            lean("immediate_effect", 10, 0), lean("finish", 14, 1),
            lean("survival", 8, 2), lean("ally_support", 6, 3, .09),
            max(.55, (tactics.get("control", 9) + 6) / 15 + .1 * habit[4]),
            lean("resource_use", 4, 5, .12), lean("cover", 2, 6, .14),
            (policy.target_priorities.get("FOCUS_TARGET", 12) + 3 * habit[7]) / 15,
            tactics.get("darkness", 0) - tactics.get("brightness", 0),
            .5 + .4 * habit[8], habit[9], habit[10],
        )

    def range_penalty(self, feet: int) -> float:
        """Stay in the Dao band and choose an individual fighting distance inside it."""
        return min(1.1 * max(lo - feet, feet - hi, 0) + .37 * abs(feet - lo - (hi - lo) * self.reach)
                   for lo, hi in self.bands)
