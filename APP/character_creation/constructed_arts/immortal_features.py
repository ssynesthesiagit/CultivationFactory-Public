"""Constructed Immortal Art features that read their action from the published source."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from app.core import FoundryError


# These are the five complete Path features supported by the live
# construction adapter.  The IDs, bounds, and hashes are checked again
# against the proof-bound Subpath progression before any source is offered to
# the pure Immortal Art constructor.  Bounds are the pinned Bible Book 3
# sections the Subpath loader resolves each feature to.  Other feature rows
# remain unavailable until an equally complete action adapter exists.
_IMMORTAL_FEATURE_SOURCE_ADAPTERS: dict[str, dict[str, Any]] = {
    "tianxia.subpath.body.bone_monarch.feature.marrow_regeneration": {
        "path_kind": "body_refining",
        "source_id": "source.tianxia.subpath.body.bone_monarch.feature.marrow_regeneration",
        "source_package_id": "tianxia.subpath.body.bone_monarch",
        "source_tags": ["body", "heal", "repair", "restore"],
        "supported_factor_ids": ["hp_restoration"],
        "resource_name": "Stamina",
        "resource_cost": 2,
        "line_start": 870,
        "line_end": 885,
        "source_file_sha256": "38ec039daea339288fa1d9794c02d8c44e1eed7eb5dfb469ac2aea4da429f6ae",
        "section_sha256": "4e308625e31056e8a1b5af60796454de1c7d53809d2ba776d4d7e8e6e8395040",
    },
    "tianxia.subpath.body.bone_monarch.feature.bone_guard_manifestation": {
        "path_kind": "body_refining",
        "source_id": "source.tianxia.subpath.body.bone_monarch.feature.bone_guard_manifestation",
        "source_package_id": "tianxia.subpath.body.bone_monarch",
        "source_tags": ["asset", "body", "construct", "guard", "manifest"],
        "supported_factor_ids": ["construct_puppet_body_creation"],
        "resource_name": "Stamina",
        "resource_cost": 5,
        "line_start": 887,
        "line_end": 916,
        "source_file_sha256": "38ec039daea339288fa1d9794c02d8c44e1eed7eb5dfb469ac2aea4da429f6ae",
        "section_sha256": "f4ab549a947025be5ef30be082b79cd27d9c50188c24678520d398a19269987a",
    },
    "tianxia.subpath.qi.heaven_splitting_conceptual_severance.feature.divide_heaven_and_earth": {
        "path_kind": "qi_cultivation",
        "source_id": "source.tianxia.subpath.qi.heaven_splitting_conceptual_severance.feature.divide_heaven_and_earth",
        "source_package_id": "tianxia.subpath.qi.heaven_splitting_conceptual_severance",
        "source_tags": ["boundary", "conceptual", "crossing", "division", "domain"],
        "supported_factor_ids": ["domain_lock"],
        "resource_name": "Qi",
        "resource_cost": 6,
        "line_start": 23501,
        "line_end": 23577,
        "source_file_sha256": "1b99a24a29e73a100e5989ff2d90d00bfb2d7486e5d6e3a9a34995dbc913fb86",
        "section_sha256": "54558b914af0c5c79f3fb164a1ea0ffc7bcb34ba4b521bdb08ab0aab08c2f589",
        # Divide's successful forced crossing rider invokes the common
        # Severance Mark definition.  Keep that dependency independently
        # hash-bound to the installed Qi source section.
        "mark_source_id": "source.tianxia.subpath.qi.heaven_splitting_conceptual_severance.severance_mark_definition",
        "mark_line_start": 23221,
        "mark_line_end": 23230,
        "mark_section_sha256": "51c855c23365d1349804817d147686d1da7ec7b4194e2f4a6e1f585332d3cef3",
    },
    "tianxia.subpath.body.mantis_style.feature.eye_of_the_mantis": {
        "path_kind": "body_refining",
        "source_id": "source.tianxia.subpath.body.mantis_style.feature.eye_of_the_mantis",
        "source_package_id": "tianxia.subpath.body.mantis_style",
        "source_tags": ["body", "detect", "diagnose", "grapple", "information", "profile", "sight"],
        "supported_factor_ids": ["detect_presence"],
        "resource_name": "Stamina",
        "resource_cost": 3,
        "line_start": 458,
        "line_end": 474,
        "source_file_sha256": "38ec039daea339288fa1d9794c02d8c44e1eed7eb5dfb469ac2aea4da429f6ae",
        "section_sha256": "5971a237f868e376dd6fc33fb70c42bc31a702d86813ae0006527681933c00a7",
    },
    "tianxia.tradition.spirit.dreamweaver.feature.unreality_bites_back": {
        "path_kind": "spirit_awakening",
        "source_id": "source.tianxia.tradition.spirit.dreamweaver.feature.unreality_bites_back",
        "source_package_id": "tianxia.tradition.spirit.dreamweaver",
        "source_tags": ["damage", "dream", "illusion", "psychic", "reaction", "spirit", "thread"],
        "supported_factor_ids": ["destructive_damage"],
        "resource_name": "Resonance",
        "resource_cost": 2,
        "line_start": 60,
        "line_end": 78,
        "source_file_sha256": "03ae104b25e3bb6ebb7056d20ad57e73e0331307b026d8266470a1411b80b62e",
        "section_sha256": "ec4a040bdb12cb53af623b14ad6a4b35bee3fdffc1713577ea2e3cca991fdd01",
    },
}


def _immortal_feature_action(feature_id: str, published_text: str) -> dict[str, Any]:
    """Return the complete action adapter for an authenticated Path feature.

    The feature index deliberately stores only a bounded excerpt.  These
    adapters therefore expose the exact executable fields from the committed
    source section while retaining that section verbatim in ``source_mechanics``.
    The caller still has to verify the section/file hashes before this helper
    is used; the feature ID alone never selects an action.
    """
    if feature_id == "tianxia.subpath.body.bone_monarch.feature.marrow_regeneration":
        return {
            "action_type": "bonus action",
            "activation": "Bonus Action",
            "range": "Self",
            "target": "you only",
            "area": None,
            "duration": "immediate",
            "trigger": "on activation",
            "trigger_frequency": "once per turn",
            "save_or_check": "No check for the native healing; repeated saves use the original ability and DC, and any existing anti-healing is contested under the Restoration factor.",
            "attack_roll": "none",
            "dc_basis": "The original save DC for a repeated save; the actual harm, effect, or anti-recovery DC for a Restoration contest.",
            "effect": {
                "summary": "Regain Hit Points, then choose one printed post-healing benefit.",
                "native_healing": "Heal 2d10 + Constitution modifier Hit Points; 3d10 + Constitution modifier from owning-Path CL14.",
                "healing": {
                    "base_dice": "2d10",
                    "at_owning_path_cl_14": "3d10",
                    "modifier": "Constitution modifier",
                    "target": "you only",
                    "timing": "Resolve healing first, then choose one legal secondary benefit.",
                    "replacement_rule": "The CL14 value replaces 2d10; the expressions are never added together.",
                },
                "secondary_benefits": [
                    "End one Bleeding state on you whose Source CL is not higher than yours.",
                    "End one temporary Speed reduction from a physical injury, if that injury's Source CL is no higher than yours.",
                    "Repeat an existing save against Poisoned with Advantage.",
                    "Repeat an existing save against Paralyzed or Restrained caused by a broken bone, a crushed limb, physical binding or bodily deformation.",
                ],
                "unaffected_harm": "Does not restore a destroyed Foundation, clear a Hidden Injury or repair soul or identity damage.",
            },
            "success": "The source healing resolves, followed by one selected eligible secondary benefit.",
            "failure": "An unavailable secondary option does not resolve; unaffected harm or a higher-Source-CL state remains.",
            "success_by_5": "none; the source has no success-by-5 band.",
            "failure_by_5": "none; the source has no failure-by-5 band.",
            "counterplay": "Higher Source CL prevents Bleeding or Speed-removal options; a missing original save or physical cause prevents its repeat option; Foundation, Hidden Injury, soul, and identity damage remain outside this source.",
            "cleanup": "The immediate healing and one selected benefit resolve; unaffected harm and states remain.",
            "limits": [
                "The activation is once per turn.",
                "Healing targets you only.",
                "A selected higher-Source-CL or otherwise ineligible state is unaffected and the option is spent.",
                "A repeated save requires an existing save, uses its original DC and ability, and resolves its original successful-repeat result.",
            ],
            "resource_name": "Stamina",
            "resource_cost": 2,
            "source_tags": ["body", "heal", "repair", "restore"],
            "normalized_procedure": [
                "One Bonus Action: heal first, then choose one legal secondary benefit.",
                "The healing is for you only. It is ordinary Hit Point healing and does not rebuild missing anatomy unless another Source Rule and the shared reconstruction rules allow it.",
                "Bleeding or a Speed reduction can be ended only when its Source CL is not higher than yours; a higher one is unaffected and the chosen option is still spent.",
                "A repeat save gives one immediate repeat at the original DC with the original ability, only when the condition has or had a save. On success apply the original effect's successful-repeat result; no new removal rule is invented.",
                "The Paralyzed/Restrained repeat needs the condition's record to name broken bone, a crushed limb, physical binding or bodily deformation as its cause; psychic, spiritual, spatial, oath or conceptual restraint merely described with physical imagery does not count.",
                "At CL14, 3d10 replaces 2d10; the two are never added.",
            ],
            "cross_references": [
                "authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md:870-885",
                "Marrow Regeneration",
                "Normalized Procedure — Marrow Regeneration",
                "Dao Divinity: Restoration — HP Restoration",
            ],
            "source_mechanics": {"published_section": published_text, "feature_id": feature_id},
        }
    if feature_id == "tianxia.subpath.body.bone_monarch.feature.bone_guard_manifestation":
        return {
            "action_type": "action",
            "activation": "Action",
            "range": "An unoccupied space within 30 feet",
            "target": "one unoccupied space within 30 feet",
            "area": None,
            "duration": "1 minute",
            "trigger": "on activation",
            "trigger_frequency": "once per activation",
            "save_or_check": "Uses your saving-throw modifiers for called saves; Bone Strike uses your Cultivation Attack Modifier",
            "attack_roll": "Melee Cultivation Attack using your Cultivation Attack Modifier: reach 5 ft, 2d8 + Constitution modifier Piercing or Bludgeoning on a hit",
            "dc_basis": "none",
            "effect": {
                "summary": "Manifest one Bone Guard.",
                "asset_type": "Body Asset",
                "maintenance": "You may maintain only one at a time.",
                "statistics": {
                    "size": "Medium",
                    "armor_class": "14 + Proficiency Bonus",
                    "hit_points": "5 x your CL",
                    "speed": "30 feet",
                    "saving_throws": "Uses your saving-throw modifiers",
                    "immunities": ["Poison damage", "Poisoned"],
                    "cultivation_level": "Your CL",
                },
                "bone_strike": {
                    "attack": "Melee Cultivation Attack",
                    "modifier": "your Cultivation Attack Modifier",
                    "reach": "5 feet",
                    "damage": "2d8 + Constitution modifier Piercing or Bludgeoning damage",
                },
                "guard_the_sovereign": {
                    "action_type": "Reaction",
                    "trigger": "An attack targets you or an ally within 5 feet of the Bone Guard",
                    "effect": "Impose Disadvantage on that attack roll.",
                },
                "command": {
                    "action_type": "Bonus Action",
                    "options": ["Attack", "Dash", "Disengage", "Dodge", "Help", "Move", "Guard"],
                    "default": "With no command it Dodges and stays within 30 feet of you when it can.",
                    "timing": "The Bone Guard acts immediately after your turn.",
                },
                "cleanup": "It vanishes at 0 Hit Points, when the duration ends, or when another one is created.",
            },
            "success": "The Bone Guard manifests with the printed Body Asset statistics and command options.",
            "failure": "The action does not manifest a Bone Guard.",
            "success_by_5": "none",
            "failure_by_5": "none",
            "counterplay": "Damage the Body Asset, suppress the Creation Layer, sever direct cultivation control, or let the duration end.",
            "cleanup": "It vanishes at 0 Hit Points, when the duration ends, or when another one is created.",
            "limits": ["You may maintain only one Bone Guard at a time.", "Guard the Sovereign is usable once per round."],
            "resource_name": "Stamina",
            "resource_cost": 5,
            "source_tags": ["asset", "body", "construct", "guard", "manifest"],
            "normalized_procedure": [
                "The Bone Guard is a manifested Body Asset: not a Complete Soul, a Companion, an independent character, a corpse or a supply of permanent bone to harvest.",
                "It takes a Medium space; it has no ability scores or proficiencies beyond the printed statistics.",
                "When commanded to Attack it may move and make one Bone Strike; Dash, Disengage, Dodge, Help, Move, and Guard use the corresponding printed action.",
                "Issuing a command costs your Bonus Action and imposes no additional distance limit while you and the Guard are on the same plane without blocked direct cultivation control.",
                "Guard the Sovereign is declared after a legal protected creature is targeted and before the attack roll; the Guard must be within 5 feet of that creature.",
                "Bone Strike uses the owner's Cultivation Attack Modifier; the Guard is the attack origin and cannot deliver the owner's personal hit riders unless a feature expressly permits it.",
                "Healing aimed at creatures does not restore the Guard unless its rule can target a Body Asset; at 0 Hit Points it disappears and leaves nothing behind.",
            ],
            "cross_references": [
                "authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md:887-916",
                "Bone Guard Statistics",
                "Bone Strike",
                "Guard the Sovereign",
                "Normalized Procedure — Bone Guard Manifestation",
            ],
            "source_mechanics": {"published_section": published_text, "feature_id": feature_id},
        }
    if feature_id == "tianxia.subpath.body.mantis_style.feature.eye_of_the_mantis":
        return {
            "action_type": "bonus action",
            "activation": "Bonus Action",
            "range": "60 feet",
            "target": "one creature you can see",
            "area": None,
            "duration": "1 minute",
            "trigger": "on activation",
            "trigger_frequency": "once per activation; each listed first-per-turn benefit is tracked separately",
            "save_or_check": "If an equal-or-higher-authority effect specifically conceals a listed datum, make a Cultivation Check against that effect's save DC; on failure learn that the datum is concealed rather than receiving false information.",
            "attack_roll": "none",
            "dc_basis": "the concealing effect's save DC when the source-authored concealment check is required",
            "effect": {
                "information_learned": [
                    "current and maximum Hit Points",
                    "Armor Class",
                    "damage Resistances",
                    "damage Immunities",
                    "whether the target is maintaining Concentration",
                    "active physical conditions",
                    "which of Strength, Dexterity or Constitution is its lowest physical save",
                ],
                "per_turn_benefits": [
                    "Advantage on your first attack roll against the target each turn.",
                    "Advantage on attempts to Grapple the target.",
                    "The target has Disadvantage on its first save against Joint Lock on each of your turns.",
                ],
                "lowest_physical_save": "Compare the target's current Strength, Dexterity, and Constitution save modifiers, temporary modifiers included; on a tie, learn every tied ability.",
                "concealment": "A failed check against an equal-or-higher-authority concealment says the datum is concealed and never gives false information.",
            },
            "success": "The listed target profile is learned and the printed per-turn benefits apply for the duration.",
            "failure": "A specifically concealed datum is reported as concealed after the printed check; no false datum is supplied.",
            "success_by_5": "none; the source has no success-by-5 band.",
            "failure_by_5": "none; the source has no failure-by-5 band.",
            "counterplay": "An equal-or-higher-authority effect may specifically conceal a listed datum and require the printed Cultivation Check; ordinary perception, attack, and Grapple rules still apply.",
            "cleanup": "The feature ends when 1 minute expires or when the target is more than 1 mile from you; its per-turn benefits then stop.",
            "limits": [
                "The target must be a creature you can see within 60 feet.",
                "Only the listed data is revealed; hidden actions, future choices, technique lists, exact ability scores, vulnerabilities, Source CL and identity stay hidden unless another rule adds them.",
                "Track the first attack roll, the first Grapple attempt and the first Joint Lock save separately each turn, applying the printed Advantage or Disadvantage once per occurrence.",
                "The target being unseen does not by itself end the feature, but ordinary attack and perception rules still apply.",
                "The feature ends if the target is more than 1 mile from you.",
            ],
            "resource_name": "Stamina",
            "resource_cost": 3,
            "source_tags": ["body", "detect", "diagnose", "grapple", "information", "profile", "sight"],
            "normalized_procedure": [
                "Activate the Bonus Action against one creature you can see within 60 feet and read only the listed current target profile.",
                "Hidden actions, future choices, technique lists, exact ability scores, vulnerabilities, Source CL and identity stay hidden unless another rule grants them.",
                "If a specifically concealing equal-or-higher-authority effect hides a listed datum, make the printed Cultivation Check against its save DC; failure reports concealment rather than false information.",
                "Compare current Strength, Dexterity, and Constitution save modifiers (temporary ones included) to find the lowest physical save; report every tied ability.",
                "Track the first attack roll, first Grapple attempt, and first Joint Lock save separately during each turn; apply the printed Advantage or Disadvantage once for each occurrence.",
                "End the feature when 1 minute expires or when the target is more than 1 mile away; normal perception and attack rules continue during the duration.",
            ],
            "cross_references": [
                "authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md:458-474",
                "Eye of the Mantis",
                "Normalized Procedure — Eye of the Mantis",
                "lowest physical saving throw",
            ],
            "source_mechanics": {"published_section": published_text, "feature_id": feature_id},
        }
    if feature_id == "tianxia.tradition.spirit.dreamweaver.feature.unreality_bites_back":
        return {
            "action_type": "reaction",
            "activation": "Reaction",
            "range": "60 feet",
            "target": "the creature that succeeded on the triggering check or saving throw",
            "area": None,
            "duration": "Immediate; any Dream Thread created or refreshed follows its source duration",
            "trigger": "A creature within 60 feet succeeds on a check or a save made specifically to disbelieve, pierce, escape, suppress or end one of the owner's dream, illusion, emotional unreality or Dreamweaver effects.",
            "trigger_frequency": "once per triggering reaction",
            "save_or_check": "The creature makes a Wisdom saving throw.",
            "attack_roll": "none",
            "dc_basis": "your printed saving throw DC",
            "effect": {
                "failed_save": "3d10 Psychic damage, Resonance Marked by the owner and one ordinary Spiritual Pressure effect; optionally create or refresh a Dream Thread on it.",
                "successful_save": "Half damage; a Dream Thread may be created on the creature, and it still succeeds against the original effect.",
                "triggering_success": "The triggering success is never reversed by this feature alone.",
                "dream_thread": "A Dream Thread creates later access only according to its printed source rules.",
            },
            "success": "On a failed Wisdom save, resolve the complete printed Psychic, Resonance Mark, Spiritual Pressure, and optional Dream Thread results.",
            "failure": "On a successful Wisdom save, deal half damage and optionally create a Dream Thread; the triggering check or save remains successful.",
            "success_by_5": "none; the source has no success-by-5 band.",
            "failure_by_5": "none; the source has no failure-by-5 band.",
            "counterplay": "The target makes the printed Wisdom save and retains the triggering success; any Dream Thread or Resonance Mark remains subject to its own printed source rules.",
            "cleanup": "Resolve the immediate damage and Pressure result; any Dream Thread or Resonance Mark ends only under its printed source duration or removal rule.",
            "limits": [
                "The trigger must be a creature within 60 feet succeeding specifically against one of the listed dream, illusion, emotional unreality, or Dreamweaver effects.",
                "The feature never reverses the triggering success by itself.",
                "A successful save still succeeds against the original effect.",
                "Dream Thread creation or refresh is optional and follows its printed source rules.",
            ],
            "resource_name": "Resonance",
            "resource_cost": 2,
            "source_tags": ["damage", "dream", "illusion", "psychic", "reaction", "spirit", "thread"],
            "normalized_procedure": [
                "Use the Reaction only when a creature within 60 feet succeeds specifically against one of the listed dream, illusion, emotional unreality, or Dreamweaver effects.",
                "Spend 2 Resonance and have the triggering creature make one Wisdom saving throw.",
                "On a failed save, deal 3d10 Psychic damage, apply Resonance Marked by the owner and one ordinary Spiritual Pressure effect, and optionally create or refresh a Dream Thread.",
                "On a successful save, deal half damage and optionally create a Dream Thread; the creature still succeeds against the original effect.",
                "The feature never reverses the triggering success by itself, and any Dream Thread or Resonance Mark follows its own printed source rules.",
            ],
            "cross_references": [
                "authority/bible/03_paths_and_subpaths/03_spirit_awakening_traditions.md:60-78",
                "Unreality Bites Back",
                "Dream-Thread Passage",
                "Resonance Marked",
            ],
            "source_mechanics": {"published_section": published_text, "feature_id": feature_id},
        }
    if feature_id == "tianxia.subpath.qi.heaven_splitting_conceptual_severance.feature.divide_heaven_and_earth":
        relations = {
            "Division of Passage": {
                "blocked": "Creatures and objects cannot physically cross.",
                "resolution": "A creature that tries to cross makes a Strength or Charisma save: failure stops its movement in the nearest legal space; success crosses and takes 4d8 Force damage.",
            },
            "Division of Qi": {
                "blocked": "Cannot cross: cultivation techniques, Cultivation Point transfer, a Remote Technique Origin, Domain Armament control, active Qi tethers.",
                "override": "A technique of equal or higher Source CL may cross once its user succeeds on a Cultivation Check against the owner's save DC.",
            },
            "Division of Sight": {
                "blocked": "Cannot cross: vision, Truesight, visual divination and line-of-sight targeting.",
                "override": "Blindsight, Tremorsense or another sense crosses only while its physical medium stays connected around the division.",
            },
            "Division of Sound": {
                "blocked": "Cannot cross: sound-based communication, audible techniques, audible commands and sound.",
                "override": "Thunder damage crosses only when its Source Rule needs no sound transmission and its Source CL is equal or higher.",
            },
            "Division of Space": {
                "blocked": "Cannot cross: planar movement, summoning, pocket-space access, phasing, portals and teleportation.",
                "override": "Equal or higher Secret or spatial authority needs a Cultivation Check against the owner's save DC.",
            },
            "Division of Healing": {
                "blocked": "Cannot cross: restorative tethers, Cultivation Point restoration, condition removal, Temporary Hit Points and healing.",
                "override": "Self-healing on either side remains functional.",
            },
            "Division of Command": {
                "blocked": "Cannot cross: summoned-asset orders, possession control, Domain Armament commands, Formation control and companion commands.",
                "override": "Assets keep their last legal instruction or default behaviour.",
            },
            "Division of Cause and Effect": {
                "blocked": "An effect that starts on one side, hostile or beneficial, cannot affect a target on the other side, even when its projectile or visible manifestation crosses.",
                "override": "Equal or higher Source CL may contest with a Cultivation Check each activation; Secret, Karma, Fate, Samsara and conceptual effects contest normally.",
                "cost_increase": "Increase its Qi cost by 2.",
            },
        }
        return {
            "action_type": "action",
            "activation": "Action",
            "range": "90 feet",
            "target": "one conceptual division and one relation selected at activation",
            "area": "A plane up to 60 feet long, 30 feet high, and 1 inch thick",
            "duration": "1 minute; Concentration Required",
            "trigger": "on activation",
            "trigger_frequency": "once per activation",
            "save_or_check": "Strength or Charisma saving throw for Division of Passage; a Cultivation Check against your save DC for printed equal-or-higher-source overrides",
            "attack_roll": "none",
            "dc_basis": "your save DC",
            "effect": {
                "summary": "Create a visible or invisible conceptual division and choose one relation that cannot cross it.",
                "relations": relations,
                "move_the_division": "Move or rotate the plane up to 10 feet once on each of your turns, free; it cannot pass through a creature, and a creature in the new space picks the nearest legal side.",
                "severed_crossing": "A creature that crosses forcibly after a successful save gains 1 Severance Mark.",
            },
            "success": "The selected relation is unable to cross except through the printed save or Cultivation Check routes.",
            "failure": "The attempted crossing or effect is resolved by the selected relation's printed override route.",
            "success_by_5": "none",
            "failure_by_5": "none",
            "counterplay": "Succeed on the printed Strength or Charisma save, win the printed Cultivation Check, use equal-or-higher Secret or spatial authority, or break the required Concentration.",
            "cleanup": "The division ends when the 1-minute duration ends or Concentration is broken.",
            "limits": ["Choose one relation at activation.", "One division occupies the printed plane.", "Concentration Required."],
            "resource_name": "Qi",
            "resource_cost": 6,
            "source_tags": ["boundary", "conceptual", "crossing", "division", "domain"],
            "normalized_procedure": [
                "Create a visible or invisible conceptual division in the printed plane and choose exactly one relation that cannot cross it.",
                "Resolve Passage, Qi, Sight, Sound, Space, Healing, Command or Cause and Effect crossings only through that relation's printed blocked and override text.",
                "Move or rotate the plane up to 10 feet once on each of your turns without an action; it cannot pass through a creature.",
                "A creature in the new space picks the nearest legal side, and a creature that crosses forcibly after a successful save gains 1 Severance Mark.",
                "Cause and Effect increases its Qi cost by 2 and permits the printed equal-or-higher-Source-CL contest; conceptual effects contest normally.",
            ],
            "cross_references": [
                "authority/bible/03_paths_and_subpaths/02_qi_cultivation_subpaths.md:23501-23577",
                "Division of Passage",
                "Division of Qi",
                "Division of Sight",
                "Division of Sound",
                "Division of Space",
                "Division of Healing",
                "Division of Command",
                "Division of Cause and Effect",
                "Move the Division",
                "Severed Crossing",
            ],
            "source_mechanics": {"published_section": published_text, "feature_id": feature_id},
        }
    raise FoundryError(
        "CG1_IMMORTAL_ART_SOURCE_ADAPTER_UNSUPPORTED",
        "No complete source adapter is published for this Path feature.",
        details={"feature_id": feature_id},
        status_code=409,
    )


def _authenticated_immortal_feature_action(
    feature_id: str,
    published_text: str,
    factory_root: Path,
    exact_source: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Derive the complete feature adapter, including authenticated dependencies."""
    from character_creation.constructed_arts.sources import published_section

    adapter = _IMMORTAL_FEATURE_SOURCE_ADAPTERS[feature_id]
    source_dependencies: list[dict[str, Any]] = []
    if adapter.get("mark_source_id"):
        mark_path = exact_source.get("factory_source_path")
        mark_source = {
            "source_id": adapter["mark_source_id"],
            "path": mark_path,
            "anchor": f"line:{adapter['mark_line_start']}",
            "source_hash": adapter["source_file_sha256"],
            "factory_source_path": mark_path,
            "source_file_sha256": adapter["source_file_sha256"],
            "line_start": adapter["mark_line_start"],
            "line_end": adapter["mark_line_end"],
            "section_sha256": adapter["mark_section_sha256"],
        }
        mark_text = published_section(factory_root, mark_source)
        if not mark_text:
            raise FoundryError(
                "CG1_IMMORTAL_ART_SOURCE_DEPENDENCY_UNAVAILABLE",
                "The common Severance Mark definition for Divide cannot be authenticated from the Bible source.",
                details={"feature_id": feature_id, "source": mark_source},
                status_code=409,
            )
        source_dependencies.append({"purpose": "severance_mark_definition", **mark_source, "published_text": mark_text})
    if feature_id == "tianxia.tradition.spirit.dreamweaver.feature.unreality_bites_back":
        for purpose, start, end, section_hash in (
            ("dream_thread_definition", 19, 31, "2f9b49b3f50383614904b3a682c1b29f0f1dd46b6aa9382b8eb3993e62caf613"),
            ("dreamweaver_cultivation_boundary", 13, 13, "47fb0ea7bd720bc8f4f8499197655de222a099d85608c8d3b7df5f05574aff75"),
        ):
            dependency = {**exact_source, "source_id": "source.tianxia.tradition.spirit.dreamweaver." + purpose, "anchor": f"line:{start}", "line_start": start, "line_end": end, "section_sha256": section_hash}
            dependency_text = published_section(factory_root, dependency)
            if not dependency_text:
                raise FoundryError("CG1_IMMORTAL_ART_SOURCE_DEPENDENCY_UNAVAILABLE", "The selected Dreamweaver action requires its authenticated Thread definition and cultivation boundary.", details={"feature_id": feature_id, "source": dependency}, status_code=409)
            source_dependencies.append({"purpose": purpose, **dependency, "published_text": dependency_text})
    action = _immortal_feature_action(feature_id, published_text)
    if feature_id == "tianxia.tradition.spirit.dreamweaver.feature.unreality_bites_back":
        action["source_mechanics"]["dependencies"] = deepcopy(source_dependencies)
        action["limits"].extend([
            "Maintain at most PB Dream Threads, with only one of your Threads per creature; end one existing Thread when exceeding the maximum.",
            "A Thread is a spiritual state and does not reveal a hidden creature's exact location.",
            "Dreamweaver does not rewrite actual history, steal Fate's authority, permanently replace memory without explicit higher authority, or automatically affect mindless or dreamless entities.",
        ])
        action["cleanup"] += " A Dream Thread lasts for the scene, until dismissed, or until its attached Source is destroyed or leaves the plane. Dream-Confrontation during a Short or Long Rest requires at least 10 uninterrupted minutes of sleep, meditation, lucid-dream treatment, or spiritual care: the affected creature chooses a Wisdom or Charisma save against your Cultivation Save DC, once per rest unless a separate Source Rule grants another attempt. Ordinary sleep alone does not remove a Thread."
    return action, source_dependencies
