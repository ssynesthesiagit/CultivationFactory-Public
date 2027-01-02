"""Opt-in combat rules. The saved bundles, conditions and journal own all scene state."""
from functools import cache
from itertools import combinations
from . import attack_reach, damage_context, dynamic_size, life_state, needle, physiology, reaction_words, senses, speech, typed_executor, zones
from .divinity import CLOSED, PARTS, POOLS, RECORD, RUINS, around, gate_actions, has_gates, new, rib_action, settle
from .gate2_runtime_models import CandidateKind, DiceSpec, Position, ZoneState
from .history_feed import note
from .relations import ENEMY, relation
from .source_authority import damage_multiplier, effective_level

SOURCE = "system:labyrinth"
BEAT = SOURCE + ".beat"
BRACE = SOURCE + ".brace"


@cache
def fight_class(base):
    """Both the table and the underlying mechanics use the same optional rules."""
    if issubclass(base, Labyrinth):
        return base
    return type("Labyrinth" + base.__name__, (Labyrinth, base), {})


def held(actor, key):
    return next((c for c in actor.conditions.values() if c.data.get("rule", {}).get(key)), None)


def beat_name(engine):
    name = PARTS[engine.part or next(iter(PARTS))]["beat"]["name"]
    return f"The Beat of {name.replace('The ', 'the ')}"


def closed(actor):
    return any(c.condition_id == CLOSED for c in actor.conditions.values())


class Dice:
    def __init__(self, engine, actor):
        self.engine, self.actor = engine, actor

    def roll(self, count, sides, reason):
        roll = self.engine.roller.roll(DiceSpec(count=count, sides=sides), actor_id=self.actor.entity_id, reason=reason)
        self.engine._record_roll(roll)
        return roll.total

    def randint(self, low, high):
        return self.roll(1, high, "Stain" if high == 20 else "Break")

    def choice(self, rows):
        return rows[self.roll(1, len(rows), "Draw by lot") - 1] if len(rows) > 1 else rows[0]


