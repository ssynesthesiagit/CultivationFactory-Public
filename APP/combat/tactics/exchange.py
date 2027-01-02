"""Compare attacks by their possible results, including a second action on the same turn."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..ai_worth import CALLED_HIT, NEXT_TURN, Worth, opportunity
from ..ai_tactics import damage_factor
from .bearing import preference
from .discipline import expression
from .calibration import accuracy, forecast
from .finishes import crossing, probability


@dataclass(slots=True, frozen=True)
class Blow:
    target: str
    chance: float
    amount: float
    hp: int
    maximum: int
    weight: float
    collateral: float = 0.
    curve: tuple = ()

    def loss(self, amount):
        # A downed combatant cannot take its next turn. Prefer a reliable finish
        # to mere excess damage. Smooth the threshold for unknown damage rolls.
        return min(self.hp, amount) / self.maximum

    def finish(self, amount):
        if amount <= 0:
            return 0.
        return probability(self.curve, self.hp / amount)


@dataclass(slots=True)
class Offer:
    slot: str
    source: str
    costs: tuple
    parts: dict = field(default_factory=dict)
    blows: tuple[Blow, ...] = ()
    prepares: bool = False
    target: str | None = None

    @property
    def total(self):
        return sum(self.parts.values())

    @property
    def open_value(self):
        """How much could this do if the defender had spent its reaction?"""
        return self.total - sum(self.parts.get(k, 0) for k in ("reflection", "block", "attrition", "interruption"))


def estimate(turn, source, info, target, damage, feet=None, *, share=1.):
    hp, maximum, ac = turn.life[target]
    if feet is None:
        feet = turn.distance(turn.me.position, turn.foes[target].position)
    log = turn.log
    attack = info.get("attack_bonus") is not None
    if attack and turn.level >= 4 and target not in log.reacted:
        # This defender has raised its armour in sight of this fighter before.
        ac += log.armour[target]
    chance = accuracy(info, ac)
    p, factor, friends = forecast(source, info.get("range") or 5, attack, chance, feet, ac)

    # The old fights answer "what got through on average?". A save for
    # half and a weapon that can miss have different tails. Preserve the
    # guarantee in the rules, tempered by observed resistance and cover.
    expected = p * factor
    exposed = info.get("ranged") and (feet <= 5 or feet > info.get("normal", 10000))
    if info.get("half") and not attack and p > .15:
        expected = .50 * expected + .50 * .70
        p = .52 * p + .48 * .95
    elif attack and p > .10:
        odds = chance ** 2 if exposed else chance
        expected = .53 * expected + .47 * .87 * odds
        strikes = max(1, info.get("strikes", 1))
        p = .64 * p + .36 * (1 - (1 - odds) ** strikes)
    amount = damage * damage_factor(turn.ctx.tactics, turn.me.entity_id, target) * info.get("lands", {}).get(target, 1) * expected * share / p
    if turn.level >= 3 and not attack and info.get("save"):
        test = info["save"], target
        passed, failed = log.saved[test], log.failed[test]
        # Four neutral prior observations keep one save from deciding it.
        shift = (failed - passed) / (4 + passed + failed)
        if info.get("half"):
            amount *= 1 + .29 * shift
        else:
            p = min(1., p * (1 + .70 * shift))
    if turn.level >= 3 and attack and feet == turn.distance(turn.me.position, turn.foes[target].position):
        # A roll mode seen in this position is useful but may have expired.
        # Do not charge the known ranged disadvantage twice.
        mode = log.mode.get((source, target))
        if mode == "DISADVANTAGE" and not exposed:
            p *= .45 + .55 * chance
        elif mode == "ADVANTAGE":
            p = min(1., p * (1 + .50 * (1 - chance)))
    if turn.level >= 2:
        p = min(1., p * log.confidence(source, target))
    if turn.level >= 3:
        hits = log.hits[source, target]
        if hits:
            amount = (amount * 3 + log.output[source, target]) / (3 + hits)
        amount /= 1 + .38 * log.reductions[source, target]
    weight = 1. if turn.foes[target].primary_combatant else .42
    curve = crossing(source, info.get("range") or 5, attack, chance)
    return Blow(target, p, amount, hp, max(1, maximum), weight, friends, curve)


def value(turn, blow):
    dao = turn.dao
    return blow.chance * blow.weight * (
        (500 + 110 * dao.pressure) * blow.loss(blow.amount)
        + (130 + 80 * dao.finish) * blow.finish(blow.amount)
        + 86 * min(1., blow.amount / blow.hp))


def servants(turn, damage):
    """The blows of called creatures weigh as much as one's own; with no enemy in sight, as against one like their caller."""
    full = max(1, turn.me.maximum_hp)
    return max((value(turn, Blow(t, CALLED_HIT, damage, turn.life[t][0], max(1, turn.life[t][1]), 1. if foe.primary_combatant else .42))
                for t, foe in turn.foes.items()), default=value(turn, Blow("", CALLED_HIT, damage, full, full, 1.)))


