"""What one move is worth to the creature that makes it: how much does it really help to win this fight?

Every legal move gets the same question in the same unit: 1000 is one whole creature taken out of the fight. A strike
is worth the life it should take, a place is worth what can be done from it less the danger of standing there, and a
move costs the share of the pool it spends. Ending the turn is worth next to nothing, so only a move that helps is made, and
walking is paid by the difference between two places, so pacing back and forth never pays.

Only the creature's own sheet (ai_tactics.owned_profile) and what it perceives are read; the engine is never touched.
The Dao leans on the same numbers: its weights make harm, control, help or safety count for more or less.
"""
from __future__ import annotations

from collections import Counter

from .ai_tactics import _bears, _leaves, damage_factor
from .gate2_grid import SquareGrid
from .gate2_runtime_models import LegalCandidate
from .gate4_models import ComponentScore
from .relations import ALLY, ENEMY, ordinary_turn, relation
from .typed_executor import empties_pool
from .target_knowledge import movement_features

LIFE = 1000
SUMMON = 0.4         # the value of a fighter’s summoned creatures together
CONTROL = 15         # one point of combat/rider_value.py: a lost turn is 8 of them
NEXT_TURN = 0.5      # a strike that must wait until the next turn
WORTH_OF_MANY = 0.7  # the part of its enemies' blows that a body made of many is spared
CALLED_HIT = 0.65    # how often a called creature hits
SEARCH = 200         # finding the enemy, before any preparation for a fight nobody is in yet
BEFORE_SEARCH = 10001  # taking up its own weapon at its feet, just before the walk that looks for an enemy
STEP = 2             # what any walk costs, so a move that changes nothing is not made
OUT_OF_REACH = 60    # one enemy that can no longer strike at a flier
FOE_TURN = 0.2       # the share of a whole life one enemy usually takes in its turn
GUESS = 0.15         # a blind strike at the place where an enemy was last seen
READIED = 0.5        # a blow held for the moment it shows itself
CROWDED = 0.7        # a shot with an enemy beside the shooter
EXHAUSTED = 60       # the level of Exhaustion for emptying a CP pool: about half a lost turn over the rest of a fight
# What each part of a move's worth is, in the words of its reason.
WORDS = {"search": "it lets the side strike a missing enemy", "harm": "it hurts the enemy most for what it costs", "standing": "its ground hurts whoever stays there", "control": "it holds an enemy back",
         "command": "it brings its creatures into the fight", "setup": "it makes the next moves stronger",
         "help": "it helps a creature that needs it", "guard": "it keeps this fighter safer",
         "reach": "more can be done from there", "danger": "it is safer there", "ground": "it is better ground to fight from",
         "escape": "it leaves an area that hurts", "ring": "it brings the right gates under the right feet", "stand": "it stands up", "way": "it opens the way", "cost": "what it spends", "step": "the walk itself",
         "risk": "hazards and free attacks on the way", "own_harm": "it hurts its user", "allies": "it hurts allies",
         "wait": "nothing else helps"}
# Receipts of the controller that settle a move by themselves.
_SETTLED = {"flight_support", "flight_expiry", "search_unknown_opponent", "free_preparation", "placement_admission",
            "no_pacing_in_contact", "bystander"}


def _feet(a, b):
    return SquareGrid.distance_cells(a, b) * 5


def saving(profile, actor, life, friends):
    """With more fights ahead that day, a power that only a Long Rest brings back waits while the enemy is far weaker than its side."""
    return bool(profile.get("more_fights") and 2 * actor.current_hp > actor.maximum_hp
                and 2 * sum(row[0] for row in life.values()) < sum(a.current_hp for a in friends.values()))


def fleeting_aim(actor, info):
    return READIED * LIFE * info["damage"] / actor.maximum_hp


def opportunity(context, actor, info, candidate, parts):
    """Price finding and using a position. Stop when the printed control is only information or unusable passage."""
    if "crossings" in info:
        return not set(candidate.target_ids).intersection(info["crossings"])
    # Strike before a pinpoint or a fresh report goes stale. A report is still a blind aim.
    if info.get("attack") and (context.tactics.get("reported") or context.tactics.get("unseen")):
        reported = set(candidate.target_ids).intersection(context.tactics.get("reported", ()))
        # A bonus search can turn a blind shot into an aimed one without spending the attack.
        if reported and info["economy"] == "ACTION" and any(
                i["economy"] == "BONUS_ACTION" and "locate" in i and (i["locate"] or context.search_move_candidate_id)
                for i in context.tactics["actions"].values()):
            return True
        if reported or set(candidate.target_ids).intersection(context.tactics.get("unseen", ())):
            parts["search"] = fleeting_aim(actor, info)
            return bool(reported)
    if not info.get("locate"):
        return "locate" in info and not info["damage"]
    chance = info["locate"]
    if info.get("aim") == "ALLY_OR_SELF" and actor.entity_id in candidate.target_ids and candidate.kind == "ACTION":
        chance *= NEXT_TURN
    blow = max((i["damage"] * i["hit_percent"] / 100 for i in context.tactics["actions"].values()
                if i["attack"] and i["ready"] and all(actor.resources.get(k, 0) >= n for k, n in i["costs"])), default=0)
    friends = sum(a.active and a.entity_id != actor.entity_id and relation(context, actor, a) == ALLY for a in context.actors)
    parts["search"] = chance * LIFE * (min(1, blow / actor.maximum_hp) + FOE_TURN * friends)
    # With no free walk left, look before paying the attack for more movement.
    if (info["economy"] == "BONUS_ACTION" and actor.action_available and blow
            and not context.search_move_candidate_id and not context.tactics["foes"]):
        parts["search"] += SEARCH
    return not info["damage"]


def soul_score(ctx, actor, candidate, score):
    from .souls import ACTIONS, LIGHT
    verb = ACTIONS.get(candidate.source_definition_id)
    if verb:
        worth = LIFE // 2 if verb == "seize" else LIFE
        why = "this can stop a soul from escaping"
        if verb == "imprison":
            grudge = candidate.target_ids[0] in ctx.tactics["actions"][candidate.source_definition_id]["grudges"]
            control = ctx.policy.tactic_weights.get("control", 9) > ctx.policy.weights.get("immediate_effect", 10)
            worth += 1 if grudge or control else -1
            why = "keep the one who drew my blood" if grudge else "keep the captive under control"
    elif move := ctx.tactics.get("soul_moves", {}).get(candidate.candidate_id):
        change, distance = move
        if LIGHT in actor.conditions:
            worth = change * LIFE + distance * 10
            why = "it puts the soul out of sight" if change > 0 else "keep away from the nearest hunter"
        elif change > 0 or (not change and distance < 0):
            worth = LIFE // 2 if change and actor.action_available else min(180, -distance * 4)
            why = "it brings a fleeing soul within reach"
            if score.total > worth:
                return
        else:
            return
    else:
        return
    part = ComponentScore(component="soul", value=worth, explanation=why)
    return score.model_copy(update={"total": worth, "components": (part,)})


def weigh_search(scores, path):
    """A free search walk can wait when an art is worth using here."""
    if path and any(s.total > STEP and any(p.component == "search" for p in s.components) for s in scores):
        return [s.model_copy(update={"total": STEP, "components": (s.components[0].model_copy(update={"value": STEP}),)})
                if s.components and s.components[0].component in ("search_unknown_opponent", "scout", "patrol") else s for s in scores]
    return scores


