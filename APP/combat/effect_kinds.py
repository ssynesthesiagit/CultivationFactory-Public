"""The engine's effect kinds: which handler runs a typed effect row whose "type" is not a built-in block.

A typed effect row names its kind (``{"type": "end_effect", ...}``). The built-in blocks live in
``typed_executor.BLOCKS``; every other kind the engine resolves is listed in ``EFFECTS`` with the function
that runs it (``handler(ctx, row)``). A kind in neither table is shown to the GM as a rider
(``typed_executor.block_rider``).

``HARMFUL`` is the harm a kind declares for ``effect_harm.classify_effect``: True harmful, False beneficial
or harmless. A kind it does not list is unclassified (None) and the row's own words decide. No engine kind
collects its damage with a hit (``hit_settlement.produces``) or refuses Forge transplanting
(``forged.secondary_fit``), so there is no table for either.

Readers: combat/typed_executor.py (run_effects), combat/factory_compiler.py (_does_something) and
combat/effect_harm.py (classify_effect). Import this module lazily, inside a function: it imports the handler
modules, which import the engine.
"""
from __future__ import annotations

from typing import Any, Callable

from . import roll_modifiers
from . import (
    defense_conversion, effect_cover, information_results, movement_history, movement_steps, object_placement,
    posture, recovery_admission, roll_checkpoints, speech,
)
from .ext import (
    ability_lockout, afflictions, after_technique, ammunition, approach_lock, area_suppression, ash_talents,
    attack_modifiers, blood_riders, bound_objects, charm_rules, creature_kinds, docket_senses, docket_terrain,
    docket_walls, end_effect, ends_if_incapacitated, equipment_hands, escape_options, essence_state,
    event_rider_damage, extra_targets, general_combat_riders, guard_broken, healing_interception, life_state,
    martial_focus_action, menus, mounts, move_attack, named_condition_suppression, nearby_hostiles,
    next_attack_damage, object_properties, objects, ongoing_effects, outcome_gates, path_riders, persist_augment,
    regeneration, repeat_saves, rider_damage_states, rider_outcomes, rider_repeat_groups, rider_step,
    riders_shared, rolled_conditions, sabers_riders, save_bonus_status, save_recipient_choices, scoped_checks,
    scoundrel_riders, second_attack, source_records, states, surface_areas, tabik_dark, teleport_steps,
    zone_view_restrictions,
)
from . import alternative_payments
from . import choice_checkpoints
from . import object_rules
from . import recipients
from . import roll_checkpoints
from . import stealth
from . import typed_executor as damage_declaration
from . import typed_executor as flowers_sphere
from . import zones as lingering_areas
from . import technique_interception as pending_technique
from . import typed_executor as restraint_riders
from . import typed_executor as spatial_absence
from . import terrain_patches
from . import concentration
from . import technique_interception
from . import penalty_instances
from . import effect_eligibility
from . import typed_executor
from . import observer_information
from . import zones
from . import turn_uses

from . import creature_passage, granted_movement, native_reactions

from . import flight
from . import (
    ability_checks, armour, attack_completion, dynamic_size, light_sources, resource_costs, treasure_equipment,
    voluntary_movement,
)