def cost(turn, prices):
    price = 0
    for pool, amount in prices:
        held = turn.me.resources.get(pool, 0)
        maximum = turn.ctx.tactics.get("maximums", {}).get(pool) or max(1, held)
        if amount <= 0 or pool in turn.ctx.tactics.get("renewing", ()):
            continue
        price += 5 if pool.startswith("resource:uses.") else 38 * amount / maximum
        if pool.startswith("resource:core.") and held == amount:
            price += 22
        if held - amount < turn.ctx.policy.resource_reserves.get(pool, 0):
            price += 25
    return price * turn.dao.thrift


def guard_window(turn, prices, blows, *, after=()):
    """Expected value of retaining the last few blocks in a running fight.

    A charge used now can no longer protect a later turn. Discount distant
    blocks, and let the price collapse when the fight is nearly over. The
    only pool and guard capacity we can inspect are our own. No assumed
    costs, remaining charges or future actions of a particular opponent.
    """
    guards = turn.ctx.tactics.get("guards")
    if turn.level < 5 or not guards or not prices:
        return 0.
    # Several enemies can focus the fighter, but there is normally only
    # one reaction per turn. Treat extra opponents as extended pressure.
    remaining = sum(min(1., hp / max(1, full)) for t in turn.foes
                    for hp, full, _ in (turn.life[t],))
    exchanges = 1 + 4 * min(1., remaining) + min(1.5, max(0., remaining - 1))
    if turn.log.force:
        exchanges += .75
    if not turn.foes:
        exchanges = 3.5 if turn.guesses else 2.
    finish = max((b.chance * b.finish(b.amount) for b in blows if b.weight == 1.), default=0.)
    risk = 0.
    for pool, spent in prices:
        if pool not in guards or spent <= 0:
            continue
        cap, expected = guards[pool]
        held = turn.me.resources.get(pool, 0) - sum(x for key, x in after if key == pool)
        if held <= 0 or cap <= 0:
            continue
        # Estimate the marginal charge halfway through this purchase.
        # Setups and bonus attacks compete for the same pool as a strike.
        demand = cap * exchanges
        used = min(1., demand / max(1., held - .5 * spent))
        risk += .72 * used * expected * min(spent, held)
    return 580 * risk / max(1, turn.me.maximum_hp) * turn.dao.guard * (1 - finish)


def reserve(turn, prices, blows, worth):
    """Value the guard dice this attack would take away from the next exchange."""
    guards = turn.ctx.tactics.get("guards")
    if not guards or not blows or worth <= 0:
        return 0.
    # Spending the last reserve is reasonable if it is likely to end the fight.
    finish = max((b.chance * b.finish(b.amount) for b in blows if b.weight == 1.), default=0.)
    risk = 0.
    for pool, spent in prices:
        if pool not in guards or spent <= 0:
            continue
        cap, expected = guards[pool]
        have = turn.me.resources.get(pool, 0)
        # A full block this turn is worth more than saving for a later one.
        reserve = cap * (2 if turn.level >= 4 else 1)
        lost = min(have, reserve) - min(max(0, have - spent), reserve)
        due = min(have, cap) - min(max(0, have - spent), cap)
        amount = expected * (.76 * due + .39 * (lost - due))
        risk += 580 * amount / max(1, turn.me.maximum_hp)
        if turn.danger and due:
            risk += 185 * turn.danger.saved(turn.me, expected * due)
    return min(.69 * worth, risk * turn.dao.guard * (1 - finish))