class Worth:
    """One decision: the foes, the owned strikes and the present place are worked out once for all of its moves."""

    def __init__(self, context):
        self.context, self.profile, policy = context, context.tactics, context.policy
        self.actor = next(a for a in context.actors if a.entity_id == context.active_actor_id)
        self.actions = self.profile.get("actions", {})
        self.enabled = bool(self.actions) and not context.bystander and ordinary_turn(context.legal_candidates)
        if not self.enabled:
            return
        # Whoever is down is no danger and no aim any more, though the game goes on listing them.
        self.life = {row[0]: row[1:] for row in self.profile.get("foes", ()) if row[1] > 0}
        self.down = {row[0] for row in self.profile.get("foes", ())} - set(self.life)
        self.foes = [a for a in context.actors if a.entity_id in self.life and relation(context, self.actor, a) == ENEMY]
        # A crowd of summons from one fighter should not be worth more than the fighter.
        summons = Counter(foe.owner_id for foe in self.foes if not foe.primary_combatant)
        only = self.profile.get("sole_foe")
        self.target_weight = {foe.entity_id: 0 if only not in (None, foe.entity_id) else 1 if foe.primary_combatant else SUMMON / summons[foe.owner_id] for foe in self.foes}
        self.friends = {a.entity_id: a for a in context.actors if a.active and relation(context, self.actor, a) == ALLY}
        self.fighting_friends = any(a.primary_combatant and a.current_hp > 0 and i != self.actor.entity_id for i, a in self.friends.items())
        self.missing = 1 - self.actor.current_hp / max(1, self.actor.maximum_hp)
        # What one enemy's turn against it would cost: next to nothing while it is healthy, everything once a single hit ends it.
        # Its fighting friends share the blows; alone it cannot win by staying away.
        left = max(1, self.actor.current_hp + self.actor.temporary_hp)
        self.danger = {f.entity_id: damage_factor(self.profile, f.entity_id, self.actor.entity_id) for f in self.foes}
        # A wound tells us to expect another blow even when it tells us nothing about where to aim.
        self.under_fire = self.profile.get("under_fire", False)
        bodies = self.profile.get("swarms", {}).get(self.actor.entity_id)
        foe_turn = 2 * bodies[0] if bodies else FOE_TURN * self.actor.maximum_hp  # a blow takes one of its bodies, however hard it is
        def deadly(factor):
            return LIFE / 2 * min(1, foe_turn / left * factor) ** 2 * (0.6 if self.fighting_friends else 0.2)
        self.deadly = deadly(1)
        self.peril = {key: deadly(factor) for key, factor in self.danger.items()}
        self.saving = saving(self.profile, self.actor, self.life, self.friends)
        weights = (policy.stress_weights if self.missing * 100 >= 100 - (policy.stress_triggers or {}).get("hp_pct", 0)
                   else None) or policy.weights
        tactics = policy.tactic_weights

        def lean(value):
            return (10 + min(20, max(0, value))) / 20
        self.dao = {"harm": lean(weights.get("immediate_effect", 10)), "finish": lean(weights.get("finish", 10)),
                    "control": lean(tactics.get("control", 10)), "setup": lean(tactics.get("setup", 10)),
                    "help": lean(weights.get("ally_support", 10)), "safety": lean(weights.get("survival", 10))}
        self.darkness, self.brightness = tactics.get("darkness", 0), tactics.get("brightness", 0)
        self.bands = policy.preferred_range_bands_ft or ((5, 30),)
        frame = context.own_knowledge
        self.light = {s.position: s.light for s in frame.squares if s.light is not None} if frame and (
            self.darkness or self.brightness) else {}
        self.strikes = {"ACTION": [], "BONUS_ACTION": []}
        # An area that finds nobody here, though an enemy is within its range, finds nobody from the next square either.
        near = min((_feet(self.actor.position, foe.position) for foe in self.foes), default=0)
        idle = {c.source_definition_id for c in context.legal_candidates if c.metadata.get("placement_ai_unavailable")
                and self.actions.get(c.source_definition_id, {}).get("range", 0) >= near}
        for key, info in self.actions.items():
            if key not in idle and info["attack"] and info["damage"] and info.get("ready", True) and info["economy"] in self.strikes and all(
                    self.actor.resources.get(pool, 0) >= cost for pool, cost in info["costs"]):
                self.strikes[info["economy"]].append(info)
        self.offered = {c.kind for c in context.legal_candidates if self.actions.get(c.source_definition_id, {}).get("attack")
                        and any(i in self.life for i in (*c.target_ids, *(c.metadata.get("hostile_damage_by_id") or ())))}
        self._reached = {}
        self.strongest = {economy: max((self.harm(info["damage"], foe, info) * self.chance(info, foe) for info in rows for foe in self.foes
                                        if self.aims(info, foe)), default=0) for economy, rows in self.strikes.items()}
        self.walk_target = self.strongest["ACTION"] + max((self.harm(i["damage"], f, i) * self.chance(i, f) for i in self.strikes["BONUS_ACTION"]
            if self.actor.bonus_action_available and not i.get("conditional") for f in self.foes if self.aims(i, f)), default=0)
        # What each weapon of its own on the ground would add to its strikes.
        self.lying = {aid: max(0, max((self.harm(info["damage"], foe, info) * self.chance(info, foe) for foe in self.foes), default=0)
                               - self.strongest["ACTION"]) for aid, info in self.actions.items() if info.get("lies_at")}
        # Better ground matters as much as the strikes made from it: a weak fighter must still close in.
        self.footing = min(1, self.strongest["ACTION"] / 100)
        self.here, self.here_parts = self.place(self.actor.position, self.profile.get("current_cover"))
        # How many of the abilities that stay up on their user are up already: the next one adds less.
        self.standing = sum(1 for source in self.profile.get("active_sources", ()) if self.actions.get(source, {}).get("setup"))

    # ---- what harm, help and control are worth
    @staticmethod
    def _share(amount, left, maximum):
        """Half for the life it takes, half for how near it brings the end: finishing beats spreading damage about."""
        amount = min(amount, left)
        return LIFE / 2 * (amount / max(1, maximum) + (amount / max(1, left)) ** 2) if amount > 0 else 0

    def harm(self, damage, foe, info=None):
        left, maximum, _armor = self.life[foe.entity_id]
        damage *= damage_factor(self.profile, self.actor.entity_id, foe.entity_id) * (info or {}).get("lands", {}).get(foe.entity_id, 1)
        if damage > 0 and (bodies := self.profile.get("swarms", {}).get(foe.entity_id)):
            damage = bodies[0] * (bodies[1] if info and info.get("area") else 1)
        worth = self._share(damage, left, maximum) * self.dao["finish" if damage >= left else "harm"]
        return 0 if self.profile.get("harms_nobody") else worth * self.target_weight[foe.entity_id]

    def aims(self, info, foe):
        return not (info.get("needs_sight") and foe.entity_id in self.profile.get("unseen", ()))

    def chance(self, info, foe):
        """How likely it works; whose d20 always shows one number, everybody can count."""
        armor, number = self.life[foe.entity_id][2], self.profile.get("numbers", {}).get
        if info.get("attack_bonus") is None:
            if "save_dc" in info and (known := number(foe.entity_id)):
                return 1 if known[0] + known[1].get(info["save"], 0) < info["save_dc"] else max(0, info["hit_percent"] - 50) / 50
            return info.get("hit_percent", 65) / 100
        if known := number(self.actor.entity_id):
            return int(known[0] + info["attack_bonus"] >= armor)
        return max(5, min(95, (21 + info["attack_bonus"] - armor) * 5)) / 100

    def own_harm(self, amount, friend=None):
        friend = friend or self.actor
        return self._share(amount, max(1, friend.current_hp + friend.temporary_hp), friend.maximum_hp)

    def cost(self, costs):
        return self._cost(self.actor, costs, self.profile.get("maximums", {}), self.profile.get("renewing", ()))

    @staticmethod
    def _cost(actor, costs, maximums, renewing=()):
        total = 0
        for pool, amount in costs:
            if pool in renewing or pool.startswith("resource:uses."):
                total += 8
            else:
                total += min(60, 70 * amount / max(1, maximums.get(pool) or amount))
                held = actor.resources.get(pool, 0)
                if empties_pool(pool, held, held - amount):
                    total += EXHAUSTED
        return total

    # ---- what a place is worth
    def _reach_worth(self, foe, feet, action=None):
        """What can be done to a foe from that far; `action` = whether the Action is still there, when it is not simply as now."""
        action = self.actor.action_available if action is None else action
        key = foe.entity_id, feet, action
        if key not in self._reached:
            total = 0
            for economy, ready in (("ACTION", action), ("BONUS_ACTION", self.actor.bonus_action_available)):
                best = 0
                for info in self.strikes[economy]:
                    if not self.aims(info, foe):
                        continue
                    gap = feet - info["range"]
                    if not ready and 0 < gap <= self.actor.speed_ft:
                        near = 0.9  # next turn it can walk first, but so can the enemy
                    else:
                        near = 1 if gap <= 0 else 0.5 * max(0, 1 - gap / 150)
                    if near:
                        near *= CROWDED if ready and feet <= 5 and info["range"] > 10 and not info.get("area", {}).get("centred") else 1
                        best = max(best, near * self.harm(info["damage"], foe, info) * self.chance(info, foe))
                total += best * (1 if ready else NEXT_TURN)
            self._reached[key] = total
        return self._reached[key]

    @staticmethod
    def _near(position, spot):
        """A weapon within reach can be picked up; from farther off every step nearer counts."""
        feet = _feet(position, spot)
        return 1 if feet <= 5 else 0.5 * max(0, 1 - feet / 150)

    def _exposed(self, foe, feet):
        """How much one foe that far away threatens to end it."""
        return self.peril[foe.entity_id] * (1 if foe.primary_combatant else SUMMON) * max(0.3, 1 - feet / 120)

    def _off(self, feet):
        """How far that is from where it likes to fight; every step nearer counts, over any distance."""
        return 0.8 * min(max(0, low - feet, feet - high) for low, high in self.bands)

    def place(self, position, cover=0):
        if not self.foes:
            return 0, {}
        from .ai_tactics import _position_key
        distances = [(_feet(position, foe.position), foe) for foe in self.foes]
        lost = self.profile.get("lost_from", {}).get(_position_key(position), ())
        reach = max(self._reach_worth(foe, feet, False if foe.entity_id in lost else None) for feet, foe in distances) + max(
            (gain * self._near(position, self.actions[aid]["lies_at"]) for aid, gain in self.lying.items()), default=0)
        beside = sum(1 for feet, foe in distances if feet <= 5)
        danger = 15 * max(0, beside - 1) * (1 + 2 * self.missing) + sum(self._exposed(foe, feet) for feet, foe in distances)
        nearest = min(feet for feet, _foe in distances)
        ground = 5 * (cover or 0) - self._off(nearest)
        light = self.light.get((position.x, position.y, position.z))
        ground += 2 * self.darkness if light == 0 else self.brightness * 2 - self.darkness if light == 2 else 0
        if self.profile.get("flank_positions"):
            ground += 20 * bool(self.profile["flank_positions"].get(_position_key(position)))
        parts = {"reach": reach, "danger": -danger * self.dao["safety"], "ground": ground * self.footing}
        return sum(parts.values()), parts

    def move(self, candidate):
        if candidate.destination is None:
            return {"step": -10 * STEP}
        facts = candidate.metadata
        _total, there = self.place(candidate.destination, facts.get("cover_from_nearest_hostile"))
        parts = {name: value - self.here_parts[name] for name, value in there.items()}
        # Only a free walk that brings the whole available sequence into reach competes at its full value.
        if self.actor.action_available and not facts.get("teleport") and self.here_parts.get("reach", 0) < self.walk_target <= there.get("reach", 0):
            parts["reach"] = self.walk_target
        parts["step"] = -STEP - candidate.movement_cost_ft / 20
        if [candidate.destination.x, candidate.destination.y] in self.profile.get("pickups", ()):
            parts["help"] = CONTROL  # a friend's pickup stands there
        if not facts.get("teleport"):
            parts["risk"] = -sum(self.own_harm(self.actor.maximum_hp / 8 * self.danger[aid]) for aid in facts.get("reaction_exposure") or ()
                                 if aid in self.life)
        if facts.get("hazard_exposure") or facts.get("zone_hazard_exposure"):
            parts["risk"] = parts.get("risk", 0) - self.own_harm(self.actor.maximum_hp / 5)
        here, there = ((facts.get("flight_tactics") or {}).get(place) or {} for place in ("current", "destination"))
        if here.get("attack_target_ids") and there.get("attack_target_ids"):  # it strikes from both: better where fewer strike back
            before, after = set(here.get("melee_threat_ids", ())), set(there.get("melee_threat_ids", ()))
            height = {foe.entity_id: candidate.destination.z - foe.position.z for foe in self.foes}
            away = sum(height.get(key, 0) >= 2 for key in before - after) - len(after - before)  # beside it they just walk up
            parts["danger"] = parts.get("danger", 0) + (OUT_OF_REACH + self.deadly / 2) * away * self.dao["safety"]
        frame = self.context.own_knowledge
        if frame is not None and frame.harms:
            parts["escape"] = 3 * max(0, movement_features(frame, candidate).get("escape") or 0)
        if compass := self.profile.get("compass"):
            from .formation_gates import escape_score
            parts["escape"] = escape_score(compass, candidate.destination) - escape_score(compass, self.actor.position)
        return parts

    # ---- what an ability is worth
    def ability(self, candidate):
        facts, info = candidate.metadata, self.actions.get(candidate.source_definition_id) or {}
        costs = facts.get("compiled_costs") or info.get("costs") or ()
        parts = {"cost": -self.cost(costs) - info.get("lost", 0) * LIFE / self.actor.maximum_hp - self.given_up(info) - LIFE * bool(self.saving and info.get("long_rest"))}
        if info.get("own_life"):
            parts["own_harm"] = -self.own_harm(info["own_life"])
        if info.get("avoids_loss"):
            parts["help"] = self.own_harm(info["avoids_loss"])
        if opportunity(self.context, self.actor, info, candidate, parts):
            return parts
        if gain := info.get("ring_gain"):
            parts["ring"] = CONTROL * gain
        if "catches" in info:  # an act on a ring of gates knows whom it reaches
            aimed = [foe for foe in self.foes if foe.entity_id in candidate.target_ids] or self.foes
            parts["harm"] = sum(self.harm(info["catches"].get(foe.entity_id, 0), foe) for foe in aimed)
            if info.get("reads"):
                parts["search"] = CONTROL
            return parts
        if field := info.get("field"):
            from .gate2_runtime_models import Position
            aim, radius = candidate.destination, field["radius"]
            if any(_feet(aim, Position(**spot)) <= radius + size for spot, size in field["overlap"]):
                return parts
            if field["control"]:
                parts["control"] = sum(self.harm(field["control"], foe) for foe in self.foes if foe.position == aim)
            parts["harm"] = sum(self.harm(field["damage"], foe) for foe in self.foes if _feet(aim, foe.position) <= radius)
            parts["help"] = sum(self._help(friend, field["healing"], field["protection"])
                                for friend in self.friends.values() if _feet(aim, friend.position) <= radius)
            return parts
        if info.get("lies_in_wait") and (aim := candidate.destination or self.actor.position):  # a trap is laid on the way an enemy has still to come
            here = self.actor.position
            parts["harm"] = NEXT_TURN * max((self.harm(info["lies_in_wait"], foe) for foe in self.foes if 5 < _feet(here, foe.position)
                                             and _feet(here, aim) + _feet(aim, foe.position) <= _feet(here, foe.position) + 5), default=0)
            return parts
        if "form_outcome" in info:
            parts["command"] = max((self.harm(info["form_outcome"], foe) for foe in self.foes), default=0)
            return parts
        if falls := info.get("falls"):  # onto the first enemies that way, at the price of its own landing
            return {"harm": sum(chance * self.harm(pain, foe) for key, pain, chance in falls["met"] for foe in self.foes if foe.entity_id == key),
                    "own_harm": -self.own_harm(falls["own"])}
        if info.get("passenger") == "boards":  # out of reach of whoever would break its Concentration, as long as it has any
            return {"guard": 3 * CONTROL if self.actor.concentration_source_id else 0}
        if "puts" in info and candidate.target_ids:  # a friend out of reach, an enemy away from ours or onto ground that hurts it
            key = candidate.target_ids[0]
            if foe := next((foe for foe in self.foes if foe.entity_id == key), None):
                ours = [friend for friend in self.friends.values() if _feet(foe.position, friend.position) <= 5]
                return {"control": CONTROL * self.chance(info, foe) * (2 if foe.entity_id in info["puts"] else .5 if ours else 0)}
            one = self.friends[key]
            pressed = sum(self.danger[foe.entity_id] for foe in self.foes if _feet(foe.position, one.position) <= 5)
            return {"help": self._help(one, 0, NEXT_TURN * FOE_TURN * one.maximum_hp * pressed)}
        if "many_bodies" in info:  # from now on a blow takes one body, however hard it is
            return {**parts, "setup": max(0, self.followup_gain(candidate, info)) if "unlocks" in info else 0, "guard": WORTH_OF_MANY * sum(self._exposed(foe, _feet(self.actor.position, foe.position)) for foe in self.foes)}
        if info.get("lays_down"):  # one that hurts nobody helps only friends who fight
            return {"setup": 0 if self.fighting_friends else CONTROL}
        if info.get("lets_go"):
            return {"setup": CONTROL}
        if "frees" in info:
            return {"setup": info["frees"] * self.loose(info), "own_harm": parts.get("own_harm", 0)}
        if info.get("passenger"):
            return {"help": CONTROL if any(friend.current_hp <= 0 and _feet(self.actor.position, friend.position) <= 5
                                       for friend in self.friends.values()) else 0}
        if fatal := info.get("fatal_expiry"):
            # Certain death buys a few turns only when another blow would already finish us.
            if self.missing >= 0.85 and self.foes:
                return {"help": LIFE * self.missing, "guard": LIFE * bool(fatal.get("hp_floor")),
                        "setup": LIFE * fatal.get("extra_actions", 0), "own_harm": -LIFE}
            return {"own_harm": -LIFE}
        if info.get("bars_offence"):
            return parts  # Scouting leaves the fighter unable to attack or force saves.
        if info.get("return_to_body"):
            return {"way": BEFORE_SEARCH}
        if "readied" in info:
            return {"cost": -self.cost(info["costs"]), "harm": (READIED if self.profile.get("guesses") else GUESS) * self._share(info["readied"], self.actor.maximum_hp, self.actor.maximum_hp)}
        if facts.get("target_knowledge") == "LAST_OBSERVED":
            # Nobody is known to be there. Where the place is hidden it is a guess at half a chance, struck blindly.
            if info.get("attack") and set(candidate.target_ids) & set(self.profile.get("guesses", ())):
                parts["harm"] = GUESS * self._share(info["damage"], self.actor.maximum_hp, self.actor.maximum_hp)
            return parts
        if info.get("lies_at"):  # with nobody in view it takes its weapon first, then looks for them
            return {**parts, "setup": self.lying[candidate.source_definition_id] if self.foes else BEFORE_SEARCH}
        if info.get("opens_walls") and not self.offered:
            return {"way": BEFORE_SEARCH}
        if info.get("searches"):  # an enemy behind a veil: nothing can be aimed at it until it is found
            parts["way"] = 0 if self.offered else SEARCH + 1
        caught = facts.get("hostile_damage_by_id") or (info["jumps"].get(candidate.target_ids[0], {}) if "jumps" in info and candidate.target_ids else {})
        if "wounds" in info and not caught:
            caught = {key: info["wounds"][key] for key in facts.get("creatures_in_area", ()) if key in info["wounds"]}
        if info.get("area_control") and not info["damage"] and facts.get("creatures_in_area"):
            caught = {foe.entity_id: 0 for foe in self.foes if foe.entity_id in facts["creatures_in_area"]}
        targets = {foe.entity_id: foe for foe in self.foes if foe.entity_id in candidate.target_ids or foe.entity_id in caught}
        around = not targets and {foe.entity_id: foe for foe in self.foes if foe.entity_id in info.get("finds", ())}
        if around:
            targets = around
        damage = 0 if info.get("non_damage_zone") else info["damage"] if around or info.get("scaled") or info.get("calls") else int(facts.get("expected_damage", info.get("damage", 0)) or 0)
        caught = caught or info.get("wounds", {})
        if "ripens" in info:  # not yet, unless it kills
            caught = {key: n if n >= min(info["ripens"][key], self.life[key][0]) else 0 for key, n in caught.items()}
        parts["harm"] = sum(self.harm(caught.get(key, damage), foe, info) * self.chance(info, foe) for key, foe in targets.items())
        if len(self.foes) > 1 and damage and (answered := targets.keys() & set(self.profile.get("drums", ()))):  # a hit gives that one a turn
            parts["own_harm"] = parts.get("own_harm", 0) - NEXT_TURN * self.own_harm(FOE_TURN * self.actor.maximum_hp) * sum(
                self.chance(info, targets[key]) for key in answered)
        if debts := info.get("debts"):
            parts["harm"] = sum(self.harm(debts[foe.entity_id], foe) for foe in self.foes if foe.entity_id in debts)
        if info.get("echo") or info.get("release_radius"):
            from .gate2_runtime_models import Position
            radius = info.get("release_radius")
            if radius:
                amount = info["scaled"]
            else:
                radius, divisor, cap = info["echo_limit"]
                lost = sum(n for p, n in info["echo"] if _feet(candidate.destination, Position(**p)) <= radius)
                amount = min(lost // divisor, cap) * NEXT_TURN
            parts["harm"] = sum(self.harm(amount, foe) for foe in self.foes if _feet(foe.position, candidate.destination) <= radius)
        if "hp_damage" in info:
            unit = info["hp_damage"]
            # The projected enemy health band has no useful last digit.
            parts["harm"] += sum(self.harm((unit - 1) / 2 if unit else foe.current_hp, foe)
                                 * self.chance(info, foe) for foe in targets.values())
        if unshielded := info.get("unshielded_damage"):
            parts["harm"] += sum(self.harm(unshielded, foe) for foe in targets.values() if not foe.temporary_hp)
        if later := info.get("delayed_damage"):
            parts["harm"] += NEXT_TURN * sum(self.harm(later, foe) * self.chance(info, foe) for foe in targets.values() if foe.entity_id not in info.get("laid", ()))
        if "lays" in info and (caught or not targets):  # without a blow of its own, its damage is that of the area
            parts["standing"] = self.held_ground(info["lays"][0], set(facts.get("creatures_in_area", ())) - set(info["lays"][1]), info)
        if "primes" in info:
            parts["standing"] = parts.get("standing", 0) + self.primed(facts.get("creatures_in_area", ()), *info["primes"])
        if "wakes" in info:
            parts["standing"] = self.held_ground(*info["wakes"])
        if "moves_harm" in info:
            parts["standing"] = self.moved_ground(info["moves_harm"], candidate.target_ids)
        if "bleeds" in info and (others := len(targets) - 1):
            parts["harm"] += NEXT_TURN * sum(self.harm(info["bleeds"] * others / (others + 1), foe) * self.chance(info, foe) * (1 - (1 - self.chance(info, foe)) ** others) for foe in targets.values())
        if info.get("turns_it"):  # its own blows fall on its friends
            parts["harm"] += NEXT_TURN * sum(self.chance(info, foe) * max((self.harm(FOE_TURN * foe.maximum_hp, other) for other in self.foes if other is not foe), default=0) for foe in targets.values())
        wronged = [self.friends[key] for key in (*caught, *(candidate.target_ids if info.get("harms_friend") else ())) if key in self.friends]
        points = max(info.get("control", 0), int(facts.get("rider_utility") or 0), info.get("area_control", 0) if caught or around else 0)
        if "worth" in info:
            parts["setup"] = self.stated(candidate.source_definition_id, info["worth"]) * self.strongest["ACTION"]
        elif info.get("heals"):
            parts["harm"] -= sum(self.harm(self.life[key][1], foe) for key, foe in targets.items())  # it would mend an enemy
            if info.get("unlocks"):
                parts["setup"] = self.followup_gain(candidate, info)
        elif info.get("leaps") and targets:  # beside an enemy for nothing: worth the blow that becomes possible there
            blow = max((hit["damage"] for hit in self.actions.values() if hit["attack"] and hit.get("melee") and hit["economy"] == "ACTION"), default=0)
            parts["setup"] = CALLED_HIT * max(self.harm(blow, foe) * (_feet(self.actor.position, foe.position) > 5) for foe in targets.values()) if self.actor.action_available else 0
        elif "casts" in info:  # a technique of its own: from another body at this enemy now, or kept for the first that gives it a reason
            parts["command"] = (CALLED_HIT if targets else NEXT_TURN) * max((self.harm(info["casts"], foe) for foe in targets.values() or self.foes), default=0)
        elif targets and (info.get("this_turn") or info.get("too_late")):
            parts["setup"] = self.edge(info, targets)
        elif targets:
            if not info.get("for_willing"):
                parts["control"] = sum(points * CONTROL * self.dao["control"] * self.target_weight[foe.entity_id]
                                       * self.chance(info, foe) for foe in targets.values()
                                       if foe.entity_id not in info.get("laid", ())  # all it would bring already stands there
                                       and info.get("shuts", {}).get(foe.entity_id, 1))  # nothing seen yet that could be shut
                parts["control"] += sum(NEXT_TURN * self.own_harm(info["shuts"][key]) * self.chance(info, foe) for key, foe in targets.items() if "shuts" in info)
            if info.get("unlocks"):
                parts["setup"] = self.followup_gain(candidate, info)
        elif info.get("calls"):
            parts["command"] = self.calling(candidate, damage)
        elif "turn_of" in info:
            parts["command"] = CALLED_HIT * max((self.harm(info["turn_of"], foe) for foe in self.foes), default=0)
            if payer := info.get("friend_pays"):
                parts["allies"] = -self.own_harm(payer[1], self.friends[payer[0]])
        elif "beats" in info:  # the turns it will be given instead of its own
            parts["setup"] = (info["beats"] - 1.2) * self.strongest["ACTION"]
        elif "lends" in info:  # a friend strikes whoever stands beside it
            friends = [self.friends[key] for key in candidate.target_ids if key in self.friends]
            parts["command"] = CALLED_HIT * max((self.harm(info["lends"], foe) for friend in friends for foe in self.foes if _feet(friend.position, foe.position) <= 5), default=0)
        elif "blows" in info:  # whoever bears it strikes more often, in its next turn and in those after
            parts["setup"] = 0 if candidate.source_definition_id in self.profile.get("active_sources", ()) else (1 + self.lasting()) * CALLED_HIT * max(
                (self.harm(info["blows"][key], foe) for key in candidate.target_ids for foe in self.foes), default=0)
        elif "commands" in info and self.foes:
            blow = CALLED_HIT * max(self.harm(info["commands"], foe) for foe in self.foes)  # as an Action, instead of its own
            parts["command"] = blow if info["economy"] == "ACTION" else max(blow, 60 + min(points, 8) * CONTROL)
        elif (not damage or info.get("setup")) and "wakes" not in info and not wronged and not facts.get("empty_area") and not self.down.intersection(candidate.target_ids):
            parts["setup"] = self.preparation(candidate, info, points)
        if info.get("creates_darkness") and self.light.get((self.actor.position.x, self.actor.position.y, self.actor.position.z)) != 0:
            parts["setup"] = parts.get("setup", 0) + 4 * self.darkness
        parts["help"] = parts.get("help", 0) + sum(self.help(row) * (self.missing if row["target_id"] == self.actor.entity_id and candidate.kind == "ACTION" and "ACTION" in self.offered else 1)
                            for row in facts.get("useful_recovery") or ())
        if info.get("healing") or info.get("temp_hp"):
            parts["help"] += self._help(self.actor, min(self.actor.maximum_hp - self.actor.current_hp, info.get("healing", 0)),
                                       max(0, info.get("temp_hp", 0) - self.actor.temporary_hp))
        if info.get("held_guard") and self.foes and candidate.source_definition_id not in self.profile.get("active_sources", ()):
            protected = [self.friends[key] for key in candidate.target_ids if key in self.friends] or [self.actor]
            parts["help"] += sum(self._help(friend, 0, info["held_guard"]) for friend in protected)
        if info.get("fools"):  # half the enemies take it for a friend and leave it alone
            parts["help"] += self._help(self.actor, 0, NEXT_TURN * FOE_TURN * self.actor.maximum_hp * sum(self.danger.values()))
        if "hampers" in info:
            inside = facts.get("creatures_in_area", ())
            parts["harm"] += NEXT_TURN * sum(self.harm(info["pays_out"], foe) for foe in self.foes if foe.entity_id in inside)
            parts["help"] += self._help(self.actor, 0, FOE_TURN * self.actor.maximum_hp * max(0, sum(info["hampers"].get(key, 0) for key in inside)))
        if info.get("bars", 0) > 0:  # a rule on everybody around takes more from the enemies than from its friends
            parts["help"] += self._help(self.actor, 0, FOE_TURN * self.actor.maximum_hp * info["bars"])
        if pulls := info.get("pulls"):  # out of a body: it hurts, a better weapon is in hand for the next turns, and there is room for the next one
            foe = next((foe for foe in self.foes if foe.entity_id == pulls["body"]), None)
            parts["harm" if foe else "own_harm"] = self.harm(pulls["hurts"], foe) if foe else parts.get("own_harm", 0) - self.own_harm(pulls["hurts"])
            if not info["attack"]:
                parts["setup"] = 2 * max(0, CALLED_HIT * max((self.harm(pulls["arms"], foe) for foe in self.foes), default=0) - self.strongest["ACTION"]) + (
                    CONTROL if pulls["full"] and self.foes else 0)
        if info.get("quiets"):  # an enemy's treasure, until its next turn: it helps the friends who strike before that
            parts["control"] = CONTROL * min(4, info["quiets"])
        if info.get("cleanses"):
            parts["help"] += CONTROL * (4 if info["economy"] == "NONE" else 1)  # for nothing: first of all
        if facts.get("self_harm"):
            parts["own_harm"] = parts.get("own_harm", 0) - self.own_harm(max(1, int(facts.get("self_expected_damage") or 0)))
        if facts.get("unavoidable_allies_in_area"):
            hurt = max(int(facts.get("ally_expected_damage") or 0), 5)
            parts["allies"] = -1.2 * max(self.own_harm(hurt, friend) for friend in self.friends.values())
        elif wronged:
            parts["allies"] = -1.2 * sum(self.own_harm(max(damage, 5), friend) for friend in wronged)
        # A compulsory blast around the first target also reaches friends and the attacker.
        for radius, amount in info.get("blasts", ()):
            centre = targets.get(candidate.target_ids[0]) if candidate.target_ids else None
            if centre:
                for friend in self.friends.values():
                    if _feet(centre.position, friend.position) <= radius:
                        key = "own_harm" if friend is self.actor else "allies"
                        parts[key] = parts.get(key, 0) - 1.2 * self.own_harm(amount, friend)
        for key in info.get("finds_friends", ()):
            whose = "own_harm" if key == self.actor.entity_id else "allies"
            parts[whose] = parts.get(whose, 0) - 1.2 * self.own_harm(damage, self.friends[key])
        if facts.get("nonenemy_area_count"):
            parts["allies"] = parts.get("allies", 0) - 150 * int(facts["nonenemy_area_count"])
        if info.get("guard") or candidate.source_definition_id == "system:combat.dash":
            parts.pop("setup", None)
            parts["guard"] = 0 if not info.get("guard") and self.context.search_move_candidate_id else self.guard(candidate, info)
        if facts.get("teleport"):
            parts.update({name: value for name, value in self.move(candidate).items() if name != "step"})
        return parts

    def stated(self, source, worth):
        """What an effect says it is ``worth`` to a computer's fighter, where nothing it does now shows it: so many tenths of its best Action
        (``tenths``; ``each``: for every enemy), counting enemies ``foe_within_ft``, and nothing while it still holds.
        With ``while``, a state of its own, it counts just as long as that is true, and is worth nothing otherwise (ai_tactics)."""
        near = worth.get("foe_within_ft")
        foes = sum(near is None or _feet(self.actor.position, foe.position) <= near for foe in self.foes)
        return 0 if "while" not in worth and source in self.profile.get("active_sources", ()) else worth["tenths"] / 10 * (foes if worth.get("each") else bool(foes))

    def held_ground(self, harm, inside, info=None):
        """What an area does to those who start their turns in it: soon, and the earlier in the fight the likelier, again."""
        return NEXT_TURN * (1 + self.lasting()) * sum(self.harm(harm, foe, info) for foe in self.foes if foe.entity_id in inside)

    def primed(self, inside, harm, costs, spared=()):
        """An area that goes off next turn: of itself, or by another action of its own."""
        if any(self.actor.resources.get(pool, 0) < n for pool, n in costs):
            return 0
        return max(0, NEXT_TURN * (sum(self.harm(harm, foe) for foe in self.foes if foe.entity_id in inside and foe.entity_id not in spared) - self.cost(costs)))

    def moved_ground(self, moves, aimed):
        """What an area gains by standing over other enemies than now, and by going over some on the way."""
        harm, now, then, *swept = moves
        return sum(self.harm(harm, foe) for foe in self.foes if swept and foe.entity_id in swept[0]) + self.held_ground(harm, then.get(None) or then.get(next(iter(aimed), None), ())) - self.held_ground(harm, now)

    def given_up(self, info):
        """What the lasting art this ends is still worth: by its own word of the best Action, or by whom its area holds."""
        if "lost_area" in info:
            return self.held_ground(*info["lost_area"])
        return self.stated(None, info["lost_worth"]) * (self.strongest["ACTION"] or CONTROL) if "lost_worth" in info else 0

    def preparation(self, candidate, info, points):
        """An ability that harms nobody and leaves something behind for its user or a friend."""
        conditions = info.get("conditions", ())
        if (candidate.source_definition_id in self.profile.get("active_sources", ()) or info.get("too_late")
                or any(c.endswith("prone") or c in self.actor.conditions for c in conditions)):
            return 0
        gain = 0
        if extra := info.get("next_melee"):
            gain = NEXT_TURN * max((self.harm(extra, foe) for foe in self.foes
                                    if _feet(self.actor.position, foe.position) <= self.actor.movement_remaining_ft + 5), default=0)
        if each := info.get("full_healing"):  # worth it before the best healing it has for a friend now, which then gives about half as much again
            best = max((self.help(row) for c in self.context.legal_candidates for row in c.metadata.get("useful_recovery") or ()
                        if row["target_id"] != self.actor.entity_id), default=0)
            return best * 1.5 - self.own_harm(2 * each) if best / 2 > self.own_harm(2 * each) else 0
        if info.get("turn_harm"):  # its blows this turn, if it can still strike, and those after
            turns = self.actor.action_available + self.lasting()
            gain += turns * (max((self.harm(info["turn_harm"], foe) for foe in self.foes), default=0) - self.own_harm(info.get("turn_costs", 0)))
        if info.get("unlocks"):
            gain = max(gain, self.followup_gain(candidate, info))
            # The state itself is the key. Independent benefits such as flight or immunity still count.
            if not info["other_benefits"]:
                return gain
        if info.get("this_turn"):
            return gain + self.edge(info)
        # The more is up already, the less one more preparation can add.
        return gain + points * 12 * self.dao["setup"] * self.lasting() / (1 + self.standing)

    def loose(self, info):
        """What getting out of a hold gives: an even fight again, and the enemies a walk then brings into reach."""
        ready = self.actor.action_available and info["economy"] != "ACTION"
        gaps = [(foe, _feet(self.actor.position, foe.position)) for foe in self.foes]
        return 4 * CONTROL + max((self._reach_worth(foe, max(5, feet - self.actor.speed_ft), ready) - self._reach_worth(foe, feet, ready)
                                  for foe, feet in gaps), default=0)

    def followup_gain(self, candidate, info):
        """Compare the best affordable strikes from here for the lifetime of the preparation."""
        left = dict(self.actor.resources)
        for pool, n in info["costs"]:
            left[pool] -= n
        best = 0
        for key, (turns, loss, aims) in info["unlocks"].items():
            hit = self.actions[key]
            risk = self.own_harm(loss)
            if shield := info.get("absorption"):
                incoming = FOE_TURN * self.actor.maximum_hp * (sum(self.danger.values()) + self.under_fire)
                if incoming >= self.actor.current_hp + self.actor.temporary_hp:
                    through = incoming - shield + loss if incoming >= shield else 0
                    # Surviving the turn saves a whole life, even at the last hit point.
                    risk = -LIFE if through < self.actor.current_hp + self.actor.temporary_hp else 0
                    best = max(best, -risk)
            if not aims or any(left.get(pool, 0) < n for pool, n in hit["costs"]):
                continue
            slot = hit["economy"]
            now = slot != candidate.kind and (self.actor.action_available if slot == "ACTION" else self.actor.bonus_action_available)
            # The discounted series ends with the state. A scene has no fixed last turn.
            tail = NEXT_TURN ** (turns - 1) if turns else 0
            uses = now + self.lasting() * NEXT_TURN * (1 - tail) / (1 - NEXT_TURN)

            def value(move, targets):
                total = -self.cost(move["costs"]) * uses
                for foe in self.foes:
                    i = foe.entity_id
                    if i not in targets or not self.aims(move, foe):
                        continue
                    hits = self.chance(move, foe) * uses
                    damage = max(targets[i], info["strike_floor"]) if targets[i] else 0
                    # Repeated hits cannot take more life than a foe has left.
                    total += min(self.harm(damage, foe) * hits, self.harm(self.life[i][0], foe))
                    total += move["control"] * CONTROL * self.dao["control"] * self.target_weight[i] * hits
                return total

            before = 0
            for c in self.context.legal_candidates:
                move = self.actions.get(c.source_definition_id)
                if c.kind == slot and move and (move["attack"] or move["control"]):
                    facts = (c.metadata.get("placement_evaluation") or {}).get("metadata") or c.metadata
                    targets = facts.get("hostile_damage_by_id") or {i: facts.get("expected_damage", move["damage"]) for i in c.target_ids}
                    before = max(before, value(move, targets))
            after = max(value(hit, targets) for targets in aims)
            best = max(best, (after - before) * self.dao["setup"] - risk)
        return best

    def lasting(self):
        """The longer the fight has gone on, the less something that pays off later can still give back."""
        return 4 / (3 + self.context.round_number)

    def calling(self, candidate, damage):
        """A creature brought into the fight: the harm of its first strikes to the enemy they hurt most (to one like its caller while
        none is in sight), and set down near an enemy rather than far from one."""
        harm = max((self.harm(damage, foe) for foe in self.foes), default=self._share(damage, self.actor.maximum_hp, self.actor.maximum_hp))
        far = min((_feet(candidate.destination, foe.position) for foe in self.foes), default=0) if candidate.destination else 0
        return harm * CALLED_HIT * self.lasting() - far / 5

    def edge(self, info, targets=()):
        """What makes only the strikes of this turn better. It comes before them or not at all, so it counts together with the strike
        it helps, unless the same Bonus Action hurts more by itself."""
        from .ai_tactics import boost
        if info.get("too_late") or not self.actor.action_available:
            return 0
        other = self.strongest["BONUS_ACTION"] if "BONUS_ACTION" in self.offered else 0
        return max((worth * (1 + gain) for c in self.context.legal_candidates if c.kind == "ACTION"
                    if (hit := self.actions.get(c.source_definition_id)) and hit["attack"] and (gain := boost(info, hit))
                    for foe in (targets.values() if targets else self.foes)
                    for view in [c.metadata.get("placement_evaluation") or {}]
                    if foe.entity_id in (*c.target_ids, *((view.get("metadata") or c.metadata).get("hostile_damage_by_id") or ()), *hit.get("finds", ()))
                    if (worth := self.harm(hit["damage"], foe) * self.chance(hit, foe)) * gain > other + self.cost(info["costs"])), default=0)

    def help(self, row):
        friend = self.friends.get(row["target_id"])
        if friend is None:
            return 0
        healing, shield = int(row["healing_hp"]), int(row["temporary_hp"])
        worth = self._help(friend, healing, shield)
        return worth * (self.dao["help"] if friend.entity_id != self.actor.entity_id else 1) * (
            1 if friend.primary_combatant else SUMMON)

    @staticmethod
    def _help(friend, healing, shield):
        missing = 1 - friend.current_hp / max(1, friend.maximum_hp)
        worth = LIFE * (healing * (0.4 + 0.8 * missing) + shield * 0.4) / max(1, friend.maximum_hp)
        if friend.current_hp <= 0:
            worth += 250  # back on its feet: a whole turn for the side
        return worth

    def guard(self, candidate, info):
        near = self.under_fire + sum(1 if foe.primary_combatant else SUMMON for foe in self.foes if _feet(self.actor.position, foe.position) <= 40)
        if info.get("defense"):
            if self.offered and not self.fighting_friends:
                return 0  # nobody else will win the fight meanwhile
            strike = self.strongest["ACTION"] if info.get("economy", "ACTION") == "ACTION" and "ACTION" not in self.offered and any(
                _feet(self.actor.position, foe.position) - row["range"] <= self.actor.movement_remaining_ft
                for row in self.strikes["ACTION"] for foe in self.foes) else 0  # it could still walk up and use that Action to hit
            return min(140, near * (3 + 0.4 * self.deadly)) * self.dao["safety"] - strike
        if candidate.source_definition_id == "system:combat.dash":
            if self.offered or not self.foes:
                hidden = [a for a in self.context.actors if a.entity_id in self.profile.get("guesses", ())]
                beside = any(_feet(self.actor.position, a.position) <= 5 for a in hidden)
                return 0 if self.offered or beside else SEARCH
            # The Action buys that much more ground: worth it when the next turn starts from a better place.
            feet, foe = min(((_feet(self.actor.position, foe.position), foe) for foe in self.foes), key=lambda row: row[0])
            walked = max(5, feet - self.actor.movement_remaining_ft)
            dashed = max(5, walked - self.actor.speed_ft)
            return max(0, self._reach_worth(foe, dashed, False) - self._reach_worth(foe, walked, False)
                       + (self._off(walked) - self._off(dashed)) * self.footing
                       - (self._exposed(foe, dashed) - self._exposed(foe, walked)) * self.dao["safety"])
        return 40 if self.missing >= 0.75 and self.here_parts.get("danger") and self.fighting_friends else 0

    # ---- the seam of the controller (gate4_controller._primary_choice)
    def score(self, candidate, legacy):
        if choice := soul_score(self.context, self.actor, candidate, legacy):
            return choice
        if not self.enabled or any(part.component in _SETTLED for part in legacy.components):
            return legacy
        view = candidate.metadata.get("placement_evaluation")
        view = LegalCandidate.model_validate(view) if view else candidate
        if candidate.candidate_id == self.context.search_move_candidate_id:
            parts = {"way": LIFE}
        elif "standing_cost_ft" in candidate.metadata:
            parts = {"stand": LIFE}  # only walking is paid, and every strike made lying down is worse
        elif candidate.kind == "MOVE":
            parts = self.move(view)
        elif candidate.kind == "END_TURN" or candidate.kind == "HOLD_POSITION":
            parts = {"wait": -20 if candidate.kind == "HOLD_POSITION" else 1}  # before a move that changes nothing
        else:
            parts = self.ability(view)
            judged = self.actions.get(view.source_definition_id, {}).get("judged")
            if judged is not None:  # a law forbids it here: as likely as not it is lost, and hurts
                parts = {name: value / 2 if value > 0 else value for name, value in parts.items()}
                parts["own_harm"] = parts.get("own_harm", 0) - self.own_harm(judged)
        kept = [part for part in legacy.components if part.component in ("observed_area_stay", "repeated_setting") and part.value]
        rows = (*(ComponentScore(component=name, value=round(value), explanation=WORDS[name]) for name, value in parts.items()
                  if round(value)), *kept)
        return legacy.model_copy(update={"components": rows, "total": sum(row.value for row in rows)})

    def with_self_followups(self, scores, candidates):
        # A move that frees another strike competes with spending the bonus action first.
        moves = {key: info["followups"] for key, info in self.actions.items() if info.get("followups")}
        if moves:
            best = {}
            for score in scores:
                key = candidates[score.candidate_id].source_definition_id
                best[key] = max(score.total, best.get(key, 0))
            gain = {}
            for key, options in moves.items():
                left = dict(self.actor.resources)
                for pool, n in self.actions[key]["costs"]:
                    left[pool] -= n
                gain[key] = max((best.get(other, 0) for other in options
                                 if all(left.get(pool, 0) >= n for pool, n in self.actions[other]["costs"])), default=0)
            for i, score in enumerate(scores):
                if extra := gain.get(candidates[score.candidate_id].source_definition_id):
                    part = ComponentScore(component="followup", value=extra, explanation="it opens another strike this turn")
                    scores[i] = score.model_copy(update={"total": score.total + extra, "components": (*score.components, part)})
        # Price preparation with the strike it enables, before that strike spends its slot.
        for i, score in enumerate(scores):
            info = self.actions.get(candidates[score.candidate_id].source_definition_id, {})
            if kind := info.get("prepares_kind"):
                best = max((s.total for s in scores
                            if (strike := self.actions.get(candidates[s.candidate_id].source_definition_id, {})).get("source_kind") == kind
                            and strike["attack"] and (info["economy"] == "NONE" or strike["economy"] != info["economy"])), default=0)
                if best > 0:
                    part = ComponentScore(component="setup", value=round(best * (1 + info["benefit"])),
                                          explanation="it strengthens a strike still available this turn")
                    scores[i] = score.model_copy(update={"total": score.total + part.value, "components": (*score.components, part)})
        # What weakens an enemy for nothing comes first: it may be open only until the turn's first act (a hold worked at its start).
        best = max((s.total for s in scores), default=0)
        for i, score in enumerate(scores):
            info = self.actions.get(candidates[score.candidate_id].source_definition_id, {})
            if score.total > 0 and info.get("control") and info["economy"] == "NONE" and not info["costs"]:
                part = ComponentScore(component="followup", value=best, explanation="it costs nothing and weakens an enemy for what follows")
                scores[i] = score.model_copy(update={"total": score.total + best, "components": (*score.components, part)})
        return weigh_search(scores, self.context.search_move_candidate_id)


def preferred_effects(ctx, chooser, subject, options, count=1):
    """Rank the offered outcomes, leaving ties in menu order. No trial execution or roll."""
    from .control_modes import ai_controlled
    if len(options) <= count or not ai_controlled(ctx.engine, chooser):
        return
    return sorted(options, key=lambda key: effect_worth(ctx, chooser, subject, options[key]), reverse=True)[:count]


def effect_worth(ctx, chooser, subject, option):
    """Use the same life, control and pool prices as a move, from the chooser's side."""
    from .effect_choose_from import _price
    from .factory_compiler import _expected_damage
    from .rider_value import estimate_rider_utility
    from .target_knowledge import located
    from .typed_amounts import average_amount
    from .typed_executor import bears_mark, pool_of

    engine, actor = ctx.engine, ctx.actor
    effects = [row for effect in option.get("effects", ()) for row in  # whether it bears the mark is known here
               (effect["effects"] if effect["type"] == "if_marked" and bears_mark(subject, actor.entity_id, effect["mark"]) else (effect,))]
    costs = [(pool_of(chooser, pool), _price(chooser, n)) for pool, n in option.get("costs", ())]
    value = -Worth._cost(chooser, costs, chooser.resource_maximums)
    side = 1 if relation(engine, chooser, actor) == ALLY else -1
    hostile = relation(engine, chooser, subject) == ENEMY
    target_kind = "HOSTILE_ENTITY" if hostile == (side > 0) else "ALLY_OR_SELF"
    numbers = ctx.numbers if actor is chooser else {}
    typed = {"source": ctx.source, "numbers": numbers, "effects": effects}
    chance = 0.5 if any(e["type"] == "save" for e in effects) else CALLED_HIT if any(e["type"] == "attack" for e in effects) else 1
    if not _bears(engine, actor, subject, _leaves(actor, effects), ctx.numbers):  # what stands on it already adds nothing
        value += side * chance * CONTROL * estimate_rider_utility(typed, target_kind=target_kind, economy="none")
    damage = _expected_damage(effects, numbers, source=ctx.source)
    if damage and (subject is chooser or located(engine, chooser, subject)):
        loss = Worth._share(damage, subject.current_hp + subject.temporary_hp, subject.maximum_hp)
        value += chance * (loss if hostile else -loss)
    for effect in effects:
        kind = effect["type"]
        if effect.get("deferred"):
            continue
        if kind == "damage" and effect.get("applies_to") == "self" and actor is chooser:
            value -= Worth._share(average_amount(effect, numbers), actor.current_hp + actor.temporary_hp, actor.maximum_hp)
        elif kind == "swap_places" and hostile and engine._distance_actor_to_actor(actor, subject) <= 5:
            value += side * CONTROL * 3
        elif kind == "shield_face" and effect.get("edge"):  # the side most of its enemies stand on
            from .effect_cover import EDGES, FACE
            foes = [foe.position for foe in engine.state.actors.values() if foe.active and relation(engine, chooser, foe) == ENEMY]
            def ahead(edge):
                dx, dy = EDGES[edge]
                return sum((at.x - actor.position.x) * dx + (at.y - actor.position.y) * dy > 0 for at in foes)
            raised = [ahead(held.data["edge"]) for held in actor.conditions.values() if held.condition_id == FACE]
            value += side * CONTROL * (ahead(effect["edge"]) - sum(raised))  # more than the one that stands already covers
        elif kind == "end_effect" and effect.get("applies_to") == "self" and "grappled" in effect.get("conditions", ()):
            value += side * CONTROL * 4
        elif kind in ("healing", "temp_hp"):
            who = actor if effect.get("applies_to") in (None, "self") else subject
            if who is not chooser and not located(engine, chooser, who):
                continue
            stored = str(effect.get("formula")).startswith("held_in_")
            amount = ctx.formula(effect["formula"]) if stored else average_amount(effect, numbers)
            healing = min(amount, who.maximum_hp - who.current_hp) if kind == "healing" else 0
            if stored and healing * 2 < amount:
                continue  # most of what was saved up would be wasted: it can wait
            shield = max(0, amount - who.temporary_hp) if kind == "temp_hp" else 0
            value += Worth._help(who, healing, shield) * (1 if relation(engine, chooser, who) == ALLY else -1)
        elif kind in ("fail_act", "negate_attack", "counter_technique") or (
                kind == "pending_technique_result" and effect.get("cancel")):
            value += _prevented(ctx, chooser, subject, effect)
        elif kind == "extra_targets" and effect["who"] == "ally" and actor is chooser:  # for whichever friend it helps most
            from .extra_targets import _pick
            value += max((effect_worth(ctx, chooser, friend, {"effects": effect["effects"]})
                          for friend in _pick(ctx, {**effect, "count": "any"}, preview=list(engine.state.actors.values()))), default=0)
    return value


def _prevented(ctx, chooser, subject, effect):
    """Price the declared threat to visible friends, before rolling it."""
    from .target_knowledge import located
    engine, kind = ctx.engine, effect["type"]
    pending = getattr(engine, "_typed_pending_technique", None)
    attack = engine._typed_pending_attack
    if relation(engine, chooser, subject) != ENEMY or effect.get("on_win"):
        return 0
    if attack and (kind == "negate_attack" or kind == "fail_act" and not pending):
        die = ctx.typed.get("triggering_attack_spec", attack).get("damage")
        damage = die.count * (die.sides + 1) // 2 + die.modifier if die else 0
        targets, control = [engine.state.actors[attack["target"]]], 0
    elif pending and pending["actor"] == subject.entity_id and kind != "negate_attack":
        incoming = pending["context"]
        facts = incoming.action.parameters
        targets = [ctx.actor] if effect.get("spares") else incoming.targets
        damage, control = facts.get("expected_damage") or 0, facts.get("rider_utility") or 0
    else:
        return 0
    return sum(Worth._share(damage, friend.current_hp + friend.temporary_hp, friend.maximum_hp) + CONTROL * control
               for friend in targets if friend is chooser or (relation(engine, chooser, friend) == ALLY and located(engine, chooser, friend)))
