"""The live sheet of a draft: the numbers and arts the finished character will have."""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from path_keys import PATHS
from factory_authoring.path_access import lessons_only
from app.core import canonical_json
from character_creation.constructed_arts.records import construct_starting_kit
from character_creation.feature_choices import contracts, creation_features
from combat import immortal as combat_immortal, manuals, table_advance, table_method
from combat.armour import UNARMORED_AC_RULE
from combat.factory_compiler import compile_character
from combat.tabletop import auto_buttons, collapse_weapon_copies, sheet_summary
from combat.table_levelup import ROOT
from factory_authoring.starting_kits import highest_path
from proficiency_bonus import proficiency_bonus
from projector.path_feature_statistics import resolve_armor_class
from projector.v3_bridge import starting_kit_row
from rule_files import rule_json
from stage2.ability_changes import published_path_records
from stage2.formulas import evaluate_formula

from . import gu, immortal
from .forging import Forge, smithy
from .menus import insight_text
from .rows import ABILITIES, SKILL_ABILITY, being, numbers
from .walk import level_features, risen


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
    for path_id in choices.get("path", []):
        for name in choices.get(f"skills:{path_id}", []):
            held.setdefault(name, []).append(path_id)
    return held


def starting_kit(draft: dict[str, Any], seed: str) -> dict[str, Any]:
    """The gear of the draft: the printed kit with its picks, and what the budget of a higher level bought."""
    choices, bought = draft["choices"], {"target_cl": draft["level"]}

    def treasure(slot: str, extras: str) -> dict[str, Any] | None:
        if not choices.get(slot) or not choices.get(f"{slot}_material"):
            return None
        return {**bought, "chassis_id": choices[slot][0], "material_id": choices[f"{slot}_material"][0], f"{extras[:-1]}_ids": choices.get(f"{slot}_{extras}", []),
                **({"grade": choices[f"{slot}_grade"][0]} if choices.get(f"{slot}_grade") else {})}

    held = choices.get("wielded")
    shopping = {"wondrous_ids": choices.get("wondrous", []), "consumable_ids": choices.get("consumables", [])}
    return construct_starting_kit(
        background_id=choices["background"][0], path_id=highest_path(choices["path"], {"1": choices["path"][0]}), path_option=choices["kit"][0], seed=seed,
        purchases=choices.get("bought"),
        picks={slot[4:]: int(picks[0]) for slot, picks in choices.items() if slot.startswith("kit:") and picks},
        treasure_weapon=treasure("treasure_weapon", "enchantments"), treasure_armor=treasure("treasure_armor", "enhancements"),
        treasure_purchases={**bought, **shopping} if draft["level"] > 1 and not draft.get("found_gear") else None, wielded=held[0] if held else None,
    )


