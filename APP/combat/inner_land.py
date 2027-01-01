"""Chapter 6C. Permanent choices belong to the sheet, fight state to its owner."""
from collections import Counter
from copy import deepcopy
from pathlib import Path

from rule_files import rule_json
from .mythic import realm, _ability

BOOK = rule_json(Path(__file__).with_name("rules") / "inner_land.json")
UNDYING = BOOK["undying"]
HONEY = "resource:named.honey"
PREFIX = "inner_land."


def opened(sheet):
    land = sheet.get("land")
    return land if land and land.get("open") != "Dao" else None


def fields(depth, cl):
    return ("Shallow", "Middling", "Deep", "Bottomless", "Brimming").index(depth) + 1 + realm(cl)


def honey(land, pb, bare=()):
    return pb + 2 * sum(f["use"] == "Meadow" and not f["bare"] and i not in bare for i, f in enumerate(land["fields"]))


def lessons(learned, mechanics):
    return Counter(mechanics[k]["family"] for k in learned if mechanics.get(k, {}).get("family"))


def judge(sheet):
    from factory_authoring.path_access import TYPED
    grain = (sheet.get("land") or {}).get("grain") or lessons(
        sheet["aspects_and_talents"]["learned_talent_record_ids"], rule_json(TYPED)["mechanics"])
    return BOOK["judge"][max(grain, key=grain.get)]


def calamity(land, roll, margin, chosen):
    """Settle a non-gate Breakthrough. The caller rolls with Village advantage."""
    if margin >= 10:
        land["remnants"] = land.get("remnants", 0) + 1
    if margin < 0:
        first = list(BOOK["fields"])[roll-1] if roll <= 6 else None
        field = next((f for f in land["fields"] if not f["bare"] and f["use"] == first), land["fields"][chosen])
        field["bare"] = True


def stock(gu, land):
    """Keep a named Gu at the same slot in a design and in combat."""
    if not land:
        return gu
    return [*({**row, "undying": i == land["heart"]} for i, row in enumerate(gu)),
            *({"kind": key, "undying": True, "unique": True, "grade": "Ancient",
               "awake": True, "heart": False, "temper": ""} for key in land["undying"])]


def call(key, level, grain):
    from .factory_compiler import _every_row
    entry = UNDYING[key]
    row = deepcopy(entry["call"])
    for effect in _every_row(row["effects"]):
        if effect.get("type") == "return_to_egg":
            effect.update(after_damage=True, honey_paid=row["cost"][0][0]["amount"] + int(not grain.get(entry["family"])))
        if effect.get("type") == "damage":
            effect["dice"]["count"] += 4 * (realm(level) - 1)
            if effect.pop("half_now", False):
                effect["dice"]["count"] //= 2
    row["cost"][0][0]["amount"] += int(not grain.get(entry["family"]))
    return _ability(key, entry["name"], entry["text"], **row, grade=15, family=entry["family"])


