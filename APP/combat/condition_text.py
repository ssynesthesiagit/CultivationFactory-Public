"""What each condition does, for the table's hover.

A condition says the Bible passage that defines it, where the "bible" map in combat/rules/typed_conditions.json names
one, and otherwise the engine's own rule for it (attack modes, Speed 0, no actions or reactions, saving-throw modes).
With neither it has no sentence: the ability's own card is on the same hover.

Every surface reads from here: /api/tabletop/conditions for the sheet, and zone_readings() for the lasting-area
reader's generated copy.
"""

from __future__ import annotations

import copy
import re
import threading
from pathlib import Path
from typing import Any

from non_aspect_authority.subpath_excerpts import bible_line_span, bible_section

from . import chosen_system, effect_eligibility as menus
from .typed_executor import rules, CONDITION_PREFIX
from .display_text import ends_sentence, one_paragraph, plain

_BIBLE = Path(__file__).resolve().parents[1] / "authority/bible"


def passage(where: dict[str, str]) -> str:
    """The printed words one locator names, label and all: a heading's section, or a line with the list under it."""
    if "heading" in where:
        return bible_section(where["file"], where["heading"]).text
    lines = (_BIBLE / where["file"]).read_text(encoding="utf-8").splitlines()
    start = where["line"]
    first = last = next(no for no, line in enumerate(lines) if line.startswith(start))
    if not start.startswith("|"):
        bullet = "  - " if start.startswith("- ") else "- "
        while lines[last + 1].startswith(bullet) or (not lines[last + 1] and lines[last + 2].startswith(bullet)):
            last += 1
    return bible_line_span(where["file"], first + 1, last + 1).text


def _definition(text: str) -> str:
    """The passage without its list marker, and without a table cell or bold label that is only the name."""
    if text.startswith("|"):
        return text.split("|")[2].strip()
    return re.sub(r"^(?:- (?:\*\*[^*(]+:\*\*\s*)?|\d+\. )", "", text)


