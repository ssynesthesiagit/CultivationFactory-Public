"""Stage A shadow foundation for the Deterministic Creative Controller.

Importing this package has no provider, database, network, or production
service side effects.
"""

from .contracts import (
    CreativeControllerError,
    IdentifierRegistry,
    build_creative_intent,
    canonical_bytes,
    canonical_json_bytes,
    canonical_sha256,
    derive_controller_id,
    derive_event_id,
    derive_intent_id,
    derive_manifest_id,
    derive_option_id,
    derive_continuation_id,
    domain_digest,
    normalized_text,
    sha256_canonical,
    validate_creative_intent,
)
from .content_snapshots import (
    ContentChangeSet,
    ContentRecordCommitment,
    FactoryContentSnapshot,
    MigrationReceipt,
    affected_dependency_closure,
    build_content_change_set,
    build_content_snapshot,
    build_migration_receipt,
    migrate_character_revision,
    validate_content_snapshot,
)
from .choice_semantics import (
    ChoiceSemantics,
    aggregate_plan_semantics,
    aggregate_whole_plan_semantics,
    build_choice_semantics,
    choice_semantics_set_sha256,
    minimum_coverage_gate,
    validate_choice_semantics,
    validate_semantics_set,
    verify_semantics_binding,
    build_vocabulary_authority,
    validate_vocabulary_authority,
)
from .creative_menu import (
    CreativePredicateMenu,
    build_creative_predicate_menu,
    resolve_creative_predicate_selection,
    validate_creative_predicate_menu,
    validate_intent_predicate_selection,
)
from .legal_plan_compiler import (
    SEARCH_AUTO,
    SEARCH_EXHAUSTIVE,
    SEARCH_SEEDED_ROLLOUT,
    CompilationResult,
    LegalPlan,
    LegalPlanCompiler,
    TypedChoiceOption,
    TypedChoiceSlot,
    compile_legal_plans,
)
from .factory_validator import FACTORY_VALIDATOR_AUTHORITY_SCHEMA, FactoryFinalValidatorAdapter, build_factory_final_validator, build_factory_validator_authority_binding
from .ranking import (
    RANKING_PROFILE_SHA256,
    RANKING_WEIGHTS,
    RankedPlan,
    RankingResult,
    ScoreVector,
    rank_plans,
    score_plan,
    controlled_preferences_sha256,
    evaluate_controlled_preferences,
    plan_satisfies_controlled_preferences,
)
from .clustering import (
    CategoricalSignature,
    DiversityCluster,
    DiversityResult,
    categorical_distance,
    select_diverse_plans,
    signature_for_plan,
)
from .manifest import (
    AcceptedOption,
    ManifestArtifact,
    accept_option,
    build_manifest,
    public_manifest_json,
    validate_manifest,
    continue_manifest,
)
from .replay import (
    ControllerEvent,
    ReplayReceipt,
    append_event,
    build_event,
    build_replay_receipt,
    event_contains_complete_request_bytes,
    verify_event_chain,
)
from .shadow import ShadowInputs, ShadowResult, build_diversity_seeds, build_shadow_inputs, run_shadow, run_shadow_controller
from .route_persistence import (
    ACTIVE_ROUTE_BINDING_SCHEMA,
    ACTIVE_ROUTE_BINDING_VERSION,
    ACTIVATION_POLICY_ACTIVE,
    ACTIVATION_POLICY_INACTIVE,
    CONTROLLER_CONTRACT_VERSION,
    CONTROLLER_CONTRACT_VERSION_SHA256,
    CONTROLLER_ROUTE_MODES,
    CONTROLLER_VERSION_SHA256,
    DETERMINISTIC_CREATIVE_CONTROLLER,
    CONTROLLER_STATE_AUTHORITY_FROZEN,
    CONTROLLER_STATE_INACTIVE,
    EVENT_SCHEMA as CONTROLLER_EVENT_SCHEMA,
    LEGACY_FULL_PLAN,
    OPERATOR_CONTRACT_SHA256,
    OPERATOR_CONTRACT_VERSION,
    OPERATOR_CONTRACT_VERSION_SHA256,
    ROUTE_BINDING_SCHEMA,
    ROUTE_BINDING_V1_SCHEMA,
    ROUTE_BINDING_V1_VERSION,
    ROUTE_PROJECTION_SCHEMA,
    ROUTE_STATUS_SCHEMA,
    ControllerRoutePersistence,
    build_controller_event,
    build_active_controller_route_binding,
    build_authority_bound_route_binding,
    build_controller_route_binding,
    build_route_binding,
    initial_route_state_sha256,
    normalize_controller_route,
    route_binding_sha256,
    validate_controller_event,
    validate_controller_route_binding,
    validate_event as validate_route_event,
    validate_route_binding,
    verify_controller_event_chain,
    verify_event_chain as verify_route_event_chain,
)