def valley(land, level, pb):
    laws = BOOK["laws"] if level == 40 else land["laws"]
    zone = dict(type="zone", name="Closed Valley", applies_to="creatures_in_area", follows_owner=False,
                duration="until_end_of_scene" if level == 40 else "one_minute", triggers=[], inside=[])
    zone["inside"].append({"id": "valley_edge", "name": zone["name"], "who": "enemy",
                           "rule": {"save_to_cross": {"way": "out", "teleport": True, "cultivation_action": True}}})
    damage = land["damage"].get(max(land["grain"], key=land["grain"].get, default=None))
    for law in laws:
        if law == "Hungry Ground" and damage:
            zone["triggers"].append({"on": ["start"], "who": "enemy", "effects": [
                {"type": "save", "ability": "CON", "applies_to": "target", "on_fail": [
                    {"type": "damage", "applies_to": "target", "dice": {"count": 15, "sides": 10}, "damage_types": [damage]}],
                 "on_success": [{"type": "half_damage", "applies_to": "target"}]}]})
        if law == "Good Year":
            zone["triggers"].append({"on": ["start"], "who": "ally", "effects": [
                {"type": "healing", "applies_to": "target", "flat": 4 * pb}]})
        rule = {"Dry Season": {"healing_denied": True}, "Deep Mud": {"no_teleport": True, "speed_halved": True},
                "Heavy Air": {"double_first": True}}.get(law)
        if rule:
            zone["inside"].append({"id": law.lower().replace(" ", "_"), "name": law, "who": "enemy", "rule": rule})
    cost = 0 if level == 40 else 2 if level >= 36 else 4
    return dict(activation={"economy": "bonus_action" if level >= 36 else "action"}, use_limit="once per scene",
                cost=[[{"resource": "honey", "amount": cost}]] if cost else [], effects=[zone],
                area={"shape": "sphere", "size_ft": 120, "centered_on_self": True},
                duration={"kind": "until_end_of_scene"} if level == 40 else {"kind": "minutes", "amount": 1, "concentration": True})


def gifts(land, level, pb):
    if any(not f["bare"] for f in land["fields"]):
        yield _ability(PREFIX+"strip", "Strip a Field", "Bare a Field to recover Honey.", activation={"economy": "bonus_action"},
                       effects=[{"type": "strip_field", "applies_to": "self"}], use_limit="once per scene")
    for i, field in enumerate(land["fields"]):
        if field["use"] == "Wild Corner" and not field["bare"] and field.get("beast"):
            yield _ability(PREFIX+f"wild{i}", "Wild Corner", "Release a beast within 30 feet.",
                activation={"economy": "action", "summon": {"beast": field["beast"], "group": f"wild{i}",
                            "arrives": "action", "command": "free", "range_ft": 30, "choose_visible_space": True,
                            "duration_rounds": 10}}, range={"kind": "feet", "feet": 30}, use_limit="once per long rest")
    if land.get("comb"):
        yield _ability(PREFIX+"comb", "Eat comb", "Each piece restores one Honey.", activation={"economy": "bonus_action"},
                       effects=[{"type": "comb", "applies_to": "self"}], use_limit="once per short rest")
    if level >= 26 and not land.get("grounded"):
        yield _ability(PREFIX+"valley", "Closed Valley", " ".join(BOOK["laws"][law] for law in land["laws"]), **valley(land, level, pb))
    if level >= 31:
        yield _ability(PREFIX+"hand", "Another Hand", "One more Reaction each round.",
                       blocks=[{"block": "reaction_economy", "grant": "extra", "covers": {"any": True}, "name": "Another Hand"}])
        if not land.get("grounded") and any(not f["bare"] for f in land["fields"]):
            yield _ability(PREFIX+"step", "Step Inside", "Bare a Field and return at the start of your turn.",
                           activation={"economy": "no_action", "trigger": "You would drop to 0 HP", "trigger_reading": [{"kind": "drop_to_zero"}]},
                           use_limit="once per scene", effects=[{"type": "hold_at_1hp", "applies_to": "self", "keep": 100},
                                                            {"type": "strip_field", "applies_to": "self", "step_inside": True, "after_damage": True}])
    for family, count in land["grain"].items():
        if count >= 10 and family in land["damage"]:
            yield _ability(PREFIX+family, family+" Grain", land["damage"][family], blocks=[
                {"block": "defense", "defenses": [{"kind": "immunity" if count >= 36 else "resistance",
                                                     "damage_types": [land["damage"][family]]}]}])


