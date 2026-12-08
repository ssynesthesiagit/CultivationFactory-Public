"""PATHQI1A: Qi Cultivation subpath features (Bible lines 79-11685) carry the
costs and damage dice the pinned Bible prints.

Every expected value below is read out of the Bible section for the feature at
test time (its printed ``**Cost:**`` line, or the printed dice on the named
Bible line); nothing about the expected amount is typed into this file.  The
typed authority record is built output, so this file also proves the reviewed
sources flow through the builder into the generated authority.
"""

import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
BIBLE = (APP / "authority/bible/03_paths_and_subpaths/02_qi_cultivation_subpaths.md").read_text(encoding="utf-8")
MECHANICS = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]

_HEADING = re.compile(r"^#{2,4}\s")
_BACKTICKED = re.compile(r"`([^`]*)`")
_DICE = re.compile(r"(\d+)d(\d+)")


def _section(heading_fragment):
    lines = BIBLE.splitlines()
    start = next(i for i, ln in enumerate(lines) if _HEADING.match(ln) and heading_fragment in ln)
    end = start + 1
    while end < len(lines) and not _HEADING.match(lines[end]):
        end += 1
    return lines[start:end]


def _slug(phrase):
    """'Gale Momentum' -> 'gale_momentum' (the typed cost resource); 'Qi' -> 'qi'."""
    words = re.sub(r"[^a-z ]", "", phrase.lower()).split()
    return "_".join(words)


_COST_RESOURCES = r"(Qi|Gale Momentum)"


def _printed_costs(section):
    """{(amount, resource slug)} parsed from the section's first printed cost line.

    Reads ``**Cost:**`` / ``**Additional Cost:**`` lines, including a surcharge
    printed as "plus N Qi" or "spend N Qi" on that line.
    """
    for ln in section:
        if not re.search(r"\*\*(?:Additional )?Cost:\*\*", ln):
            continue
        found = set()
        for amount, resource in re.findall(r"(\d+)\s+(?:additional\s+)?" + _COST_RESOURCES + r"\b", ln, re.I):
            found.add((_slug(resource), int(amount)))
        if found:
            return found
    raise AssertionError(f"no printed Cost line in section {section[0]!r}")


def _printed_dice(section, line_fragment):
    """Every backticked die printed on or just after the first line carrying
    ``line_fragment`` (the fragment only locates the line), in printed order."""
    lines = [ln for ln in section]
    start = next(i for i, ln in enumerate(lines) if line_fragment in ln)
    found = []
    for ln in lines[start:start + 8]:
        for span in _BACKTICKED.findall(ln):
            found.extend((int(c), int(s)) for c, s in _DICE.findall(span))
    return found


def _record(entry):
    assert entry in MECHANICS, entry
    return MECHANICS[entry]


def _typed_costs(record):
    return {(part.get("resource"), part.get("amount"))
            for alternative in record.get("cost") or []
            for part in alternative if isinstance(part, dict)}


def _typed_dice(value, found=None):
    if found is None:
        found = set()
    if isinstance(value, dict):
        dice = value.get("dice")
        if isinstance(dice, dict) and "count" in dice and "sides" in dice:
            found.add((int(dice["count"]), int(dice["sides"])))
        for band in value.get("dice_by_cl") or []:
            if isinstance(band, (list, tuple)) and len(band) >= 4:
                found.add((int(band[2]), int(band[3])))
        for child in value.values():
            _typed_dice(child, found)
    elif isinstance(value, list):
        for child in value:
            _typed_dice(child, found)
    return found


def _effects_dice(record):
    rows = set()
    for key in ("effects", "options", "modifier"):
        rows |= _typed_dice(record.get(key))
    return rows


_Q = "tianxia.subpath.qi."