def level_one(rules: Any, draft: dict[str, Any]) -> dict[str, Any]:
    """The character at Cultivation Level 1, in the shape the fight engine and the table read."""
    menus, choices = rules.menus, draft["choices"]
    paths = choices["path"]
    scores = starting_scores(choices)
    keys = {path_id: choices[f"key:{path_id}"][0] for path_id in paths}
    modifiers = {name: (score - 10) // 2 for name, score in scores.items()}
    pb = proficiency_bonus(1)
    context = {"cl": 1, "pb": pb, "ability_scores": scores, "ability_modifiers": modifiers, "path_key_abilities": keys, "path_levels": dict.fromkeys(paths, 1)}
    authorities = {path_id: published_path_records()[path_id]["compatibility"]["factory"]["stage2_authority"] for path_id in paths}
    names = {row["id"]: row["name"] for row in menus.paths}
    path_rows = [{"path_id": path_id, "display_name": names[path_id], "effective_cl": 1, "key_ability": keys[path_id]} for path_id in paths]
    features = creation_features(paths)
    feature_ids = list(dict.fromkeys(row["canonical_id"] for row in features))
    pools = table_advance.path_pools(paths, (choices.get("method") or [None])[0], context)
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
    stock = draft.get("gu")
    if lessons_only(paths):
        route, aspects = None, []
        if stock is None:
            stock = gu.stock(choices, draft["level"], draft.get("id"))
    else:
        learned = [*choices.get("aspect_talent", []), *learned]
    key_name = keys[paths[0]]
    main = next(pool for pool in pools if pool["authority_components"][0]["record_id"] == paths[0])
    equipment = []
    if choices.get("background") and choices.get("kit"):
        kit = starting_kit(draft, draft.get("id") or "draft")
        equipment = [{"name": "Starting kit", "content_type": "item", "gained_at_cl": 1, "starting_kit": starting_kit_row(kit)}]
    return {
        **({"gu": stock} if stock is not None else {}),
        **({"being": being(choices)} if choices.get("spiritual_body") else {}),
        "identity": {
            "display_name": draft.get("name") or "Unnamed", "concept": (draft.get("story") or {}).get("concept") or draft.get("idea"),
            "species": "Human", "creature_type": "Humanoid", "size": "Medium", "cultivation_level": 1, "proficiency_bonus": pb,
            "realm": "Mortal", "realm_display": "Mortal Realm", "path": " / ".join(names[path_id] for path_id in paths), "path_id": paths[0], "path_ids": list(paths),
            "paths": path_rows, "key_ability": key_name,
        },
        "path_and_subpath": {**(gu.birth(draft) if lessons_only(paths) else {}), "path_record_id": paths[0], "path_record_ids": list(paths), "paths": path_rows, "path_feature_record_ids": feature_ids,
                             "subpath_record_ids": [], "feature_build_choices": {}},
        "aspects_and_talents": {
            "aspect_record_ids": aspects, "learned_talent_record_ids": learned,
            "background_talent_record_id": route["canonical_talent_id"] if route else None,
            "automatic_aspect_component_record_ids": [key for aspect_id in aspects for key in table_advance.base_ability_index().get(aspect_id, [])],
            "cultivation_insight_record_ids": [], "cultivation_insight_occurrences": [],
        },
        "background_and_origin": {"background_record_id": (choices.get("background") or [None])[0], "origin_record_id": (choices.get("origin") or [None])[0],
                                  "background_talent_record_id": route["canonical_talent_id"] if route else None,
                                  "background": {"ability_score_change": numbers(choices.get("background_ability", [])),
                                                 "tool_proficiencies": [name for name in held if name not in SKILL_ABILITY]}},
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
    """The new Aspects and the talents of one level: what its rise brought, its extra arts, then its own talent."""
    if lessons_only(choices.get("path")) and not choices.get("second_path"):
        lessons = choices.get(f"lessons:{cl}", []) + choices.get(f"extra_lessons:{cl}", [])
        if cl == 1:
            lessons += choices.get("background_lesson", []) + choices.get("trial_lesson", [])
        return [], lessons
    aspects, talents = [], [key for key in choices.get(f"rise:{cl}", []) if key in menus.talents]
    for record_id in choices.get(f"training:{cl}", []):
        if record_id in menus.talents:
            talents.append(record_id)
        else:
            aspects.append(record_id)
            talents += choices.get(f"bonus:{record_id}", [])
    return aspects, talents + choices.get(f"talent:{cl}", [])


def made(draft: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    """The designs of the arts a character makes itself: "forged" or "immortal"."""
    return (draft.get("designs") or {}).get(kind, [])


def forge(rules: Any, draft: dict[str, Any]) -> Forge:
    """Where the character of a draft forges its techniques. It is kept until something it depends on changes, so that each tap is quick."""
    key = canonical_json([draft["level"], draft["choices"]])
    return forge_kept(rules, key, lambda: table_advance.apply(level_one(rules, draft), growth(rules, draft)), "draft")


def forge_kept(rules: Any, key: str, sheet: Any, owner: str) -> Forge:
    if rules.forge[0] != key:
        rules.forge = key, _forge(rules, sheet(), owner)
    return rules.forge[1]


def _forge(rules: Any, sheet: dict[str, Any], owner: str) -> Forge:
    have = table_advance.known(sheet)["talents"]
    return smithy(sheet, [row["record"] for key, row in rules.menus.talents.items() if key in have], owner)


def workshop(rules: Any, draft: dict[str, Any]) -> immortal.Workshop:
    """Where the character of a draft makes its Immortal Arts, kept like the forge."""
    forged = made(draft, "forged")
    key = canonical_json([draft["level"], draft["choices"], forged])
    return workshop_kept(rules, key, lambda: grown(rules, {**draft, "designs": {"forged": forged}}, "draft")[0], forged)


def workshop_kept(rules: Any, key: str, sheet: Any, forged: list[dict[str, Any]]) -> immortal.Workshop:
    """``forged``: the techniques that are still designs, which an Art knows by name."""
    if rules.workshop[0] != key:
        whole, names = sheet(), {design["name"] for design in forged}
        rules.workshop = key, immortal.Workshop(whole, {row["technique_id"]: f"forged:{row['name']}" for row in combat_immortal.techniques(whole) if row["name"] in names})
    return rules.workshop[1]


def crafted(rules: Any, draft: dict[str, Any], sheet: dict[str, Any], owner: str) -> dict[str, list[dict[str, Any]]]:
    """The Forged Techniques and Immortal Arts of the draft, made as at the table."""
    at = table_advance.now()
    smith = _forge(rules, sheet, owner) if made(draft, "forged") else None
    forged = [{"technique": smith.built(design, place), "gm": False, "source": "campaign", "cl": draft["level"], "at": at} for place, design in enumerate(made(draft, "forged"), len(table_advance.known(sheet)["forged"]))]
    # A design names a Forged Technique of its draft by name; the finished Art knows it by its id.
    names = {f"forged:{row['technique']['name']}": row["technique"]["technique_id"] for row in forged}
    own = made(draft, "immortal")  # one comes with each level from 15 on
    arts = [{"design": immortal.renamed(design, names), "note": "", "cl": max(15, draft.get("from", 0) + 1, due), "at": at} for due, design in enumerate(own, draft["level"] + 1 - len(own))]
    return {"forged": forged, "immortal_arts": arts}


def grown(rules: Any, draft: dict[str, Any], owner: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The finished sheet of a draft and its growth record."""
    return with_own_arts(rules, draft, owner, level_one(rules, draft), lambda own: growth(rules, draft, own))


def with_own_arts(rules: Any, draft: dict[str, Any], owner: str, start: dict[str, Any], record: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """The arts a character makes itself are built from the sheet that has everything else."""
    own = {}
    if joined := made(draft, "joined"):
        own["joined_moves"] = [{**move, "cl": draft["level"]} for move in joined]
    if "second_heart" in draft["choices"]:
        stock = [dict(row) for row in draft["gu"]]
        stock[int(draft["choices"]["second_heart"][0])].update(heart=True, awake=True)
        own["gu"] = stock
    table = record(own)
    sheet = table_advance.apply(start, table)
    if made(draft, "forged") or made(draft, "immortal"):
        table = record(crafted(rules, draft, sheet, owner))
        sheet = table_advance.apply(start, table)
    if "divinity" in draft:
        from combat.divinity import project
        sheet = project(sheet, draft["divinity"])
    return sheet, table


def growth(rules: Any, draft: dict[str, Any], own: dict[str, list[dict[str, Any]]] = {}) -> dict[str, Any]:
    """Everything after level 1 and every lasting pick, in the shape of growth gained at the table: that is where sheet,
    fight and level-up read them, and each level can be taken back there. ``own``: the arts the character made itself."""
    return levels(rules, {**table_advance.empty(), "being": being(draft["choices"])}, draft["choices"], range(2, draft["level"] + 1), {}, own)


def levels(rules: Any, saved: dict[str, Any], choices: dict[str, list[str]], span: range, subpaths: dict[str, str],
           own: dict[str, list[dict[str, Any]]], *, climbs_from: tuple[int, dict[str, int]] | None = None) -> dict[str, Any]:
    """The growth record with these levels added. ``subpaths``: those entered before, by Path. ``climbs_from``: the level of a
    finished character and of each of its Paths; an older open choice answered on the way goes with the first level, so taking
    that back opens it again."""
    menus = rules.menus
    names, at, rows = menus.names, table_advance.now(), []
    picks = {slot[5:]: picked[0] for slot, picked in choices.items() if slot.startswith("pick:")}
    # What was learned with an art goes where the art goes, so that taking the level back takes both.
    answers: dict[str, list[dict[str, str]]] = {}
    for key, choice in picks.items():
        if asks := contracts()[key].get("acquisition"):
            answers.setdefault(asks.get("aspect_id") or asks["talent_id"], []).append({"feature_id": key, "choice": choice})
    gained = {cl: trained(menus, choices, cl) for cl in span}
    # The versions of Aspects, and the talents they bring, are chosen once for all these levels.
    versions = [key for slot, picked in choices.items() if slot == "versions" or slot.startswith("gift:") for key in picked]
    now = {*versions, *(key for lists in gained.values() for ids in lists for key in ids)}
    table = {**saved, "levels": [], "feature_picks": {**saved["feature_picks"], **{key: pick for key, pick in picks.items() if not contracts()[key].get("acquisition")}},
             "feature_choices": [*saved["feature_choices"], *(row for key, given in answers.items() if key not in now for row in given)]}

    if climbs_from and choices.get("spiritual_body") and not saved["being"].get("spiritual_body"):
        table["being"] = {**saved["being"], **being({"spiritual_body": choices["spiritual_body"]})}

    def learned(record_id: str, cl: int, **more: Any) -> dict[str, Any]:
        return {"id": record_id, "cl": cl, "source": "level", **more, "at": at, **({"feature_choices": answers[record_id]} if record_id in answers else {})}

    table["talents"] = [*saved["talents"], *(learned(key, span[0] if climbs_from else 1, gm=False) for key in versions)]
    table["manuals"] = [*saved["manuals"], *manuals.studied([{"id": key, "learned": []} for key in choices.get("manuals", ())], choices.get("study:1", ()))]
    paths, waiting = list(choices["path"]), (saved["levels"] or [{}])[-1].get("waiting", 0)
    top, stood = climbs_from or (1, dict.fromkeys(paths, 1))
    for cl in span:
        before = {key: list(value) if isinstance(value, list) else value for key, value in (saved if climbs_from and cl == span[0] else table).items() if key != "levels" and key not in table_advance.BESIDE_LEVELS}
        row: dict[str, Any] = {"cl": cl, "feature_choices": {}, "at": at, "source": "level"}
        for path_id in choices.get("second_path", []) if cl == span[0] else []:
            paths.append(path_id)
            method_id = choices["method"][0]
            row["add_path"] = {"path_id": path_id, "access": "primary_method", "source_id": method_id, "confirmed": False, "method_id": method_id, "key_ability": choices[f"key:{path_id}"][0]}
            if "old_method" in choices:
                table = table_method.recorded(table, {
                    "from_method_id": choices["old_method"][0], "method_id": method_id, "name": names[method_id], "cl": cl, "source": "teacher", "note": "It teaches the new Path too.",
                    "opportunity": "breakthrough preparation", "completed": True, "free_replacement": False, "gm": False, "reasons": [], "at": at})
        passed = risen(stood, paths, cl, cl > top, choices)
        stood = {path_id: stood.get(path_id, 0) + len(levels) for path_id, levels in passed.items()}
        if saved.get("spring", {}).get("road") == "pour":
            # The active sheet omits sleeping Paths, but replay still starts from the original sheet.
            row["path_levels"] = {**saved["levels"][-1]["path_levels"], **stood}
        elif {*stood.values()} != {cl}:
            row["path_levels"] = stood
        row["subpaths"] = {path_id: choices[f"subpath:{path_id}"][0] for path_id, levels in passed.items() if choices.get(f"subpath:{path_id}") and PATHS[path_id]["subpath_levels"][0] in levels}
        subpaths = {**subpaths, **row["subpaths"]}
        if cl == max(5, span[0]) and choices.get("foundation"):
            foundation_id = choices["foundation"][0]
            row["foundation"] = {"id": foundation_id, "name": names.get(foundation_id), "method_id": (choices.get("method") or [""])[0]}
        rise = choices.get(f"rise:{cl}") or []
        gains = numbers(rise) if rise and ":" in rise[0] else {}
        if sum(gains.values()) == 2:  # a lone +1 waits for its second
            table["abilities"] = [*table["abilities"], {"type": "ability", "reason": "level_increase", "cl": cl, "changes": gains, "at": at}]
        elif rise and rise[0] in menus.insights:
            table["insights"] = [*table["insights"], {"id": rise[0], "name": names[rise[0]], "text": insight_text(menus.insights[rise[0]]["record"]), "cl": cl, "source": "level",
                                                      "note": "", "choice": "", "parameters": {}, "gm": False, "at": at}]
            if choices.get(f"rise_ability:{cl}"):
                table["abilities"] = [*table["abilities"], {"type": "ability", "reason": "insight_selection", "cl": cl, "changes": numbers(choices[f"rise_ability:{cl}"]), "insight_rule": menus.insight_rise(rise[0]), "at": at}]
        gu_level = stood.get(gu.PATH)
        if gu_level and passed[gu.PATH] and gu_level >= 21:
            table["land"] = gu.growing(table.get("land"), choices, gu_level)
        for kind, made in own.items():
            if kind == "gu":
                if gu_level == 15:
                    table[kind] = made
            elif here := [each for each in made if each["cl"] == cl]:
                table[kind] = table.get(kind, []) + here
        aspects, talents = gained[cl]
        if choices.get("advance_path") == [gu.PATH]:
            talents = choices.get(f"lessons:{gu_level}", []) + choices.get(f"extra_lessons:{gu_level}", [])
        elif not lessons_only(paths) and (waiting := waiting + (cl > top) - len(choices.get(f"talent:{cl}", ()))):  # talents for which the known Aspects had nothing yet
            row["waiting"] = waiting
        table["aspects"] = table["aspects"] + [learned(record_id, cl) for record_id in aspects]
        recorded = [record_id for record_id in talents if record_id in choices.get("recorded", ())]
        table["talents"] = table["talents"] + [learned(record_id, cl, gm=False) for record_id in talents if record_id not in recorded]
        table["manuals"] = table["manuals"] + [{"id": f"journal.{record_id}", "name": names[record_id], "talents": [record_id], "cl": cl} for record_id in recorded]
        studied = choices.get(f"study:{cl}", [])
        table["manuals"] = manuals.studied(table["manuals"], studied)
        row["features"] = [{"id": each["canonical_id"], "name": each["display_name"]} for path_id, levels in passed.items() for level in levels
                           for each in level_features(rules, [path_id], [subpaths[path_id]] if path_id in subpaths else [], level)]
        row["talents"] = [{"id": record_id, "name": names[record_id]} for record_id in [*aspects, *talents, *studied]]
        top = cl
        rows.append({**row, "before": before, "after_key": table_advance.overlay_key(table)})
    return {**table, "levels": [*saved["levels"], *rows]}


def ready(choices: dict[str, list[str]]) -> bool:
    """Whether enough is chosen for a sheet with numbers."""
    return bool(choices.get("path") and choices.get("scores") and all(choices.get(f"key:{path_id}") for path_id in choices["path"]))


def show(rules: Any, draft: dict[str, Any]) -> dict[str, Any]:
    """{"summary", "buttons"} as the table shows a finished character; no numbers until Path and scores are chosen."""
    if not ready(draft["choices"]):
        return {"summary": None, "buttons": []}
    sheet, _ = grown(rules, draft, draft.get("id") or "draft")
    bundle = compile_character(sheet, actor_id="draft")
    summary = sheet_summary(sheet, bundle=bundle)
    return {"summary": summary, "buttons": collapse_weapon_copies(auto_buttons(bundle, summary))}


def summed(sheet: dict[str, Any]) -> dict[str, Any]:
    """The numbers of a finished character, as compiled."""
    return sheet_summary(sheet, bundle=compile_character(sheet, actor_id="draft"))