def recipients(turn, info, c, targets):
    """Allocate a printed multi-part damage price across actual, visible targets.

    Count each immediate pulse once at its own origin. Secondary enemies
    cannot all receive the full combined price of a chain or a two-hit dash.
    """
    pulses = info.get("pulses", ())
    if not pulses:
        return {t: 1. for t in targets}
    primary = [t for t in targets if t in c.target_ids]
    counts = {t: 1 for t in primary}
    stages = len(pulses) + bool(primary)
    for origin, feet, cap in pulses:
        centre = turn.me.position
        if origin == "end":
            centre = c.destination
        if origin == "target":
            centre = turn.foes[primary[0]].position if primary else None
        if centre is None:
            continue
        options = sorted((turn.distance(centre, a.position), i) for i, a in turn.foes.items()
                         if origin != "target" or i not in primary)
        for distance, i in options[:None if cap == "any" else cap]:
            if distance <= feet:
                counts[i] = counts.get(i, 0) + 1
    return {t: count / stages for t, count in counts.items()}


def technique(turn, c):
    source, facts = c.source_definition_id, c.metadata
    info = turn.actions.get(source, {})
    prices = tuple(tuple(p) for p in facts.get("compiled_costs") or info.get("costs") or ())
    result = Offer("FREE" if info.get("free") else c.kind, source, prices)
    parts, log, dao = result.parts, turn.log, turn.dao
    possible = facts.get("hostile_damage_by_id") or (info["jumps"].get(c.target_ids[0], {}) if "jumps" in info and c.target_ids else {
        i: info["wounds"][i] for i in (*c.target_ids, *info.get("finds", ())) if i in info.get("wounds", ())})
    caught = possible or (facts.get("creatures_in_area", ()) if info.get("save") else ())  # a save that hurts nobody now still holds them
    targets = [i for i in turn.foes if i in c.target_ids or i in caught or i in info.get("finds", ())]
    weights = recipients(turn, info, c, targets)
    targets = list(weights)
    result.target = targets[0] if targets else None
    gate = info.get("rider_limit")
    if gate and (info.get("plain"), c.target_ids) in turn.available and (not gate[1]
            or info.get("break_focus") and not log.sustaining.intersection(targets)
            or info.get("pierces") and not any((info["plain"], t) in log.resisted for t in targets)):
        # Keep the underlying attack. There is no reason to spend a resource
        # or a once-per-turn opportunity on a rider with no visible use.
        parts["spent"] = -4000
        return result
    if source in turn.ctx.policy.prohibited_choices or (targets and info.get("heals")) or info.get("bars_offence"):
        parts["restraint"] = -4000
        return result
    if info.get("return_to_body"):
        parts["return"] = 12000
        return result
    if info.get("aim") == "OBJECT" or any(i.startswith("object:") for i in c.target_ids):
        if (facts.get("object_target") and len(c.target_ids) == 1 and c.target_ids[0] in turn.bodies
                and info.get("attack") and info.get("damage") and not info.get("area")
                and not (facts.get("nonenemy_area_count") or facts.get("unavoidable_allies_in_area"))):
            # No estimate of the hidden caster's HP or armour. The body is
            # a legal, visible physical target. Its damage reaches its owner.
            parts["body"] = 90 + min(300, 730 * info["damage"] / max(1, turn.me.maximum_hp))
            parts["cost"] = -cost(turn, prices)
            return result
        parts["restraint"] = -4000
        return result
    if info.get("harms_friend") and any(i in turn.allies and i != turn.me.entity_id for i in c.target_ids):
        parts["allies"] = -4000
        return result
    if facts.get("unavoidable_allies_in_area") or facts.get("nonenemy_area_count") or set(info.get("finds_friends", ())) - {turn.me.entity_id}:
        parts["allies"] = -4000
        return result
    if facts.get("ai_repeated_setting"):
        parts["repeated_setting"] = -4000
        return result
    parts["cost"] = -cost(turn, prices)
    if opportunity(turn.ctx, turn.me, info, c, parts):
        return result
    if facts.get("self_harm"):
        parts["own_harm"] = -870 * max(1, facts.get("self_expected_damage") or 0) / turn.hp
    if info.get("finds_friends"):
        parts["own_harm"] = -870 * info["damage"] / turn.hp
    if "readied" in info:
        parts["ready"] = (.5 if turn.guesses else .1) * 650 * info["readied"] / turn.me.maximum_hp
        parts["cost"] = -cost(turn, info["costs"])
        return result
    if facts.get("target_knowledge") == "LAST_OBSERVED":
        # A last sighting never has a present HP, AC or hit guarantee.
        if not turn.foes and info.get("attack") and not possible:
            # Struck blindly where it was last seen: worth it while that place is still hidden from view.
            hidden = turn.guesses.intersection(c.target_ids)
            parts["guess"] = max(9, .15 * 650 * info["damage"] / turn.me.maximum_hp) if hidden else 9
        return result

    parts["cost"] -= info.get("lost", 0) * 1000 / turn.me.maximum_hp + (Worth(turn.ctx).given_up(info) if info.keys() & {"lost_worth", "lost_area"} else 0)
    damage = info["damage"] if info.get("finds") or info.get("scaled") else int(facts.get("expected_damage", info.get("damage", 0)) or 0)
    if (info.get("attack") or possible or not info) and not info.get("non_damage_zone"):
        result.blows = tuple(estimate(turn, source, info, t, possible.get(t, damage), share=weights[t])
                             for t in targets if possible.get(t, damage) > 0)
    if result.blows:
        parts["harm"] = sum(value(turn, hit) for hit in result.blows)
        for hit in result.blows:
            t = hit.target
            if t in log.reacted:
                continue
            if turn.level >= 4 and log.counterhit[t] and info.get("attack_bonus") is not None:
                parts["counter"] = -min(330., 275 * log.counterhit[t] / turn.hp)
            if (t in log.reflecting and t in c.target_ids
                    and not (info.get("area") or info.get("physical") or possible)):
                liability = 690 * min(1., hit.amount / turn.hp) * hit.chance
                parts["reflection"] = -value(turn, hit) - liability
            elif (turn.level >= 3 and info.get("area") and
                  (log.countered[source, t] or turn.level >= 4 and log.wards[t] >= 2)):
                # A reaction followed by silence is weak evidence once.
                # Repeated interceptions by the same ward also suggest
                # switching delivery instead of trying another area spell.
                discount = min(.81, .25 * log.countered[source, t])
                if turn.level >= 4:
                    discount = max(discount, min(.5, max(0, log.wards[t] - 1) * .19))
                if discount:
                    parts["interruption"] = parts.get("interruption", 0.) - value(turn, hit) * discount
            elif turn.level >= 2 and log.block[t]:
                # Estimate a single packet being absorbed. Multi-hit
                # techniques have other packets left after the reaction.
                block = min(.72 / max(1, info.get("strikes", 1)), .73 * log.block[t] / max(1, hit.amount))
                parts["block"] = parts.get("block", 0.) - value(turn, hit) * block
                if turn.level >= 3 and t in log.paid_guard:
                    # A small guaranteed packet forces a choice between
                    # losing HP and burning another guard die. Do not
                    # assume that the opponent has any particular pool.
                    contact = 1. if info.get("half") else hit.chance
                    wear = min(32., 230 * min(hit.amount, log.block[t]) / hit.maximum)
                    parts["attrition"] = parts.get("attrition", 0.) + contact * wear * hit.weight
        if turn.level >= 4 and info.get("attack_bonus") is not None:
            # A living protector who has not reacted may interpose again.
            for hit in result.blows:
                protector = log.guarding.get(hit.target)
                if protector in turn.foes and protector not in log.reacted:
                    parts["protected"] = -.3 * value(turn, hit)
        if len(result.blows) > 1:
            parts["spread"] = .09 * dao.sweep * parts["harm"]
        collateral = max(hit.collateral for hit in result.blows)
        if len(turn.allies) > 1 and (collateral or source in log.allies_hurt):
            nearby = any(turn.distance(a.position, turn.foes[t].position) <= 15
                         for t in targets for a in turn.friends)
            if nearby:
                parts["crossfire"] = -parts["harm"] * min(1.4, 7 * collateral + (source in log.allies_hurt))
        for hit in result.blows:
            t = hit.target
            fraction = min(1., hit.amount / hit.hp) * hit.chance
            if t == log.last_target or log.wounded[t]:
                parts["pursuit"] = 21 * dao.focus * fraction
            if turn.level >= 2 and log.focus[t]:
                parts["focus"] = (50 + min(55, 110 * log.focus[t] / hit.maximum)) * dao.focus * fraction
            if turn.level >= 3:
                danger = min(1., log.threat[t] / turn.hp) + .4 * (t in log.healers)
                parts["intercept"] = parts.get("intercept", 0) + 62 * dao.help * fraction * danger
            if turn.level >= 5:
                # Price the reply a threatened enemy still has on a miss.
                parts["reply"] = parts.get("reply", 0) + turn.counter[t] * fraction * hit.finish(hit.amount)
    if "lays" in info and (possible or not result.blows):
        held = set(facts.get("creatures_in_area", ())) - set(info["lays"][1])
        parts["standing"] = Worth(turn.ctx).held_ground(info["lays"][0], held, info)
    if "primes" in info:
        parts["standing"] = parts.get("standing", 0.) + Worth(turn.ctx).primed(facts.get("creatures_in_area", ()), *info["primes"])
    if "wakes" in info:
        parts["standing"] = Worth(turn.ctx).held_ground(*info["wakes"])
    if "moves_harm" in info:
        parts["standing"] = Worth(turn.ctx).moved_ground(info["moves_harm"], c.target_ids)
    points = max(0, info.get("control", 0), info.get("area_control", 0) if caught or info.get("finds") else 0,
                 int(facts.get("rider_utility") or 0))
    if info.get("break_focus") and not log.sustaining.intersection(targets):
        points = turn.actions.get(info["plain"], {}).get("control", 0)
    if info.get("pierces") and any((info["plain"], t) in log.resisted for t in targets):
        parts["pierce"] = .42 * parts.get("harm", 0.)
    if targets and points and not any(info.get(key) for key in ("too_late", "this_turn", "for_willing")):
        denial = any(str(name).split(".")[-1] in {"stunned", "paralyzed", "incapacitated", "unconscious"}
                     for name in info.get("conditions", ()))
        parts["control"] = sum((15 if denial else 5) * min(10, points) * accuracy(info, turn.life[t][2])
                               * dao.control * log.confidence(source, t) for t in targets if t not in info.get("laid", ()))
    if later := info.get("delayed_damage"):  # what it will lose turn by turn, never a finishing blow
        parts["later"] = NEXT_TURN * sum(value(turn, Blow(t, accuracy(info, turn.life[t][2]), later, *turn.life[t][:2], 1. if turn.foes[t].primary_combatant else .42))
                                         for t in targets if t not in info.get("laid", ()))

    for row in facts.get("useful_recovery") or facts.get("choice_recovery") or ():
        ally = turn.allies.get(row["target_id"])
        if not ally:
            continue
        full = max(1, ally.maximum_hp)
        healing = min(full - ally.current_hp, row["healing_hp"])
        shield = row["temporary_hp"]
        if healing or shield:
            urgency = 1 - ally.current_hp / full
            if turn.level >= 2:
                urgency += min(.5, log.threatened[ally.entity_id] / full)
            restored = (healing + .62 * shield) / full
            rescue = 270 if healing and not ally.current_hp else 0
            priority = dao.guard if ally == turn.me else dao.help
            # A healer trading its whole action for less than the next
            # incoming hit needs a way to break that losing exchange.
            if c.kind == "ACTION" and ally.active:
                priority *= min(1., .56 + restored * .95) if ally == turn.me else .9
                if turn.level >= 2 and log.recovery[ally.entity_id] >= 2 and restored < .35:
                    priority *= .62
            if turn.danger and ally.active:
                avoided = turn.danger.saved(ally, healing + shield)
                parts["rescue"] = parts.get("rescue", 0.) + 235 * priority * avoided
            parts["help"] = parts.get("help", 0) + priority * (rescue + restored * (180 + 460 * urgency))

    if info.get("kneel"):
        # Going prone costs the next approach half its speed.
        if turn.level >= 4 and any(d >= 45 for d in log.distance.values()) and all(
                turn.distance(turn.me.position, a.position) > 35 for a in turn.foes.values()):
            parts["guard"] = 12 * dao.guard
    elif source == "system:combat.dash" or info.get("stride"):
        parts["dash"] = 0
    elif info.get("disengages"):
        parts["guard"] = 0
    elif info.get("extend"):
        if turn.me.action_available and any(5 < turn.distance(turn.me.position, a.position) <= 20 for a in turn.foes.values()):
            parts["reach"] = 19
    elif info.get("defense"):
        parts["guard"] = (9 * dao.guard if log.waiting < 2 else 3.) if turn.foes or turn.ctx.tactics.get("under_fire") else 0
    elif info.get("calls") and not result.blows:
        # It strikes now and, the earlier in the fight the likelier, again.
        parts["command"] = servants(turn, info["damage"]) * (1 + Worth(turn.ctx).lasting())
    elif "turn_of" in info:  # one more blow of its own, or of whoever it gives a turn
        parts["command"] = servants(turn, info["turn_of"])
    elif info.get("commands"):
        # The servants strike this turn only where they can walk to; otherwise they set out.
        near = any(not a.primary_combatant and turn.distance(a.position, foe.position) <= a.speed_ft + 5 for a in turn.friends for foe in turn.foes.values())
        parts["command"] = servants(turn, info["commands"]) * (1 if near else .5) if turn.foes else 0
    elif not result.blows and source not in turn.active and source not in log.used and not info.get("too_late"):
        if info.get("this_turn"):
            result.prepares = True
        elif not info.get("teleport") and (info.get("setup") or (points and not targets and not info.get("guard"))):
            result.prepares = True
            item = any(pool.startswith("resource:item.") for pool, _ in prices)
            parts["setup"] = 0 if item else (3 + points * 5) * dao.control / (1 + .15 * (turn.ctx.round_number - 1))
            if info.get("unlocks") and not item:
                parts["setup"] = Worth(turn.ctx).preparation(c, info, points)
            if info.get("creates_darkness"):
                parts["shade"] = 4 * dao.shade
    if prices and (result.blows or turn.level >= 5):
        withheld = reserve(turn, prices, result.blows, result.total)
        if not parts.get("help") and not info.get("this_turn"):
            future = guard_window(turn, prices, result.blows)
            # Retain a useful attack when every way of dealing damage
            # costs the same resource. A redundant setup can be forgone.
            if result.blows:
                future = min(future, .74 * result.total)
            withheld = max(withheld, future)
        if withheld:
            parts["reserve"] = -withheld
    if turn.saving and info.get("long_rest"):
        parts["reserve"] = parts.get("reserve", 0) - 1000
    useful = max(0., result.total)
    if useful:
        aspect = info.get("aspect")
        if aspect and aspect in turn.aspects:
            rank = turn.aspects.index(aspect)
            parts["character_policy"] = useful * (.17 if rank == 0 else .095 if rank == 1 else .04)
        purpose = expression(turn, result, info)
        if purpose:
            parts["purpose"] = min(useful * purpose, .265 * useful - parts.get("character_policy", 0.))
        parts["habit"] = useful * preference(turn.me.entity_id, source)
    return result


