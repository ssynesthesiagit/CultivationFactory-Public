"""Forged Techniques in combat (Cultivator's Handbook ch. 18 "Forged Techniques").

A Forged Technique is a Base Form carrying a Primary Aspect Effect -- the typed effect of a talent the character
knows -- with Secondary Aspect Effects, Augments and Drawbacks (character_creation/constructed_arts/forged_technique.py
builds and checks the record). ``mechanic_for`` writes it as one more typed mechanic, in the shape of
authority/Tianxia_Typed_Mechanics_Authority_R1.json, so the compiler delivers it like a printed talent: a Strike uses
the character's weapon, a Burst is an area save, an Aura or a Zone stays on the map. The numbers the Cultivator's Handbook leaves to the GM
are owner-editable in combat/rules/forged_techniques.json.
"""

from __future__ import annotations

from path_keys import CORE_IDS
import copy
import json
from pathlib import Path
from typing import Any, Iterator

from character_creation.constructed_arts import forging_authority as printed
from rule_files import rule_json
from .effect_harm import classify_effect
from .resource_costs import as_dict

PRINTED_PATH = printed.forging_authority_path(Path(__file__).resolve().parents[1])
RULES_PATH = Path(__file__).resolve().parent / "rules" / "forged_techniques.json"
#: What an art makes of its user, also where no row says whom it is for.
_OWN = {"stance", "state", "path_passive", "rider_step"}
#: What counts as CP in the price of an art.
_PAID_IN = {"cp", *CORE_IDS, "martial_focus"}
_NOT_PAYLOAD = {"spend_resource", "gain_resource", "zone", "summon", "command_summons", "movement", "teleport", "belt_pill"}
# Portable zone-trigger contract: delivery changes may carry only these ordinary
# creature effects. Extension handlers must not be assumed independent of their
# owning zone (they may query, spend or remove it). Expand this allowlist only
# with a table regression proving independence from separately placed state.
_PORTABLE_ZONE_EFFECTS = {"save", "damage", "extra_damage", "half_damage", "condition", "bound_object",
                          "reaction_denied", "deny_temp_hp", "forced_movement", "if_target_state", "ongoing", "mark"}
# These keys describe delivery/presentation, which a Base Form replaces. Every
# other trigger key is a predicate or state contract we cannot express here;
# fail closed, including for future predicates, rather than discarding it.
_PORTABLE_TRIGGER_KEYS = {"on", "event", "who", "id", "name", "effects"}


def rules() -> dict[str, Any]:
    return rule_json(RULES_PATH)


def _walk(effects: Any) -> Iterator[dict[str, Any]]:
    for effect in effects or []:
        if isinstance(effect, dict):
            yield effect
            for key in ("on_hit", "on_fail", "on_success", "effects", "then"):
                yield from _walk(effect.get(key))


def reached(rows: Any, cl: int) -> Any:
    """These effects without what they only do from a higher level on ("min_cl")."""
    if isinstance(rows, dict):
        return {key: reached(value, cl) for key, value in rows.items()}
    return [reached(row, cl) for row in rows if not isinstance(row, dict) or cl >= (row.get("min_cl") or 0)] if isinstance(rows, list) else rows


def _inside(effect: dict[str, Any]) -> list[dict[str, Any]] | None:
    """What a row brings that only says how it reaches a creature -- the event it answers, the foes it picks, the
    user's own check, that it stands beside it -- which the Base Form replaces. None for a row that is itself the effect."""
    if effect.get("type") in ("on_event", "if_adjacent", "rider_after_failed_save") or effect.get("type") == "extra_targets" and effect.get("who") == "hostile":
        inner = effect.get("effects") or []
        return [{"type": "if_creature_kind", "kinds": effect["kinds"], "effects": inner}] if inner and effect.get("kinds") else inner
    return effect.get("on_success") or [] if effect.get("type") == "aspect_check" else None


