"""Plan a route to an attack, or a safe end of turn, using the personal map."""
from __future__ import annotations

from itertools import combinations
from math import dist

from ..action_variants import REST
from ..ai_tactics import damage_factor
from .exchange import cost, estimate, value
from .replies import reply, shared_loss
from ..walk_features import movement_features
from ..ai_worth import fleeting_aim


class Ground:
    def __init__(self, turn, attacks, strikes=(), weapons=None):
        self.weapons = weapons
        self.turn = turn
        self.offered = attacks
        self.squares = {s.position: s for s in turn.ctx.own_knowledge.squares} if turn.ctx.own_knowledge else {}
        self.ready = {"ACTION": turn.me.action_available, "BONUS_ACTION": turn.me.bonus_action_available}
        self.ready["NONE"] = any(info.get("ready") for source, info in turn.actions.items() if source.endswith(REST))  # attacks left of the Attack action
        self.may_strike = self.ready["ACTION"] or self.ready["NONE"]
        self.flanks = turn.ctx.tactics.get("flank_positions") or {}
        self.melee = {}
        if self.flanks:
            for offer in strikes:
                info = turn.actions.get(offer.source, {})
                if info.get("melee") and not info.get("ranged") and len(offer.blows) == 1:
                    self.melee[offer.target] = max(self.melee.get(offer.target, 0.), offer.total)
        self.cache = {}
        self.lanes = {}
        self.arts = []
        self.blasts = {}
        self.windows = []
        self.near = min((turn.distance(turn.me.position, a.position) for a in turn.foes.values()), default=0)
        for source, info in turn.actions.items():
            slot = info.get("economy")
            if slot not in self.ready or not info.get("attack") or not info.get("ready", True) or slot == "NONE" and not (self.ready[slot] and source.endswith(REST)):
                continue
            if info.get("rider_limit") and not info["rider_limit"][1]:
                continue
            if (source in turn.ctx.policy.prohibited_choices or info.get("non_damage_zone")
                    or info.get("aim") in {"OBJECT", "ALLY", "ALLY_OR_SELF"}
                    or info.get("aim") == "SELF" and not info.get("area")):
                continue
            prices = info.get("costs", ())
            if any(turn.me.resources.get(pool, 0) < amount for pool, amount in prices):
                continue
            size = info.get("area", {}).get("size", 0)
            limit = info.get("range") or 5
            if info.get("area", {}).get("centred"):
                limit = size
            price = cost(turn, prices)
            self.arts.append((source, info, slot, limit, price))
            if (turn.level >= 3 and self.ready[slot] and len(turn.foes) > 1
                    and info.get("area", {}).get("shape") == "sphere"):
                self.consider_blast(source, info, limit, price)
        self.windows = self.blast_windows()
        self.ally_distance = {t: min((turn.distance(friend.position, foe.position)
                                     for friend in turn.friends), default=10000)
                              for t, foe in turn.foes.items()}
        self.fired = any(turn.actions.get(s, {}).get("ranged") for s in turn.log.used)
        self.opening = turn.ctx.round_number == 1 and not turn.log.threat and not turn.log.connected
        # A short-range fighter must keep advancing. A ranged fighter with
        # a lane and a clear chance to intercept can wait a second beat.
        patient = (turn.level >= 4 and turn.ctx.round_number == 2 and turn.log.waiting == 1
                   and not turn.log.threat and not turn.log.connected
                   and any(limit + turn.me.speed_ft >= self.near - 25 for _, _, _, limit, _ in self.arts))
        self.window = (self.opening or patient) and self.near > 90 and not self.offered
        self.origin = self.position(turn.me.position, turn.ctx.tactics.get("current_cover", 0))

    def consider_blast(self, source, info, limit, price):
        # Retain the strongest affordable art for each distinct shape.
        area = info["area"]
        shape = limit, area["size"], area["safe"], area["exclude_self"], area["centred"]
        key = (info["damage"], -price, source)
        if shape not in self.blasts or key > self.blasts[shape][0]:
            self.blasts[shape] = (key, source, info, price)

    def blast_windows(self):
        """Look for a step that makes a multi-target placement possible.

        Target centres and the midpoints of nearby pairs are only hypotheses.
        On arrival, walls, footprints and collateral are tested by the real menu.
        """
        if not self.blasts:
            return []
        turn = self.turn

        def coords(a):
            return a.position.x, a.position.y, a.position.z

        foes = {t: coords(a) for t, a in turn.foes.items()}
        friendly = [coords(a) for a in turn.friends]
        aims = set(foes.values())
        for a, b in combinations(foes.values(), 2):
            aims.add(tuple((x + y) // 2 for x, y in zip(a, b)))
        windows = {}
        for (limit, size, safe, exclude, centred), (_, source, info, price) in self.blasts.items():
            for aim in sorted(aims):
                targets = [t for t, p in foes.items() if dist(aim, p) * 5 <= size]
                if len(targets) < 2 or not safe and any(dist(aim, p) * 5 <= size for p in friendly):
                    continue
                worth = sum(value(turn, estimate(turn, source, info, t, info["damage"]))
                            for t in targets) - price
                key = aim, limit, 0 if exclude or safe else size, centred
                windows[key] = max(windows.get(key, 0), worth)
        return [(k, v) for k, v in windows.items() if v > self.offered]

    def blast_at(self, p):
        best = 0.
        point = p.x, p.y, p.z
        for (aim, limit, avoid, centred), worth in self.windows:
            if centred and point != aim:
                continue
            if avoid and dist(point, aim) * 5 <= avoid:
                continue
            if self.turn.distance(p, aim) <= limit:
                best = max(best, worth)
        return best

    def reach(self, t, feet):
        """Only a forecast. The live menu has to admit the attack after the step."""
        key = t, feet
        if key not in self.cache:
            turn = self.turn
            main = bonus = later = 0.
            for source, info, slot, limit, price in self.arts:
                if feet > limit + turn.me.speed_ft:
                    continue
                hit = estimate(turn, source, info, t, info.get("damage", 0), min(feet, limit))
                worth = value(turn, hit) - price
                if self.weapons and info.get("throws"):
                    worth -= self.weapons.sacrifice(info, hit)
                if feet <= limit and self.ready[slot]:
                    if t in turn.ctx.tactics.get("unseen", ()) and not info.get("needs_sight"):
                        worth += fleeting_aim(turn.me, info)
                    if slot == "BONUS_ACTION":
                        bonus = max(bonus, worth)
                    else:
                        main = max(main, worth)
                later = max(later, worth)
            both = max(main, bonus) + (.52 * min(main, bonus) if turn.level >= 3 else 0)
            self.cache[key] = both, later
        return self.cache[key]

    def exposure(self, t, p, feet, cover, gap):
        turn = self.turn
        seen = turn.log.distance[t] if turn.level >= 4 else 0
        nearest = self.ally_distance[t] >= feet
        harm, near, middle, approach = reply(feet, nearest, seen)
        harm *= damage_factor(turn.ctx.tactics, t, turn.me.entity_id)
        # A personal sighting refines the population estimate. Reaching
        # further than a melee-limited attacker changes the next exchange.
        if seen and seen <= 10 and feet > 40:
            harm *= .55
        if seen >= feet and seen > 35:
            harm = max(harm, min(.37, .55 * turn.log.force[t] / turn.me.maximum_hp))
        if p.z > turn.foes[t].position.z + 1:
            harm *= .78
        risk = 0.
        if turn.danger:
            conditional, risk = turn.danger.at(t, feet, turn.me, gap)
            harm = .36 * harm + .64 * conditional
        danger = (850 * harm + 266 * risk) * max(.55, 1 - .07 * (cover or 0))
        danger *= min(1.65, turn.me.maximum_hp / turn.hp) * (.6 + .4 * turn.dao.guard)
        if turn.level < 4:
            return danger, 0.
        # Price an attack after the opponent moves, with different
        # continuations for a closing, lingering and retreating enemy.
        if turn.level == 4:
            return danger, self.reach(t, max(5, 5 * round((feet - approach) / 5)))[1]
        response = (near * self.reach(t, 35)[1] + (middle - near) * self.reach(t, 75)[1]
                    + (1 - middle) * self.reach(t, 115)[1])
        return danger, response

    def position(self, p, cover):
        turn = self.turn
        close = 0
        nearest = 10000
        now = later = risk = response = shared = 0.
        friend_range = min((turn.distance(p, a.position) for a in turn.friends), default=10000)
        lost = turn.ctx.tactics.get("lost_from", {}).get(f"{p.x},{p.y},{p.z}", ())
        for t, enemy in turn.foes.items():
            feet = turn.distance(p, enemy.position)
            close += feet <= 5
            nearest = min(nearest, feet)
            current, future = self.reach(t, feet)
            if t in lost:
                current = 0.  # out of sight there: nothing to aim at this turn
            now, later = max(now, current), max(later, future)
            if self.opening or turn.level >= 4:
                danger, answer = self.exposure(t, p, feet, cover, friend_range)
                risk += danger
                response = max(response, answer)
            if turn.level >= 2 and turn.friends:
                # Personal risk alone can reward hiding immediately behind
                # an ally. Charge for the chance both are hit on one turn.
                shared += shared_loss(feet, friend_range)
        dao = turn.dao
        light = self.squares.get((p.x, p.y, p.z))
        shade = 0 if not light or light.light is None else dao.shade * (1 - light.light)
        place = (-dao.range_penalty(nearest) + 3.7 * (cover or 0) * dao.cover + 2 * shade
                 - 30 * max(0, close - 1) * dao.guard)
        if turn.level >= 3 and turn.friends:
            # Leave room for a companion to close or to avoid the same blast.
            place += min(15, friend_range) * .6 - max(0, friend_range - 35) * dao.help * .32
        if self.windows:
            now = max(now, self.blast_at(p))
        return now, later, place, risk, nearest, response, shared

    def intercept(self, point, nearest):
        """How well can we answer a rush without conceding the first attack?

        Evaluate a stand, an ordinary approach and a sprint. The opponent
        model is population data plus the approach we've actually seen.
        Price our own best affordable response, never an enemy move list.
        """
        turn = self.turn
        best = 0.
        for target, enemy in turn.foes.items():
            feet = nearest if len(turn.foes) == 1 else turn.distance(point, enemy.position)
            # A far-away fighter with a different weapon must not supply
            # the answer to a nearer fighter's approach.
            if feet != nearest:
                continue
            key = target, feet
            if key in self.lanes:
                best = max(best, self.lanes[key])
                continue
            loss, _, _, advance = reply(feet, True, turn.log.distance[target])
            stride = min(60, max(25, turn.log.pace[target], advance))
            waiting = self.reach(target, feet)[1]
            walk = self.reach(target, max(5, feet - stride))[1]
            rush = self.reach(target, max(5, feet - 2 * stride))[1]
            # A short-range fighter can meet an approaching enemy even if
            # it cannot hit from here. Do not sit still hoping for a sprint.
            attack = .22 * waiting + .59 * walk + .19 * rush
            self.lanes[key] = min(245, attack) * turn.dao.pressure - 850 * loss * turn.dao.guard
            best = max(best, self.lanes[key])
        return best

    def opening_step(self, p, path, distance, nearest):
        turn = self.turn
        # Once we can connect or a companion has made contact, move
        # directly for the attack. Do not lose the fight waiting at range.
        if (not self.arts or self.offered or self.fired or not self.may_strike
                or path.get("spread") or path.get("reach") or turn.log.waiting >= 2
                or turn.log.connected or turn.log.threat or distance < 45
                or any(d <= 30 for d in self.ally_distance.values())):
            return
        change = self.intercept(p, nearest) - self.intercept(turn.me.position, distance)
        # One beat is enough to make the enemy spend movement first.
        # The second beat is for reaching them even if they stayed put.
        if not turn.log.waiting and change < 0 and nearest < distance:
            path["advance"] = path.get("advance", 0.) * .25
        path["initiative"] = (1.1 if not turn.log.waiting else .48) * change

    def counterplay(self, p, next_turn, later, path, spent):
        """Change the range after a strike if we can deny a reply without losing our own.

        Estimate the next approach from visible movement and actual contacts.
        An unseen weapon never becomes a known range. Use several plausible
        reply lengths until the first damaging contact. Long shots still count.
        """
        turn = self.turn
        if not spent or turn.log.waiting >= 2 or path.get("hazard") or path.get("risk"):
            return
        if self.offered or not later or next_turn < max(12, .80 * later):
            return
        if not any(turn.actions.get(k, {}).get("attack") for k in turn.log.used):
            return
        opened = danger = 0.
        for target, foe in turn.foes.items():
            now = turn.distance(turn.me.position, foe.position)
            after = turn.distance(p, foe.position)
            speed = max(30, turn.log.pace[target])
            reach = turn.log.distance[target]
            if reach:
                # Only a lower bound. Discount a small gain if the enemy
                # could easily have held a little movement or range back.
                likely = ((speed + reach, .6), (speed + reach + 10, .25), (speed + reach + 30, .15))
            else:
                likely = ((speed + 5, .42), (speed + 30, .20), (speed + 60, .22), (speed + 120, .16))
            for limit, mass in likely:
                if now <= limit < after:
                    opened += mass
                elif after <= limit < now:
                    danger += mass
        # A step can deny several replies even if the closest foe stays in reach.
        improvement = opened - 1.2 * danger
        if improvement > 0:
            path["withdraw"] = max(path.get("withdraw", 0),
                                   (105 + min(92, later * .50)) * improvement * turn.dao.guard)
        elif improvement < 0:
            path["reply"] = path.get("reply", 0) + 120 * improvement

    def assess(self, candidate):
        turn = self.turn
        p, facts = candidate.destination, candidate.metadata
        if p is None:
            return {"step": -1}
        if not turn.foes:
            if (turn.bodies and not facts.get("hazard_exposure")
                    and not facts.get("zone_hazard_exposure") and not facts.get("reaction_exposure")):
                def gap(pos):
                    return min(turn.distance(pos, tuple(point)) for point in turn.bodies.values())
                gain = gap(turn.me.position) - gap(p)
                if gain > 0:
                    return {"advance": 14 + 2 * gain}
            return {"step": -1}
        now, next_turn, position, danger, nearest, response, shared = self.position(p, facts.get("cover_from_nearest_hostile"))
        before, later, here, risk, distance, future, crowd = self.origin
        path = {"step": -6 - candidate.movement_cost_ft * .14 - 5 * turn.log.moved}
        if shared != crowd:
            path["spacing"] = 420 * turn.dao.help * (crowd - shared)
        if not facts.get("teleport"):
            exposed = set(facts.get("reaction_exposure") or ()).intersection(turn.foes)
            if exposed:
                path["risk"] = -max(95, 140 * turn.me.maximum_hp / turn.hp) * len(exposed)
        if facts.get("hazard_exposure") or facts.get("zone_hazard_exposure"):
            path["hazard"] = -180 * turn.dao.guard
        frame = turn.ctx.own_knowledge
        if frame and frame.harms:
            path["escape"] = 2 * movement_features(frame, candidate)["escape"]

        native = facts.get("walk_attack") or {}
        # A legal native projection is better evidence than a range estimate.
        # A forecast alone must improve on the attack in hand to justify a move.
        if self.windows and now > max(before, self.offered) and now == self.blast_at(p):
            path["spread"] = 1.04 * now
        elif native.get("gain", 0) > 0:
            gain = native["gain"]
            path["reach"] = max(min(190, gain * 10), now * .98 if now > before or not self.offered else 0)
        elif now and now > before and now > self.offered:
            path["reach"] = .87 * now - (.1 * before if self.offered else 0)
        elif self.offered and now < before:
            path["reach"] = -.7 * (before - now)

        if not self.offered and self.may_strike and not path.get("spread"):
            path["advance"] = 1.55 * (distance - nearest)
            path["next_turn"] = .26 * (next_turn - later)
        elif not self.offered:
            # Taking a small step away after a strike gives a melee foe a
            # fresh charge and often costs our own next attack. Stay unless
            # there is meaningful cover, danger or a genuine gap to open.
            path["step"] -= 16
            if nearest <= 35 and nearest > distance:
                path["step"] -= 12
            if distance > 35 and nearest < distance:
                path["next_turn"] = .38 * (next_turn - later)

        spent = not self.may_strike and not self.offered
        path["ground"] = position - here
        if nearest > distance and next_turn and (spent or danger < risk):
            path["purpose"] = turn.motives.get("evade", 0.) * min(60, 2 * (nearest - distance))
        elif nearest < distance and now and self.may_strike:
            path["purpose"] = turn.motives.get("strike", 0.) * min(70, 2 * (distance - nearest))
        if spent and not path.get("reach"):
            if self.fired and distance > 5 >= nearest:
                # Entering melee after firing can impose disadvantage on
                # our next shot and expose the retreat to a free attack.
                path["sightline"] = -85 * turn.dao.guard
            # Protect an existing firing lane. Closing without an attack
            # gives the opponent a free approach. Move with a purpose.
            if distance >= 65 and nearest < distance and later:
                path["initiative"] = -1.7 * (distance - nearest)
            if nearest > distance and nearest >= 40 and next_turn >= .8 * later and next_turn > 10:
                # A fighter who can get back into range next turn may step
                # beyond the enemy's observed reach after striking.
                if turn.level >= 2 and distance <= 90 < nearest:
                    path["withdraw"] = (70 + min(55, next_turn * .35)) * turn.dao.guard
                if turn.level >= 4 and len(turn.foes) == 1:
                    t = next(iter(turn.foes))
                    threat = turn.log.distance[t]
                    approach = max(35, turn.log.pace[t])
                    if threat and threat <= 35 and distance <= threat + approach < nearest:
                        path["withdraw"] = min(170, 75 + turn.counter[t]) * turn.dao.guard
        if turn.level >= 4 or self.opening:
            exposure = (risk - danger) * (.85 if turn.level >= 4 else .65)
            if not self.offered and self.may_strike and nearest < distance:
                # Compare risk with a concrete plan. A fighter who declines
                # every approach gives the enemy the same shot next turn.
                if path.get("reach") or path.get("spread"):
                    exposure = max(exposure, -.45 * now - 25)
                if turn.log.waiting >= 2:
                    exposure = max(exposure, -12.)
                    path["advance"] = path.get("advance", 0) + min(40, (distance - nearest) * 2)
            path["reply"] = exposure
            path["next_turn"] = path.get("next_turn", 0) + .36 * (response - future)
        if self.window and not path.get("reach") and not path.get("spread"):
            # A full sprint that ends just inside a strike gives away the
            # opening. Wait one beat outside it or step into cover instead.
            path["initiative"] = 2 * (abs(distance - 100) - abs(nearest - 100))
            if nearest <= 90:
                path["initiative"] -= 100
        if turn.level >= 2 and self.melee and nearest <= 5:
            # Flanking helps a melee attack against this target specifically.
            # A clear shot at somebody else is no reason to enter contact.
            start = turn.me.position
            gained = set(self.flanks.get(f"{p.x},{p.y},{p.z}", ())).difference(
                self.flanks.get(f"{start.x},{start.y},{start.z}", ()))
            flank = max((self.melee.get(t, 0.) for t in gained), default=0.)
            if flank and flank * 1.26 > self.offered:
                path["flank"] = 1.18 * flank + 12
        if turn.level == 5:
            self.opening_step(p, path, distance, nearest)
            self.counterplay(p, next_turn, later, path, spent)
            if (spent and nearest <= 35 and distance <= 35 and not (frame and frame.harms)
                    and not any(path.get(k, 0) > 0 for k in ("escape", "withdraw", "flank", "reach", "spread"))):
                # Don't bounce in and out of contact for small differences
                # in a population estimate after the attack is spent.
                path["step"] -= 18 + 30 * turn.log.moved
        dx, dy = p.x - turn.me.position.x, p.y - turn.me.position.y
        path["footwork"] = turn.dao.side * (dx - dy) / max(1, abs(dx) + abs(dy)) * 2
        return path
