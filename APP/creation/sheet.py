"""The live sheet of a draft: the numbers and arts the finished character will have."""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from character_creation.constructed_arts.forged_technique import construct_forged_technique
from character_creation.constructed_arts.forging_authority import load_forging_authority
from character_creation.constructed_arts.records import construct_starting_kit
from character_creation.feature_choices import contracts, creation_features
from combat import table_advance, table_growth
from combat.armour import UNARMORED_AC_RULE
from combat.factory_compiler import compile_character
from combat.resource_labels import resource_name
from combat.tabletop import auto_buttons, collapse_weapon_copies, sheet_summary
from combat.table_levelup import ROOT
from factory_authoring.starting_kits import highest_path
from factory_authoring.treasure_weapons import CAPACITY_RULES_CURRENT
from non_aspect_authority.method_mechanics import compile_method_mechanics
from proficiency_bonus import proficiency_bonus
from projector.path_feature_statistics import resolve_armor_class
from projector.v3_bridge import starting_kit_row
from rule_files import rule_json
from stage2.ability_changes import published_path_records
from stage2.formulas import evaluate_formula

from .menus import insight_text
from .rows import ABILITIES, SKILL_ABILITY, numbers
from .walk import level_features


@lru_cache(maxsize=1)
def unarmored() -> dict[str, Any]:
    pack = rule_json(ROOT / "authority/Tianxia_Core_Character_Baseline_Authority_Pack_R1.json")
    return next(row for row in pack["rules"] if row["rule_id"] == UNARMORED_AC_RULE["rule_id"])


def starting_scores(choices: dict[str, list[str]]) -> dict[str, int]:
    rise = numbers(choices.get("background_ability", []))
    return {name: score + rise.get(name, 0) for name, score in numbers(choices["scores"]).items()}


def proficient(rules: Any, choices: dict[str, list[str]]) -> dict[str, list[str]]:
    """Where each skill and tool the character is trained in comes from."""
    held: dict[str, list[str]] = {}
    for background_id in choices.get("background", []):
        source = rules.authority.backgrounds[background_id]
        for name in source["skills"]["fixed_skill_names"] + source["tools_languages_trades"]["fixed_proficiencies"]:
            held.setdefault(name, []).append(background_id)
    for name in choices.get("origin_skill", []):
        held.setdefault(name, []).append(choices["origin"][0])
    for path_id in choices["path"]:
        for name in choices.get(f"skills:{path_id}", []):
            held.setdefault(name, []).append(path_id)
    return held


def _pools(rules: Any, authorities: dict[str, dict[str, Any]], method_id: str | None, context: dict[str, Any]) -> list[dict[str, Any]]:
    method = rules.authority.methods.get(method_id)
    shapes = compile_method_mechanics(method, rules.authority.method_registry_commitment_sha256)["resource_modifiers"] if method else []
    pools = []
    for path_id, authority in authorities.items():
        for resource in authority["resources"]:
            parts = [{"role": "path_base", "record_id": path_id, "base_formula": resource["base_formula"]}]
            parts += [{"role": "method_delta", "record_id": method_id, "base_formula": row["formula"]} for row in shapes if row["resource_id"] == resource["resource_id"]]
            for part in parts:
                part["value"] = evaluate_formula(part["base_formula"]["root"], context).value
            total = max(0, sum(part["value"] for part in parts))
            pools.append({"resource_id": resource["resource_id"], "name": resource_name(resource["resource_id"]), "authority_components": parts, "current": total, "max": total})
    return sorted(pools, key=lambda pool: pool["name"])