def payload(mechanic: dict[str, Any]) -> dict[str, Any]:
    """What a talent does to the creature it affects: its attack's on-hit effects, or its save's failure effects
    (``half``: half damage on a success), or its other effects on a target; ``own``: what it does for its user; ``weapon``:
    it deals its weapon's own damage, which the Base Form replaces.
    Portable zone saves additionally expose ``success`` for non-damage success outcomes; delivery must preserve
    both branches or reject the selection. Source mechanics are never mutated."""
    # "Choose one effect" (ch. 18): of a talent that is only a menu, its first entry.
    effects = [{**effect, "applies_to": "self"} if effect.get("type") in _OWN and not effect.get("applies_to") else effect
               for effect in mechanic.get("effects") or ((mechanic.get("options") or [{}])[0].get("effects")) or [] if isinstance(effect, dict)]
    if (mechanic.get("activation") or {}).get("economy") == "passive":  # what is always on in its owner, a technique lends for one round
        effects = [{**effect, "duration": "until_start_of_next_turn"} if effect["type"] in _LASTS and effect.get("duration") in (None, "special", "until_removed") else effect
                   for effect in effects]
    own = [copy.deepcopy(effect) for effect in effects if effect.get("applies_to") == "self" and effect.get("type") not in _NOT_PAYLOAD]
    for effect in effects:
        if effect.get("type") == "attack":
            hits = [hit for hit in effect.get("on_hit") or [] if isinstance(hit, dict)
                    and not (hit.get("type") == "damage" and hit.get("weapon_damage"))]
            return {"effects": copy.deepcopy(hits), "ability": None, "half": False, "own": own, "weapon": len(hits) < len(effect.get("on_hit") or [])}
        if effect.get("type") == "save":
            return {"effects": copy.deepcopy(effect.get("on_fail") or []), "ability": str(effect.get("ability") or "").upper() or None,
                    "half": any(row.get("type") == "half_damage" for row in effect.get("on_success") or [] if isinstance(row, dict)), "own": own}
    # A persistent source's creature effect belongs to its trigger, not to the
    # zone placement. Base Forms replace delivery geometry. Carry an unambiguous
    # repeated payload (entry/start often share identical rows) or the one blow
    # among several, without carrying the source's zone or guessing between blows.
    triggers = [trigger for effect in effects if effect.get('type') == 'zone'
                for trigger in effect.get('triggers') or []
                if isinstance(trigger, dict) and trigger.get('effects') and trigger.get('on') != ['leave']]  # who leaves the area leaves the source's own
    if any(set(trigger) - _PORTABLE_TRIGGER_KEYS
           or any(row.get('type') not in _PORTABLE_ZONE_EFFECTS for row in _walk(trigger['effects']))
           for trigger in triggers):
        return {'effects': [], 'ability': None, 'half': False, 'own': own,
                'rejected': 'The zone trigger requires eligibility or zone state that this delivery cannot carry.'}
    triggered = {json.dumps(trigger['effects'], sort_keys=True): trigger['effects'] for trigger in triggers}
    blows = [rows for rows in triggered.values() if len(triggered) == 1 or _damage(rows)]
    if len(blows) == 1:
        rows = blows[0]
        carried = payload({'effects': rows})
        # The ordinary save extractor historically retains only half damage.
        # Newly portable zone saves must also carry their other success effects,
        # with their scopes and expiry intact. Keep this contract zone-specific
        # so pre-existing top-level saved techniques retain their interpretation.
        saved = next((row for row in rows if row.get('type') == 'save'), None)
        if saved:
            success = [copy.deepcopy(row) for row in saved.get('on_success') or []
                       if row.get('type') != 'half_damage']
            if success:
                carried['success'] = success
        # A zone's affected creature becomes the delivery target. Older trigger
        # rows use SELF for its next turn; make that explicit for the executor's
        # exact target-turn expiry instead of the source/holder early sweep.
        for row in _walk([*carried['effects'], *carried.get('success', [])]):
            if (row.get('expires_on') == 'START_OF_SELF_NEXT_TURN'
                    and row.get('duration') == 'until_start_of_next_turn'
                    and row.get('applies_to') in ('target', 'creatures_in_area', 'other_creatures_in_area', 'chosen_enemies_in_area', 'enemies_in_area')):
                row['expires_on'] = 'START_OF_TARGET_NEXT_TURN'
            if str((row.get('condition_data') or {}).get('lasts_while')).startswith('inside '):
                del row['condition_data']['lasts_while']  # that area is not there
        if carried['effects']:
            return {**carried, 'own': own}
    rest = [copy.deepcopy(effect) for effect in effects if effect.get("type") not in _NOT_PAYLOAD and effect.get("applies_to") != "self"]
    rest = [effect for effect in rest if effect["type"] != "on_event"] or rest
    if rest and (inside := _inside(rest[0])) is not None:
        either = lambda states: [states] if isinstance(states, str) else states or []
        ends = {"state." * dotted + state for one in either(rest[0].get("actor")) for state in either(one) for dotted in (False, True)}
        # the source's own state coming to its end is no gift
        carried = payload({"effects": [row for row in inside if row.get("type") != "remove_condition" or not ends.issuperset(row.get("conditions") or [row.get("condition")])]})
        return {**carried, "own": [*own, *carried["own"]]}
    return {"effects": rest, "ability": None, "half": False, "own": own}


#: What an art asks of its user for what it does: no technique has the one without the other.
_PRICE = {"hp_cost", "spend_mark"}


def _portable(carried: dict[str, Any], trigger: str) -> dict[str, Any]:
    """"Its dice, damage type, and save form the core payload" (Cultivator's Handbook ch. 18): an art that deals damage always gives
    a technique its blow. What else it does comes along where a technique can do it; the rest stays with the art."""
    from .action_text import told

    def kept(rows: list[dict[str, Any]], around: bool) -> list[dict[str, Any]]:
        found = []
        for row in rows:
            row = {**row, **{key: kept(row[key], around) for key in ("on_hit", "on_fail", "on_success", "effects", "then") if isinstance(row.get(key), list)}}
            if row.get("type") == "extra_targets" and row.get("who") != "ally":  # the Base Form says itself which foes it reaches
                found += row["effects"] if around else []
            elif row.get("type") != "move_to_aim" and told(row, trigger):  # and how its user gets there
                found.append(row)
        return found

    if _damage(carried["effects"]) is None or any(row.get("type") in _PRICE for row in _walk([*carried["effects"], *carried["own"]])):
        return carried
    for around in (False, True):  # an art that only hurts the foes around gives that blow
        made = {**carried, "effects": kept(carried["effects"], around), "own": kept(carried["own"], around)}
        if _damage(made["effects"]):
            return made
    return carried


def _deals(effect: dict[str, Any]) -> bool:
    return effect.get("type") in ("damage", "extra_damage") and effect.get("applies_to") != "self"


