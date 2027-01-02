"""Changing a finished character at the table: rules-checked, with a GM override.

What the table adds is kept beside the character (combat/tabletop.py ButtonStore, "advancement") and laid over its
sealed sheet wherever the sheet is read (combat/gate5_service.py _factory_owner_sheet), so the table sheet, combat and
the roster all see the same character; the Factory package is never rewritten. An Aspect is legal when one of the
character's Paths can learn it (factory_authoring/path_access.py); a talent when its Aspect is known and its typed
prerequisites hold (the canonical catalog's clauses: CL, Realm, Aspect, talent and Path requirements). What the catalog
cannot judge is left to the GM. The GM override adds anything anyway, and the addition is marked as a GM grant.
Forged Techniques are built and checked by character_creation/constructed_arts/forged_technique.py.
"""

from __future__ import annotations

import copy
import hashlib
import json
import pickle
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from app.core import FoundryError
from character_creation import feature_choices
from creatures import beast
from stage2 import ability_changes
from stage2.ability_changes import ability_change_rule, published_path_records
from stage2.formulas import evaluate_formula
from stage2.insight_authority import insight_resources
from projector import path_feature_statistics

from . import aspect_versions
from .ability_scores import ABILITIES, base_scores as current_scores, score_modifier as ability_modifier
from .realm_bands import REALMS, realm_of
from .resource_labels import resource_name
from .sheet_fields import (
    armor_class_basis, decode, initiative_ability, maximum_hp, overall_cl, published_total,
    saving_throw_totals, skill_rows,
)
import path_keys
from proficiency_bonus import ability_cap
from rule_files import rule_json

SCHEMA = "TianxiaTableAdvancement.v1"


REASONS = ("gm_respec", "level_increase")
POINT_BUY_COST = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
POINT_BUY_BUDGET = 27


@lru_cache(maxsize=1)
def _path_statistic_formulas() -> dict[str, Any]:
    """Read the sealed Path AC authority once, not on every sheet overlay."""
    return path_feature_statistics.load_path_feature_statistic_formulas(Path(__file__).resolve().parents[1])


def level_increase_rule(sheet: dict[str, Any]) -> dict[str, Any]:
    # Ability milestones belong to overall level, including the shared Mythic Realms.
    return ability_change_rule([])


NOTES_SCHEMA = "TianxiaCharacterNotes.v1"
NOTE_MAX_BYTES = 20 * 1024  # one note's text, in UTF-8 bytes (a sane cap)


# What is no part of a level or of a Method change, so that neither blocks an Undo of one nor is taken back by it: notes, the health of the
# Foundation, and what the person is: its "people", a Half-Spirit's "likeness", a devil's "hunger", the "core" it carries ("flame.mend"); and what a life has shown
# of it ("lived"): the "nature" (a trigram) and the "lead" (an Aspect). A Brimming keeper's "tide" and changed "depth" stand there too (creation/tide.py).
BESIDE_LEVELS = {"foundation_status": "", "being": {}, "lived": {}, "notes": []}


def empty() -> dict[str, Any]:
    return {"schema": SCHEMA, "aspects": [], "talents": [], "forged": [], "manuals": [], "abilities": [], "levels": [], "insights": [], "immortal_arts": [], "method_changes": [], "feature_picks": {}, "feature_choices": [], "variant_key_abilities": {}, **copy.deepcopy(BESIDE_LEVELS)}


def normalized(document: Any) -> dict[str, Any]:
    out = empty()
    if isinstance(document, dict):
        for key in ("aspects", "talents", "forged", "manuals", "levels", "insights", "immortal_arts", "method_changes", "feature_choices"):
            out[key] = [row for row in document.get(key) or [] if isinstance(row, dict)]
        out["abilities"] = [_ability_entry(row) for row in document.get("abilities") or [] if isinstance(row, dict)]
        out["foundation_status"] = document.get("foundation_status") or ""
        for key in ("gun", "joined_moves", "land", "spring"):
            if key in document:
                out[key] = document[key]
        out["lived"] = document.get("lived") or {}
        out["being"] = document.get("being") or {}
        out["notes"] = [row for row in document.get("notes") or []
                        if isinstance(row, dict) and isinstance(row.get("id"), str) and isinstance(row.get("text"), str)]
        picks = document.get("feature_picks")
        out["feature_picks"] = {str(key): str(value) for key, value in picks.items()} if isinstance(picks, dict) else {}
        choices = document.get("variant_key_abilities")
        if isinstance(choices, dict):
            out["variant_key_abilities"] = {str(aspect): str(ability).upper() for aspect, ability in choices.items()
                                            if isinstance(aspect, str) and isinstance(ability, str)}
    return out


def _ability_entry(row: dict[str, Any]) -> dict[str, Any]:
    """{"type": "ability", "changes": {...}, "reason": "gm_respec" | "level_increase", "cl": int, "note": str, "gm": bool}.
    A gm_respec's changes are the six new scores; a level_increase's changes are the bounded deltas."""
    raw = row.get("changes") if isinstance(row.get("changes"), dict) else {}
    changes: dict[str, int | None] = {}
    for ability in ABILITIES:
        if ability in raw:
            value = raw[ability]
            changes[ability] = int(value) if isinstance(value, int) and not isinstance(value, bool) else None
    return {"type": "ability", "changes": changes, "reason": str(row.get("reason") or ""), "cl": int(row.get("cl") or 0),
            "note": str(row.get("note") or "")[:240], "gm": bool(row.get("gm")), "at": str(row.get("at") or ""),
            **({"insight_rule": copy.deepcopy(row["insight_rule"])} if row.get("reason") == "insight_selection" else {})}


def default_spread(key_ability: str) -> dict[str, int]:
    """The optimized starting spread: 15/14/13/12/10/8 with the key ability first, then CON, DEX, WIS, INT, CHA, STR.
    It spends exactly the 27 points (9+7+5+4+2+0) and is the preview's starting point."""
    key = str(key_ability or "").upper()
    order = [key] if key in ABILITIES else []
    order += [a for a in ("CON", "DEX", "WIS", "INT", "CHA", "STR") if a not in order]
    return dict(zip(order, (15, 14, 13, 12, 10, 8)))


def validate_point_buy(scores: dict[str, int | None] | None) -> dict[str, Any]:
    supplied = scores or {}
    extra = sorted(set(supplied) - set(ABILITIES))
    if extra:
        raise FoundryError(
            "CHARACTER_SHEET_ABILITY_UNKNOWN",
            "The character sheet contains an unknown ability.",
            details={"unknown_abilities": extra},
        )
    fixed: dict[str, int] = {}
    automatic: list[str] = []
    for ability in ABILITIES:
        value = supplied.get(ability)
        if value is None:
            automatic.append(ability)
            continue
        if isinstance(value, bool) or value not in POINT_BUY_COST:
            raise FoundryError(
                "CHARACTER_SHEET_POINT_BUY_SCORE_INVALID",
                "Ability scores must be Auto or a legal 27-point-buy value from 8 through 15.",
                details={"ability": ability, "value": value},
            )
        fixed[ability] = int(value)
    spent = sum(POINT_BUY_COST[value] for value in fixed.values())
    if spent > POINT_BUY_BUDGET:
        raise FoundryError(
            "CHARACTER_SHEET_POINT_BUY_OVER_BUDGET",
            "The chosen ability scores cost more than the 27-point-buy budget.",
            details={"points_spent": spent, "budget": POINT_BUY_BUDGET},
        )
    if not automatic and spent != POINT_BUY_BUDGET:
        raise FoundryError(
            "CHARACTER_SHEET_POINT_BUY_INCOMPLETE",
            "When every ability is fixed, the scores must use exactly 27 points. Leave at least one ability on Auto to let the Factory finish the allocation.",
            details={"points_spent": spent, "points_remaining": POINT_BUY_BUDGET - spent},
        )
    return {
        "budget": POINT_BUY_BUDGET,
        "fixed_scores": fixed,
        "auto_abilities": automatic,
        "points_spent": spent,
        "points_remaining": POINT_BUY_BUDGET - spent,
        "completion": "owner_complete" if not automatic else "factory_to_complete",
    }


