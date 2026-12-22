from __future__ import annotations

from typing import Any

from app.core import Database
from character_builder import CharacterBuilderService
from character_creation.current_fixture import exact_stage1_response
from non_aspect_authority.service import NonAspectAuthorityService

ASPECTS = [
    "tianxia.aspect.beauty",
    "tianxia.aspect.ash",
    "tianxia.aspect.athletics",
    "tianxia.aspect.blood",
    "tianxia.aspect.dark",
]
FREE_GRANTS = {
    "tianxia.aspect.beauty": "tianxia.talent.beauty.tears_like_pearls",
    "tianxia.aspect.ash": "tianxia.talent.ash.ash_ward",
    "tianxia.aspect.athletics": "tianxia.talent.athletics.wall_stunt_sure_grip_technique",
    "tianxia.aspect.blood": "tianxia.talent.blood.blood_armament",
    "tianxia.aspect.dark": "TAL_DARK_BLACK_LUNG",
}
PRIORITY_FIXTURES = [
    ("Beauty", "tianxia.talent.beauty.tears_like_pearls"),
    ("Ash", "tianxia.talent.ash.burial_ground_ashfall_augment"),
    ("Athletics", "tianxia.talent.athletics.wall_stunt_sure_grip_technique"),
    ("Athletics", "tianxia.talent.athletics.air_stunt_sparrow_s_path_realm_evolution"),
    ("Blood", "tianxia.talent.blood.blood_puppet_forbidden_thread"),
]
CAT3_ASPECT_FREE_PAIRS = tuple(FREE_GRANTS.items())
CAT3_METHOD_ID = "METHOD-001"
CAT3_LEVEL_TALENTS = (
    "tianxia.talent.ash.ashen_step",
    "ASH_TAL_CINDER_BURST",
    "tianxia.talent.athletics.dizzying_tumble_sudden_flank_motion",
    "tianxia.talent.athletics.moving_target_motion",
    "tianxia.talent.blood.blood_puppet_forbidden_thread",
    "tianxia.talent.ash.soot_in_the_lungs_ashfall_talent",
    "ASH_TAL_ASHEN_BURIAL",
)
CAT3_LEVEL_FEATURES = (
    "tianxia.path.qi_cultivation.feature.qi_sensing",
    "tianxia.path.qi_cultivation.feature.meridian_regulation",
    "tianxia.path.qi_cultivation.feature.qi_cultivation_subpath",
    "tianxia.path.qi_cultivation.feature.ability_score_improvement_or_cultivation_insight",
    "tianxia.path.qi_cultivation.feature.qi_armor",
    "tianxia.path.qi_cultivation.feature.subpath_feature",
    "tianxia.path.qi_cultivation.feature.featherfall",
)
CAT3_ZERO_OWNER_LEVEL_FEATURES = (
    "tianxia.path.qi_cultivation.feature.cultivated_response",
    *CAT3_LEVEL_FEATURES[1:],
)


def _choice(kind: str, cl: int, record_id: str, channel: str, selections: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "kind": kind,
        "effective_cl": cl,
        "record_id": record_id,
        "acquisition_channel": channel,
        "parameters": selections or {},
    }


def _cat3_stage1_response(prompt: dict[str, Any]) -> dict[str, Any]:
    response = exact_stage1_response(prompt)
    method_decision = next(
        (row for row in response["response_payload"]["decisions"] if row["slot_id"] == "method_choice"),
        None,
    )
    path_decision = next(
        (row for row in response["response_payload"]["decisions"] if row["slot_id"] == "path_choice"),
        None,
    )
    # Owner-locked Path runs retain their existing Method-deferred contract;
    # only the zero-owner browser flow needs the deterministic open Method
    # required to derive the delegated Path route.
    if (
        method_decision is None
        or method_decision.get("choice_ids")
        or (path_decision and path_decision.get("choice_ids"))
    ):
        return response
    method_slot = next(
        row for row in prompt["envelope"]["decision_slots"] if row["slot_id"] == "method_choice"
    )
    available_methods = [
        choice["choice_id"]
        for choice in method_slot.get("choices") or []
        if isinstance(choice, dict) and isinstance(choice.get("choice_id"), str)
    ]
    method_id = CAT3_METHOD_ID if CAT3_METHOD_ID in available_methods else (available_methods[0] if available_methods else None)
    if method_id is None:
        return response
    method_decision.update({
        "state": "selected",
        "choice_ids": [method_id],
        "reason_code": None,
        "reason": None,
    })
    return response