def _damage(effects: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next(filter(_deals, _walk(effects)), None)


def own_cp(mechanic: dict[str, Any]) -> int:
    """What an art costs on its own; a point of Focus, Qi or Stamina is one CP."""
    prices = [*(mechanic.get("cost") or []), *(row["costs"] for row in mechanic.get("effects") or [] if row.get("costs"))]
    return max((sum(each["amount"] for each in map(as_dict, price) if (each.get("resource") or each["resource_id"]).removeprefix("resource:core.") in _PAID_IN) for price in prices), default=0)


def second_cp(form_id: str, mechanic: dict[str, Any]) -> int:
    """What an art adds to the price as a Secondary Aspect Effect: its own cost when its damage joins the blow. A Ward deals none."""
    return 0 if rules()["forms"][form_id]["delivery"] == "ward" or not _damage(payload(mechanic)["effects"]) else own_cp(mechanic)


def price(authority, form, primary, secondaries, augments, drawbacks, mechanics):
    """Price the chosen arts and current printed rows, not the numbers on a saved technique."""
    own = own_cp(mechanics[primary])
    start = max(int(form["starting_cp"]), own)
    arts = sum(second_cp(form["form_id"], mechanics[key]) for key in secondaries)
    extra = sum(int(row["cp"]) for row in augments)
    full = start + arts + extra
    final = max(int(authority["drawback_rules"]["minimum_final_cp"]), own, full - sum(int(row["cp_reduction"]) for row in drawbacks))
    added = sum(int(row["complexity"]) for row in augments)
    aspect = int(authority["secondary_aspect_effect"]["complexity_per_additional_aspect"])
    cp = {"base_form": start, "secondary_arts": arts, "augments": extra, "drawback_reduction": full - final, "final": final}
    complexity = {"base_form": int(form["complexity"]), "secondary_aspects": len(secondaries), "augments": added,
                  "final": int(form["complexity"]) + aspect * len(secondaries) + added}
    return cp, complexity


#: Effects that stay on a creature.
_LASTS = {"condition", "speed", "advantage", "disadvantage", "attack_modifier", "ac_bonus", "resistance", "mark", "healing_reduction", "deny_temp_hp", "reaction_denied"}


def _linger(row: dict[str, Any], more: int) -> None:
    """"+1 round": what would end at somebody's next turn ends that many turns later."""
    from .typed_executor import _turn_edge

    if row.get("type") and _turn_edge(row):
        row["turns"] = 1 + more


def _helps(row: dict[str, Any], source: str) -> bool:
    """A row that is good for the creature it reaches, itself or in all it wraps. What only its user gets from it is not."""
    inner = row.get("effects") or []
    if inner and all(each.get("applies_to") == "self" for each in inner):
        return False
    rule = (row.get("condition_data") or {}).get("rule")
    harm = classify_effect({"rule": rule} if row["type"] == "condition" and rule else row, source_id=source)
    return harm is False or harm is None and bool(inner) and all(_helps(each, source) for each in inner)


def _saved(effect: dict[str, Any], ability: str) -> dict[str, Any]:
    """"Hostile conditions require saving throws against the Cultivation Save DC" (Cultivator's Handbook ch. 18)."""
    return {"type": "save", "ability": ability.lower(), "dc": "technique_save_dc", "on_fail": [effect], "on_success": []}


def mechanic_for(technique: dict[str, Any], mechanics: dict[str, Any], table: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The technique as a typed mechanic, or None when its Primary Aspect Effect has no typed effect to carry."""
    table = table or rules()
    primary_id = str((technique.get("primary_aspect_effect") or {}).get("talent_id") or "")
    primary = mechanics.get(primary_id)
    if not primary:
        return None
    base_form = technique.get("base_form") or {}
    form_id = str(base_form.get("form_id") or str(base_form.get("display_name") or "strike").strip().lower())
    form = table["forms"].get(form_id) or table["forms"]["strike"]
    told_by = str((technique.get("table_choices") or {}).get("trigger") or "") if str(technique.get("action_type")) == "reaction" else ""
    base = _portable(payload(primary), told_by)
    if base.get('rejected'):
        return None  # Never offer/pay for a primary whose actual effect cannot be carried.
    success = base.get('success') or []
    if success and (_damage(success) or form['delivery'] not in ('weapon', 'attack', 'area', 'zone')):
        # Independent success damage cannot share the failure damage cache or
        # the Base Form's default half damage. Other forms discard save branches.
        return None
    hits, ability, half = base["effects"], base["ability"], base["half"]
    text: list[str] = []  # Base Form delivery is typed below; its printed cell is Bible ch. 9 prose, not stored here

    arts = [primary]
    # Secondary Aspect Effects: what they do joins the technique, their damage too.
    for secondary in technique.get("secondary_aspect_effects") or []:
        mechanic = mechanics[secondary["talent_id"]]
        arts.append(mechanic)
        extra = _portable(payload(mechanic), told_by)
        if extra.get('rejected') or extra.get('success'):
            return None  # Dropping a selected secondary silently also misrepresents the technique.
        hits += extra["effects"]
        ability = ability or extra["ability"]

    augments = {str(row.get("augment_id")) for row in technique.get("augments") or [] if isinstance(row, dict)}
    choices = technique.get("table_choices") or {}
    rule = table["augments"]
    hits.sort(key=lambda row: not _deals(row))  # the blow lands before what it brings: it would end the sleep of one it puts to sleep
    blow = [row for row in hits if _deals(row)]
    if types := list(dict.fromkeys(kind for row in blow for kind in row.get("damage_types") or [])):
        for row in blow:  # one blow, of whichever of its arts' damage types lands best
            row["damage_types"] = types
    damage = _damage(hits)
    if "increased_damage" in augments and damage is not None:
        extra = int(rule["increased_damage"]["extra_dice"])
        if (damage.get("dice") or {}).get("count") == "$dice":
            from .wheel_moves import form_values
            sides = damage.pop("dice")["sides"]
            damage["dice_by_cl"] = [[low, high, form_values(low, 0)["$dice"], sides]
                                    for low, high in ((1, 4), (5, 9), (10, 14), (15, 19), (20, 40))]
        if damage.get("dice_by_cl"):
            # A CL-scaled damage row is rolled from this table, which outranks "dice" (typed_executor._effect_dice), so the extra die
            # has to be in every tier or it is never rolled (Lava Spit's 2d8 / 3d8 / 5d8 / 7d8 by Cultivation Level).
            damage["dice_by_cl"] = [[low, high, int(count) + extra, sides] for low, high, count, sides in damage["dice_by_cl"]]
        if damage.get("dice"):
            damage["dice"] = {**damage["dice"], "count": int(damage["dice"].get("count") or 0) + extra}
        elif not damage.get("dice_by_cl"):
            damage["dice"] = {"count": extra, "sides": int(rule["increased_damage"]["default_sides"])}
    if {"ignore_resistance", "conceptual_effect"} & augments and damage is not None:
        # "The damage ignores Resistance": this technique's damage and no other, the executor reads it from the action's own
        # effects when the damage lands (Targeted Assault's shape). Nothing is put on the target, so nothing has to expire --
        # a suppress_resistance modifier with a made-up expiry name stayed on the target for the rest of the fight.
        hits.insert(0, {"type": "ignore_resistance", "applies_to": "target", **({"immunity_as_resistance": True} if "conceptual_effect" in augments else {}), "damage_types": list(damage.get("damage_types") or [])})
    hostile: list[dict[str, Any]] = []  # effects an Augment adds, each behind its own save
    save_for = table.get("save_for") or {}
    if "forced_movement" in augments:
        distance = int(rule["forced_movement"]["distance_ft"])
        hostile.append(_saved({"type": "forced_movement", "applies_to": "target", "flat": distance, "distance_ft": distance}, rule["forced_movement"]["save"]))
    if "minor_hindrance" in augments:
        pick = rule["minor_hindrance"]["choices"].get(str(choices.get("minor_hindrance") or rule["minor_hindrance"]["default"]))
        pick = pick or rule["minor_hindrance"]["choices"][rule["minor_hindrance"]["default"]]
        hostile.append(_saved({key: value for key, value in pick.items() if key != "save"} | {"applies_to": "target"}, pick["save"]))
    for key in ("major_condition", "severe_hindrance"):
        if key in augments:
            condition = str(choices.get(key) or rule[key]["default"])
            condition = condition if condition in rule[key]["choices"] else rule[key]["default"]
            save = save_for.get(condition, "CON")
            effect = {"type": "condition", "condition": condition, "applies_to": "target"}
            if rule[key].get("repeat_save"):
                effect["repeat_save"] = {"ability": save, "when": "end"}
            if rule[key].get("duration"):  # the printed words ("until_end_of_next_turn"); the executor names the turn (effect_expiry)
                effect["duration"] = rule[key]["duration"]
            if rule[key].get("expires_on"):
                effect["expires_on"] = rule[key]["expires_on"]
            hostile.append(_saved(effect, save))
    for row in _walk(hits):
        if row.get("type") in ("damage", "extra_damage"):
            row.pop("duration", None)  # the technique's own blow, not one that waits for later ones
    if "lingering_effect" in augments:
        for row in [*_walk(hits), *_walk(hostile), *_walk(base["own"])]:
            _linger(row, int(rule["lingering_effect"]["rounds"]))

    duration = copy.deepcopy(primary.get("duration") or {"kind": "instant", "amount": None, "concentration": False})
    drawbacks = {str(row.get("drawback_id")) for row in technique.get("drawbacks") or [] if isinstance(row, dict)}
    area, reach, effects = None, copy.deepcopy(primary.get("range") or {"kind": "feet", "feet": 5}), []
    delivery, feet = form["delivery"], int((primary.get("range") or {}).get("feet") or 0)
    if "extended_range" in augments:
        feet = max(feet, int(form.get("range_ft") or 30)) * int(rule["extended_range"]["multiplier"])
    grow = int(rule["expanded_area"]["add_ft"]) if "expanded_area" in augments else 0
    save_ability = (ability or table.get("default_save") or "DEX").lower()
    weapon_delivery = None
    if delivery in ("weapon", "attack", "reaction") and any(_helps(row, primary_id) and row.get("applies_to") != "self" for row in hits):
        return None  # a blow on a foe has nobody to help
    if delivery not in ("weapon", "attack", "reaction") and any((row.get("roll_target") or {}).get("vs") for row in base["own"]):
        return None  # an edge over one foe asks for a blow on that foe
    if delivery in ("weapon", "attack") and ability:
        # A save-based effect carried by a hit: the damage lands with the hit; what it does beyond damage keeps the
        # talent's own save ("Hostile conditions require saving throws", Cultivator's Handbook ch. 18).
        direct = [effect for effect in hits if effect.get("type") in ("damage", "extra_damage", "ignore_resistance")]
        rest = [effect for effect in hits if effect.get("type") not in ("damage", "extra_damage", "ignore_resistance")]
        hits = [*direct, *([{"type": "save", "ability": save_ability, "dc": "technique_save_dc", "on_fail": rest, "on_success": success}] if rest or success else [])]
    if delivery == "weapon":
        effects = [{"type": "attack", "attack_kind": "weapon", "count": 1, "on_hit": [*hits, *hostile]}]
        weapon_delivery = {"kind": "any", "family": None, "special_attack": False}
        reach = {"kind": "feet", "feet": 5}
    elif delivery == "attack":
        effects = [{"type": "attack", "attack_kind": "cultivation_ranged", "count": 1, "on_hit": [*hits, *hostile]}]
        reach = {"kind": "feet", "feet": max(feet, int(form["range_ft"]))}
    elif delivery in ("area", "zone") or delivery == "movement" and hits:
        size = int(form["size_ft"]) + grow
        area = {"shape": form["shape"], "size_ft": size, "centered_on_self": bool(form.get("self")),
                **({"width_ft": 5 + 2 * int(form["beside_ft"]), "to_aim": True} if delivery == "movement" else {})}
        reach = {"kind": "self"} if form.get("self") else {"kind": "feet", "feet": max(feet, int(form.get("range_ft") or 60))}
        on_success = [*([{"type": "half_damage", "applies_to": "target"}]
                        if (half or delivery != "zone") and _damage(hits) else []), *success]
        # A primary with no creature payload (e.g. a campaign-scale project)
        # has nothing for a delivery save to decide. Augments retain their own
        # saves; do not add a second, outcome-free roll before them.
        source_id = technique.get("technique_id") or primary_id
        harmful_hits = [row for row in hits if not _helps(row, source_id)]
        benefits = [row for row in hits if _helps(row, source_id)]
        # A friendly payload is not contingent on an enemy failing the delivery
        # save. Keep explicit printed scopes; a carried target benefit defaults
        # to the user/allies in this new area, separately from hostile delivery.
        benefits = [{**row, "applies_to": "allies_in_area"}
                    if row.get("applies_to") in (None, "target") else row for row in benefits]
        recipient_scope = "enemies_in_area" if harmful_hits else "creatures_in_area"
        effects = [*([{"type": "save", "applies_to": recipient_scope, "ability": save_ability, "dc": "technique_save_dc", "on_fail": harmful_hits,
                      "on_success": on_success}] if harmful_hits or on_success else []),
                   *({**row, "applies_to": "enemies_in_area"} for row in hostile)]
        repeated = copy.deepcopy(effects)
        effects += benefits
        if delivery == "zone":
            duration = copy.deepcopy(form["duration"])
        elif "persistent_zone" in augments:
            duration = copy.deepcopy(rule["persistent_zone"]["duration"])
        if delivery == "zone" or "persistent_zone" in augments:
            law = rule["domain_effect"] if "domain_effect" in augments else {}
            # The Forge prints the zone's own moments: "hostile entry/turn-start save".
            effects.append({"type": "zone", "applies_to": recipient_scope, **{k: law[k] for k in ("difficult", "inside") if k in law},
                            **({"triggers": [{"on": ["enter", "start"], "who": "hostile", "effects": repeated}]} if repeated else {})})
    elif delivery == "ward":
        damage = _damage(hits)
        lasts = {"type": "resistance", "applies_to": "target", "duration": "until_start_of_next_turn"}
        if "lingering_effect" in augments:
            _linger(lasts, int(rule["lingering_effect"]["rounds"]))
        # A state is a sign its owner's art reads later: nothing one can give to somebody else.
        gives = [effect if effect["type"] == "state" else {**effect, "applies_to": "target"} for effect in [*(row for row in hits if _helps(row, primary_id)), *base["own"]]]
        # Temporary Hit Points do not add up: of the ward's own and the art's, the greater amount stands.
        gives = [row for row in gives if row["type"] != "temp_hp" or row.get("formula") not in ("pb", "half_pb_up")]
        shield = [row for row in gives if row["type"] == "temp_hp"] or [{"type": "temp_hp", "applies_to": "target", "formula": form.get("temp_hp_formula") or "pb"}]
        effects = [*shield,
                   *([{**lasts, "damage_types": list((damage or {}).get("damage_types") or []), **({"types_from": "weapon"} if base.get("weapon") else {})}]
                     if damage or base.get("weapon") else []),
                   *(row for row in gives if row["type"] != "temp_hp")]
        reach = {"kind": "feet", "feet": int(form["range_ft"]) * (int(rule["extended_range"]["multiplier"]) if "extended_range" in augments else 1)}
    elif delivery == "movement":
        reach = {"kind": "self"}
        effects = [{"type": "movement", "applies_to": "self", "distance_ft": int(form["size_ft"]) + grow, "no_opportunity_attacks": True}]
    else:  # counter: whoever sets off its trigger saves
        effects = [*([{"type": "save", "ability": save_ability, "dc": "technique_save_dc", "on_fail": hits,
                      "on_success": []}] if hits else []), *hostile]
    if not hits and delivery != "ward":  # a talent that only helps its user carries that help
        effects += base["own"]
    if "mobility_rider" in augments:
        effects.append({"type": "movement", "applies_to": "self", "distance_ft": int(rule["mobility_rider"]["distance_ft"]), "no_opportunity_attacks": True})
    if "self_damage" in drawbacks:
        effects.append({"type": "damage", "applies_to": "self", "flat": 0, "formula": table["drawbacks"]["self_damage"]["formula"],
                        "damage_types": [table["drawbacks"]["self_damage"]["damage_type"]]})
    if "exhausting" in drawbacks:
        # "An Exhausting technique gives you 1 level of Exhaustion after the technique resolves" (Cultivator's Handbook ch. 18) -- was
        # a GM-only line (the table had no Exhaustion at all); it is a real,
        # leveled condition (-1 per level to d20 Tests, -5 ft Speed per level, dead at 6) so an AI that spams an
        # Exhausting technique actually pays for it, the same as self_damage above.
        effects.append({"type": "exhaustion", "applies_to": "self", "amount": 1,
                        "evidence": "Exhausting: 1 level of Exhaustion after the technique resolves."})
    authority = rule_json(PRINTED_PATH)
    cp, complexity = price(authority, printed.base_form(authority, form_id), primary_id, [row["talent_id"] for row in technique.get("secondary_aspect_effects") or []],
                           [printed.augment(authority, key) for key in augments], [printed.drawback(authority, key) for key in drawbacks], mechanics)
    if "backlash" in drawbacks and effects and effects[0]["type"] == "attack":
        backlash = table["drawbacks"]["backlash"]
        effects[0]["on_miss"] = [{"type": "if_missed_by", "min": int(backlash["missed_by"]), "effects": [
            {"type": "damage", "applies_to": "self", "flat": complexity["final"], "formula": backlash["formula"], "damage_types": [backlash["damage_type"]]}]}]
    stays = any(row.get("type") in _LASTS and row.get("condition") != "prone" and not (row.get("duration") or row.get("expires_on")) for row in _walk(effects))
    if not stays and not any(row.get("type") == "zone" or "conc" in str(row.get("duration")) for row in _walk(effects)):
        duration = {"kind": "instant", "amount": None, "concentration": False}  # nothing here lasts as long as the art it was taken from
    if "concentration" in drawbacks and stays:
        duration = {**duration, "concentration": True, "kind": duration.get("kind") if duration.get("kind") not in (None, "instant") else "minutes",
                    "amount": duration.get("amount") or 1}
    if any(row.get("duration") == "concentration" for row in _walk(effects)) and not duration.get("concentration"):
        duration = {"kind": "minutes", "amount": 1, "concentration": True}  # what holds while you concentrate asks it of you here too
    if form.get("follows"):
        text.append("It moves with you.")
    economy = str(technique.get("action_type") or "action").lower().replace(" ", "_")
    # A reaction Forged Technique ("Counter" base form) "expresses" its Primary Aspect Effect's own trigger (gun
    # Gun's own Brute-Gravity Counter/Berserker-Sand Counter, built to trigger exactly when Break
    # Defenses/Bone-Breaker do) -- this was hardcoded to None, so classify_trigger (combat/reaction_triggers.py)
    # could never recognize any reaction Forged Technique's trigger at all, for any character.
    trigger = primary.get("activation", {}).get("trigger") if economy == "reaction" else None
    from .factory_compiler import art_material
    materials = dict.fromkeys(map(art_material, arts))
    body, *others = materials
    mechanic = {
        "visual": {"material": body, "technique_id": known_as(technique), **({"secondary": others[0]} if others else {})},
        "schema": "TianxiaFoundry.TypedMechanic.v1", "mechanic_id": str(technique.get("technique_id") or technique.get("name")),
        "kind": "forged_technique", "name": str(technique.get("name") or "Forged Technique"), "aspect_id": primary.get("aspect_id"),
        "activation": {"economy": economy if economy in ("action", "bonus_action", "reaction") else "action", "trigger": trigger},
        "cost": [[{"resource": "cp", "amount": cp["final"], "amount_formula": None}]],
        "range": reach, "area": area, "target": {"kind": "ally_or_self"} if delivery == "ward" else None, "duration": duration, "effects": effects, "options": [],
        "description": text,
        "forged_from": primary_id, "base_form": form_id,
        "joins_aspects": any((mechanics.get(str(row.get("talent_id") or "")) or {}).get("aspect_id") not in (None, primary.get("aspect_id"))
                             for row in technique.get("secondary_aspect_effects") or []),
    }
    requirements = [row for key, row in table["drawbacks"].items() if key in drawbacks and row.get("needs")]
    if requirements:
        mechanic["activation"]["needs"] = [state for row in requirements for state in row["needs"]]
        mechanic["requirements"] = [row["line"] for row in requirements]
    if weapon_delivery:
        mechanic["weapon_delivery"] = weapon_delivery
    if hostile:
        mechanic["augment_effects"] = copy.deepcopy(hostile)  # what its Augments add, each behind its own save (as_reaction)
    if technique.get("design_policy") == "single_resolution_v1":
        # New designs opt into the creation policy. Existing character records
        # retain their interpretation until the owner chooses to refresh them.
        from character_creation.constructed_arts.forge_design import restructure
        mechanic = restructure(mechanic)
    if "additional_target" in augments and (delivery in ("weapon", "attack", "ward")):
        # The same again on one more creature within the technique's reach, chosen as it is used.
        whom = {"who": "ally", "sight": False} if delivery == "ward" else {"who": "hostile", "prefer": "all_hostile", "action_reach": True}
        again = [row for row in mechanic["effects"] if row.get("applies_to") in (None, "target")]
        mechanic["effects"].append({"type": "extra_targets", "count": int(rule["additional_target"]["count"]), "exclude_first": True, **whom, "effects": copy.deepcopy(again)})
    if delivery == "movement" and area:
        mechanic["effects"].insert(0, {"type": "move_to_aim", "applies_to": "self", "straight": True, "distance_ft": area["size_ft"], "beside_ft": int(form["beside_ft"])})
    return mechanic


#: What a talent's answer to an event costs and how often it comes; a technique built on it has its own.
_OWN_TERMS = {"effects", "name", "optional", "costs", "costless_when", "limit", "once_group", "free", "self"}


def as_reaction(technique: dict[str, Any], mechanic: dict[str, Any], mechanics: dict[str, Any]) -> dict[str, Any] | None:
    """A Reaction Forged Technique (a Counter, "reaction against a trigger", or one forged with Reaction Activation) as a
    reaction the table can run. Its trigger: the one written on the record ("trigger"), else the Primary Aspect Effect's own printed trigger
    when that effect is itself a Reaction (Arrow-Turning Breath: "A creature you can see within 30 feet is hit by an
    ordinary ranged weapon attack"). A Counter expressing a Reaction does what that Reaction prints, plus what its
    Augments add. None when no trigger is known: the GM's (the records do not name one)."""
    primary_id = str((technique.get("primary_aspect_effect") or {}).get("talent_id") or "")
    primary = mechanics.get(primary_id) or {}
    activation = primary.get("activation") or {}
    trigger = str(technique.get("trigger") or (technique.get("table_choices") or {}).get("trigger") or "").strip()
    reading = rules()["triggers"].get(trigger)
    # A Counter elevates ANY Primary Aspect Effect into a reaction (that is what choosing the "counter" Base Form, or
    # a Reaction Activation augment, means) -- the technique's own activation is already "reaction" by then
    # (mechanic_for's ``economy``), whatever the primary talent's own printed economy is. Gun's Brute-Gravity Counter
    # borrows Break Defenses' printed "Whenever you successfully shove a creature" even though Break Defenses itself
    # is a passive; only a Counter that borrows an already-Reaction primary (Arrow-Turning Breath) also borrows that
    # primary's own effects (below) instead of the save wrapped around its payload by mechanic_for.
    has_trigger = any(activation.get(key) for key in ("trigger", "trigger_reading", "trigger_events", "classification"))
    reacts = activation.get("economy") == "reaction" and has_trigger  # primary is itself a Reaction we can express directly
    events = [row for row in primary.get("effects") or [] if row.get("type") == "on_event"] if not trigger and not reacts else []
    if events:
        # The talent answers an event: so does the technique, for its CP and the Reaction, with what that event delivers.
        rows = []
        for event in events:
            carried = mechanic_for(technique, {**mechanics, primary_id: {**primary, "effects": [event]}})
            if carried and carried["effects"]:
                states = event.get("self") or []
                rows.append({**{key: copy.deepcopy(value) for key, value in event.items() if key not in _OWN_TERMS},
                             "name": mechanic["name"], "optional": True, "costs": [{"resource_id": "cp", "amount": mechanic["cost"][0][0]["amount"]}],
                             "self": [*([states] if isinstance(states, str) else states), "can_react"],
                             "effects": [{"type": "with_reaction", "effects": carried["effects"]}]})
        return {**copy.deepcopy(mechanic), "effects": rows} if rows else None
    borrowed = not trigger and has_trigger
    if not trigger and not borrowed:
        return None
    out = copy.deepcopy(mechanic)
    out["activation"] = {**activation, "economy": "reaction", "source": "forged"} if borrowed else {"economy": "reaction", "trigger": trigger, "source": "forged", **({"trigger_reading": reading} if reading else {})}
    if needs := mechanic["activation"].get("needs"):
        out["activation"]["needs"] = needs
    if borrowed:
        out["mechanic_id"] = primary.get("mechanic_id")  # the reviewed reading of that trigger (combat/reaction_triggers.py)
    if mechanic.get("base_form") == "counter" and reacts and not technique.get("trigger"):
        out["effects"] = [*copy.deepcopy(primary.get("effects") or []), *copy.deepcopy(mechanic.get("augment_effects") or [])]
        out["options"] = copy.deepcopy(primary.get("options") or [])
        if technique.get("design_policy") == "single_resolution_v1":
            from character_creation.constructed_arts.forge_design import restructure
            out = restructure(out)
    if mechanic.get("base_form") == "ward":  # it covers whoever was struck, not the one who struck
        struck = "ally" if any(row["kind"] in ("ally_hit", "ally_attacked") for row in reading or ()) else "self"
        for row in out["effects"]:
            row["applies_to"] = struck if row.get("applies_to") == "target" else row.get("applies_to")
    return out


def event_reactions(owner_sheet: dict[str, Any], mechanics: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Its Reaction techniques that answer an event of the talent they are built on, by technique id."""
    found = {}
    for technique in owner_sheet.get("forged_techniques") or []:
        if isinstance(technique, dict) and str(technique.get("action_type") or "").lower() == "reaction":
            technique = {**technique, "technique_id": known_as(technique)}
            mechanic = mechanic_for(technique, mechanics)
            reaction = as_reaction(technique, mechanic, mechanics) if mechanic else None
            if reaction and all(row.get("type") == "on_event" for row in reaction["effects"]):
                found[technique["technique_id"]] = reaction
    return found


def known_as(technique: dict[str, Any]) -> str:
    return str(technique.get("technique_id") or technique.get("record_id") or technique.get("name") or "Forged Technique")


# Secondary Aspect Effect fit (Grow Forge menu). Judged with the same payload() and mechanic_for() the compiler uses;
# only the delivery rules below are added, derived from each effect's applies_to recipient.
_FOE_SCOPES = {"target", "enemies_in_area", "creatures_in_area", "other_creatures_in_area", "chosen_enemies_in_area", "attacker"}
_AREA_SCOPES = {"enemies_in_area", "creatures_in_area", "other_creatures_in_area", "chosen_enemies_in_area", "allies_in_area"}


def _printed(mechanic: dict[str, Any]) -> list[dict[str, Any]]:
    return [*(mechanic.get("effects") or []), *(row for option in mechanic.get("options") or [] for row in option.get("effects") or [])]


def _raw_rows(effects: Any) -> Iterator[dict[str, Any]]:
    """Every effect row of a talent as authored, including zone trigger rows that payload() may not carry."""
    for row in _walk(effects):
        yield row
        for trigger in row.get("triggers") or []:
            if isinstance(trigger, dict):
                yield from _raw_rows(trigger.get("effects"))


def secondary_fit(form_id: str, primary_id: str, candidate_id: str, mechanics: dict[str, Any],
                  table: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Whether talent candidate_id can be a Secondary Aspect Effect of Base Form form_id on Primary primary_id.

    Returns (fits, reason). reason is plain words for hover text, empty when it fits. Read-only: saved techniques
    and their compile are unchanged."""
    table = table or rules()
    form = table["forms"].get(form_id)
    if form is None:
        return False, "Unknown Base Form."
    candidate = mechanics.get(candidate_id)
    primary = mechanics.get(primary_id)
    if not candidate or not primary:
        return False, "This talent has no typed effect to carry."
    if candidate.get("aspect_id") == primary.get("aspect_id"):
        return False, "One effect per Aspect."
    carried = payload(candidate)
    if carried.get("rejected"):
        return False, str(carried["rejected"])
    if carried.get("success"):
        return False, "It needs a save branch the Forge cannot combine."
    # A secondary has to contribute at least one effect that payload() actually carries.
    # An empty carried payload is not a legal Aspect Effect just because mechanic_for()
    # can still construct a technique around the primary.
    if not carried.get("effects") and not carried.get("own"):
        return False, "This effect has nothing the Base Form can carry."
    raw = list(_raw_rows(_printed(candidate)))
    delivery = form["delivery"]
    scopes = {str(row.get("applies_to")) for row in _walk([*carried.get("effects", []), *carried.get("own", [])])}
    if delivery == "ward" and scopes & _FOE_SCOPES and not all(_helps(row, candidate_id) for row in carried["effects"]):
        return False, "A Ward protects its user and allies; this effect would reach a foe or target."
    if delivery in ("weapon", "attack", "area", "zone", "movement") and scopes == {"self"}:
        return False, "This delivery affects foes; the effect only helps its user."
    if delivery in ("weapon", "attack") and any(row.get("applies_to") in _AREA_SCOPES for row in raw):
        return False, "It affects an area; a single strike cannot carry it."
    probe_form = {"form_id": form_id, "display_name": form_id}
    technique = {"name": "Fit probe", "base_form": probe_form, "primary_aspect_effect": {"talent_id": primary_id},
                 "secondary_aspect_effects": [{"talent_id": candidate_id, "talent_name": candidate.get("name")}],
                 "augments": [], "drawbacks": [], "action_type": "action"}
    # Tag a throwaway copy of the candidate's actual rows, not the mechanic or
    # rider text. This proves a row survives this delivery (Ward and Movement
    # can discard a perfectly valid extracted payload). Never mutate authority.
    tagged = copy.deepcopy(candidate)
    for effect in _raw_rows(_printed(tagged)):
        effect["_forge_fit_probe"] = True
    compiled = mechanic_for(technique, {**mechanics, candidate_id: tagged}, table)
    if compiled is None:
        return False, "The rules do not let these Aspects combine on this Base Form."
    delivered = list(_raw_rows(compiled.get("effects")))
    survives = any(row.get("_forge_fit_probe") for row in delivered)
    # A Ward deals no damage: it takes the damage types as its Resistance.
    damage_types = {kind for row in _walk(carried.get("effects"))
                    if row.get("type") in ("damage", "extra_damage")
                    for kind in row.get("damage_types") or []}
    survives = survives or any(
        row.get("type") == "resistance"
        and damage_types.intersection(row.get("damage_types") or [])
        for row in delivered)
    if not survives:
        return False, "This Base Form drops the secondary effect instead of applying it."
    return True, ""
