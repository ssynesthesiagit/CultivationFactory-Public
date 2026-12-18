"""Reviewed Background foreign keys, not display-text aliases.

Consumed by non_aspect_authority.service and tools/validate_background_route_links.py.
Order is the printed Background choice order. Route IDs also identify the granted
Background Talent; canonical and creator Aspect IDs are distinct explicit targets.
The CAT1 route rows are built from Bible Book 1 chapter 13 names and these
reviewed targets. Source hashes bind this review to the shipped rows; validate
them when releasing the catalog, never infer relationships from prose at runtime.
"""
from __future__ import annotations

from typing import Any

from app.core import FoundryError

SOURCE_SHA256 = {
    'catalog_authority/cat1/data/background_origin_talent_routes.v1.json': '91e549947651b19a4d988ab47f8a721b572cd4c61c13c323074c04e57692b194',
}

BACKGROUND_ROUTE_IDS = {
    'tianxia.background.abandoned_orphan': (
        'tianxia.background_talent.scoundrel.grifter_s_hands',
        'tianxia.background_talent.scoundrel.hidden_tool_cache',
        'tianxia.background_talent.equipment.hidden_plates',
    ),
    'tianxia.background.ancestral_shrine_keeper': (
        'tianxia.background_talent.spirit_companions.iron_courtesy',
        'tianxia.background_talent.karma.witness_seal',
        'tianxia.background_talent.talismans.warding_talisman',
    ),
    'tianxia.background.artisan_s_child': (
        'tianxia.background_talent.blacksmith.field_repair',
        'tianxia.background_talent.equipment.field_maintenance',
        'tianxia.background_talent.ink.concealing_script',
    ),
    'tianxia.background.beast_hunter': (
        'tianxia.background_talent.spear.rooted_spear_stance',
        'tianxia.background_talent.barrage.distracting_shot',
        'tianxia.background_talent.trap.noose',
        'tianxia.background_talent.beastmastery.lookout',
    ),
    'tianxia.background.border_scout': (
        'tianxia.background_talent.athletics.swift_movement',
        'tianxia.background_talent.trap.warning_trigger',
        'tianxia.background_talent.sniper.still_scope_posture',
    ),
    'tianxia.background.clan_heir': (
        'tianxia.background_talent.sect_stewardship.sect_token_etiquette',
        'tianxia.background_talent.equipment.reinforced_robes',
        'tianxia.background_talent.ink.binding_script',
        'tianxia.background_talent.sword.sword_guard',
    ),
    'tianxia.background.criminal_runner': (
        'tianxia.background_talent.scoundrel.hidden_tool_cache',
        'tianxia.background_talent.scoundrel.switcheroo',
        'tianxia.background_talent.equipment.hidden_plates',
    ),
    'tianxia.background.cursed_bloodline': (
        'tianxia.background_talent.dark.blindfold',
        'tianxia.background_talent.dark.hide_in_darkness',
        'tianxia.background_talent.dark.shadowed_mien',
    ),
    'tianxia.background.dream_touched': (
        'tianxia.background_talent.dreams.dream_whisper',
        'tianxia.background_talent.dreams.dream_ward',
        'tianxia.background_talent.dreams.shared_dream',
    ),
    'tianxia.background.exiled_noble': (
        'tianxia.background_talent.sword.sword_drawing_stance',
        'tianxia.background_talent.scoundrel.distracting_trickery',
        'tianxia.background_talent.equipment.hidden_plates',
        'tianxia.background_talent.sect_stewardship.quiet_apology_method',
    ),
    'tianxia.background.forest_hermit': (
        'tianxia.background_talent.harvesting_and_gathering.common_herbcraft',
        'tianxia.background_talent.harvesting_and_gathering.camp_gatherer',
        'tianxia.background_talent.athletics.strong_lungs',
    ),
    'tianxia.background.furnace_laborer': (
        'tianxia.background_talent.brute.focused_might',
        'tianxia.background_talent.blacksmith.field_repair',
        'tianxia.background_talent.equipment.field_maintenance',
        'tianxia.background_talent.athletics.mighty_conditioning',
    ),
    'tianxia.background.herb_gatherer': (
        'tianxia.background_talent.harvesting_and_gathering.common_herbcraft',
        'tianxia.background_talent.harvesting_and_gathering.farmer_s_eye',
        'tianxia.background_talent.alchemy.antidote_pill',
        'tianxia.background_talent.poison.poison_sense',
    ),
    'tianxia.background.imperial_scholar': (
        'tianxia.background_talent.ink.wet_ink_warning',
        'tianxia.background_talent.ink.revealing_script',
        'tianxia.background_talent.equipment.reinforced_robes',
    ),
    'tianxia.background.jambudvipan_mystic': (
        'tianxia.background_talent.alchemy.calming_heart_pill',
        'tianxia.background_talent.alchemy.antidote_pill',
        'tianxia.background_talent.flowing_river.reed_in_storm',
        'tianxia.background_talent.athletics.strong_lungs',
    ),
    'tianxia.background.merchant_clan_scion': (
        'tianxia.background_talent.sect_stewardship.clean_ledger_hand',
        'tianxia.background_talent.equipment.hidden_plates',
        'tianxia.background_talent.ink.binding_script',
    ),
    'tianxia.background.military_brat': (
        'tianxia.background_talent.equipment.armor_training',
        'tianxia.background_talent.equipment.shield_training',
        'tianxia.background_talent.spear.rooted_spear_stance',
        'tianxia.background_talent.warleader.battlefield_coordination',
    ),
    'tianxia.background.monastery_novice': (
        'tianxia.background_talent.iron_fist.focusing_breath',
        'tianxia.background_talent.iron_fist.merciful_hand',
        'tianxia.background_talent.flowing_river.empty_step',
        'tianxia.background_talent.spear.long_shaft_discipline',
    ),
    'tianxia.background.northern_steppe_rider': (
        'tianxia.background_talent.beastmastery.mount_training',
        'tianxia.background_talent.spear.pursuit_spear',
        'tianxia.background_talent.barrage.mobile_barrage',
        'tianxia.background_talent.warleader.rallying_speech',
    ),
    'tianxia.background.puppeteer_s_child': (
        'tianxia.background_talent.puppetry.little_servant_s_errand',
        'tianxia.background_talent.puppetry.hidden_thread',
        'tianxia.background_talent.equipment.field_maintenance',
    ),
    'tianxia.background.river_child': (
        'tianxia.background_talent.flowing_river.patient_water',
        'tianxia.background_talent.flowing_river.empty_step',
        'tianxia.background_talent.athletics.strong_lungs',
        'tianxia.background_talent.athletics.sure_grip',
    ),
    'tianxia.background.sect_servant': (
        'tianxia.background_talent.equipment.field_maintenance',
        'tianxia.background_talent.equipment.hidden_plates',
        'tianxia.background_talent.sect_stewardship.senior_brother_s_errand',
        'tianxia.background_talent.ink.wet_ink_warning',
    ),
    'tianxia.background.shinobi_apprentice': (
        'tianxia.background_talent.scoundrel.cut_and_run',
        'tianxia.background_talent.trap.warning_trigger',
        'tianxia.background_talent.equipment.hidden_plates',
        'tianxia.background_talent.poison.poison_sense',
    ),
    'tianxia.background.spirit_medium': (
        'tianxia.background_talent.spirit_companions.iron_courtesy',
        'tianxia.background_talent.spirit_companions.gentle_offering_method',
        'tianxia.background_talent.spirit_companions.ancestral_ear',
        'tianxia.background_talent.spirit_companions.vessel_mark',
    ),
    'tianxia.background.talisman_apprentice': (
        'tianxia.background_talent.talismans.talisman_master_s_ink',
        'tianxia.background_talent.talismans.hidden_sleeve_preparation',
        'tianxia.background_talent.ink.vermilion_correction',
        'tianxia.background_talent.equipment.reinforced_robes',
    ),
    'tianxia.background.temple_initiate': (
        'tianxia.background_talent.talismans.warding_talisman',
        'tianxia.background_talent.protection.ward',
        'tianxia.background_talent.radiance.consecrated_lantern',
        'tianxia.background_talent.spirit_companions.minor_spirit_agreements',
    ),
    'tianxia.background.traveling_performer': (
        'tianxia.background_talent.music.captivating_melody',
        'tianxia.background_talent.jester.false_opening',
        'tianxia.background_talent.puppetry.little_servant_s_errand',
        'tianxia.background_talent.equipment.hidden_plates',
    ),
    'tianxia.background.village_child': (
        'tianxia.background_talent.harvesting_and_gathering.drying_shed_method',
        'tianxia.background_talent.athletics.mighty_conditioning',
        'tianxia.background_talent.equipment.padded_layers',
    ),
    'tianxia.background.wandering_healer': (
        'tianxia.background_talent.alchemy.healing_pill',
        'tianxia.background_talent.alchemy.calming_heart_pill',
        'tianxia.background_talent.life.clear_physician_s_eye',
        'tianxia.background_talent.equipment.field_maintenance',
    ),
    'tianxia.background.war_refugee': (
        'tianxia.background_talent.equipment.sleep_in_armor',
        'tianxia.background_talent.equipment.padded_layers',
        'tianxia.background_talent.scoundrel.cut_and_run',
        'tianxia.background_talent.athletics.swift_movement',
    ),
    'tianxia.background.workshop_apprentice': (
        'tianxia.background_talent.blacksmith.field_repair',
        'tianxia.background_talent.blacksmith.workman_s_eye',
        'tianxia.background_talent.equipment.field_maintenance',
        'tianxia.background_talent.ink.revealing_script',
    ),
}

