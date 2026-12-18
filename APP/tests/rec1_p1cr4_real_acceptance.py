"""Fresh production-boundary acceptance for REC1-P1CR4.

The response is a deterministic, publication-safe equivalent of a delegated
Manual Chat answer.  The important boundary in this runner is the real
``manual-response-file`` API route; no private response bytes or provider key
are used.
"""

from __future__ import annotations

import argparse
import copy
import io
import itertools
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.api import create_app
from app.core import Database, FoundryError, Settings, canonical_json, sha256_bytes, sha256_file, sha256_json
from catalog.service import CatalogService
from character_creation.response_materialization import RESPONSE_SCHEMA
from character_creation.service import _provider_payload
from creation_training_authority import (
    SealedBackgroundAspectResolutionError,
    canonical_background_package_ids,
    canonical_selected_background_aspect_ids,
    constructed_outcome,
    constructed_source,
    creation_context_ids,
    creation_route_legality_errors,
    required_choices,
)
import path_keys
from character_builder import CharacterBuilderService
from character_sheet.service import CharacterSheetService
from factory_authoring.starting_kits import (
    choice_menus,
    has_starting_kit,
    highest_path,
    preferred_kit_plan,
)
from project_store.service import ProjectStore
from tests.test_w5_p1r_r1_production_endpoints import aspect_grants
from vendor_adapter.service import FactoryAdapter
from weapon_requirements import owned_weapon_requirements


TARGET_CL = 20
POWER_BAND = "rival/boss"
PATH_IDS = ["tianxia.path.body_refining", "tianxia.path.spirit_awakening"]
SUBPATH_IDS = [
    "tianxia.subpath.body.flesh_crucible",
    "tianxia.tradition.spirit.dreamweaver",
]
METHOD_ID = "METHOD-087"
FOUNDATION_ID = "ancient_desolate_sacred_body_v0_2C"
BACKGROUND_ID = "tianxia.background.abandoned_orphan"
BACKGROUND_ASPECT_ID = "tianxia.background_aspect.scoundrel"
BACKGROUND_TALENT_ID = "tianxia.background_talent.scoundrel.hidden_tool_cache"
ORIGIN_INSIGHT_ID = "tianxia.origin_insight.street_hardened"


def _project_snapshot(db: Database, project_id: str) -> dict[str, Any]:
    with db.connection() as conn:
        project = conn.execute(
            "SELECT revision,project_json FROM projects WHERE project_id=?",
            (project_id,),
        ).fetchone()
        events = [
            row[0]
            for row in conn.execute(
                "SELECT event_json FROM events WHERE project_id=? ORDER BY sequence_no",
                (project_id,),
            )
        ]
    return {
        "revision": project["revision"] if project else None,
        "project_json": project["project_json"] if project else None,
        "events": events,
    }


def _choice_by_id(options: dict[str, Any], slot_id: str, choice_id: str) -> dict[str, Any]:
    category = next(row for row in options["categories"] if row["slot_id"] == slot_id)
    for choice in category.get("choices") or []:
        if choice.get("choice_id") == choice_id:
            return choice
    raise FoundryError(
        "REC1_P1CR4_ACCEPTANCE_CHOICE_MISSING",
        "The pinned builder did not expose a required acceptance choice.",
        details={"slot_id": slot_id, "choice_id": choice_id},
        status_code=500,
    )


def _owner_path(row: dict[str, Any]) -> str | None:
    return row.get("owning_path_id") if isinstance(row.get("owning_path_id"), str) else None


def _build_project(builder: CharacterBuilderService, *, source_reference: str) -> dict[str, Any]:
    options = builder.options()
    subpath_category = next(row for row in options["categories"] if row["slot_id"] == "subpath_choice")
    for path_id, subpath_id in zip(PATH_IDS, SUBPATH_IDS):
        row = _choice_by_id(options, "subpath_choice", subpath_id)
        if _owner_path(row) != path_id:
            raise FoundryError(
                "REC1_P1CR4_ACCEPTANCE_SUBPATH_OWNER_INVALID",
                "A required acceptance Subpath is not owned by its selected Path.",
                details={"path_id": path_id, "subpath_id": subpath_id, "owner": _owner_path(row)},
                status_code=500,
            )
    method = _choice_by_id(options, "method_choice", METHOD_ID)
    route_options = (method.get("method_planning") or {}).get("owner_route_options") or []
    route = next((row for row in route_options if row.get("choice_id") == "route-personal-teacher"), None)
    if not route:
        raise FoundryError(
            "REC1_P1CR4_ACCEPTANCE_METHOD_ROUTE_MISSING",
            "METHOD-087 did not expose the required advertised access route.",
            details={"method_id": METHOD_ID, "route_options": route_options},
            status_code=500,
        )

    aspect_category = next(row for row in options["categories"] if row["slot_id"] == "aspect_priorities")
    planning_aspects = sorted(
        row["choice_id"] for row in aspect_category.get("choices") or []
        if isinstance(row.get("choice_id"), str) and row.get("planning_priority_available")
    )[:15]
    talent_category = next(row for row in options["categories"] if row["slot_id"] == "advancement_skeleton")
    planning_talents = sorted(
        row["choice_id"] for row in talent_category.get("choices") or []
        if isinstance(row.get("choice_id"), str) and row.get("planning_priority_available")
    )[:3]
    item_category = next(row for row in options["categories"] if row["slot_id"] == "item_priorities")
    item_priority = next(
        row["choice_id"]
        for row in sorted(item_category.get("choices") or [], key=lambda value: value["choice_id"])
        if isinstance(row.get("choice_id"), str) and row.get("planning_priority_available") is not False
    )

    selections = {
        "path_choice": PATH_IDS,
        "method_choice": [METHOD_ID],
        "foundation_choice": [FOUNDATION_ID],
        "subpath_choice": SUBPATH_IDS,
        "background_choice": [BACKGROUND_ID],
        "background_aspect_choice": [BACKGROUND_ASPECT_ID],
        "background_talent_choice": [BACKGROUND_TALENT_ID],
        "origin_insight_choice": [ORIGIN_INSIGHT_ID],
    }
    for slot_id, values in selections.items():
        for choice_id in values:
            _choice_by_id(options, slot_id, choice_id)

    created = builder.create_project(
        working_name="",
        concept="",
        target_cl=TARGET_CL,
        power_band=POWER_BAND,
        source_reference=source_reference,
        creation_mode="detailed",
        ability_scores={},
        selections=selections,
        aspect_priority_ids=planning_aspects,
        talent_priority_ids=planning_talents,
        method_planning_mode="EXACT",
        method_route_choice=route["choice_id"],
        method_learning_note="I accept the advertised personal-teacher access route for this exact Method.",
        generation_route="ai_bootstrap",
    )
    created["acceptance_planning"] = {
        "aspect_priority_ids": planning_aspects,
        "talent_priority_ids": planning_talents,
        "item_priority_id": item_priority,
        "method_route": route,
    }
    return created