def mechanics(rule: dict[str, Any]) -> list[str]:
    """The engine's rule for a condition, in words."""
    lines: list[str] = []
    mode = {"ADVANTAGE": "Advantage", "DISADVANTAGE": "Disadvantage"}
    if rule.get("no_actions"):
        lines.append("It can't take actions")
    if rule.get("critical_hit_within_ft"):
        lines.append(f"A hit by an attacker within {rule['critical_hit_within_ft']} feet is a critical hit")
    if rule.get("no_reactions"):
        lines.append("It can't take Reactions")
    if rule.get("empty_turns"):
        lines.append("It can do nothing in its own turn, only when it gets a beat" + (", and then without a Bonus Action" if rule["empty_turns"] == "no_bonus" else ""))
    if rule.get("speed_zero"):
        lines.append("Its Speed is 0")
    if "speed_at_most" in rule:
        lines.append(f"Its Speed is {rule['speed_at_most']} feet at most")
    if rule.get("speed_halved"):
        lines.append("Its Speed is halved")
    if rule.get("attacks_have") in mode:
        qualifier = ' while it can see the source of its fear' if rule.get('roll_modes_require_source_visible') else ''
        lines.append(f"Its attack rolls have {mode[rule['attacks_have']]}{qualifier}")
    if rule.get("weapon_attacks_have") in mode:
        lines.append(f"Its weapon attack rolls have {mode[rule['weapon_attacks_have']]}")
    if rule.get("ranged_attacks_have") in mode:
        lines.append(f"Its ranged attack rolls have {mode[rule['ranged_attacks_have']]}")
    if rule.get("ranged_attacked_with") in mode:
        lines.append(f"Ranged attack rolls against it have {mode[rule['ranged_attacked_with']]}")
    if rule.get("held_to_nearest_foe"):
        lines.append("Its attacks against any but its nearest foe have Disadvantage, and it can't willingly move farther from that foe")
    if rule.get("bars_system"):
        lines.append("It can't use " + ("any of its cultivation" if rule["bars_system"] is True else "its " + _listed([chosen_system.label(system) for system in rule["bars_system"]])))
    if rule.get("immunity_lost"):
        lines.append("It has no Immunity to " + _listed([str(kind).title() for kind in rule["immunity_lost"]]) + " damage")
    if rule.get("resistance_lost"):
        lines.append("It has no Resistance to " + _listed([str(kind).title() for kind in rule["resistance_lost"]]) + " damage")
    if rule.get("condition_immunity_lost"):
        lines.append("It can be " + _listed([str(name).replace("_", " ").title() for name in rule["condition_immunity_lost"]]) + " again")
    if isinstance(rule.get("special_speeds_lost"), list):
        lines.append("It can't " + _listed(rule["special_speeds_lost"]))
    if rule.get("no_draw"):
        lines.append("It can't draw this weapon")
    if rule.get("bars_named"):
        lines.append(f"It can't use an ability of {', '.join(rule['bars_named'])}")
    if rule.get("attacks_beyond"):
        lines.append(f"Its attacks at anyone more than {rule['attacks_beyond']['feet']} feet away have {mode[rule['attacks_beyond']['mode']]}")
    if rule.get("attacks_others_have") in mode:
        lines.append(f"Its attacks against anyone but its grappler have {mode[rule['attacks_others_have']]}")
    if rule.get("attacked_beyond"):
        lines.append(f"Attacks against it from more than {rule['attacked_beyond']['feet']} feet away have {mode[rule['attacked_beyond']['mode']]}")
    if rule.get("attacked_with") in mode:
        lines.append(f"Attack rolls against it have {mode[rule['attacked_with']]}")
    if rule.get("attacked_with_if_attacker_visible") in mode:
        lines.append(f"Attack rolls against it have {mode[rule['attacked_with_if_attacker_visible']]} if it can see the attacker")
    if rule.get("disabled_if_incapacitated_or_speed_zero"):
        lines.append("These benefits are lost if it is Incapacitated or its Speed is 0")
    if rule.get("attacked_within_5ft") in mode:
        lines.append(f"Attacks against it from within 5 feet have {mode[rule['attacked_within_5ft']]}")
    if rule.get("attacked_from_below"):
        lines.append(f"Attacks against it from below have {mode[rule['attacked_from_below']]}")
    if rule.get("attacked_beyond_5ft") in mode:
        lines.append(f"Attacks against it from farther away have {mode[rule['attacked_beyond_5ft']]}")
    saves = rule.get("save_mode") or {}
    fails = [ability for ability, how in saves.items() if how == "AUTO_FAIL"]
    if fails:
        lines.append(f"It automatically fails {' and '.join(_ability(ability) for ability in fails)} saving throws")
    if len(saves) == 6 and len(set(saves.values()) & set(mode)) == 1 == len(set(saves.values())):
        lines.append(f"{mode[saves['STR']]} on every saving throw")
        saves = {}
    for ability, how in saves.items():
        if how in mode:
            lines.append(f"{mode[how]} on {_ability(ability)} saving throws")
    if rule.get("saves_against_it") in mode:
        lines.append(f"Saving throws against its {' and '.join(rule.get('saves_against_of') or ['techniques'])} have {mode[rule['saves_against_it']]}")
    if rule.get("cant_hear"):
        lines.append("It can't hear: effects that need hearing don't reach it")
    if rule.get("ends_on_stand_up"):
        lines.append("Standing up ends it and costs half its Speed (round down); it can't stand with Speed 0")
    if rule.get("damage_resistances") == ["ALL"]:
        lines.append("It takes half damage from every damage type")
    elif kinds := [str(kind).title() for kind in (rule.get("damage_resistances") or ())]:
        # A condition that names its resisted kinds, as data rather than as prose (as the damage defences
        # read it): say which, so the pill tells the player what it does.
        lines.append("It takes half damage from " + _listed(kinds) + " damage")
    if rule.get("remain_at_one"):
        lines.append("Nothing brings it below 1 Hit Point")
    if rule.get("dies_of"):
        lines.append("Nothing but one type of damage, which is doubled against it, brings it below 1 Hit Point")
    if rule.get("no_distance"):
        lines.append("Every creature in the fight is 5 feet from every other")
    if rule.get("no_vulnerability"):
        lines.append("It is not vulnerable to " + _listed([str(kind).title() for kind in rule["no_vulnerability"]]) + " damage")
    if "poisoned" in (rule.get("condition_immunities") or ()):
        lines.append("It can't become Poisoned")
    if cut := rule.get("cp_regain"):
        lines.append("It regains half the CP it otherwise would" if cut.get("half") else f"It regains {'that many' if cut['less'] == 'pb' else cut['less']} CP less each time it regains any")
    if rule.get("no_cp_regain"):
        lines.append("It can't regain CP (Qi, Stamina, Resonance)" + _one_system(rule["no_cp_regain"]))
    if rule.get("cost_plus"):
        plus = rule["cost_plus"]
        lines.append({"next": f"Its next {'spoken ' if plus.get('voiced') else ''}technique costs", "first_each_turn": "The first technique it pays for each turn costs"}.get(
            plus.get("only"), "Its techniques cost") + f" {_dearer(plus)} Cultivation Points" + _one_system(plus))
    if rule.get("cp_cap"):
        cap = rule["cp_cap"]
        lines.append(f"It can't spend more than {str(cap['most']).replace('pb', 'your Proficiency Bonus in')} Cultivation Points " + ("in one turn" if cap.get("per") == "turn" else "on one technique")
                     if cap["most"] else "It can't spend Cultivation Points")
    if rule.get("no_regeneration"):
        lines.append("It regains no Hit Points from regeneration")
    if rule.get("mends_only_with"):
        lines.append("It can give nobody Hit Points in any other way")
    if "own" in (rule.get("healing_denied") if isinstance(rule.get("healing_denied"), list) else ()):
        lines.append("It regains no Hit Points from its own healing")
    if each := rule.get("full_healing"):
        lines.append(f"Every die it rolls to heal another creature shows its highest number and costs it {each} Hit Points, which nothing lessens")
    if rule.get("healing_denied") is True:
        lines.append("It can't regain Hit Points")
    if rule.get("temp_hp_denied"):
        lines.append("It can't gain Temporary Hit Points")
    if times := rule.get("healing_minus_source_pb"):
        lines.append(f"It regains fewer Hit Points: {'twice ' if times == 2 else ''}the Proficiency Bonus of whoever caused this is taken off")
    if rule.get("no_cost_reduction"):
        lines.append("It can't reduce what its techniques cost")
    if rule.get("damage_halved"):
        lines.append("It deals half damage")
    if rule.get("weapon_damage_halved"):
        lines.append("Its weapons deal half damage")
    if rule.get("no_weapon_damage"):
        lines.append("Its weapons deal no damage")
    if rule.get("critical_with_disadvantage"):
        lines.append("Its hits rolled with Disadvantage are Critical Hits")
    if more := rule.get("maximums_add"):
        lines.append(f"Each of its damage and healing dice that shows its highest number adds {more['dice']} more of the same kind, and so on; "
                     f"each added die that shows a 1 costs it 1d6 {more['one_burns'].title()} damage")
    if smaller := rule.get("sizes_smaller"):
        lines.append(f"It is {smaller} size{'s' * (smaller > 1)} smaller")
    if rule.get("feet_apart"):
        lines.append(f"The two creatures measured together are {rule['feet_apart']} feet apart, wherever they stand")
    if rule.get("structures_bare"):
        lines.append("Its walls and structures have no Resistance or Immunity")
    if rule.get("damage_retuned"):
        lines.append("; ".join(f"Its {old} damage is {new} damage" for old, new in rule["damage_retuned"].items()))
    if rule.get("armor_unrefined"):
        lines.append("Its armor and Shield have no magic bonus")
    if rule.get("shield_useless"):
        lines.append("Its Shield adds nothing to its AC")
    if rule.get("cover"):
        lines.append("It has Half Cover (+2 to AC and Dexterity saving throws)" if rule["cover"] == 2
                     else "It has Three-Quarters Cover (+5 to AC and Dexterity saving throws)")
    if rule.get("no_cp_spend"):
        from .resource_labels import resource_name
        pools = "CP" if rule["no_cp_spend"] is True else "CP, any other store of it or a charge" if rule["no_cp_spend"] == "all" else _listed([resource_name(pool) for pool in rule["no_cp_spend"]])
        lines.append(f"It can't spend {pools}")
    if rule.get("fall_damage_immune"):
        lines.append("It takes no falling damage")
    if rule.get("death_saves_held"):
        lines.append("Damage causes it no failed death saving throws")
    if traced := rule.get("traced"):  # True and a million feet: wherever it is
        lines.append("Whoever caused this knows where it is" + (f" within {traced} feet" if 1 < traced < 1_000_000 else ""))
    if rule.get("sees_from"):
        lines.append("It also sees and hears from the place of its creatures")
    if turned := rule.get("damage_turned"):
        lines.append(("Its next technique's damage" if turned.get("first") else "Its damage")
                     + " becomes " + _listed([kind.title() for kind in turned["into"]]) + (" damage" if len(turned["into"]) == 1 else " damage, whichever it chooses"))
    if rule.get("reroll_damage"):
        lines.append("It rolls the lowest damage dice of its techniques again")
    if names := rule.get("condition_immunities_below"):
        if states := [name.title() for name in names if name != "no_cp_regain"]:
            lines.append("Nobody of a lower Cultivation Level can make it " + _listed(states))
        if "no_cp_regain" in names:
            lines.append("Nobody of a lower Cultivation Level can stop it from regaining CP")
    if rule.get("no_unseen_advantage"):
        lines.append("Being unseen gives it no Advantage on attack rolls against whoever caused this or their allies")
    if rule.get("turns_back_ft"):
        lines.append(f"Its first walk each turn leads up to {rule['turns_back_ft']} feet the opposite way instead")
    if rule.get("farther_ft"):
        lines.append(f"Its targets count as {rule['farther_ft']} feet farther away for its attacks and hostile techniques")
    if rule.get("approach_extra_ft"):
        lines.append(f"Every 5 feet it moves toward another creature costs {rule['approach_extra_ft']} extra feet")
    if rule.get("away_extra_ft"):
        lines.append(f"Every 5 feet it moves away from that creature costs {rule['away_extra_ft']} extra feet")
    if rule.get("step_extra_ft"):
        lines.append(f"Every 5 feet it moves costs {rule['step_extra_ft']} extra feet")
    if rule.get("searched_from_outside") in mode:
        lines.append(f"Perception checks to find it from outside the area have {mode[rule['searched_from_outside']]}")
    if rule.get("no_dash"):
        lines.append("It can't benefit from the Dash action")
    if rule.get("escape_checks") in mode:
        lines.append(f"Its checks to escape a Grapple have {mode[rule['escape_checks']]}")
    if rule.get("only_actions"):
        lines.append(f"It can only move and take the {_listed([name.capitalize() for name in rule['only_actions']])} actions")
    if rule.get("unshaken_by") == "any":
        lines.append("No damage breaks its Concentration")
    if rule.get("turn_after_carrier"):
        lines.append("Its turn comes right after the turn of whoever carries it")
    if rule.get("no_bonus_actions"):
        lines.append("It can't take Bonus Actions")
    if rule.get("ends_on_damage"):
        lines.append("Any damage ends it")
    if rule.get("one_act"):
        lines.append("It can take an Action or a Bonus Action, not both")
    if rule.get("one_attack"):
        lines.append("It makes one attack at most with an action")
    if rule.get("searched_beyond"):
        lines.append(f"{mode[rule['searched_beyond']['mode']]} on Perception checks to find it from {rule['searched_beyond']['feet']} feet or farther")
    if rule.get("hide_inside"):
        lines.append(f"It can Hide inside your {_listed(rule['hide_inside']).title()} even while seen")
    if rule.get("damage_becomes"):
        lines.append(f"All damage you deal is {rule['damage_becomes']} damage")
    if rule.get("unhindered"):
        lines.append("Nothing hostile can hinder you with a condition or a penalty")
    if rule.get("unharmed_by"):
        lines.append(f"{'' if rule.get('anyones') else 'Your '}{_listed(rule['unharmed_by']).title()} neither harms nor hinders it")
    if rule.get("untouched_by"):
        lines.append("The one technique it was scratched with does nothing to it")
    if rule.get("muffles"):
        lines.append("Disadvantage to hear it; its heavy armor gives no Stealth Disadvantage")
    if moves := rule.get("no_wheel_moves"):
        lines.append("It can use only one Move" if moves == "second" else "It can't use the Moves of its Wheels")
    if rule.get("no_teleport"):
        lines.append("It can't teleport, and can't be teleported or summoned")
    if rule.get("played_by_another"):
        lines.append("Somebody else moves its body: it can strike although it can't act")
    if rule.get("no_summoning"):
        lines.append("It can't summon anything")
    if barred := rule.get("no_attacks"):
        lines.append("It can't attack" + {"weapon": " with a weapon", "body": " with its body, grapple or shove", "blows": " with a weapon or its body, grapple or shove"}.get(barred, ""))
    if rule.get("no_harm_to"):
        lines.append("It can't aim a hostile action at " + ("anybody" if rule["no_harm_to"] == "all" else "the creature named to it"))
    if rule.get("harms_nobody"):
        lines.append("It deals nobody damage, and neither does what it has called")
    if many := rule.get("swarm"):
        lines.append(f"It is a {many['size']} swarm that shares its space with anybody. A blow kills one of them, a Critical Hit "
                     f"{many['critical']}, an area {many['area']} or {many['saved']} on a successful save, a fall none")
    if isinstance(rule.get("items_suppressed"), dict):
        lines.append("None of its other treasures work")
    if rule.get("only_this_one"):
        lines.append("Whoever caused this can harm nobody else while it lasts")
    if rule.get("knows_giver"):
        lines.append("It always knows where whoever caused this is")
    if rule.get("strikes_giver"):
        lines.append("Its melee attacks reach whoever caused this, wherever they are")
    if over := rule.get("passed_over"):
        lines.append("Nothing hostile can be aimed at it" + {"friends": " by whoever sees one of its friends", "afar": " from more than 10 feet away"}.get(over, "") + "; areas reach it")
    if rule.get("no_crossing"):
        lines.append(f"It can't willingly cross the edge of the {rule['no_crossing'].title()}")
    if "target_within_ft" in rule:
        lines.append(f"It can affect only creatures within {rule['target_within_ft']} feet of it")
    if rule.get("loses_cover"):
        lines.append("It has no Cover")
    if rule.get("no_jumping"):
        lines.append("It can't jump")
    if rule.get("flight_disabled"):
        lines.append("It can't fly" + (" unless it can hover" if rule.get("flight_disabled_unless_hover") else ""))
    if rule.get("teleport_save"):
        kept = rule["teleport_save"]
        lines.append("It can't teleport" + (f" more than {kept['beyond_ft']} feet away" if kept.get("beyond_ft") else "")
                     + (" without passing a Cultivation Check" if kept.get("check") else f" without passing a {_ability(kept['ability'])} save"))
    if rule.get("holds_fast"):
        lines.append("It can't be pushed or pulled by anyone whose save DC isn't higher than that of whoever anchored it")
    if "flight_ceiling_ft" in rule:
        lines.append(f"It can't fly higher than {rule['flight_ceiling_ft']} feet above the ground")
    if rule.get("no_unwilling_teleport"):
        lines.append("Nobody can teleport it against its will")
    if rule.get("no_willing_teleport") and not rule.get("no_teleport"):
        lines.append("It can't teleport willingly, but can be teleported against its will")
    if rule.get("no_incorporeal"):
        lines.append("It can't become Incorporeal")
    if "calls_within_ft" in rule:
        lines.append(f"It can't call an item back from more than {rule['calls_within_ft']} feet away")
    if rule.get("jump_halved"):
        lines.append("It jumps half as far")
    if rule.get("falls_last"):
        lines.append(f"Within {rule['falls_last']} feet of whoever keeps the book it doesn't fall while one of those in it has more than 1 Hit Point")
    if rule.get("fights_at_zero"):
        lines.append("It keeps fighting at 0 Hit Points")
    if rule.get("sees_through_illusions"):
        lines.append("Illusions do not fool it")
    if feet := rule.get("forced_movement_ft"):
        lines.append(f"Pushes and pulls move it {abs(feet)} feet {'farther' if feet > 0 else 'less'}")
    if rule.get("no_cp_reactions"):
        lines.append("It can't spend CP on Reactions, Counter effects or defensive Aspect effects")
    for skill, how in (rule.get("check_mode") or {}).items():
        if how in mode:
            label = 'ability' if skill == 'ALL' else _ability(skill)
            qualifier = ' while it can see the source of its fear' if rule.get('roll_modes_require_source_visible') else ''
            lines.append(f"{mode[how]} on {label} checks{qualifier}")
    if rule.get("save_dc"):
        lines.append(f"Its Save DCs change by {rule['save_dc']:+d}")
    if rule.get("spares_empty_pool"):
        lines.append("The next Cultivation Point pool it empties gives no Exhaustion")
    if extra := rule.get("more_concentration"):
        lines.append(f"It can hold {extra} more technique{'s' * (extra > 1)} by Concentration")
    if unbroken := rule.get("unbroken_concentration"):
        lines.append("Nothing done to it can break its Concentration" + ("" if unbroken is True else " on that one technique"))
    if rule.get("concentration_dc"):
        lines.append("Its next Concentration save is against all the damage, not half, and a failure ends everything it holds")
    if rule.get("no_hide"):
        lines.append("It can't Hide")
    if wheel := rule.get("closed_wheel"):
        lines.append(f"Its {wheel} Wheel has no Move; the Move of its {rule['double_wheel']} Wheel can be used twice a round")
    if rule.get("concentration_mode") in mode:
        lines.append(f"{mode[rule['concentration_mode']]} on Concentration saving throws")
    if (rule.get("save_against") or {}).get("of_source"):
        lines.append(f"{mode[rule['save_against']['mode']]} on {'its next saving throw' if rule['save_against'].get('next') else 'saving throws'} against the abilities of whoever caused this")
    if rule.get("temp_hp_halved"):
        lines.append("Temporary Hit Points it gains are halved")
    if rule.get("healing_halved"):
        lines.append("Hit Points it regains are halved")
    if top := rule.get("healing_to"):
        lines.append("It can't regain Hit Points above " + ("half its maximum" if top == "half" else str(top)))
    if rule.get("no_dodge"):
        lines.append("It can't take the Dodge action")
    if rule.get("no_disengage"):
        lines.append("It can't take the Disengage action")
    if rule.get("no_invisible"):
        lines.append("It can't turn Invisible")
    if {"visual_concealment", "sound_reliance"} <= set(rule.get("hiding_denied") or ()):
        lines.append("It can't Hide")
    if rule.get("blind_to_source"):
        lines.append("It can't see whoever caused this")
    if rule.get("loses_senses"):
        lines.append("It has lost " + _listed(rule["loses_senses"]))
    if rule.get("no_hide_near_source_ft"):
        lines.append(f"It can't Hide within {rule['no_hide_near_source_ft']} feet of whoever caused this without Total Cover")
    if rule.get("immunity_as_resistance"):
        named = rule["immunity_as_resistance"]
        lines.append("Its damage Immunities count as Resistance" if named is True else f"Its Immunity to {_listed([name.lower() for name in named])} damage counts as Resistance")
    if rule.get("no_advantage"):
        lines.append("It can't have Advantage on attack rolls")
    if rule.get("no_advantage_against_source"):
        lines.append("It can't have Advantage on attack rolls against whoever caused this")
    companions = {"no_temp_hp": "It can't gain Temporary Hit Points", "no_invisible": "It can't turn Invisible"}
    lines.extend(companions[name] for name in rule.get("companions") or [] if name in companions)
    return lines


