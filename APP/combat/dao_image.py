"""A Dao Image is a state of its owner. Only incoming attacks see its shadow."""
from dataclasses import replace

from .gate2_runtime_models import Position

IMAGE = "condition:typed.state.dao_image"


def held(actor):
    return next((c for c in actor.conditions.values() if c.condition_id == IMAGE), None)


def standing(actor):
    image = held(actor)
    return image.data["rule"]["dao_image"] if image and actor.active and actor.life_state in (None, "CONSCIOUS") else None


def squares(grid, center, width):
    r = width // 2
    return [Position(x=x, y=y, z=center.z) for x in range(center.x-r, center.x+r+1)
            for y in range(center.y-r, center.y+r+1) if grid.in_bounds((x, y))]


def shadow(engine, actor, image):
    return [p for p in squares(engine.grid, actor.position, image["width"])
            if (p.x, p.y) not in engine.grid.blocked and engine.grid.line_of_sight(actor.position, p)]


def public(engine, actor):
    if image := standing(actor):
        return {**image, "standing": True, "max_hp": image["maximum_hp"],
                "squares": [p.model_dump() for p in shadow(engine, actor, image)]}


def distance(engine, actor, target):
    if image := standing(target):
        from .space import position
        from .read_queries import invariant_query
        starts = tuple(engine._effect_volume(actor))
        return invariant_query(engine, ("shadow", starts, target.position, image["width"]), lambda: min(
            (engine.grid.distance_ft(a, b) for b in shadow(engine, target, image)
             for a in starts if engine.grid.line_of_sight(position(a), b)), default=float("inf")))


def attack_distance(engine, actor, target):
    gap = distance(engine, actor, target)
    return engine._effect_distance(actor, target) if gap is None else gap


def update(engine, owner, image, source):
    state = held(owner)
    engine._update_condition_data(owner, state, {**state.data, "rule": {"dao_image": image}}, source)


def protector(engine, target):
    if standing(target):
        return target
    for key in engine.state.initiative_order:
        owner = engine.state.actors[key]
        if owner.team_id == target.team_id and (image := standing(owner)) and (cup := image.get("cup")):
            if owner.turns_started == cup["turn"] and engine._distance_actor_to_cell(target, Position(**cup["at"])) <= image["cup_ft"]:
                return owner


def priority(engine, subjects):
    order = engine.state.initiative_order
    if any((image := standing(a)) and image.get("cup", {}).get("turn") == a.turns_started for a in engine.state.actors.values()):
        subjects.sort(key=lambda a: (not standing(a), order.index(a.entity_id)))


def absorb(engine, target, amount, packet):
    from .damage_context import frame
    if not amount or frame(engine)["hazard"] == "tribulation":
        return amount, None
    owner = protector(engine, target)
    if owner is None:
        return amount, None
    from .targeting import asks_consent
    if owner is not target and not asks_consent(engine, getattr(engine, "_active_intent", None), target, "Cup the hands", "Accept protection?", prefer_accept=True, asker=owner):
        return amount, None
    image = standing(owner)
    taken = min(amount, image["hp"])
    image = {**image, "hp": image["hp"] - taken}
    update(engine, owner, image, packet.source_id)
    engine._append_event("PASSIVE_TRIGGERED", packet.source_id, actor_id=owner.entity_id, target_ids=(target.entity_id,),
                         payload={"log": f"Dao Image takes {taken} damage. {image['hp']} HP remain."})
    if image["hp"]:
        return amount - taken, None
    engine._remove_condition(owner, IMAGE, packet.source_id)
    return amount - taken, (owner, owner.maximum_hp // image["break_divisor"])


def pay_break(engine, cost, target, source):
    from .gate2_engine import lose_hp
    owner, amount = cost
    lose_hp(engine, owner, amount, source)
    if owner is not target and owner.active and not owner.current_hp:
        engine._defeat(owner, source)


def pick(ctx, who, question, labels):
    from .needle import ask, checkpoint_id
    return ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "dao_image", ctx.source, who.entity_id), who, "choice:needle.dao_image", list(labels), labels=labels,
               prompt=question, name=ctx.action.display_name, required=True)[0]