def ability_status(entry: dict[str, Any], sheet: dict[str, Any], *,
                   earned_bonuses: dict[str, int] | None = None,
                   require_current_cl: bool = True) -> dict[str, Any]:
    """{"legal", "gm", "reasons"} for one entry against its preceding scores.

    New increases must match the current CL. Revalidating persisted growth after
    a history replay checks its recorded opportunity instead, not a new acquisition.
    """
    reasons: list[str] = []
    changes = entry.get("changes") or {}
    scores = current_scores(sheet)
    cl = int((sheet.get("identity") or {}).get("cultivation_level") or 1)
    if not changes or any(value is None for value in changes.values()):
        return {"legal": False, "gm": False, "reasons": ["every changed ability needs a whole-number score"]}
    if entry.get("reason") == "gm_respec":
        if set(changes) != set(ABILITIES):
            reasons.append("a respec sets all six scores")
        else:
            try:
                validate_point_buy(changes)
            except FoundryError as exc:
                reasons.append(str(exc))
            if any(not isinstance(value, int) or isinstance(value, bool) or not 8 <= value <= 15 for value in changes.values()):
                reasons.append("a respec base score must be between 8 and 15")
            bonuses = respec_bonuses(sheet) if earned_bonuses is None else earned_bonuses
            cap = ability_cap(cl)
            if any(not 1 <= int(changes[a]) + bonuses.get(a, 0) <= cap for a in ABILITIES):
                reasons.append(f"resulting scores, including earned increases, must be between 1 and the published cap of {cap}")
    elif entry.get("reason") == "level_increase":
        at = int(entry.get("cl") or 0)
        if require_current_cl and at != cl:
            reasons.append(f"the ability increase must be recorded at CL {at}; the character is currently CL {cl}")
        reasons.extend(row["message"] for row in ability_changes.validate_ability_change(
            scores if len(scores) == len(ABILITIES) else {}, changes, at, level_increase_rule(sheet)))
    elif entry.get("reason") == "insight_selection":
        rule = entry.get("insight_rule") or {}
        at = int(entry.get("cl") or 0)
        if at not in level_increase_rule(sheet).get("allowed_cls", []) or (require_current_cl and at != cl):
            reasons.append("This level does not offer an Insight selection.")
        if (len(changes) != 1 or any(a not in rule.get("allowed_abilities", []) or n != rule.get("amount")
                                    for a, n in changes.items())
                or any(scores.get(a, 0) + n > ability_cap(at) for a, n in changes.items())):
            reasons.append("Choose the Insight's published ability increase below its score limit.")
    else:
        reasons.append("choose a respec or a level increase")
    return {"legal": not reasons, "gm": False, "reasons": reasons}


def path_levels(sheet: dict[str, Any]) -> dict[str, int]:
    """The level of each Path. The character's own level is the highest of them; a Path nothing is written about stands there too."""
    have = known(sheet)
    return {**dict.fromkeys(have["paths"], have["cl"]), **((sheet.get("identity") or {}).get("path_levels") or {})}


def _formula_context(sheet: dict[str, Any], scores: dict[str, int]) -> dict[str, Any]:
    identity = sheet.get("identity") or {}
    return {"cl": int(identity.get("cultivation_level") or 1), "path_levels": path_levels(sheet),
            "pb": published_total(identity.get("proficiency_bonus"), default=2), "ability_scores": scores,
            "ability_modifiers": {a: ability_modifier(v) for a, v in scores.items()},
            "path_key_abilities": path_keys.recorded_keys(sheet)}


def _formula_root(formula: dict[str, Any]) -> dict[str, Any]:
    """Recover executable AST from a stored SafeFormula or SafeFormulaTrace."""
    node = copy.deepcopy(formula.get("root", formula))
    def restore(value: Any) -> None:
        if not isinstance(value, dict):
            return
        if value.get("op") == "clamp" and "value_node" in value:
            value["value"] = value.pop("value_node")
        for child in value.values():
            if isinstance(child, list):
                for term in child:
                    restore(term)
            elif isinstance(child, dict):
                restore(child)
    restore(node)
    return node


@lru_cache(maxsize=1)
def _published_formulas() -> dict[str, dict[str, Any]]:
    """Resolve the formula IDs retained by projected Path and Method resource definitions."""
    from non_aspect_authority.method_mechanics import compile_method_mechanics
    from .table_levelup import source
    found = {}
    def visit(value: Any) -> None:
        if isinstance(value, dict):
            if value.get("formula_id") and isinstance(value.get("root"), dict):
                found[value["formula_id"]] = value
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(published_path_records())
    visit(insight_resources())
    for method in source().methods.values():
        for row in compile_method_mechanics(method)["resource_modifiers"]:
            visit(row["formula"])
    return found


def _at_path_level(context: dict[str, Any], resource_id: str) -> dict[str, Any]:
    """A Path's pool is reckoned with the level of that Path."""
    return {**context, "cl": context["path_levels"].get(path_keys.BY_RESOURCE.get(resource_id), context["cl"])}


def path_pools(paths: Iterable[str], method_id: str | None, context: dict[str, Any]) -> list[dict[str, Any]]:
    """The full pools these Paths bring, shaped by the Primary Method."""
    from non_aspect_authority.method_mechanics import compile_method_mechanics
    from .table_levelup import source
    method = source().methods.get(method_id)
    shapes = compile_method_mechanics(method)["resource_modifiers"] if method else []
    pools = []
    for path_id in paths:
        for resource in published_path_records()[path_id]["compatibility"]["factory"]["stage2_authority"]["resources"]:
            parts = [{"role": "path_base", "record_id": path_id, "base_formula": resource["base_formula"]}]
            parts += [{"role": "method_delta", "record_id": method_id, "base_formula": row["formula"]} for row in shapes if row["resource_id"] == resource["resource_id"]]
            for part in parts:
                part["value"] = evaluate_formula(part["base_formula"]["root"], _at_path_level(context, resource["resource_id"])).value
            minimum = context["path_levels"].get(path_id, context["cl"]) if "ranks" in path_keys.PATHS[path_id]["index"] else 0
            total = max(minimum, sum(part["value"] for part in parts))
            pools.append({"resource_id": resource["resource_id"], "name": resource_name(resource["resource_id"]), "authority_components": parts, "current": total, "max": total})
    return sorted(pools, key=lambda pool: pool["name"])