def _dearer(plus: dict[str, Any]) -> str:
    """How much more or less a "cost_plus" rule makes something cost: "2 more", "half as many"."""
    amount = plus.get("amount")
    if plus.get("half"):
        return "half as many"
    if isinstance(amount, str):  # before it is on a creature: "-pb", "-double_pb"
        return f"{'twice ' if 'double' in amount else ''}your Proficiency Bonus fewer"
    return f"{abs(amount)} {'more' if amount > 0 else 'fewer'}"


def _one_system(rule: Any) -> str:
    return f" (only its {chosen_system.label(rule['of'])})" if isinstance(rule, dict) and rule.get("of") else ""


def _listed(words: list[str]) -> str:
    """A readable list: "Acid and Cold", "Acid, Cold and Fire"."""
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def _ability(code: str) -> str:
    return {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution", "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}.get(code, code)


_TABLE: list = [None, {}]  # the rules snapshot the table was built from, and the table
_TABLE_LOCK = threading.Lock()


def condition_table() -> dict[str, dict[str, Any]]:
    """{condition key: {"name", "reading", "mechanics", ...}}: read it, never change it (all_conditions() copies).

    Built once per rules snapshot (the sheet asks for it once per attack button)."""
    source = rules()
    with _TABLE_LOCK:
        if _TABLE[0] is not source:
            _TABLE[:] = source, _table(source)
        return _TABLE[1]


