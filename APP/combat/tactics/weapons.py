"""Forecast attacks that depend on one more legal step, never queue them."""
from __future__ import annotations

from .exchange import Offer, cost, estimate, value


class Weapons:
    def __init__(self, turn):
        self.turn = turn
        self.answers = {}
        self.throws = {}
        self.attacks = []
        self.premium = {}
        self.changed = any(turn.actions.get(k, {}).get("draw") for k in turn.log.used)
        for source, art in turn.actions.items():
            if (source in turn.ctx.policy.prohibited_choices or not art.get("attack")
                    or not art.get("damage") or art.get("aim") in {"OBJECT", "ALLY", "SELF"}
                    or any(turn.me.resources.get(pool, 0) < n for pool, n in art.get("costs", ()))):
                continue
            if art.get("paired") and art.get("uses") and art.get("economy") == "BONUS_ACTION":
                for tag in art["uses"]:
                    self.answers.setdefault(tag, {})[source] = art
            if (art.get("ready") and art.get("economy") == "ACTION" and not art.get("throws")
                    and not art.get("area") and not art.get("non_damage_zone")
                    and not (art.get("rider_limit") and not art["rider_limit"][1])):
                self.attacks.append((source, art))
            if art.get("throws") and art.get("economy") == "ACTION":
                self.throws.setdefault(art["throws"], {})[source] = art

    def sacrifice(self, art, hit):
        """Cost of leaving the best weapon on the ground after a throw."""
        weapon = art.get("throws")
        if not weapon or art.get("returning") or not self.turn.actions.get(weapon, {}).get("ready"):
            return 0.
        key = weapon, hit.target
        if key not in self.premium:
            best = other = 0.
            for source, action in self.attacks:
                # Compare the next close exchange with and without every
                # mode of this weapon, including attached strike modifiers.
                if action.get("ranged") and (action.get("normal") or 5) < 10:
                    continue
                at = 5 if not action.get("ranged") else 10
                blow = estimate(self.turn, source, action, hit.target, action["damage"], at)
                worth = value(self.turn, blow) - cost(self.turn, action.get("costs", ()))
                if source.split("+", 1)[0] == weapon:
                    best = max(best, worth)
                else:
                    # Only a sustainable alternative can fully replace it.
                    # A manoeuvre paid for with a limited pool may be usable
                    # for only a fraction of the next few turns.
                    repeats = min((self.turn.me.resources.get(pool, 0) // n
                                   for pool, n in action.get("costs", ()) if n > 0), default=3)
                    other = max(other, worth * min(1., repeats / 3))
            self.premium[key] = max(0., best - other)
        # Keep a decisive throw. Even a useful weapon has little future
        # value if either combatant may be out before the next exchange.
        time = min(1., 2 * self.turn.hp / max(1, self.turn.me.maximum_hp))
        patience = .65 if self.turn.level == 1 else 1.25 if self.turn.level < 4 else 1.55
        return patience * time * self.premium[key] * (1 - hit.chance * hit.finish(hit.amount))

    def draw(self, weapon, offered):
        turn = self.turn
        if self.changed or not turn.me.action_available or not turn.foes:
            return 0.
        # Keep the existing weapon in hand. Use the empty hand only when
        # a real thrown mode reaches a visible foe and improves on our shot.
        best = 0.
        for source, art in self.throws.get(weapon, {}).items():
            if art.get("ready"):
                continue
            for target, actor in turn.foes.items():
                feet = turn.distance(turn.me.position, actor.position)
                if 5 < feet <= art["range"]:
                    hit = estimate(turn, source, art, target, art["damage"], feet)
                    best = max(best, value(turn, hit) - cost(turn, art.get("costs", ())))
        return .92 * best if best > 1.12 * offered + 4 else 0.

    def answers_after(self, lead):
        turn = self.turn
        if (not self.answers or not turn.me.bonus_action_available or lead.slot != "ACTION"
                or not lead.target or not lead.blows):
            return []
        art = turn.actions.get(lead.source, {})
        if art.get("throws"):
            return []  # a throw can leave us without the second grip
        choices = {}
        for tag in art.get("opens", ()):
            choices.update(self.answers.get(tag, {}))
        results = []
        for source, reply in choices.items():
            if reply.get("ready"):
                continue  # already scored from the real menu
            prices = tuple(map(tuple, reply.get("costs", ())))
            for target, actor in turn.foes.items():
                if turn.distance(turn.me.position, actor.position) > reply["range"]:
                    continue
                hit = estimate(turn, source, reply, target, reply["damage"])
                parts = {"harm": .88 * value(turn, hit), "cost": -cost(turn, prices)}
                results.append(Offer("BONUS_ACTION", source, prices, parts, (hit,), target=target))
        return results
