"""Build a fresh tactical plan at every decision. Only the first step can be committed."""
from __future__ import annotations

from ..ai_worth import CONTROL, Worth, saving, soul_score, weigh_search
from ..gate2_grid import SquareGrid
from ..gate2_runtime_models import LegalCandidate
from ..gate4_models import ComponentScore
from ..relations import ALLY, ENEMY, relation
from .bearing import Bearing
from .discipline import motives
from .exchange import continuation, technique
from .ground import Ground
from .observation import Exchange
from .pressure import Pressure
from .weapons import Weapons

# These decisions belong to native safety, setup and exploration rules.
FIXED = frozenset({"flight_support", "flight_expiry", "search_unknown_opponent", "free_preparation",
                   "placement_admission", "posture", "no_pacing_in_contact", "bystander"})
WORDS = {
    "spent": "the extra effect is spent or has no visible use",
    "pierce": "it can bypass a resistance already seen in this exchange",
    "harm": "it can reliably hurt a visible foe",
    "body": "the enemy left an exposed body that can be struck",
    "return": "returning to the body restores the ability to attack",
    "arm": "the free hand can draw a weapon that reaches the enemy",
    "interruption": "this foe answered the same area technique and took no damage",
    "spacing": "it changes the risk of two allies getting hit together",
    "disarm": "throwing it would cost this fighter a stronger close attack",
    "pair": "the lead attack opens a second weapon strike",
    "habit": "this fighter favours that technique",
    "character_policy": "the technique follows this fighter’s Dao",
    "purpose": "the opportunity fits this fighter’s Dao",
    "cost": "it would leave less energy for later",
    "reserve": "it would leave less energy for blocking the reply",
    "focus": "it keeps pressure on the foe a companion just hurt",
    "intercept": "it checks an enemy threatening the group",
    "initiative": "it can draw the enemy forward before committing to an attack",
    "setup": "it prepares an advantage before spending a strike",
    "pursuit": "it keeps after the same opponent",
    "control": "it disrupts what the enemy can do",
    "help": "a wounded fighter can stay in the fight",
    "reply": "it limits the enemy's next attack",
    "standing": "its ground hurts whoever stays there",
    "rescue": "an ally is likely to fall without treatment",
    "guard": "it protects this fighter from the next blow",
    "command": "it brings summoned allies into the attack",
    "follow_up": "it leaves a better second action this turn",
    "pivot": "it can change its next target depending on whether the blow lands",
    "flank": "a companion can help it flank the target",
    "ground": "the range and cover suit this fighter",
    "advance": "it closes the distance to a visible foe",
    "reach": "it can bring a stronger attack within reach",
    "next_turn": "it puts an attack in reach for next turn",
    "escape": "it gets clear of ground that hurt it",
    "withdraw": "it can leave the enemy’s reach and strike again next turn",
    "sightline": "moving into close combat would put the next shot at risk",
    "shade": "the light will suit its Dao",
    "dash": "it needs more ground to reach the enemy",
    "search": "it finds a missing enemy or strikes while its position is known",
    "guess": "it can try the last place the enemy was seen",
    "scout": "it checks the approach to an earlier sighting",
    "patrol": "it returns to the crossing after an unsuccessful search",
    "watch": "it can guard this crossing for one turn after losing sight",
    "crossfire": "it risks catching a companion in the attack",
    "protected": "a protector has already turned this attack aside",
    "reflection": "the enemy has turned such a technique back on its caster",
    "block": "the enemy has absorbed a blow like this",
    "attrition": "stopping another hit would cost the defender stamina",
    "counter": "the enemy has struck during an attack before",
    "draw_reply": "a smaller strike may draw the defence away from the next one",
    "wait": "further action would not improve its position",
    "spread": "it can threaten several foes together",
    "footwork": "it circles on its preferred side",
}


def receipt(score, parts):
    rows = tuple(ComponentScore(component=key, value=round(amount),
                                explanation=WORDS.get(key, key.replace("_", " ")))
                 for key, amount in parts.items() if round(amount))
    return score.model_copy(update={"components": rows, "total": sum(p.value for p in rows)})


