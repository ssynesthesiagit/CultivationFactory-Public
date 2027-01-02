"""Three rounds at a Mythic gate. The saved map owns the plan, the fight journal owns the outcome."""
from copy import deepcopy
from pathlib import Path

from factory_authoring import aspect_dao
from rule_files import rule_json
from . import damage_context, life_state, objects, victory
from .gate2_runtime_models import ActionIntent, Position, TerminalKind
from .history_feed import note

DATA = rule_json(Path(__file__).with_name("rules") / "tribulation.json")
SOURCE = "system:tribulation"
DIRECTIONS = [(0, -1), (1, 0), (0, 1), (-1, 0)]


def plan(sheet, *, major=None):
    from .inner_land import judge
    layers = [{"aspect_id": judge(sheet)}] if "gun" in sheet else aspect_dao.sheet_dao(sheet)["layers"]
    def tests(layer):
        profile = aspect_dao.authority()["aspects"][layer["aspect_id"]]
        return [row["trigram"] for row in profile["testing_trigrams"]]
    first, second, third = tests(layers[0])
    if len(layers) > 1 and 4 * layers[1]["talents"] >= sum(row["talents"] for row in layers):
        tied = [row for row in layers[1:] if row["talents"] == layers[1]["talents"]]
        other = tests(next((row for row in tied if major in (row["aspect_id"], row["name"])), tied[0]))
        return [[first], [other[0]], [second, other[1]]]
    return [[first], [second], [third]]


def start(combat, *, project_ids, opponent_actor_ids=None, deed="victory", direction=0, major=None,
          light_dice=(), preparation=0, earned=False, guests=None, battlefield=None, **setup):
    """After the Required Deed, start the first fighter's trial. Pass Story's permanent dice as e.g. ['1d4']."""
    from .gate5_service import DEFAULT_FACTORY_ARENA, FACTORY_ACTOR_PREFIX
    aid = FACTORY_ACTOR_PREFIX + project_ids[0]
    sheet = (guests or {}).get(aid) or combat._factory_owner_sheet(project_ids[0])
    cl = sheet["identity"]["cultivation_level"]
    if str(cl) not in DATA["gates"] or ("gun" not in sheet and not aspect_dao.sheet_aspect_talents(sheet)):
        raise combat._error("COMBAT_UI_DATA_INVALID", "Choose a cultivator with a Dao at level 20, 25, 30, 35 or 39.",
                            subsystem="combat.factory", retry_safe=True, recommended_action="Put them first on Team 1.")
    if sheet.get("skip_tribulation") == cl:
        raise combat._error("COMBAT_UI_DATA_INVALID", "This Realm gate needs no tribulation.",
                            subsystem="combat.factory", retry_safe=True, recommended_action="Continue advancement at the table.")
    gate = DATA["gates"][str(cl)]
    eye = deepcopy(DATA["eye"])
    eye["identity"]["cultivation_level"] = cl
    eye["ability_scores_and_statistics"]["hit_points"] = {"maximum": gate["hp"]}
    eyes = [f"{FACTORY_ACTOR_PREFIX}heavens-eye-{i}" for i in range(max(gate["eyes"]))]
    field = battlefield or combat.factory_arena(setup.get("arena_id") or DEFAULT_FACTORY_ARENA)
    trial = dict(hero=aid, eyes=eyes, counts=gate["eyes"], deed=deed, direction=0 if deed == "victory" else direction, waves=plan(sheet, major=major),
                 dice=gate["dice"], saves=gate["saves"], dc=10 + 2 * (cl + 1), light=list(light_dice), preparation=preparation, earned=earned)
    if "gun" in sheet:
        from .inner_land import judge
        trial["judging_aspect"] = judge(sheet)
    from .fight_rules import _start as start_fight
    return start_fight(combat, fight_rules=["tribulation", *setup.pop("fight_rules", ())],
        project_ids=project_ids, opponent_actor_ids=[*(opponent_actor_ids or []), *eyes],
        guests={**(guests or {}), **dict.fromkeys(eyes, eye)}, battlefield={**field, "tribulation": trial}, **setup)


