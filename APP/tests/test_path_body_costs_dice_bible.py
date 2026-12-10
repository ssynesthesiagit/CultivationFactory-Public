"""PATHBODY1: Body Refining subpath features carry the costs and damage dice the
pinned Bible prints.

Every expected value below is read out of the Bible section for the feature at
test time (the printed ``**Cost:**`` line, or the printed dice on the named
Bible line); nothing about the expected amount is typed into this file.  The
typed authority record is built output, so this file also proves the reviewed
sources flow through the builder into the generated authority.
"""

import json
import re
from pathlib import Path

from authority.bible.tools.check_damage_floor import BibleIndex
from non_sphere_authority.subpath_excerpts import bible_section, subpath_excerpt

APP = Path(__file__).resolve().parents[1]
BIBLE = (APP / "authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md").read_text(encoding="utf-8")
MECHANICS = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]

_HEADING = re.compile(r"^#{2,4}\s")
_DICE = re.compile(r"`(\d+)d(\d+)`")


def _section(heading_fragment):
    lines = BIBLE.splitlines()
    start = next(i for i, ln in enumerate(lines) if heading_fragment in ln)
    end = start + 1
    while end < len(lines) and not _HEADING.match(lines[end]):
        end += 1
    return lines[start:end]


def _slug(phrase):
    """'Battle Hands' -> 'battle_hand', 'Devoured Essence' -> 'devoured_essence' (the typed cost resource)."""
    words = re.sub(r"[^a-z ]", "", phrase.lower()).split()
    if words and words[-1].endswith("s") and not words[-1].endswith(("ss", "us")):
        words[-1] = words[-1][:-1]
    return "_".join(words)


def _printed_cost(section):
    """(amount, resource slug) from the section's first printed **Cost:** line."""
    for ln in section:
        m = re.search(r"\*\*Cost:\*\*\s*(\d+)\s+([A-Z][A-Za-z ]+?)(?:\s+(?:and|or)\b|$)", ln)
        if m:
            return int(m.group(1)), _slug(m.group(2))
    raise AssertionError(f"no printed Cost line in section {section[0]!r}")


def _printed_dice(section, line_fragment=None):
    """(count, sides) printed in the section, or on the first line carrying line_fragment."""
    lines = [ln for ln in section if line_fragment is None or line_fragment in ln]
    for ln in lines:
        m = _DICE.search(ln)
        if m:
            return int(m.group(1)), int(m.group(2))
    raise AssertionError(f"no printed dice{line_fragment and ' for ' + line_fragment!r} in {section[0]!r}")


def _record(entry):
    assert entry in MECHANICS, entry
    return MECHANICS[entry]


def _typed_costs(record):
    return {(part.get("resource"), part.get("amount"))
            for alternative in record.get("cost") or []
            for part in alternative if isinstance(part, dict)}


def _typed_dice(value):
    found = set()
    if isinstance(value, dict):
        dice = value.get("dice")
        if isinstance(dice, dict) and "count" in dice and "sides" in dice:
            found.add((int(dice["count"]), int(dice["sides"])))
        for child in value.values():
            found |= _typed_dice(child)
    elif isinstance(value, list):
        for child in value:
            found |= _typed_dice(child)
    return found


def _effects(record):
    rows = []
    for key in ("effects", "options", "modifier"):
        rows.extend(_typed_dice(record.get(key)))
    return rows