def _semantic_response(run: dict[str, Any], *, planning: dict[str, Any], locked_records: dict[str, Any] | None = None) -> dict[str, Any]:
    request = run["request"]
    envelope = request["delegated_choice_envelope"]
    choices = envelope.get("choices_by_slot") or {}
    allowed = envelope.get("allowed_choice_ids_by_slot") or {}
    selected_aspects = list(planning["aspect_priority_ids"][:10])
    if any(value not in (allowed.get("aspect_priorities") or []) for value in selected_aspects):
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_ASPECT_AUTHORITY_INVALID", "The acceptance Aspect fixture is outside the frozen envelope.", status_code=500)

    # The provider response template is shape-only (empty acquisition
    # arrays); the legal presented sources are the route modules and the
    # presented first-cycle pairs in the provider contract.  The bootstrap
    # route carries exactly one free pair, and its ordinary Talents must
    # come from that whole route.
    provider_payload = _provider_payload(run, cue_limit=0, display_limit=0)
    provider_contract = provider_payload.get("response_contract") or {}
    expected_pairs = (provider_contract.get("expected_acquisition_counts") or {}).get("aspect_free_talent_pairs")
    pair_count = expected_pairs if type(expected_pairs) is int and expected_pairs > 0 else 1
    route_modules = [
        row for row in provider_payload.get("aspect_route_modules") or []
        if isinstance(row, dict) and isinstance(row.get("free_talent_pair"), dict)
    ]
    free_pairs: list[dict[str, str]] = []
    ordinary_ids: list[str] = []
    if route_modules:
        selected_routes = route_modules[:pair_count]
        free_pairs = [copy.deepcopy(row["free_talent_pair"]) for row in selected_routes]
        for effective_cl in range(1, TARGET_CL + 1):
            # Every ordinary Talent must come from a selected route at its
            # CL; the first selected route assigns one at every CL.
            assigned = (selected_routes[0].get("ordinary_talent_ids_by_cl") or {}).get(str(effective_cl))
            if not isinstance(assigned, str) or not assigned:
                raise FoundryError(
                    "REC1_P1CR4_ACCEPTANCE_ROUTE_UNRESOLVED",
                    "The presented route module does not assign an ordinary Talent at this CL.",
                    details={"effective_cl": effective_cl},
                    status_code=500,
                )
            ordinary_ids.append(assigned)
    else:
        free_pairs = copy.deepcopy(provider_contract.get("presented_legal_first_cycle_pairs") or [])[:pair_count]
        ordinary_by_cl = provider_contract.get("presented_legal_ordinary_talent_ids_by_cl") or {}
        ordinary_ids = [(ordinary_by_cl.get(str(cl)) or [None])[0] for cl in range(1, TARGET_CL + 1)]
    if (
        len(free_pairs) != pair_count
        or len(ordinary_ids) != TARGET_CL
        or any(not isinstance(value, str) or not value for value in ordinary_ids)
        or len(set(ordinary_ids)) != len(ordinary_ids)
    ):
        raise FoundryError(
            "REC1_P1CR4_ACCEPTANCE_ROUTE_UNRESOLVED",
            "The provider contract does not present a complete legal free pair and ordinary sequence.",
            details={"free_pairs": free_pairs, "ordinary_count": len(ordinary_ids)},
            status_code=500,
        )

    # Read the Paths the sealed envelope actually offers at each CL; the
    # alternating pick is only the preference among offered Paths (and the
    # fallback for a CL the envelope does not list).
    presented_by_cl: dict[int, list[str]] = {}
    for row in envelope.get("path_progression_choices") or []:
        if isinstance(row, dict) and type(row.get("cl")) is int:
            offered = [value for value in row.get("path_ids") or [] if value in PATH_IDS]
            if offered:
                presented_by_cl[row["cl"]] = offered
    progression_by_cl = {}
    for effective_cl in range(1, TARGET_CL + 1):
        preferred_path = PATH_IDS[(effective_cl - 1) % len(PATH_IDS)]
        offered = presented_by_cl.get(effective_cl) or []
        if offered and preferred_path not in offered:
            preferred_path = next(value for value in PATH_IDS if value in offered)
        progression_by_cl[str(effective_cl)] = preferred_path
    selected_milestones = [
        row
        for row in envelope.get("advancement_choice_milestones") or []
        if isinstance(row, dict)
        and row.get("path_id") in PATH_IDS
        and progression_by_cl.get(str(row.get("cl"))) == row.get("path_id")
    ]
    selected_milestones.sort(key=lambda row: (int(row.get("cl") or 0), PATH_IDS.index(row.get("path_id"))))
    insight_authority = (
        ((envelope.get("typed_choice_authority_by_slot") or {}).get("insight_priorities") or {})
        .get("stage2_authority_by_choice")
        or {}
    )
    insight_choices = choices.get("insight_priorities") or {}
    present_choice_ids = (
        (set(PATH_IDS) & set(progression_by_cl.values()))
        | {METHOD_ID, FOUNDATION_ID}
        | set(selected_aspects)
    )
    present_choice_ids.update(row["talent_id"] for row in free_pairs)
    used_insights: set[str] = set()
    base_scores = {"STR": 8, "DEX": 14, "CON": 14, "INT": 15, "WIS": 12, "CHA": 8}
    scores = dict(base_scores)
    insight_occurrences: list[dict[str, Any]] = []
    ability_changes: dict[str, dict[str, Any]] = {}
    asi_paths: set[str] = set()

    def _legal_asi_deltas(milestone_row: dict[str, Any]) -> dict[str, int] | None:
        # Mirror the engine's ASI candidates: distinct abilities from the
        # bound rule, deltas from its allowed_deltas, summing exactly to
        # its budget, each within its cap at the current fixture scores.
        rule = milestone_row.get("ability_change") or milestone_row.get("ability_score_change")
        preferred = "INT" if milestone_row.get("path_id") == PATH_IDS[0] else "WIS"
        if not isinstance(rule, dict):
            # Legacy envelopes carried no bound rule; keep the fixture's
            # original single-ability pick for those rows only.
            return {preferred: 2}
        allowed_deltas = sorted(
            {value for value in rule.get("allowed_deltas") or [] if type(value) is int and value > 0}
        )
        budget = rule.get("budget") if type(rule.get("budget")) is int else None
        cap = rule.get("cap") if type(rule.get("cap")) is int else None
        allowed_cls = rule.get("allowed_cls")
        if (
            not allowed_deltas
            or budget is None
            or budget <= 0
            or cap is None
            or cap <= 0
            or (isinstance(allowed_cls, list) and milestone_row.get("cl") not in allowed_cls)
        ):
            return None
        raw_abilities = rule.get("allowed_abilities")
        abilities = (
            sorted({value for value in raw_abilities if isinstance(value, str) and value in scores})
            if isinstance(raw_abilities, list) and raw_abilities
            else sorted(scores)
        )
        if not abilities:
            return None
        candidates: list[dict[str, int]] = []
        for count in range(1, len(abilities) + 1):
            for selected in itertools.combinations(abilities, count):
                for deltas in itertools.product(allowed_deltas, repeat=count):
                    if sum(deltas) != budget:
                        continue
                    if any(scores[ability] + delta > cap for ability, delta in zip(selected, deltas)):
                        continue
                    candidates.append(dict(zip(selected, deltas)))
        for candidate in candidates:
            if list(candidate) == [preferred]:
                return candidate
        return candidates[0] if candidates else None

    for milestone in selected_milestones:
        milestone_id = milestone.get("milestone_id")
        path_id = milestone.get("path_id")
        effective_cl = int(milestone.get("cl") or 0)
        allowed_kinds = [
            value for value in milestone.get("allowed_kinds") or [] if isinstance(value, str)
        ]
        asi_deltas = (
            _legal_asi_deltas(milestone)
            if not allowed_kinds or "ability_score_change" in allowed_kinds
            else None
        )
        if asi_deltas is not None and path_id not in asi_paths:
            ability_changes[str(milestone_id)] = {"deltas": asi_deltas}
            asi_paths.add(path_id)
            for ability, delta in asi_deltas.items():
                scores[ability] += delta
            continue
        if allowed_kinds and "cultivation_insight_acquisition" not in allowed_kinds:
            if asi_deltas is None:
                raise FoundryError(
                    "REC1_P1CR4_ACCEPTANCE_ASI_UNRESOLVED",
                    "The pinned source authority cannot supply a legal Ability Score Improvement for this milestone.",
                    details={"milestone_id": milestone_id, "effective_cl": effective_cl},
                    status_code=500,
                )
            ability_changes[str(milestone_id)] = {"deltas": asi_deltas}
            asi_paths.add(path_id)
            for ability, delta in asi_deltas.items():
                scores[ability] += delta
            continue
        selected_insight: tuple[str, dict[str, Any]] | None = None
        # A Subpath is prerequisite proof only once its sealed attainment CL
        # has passed, matching the engine's causal creation context.
        present_ids = present_choice_ids | creation_context_ids(
            {"subpath_choice": SUBPATH_IDS},
            choices,
            envelope.get("typed_choice_authority_by_slot") or {},
            current_cl=effective_cl,
        )
        for insight_id in sorted(allowed.get("insight_priorities") or []):
            if insight_id in used_insights:
                continue
            authority_row = insight_authority.get(insight_id) or {}
            allowed_cls = authority_row.get("allowed_cls") or authority_row.get("allowed_effective_cls")
            if not isinstance(allowed_cls, list) or effective_cl not in allowed_cls:
                continue
            choice_row = insight_choices.get(insight_id) or {}
            required_ids = {
                row.get("target_id")
                for row in choice_row.get("prerequisites") or []
                if isinstance(row, dict) and row.get("operator") == "requires"
            }
            if not required_ids.issubset(present_ids | used_insights):
                continue
            rule = authority_row.get("ability_change") or authority_row.get("insight_ability_change") or {}
            if not rule:
                continue
            amount = int(rule.get("amount") or 1)
            ability = next(
                (
                    value
                    for value in rule.get("allowed_abilities") or []
                    if isinstance(value, str)
                    and scores.get(value, 0) + amount <= int(rule.get("cap") or 20)
                ),
                None,
            )
            if ability is None:
                continue
            selected_insight = (insight_id, {"ability": ability})
            break
        if selected_insight is None and asi_deltas is not None:
            ability_changes[str(milestone_id)] = {"deltas": asi_deltas}
            asi_paths.add(path_id)
            for ability, delta in asi_deltas.items():
                scores[ability] += delta
            continue
        if selected_insight is None:
            raise FoundryError(
                "REC1_P1CR4_ACCEPTANCE_INSIGHT_UNRESOLVED",
                "The pinned source authority cannot supply one distinct legal Insight for every selected Path milestone.",
                details={"milestone_id": milestone_id, "effective_cl": effective_cl},
                status_code=500,
            )
        insight_id, parameters = selected_insight
        used_insights.add(insight_id)
        present_choice_ids.add(insight_id)
        if parameters:
            scores[parameters["ability"]] += int(
                (insight_authority.get(insight_id) or {}).get("ability_change", {}).get("amount")
                or (insight_authority.get(insight_id) or {}).get("insight_ability_change", {}).get("amount")
                or 1
            )
        occurrence: dict[str, Any] = {"insight_id": insight_id, "milestone_id": milestone_id}
        if parameters:
            occurrence["parameters"] = parameters
        insight_occurrences.append(occurrence)

    by_slot = {
        "path_choice": PATH_IDS,
        "method_choice": [METHOD_ID],
        "foundation_choice": [FOUNDATION_ID],
        "subpath_choice": SUBPATH_IDS,
        "background_choice": [BACKGROUND_ID],
        "background_aspect_choice": [BACKGROUND_ASPECT_ID],
        "background_talent_choice": [BACKGROUND_TALENT_ID],
        "origin_insight_choice": [ORIGIN_INSIGHT_ID],
        "aspect_priorities": list(planning["aspect_priority_ids"]),
        "advancement_skeleton": list(ordinary_ids),
        "insight_priorities": sorted(used_insights),
        "item_priorities": [planning["item_priority_id"]],
    }

    # Creation training is part of the sealed acquisition contract: pick
    # causal legal routes in the same present-state order the validator
    # replays (prior ordinary Talents join the known Talents as CLs pass).
    trained_choices: list[dict[str, Any]] = []
    training_contract = envelope.get("creation_training_contract")
    if isinstance(training_contract, dict):
        routes_by_id = training_contract.get("records") or {}
        typed_authority = envelope.get("typed_choice_authority_by_slot") or {}
        try:
            canonical_aspects = set(
                canonical_selected_background_aspect_ids(by_slot, choices, typed_authority).values()
            )
        except SealedBackgroundAspectResolutionError:
            canonical_aspects = set()
        package_aspects, package_talents = canonical_background_package_ids(by_slot, typed_authority)
        canonical_aspects |= set(package_aspects)
        known_aspects = {row["aspect_id"] for row in free_pairs} | canonical_aspects
        known_talents = {row["talent_id"] for row in free_pairs} | {BACKGROUND_TALENT_ID} | set(package_talents)
        used_ids = known_aspects | known_talents | {BACKGROUND_ASPECT_ID} | set(ordinary_ids)
        for effective_cl in range(1, TARGET_CL + 1):
            known_talents.update(ordinary_ids[: effective_cl - 1])
            required = required_choices(training_contract, effective_cl)
            if required is None:
                continue
            for slot in range(1, required + 1):
                present_ids = (
                    creation_context_ids(by_slot, choices, typed_authority, current_cl=effective_cl)
                    | known_aspects
                    | known_talents
                )
                picked: dict[str, Any] | None = None
                for record_id in sorted(routes_by_id):
                    route = routes_by_id[record_id]
                    if not isinstance(route, dict) or route.get("choice_type") != "new_aspect" or record_id in used_ids:
                        continue
                    if locked_records is not None and record_id not in locked_records:
                        continue
                    if creation_route_legality_errors(route, cl=effective_cl, present_ids=present_ids, candidate_ids=(record_id,)):
                        continue
                    bonus_id = next(
                        (
                            candidate_id
                            for candidate_id in sorted(routes_by_id)
                            if isinstance(routes_by_id.get(candidate_id), dict)
                            and routes_by_id[candidate_id].get("content_type") == "talent"
                            and routes_by_id[candidate_id].get("choice_type") == "known_aspect_talent"
                            and routes_by_id[candidate_id].get("owning_aspect_id") == record_id
                            and routes_by_id[candidate_id].get("bonus_talent_eligible") is True
                            and candidate_id not in used_ids
                            and (locked_records is None or candidate_id in locked_records)
                            and not creation_route_legality_errors(
                                routes_by_id[candidate_id],
                                cl=effective_cl,
                                present_ids=present_ids,
                                candidate_ids=(record_id, candidate_id),
                                prior_choice_ids=(record_id,),
                            )
                        ),
                        None,
                    )
                    if bonus_id is None:
                        continue
                    picked = {
                        "cl": effective_cl,
                        "slot": slot,
                        "choice_type": "new_aspect",
                        "record_id": record_id,
                        "bonus_talent_id": bonus_id,
                        "source": constructed_source(route, choice_type="new_aspect"),
                        "outcome": constructed_outcome(),
                    }
                    break
                if picked is None:
                    for record_id in sorted(routes_by_id):
                        route = routes_by_id[record_id]
                        if not isinstance(route, dict) or route.get("choice_type") != "known_aspect_talent" or record_id in used_ids:
                            continue
                        if locked_records is not None and record_id not in locked_records:
                            continue
                        if route.get("owning_aspect_id") not in known_aspects:
                            continue
                        if creation_route_legality_errors(route, cl=effective_cl, present_ids=present_ids, candidate_ids=(record_id,)):
                            continue
                        picked = {
                            "cl": effective_cl,
                            "slot": slot,
                            "choice_type": "known_aspect_talent",
                            "record_id": record_id,
                            "source": constructed_source(route, choice_type="known_aspect_talent"),
                            "outcome": constructed_outcome(),
                        }
                        break
                if picked is None:
                    raise FoundryError(
                        "REC1_P1CR4_ACCEPTANCE_TRAINED_CHOICE_UNRESOLVED",
                        "The sealed creation-training routes cannot supply one legal trained choice at this CL and slot.",
                        details={"effective_cl": effective_cl, "slot": slot},
                        status_code=500,
                    )
                trained_choices.append(picked)
                used_ids.add(picked["record_id"])
                if picked["choice_type"] == "new_aspect":
                    known_aspects.add(picked["record_id"])
                    known_talents.add(picked["bonus_talent_id"])
                    used_ids.add(picked["bonus_talent_id"])
                else:
                    known_talents.add(picked["record_id"])

    acquisition_intent: dict[str, Any] = {
        "aspect_free_talent_pairs": free_pairs,
        "ordinary_talent_ids": ordinary_ids,
        "insight_occurrences": insight_occurrences,
    }
    if isinstance(training_contract, dict):
        acquisition_intent["trained_choices"] = trained_choices
    if isinstance(envelope.get("explicit_forging_contract"), dict):
        acquisition_intent["forged_technique_concepts"] = []

    # The production walk commits a starting-kit decision (Path option plus
    # one pick per closed kit choice) whenever the selected Background and
    # highest Path publish a kit; finalize constructs equipment from it and
    # the runner reports it. Mirror that decision with the first legal pick
    # at each choice, re-reading the menus as picks accumulate, because the
    # walk rebuilds each menu from committed state.
    kit_path_id = highest_path(PATH_IDS, progression_by_cl)
    if has_starting_kit(BACKGROUND_ID, kit_path_id):
        kit_package_aspects, kit_package_talents = canonical_background_package_ids(
            by_slot, envelope.get("typed_choice_authority_by_slot") or {}
        )
        owned_talents = (
            set(ordinary_ids)
            | {row["talent_id"] for row in free_pairs}
            | set(kit_package_talents)
        )
        known_aspects = {row["aspect_id"] for row in free_pairs} | set(kit_package_aspects)
        for row in trained_choices:
            if row.get("choice_type") == "new_aspect":
                known_aspects.add(row["record_id"])
                owned_talents.add(row["bonus_talent_id"])
            elif row.get("choice_type") == "known_aspect_talent":
                owned_talents.add(row["record_id"])
        weapon_requirements = owned_weapon_requirements(owned_talents, known_aspects)
        preferences = [
            value
            for value in (
                request.get("owner_gear_preferences")
                or envelope.get("owner_gear_preferences")
                or request.get("kit_hint_gear_ids")
                or envelope.get("kit_hint_gear_ids")
                or []
            )
            if isinstance(value, str) and value
        ]
        plan = (
            preferred_kit_plan(
                BACKGROUND_ID, kit_path_id, preferences, requirements=weapon_requirements
            )
            if preferences
            else None
        )
        path_option = plan["path_option"] if plan else "option_a"
        pinned_picks = (plan.get("picks") or {}) if plan and plan.get("path_option") == path_option else {}
        picks: dict[str, int] = {}
        for menu_row in choice_menus(BACKGROUND_ID, kit_path_id, path_option):
            choice_id = menu_row["choice_id"]
            menu = next(
                row
                for row in choice_menus(
                    BACKGROUND_ID, kit_path_id, path_option,
                    requirements=weapon_requirements, picks=picks,
                )
                if row["choice_id"] == choice_id
            )
            pinned = pinned_picks.get(choice_id)
            if type(pinned) is int and pinned in menu["allowed_indices"]:
                picks[choice_id] = pinned
            elif menu["allowed_indices"]:
                picks[choice_id] = menu["allowed_indices"][0]
            else:
                raise FoundryError(
                    "REC1_P1CR4_ACCEPTANCE_STARTING_KIT_UNRESOLVED",
                    "The sealed starting-kit menus offer no legal pick for the acceptance fixture.",
                    details={"choice_id": choice_id, "path_id": kit_path_id},
                    status_code=500,
                )
        starting_kit: dict[str, Any] = {
            "path_option": path_option,
            "picks": dict(sorted(picks.items())),
        }
        if plan and plan.get("path_option") == path_option and plan.get("purchases"):
            starting_kit["purchases"] = list(plan["purchases"])
        acquisition_intent["starting_kit"] = starting_kit

    advertised_fields = ((request.get("bounded_choice_contract") or {}).get("fields") or {})
    advertised_fields = advertised_fields if isinstance(advertised_fields, dict) else {}
    bounded_choices: dict[str, Any] = {
        "ability_scores": base_scores,
        "ability_score_changes_by_milestone_id": ability_changes,
        "path_progression_by_cl": progression_by_cl,
    }
    background_adjustment = (
        ((envelope.get("typed_choice_authority_by_slot") or {}).get("background_choice") or {})
        .get("ability_adjustment_by_choice") or {}
    ).get(BACKGROUND_ID) or {}
    if isinstance(background_adjustment.get("ability_adjustment"), dict):
        background_adjustment = background_adjustment["ability_adjustment"]
    background_amounts = [
        value
        for value in (background_adjustment.get("allowed_amounts") or background_adjustment.get("amount_choices") or [])
        if type(value) is int
    ]
    background_cap = background_adjustment.get("cap") if type(background_adjustment.get("cap")) is int else 20
    background_pair = next(
        (
            (ability, amount)
            for amount in (background_amounts or [background_adjustment.get("amount")])
            if type(amount) is int
            for ability in background_adjustment.get("allowed_abilities") or []
            if isinstance(ability, str) and base_scores.get(ability, 0) + amount <= background_cap
        ),
        None,
    )
    if background_pair is None and "background_ability" in advertised_fields:
        raise FoundryError(
            "REC1_P1CR4_ACCEPTANCE_BACKGROUND_UNRESOLVED",
            "The sealed Background authority offers no legal ability adjustment for the acceptance fixture.",
            details={"background_id": BACKGROUND_ID},
            status_code=500,
        )
    bounded_choices["background_ability"] = background_pair[0] if background_pair else "DEX"
    if background_amounts:
        bounded_choices["background_ability_amount"] = background_pair[1] if background_pair else background_amounts[0]
    if "foundation_initial_stage" in advertised_fields:
        stage_options = (
            ((advertised_fields.get("foundation_initial_stage") or {}).get("options_by_foundation_id") or {})
            .get(FOUNDATION_ID) or []
        )
        if stage_options:
            bounded_choices["foundation_initial_stage"] = stage_options[0]
    if path_keys.CHOICE_FIELD in advertised_fields:
        bounded_choices[path_keys.CHOICE_FIELD] = {
            path_id: path_keys.key_options(path_id)[0]
            for path_id in PATH_IDS
            if len(path_keys.key_options(path_id)) > 1
        }
    starting_contract = ((request.get("bounded_choice_contract") or {}).get("starting_proficiency_choice_contract") or {})
    starting_fields = starting_contract.get("fields") or {} if isinstance(starting_contract, dict) else {}
    for field, selected_ids in {
        "path_skill_choices_by_path_id": PATH_IDS,
        "background_language_choices_by_background_id": [BACKGROUND_ID],
        "origin_skill_choices_by_origin_id": [ORIGIN_INSIGHT_ID],
    }.items():
        if field not in advertised_fields:
            continue
        entries = starting_fields.get(field) or {}
        if isinstance(entries.get("entries"), dict):
            entries = entries["entries"]
        values_by_id: dict[str, list[str]] = {}
        for choice_id in selected_ids:
            entry = entries.get(choice_id) if isinstance(entries, dict) else None
            if not isinstance(entry, dict):
                continue
            count = (
                entry.get("language_choice_count")
                if field == "background_language_choices_by_background_id"
                else entry.get("required_count")
            )
            allowed_values = entry.get("allowed_values") or []
            if type(count) is int and count > 0 and len(allowed_values) >= count:
                values_by_id[choice_id] = list(allowed_values[:count])
        bounded_choices[field] = values_by_id
    if advertised_fields:
        bounded_choices = {key: value for key, value in bounded_choices.items() if key in advertised_fields}

    response = {
        "schema": RESPONSE_SCHEMA,
        "request_sha256": request["request_sha256"],
        "selection_intent": {"by_slot": by_slot},
        "acquisition_intent": acquisition_intent,
        "bounded_choices": bounded_choices,
        "owner_descriptive_fields": {
            "identity": {
                "name": "REC1-P1CR4 Dual Path Response",
                "title": "Reed-and-Lantern Wanderer",
            },
            "concept": "A source-backed Body Refining and Spirit Awakening production acceptance character.",
        },
    }
    return response


