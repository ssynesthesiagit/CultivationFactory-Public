"""Abilities bound to individual living sources. Their current state belongs to the fight."""
from collections import Counter
from copy import deepcopy
import re

import path_keys
from . import effect_eligibility
from .gate2_runtime_models import EconomyKind
from .read_queries import pure
from .stuck import paid
from .typed_amounts import by_cl
from .wheel_moves import fill_form, gu_values, rank_values

PATH = path_keys.BY_SHORT_NAME["Gu"]
INDEX = path_keys.PATHS[PATH]["index"]
GRADES = INDEX["grades"]
POOL = path_keys.CORE_IDS[path_keys.POOLS[PATH]]
AWAKE = "condition:typed.awake."
DEAD = "condition:typed.spent."
OVERFLOW = "once_per_round:fact.overflow"


def band(table, level):
    return max((int(at), value) for at, value in table.items() if int(at) <= level)[1]


def highest(cl):
    return max((level, name) for name, level in GRADES.items() if level <= cl)[1]


def depth(roll=10):
    return next(name for low, high, name, _ in INDEX["depths"] if low <= roll <= high)


def active_sheet(sheet, mechanics):
    """Pour It Out is a projection. No saved attainment or learned art is removed."""
    paths = sheet["path_and_subpath"]
    if not any(row.get("status") == "ASLEEP" for row in paths["paths"]):
        return sheet
    sheet = deepcopy(sheet)
    paths, identity = sheet["path_and_subpath"], sheet["identity"]
    active = [row for row in paths["paths"] if row.get("status") != "ASLEEP"]
    key = path_keys.sheet_key(sheet, PATH)
    identity.update(path_id=PATH, path_ids=[PATH], paths=active, path="Gu", key_ability=key, path_levels={PATH: identity["path_levels"][PATH]})
    paths.update(path_record_id=PATH, path_record_ids=[PATH], paths=active,
                 subpaths=[row for row in paths.get("subpaths", ()) if row["owning_path_id"] == PATH])
    paths.pop("wheels", None)
    paths["subpath_record_ids"] = [k for k in paths.get("subpath_record_ids", ()) if k.startswith("tianxia.subpath.gu.")]
    paths["subpath_record_id"] = next(iter(paths["subpath_record_ids"]), None)
    paths.pop("tradition_record_id", None)
    sheet["forged_techniques"] = []
    sheet["immortal_arts"] = []
    for field in ("path_feature_record_ids", "source_granted_subpath_feature_record_ids"):
        paths[field] = [i for i in paths.get(field, ()) if i.startswith((PATH + ".", "tianxia.subpath.gu."))]
    arts = sheet["aspects_and_talents"]
    arts.update(aspect_record_ids=[], automatic_aspect_component_record_ids=[], background_talent_record_id=None,
                learned_talent_record_ids=[i for i in arts["learned_talent_record_ids"] if mechanics.get(i, {}).get("family")])
    stats = sheet["ability_scores_and_statistics"]
    pool = next(row for row in stats["primary_resource"]["definitions"] if row["name"] == "Nectar")
    stats["primary_resource"] = {"name": pool["name"], "maximum": pool["max"], "definitions": [pool]}
    return sheet


def part_rolls(first_level, grade):
    """One roll at the kind's first grade and one more for every grade gained."""
    return sum(first_level <= level <= GRADES[grade] for level in GRADES.values())


def more_dice(value, times):
    """That many times the dice everywhere in a record or a compiled call."""
    from .factory_compiler import _every_row
    value = deepcopy(value)
    for row in _every_row(value):
        if "count" in (row.get("dice") or {}):
            row["dice"]["count"] = int(times * row["dice"]["count"])
    return value