def _recompute_resources(block: dict[str, Any], old_context: dict[str, Any], context: dict[str, Any]) -> None:
    """Re-evaluate each stored pool's formula components; preserve its deficit.

    Projected definitions retain formula IDs and authority_components rather
    than ASTs. Resolve those IDs from published authority, not from a Path-name
    switch. A directly stored base_formula/trace is also supported.
    """
    primary = block.get("primary_resource")
    if not isinstance(primary, dict):
        return
    definitions = [row for row in primary.get("definitions") or [] if isinstance(row, dict)]
    for pool in definitions or [primary]:
        components = pool.get("authority_components") or []
        terms = components or [pool]
        moved = 0
        earlier, later = (_at_path_level(each, pool.get("resource_id")) for each in (old_context, context))
        for term in terms:
            formula = term.get("base_formula") or term.get("formula_trace") or _published_formulas().get(term.get("formula_id"))
            if not isinstance(formula, dict):
                continue
            root = _formula_root(formula)
            before = evaluate_formula(root, earlier).value
            after = evaluate_formula(root, later)
            moved += after.value - before
            if term is not pool and isinstance(term.get("value"), int):
                term["value"] = after.value
            if term.get("formula_trace"):
                term["formula_trace"] = after.trace
        max_field = "max" if "max" in pool else "maximum"
        current_field = "current" if "current" in pool else "build_state_current"
        if isinstance(pool.get(max_field), int):
            prior_max = pool[max_field]
            pool[max_field] = max(0, prior_max + moved)
            if isinstance(pool.get(current_field), int):
                pool[current_field] = max(0, pool[max_field] - max(0, prior_max - pool[current_field]))
    if definitions:
        selected = next((row for row in definitions if
                         (primary.get("resource_id") and row.get("resource_id") == primary["resource_id"])
                         or (primary.get("name") and row.get("name") == primary["name"])), None)
        if selected:
            primary["maximum"] = selected.get("max", selected.get("maximum"))
            primary["build_state_current"] = selected.get("current", selected.get("build_state_current"))


def _bump(obj: Any, field: str, delta: int) -> None:
    """Move a stored total by delta; a formula trace that states it moves with it."""
    if not delta or not isinstance(obj, dict):
        return
    try:
        obj[field] = published_total(obj.get(field)) + delta
    except (TypeError, ValueError, OverflowError):
        # Leave missing or invalid totals for admission's fallback or rejection.
        return
    trace = obj.get("formula_trace")
    if isinstance(trace, dict) and isinstance(trace.get("root"), dict) and isinstance(trace["root"].get("value"), int):
        trace["root"]["value"] += delta


def unrelated_ac_bonus(sheet: dict[str, Any]) -> int:
    """AC residual outside authenticated Path bonuses, for level/score reprojection.

    Both table_levelup and recompute_from_abilities use this. Modern provenance
    identifies folded bonuses; legacy sheets use the same authority matching as
    armour.sheet_ac_bonuses, including its bounded folded-bonus convention.
    """
    from .armour import legacy_ac_match, owned_ac_rules

    armor = decode((sheet.get("ability_scores_and_statistics") or {}).get("armor_class")) or {}
    if not isinstance(armor, dict):
        return 0
    _, delta = armor_class_basis(armor)
    generation = armor.get("generation")
    if isinstance(generation, dict) and "calculation_feature_id" in generation:
        return delta - sum(int(r.get("bonus") or 0) for r in generation.get("always_on_bonuses") or [])
    mods = {a: ability_modifier(n) for a, n in current_scores(sheet).items()}
    rules = owned_ac_rules(sheet, _path_statistic_formulas()["rules"])
    _, folded = legacy_ac_match(sheet, armor, mods, rules)
    return delta - folded