def gifts(dao):
    import path_keys
    from .mythic import _ability, rules, realm, weights, KEY, LEVELS
    from .spiritual_bodies import BODIES

    spec = rules()["image"]
    level = spec["levels"][realm(dao.cl)-1]
    reach = level["reach_ft"]
    yield _ability(KEY+"presence", "Kneel", "Weaker enemies in sight within six squares must kneel for cover or lose their Reaction.",
                   activation={"economy": "bonus_action"}, use_limit="once_per_scene", tags=["presence"],
                   effects=[{"type": "presence", "gap": spec["gap"], "reach_ft": spec["kneel_ft"]}])
    keys = path_keys.recorded_keys(dao.sheet)
    levels = dao.sheet.get("identity", {}).get("path_levels", {})
    paths = [p for p in keys if levels.get(p, dao.cl) >= LEVELS[0] and not path_keys.PATHS[p]["index"]["path_profile"].get("lessons_only")]
    if not paths or not dao.daos:
        return
    aspects = [a.split(".")[-1] for a in dao.daos]
    body = (dao.sheet.get("being") or {}).get("spiritual_body")
    # Each gift ends with the visible change in the Image, unlike the sign at birth.
    sign = BODIES[body]["gift"].rsplit(". ", 1)[-1] if body else ""
    face = spec["aspects"][aspects[0]]
    weight = weights(dao.sheet, dao.mechanics)
    majors = [key for key, n in weight[1:] if n == weight[1][1] and 4*n >= sum(v for _, v in weight)]
    materials = {dao.names[key]: face["material"] + " stitched with " + spec["aspects"][key.split(".")[-1]]["material"].lower()
                 for key in majors} or {"": face["material"]}
    for path in paths:
        pool = path_keys.POOLS[path]
        image = {**level, "break_divisor": spec["break_divisor"], "maximum_hp": level["hp"], "ac": spec["ac"], "cup_ft": spec["cup_ft"], "path": pool,
                 "sign": sign,
                 "surround": spec["aspects"][weight[1][0].split(".")[-1]]["material"] if len(weight) > 1 else "",
                 "aspects": aspects, "gesture": face["gesture"], "key": keys[path]}
        options = [{"label": name, "effects": [{"type": "state", "name": "Dao Image", "applies_to": "self",
                    "ends_if_unconscious": True, "duration": "until_end_of_scene",
                    "rule": {"dao_image": {**image, "material": material}}}]} for name, material in materials.items()]
        effects = options[0]["effects"] if len(options) == 1 else [
            {"type": "choose_effects", "name": "Which Major shapes your Image?", "count": 1, "options": options}]
        suffix = " (" + path_keys.path_name(path) + ")" if len(paths) > 1 else ""
        yield _ability(KEY+"unfold."+pool, "Unfold Dao Image"+suffix,
                       f"{face['material']}. Take {level['hp']} damage before your body is struck, but lose 1/{spec['break_divisor']} of your maximum HP if the Image breaks.",
                       activation={"economy": "bonus_action"}, cost=[[{"resource": pool, "amount": spec["cost"]}]],
                       use_limit="once_per_scene", same_use=KEY+"unfold", tags=["unfold"],
                       effects=effects)
    active = {"requires_state": "dao_image"}
    yield _ability(KEY+"dismiss", "Dismiss Dao Image", "Let the Image go at the start of your turn without losing HP.",
                   activation={**active, "button": True, "economy": "no_action"}, tags=["dismiss_image"], effects=[{"type": "dismiss_image"}])
    deed = {"activation": {**active, "economy": "action"}, "tags": ["image_deed"], "range": {"kind": "feet", "feet": reach}}
    damage = {"type": "damage", "applies_to": "target", "damage_types": dao.types, "dice": {"count": level["blow"], "sides": spec["sides"]}}
    for name, ability in (("hand", "str"), ("sweep", "dex")):
        save = {"type": "save", "deed": name, "ability": ability, "applies_to": "target" if name == "hand" else "enemies_in_area",
                "on_fail": [damage], "on_success": [{"type": "half_damage", "applies_to": "target"}], "marks": dao.marks}
        if name == "hand":
            yield _ability(KEY+name, "Bring down the hand", "Smash one enemy or structure and break the ground around it.",
                           **deed, target={"kind": "enemy"}, effects=[save, {**damage, "type": "object_damage", "deed": name}])
        else:
            yield _ability(KEY+name, "Sweep", "Strike every enemy in a path three squares wide. Peers take half damage.",
                           **deed, area={"shape": "line", "size_ft": reach, "width_ft": spec["sweep_ft"], "harmful_recipients": "hostile"},
                           effects=[save])
    yield _ability(KEY+"cup", "Cup the hands", "Shield allies within two squares of the chosen spot until your next turn.",
                   **deed, area={"shape": "sphere", "size_ft": spec["cup_ft"]}, effects=[{"type": "cup"}])