def _table(source: dict[str, Any]) -> dict[str, dict[str, Any]]:
    table, aliases, bible = source["conditions"], source["condition_aliases"], source["bible"]
    out = {}
    for key in sorted(set(table) | set(aliases)):
        canonical = aliases.get(key, key)
        rule = dict(table.get(canonical) or {})
        # A pill colour alone is not a description: those trackers get their detail from their own row.
        if set(rule) == {"pill_tone"} and canonical not in bible:
            continue
        lines = mechanics(rule)
        out[key] = {"name": canonical.replace("_", " ").title(),
                    "reading": plain(_definition(passage(bible[canonical]))) if canonical in bible else "",
                    # The printed passage already says everything the engine applies.
                    "mechanics": [] if canonical in bible else lines,
                    "automated": bool(lines), "rule": rule}
    return out


def all_conditions() -> dict[str, dict[str, Any]]:
    """A private copy of the condition table."""
    return copy.deepcopy(condition_table())


def condition_reading(key: str) -> tuple[str, str] | None:
    """One condition's name and Bible words, without copying the whole table."""
    row = condition_table().get(key)
    return (row["name"], row["reading"]) if row else None


def zone_readings() -> dict[str, str]:
    """{condition key: what a lasting area says about it}; a condition with no sentence shows its name."""
    out: dict[str, str] = {}
    for key, row in condition_table().items():
        text = row["reading"] or one_paragraph("\n".join(row["mechanics"]))
        if text:
            out[key] = text if ends_sentence(text) else text + "."
    return out