# (entry, Bible heading fragment) — the fragment only locates the section.
COST_CASES = [
    ("tianxia.subpath.body.jujutsu.feature.gentle_fist", "CL6 - Gentle Fist"),
    ("tianxia.subpath.body.bojutsu.feature.staff_of_one", "CL14 - Staff of One"),
    ("tianxia.subpath.body.jigoku.feature.hell_tempered", "CL3 - Hell-Tempered"),
    ("tianxia.subpath.body.sky_treading_tendon_school.feature.heaven_kicking_leg", "CL6 - Heaven-Kicking Leg"),
    ("tianxia.subpath.body.returning_heaven_momentum_body.feature.gather_and_return", "CL3 - Gather and Return"),
    ("tianxia.subpath.body.returning_heaven_momentum_body.feature.rebounding_assault", "CL10 - Rebounding Assault"),
    ("tianxia.subpath.body.white_heron_crescent_body.feature.crescent_body_integration", "CL3 - Crescent-Body Integration"),
    ("tianxia.subpath.body.sun_piercing_bow_body.feature.meridian_overdraw", "CL6 - Meridian Overdraw"),
    ("tianxia.subpath.body.sun_piercing_bow_body.feature.sky_pinning_arrow", "CL10 - Sky-Pinning Arrow"),
    ("tianxia.subpath.body.heaven_binding_chain_body.feature.chain_body_integration", "CL3 - Chain-Body Integration"),
    ("tianxia.subpath.body.thousand_fold_steel_body.feature.quench_the_impact", "CL6 - Quench the Impact"),
    ("tianxia.subpath.body.hundred_hand_battle_mandala.feature.circle_of_uncounted_arms", "CL14 - Circle of Uncounted Arms"),
    ("tianxia.subpath.body.phoenix_rebirth_body.feature.ash_shedding_reversal", "CL6 - Ash-Shedding Reversal"),
    ("tianxia.subpath.body.heaven_answering_adaptive_body.feature.return_the_lesson", "CL10 - Return the Lesson"),
    ("tianxia.subpath.body.white_elephant_sovereign_body.feature.shelter_beneath_the_tusks", "CL6 - Shelter Beneath the Tusks"),
    ("tianxia.subpath.body.heaven_devouring_maw_body.feature.feast_upon_protection", "CL14 - Feast upon Protection"),
    ("tianxia.subpath.body.black_thorn_demon_body.feature.thorn_flesh_armory", "CL3 - Thorn-Flesh Armory"),
    ("tianxia.subpath.body.black_thorn_demon_body.feature.spines_answer_violence", "CL6 - Spines Answer Violence"),
    ("tianxia.subpath.body.ten_thousand_parasite_vessel.feature.brood_substitution", "CL10 - Brood Substitution"),
]

# (entry, heading fragment, Bible line fragment carrying the current printed dice, or None for the section's first dice)
DICE_CASES = [
    ("tianxia.subpath.body.bojutsu.feature.flowing_spin", "CL6 - Flowing Spin", None),
    ("tianxia.subpath.body.bone_monarch.feature.sovereign_reconstruction", "CL18 - Sovereign Reconstruction", None),
    ("tianxia.subpath.body.kukishin.feature.phase_flesh", "CL3 - Phase Flesh", None),
    ("tianxia.subpath.body.kukishin.feature.hollow_immortal", "CL18 - Hollow Immortal", "Empty Strike deals"),
    ("tianxia.subpath.body.oni_blood.feature.oni_form", "CL14 - Oni Form", "deal an additional"),
    ("tianxia.subpath.body.oni_blood.feature.crimson_oni", "CL18 - Crimson Oni", "deal an additional"),
    ("tianxia.subpath.body.white_heron_crescent_body.feature.moon_over_the_reed_sea", "CL18 - Moon over the Reed Sea", "Failed Save"),
    ("tianxia.subpath.body.hundred_venom_body.feature.three_sovereign_venoms", "CL10 - Three Sovereign Venoms", "Blood Venom"),
    ("tianxia.subpath.body.hundred_beast_scripture.feature.beast_king_s_technique", "CL10 - Beast King's Technique", "Tiger"),
    ("tianxia.subpath.body.heaven_thunder_drum_body.feature.internal_echo", "CL6 - Internal Echo", "Echo detonates"),
    ("tianxia.subpath.body.thousand_fold_steel_body.feature.body_beyond_the_hammer", "CL18 - Body Beyond the Hammer", "Perfect Edge"),
    ("tianxia.subpath.body.seven_coiled_serpent_spine.feature.seventh_coil_heaven_swallowing_serpent", "CL18 - Seventh Coil", "Failed Save"),
    ("tianxia.subpath.body.heaven_answering_adaptive_body.feature.perfect_counter_evolution", "CL18 - Perfect Counter-Evolution", "Return the Lesson deals"),
    ("tianxia.subpath.body.thousand_eyed_calamity_body.feature.thousand_eyed_revelation", "CL18 - Thousand-Eyed Revelation", "Failed Save"),
    ("tianxia.subpath.body.black_thorn_demon_body.feature.calamity_briar_incarnation", "CL18 - Calamity Briar Incarnation", "Unarmed strikes deal"),
    ("tianxia.subpath.body.black_thorn_demon_body.feature.calamity_briar_incarnation", "CL18 - Calamity Briar Incarnation", "Failed Save"),
    ("tianxia.subpath.body.ten_thousand_parasite_vessel.feature.ten_thousand_worm_demon_body", "CL18 - Ten-Thousand Worm Demon Body", "Failed Save"),
]