# route ID -> (canonical Aspect ID, existing creator Background Aspect choice ID)
# These are relationships, not names to normalize or aliases to resolve.
ROUTE_TARGETS = {
    'tianxia.background_talent.alchemy.antidote_pill': ('tianxia.aspect.alchemy', 'tianxia.background_aspect.alchemy'),
    'tianxia.background_talent.alchemy.calming_heart_pill': ('tianxia.aspect.alchemy', 'tianxia.background_aspect.alchemy'),
    'tianxia.background_talent.alchemy.healing_pill': ('tianxia.aspect.alchemy', 'tianxia.background_aspect.alchemy'),
    'tianxia.background_talent.athletics.mighty_conditioning': ('tianxia.aspect.athletics', 'tianxia.background_aspect.athletics'),
    'tianxia.background_talent.athletics.strong_lungs': ('tianxia.aspect.athletics', 'tianxia.background_aspect.athletics'),
    'tianxia.background_talent.athletics.sure_grip': ('tianxia.aspect.athletics', 'tianxia.background_aspect.athletics'),
    'tianxia.background_talent.athletics.swift_movement': ('tianxia.aspect.athletics', 'tianxia.background_aspect.athletics'),
    'tianxia.background_talent.barrage.distracting_shot': ('tianxia.aspect.barrage', 'tianxia.background_aspect.barrage'),
    'tianxia.background_talent.barrage.mobile_barrage': ('tianxia.aspect.barrage', 'tianxia.background_aspect.barrage'),
    'tianxia.background_talent.beastmastery.lookout': ('tianxia.aspect.beastmastery', 'tianxia.background_aspect.beastmastery'),
    'tianxia.background_talent.beastmastery.mount_training': ('tianxia.aspect.beastmastery', 'tianxia.background_aspect.beastmastery'),
    'tianxia.background_talent.blacksmith.field_repair': ('tianxia.aspect.blacksmith', 'tianxia.background_aspect.blacksmith'),
    'tianxia.background_talent.blacksmith.workman_s_eye': ('tianxia.aspect.blacksmith', 'tianxia.background_aspect.blacksmith'),
    'tianxia.background_talent.brute.focused_might': ('tianxia.aspect.brute', 'tianxia.background_aspect.brute'),
    'tianxia.background_talent.dark.blindfold': ('tianxia.aspect.dark', 'tianxia.background_aspect.dark'),
    'tianxia.background_talent.dark.hide_in_darkness': ('tianxia.aspect.dark', 'tianxia.background_aspect.dark'),
    'tianxia.background_talent.dark.shadowed_mien': ('tianxia.aspect.dark', 'tianxia.background_aspect.dark'),
    'tianxia.background_talent.dreams.dream_ward': ('tianxia.aspect.dreams', 'tianxia.background_aspect.dreams'),
    'tianxia.background_talent.dreams.dream_whisper': ('tianxia.aspect.dreams', 'tianxia.background_aspect.dreams'),
    'tianxia.background_talent.dreams.shared_dream': ('tianxia.aspect.dreams', 'tianxia.background_aspect.dreams'),
    'tianxia.background_talent.equipment.armor_training': ('tianxia.aspect.equipment', 'tianxia.background_aspect.equipment'),
    'tianxia.background_talent.equipment.field_maintenance': ('tianxia.aspect.equipment', 'tianxia.background_aspect.equipment'),
    'tianxia.background_talent.equipment.hidden_plates': ('tianxia.aspect.equipment', 'tianxia.background_aspect.equipment'),
    'tianxia.background_talent.equipment.padded_layers': ('tianxia.aspect.equipment', 'tianxia.background_aspect.equipment'),
    'tianxia.background_talent.equipment.reinforced_robes': ('tianxia.aspect.equipment', 'tianxia.background_aspect.equipment'),
    'tianxia.background_talent.equipment.shield_training': ('tianxia.aspect.equipment', 'tianxia.background_aspect.equipment'),
    'tianxia.background_talent.equipment.sleep_in_armor': ('tianxia.aspect.equipment', 'tianxia.background_aspect.equipment'),
    'tianxia.background_talent.flowing_river.empty_step': ('tianxia.aspect.flowing_river', 'tianxia.background_aspect.flowing_river'),
    'tianxia.background_talent.flowing_river.patient_water': ('tianxia.aspect.flowing_river', 'tianxia.background_aspect.flowing_river'),
    'tianxia.background_talent.flowing_river.reed_in_storm': ('tianxia.aspect.flowing_river', 'tianxia.background_aspect.flowing_river'),
    'tianxia.background_talent.harvesting_and_gathering.camp_gatherer': ('tianxia.aspect.harvesting_gathering', 'tianxia.background_aspect.harvesting_and_gathering'),
    'tianxia.background_talent.harvesting_and_gathering.common_herbcraft': ('tianxia.aspect.harvesting_gathering', 'tianxia.background_aspect.harvesting_and_gathering'),
    'tianxia.background_talent.harvesting_and_gathering.drying_shed_method': ('tianxia.aspect.harvesting_gathering', 'tianxia.background_aspect.harvesting_and_gathering'),
    'tianxia.background_talent.harvesting_and_gathering.farmer_s_eye': ('tianxia.aspect.harvesting_gathering', 'tianxia.background_aspect.harvesting_and_gathering'),
    'tianxia.background_talent.ink.binding_script': ('tianxia.aspect.ink', 'tianxia.background_aspect.ink'),
    'tianxia.background_talent.ink.concealing_script': ('tianxia.aspect.ink', 'tianxia.background_aspect.ink'),
    'tianxia.background_talent.ink.revealing_script': ('tianxia.aspect.ink', 'tianxia.background_aspect.ink'),
    'tianxia.background_talent.ink.vermilion_correction': ('tianxia.aspect.ink', 'tianxia.background_aspect.ink'),
    'tianxia.background_talent.ink.wet_ink_warning': ('tianxia.aspect.ink', 'tianxia.background_aspect.ink'),
    'tianxia.background_talent.iron_fist.focusing_breath': ('tianxia.aspect.iron_fist', 'tianxia.background_aspect.iron_fist'),
    'tianxia.background_talent.iron_fist.merciful_hand': ('tianxia.aspect.iron_fist', 'tianxia.background_aspect.iron_fist'),
    'tianxia.background_talent.jester.false_opening': ('tianxia.aspect.jester', 'tianxia.background_aspect.jester'),
    'tianxia.background_talent.karma.witness_seal': ('tianxia.aspect.karma', 'tianxia.background_aspect.karma'),
    'tianxia.background_talent.life.clear_physician_s_eye': ('tianxia.aspect.life', 'tianxia.background_aspect.life'),
    'tianxia.background_talent.music.captivating_melody': ('tianxia.aspect.music', 'tianxia.background_aspect.music'),
    'tianxia.background_talent.poison.poison_sense': ('tianxia.aspect.poison', 'tianxia.background_aspect.poison'),
    'tianxia.background_talent.protection.ward': ('tianxia.aspect.protection', 'tianxia.background_aspect.protection'),
    'tianxia.background_talent.puppetry.hidden_thread': ('tianxia.aspect.puppetry', 'tianxia.background_aspect.puppetry'),
    'tianxia.background_talent.puppetry.little_servant_s_errand': ('tianxia.aspect.puppetry', 'tianxia.background_aspect.puppetry'),
    'tianxia.background_talent.radiance.consecrated_lantern': ('tianxia.aspect.radiance', 'tianxia.background_aspect.radiance'),
    'tianxia.background_talent.scoundrel.cut_and_run': ('tianxia.aspect.scoundrel', 'tianxia.background_aspect.scoundrel'),
    'tianxia.background_talent.scoundrel.distracting_trickery': ('tianxia.aspect.scoundrel', 'tianxia.background_aspect.scoundrel'),
    'tianxia.background_talent.scoundrel.grifter_s_hands': ('tianxia.aspect.scoundrel', 'tianxia.background_aspect.scoundrel'),
    'tianxia.background_talent.scoundrel.hidden_tool_cache': ('tianxia.aspect.scoundrel', 'tianxia.background_aspect.scoundrel'),
    'tianxia.background_talent.scoundrel.switcheroo': ('tianxia.aspect.scoundrel', 'tianxia.background_aspect.scoundrel'),
    'tianxia.background_talent.sect_stewardship.clean_ledger_hand': ('tianxia.aspect.sect_stewardship', 'tianxia.background_aspect.sect_stewardship'),
    'tianxia.background_talent.sect_stewardship.quiet_apology_method': ('tianxia.aspect.sect_stewardship', 'tianxia.background_aspect.sect_stewardship'),
    'tianxia.background_talent.sect_stewardship.sect_token_etiquette': ('tianxia.aspect.sect_stewardship', 'tianxia.background_aspect.sect_stewardship'),
    'tianxia.background_talent.sect_stewardship.senior_brother_s_errand': ('tianxia.aspect.sect_stewardship', 'tianxia.background_aspect.sect_stewardship'),
    'tianxia.background_talent.sniper.still_scope_posture': ('tianxia.aspect.sniper', 'tianxia.background_aspect.sniper'),
    'tianxia.background_talent.spear.long_shaft_discipline': ('tianxia.aspect.spear', 'tianxia.background_aspect.spear'),
    'tianxia.background_talent.spear.pursuit_spear': ('tianxia.aspect.spear', 'tianxia.background_aspect.spear'),
    'tianxia.background_talent.spear.rooted_spear_stance': ('tianxia.aspect.spear', 'tianxia.background_aspect.spear'),
    'tianxia.background_talent.spirit_companions.ancestral_ear': ('tianxia.aspect.spirit_companions', 'tianxia.background_aspect.spirit_companions'),
    'tianxia.background_talent.spirit_companions.gentle_offering_method': ('tianxia.aspect.spirit_companions', 'tianxia.background_aspect.spirit_companions'),
    'tianxia.background_talent.spirit_companions.iron_courtesy': ('tianxia.aspect.spirit_companions', 'tianxia.background_aspect.spirit_companions'),
    'tianxia.background_talent.spirit_companions.minor_spirit_agreements': ('tianxia.aspect.spirit_companions', 'tianxia.background_aspect.spirit_companions'),
    'tianxia.background_talent.spirit_companions.vessel_mark': ('tianxia.aspect.spirit_companions', 'tianxia.background_aspect.spirit_companions'),
    'tianxia.background_talent.sword.sword_drawing_stance': ('tianxia.aspect.sword', 'tianxia.background_aspect.sword'),
    'tianxia.background_talent.sword.sword_guard': ('tianxia.aspect.sword', 'tianxia.background_aspect.sword'),
    'tianxia.background_talent.talismans.hidden_sleeve_preparation': ('tianxia.aspect.talismans', 'tianxia.background_aspect.talismans'),
    'tianxia.background_talent.talismans.talisman_master_s_ink': ('tianxia.aspect.talismans', 'tianxia.background_aspect.talismans'),
    'tianxia.background_talent.talismans.warding_talisman': ('tianxia.aspect.talismans', 'tianxia.background_aspect.talismans'),
    'tianxia.background_talent.trap.noose': ('tianxia.aspect.trap', 'tianxia.background_aspect.trap'),
    'tianxia.background_talent.trap.warning_trigger': ('tianxia.aspect.trap', 'tianxia.background_aspect.trap'),
    'tianxia.background_talent.warleader.battlefield_coordination': ('tianxia.aspect.warleader', 'tianxia.background_aspect.warleader'),
    'tianxia.background_talent.warleader.rallying_speech': ('tianxia.aspect.warleader', 'tianxia.background_aspect.warleader'),
}


