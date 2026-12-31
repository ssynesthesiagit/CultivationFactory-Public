"""Estimate who is likely to fall before they can act again."""
from __future__ import annotations

from ..ai_tactics import damage_factor
from .replies import LOSS, bucket, forecast, lethal, situations


def combine(curves):
    """Convolve independent enemy turns in short HP bands. Recompute on every move."""
    combined = [1.] + [0.] * (len(LOSS) - 1)
    for curve in curves:
        after = [0.] * len(LOSS)
        for i, p in enumerate(combined):
            if p:
                for j, q in enumerate(curve):
                    if q:
                        after[ADDED[i][j]] += p * q
        combined = after
    return tuple(combined)


ADDED = tuple(tuple(bucket(i + j) for j in LOSS) for i in LOSS)


class Pressure:
    """Use only visible ranges, personal sightings and life totals."""

    def __init__(self, turn):
        self.me, self.foes, self.log = turn.me, turn.foes, turn.log
        self.profile = turn.ctx.tactics
        self.distance = turn.distance
        self.near = {}
        self.combined = {}
        self.cache = {}
        self.threat = {}
        self.friends = [turn.me, *turn.friends]
        for t, enemy in turn.foes.items():
            self.near[t] = min((turn.distance(a.position, enemy.position)
                                for a in turn.friends), default=10000)
        for t, enemy in turn.foes.items():
            danger = 0.
            for a in self.friends:
                feet = turn.distance(a.position, enemy.position)
                _, risk = self.at(t, feet, a)
                concern = turn.dao.guard if a is turn.me else turn.dao.help
                danger = max(danger, risk * concern)
            self.threat[t] = danger

    def curve(self, t, feet, ally, gap=None):
        other = self.near[t]
        if ally is not self.me:
            other = min(self.distance(a.position, self.foes[t].position)
                        for a in self.friends if a.entity_id != ally.entity_id)
        ceiling = max(1, ally.maximum_hp)
        if gap is None:
            gap = min((self.distance(a.position, ally.position) for a in self.friends
                       if a.entity_id != ally.entity_id), default=10000)
        curve = forecast(situations(feet, feet <= other, self.log.distance[t],
                                   self.log.force[t] / ceiling, ally.current_hp <= ceiling * .45, gap))

        if damage_factor(self.profile, t, ally.entity_id) == 1:
            return curve
        doubled = [0.] * len(LOSS)
        for p, loss in zip(curve, LOSS):
            doubled[bucket(2 * loss)] += p
        return tuple(doubled)

    def at(self, t, feet, ally, gap=None):
        key = t, feet, ally.entity_id, gap
        if key not in self.cache:
            curve = self.curve(t, feet, ally, gap)
            loss = sum(p * harm for p, harm in zip(curve, LOSS))
            hp = (ally.current_hp + ally.temporary_hp) / max(1, ally.maximum_hp)
            self.cache[key] = loss, lethal(curve, hp)
        return self.cache[key]

    def saved(self, ally, gain):
        """How often would this gain leave an otherwise fallen fighter standing?"""
        if ally.entity_id not in self.combined:
            self.combined[ally.entity_id] = combine(
                self.curve(t, self.distance(ally.position, a.position), ally)
                for t, a in self.foes.items())
        distribution = self.combined[ally.entity_id]
        life = ally.current_hp + ally.temporary_hp
        ceiling = max(1, ally.maximum_hp)
        return lethal(distribution, life / ceiling) - lethal(distribution, (life + gain) / ceiling)