"""Chosen afflictions and the condition words they show.

Chosen afflictions that last together (combat/effect_eligibility.py).

Shared public helper: consumed by qi_path.py (repeat_one_effect). Its exported functions are
the stable cross-plugin API; private helpers stay private.

"Failed Save: Choose two symptoms. The symptoms last for the duration. At the end of each of the target's turns, it repeats the
saving throw, ending both symptoms on itself on a success" (Symptom Cascade), "Choose two Venom Effects ... ending all Venom
Effects from this talent on a success" (Five-Venom Formula), "Choose three seals ... ending one seal of its choice on a success"
(Nine-Bell Meridian Palm).  The picks come from the ability's choose-N menu (menus.py); what makes them ONE thing is that a
single repeat saving throw ends them (all of them, or one of them), so the picks are put on the target as ONE condition
("condition:typed.affliction") that carries everything the picks do:

    {"type": "affliction", "applies_to": "target", "menu": "<menu id>", "duration": "concentration",
     "repeat_save": {"ability": "con", "ends": "all"|"one"},           # optional: the repeat saving throw at the end of its turns
     "menu_success": true,                                             # "Successful Save: choose one" -- the first pick only
     "parts": {"<option label>": {"rule": {...}, "speed": -20, "ac": -1, "healing_minus": "pb",
                                  "periodic": {"dice": {"count": 2, "sides": 8}, "types": ["necrotic"]}}}}

What a part may carry (each is read where the engine already reads it; nothing here rolls a save or damage on its own account
except the two turn hooks below):
- ``rule``: a condition rule row (combat/typed_executor.py condition_rules): ``no_reactions``, ``attacks_have``, ``save_mode``
  ({"DEX": "DISADVANTAGE"}), ``concentration_mode``.  Rules of several picks are merged.
- ``speed`` / ``ac``: feet / points added (negative reduces) -- the ``speed`` and ``ac`` hooks read them.
- ``healing_minus``: "pb" or a number taken off each healing it receives (typed_executor._reduced_healing reads the rule row).
- ``periodic``: dice of damage taken at the start of each of its turns (the ``turn_start`` hook below).
- ``start_effects``: reviewed typed effect rows resolved on the holder at each turn
  start by the original caster; stored only with the selected part.

"ends: all" is the engine's own repeat saving throw on the one condition (gate2_engine, ``data.repeat_save``): a success removes
the condition, so every pick ends with it.  "ends: one" is rolled here at the end of its turn (``turn_end``): a success takes
off one pick -- the first still there in the order printed, since nothing printed says which the target would choose -- and
the rest stay.  Concentration, the start of the applier's next turn and the rest end the whole condition, as for any condition.
"""


