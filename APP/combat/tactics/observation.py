"""Reconstruct a personal, bounded account of the exchange from the filtered journal."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from path_keys import BODY_REFINING


@dataclass(slots=True)
class Exchange:
    attempted: Counter = field(default_factory=Counter)
    connected: set = field(default_factory=set)
    sustaining: set = field(default_factory=set)
    resisted: set = field(default_factory=set)
    used: set = field(default_factory=set)
    focus: Counter = field(default_factory=Counter)
    threat: Counter = field(default_factory=Counter)
    distance: Counter = field(default_factory=Counter)
    pace: Counter = field(default_factory=Counter)
    force: Counter = field(default_factory=Counter)
    guarding: dict = field(default_factory=dict)
    aimed_at: dict = field(default_factory=dict)
    reacted: set = field(default_factory=set)
    armour: Counter = field(default_factory=Counter)
    reflecting: set = field(default_factory=set)
    block: Counter = field(default_factory=Counter)
    paid_guard: set = field(default_factory=set)
    reductions: Counter = field(default_factory=Counter)
    mode: dict = field(default_factory=dict)
    saved: Counter = field(default_factory=Counter)
    failed: Counter = field(default_factory=Counter)
    counterhit: Counter = field(default_factory=Counter)
    countered: Counter = field(default_factory=Counter)
    wards: Counter = field(default_factory=Counter)
    hits: Counter = field(default_factory=Counter)
    output: Counter = field(default_factory=Counter)
    recovery: Counter = field(default_factory=Counter)
    wounded: Counter = field(default_factory=Counter)
    threatened: Counter = field(default_factory=Counter)
    allies_hurt: set = field(default_factory=set)
    healers: set = field(default_factory=set)
    moved: bool = False
    waiting: int = 0
    last_target: str | None = None

    @classmethod
    def read(cls, ctx, allies, foes):
        log = cls()
        me = ctx.active_actor_id
        # A current position can stand in for an earlier one only when
        # no intervening movement by that visible fighter was recorded.
        changed = {e.get("actor_id") for e in ctx.recent_events if e.get("event_type") == "MOVEMENT_COMMITTED"}
        positions = {i: (a.position.x, a.position.y, a.position.z)
                     for i, a in {**foes, **allies}.items() if i not in changed and a.position}
        reply = packet = origin = None
        interruptions = {}
        wards = {}
        contacts = set()
        walking = Counter()
        for e in ctx.recent_events:
            who = e.get("actor_id")
            what = e.get("event_type")
            art = e.get("source_definition_id")
            targets = e.get("target_ids") or ()
            data = e.get("payload") or {}
            if what == "INTENT_ACCEPTED":
                origin = (who, art, targets)
                reply = packet = None
                interruptions.clear()
                contacts.clear()
            if who in foes and what == "CONCENTRATION_STARTED":
                log.sustaining.add(who)
            if who in foes and what == "CONCENTRATION_ENDED":
                log.sustaining.discard(who)
            if what == "ATTACK_ROLLED" and who == me and targets and targets[0] in foes:
                log.mode[art, targets[0]] = data.get("mode")
            if what == "SAVE_ROLLED" and who in foes and data.get("source_actor_id") == me:
                # Only the outcome of our own art is evidence. Never read
                # private modifiers or reconstruct the defender's sheet.
                test = ctx.tactics.get("actions", {}).get(art, {}).get("save")
                if test and type(data.get("success")) is bool:
                    (log.saved if data["success"] else log.failed)[test, who] += 1
            if who == me and what == "TURN_ENDED":
                log.waiting += 1
            if who == me and what == "TURN_STARTED":
                log.used.clear()
                log.moved = False
            if what == "TURN_STARTED":
                log.reacted.discard(who)
                walking[who] = 0
            if what == "REACTION_RESOLVED":
                # Free riders on a fighter's own hit and initiative bonuses
                # do not demonstrate that its defence has been used.
                if data.get("checkpoint") not in {"OWN_HIT", "OWN_MISS", "INITIATIVE"}:
                    log.reacted.add(who)
                if who in foes and data.get("checkpoint") == "D20_PENDING" and me in targets:
                    log.counterhit[who] = max(log.counterhit[who], interruptions.get((who, art), 0))
                if (who in foes and origin and origin[0] == me and me in targets
                        and data.get("checkpoint") == "TECHNIQUE_DECLARED"):
                    # Area attacks are aimed at a cell, with no explicit
                    # target on the intent. Learn who answered the cast.
                    # The later damage record clears a successful cast.
                    log.countered[origin[1], who] += 1
                    if art and ctx.tactics.get("actions", {}).get(origin[1], {}).get("area"):
                        wards[origin[1], who] = art
                if who in foes and data.get("kind") == "technique_targets":
                    reply = who
                if who in foes and data.get("checkpoint") == "DAMAGE_APPLICATION":
                    packet = (who, art, data.get("pending_before"), data.get("pending_after"))
                if who in foes and data.get("ac_bonus"):
                    log.armour[who] = max(log.armour[who], data["ac_bonus"])
            if what == "MOVEMENT_COMMITTED":
                pos = data.get("destination") or {}
                if "x" in pos and "y" in pos:
                    positions[who] = (pos["x"], pos["y"], pos.get("z", 0))
                if who == me:
                    log.moved = True
                    log.mode.clear()
                elif who in foes:
                    # A visible approach sets a lower bound on how far that
                    # opponent can close, even if it moved in several steps.
                    if not data.get("forced"):
                        walking[who] += max(0, data.get("distance_ft") or 0)
                        log.pace[who] = max(log.pace[who], walking[who])
                    log.mode = {key: mode for key, mode in log.mode.items() if key[1] != who}
            if what == "ATTACK_RETARGETED" and who in allies and targets and targets[0] in foes:
                log.guarding[data.get("original_target_id")] = targets[0]
            if what == "INTENT_ACCEPTED" and who == me:
                log.used.add(art)
                for target in targets:
                    if target in foes:
                        log.attempted[art, target] += 1
                        log.last_target = target
            if what == "HEALING_APPLIED":
                if who in foes:
                    log.healers.add(who)
                if who == me:
                    log.recovery.update(targets)
            if what != "DAMAGE_COMMITTED" or not targets:
                continue
            target = targets[0]
            amount = (data.get("hp_damage") or 0) + (data.get("temporary_hp_absorbed") or 0)
            # Learn reflection only from an actual hostile reaction and the
            # same declaration returning to its caster. Voluntary HP costs
            # and unrelated friendly damage cannot teach this rule.
            if (reply and who in allies and who == target and amount and origin
                    and (who, art) == origin[:2] and reply in origin[2]):
                log.reflecting.add(reply)
            pending = data.get("rolled_or_pending_damage") or 0
            if data.get("level_doubled"):
                pending *= 2
            absorbed = packet and packet[0] == target and who in allies
            if absorbed:
                _, defence, before, after = packet
                stopped = max(0, before - after if before is not None and after is not None else pending - amount)
                log.block[target] = max(log.block[target], stopped)
                # This public technique always costs stamina. Its user's
                # remaining pool and their actual spend stay private.
                if stopped and defence == BODY_REFINING + ".feature.stamina_guard":
                    log.paid_guard.add(target)
                if stopped and who == me:
                    log.attempted[art, target] = 0
                packet = None
            if who == me and target in foes and not absorbed:
                if pending >= 4 and 0 < amount <= pending * .6 and data.get("hp_before", pending) >= pending:
                    log.resisted.add((art, target))
                if pending and amount < pending * .4 and data.get("hp_before", pending) >= pending:
                    log.reductions[art, target] += 1
            if not amount:
                continue
            if (who in allies and target in foes) or (who in foes and target in allies):
                log.waiting = 0
            if who in allies and target in foes:
                if who == me:
                    log.connected.add((art, target))
                    log.countered[art, target] = 0
                    # The fitted damage price covers an activation, including
                    # its extra packets. Three packets are not three casts.
                    # A paid block is modelled separately. Counting its
                    # reduced output here would apply the defence twice.
                    if not absorbed:
                        if (art, target) not in contacts:
                            log.hits[art, target] += 1
                            contacts.add((art, target))
                        log.output[art, target] += amount
                    log.wounded[target] += amount
                    log.attempted[art, target] = 0
                else:
                    log.focus[target] += amount
            if who in foes and target in allies:
                if target == me and origin and origin[0] == me:
                    interruptions[who, art] = amount
                log.threat[who] += amount
                log.force[who] = max(log.force[who], amount)
                log.aimed_at[who] = target
                if who in positions and target in positions:
                    cells = max(abs(a - b) for a, b in zip(positions[who], positions[target]))
                    log.distance[who] = max(log.distance[who], 5 * cells)
                log.threatened[target] += amount
            if who == me and target != me and target in allies:
                log.allies_hurt.add(art)
        repeated = Counter()
        for key, ward in wards.items():
            foe = key[1]
            repeated[foe, ward] += log.countered[key]
            log.wards[foe] = max(log.wards[foe], repeated[foe, ward])
        return log

    def confidence(self, art, target):
        """A miss can be unlucky. Several unproductive attempts call for another solution."""
        attempts = self.attempted[art, target]
        boost = 1.06 if (art, target) in self.connected and not attempts else 1.
        return boost / (1 + .53 * max(0, attempts - 1))