def validated_route_records(
    backgrounds: dict[str, dict[str, Any]], routes: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Validate foreign-key coverage for the runtime and catalog release check."""
    route_ids = [row.get("background_route_record_id") for row in routes]
    linked_ids = {route_id for ids in BACKGROUND_ROUTE_IDS.values() for route_id in ids}
    if (any(not isinstance(route_id, str) or not route_id for route_id in route_ids)
            or len(route_ids) != len(set(route_ids)) or set(route_ids) != set(ROUTE_TARGETS)
            or linked_ids != set(route_ids) or set(backgrounds) != set(BACKGROUND_ROUTE_IDS)):
        raise FoundryError(
            "NS1R_BACKGROUND_ROUTE_AUTHORITY_AMBIGUOUS",
            "Background route IDs must be unique and cover exactly the reviewed catalog.",
            status_code=500,
        )
    by_id = dict(zip(route_ids, routes))
    for background_id, route_ids in BACKGROUND_ROUTE_IDS.items():
        if len(route_ids) != len(set(route_ids)) or not set(route_ids) <= set(by_id):
            raise FoundryError(
                "NS1R_BACKGROUND_ROUTE_AUTHORITY_AMBIGUOUS",
                "A Background must declare its complete ordered set of unique route IDs.",
                details={"background_id": background_id}, status_code=500,
            )
    for route_id, route in by_id.items():
        declared = route.get("canonical_aspect_id")
        canonical_aspect_id, _ = ROUTE_TARGETS[route_id]
        if declared is not None and declared != canonical_aspect_id:
            raise FoundryError(
                "NS1R_BACKGROUND_ROUTE_CANONICAL_ASPECT_INVALID",
                "A Background route disagrees with its reviewed canonical Aspect target.",
                details={"route_id": route_id, "declared_canonical_aspect_id": declared,
                         "canonical_aspect_id": canonical_aspect_id}, status_code=500,
            )
    return by_id