def outcome(engine):
    """Read once or repeatedly, without rolling again. None while the trial is open."""
    return next((e.payload["tribulation"] for e in reversed(engine.events) if "tribulation" in e.payload), None)


def hero(engine):
    return engine.state.actors[engine.trial["hero"]]


def approaches(engine, offset=0):
    trial = engine.trial
    index = engine.state.round_number + offset - 1
    at = Position.model_validate_json(engine.state.rules["deed"])
    lines = {}
    for i, aid in enumerate(trial["eyes"][:trial["counts"][index]]):
        x, y = DIRECTIONS[(trial["direction"] + index + i) % 4]
        lines[aid] = [Position(x=at.x + n*x, y=at.y + n*y) for n in range(7)
                      if engine.grid.in_bounds((at.x + n*x, at.y + n*y))]
    return lines


def wave(engine, offset=0):
    index = engine.state.round_number + offset - 1
    first, *rest = [DATA["trigrams"][key] for key in engine.trial["waves"][index]]
    return first, rest, engine.trial["dice"][index], engine.trial["saves"][index]


def view(engine, offset=0):
    first, rest, dice, dc = wave(engine, offset)
    name = " + ".join(row["name"] for row in [first, *rest])
    lines = approaches(engine, offset)
    count = f"{len(lines)} eye" + ("s" if len(lines) > 1 else "")
    return dict(round=engine.state.round_number + offset, deed=Position.model_validate_json(engine.state.rules["deed"]).model_dump(),
                eyes={aid: line[-1].model_dump() for aid, line in lines.items()},
                text=f'{DATA["waves"][engine.state.round_number + offset - 1]} · {name} · {count} · {first["save"]} {dc} · {dice}d10 {first["damage"].lower()}. '
                     "Break an eye or stand on its line to halve its share once.")


def appear(engine, offset=0):
    state, actor = engine.state, hero(engine)
    if not offset:
        state.rules["deed"] = actor.position.model_dump_json()
        order = state.initiative_order
        order[:] = [actor.entity_id, *(aid for aid in order if aid != actor.entity_id and aid not in engine.trial["eyes"])]
        state.current_actor_id = actor.entity_id
    lines = approaches(engine, offset)
    for aid in engine.trial["eyes"]:
        eye = state.actors[aid]
        eye.active = eye.action_available = eye.bonus_action_available = eye.reaction_available = False
        eye.movement_remaining_ft = 0
        if aid not in lines:
            engine._append_event("SUMMON_DISMISSED", SOURCE, actor_id=aid, payload={"owner": actor.entity_id, "reason": "Waiting for the next wave."})
    for aid, line in lines.items():
        eye = state.actors[aid]
        occupied = engine._occupied_volumes_except(aid)
        eye.position = next(p for cell in reversed(line) for z in range(21)
                            if engine.grid.volume_legal(p := Position(x=cell.x, y=cell.y, z=z), occupied_cells=occupied))
        eye.current_hp, eye.temporary_hp, eye.active = eye.maximum_hp, 0, True
        eye.conditions, eye.modifiers = {}, {}
        eye.reaction_available = True
        engine._append_event("SUMMON_APPEARED", SOURCE, actor_id=actor.entity_id, target_ids=(aid,),
                             payload={"position": eye.position.model_dump()})
        if eye.life_state:
            engine._set_life_state(eye, None, SOURCE)
        engine._apply_condition(eye, "condition:typed.stationary", SOURCE, aid, expires_on=None,
            data={"flight_suspended":1, "rule":{"condition_immunities":["forced_movement"], "no_teleport":True, "no_reactions":True}})
    note(engine, SOURCE, actor, view(engine, offset)["text"])


def intercepted(line, at):
    return any((p.x, p.y) == (at.x, at.y) for p in line[1:-1])