def follow_value(turn, first, second, *, branch=None, landed=None):
    """Marginal value of a follow-up, optionally conditioned on one target's outcome."""
    if first.source == second.source or first.slot == second.slot or "FREE" in (first.slot, second.slot):
        return 0.
    shared = turn.actions.get(first.source, {}).get("rider_limit")
    if shared and shared[1] < 2 and shared == turn.actions.get(second.source, {}).get("rider_limit"):
        return 0.
    held = dict(turn.me.resources)
    for pool, amount in (*first.costs, *second.costs):
        held[pool] = held.get(pool, 0) - amount
        if held[pool] < 0:
            return 0.
    extra = second.total
    if turn.level == 5 and first.costs and second.costs and second.parts.get("reserve"):
        later = guard_window(turn, second.costs, second.blows, after=first.costs)
        initial = guard_window(turn, second.costs, second.blows)
        extra -= max(0., later - initial)
    if first.target and first.target == second.target and first.blows and second.blows:
        if first.parts.get("reflection") and second.parts.get("reflection"):
            # A small technique may draw the response that would have
            # turned the decisive attack back on its caster.
            return max(0., .84 * second.open_value)
        if first.parts.get("interruption") and second.parts.get("interruption"):
            extra -= .75 * second.parts["interruption"]
        if first.parts.get("block") and second.parts.get("block"):
            # A successful opener took the reaction. Its follow-up no
            # longer earns credit for taxing a guard that was just used.
            hit = float(landed) if first.target == branch else first.blows[0].chance
            extra -= hit * (second.parts["block"] + second.parts.get("attrition", 0))
    for a in first.blows:
        for b in second.blows:
            if a.target != b.target:
                continue
            # The second blow cannot finish the same enemy twice. It can,
            # however, cross a threshold that neither blow could reach alone.
            together = a.amount + b.amount
            hit = float(landed) if a.target == branch else a.chance
            delta = a.finish(together) - a.finish(a.amount) - b.finish(b.amount)
            overflow = a.loss(a.amount) + b.loss(b.amount) - a.loss(together)
            residual = min(1., together / a.hp) - min(1., a.amount / a.hp) - min(1., b.amount / b.hp)
            extra += hit * b.chance * a.weight * (
                (130 + 80 * turn.dao.finish + (turn.counter[a.target] if turn.level == 5 else 0)) * delta
                - (500 + 110 * turn.dao.pressure) * overflow + 86 * residual)
            if a.finish(a.amount) >= .985 and len(second.blows) == 1:
                # A certain finish removes the second target on the hit
                # branch. Its entire value survives on the miss branch.
                return max(0., second.total * (1 - hit))
    if first.prepares and second.blows and (not first.target or first.target == second.target):
        if turn.actions.get(first.source, {}).get("this_turn"):
            from ..ai_tactics import boost
            extra += boost(turn.actions[first.source], turn.actions[second.source]) * second.parts["harm"]
    if (turn.level >= 4 and first.blows and second.blows and first.target not in turn.log.reacted
            and turn.actions.get(first.source, {}).get("attack_bonus") is not None):
        # At death's door the cost of being interrupted before our main
        # strike is high. A weak opener must justify that risk.
        danger = max(turn.log.force[first.target], turn.me.maximum_hp * .26)
        if turn.hp <= danger and first.parts["harm"] < .55 * second.parts["harm"]:
            extra *= .78 if not turn.log.counterhit[first.target] else .45
    return max(0., extra)


def continuation(turn, first, others):
    """Choose distinct second actions in the hit and miss branches at the highest level.

    Branch on the most consequential target. The other targets still contribute
    their expected damage. Replan from the actual menu after the first action.
    """
    if not others:
        return 0., 0.
    if turn.level < 5 or not first.blows or len(others) == 1:
        return max(follow_value(turn, first, b) for b in others), 0.
    lead = max(first.blows, key=lambda a: value(turn, a))
    receive = [follow_value(turn, first, b, branch=lead.target, landed=True) for b in others]
    evade = [follow_value(turn, first, b, branch=lead.target, landed=False) for b in others]
    p = lead.chance
    fixed = max(p * a + (1 - p) * b for a, b in zip(receive, evade))
    adapt = p * max(receive) + (1 - p) * max(evade)
    return fixed, max(0., adapt - fixed)
