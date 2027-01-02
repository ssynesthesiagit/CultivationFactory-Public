"""What a fighter's arts really do, and what a mastermind makes of the space between two fighters.

The sheet says what an art should do. How often it connects and how much of it gets through is another matter: that was measured over thousands of fights
(tactics/outcomes.json). A master knows it of every art it owns, somebody who can barely hold a sword believes the sheet (lore, see skill.py).
And everybody sees what their own blows do to this enemy: one who turns an art aside again and again is met with another.

Whoever lands the first blow wins almost two fights of three. So a mastermind minds where it ends its turn (tempo): not where the enemy can walk up and strike,
if it can help it. It stops just outside, guards itself, and lets the enemy spend its turn on coming closer. It does not wait for ever.
"""
from collections import Counter

from ..ai_worth import FOE_TURN, SEARCH, SUMMON, Worth, _feet
from ..mythic import realm
from ..tactics.calibration import accuracy, forecast
from .lens import art

USUAL = ((35, 1.0), (65, .8), (95, .75), (125, .25), (155, .1))  # how many fighters can walk up and strike from so many feet away


class Craft(Worth):
    def __init__(self, ctx, lore=1.0, tempo=0.0, seen=None, arts=None):
        """tempo: how much it minds giving the enemy a free blow. seen: from how many squares each enemy was seen to strike. arts: what an enemy is known to be able to do."""
        self.lore, self.tempo, self.seen, self.arts, self.scale = lore, tempo, seen or {}, arts, 1.0
        self.threats = {}
        # The distance of a hit is a lower bound. A fighter recognises the reach of an art it also knows.
        ranges = {}
        for source, info in ctx.tactics.get("actions", {}).items():
            if info.get("attack"): ranges[art(source)] = max(ranges.get(art(source), 0), info["range"])
        self.recognised = {}
        self.names = {id(info): source for source, info in ctx.tactics.get("actions", {}).items()}
        self.tried, self.told = Counter(), Counter()  # (art, target): how often in this fight, and the harm it did
        for e in ctx.recent_events:
            if e.get("actor_id") != ctx.active_actor_id:
                if e["event_type"] in ("INTENT_ACCEPTED", "DAMAGE_COMMITTED"):
                    who = e["actor_id"]
                    self.recognised[who] = max(self.recognised.get(who, 0), ranges.get(art(e.get("source_definition_id")), 0))
                continue
            for who in e.get("target_ids") or ():
                key = e.get("source_definition_id"), who
                if e["event_type"] == "INTENT_ACCEPTED": self.tried[key] += 1
                if e["event_type"] == "DAMAGE_COMMITTED": self.told[key] += int(e["payload"].get("hp_damage") or 0) + int(e["payload"].get("temporary_hp_absorbed") or 0)
        super().__init__(ctx)
        self.age = realm(self.profile.get("levels", {}).get(self.actor.entity_id, 1)) if self.actor.primary_combatant and not self.actor.owner_id else 0
        # Keep daily arts in view until the stakes are known. There is only one price for holding them back.
        self.reserve = self.enabled and self.age and self.saving
        if self.reserve: self.saving = False
        if self.enabled and lore:  # only which art is better changes, not what a strike is worth beside a step, a guard or a point of energy
            told = max((self.harm(i["damage"], foe) * Worth.chance(self, i, foe) for rows in self.strikes.values() for i in rows for foe in self.foes), default=0); real = max(self.strongest.values())
            if told and real:
                self.scale = min(4, max(1, told / real)); self._reached = {}; self.strongest = {k: v * self.scale for k, v in self.strongest.items()}
                self.footing = min(1, self.strongest["ACTION"] / 100); self.here, self.here_parts = self.place(self.actor.position, self.profile.get("current_cover"))

    def _forecast(self, info, foe):
        armor = self.life[foe.entity_id][2]
        return forecast(self.names[id(info)], info.get("range") or 5, info.get("attack_bonus") is not None, accuracy(info, armor), _feet(self.actor.position, foe.position), armor)

    def chance(self, info, foe):
        """How much of the promised harm arrives."""
        told, source = super().chance(info, foe), self.names.get(id(info))
        if not self.lore or source is None: return told
        often, much, _ = self._forecast(info, foe); told += self.lore * (often * much - told); n = min(6, self.tried[source, foe.entity_id])
        if n and info["damage"]: told = (3 * told + n * min(2, self.told[source, foe.entity_id] / self.tried[source, foe.entity_id] / info["damage"])) / (3 + n)
        return told * self.scale

    def ability(self, candidate):
        parts, info = super().ability(candidate), self.actions.get(candidate.source_definition_id) or {}
        if self.lore and parts.get("control") and id(info) in self.names:  # it holds whoever it touches, however little it hurts, and what needs no roll touches everybody
            foe = next((f for f in self.foes if f.entity_id in candidate.target_ids), self.foes[0]); told, real = Worth.chance(self, info, foe), self.chance(info, foe)
            if real > 0: parts["control"] *= (told + self.lore * (self._forecast(info, foe)[0] - told) if info["damage"] and told < 1 else told) / real
        if parts.get("setup", 0) > 0 and not parts.get("harm") and not info.get("this_turn"):  # what it prepared twice, and nothing came of it, it does not prepare again
            parts["setup"] *= max(0, 1 - .5 * max([0, *(n for (source, _), n in self.tried.items() if source == candidate.source_definition_id)]))
        # A strike with one of a pair of weapons opens the strike with the other: the Bonus Action it brings counts with it.
        if self.lore and info.get("opens") and parts.get("harm", 0) > 0 and candidate.kind == "ACTION" and self.actor.bonus_action_available and not info.get("throws"):
            left = {pool: self.actor.resources.get(pool, 0) - n for pool, n in info.get("costs") or ()}; best = 0
            for reply in self.actions.values():
                if reply.get("ready") or not reply.get("paired") or reply["economy"] != "BONUS_ACTION" or not set(reply.get("uses") or ()) & set(info["opens"]): continue
                if any(left.get(pool, self.actor.resources.get(pool, 0)) < n for pool, n in reply["costs"]): continue
                best = max([best, *(self.harm(reply["damage"], foe) * self.chance(reply, foe) - self.cost(reply["costs"]) for foe in self.foes if _feet(self.actor.position, foe.position) <= reply["range"])])
            if best > 0: parts["setup"] = parts.get("setup", 0) + .85 * self.lore * best
        return parts

    # ---- the space between them
    def walk(self, foe): return foe.speed_ft or self.actor.speed_ft or 30  # the game does not say how fast an enemy is: about as fast as oneself

    def threat(self, foe):
        """From how far this enemy walks up and strikes hard in one turn."""
        if self.arts:
            if foe.entity_id not in self.threats:
                arts = self.arts(foe.entity_id, self.actor.armor_class)
                strong = .5 * max((harm for _, harm, _ in arts), default=0)
                self.threats[foe.entity_id] = self.walk(foe) + max((feet for feet, harm, _ in arts if harm >= strong), default=5)
            return self.threats[foe.entity_id]
        seen = self.seen.get(foe.entity_id, 0)
        reach = max(self.recognised.get(foe.entity_id, 0), 5 * seen + 5 if seen else 0)
        return self.walk(foe) + reach if reach else USUAL[2][0]

    def fear(self, foe, feet):
        """What it costs to end the turn so far from this enemy: the blows it can walk up and land."""
        if self.arts:
            near = [(slot, harm) for reach, harm, slot in self.arts(foe.entity_id, self.actor.armor_class) if reach + self.walk(foe) >= feet]
            blow = sum(max((harm for s, harm in near if s == slot), default=0) for slot in ("ACTION", "BONUS_ACTION"))
        else: blow = .65 * FOE_TURN * self.actor.maximum_hp * ((1 if feet <= self.threat(foe) else .2) if self.seen.get(foe.entity_id) or self.recognised.get(foe.entity_id) else next((p for far, p in USUAL if feet <= far), 0))
        return self.tempo * self.scale * self.own_harm(blow * self.danger[foe.entity_id]) * (.5 if self.fighting_friends else 1)

    def _exposed(self, foe, feet):
        """With a blow on offer it strikes first, and looks where to stand afterwards."""
        if self.tempo and not self.offered and foe.primary_combatant:
            return self.fear(foe, feet)
        # Distance alone buys no safety while the same enemy can still walk up and strike.
        return self.peril[foe.entity_id] * (1 if foe.primary_combatant else SUMMON) if feet <= self.threat(foe) else 0

    def _reach_worth(self, foe, feet, action=None):
        """An enemy that cannot strike without walking comes closer by itself: no need to run into its arms."""
        worth = super()._reach_worth(foe, feet, action)
        return max(worth, .9 * super()._reach_worth(foe, max(5, feet - self.walk(foe)), action)) if self.tempo and not self.offered and feet > self.threat(foe) - self.walk(foe) else worth

    def close(self):
        """An enemy is near enough that the next steps decide who strikes first."""
        return any(foe.primary_combatant and _feet(self.actor.position, foe.position) <= self.threat(foe) + 35 for foe in self.foes)

    def guard(self, candidate, info):
        if not self.tempo or self.offered: return super().guard(candidate, info)
        walk = self.actor.movement_remaining_ft; feet = {foe.entity_id: _feet(self.actor.position, foe.position) for foe in self.foes}
        if candidate.source_definition_id == "system:combat.dash":
            if not self.foes: return 0 if self.profile.get("guesses") or self.context.round_number > 1 else SEARCH
            foe = min(self.foes, key=lambda f: feet[f.entity_id]); near = feet[foe.entity_id]
            worth = lambda x: self._reach_worth(foe, x, False) - self._off(x) * self.footing - self._exposed(foe, x) * self.dao["safety"]
            best = lambda stride: max(worth(x) for x in {near, *range(max(5, near - stride), near, 5)})
            gain = best(walk + self.actor.speed_ft) - best(walk); return gain if gain > 15 else 0  # not an Action for a few steps
        if info.get("defense") and not any(feet[f.entity_id] - row["range"] <= walk for row in self.strikes["ACTION"] for f in self.foes):  # it cannot walk up and strike any more
            return max(super().guard(candidate, info), .4 * self.dao["safety"] * sum(self.fear(f, feet[f.entity_id]) for f in self.foes) or 30 * bool(self.profile.get("guesses")))
        return super().guard(candidate, info)