def complete_cat3_plan(
    db: Database,
    project_id: str,
    *,
    stage1_prompt: dict[str, Any],
    delegated_envelope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministic external-provider output used only by this acceptance test."""
    project = CharacterBuilderService(db).projects.get_project(project_id)["project"]
    locks = {row["field"]: row["value"] for row in project["user_locks"]}
    envelope = delegated_envelope or stage1_prompt["envelope"]
    allowed = envelope.get("allowed_choice_ids_by_slot") or {}
    background_authority = NonAspectAuthorityService(db).background_route_authority

    # The installed P2A authority no longer publishes the old compact
    # ``tianxia.aspect.scoundrel`` fixture as a delegated Background Aspect.
    # Select one exact route from the sealed envelope instead of emitting a
    # stale historical ID that the real delegated validator must reject.
    background_route: tuple[str, str, str, str] | None = None
    allowed_backgrounds = set(allowed.get("background_choice") or [])
    allowed_aspects = set(allowed.get("background_aspect_choice") or [])
    allowed_talents = set(allowed.get("background_talent_choice") or [])
    allowed_insights = set(allowed.get("origin_insight_choice") or [])
    for background_id in sorted(allowed_backgrounds):
        authority = background_authority.get(background_id) or {}
        for route in authority.get("route_options") or []:
            aspect_id = route.get("background_aspect_choice_id")
            talent_id = route.get("background_talent_choice_id")
            if aspect_id not in allowed_aspects or talent_id not in allowed_talents:
                continue
            for origin in authority.get("origin_insight_options") or []:
                origin_id = origin.get("origin_insight_choice_id")
                if not isinstance(origin_id, str):
                    continue
                generic_origin_id = origin_id.rsplit(".origin_insight.", 1)[-1]
                if ".origin_insight." in origin_id:
                    generic_origin_id = f"tianxia.origin_insight.{generic_origin_id}"
                if generic_origin_id in allowed_insights:
                    background_route = (background_id, aspect_id, talent_id, generic_origin_id)
                    break
            if background_route is not None:
                break
        if background_route is not None:
            break
    if background_route is None:
        # The W5 binding-error branch deliberately targets the historical
        # sealed fixture, whose response is rejected before normalization.  It
        # has no current delegated Background route, so retain the old payload
        # only for that pre-compilation transport assertion.
        background_route = (
            "tianxia.background.abandoned_orphan",
            "tianxia.aspect.scoundrel",
            "tianxia.talent.scoundrel.hidden_tool_cache_bonus_action_1_sr",
            "tianxia.origin_insight.street_hardened",
        )
    background_id, background_aspect_id, background_talent_id, origin_insight_id = background_route
    committed_plan = locks.get("character_creation.committed_catalog_choice_plan")
    if isinstance(committed_plan, dict):
        committed_pairs = [
            (row["aspect_id"], row["talent_id"])
            for row in committed_plan["grant_accounting"]["free_aspect_talent_grants"]
        ]
        committed_level_talents = committed_plan["grant_accounting"]["ordinary_talent_ids"]
    else:
        # The production-endpoint test also sends a deliberately wrong-bound
        # provider response to the immutable historical W5 fixture.  Preserve
        # that fixture's original external-provider payload; it is rejected at
        # the request-binding gate and is never compiled or treated as project
        # choice authority.  Normal projects must use the exact lock above.
        committed_pairs = CAT3_ASPECT_FREE_PAIRS
        committed_level_talents = CAT3_LEVEL_TALENTS
    stage1_response = _cat3_stage1_response(stage1_prompt)
    selected_method_ids = [
        decision["choice_ids"][0]
        for decision in stage1_response["response_payload"]["decisions"]
        if decision["slot_id"] == "method_choice" and decision.get("choice_ids")
    ]
    choices = [
        _choice("starting_state", 0, "tianxia.source.canon.authority.manifest.p2a.json", "source-document", {"ability_scores": {"STR": 8, "DEX": 14, "CON": 14, "INT": 15, "WIS": 12, "CHA": 8}}),
        _choice("background_acquisition", 1, background_id, "background-selection", {"ability": "DEX", "amount": 2}),
        _choice("background_aspect_acquisition", 1, background_aspect_id, "background-grant"),
        _choice("background_talent_acquisition", 1, background_talent_id, "background-grant"),
        _choice("origin_insight_acquisition", 1, origin_insight_id, "origin-selection"),
        _choice("path_acquisition", 1, "tianxia.path.qi_cultivation", "path-selection", {"key_ability": "INT"}),
    ]
    if selected_method_ids:
        choices.append(_choice("method_acquisition", 1, selected_method_ids[0], "method-acquisition"))
    for aspect_id, talent_id in committed_pairs:
        choices.extend([
            _choice("ai_bootstrap_aspect_acquisition", 1, aspect_id, "ai-bootstrap-free-cl1-aspect"),
            _choice("ai_bootstrap_talent_acquisition", 1, talent_id, "ai-bootstrap-free-cl1-talent"),
        ])
    locked_choices = locks.get("character_sheet.locked_choices") or {}
    level_features = (
        CAT3_LEVEL_FEATURES
        if locked_choices.get("path_choice")
        else CAT3_ZERO_OWNER_LEVEL_FEATURES
    )
    assert len(committed_level_talents) == len(level_features)
    for cl, (feature_id, talent_id) in enumerate(zip(level_features, committed_level_talents), start=1):
        choices.append(_choice("level_advance", cl, feature_id, "level-advance"))
        if cl == 3:
            choices.append(_choice("subpath_acquisition", 3, "tianxia.subpath.qi.cinder_heart_cultivator", "subpath-selection"))
        if cl == 4:
            choices.append(_choice("ability_score_change", 4, feature_id, "level-choice", {"deltas": {"INT": 2}}))
        choices.append(_choice("level_talent_acquisition", cl, talent_id, "level-choice"))
    choices.extend(
        _choice(
            "typed_none",
            7,
            f"tianxia.c1a.none.{target}",
            "typed-none",
            {
                "target": target,
                "reason_code": "not_selected_for_c1a_proof",
                "reason": "The bounded CAT3 acceptance character does not select this optional subsystem.",
            },
        )
        for target in (("foundation", "manuals", "equipment", "forged_techniques") if selected_method_ids else ("method", "foundation", "manuals", "equipment", "forged_techniques"))
    )
    return {
        "schema": "TianxiaFoundry.CharacterCreationPlan.v2",
        "stage1_response": stage1_response,
        "target_cl": 7,
        "stage2_proposal": {
            "schema_version": "TianxiaFoundry.Stage2AdvancementProposal.v2",
            "project_id": project_id,
            "expected_project_revision": int(project["revision"]) + 1,
            "expected_content_lock_hash": project["content_lock"]["lock_hash"],
            "target_cl": 7,
            "idempotency_key": f"cat3.p1r.r1.{project_id}",
            "choices": choices,
        },
        "owner_descriptive_fields": {
            "identity": {"name": locks.get("character.identity.display_name", "CAT3 P1R Canonical Catalog Proof")},
            "concept": locks.get("concept", "CAT3 canonical catalog proof"),
        },
        "uncertainties": [],
        "fallbacks": [],
        "output_profile": {"combat_ready": False, "profile": "CHARACTER_GM_MODEL"},
    }