def _hurt(engine, actor, damage, kind):
    intent = ActionIntent(intent_id=SOURCE, decision_id=SOURCE, candidate_id=SOURCE, actor_id=actor.entity_id,
                          state_version=engine.state.state_version, target_ids=(actor.entity_id,))
    with damage_context.delivering(engine, SOURCE, hazard="tribulation"):
        engine._commit_damage(actor, damage, kind, SOURCE, actor.entity_id, intent, reaction_depth=0,
                              source_flags=("nonrecursive_transfer",))


def _clear(engine, actor):
    mode = None
    for key, condition in list(actor.conditions.items()):
        if condition.source_definition_id != SOURCE:
            continue
        rule = condition.data.get("rule", {})
        mode = rule.get("next_save", mode)
        engine._remove_condition_instance(actor, key, SOURCE)
        if rule.get("burn"):
            _hurt(engine, actor, rule["burn"] * actor.proficiency_bonus, "FIRE")
    return mode


def _effects(engine, actor, rows, passed):
    from .condition_tone import BENEFICIAL, tone
    for row in rows[:1] if passed else rows:
        for name, rule in row.get("pass" if passed else "fail", {}).items():
            if rule.get("strip"):
                for buff in reversed(list(actor.conditions.values())):
                    if "mythic." not in buff.source_definition_id and tone(buff.condition_id, data=buff.data, source_is_ally=buff.source_actor_id == actor.entity_id) == BENEFICIAL:
                        engine._remove_condition_instance(actor, buff.instance_id, SOURCE)
                        break
            engine._apply_condition(actor, "condition:typed." + name, SOURCE, actor.entity_id, expires_on=None,
                                    data={"label":name.title(), "rule":rule, "ends_with_scene":1})


def standing(actor):
    return victory.can_act(actor) and not life_state.is_dead(actor)


def defeat(engine, settle=False):
    actor = hero(engine)
    if standing(actor):
        return None
    dead = not actor.active or life_state.is_dead(actor)
    if settle and not dead:
        from .typed_executor import add
        add(engine, actor, 3, SOURCE)
        if actor.life_state == "DYING":
            life_state.stabilize(engine, actor, SOURCE)
    text = f"{actor.display_name} died in the storm." if dead else f"{actor.display_name} fell unconscious and suffered three levels of Exhaustion and a Hidden Injury."
    if settle:
        note(engine, SOURCE, actor, text, tribulation=dict(survived=False, dead=dead, ascended=False,
         exhaustion=0 if dead else 3, hidden_injury=not dead, half_ap=True))
    return TerminalKind.VICTORY, "team:opponents", text


def _check(engine, actor):
    from .gate2_engine import _roll
    from .ability_checks import key_modifier
    from .typed_executor import CP_POOLS
    trial = engine.trial
    bonus = actor.proficiency_bonus + key_modifier(engine, actor) + trial["preparation"]
    bonus += sum(_roll(engine, actor.entity_id, dice, "Enlightenment") for dice in trial["light"])
    roll = engine.roller.d20(modifier=bonus, actor_id=actor.entity_id, reason="Breakthrough")
    engine._record_roll(roll)
    passed = roll.total >= trial["dc"]
    engine._append_event("CHECK_ROLLED", SOURCE, actor_id=actor.entity_id,
                         payload={**roll.model_dump(mode="json"), "dc":trial["dc"], "success":passed})
    if passed:
        before, actor.current_hp = actor.current_hp, actor.maximum_hp
        engine._append_event("HIT_POINTS_SET", SOURCE, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                             payload={"before": before, "after": actor.current_hp, "reason": "Ascension restores full health."})
        if actor.life_state:
            engine._set_life_state(actor, None, SOURCE)
        for pool, amount in actor.resource_maximums.items():
            if pool in CP_POOLS and amount > actor.resources[pool]:
                engine._gain_resource(actor, pool, amount - actor.resources[pool], SOURCE)
    text = f'Breakthrough {roll.total} against {trial["dc"]}. ' + ("You ascend." if passed else "You survived, but your Dao Shadow takes hold.")
    note(engine, SOURCE, actor, text, tribulation=dict(survived=True, ascended=passed, total=roll.total, dc=trial["dc"],
         half_ap=not passed, shadow=not passed, judging_aspect=trial.get("judging_aspect"), enlightenment="1d10" if not passed and not trial["earned"] else None))
    engine._end_match(TerminalKind.VICTORY, actor.team_id, text)