def weaker(engine, actor, row):
    from .source_authority import effective_level
    from .senses import perceives
    level = effective_level(engine, actor)
    return [a for a in engine.state.actors.values() if a.active and a.team_id != actor.team_id
            and level - effective_level(engine, a) >= row["gap"] and engine._distance_actor_to_actor(actor, a) <= row["reach_ft"]
            and perceives(engine, actor, a, sight_only=True)]


def presence(ctx, row):
    from . import typed_executor as te
    for foe in weaker(ctx.engine, ctx.actor, row):
        kneel = pick(ctx, foe, "Kneel for cover or stand and lose your Reaction?", {"kneel": "Kneel", "stand": "Stand"}) == "kneel"
        choice = {"type": "condition", "condition": "prone"} if kneel else {"type": "reaction_denied", "duration": "until_start_of_its_next_turn"}
        te.run_effects(replace(ctx, targets=[foe], target=foe), [{**choice, "applies_to": "target"}])
        if kneel:
            ctx.engine._apply_condition(foe, "condition:typed.kneeling", ctx.source, ctx.actor.entity_id, expires_on="END_OF_HOLDER_NEXT_TURN",
                data={"label": "Kneeling", "kneel": ctx.actor.entity_id, "since": len(ctx.engine.events)})


def out_of_areas(creature):
    return any((c.data.get("rule") or {}).get("out_of_areas") for c in creature.conditions.values())


def covered(engine, actor, target):
    """No area of this user's reaches the target: it kneels to them, or a friend's body is between (rule "out_of_areas")."""
    return out_of_areas(target) or any(c.data.get("kneel") == actor.entity_id and not any(
        e.actor_id == target.entity_id and e.event_type in ("INTENT_ACCEPTED", "MOVEMENT_COMMITTED")
        for e in engine.events[c.data["since"]:]) for c in target.conditions.values())


def allowed(engine, actor, candidate, action):
    if not action:
        return
    typed = action.parameters.get("typed") or {}
    tags = typed.get("tags") or ()
    image = standing(actor)
    if "unfold" in tags:
        return actor.action_available and not image
    if "presence" in tags:
        return bool(weaker(engine, actor, typed["effects"][0]))
    if "image_deed" in tags:
        return bool(image) and not actor.turn_flags.get("image_deed")
    if "dismiss_image" in tags:
        return bool(image) and actor.action_available and actor.bonus_action_available and actor.movement_remaining_ft == engine._effective_speed(actor)
    if image and (action.economy.value == "ACTION" or action.target_kind in ("HOSTILE_ENTITY", "OBJECT") or
                  any(row.get("type") in ("attack", "save", "damage") for row in typed.get("effects", ()))):
        return False


def dismiss(ctx, row):
    from .zones import sync_inside
    ctx.engine._remove_condition(ctx.actor, IMAGE, ctx.source)
    sync_inside(ctx.engine, ctx.source)


def begin(ctx):
    from .effect_eligibility import once_gate
    once_gate(ctx.engine, ctx.actor, "once_per_turn:dao_body", "turn", spend=True)
    ctx.actor.turn_flags["image_deed"] = True
    from .action_geometry import record_for
    from .granted_movement import resolve_path
    from .mythic import rules
    place = record_for(ctx.engine, ctx.actor)
    if place and place.get("walk"):
        resolve_path(ctx.engine, ctx.actor, [Position(**p) for p in place["walk"]], ctx.source,
                     feet=rules()["image"]["step_ft"], intent=ctx.intent, mode="walk", provokes=False)
    return standing(ctx.actor)