ALL_CURRENT_CASES = [
    ("tianxia.subpath.body.returning_heaven_momentum_body.feature.heaven_returning_impact", "CL18 - Heaven-Returning Impact"),
    ("tianxia.subpath.body.heaven_thunder_drum_body.feature.world_shaking_cadence", "CL18 - World-Shaking Cadence"),
    ("tianxia.subpath.body.adamant_thunderbolt_body.feature.adamantine_descent", "CL18 - Adamantine Descent"),
]


def _walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def test_printed_costs_are_typed_on_the_record():
    for entry, heading in COST_CASES:
        amount, resource = _printed_cost(_section(heading))
        assert (resource, amount) in _typed_costs(_record(entry)), (entry, resource, amount)


def test_printed_dice_are_typed_on_the_record():
    for entry, heading, fragment in DICE_CASES:
        printed = _printed_dice(_section(heading), fragment)
        assert printed in _effects(_record(entry)), (entry, printed)


def test_ring_breaker_collision_damage_is_not_typed_unconditionally():
    """Ring Breaker's 3d8 is printed only if the target collides with a solid surface (or a
    creature, with its own save); the engine has no collision-damage form yet, so the record
    must not deal it on every failed save. The push and Prone on a failed save remain."""
    entry = "tianxia.subpath.body.sumo.feature.ring_breaker"
    record = _record(entry)
    printed_collision_dice = _printed_dice(_section("CL10 - Ring Breaker"), "collides with a solid surface")
    assert printed_collision_dice not in _effects(record), entry
    rows = list(_walk(record.get("effects")))
    assert any(row.get("type") == "forced_movement" for row in rows), entry
    assert any(row.get("condition") == "prone" for row in rows), entry


def test_all_current_costs_use_the_spend_the_rest_form():
    """'all current X' is typed as the printed minimum in `cost` plus a spend_pool_scaled effect
    that spends whatever of the pool is left when the ability resolves (combat/ext/pool_spend.py).

    Heaven-Returning Impact's push direction is intentionally not asserted here: the Bible
    (:1854) pushes perpendicular to the line, and the forced-movement form has no such
    direction yet (see typed_executor.block_forced_movement), so the existing "away" row is
    kept without claiming it matches the printed direction."""
    for entry, heading in ALL_CURRENT_CASES:
        section = _section(heading)
        amount, resource = _printed_cost(section)
        record = _record(entry)
        assert (resource, amount) in _typed_costs(record), (entry, resource, amount)
        pool = next(m.group(1).strip(" *`") for ln in section for m in [re.search(r"all current (.+?)\s*$", ln)] if m)
        pool_slug = _slug(pool)
        scaled = [row for row in _walk(record.get("effects")) if row.get("type") == "spend_pool_scaled"]
        assert scaled and all(row.get("resource_id", "").endswith("." + pool_slug) for row in scaled), (entry, pool_slug)
        counted = {row.get("counted_cost") for row in scaled}
        typed_amounts = {amt for res, amt in _typed_costs(record) if res == pool_slug}
        assert counted == typed_amounts, (entry, counted, typed_amounts)


def test_thousand_link_reach_bonus_is_the_printed_feet():
    entry = "tianxia.subpath.body.heaven_binding_chain_body.feature.thousand_link_meridian_network"
    section = _section("CL14 - Thousand-Link Meridian Network")
    printed = next(int(m.group(1)) for ln in section for m in [re.search(r"increases by another (\d+) feet", ln)] if m)
    rows = [row for row in _walk(_record(entry).get("effects"))
            if row.get("type") == "path_passive" and row.get("kind") == "reach_bonus"]
    assert rows and all(row.get("feet") == printed for row in rows), (entry, printed, rows)


def test_moon_over_the_reed_sea_prints_no_range_and_the_record_has_none():
    entry = "tianxia.subpath.body.white_heron_crescent_body.feature.moon_over_the_reed_sea"
    section = _section("CL18 - Moon over the Reed Sea")
    assert not any(ln.strip().startswith("**Range:**") for ln in section)
    assert _record(entry).get("range") is None