# (entry, Bible heading fragment) — the fragment only locates the section.
COST_CASES = [
    (_Q + "five_elements_cultivator.feature.grand_fusion", "CL10 — Grand Fusion"),
    (_Q + "yin_yang_cultivator.feature.balanced_flow", "CL3 — Balanced Flow"),
    (_Q + "shugenja.feature.patron_spirit_s_favor", "CL10 — Patron Spirit"),
    (_Q + "storm_soul_cultivator.feature.lightning_reflexes", "CL10 — Lightning Reflexes"),
    (_Q + "mountain_core_cultivator.feature.root_of_the_mountain", "CL14 — Root of the Mountain"),
    (_Q + "tea_sage_cultivator.feature.corrective_pour", "CL6 — Corrective Pour"),
    (_Q + "tea_sage_cultivator.feature.grandmaster_infusion", "CL14 — Grandmaster Infusion"),
    (_Q + "kiln_cultivator.feature.emergency_vessel", "CL14 — Emergency Vessel"),
    (_Q + "hearthfire_cultivator.feature.homefire_recovery", "CL6 — Homefire Recovery"),
    (_Q + "bell_tower_cultivator.feature.alarm_resonance", "CL6 — Alarm Resonance"),
    (_Q + "spear_meridian_cultivator.feature.spear_conduction", "CL3 — Spear Conduction"),
    (_Q + "spear_meridian_cultivator.feature.long_dragon_thrust", "CL6 — Long Dragon Thrust"),
    (_Q + "spear_meridian_cultivator.feature.nine_gate_exploitation", "CL10 — Nine-Gate Exploitation"),
    (_Q + "orbiting_shield_warden.feature.shield_constellation", "CL10 — Shield Constellation"),
    (_Q + "saber_wind_cultivator.feature.crescent_wind", "CL6 — Crescent Wind"),
    (_Q + "heaven_anvil_maul_cultivator.feature.heaven_anvil_impact", "CL3 — Heaven-Anvil Impact"),
    (_Q + "nine_arts_transcendent_cultivator.feature.nine_arts_convergence", "CL14 — Nine Arts Convergence"),
    (_Q + "nine_arts_transcendent_cultivator.feature.transcendent_synthesis", "CL18 — Transcendent Synthesis"),
    (_Q + "sigil_scribe.feature.stored_technique", "CL6 — Stored Technique"),
    (_Q + "sigil_scribe.feature.breathing_sigil", "CL14 — Breathing Sigil"),
    (_Q + "sigil_scribe.feature.living_sigil", "CL18 — Living Sigil"),
    (_Q + "alchemical_cultivator.feature.healing_pill_mastery", "CL14 — Healing-Pill Mastery"),
    (_Q + "cultivator_of_seals.feature.sealing_mark", "CL10 — Sealing Mark"),
    (_Q + "paper_cultivator.feature.folded_familiar", "CL3 — Folded Familiar"),
    (_Q + "calligraphy_cultivator.feature.scroll_of_storage", "CL6 — Scroll of Storage"),
]