def origins(engine, actor, action):
    from . import zones, granted_movement, area_safety
    from .mythic import rules
    image = standing(actor)
    if not image:
        return []
    spec = rules()["image"]
    if image["path"] == "qi":
        return [{"id": z.zone_id, "label": z.trigger_profile["name"], "position": z.center.model_dump()}
                for z in zones.owned(engine, actor, spec["armament"]) if not area_safety.suppressed(z)]
    if image["path"] == "resonance" and action.parameters["typed"]["effects"][0]["type"] == "cup":
        return [{"id": a.entity_id, "label": a.display_name, "position": a.position.model_dump()}
                for a in engine.state.actors.values() if a.active and a.summon and a.summon["owner"] == actor.entity_id
                and a.summon["group"] in spec["spirits"] and engine._distance_actor_to_actor(actor, a) <= spec["spirit_ft"]]
    if image["path"] == "stamina":
        return [{"id": f"step:{p.x},{p.y}", "label": f"Step to {p.x},{p.y}", "position": p.model_dump(),
                 "walk": [q.model_dump() for q in path]} for p, (path, _, _) in granted_movement.routes(engine, actor, spec["step_ft"], "walk").items()]
    return []


def carry(ctx, image, at):
    if image["path"] != "chakra":
        return
    from . import wheel_moves, needle, targeting
    engine, actor = ctx.engine, ctx.actor
    if not (circuit := wheel_moves.rules(engine, actor)):
        return
    turn = engine.state.round_number
    open_moves = {k: v for k, v in circuit["moves"].items() if actor.turn_flags.get("once_per_round:typed."+k) != turn}
    options = {}
    for direction, start, end in [("Rising", actor.position, at), ("Falling", at, actor.position)]:
        for ally in engine.state.actors.values():
            if ally.active and ally is not actor and ally.team_id == actor.team_id and engine.grid.distance_cells(ally.position, start) == 1:
                for p in squares(engine.grid, end, 3):
                    if p != end and engine.grid.volume_legal(p, footprint=engine._footprint(ally), occupied_cells=engine._occupied_volumes_except(ally.entity_id)):
                        options[f"{direction}: {ally.display_name} to {p.x},{p.y}"] = ally, p
    if open_moves and options and (move := pick(ctx, actor, "Spend a Wheel Move?", {"stay": "Keep it", **open_moves})) != "stay":
        ally, dest = options[pick(ctx, actor, "Carry whom?", {k: k for k in options})]
        if targeting.asks_consent(engine, ctx.intent, ally, ctx.action.display_name, "Be carried?", prefer_accept=True, asker=actor):
            actor.turn_flags["once_per_round:typed."+move] = turn
            needle.step_to(engine, ally, dest, ctx.source)


def cup(ctx, row):
    from .action_geometry import record_for
    from .targeting import asks_consent
    image = begin(ctx)
    if image["path"] == "resonance" and (place := record_for(ctx.engine, ctx.actor)):
        spirit = ctx.engine.state.actors[place["id"]]
        if not asks_consent(ctx.engine, ctx.intent, spirit, ctx.action.display_name, "Offer your square?", prefer_accept=True, asker=ctx.actor):
            return
    carry(ctx, image, ctx.damage_cache["_checkpoint_aim"])
    cup = {"at": ctx.damage_cache["_checkpoint_aim"].model_dump(), "turn": ctx.actor.turns_started}
    update(ctx.engine, ctx.actor, {**image, "cup": cup}, ctx.source)