def _request_schema(client: TestClient, run_id: str, headers: dict[str, str]) -> dict[str, Any]:
    package = client.get(f"/api/character-creation/runs/{run_id}/complete-request.zip", headers=headers)
    if package.status_code != 200:
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_REQUEST_PACKAGE_INVALID", "The complete request endpoint did not return 200.", details={"status": package.status_code, "body": package.text[:2000]}, status_code=500)
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        if archive.testzip() is not None or "RESPONSE_SCHEMA.json" not in archive.namelist():
            raise FoundryError("REC1_P1CR4_ACCEPTANCE_REQUEST_PACKAGE_INVALID", "The complete request ZIP failed its CRC/schema check.", status_code=500)
        return json.loads(archive.read("RESPONSE_SCHEMA.json"))["preferred_response"]


def _response_schema_slot(response_schema: dict[str, Any], slot_id: str) -> dict[str, Any]:
    selection = response_schema.get("properties", {}).get("selection_intent", {})
    by_slot = selection.get("properties", {}).get("by_slot", {}) if isinstance(selection, dict) else {}
    properties = by_slot.get("properties", {}) if isinstance(by_slot, dict) else {}
    slot_schema = properties.get(slot_id) if isinstance(properties, dict) else None
    if not isinstance(slot_schema, dict):
        raise FoundryError(
            "REC1_P1CR4_ACCEPTANCE_RESPONSE_SCHEMA_SLOT_MISSING",
            "The sealed preferred response schema does not expose the required selection slot.",
            details={"slot_id": slot_id},
            status_code=500,
        )
    return slot_schema