def starting_kit(draft: dict[str, Any], seed: str) -> dict[str, Any]:
    """The gear of the draft: the printed kit with its picks, and what the budget of a higher level bought."""
    choices, bought = draft["choices"], {"target_cl": draft["level"]}

    def treasure(slot: str, extras: str) -> dict[str, Any] | None:
        if not choices.get(slot) or not choices.get(f"{slot}_material"):
            return None
        return {**bought, "chassis_id": choices[slot][0], "material_id": choices[f"{slot}_material"][0], f"{extras[:-1]}_ids": choices.get(f"{slot}_{extras}", []), "capacity_rules": CAPACITY_RULES_CURRENT}

    held = choices.get("wielded")
    shopping = {"wondrous_ids": choices.get("wondrous", []), "consumable_ids": choices.get("consumables", [])}
    return construct_starting_kit(
        background_id=choices["background"][0], path_id=highest_path(choices["path"], {"1": choices["path"][0]}), path_option=choices["kit"][0], seed=seed,
        purchases=choices.get("bought"),
        picks={slot[4:]: int(picks[0]) for slot, picks in choices.items() if slot.startswith("kit:") and picks},
        treasure_weapon=treasure("treasure_weapon", "enchantments"), treasure_armor=treasure("treasure_armor", "enhancements"),
        treasure_purchases={**bought, **shopping} if any(shopping.values()) else None, wielded=held[0] if held else None,
    )