def strike(engine):
    from .gate2_engine import _roll
    state, actor = engine.state, hero(engine)
    first, rest, dice, dc = wave(engine)
    lines = approaches(engine)
    broken = {aid for aid in lines if not state.actors[aid].current_hp}
    caught = {aid for aid, line in lines.items() if intercepted(line, actor.position)}
    for aid, line in lines.items():
        if aid in broken:
            continue
        eye = state.actors[aid]
        for cell in reversed(line):
            if aid in caught and (cell.x, cell.y) == (actor.position.x, actor.position.y):
                break
            if obj := objects.blocker_at(engine, cell):
                objects.deal(engine, eye, obj, [(obj.current_hp, "FORCE")], SOURCE)
                break
    mode = _clear(engine, actor)
    if state.terminal_result:
        return True
    with damage_context.delivering(engine, SOURCE, hazard="tribulation"):
        engine._roll_save(actor, first["save"], dc, SOURCE, mode)
    passed = next(e.payload["success"] for e in reversed(engine.events) if e.event_type == "SAVE_ROLLED" and e.source_definition_id == SOURCE)
    roll = _roll(engine, actor.entity_id, f"{dice}d10", first["name"])
    halves = 2 * len(lines)
    amount = roll * (halves - len(broken | caught)) // halves // (2 if passed else 1)
    note(engine, SOURCE, actor, f'{first["name"]} strikes for {amount} {first["damage"].lower()}.',
         broken=sorted(broken), intercepted=sorted(caught), roll=roll, amount=amount)
    _hurt(engine, actor, amount, first["damage"])
    if state.terminal_result:
        return True
    _effects(engine, actor, [first, *rest], passed)
    if state.round_number == 3:
        _check(engine, actor)
        return True
    appear(engine, 1)
    return False


def tactics(engine, actor, candidates):
    """Each intact line can save half its share once. Compare that with healing and the risk of moving."""
    eyes = set(engine.trial["eyes"])
    other = [c for c in candidates if eyes.isdisjoint(c.target_ids)]
    if actor.entity_id != engine.trial["hero"]:
        return other
    lines = approaches(engine)
    share = wave(engine)[2] * 5.5 / (2 * len(lines))
    exposed = {aid: engine.state.actors[aid].current_hp for aid, line in lines.items()
               if engine.state.actors[aid].current_hp and not intercepted(line, actor.position)}
    holding = any(engine.state.actors[aid].current_hp and aid not in exposed for aid in lines)

    def value(c):
        facts = c.metadata
        if c.kind == "MOVE" and not holding and any(intercepted(lines[aid], c.destination) for aid in exposed):
            danger = facts.get("hazard_exposure") or facts.get("zone_hazard_exposure")
            return share - actor.maximum_hp * (len(facts.get("reaction_exposure", ())) / 8 + (.2 if danger else 0))
        damage = facts.get("expected_damage") or 0
        return share * sum(min(1, damage / exposed[aid]) for aid in c.target_ids if aid in exposed) + sum(
            row["healing_hp"] + row["temporary_hp"] for row in facts.get("useful_recovery", ()) if row["target_id"] == actor.entity_id)

    best = max(candidates, key=lambda c: (value(c), c.kind == "MOVE", -c.movement_cost_ft))
    if value(best) > 0:
        return [best]
    return [c for c in other if c.kind != "MOVE"]
