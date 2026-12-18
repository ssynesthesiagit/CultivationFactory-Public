"""Build the sealed Forged Technique authority from the pinned Bible.

Every number here is transcribed from the Bible's Forged Techniques rules
(Book 1, chapter 9: capacity, realm limits, base forms, augments,
drawbacks, research/cost/check).  The file is sealed with the same
canonical seal the Path feature statistic formulas use, so the constructor and
the Stage 2 compiler can refuse a drifted table.  Re-run this tool only when
the cited Bible passage changes; the seal makes any edit visible.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from app.core import sha256_json  # noqa: E402

BIBLE_CH09_REL = "authority/bible/01_cultivators_handbook/09_manuals_recorded_arts_and_forged_techniques.md"
BIBLE_CH09_SHA256 = hashlib.sha256((HERE / BIBLE_CH09_REL).read_bytes()).hexdigest()

CORE = {
    "source_id": "source.bible.cultivators_handbook_ch09",
    "path": BIBLE_CH09_REL,
    "source_hash": BIBLE_CH09_SHA256,
    "anchor": "section:Forged Techniques:lines:20-86",
}
PHB = {
    "source_id": "source.bible.cultivators_handbook_ch09_tables",
    "path": BIBLE_CH09_REL,
    "source_hash": BIBLE_CH09_SHA256,
    "anchor": "section:Step-by-Step Forging Formula:lines:39-86",
}


def _form(form_id, name, cp, complexity, use):
    return {"form_id": form_id, "display_name": name, "starting_cp": cp, "complexity": complexity, "use": use}


def _augment(aid, name, tier, complexity, cp, minimum_realm):
    return {"augment_id": aid, "display_name": name, "tier": tier, "complexity": complexity, "cp": cp, "minimum_realm": minimum_realm}


def _drawback(did, name, reduction, restriction):
    return {"drawback_id": did, "display_name": name, "cp_reduction": reduction, "restriction": restriction}


unsigned = {
    "schema_version": "TianxiaFoundry.ForgedTechniqueAuthority.v1",
    "pack_id": "tianxia.forged_technique_authority.r1",
    "authority_classification": "AUTHENTICATED_CANONICAL_SOURCE",
    "sources": {"core_rules": CORE, "phb_chapter_18": PHB},
    "access": {
        "rule_id": "tianxia.forging.access.r1",
        "minimum_cl": 5,
        "note": "Technique Forging normally becomes available at Foundation, CL 5. Mortal-Realm forging needs GM permission and is not a normal character option; the Factory never constructs it.",
    },
    "realm_complexity_limits": [
        {"realm": "Mortal", "cl_min": 1, "cl_max": 4, "maximum_complexity": 2, "exceptional_only": True},
        {"realm": "Foundation", "cl_min": 5, "cl_max": 9, "maximum_complexity": 4, "exceptional_only": False},
        {"realm": "Core Formation", "cl_min": 10, "cl_max": 14, "maximum_complexity": 6, "exceptional_only": False},
        {"realm": "Nascent Soul", "cl_min": 15, "cl_max": 19, "maximum_complexity": 8, "exceptional_only": False},
        {"realm": "Immortal", "cl_min": 20, "cl_max": 20, "maximum_complexity": 10, "exceptional_only": False},
    ],
    "recommended_maximum_aspects": [
        {"realm": "Mortal", "maximum_aspects": 1},
        {"realm": "Foundation", "maximum_aspects": 2},
        {"realm": "Core Formation", "maximum_aspects": 3},
        {"realm": "Nascent Soul", "maximum_aspects": 4},
        {"realm": "Immortal", "maximum_aspects": 4},
    ],
    "base_forms": [
        _form("strike", "Strike", 1, 1, "Weapon/unarmed attack; Primary Aspect Effect on hit"),
        _form("projection", "Projection", 1, 1, "Ranged Cultivation Attack (60 ft); Primary Effect on hit"),
        _form("movement", "Movement", 1, 1, "Move 30 ft without Opportunity Attacks + Primary Effect along path"),
        _form("burst", "Burst", 2, 2, "15-ft-radius sphere (60 ft range); enemies save"),
        _form("cone", "Cone", 2, 2, "15-ft cone from self; enemies save"),
        _form("line", "Line", 2, 2, "30-ft line from self; enemies save"),
        _form("ward", "Ward", 2, 2, "Self or ally within 30 ft; PB Temp HP + Resistance to the technique's damage types for 1 round"),
        _form("aura", "Aura", 3, 3, "10-ft aura moving with you (Conc, 1 min); hostile entry/turn-start save"),
        _form("zone", "Zone", 3, 3, "20-ft-radius zone (60 ft range, Conc, 1 min); hostile entry/turn-start save"),
        _form("counter", "Counter", 3, 3, "Reaction against a defined trigger"),
        _form("ritual", "Ritual", None, 1, "Non-combat or 10-minute preparation art"),
    ],
    "secondary_aspect_effect": {"complexity_per_additional_aspect": 1, "note": "may increase CP cost; the Factory adds no CP for a secondary effect"},
    "augments": [
        _augment("increased_damage", "Increased Damage", "basic", 1, 1, "Mortal"),
        _augment("extended_range", "Extended Range", "basic", 1, 1, "Mortal"),
        _augment("expanded_area", "Expanded Area", "basic", 1, 1, "Mortal"),
        _augment("additional_target", "Additional Target", "basic", 1, 1, "Mortal"),
        _augment("forced_movement", "Forced Movement", "basic", 1, 1, "Mortal"),
        _augment("minor_hindrance", "Minor Hindrance", "basic", 1, 1, "Mortal"),
        _augment("lingering_effect", "Lingering Effect", "basic", 1, 1, "Mortal"),
        _augment("mobility_rider", "Mobility Secondary Effect", "basic", 1, 1, "Mortal"),
        _augment("major_condition", "Major Condition", "advanced", 2, 2, "Foundation"),
        _augment("persistent_zone", "Persistent Zone", "advanced", 2, 2, "Foundation"),
        _augment("ignore_resistance", "Ignore Resistance", "advanced", 2, 2, "Core Formation"),
        _augment("reaction_activation", "Reaction Activation", "advanced", 2, 2, "Core Formation"),
        _augment("bonus_action_activation", "Bonus-Action Activation", "advanced", 2, 3, "Core Formation"),
        _augment("severe_hindrance", "Severe Hindrance", "advanced", 2, 2, "Core Formation"),
        _augment("domain_effect", "Domain Effect", "advanced", 3, 3, "Nascent Soul"),
        _augment("conceptual_effect", "Conceptual Effect", "advanced", 3, 4, "Nascent Soul"),
    ],
    "augment_rules": {
        "hostile_conditions_require_saves": "Hostile conditions require saving throws against the Cultivation Save DC.",
        "repeat_saves": "Conditions lasting longer than one round normally allow repeat saves at the end of the affected creature's turns.",
        "action_economy": "Action-economy upgrades are expensive, usually require Core Formation or higher, and require GM approval.",
    },
    "drawbacks": [
        _drawback("concentration", "Concentration", 1, "requires Concentration"),
        _drawback("preparation", "Preparation", 1, "requires preparation before use"),
        _drawback("long_invocation", "Long Invocation", 1, "requires a long invocation"),
        _drawback("self_damage", "Self-Damage", 1, "damages the user"),
        _drawback("restricted_environment", "Restricted Environment", 1, "usable only in a named environment"),
        _drawback("material_focus", "Material Focus", 1, "requires a carried material focus"),
        _drawback("once_per_short_rest", "Once per Short Rest", 1, "usable once per Short Rest"),
        _drawback("backlash", "Backlash", 1, "a concrete failure trigger (miss by 5+ or countered) causes a defined consequence"),
        _drawback("once_per_long_rest", "Once per Long Rest", 2, "usable once per Long Rest"),
        _drawback("exhausting", "Exhausting", 2, "gives 1 level of Exhaustion after the technique resolves"),
        _drawback("backlash", "Backlash", 1, "a defined trigger causes a defined consequence"),
    ],
    "drawback_rules": {
        "reduce_cp_not_complexity": True,
        "minimum_final_cp": 1,
        "maximum_reduction": "pb",
        "reject_meaningless": "Reject Drawbacks that do not meaningfully restrict the technique.",
    },
    "backlash": {
        "default_triggers": [
            "user fails the technique's attack roll or check by 5 or more",
            "technique is countered, interrupted, or disrupted",
        ],
        "default_effects": [
            "lose 1 CP after the technique resolves",
            "take damage equal to Complexity + PB",
            "lose the technique for 1 round",
        ],
        "not_exhaustion_by_default": True,
    },
    "hard_limits": [
        "generate or multiply CP",
        "grant extra full turns",
        "impose hostile conditions without a save",
        "bypass prerequisites",
        "replace talents the character does not know",
    ],
    "forging_check": {
        "rule_id": "tianxia.forging.check.r1",
        "dc_formula": "10 + final Complexity + number of Aspects used",
        "dc": {"base": 10, "per_complexity": 1, "per_aspect": 1},
        "research_days": {"per_complexity": 3, "minimum": 3},
        "material_cost_gp": {"per_complexity_squared": 100},
        "check": "Cultivation Check: d20 + Proficiency Bonus + the key ability modifier of the Path powering the feature",
    },
    "known_limit": {"rule_id": "tianxia.forging.known_limit.r1", "maximum_known": "pb", "recorded_arts_count": False},
    "no_retraining": "A Forged Technique occupies its slot permanently unless a specific rule or quest allows you to seal, transform, or replace it.",
    "evolution_states": ["base", "evolved", "unstable", "sealed", "suppressed", "transformed"],
    "record_fields": [
        "name", "owner", "cl_and_realm_at_creation", "base_form", "primary_aspect_effect", "secondary_aspect_effects",
        "augments", "drawbacks", "action_type", "cp_cost", "target_range_area", "attack_save_check", "effect",
        "duration", "limits", "complexity", "aspects_used", "technique_forging_dc", "research_time", "material_cost", "source_notes",
    ],
}
sealed = dict(unsigned)
sealed["seal_sha256"] = sha256_json(unsigned)
out = HERE / "authority" / "Tianxia_Forged_Technique_Authority_R1.json"
out.write_text(json.dumps(sealed, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
print(out, sealed["seal_sha256"])