def begin(engine, actor):
    from .living_sources import rules_for, POOL
    if HONEY not in actor.resources:
        return
    engine._gain_resource(actor, HONEY, 1, PREFIX+"recovery", by=actor.entity_id)
    actor.turn_flags["land_round_start"] = [actor.position.model_dump(), actor.current_hp, actor.resources[POOL], actor.resources[HONEY]]
    rules = rules_for(engine, actor)
    if rules["level"] >= 36:
        from .zones import owned
        if owned(engine, actor, "Closed Valley"):
            from .typed_executor import context
            from .effect_kinds import alter_zone
            ctx = context(engine, actor, PREFIX+"valley", [actor])
            ctx.intent = engine._active_intent
            alter_zone(ctx, {"own": "Closed Valley", "move_ft": 60})


def grain_floor(engine, actor, rules, item):
    from .typed_reactions import _turn_number
    if actor.turn_flags.get("land_round_grain") == _turn_number(engine):
        return 20 if rules["level"] >= 36 else 0
    return 20 + rules["land"]["grain"].get(item["family"], 0) // 2


def force(ctx, dice):
    from .living_sources import rules_for
    from .typed_reactions import _turn_number
    actor, engine = ctx.actor, ctx.engine
    rules = rules_for(engine, actor)
    item = rules["stock"][ctx.action.parameters["stock"]]
    extra = ctx.action.parameters.get("extra_dice", 0)
    if item.get("undying") or ctx.typed.get("honeyed"):
        family = item["family"]
        grain = rules["land"]["grain"].get(family, 0)
        opposed = ctx.target and rules_for(engine, ctx.target).get("land", {}).get("grain", {}).get(family, 0) > grain
        if not opposed:
            if "_grain" not in ctx.damage_cache:
                ctx.damage_cache["_grain"] = grain_floor(engine, actor, rules, item)
                actor.turn_flags["land_round_grain"] = _turn_number(engine)
            floor = ctx.damage_cache["_grain"]
            if floor * 11 > dice.count * (dice.sides + 1):
                dice = dice.model_copy(update={"count": floor, "sides": 10})
    return dice.model_copy(update={"count": dice.count + extra}) if extra else dice


def intact(actor, land):
    return {str(i): f"{i+1}. {f['use']}" for i, f in enumerate(land["fields"])
            if not f["bare"] and i not in actor.turn_flags.get("land_round_bare", ())}


def strip(ctx, row):
    from .living_sources import rules_for
    from .save_context import pick
    actor, engine = ctx.actor, ctx.engine
    rules = rules_for(engine, actor)
    options = intact(actor, rules["land"])
    if not options:
        return
    index, = pick(engine, actor, "strip_field", "Which Field falls bare?", list(options), labels=options, subject=actor, optional=False)
    bare = actor.turn_flags.setdefault("land_round_bare", [])
    bare.append(int(index))
    cap = honey(rules["land"], rules["pb"], bare)
    engine._set_resource_maximum(actor, HONEY, cap, ctx.source)
    if row.get("step_inside"):
        actor.current_hp = min(100, actor.maximum_hp)
        from .typed_executor import disappear
        disappear(ctx, {"applies_to": "self", "duration": "until_start_of_your_next_turn"})
    else:
        engine._gain_resource(actor, HONEY, rules["pb"], ctx.source, by=actor.entity_id)


def eat(ctx, row):
    from .living_sources import rules_for
    from .save_context import pick
    n = rules_for(ctx.engine, ctx.actor)["land"]["comb"]
    amount, = pick(ctx.engine, ctx.actor, "comb", "Pieces of comb", [str(i) for i in range(min(n, 3), 0, -1)],
                   subject=ctx.actor, optional=False)
    ctx.engine._gain_resource(ctx.actor, HONEY, int(amount), ctx.source, by=ctx.actor.entity_id)