def level_one(rules: Any, draft: dict[str, Any]) -> dict[str, Any]:
    """The character at Cultivation Level 1, in the shape the fight engine and the table read."""
    menus, choices = rules.menus, draft["choices"]
    paths = choices["path"]
    scores = starting_scores(choices)
    keys = {path_id: choices[f"key:{path_id}"][0] for path_id in paths}
    modifiers = {name: (score - 10) // 2 for name, score in scores.items()}
    pb = proficiency_bonus(1)
    context = {"cl": 1, "pb": pb, "ability_scores": scores, "ability_modifiers": modifiers, "path_key_abilities": keys}
    authorities = {path_id: published_path_records()[path_id]["compatibility"]["factory"]["stage2_authority"] for path_id in paths}
    names = {row["id"]: row["name"] for row in menus.paths}
    path_rows = [{"path_id": path_id, "display_name": names[path_id], "effective_cl": 1, "key_ability": keys[path_id]} for path_id in paths]
    features = creation_features(paths)
    feature_ids = list(dict.fromkeys(row["canonical_id"] for row in features))
    pools = _pools(rules, authorities, (choices.get("method") or [None])[0], context)
    hit_points = max(evaluate_formula(row["hp_level1_formula"]["root"], context).value for row in authorities.values())
    armour = evaluate_formula(unarmored()["formula"]["root"], context)
    armour = resolve_armor_class(table_advance._path_statistic_formulas(), feature_ids, baseline_rule=unarmored(),
                                 baseline_value=armour.value, baseline_trace=armour.trace, context=context)
    held = proficient(rules, choices)
    skills = [{"skill": name, "ability": SKILL_ABILITY[name], "sources": sources,
               "proficiency": "expertise" if expert else "proficient", "proficiency_multiplier": 1 + expert,
               "bonus": modifiers[SKILL_ABILITY[name]] + pb * (1 + expert)}
              for name, sources in held.items() if name in SKILL_ABILITY for expert in (len(sources) > 1,)]
    route = next((row for row in menus.routes(choices["background"][0]) if row["background_talent_choice_id"] in choices.get("background_talent", [])), None) \
        if choices.get("background") else None
    new, learned = trained(menus, choices, 1)
    aspects = list(dict.fromkeys([*([route["canonical_aspect_id"]] if route else []), *choices.get("aspect", []), *new]))
    learned = [*choices.get("aspect_talent", []), *learned]
    key_name = keys[paths[0]]
    main = next(pool for pool in pools if pool["authority_components"][0]["record_id"] == paths[0])
    equipment = []
    if choices.get("background") and choices.get("kit"):
        kit = starting_kit(draft, draft.get("id") or "draft")
        equipment = [{"name": "Starting kit", "content_type": "item", "gained_at_cl": 1, "starting_kit": starting_kit_row(kit)}]
    return {
        "identity": {
            "display_name": draft.get("name") or "Unnamed", "concept": (draft.get("story") or {}).get("concept") or draft.get("idea"),
            "species": "Human", "creature_type": "Humanoid", "size": "Medium", "cultivation_level": 1, "proficiency_bonus": pb,
            "realm": "Mortal", "realm_display": "Mortal Realm", "path": " / ".join(names[path_id] for path_id in paths), "path_id": paths[0], "path_ids": list(paths),
            "paths": path_rows, "key_ability": key_name,
        },
        "path_and_subpath": {"path_record_id": paths[0], "path_record_ids": list(paths), "paths": path_rows, "path_feature_record_ids": feature_ids,
                             "subpath_record_ids": [], "feature_build_choices": {}},
        "aspects_and_talents": {
            "aspect_record_ids": aspects, "learned_talent_record_ids": learned,
            "background_talent_record_id": route["canonical_talent_id"] if route else None,
            "automatic_aspect_component_record_ids": [key for aspect_id in aspects for key in table_advance.base_ability_index().get(aspect_id, [])],
            "cultivation_insight_record_ids": [], "cultivation_insight_occurrences": [],
        },
        "background_and_origin": {"background_record_id": (choices.get("background") or [None])[0], "origin_record_id": (choices.get("origin") or [None])[0],
                                  "background_talent_record_id": route["canonical_talent_id"] if route else None,
                                  "background": {"ability_score_change": numbers(choices.get("background_ability", []))}},
        "equipment": equipment,
        "ability_scores_and_statistics": {
            "abilities": [{"ability": name, "score": scores[name], "modifier": modifiers[name]} for name in ABILITIES],
            "hit_points": {"maximum": hit_points, "build_state_current": hit_points, "progression": {"levels": [{"cl": 1, "gain": hit_points, "maximum": hit_points}]}},
            "primary_resource": {"name": main["name"], "maximum": main["max"], "build_state_current": main["max"], "definitions": pools},
            "armor_class": {"base_value": armour["ac_base"], "value": armour["ac_active"], "generation": armour["ac_generation"], "formula_trace": armour["ac_generation"]["trace"]},
            "initiative": {"ability": "DEX", "bonus": modifiers["DEX"]}, "speed": {"walking_ft": 30}, "skills": skills,
            "technique_attack_bonus": pb + modifiers[key_name], "technique_save_dc": 8 + pb + modifiers[key_name],
        },
    }


def trained(menus: Any, choices: dict[str, list[str]], cl: int) -> tuple[list[str], list[str]]:
    """The new Aspects and the talents of one level: its extra arts first, then its own talent."""
    aspects, talents = [], []
    for record_id in choices.get(f"training:{cl}", []):
        if record_id in menus.talents:
            talents.append(record_id)
        else:
            aspects.append(record_id)
            talents += choices.get(f"bonus:{record_id}", [])
    return aspects, talents + choices.get(f"talent:{cl}", [])


def crafted(rules: Any, draft: dict[str, Any], sheet: dict[str, Any], owner: str) -> dict[str, list[dict[str, Any]]]:
    """The Forged Techniques and Immortal Arts of the draft, built by the same constructors as at the table."""
    choices, at = draft["choices"], table_advance.now()
    forged, arts = [], []
    known = [row["record"] for key, row in rules.menus.talents.items() if key in table_advance.known(sheet)["talents"]]
    for effect_id in choices.get("forged", []):
        if not choices.get(f"forged_form:{effect_id}"):
            continue
        form_id = choices[f"forged_form:{effect_id}"][0]
        name = f"{rules.menus.forge_effect(effect_id)['name']} {next(row['name'] for row in rules.menus.forms if row['id'] == form_id)}"
        design = {"name": name, "primary_talent_id": effect_id, "base_form": form_id}
        request = table_advance.forge_request(sheet, design, known, project_id=owner)
        forged.append({"technique": construct_forged_technique(load_forging_authority(ROOT), request, generator_version=3), "gm": False, "source": "campaign", "cl": draft["level"], "at": at})
    for cl, choice in enumerate(choices.get("immortal", []), 15):
        source_id, dao_id, factor_id = choice.split("|")
        art = table_growth.construct_art(sheet, {"source_record_id": source_id, "aspect_id": dao_id, "factor_ids": [factor_id]}, owner)
        arts.append({"art": art, "name": art["name"], "note": "", "refinement": {}, "cl": cl, "at": at})
    return {"forged": forged, "immortal_arts": arts}


def grown(rules: Any, draft: dict[str, Any], owner: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The finished sheet of a draft and its growth record."""
    start, table = level_one(rules, draft), growth(rules, draft)
    sheet = table_advance.apply(start, table)
    if draft["choices"].get("forged") or draft["choices"].get("immortal"):
        table = growth(rules, draft, crafted(rules, draft, sheet, owner))
        sheet = table_advance.apply(start, table)
    return sheet, table


def growth(rules: Any, draft: dict[str, Any], own: dict[str, list[dict[str, Any]]] = {}) -> dict[str, Any]:
    """Everything after level 1 and every lasting pick, in the shape of growth gained at the table: that is where sheet,
    fight and level-up read them, and each level can be taken back there. ``own``: the arts the character made itself."""
    menus, choices = rules.menus, draft["choices"]
    names, at, levels = menus.names, table_advance.now(), []
    picks = {slot[5:]: picked[0] for slot, picked in choices.items() if slot.startswith("pick:")}
    learned = {key for key in picks if contracts()[key].get("acquisition")}
    table = {**table_advance.empty(), "feature_picks": {key: pick for key, pick in picks.items() if key not in learned},
             "feature_choices": [{"feature_id": key, "choice": picks[key]} for key in picks if key in learned]}
    subpaths = {path_id: choices[f"subpath:{path_id}"][0] for path_id in choices["path"] if choices.get(f"subpath:{path_id}")}
    for cl in range(2, draft["level"] + 1):
        before = {key: list(value) if isinstance(value, list) else value for key, value in table.items() if key not in ("levels", "notes")}
        row: dict[str, Any] = {"cl": cl, "subpaths": subpaths if cl == 3 else {}, "feature_choices": {}, "at": at, "source": "level"}
        if cl == 5 and choices.get("foundation") and choices.get("foundation_stage"):
            foundation_id = choices["foundation"][0]
            row["foundation"] = {"id": foundation_id, "stage": choices["foundation_stage"][0], "name": names.get(foundation_id), "method_id": (choices.get("method") or [""])[0]}
        rise = choices.get(f"rise:{cl}") or []
        if rise and ":" in rise[0]:
            table["abilities"].append({"type": "ability", "reason": "level_increase", "cl": cl, "changes": numbers(rise), "at": at})
        elif rise:
            table["insights"].append({"id": rise[0], "name": names[rise[0]], "text": insight_text(menus.insights[rise[0]]["record"]), "cl": cl, "source": "level",
                                      "note": "", "choice": "", "parameters": {}, "gm": False, "at": at})
            if choices.get(f"rise_ability:{cl}"):
                table["abilities"].append({"type": "ability", "reason": "insight_selection", "cl": cl, "changes": numbers(choices[f"rise_ability:{cl}"]), "insight_rule": menus.insight_rise(rise[0]), "at": at})
        for kind, made in own.items():
            table[kind] = table[kind] + [each for each in made if each["cl"] == cl]
        aspects, talents = trained(menus, choices, cl)
        table["aspects"] += [{"id": record_id, "cl": cl, "source": "level", "at": at} for record_id in aspects]
        table["talents"] += [{"id": record_id, "cl": cl, "source": "level", "gm": False, "at": at} for record_id in talents]
        row["features"] = [{"id": each["canonical_id"], "name": each["display_name"]} for each in level_features(rules, choices["path"], list(subpaths.values()) if cl >= 3 else [], cl)]
        row["talents"] = [{"id": record_id, "name": names[record_id]} for record_id in [*aspects, *talents]]
        levels.append({**row, "before": before, "after_key": table_advance.overlay_key(table)})
    return {**table, "levels": levels}


def show(rules: Any, draft: dict[str, Any]) -> dict[str, Any]:
    """{"summary", "buttons"} as the table shows a finished character; no numbers until Path and scores are chosen."""
    choices = draft["choices"]
    if not choices.get("path") or not choices.get("scores") or not all(choices.get(f"key:{path_id}") for path_id in choices["path"]):
        return {"summary": None, "buttons": []}
    sheet, _ = grown(rules, draft, draft.get("id") or "draft")
    bundle = compile_character(sheet, actor_id="draft")
    summary = sheet_summary(sheet, bundle=bundle)
    summary["armor_class"] = bundle["actor_template"]["armor_class"]
    return {"summary": summary, "buttons": collapse_weapon_copies(auto_buttons(bundle, summary))}