def _cost_slug(phrase):
    """'Inner-Sea Depth' and the typed 'inner-sea_depth' both -> 'inner_sea_depth' (last word singularised, as in _slug)."""
    words = re.sub(r"[^a-z ]", "", str(phrase).lower().replace("_", " ").replace("-", " ")).split()
    if words and words[-1].endswith("s") and not words[-1].endswith(("ss", "us")):
        words[-1] = words[-1][:-1]
    return "_".join(words)


_COST_PAIR = re.compile(r"(\d+)\s+(?:additional\s+)?([A-Z][A-Za-z]*(?:[\s\-][A-Z][A-Za-z]*)*)")


def _printed_cost_pairs(bible_text):
    """(pairs, is_free) read from the entry's first printed **Cost:** value.

    pairs are (resource slug, amount) with amount > 0, before any " | " tail (use limit,
    duration) and outside parenthetical qualifiers.  A printed "None" or "0 <Resource>" with
    no positive pair is free.  (set(), False) means the printed value carries no amount to
    compare (spend-all, up-to and word-number forms), so the row is not comparable.
    """
    for ln in bible_text.splitlines():
        if "**Cost:**" not in ln:
            continue
        value = ln.split("**Cost:**", 1)[1].split(" | ")[0]
        value = " ".join(re.sub(r"\([^)]*\)", " ", value).replace("**", " ").replace("`", " ").split())
        if re.match(r"(?i)none\b", value):
            return set(), True
        pairs = {(_cost_slug(resource), int(amount)) for amount, resource in _COST_PAIR.findall(value) if int(amount)}
        return pairs, not pairs and bool(re.search(r"\b0\s+[A-Z]", value))
    return set(), False


def _typed_cost_pairs(record):
    """The record's numeric typed costs as (resource slug, amount), across every alternative."""
    pairs = set()
    for alternative in record.get("cost") or []:
        for part in (alternative if isinstance(alternative, list) else [alternative]):
            if isinstance(part, dict) and part.get("resource") and isinstance(part.get("amount"), int):
                pairs.add((_cost_slug(part["resource"]), part["amount"]))
    return pairs


_BIBLE_INDEX = None


def _pinned_bible_text(entry, name):
    """The pinned Bible entry text for a mechanic, or None when it does not map.

    Same resolution the builder's ``_resolve_bible`` applies, through the clean
    readers only: subpath/tradition keys by the heading of their excerpt in the
    pinned book, every other key by BibleIndex.resolve_key seeded with the
    record's name heading.  This file must not import the builder's helper module:
    it also reads an archive the public export excludes, which kept this test
    local-only.
    """
    global _BIBLE_INDEX
    if entry.startswith(("tianxia.subpath.", "tianxia.tradition.")):
        excerpt = subpath_excerpt(entry)
        if not excerpt:
            return None
        book = {
            "body": "01_body_refining_subpaths.md",
            "qi": "02_qi_cultivation_subpaths.md",
            "spirit": "03_spirit_awakening_traditions.md",
        }[entry.split(".")[2]]
        heading = excerpt.partition("\n")[0].lstrip("# ")
        return bible_section("03_paths_and_subpaths/" + book, heading).text
    if _BIBLE_INDEX is None:
        _BIBLE_INDEX = BibleIndex(APP / "authority/bible")
    result, _error = _BIBLE_INDEX.resolve_key(entry, f"#### {name}\n" if name else "")
    return result[3] if result else None