def _start_run(
    client: TestClient, builder: CharacterBuilderService, headers: dict[str, str], *,
    source: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    created = _build_project(builder, source_reference=source)
    project_id = created["project"]["project_id"]
    response = client.post(
        f"/api/projects/{project_id}/character-creation/runs",
        headers=headers,
        json={"execution_mode": "MANUAL_CHAT", "idempotency_key": f"p1cr4.{source.replace(' ', '-')}.{project_id[:8]}"},
    )
    if response.status_code != 200:
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_RUN_START_FAILED", "The production run-start endpoint failed.", details={"status": response.status_code, "body": response.text[:1000]}, status_code=500)
    return created, response.json()


def _error_category(run: dict[str, Any]) -> str | None:
    error = run.get("submission_error") or ((run.get("validation") or {}).get("last_submission_error") or {})
    return error.get("category") or error.get("stage") if isinstance(error, dict) else None


def _run_diagnostic_checks(
    client: TestClient, builder: CharacterBuilderService, execution: Any, headers: dict[str, str],
    response: dict[str, Any],
) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    _created, malformed_start = _start_run(client, builder, headers, source="REC1-P1CR4 malformed JSON")
    malformed_run_id = malformed_start["run_id"]
    malformed = client.post(
        f"/api/character-creation/runs/{malformed_run_id}/manual-response-file?filename=malformed.json",
        headers={**headers, "Content-Type": "application/json"},
        content=b'{"schema":',
    )
    malformed_run = malformed.json()
    malformed_error = malformed_run.get("submission_error") or {}
    checks["malformed_json_category_and_line_column"] = (
        malformed.status_code == 200
        and malformed_run.get("status") == "NEEDS_REVIEW"
        and _error_category(malformed_run) == "JSON_SCHEMA"
        and isinstance(malformed_error.get("details", {}).get("line"), int)
        and isinstance(malformed_error.get("details", {}).get("column"), int)
    )

    _created, binding_start = _start_run(
        client, builder, headers, source="REC1-P1CR4 request binding",
    )
    binding_run_id = binding_start["run_id"]
    binding_response = copy.deepcopy(response)
    binding_response["request_sha256"] = "0" * 64
    binding = client.post(
        f"/api/character-creation/runs/{binding_run_id}/manual-response-file",
        params={"filename": "binding-mismatch.json"},
        headers={**headers, "Content-Type": "application/json"},
        content=canonical_json(binding_response).encode("utf-8"),
    )
    # A request-binding mismatch is retryable: the manual-response-file route
    # records the failed upload while retaining WAITING_FOR_RESPONSE, so prove
    # the diagnostic through the real persisted-run GET boundary as well.
    binding_response_body = binding.json()
    binding_persisted = client.get(f"/api/character-creation/runs/{binding_run_id}", headers=headers)
    binding_run = binding_persisted.json() if binding_persisted.status_code == 200 else {}
    checks["request_binding_category"] = (
        binding.status_code == 409
        and binding_persisted.status_code == 200
        and binding_run.get("status") in {"WAITING_FOR_RESPONSE", "NEEDS_REVIEW"}
        and _error_category(binding_run) == "REQUEST_BINDING"
    )

    _created, semantic_start = _start_run(
        client, builder, headers, source="REC1-P1CR4 semantic legality",
    )
    semantic_run_id = semantic_start["run_id"]
    semantic_internal = execution.get(semantic_run_id)
    semantic_response = copy.deepcopy(response)
    semantic_response["request_sha256"] = semantic_internal["request"]["request_sha256"]
    semantic_response["selection_intent"]["by_slot"]["path_choice"] = ["tianxia.path.qi_cultivation"]
    semantic = client.post(
        f"/api/character-creation/runs/{semantic_run_id}/manual-response-file?filename=semantic.json",
        headers={**headers, "Content-Type": "application/json"},
        content=canonical_json(semantic_response).encode("utf-8"),
    )
    semantic_run = semantic.json()
    checks["semantic_legality_category"] = (
        semantic.status_code == 200
        and semantic_run.get("status") == "NEEDS_REVIEW"
        and _error_category(semantic_run) in {"SEMANTIC_AUTHORITY", "LEGALITY"}
    )
    checks["all_diagnostic_categories_proven"] = all(checks.values())
    return {
        "checks": checks,
        "malformed": {"run_id": malformed_run_id, "status": malformed_run.get("status"), "error": malformed_error},
        "binding": {
            "run_id": binding_run_id,
            "submit_status": binding.status_code,
            "submit_error": binding_response_body,
            "persisted_get_status": binding_persisted.status_code,
            "status": binding_run.get("status"),
            "error": binding_run.get("submission_error") or ((binding_run.get("validation") or {}).get("last_submission_error") if isinstance(binding_run.get("validation"), dict) else None),
        },
        "semantic": {"run_id": semantic_run_id, "status": semantic_run.get("status"), "error": semantic_run.get("submission_error")},
    }


def _failed_checks(checks: dict[str, bool]) -> str:
    return ", ".join(key for key, passed in checks.items() if not passed)


def _assert_finalized(
    *,
    settings: Settings,
    db: Database,
    execution: Any,
    finalized: dict[str, Any],
    project_id: str,
    response: dict[str, Any],
    planning: dict[str, Any],
) -> dict[str, Any]:
    if finalized.get("status") != "CLEAN_AND_FINALIZED":
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_FINAL_STATUS_INVALID", "The production Finalize endpoint did not reach CLEAN_AND_FINALIZED.", details={"status": finalized.get("status")}, status_code=409)
    final_plan = finalized.get("final_plan") or {}
    resolution = final_plan.get("resolution") or {}
    selected = resolution.get("selected_choices_by_slot") or {}
    if set(resolution.get("actual_advancing_path_ids") or []) != set(PATH_IDS):
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_PATHS_INVALID", "The final plan did not preserve exactly Body Refining and Spirit Awakening.", details={"paths": resolution.get("actual_advancing_path_ids")}, status_code=409)
    if (
        resolution.get("method_id") != METHOD_ID
        or resolution.get("foundation_id") != FOUNDATION_ID
        or list(selected.get("subpath_choice") or []) != SUBPATH_IDS
    ):
        raise FoundryError(
            "REC1_P1CR4_ACCEPTANCE_NONASPECT_CHOICES_INVALID",
            "The final plan did not preserve the exact Method/Foundation/Subpath selections.",
            details={
                "method": resolution.get("method_id"),
                "foundation": resolution.get("foundation_id"),
                "subpaths": selected.get("subpath_choice"),
            },
            status_code=409,
        )
    catalog_authority = final_plan.get("catalog_response_authority") or {}
    accepted_aspects = list(catalog_authority.get("accepted_aspect_ids") or [])
    accepted_free = list(catalog_authority.get("accepted_free_aspect_talent_ids") or [])
    accepted_ordinary = list(catalog_authority.get("accepted_ordinary_talent_ids") or [])
    # catalog_stage2_selections counts both the CL1 pair and the later
    # constructed Aspect/bonus events; the Background has its own lane.
    expected_grants = aspect_grants(response)
    expected_ordinary = response["acquisition_intent"]["ordinary_talent_ids"]
    if (
        len(expected_grants) < 10
        or sorted(accepted_aspects) != sorted(expected_grants)
        or sorted(accepted_free) != sorted(expected_grants.values())
        or len(accepted_ordinary) != TARGET_CL
        or accepted_ordinary != expected_ordinary
    ):
        raise FoundryError(
            "REC1_P1CR4_ACCEPTANCE_CATALOG_COUNTS_INVALID",
            "The final canonical grant plan did not preserve the requested Aspect and Talent acquisitions.",
            details={"expected_grants": expected_grants, "aspects": accepted_aspects, "free_talents": accepted_free, "ordinary_talents": accepted_ordinary},
            status_code=409,
        )
    intent = (finalized.get("response") or {}).get("parsed_plan", {}).get("canonical_selection_intent") or {}
    if list((intent.get("planning_preferences_by_slot") or {}).get("item_priorities") or []) != [planning["item_priority_id"]]:
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_ITEM_PLANNING_INVALID", "The item planning proposal was not retained as a planning-only semantic preference.", status_code=409)

    dry_run = finalized.get("dry_run") or {}
    if dry_run.get("deterministic") is not True or dry_run.get("independent_compilations") != 2:
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_DETERMINISM_INVALID", "Finalize did not retain deterministic evidence from two isolated compilations.", details={"dry_run": dry_run}, status_code=409)
    portable = (finalized.get("outputs") or {}).get("portable_character") or {}
    audit = portable.get("audit") or {}
    package_path = Path(str(audit.get("path") or ""))
    package_sha = sha256_file(package_path) if package_path.is_file() else None
    if not package_path.is_file() or package_sha != audit.get("sha256") or package_path.stat().st_size != audit.get("bytes"):
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_PACKAGE_INVALID", "Finalize did not produce an identity-verified portable Character package.", details={"path": str(package_path), "audit": audit}, status_code=409)
    if audit.get("crc_validation", {}).get("status") != "VALID" or audit.get("checksum_manifest", {}).get("coverage_status") != "EXACT":
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_PACKAGE_AUDIT_INVALID", "The completed package lacks exact CRC/checksum coverage.", details={"audit": audit}, status_code=409)
    clean_import = portable.get("clean_import") or {}
    first = clean_import.get("first") or {}
    second = clean_import.get("second") or {}
    sheet_proof = clean_import.get("character_sheet") or {}
    gm_proof = clean_import.get("gm_model") or {}
    if (
        first.get("status") not in {"IMPORTED", "GM_SCREEN_SOURCE_CONSUMER_VERIFIED"}
        or second.get("status") not in {"ALREADY_INSTALLED_IDENTICAL", "GM_SCREEN_SOURCE_CONSUMER_VERIFIED"}
        or sheet_proof.get("semantic_equal") is not True
        or gm_proof.get("semantic_equal") is not True
    ):
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_IMPORT_EQUALITY_INVALID", "Export/import/reimport did not prove semantic equality.", details={"clean_import": clean_import}, status_code=409)

    required_package_members = {
        "PACKAGE_MANIFEST.json",
        "SHA256SUMS.txt",
        "Tianxia_GM_Character_Model_v2.json",
        "Tianxia_GM_Character_View_Model_v2.json",
        "Tianxia_Owner_Character_Sheet_v1.json",
        "source/Character_Project.tianxia-project.zip",
        "READINESS.json",
    }
    with zipfile.ZipFile(package_path) as archive:
        members = set(archive.namelist())
        missing_members = sorted(required_package_members - members)
        if missing_members:
            raise FoundryError(
                "REC1_P1CR4_ACCEPTANCE_PACKAGE_MEMBERS_INVALID",
                "The completed ZIP is missing one or more authoritative acceptance members.",
                details={"missing_members": missing_members},
                status_code=409,
            )
        owner_sheet = json.loads(archive.read("Tianxia_Owner_Character_Sheet_v1.json"))
        gm_model = json.loads(archive.read("Tianxia_GM_Character_Model_v2.json"))
    owner_identity = owner_sheet.get("identity") if isinstance(owner_sheet, dict) else {}
    owner_identity = owner_identity if isinstance(owner_identity, dict) else {}
    gm_identity = gm_model.get("identity") if isinstance(gm_model, dict) else {}
    gm_identity = gm_identity if isinstance(gm_identity, dict) else {}
    owner_path_surface = owner_sheet.get("path_and_subpath") if isinstance(owner_sheet, dict) else {}
    owner_path_surface = owner_path_surface if isinstance(owner_path_surface, dict) else {}
    package_bindings = {
        (row.get("path_id"), row.get("subpath_id"))
        for row in owner_path_surface.get("bindings") or []
        if isinstance(row, dict)
    }
    expected_bindings = set(zip(PATH_IDS, SUBPATH_IDS))
    owner_aspects = owner_sheet.get("aspects_and_talents") if isinstance(owner_sheet, dict) else {}
    owner_aspects = owner_aspects if isinstance(owner_aspects, dict) else {}
    exported_aspect_ids = set(owner_aspects.get("aspect_record_ids") or [])
    exported_talent_ids = set(owner_aspects.get("learned_talent_record_ids") or [])
    exported_insight_ids = set(owner_aspects.get("cultivation_insight_record_ids") or [])
    exported_insight_occurrences = [
        row for row in owner_aspects.get("cultivation_insight_occurrences") or []
        if isinstance(row, dict)
    ]
    package_member_checks = {
        "required_members_present": not missing_members,
        "owner_edited_identity_exported": (
            owner_identity.get("display_name") == "REC1-P1CR4 Owner Edited Name"
            and owner_identity.get("concept") == "Owner-edited production concept."
        ),
        "gm_model_identity_exported": (
            gm_identity.get("display_name") == "REC1-P1CR4 Owner Edited Name"
            and gm_identity.get("concept") == "Owner-edited production concept."
        ),
        "both_path_subpath_bindings_exported": package_bindings == expected_bindings,
        "accepted_aspects_survive_export": set(accepted_aspects).issubset(exported_aspect_ids),
        "accepted_free_and_ordinary_talents_survive_export": set(accepted_free + accepted_ordinary).issubset(exported_talent_ids),
        "accepted_insights_survive_export": (
            bool(exported_insight_ids)
            and bool(exported_insight_occurrences)
            and {
                row.get("insight_id") for row in exported_insight_occurrences
                if isinstance(row.get("insight_id"), str)
            }.issubset(exported_insight_ids)
        ),
    }
    if not all(package_member_checks.values()):
        raise FoundryError(
            "REC1_P1CR4_ACCEPTANCE_PACKAGE_SURFACES_INVALID",
            f"The completed ZIP did not preserve the owner-edited identity and required selection bindings. "
            f"Failed checks: {_failed_checks(package_member_checks)}.",
            details={"checks": package_member_checks, "bindings": sorted(package_bindings)},
            status_code=409,
        )

    reopened_db = Database(settings)
    reopened_db.migrate()
    reopened_project = ProjectStore(reopened_db).get_project(project_id)["project"]
    reopened_sheet = CharacterSheetService(reopened_db).sheet(project_id)
    identity = reopened_sheet.get("identity") or {}
    if identity.get("name") != "REC1-P1CR4 Owner Edited Name" or identity.get("concept") != "Owner-edited production concept.":
        raise FoundryError("REC1_P1CR4_ACCEPTANCE_REOPEN_INVALID", "The fresh ProjectStore/CharacterSheetService reopen did not preserve the owner edit.", details={"identity": identity}, status_code=409)
    return {
        "status": finalized.get("status"),
        "project_revision": reopened_project.get("revision"),
        "method_id": resolution.get("method_id"),
        "foundation_id": resolution.get("foundation_id"),
        "paths": list(resolution.get("actual_advancing_path_ids") or []),
        "subpaths": list(selected.get("subpath_choice") or []),
        "aspect_count": len(accepted_aspects),
        "free_talent_count": len(accepted_free),
        "ordinary_talent_count": len(accepted_ordinary),
        "dry_run": {key: dry_run.get(key) for key in ("deterministic", "independent_compilations", "candidate_identity")},
        "package": {"path": str(package_path), "bytes": package_path.stat().st_size, "sha256": package_sha, "audit_sha256": audit.get("sha256")},
        "package_members": {
            "required_members": sorted(required_package_members),
            "checks": package_member_checks,
            "owner_identity": {
                "display_name": owner_identity.get("display_name"),
                "concept": owner_identity.get("concept"),
            },
            "gm_identity": {
                "display_name": gm_identity.get("display_name"),
                "concept": gm_identity.get("concept"),
            },
            "path_subpath_bindings": [
                {"path_id": path_id, "subpath_id": subpath_id}
                for path_id, subpath_id in sorted(package_bindings)
            ],
            "aspect_count": len(exported_aspect_ids),
            "talent_count": len(exported_talent_ids),
            "insight_count": len(exported_insight_ids),
            "insight_occurrence_count": len(exported_insight_occurrences),
        },
        "import_reimport": {
            "first_status": first.get("status"),
            "second_status": second.get("status"),
            "character_sheet_semantic_equal": sheet_proof.get("semantic_equal"),
            "gm_model_semantic_equal": gm_proof.get("semantic_equal"),
        },
        "reopened_identity": identity,
        "reopened_project_revision": reopened_project.get("revision"),
        "response_sha256": sha256_json(response),
    }


def run_acceptance(*, data_dir: Path, report_path: Path) -> dict[str, Any]:
    settings = Settings.from_env(ROOT, data_dir.resolve())
    db = Database(settings)
    db.migrate()
    configured = FactoryAdapter(db).configure()
    CatalogService(db).rebuild_core(Path(configured["factory_root"]))
    app = create_app(settings)
    report: dict[str, Any]
    with TestClient(app) as client:
        headers = {"X-Foundry-Token": client.get("/api/session").json()["token"]}
        builder = app.state.character_builder
        execution = app.state.character_creation
        created, started = _start_run(client, builder, headers, source="REC1-P1CR4 production valid file")
        project_id = created["project"]["project_id"]
        run_id = started["run_id"]
        internal_run = execution.get(run_id)
        locks = {row.get("field"): row.get("value") for row in created["project"].get("user_locks") or [] if isinstance(row, dict)}
        if locks.get("character.identity.display_name") is not None or str(locks.get("concept") or ""):
            raise FoundryError("REC1_P1CR4_ACCEPTANCE_DELEGATED_FIELDS_NOT_BLANK", "The fresh acceptance project did not leave Name and Concept blank.", details={"name": locks.get("character.identity.display_name"), "concept": locks.get("concept")}, status_code=500)
        planning = created["acceptance_planning"]
        before_snapshot = _project_snapshot(db, project_id)
        response = _semantic_response(internal_run, planning=planning, locked_records=execution._locked_records_for_project(project_id))
        response_text = canonical_json(response)
        response_payload = response_text.encode("utf-8")
        response_schema = _request_schema(client, run_id, headers)
        response_schema_constraints = {
            "subpath_choice_minItems": _response_schema_slot(response_schema, "subpath_choice").get("minItems"),
            "subpath_choice_maxItems": _response_schema_slot(response_schema, "subpath_choice").get("maxItems"),
        }
        if not isinstance(response_schema_constraints["subpath_choice_maxItems"], int) or response_schema_constraints["subpath_choice_maxItems"] < 2:
            raise FoundryError(
                "REC1_P1CR4_ACCEPTANCE_SUBPATH_SCHEMA_CARDINALITY_INVALID",
                "The sealed preferred response schema must permit at least two Subpath or Tradition IDs.",
                details=response_schema_constraints,
                status_code=500,
            )
        schema_errors = list(Draft202012Validator(response_schema).iter_errors(response))
        if schema_errors:
            raise FoundryError("REC1_P1CR4_ACCEPTANCE_RESPONSE_SCHEMA_INVALID", "The deterministic file response does not validate against the sealed preferred schema.", details={"errors": [error.message for error in schema_errors[:10]]}, status_code=500)
        upload = client.post(
            f"/api/character-creation/runs/{run_id}/manual-response-file",
            params={"filename": "REC1-P1CR4-production-response.json"},
            headers={**headers, "Content-Type": "application/json"},
            content=response_payload,
        )
        if upload.status_code != 200:
            raise FoundryError("REC1_P1CR4_ACCEPTANCE_FILE_UPLOAD_FAILED", "The production valid-file endpoint did not return 200.", details={"status": upload.status_code, "body": upload.text[:1000]}, status_code=500)
        preview = upload.json()
        if preview.get("status") != "READY_FOR_REVIEW" or preview.get("blockers"):
            blockers = preview.get("blockers") or []
            submission_error = preview.get("submission_error") or {}
            raise FoundryError(
                "REC1_P1CR4_ACCEPTANCE_PREVIEW_NOT_CLEAN",
                f"The valid production response did not produce a clean review candidate. "
                f"Status: {preview.get('status')}; blocker codes: {[row.get('code') for row in blockers]}; "
                f"submission_error code: {submission_error.get('code')}.",
                details={
                    "status": preview.get("status"),
                    "blockers": preview.get("blockers"),
                    "submission_error": preview.get("submission_error"),
                },
                status_code=409,
            )
        after_preview = _project_snapshot(db, project_id)
        if before_snapshot != after_preview:
            raise FoundryError("REC1_P1CR4_ACCEPTANCE_PREVIEW_MUTATED_PROJECT", "The file preview changed project mechanics before Finalize.", status_code=500)
        evidence_response = client.get(f"/api/character-creation/runs/{run_id}/evidence.json", headers=headers)
        if evidence_response.status_code != 200:
            raise FoundryError("REC1_P1CR4_ACCEPTANCE_EVIDENCE_ENDPOINT_FAILED", "The production evidence endpoint did not return 200.", status_code=500)
        evidence = evidence_response.json()
        provenance = evidence.get("source_provenance") or {}
        normalization = provenance.get("normalization") or {}
        expected_response_sha = sha256_bytes(response_payload)
        if not (
            provenance.get("filename") == "REC1-P1CR4-production-response.json"
            and provenance.get("raw_byte_count") == len(response_payload)
            and provenance.get("raw_bytes_sha256") == expected_response_sha
            and provenance.get("member_sha256") == expected_response_sha
            and normalization.get("normalized_text_bytes") == len(response_payload)
            and normalization.get("normalized_text_sha256") == expected_response_sha
            and evidence.get("response_binding", {}).get("submitted_request_sha256") == internal_run["request"]["request_sha256"]
        ):
            raise FoundryError("REC1_P1CR4_ACCEPTANCE_SOURCE_PROVENANCE_INVALID", "The evidence endpoint did not preserve exact uploaded-file provenance.", details={"provenance": provenance, "normalization": normalization}, status_code=409)

        owner = preview.get("owner_view") or {}
        planning_items = owner.get("planning_items") or []
        owner_scratch = (owner.get("scratch_candidate") or {}).get("sheet") or {}
        owner_subpath_bindings = owner.get("subpath_bindings") or []
        expected_grant_count = max(10, len(aspect_grants(response)))
        owner_projection_checks = {
            "delegated_name_visible": (
                owner.get("identity", {}).get("name") == "REC1-P1CR4 Dual Path Response"
                and owner.get("identity", {}).get("name_provenance") == "AI proposed"
            ),
            "delegated_concept_visible": (
                owner.get("identity", {}).get("concept") == "A source-backed Body Refining and Spirit Awakening production acceptance character."
                and owner.get("identity", {}).get("concept_provenance") == "AI proposed"
            ),
            "method_identity_and_owner_provenance_visible": (
                owner.get("method", {}).get("name") == "Wandering Reed-and-Lantern Method"
                and owner.get("method", {}).get("provenance") == "Owner"
                and owner.get("method", {}).get("access_required") is True
                and bool(owner.get("method", {}).get("access_text"))
                and any(row.get("choice_id") == "route-personal-teacher" for row in owner.get("method", {}).get("owner_route_options") or [])
            ),
            "method_planning_access_acquisition_are_separate": (
                owner.get("method", {}).get("planning_lock", {}).get("choice_ids") == [METHOD_ID]
                and owner.get("method", {}).get("planning_lock", {}).get("acquisition_authority") == "server_materialized_after_validated_response"
                and owner.get("method", {}).get("planning_lock", {}).get("access_authority", {}).get("present") is True
            ),
            "foundation_owner_provenance_visible": (
                owner.get("foundation", {}).get("provenance") == "Owner"
                and owner.get("foundation", {}).get("name") not in {None, "Foundation pending owner decision"}
            ),
            "both_path_owned_subpaths_visible": (
                {
                    (row.get("path_id"), row.get("choice_id"))
                    for row in owner_subpath_bindings
                } == set(zip(PATH_IDS, SUBPATH_IDS))
                and all(row.get("provenance") == "Owner" for row in owner_subpath_bindings)
            ),
            "aspect_priorities_visible": (
                len(owner.get("planning_preferences", {}).get("aspect_priorities") or []) == 15
                and all(row.get("planning_only") is True for row in owner.get("planning_preferences", {}).get("aspect_priorities") or [])
            ),
            "aspect_free_and_ordinary_talents_visible": (
                len(owner_scratch.get("aspects") or []) >= expected_grant_count
                and len(owner_scratch.get("free_talents") or []) >= expected_grant_count
                and len(owner_scratch.get("ordinary_talents") or []) >= TARGET_CL
            ),
            "insights_visible": bool(owner_scratch.get("insights") or []),
            "ai_planning_only_item_visible": (
                len(planning_items) == 1
                and planning_items[0].get("provenance") == "AI proposed"
                and planning_items[0].get("planning_only") is True
            ),
        }
        if not all(owner_projection_checks.values()):
            raise FoundryError(
                "REC1_P1CR4_ACCEPTANCE_OWNER_PROJECTION_INVALID",
                f"The owner projection did not expose the exact Method, provenance, bindings, grants, insights, and planning-only item. "
                f"Failed checks: {_failed_checks(owner_projection_checks)}.",
                details={"checks": owner_projection_checks},
                status_code=409,
            )

        edit = client.post(
            f"/api/character-creation/runs/{run_id}/descriptive-fields",
            headers=headers,
            json={"name": "REC1-P1CR4 Owner Edited Name", "concept": "Owner-edited production concept."},
        )
        if edit.status_code != 200 or (edit.json().get("owner_descriptive_fields") or {}).get("accepted", {}).get("identity", {}).get("name") != "REC1-P1CR4 Owner Edited Name":
            raise FoundryError("REC1_P1CR4_ACCEPTANCE_OWNER_EDIT_INVALID", "The owner descriptive-field edit did not persist on the active run.", details={"status": edit.status_code, "body": edit.json()}, status_code=409)

        finalize_response = client.post(f"/api/character-creation/runs/{run_id}/finalize", headers=headers, json={})
        if finalize_response.status_code != 200:
            raise FoundryError("REC1_P1CR4_ACCEPTANCE_FINALIZE_ENDPOINT_FAILED", "The production Finalize endpoint did not return 200.", details={"status": finalize_response.status_code, "body": finalize_response.text[:1000]}, status_code=500)
        finalized = execution.get(run_id)
        final_evidence = _assert_finalized(settings=settings, db=db, execution=execution, finalized=finalized, project_id=project_id, response=response, planning=planning)
        diagnostics = _run_diagnostic_checks(client, builder, execution, headers, response)
        report = {
            "schema": "TianxiaFoundry.REC1P1CR4RealAcceptanceReport.v1",
            "status": "PASS",
            "project_id": project_id,
            "run_id": run_id,
            "response_filename": "REC1-P1CR4-production-response.json",
            "response_bytes": len(response_payload),
            "response_sha256": expected_response_sha,
            "normalized_response_sha256": normalization.get("normalized_text_sha256"),
            "response_schema": RESPONSE_SCHEMA,
            "response_schema_constraints": response_schema_constraints,
            "response_evidence": {
                "kind": "publication_safe_deterministic_equivalent",
                "owner_private_response_bytes_embedded": False,
                "owner_private_response_bytes_available": False,
                "bytes": len(response_payload),
                "sha256": expected_response_sha,
                "normalized_sha256": normalization.get("normalized_text_sha256"),
                "starting_kit": response["acquisition_intent"]["starting_kit"],
            },
            "project": {
                "target_cl": TARGET_CL,
                "power_band": POWER_BAND,
                "name_blank_before_response": True,
                "concept_blank_before_response": True,
                "paths": PATH_IDS,
                "subpaths": SUBPATH_IDS,
                "method_id": METHOD_ID,
                "foundation_id": FOUNDATION_ID,
                "aspect_priority_count": len(planning["aspect_priority_ids"]),
                "talent_priority_count": len(planning["talent_priority_ids"]),
            },
            "preview": {
                "status": preview.get("status"),
                "project_unchanged": before_snapshot == after_preview,
                "owner_method": owner.get("method"),
                "owner_projection_checks": owner_projection_checks,
                "owner_subpath_bindings": owner.get("subpath_bindings"),
                "planning_items": planning_items,
            },
            "owner_edit": edit.json().get("owner_descriptive_fields"),
            "source_provenance": provenance,
            "evidence_response_binding": evidence.get("response_binding"),
            "diagnostics": diagnostics,
            "finalization": final_evidence,
        }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = run_acceptance(data_dir=args.data.resolve(), report_path=args.report.resolve())
    except Exception as exc:
        report = {
            "schema": "TianxiaFoundry.REC1P1CR4RealAcceptanceReport.v1",
            "status": "FAIL",
            "error_type": type(exc).__name__,
            "error_code": getattr(exc, "code", None),
            "error": str(exc),
            "details": getattr(exc, "details", None),
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    return 0 if report.get("status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