import copy

NAME = "affliction"


def condition_id() -> str:
    return CONDITION_PREFIX + NAME


def merged(chosen: list[str], parts: dict[str, Any], pb: int) -> dict[str, Any]:
    """What the picked parts add up to: {"rule", "speed", "ac", "periodic", "parts"} for the condition's data."""
    rule: dict[str, Any] = {}
    speed = ac = 0
    periodic: list[dict[str, Any]] = []
    for label in chosen:
        part = parts.get(label) or {}
        for key, value in (part.get("rule") or {}).items():
            if isinstance(value, dict):
                rule[key] = {**(rule.get(key) or {}), **value}
            else:
                rule[key] = value
        speed += int(part.get("speed") or 0)
        ac += int(part.get("ac") or 0)
        minus = part.get("healing_minus")
        if minus:
            rule["healing_minus"] = int(rule.get("healing_minus") or 0) + (pb if minus == "pb" else int(minus))
        if part.get("periodic"):
            periodic.append({"label": label, **copy.deepcopy(part["periodic"])})
    return {"rule": rule, "speed": speed, "ac": ac, "periodic": periodic}


def _data(chosen: list[str], parts: dict[str, Any], pb: int, name: str, menu_id: str) -> dict[str, Any]:
    return {**merged(chosen, parts, pb), "menu": menu_id, "picks": list(chosen), "parts": {label: parts.get(label) or {} for label in chosen},
            "pb": pb, "name": name, "label": f"{name}: {'; '.join(chosen)}"}


def _chosen(ctx: Any, eff: dict[str, Any]) -> list[str]:
    menu_id = str(eff.get("menu"))
    chosen = menus.picks(ctx.engine, ctx.actor, menu_id)
    if not eff.get("menu_success"):
        return chosen
    menu = menus.catalog(ctx.engine).get(menu_id) or {}
    allowed = menu.get("success_options") or menu.get("options") or []
    if eff.get("choose_success"):
        from .save_context import pick
        return pick(ctx.engine, ctx.actor, str(eff.get("menu")) + "_success", str(eff.get("name") or "Symptoms"),
                    list(allowed), labels=eff.get("choice_labels"), subject=ctx.target, optional=False,
                    trigger="The target succeeded on its saving throw; choose one symptom until the start of your next turn",
                    preferred=chosen[:1])
    first = next((label for label in allowed if label in chosen), None)  # "Successful Save: Choose one": the first pick, as menus.picked
    return [first] if first else []