def travel(ctx, row):
    from dataclasses import replace
    from .paid_relocation import reaction_teleport
    from .save_context import pick
    from .targeting import asks_consent

    engine, actor = ctx.engine, ctx.actor
    allies = {a.entity_id: a.display_name for a in engine.state.actors.values()
              if a.active and a.team_id == actor.team_id and a is not actor
              and engine._distance_actor_to_actor(actor, a) <= 10}
    party = allies and pick(engine, actor, "companions", ctx.action.display_name, list(allies), labels=allies,
                            maximum=min(len(allies), row["companions"]), subject=actor)
    reaction_teleport(ctx, row)
    for key in party:
        other = engine.state.actors[key]
        if asks_consent(engine, ctx.intent, other, ctx.action.display_name, "Come along?", prefer_accept=True, asker=actor):
            reaction_teleport(replace(ctx, actor=other, target=other, targets=[other]), row)


def wait(ctx, row):
    from .effect_endings import token
    target = ctx.target
    ctx.engine._apply_condition(target, "condition:typed.state." + ctx.source, ctx.source, ctx.actor.entity_id,
        expires_on=token("end", target.entity_id, target.turns_started + row["turns"]),
        data={"label": ctx.action.display_name, "on_expire": row["effects"], "numbers": ctx.numbers})


def bind(ctx, row):
    from .save_context import pick_creature
    from .typed_executor import run_effects
    other = pick_creature(ctx, "bind", 120, enemy_of=ctx.actor, exclude=[ctx.target.entity_id], optional=False)
    if other:
        for target, partner in [(ctx.target, other), (other, ctx.target)]:
            run_effects(ctx.on_hit_context(target), [{"type": "save", "applies_to": "target", "ability": row["ability"],
                "on_fail": [{"type": "state", "applies_to": "target", "duration": "one_minute", "name": ctx.action.display_name,
                             "rule": {"bound_to": partner.entity_id}}], "on_success": []}])
        pair = [(target, condition) for target in (ctx.target, other) for condition in target.conditions.values()
                if condition.source_definition_id == ctx.source and condition.data.get("rule", {}).get("bound_to")]
        if len(pair) == 1:
            target, condition = pair[0]
            ctx.engine._remove_condition(target, condition.condition_id, ctx.source)