def recompute_from_abilities(sheet: dict[str, Any], old_scores: dict[str, int], new_scores: dict[str, int],
                             *, equipment: bool = False) -> dict[str, Any]:
    """The sheet with every score-derived number moved from old_scores to new_scores. Each stored total moves by the change
    in the modifier it uses: initiative, skills and saving throws by their ability; the technique attack bonus and save DC
    by the key ability; armor class by its recorded or recognized calculation; hit point maximum by the CON modifier
    change times CL (and current HP too when it was at maximum). The input sheet is not changed.

    This is arithmetic, not an acquisition route: apply() validates the entire
    growth history before calling it once with the resulting final scores.
    The equipment projection is ephemeral: it must not update advancement,
    permanent HP progression or CP maximums.
    """
    out = copy_to_write(sheet)
    block = out.setdefault("ability_scores_and_statistics", {})
    for field in ("abilities", "initiative", "armor_class", "hit_points", "skills", "saving_throws"):
        if field in block:
            block[field] = decode(block[field])
    cl = overall_cl(out.get("identity") or {})
    delta = {a: ability_modifier(new_scores[a]) - ability_modifier(old_scores[a]) for a in ABILITIES if a in old_scores and a in new_scores}
    rows = [row for row in block.get("abilities") or [] if isinstance(row, dict)]
    known_rows = {row.get("ability") for row in rows}
    for row in rows:
        if row.get("ability") in new_scores:
            row["score"], row["modifier"] = new_scores[row["ability"]], ability_modifier(new_scores[row["ability"]])
    block["abilities"] = rows + [{"ability": a, "score": new_scores[a], "modifier": ability_modifier(new_scores[a])}
                                 for a in ABILITIES if a in new_scores and a not in known_rows]
    key = path_keys.sheet_key(out)
    initiative = block.get("initiative")
    if isinstance(initiative, dict):
        _bump(initiative, "bonus", delta.get(initiative_ability(initiative), 0))
    from .armour import UNARMORED_AC_RULE, legacy_ac_match, owned_ac_rules
    from .ability_scores import ability_modifiers

    armor = block.get("armor_class")
    generation = armor.get("generation") if isinstance(armor, dict) else None
    trace = armor.get("formula_trace") if isinstance(armor, dict) else None
    trace_root = trace.get("root") if isinstance(trace, dict) else None
    if isinstance(generation, dict) and isinstance(generation.get("alternatives_considered"), list):
        # Typed authority supplies the recorded alternatives and any bonuses
        # whose eligibility changes when the winning calculation changes.
        residual_ac = unrelated_ac_bonus(out)
        try:
            formulas = _path_statistic_formulas()
            options = generation["alternatives_considered"]
            owned_ids = {row.get("calculation_id") for row in options}
            owned_ids.update(row.get("rule_id") for row in [
                *(generation.get("always_on_bonuses") or []),
                *(generation.get("conditional_bonus_sources") or []),
            ])
            owned_rules = [row for row in formulas.get("rules") or [] if row.get("rule_id") in owned_ids]
            by_id = {row["rule_id"]: row for row in owned_rules}
            baseline = next((row for row in options
                             if row.get("calculation_id") == UNARMORED_AC_RULE["rule_id"]), None)
            if baseline is None:
                raise ValueError("The unarmored AC rule is missing from the recorded alternatives.")
            baseline_rule = by_id.get(baseline["calculation_id"], UNARMORED_AC_RULE)
            context = _formula_context(out, new_scores)
            result = evaluate_formula(baseline_rule["formula"]["root"], context)
            # The projection resolver keeps inactive owned bonuses as
            # conditional sources, so a later score reset can restore them.
            resolved = path_feature_statistics.resolve_armor_class(
                {"rules": owned_rules}, [row.get("feature_id") for row in owned_rules],
                baseline_rule=baseline_rule, baseline_value=result.value,
                baseline_trace=result.trace, context=context)
            armor.update(base_value=resolved["ac_base"], value=resolved["ac_active"] + residual_ac,
                         formula_trace=resolved["ac_generation"]["trace"],
                         generation=resolved["ac_generation"])
        except (FoundryError, KeyError, TypeError, ValueError) as exc:
            raise FoundryError(
                "TABLE_ADVANCE_ARMOR_CLASS_RECALCULATION_FAILED",
                "Could not recalculate Armor Class after changing ability scores. No score change was applied.",
                status_code=409,
                details={"cause": str(exc)},
            ) from exc
    elif isinstance(trace_root, dict):
        root = _formula_root(trace_root)
        result = evaluate_formula(root, _formula_context(out, new_scores))
        moved = result.value - evaluate_formula(root, _formula_context(out, old_scores)).value
        for field in ("value", "base_value"):
            _bump(armor, field, moved)
        armor["formula_trace"] = result.trace
    elif armor is not None and not (isinstance(generation, dict) and "calculation_feature_id" in generation):
        rules = owned_ac_rules(out, _path_statistic_formulas()["rules"])
        original = {**ability_modifiers(sheet), **_formula_context(sheet, old_scores)["ability_modifiers"]}
        matched, folded = legacy_ac_match(out, armor, original, rules)
        if matched is not None:
            context = _formula_context(out, new_scores)
            context["ability_modifiers"] = {"DEX": 0, **original, **context["ability_modifiers"]}
            result = evaluate_formula(matched["formula"]["root"], context)
            moved = result.value - armor_class_basis(armor)[0]
            if isinstance(armor, dict):
                for field in ("value", "base_value"):
                    _bump(armor, field, moved)
                # Keep the original winner even if the new modifiers make
                # another formula match, and credit only bonuses already folded.
                armor["generation"] = {
                    "calculation_feature_id": matched.get("feature_id"),
                    "always_on_bonuses": [{"bonus": folded}] if folded else [],
                }
                armor["formula_trace"] = result.trace
            else:
                _bump(block, "armor_class", moved)
    _bump(block, "technique_attack_bonus", delta.get(key, 0))
    _bump(block, "technique_save_dc", delta.get(key, 0))
    hp = block.get("hit_points")
    if isinstance(hp, dict) and delta.get("CON"):
        con = delta["CON"]
        gain = con * cl
        maximum = maximum_hp(block)
        try:
            current = published_total(hp.get("build_state_current"))
        except (TypeError, ValueError, OverflowError):
            current = None
        if maximum is not None:
            if equipment:
                from .maximum_hp import constitution_hit_points

                hp["build_state_current"], hp["maximum"] = constitution_hit_points(
                    current if current is not None else maximum, maximum, gain)
            else:
                _bump(hp, "maximum", gain)
                if current == maximum:
                    _bump(hp, "build_state_current", gain)
        if not equipment:
            # Each level's HP gain and its running maximum move with permanent CON.
            for index, level in enumerate((hp.get("progression") or {}).get("levels") or [], start=1):
                if isinstance(level, dict):
                    _bump(level, "gain", con)
                    _bump(level, "maximum", con * index)
    for skill in skill_rows(block, {}).values():
        _bump(skill.source, "bonus", delta.get(skill.ability, 0))
    if not equipment:
        _recompute_resources(block, _formula_context(out, old_scores), _formula_context(out, new_scores))
    saves = block.get("saving_throws")
    if isinstance(saves, dict):
        for ability, change in delta.items():
            _bump(saves, ability, change)
    elif isinstance(saves, list):
        for row in saves:
            if isinstance(row, dict):
                _bump(row, "bonus", delta.get(row.get("ability"), 0))
    # Missing totals must include explicitly declared proficiency, not merely
    # fall back to raw modifiers when compilation reads the adjusted sheet.
    declared = decode(block.get("saving_throw_proficiencies"))
    if not equipment and isinstance(declared, list) and declared and (saves is None or isinstance(saves, dict)):
        pb = published_total((out.get("identity") or {}).get("proficiency_bonus"), default=2)
        totals = saving_throw_totals(block, {a: ability_modifier(score) for a, score in new_scores.items()}, pb)
        block["saving_throws"] = {**{a: totals[a] for a in new_scores if a in totals}, **(saves or {})}
    if not equipment:
        out.setdefault("table_advancement", {}).setdefault("ability_recomputes", []).append(
            {"old": dict(old_scores), "new": dict(new_scores), "modifier_delta": {a: v for a, v in delta.items() if v}})
    return out


def copy_to_write(sheet: dict[str, Any]) -> dict[str, Any]:
    """The sheet's own copy for growth to change. The creation history, nine tenths of the record, is only ever read."""
    return {key: value if key == "advancement_history" else pickle.loads(pickle.dumps(value, pickle.HIGHEST_PROTOCOL))
            for key, value in sheet.items()}


def memorized(sheet: dict[str, Any]) -> dict[str, Any]:
    """Every talent in the character's manuals is known: a training source's manual collection adds its talents to the learned ones
    once the character's CL reaches each one's minimum. The input sheet is not changed."""
    cl = int((sheet.get("identity") or {}).get("cultivation_level") or 1)
    block = sheet.get("aspects_and_talents") or {}
    have = set(block.get("learned_talent_record_ids") or []) | set(block.get("automatic_aspect_component_record_ids") or [])
    added: list[str] = []
    for source in sheet.get("training_sources") or []:
        contents = (source or {}).get("contents") or {}
        bindings = ((contents.get("manual_collection") or {}).get("content_record_bindings")) or []
        details = contents.get("recorded_art_details") or []
        for index, binding in enumerate(bindings):
            record_id = (binding or {}).get("record_id")
            minimum = int(((details[index] if index < len(details) else {}) or {}).get("minimum_cl") or 1)
            if record_id and record_id not in have and record_id not in added and cl >= minimum:
                added.append(record_id)
    if not added:
        return sheet
    # Only the talent list changes: copy that list and the two dicts above it, never the whole sheet.
    talents = dict(sheet.get("aspects_and_talents") or {})
    talents["learned_talent_record_ids"] = [*(talents.get("learned_talent_record_ids") or []), *added]
    return {**sheet, "aspects_and_talents": talents, "memorized_from_manuals": added}


def manual_source(row: dict[str, Any]) -> dict[str, Any]:
    """A manual the table gave the character, shaped like the Factory's training sources so the sheet lists it."""
    talents = [str(talent) for talent in row.get("talents") or [] if talent]
    return {"name": row.get("name") or "Manual", "type": "manual", "source_id": row.get("id"), "gained_at_cl": row.get("cl"),
            "table_granted": True, "gm": bool(row.get("gm")),
            "contents": {"manual_collection": {"collection_id": row.get("id"), "content_record_bindings": [{"record_id": talent} for talent in talents]},
                         "recorded_art_details": [{"record_id": talent, "minimum_cl": 1} for talent in talents], "recorded_arts": talents}}