# (entry, heading fragment, Bible line fragment carrying the printed dice, ordinal of the dice
# on that line-or-window).  Covers the base printed dice and CL-scaled steps (carried in
# dice_by_cl bands), healing, damage reduction, save penalties and maximum-HP reduction.
DICE_CASES = [
    (_Q + "five_elements_cultivator.feature.grand_fusion", "CL10 — Grand Fusion", "takes an additional", 0),
    (_Q + "five_elements_cultivator.feature.perfect_cycle", "CL14 — Perfect Cycle", "next damaging Qi-powered technique", 0),
    (_Q + "five_elements_cultivator.feature.world_cleansing_cycle", "CL18 — World-Cleansing Cycle", "Fire Cycle", 0),
    (_Q + "yin_yang_cultivator.feature.balanced_flow", "CL3 — Balanced Flow", "One creature regains", 0),
    (_Q + "kiai_master.feature.shattering_shout", "CL6 — Shattering Shout", "Thunder or Force damage, push 10 feet", 0),
    (_Q + "kiai_master.feature.heaven_s_roar", "CL14 — Heaven’s Roar", "Thunder damage, push 20 feet", 0),
    (_Q + "shugenja.feature.elemental_prayer", "CL3 — Elemental Prayer", "Damage is", 0),
    (_Q + "shugenja.feature.elemental_prayer", "CL3 — Elemental Prayer", "Damage is", 1),
    (_Q + "shugenja.feature.elemental_prayer", "CL3 — Elemental Prayer", "Damage is", 2),
    (_Q + "shugenja.feature.patron_spirit_s_favor", "CL10 — Patron Spirit", "Overwhelm", 0),
    (_Q + "spirit_bow_cultivator.feature.heaven_sundering_arrow", "CL18 — Heaven-Sundering Arrow", "normal damage plus", 0),
    (_Q + "iron_cloth_cultivator.feature.thousand_ribbons", "CL18 — Thousand Ribbons", "Slashing or Force damage and Restrained", 0),
    (_Q + "mantra_cultivator.feature.primordial_syllable", "CL18 — Primordial Syllable", "Thunder or Force damage and Prone", 0),
    (_Q + "dust_cultivator.feature.choking_dust", "CL6 — Choking Dust", "Dust Cloud Interaction", 0),
    (_Q + "storm_soul_cultivator.feature.gale_burst", "CL6 — Gale Burst", "Damage becomes", 0),
    (_Q + "storm_soul_cultivator.feature.gale_burst", "CL6 — Gale Burst", "Damage becomes", 1),
    (_Q + "tea_sage_cultivator.feature.grandmaster_infusion", "CL14 — Grandmaster Infusion", "Restore", 0),
    (_Q + "tea_sage_cultivator.feature.one_cup_beneath_heaven", "CL18 — One Cup Beneath Heaven", "Restore", 0),
    (_Q + "tea_sage_cultivator.feature.one_cup_beneath_heaven", "CL18 — One Cup Beneath Heaven", "willingly refrains", 0),
    (_Q + "harvest_cultivator.feature.three_foundational_seeds", "CL3 — Three Foundational Seeds", "Thorn Seed", 0),
    (_Q + "harvest_cultivator.feature.accelerated_growth", "CL6 — Accelerated Growth", "Violent Germination", 0),
    (_Q + "harvest_cultivator.feature.seed_of_restoration", "CL14 — Seed of Restoration", "The Ward regains", 0),
    (_Q + "kiln_cultivator.feature.emergency_vessel", "CL14 — Emergency Vessel", "Emergency Reinforcement", 0),
    (_Q + "hearthfire_cultivator.feature.flame_that_welcomes_all", "CL18 — Flame That Welcomes All", "Feed the Living Flame", 0),
    (_Q + "mason_cultivator.feature.emergency_repairs", "CL6 — Emergency Repairs", "Restore", 0),
    (_Q + "mason_cultivator.feature.fortress_crew", "CL14 — Fortress Crew", "Reduce damage by", 0),
    (_Q + "culinary_cultivator.feature.sealed_field_rations", "CL6 — Sealed Field Rations", "Restorative Ration", 0),
    (_Q + "spear_meridian_cultivator.feature.long_dragon_thrust", "CL6 — Long Dragon Thrust", "Choose Piercing or Force damage", 0),
    (_Q + "orbiting_shield_warden.feature.deflecting_orbit", "CL6 — Deflecting Orbit", "damage becomes", 0),
    (_Q + "saber_wind_cultivator.feature.saber_gale_field", "CL10 — Saber-Gale Field", "damage becomes", 0),
    (_Q + "mountain_cleaving_greatblade_cultivator.feature.broadside_mountain_sweep", "CL6 — Broadside Mountain Sweep", "Deal an additional", 0),
    (_Q + "mountain_cleaving_greatblade_cultivator.feature.mountain_cutting_line", "CL10 — Mountain-Cutting Line", "Choose Slashing or Force damage", 0),
    (_Q + "mountain_cleaving_greatblade_cultivator.feature.heaven_weight_descent", "CL14 — Heaven-Weight Descent", "each hostile creature of your choice", 0),
    (_Q + "mountain_cleaving_greatblade_cultivator.feature.divide_mountain_and_river", "CL18 — Divide Mountain and River", "Choose Slashing or Force damage", 0),
    (_Q + "heaven_anvil_maul_cultivator.feature.heaven_anvil_impact", "CL3 — Heaven-Anvil Impact", "Successful Save:**", 0),
    (_Q + "heaven_anvil_maul_cultivator.feature.earthshaking_blow", "CL6 — Earthshaking Blow", "Strike the ground", 0),
    (_Q + "heaven_anvil_maul_cultivator.feature.hundred_hammer_meteor_foundry", "CL14 — Hundred-Hammer Meteor Foundry", "Bludgeoning or Force damage", 0),
    (_Q + "iron_rain_cavalry_saber_cultivator.feature.break_the_infantry_line", "CL6 — Break the Infantry Line", "Deal an additional", 0),
    (_Q + "twin_tide_paired_saber_cultivator.feature.flowing_pair", "CL6 — Flowing Pair", "reduce the triggering damage by", 0),
    (_Q + "poison_cultivator.feature.poison_touch", "CL6 — Poison Touch", "At the start of each of its turns, take", 0),
    (_Q + "poison_cultivator.feature.essence_rot", "CL14 — Essence Rot", "Reduce Hit Point maximum by", 0),
    (_Q + "poison_cultivator.feature.essence_rot", "CL14 — Essence Rot", "Reduce it by", 0),
    (_Q + "ninpo_adept.feature.hidden_strike", "CL10 — Hidden Strike", "deal an additional", 0),
    (_Q + "ninpo_adept.feature.hidden_strike", "CL10 — Hidden Strike", "deal an additional", 1),
    (_Q + "paper_cultivator.feature.folded_arsenal", "CL6 — Folded Arsenal", "Paper Blades", 0),
    (_Q + "mirror_cultivator.feature.qi_mirror", "CL3 — Qi Mirror", "Damage increases to", 0),
    (_Q + "mirror_cultivator.feature.qi_mirror", "CL3 — Qi Mirror", "Damage increases to", 1),
    (_Q + "calligraphy_cultivator.feature.living_character", "CL3 — Living Character", "Damage becomes", 0),
    (_Q + "calligraphy_cultivator.feature.living_character", "CL3 — Living Character", "Damage becomes", 1),
    (_Q + "calligraphy_cultivator.feature.living_character", "CL3 — Living Character", "The target regains", 0),
    (_Q + "calligraphy_cultivator.feature.living_character", "CL3 — Living Character", "The target regains", 1),
    (_Q + "calligraphy_cultivator.feature.living_character", "CL3 — Living Character", "The target regains", 2),
    (_Q + "emotion_cultivator.feature.emotional_pulse", "CL3 — Emotional Pulse", "Pulse of Sorrow", 0),
    (_Q + "emotion_cultivator.feature.heartbreak_and_heartmend", "CL10 — Heartbreak and Heartmend", "Psychic damage", 0),
    (_Q + "emotion_cultivator.feature.heartbreak_and_heartmend", "CL10 — Heartbreak and Heartmend", "The target regains", 0),
    (_Q + "puzzle_cultivator.feature.palace_of_the_final_riddle", "CL18 — Palace of the Final Riddle", "Destroying a Node also makes it inactive", 0),
]


def test_printed_costs_are_typed_on_the_record():
    for entry, heading in COST_CASES:
        printed = _printed_costs(_section(heading))
        assert printed <= _typed_costs(_record(entry)), (entry, printed, _typed_costs(_record(entry)))


def test_printed_dice_are_typed_on_the_record():
    for entry, heading, fragment, ordinal in DICE_CASES:
        found = _printed_dice(_section(heading), fragment)
        assert ordinal < len(found), (
            f"{entry}: no printed die at ordinal {ordinal} for {heading!r} "
            f"fragment {fragment!r}; the section holds {found}")
        printed = found[ordinal]
        assert printed in _effects_dice(_record(entry)), (
            f"{entry}: printed die {printed} for {heading!r} fragment {fragment!r} is not typed on the record")