from .linear_menus import (
    LINEAR_MENU_SCHEMA, LINEAR_OPTION_SCHEMA, LINEAR_STATE_SCHEMA,
    MAX_OPTIONS_PER_PAGE, MAX_PAGES_PER_STEP, MAX_WALK_STEPS,
    OPTION_PICK, OPTION_BUNDLE, OPTION_NONE, LinearMenuError,
    StepOption, StepMenu, CommittedState, owner_lock_for, is_owner_locked,
    build_path_choice_menu, build_subpath_choice_menu, build_method_choice_menu,
    build_foundation_choice_menu, build_background_choice_menu,
    build_background_sphere_choice_menu, build_background_talent_choice_menu,
    build_background_ability_menu, build_origin_insight_choice_menu,
    build_point_buy_preset_menu, build_point_buy_assignment_menu,
    build_sphere_free_talent_pair_menu, build_sphere_route_menu,
    build_ordinary_talent_menu, build_sphere_priorities_menu,
    build_insight_priorities_menu, build_insight_occurrence_menu,
    build_asi_or_insight_menu, recorded_milestone_branch,
    MILESTONE_BRANCH_ABILITY_INCREASE, MILESTONE_BRANCH_INSIGHT,
    build_asi_milestone_menu, build_path_progression_menu,
    build_path_skill_menu, build_origin_skill_menu, build_background_language_menu,
    build_item_priorities_menu, build_identity_menu, build_step_menu,
    menu_for_step, build_linear_menu, validate_step_menu,
)
from .linear_prompt import (
    OPERATOR_CONTRACT, build_stable_prefix, build_step_prompt,
    build_response_schema, build_identity_response_schema, build_step_schema,
    response_schema, parse_step_response, parse_option_response,
    parse_identity_response, validate_option_id,
)
from .linear_walk import (
    ACTION_MENU, ACTION_AUTOCOMMITTED, ACTION_COMPLETE, ACTION_SKIPPED,
    ACTION_FAILED, EVENT_STEP_COMMITTED, EVENT_STEP_AUTOCOMMITTED,
    LinearWalkError, WalkStep, next_step, walk_next_step, next_linear_step,
    commit_option, apply_option, commit_selection, commit_identity,
    continue_page, replay_committed_state,
)
from .linear_assembly import (
    RESPONSE_SCHEMA as LINEAR_RESPONSE_SCHEMA,
    PREFERRED_RESPONSE_KEYS as LINEAR_PREFERRED_RESPONSE_KEYS,
    PREFERRED_ACQUISITION_KEYS as LINEAR_PREFERRED_ACQUISITION_KEYS,
    PREFERRED_BOUNDED_CHOICE_KEYS as LINEAR_PREFERRED_BOUNDED_CHOICE_KEYS,
    LinearAssemblyError, build_response, assemble_response,
    build_linear_response, assemble_linear_response,
)
from .linear_persistence import (
    WALK_STARTED, MENU_PUBLISHED, OPTION_SELECTED, STEP_COMMITTED,
    STEP_AUTOCOMMITTED, STEP_RETRIED, WALK_COMPLETED, WALK_FAILED,
    WALK_EVENT_TYPES, WALK_CEILINGS, WALK_STATE_SCHEMA,
    LinearWalkPersistence, DccLinearWalkPersistence, DccWalkPersistence,
    load_walk_snapshot, save_walk_snapshot, verify_walk_replay,
)