EFFECTS: dict[str, Callable[[Any, dict[str, Any]], Any]] = {
    "ability_lockout": ability_lockout.ability_lockout,
    "affliction": afflictions.run_affliction,
    "after_technique": after_technique.defer,
    "spend_projectiles": ammunition.spend_projectiles,
    "if_approached": movement_history.if_approached,
    "held_at_distance": approach_lock.held_at_distance,
    "suppress_area": area_suppression.suppress_area,
    "suppress_area_apply": area_suppression.suppress_area_apply,
    "periodic_damage_state": ash_talents.periodic_damage_state,
    "move_typed_area": ash_talents.move_typed_area,
    "reveal_attack_direction": information_results.reveal,
    "attack_modifier_setting": attack_modifiers.set_choice,
    "attack_modifier_failed_choice": attack_modifiers.failed_choice,
    "general_next_opportunity_penalty": native_reactions.penalty,
    "if_bloodied": effect_eligibility.if_bloodied,
    "hp_cost": blood_riders.hp_cost,
    "regain_half_dealt": blood_riders.regain_half_dealt,
    "heal_to_half": blood_riders.heal_to_half,
    "ac_becomes": blood_riders.ac_becomes,
    "rolled_burn": blood_riders.rolled_burn,
    "if_condition": effect_eligibility.if_condition,
    "bound_object": bound_objects.bound_object,
    "creature_bar": charm_rules.creature_bar,
    "if_perceives": charm_rules.if_perceives,
    "clear_growth_square": terrain_patches.clear_square,
    "select_zone_terrain_enemies": terrain_patches.select_terrain_enemies,
    "limit_concentration_duration": concentration.limit_duration,
    "contest_against": ability_checks.contest_against,
    "if_creature_kind": creature_kinds.if_creature_kind,
    "creature_passage": creature_passage.start,
    "cultivation_limit": technique_interception.apply_limit,
    "d20_floor": roll_checkpoints.grant,
    "declare_damage_type": damage_declaration.declare,
    "next_damage_taken_bonus": penalty_instances.apply,
    "deny_teleport": granted_movement.deny_teleport,
    "gain_sense": docket_senses.gain_sense,
    "terrain_patch": docket_terrain.terrain_patch,
    "if_target": docket_terrain.if_target,
    "damage_then": docket_terrain.damage_then,
    "wall_point": docket_walls.wall_point,
    "wall_clear": docket_walls.wall_clear,
    "wall_attack": docket_walls.wall_attack,
    "choose_effects": choice_checkpoints.choose_effects,
    "deny_effects": effect_eligibility.apply,
    "end_effect": end_effect.end_effect,
    "ends_if_incapacitated": ends_if_incapacitated.apply,
    "equipment_grip": equipment_hands.change_grip,
    "escape_option": escape_options.escape_option,
    "escape_option_attempt": escape_options.escape_option_attempt,
    "essence_profile": essence_state.record_profile,
    "restore_essence": essence_state.restore,
    "rider_deferred_event_damage": event_rider_damage.deferred,
    "exposed": stealth.apply,
    "extra_targets": extra_targets.extra_targets,
    "damage_recipient_effects": flowers_sphere.damage_recipient_effects,
    "exhaustion": typed_executor._apply_exhaustion_effect,
    "conditional_damage": treasure_equipment._conditional_damage,
    "speed_based_step": general_combat_riders.speed_based_step,
    "standing_burden": general_combat_riders.standing_burden,
    "directed_forced_movement": general_combat_riders.directed_forced_movement,
    "general_flight": flight.grant_flight,
    "general_rider_step": granted_movement.step,
    "break_guard": guard_broken.break_guard,
    "intercept_healing": healing_interception.intercept_healing,
    "information_source": observer_information.create_source,
    "soul_return": life_state.soul_return,
    "stabilize": life_state.stabilize_effect,
    "soul_seal": life_state.soul_seal,
    "death_save_now": life_state.death_save_now,
    "linger_area": lingering_areas.linger,
    "martial_focus_regain": martial_focus_action.regain,
    "menu": menus.run_menu,
    "menu_pick": menus.run_pick,
    "mount_up": mounts.mount_up,
    "mount_down": mounts.mount_down,
    "mount_do": mounts.mount_do,
    "move_then_attack": move_attack.move,
    "movement_bar": voluntary_movement.movement_bar,
    "attack_bar": voluntary_movement.attack_bar,
    "suppress_named_condition": named_condition_suppression.apply,
    "hostiles_within": nearby_hostiles.hostiles_within,
    "next_attack_ac": penalty_instances.next_attack_ac_apply,
    "next_attack_damage": next_attack_damage.apply,
    "next_damage_bonus": penalty_instances.next_damage_bonus_apply,
    "roll_modifier": roll_modifiers.apply,
    "prepare_next_jump": flight.grant,
    "displace_object": object_placement.displace_object,
    "inspect_object": object_properties.inspect,
    "remove_object_affliction": object_properties.cleanse,
    "object_mark": objects.object_mark,
    "object_damage_bonus": objects.object_damage_bonus,
    "object_attack": objects.object_attack,
    "object_damage": objects.object_damage,
    "ongoing": ongoing_effects.apply_ongoing,
    "if_missed_by": outcome_gates.if_missed_by,
    "if_failed_by": outcome_gates.if_failed_by,
    "if_size_at_most": outcome_gates.if_size_at_most,
    "if_size_larger": outcome_gates.if_size_larger,
    "if_on_difficult_ground": outcome_gates.if_on_difficult_ground,
    "if_dropped_by_attack": outcome_gates.if_dropped_by_attack,
    "paid_option": alternative_payments.run,
    "move_to_aim": granted_movement.move_to_aim,
    "path_passive": path_riders.passive_marker,
    "path_next_save": path_riders.next_save,
    "path_unarmed_advantage": path_riders.unarmed_advantage,
    "path_next_unarmed_damage": path_riders.next_unarmed_damage,
    "pending_technique_result": pending_technique.apply,
    "persist_without_concentration": persist_augment.persist,
    "piercing_area": object_rules.piercing_area,
    "spend_pool_scaled": resource_costs.spend_pool_scaled,
    "light": light_sources.light_effect,
    "printed_light_toggle": light_sources.state_light_toggle,
    "cannot_stand": posture.cannot_stand,
    "if_near_protected": typed_executor.if_near_protected,
    "next_d20_mode": roll_checkpoints.next_mode,
    "source_condition_relief": roll_checkpoints.condition_relief,
    "choose_zone_viewers": zones.choose_viewers,
    "move_without_provoking": granted_movement.move_without_provoking,
    "suppress_regeneration": regeneration.suppress_regeneration,
    "repeat_save": repeat_saves.repeat_save,
    "resist_ability": effect_eligibility.resist_ability,
    "target_resistance_ignored": defense_conversion.target_resistance_ignored,
    "resource_capacity": resource_costs.grant,
    "response_use": turn_uses.use,
    "rest_completed": typed_executor.rest_completed,
    "action_restraint": restraint_riders.restrain,
    "escape_source_restraint": restraint_riders.escape,
    "unless_grappling_user": restraint_riders.unless_grappling,
    "rider_damage_state": rider_damage_states.activate,
    "rider_defeats": rider_outcomes.defeats,
    "rider_targets": rider_outcomes.targets,
    "rider_zone_targets": rider_outcomes.zone_targets,
    "rider_after_failed_save": rider_outcomes.failed_save_choice,
    "rider_save": rider_outcomes.save,
    "rider_menu": rider_outcomes.menu,
    "rider_replacing": rider_outcomes.replacing,
    "rider_choose_area_recipients": rider_outcomes.choose_area_recipients,
    "rider_repeat_group": rider_repeat_groups.group,
    "rider_step": rider_step.step,
    "resistance_next": riders_shared.resistance_next,
    "singleton_benefit": riders_shared.singleton_benefit,
    "replace_owned_zones": riders_shared.replace_owned_zones,
    "expose": riders_shared.expose,
    "sphere_check": riders_shared.sphere_check,
    "rolled_condition_rounds": rolled_conditions.apply,
    "if_target_state": sabers_riders.if_target_state,
    "if_adjacent": sabers_riders.if_adjacent,
    "cone_passage": sabers_riders.cone_passage,
    "choose_hit_target": sabers_riders.choose_hit_target,
    "save_bonus": save_bonus_status.save_bonus,
    "save_proficiency": save_bonus_status.grant_proficiency,
    "remember_failed_save_recipient": save_recipient_choices.remember_failed_save_recipient,
    "choose_failed_save_recipient": save_recipient_choices.choose_failed_save_recipient,
    "scene_movement_check": scoped_checks.scene_movement_check,
    "check_against": scoped_checks.check_against,
    "contextual_check": scoped_checks.contextual_check,
    "transfer_object": scoundrel_riders.transfer_object,
    "second_attack": second_attack.second_attack,
    "pull_self": granted_movement.pull_self,
    "shield_equip": armour.equip,
    "size_change": dynamic_size.grow,
    "size_gate": dynamic_size.run,
    "source_expression": source_records.expression_effect,
    "source_protection": source_records.protection_effect,
    "spatial_absence": spatial_absence.disappear,
    "lose_concentration": speech.lose_concentration,
    "concentration_save": speech.concentration_save,
    "state": states.state,
    "if_state": states.if_state,
    "if_moved": states.if_moved,
    "if_sphere": states.if_sphere,
    "stop_movement": movement_steps.stop_movement,
    "surface_translation": surface_areas.move_surface,
    "move_zone": tabik_dark.move_zone,
    "skill_check": tabik_dark.skill_check,
    "target_cover_ignored": effect_cover.apply,
    "reaction_teleport": teleport_steps.reaction_teleport,
    "repair_terrain_square": terrain_patches.repair_square,
    "treasure_consumable_spend": treasure_equipment._spend,
    "weapon_hit_chain": attack_completion.marker,
    "next_weapon_attack_penalty": penalty_instances.apply_penalty,
    "choose_willing": recipients.choose_willing,
    "optional_recipient": recipients.optional_recipient,
    "recovery_bonus": recovery_admission.bonus,
    "zone_view_restriction": zone_view_restrictions.restrict,
}

HARMFUL: dict[str, bool] = {
    "cultivation_limit": True,
    "declare_damage_type": False,
    "essence_profile": False,
    "restore_essence": False,
    "object_mark": True,
    "object_damage_bonus": True,
    "contextual_check": False,
    "surface_translation": False,
    # Declared harmful before HOOKCUT1 (5eb7a783a3) dropped the @effect(harmful=) registry and the ext
    # effect_harm hook. Without these a sealed payload classifies as unknown and loses its printed seal.
    "destruction_shape_save": True,
    "destructive_blast_damage": True,
    "mantra_silence": True,
    "qi5_fear_field": True,
    "thread_heaven_net": True,
}
