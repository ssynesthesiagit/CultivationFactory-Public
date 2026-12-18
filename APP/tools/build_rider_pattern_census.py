"""Census every unresolved rider location without changing a combat record.

Classification is deliberately broader than conversion admission. A keyword is
never evidence that its trigger, recipient, choice, duration or exception works.
The conversion tool independently checks complete source and typed-tree context.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from factory_authoring.rider_pattern_overlay import typing_digest

from factory_authoring.rider_coverage import rider_locations  # noqa: E402

REPORT = APP.parent / "docs/plans/RIDER_PATTERN_CENSUS.md"
AUTHORITY = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
SUPPLEMENT = APP / "authority/typed_mechanics/general_rider_patterns.json"


@dataclass(frozen=True)
class Pattern:
    key: str
    name: str
    expression: str
    seam: str
    relevance: str = "Combat or mixed; retain every qualifier"
    atomic: bool = False


# Order matters: narrow complete shapes precede overlapping subjects. This is a
# deterministic work queue, not a semantic parser and not a conversion allowlist.
PATTERNS = (
    Pattern("fixed_skill_expertise", "Named skill Expertise", r"^(?:you )?gain expertise in (?:(?:strength|dexterity|constitution|intelligence|wisdom|charisma) \()?(?:acrobatics|animal handling|arcana|athletics|deception|history|insight|intimidation|investigation|medicine|nature|perception|performance|persuasion|religion|sleight of hand|stealth|survival)\)?\.?$",
            "Skill proficiency / check-bonus compilation; exact skill and existing proficiency must survive character compilation and reload.", atomic=True),
    Pattern("fixed_flight_hover", "Fixed Fly Speed and Hover", r"^(?:(?:blocked: flight/altitude\s*[-–—:]*\s*)|(?:you gain a |gain |a |the ))?(?:fly(?: speed)?(?: of)? \d+ feet(?: and can| and| with|,)? hover|fly \d+ feet, hover)(?:\.?| \((?:blocked: flight/altitude|the GM.s|the (?:flat )?table [^()]*)\)\.?|: the table has no flight \(it runs as \+\d+ feet of Speed\)\.)$",
            "flight movement_modes and Hover; strip no other rule, preserve activation duration, and never add flight feet to walking Speed.", atomic=True),
    Pattern("repeat_save_end_turn", "End-of-turn repeat saving throw", r"^(?:(?:at the end of each of (?:its|the target.s) turns,? (?:the affected creature|the target|the creature|it))|(?:(?:the creature|the target|a target|it) repeats? (?:the )?sav(?:ing throw|e) at the end of each of its turns)|(?:repeats? the saving throw at the end of each turn)).*success\.?$",
            "typed_structure.mark_repeat_saves / typed_executor repeat-save condition metadata; tie the original save and its ending effect together.", atomic=True),
    Pattern("movement_no_opportunity_attacks", "Already-typed movement without Opportunity Attacks", r"^this movement does not provoke opportunity attacks(?: from (?:the triggering creature|the target of the (?:maneuver|overrun)))?\.?$",
            "rider_step / movement grants; exemption scope must be all creatures or exactly the printed source/target, never widened.", atomic=True),
    Pattern("recipient_rate_limit", "Per-recipient turn or round limit", r"^a creature (?:takes this damage only once per (?:turn|round)|(?:can|may) (?:be affected by your|provoke|receive this extra damage)[^.;]* (?:only )?once per (?:turn|round))\.?$",
            "Persistent recipient/source use receipt beside the qualifying effect or trigger; round and turn identities are distinct.", atomic=True),
    Pattern("header_prerequisite", "Prerequisite header", r"^prerequisite(?:s)?:",
            "Catalog acquisition prerequisites; header removal alone is bookkeeping, not a new combat handler.", "Character building / bookkeeping"),
    Pattern("header_cost", "Cost or resource header", r"^(?:cost|additional cost|maintenance(?: cost)?):",
            "Compiled cost / spend_resource / alternative-cost choice; check payment timing and existing alternatives."),
    Pattern("header_limit", "Use-limit header", r"^(?:use limit|limit):",
            "Compiled use_limit / reaction once-group; rest or scene history must not be replaced by a per-fight reset."),
    Pattern("header_range_target", "Range, target or area header", r"^(?:range|target(?:s)?|area|reach):",
            "Compiler target/range/area data plus target_eligibility; a printed header may still contain an unsupported recipient choice."),
    Pattern("header_duration", "Duration or Concentration header", r"^(?:duration|concentration):",
            "effect_durations / effect_expiry / concentration; duration metadata alone does not prove that a continuing effect runs."),
    Pattern("header_activation", "Activation, trigger or requirement header", r"^(?:action type|timing detail|trigger|requirement(?:s)?|activation):",
            "Compiler activation and reaction trigger; candidate_allowed / target_eligibility for structured requirements."),
    Pattern("header_downtime", "Preparation time, rarity or other noncombat header", r"^(?:time|casting time|rarity|crafting time|preparation|refinement time|ritual time|classification):",
            "Authoring/catalog metadata or downtime workflow; no combat effect should be invented.", "Narrative / preparation / bookkeeping"),
    Pattern("branch_labels", "Menu or outcome label without a rule", r"^(?:choose (?:one|two)(?:[^.:]*)?|(?:failed|successful) save: (?:choose one|no (?:additional )?effect)|(?:hit|miss|effect|benefit|success|failure))[:.;]?$",
            "options and save/attack branches; verify the matching complete choice before removing a label."),
    Pattern("multi_ability_block", "Whole printed block or several named abilities", r"\n(?:#{2,6}|(?:prerequisite|action type|cost|duration|range):)",
            "Explicit split/options/trigger topology first; no single generic effect can claim the whole block."),
    Pattern("cl_scaling", "Cultivation-level, Realm or numeric scaling", r"\b(?:cl \d+|cultivation level|at (?:foundation|core formation|nascent soul|mortal)(?: realm)?|\d+-\d+: \d+d\d+|\d+d\d+|\d+\s*[×x]\s*pb)\b",
            "apply_cl_scaling and typed formula fields; the intended damage, target-count, range or duration field must be identified before applying a table."),
    Pattern("unresolved_engine_note", "Recorded multi-rule or implementation gap", r"^(?:not automated(?: as a modifier)?|not separately enforced|continuous area benefits|the table does not|this table does not|blocked: declaration|gm-run: turn-start)",
            "Recheck the named current hook; several historical notes predate today's seams. Needs lock work only if no permitted extension can supply the missing event.", "Combat / implementation gap; never infer resolved from the old note"),
    Pattern("repeat_save_other", "Conditional, immediate or limited repeat save", r"\b(?:repeat(?:ed|s)? (?:one |the |a |its |an? )?(?:[a-z]+ )?(?:saving throw|save)|repeat-save)\b",
            "repeat-save metadata / immediate repeat_save / save_trigger_riders; Source CL, actor choice, cadence and release consequences need explicit data."),
    Pattern("anatomy_and_creature_kind", "Anatomy, creature-kind or physiological qualification", r"\b(?:anatomy|anatomical|creature types?|without (?:a (?:meaningful|vulnerable|recognizable) |recognizable )?(?:body|bodies|limb|face|eyes|chest|mouth)|(?:not|no) (?:need to|rely on) (?:breathe|sight)|breath-dependent|creatures? that do(?:es)? not (?:breathe|need to breathe|rely on sight)|physical wings)\b",
            "Structured creature traits + target_eligibility/save_mode/condition_immune; absent anatomy evidence is not permission to affect the creature."),
    Pattern("authority_exceptions", "Higher authority, artifact or Secret exception", r"\b(?:secret(?: inheritances?| technique)?|artifact(?:-backed)?|higher[- ](?:realm|cl|source)|source cl|lower[- ](?:cl|realm)|equal[- ](?:cl|source)|superior (?:authority|technique)|stronger than your realm)\b",
            "source_authority comparison at the actual effect; narrative superiority and whole-system erasure stay unresolved when provenance is absent."),
    Pattern("flight_fall_climb_swim", "Qualified flight, falling, climbing, swimming or jumping", r"\b(?:fly|flight|flying|hover|altitude|climb|climbing|swim|swimming|burrow|jump|jumping|falling|airborne|vertical|water surface|ceilings?)\b",
            "flight / posture / movement modes and fall resolution; support, origin, end position, surface and conditional qualifications remain mandatory."),
    Pattern("space_and_phasing", "Passing through creatures, terrain or planar boundaries", r"\b(?:incorporeal|phase|phasing|planar|plane|teleport|teleportation|dimensional|pass through|move through|moving through|exchange (?:spaces|positions)|swap (?:spaces|positions)|opening.{0,20}inch)\b",
            "movement traversal / teleport legality / spatial conditions; no passage through sealed barriers, invalid destinations or occupied end squares is inferred."),
    Pattern("objects_materials", "Objects, equipment, material or structural interaction", r"\b(?:objects?|artifacts?|structures?|barriers?|walls?|doors?|items?|equipment|weapons? (?:held|worn|drawn)|shields?|draw or stow|held item|armor|wood|stone|mineral|metal|terrain sections?|damage threshold|anchors?|disarm(?:ing)?|draw(?:ing)?|wield(?:ing)?)\b",
            "docket_objects / docket_walls / equipment hooks where the actual target exists; material identity, inventory and noncombat manipulation need their own data."),
    Pattern("summons_companions", "Summon, companion, vessel or servant operation", r"\b(?:summon(?:ed|s)?|companion|servant|mount(?:ed)?|tame(?:d)?|puppet|vessel|beast allies|beast ally|spirit fragment|soul fragment|formation node|domain armament|floating (?:saber|bow|banner))\b",
            "summons lifecycle / entity-owned actions / command hooks; never apply a separate entity's movement or defenses to its caster."),
    Pattern("senses_information", "Senses, concealment, perception or information", r"\b(?:sight|see|seen|hear|hearing|heard|visible|visibility|invisible|invisibility|hidden|hid(?:e|ing)|conceal(?:s|ment)?|blindsight|darkvision|tremorsense|truesight|light|darkness|obscured|perception|perceiv(?:e|es)|detect(?:s)?|reveal(?:s)?|learn (?:one|two|three|its|the|whether)|know (?:the|its|whether)|direction|disguises?|illusions?|scent|smell|sense|senses|information|identify|question|fact|facts|sound|voice|verbal|silent|communication)\b",
            "typed_conditions / visibility / sense and skill queries; information requires an observer-scoped channel and grounded world data."),
    Pattern("proficiency_acquisition", "Proficiency, skill, talent or package acquisition", r"\b(?:proficien(?:cy|t)|expertise|learn|gain (?:one|the|an?|that) (?:[a-z -]+ )?(?:talent|package|practice|ability)|choose (?:one|two|an?) (?:[a-z -]+ )?(?:talent|skill|proficiency|package)|you gain its features|purchase|take this talent)\b",
            "Character compiler and catalog acquisition choices; in-combat temporary gains need source-owned expiry too.", "Character building, checks, or mixed combat"),
    Pattern("rests_downtime_rituals", "Rest, downtime, ritual or persistent world procedure", r"\b(?:rest|rests|downtime|ritual|rite|cultivation session|hour|hours|days?|weeks?|months?|years?|season|training|craft|refine|refinement|lot|lots|duty|duties|sect check|strategic|supplies|ingredients|standing|institution|rank|bureaucratic|department|disciple|juniors|workers|overland|travel pace|project)\b",
            "Campaign/preparation state; persistent counters and world consequences cannot be approximated as new-fight resets.", "Narrative / preparation or mixed combat persistence"),
    Pattern("marks_resource_lifecycle", "Mark or named-resource lifecycle", r"\b(?:marks?|tokens?|charges?|resonance|momentum|tension|pulse|cinder|remnant|essence|debt|merit|heat|imprint|satiety|impurity|bite limit|removes?|replace|refresh|maximum|max \d|capacity|stack)\b",
            "mark / spend_mark / gain_resource / source-owned condition lifecycle; maximum, uniqueness, earliest-spend and expiration are separate invariants."),
    Pattern("resource_cost_recovery", "Resource payment, alternative cost, discount or recovery", r"\b(?:qi|stamina|cultivation points?|cp|martial focus|costs?|spend|expend|refund|regain|restore|pay|payment)\b",
            "spend_resource / gain_resource / alternative_costs and post-resolution payment receipts; retain optionality, qualifying trigger and cap."),
    Pattern("roll_modes_bonuses", "Roll Advantage, Disadvantage, bonus, penalty or reroll", r"\b(?:advantage|disadvantage|reroll|re-roll|bonus|penalty|penalties|roll(?:s|ed)?|d20|saving throws?|save|save dc|check|(?:key |ability )modifier|cover)\b",
            "typed_save_modifiers / skill checks / attack modifiers / expose / next_attack_ac / next_attack_damage; one-use scope, timing and source must be explicit."),
    Pattern("movement_qualifiers", "Movement distance, route, opportunity or positioning", r"\b(?:mov(?:e|es|ing|ement)|speed|opportunity attacks?|position|space|spaces|foot|feet|reach|adjacent|route|displacement|push|pull|pushed|pulled|drag|terrain|size|range)\b",
            "movement / rider_step / forced_movement / movement_allowed hooks; distinguish granted allowance, voluntary movement, forced movement and source-scoped exemptions."),
    Pattern("damage_defense_healing", "Damage, defenses, healing or Temporary Hit Points", r"\b(?:damage|resistan(?:t|ce)|immun(?:e|ity)|heal|healing|hit points?|temporary hp| hp|reduce|reduction|ac|critical|hit dice|damage dice)\b",
            "damage_packet / typed defenses / resistance_next / heal / temporary_hp; damage type, packet timing, attribution and non-stacking rules stay attached."),
    Pattern("conditions_control", "Condition, action denial, suppression or effect removal", r"\b(?:condition|prone|grappl(?:e|ed)|restrain(?:ed)?|frightened|charmed|poisoned|exhaustion|stunned|paralyzed|silenced|reaction|action|suppress|suppression|end|ends|remove|cancel|negate|redirect)\b",
            "typed_conditions / denial / effect lifecycle / reaction hooks; cancellation or redirection needs the relevant pre-resolution event (needs lock work if no extension seam exists)."),
    Pattern("attack_delivery", "Attack, maneuver or technique delivery", r"\b(?:attacks?|strikes?|shove|overrun|maneuver|counterstrike|attack type|cultivation attack|weapon|unarmed|technique|triggering effect|activation resolves)\b",
            "attack/save/contest typed trees and weapon_delivery; preserve action replacement, timing, target and hit/miss branches."),
    Pattern("duration_or_cadence", "Duration, recurrence or use cadence", r"\b(?:turn|round|duration|until|once|twice|time|minutes?|concentration|expires|expire|use limit)\b",
            "effect_durations / effect_expiry / once_group / persistent source-and-recipient receipts; round, actor turn and combat are not interchangeable."),
    Pattern("choice_and_eligibility", "Choice, conditional eligibility or unresolved application", r"\b(?:choose|choice|option|if|unless|only|must|cannot|does not|can not|when|while|whenever|may|appropriate|eligible|requires?|applies|apply|qualifying|instead|willing|hostile|ally|allies|selected|mode|modes)\b",
            "options / modifier / candidate_allowed / target_eligibility; a descriptive condition is not executable data. Multi-rule rows require decomposition and review."),
    Pattern("narrative_description", "Narrative description or semantic boundary", r"\b(?:forbidden|orthodox|sect|describe|description|represents|narrative|story|symbolic|communicat|belief|memory|memories|name|identity|soul|political|lawful|consent|world|cosmetic|flavor|intent|spiritual)\b",
            "GM/world narrative, unless a specific combat consequence is printed; retain world limits and consent rather than invent executable effects.", "Narrative or mixed; no blanket removal"),
    Pattern("bespoke_residual", "Unclassified exact text requiring source review", r"(?s).*",
            "No inferred handler. Read the complete owner source and typed tree; this explicit residual queue prevents silent omission.", "Undetermined; retained for source review"),
)
PATTERN_BY_ID = {pattern.key: pattern for pattern in PATTERNS}
COMPILED = [(pattern, re.compile(pattern.expression, re.I)) for pattern in PATTERNS]


def classify(text: str) -> str:
    # Markdown punctuation is irrelevant to clustering; the verbatim payload is
    # kept separately and is never edited or split for conversion by this tool.
    normalized = text.strip().replace("**", "").replace("`", "")
    for pattern, expression in COMPILED:
        if expression.search(normalized):
            return pattern.key
    raise AssertionError("The explicit residual cluster must cover every entry")


def aspect_name(authority: dict, mechanic: dict) -> str:
    aspect_id = mechanic.get("aspect_id")
    if aspect_id:
        return authority.get("aspect_names", {}).get(aspect_id, aspect_id)
    return f"Non-Aspect ({mechanic.get('kind') or 'unknown'})"


def counts(authority: dict) -> Counter:
    return Counter(record.get("coverage") for record in authority["mechanics"].values())


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def analyze(authority: dict, after: dict | None = None, supplement: dict | None = None) -> dict:
    if after is not None:
        if set(authority["mechanics"]) != set(after["mechanics"]):
            raise ValueError("Baseline and after authority contain different mechanic IDs; rebuild both before comparing")
        changed_sources = [key for key, record in authority["mechanics"].items()
                           if record.get("source", {}).get("text_sha256")
                           != after["mechanics"][key].get("source", {}).get("text_sha256")]
        if changed_sources:
            raise ValueError("Baseline and after authority contain different printed text; rebuild both before comparing")
    entries, full_exceptions, empty_records = [], [], []
    mechanic_patterns: dict[str, set[str]] = defaultdict(set)
    for mechanic_id, mechanic in sorted(authority["mechanics"].items()):
        locations = list(rider_locations(mechanic))
        if mechanic.get("coverage") == "FULL":
            full_exceptions.extend({"mechanic_id": mechanic_id, "pointer": pointer, "text": value, "kind": kind}
                                   for pointer, value, kind in locations)
            continue
        if not locations:
            empty_records.append(mechanic_id)
        for pointer, value, kind in locations:
            pattern = classify(value)
            mechanic_patterns[mechanic_id].add(pattern)
            entries.append({"mechanic_id": mechanic_id, "pointer": pointer, "kind": kind, "text": value,
                            "pattern": pattern, "aspect": aspect_name(authority, mechanic),
                            "baseline_coverage": mechanic.get("coverage"),
                            "text_sha256": mechanic.get("source", {}).get("text_sha256")})
    clusters = []
    actual_new_full = set()
    if after is not None:
        actual_new_full = {key for key, record in authority["mechanics"].items() if record.get("coverage") != "FULL"
                           and after["mechanics"].get(key, {}).get("coverage") == "FULL"}
    admitted_matches, rejected_supplement_rows = [], []
    admitted_patterns: dict[str, set[str]] = defaultdict(set)
    if supplement is not None:
        if supplement.get("schema") != "TianxiaFoundry.GeneralRiderPatterns.v1":
            raise ValueError("Unrecognized general rider supplement")
        for key, row in sorted(supplement.get("mechanics", {}).items()):
            before_record = authority["mechanics"].get(key)
            after_record = after["mechanics"].get(key) if after is not None else None
            if before_record is None or row.get("text_sha256") != before_record.get("source", {}).get("text_sha256"):
                reason = "unknown mechanic or stale printed text"
            elif row.get("input_sha256") != typing_digest(before_record):
                reason = "baseline typing changed"
            elif after_record is None or row.get("output_sha256") != typing_digest(after_record):
                reason = "generated after record does not match the admitted output"
            else:
                reason = ""
            if reason:
                rejected_supplement_rows.append({"mechanic_id": key, "reason": reason})
                continue
            for match in row.get("matches", []):
                pattern = match.get("pattern")
                if pattern not in PATTERN_BY_ID:
                    raise ValueError(f"Unrecognized conversion pattern: {pattern}")
                admitted_patterns[key].add(pattern)
                admitted_matches.append({**match, "mechanic_id": key,
                                         "behavior": match.get("behavior") or "unspecified",
                                         "aspect": aspect_name(authority, before_record)})
    for pattern in PATTERNS:
        members = [entry for entry in entries if entry["pattern"] == pattern.key]
        if not members:
            continue
        mechanics = sorted({entry["mechanic_id"] for entry in members})
        single_pattern = sorted(key for key in mechanics if mechanic_patterns[key] == {pattern.key})
        examples, used_ids = [], set()
        for entry in members:
            if entry["mechanic_id"] not in used_ids:
                examples.append(entry)
                used_ids.add(entry["mechanic_id"])
            if len(examples) == 3:
                break
        if len(examples) < min(3, len(members)):
            examples.extend(entry for entry in members if entry not in examples)
            examples = examples[:3]
        clusters.append({"id": pattern.key, "name": pattern.name, "entries": len(members),
                         "top_level_entries": sum(entry["kind"] == "top_level" for entry in members),
                         "mechanics": len(mechanics), "single_pattern_ceiling": len(single_pattern),
                         "single_pattern_mechanics": single_pattern,
                         "realized_full_gain": sum(key in actual_new_full and patterns == {pattern.key}
                                                   for key, patterns in admitted_patterns.items()) if supplement is not None
                                                   else len(set(single_pattern) & actual_new_full),
                         "aspects": sorted({entry["aspect"] for entry in members}), "seam": pattern.seam,
                         "relevance": pattern.relevance, "atomic": pattern.atomic, "examples": examples})
    # The requested ranking uses complete mechanics, never raw string frequency.
    clusters.sort(key=lambda row: (-row["single_pattern_ceiling"], -row["mechanics"], row["id"]))
    if sum(row["entries"] for row in clusters) != len(entries):
        raise AssertionError("Every unresolved location must belong to exactly one cluster")
    all_one = {key for key, patterns in (admitted_patterns if supplement is not None else mechanic_patterns).items() if len(patterns) == 1}
    conversion_summary = []
    for pattern in PATTERNS:
        matches = [row for row in admitted_matches if row["pattern"] == pattern.key]
        if not matches:
            continue
        conversion_summary.append({"pattern": pattern.key, "name": pattern.name, "matches": len(matches),
                                   "mechanics": len({row["mechanic_id"] for row in matches}),
                                   "new_full": sorted(key for key, patterns in admitted_patterns.items()
                                                      if key in actual_new_full and patterns == {pattern.key}),
                                   "behavior_counts": dict(Counter(row["behavior"] for row in matches)),
                                   "aspects": sorted({row["aspect"] for row in matches}),
                                   "engine_seams": sorted({row.get("engine_seam") or "See conversion receipt" for row in matches})})
    conversion_summary.sort(key=lambda row: (-len(row["new_full"]), -row["mechanics"], row["pattern"]))
    return {"schema": "CultivationFactory.RiderPatternCensus.v1", "baseline_counts": dict(counts(authority)),
            "after_counts": dict(counts(after)) if after is not None else None,
            "mechanics": len(authority["mechanics"]), "entries": entries, "clusters": clusters,
            "full_with_rider_locations": full_exceptions, "nonfull_without_rider_locations": empty_records,
            "new_full_mechanics": sorted(actual_new_full),
            "multi_pattern_new_full": sorted(actual_new_full - all_one),
            "admitted_matches": admitted_matches, "conversion_summary": conversion_summary,
            "rejected_supplement_rows": rejected_supplement_rows,
            "baseline_digest": digest(authority)}


def _totals(value: dict) -> str:
    return f"FULL {value.get('FULL', 0)}, CORE {value.get('CORE_WITH_RIDERS', 0)}, RIDERS {value.get('RIDERS_ONLY', 0)}"


def render(result: dict) -> str:
    entries, clusters = result["entries"], result["clusters"]
    top = [entry for entry in entries if entry["kind"] == "top_level"]
    hidden = result["full_with_rider_locations"]
    lines = ["# Rider pattern census", "", "Job **P20261005-11** — deterministic cross-Aspect census.", "",
             "## Scope and counting", "",
             f"Baseline: **{result['mechanics']:,} mechanics; {_totals(result['baseline_counts'])}.**",
             f"The CORE/RIDERS records contain **{len(top):,} top-level rider entries** and **{len(entries) - len(top):,} additional nested rider locations**.",
             f"There are **{len({entry['text'] for entry in top}):,} distinct top-level strings**; duplicates still count once at every real location.",
             f"All **{len(entries):,} unresolved locations** receive exactly one primary cluster below. No unmatched text is discarded.",
             "", "A *rider entry* is one string in a `riders` array, or one nested effect with `type: rider`. "
             "It is not necessarily one sentence: a stored entry can contain a compound rule or an entire printed ability. "
             "The conversion boundary is the complete stored rule and its typed-tree context, never an isolated keyword or convenient clause.",
             "", "Aspect lists retain the non-Aspect Foundation, Path, Subpath and Tradition records explicitly; they are not silently attributed to an Aspect.",
             "", "## Ranking and admission", "",
             "The table is ranked by **single-cluster FULL ceiling**, not line frequency. This ceiling counts mechanics whose *every enumerated unresolved location* "
             "belongs to that cluster. It is an optimistic work-planning ceiling, **not a promise that one handler can finish a compound rule**. "
             "It also does not prove that previously typed effects execute correctly. The large topic and compound clusters need narrower rules and source review before implementation.",
             "", "The five bounded behavior shapes selected for independent exact-text and typed-tree admission are fixed flight/Hover, named skill Expertise, "
             "end-of-turn repeated saves, movement without Opportunity Attacks, and per-recipient turn/round limits. "
             "They reuse general hooks; an unavailable trigger, unresolved choice, missing source qualification or mixed clause remains a rider. "
             "Header-only cleanups are reported separately and never represented as newly automated combat behavior. "
             "In particular, a zone's existing per-recipient turn gate can justify retiring a duplicate cadence reminder; "
             "that is verified coverage of an existing behavior, not newly added damage prevention.", "",
             "### Why the five largest topic clusters remain a work queue", "",
             "The first five rows by FULL ceiling group subjects, not five shared executable rules. "
             "For example, every unresolved line of a mechanic can mention an object while separately requiring inventory selection, "
             "a material check, a weight limit and a destruction exception. Its inclusion in the same cluster does not make those rules one handler. "
             "Treating these ceilings as immediately attainable FULL gains would erase unsupported clauses. "
             "This pass therefore implements five narrow reusable shapes with complete-entry admission and preserves the broader work below.", "",
             "| Higher-ceiling topic | Why one handler cannot complete the cluster | Preserved scopes and required seams |",
             "|---|---|---|",
             "| Objects, equipment, materials and structures | Inventory changes, map-object targeting, material transformations and structural damage are different operations. Some rows also contain noncombat creation or repair. | Keep held/worn ownership, material, size/weight, duration and superior-source exceptions. `docket_objects`, `docket_walls` and equipment hooks need a represented target and the specific operation; an absent inventory or world object cannot be inferred. |",
             "| Senses, concealment and information | A visibility modifier, an observer's detection roll and disclosure of a hidden fact require different state and recipients. | Keep observer, range, line of sight, sensory modality, concealment and source-authority qualifiers. Visibility/sense hooks handle represented combat state; world information needs grounded data and an observer-scoped disclosure channel. |",
             "| Roll modes, bonuses and rerolls | Similar words apply to attacks, named saves, checks, selected rolls, incoming or outgoing events, and optional paid rerolls. | Keep the exact qualifying roll, beneficiary, trigger, DC/ability, expiration, payment and one-use consumption. Save/check/attack hooks must run at that event; cancellation or retargeting without a permitted pre-resolution seam remains **needs lock work**. |",
             "| Movement, route and positioning | Granted movement, forced movement, teleportation, traversal and changes to ordinary Speed have different timing and legality. | Keep actor ownership, successful-hit/save dependencies, path visibility, distance formula, size limits, legal destination and the exact creatures exempted from Opportunity Attacks. `rider_step`, granted/forced paths and movement-eligibility hooks must preserve those scopes. |",
             "| Marks and named-resource lifecycle | Acquiring, spending, transferring, refreshing and replacing a mark are distinct transitions, often sharing a printed paragraph. | Keep source/recipient identity, maxima, non-stacking rules, spend order, optionality, cadence and expiry. Mark/resource and condition-lifecycle hooks need those explicit transitions; rest or campaign persistence cannot be replaced with a combat reset. |", ""]
    if result["after_counts"] is not None:
        lines += [f"After the generated supplement: **{_totals(result['after_counts'])}.** "
                  f"New reported FULL mechanics: **{len(result['new_full_mechanics'])}**. "
                  f"Of these, **{len(result['multi_pattern_new_full'])}** require more than one census pattern (or had no enumerated rider location).", ""]
    if result["conversion_summary"]:
        lines += ["### Verified conversion admissions", "",
                  "These are **admitted complete-entry conversions**, checked against both baseline-input and generated-output fingerprints. "
                  "The ranking here is actual reported FULL gain per implemented pattern. Behavioral gains and verified restatements are recorded separately.", "",
                  "| Implemented pattern | Admitted rider entries | Mechanics | New reported FULL | Behavior classification |",
                  "|---|---:|---:|---:|---|"]
        for row in result["conversion_summary"]:
            labels = "; ".join(f"{key.replace('_', ' ')}: {value}" for key, value in sorted(row["behavior_counts"].items()))
            lines.append(f"| {row['name']} | {row['matches']} | {row['mechanics']} | {len(row['new_full'])} | {labels} |")
        lines += ["", "A converted rule can remain CORE because another rule in the same ability is unresolved. "
                  "The counts above are not inflated by counting each matching keyword, effect branch or source occurrence separately.", ""]
        lines += ["**Expertise input limit:** the compiler applies the grant when the skill's prior proficiency component is known "
                  "(or the skill has no pre-existing row). Normal owner-sheet exports retain that rank. For an older, imported or handwritten numeric skill total with no explicit proficiency rank, "
                  "it preserves that total and emits a diagnostic; it does not guess whether Expertise is already included. "
                  "Such an unknown-rank imported skill is **not claimed as automated**, even when the ability record's structural coverage is FULL.", ""]
        lines += ["**Cadence scope exclusions:** `tianxia.talent.magma.sea_of_molten_heaven` retains “A creature takes damage from Sea of Molten Heaven only once per turn.” "
                  "Its ongoing Burning has a later damage checkpoint outside the zone-entry/start counter, so checking the zone counter alone cannot certify the ability-wide rule. "
                  "`tianxia.talent.magma.court_of_the_living_volcano_domain` retains “A creature is affected only once per turn.” "
                  "Its ongoing Burning and unresolved choose-two/choose-one branches likewise exceed a single zone-trigger restatement. "
                  "Neither is admitted; a shared limit would need the appropriate source/recipient scope across every relevant immediate and later effect, "
                  "with the printed choices represented first. Keeping these riders visible does not claim those pre-existing behaviors are correct.", ""]
        if result["new_full_mechanics"]:
            lines += ["**New reported FULL mechanic IDs:**", "", *[f"- `{key}`" for key in result["new_full_mechanics"]], ""]
        for row in result["conversion_summary"]:
            lines += [f"**{row['name']} admission:** " + "; ".join(row["aspects"]) + ". "
                      + "Runtime/authoring seams: " + "; ".join(row["engine_seams"]) + ".", ""]
        lines += ["### Full census work queue", ""]
    if result["rejected_supplement_rows"]:
        lines += [f"**{len(result['rejected_supplement_rows'])} supplement rows were not admitted for this comparison** "
                  "because their printed source, preconversion typing or generated output did not match. They contribute no admitted conversion count.", ""]
    lines += ["| Rank | Pattern | Rider locations | Mechanics | Single-cluster FULL ceiling | Realized single-cluster FULL gain |",
              "|---:|---|---:|---:|---:|---:|"]
    for rank, row in enumerate(clusters, 1):
        actual = row["realized_full_gain"] if result["after_counts"] is not None else "Not measured"
        lines.append(f"| {rank} | [{row['name']}](#{row['id'].replace('_', '-')}) | {row['entries']} | {row['mechanics']} | {row['single_pattern_ceiling']} | {actual} |")
    lines += ["", "## Coverage limitations that the census exposes", "",
              "Coverage labels account for riders throughout the typed tree. "
              "A FULL label alone is not proof of automatic resolution: unresolved execution can remain. "
              f"The baseline contains **{len(hidden)} rider locations in {len({row['mechanic_id'] for row in hidden})} records labeled FULL**; "
              "those locations are counted separately from the requested CORE/RIDERS census. "
              f"There are **{len(result['nonfull_without_rider_locations'])} non-FULL records with no enumerated rider location**; "
              "these are empty/uncompiled surfaces, not text available for a rider converter to remove.", "",
              "Old notes such as ‘the table has no flight’ describe the pass that wrote them; they are not evidence about today's engine. "
              "A current handler plus a behavioral test is required before a note can be retired. Conversely, a label or matching regular expression is never enough.", "",
              "Saved-fight lock files are outside this job. Declaration cancellation, retargeting or missing lifecycle timing that cannot be expressed through an existing "
              "extension is **needs lock work** and must remain unconverted. This census names likely seams without claiming every row fits them.", "",
              "Clustering is a reproducible lexical census. It is deliberately not represented as a manual semantic review of every printed ability. "
              "The explicit residual cluster lists strings that need further source review; all of them remain present. "
              "No topic-wide implementation claim follows from grouping text under objects, senses, marks or another broad subject.", "",
              "## Refresh and provenance", "",
              "Run from the repository root, using the repository's Python environment:", "", "```bash",
              ".venv/bin/python APP/tools/build_rider_pattern_census.py --json-output .work/rider_pattern_census.json", "```", "",
              "The default rebuilds the current baseline with `build(include_general_riders=False)` and compares it with the generated authority. "
              "It does not run a model, mutate mechanics, or remove riders. "
              "For a pinned snapshot, pass `--authority PATH`; use `--after PATH` for a separate output snapshot. "
              "`--json-output PATH` also writes every exact ID, JSON pointer, verbatim string, printed-text hash and cluster assignment for machine inspection.", "",
              f"Canonicalized baseline SHA-256: `{result['baseline_digest']}`.", "",
              "Conversion admission is independent: the supplement binds both the full printed-text hash and the complete preconversion mechanic digest. "
              "Changing owner text or another lane's typing rejects a stale entry; refreshing rebuilds without consuming its previous output. "
              "The owner's source and owner edits remain controlling. No new external rules default is introduced by clustering.", "",
              "## Cluster details", ""]
    for row in clusters:
        lines += [f"### {row['id'].replace('_', '-')}", "", f"**{row['name']}** — {row['entries']} locations "
                  f"({row['top_level_entries']} top-level), {row['mechanics']} mechanics; single-cluster FULL ceiling {row['single_pattern_ceiling']}.", "",
                  f"**Relevance:** {row['relevance']}.", "", f"**Existing effect / hook or needed seam:** {row['seam']}", "",
                  "**Aspects:** " + "; ".join(row["aspects"]) + ".", "", "**Verbatim examples:**", ""]
        for entry in row["examples"]:
            lines += [f"- `{entry['mechanic_id']}` — `{entry['pointer']}`", "",
                      *["  > " + value if value else "  >" for value in entry["text"].splitlines()], ""]
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authority", type=Path, help="Pinned baseline JSON; default rebuilds without the generated supplement")
    parser.add_argument("--after", type=Path, help="After-conversion authority; default uses current generated authority")
    parser.add_argument("--supplement", type=Path, default=SUPPLEMENT, help="Exact-input conversion receipts for admission and behavior counts")
    parser.add_argument("--output", type=Path, default=REPORT)
    parser.add_argument("--json-output", type=Path)
    args = parser.parse_args()
    if args.authority:
        baseline = json.loads(args.authority.read_text(encoding="utf-8"))
    else:
        sys.path.insert(0, str(APP / "tools"))
        from build_typed_mechanics_authority import build
        baseline = build(include_general_riders=False)
    after_path = args.after or AUTHORITY
    after = json.loads(after_path.read_text(encoding="utf-8")) if after_path.is_file() else None
    supplement = json.loads(args.supplement.read_text(encoding="utf-8")) if args.supplement.is_file() else None
    result = analyze(baseline, after, supplement)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(result), encoding="utf-8")
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{args.output}: {len(result['entries'])} unresolved locations in {len(result['clusters'])} clusters; "
          f"{len(result['new_full_mechanics'])} new reported FULL mechanics")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