# Known printed-vs-typed cost disagreements already on main: 138 rows measured
# 2026-12-10 (1040 compared).  Each entry is (id, printed, typed); printed is
# "free" or a tuple of (resource slug, amount) pairs, typed likewise (() = none).
# The test below asserts exact equality with this list, so it fails on any new
# mismatch, any changed printed/typed pair, and any pinned row that gets fixed.
# Delete a row's line when its data branch fixes that row; the follow-up data
# branch (see COVMAP2CF1 report) owns correcting these 138 rows.
KNOWN_COST_MISMATCHES = frozenset({
    ('ALCHEMY_BASE_FIELD_FORMULA', (('reagent_stock', 1),), ()),
    ('ASH_TAL_DEEP_CINDER_BRAND', (('cp', 2),), ()),
    ('HUNGER_BASE_DIGESTIVE_MANTLE', (('cp', 1), ('satiety', 1)), ()),
    ('HUNGER_BASE_REFINE_THE_MEAL', (('cp', 1), ('essence_portion', 1)), ()),
    ('PROTECTION_BASE_SUCCOR', (('persistent_aegi', 1),), ()),
    ('SAND_BASE_GATHER_SAND', (('cp', 1),), ()),
    ('TAL_ALCHEMY_CAULDRON_GUARD', (('cp', 1),), ()),
    ('TAL_ALCHEMY_EXPLOSIVE_PILL', (('cp', 3),), ()),
    ('TAL_ALCHEMY_FURNACE_VENT', (('cp', 1), ('reagent_stock', 1)), ()),
    ('TAL_ALCHEMY_MERIDIAN_SEALING_PILL', (('cp', 3),), ()),
    ('TAL_ALCHEMY_NUMBING_POWDER', (('reagent_stock', 1),), ()),
    ('TAL_ALCHEMY_POISON_PILL', (('cp', 3),), ()),
    ('TAL_AXES_CLEAVING_ARC', (('cp', 1),), ()),
    ('TAL_AXES_RENDING_HEW', (('cp', 1),), ()),
    ('TAL_DAEMONIC_CULTIVATION_DEMONIC_TECHNIQUE_THEFT', (('cp', 3), ('essence', 3)), (('cp', 3), ('devoured_essence', 3))),
    ('TAL_DAEMONIC_CULTIVATION_DEMON_EMPEROR_INCARNATION', (('cp', 15), ('essence', 15)), (('cp', 15), ('devoured_essence', 15))),
    ('TAL_DAEMONIC_CULTIVATION_INNER_DEMON_INCARNATION', (('cp', 8), ('essence', 8)), (('cp', 8), ('devoured_essence', 8))),
    ('TAL_DAEMONIC_CULTIVATION_THOUSAND_MOUTH_DEVOURING_ART', (('cp', 7), ('essence', 7)), (('cp', 7), ('devoured_essence', 7))),
    ('TAL_DARK_LIGHTLESS_PENUMBRA', (('cp', 1),), ()),
    ('TAL_DEATH_CORPSE_SERVANT', (('cp', 4),), ()),
    ('TAL_DEATH_DEATH_SOVEREIGN_INCARNATION', (('cp', 12),), (('cp', 15),)),
    ('TAL_FATE_FATE_SOVEREIGN_INCARNATION', (('cp', 12),), (('cp', 15),)),
    ('TAL_FORCE_CUSHION_THE_BLOW', (('cp', 1),), ()),
    ('TAL_FORCE_REFUSE_THE_MOVEMENT', (('cp', 1),), ()),
    ('TAL_FORCE_WORLD_BRACING_INCARNATION', (('cp', 12),), (('cp', 15),)),
    ('TAL_MAGMA_COURT_OF_THE_LIVING_VOLCANO', (('cp', 5),), (('cp', 8),)),
    ('TAL_MAGMA_VOLCANO_SOVEREIGN_INCARNATION', (('cp', 12),), (('cp', 15),)),
    ('TAL_MONKEY_STYLE_COURT_OF_THE_LAUGHING_SAGE', (('stamina', 5),), (('cp', 7), ('stamina', 7))),
    ('TAL_MONKEY_STYLE_GREAT_SAGE_EQUAL_TO_HEAVEN', (('stamina', 12),), (('cp', 15), ('stamina', 15))),
    ('TAL_SHADOW_COURT_OF_THE_SECOND_SILHOUETTE', (('cp', 6),), (('cp', 7),)),
    ('TAL_SHADOW_SHADOW_SOVEREIGN_INCARNATION', (('cp', 10),), (('cp', 15),)),
    ('TAL_SHADOW_SHADOW_THAT_OUTLIVES_THE_BODY', (('cp', 14),), (('cp', 15),)),
    ('TAL_SOUND_COURT_OF_THE_WORLD_RINGING_BELL', (('cp', 7),), (('cp', 9),)),
    ('TAL_SOUND_SOUND_SOVEREIGN_INCARNATION', (('cp', 11),), (('cp', 15),)),
    ('TAL_SPEAR_SPEAR_PRESSURE', (('resource', 6),), (('cp', 7),)),
    ('TAL_SPEAR_SPEAR_SOVEREIGN_INCARNATION', (('resource', 10),), (('cp', 15),)),
    ('TAL_SPEAR_THE_POINT_THAT_PINNED_HEAVEN_TO_EARTH', (('resource', 15),), (('cp', 15),)),
    ('TAL_SWORD_SWORD_SOVEREIGN_INCARNATION', (('cp', 12),), (('cp', 15), ('stamina', 15))),
    ('TAL_WAX_BASE_SPHERE_ABILITIES', (('cp', 1),), ()),
    ('TAL_WAX_CLINGING_SEAL', (('cp', 1),), ()),
    ('TAL_WAX_MOLTEN_SNARE', (('cp', 1),), ()),
    ('TAL_WAX_PROCESSION_OF_WAX_ATTENDANTS', (('cp', 3),), ()),
    ('TAL_WAX_SEARING_SEAL', (('cp', 1),), ()),
    ('TAL_WAX_THE_LAST_CANDLE_REFUSES_TO_FORGET_THE_DEPARTED', (('cp', 8),), ()),
    ('TAL_WAX_WAX_EFFIGY', (('cp', 2),), ()),
    ('TAL_WAX_WAX_MASK', (('cp', 1),), ()),
    ('TAL_WEATHER_COURT_OF_CHANGING_SKIES', (('cp', 7),), (('cp', 8),)),
    ('TAL_YANG_SOVEREIGN_YANG_INCARNATION', (('cp', 12),), (('cp', 15),)),
    ('TAL_YIN_SOVEREIGN_YIN_INCARNATION', (('cp', 12),), (('cp', 15),)),
    ('insight.armament-reversal', (('qi', 2),), ()),
    ('insight.borrowed-golden-form', (('qi', 4),), ()),
    ('insight.elemental-counterflow', (('qi', 2),), ()),
    ('insight.elemental-dominion', (('qi', 6),), ()),
    ('insight.formation-engineer', (('qi', 2),), ()),
    ('insight.guardian-armament', (('qi', 1),), ()),
    ('insight.heart-demon-vanquisher', (('qi', 2),), ()),
    ('insight.imperial-officer-s-circulation', (('qi', 2),), ()),
    ('insight.missing-step-technique', (('qi', 3),), ()),
    ('insight.named-treasure-recall', (('qi', 1),), ()),
    ('insight.nascent-soul-externalization', (('qi', 4),), ()),
    ('insight.qi-tempered-concentration', (('qi', 2),), ()),
    ('insight.seal-breaker', (('qi', 2),), ()),
    ('insight.shield-orbit-discipline', (('qi', 1),), ()),
    ('insight.stable-core-refinement', (('qi', 1),), ()),
    ('tianxia.path.body_refining.feature.tempered_response', (('stamina', 1),), ()),
    ('tianxia.path.qi_cultivation.feature.cultivated_response', (('qi', 1),), ()),
    ('tianxia.path.qi_cultivation.feature.featherfall', (('qi', 1),), ()),
    ('tianxia.subpath.body.adamant_thunderbolt_body.feature.adamant_frame', (('thunder_charge', 1),), ()),
    ('tianxia.subpath.body.adamant_thunderbolt_body.feature.heaven_breaking_knuckle', (('stamina', 2), ('thunder_charge', 2)), ()),
    ('tianxia.subpath.body.bone_monarch.feature.unbroken_bones', (('stamina', 4),), ()),
    ('tianxia.subpath.body.drunken_fist.feature.staggering_blow', (('stamina', 1),), ()),
    ('tianxia.subpath.body.heaven_devouring_maw_body.feature.regurgitate_calamity', (('devoured_essence', 3),), ()),
    ('tianxia.subpath.body.heaven_thunder_drum_body.feature.bone_drum_strike', (('body_beat', 1),), ()),
    ('tianxia.subpath.body.heaven_thunder_drum_body.feature.internal_echo', (('body_beat', 2),), ()),
    ('tianxia.subpath.body.hundred_venom_body.feature.venom_furnace', (('stamina', 1),), ()),
    ('tianxia.subpath.body.jigoku.feature.flame_fist', (('stamina', 1),), ()),
    ('tianxia.subpath.body.karate.feature.precision_strike', (('stamina', 2),), ()),
    ('tianxia.subpath.body.kukishin.feature.empty_strike', (('stamina', 1),), ()),
    ('tianxia.subpath.body.kukishin.feature.soul_severance', (('stamina', 5),), ()),
    ('tianxia.subpath.body.mantis_style.feature.death_of_a_thousand_cuts', (('stamina', 4),), ()),
    ('tianxia.subpath.body.nine_star_meridian_body.feature.falling_star_descent', (('mark', 3), ('stamina', 2)), (('celestial_mark', 3), ('stamina', 2))),
    ('tianxia.subpath.body.nine_star_meridian_body.feature.nine_star_incarnation', (('mark', 5), ('stamina', 6)), (('celestial_mark', 5), ('stamina', 6))),
    ('tianxia.subpath.body.nine_star_meridian_body.feature.orbital_body', (('mark', 1),), (('celestial_mark', 1),)),
    ('tianxia.subpath.body.nine_star_meridian_body.feature.star_lit_acupoints', (('mark', 1),), ()),
    ('tianxia.subpath.body.stone_fist.feature.heaven_cracking_blow', (('stamina', 7),), ()),
    ('tianxia.subpath.body.stone_fist.feature.overwhelming_blow', (('stamina', 1),), ()),
    ('tianxia.subpath.body.stone_fist.feature.shattering_palm', (('stamina', 3),), ()),
    ('tianxia.subpath.body.sumo.feature.sumo_strike', (('stamina', 1),), ()),
    ('tianxia.subpath.body.ten_thousand_parasite_vessel.feature.internal_brood', (('brood', 1),), ()),
    ('tianxia.subpath.qi.heart_stealing_emotion_cultivator.feature.rewrite_the_inner_heart', (('qi', 8),), ()),
    ('tianxia.subpath.qi.heaven_devouring_black_cauldron.feature.refine_the_stolen_principle', (('essence', 3),), ()),
    ('tianxia.subpath.qi.heaven_thunder_storm_soul.feature.ninefold_heavenly_sentence', (('tribulation_spark', 3),), ()),
    ('tianxia.subpath.qi.meridian_physician.feature.reconstruct_the_cultivation_vessel', (('cultivation_point', 4), ('qi', 8)), ()),
    ('tianxia.subpath.qi.sigil_scribe.feature.breathing_sigil', (('gt', 50), ('qi', 5)), (('qi', 5),)),
    ('tianxia.subpath.qi.soul_bound_artifact_cultivator.feature.artifact_flesh', (('integrity', 1),), ()),
    ('tianxia.subpath.qi.soul_bound_artifact_cultivator.feature.bind_the_living_treasure', (('qi', 5),), ()),
    ('tianxia.talent.alchemy.pill_devouring', (('st', 100),), ()),
    ('tianxia.talent.alchemy.ten_thousand_dregs_field', (('cp', 3),), ()),
    ('tianxia.talent.alchemy.world_within_the_furnace', (('cp', 8),), ()),
    ('tianxia.talent.ash.ash_sovereign_incarnation', (('cp', 14),), (('cp', 15),)),
    ('tianxia.talent.ash.ashen_trail', (('cp', 1),), ()),
    ('tianxia.talent.ash.ashes_of_the_fallen', (('cp', 1),), (('cp', 3),)),
    ('tianxia.talent.ash.burial_ground', (('cp', 2),), ()),
    ('tianxia.talent.ash.remnant_harvest', 'free', (('cp', 1),)),
    ('tianxia.talent.blacksmith.forge_fitted_armor', (('cp', 1),), ()),
    ('tianxia.talent.blacksmith.forge_fitted_weapon', (('cp', 1),), ()),
    ('tianxia.talent.blacksmith.hammer_rebuke', (('forge_mark', 1),), ()),
    ('tianxia.talent.blacksmith.seven_hammer_revision', (('forge_mark', 1),), ()),
    ('tianxia.talent.blacksmith.tempering_sequence', (('forge_mark', 3),), ()),
    ('tianxia.talent.blacksmith.the_first_hammer_that_named_iron', (('cp', 10),), ()),
    ('tianxia.talent.blood.blood_armor', (('cp', 3), ('hp', 4)), (('cp', 3), ('hp', 5))),
    ('tianxia.talent.blood.blood_emperor_incarnation', (('cp', 11),), (('cp', 15),)),
    ('tianxia.talent.chains.chain_sovereign_incarnation', (('cp', 10),), (('cp', 15),)),
    ('tianxia.talent.daemonic_cultivation.demon_sovereign_aura', (('cp', 7), ('essence', 7)), (('cp', 7), ('devoured_essence', 7))),
    ('tianxia.talent.daemonic_cultivation.the_demon_that_ate_its_own_name', (('corruption', 3),), ()),
    ('tianxia.talent.death.the_grave_emperor_opens_the_ninth_gate', (('cp', 15),), (('cp', 20),)),
    ('tianxia.talent.disease.plague_sovereign_incarnation', (('cp', 10),), (('cp', 12),)),
    ('tianxia.talent.dreams.dream_sovereign_incarnation', (('cp', 12),), (('cp', 15),)),
    ('tianxia.talent.fire.explosive_combustion', (('cp', 3),), ()),
    ('tianxia.talent.fire.hungry_flame', (('cp', 1),), ()),
    ('tianxia.talent.fire.searing_brand', (('cp', 1),), ()),
    ('tianxia.talent.flowers.blossom_of_the_final_breath', (('cp', 12),), (('cp', 15),)),
    ('tianxia.talent.formations.court_of_the_ninefold_array', (('cp', 7),), (('cp', 8),)),
    ('tianxia.talent.formations.heaven_and_earth_become_the_diagram', (('cp', 15),), (('cp', 20),)),
    ('tianxia.talent.ink.painted_law_of_the_scene', (('cp', 7),), ()),
    ('tianxia.talent.music.court_of_resonant_measure', (('cp', 5),), (('cp', 7),)),
    ('tianxia.talent.music.song_of', (('cp', 12),), (('cp', 15),)),
    ('tianxia.talent.music.symphony_of_heaven_and_earth', (('cp', 10),), (('cp', 8), ('cp', 15), ('martial_focus', 1), ('stamina', 15))),
    ('tianxia.talent.poison.virulent_presence', (('cp', 10),), ()),
    ('tianxia.talent.protection.the_wall_that_remains_after_heaven_breaks', (('cp', 14),), (('cp', 15),)),
    ('tianxia.talent.radiance.court_of_unshadowed_dawn', (('cp', 6),), (('cp', 7),)),
    ('tianxia.talent.radiance.heavenly_radiance', (('cp', 12),), (('cp', 15),)),
    ('tianxia.talent.sniper.the_arrow_that_arrived_before_the_bowstring', (('stamina', 3),), (('cp', 3), ('martial_focus', 1))),
    ('tianxia.talent.space.spatial_domain.nascent_soul', (('cp', 7),), (('cp', 10),)),
    ('tianxia.talent.yang.the_completed_action_beneath_heaven', (('cp', 15),), (('cp', 18),)),
    ('tianxia.talent.yin.the_unfinished_action_beneath_heaven', (('cp', 15),), (('cp', 18),)),
    ('tianxia.tradition.spirit.fate_reader.feature.borrowed_ending', (('fate_tension', 1), ('resonance', 6)), (('resonance', 6),)),
    ('tianxia.tradition.spirit.seraphic_molter.feature.molt_the_mortal_name', (('molt_debt', 1), ('resonance', 10)), (('resonance', 10),)),
})