def run_affliction(ctx: Any, eff: dict[str, Any]) -> None:
    from . import typed_executor as te

    chosen = _chosen(ctx, eff)
    if not chosen:
        return
    menu = menus.catalog(ctx.engine).get(str(eff.get("menu"))) or {}
    parts = eff.get("parts") or {}
    pb = int(ctx.numbers.get("pb") or 2)
    for subject in te.effect_subjects(ctx, eff, harmful=True):
        if not subject.active:
            continue
        data = _data(chosen, parts, pb, str(eff.get("name") or menu.get("name") or "Afflictions"), str(eff.get("menu")))
        repeat = eff.get("repeat_save")
        if repeat:
            check = {"ability": str(repeat.get("ability") or "con").upper(), "dc": int(ctx.numbers.get("save_dc") or 10)}
            if repeat.get("ends") == "one" and len(chosen) > 1:
                data["repeat_one"] = check
                if repeat.get("choice"):
                    data["repeat_one_choice"] = True
            else:  # one pick, or all of them: the engine's own repeat saving throw removes the condition
                data["repeat_save"] = {**check, "when": repeat.get("when", "end")}
        expires = te.effect_expiry(ctx, eff, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN"
        for iid, old in list(subject.conditions.items()):  # the same ability again replaces what it put on before
            if old.condition_id == condition_id() and old.source_actor_id == ctx.actor.entity_id and (old.data or {}).get("menu") == data["menu"]:
                ctx.engine._remove_condition_instance(subject, iid, ctx.source, actor_id=ctx.actor.entity_id,
                    payload={"condition_id": old.condition_id, "instance_id": iid}, expected=old)
        ctx.engine._apply_condition(subject, condition_id(), ctx.source, ctx.actor.entity_id, expires_on=expires, data=data)
        if data["rule"].get("no_reactions"):
            from .reaction_spent import take
            take(ctx.engine, subject, ctx.source, lost=True)  # as typed_executor.block_condition does for a condition that takes Reactions
        _companions(ctx.engine, subject, data, ctx.source, ctx.actor.entity_id, expires)


def _companions(engine: Any, actor: Any, data: dict[str, Any], source: str, setter: str, expires: str) -> None:
    from .effect_endings import apply_condition_preserving_clock

    chosen, parts = data["picks"], data["parts"]
    parent = next((c for c in actor.conditions.values() if c.condition_id == condition_id()
                   and c.source_definition_id == source and c.source_actor_id == setter
                   and (c.data or {}).get("menu") == data["menu"]), None)
    for companion in {c for label in chosen for c in (parts.get(label) or {}).get("companions") or []}:
        apply_condition_preserving_clock(engine, actor, parent, CONDITION_PREFIX + companion, source, setter, expires_on=expires,
                                data={"companion_of": NAME, "companion_menu": data["menu"]})


def _held(actor: Any):
    for iid, condition in list(actor.conditions.items()):
        if condition.condition_id == condition_id():
            yield iid, condition


def speed(engine: Any, actor: Any) -> int:
    from .speed_contributions import SpeedContribution

    return SpeedContribution((condition.source_definition_id, condition.data.get("label") or "Affliction",
                              int(condition.data.get("speed") or 0)) for _, condition in _held(actor))


def ac(engine: Any, target: Any) -> int:
    """Armor Class from what the creature is under: an affliction's parts, a state of its own that gives some, or a feature that
    does so in a state ("while standing in ash": a "defense" row of kind ac_in_state)."""
    from .event_filters import _in_state
    from .typed_reactions import _rows

    total = sum(row["amount"] for row in _rows(engine, target.entity_id, "defense")
                if row["kind"] == "ac_in_state" and _in_state(engine, target, target, row["requires_self"]))
    from .typed_executor import condition_rules
    if any(rule.get("gear_inactive") for rule in condition_rules(target)):
        from .armour import body_armor_ac
        total -= body_armor_ac(engine, target)
    for condition in target.conditions.values():
        change, least = int((condition.data or {}).get("ac") or 0), (condition.data or {}).get("ac_least")
        total += change if least is None else max(change, min(0, least - target.armor_class))  # "ac_least": it lowers it no further than this
    return total


def periodic(engine: Any, actor: Any) -> None:
    """Damage taken at the start of each of its turns ("The target takes 2d8 Poison damage at the start of each of its turns")."""
    from .gate2_runtime_models import DiceSpec
    from .typed_executor import Context, run_effects
    from .save_context import intent_for
    from .damage_context import lasting

    for iid, condition in _held(actor):
        owner = engine.state.actors.get(condition.source_actor_id)
        action = engine.action_catalog.get(condition.source_definition_id)
        for part in (condition.data or {}).get("parts", {}).values():
            effects = part.get("start_effects") or []
            if not effects or owner is None or action is None:
                continue
            if not actor.active or iid not in actor.conditions:
                break
            typed = dict((action.parameters or {}).get("typed") or {})
            ctx = Context(engine, owner, action, intent_for(engine), typed, [actor], actor, {})
            with lasting(engine, condition.source_definition_id):
                run_effects(ctx, effects)

        for row in (condition.data or {}).get("periodic") or []:
            if not actor.active or iid not in actor.conditions:
                return
            dice = row.get("dice") or {}
            roll = engine.roller.roll(DiceSpec(count=int(dice.get("count") or 1), sides=int(dice.get("sides") or 6), modifier=0),
                                      actor_id=condition.source_actor_id, reason=f"DAMAGE:{condition.source_definition_id}:{row.get('label')}")
            engine._record_roll(roll)
            kind = str((row.get("types") or ["necrotic"])[0]).upper()
            with lasting(engine, condition.source_definition_id):
                engine._commit_damage(actor, roll.total, kind, condition.source_definition_id,
                                      condition.source_actor_id, intent_for(engine), reaction_depth=0)


def repeat_one(engine: Any, actor: Any) -> None:
    """Resolve each native end-turn repeat-one affliction through its public delivery seam."""
    for iid, condition in _held(actor):
        repeat_one_effect(engine, actor, iid, condition)


def repeat_one_effect(engine: Any, actor: Any, iid: str, condition: Any) -> None:
    """Repeat one exact affliction save with its normal choose-one success result.

    Shared by native turn expiry and external repeat grants (Meridian Regulation).
    No effect on unrelated conditions. Original source, remaining parts and clocks
    survive; optional roll mode/source default to the ordinary native repeat.
    """
    from .effect_endings import apply_condition_preserving_clock, skipped_expiry_slots
    check = (condition.data or {}).get("repeat_one")
    if not check or not actor.active or iid not in actor.conditions:
        return
    roll = engine._roll_save(actor, str(check["ability"]), int(check["dc"]), condition.source_definition_id)
    if roll is None or roll.total < int(check["dc"]) or iid not in actor.conditions:
        return
    choices = list((condition.data or {}).get("picks") or [])
    removed = choices[:1]
    if condition.data.get("repeat_one_choice"):
        from .needle import ask, checkpoint_id
        removed = ask(engine, getattr(engine, "_active_intent", None),
                      checkpoint_id(engine, "End one seal", iid), actor,
                      "choice:needle.end_one_seal", choices, name=str(condition.data.get("name") or "Afflictions"),
                      prompt=f"{condition.data.get('name') or 'Afflictions'}: {actor.display_name} succeeds on its repeated saving throw; choose one seal to end",
                      target_id=actor.entity_id)
    left = [label for label in choices if label not in removed]
    skipped = skipped_expiry_slots(actor, condition)
    if not engine._remove_condition_instance(actor, iid, condition.source_definition_id,
            payload={"condition_id": condition.condition_id, "instance_id": iid, "repeat_save": True}, expected=condition):
        return
    if left:
        parts = (condition.data or {}).get("parts") or {}
        data = _data(left, parts, int((condition.data or {}).get("pb") or 2), str((condition.data or {}).get("name") or "Afflictions"),
                     str((condition.data or {}).get("menu")))
        if len(left) > 1:
            data["repeat_one"] = check
            if condition.data.get("repeat_one_choice"):
                data["repeat_one_choice"] = True
        else:  # one left: the repeat saving throw ends it, as the engine's own does
            data["repeat_save"] = {**check, "when": "end"}
        apply_condition_preserving_clock(engine, actor, condition, condition_id(), condition.source_definition_id, condition.source_actor_id,
                                expires_on=condition.expires_on, data=data, skipped_slots=skipped)
        _companions(engine, actor, data, condition.source_definition_id, condition.source_actor_id, condition.expires_on)


def remove_companions(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Removing a condition also removes the companions it brought (Hollowed: no Temporary HP), unless its user holds another of it
    there; an affliction's voice/other companion goes with its own source and menu, so another ability's silence remains intact.
    Repeat-one reapplies companions for the surviving picks.
    """
    if event_type != "CONDITION_REMOVED":
        return
    payload = kwargs.get("payload") or {}
    ended = kwargs.get("ended_effect") or {}
    event = kwargs.get("originating_event")
    # Deadline events name the clock and its boundary actor. The removed
    # instance retains the affliction's actual source and caster.
    source = ended.get("source_definition_id") or kwargs.get("source_definition_id") or getattr(event, "source_definition_id", "")
    owner = ended.get("source_actor_id") or kwargs.get("actor_id")
    ended_id = str(payload.get("condition_id") or "")
    for aid in kwargs.get("target_ids") or ():
        actor = engine.state.actors.get(aid)
        if actor is None:
            continue
        if ended_id != condition_id():
            if not any((c.condition_id, c.source_actor_id) == (ended_id, owner) for c in actor.conditions.values()):
                for iid, c in list(actor.conditions.items()):
                    if (c.data or {}).get("companion_of") == ended_id.removeprefix(CONDITION_PREFIX) and c.source_actor_id == owner:
                        engine._remove_condition_instance(actor, iid, source, actor_id=actor.entity_id,
                            payload={"condition_id": c.condition_id, "instance_id": iid}, expected=c)
            continue
        live = {(c.source_definition_id, c.source_actor_id, (c.data or {}).get("menu")) for _, c in _held(actor)}
        for iid, c in list(actor.conditions.items()):
            data = c.data or {}
            if data.get("companion_of") == NAME and data.get("companion_menu") and c.source_definition_id == source \
                    and c.source_actor_id == owner \
                    and (source, c.source_actor_id, data["companion_menu"]) not in live:
                engine._remove_condition_instance(actor, iid, source, actor_id=actor.entity_id,
                    payload={"condition_id": c.condition_id, "instance_id": iid}, expected=c)