class Turn:
    enabled = True
    supplies_values = True

    def __init__(self, ctx, level):
        self.ctx, self.level = ctx, level
        self.me = next(a for a in ctx.actors if a.entity_id == ctx.active_actor_id)
        self.hp = max(1, self.me.current_hp + self.me.temporary_hp)
        self.dao = Bearing.read(ctx)
        self.motives = motives(ctx.policy.dao_verbs)
        self.aspects = ctx.policy.dao_aspects
        self.actions = ctx.tactics["actions"]
        self.available = {(c.source_definition_id, c.target_ids) for c in ctx.legal_candidates}
        self.bodies = ctx.tactics.get("exposed_bodies", {})
        self.active = set(ctx.tactics.get("active_sources", ()))
        seen = {a.entity_id for a in ctx.own_knowledge.creatures if a.mode == "DIRECT"} if ctx.own_knowledge else None
        visible = [a for a in ctx.actors if a.entity_id == self.me.entity_id or seen is None or a.entity_id in seen]
        self.guesses = {i for i in ctx.tactics.get("guesses", ()) if any(a.entity_id == i for a in ctx.actors)}
        self.life = {i: (hp, full, ac) for i, hp, full, ac in ctx.tactics.get("foes", ()) if hp > 0}
        self.foes = {a.entity_id: a for a in visible if a.active and a.entity_id in self.life
                     and relation(ctx, self.me, a) == ENEMY}
        self.allies = {a.entity_id: a for a in visible if relation(ctx, self.me, a) == ALLY}
        self.saving = saving(ctx.tactics, self.me, self.life, self.allies)
        self.friends = [a for a in self.allies.values() if a.active and a.entity_id != ctx.active_actor_id]
        self.log = Exchange.read(ctx, self.allies, self.foes)
        self.danger = Pressure(self) if level >= 4 else None
        self.counter = {t: self.dao.guard * min(200, 40 + 115 * self.log.force[t] / self.hp)
                        + (190 * self.danger.threat[t] if self.danger else 0.) for t in self.foes}

    @staticmethod
    def distance(a, b):
        return 5 * SquareGrid.distance_cells(a, b)

    def score(self, candidate, legacy):
        # A line depends on the other legal choices. Defer this pass until
        # the controller has admitted and expanded every option.
        return legacy

    def lookout(self, candidates):
        """When a target just disappeared it may already be closing with us.

        Check part of the route to the remembered position before running
        past it. Keep the action for contact. Resume the ordinary search
        after a single turn. Only the fighter's own sightings are used.
        """
        frame = self.ctx.own_knowledge
        path = candidates.get(self.ctx.search_move_candidate_id)
        if (self.foes or self.bodies or not frame or self.me.position.z or frame.harms
                or path and (path.kind != "MOVE" or path.metadata.get("flight"))):
            return None
        if (self.level == 5 and path and self.guesses and self.log.moved and not self.me.action_available
                and any(self.actions.get(s, {}).get("attack") for s in self.log.used)):
            # We just broke contact after attacking. Search on the next
            # turn with an action available instead of undoing the retreat.
            return "watch"
        centre = self.ctx.tactics.get("map_centre")
        if (centre and self.log.waiting >= 2 and self.ctx.round_number >= 4
                and self.ctx.round_number % 5 in (4, 0)):
            # A broad sweep can leave both searchers at opposite edges.
            # Cross the interior periodically, then resume unexplored ground.
            # The centre is public. Routes and lighting come from this
            # fighter's own movement menu and observation frame.
            point = tuple(centre)
            old = self.distance(self.me.position, point)
            if old <= 10:
                return "watch"
            if not path:
                return None
            ways = []
            for c in candidates.values():
                p = c.destination
                if (c.kind != "MOVE" or not p or p.z or c.source_definition_id != "system:combat.movement"
                        or any(c.metadata.get(k) for k in ("flight", "hazard_exposure", "zone_hazard_exposure",
                                                           "reaction_exposure"))):
                    continue
                gained = old - self.distance(p, point)
                if gained <= 0:
                    continue
                square = frame.square_at.get((p.x, p.y, p.z))
                cover = bool(square and square.cover)
                lanes = abs(p.x - centre[0]) + abs(p.y - centre[1])
                ways.append((gained - .9 * lanes + 2 * cover, -c.movement_cost_ft, c.candidate_id))
            if ways:
                return max(ways)[-1]
        enemies = {a.entity_id for a in self.ctx.actors if relation(self.ctx, self.me, a) == ENEMY}
        report = max((c for c in frame.creatures if c.mode == "LAST_OBSERVED" and c.entity_id in enemies),
                     key=lambda c: c.observed_sequence, default=None)
        if not report or not 15 <= self.distance(self.me.position, report.position) <= 75:
            return None
        turns = sum(1 for e in self.ctx.recent_events if e.get("event_type") == "TURN_STARTED"
                    and e.get("actor_id") == self.me.entity_id and e.get("sequence", 0) > report.observed_sequence)
        if turns != 1:
            return None
        if self.log.moved:
            return "watch"
        if not path:
            return None
        # Use an actual legal endpoint whose path follows the start of the
        # regular search. Partial flight, hazards and reactions still veto it.
        stops = {p: c for c in candidates.values() if c.kind == "MOVE" and (p := c.destination)
                 and c.movement_cost_ft <= 10 and not any(c.metadata.get(k) for k in
                     ("flight", "hazard_exposure", "zone_hazard_exposure", "reaction_exposure"))}
        for p in reversed(path.canonical_path):
            if p in stops and p != self.me.position:
                return stops[p].candidate_id
        return None

    def answers(self, offers, slot, width):
        """Keep alternatives that survive a change of target, budget or defence.

        Ten enhancements of one attack on one victim should not crowd out
        the only free technique or an attack on a second opponent.
        """
        ordered = sorted((o for o in offers if o.slot == slot and o.open_value > 1),
                         key=lambda o: (-o.open_value, o.source, o.target or ""))
        chosen, reserve, seen = [], [], set()
        for o in ordered:
            info = self.actions.get(o.source, {})
            pattern = (tuple(b.target for b in o.blows), o.target, bool(o.parts.get("reflection")),
                       tuple(pool for pool, amount in o.costs if amount > 0),
                       tuple(info.get("rider_limit", ())), bool(o.parts.get("help")))
            if pattern in seen:
                reserve.append(o)
                continue
            seen.add(pattern)
            chosen.append(o)
            if len(chosen) == width:
                return chosen
        return chosen + reserve[:width - len(chosen)]

    def with_self_followups(self, scores, candidates):
        offers, steps, fixed = {}, {}, set()
        lookout = self.lookout(candidates)
        for s in scores:
            k = s.candidate_id
            c = candidates[k]
            if lookout and c.kind == "MOVE" and (
                    k == lookout or any(p.component == "search_unknown_opponent" for p in s.components)):
                reason = "patrol" if c.movement_cost_ft > 10 else "scout"
                steps[k] = {reason: 8100} if k == lookout else {"step": -1}
                continue
            if (self.bodies and not self.foes and c.kind == "MOVE"
                    and any(p.component == "search_unknown_opponent" for p in s.components)):
                continue  # a visible enemy body gives this search a specific destination
            if any(part.component in FIXED for part in s.components):
                fixed.add(k)
            elif k == self.ctx.search_move_candidate_id:
                steps[k] = {"advance": 9500}
            elif c.kind == "END_TURN":
                steps[k] = {"wait": 1}
            elif c.kind == "HOLD_POSITION":
                steps[k] = {"wait": -1}
            elif c.kind != "MOVE" and k not in offers:
                preview = c.metadata.get("placement_evaluation")
                offers[k] = technique(self, LegalCandidate.model_validate(preview) if preview else c)

        weapons = Weapons(self)
        for offer in offers.values():
            if offer.blows:
                price = weapons.sacrifice(self.actions.get(offer.source, {}), offer.blows[0])
                if price:
                    offer.parts["disarm"] = -price
        strikes = [o for o in offers.values() if o.blows and o.parts.get("harm", 0) > 4 and o.total > 2]
        shot = max((o.total for o in strikes), default=0.)
        main = max((o.total for o in strikes if o.slot == "ACTION"), default=0.)
        ground = Ground(self, shot, strikes, weapons)
        for k, c in candidates.items():
            if k in fixed or k in steps:
                continue
            if c.kind == "MOVE":
                steps[k] = ground.assess(c)
                continue
            offer = offers[k]
            parts = offer.parts
            if c.destination and c.metadata.get("teleport"):
                # A teleport can open the way for an attack. Its own action
                # slot is already spent and cannot be used for that strike.
                if c.kind == "BONUS_ACTION" and self.me.action_available:
                    path = ground.assess(c)
                    # A strike already in reach is counted by the paired
                    # action below. Only price newly available damage here.
                    if "reach" in path and self.level >= 3:
                        path["reach"] = max(0., path["reach"] - main)
                    parts.update(path)
            info = self.actions.get(offer.source, {})
            if info.get("avoids_loss"):
                parts["spend"] = 100 * info["avoids_loss"] / self.hp
            if kind := info.get("prepares_kind"):
                best = max((s.total for s in strikes if self.actions[s.source].get("source_kind") == kind
                            and (offer.slot == "FREE" or s.slot != offer.slot)), default=0)
                parts["setup"] = best * info["benefit"]
                parts["follow_up"] = best
            if offer.slot == "FREE" and not offer.costs and parts.get("control", 0) > 0:
                # It weakens an enemy for nothing, and may be open only until the turn's first act (a hold worked at its start).
                parts["follow_up"] = shot
            if info.get("draw"):
                parts["arm"] = weapons.draw(info["draw"], main)
            if lookout and info.get("defense"):
                parts["watch"] = 12 * self.dao.guard
            if info.get("searches") and not self.foes:
                parts["search"] = 60
            if "dash" in parts and not lookout:
                stride = info.get("stride") or self.me.speed_ft
                left = self.me.movement_remaining_ft
                if not self.foes and not left:
                    parts["dash"] = 17 if self.guesses else 38 + min(20, stride / 2)
                    if c.kind == "BONUS_ACTION" and self.me.action_available:
                        parts["dash"] += 12
                elif self.foes and not left and ground.near > 5 and not ground.window:
                    if c.kind == "BONUS_ACTION" and self.me.action_available and not main:
                        parts["dash"] = min(125, 48 + stride * 2)
                    elif not main and ground.near > 90:
                        parts["dash"] = 27
            if (info.get("disengages") and ground.near == 5 and self.me.movement_remaining_ft
                    and self.me.action_available and not self.log.moved
                    and any(o.blows and self.actions.get(o.source, {}).get("ranged") for o in strikes)):
                # Spend a bonus disengage only to enable an actual ranged strike.
                parts["escape"] = 28 * self.dao.guard
            if (self.level == 5 and not self.me.action_available and self.log.moved
                    and (self.guesses or self.foes) and not self.log.waiting
                    and any(self.actions.get(s, {}).get("attack") for s in self.log.used)):
                parts.pop("dash", None)
            if main and ((offer.prepares and c.kind == "ACTION") or parts.get("guard")):
                for field in ("guard", "setup", "habit", "character_policy"):
                    parts.pop(field, None)
            if worth := info.get("worth"):
                own = Worth(self.ctx)  # the best Action counts even when it is spent; a fighter who may not strike has a usual one
                parts["setup"] = own.stated(offer.source, worth) * (own.strongest["ACTION"] or CONTROL)
            if self.level < 3 and offer.prepares and c.kind == "BONUS_ACTION" and main:
                parts["follow_up"] = main if self.actions.get(offer.source, {}).get("this_turn") else 0
            steps[k] = parts

        if self.level >= 3:
            # Search distinct follow-ups. Keep resource accounting separate
            # from the scores and never spend a hypothetical cost in the game.
            width = {3: 3, 4: 6, 5: 10}[self.level]
            options = {slot: self.answers(offers.values(), slot, width) for slot in ("ACTION", "BONUS_ACTION")}
            additions = {}
            for k, offer in offers.items():
                if offer.slot not in options or (offer.open_value <= 1 and not (offer.prepares and
                        self.actions.get(offer.source, {}).get("this_turn"))):
                    continue
                others = options["ACTION" if offer.slot == "BONUS_ACTION" else "BONUS_ACTION"]
                paired = weapons.answers_after(offer)
                gain, pivot = continuation(self, offer, others + paired)
                if gain or pivot:
                    reason = "draw_reply" if offer.parts.get("reflection") else "follow_up"
                    if paired and gain > continuation(self, offer, others)[0]:
                        reason = "pair"
                    additions[k] = {reason: .94 * gain, "pivot": .94 * pivot}
            for k, gain in additions.items():
                steps[k].update(gain)
        out = []
        for s in scores:
            if s.candidate_id in fixed:
                out.append(s)
                continue
            parts = dict(steps[s.candidate_id])
            for part in s.components:
                if part.component in ("repeated_setting", "observed_area_stay") and part.value:
                    parts[part.component] = part.value
            rated = receipt(s, parts)
            out.append(soul_score(self.ctx, self.me, candidates[s.candidate_id], rated) or rated)
        return weigh_search(out, self.ctx.search_move_candidate_id)