def sunder(ctx, row):
    from .objects import deal, target_cells
    amount, kind = ctx.damage_cache["blow"]
    near = [o for o in ctx.engine.state.objects.values() if not o.destroyed and o.current_hp
            and any(ctx.engine._distance_actor_to_cell(ctx.target, p) <= row["reach_ft"] for p in target_cells(ctx.engine, o))]
    from .action_geometry import point
    ray = ctx.engine.grid.ray_cells(point(ctx.engine, ctx.actor), ctx.target.position)
    cover = next((o for o in near if any((p.x, p.y) in ray for p in target_cells(ctx.engine, o))), None)
    others = {o.object_id: o for o in near if o is not cover}
    chosen = [cover] if cover else []
    if others:
        names = {k: f"{o.object_kind} at {o.position.x},{o.position.y}" for k, o in others.items()}
        chosen.append(others[pick(ctx, ctx.actor, "Break which structure?", names)])
    for obj in chosen:
        deal(ctx.engine, ctx.actor, obj, [(amount // row["divisor"], kind)], ctx.source)


def strike(ctx, row, subjects):
    from . import typed_executor as te, objects
    from .mythic import rules
    from .action_geometry import point
    from .terrain_patches import create_patch
    from .damage_cache import effect_cache_key
    from .source_authority import effective_level
    from .ability_checks import ability_modifier

    engine, actor, spec = ctx.engine, ctx.actor, rules()["image"]
    image = begin(ctx)
    origin = point(engine, actor)
    obj = ctx.damage_cache.get("_object")
    sweep = row["deed"] == "sweep"
    if sweep:
        aim, area = ctx.damage_cache["_checkpoint_aim"], ctx.typed["area"]
        inside = te._in_shape(engine, origin, aim, area)
        cells = sorted((p for p in squares(engine.grid, origin, 2 * image["reach_ft"] // engine.grid.square_size_ft + 1)
                        if inside(p) and p != origin), key=lambda p: engine.grid.distance_ft(origin, p))
        stop = next((p for p in cells if engine.grid.terrain_at(p, "BLOCKED")), None)
        if stop:
            from .effect_cover import section_at, WallSection
            cells = [p for p in cells if engine.grid.distance_ft(origin, p) <= engine.grid.distance_ft(origin, stop)]
            subjects = [a for a in subjects if engine._footprint_intersects(a, set(cells))]
            obj = objects.blocker_at(engine, stop)
            if not obj and (wall := section_at(engine, stop)):
                obj = WallSection(*wall)
    else:
        at = min(objects.target_cells(engine, obj), key=lambda p: engine.grid.distance_ft(origin, p)) if obj else ctx.target.position
        cells = squares(engine.grid, at, spec["hand_width"])
    if cells:
        carry(ctx, image, cells[-1] if sweep else at)
        create_patch(engine, owner_id=actor.entity_id, source=spec["ground"]["source"], center=cells[0] if sweep else at, radius_ft=0,
                     cells=cells, effect=spec["ground"], numbers=ctx.numbers)
    peer = lambda a: effective_level(engine, actor) - effective_level(engine, a) < spec["gap"]
    count = image["hand"] if not sweep and not obj and peer(ctx.target) else image["blow"]
    if not sweep and image["path"] == "stamina":
        count += spec["body_dice"]
    damage = row if row["type"] == "object_damage" else row["on_fail"][0]
    amount, kind = ctx.damage_cache["blow"] = te.damage_roll(ctx, {**damage, "dice": {**damage["dice"], "count": count}})
    if obj:
        ctx.damage_cache["_ordered_objects"] = True
        objects.deal(engine, actor, obj, [(amount, kind)], ctx.source)
    failures = []
    dc = 8 + ctx.numbers["pb"] + ability_modifier(actor, image["key"], engine=engine, numbers=ctx.numbers)
    with te.simultaneous(ctx, subjects):
        for target in subjects:
            n = amount // spec["peer_divisor"] if sweep and peer(target) else amount
            ctx.damage_cache[effect_cache_key(ctx.damage_cache, damage)] = (n, kind)
            te._save_each(ctx, {**row, "dc": dc}, [target], failures)
        if failures:
            failed = {f.target.entity_id: f for f in failures}
            marked = pick(ctx, actor, "Who receives your Marks?", {k: f.target.display_name for k, f in failed.items()}) if len(failed) > 1 else next(iter(failed))
            for key, inner in failed.items():
                gesture = spec["gestures"][image["gesture"]]
                if gesture.get("direction") == "perpendicular":
                    from .forced_movement_rules import perpendicular_step
                    p, end = inner.target.position, aim if sweep else at
                    gesture = {**gesture, "heading": perpendicular_step((origin.x, origin.y), (end.x, end.y), (p.x, p.y))}
                te.run_effects(inner, [*(row["marks"] if key == marked else []), gesture])