def overlay_key(document: Any) -> str:
    """Fingerprint of the rules-bearing record, without what stands beside the levels."""
    rules = {key: value for key, value in normalized(document).items() if key not in BESIDE_LEVELS}
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def known(sheet: dict[str, Any]) -> dict[str, Any]:
    """What a sheet (with the table's additions laid over it) already has."""
    identity = sheet.get("identity") or {}
    paths_block = sheet.get("path_and_subpath") or {}
    block = sheet.get("aspects_and_talents") or {}
    talents = set(block.get("learned_talent_record_ids") or []) | set(feature_choices.picked_components(block))
    if block.get("background_talent_record_id"):
        talents.add(block["background_talent_record_id"])
    paths = list(identity.get("path_ids") or paths_block.get("path_record_ids") or [])
    return {"cl": int(identity.get("cultivation_level") if identity.get("cultivation_level") is not None else 1), "pb": published_total(identity.get("proficiency_bonus"), default=2),
            "paths": paths,
            "path_id": paths_block.get("path_record_id") or (paths[0] if paths else None),
            "aspects": set(block.get("aspect_record_ids") or []), "talents": talents,
            "forged": [row for row in sheet.get("forged_techniques") or [] if isinstance(row, dict)]}


def _holds(constraint: dict[str, Any], have: dict[str, Any]) -> bool | None:
    """True/False for what the rules can judge; None for what only the GM can."""
    kind = constraint.get("kind")
    if kind == "minimum_cl":
        return have["cl"] >= int(constraint.get("value") or 0)
    if kind in ("owning_aspect", "aspect"):
        return constraint.get("target_id") in have["aspects"]
    if kind == "talent":
        return constraint.get("target_id") in have["talents"]
    if kind == "structural_authority":
        from .factory_compiler import TYPED_AUTHORITY
        target = constraint.get("target_id")
        if not isinstance(target, str) or not target:
            return None
        aliases = structural_component_ids(TYPED_AUTHORITY)
        return True if target in have["talents"] or any(aliases.get(rid) == target for rid in have["talents"]) else None
    if kind == "path":
        return constraint.get("target_id") in have["paths"]
    if kind == "realm":
        want = str(constraint.get("value") or constraint.get("target_id") or "")
        order = [name.lower() for name, _ in REALMS]
        mine = order.index(realm_of(have["cl"]).lower())
        normalized = want.lower().replace("_", " ").replace(".", " ")
        return next((mine >= index for index, name in enumerate(order)
                     if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", normalized)), None)
    return None


def talent_status(record: dict[str, Any], have: dict[str, Any], won: bool = False) -> dict[str, Any]:
    """{"legal": bool, "gm": bool, "reasons": [...]} for learning one catalog talent now.

    ``won``: a milestone of the Mythic Realms stands for the scripture or the approval a Secret Inheritance asks for.
    """
    constraints = [row for row in (record.get("typed_constraints") or [])
                   if isinstance(row, dict) and row.get("scope", "acquisition") == "acquisition"
                   and not (won and row.get("kind") == "acquisition_provenance")]
    reasons: list[str] = []
    gm = False
    names = {row.get("target_id"): row.get("display_name") or row.get("raw_text") for row in constraints}

    def held(row):
        from canonical_catalog.service import structural_realm_requirement
        minimum = structural_realm_requirement(row, record)
        return have["cl"] >= minimum if minimum is not None else _holds(row, have)

    def describe(row: dict[str, Any]) -> str:
        kind = row.get("kind")
        if kind == "minimum_cl":
            return f"needs CL {row.get('value')}"
        if kind in ("owning_aspect", "aspect"):
            return f"needs the {names.get(row.get('target_id')) or row.get('target_id')} Aspect"
        if kind == "talent":
            return f"needs {row.get('display_name') or row.get('raw_text') or row.get('target_id')}"
        return str(row.get("raw_text") or kind)

    for row in constraints:
        if row.get("alternative_id"):
            continue  # judged with its clause below
        result = held(row)
        if result is None:
            gm = True
            reasons.append(f"GM: {describe(row)}")
        elif not result:
            reasons.append(describe(row))
    for clause in record.get("prerequisite_clauses") or []:
        if not isinstance(clause, dict) or clause.get("scope", "acquisition") != "acquisition":
            continue
        verdicts = []
        for alternative in clause.get("alternatives") or []:
            rows = [row for row in constraints if row.get("alternative_id") == alternative.get("alternative_id")]
            results = [held(row) for row in rows]
            verdicts.append(None if None in results and False not in results else all(results) if rows else None)
        if True in verdicts:
            continue
        if None in verdicts:
            gm = True
            reasons.append(f"GM: {clause.get('body') or clause.get('raw_text')}")
        else:
            reasons.append(str(clause.get("body") or clause.get("raw_text") or "a prerequisite is not met"))
    if str(record.get("prerequisite_evaluation_status") or "").startswith("UNRESOLVED"):
        gm = True
        reasons.append(f"GM: {record.get('raw_prerequisite_text') or 'prerequisite the rules cannot check'}")
    if (contract := feature_choices.contracts().get(record["canonical_talent_id"], {})).get("acquisition"):
        closed = [feature_choices.unmet(option, have.get("paths", ()), have["aspects"]) for option in contract["options"] if option["id"] not in have["talents"]]
        if all(closed):
            reasons.append(closed[0] if closed else "You have learned all of it.")
    if version := aspect_versions.closed(record["canonical_talent_id"], have["talents"]):
        reasons.append(f"closed by {version}")
    hard = [reason for reason in reasons if not reason.startswith("GM: ")]
    return {"legal": not hard and not gm, "gm": gm and not hard, "reasons": reasons}


def aspect_status(aspect_id: str, have: dict[str, Any]) -> dict[str, Any]:
    from factory_authoring import path_access

    if have["cl"] < 1:
        return {"legal": False, "gm": False, "reasons": ["New-Aspect training requires Cultivation Level 1; level-0 Background grants use their own creation rule."]}
    if aspect_id in have["aspects"]:
        return {"legal": False, "gm": False, "reasons": ["already known"]}
    entry = path_access.access().get(aspect_id)
    if entry is None:
        return {"legal": False, "gm": True, "reasons": ["GM: this Aspect's Path access is not recorded"]}
    if entry.get("access_category") and aspect_id not in have.get("taught", ()):
        return {"legal": False, "gm": True, "reasons": [entry["access_category"] + " Aspect"]}
    if not path_access.can_learn(aspect_id, have["paths"], have["talents"], taught=aspect_id in have.get("taught", ())):
        return {"legal": False, "gm": False, "reasons": [f"not open to {', '.join(path.split('.')[-1].replace('_', ' ').title() for path in have['paths']) or 'these Paths'}"]}
    return {"legal": True, "gm": False, "reasons": []}


@lru_cache(maxsize=None)
def structural_component_ids(authority: Path) -> dict[str, str]:
    """Exact same-Aspect structural names for acquired native base components.

    CAT3's structural targets use printed-name slugs; the combat authority uses
    runtime component IDs. Bind only a source-owned component's own exact name,
    never a substring, talent lookalike, or an unacquired Aspect.
    """
    return {key: "tianxia.structural." + row["aspect_id"].removeprefix("tianxia.aspect.") + "."
            + re.sub(r"[^a-z0-9]+", "_", row["name"].casefold()).strip("_")
            for key, row in rule_json(authority)["mechanics"].items()
            if row.get("kind") == "base_ability" and row.get("aspect_id") and row.get("name")}


@lru_cache(maxsize=None)
def _base_ability_index(authority: Path) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for key, row in rule_json(authority)["mechanics"].items():
        if row.get("kind") == "base_ability" and row.get("aspect_id"):
            index.setdefault(row["aspect_id"], []).append(key)
    return {aspect: sorted(keys) for aspect, keys in index.items()}


def base_ability_index() -> dict[str, list[str]]:
    """Each Aspect's base abilities."""
    from .factory_compiler import TYPED_AUTHORITY

    return _base_ability_index(TYPED_AUTHORITY)


def base_abilities(aspect_id: str, mechanics: dict[str, Any]) -> list[str]:
    """The automatic abilities an Aspect grants when it is learned."""
    return sorted(key for key, row in mechanics.items() if row.get("aspect_id") == aspect_id and row.get("kind") == "base_ability")


def _earned_ability_events(sheet: dict[str, Any]) -> list[tuple[int, dict[str, int]]]:
    """Creation and deduplicated sealed increases, with their recorded CL.

    Sealed selections are trusted producer data, not new acquisitions. Unknown
    legacy dates are treated as creation benefits, never as new opportunities.
    """
    events: list[tuple[int, dict[str, int]]] = []
    earned = {ability: 0 for ability in ABILITIES}
    background = (sheet.get("background_and_origin") or {}).get("background") or {}
    for ability, delta in (background.get("ability_score_change") or {}).items():
        if ability in earned and isinstance(delta, int) and not isinstance(delta, bool):
            earned[ability] += delta
    events.append((0, earned))
    history = sheet.get("advancement_history") or {}
    # A duplicate selection view may lack its enclosing level or appear before
    # the level view. Bind its date to the canonical event, not dict traversal.
    allocation_cls = {(key, row[key]): int(row["target_cl"])
                      for row in history.get("canonical_allocations") or []
                      if row.get("target_cl") is not None
                      for key in ("event_id", "event_hash", "packet_id") if row.get(key)}
    seen: set[tuple[str, Any]] = set()
    def visit(value: Any, cl: int = 0) -> None:
        if isinstance(value, dict):
            cl = int(value.get("target_cl") or value.get("effective_cl") or value.get("cl") or cl)
            # Selection events appear in multiple earned-feature views. Count a
            # persisted event only once, not once per deserialized Python object.
            kind = value.get("choice_kind") or value.get("advancement_kind") or value.get("kind")
            event = value.get("event") or {}
            marker = next(((key, event.get(key) or value.get(key)) for key in ("event_id", "event_hash", "packet_id")
                           if event.get(key) or value.get(key)), ("object", id(value)))
            deltas = value.get("deltas") or value.get("changes")
            if kind == "cultivation_insight_acquisition":
                # v3_bridge seals these fields on the selection itself; retain
                # the older nested format too. Missing amount means no grant.
                increase = value.get("ability_increase") or value
                deltas = {increase.get("ability"): increase.get("amount")}
            if kind in ("ability_score_change", "cultivation_insight_acquisition") and isinstance(deltas, dict):
                valid = {a: n for a, n in deltas.items()
                         if a in earned and isinstance(n, int) and not isinstance(n, bool)}
                if valid and marker not in seen:
                    seen.add(marker)
                    events.append((allocation_cls.get(marker, cl), valid))
            for child in value.values():
                visit(child, cl)
        elif isinstance(value, list):
            for child in value:
                visit(child, cl)
    visit(history)
    return events


def _earned_ability_deltas(sheet: dict[str, Any]) -> dict[str, int]:
    """All creation/sealed bonuses retained by a final-score reset preview."""
    return {a: sum(delta.get(a, 0) for _, delta in _earned_ability_events(sheet)) for a in ABILITIES}


def respec_bonuses(sheet: dict[str, Any]) -> dict[str, int]:
    """Earned increases retained by a base-score reset, for application, validation
    and the Grow preview. Pass the sealed sheet and the preceding table record;
    score resets never themselves grant another increase."""
    return _earned_ability_deltas(sheet)


def recorded_ability_increase_cls(sheet: dict[str, Any], document: Any = None) -> list[int]:
    """Consumed sealed ASI/Insight and ordinary table opportunities.

    Explicit GM grants do not consume another level choice. This is shared by
    the history validator and the Grow preview, not copied into service routes.
    """
    recorded = [int(row["target_cl"]) for row in
                (sheet.get("advancement_history") or {}).get("canonical_allocations") or []
                if row.get("target_cl") is not None and row.get("advancement_kind") in {
                    "ability_score_change", "cultivation_insight_acquisition"}]
    recorded.extend(row["cl"] for row in normalized(document)["abilities"]
                    if row["reason"] in ("level_increase", "insight_selection") and not row["gm"])
    return recorded


def came_with_level(document: dict[str, Any], row: dict[str, Any]) -> bool:
    """An ability increase taken while leveling up at the table: only undoing that level removes it."""
    return row.get("reason") in ("level_increase", "insight_selection") and row.get("cl") in {
        level["cl"] for level in document["levels"]}


def validate_ability_history(sheet: dict[str, Any], document: Any, *,
                             new_index: int | None = None) -> dict[str, Any]:
    """One chronological replay for Grow add/reset/remove/status and all overlays.

    Results contain statuses in storage-index order, final scores/bonuses and
    consumed levels. Replay is stable in CL order (storage order breaks ties),
    merging trusted sealed increases before table entries at the same CL.
    Only new_index is a new acquisition and must match the current CL.
    An explicit saved GM grant may violate rules, but malformed changes cannot
    be projected. Ordinary invalid entries make the whole history unacceptable;
    later resets never erase an earlier violation. No sheet or record is mutated.
    """
    from .table_method import replay
    table = normalized(document)
    return _ability_history(replay(sheet, table["levels"], table["method_changes"]), table["abilities"], new_index=new_index)


def _ability_history(sheet: dict[str, Any], entries: list[dict[str, Any]], *, new_index: int | None = None) -> dict[str, Any]:
    """``validate_ability_history`` for a sheet that already stands at its table level."""
    rows = [{"index": index, **row, "status": {"legal": True, "gm": False, "reasons": []}}
            for index, row in enumerate(entries)]
    scores = current_scores(sheet)
    earned = dict.fromkeys(ABILITIES, 0)
    sealed = _earned_ability_events(sheet)
    # The install already contains every sealed increase. Reconstruct the
    # pre-increase scores so future sealed choices cannot taint earlier checks.
    for _, deltas in sealed:
        for a, delta in deltas.items():
            if a in scores:
                scores[a] -= delta
    events = [(cl, 0, i, deltas) for i, (cl, deltas) in enumerate(sealed)]
    events += [(row["cl"], 1, i, row) for i, row in enumerate(entries)]
    consumed = set(recorded_ability_increase_cls(sheet))
    last_change: dict[str, int] = {}
    projectable = True
    for cl, source, index, value in sorted(events, key=lambda event: event[:3]):
        if source == 0:
            for a, delta in value.items():
                earned[a] += delta
                if a in scores:
                    scores[a] += delta
                    # A reset/increase can also invalidate a later sealed
                    # increase. Attribute that conflict to the table change;
                    # never silently discard the sealed benefit.
                    cause = last_change.get(a)
                    if cause is not None and not 1 <= scores[a] <= (cap := ability_cap(cl)):
                        status = rows[cause]["status"]
                        message = f"a later recorded ability increase would exceed the published cap of {cap}"
                        if message not in status["reasons"]:
                            status["reasons"].append(message)
                        status["legal"] = False
            continue
        row = rows[index]
        preceding = {"identity": sheet.get("identity") or {},
                     "path_and_subpath": sheet.get("path_and_subpath") or {},
                     "ability_scores_and_statistics": {
                         "abilities": [{"ability": a, "score": n} for a, n in scores.items()]}}
        status = ability_status(value, preceding, earned_bonuses=earned,
                                require_current_cl=index == new_index)
        if value["reason"] in ("level_increase", "insight_selection"):
            if cl in consumed:
                status["reasons"].append(f"an ability increase was already recorded at CL {cl}")
                status["legal"] = False
            if not value["gm"]:
                consumed.add(cl)
        row["status"] = status
        changes = value["changes"]
        can_project = (len(scores) == len(ABILITIES) and bool(changes)
                       and all(type(n) is int for n in changes.values())
                       and value["reason"] in (*REASONS, "insight_selection")
                       and (value["reason"] != "gm_respec" or set(changes) == set(ABILITIES)))
        if not can_project:
            projectable = False
            continue
        if value["reason"] == "gm_respec":
            scores = {a: changes[a] + earned[a] for a in ABILITIES}
            last_change = dict.fromkeys(ABILITIES, index)
        else:
            for a, delta in changes.items():
                scores[a] += delta
                earned[a] += delta
                last_change[a] = index
    return {"legal": projectable and all(row["status"]["legal"] or row["gm"] for row in rows),
            "projectable": projectable, "entries": rows, "scores": scores,
            "bonuses": earned, "recorded_cls": recorded_ability_increase_cls(sheet, {"abilities": entries})}


def score_sources(sheet: dict[str, Any], document: Any) -> dict[str, list[dict[str, Any]]]:
    """Each ability's final score as plain parts, for the Grow breakdown.

    Parts are {"label", "value"}: the base ("base" from creation, or "reset" for the
    last GM reset), "background", "earlier" for an undated legacy sealed bonus, and
    "CL n" for each sealed or table increase. The values sum to the replayed score.
    Read-only: it uses the same replay as the apply path."""
    history = validate_ability_history(sheet, document)
    final = history["scores"]
    earned_events = _earned_ability_events(sheet)
    sealed_total = dict.fromkeys(ABILITIES, 0)
    for _, deltas in earned_events:
        for a, delta in deltas.items():
            sealed_total[a] += delta
    current = current_scores(sheet)
    base = {a: current.get(a, 0) - sealed_total[a] for a in ABILITIES}
    reset: dict[str, int] | None = None
    parts: dict[str, list[dict[str, Any]]] = {a: [] for a in ABILITIES}
    for row in sorted(history["entries"], key=lambda r: (int(r["cl"]), r["index"])):
        # The replay applies every projectable reset (legal or GM-granted), in the same order.
        changes = row["changes"]
        if row["reason"] == "gm_respec" and all(type(changes.get(a)) is int for a in ABILITIES):
            reset = {a: changes[a] for a in ABILITIES}
    for index, (cl, deltas) in enumerate(earned_events):
        label = "background" if index == 0 else ("CL %d" % cl if cl else "earlier")
        for a in ABILITIES:
            if deltas.get(a):
                parts[a].append({"label": label, "value": deltas[a]})
    for row in history["entries"]:
        # Table level increases and table Insight ability increases both count (the replay applies both).
        if row["reason"] in ("level_increase", "insight_selection"):
            label = "CL %d" % row["cl"] if row["reason"] == "level_increase" else "Insight at CL %d" % row["cl"]
            for a, delta in row["changes"].items():
                if isinstance(delta, int) and delta:
                    parts[a].append({"label": label, "value": delta})
    for a in ABILITIES:
        if reset is not None and a in reset:
            start = {"label": "reset", "value": reset[a]}
        else:
            start = {"label": "base", "value": base[a]}
        parts[a] = [start, *parts[a]]
        if sum(p["value"] for p in parts[a]) != final.get(a):
            # Never show a breakdown that disagrees with the score; the total is the truth.
            parts[a] = [{"label": "total", "value": final.get(a, 0)}]
    return parts


def require_ability_history(history: dict[str, Any]) -> None:
    """Reject a replay before any mutation or score-derived recomputation."""
    if not history["legal"]:
        reasons = [reason for row in history["entries"] if not row["gm"]
                   for reason in row["status"]["reasons"]]
        raise FoundryError("TABLETOP_ADVANCE_NOT_LEGAL",
                           "; ".join(reasons) or "This score change needs six whole-number ability scores.",
                           status_code=409)


def open_wheels(sheet: dict[str, Any]) -> None:
    """Write the Wheels a character has opened, and what each gives, into its sheet."""
    for key, cl in path_levels(sheet).items():
        wheel_rows = path_keys.PATHS.get(key, {}).get("index", {}).get("wheels")
        if wheel_rows:
            paths = sheet["path_and_subpath"]
            ranks = feature_choices.wheels(paths.get("feature_build_choices", {}), cl)
            paths["wheels"] = ranks
            grants = [wheel_rows[name][part] for rank, part in (("open", "move"), ("deepened", "deepened"), ("apex", "apex")) for name in ranks[rank]]
            paths["path_feature_record_ids"] = list(dict.fromkeys([*paths["path_feature_record_ids"], *grants]))


def apply(sheet: dict[str, Any], document: Any, mechanics: dict[str, Any] | None = None) -> dict[str, Any]:
    """The sheet with the table's additions: learned Aspects (and their base abilities), learned talents and
    Forged Techniques. The input sheet is not changed."""
    table = normalized(document)
    if "gun" not in table and "land" not in table and "joined_moves" not in table and not any(table[key] for key in ("aspects", "talents", "forged", "manuals", "abilities", "levels", "insights", "immortal_arts", "method_changes", "feature_picks", "feature_choices", "variant_key_abilities", "foundation_status", "being", "lived")) and not feature_choices.untaught(sheet):
        return sheet
    if ebb := table["being"].get("tide", {}).get("out"):  # levels a keeper has let out: they rest in the record until the tide brings them back
        levels = table["levels"][:-ebb]
        cl = levels[-1]["cl"] if levels else 1
        table.update({key: [row for row in table[key] if row["cl"] <= cl] for key in ("abilities", "insights", "method_changes")}, levels=levels)
    from .table_method import replay
    leveled = replay(sheet, table["levels"], table["method_changes"])
    out = copy_to_write(leveled)
    if "land" in table:
        out["land"] = table["land"]
    if "gun" in table:
        out["gun"] = table["gun"]
    if "joined_moves" in table:
        out["path_and_subpath"]["joined_moves"] = table["joined_moves"]
    if table["variant_key_abilities"]:
        # The printed Strength/Dexterity-or-Constitution choice for a Body
        # Refining Aspect. It is a saved table decision read by the compiler,
        # never a change to the sheet's own identity key ability.
        out["body_refining_key_abilities"] = {**dict(out.get("body_refining_key_abilities") or {}), **dict(table["variant_key_abilities"])}
    if table["foundation_status"] and out.get("foundation"):
        out["foundation"] = {**out["foundation"], "status": table["foundation_status"]}
    if table["lived"]:
        out["lived"] = table["lived"]
    if table["being"]:
        being = out["being"] = table["being"]
        if "depth" in being:
            out["path_and_subpath"]["depth"] = being["depth"]
        if being.get("people"):
            out["identity"]["species"] = being["people"]
        if beast.kind_of_core(being.get("core")) == "demonic":
            out["identity"]["creature_types"] = ["Humanoid", "Demon"]
    feature_choices.normalize_acquisition_occurrences(out)
    block = out.setdefault("aspects_and_talents", {})
    aspects = list(block.get("aspect_record_ids") or [])
    automatic = list(block.get("automatic_aspect_component_record_ids") or [])
    learned = list(block.get("learned_talent_record_ids") or [])
    for row in table["aspects"]:
        if row.get("id") and row["id"] not in aspects:
            aspects.append(row["id"])
            granted = base_abilities(row["id"], mechanics) if mechanics is not None else base_ability_index().get(row["id"], [])
            automatic += [key for key in granted if key not in automatic]
    for row in table["talents"]:
        if row.get("id") and (row["id"] not in learned or feature_choices.repeatable(row["id"])):
            learned.append(row["id"])
    gone = aspect_versions.given_up(learned)
    for version in aspect_versions.held(set(learned) - set(block.get("learned_talent_record_ids") or [])).values():
        if choices := version["version"].get("trades_skill"):
            stats = out["ability_scores_and_statistics"]
            skills = skill_rows(stats, {})
            traded = next((skills[name] for name in choices if name in skills and skills[name].rank != 0), None)
            if traded:
                stats["skills"] = [row for row in decode(stats["skills"]) if row != traded.source]
    automatic = [key for key in automatic if key not in gone]
    block.update({"aspect_record_ids": aspects, "automatic_aspect_component_record_ids": automatic, "learned_talent_record_ids": learned})
    existing_forged = out.get("forged_techniques")
    added_forged = [row["technique"] for row in table["forged"] if isinstance(row.get("technique"), dict)]
    if added_forged or not isinstance(existing_forged, dict):
        # A sealed "no technique" marker stays only while nothing is added; a list gains the table's techniques.
        out["forged_techniques"] = [*(existing_forged if isinstance(existing_forged, list) else []), *added_forged]
    out["manuals"] = [row for row in table["manuals"] if "learned" in row]
    # An art out of the journal: listed with the character's training sources; its talents are then known (memorized, below).
    out["training_sources"] = [*(out.get("training_sources") or []), *[manual_source(row) for row in table["manuals"] if "talents" in row]]
    if table["abilities"]:
        history = _ability_history(leveled, table["abilities"])
        require_ability_history(history)
        out = recompute_from_abilities(out, current_scores(sheet), history["scores"])
        reasons = {"gm_respec": "GM score reset", "level_increase": "level increase", "insight_selection": "Insight ability increase"}
        out["ability_scores_and_statistics"]["table_adjustment_note"] = "Ability scores adjusted at the table: " + "; ".join(
            f"{reasons.get(row['reason'], 'score change')} at cultivation level {row['cl']}" for row in table["abilities"]) + "."
    if table["insights"] or table["immortal_arts"]:
        from .table_growth import project
        project(out, table)
    if table["talents"]:
        # The CL each talent was added at, so the sheet's Abilities tab can badge table additions like
        # build ones (combat/tabletop.py sheet_library). Integers only, so it survives a table save/reload.
        out.setdefault("table_advancement", {})["talent_cls"] = {row["id"]: row.get("cl") for row in table["talents"] if row.get("id")}
    # General source-bound acquisition seam: creation and table gains share the
    # menu/resolver and project only the fields named by the source contract.
    answers = [*table["feature_choices"], *(answer for kind in ("aspects", "talents")
               for row in table[kind] for answer in row.get("feature_choices") or [])]
    feature_choices.project_acquisitions(out, answers)
    if table["feature_picks"]:
        # Build picks made at the table for owned features that have none recorded (a character levelled before the
        # pick existed). Only owned features with a pick option are applied; the same resolver as level-up.
        from character_creation.feature_choices import owed as owed_picks, resolve as resolve_feature_choices
        paths = out.setdefault("path_and_subpath", {})
        built = paths.setdefault("feature_build_choices", {})
        owed = owed_picks(out)
        picks = {key: value for key, value in table["feature_picks"].items() if key in owed}
        built.update(resolve_feature_choices([{"canonical_id": key, "display_name": key} for key in owed], picks,
                                             required=False, existing=built))
    open_wheels(out)
    if spring := table.get("spring"):
        from .living_sources import PATH, active_sheet
        paths = out["path_and_subpath"]
        paths.update(spring=spring, depth=spring["depth"])
        if spring["road"] == "pour":
            from creation.gun import CALLS
            paths["paths"] = [dict(row, status="ASLEEP") if row["path_id"] != PATH else row for row in paths["paths"]]
            out = active_sheet(out, CALLS)
            out["path_and_subpath"]["half_ap"] = out["identity"]["path_levels"][PATH] < out["identity"]["cultivation_level"]
    return out


def forge_request(sheet: dict[str, Any], design: dict[str, Any], talent_rows: Iterable[dict[str, Any]], *, project_id: str,
                  mechanics: dict[str, Any] | None = None) -> dict[str, Any]:
    """The Forge constructor's request for this character: its known Aspects and talents with their published source
    bindings (``talent_rows``: catalog records), and the owner's design. The GM override lifts the known-technique
    limit and lets a talent the character does not know supply an effect."""
    have = known(sheet)
    wanted = {design.get("primary_talent_id"), *(design.get("secondary_talent_ids") or [])}
    from character_creation.constructed_arts.aspect_effects import base_effect_rows, part_rows
    from .factory_compiler import TYPED_AUTHORITY
    from .status_text import printed_rules
    if mechanics is None:
        mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
    rows = []
    aspects: dict[str, str] = {}
    for record in talent_rows:  # canonical catalog talents (/api/catalog/canonical/talents)
        talent_id = record.get("canonical_talent_id")
        parts = (mechanics.get(talent_id) or {}).get("split_into") or []
        if talent_id not in have["talents"]:
            continue
        aspect_id = record.get("owning_canonical_aspect_id")
        source = record.get("source_reference") or {}
        if not aspect_id or not source.get("source_file_sha256") or not source.get("source_path"):
            continue
        aspects[aspect_id] = record.get("owning_canonical_aspect_name") or aspect_id.split(".")[-1].replace("_", " ").title()
        row = {"talent_id": talent_id, "aspect_id": aspect_id, "display_name": record.get("display_name") or talent_id,
                     "source": {"source_id": source.get("source_pack"), "path": source["source_path"], "anchor": source.get("source_anchor"),
                                "source_hash": source["source_file_sha256"]},
                     "published_text": str(record.get("full_description") or "")[:4000]}
        rows.extend(part_rows(row, mechanics, printed_rules()) if parts else [row])
    bases = base_effect_rows(have["aspects"], mechanics, printed_rules())
    rows.extend(bases)
    for row in bases:
        aspects.setdefault(row["aspect_id"], row["aspect_id"].split(".")[-1].replace("_", " ").title())
    return {"seed": f"table:{project_id}:{design.get('name') or ''}", "project_id": project_id, "cl": have["cl"], "pb": have["pb"],
            "path_id": have["path_id"] or path_keys.QI_CULTIVATION, "key_ability": path_keys.sheet_key(sheet, have["path_id"]),
            "known_aspects": [{"aspect_id": key, "display_name": value} for key, value in sorted(aspects.items())],
            "known_talents": rows, "known_forged_technique_count": len(have["forged"]),
            "concept": {"name": design.get("name"), "intent": design.get("intent"), "base_form": design.get("base_form"),
                        "primary_talent_id": design.get("primary_talent_id"),
                        "secondary_talent_ids": list(design.get("secondary_talent_ids") or []),
                        "augment_ids": list(design.get("augment_ids") or []), "drawback_ids": list(design.get("drawback_ids") or [])}}