__all__ = [
    "CreativeControllerError", "IdentifierRegistry", "build_creative_intent", "canonical_bytes", "canonical_json_bytes", "canonical_sha256", "derive_controller_id", "derive_event_id", "derive_intent_id", "derive_manifest_id", "derive_option_id", "derive_continuation_id", "domain_digest", "normalized_text", "sha256_canonical", "validate_creative_intent",
    "ContentChangeSet", "ContentRecordCommitment", "FactoryContentSnapshot", "MigrationReceipt", "affected_dependency_closure", "build_content_change_set", "build_content_snapshot", "build_migration_receipt", "migrate_character_revision", "validate_content_snapshot",
    "ChoiceSemantics", "aggregate_plan_semantics", "aggregate_whole_plan_semantics", "build_choice_semantics", "build_vocabulary_authority", "choice_semantics_set_sha256", "minimum_coverage_gate", "validate_choice_semantics", "validate_semantics_set", "validate_vocabulary_authority", "verify_semantics_binding",
    "CompilationResult", "LegalPlan", "LegalPlanCompiler", "TypedChoiceOption", "TypedChoiceSlot", "compile_legal_plans", "FactoryFinalValidatorAdapter", "build_factory_final_validator", "FACTORY_VALIDATOR_AUTHORITY_SCHEMA", "build_factory_validator_authority_binding",
    "SEARCH_AUTO", "SEARCH_EXHAUSTIVE", "SEARCH_SEEDED_ROLLOUT",
    "RANKING_PROFILE_SHA256", "RANKING_WEIGHTS", "RankedPlan", "RankingResult", "ScoreVector", "rank_plans", "score_plan",
    "CategoricalSignature", "DiversityCluster", "DiversityResult", "categorical_distance", "select_diverse_plans", "signature_for_plan",
    "AcceptedOption", "ManifestArtifact", "accept_option", "build_manifest", "continue_manifest", "public_manifest_json", "validate_manifest",
    "ControllerEvent", "ReplayReceipt", "append_event", "build_event", "build_replay_receipt", "event_contains_complete_request_bytes", "verify_event_chain",
    "ShadowInputs", "ShadowResult", "build_diversity_seeds", "build_shadow_inputs", "run_shadow", "run_shadow_controller",
    "LINEAR_MENU_SCHEMA", "LINEAR_OPTION_SCHEMA", "LINEAR_STATE_SCHEMA", "MAX_OPTIONS_PER_PAGE", "MAX_PAGES_PER_STEP", "MAX_WALK_STEPS", "OPTION_PICK", "OPTION_BUNDLE", "OPTION_NONE", "LinearMenuError", "StepOption", "StepMenu", "CommittedState", "owner_lock_for", "is_owner_locked", "build_path_choice_menu", "build_subpath_choice_menu", "build_method_choice_menu", "build_foundation_choice_menu", "build_background_choice_menu", "build_background_sphere_choice_menu", "build_background_talent_choice_menu", "build_background_ability_menu", "build_origin_insight_choice_menu", "build_point_buy_preset_menu", "build_point_buy_assignment_menu", "build_sphere_free_talent_pair_menu", "build_sphere_route_menu", "build_ordinary_talent_menu", "build_sphere_priorities_menu", "build_insight_priorities_menu", "build_insight_occurrence_menu", "build_asi_or_insight_menu", "recorded_milestone_branch", "MILESTONE_BRANCH_ABILITY_INCREASE", "MILESTONE_BRANCH_INSIGHT", "build_asi_milestone_menu", "build_path_progression_menu", "build_path_skill_menu", "build_origin_skill_menu", "build_background_language_menu", "build_item_priorities_menu", "build_identity_menu", "build_step_menu", "menu_for_step", "build_linear_menu", "validate_step_menu",
    "OPERATOR_CONTRACT", "build_stable_prefix", "build_step_prompt", "build_response_schema", "build_identity_response_schema", "build_step_schema", "response_schema", "parse_step_response", "parse_option_response", "parse_identity_response", "validate_option_id",
    "ACTION_MENU", "ACTION_AUTOCOMMITTED", "ACTION_COMPLETE", "ACTION_SKIPPED", "ACTION_FAILED", "EVENT_STEP_COMMITTED", "EVENT_STEP_AUTOCOMMITTED", "LinearWalkError", "WalkStep", "next_step", "walk_next_step", "next_linear_step", "commit_option", "apply_option", "commit_selection", "commit_identity", "continue_page", "replay_committed_state",
    "LINEAR_RESPONSE_SCHEMA", "LINEAR_PREFERRED_RESPONSE_KEYS", "LINEAR_PREFERRED_ACQUISITION_KEYS", "LINEAR_PREFERRED_BOUNDED_CHOICE_KEYS", "LinearAssemblyError", "build_response", "assemble_response", "build_linear_response", "assemble_linear_response",
    "WALK_STARTED", "MENU_PUBLISHED", "OPTION_SELECTED", "STEP_COMMITTED", "STEP_AUTOCOMMITTED", "STEP_RETRIED", "WALK_COMPLETED", "WALK_FAILED", "WALK_EVENT_TYPES", "WALK_CEILINGS", "WALK_STATE_SCHEMA", "LinearWalkPersistence", "DccLinearWalkPersistence", "DccWalkPersistence", "load_walk_snapshot", "save_walk_snapshot", "verify_walk_replay",
    "ACTIVE_ROUTE_BINDING_SCHEMA", "ACTIVE_ROUTE_BINDING_VERSION", "ACTIVATION_POLICY_ACTIVE", "ACTIVATION_POLICY_INACTIVE", "CONTROLLER_CONTRACT_VERSION", "CONTROLLER_CONTRACT_VERSION_SHA256", "CONTROLLER_ROUTE_MODES", "CONTROLLER_STATE_AUTHORITY_FROZEN", "CONTROLLER_STATE_INACTIVE", "CONTROLLER_VERSION_SHA256", "DETERMINISTIC_CREATIVE_CONTROLLER", "CONTROLLER_EVENT_SCHEMA", "LEGACY_FULL_PLAN", "OPERATOR_CONTRACT_SHA256", "OPERATOR_CONTRACT_VERSION", "OPERATOR_CONTRACT_VERSION_SHA256", "ROUTE_BINDING_SCHEMA", "ROUTE_BINDING_V1_SCHEMA", "ROUTE_BINDING_V1_VERSION", "ROUTE_PROJECTION_SCHEMA", "ROUTE_STATUS_SCHEMA", "ControllerRoutePersistence", "build_active_controller_route_binding", "build_authority_bound_route_binding", "build_controller_event", "build_controller_route_binding", "build_route_binding", "initial_route_state_sha256", "normalize_controller_route", "route_binding_sha256", "validate_controller_event", "validate_controller_route_binding", "validate_route_event", "validate_route_binding", "verify_controller_event_chain", "verify_route_event_chain",
]