def test_printed_cost_headers_match_the_typed_costs():
    """COVMAP2C: every mechanic whose pinned Bible entry prints a **Cost:** header carries
    that printed amount on its typed cost (or is free on both sides).  Both sides are read
    from data: the printed value through _pinned_bible_text, the typed via the authority.
    Rows with no pinned Bible entry, no Cost header, or no printed amount are skipped.
    The 138 disagreements already on main are pinned in KNOWN_COST_MISMATCHES; the assertion
    is exact equality with that list, so a new, changed, or fixed row fails."""
    compared = []
    actual = set()
    for entry in sorted(MECHANICS):
        record = MECHANICS[entry]
        name = record.get("name") or ""
        text = _pinned_bible_text(entry, name)
        if text is None:
            continue
        printed, free = _printed_cost_pairs(text)
        if not printed and not free:
            continue
        compared.append(entry)
        typed = _typed_cost_pairs(record)
        if free:
            if typed:
                actual.add((entry, "free", tuple(sorted(typed))))
        elif not printed <= typed:
            actual.add((entry, tuple(sorted(printed)), tuple(sorted(typed))))
    assert compared
    assert actual == KNOWN_COST_MISMATCHES, (
        "printed-vs-typed cost mismatches differ from the pinned known-debt list: "
        f"new or changed {sorted(actual - KNOWN_COST_MISMATCHES, key=lambda row: row[0])}; "
        f"pinned rows now fixed or changed {sorted(KNOWN_COST_MISMATCHES - actual, key=lambda row: row[0])}. "
        "Fix the typed row in a data branch; when a pinned row is fixed, delete its line "
        "from KNOWN_COST_MISMATCHES."
    )