def share(engine, target, amount, kind, source):
    from .typed_executor import condition_rules
    for rule in condition_rules(target):
        if rule.get("bound_to") and source != PREFIX+"bound":
            other = engine.state.actors[rule["bound_to"]]
            if other.active and any(r.get("bound_to") == target.entity_id for r in condition_rules(other)):
                engine._commit_damage(other, amount // 2, kind, PREFIX+"bound", target.entity_id, engine._active_intent, reaction_depth=0)


def return_to_start(ctx, row):
    from .living_sources import POOL
    from .gate2_runtime_models import Position
    from .typed_executor import teleport_subject
    actor = ctx.actor
    pos, hp, nectar, saved = actor.turn_flags["land_round_start"]
    actor.current_hp, actor.resources[POOL] = hp, nectar
    actor.resources[HONEY] = min(actor.resource_maximums[HONEY], max(0, saved - row["honey_paid"]))
    teleport_subject(ctx, actor, Position.model_validate(pos))
    from .gate2_engine import _roll
    if _roll(ctx.engine, actor.entity_id, "1d6", "EMPTY_EGG") == row["empty_on"]:
        actor.turn_flags["land_round_empty"] = True


def settle(ctx, rules, slot, start):
    from .living_sources import AWAKE
    from .save_context import pick_creature
    from .typed_executor import run_effects
    engine, actor, p = ctx.engine, ctx.actor, ctx.action.parameters
    if p.get("joined") and rules["stock"][slot].get("undying"):
        actor.turn_flags["land_round_joined"] = True
    for i in p.get("joined", [slot]):
        if rules["stock"][i].get("unique") or p.get("joined") and rules["stock"][i].get("undying"):
            engine._remove_condition(actor, AWAKE+i, ctx.source)
    hits = [e for e in engine.events[start:] if e.event_type == "DAMAGE_COMMITTED" and e.actor_id == actor.entity_id
            and e.source_definition_id == ctx.source and actor.entity_id not in e.target_ids]
    amount = sum(e.payload["hp_damage"] + e.payload["temporary_hp_absorbed"] for e in hits)
    if not amount:
        return
    if p.get("drain_fraction"):
        engine._heal(actor, amount // p["drain_fraction"], ctx.source, actor.entity_id)
    from .typed_reactions import _turn_number
    if rules.get("share_damage") and actor.turn_flags.get("land_round_share") != _turn_number(engine):
        recipient = pick_creature(ctx, "share", 60, include_self=True, optional=False)
        if recipient:
            actor.turn_flags["land_round_share"] = _turn_number(engine)
            engine._heal(recipient, amount // 2, ctx.source, actor.entity_id)
            afflictions = [c.condition_id.split(".")[-1] for c in recipient.conditions.values()
                           if c.condition_id.startswith("condition:typed.") and c.condition_id.count(".") == 1
                           and c.condition_id != "condition:typed.exhaustion" and c.source_actor_id != recipient.entity_id]
            if not actor.turn_flags.get("land_round_cure") and afflictions:
                actor.turn_flags["land_round_cure"] = True
                run_effects(ctx.on_hit_context(recipient), [{"type": "end_effect", "applies_to": "target", "conditions": afflictions}])
    for part in p.get("parts", []):
        if part["type"] != "portion":
            continue
        if part.get("reach") and ctx.target:
            other = pick_creature(ctx, "portion", part["reach"], enemy_of=ctx.target, exclude=[ctx.target.entity_id], optional=False)
            if other:
                engine._commit_damage(other, amount // part["divisor"], hits[0].payload["damage_type"], ctx.source,
                                      actor.entity_id, ctx.intent, reaction_depth=0)
        else:
            engine._heal(actor, amount // part["divisor"], ctx.source, actor.entity_id)


def cloud_exit(ctx, row):
    from .borrowed_abilities import _start, go_off
    from .living_sources import POOL, allowed, rules_for
    from .save_context import pick
    from .gate2_runtime_models import EconomyKind
    actor, engine, foe = ctx.actor, ctx.engine, ctx.target
    key = "once_per_round:cloud_exit"
    if engine.state.current_actor_id != foe.entity_id or actor.turn_flags.get(key) == engine.state.round_number:
        return
    stock = rules_for(engine, actor)["stock"]
    calls = {}
    for name in actor.action_ids:
        action = engine.action_catalog[name]
        p = action.parameters
        if (action.target_kind == "HOSTILE_ENTITY" and "stock" in p and not p.get("joined")
                and stock[p["stock"]]["rank"] <= 2 and allowed(engine, actor, action)
                and all(pool == POOL or actor.resources[pool] >= n for pool, n in action.costs)):
            calls[name] = action
    chosen = calls and pick(engine, actor, "exit", "Call as they leave", list(calls), subject=foe,
                             labels={k: a.display_name for k, a in calls.items()})
    if chosen:
        actor.turn_flags[key] = engine.state.round_number
        action = calls[chosen[0]]
        free = action.model_copy(update={"economy": EconomyKind.NONE, "costs": tuple(c for c in action.costs if c[0] != POOL)})
        engine._spend_costs(actor, list(free.costs), free.source_definition_id)
        go_off(ctx, free, _start(foe.position), [foe], foe.position)


def answer_hit(engine, actor, attacker, ranged):
    from .living_sources import rules_for, PATH
    from .typed_executor import context, teleport_subject
    rules = rules_for(engine, actor)
    if rules.get("double") and actor.turn_flags.get("once_per_round:double") != engine.state.round_number:
        from .zones import owned
        from .paid_relocation import landing_allowed
        from .save_context import pick
        for zone in owned(engine, actor, rules["call_area"]):
            cells = {f"{p.x},{p.y}": p for p in zone.affected_cells if landing_allowed(engine, actor, p, 60, requires_sight=False)}
            chosen = cells and pick(engine, actor, "double", "Change places", list(cells), subject=actor)
            if chosen:
                actor.turn_flags["once_per_round:double"] = engine.state.round_number
                ctx = context(engine, actor, zone.source_definition_id, [actor])
                ctx.intent = engine._active_intent
                teleport_subject(ctx, actor, cells[chosen[0]])
                return True
    if not ranged and rules.get("bite") and actor.turn_flags.get("once_per_round:bite") != engine.state.round_number:
        from .effect_kinds import granted_weapon_attack
        actor.turn_flags["once_per_round:bite"] = engine.state.round_number
        ctx = context(engine, actor, PATH, [attacker])
        ctx.intent = engine._active_intent
        granted_weapon_attack(ctx, {"at": "target", "unarmed": True})
    return False


def steal_healing(engine, subject, amount):
    from .living_sources import rules_for
    from .typed_executor import context
    from .save_context import pick_creature
    for poison in subject.conditions.values():
        if poison.condition_id != "condition:typed.poisoned":
            continue
        action = engine.action_catalog.get(poison.source_definition_id)
        if not action or "stock" not in action.parameters:
            continue
        owner = engine.state.actors[poison.source_actor_id]
        key = "once_per_round:steal_heal"
        if not rules_for(engine, owner).get("steal_heal") or owner.turn_flags.get(key) == engine.state.round_number:
            continue
        ctx = context(engine, owner, poison.source_definition_id, [subject])
        ctx.intent = engine._active_intent
        recipient = pick_creature(ctx, "recovery", 60, include_self=True, exclude=[subject.entity_id], optional=False)
        if recipient:
            owner.turn_flags[key] = engine.state.round_number
            engine._heal(recipient, amount, poison.source_definition_id, owner.entity_id)
            return True
    return False


HOLDS = ("blinded", "grappled", "paralyzed", "restrained", "stunned")


def slip_free(engine, actor, condition):
    from .living_sources import rules_for, PATH
    if condition not in HOLDS or actor.turn_flags.get("land_round_escape") or not rules_for(engine, actor).get("escape"):
        return
    from .save_context import pick
    from .typed_executor import context
    from .granted_movement import move_without_provoking
    if pick(engine, actor, "escape", "Slip free", ["Escape"], subject=actor):
        actor.turn_flags["land_round_escape"] = True
        for name in HOLDS:
            engine._remove_condition(actor, "condition:typed." + name, PATH)
        ctx = context(engine, actor, PATH, [actor])
        ctx.intent = engine._active_intent
        move_without_provoking(ctx, {"distance_ft": "speed"})


def meet(engine, actor, zone):
    """Only the lower check closes a Valley. Equal checks leave both open."""
    from .ability_checks import key_modifier
    from .mythic import _body_of
    from .zones import typed_zones, _give_up

    def check(owner):
        roll = engine.roller.d20(modifier=owner.proficiency_bonus + key_modifier(engine, owner),
                                 actor_id=owner.entity_id, reason="CULTIVATION_CHECK")
        engine._record_roll(roll)
        return roll.total

    cells = {(p.x, p.y, p.z) for p in zone.affected_cells}
    for other in list(typed_zones(engine)):
        keeper = engine.state.actors.get(other.owner_id)
        if not keeper or keeper is actor or cells.isdisjoint((p.x, p.y, p.z) for p in other.affected_cells):
            continue
        if other.trigger_profile.get("name") == zone.trigger_profile["name"]:
            mine, theirs = check(actor), check(keeper)
            if mine < theirs:
                return False
            if theirs < mine:
                _give_up(engine, keeper, other)
        elif (other.source_definition_id in (_body_of(engine, keeper) or {}).get("territories", ())
              and realm(other.trigger_profile["numbers"]["cl"]) < realm(zone.trigger_profile["numbers"]["cl"])):
            _give_up(engine, keeper, other)
    return True