class Labyrinth:
    labyrinth = True

    def bind_labyrinth(self, field):
        self.part = field.get("labyrinth")
        if not any("labyrinth" in row for row in self.fight_rules):
            self.fight_rules.append({"text": f"God-Corpse Labyrinth · {self.part}" if self.part else "Divinity"})
        self.records, self.gift_levels, self.gifts, self.ruins = {}, {}, {}, {}
        ribs = any(a.parameters.get("gift", {}).get("escape") for a in self.action_catalog.values())
        for bundle in self.typed_bundle_documents:
            aid = bundle["actor_id"]
            template = self.actor_templates[aid]
            record = bundle.get("divinity", new())
            self.records[aid] = record
            self.ruins[aid] = [RUINS[name] for name in record["ruins"]]
            self.gifts[aid] = [a for a in self.action_catalog.values() if a.owner_id == aid and "gift" in a.parameters]
            self.gift_levels.update((a.source_definition_id, a.parameters["gift"]["cl"]) for a in self.gifts[aid])
            # A Gift and its gates come with the character. Here stands what the place and the other fighters add.
            more = gate_actions(aid) if self.part and not record["gifts"] and has_gates(record, template.resources) else []
            if ribs:
                more.append(rib_action(aid))
            self.action_catalog.update((a.source_definition_id, a) for a in more)
            self.actor_templates[aid] = template.model_copy(update={
                "action_ids": (*template.action_ids, *(a.source_definition_id for a in more))})

    def ruin(self, actor, key):
        return next((row[key] for row in self.ruins.get(actor.entity_id, ()) if key in row), None)

    def enter(self):
        state = self.state
        state.initiative_order.sort(key=lambda aid: bool(self.ruin(state.actors[aid], "last")))
        state.current_actor_id = state.initiative_order[0]
        for aid, actor in state.actors.items():
            record = self.records.get(aid, {})
            for name in record.get("ruins", ()):
                rule = RUINS[name]
                data = dict(label=f"{name} (Ruin)", record=rule["record"], rule=rule)
                if rule.get("vulnerability"):
                    self._add_modifier(actor, SOURCE, "damage_vulnerability", "SET", record["vulnerability"],
                                       "damage_types", expires_on=None)
                self._apply_condition(actor, "condition:typed.ruin", SOURCE, aid, expires_on=None, data=data, unavoidable=True)
                if rule.get("no_reactions"):
                    actor.reaction_available = False
            if record.get("closed"):
                self.shut(actor)
            if record.get("wax"):
                self._apply_condition(actor, "condition:typed.god_wax", SOURCE, aid, expires_on=None, data={"label":"God-wax", "record":RECORD + "god_wax"})
        if self.part:
            first = Dice(self, state.actors[state.current_actor_id]).roll(1, 3, "First Beat")
            state.rules["first_beat"] = str(first)
            if first <= 2:
                self.warn(first)

    def warn(self, number):
        note(self, BEAT, None, f"Loose stones lift. {beat_name(self)} comes at the end of round {number}.", warning=number)

    def _effective_speed(self, actor):
        speed = super()._effective_speed(actor)
        return min(speed, self.ruin(actor, "speed_cap") or speed)

    def _raw_cover_bonus_actor_to_actor(self, actor, target):
        return 0 if self.ruin(target, "no_cover") else super()._raw_cover_bonus_actor_to_actor(actor, target)

    def _prepare_d20(self, request):
        result = super()._prepare_d20(request)
        actor = self.state.actors[request["actor_id"]]
        if (start := self.ruin(actor, "tired_from")) and self.state.round_number >= start:
            request["mode"] = "NORMAL" if request["mode"] == "ADVANTAGE" else "DISADVANTAGE"
        return result

    def _rewrite_d20(self, roll):
        roll = super()._rewrite_d20(roll)
        if roll.natural_result in (2, 3) and self.ruin(self.state.actors[roll.actor_id], "fumble"):
            return roll.model_copy(update={"total":roll.total - roll.natural_result + 1, "natural_result":1})
        return roll

    def _apply_condition(self, target, condition_id, *args, **kwargs):
        if condition_id in ("condition:typed.hidden", "condition:typed.invisible") and held(target, "revealed"):
            return
        return super()._apply_condition(target, condition_id, *args, **kwargs)

    def divine_sight(self, viewer, seen):
        if not viewer.conditions and not any(held(a, "obscure") for a in self.state.actors.values()):
            return
        distance = self._distance_actor_to_cell(viewer, seen.position)
        if (limit := self.ruin(viewer, "sight_limit")) and distance > limit:
            return False
        if (c := held(viewer, "see_all")) and distance <= c.data["rule"]["see_all"]:
            return True
        for actor in self.state.actors.values():
            if c := held(actor, "obscure"):
                if self._distance_actor_to_cell(actor, seen.position) <= c.data["rule"]["obscure"] < self._distance_actor_to_actor(actor, viewer):
                    return False

    def _attack_checkpoint(self, actor, target, source_id, intent, attack_index=1, context=None):
        replies = super()._attack_checkpoint(actor, target, source_id, intent, attack_index, context)
        action = self.action_catalog.get(source_id)
        if (context and context.get("ranged") and action and action.parameters.get("typed", {}).get("weapon")
                and (c := held(target, "ranged_weapon_miss"))):
            replies.append(dict(force_miss=True, source_id=c.source_definition_id, label=c.data["label"]))
        return replies

    def _attack_mode(self, actor, target, **kw):
        if (c := held(actor, "see_all")) and self._distance_actor_to_actor(actor, target) <= c.data["rule"]["see_all"]:
            kw["chosen_modes"] = (*kw.get("chosen_modes", ()), "ADVANTAGE")
        return super()._attack_mode(actor, target, **kw)

    def _can_pay(self, actor, costs, **kwargs):
        if closed(actor) and any(n and pool in POOLS for pool, n in costs):
            return False
        return super()._can_pay(actor, costs, **kwargs)

    def _gain_resource(self, actor, resource_id, *args, **kwargs):
        if resource_id in POOLS and closed(actor):
            return
        return super()._gain_resource(actor, resource_id, *args, **kwargs)

    def shut(self, actor):
        self._apply_condition(actor, CLOSED, SOURCE, actor.entity_id, expires_on=None, unavoidable=True,
                              data={"label":"Closed gates", "record":RECORD + "close_the_gates", "rule":{"no_cp_spend":True,"no_cp_regain":True}})
        # Closing interrupts upkeep. An earlier payment is already settled.
        from .concentration import upkeep
        upkeep(self, actor)

    def end_effects(self, actor):
        from .gate4_engine import end_ability
        sources = {c.source_definition_id for t in self.state.actors.values() for c in t.conditions.values()
                   if c.source_actor_id == actor.entity_id and c.source_definition_id in self.action_catalog}
        sources.update(z.source_definition_id for z in zones.typed_zones(self) if z.owner_id == actor.entity_id)
        if actor.concentration:
            sources.add(actor.concentration.source_definition_id)
        for source in sorted(sources):
            end_ability(self, actor, source, "Effect ended")

    def protected_damage(self, target, amount, source):
        if (c := held(target, "damage_threshold")) and amount < c.data["rule"]["damage_threshold"]:
            return 0
        if (c := held(target, "weapon_reduction")) and self.damage_context():
            attack = self.action_catalog.get(source)
            if attack and (attack.parameters.get("typed", {}).get("weapon") or attack.resolution_kind == "ATTACK"):
                return max(0, amount - c.data["rule"]["weapon_reduction"])
        return amount

    def lethal_damage(self, target, amount):
        if held(target, "hp_floor"):
            return target.current_hp - 1
        return amount

    def _defeat(self, target, source_id, **kwargs):
        if c := held(target, "restore_on_zero"):
            self._remove_condition_instance(target, c.instance_id, source_id)
            life_state.restore_hp(self, target, target.maximum_hp, c.source_definition_id)
            return
        if source_id == BEAT and self.part and PARTS[self.part]["beat"].get("claim"):
            self._apply_condition(target, life_state.DEAD, source_id, target.entity_id, expires_on=None,
                                  data={"label":"Dead", "claimed":True}, unavoidable=True)
            kwargs["final"] = True
        elif self.ruin(target, "dead_at_zero") and not kwargs.get("final"):
            life_state.die(self, target, "zero", source_id)
            return
        super()._defeat(target, source_id, **kwargs)

    def _remove_condition_instance(self, target, instance_id, source_id, **kwargs):
        c = target.conditions.get(instance_id)
        done = super()._remove_condition_instance(target, instance_id, source_id, **kwargs)
        if done and kwargs.get("expiring") and (kind := c.data.get("after_damage")):
            owner = self.state.actors[c.source_actor_id]
            amount = Dice(self, owner).roll(c.data["dice"], 10, c.data["label"]) // 2
            self.hurt(owner, target, amount, kind, c.source_definition_id)
        return done

    def _system_start_turn(self, **kwargs):
        super()._system_start_turn(**kwargs)
        actor = self.state.actors[self.state.current_actor_id]
        if self.ruin(actor, "last"):
            actor.reaction_available = False
        if actor.action_available and held(actor, "attack_nearest"):
            others = [t for t in self.state.actors.values() if t.active and t is not actor]
            if others:
                target = min(others, key=lambda t: self._distance_actor_to_actor(actor, t))
                self.strike(actor, target, forced=True)

    def _action_candidates_impl(self, actor, action, *, intent=None):
        if any(c.data.get("forgotten") == action.source_definition_id for c in actor.conditions.values()):
            return []
        if action.resolution_kind == "DIVINITY":
            return self.options(actor, action)
        if self.ruin(actor, "empty_hands") and (action.parameters.get("item_action") in ("pickup", "draw", "equip")
                or (action.parameters.get("typed", {}).get("weapon") or {}).get("item_id")):
            return []
        if self.ruin(actor, "revealed") and action.parameters.get("stealth") == "hide":
            return []
        out = super()._action_candidates_impl(actor, action, intent=intent)
        return [c for c in out if all(self.can_target(actor, self.state.actors[aid])
                for aid in c.target_ids if aid in self.state.actors)]

    def can_target(self, actor, target):
        if (c := held(target, "target_limit")) and self._distance_actor_to_actor(actor, target) > c.data["rule"]["target_limit"]:
            return False
        return not any(c.source_actor_id == target.entity_id and c.data.get("rule", {}).get("cannot_target_source")
                       for c in actor.conditions.values())

    def _resolve_action_effect(self, actor, action, candidate, intent):
        if self.intercept(actor, action, candidate, intent):
            return False
        if action.resolution_kind != "DIVINITY":
            return super()._resolve_action_effect(actor, action, candidate, intent)
        params = action.parameters
        if "close" in params:
            if params["close"]:
                self.shut(actor)
            else:
                self._remove_condition(actor, CLOSED, SOURCE)
        elif "escape" in params:
            c = next(c for c in actor.conditions.values() if c.data.get("escape_dc"))
            check = self.roll_check(modifier=(actor.strength_score - 10) // 2, actor_id=actor.entity_id, reason=action.display_name, ability="STR")
            self._record_roll(check)
            if check.total >= c.data["escape_dc"]:
                self._remove_condition_instance(actor, c.instance_id, SOURCE)
        else:
            self.use(actor, action, candidate.target_ids)

    def nearby(self, center, row):
        return [t for t in self.state.actors.values() if t.active and
                self._distance_actor_to_actor(center, t) <= row.get("range", 60)]

    def options(self, actor, action):
        params, source = action.parameters, action.source_definition_id
        kind = CandidateKind(action.economy.value)
        if "close" in params:
            if closed(actor) == params["close"]:
                return []
            return [self._candidate(kind, actor, source, action.display_name)]
        if "escape" in params:
            return [self._candidate(kind, actor, source, action.display_name)] if any(
                c.data.get("escape_dc") for c in actor.conditions.values()) else []
        row = params["gift"]
        if row.get("once") == "scene" and any(e.source_definition_id == source and "gift" in e.payload for e in self.events):
            return []
        nearby = self.nearby(actor, row)
        if row.get("revive"):
            nearby = [t for t in self.state.actors.values() if life_state.soul_of(t) and
                      self._distance_actor_to_actor(actor, t) <= row["range"] and not self.records.get(t.entity_id, {}).get("revived")
                      and not any(e.actor_id == t.entity_id and e.payload.get("revived") for e in self.events)]
        if around(row):
            targets = [(actor,)]
        elif row.get("swap"):
            targets = combinations(nearby, 2)
        else:
            targets = [(t,) for t in nearby if (t is not actor or row.get("benefit")) and
                       (not row.get("sight") or senses.perceives(self, actor, t, sight_only=True)) and self.can_target(actor, t)]
        result = []
        for group in targets:
            ids = tuple(t.entity_id for t in group)
            avg = params.get("expected_damage", 0)
            result.append(self._candidate(kind, actor, source, action.display_name, target_ids=ids,
                                          metadata={"expected_damage":int(avg)}))
        return result

    def uses(self, actor):
        return sum(e.actor_id == actor.entity_id and "gift" in e.payload for e in self.events)

    def hold(self, actor, row):
        record = self.records[actor.entity_id]
        bonus = actor.proficiency_bonus + (10 if record["native"] else 5 if record["hollow"] else 0)
        return bonus, row["hold"] + 3 * self.uses(actor)

    def use(self, actor, action, ids, free=False):
        row, source = action.parameters["gift"], action.source_definition_id
        rng = Dice(self, actor)
        bonus, dc = self.hold(actor, row)
        roll = None if free else rng.roll(1, 20, "Hold")
        success = free or roll + bonus >= dc
        targets = [self.state.actors[key] for key in ids]
        center = actor
        if not success and not row.get("reaction"):
            drawn = rng.choice(self.nearby(actor, row))
            if row.get("area"):
                center = drawn
            else:
                targets = [drawn] + [t for t in targets if t is not drawn][:len(targets)-1]
            words = f"the god chose {drawn.display_name}"
        else:
            words = "held" if success else "the Reaction failed"
        check = "on the Beat" if free else f"{roll} + {bonus} against {dc}"
        note(self, source, actor, f"{actor.display_name} used {action.display_name} ({check}) and {words}.",
             gift=action.display_name, hold=roll, held=success, gained=int(not closed(actor)))
        if row.get("reaction"):
            return success and not self.saved(targets[0], row, source)
        with self.victory_deferred():
            if row.get("beat"):
                self.beat(center)
            elif row.get("strike"):
                self._apply_condition(actor, "condition:typed.reach", source, actor.entity_id, expires_on="END_OF_CURRENT_TURN",
                                      data={"label":action.display_name,"rule":{"melee_reach_ft":row["range"]},"blow":row})
                self.strike(actor, targets[0])
            elif row.get("swap"):
                if all(relation(self, actor, t) != ENEMY or not self.saved(t, row, source) for t in targets):
                    self.swap(*targets, source)
            elif row.get("revive"):
                target = targets[0]
                if life_state.soul_of(target) and life_state._revive(self, target, rng.roll(row["dice"], 10, action.display_name) // 2, source, actor_id=actor.entity_id):
                    note(self, source, target, f"{target.display_name} stands again.", revived=True)
            else:
                self.deliver(actor, center, targets, row, source)

    def saved(self, target, row, source, mode=None):
        if "save" not in row:
            return False
        self._roll_save(target, row["save"], row["dc"], source, mode)
        return next(e.payload["success"] for e in reversed(self.events) if e.event_type == "SAVE_ROLLED"
                    and e.source_definition_id == source and e.actor_id == target.entity_id)

    def touch(self, actor, source):
        if closed(actor) or self.records.get(actor.entity_id, {}).get("hollow"):
            return
        if not any(e.actor_id == actor.entity_id and e.payload.get("touched") for e in self.events):
            wax = self.records.get(actor.entity_id, {}).get("wax")
            words = "God-wax takes the Stain" if wax else "Divinity leaves 1 Stain"
            note(self, source, actor, f"{words} on {actor.display_name}.", touched=True, gained=int(not wax))

    def hurt(self, actor, target, amount, kind, source):
        before, temp = target.current_hp, target.temporary_hp
        self._commit_damage(target, amount, kind, source, actor.entity_id, self._active_intent, reaction_depth=0)
        if target.current_hp < before or target.temporary_hp < temp:
            self.touch(target, source)
        return max(0, before - target.current_hp)

    def _commit_damage_packet(self, target, amount, damage_type, source_definition_id, source_actor_id, intent, **kwargs):
        actor = self.state.actors.get(source_actor_id)
        hit = self.damage_context()
        damage = super()._commit_damage_packet(target, amount, damage_type, source_definition_id, source_actor_id, intent, **kwargs)
        if damage:
            for c in list(target.conditions.values()):
                if c.source_actor_id == source_actor_id and c.data.get("rule", {}).get("cannot_target_source"):
                    self._remove_condition_instance(target, c.instance_id, source_definition_id)
        if hit and actor and source_definition_id not in self.gift_levels:
            for c in actor.conditions.values():
                if row := c.data.get("blow"):
                    self._update_condition_data(actor, c, {**c.data, "blow":None}, c.source_definition_id)
                    self.hurt(actor, target, Dice(self, actor).roll(row["dice"], 10, c.data["label"]), row["damage"], c.source_definition_id)
                    break
        return damage

    def strike(self, actor, target, forced=False):
        choices = [self.action_catalog[k] for k in actor.action_ids if self.action_catalog[k].economy == "ACTION"
                   and not self.action_catalog[k].costs and attack_reach.melee(self.action_catalog[k])]
        if forced:
            if not actor.action_available:
                return
            actor.action_available = False
            choices = [a for a in choices if (a.range_ft or 5) >= self._distance_actor_to_actor(actor, target)]
        if not choices:
            return
        weapon = max(choices, key=lambda a:a.parameters.get("expected_damage", 0))
        typed = weapon.parameters["typed"]
        effect = next(e for e in typed["effects"] if e["type"] == "attack")
        ctx = typed_executor.Context(self, actor, weapon, self._active_intent, typed, [target], target)
        typed_executor.block_attack(ctx, {**effect, "count":1, **({} if forced else {"reach_ft":120})})

    def swap(self, left, right, source):
        places = dynamic_size.exchanged(self, left, right, right.position, left.position)
        for who, other, point in zip((left, right), (right, left), places or ()):
            occupied = self._occupied_volumes_except(who.entity_id, ignore_actor_ids=(other.entity_id,))
            if not self.grid.volume_legal(point, footprint=self._footprint(who), occupied_cells=occupied):
                return
        for who, point in zip((left, right), places or ()):
            needle.step_to(self, who, point, source)
            self.touch(who, source)

    def throw(self, actor, target, feet, vector, source):
        if typed_executor.condition_immune(self, target, "forced_movement", self.gift_levels.get(source), actor):
            return False
        start = target.position
        dx, dy = vector
        length = max(abs(dx), abs(dy), 1)
        occupied = self._occupied_volumes_except(target.entity_id)
        collided = False
        for i in range(1, feet * (self.ruin(target, "forced_multiplier") or 1) // 5 + 1):
            x, y = start.x + round(i * dx / length), start.y + round(i * dy / length)
            if not self.grid.in_bounds((x, y)) or not self.grid.volume_legal(
                    point := Position(x=x,y=y,z=start.z), footprint=self._footprint(target), occupied_cells=occupied):
                collided = True
                break
            needle.step_to(self, target, point, source)
            if not target.active or target.position != point:
                break
        if target.position != start:
            self.touch(target, source)
        return collided

    def affected(self, center, aim, row):
        area = row.get("area")
        if area == "self":
            return [center]
        if area == "allies":
            return [t for t in self.state.actors.values() if t.active and t.team_id == center.team_id]
        if area in ("line", "cone"):
            shape = dict(shape=area, size_ft=row["range"], width_ft=row.get("width", 5), spreads=row.get("walls", False))
            return [t for t in self.state.actors.values() if t.active and t is not center and
                    typed_executor.in_area(self, center.position, aim.position, t.position, shape)]
        if area:
            return [t for t in self.nearby(center, row) if t is not center and
                    (area != "enemies" or relation(self, center, t) == ENEMY)]
        return [aim]

    def deliver(self, actor, center, aims, row, source):
        targets = self.affected(center, aims[0], row)
        if row.get("terrain"):
            cells = typed_executor.area_cells(self, center.position, aims[0].position, dict(shape=row["area"], size_ft=row["range"]))
            self.ground(actor, source, cells, difficult="all")
        if row.get("all"):
            for t in [center, *targets]:
                self.mark(actor, t, {"record":row["record"], "rule":row["all"]}, source)
        largest = 0
        blow = Dice(self, actor).roll(row["dice"], 10, "Blow") if "damage" in row else 0
        for t in targets:
            if row.get("requires") == "breath" and not physiology.trait(t, "breath_dependent"):
                continue
            if row.get("requires") == "hearing" and not speech.can_hear_from(self, center, t, source):
                continue
            if row.get("once") == "recipient" and any(e.event_type == "CONDITION_APPLIED" and t.entity_id in e.target_ids
                    and e.source_definition_id in self.gift_levels and self.action_catalog[e.source_definition_id].parameters["gift"].get("once") == "recipient" for e in self.events):
                continue
            passed = self.saved(t, row, source)
            if passed and row.get("negates"):
                continue
            if not passed and row.get("fall"):
                v = (aims[0].position.x - actor.position.x, aims[0].position.y - actor.position.y)
                if not self.throw(actor, t, row["fall"], v, source):
                    continue
            if not passed and ("pull" in row or "push" in row):
                v = (t.position.x - center.position.x, t.position.y - center.position.y)
                self.throw(actor, t, row.get("push") or row["pull"], tuple(-n for n in v) if "pull" in row else v, source)
            if blow:
                lost = self.hurt(actor, t, blow // (2 if passed or row.get("half") else 1), row["damage"], source)
                largest = max(largest, lost)
                if row.get("finish") and not passed and 0 < t.current_hp < blow:
                    from .gate2_engine import lose_hp
                    lose_hp(self, t, self.lethal_damage(t, t.current_hp), source)
                    if not t.current_hp:
                        self._defeat(t, source)
                        self._check_victory()
            if not passed and t.active:
                self.mark(actor, t, row, source)
        if row.get("drain") and largest:
            self._heal(center, largest, source, actor.entity_id)

    def mark(self, actor, target, row, source):
        if row.get("end_effects"):
            self.end_effects(target)
        if not any(key in row for key in ("condition","rule","forget","ac")):
            return
        label = self.action_catalog[source].display_name if source != BEAT else row["name"]
        data = {"label":label, "record":row["record"], "rule":dict(row.get("rule", {}))}
        rule = data["rule"]
        if "ac" in row:
            if any(c.data.get("corrosion") for c in target.conditions.values()):
                return
            data.update(ac_lost=-row["ac"], corrosion=True)
        if "weapon_reduction" in rule:
            rule["weapon_reduction"] = Dice(self, actor).roll(row["dice"], 10, label) // 2
        if "damage_threshold" in rule:
            rule["damage_threshold"] = row["threshold"]
        if "after" in row:
            data.update(after_damage=row["after"], dice=row["dice"])
        if "fly" in rule:
            data.update(fly_speed_ft=rule["fly"], flight_hover=True)
        if "escape" in row:
            data["escape_dc"] = row["dc"]
        if row.get("cannot_stand"):
            data["cannot_stand"] = True
        if row.get("forget"):
            data["forgotten"] = next((e.source_definition_id for e in reversed(self.events) if e.actor_id == target.entity_id
                                      and e.event_type == "INTENT_ACCEPTED" and e.payload.get("kind") in ("ACTION","BONUS_ACTION") and e.source_definition_id in self.action_catalog), None)
        if rule.get("revealed"):
            for key in ("hidden", "invisible"):
                self._remove_condition(target, "condition:typed." + key, source)
        until = row.get("until")
        expiry = {"start":"START_OF_SOURCE_NEXT_TURN", "recipient":"END_OF_HOLDER_NEXT_TURN", "scene":None,
                  "beat":None}.get(until, f"END_OF_SOURCE_TURN_AT:{actor.turns_started + 1}")
        if source == BEAT:
            data["until_beat" if until == "beat" else "until_round"] = self.state.round_number + 1
            expiry = None
        if row.get("condition") == "prone" and not row.get("cannot_stand"):
            expiry = None
        self._apply_condition(target, "condition:typed." + row.get("condition","divinity"), source, actor.entity_id,
                              expires_on=expiry, data=data)
        if row.get("area") not in ("self","allies") and not row.get("benefit") and not rule.get("revealed"):
            self.touch(target, source)

    def ground(self, actor, source, cells, **profile):
        zone = ZoneState(zone_id=f"zone:divinity.{self.state.event_sequence}", owner_id=actor.entity_id,
                         source_definition_id=source, center=actor.position, radius_cells=0,
                         affected_cells=tuple(cells), created_round=self.state.round_number, concentration_link=False,
                         trigger_profile=dict(kind=zones.KIND, name="Spurs of bone", **profile))
        self.state.zones[zone.zone_id] = zone
        self._append_event("ZONE_CREATED", source, actor_id=actor.entity_id, payload={"zone":zone.model_dump(mode="json")})
        zones.sync_walls(self)

    def react(self, actor, source, label, intent, by=None, does="", title=""):
        from .reaction_moment import lend
        from .typed_reactions import spend_reaction

        row = {"feature_id": source, "name": label}
        if not lend(self, actor, "DIVINITY", row, {"actor_id": by, "source_id": source}, intent, does=does, title=title):
            return False
        spend_reaction(self, actor, row)
        self._append_event("REACTION_RESOLVED", source, actor_id=actor.entity_id, payload={"checkpoint":"DIVINITY"})
        return True

    def intercept(self, actor, action, candidate, intent):
        for aid, gifts in self.gifts.items():
            for gift in gifts:
                row = gift.parameters["gift"]
                if "reaction" not in row:
                    continue
                owner = self.state.actors[aid]
                if not owner.active or relation(self, owner, actor) != ENEMY:
                    continue
                if row["reaction"] == "action":
                    if action.economy != "ACTION" or self._distance_actor_to_actor(owner, actor) > row["range"]:
                        continue
                else:
                    if not any(p in POOLS and n for p, n in action.costs):
                        continue
                    shape = action.parameters.get("typed", {}).get("area")
                    if aid not in candidate.target_ids and not (shape and typed_executor.in_area(self, actor.position,
                            candidate.destination or actor.position, owner.position, shape)):
                        continue
                who = reaction_words.name(self, owner, actor)
                who = who[0].upper() + who[1:]
                if self.react(owner, gift.source_definition_id, gift.display_name, intent, actor.entity_id,
                              f"{who}'s {action.display_name} is lost.", f"{who} uses {action.display_name}") and self.use(owner, gift, [actor.entity_id]):
                    note(self, gift.source_definition_id, owner, f"{action.display_name} is lost.")
                    return True
        return False

    def round_over(self):
        number = self.state.round_number
        for t in self.state.actors.values():
            for c in list(t.conditions.values()):
                if c.data.get("until_round") == number:
                    self._remove_condition_instance(t, c.instance_id, BEAT)
            if t.active and (period := self.ruin(t, "prone_every")) and not number % period:
                self._apply_condition(t, "condition:typed.prone", SOURCE, t.entity_id, expires_on=None)
        if self.part:
            phase = (number - int(self.state.rules["first_beat"])) % 3
            if not phase:
                self.beat()
            elif phase == 1:
                self.warn(number + 2)
        return bool(self.state.terminal_result)

    def beat(self, immune=None):
        part = self.part or next(iter(PARTS))
        row = PARTS[part]["beat"]
        events = []
        for event in reversed(self.events):
            if "beat" in event.payload or event.event_type == "ROUND_STARTED" and event.payload["round"] == 1:
                break
            events.append(event)
        spent = {e.actor_id for e in events if e.event_type == "RESOURCE_SPENT" and e.payload["amount"] and e.payload["resource_id"] in POOLS}
        spoken = {e.actor_id for e in events if e.event_type == "INTENT_ACCEPTED" and speech.needs_voice(self.action_catalog.get(e.source_definition_id))}
        count = sum("beat" in e.payload for e in self.events)
        note(self, BEAT, None, f"{beat_name(self)} strikes.", beat=part)
        for zone in list(zones.typed_zones(self)):
            if zone.source_definition_id == BEAT:
                zones.remove(self, zone, "NEXT_BEAT")
        active, touched = [], []
        for t in self.state.actors.values():
            for c in list(t.conditions.values()):
                if c.data.get("until_beat"):
                    self._remove_condition_instance(t, c.instance_id, BEAT)
            if t.active:
                active.append(t)
                if t is not immune and (t.entity_id in spent or not self.react(t, BRACE, "Brace", self._active_intent, does=f"{beat_name(self)} does not touch you.",
                                                                                            title=f"{beat_name(self)} is about to strike you")):
                    touched.append(t)
        with self.victory_deferred(), damage_context.delivering(self, BEAT, hazard="beat"):
            amount = Dice(self, active[0]).roll(row["dice"], 10, row["name"])
            swapped = set()
            direction = Dice(self, active[0]).choice([(1,0),(-1,0),(0,1),(0,-1)]) if row.get("fall") else None
            for t in touched:
                if not t.active:
                    continue
                mode = "DISADVANTAGE" if row.get("spoken") and t.entity_id in spoken else None
                passed = self.saved(t, row, BEAT, mode)
                if row.get("all"):
                    self.mark(t, t, {"name":row["name"], "record":row["record"], "rule":row["all"]}, BEAT)
                collided = not passed and direction and self.throw(t, t, row["fall"], direction, BEAT)
                if not passed:
                    if row.get("wind"):
                        vector = (self.grid.width // 2 - t.position.x, self.grid.height // 2 - t.position.y)
                        self.throw(t, t, row["wind"], tuple(-v for v in vector) if count % 2 else vector, BEAT)
                    if row.get("swap") and t.entity_id not in swapped:
                        other = min((a for a in touched if a is not t and a.active and a.entity_id not in swapped),
                                    key=lambda a:self._distance_actor_to_actor(t,a), default=None)
                        if other:
                            self.swap(t, other, BEAT)
                            swapped.update((t.entity_id, other.entity_id))
                    self.mark(t, t, row, BEAT)
                self.hurt(t, t, amount // (2 if passed else 1), row["damage"], BEAT)
                if collided and t.active:
                    self.hurt(t, t, amount, row["damage"], BEAT)
            if row.get("wall"):
                x = self.grid.width // 2
                occupied = {cell for t in active for cell in self._actor_cells(t)}
                cells = [Position(x=x, y=y) for y in range(1, self.grid.height-1) if (x,y) not in occupied]
                self.ground(active[0], BEAT, cells, wall={"blocks_movement":True,"blocks_sight":True})
        if self.state.terminal_result:
            return
        for actor in active:
            if not actor.active or not self.records.get(actor.entity_id, {}).get("native") or needle.incapacitated(actor):
                continue
            choices = [(a,c) for a in self.gifts[actor.entity_id] if a.economy == "ACTION" and not a.parameters["gift"].get("beat")
                       for c in self.options(actor,a)]
            if choices:
                choices.sort(key=lambda pair:self.value(actor,*pair,free=True), reverse=True)
                labels = {str(i):a.display_name + " · " + ", ".join(self.state.actors[t].display_name for t in c.target_ids)
                          for i,(a,c) in enumerate(choices)}
                pick = needle.ask(self, self._active_intent, "ON_BEAT", actor, BEAT + ".gift", list(labels),
                                  labels=labels, prompt="Use a Gift on the Beat?", allow_decline=True)
                if pick:
                    a,c = choices[int(pick[0])]
                    self.use(actor, a, c.target_ids, free=True)
                    if self.state.terminal_result:
                        return

    def value(self, actor, action, candidate, free=False):
        row = action.parameters["gift"]
        if row.get("revive"):
            return 100 if self.state.actors[candidate.target_ids[0]].team_id == actor.team_id else -100
        if row.get("beat"):
            return PARTS[self.part or next(iter(PARTS))]["beat"]["dice"] * 4
        bonus, dc = self.hold(actor, row)
        chance = 1 if free else max(0,min(1,(21 + bonus - dc)/20))
        avg = row["dice"] * 5.5 / (2 if row.get("half") else 1)
        def impact(t):
            friendly = t.team_id == actor.team_id
            if row.get("area") in ("self", "allies") or row.get("benefit"):
                value = 0 if any(c.source_definition_id == action.source_definition_id for c in t.conditions.values()) else min(avg, t.maximum_hp / 3)
                return value if friendly else -value
            fail = 1
            if ability := row.get("save"):
                if not any(r.get("save_mode", {}).get(ability) == "AUTO_FAIL" for r in typed_executor.condition_rules(t)):
                    fail = max(0,min(1,(row["dc"] - t.saving_throws.get(ability,0) - 1)/20))
            amount = 0
            if row.get("damage"):
                amount = avg * damage_multiplier(row["cl"],effective_level(self,t))
                if self.records.get(t.entity_id, {}).get("vulnerability") == row["damage"]:
                    amount *= 2
                amount *= fail if row.get("negates") else (1+fail)/2
                if row.get("strike"):
                    amount *= .65
            if row.get("rule") or row.get("condition") or row.get("forget") or row.get("swap"):
                amount += fail * min(avg/2,t.maximum_hp/3)
            return -amount if friendly else amount
        aim = self.state.actors[candidate.target_ids[0]]
        if row.get("swap"):
            pair = (self.state.actors[tid] for tid in candidate.target_ids)
            value = sum(impact(t) for t in pair if t.team_id != actor.team_id)
        else:
            value = sum(impact(t) for t in self.affected(actor, aim, row))
        if chance < 1:
            pool = self.nearby(actor,row)
            lost = sum(sum(impact(t) for t in self.affected(c, aim, row)) if row.get("area") else impact(c) for c in pool) / len(pool)
            value = chance * value + (1-chance) * lost
        return value

    def weigh(self, actor, candidates):
        """Compare likely harm, including a lost hold, in HP before ordinary tactical tie-breaking."""
        from .ai_tactics import _effects
        earned = []
        for candidate in candidates:
            act = self.action_catalog.get(candidate.source_definition_id)
            if not act or candidate.kind != "ACTION":
                continue
            if "gift" in act.parameters:
                worth = self.value(actor, act, candidate)
            else:
                worth = candidate.metadata.get("expected_damage", 0)
                effects = list(_effects(act.parameters.get("typed", {}).get("effects", ())))
                for tid in candidate.target_ids:
                    if tid not in self.state.actors:
                        continue
                    foe = self.state.actors[tid]
                    if foe.team_id == actor.team_id:
                        continue
                    if self.ruin(foe, "prey") and self.records.get(actor.entity_id, {}).get("native"):
                        worth += 1000
                    if any(r.get("save_mode", {}).get(e.get("ability")) == "AUTO_FAIL"
                           for r in self.ruins.get(tid, ()) for e in effects):
                        worth += max(12, worth * .5)
                    vulnerable = self.records.get(tid, {}).get("vulnerability")
                    weapon = act.parameters.get("typed", {}).get("weapon") or {}
                    if vulnerable and (vulnerable == weapon.get("damage_type") or
                                       any(vulnerable.lower() in e.get("damage_types", ()) for e in effects)):
                        worth *= 2
                    if self.ruin(foe, "speed_cap") and (act.range_ft or 0) > 10:
                        worth += 5
            earned.append((worth,candidate))
        if earned:
            best, move = max(earned, key=lambda pair:pair[0])
            if best > 0 and (move.source_definition_id in self.gift_levels or
                             best > move.metadata.get("expected_damage",0)):
                return [move]
        return [c for c in candidates if c.source_definition_id not in self.gift_levels]

    def _seal_match(self, *args):
        for aid, record in self.records.items():
            t = self.state.actors[aid]
            if record.get("state") == "Grown" and not t.current_hp:
                item = record["gifts"][0]
                note(self, SOURCE, t, f"{t.display_name} leaves a {item['size']} of the {record['part']}.",
                     piece={"part":record["part"], "size":item["size"]})
            events = [e.payload for e in self.events if e.actor_id == aid and
                      (e.source_definition_id in self.gift_levels or e.source_definition_id in (BEAT, SOURCE))]
            revived = any(p.get("revived") for p in events)
            cultivated = not record["hollow"] and any(t.resource_maximums.get(p) for p in POOLS)
            if not (cultivated or revived):
                continue
            gained = sum(p.get("gained", 0) for p in events) if cultivated else 0
            out, result = settle(dict(record, closed=closed(t)), gained, Dice(self,t))
            if any(p.get("touched") for p in events):
                out.pop("wax", None)
            if revived:
                out["revived"] = True
            text = f"{t.display_name} gained {gained} Stain."
            if gained:
                text += f" The die showed {result['roll']}. " + (result["break"] or "Nothing broke") + "."
            note(self, SOURCE, t, text, settlement=dict(result, record=out))
        super()._seal_match(*args)