def grown_count(count, grades):
    """Half again as many dice for each grade, rounded up."""
    return count - (-count * grades // 2)


def grow(row, grades):
    """A lesson in the mouth of a Gu that many grades above the lesson's own."""
    from .factory_compiler import _every_row
    row = deepcopy(row)
    for effect in _every_row(row["effects"]) if "offered_as" not in row else ():
        if isinstance((effect.get("dice") or {}).get("count"), int):
            effect["dice"]["count"] = grown_count(effect["dice"]["count"], grades)
    return row


def compile_stock(sheet, ids, mechanics, numbers, mods, by_source, kinds):
    """Scale each base separately. Knowledge stays on the keeper, even for a lost source."""
    from .factory_compiler import _every_row
    from .table_advance import path_levels
    from .spiritual_bodies import BODIES
    kin = BODIES.get(sheet.get("being", {}).get("spiritual_body"), {}).get("kin")
    nest = sheet.get("creature", {}).get("infestation")
    level = nest["level"] if nest else min(numbers["cl"], path_levels(sheet)[PATH])
    key = sheet["identity"]["key_ability"] if nest else path_keys.sheet_key(sheet, PATH)
    attack = numbers["pb"] + mods[key]
    stats = {**numbers, "key_mod": mods[key], "cl": level, "attack_bonus": attack, "save_dc": 8 + attack}
    learned = set(ids)
    ids[:] = [i for i in ids if mechanics.get(i, {}).get("aspect_id") not in kinds]
    rules, stock = {"pb": numbers["pb"], "level": level, "overflow": bool(kin)}, {}
    from character_creation.feature_choices import picked
    for source in ids:
        row = mechanics.get(source, {})
        if kin and row.get("kind") == "spiritual_body":
            by_source[source] = stats
        if row.get("path_id") == PATH or row.get("subpath_id", "").startswith("tianxia.subpath.gu.") or row.get("stock_rule"):
            by_source[source] = stats
            mechanics[source] = fill_form(row, {"$key": key, "$pb": numbers["pb"], "$key_mod": mods[key], **gu_values(level)})
            rules.update(mechanics[source].get("stock_rule", {}))
            if row.get("stock_rule", {}).get("chosen_resistance"):
                mechanics[source]["blocks"][0]["damage_types"].append(sheet["path_and_subpath"].get("resistance", "fire"))
            if choices := row.get("choose_crown"):
                benefit = choices[picked(sheet, source)]
                rules.update(benefit.get("stock_rule", {}))
                if "activation" in benefit:
                    mechanics[source] = {**mechanics[source], **benefit, "use_limit": "twice per scene" if level >= 17 else "once per scene"}
    if rules.get("gaps"):
        for source in ids:
            for effect in mechanics.get(source, {}).get("effects", ()):
                if effect["type"] == "zone" and effect.get("name") in rules["call_area"]:
                    effect["spreads"] = True
                    effect["triggers"].append({"on": ["leave"], "who": "enemy", "effects": [{"type": "cloud_exit", "applies_to": "target"}]})
    if rules.get("both_burn"):
        rules["proxy_rank"] = sorted(GRADES.values()).index(GRADES[highest(level)])
    if rules.get("unarmored"):
        rules["ac"] = 10 + attack
    ties = Counter(mechanics[k]["family"] for k in learned if mechanics.get(k, {}).get("family"))
    from . import inner_land
    land = inner_land.opened(sheet)
    grain = {}
    if land:
        rules["land"] = land
        grain = land["grain"]
        kinds = {**kinds, **inner_land.UNDYING}
        for name in land["undying"]:
            mechanics[name] = inner_land.call(name, level, grain)
        for gift in inner_land.gifts(land, level, numbers["pb"]):
            source = gift["mechanic_id"]
            mechanics[source] = gift
            ids.append(source)
            by_source[source] = stats
        for source in ids:
            if any(e["type"] == "exchange_stock" for e in mechanics.get(source, {}).get("effects", [])):
                mechanics[source] = {**mechanics[source], "cost": []}
    left = band(INDEX["places"], level) + sheet.get("places", 0)
    from .status_text import plain, printed_rules
    words = printed_rules()
    for i, entry in enumerate(inner_land.stock(sheet["gu"], land)):
        if entry.get("aspect"):
            from .borrowed_abilities import talent_level
            aspect = entry["aspect"]
            base = entry.get("base") or next(k for k, r in mechanics.items()
                    if r.get("aspect_id") == aspect and r.get("kind") == "base_ability")
            carried = [t for t in entry.get("talents", ())[:5] if talent_level(mechanics[t]) <= level]
            kind = {"base": base, "lessons": carried, "name": mechanics[base]["name"], "manner": "Called", "family": aspect}
            entry = {**entry, "kind": aspect}
        else:
            kind = kinds[entry["kind"]]
        grade = highest(level) if entry["heart"] else entry["grade"]
        if GRADES[grade] > level:
            continue
        slot = str(i)
        exempt = entry["heart"] or entry.get("unique") or kind["manner"] == "Grown in"
        awake = bool(nest) or exempt or entry["awake"] and left > 0
        left -= int(awake and not exempt)
        rank = sorted(GRADES.values()).index(GRADES[grade]) + 1
        item = stock[slot] = {**entry, "grade": grade, "rank": rank, "awake": awake, "exempt": exempt,
                              "placed": kind["manner"] == "Set out", "spent": kind["manner"] == "Spent", "label": f"{kind['name']} ({grade}, {entry['temper']})", "family": kind["family"], "base": kind["base"]}
        if item.get("undying"):
            item.update(rank=5, spent=False)
        if item.get("unique"):
            item["label"] = kind["name"]
        strength = grain.get(kind["family"], 0)
        benefits = sum(ties[kind["family"]] >= n for n in rules.get("family", ()))
        if benefits:
            item["cheaper"] = True
        lessons = [entry["lesson"]] if nest else [k for k in kind["lessons"] if k in learned]
        if entry.get("aspect"):
            lessons = carried
        times = rules.get("heart_dice_percent", 100) / 100 if entry["heart"] else 1
        for source in [kind["base"], *lessons]:
            row = mechanics[source]
            if entry.get("aspect"):
                row = fill_form(row, {"cp": "nectar", "qi": "nectar"})
            elif row["grade"] > GRADES[grade]:
                continue
            grown = 0 if nest or source == kind["base"] or item.get("undying") or entry.get("aspect") else rank + (kin == kind["family"]) - part_rolls(1, next(g for g, n in GRADES.items() if n == row["grade"]))
            if grown:  # dice printed per grade, or taken from the base call, have grown already
                row = grow(row, grown)
            record = fill_form(row, {**rank_values(rank), "$key": key, "$pb": numbers["pb"]})
            record["effects"] = more_dice(record["effects"], times)
            if "worn" in record:
                item.setdefault("worn", {}).update(record["worn"])
                continue
            if record["activation"]["economy"] == "passive" and not entry.get("aspect"):
                continue
            if nest:
                record["cost"] = []
                if source != kind["base"] or not any(e["type"] == "attack" for e in record["effects"]):
                    record["use_limit"] = "once per scene"
                if not nest["free"] and record["activation"]["economy"] == "action":
                    record["activation"]["economy"] = "bonus_action"
            if rules.get("long_fence") and item["placed"]:
                for field, size in (("range", "feet"), ("area", "size_ft")):
                    if size in record.get(field, {}):
                        record[field][size] += min(30, record[field][size])
                for eff in record["effects"]:
                    if eff["type"] == "zone" and rules.get("fence_step"):
                        eff.setdefault("triggers", []).append({"on": ["enter"], "first_entrant": True, "who": "enemy",
                            "effects": [{"type": "fence_step", "distance_ft": rules["fence_step"]}]})
            if rules.get("ignore"):
                record["effects"].append({"type": "ignore_resistance", "damage_types": rules["ignore"],
                                          "immunity_as_resistance": bool(rules.get("poison_ledger"))})
            if rules.get("healing_bonus"):
                for effect in _every_row(record["effects"]):
                    if effect.get("type") == "healing":
                        effect["purify"] = mods[key]
            if rules.get("poison_ledger"):
                for effect in record["effects"]:
                    if effect["type"] == "save":
                        effect["on_fail"].append({"type":"reaction_denied","applies_to":"target","duration":"until_end_of_its_next_turn"})
            if item.get("undying") and item["heart"]:
                record["cost"] = []
            if strength >= 36:
                from .factory_compiler import _DAMAGE_TYPES
                record["effects"].append({"type": "ignore_resistance", "damage_types": list(_DAMAGE_TYPES), "immunity_as_resistance": True, "immunity_only": True})
            mid = f"{source}@{slot}"
            if source in words and not entry.get("aspect"):  # the button tells this call alone, with the dice this Gu rolls
                told = at_grade(words[source].partition("\n")[2], row["grade"], grade, grown)
                record["text"] = re.sub(r"\b\d+(?=d\d+)", lambda n: str(int(times * int(n[0]))), plain(told))
            mechanics[mid] = {**record, "mechanic_id": mid, "path_id": PATH, "stock": slot}
            ids.append(mid)
            if benefits >= 2:
                from .factory_compiler import _DAMAGE_TYPES
                record["effects"].append({"type": "ignore_resistance", "damage_types": list(_DAMAGE_TYPES)})
            by_source[mid] = {**stats, "save_dc": stats["save_dc"] + int(benefits == 3) + int(strength >= 20)}
    if nest:
        return {"block": "living_sources", "feature_id": PATH, "stock": stock, "instinct": nest["free"]}
    from .immortal import art_slots
    _, extra = art_slots(sheet)
    for n, move in enumerate(sheet["path_and_subpath"].get("joined_moves", ())[:numbers["pb"] + extra + sheet.get("joined_moves", 0)]):
        supporters = [str(i) for i in move["supporters"]]
        slots = [str(move["lead"]), *supporters]
        lead = f"{move['call']}@{slots[0]}"
        if lead not in ids or not all(i in stock for i in slots) or not rules.get("supporters"):
            continue
        if not 1 <= len(supporters) <= band(rules["supporters"], level) or len({stock[i]["kind"] for i in slots}) != len(slots):
            continue
        record = deepcopy(mechanics[lead])
        record.pop("text", None)  # a joined move is told by what it does
        if record["activation"]["economy"] != "action":
            continue
        price = sum(part["amount"] for way in record["cost"] for part in way) + sum(1 + (stock[i]["rank"] > 2) for i in supporters)
        rare = [i for i in supporters if stock[i].get("undying")]
        if rare or stock[slots[0]].get("undying"):
            from .mythic import realm
            if not stock[slots[0]].get("undying") or len(rare) >= realm(level):
                continue
            price = sum(part["amount"] for way in record["cost"] for part in way) + len(rare)
        else:
            record["effects"] = more_dice(record["effects"], 1 + len(supporters) / 2)
        save = next((e for e in record["effects"] if e["type"] == "save"), None)
        parts = []
        for i in supporters:
            kind = kinds[stock[i]["kind"]]
            rolls = 1 if stock[i].get("unique") else part_rolls(mechanics[kind["base"]]["grade"], stock[i]["grade"])
            effects = more_dice(kind["part"], rolls * (rules.get("heart_dice_percent", 100) / 100 if stock[slots[0]]["heart"] else 1))
            for part in effects:
                if save and part["type"] == "save":
                    for outcome in ("on_fail", "on_success"):
                        save[outcome].extend(part[outcome])
                else:
                    parts.append(part)
        mid = f"{lead}.join{n}"
        mechanics[mid] = {**record, "name": move["name"], "mechanic_id": mid, "joined": slots, "parts": parts, "use_limit": "once per scene",
                          "extra_dice": len(rare) * 6, "cost": [[{"resource": "honey" if stock[slots[0]].get("undying") else "nectar", "amount": price}]] if price else []}
        ids.append(mid)
        by_source[mid] = by_source[lead]
    return {"block": "living_sources", "feature_id": PATH, "stock": stock, **rules}


def buttons(actions, mechanics, roster, info, resources):
    from .effect_eligibility import toggle_actions
    from .factory_compiler import _use_counter
    for action in actions:
        typed = action.parameters.get("typed") or {}
        row = mechanics.get(typed.get("source"), {})
        if "stock" in row:
            action.parameters["stock"] = row["stock"]
            typed["own_card_text"] = True  # the record's card would show every grade at once
            if any(e["type"] == "bind_pair" for e in row["effects"]):
                action.parameters["pair"] = True
            if row.get("drain_fraction"):
                action.parameters["drain_fraction"] = row["drain_fraction"]
            if row.get("joined"):
                action.parameters["extra_dice"] = row["extra_dice"]
                from .factory_compiler import _zone_spec
                action.parameters["joined"] = row["joined"]
                parts = action.parameters["parts"] = deepcopy(row["parts"])
                for part in parts:
                    if part["type"] == "zone":
                        part.setdefault("area", {"shape": "cube", "size_ft": 5})
                        for trigger in part.get("triggers", ()):
                            trigger["first_entrant"] = True
                        detached = {**typed, "effects": [part], "duration": {"kind": "instant"}}
                        part["zone_spec"] = _zone_spec(action.model_copy(update={"parameters": {"typed": detached}}), row, {})
        elif any(e.get("type") == "transfer_pool" for e in typed.get("effects", ())):
            action.parameters["transfer_pool"] = True
        elif any(e.get("type") == "exchange_stock" for e in typed.get("effects", ())):
            action.parameters["exchange_stock"] = True
    for slot, item in roster["stock"].items():
        if item.get("undying"):
            continue
        if item["heart"] and roster.get("free"):
            resources.append(_use_counter("resource:uses.free_heart_call@" + slot, 1))
        ways = {"Nectar": "Pay the printed Nectar."}
        if "land" in roster:
            ways["Honey"] = "Pay 1 Honey in place of the Nectar. Once per turn the call gains the force of your Grain."
        if roster.get("sacrifice") and not item["heart"]:
            ways[roster["sacrifice"]] = "Pay no Nectar, and the call rolls twice as many dice. The Gu dies."
        if roster.get("blood_price"):
            ways["Blood"] = f"Pay {roster['blood_price']} Hit Points for each Nectar."
        if roster.get("overflow"):
            ways["Overflow"] = "Pay the Nectar twice. The call rolls half again as many dice."
        if len(ways) > 1:
            item["menu"] = f"call.{info['short']}.{slot}"
            actions.extend(toggle_actions(info, PATH, {"id": item["menu"], "name": item["label"], "count": 1,
                                                       "options": list(ways), "words": ways}, carry=True))


def rules_for(engine, actor):
    return next((row for row in engine.typed_passive_rows.get(actor.entity_id, ()) if row["block"] == "living_sources"), {})


def at_grade(words, own, grade, grown=0):
    """The book lists dice and distances in grade order, starting at the call's own grade; dice it gives once grow."""
    index = max(0, part_rolls(own, grade) - 1)
    return re.sub(r"\d+(?:d\d+)?(?: / \d+(?:d\d+)?)+|\b\d+(?=d\d+)", lambda match: match[0].split(" / ")[index] if "/" in match[0]
                  else str(grown_count(int(match[0]), grown)), words)


def shells(engine, actor):
    rules = rules_for(engine, actor)
    return rules["pb"] * (1 + bool(rules.get("perfected"))) if rules.get("shells") else 0


def price(engine, actor, rules, slot, costs, *, follow=False, joined=False, honey=False, burn=False):
    from .effect_eligibility import picks
    item = rules["stock"][slot]
    free = tuple(cost for cost in costs if cost[0] != POOL)
    if joined:
        if rules["level"] == 40 and item.get("undying") and not actor.turn_flags.get("land_round_joined"):
            from .inner_land import HONEY
            costs = tuple(pair for pair in costs if pair[0] != HONEY)
        return costs, False, 0
    option = picks(engine, actor, item["menu"])[0] if "menu" in item else None
    if honey or option == "Honey":
        from .inner_land import HONEY
        return (*free, (HONEY, 1)), False, 0
    if burn or option and option == rules.get("sacrifice"):
        return free, True, 0
    if follow and item["rank"] <= rules.get("free_follow", 0):
        return free, False, 0
    heart = "resource:uses.free_heart_call@" + slot
    if costs != free and actor.resources.get(heart):
        return (*free, (heart, 1)), False, 0
    if option == "Blood":
        return free, False, rules["blood_price"] * sum(n for pool, n in costs if pool == POOL)
    return costs, False, 0


def offer(engine, actor, action):
    """Project the current call from the same catalog entry for both offer and payment."""
    p, flags = action.parameters, actor.turn_flags
    slot = p["stock"]
    rules = rules_for(engine, actor)
    stock = rules["stock"]
    lead = flags.get("lead_call", ())
    economy, label, step = action.economy, action.display_name, 1
    used = flags.get("typed_once_turn:instinct", ())
    if len(used) < rules.get("instinct", 0) and slot not in used:
        economy, label = EconomyKind.NONE, label + " · Instinct"
        p = {**p, "instinct": rules["instinct"]}
    elif (rules.get("first_light") and engine.state.round_number == 1 and not flags.get("once_per_turn:first_light")
          and not p.get("expected_damage") and p["typed"]["duration"]["kind"] != "instant" and not p.get("joined")):
        economy, label = EconomyKind.NONE, "First Light · " + label
        p = {**p, "first_light": True}
    elif lead and slot not in lead and not p.get("joined") and not stock[slot].get("undying"):
        gap = (rules["proxy_rank"] if lead[0] is None else stock[lead[0]]["rank"]) - stock[slot]["rank"]
        if len(lead) == 1 and gap >= rules.get("second", 9) and economy == EconomyKind.ACTION:
            economy, label, step = EconomyKind.BONUS_ACTION, "Second Call · " + label, 2
        elif len(lead) == 2 and gap >= 2 and rules.get("third") and flags.get("once_per_round:third") != engine.state.round_number:
            economy, label, step = EconomyKind.NONE, "Third Call · " + label, 3
    if economy == EconomyKind.ACTION and flags.get("once_per_turn:extra_action") in p:
        economy = EconomyKind.NONE
        p = {**p, "extra_action": True}
    from .effect_eligibility import picks
    from .inner_land import HONEY, grain_floor
    from .needle import ai_controlled
    damage = p.get("expected_damage") or 0
    floor = grain_floor(engine, actor, rules, stock[slot]) * 11 // 2 if damage and "land" in rules else 0
    honey = (floor > damage and not stock[slot].get("undying") and actor.resources.get(HONEY)
             and ai_controlled(engine, actor))
    # The computer gives up a source for good only when its own life is at stake.
    last = (damage and rules.get("sacrifice") and not (stock[slot]["heart"] or p.get("joined") or flags.get("once_per_turn:sacrifice"))
            and 2 * actor.current_hp <= actor.maximum_hp and ai_controlled(engine, actor))
    costs, burn, blood = price(engine, actor, rules, slot, action.costs, follow=step > 1, joined=p.get("joined"), honey=honey, burn=last)
    honeyed = stock[slot].get("undying") or any(k == HONEY for k, _ in costs)
    if honeyed and floor > damage:
        p = {**p, "expected_damage": floor}
    elif burn:
        p = {**p, "expected_damage": 2 * damage}
    printed = sum(n for pool, n in action.costs if pool == POOL)
    total = printed + sum(n for pool, n in costs if pool == POOL)
    spill = (rules.get("overflow") and printed and not (burn or honeyed or p.get("joined")) and total <= actor.resources[POOL]
             and flags.get(OVERFLOW) != engine.state.round_number
             and ("Overflow" in picks(engine, actor, stock[slot]["menu"]) or damage and ai_controlled(engine, actor)))
    if spill:
        costs = (*(cost for cost in costs if cost[0] != POOL), (POOL, total))
        p = {**p, "expected_damage": damage * 3 // 2}
    if economy == action.economy and costs == action.costs and not burn and not honeyed:
        return action
    typed = more_dice(p["typed"], 2 if burn else 1.5) if burn or spill else p["typed"]
    if honeyed:
        typed = {**typed, "honeyed": True}
        if not stock[slot].get("undying"):
            label += " · Honey"
    if spill:
        label += " · Overflow"
        typed = {**typed, "overflow": True}
    if burn:
        label += " · " + rules["sacrifice"]
        typed = {**typed, "sacrifice": True}
    elif blood:
        label += f" · {blood} HP"
        typed = {**typed, "effects": [{"type": "hp_cost", "amount": blood, "applies_to": "self", "unreducible": True, "leaves": 1}, *typed["effects"]]}
    elif any(k.startswith("resource:uses.free_heart_call@") for k, _ in costs):
        label += " · Heart"
    return action.model_copy(update={"display_name": label, "costs": costs, "economy": economy,
        "parameters": {**p, "typed": typed, "blood": blood, "step": step, "free_primary": economy == EconomyKind.NONE}})


def followups(engine, actor, actions, offered):
    """Which available attacks can follow an Action without taking another Action?"""
    if not actor.action_available or not actor.bonus_action_available:
        return
    rules = rules_for(engine, actor)
    if not rules.get("second"):
        return
    ranks, strikes = {}, {}
    for aid in sorted(offered):
        if aid not in actions or actions[aid]["economy"] != "ACTION":
            continue
        params = engine.action_catalog[aid].parameters
        if "stock" not in params:
            continue
        item = rules["stock"][params["stock"]]
        ranks[aid] = item["rank"]
        if actions[aid]["attack"] and not item.get("undying") and not params.get("joined"):
            strikes[aid] = item["rank"]
    for aid, rank in ranks.items():
        if moves := [key for key, other in strikes.items() if other < rank]:
            actions[aid]["followups"] = moves


def roster(engine, actor):
    return rules_for(engine, actor).get("stock", {})


def origins(engine, actor):
    from .action_geometry import _area_origin
    from .zones import owned
    rules = rules_for(engine, actor)
    if not rules.get("origin_ft"):
        return
    land = rules.get("land", {})
    if land and ("My Hands Are Everywhere" in land["laws"] or rules["level"] == 40):
        for zone in owned(engine, actor, "Closed Valley"):
            yield _area_origin(zone, None, anywhere=True)
    if rules.get("cloud_origins"):
        for zone in owned(engine, actor, rules["call_area"]):
            if rules.get("gaps"):
                yield _area_origin(zone, None, anywhere=True)
                continue
            for cell in zone.affected_cells:
                if cell != actor.position:
                    yield {"id": zone.zone_id, "label": f"{zone.trigger_profile['name']} at {cell.x},{cell.y}",
                           "position": cell.model_dump()}
    if actor.turn_flags.get("once_per_turn:origin"):
        return
    for zone in engine.state.zones.values():
        if zone.active and zone.owner_id == actor.entity_id and (made := engine.action_catalog.get(zone.source_definition_id)):
            slot = made.parameters.get("stock")
            if slot and rules["stock"][slot]["placed"] and engine._has_condition(actor, AWAKE + slot):
                yield {**_area_origin(zone, None), "remote_call": True}
    for ally in engine.state.actors.values():
        if ally is not actor and ally.active and ally.team_id == actor.team_id and engine._distance_actor_to_actor(actor, ally) <= rules["origin_ft"]:
            yield {"id": ally.entity_id, "label": ally.display_name, "position": ally.position.model_dump(),
                   "remote_call": True, "willing": True}


def awake_data(item):
    return {"label": item["label"], "record": item["base"], "temper": item["temper"], **item.get("worn", {})}


def temper_description(engine, holder, row, data):
    """The awake Gu's card prints its Aspect. Its temper's rule stands beside it."""
    if data.get("temper") and row.get("source_definition_id") == PATH:
        from .tempers import rule
        return {"reading": f"{data['temper']}: {rule(data['temper'])}"}


def wake(engine, actor, slot, item):
    engine._apply_condition(actor, AWAKE + slot, PATH, actor.entity_id, expires_on=None,
                            data=awake_data(item))


def awaken(engine, actor):
    """Like a starting mount bond, this belongs to the original fight state."""
    from .gate2_runtime_models import ConditionInstance
    for slot, item in roster(engine, actor).items():
        if item["awake"]:
            key = f"condition-instance:{AWAKE}{slot}:{actor.entity_id}:0"
            actor.conditions[key] = ConditionInstance(instance_id=key, condition_id=AWAKE + slot, source_definition_id=PATH,
                source_actor_id=actor.entity_id, target_id=actor.entity_id, applied_sequence=0, expires_on=None,
                data=awake_data(item))
    rules = rules_for(engine, actor)
    if "land" in rules:
        from .inner_land import HONEY
        actor.turn_flags["land_round_start"] = [actor.position.model_dump(), actor.current_hp, actor.resources[POOL], actor.resources[HONEY]]
    if rules.get("early_call"):
        at_initiative(engine, actor, rules)


def at_initiative(engine, actor, rules):
    from .borrowed_abilities import go_off, _start
    from .save_context import pick
    from .typed_executor import Context
    ready = [engine.action_catalog[k] for k in actor.action_ids]
    if rules.get("early_swap") and len({active for _, active in swaps(engine, actor)}) == 2:
        jar = next(a for a in ready if a.parameters.get("exchange_stock"))
        if pick(engine, actor, "opening_swap", jar.display_name, [jar.display_name], subject=actor):
            ctx = Context(engine, actor, jar, engine._active_intent, jar.parameters["typed"], [actor], actor)
            exchange(ctx, ctx.typed["effects"][0])
    options = {}
    for action in ready:
        p = action.parameters
        if "stock" not in p or p.get("joined") or p["typed"].get("area") or not allowed(engine, actor, action):
            continue
        if rules["stock"][p["stock"]]["rank"] > 1 + bool(rules.get("early_swap")):
            continue
        if action.target_kind not in ("SELF", "ALLY_ENTITY", "ALLY_OR_SELF"):
            continue
        for other in engine.state.actors.values():
            if not other.active or other.team_id != actor.team_id or (action.target_kind == "SELF" and other is not actor):
                continue
            if other is not actor and engine._distance_actor_to_actor(actor, other) > (action.range_ft or 5):
                continue
            options[str(len(options))] = action, other
    if options and (chosen := pick(engine, actor, "opening_call", "Opening call", list(options), subject=actor,
                                  labels={k: f"{a.display_name} · {who.display_name}" for k, (a, who) in options.items()})):
        action, target = options[chosen[0]]
        free = action.model_copy(update={"economy": EconomyKind.NONE, "costs": tuple(c for c in action.costs if c[0] != POOL)})
        engine._spend_costs(actor, list(free.costs), free.source_definition_id)
        ctx = Context(engine, actor, free, engine._active_intent, free.parameters["typed"], [target], target)
        go_off(ctx, free, _start(actor.position), [target], target.position)


def transfer_options(actor, pb):
    return {(a, b): min(pb, actor.resources[a] - 1, actor.resource_maximums[b] - actor.resources[b])
            for key in actor.resources if key in path_keys.CORE_IDS.values() and key != POOL
            for a, b in ((key, POOL), (POOL, key)) if actor.resources[a] > 1 and actor.resources[b] < actor.resource_maximums[b]}


def transfer(ctx, row):
    from .save_context import pick
    actor, engine = ctx.actor, ctx.engine
    moves = [(a, b, n) for (a, b), maximum in transfer_options(actor, ctx.numbers["pb"]).items() for n in range(1, maximum + 1)]
    labels = {str(i): f"{n} {a.split('.')[-1]} → {b.split('.')[-1]}" for i, (a, b, n) in enumerate(moves)}
    chosen, = pick(engine, actor, "transfer", ctx.action.display_name, list(labels), subject=actor, labels=labels, optional=False)
    source, dest, amount = moves[int(chosen)]
    engine._spend_resource(actor, source, amount, ctx.source)
    engine._gain_resource(actor, dest, amount, ctx.source, by=actor.entity_id)


def fence_step(ctx, row):
    from . import granted_movement, roll_modifiers
    granted_movement.step(ctx, {"now": True, "no_oa": True, "distance_ft": row["distance_ft"]})
    roll_modifiers.apply(ctx, {"roll": "attack", "applies_to": "self", "vs": "target",
                               "mode": "ADVANTAGE", "duration": "until_end_of_your_next_turn"})


def swaps(engine, actor):
    return [(slot, engine._has_condition(actor, AWAKE + slot)) for slot, item in roster(engine, actor).items()
            if not item["exempt"] and not engine._has_condition(actor, DEAD + slot)]


def allowed(engine, actor, action):
    p = action.parameters
    if p.get("transfer_pool"):
        return bool(transfer_options(actor, p["typed"]["numbers"]["pb"]))
    if p.get("exchange_stock"):
        return len({active for _, active in swaps(engine, actor)}) == 2
    if p.get("pair") and sum(other.active and other.team_id != actor.team_id and engine._distance_actor_to_actor(actor, other) <= action.range_ft
                             for other in engine.state.actors.values()) < 2:
        return False
    slot, flags = p["stock"], actor.turn_flags
    if any(i in flags.get("once_per_turn:joined", ()) or not engine._has_condition(actor, AWAKE + i) for i in p.get("joined", [slot])):
        return False
    return p.get("blood", 0) < actor.current_hp and not (
        p["typed"].get("sacrifice") and flags.get("once_per_turn:sacrifice"))


def restore_use(ctx, row):
    from .save_context import pick
    actor, engine = ctx.actor, ctx.engine
    counters = {key: a.display_name for a in engine.action_catalog.values() if a.owner_id == actor.entity_id and
                "stock" in a.parameters and not a.parameters.get("joined") and not a.parameters.get("step")
                for key, _ in a.costs if key.startswith("resource:uses.") and not actor.resources[key]}
    counters.update({cost["resource_id"]: reaction["name"] for reaction in engine.typed_reaction_rows.get(actor.entity_id, ())
                     if "stock" in reaction for cost in reaction["costs"]
                     if cost["resource_id"].startswith("resource:uses.") and not actor.resources[cost["resource_id"]]})
    if counters:
        key, = pick(engine, actor, "restore", ctx.action.display_name, list(counters), subject=actor, labels=counters, optional=False)
        engine._gain_resource(actor, key, 1, ctx.source, by=actor.entity_id)


def lend(ctx, row):
    from .borrowed_abilities import _bearing, _prepared, techniques
    from .save_context import pick
    from .targeting import asks_consent
    from .typed_executor import run_effects
    actor, target, engine = ctx.actor, ctx.target, ctx.engine
    calls = [a for a in techniques(engine, actor, row) if allowed(engine, actor, a)]
    labels = {a.parameters["stock"]: roster(engine, actor)[a.parameters["stock"]]["label"] for a in calls}
    if not labels or not asks_consent(engine, ctx.intent, target, row["name"], "Carry a Gu?", prefer_accept=True, asker=actor):
        return
    slot, = pick(engine, actor, "lend", row["name"], list(labels), subject=target, labels=labels, optional=False)
    keys = [_prepared(row, target.entity_id, a) for a in calls if a.parameters["stock"] == slot]
    run_effects(ctx, [{"type": "condition", "condition": _bearing(row), "applies_to": "target", "duration": row["duration"],
                       "condition_data": {"label": labels[slot], "ability": keys[0], "abilities": keys}}])


def play_parts(ctx, parts):
    from . import zones
    from .action_geometry import point
    from .needle import cell_id
    from .save_context import pick
    from .typed_executor import area_cells, run_effects
    from .targeting import asks_consent
    actor, engine = ctx.actor, ctx.engine
    touched = [actor.position, *(target.position for target in ctx.targets)]
    if area := ctx.typed.get("area"):
        start = point(engine, actor)
        touched.extend(area_cells(engine, start, ctx.intent.destination or start, area))
    elif ctx.intent.destination:
        touched.append(ctx.intent.destination)
    for i, part in enumerate(parts):
        key = f"part_{i}"
        rule = part.get("rule", {})
        if part["type"] == "zone" or rule.get("senses"):
            places = {cell_id(cell): cell for cell in touched if not cell.z}
            if not places:
                continue
            choice, = pick(engine, actor, key, ctx.action.display_name, list(places), subject=actor,
                           labels={k: f"{c.x},{c.y}" for k, c in places.items()}, optional=False)
            if part["type"] == "zone":
                zones.create(ctx, part["zone_spec"], at=places[choice])
                continue
            part = {**part, "rule": {**rule, "sense_origin": places[choice].model_dump()}}
        if part["type"] in ("speed", "reaction_denied") or part.get("received_hit"):
            reach = 10 if part.get("received_hit") else 5
            cells = touched[:1] if part["type"] == "reaction_denied" else touched
            people = [other for other in engine.state.actors.values() if other.active and other.team_id != actor.team_id
                      and any(engine._distance_actor_to_cell(other, c) <= reach for c in cells)]
        elif rule.get("telepathy_ft"):
            people = [a for a in engine.state.actors.values() if a is not actor and a.active and a.team_id == actor.team_id
                      and engine._distance_actor_to_actor(actor, a) <= rule["telepathy_ft"]]
        elif part["type"] == "state" and not rule.get("senses"):
            people = [actor, *(a for a in ctx.targets if a is not actor and (not rule.get("cover") or a.team_id == actor.team_id))]
        else:
            run_effects(ctx, [part])
            continue
        labels = {a.entity_id: a.display_name for a in people}
        if not labels:
            continue
        who, = pick(engine, actor, key, ctx.action.display_name, list(labels), subject=actor, labels=labels, optional=False)
        target = engine.state.actors[who]
        if rule and not rule.get("cover") and target is not actor and not asks_consent(
                engine, ctx.intent, target, ctx.action.display_name, "Accept this Part?", prefer_accept=target.team_id == actor.team_id, asker=actor):
            continue
        if part.get("received_hit"):
            part = {**part, "against": who}
            run_effects(ctx, [part])
        else:
            run_effects(ctx.on_hit_context(target), [{**part, "applies_to": "target"}])


def retaliate(engine, holder, other):
    if (damage := rules_for(engine, holder).get("retaliation")) and holder.active:
        engine._commit_damage(other, damage, "SLASHING", PATH, holder.entity_id, engine._active_intent, reaction_depth=0)


def after_strike(ctx, target, kind, start):
    from .typed_executor import condition_rules, run_effects
    actor, engine = ctx.actor, ctx.engine
    if target is not actor and engine._distance_actor_to_actor(actor, target) <= 5:
        retaliate(engine, target, actor)
    if kind != "unarmed":
        return
    for rule in condition_rules(actor):
        if rule.get("unarmed_damage") and target.active:
            run_effects(ctx.on_hit_context(target), [rule["unarmed_damage"]])
    if rules_for(engine, actor).get("retaliation") and not actor.turn_flags.get("typed_once_turn:drain"):
        actor.turn_flags["typed_once_turn:drain"] = True
        dealt = sum(e.payload["hp_damage"] + e.payload["temporary_hp_absorbed"] for e in engine.events[start:]
                    if e.event_type == "DAMAGE_COMMITTED" and e.actor_id == actor.entity_id and target.entity_id in e.target_ids)
        if dealt >= 2:
            engine._heal(actor, dealt // 2, ctx.source, actor.entity_id, notify_healed=True)


def called(ctx, start):
    from .typed_executor import run_effects
    action, actor, engine = ctx.action, ctx.actor, ctx.engine
    p, flags = action.parameters, actor.turn_flags
    slot = p["stock"]
    if p.get("parts"):
        play_parts(ctx, [part for part in p["parts"] if part["type"] not in ("portion", "roll_twice")])
    rules = rules_for(engine, actor)
    from .action_geometry import record_for
    if (record_for(engine, actor) or {}).get("remote_call"):
        flags["once_per_turn:origin"] = True
    factor = 2 if rules.get("perfected") else 1
    pb = ctx.numbers["pb"]
    damaged = any(event.event_type == "DAMAGE_COMMITTED" and event.source_definition_id == action.source_definition_id
                  and (event.payload["hp_damage"] or event.payload["temporary_hp_absorbed"]) for event in engine.events[start:])
    if p.get("extra_action"):
        flags.pop("once_per_turn:extra_action")
    if damaged:
        for condition in list(actor.conditions.values()):
            rule = condition.data.get("rule", {})
            if rule.get("roll_twice") and rule["source_kind"] in p:
                engine._remove_condition(actor, condition.condition_id, ctx.source)
    if "land" in rules:
        from .inner_land import settle
        settle(ctx, rules, slot, start)
    if rules.get("hunger") and damaged and not flags.get("typed_once_turn:hunger"):
        flags["typed_once_turn:hunger"] = True
        engine._gain_resource(actor, POOL, factor, ctx.source, by=actor.entity_id)
    if rules.get("refund") and p.get("blood") and damaged and not flags.get("typed_once_turn:refund"):
        flags["typed_once_turn:refund"] = True
        run_effects(ctx, [{"type":"healing", "flat":p["blood"] // 2, "applies_to":"self"}])
    if rules.get("call_area") and not flags.get("typed_once_turn:area_bonus"):
        from .zones import owned
        from .save_context import pick_creature
        cells = [cell for zone in owned(engine, actor, rules["call_area"]) for cell in zone.affected_cells]
        if cells and (enemy := pick_creature(ctx, "area_bonus", 60, enemy_of=actor, cells=cells, optional=False)):
            flags["typed_once_turn:area_bonus"] = True
            run_effects(ctx.on_hit_context(enemy), [rules["area_bonus"]])
    if (rules.get("splash_ft") and damaged and ctx.target and len(ctx.targets) == 1 and not ctx.typed.get("area")
            and not flags.get("typed_once_turn:splash")):
        from .save_context import pick_creature
        hits = [event for event in engine.events[start:] if event.event_type == "DAMAGE_COMMITTED"
                and event.source_definition_id == action.source_definition_id and ctx.target.entity_id in event.target_ids]
        if hits and (enemy := pick_creature(ctx, "splash", rules["splash_ft"], enemy_of=ctx.target, optional=False)):
            flags["typed_once_turn:splash"] = True
            amount = sum(event.payload.get("hp_damage", 0) + event.payload.get("temporary_hp_absorbed", 0) for event in hits)
            run_effects(ctx.on_hit_context(enemy), [{"type":"damage", "applies_to":"target", "flat":amount // 2,
                "damage_types":[hits[0].payload["damage_type"]]}])
    if rules.get("unarmed") and action.economy == EconomyKind.ACTION:
        from .typed_executor import condition_rules
        strikes = 1 + (rules["level"] >= 11) + sum(r.get("extra_claw", 0) for r in condition_rules(actor))
        run_effects(ctx, [{"type": "granted_weapon_attack", "applies_to": "self", "unarmed": True}] * strikes)
    if p.get("instinct"):
        flags.setdefault("typed_once_turn:instinct", []).append(slot)
    if p.get("first_light"):
        flags["once_per_turn:first_light"] = True
    if ctx.typed.get("overflow"):
        flags[OVERFLOW] = engine.state.round_number
    if "joined" in p:
        flags.setdefault("once_per_turn:joined", []).extend(p["joined"])
    if action.economy == EconomyKind.ACTION or p.get("extra_action"):
        flags["lead_call"] = [slot]
    elif p.get("step", 1) > 1:
        flags["lead_call"].append(slot)
        if p["step"] == 3:
            flags["once_per_round:third"] = engine.state.round_number
    if ctx.typed.get("sacrifice"):
        from .effect_eligibility import pick
        pick(engine, actor, rules["stock"][slot]["menu"], "Nectar", ctx.source)
        flags["once_per_turn:sacrifice"] = True
    if ctx.typed.get("sacrifice") or roster(engine, actor)[slot]["spent"]:
        engine._remove_condition(actor, AWAKE + slot, ctx.source)
        if ctx.numbers["cl"] >= 20 and ctx.typed.get("sacrifice") and roster(engine, actor)[slot].get("years"):
            return
        if rules["stock"][slot]["heart"] and not any(
                item["heart"] and engine._has_condition(actor, AWAKE + i) for i, item in rules["stock"].items()):
            engine._set_resource_maximum(actor, POOL, actor.resource_maximums[POOL] // 2, ctx.source)
        if rules.get("scraps") and flags.get("once_per_round:scraps") != engine.state.round_number:
            flags["once_per_round:scraps"] = engine.state.round_number
            engine._gain_resource(actor, POOL, pb, ctx.source, by=actor.entity_id)
            if rules.get("scraps_ally"):
                from .save_context import pick_creature
                if ally := pick_creature(ctx, "scraps", rules["scraps_ally"], optional=False):
                    run_effects(ctx.on_hit_context(ally), [{"type": "temp_hp", "applies_to": "target",
                                                          "dice": {"count": pb, "sides": 4}}])
        engine._apply_condition(actor, DEAD + slot, ctx.source, actor.entity_id, expires_on=None,
                                data={"label": roster(engine, actor)[slot]["label"] + " died"})


def exchange(ctx, row):
    from .save_context import pick
    engine, actor = ctx.engine, ctx.actor
    choices = swaps(engine, actor)
    stock = roster(engine, actor)
    maximum = min(by_cl(row["count"], ctx.numbers, 1), sum(not awake for _, awake in choices), sum(awake for _, awake in choices))
    for active, prompt in [(True, "Put to sleep"), (False, "Wake")]:
        options = [slot for slot, awake in choices if awake == active]
        chosen = pick(engine, actor, "sleep" if active else "wake", ctx.action.display_name, options, subject=actor,
                      labels={key: stock[key]["label"] for key in options}, optional=False, prompt=prompt,
                      minimum=1 if active else maximum, maximum=maximum)
        maximum = len(chosen)
        for slot in chosen:
            if active:
                engine._remove_condition(actor, AWAKE + slot, ctx.source)
            else:
                wake(engine, actor, slot, stock[slot])


def sleep(engine, actor, name, source):
    """One awake source of the character's choice falls asleep; the computer gives up its lowest."""
    from .save_context import pick
    stock = roster(engine, actor)
    options = sorted((slot for slot, awake in swaps(engine, actor) if awake), key=lambda slot: stock[slot]["rank"])
    slot, = pick(engine, actor, "sleep", name, options, subject=actor, optional=False, prompt="Put to sleep",
                 labels={key: stock[key]["label"] for key in options})
    engine._remove_condition(actor, AWAKE + slot, source)


@pure
def sole_foe(engine, actor):
    """The one creature it can harm while that one bears a state of its making whose rule says ``only_this_one``."""
    from .typed_executor import condition_rule_instances
    return next((who for who in engine.state.actors.values() if who.active and who.conditions
                 for held, rule in condition_rule_instances(who) if held.source_actor_id == actor.entity_id and rule.get("only_this_one")), None)


@pure
def harms_nobody(engine, actor):
    """Rule ``harms_nobody``: whoever bears it, and whatever it has called, deals nobody else damage."""
    from .condition_requirements import condition_rules
    return any(rule.get("harms_nobody") for who in (actor, engine.state.actors.get((actor.summon or {}).get("owner"))) if who is not None
               for rule in condition_rules(who))


def harmless(engine, actor, source, target):
    if actor is not None and actor is not target and sole_foe(engine, actor) not in (None, target):
        return True
    if actor is not None and paid(engine, target, source, actor):
        return True
    if target.conditions and effect_eligibility.shut_out(engine, actor, target):
        return True
    from .typed_executor import condition_rules
    if target.conditions and any(source.split("#")[0].endswith(rule["untouched_by"]) for rule in condition_rules(target) if rule.get("untouched_by")):
        return True
    if actor is None or actor is target or rules_for(engine, target).get("level", 0) < 20:
        return False
    from .creature_types import matches
    if matches(actor, ["insect"]):
        return True
    action = engine.action_catalog.get(source)
    slot = action.parameters.get("stock") if action else next((r["stock"] for r in engine.typed_reaction_rows.get(actor.entity_id, ())
        if "stock" in r and r["feature_id"] == source), None)
    if slot is None:
        return False
    # Shared damage retains the original attacker, but the bond belongs to its caster.
    owner = engine.state.actors[action.owner_id] if action else actor
    return roster(engine, owner)[slot]["rank"] == 1


def heard(engine, reader, creature):
    from .typed_executor import cant_hear
    reach = rules_for(engine, reader).get("hearing_ft")
    if not reach or cant_hear(reader) or engine._distance_actor_to_actor(reader, creature) > reach:
        return ""
    from .creature_types import matches
    if matches(creature, ["insect"]):
        return "an insect"
    told = []
    for awake in (True, False):
        grades = {}
        for slot, item in roster(engine, creature).items():
            if not engine._has_condition(creature, DEAD + slot) and engine._has_condition(creature, AWAKE + slot) == awake:
                grades.setdefault(item["grade"], []).append(item["family"])
        told += [("" if awake else "asleep: ") + f"{grade} {', '.join(dict.fromkeys(grades[grade]))}" for grade in reversed(GRADES) if grade in grades]
    return "; ".join(told)


def audible(engine, reader, creature):
    return ", ".join(item["label"] for slot, item in roster(engine, creature).items()
                     if engine._has_condition(creature, AWAKE + slot)) or "No awake Gu"
