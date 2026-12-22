"""Exercise the Bible switch through the authority generator with synthetic sources."""
import copy
import hashlib
import json
import re
from pathlib import Path

import pytest

from bible_sections import STORE_PATH, anchored_section
from catalog.service import BACKGROUND_AUTHORITY, CoreCatalogImporter
from factory_authoring.insight_sources import INSIGHT_KIND
from factory_authoring.typed_mechanics import dice_for_cl
from factory_authoring.player_rules import build_player_text, card_sha, project_player_card
from non_aspect_authority import subpath_excerpts
from tools import build_typed_mechanics_authority as builder
from tools import typed_mechanics_helpers as helper
from combat.typed_numbers import authority_mechanics
from non_aspect_authority.subpath_excerpts import bible_section, resolve_bible
from non_aspect_authority.background_route_links import BACKGROUND_ROUTE_IDS, ROUTE_TARGETS

_Q = "tianxia.subpath.qi."
_QI_BIBLE = "03_paths_and_subpaths/02_qi_cultivation_subpaths.md"

# PATHQI1A: typed-vs-pinned-Bible rows (Wang RATCHET1). Each row names the
# entry and the printed Bible location; the test reads the printed amount from
# the pinned Bible and confirms the typed record carries it.
# kind "cost": (kind, entry, heading, resource, amount)
# kind "dice": (kind, entry, heading, line fragment, die text, count, sides)
_COST_RESOURCE_LABEL = {"qi": "Qi", "gale_momentum": "Gale Momentum"}
TYPED_VS_BIBLE = [
    ("cost", "tianxia.path.qi_cultivation.feature.qi_armor", "CL 5 — Qi Armor", "qi", 2, "01_cultivators_handbook/05_qi_cultivation.md"),
    ("cost", "tianxia.subpath.qi.five_elements_cultivator.feature.grand_fusion", "CL10 — Grand Fusion", "qi", 2),
    ("cost", "tianxia.subpath.qi.yin_yang_cultivator.feature.balanced_flow", "CL3 — Balanced Flow", "qi", 2),
    ("cost", "tianxia.subpath.qi.storm_soul_cultivator.feature.lightning_reflexes", "CL10 — Lightning Reflexes", "qi", 2),
    ("cost", "tianxia.subpath.qi.mountain_core_cultivator.feature.root_of_the_mountain", "CL14 — Root of the Mountain", "qi", 3),
    ("cost", "tianxia.subpath.qi.tea_sage_cultivator.feature.corrective_pour", "CL6 — Corrective Pour", "qi", 2),
    ("cost", "tianxia.subpath.qi.tea_sage_cultivator.feature.grandmaster_infusion", "CL14 — Grandmaster Infusion", "qi", 5),
    ("cost", "tianxia.subpath.qi.kiln_cultivator.feature.emergency_vessel", "CL14 — Emergency Vessel", "qi", 3),
    ("cost", "tianxia.subpath.qi.hearthfire_cultivator.feature.homefire_recovery", "CL6 — Homefire Recovery", "qi", 1),
    ("cost", "tianxia.subpath.qi.bell_tower_cultivator.feature.alarm_resonance", "CL6 — Alarm Resonance", "qi", 2),
    ("cost", "tianxia.subpath.qi.spear_meridian_cultivator.feature.spear_conduction", "CL3 — Spear Conduction", "qi", 1),
    ("cost", "tianxia.subpath.qi.spear_meridian_cultivator.feature.long_dragon_thrust", "CL6 — Long Dragon Thrust", "qi", 3),
    ("cost", "tianxia.subpath.qi.spear_meridian_cultivator.feature.nine_gate_exploitation", "CL10 — Nine-Gate Exploitation", "qi", 2),
    ("cost", "tianxia.subpath.qi.orbiting_shield_warden.feature.shield_constellation", "CL10 — Shield Constellation", "qi", 3),
    ("cost", "tianxia.subpath.qi.saber_wind_cultivator.feature.crescent_wind", "CL6 — Crescent Wind", "qi", 2),
    ("cost", "tianxia.subpath.qi.saber_wind_cultivator.feature.crescent_wind", "CL6 — Crescent Wind", "gale_momentum", 1),
    ("cost", "tianxia.subpath.qi.heaven_anvil_maul_cultivator.feature.heaven_anvil_impact", "CL3 — Heaven-Anvil Impact", "qi", 1),
    ("cost", "tianxia.subpath.qi.nine_arts_transcendent_cultivator.feature.nine_arts_convergence", "CL14 — Nine Arts Convergence", "qi", 2),
    ("cost", "tianxia.subpath.qi.nine_arts_transcendent_cultivator.feature.transcendent_synthesis", "CL18 — Transcendent Synthesis", "qi", 8),
    ("cost", "tianxia.subpath.qi.sigil_scribe.feature.stored_technique", "CL6 — Stored Technique", "qi", 1),
    ("cost", "tianxia.subpath.qi.sigil_scribe.feature.breathing_sigil", "CL14 — Breathing Sigil", "qi", 5),
    ("cost", "tianxia.subpath.qi.sigil_scribe.feature.living_sigil", "CL18 — Living Sigil", "qi", 7),
    ("cost", "tianxia.subpath.qi.alchemical_cultivator.feature.healing_pill_mastery", "CL14 — Healing-Pill Mastery", "qi", 2),
    ("cost", "tianxia.subpath.qi.cultivator_of_seals.feature.sealing_mark", "CL10 — Sealing Mark", "qi", 5),
    ("cost", "tianxia.subpath.qi.paper_cultivator.feature.folded_familiar", "CL3 — Folded Familiar", "qi", 1),
    ("cost", "tianxia.subpath.qi.calligraphy_cultivator.feature.scroll_of_storage", "CL6 — Scroll of Storage", "qi", 2),
    ("dice", "tianxia.subpath.qi.five_elements_cultivator.feature.grand_fusion", "CL10 — Grand Fusion", "takes an additional", "3d8", 3, 8),
    ("dice", "tianxia.subpath.qi.shugenja.feature.elemental_prayer", "CL3 — Elemental Prayer", "Damage is", "2d8", 2, 8),
    ("dice", "tianxia.subpath.qi.shugenja.feature.elemental_prayer", "CL3 — Elemental Prayer", "Damage is", "3d8", 3, 8),
    ("dice", "tianxia.subpath.qi.harvest_cultivator.feature.seed_of_restoration", "CL14 — Seed of Restoration", "The Ward regains", "2d8", 2, 8),
    ("dice", "tianxia.subpath.qi.mountain_cleaving_greatblade_cultivator.feature.broadside_mountain_sweep", "CL6 — Broadside Mountain Sweep", "Deal an additional", "2d8", 2, 8),
    ("dice", "tianxia.subpath.qi.iron_rain_cavalry_saber_cultivator.feature.break_the_infantry_line", "CL6 — Break the Infantry Line", "Deal an additional", "2d8", 2, 8),
    ("dice", "tianxia.subpath.qi.ninpo_adept.feature.hidden_strike", "CL10 — Hidden Strike", "deal an additional", "2d6", 2, 6),
]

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
    found = set()
    for key in ("effects", "options", "modifier"):
        _typed_dice(record.get(key), found)
    return found


ALPHA = "insight.alpha"
BETA = "TAL_AIR_BETA"
GAMMA = "TAL_AIR_GAMMA"
DELTA = "TAL_AIR_DELTA"
ABSENT = "TAL_AIR_ABSENT"
INSIGHT_PATH = "05_cultivation_insights/01_path_and_general_insights.md"
ALPHA_TEXT = "#### Alpha\nGain 2 temporary hit points."
DELTA_TEXT = "#### Delta\nGain +5 AC."


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def bible(root, alpha_text=ALPHA_TEXT):
    files = {
        "01_cultivators_handbook/14_origin_insights.md": "# Origins\n\n### 1. Lantern Keeper\nRead a lantern signal.\n",
        "03_paths_and_subpaths/01_body_refining_subpaths.md": "# Empty\n",
        "03_paths_and_subpaths/02_qi_cultivation_subpaths.md": "# Empty\n",
        "03_paths_and_subpaths/03_spirit_awakening_traditions.md": "# Empty\n",
        "04_methods_and_foundations/02_foundations_rules_and_catalog.md": "# Empty\n",
        INSIGHT_PATH: "# Insights\n" + "\n" * 16 + alpha_text + "\n---\n",
        # Beta and Gamma have no printed passage here: a record with a Bible passage takes that
        # passage (OLDTEXT1), so only a record with none keeps its catalog wording.
        "02_aspects_of_the_dao/01_air.md": "# Air\n" + "\n" * 16 + DELTA_TEXT + "\n---\n",
    }
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
    (root / "PIN.txt").write_text("Synthetic Bible\n" + "".join(
        f"{digest(content)}  {name}\n" for name, content in files.items()), encoding="utf-8")


def test_reviewed_bible_switch_and_gap(tmp_path, monkeypatch):
    root = tmp_path / "authority/bible"
    bible(root)
    monkeypatch.setattr(subpath_excerpts, "APP", tmp_path)
    monkeypatch.setattr(subpath_excerpts, "BIBLE_ROOT", root)
    old = {ALPHA: "#### Alpha\nOld alpha.", BETA: "#### Beta\nGain +3 AC.",
           GAMMA: "#### Gamma\nOld gamma.", DELTA: "#### Delta\nGain +3 AC.",
           ABSENT: "#### Absent\nNo match."}
    rows = [{"id": key, "name": text.splitlines()[0][5:], "kind": "talent", "aspect_id": "air",
             "text": text, "source": {"path": "catalog.md", "text_sha256": digest(text)}}
            for key, text in old.items()]
    rows[0].update(kind=INSIGHT_KIND, aspect_id=None, insight_selectable=True)
    gathers = []

    def gather(**_kwargs):
        gathers.append(True)
        return copy.deepcopy(rows)

    monkeypatch.setattr(helper, "_gather_sources", gather)
    alpha = helper.bible_text(ALPHA)
    assert alpha == (ALPHA_TEXT, {
        "path": "authority/bible/" + INSIGHT_PATH, "line": 18, "end_line": 19,
        "file_sha256": digest((root / INSIGHT_PATH).read_text(encoding="utf-8")),
        "text_sha256": digest(ALPHA_TEXT),
    })
    assert helper.bible_text(DELTA)[0] == DELTA_TEXT
    gathers.clear()

    delta_clarified = build_player_text({DELTA: DELTA_TEXT})["records"][DELTA]
    alpha_effect = {"type": "temp_hp", "flat": 2, "applies_to": "self", "evidence": "Gain 2 temporary hit points."}
    finals = {
        ALPHA: {**dict.fromkeys(helper._FINAL_FIELDS), "text_sha256": digest(ALPHA_TEXT),
                "activation": {"economy": "passive"}, "effects": [alpha_effect], "riders": []},
        BETA: {"text_sha256": digest(old[BETA]), "riders": [],
               "effects": [{"type": "ac_bonus", "flat": 3, "applies_to": "self", "evidence": "Gain +3 AC.",
                            "duration": "until_start_of_next_turn"}]},
        DELTA: {"text_sha256": digest(DELTA_TEXT), "riders": []},
    }
    for name, data in (("REVIEWED_FINAL", {"mechanics": finals}),):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(helper, name, path)
    catalog = tmp_path / "catalog.json"
    catalog.write_text('{"memberships": [], "talents": []}', encoding="utf-8")
    for name, path in {"APP": tmp_path, "CATALOG": catalog, "OUTPUT": tmp_path / "authority.json",
                       "RULES_TEXT": tmp_path / "rules_text.json"}.items():
        monkeypatch.setattr(builder, name, path)
    for name in ("REVIEWS", "SPLITS",
                 "RESOURCE_DEFINITIONS", "TRIGGER_READINGS"):
        monkeypatch.setattr(builder, name, tmp_path / name)

    mappings = tmp_path / "combat/rules/option_text_sources.json"
    mappings.parent.mkdir(parents=True)
    mappings.write_text("{}", encoding="utf-8")
    profiles = mappings.with_name("native_art_profiles.json")
    profiles.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(builder, "NATIVE_PROFILES", profiles)
    # The corpus-wide Method, tool, Background and Immortal Art registration reads
    # the real pinned Bible and registry, which this synthetic tree does not carry.
    # It is covered on real data by tests/test_bible_section_store.py.
    monkeypatch.setattr(builder, "compile_catalog_sections", lambda sections: None)
    monkeypatch.setattr(builder, "compile_immortal_feature_sections", lambda sections: None)

    assert builder.main() == 0
    assert len(gathers) == 1
    generated = json.loads(builder.OUTPUT.read_text(encoding="utf-8"))
    mechanics = generated["mechanics"]
    rules = json.loads(builder.RULES_TEXT.read_text(encoding="utf-8"))

    # Switching from different catalog text must admit the complete Insight review.
    assert rules[ALPHA] == ALPHA_TEXT
    assert mechanics[ALPHA]["source"] == alpha[1] and mechanics[ALPHA]["bible"] is True
    assert mechanics[ALPHA]["typing_status"] == "reviewed_final"
    assert mechanics[ALPHA]["effects"] == [alpha_effect]

    # Unswitched Beta keeps the catalog wording and its reviewed typing as-is.
    assert rules[BETA] == old[BETA]
    assert mechanics[BETA]["source"] == {"path": "catalog.md", "text_sha256": digest(rules[BETA])}
    assert mechanics[BETA]["typing_status"] == "reviewed_final"
    assert mechanics[BETA]["effects"] == finals[BETA]["effects"]
    assert "bible" not in mechanics[BETA]
    for key in (GAMMA, ABSENT):
        assert rules[key] == old[key] and "bible" not in mechanics[key]

    # Delta's card is the clarified text projected from the Bible passage itself.
    assert mechanics[DELTA]["bible"] is True and rules[DELTA] == DELTA_TEXT
    # The card binds to the clarified text projected from the Bible passage
    # (rules[DELTA]) at read time.
    card = project_player_card(delta_clarified, rules[DELTA])
    assert card["reviewed"] is False and card["summary"] == "Gain +5 AC."

    root2 = tmp_path / "two"
    other_alpha = ALPHA_TEXT.replace("Gain 2", "Gain 4")
    bible(root2, other_alpha)
    monkeypatch.setattr(subpath_excerpts, "BIBLE_ROOT", root2)
    assert helper.bible_text(ALPHA)[0] == other_alpha


def _cost_lines(section):
    return [ln for ln in section.splitlines() if "**Cost:**" in ln or "**Additional Cost:**" in ln]


def _printed_cost_amount(line, amount, resource):
    label = _COST_RESOURCE_LABEL.get(resource)
    assert label, f"no printed label for resource {resource!r}"
    return f"{amount} {label}" in line or f"{amount} additional {label}" in line


def test_path_qi_costs_and_dice_match_the_pinned_bible():
    """PATHQI1A: each Path qi row's typed cost/dice matches the printed Bible line."""
    mechanics = authority_mechanics()
    for row in TYPED_VS_BIBLE:
        kind = row[0]
        if kind == "cost":
            _, entry, heading, resource, amount = row[:5]
            section = bible_section(row[5] if len(row) > 5 else _QI_BIBLE, heading).text
            lines = _cost_lines(section)
            label = _COST_RESOURCE_LABEL.get(resource)
            assert lines, f"{entry}: no cost line in {heading!r}"
            cost_line = next((ln for ln in lines if _printed_cost_amount(ln, amount, resource)), None)
            assert cost_line is not None, (
                f"{entry}: printed cost {amount} {label!r} not found in {heading!r}; cost lines: {lines!r}")
            record = mechanics.get(entry)
            assert record, entry
            assert (resource, amount) in _typed_costs(record), (entry, resource, amount, _typed_costs(record))
        elif kind == "dice":
            _, entry, heading, fragment, die_text, count, sides = row
            section = bible_section(_QI_BIBLE, heading).text
            line = next((ln for ln in section.splitlines() if fragment in ln), None)
            assert line is not None, f"{entry}: fragment {fragment!r} not in {heading!r}"
            assert die_text in line, f"{entry}: {die_text} not on line carrying {fragment!r}: {line!r}"
            record = mechanics.get(entry)
            assert record, entry
            assert (count, sides) in _effects_dice(record), (entry, die_text, _effects_dice(record))
        else:
            raise AssertionError(f"unknown row kind {kind!r}")


def test_stale_final_keeps_the_bible_text_unless_bound_to_the_bible_text(tmp_path, monkeypatch):
    """A final left behind by an earlier pin must not pull an older wording back (BIBLEREPIN3)."""
    bible_texts = {"form.old_pin": "#### Stone Step\nPinned wording now.",
                   "form.plain": "#### River Step\nMove 3 squares.",
                   "form.struck": "#### Cloud Step\nMove 4 squares.\nStruck line."}

    def pinned(key):
        text = bible_texts[key]
        return text, {"path": "authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md", "line": 1,
                      "end_line": 2, "file_sha256": digest(key), "text_sha256": digest(text)}

    def gather():
        return [{"id": key, "name": key, "kind": "subpath_feature", "aspect_id": None, "text": pinned(key)[0],
                 "source": dict(pinned(key)[1]), "bible": True} for key in bible_texts]

    struck = bible_texts["form.struck"].removesuffix("\nStruck line.")
    finals = {"form.old_pin": {"text_sha256": digest("#### Stone Step\nPinned wording before.")},
              "form.plain": {"text_sha256": digest(bible_texts["form.plain"])},
              "form.struck": {"text_sha256": digest(struck)}}
    edits = {"form.struck": {"remove": ["Struck line."]}}
    for name, data in (("REVIEWED_FINAL", {"mechanics": finals}),):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(helper, name, path)
    monkeypatch.setattr(helper, "APP", tmp_path)
    monkeypatch.setattr(helper, "_gather_sources", gather)
    monkeypatch.setattr(helper, "resolve_bible", lambda key, text: pinned(key))

    rows = {row["id"]: row for row in helper.sources()}

    # Bound to neither the Bible text nor its owner-edited form: the row stays on the pinned Bible text.
    assert (rows["form.old_pin"]["text"], rows["form.old_pin"]["source"]) == pinned("form.old_pin")
    assert rows["form.old_pin"]["bible"] is True
    # Bound to the plain Bible text: the row stays on it, Bible flag and citation included.
    assert (rows["form.plain"]["text"], rows["form.plain"]["source"]) == pinned("form.plain")
    assert rows["form.plain"]["bible"] is True
    # Bound to neither the pinned text nor any other: the row stays on the pinned Bible text.
    assert (rows["form.struck"]["text"], rows["form.struck"]["source"]) == pinned("form.struck")
    assert rows["form.struck"]["bible"] is True


BIBLE = Path(__file__).resolve().parents[1] / "authority/bible/02_aspects_of_the_dao/49_the_piercing_needle.md"


@pytest.mark.skipif(not BIBLE.exists(), reason="the pinned Bible is not part of the public export")
def test_the_piercing_needle_bible_lines_still_print_what_the_typed_rules_carry():
    text = BIBLE.read_text(encoding="utf-8")
    assert "For **`½ PB` rounds** (rounded up), the target **loses Resistance" in text
    assert "1 temporary level of Exhaustion** for **`½ PB` rounds" in text
    assert "suffers **`−2` to all saving throws** for **`PB` rounds" in text
# Typed-vs-Bible rows (CONDAPPLY1F5): one row per mechanic id, keyed by id. The save, dice and
# condition words in "line" rows are read from the pinned Bible line itself; "periodic" rows also
# pin the gated start-of-turn damage shape; "dice_by_cl" rows pin one option's CL dice bands.
TYPED_APP = Path(__file__).resolve().parents[1]
TYPED_AUTHORITY = TYPED_APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
TYPED_BIBLE = TYPED_APP / "authority/bible"
TYPED_CONDITIONS = TYPED_APP / "combat/rules/typed_conditions.json"


def test_typed_conditions_has_no_duplicate_keys():
    """A repeated key in typed_conditions.json is silently dropped by every JSON reader (the last
    copy wins), so an owner's edit to the first copy would never reach the table. A merge that
    adds a row main already carries must not leave both copies behind."""
    duplicates = []

    def no_duplicates(pairs):
        seen = set()
        for key, _value in pairs:
            if key in seen:
                duplicates.append(key)
            seen.add(key)
        return dict(pairs)

    json.loads(TYPED_CONDITIONS.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates)
    assert not duplicates, (
        f"typed_conditions.json repeats keys (the later copy wins and edits to the first are "
        f"lost): {duplicates}")


TYPED_ABILITIES = {
    "strength": "STR", "dexterity": "DEX", "constitution": "CON",
    "intelligence": "INT", "wisdom": "WIS", "charisma": "CHA",
    "str": "STR", "dex": "DEX", "con": "CON", "int": "INT", "wis": "WIS", "cha": "CHA",
}
TYPED_ROWS_VS_BIBLE = [
    ("tianxia.talent.fate.words_action_30_ft_unique#curse_word", "02_aspects_of_the_dao/24_fate.md", "Curse Word", None, ("line",)),
    ("tianxia.talent.water.sovereign_oceanic_cataclysms#abyssal_pressure_seal", "02_aspects_of_the_dao/79_water.md", "Abyssal Pressure Seal", None, ("line",)),
    ("tianxia.talent.disease.epidemic_surge_symptom_cascade_plague_eruption#symptom_cascade", "02_aspects_of_the_dao/18_disease.md", "Symptom Cascade", None, ("line",)),
    ("tianxia.talent.disease.weakening_sickness_parasite_seed_symptom#weakening_sickness", "02_aspects_of_the_dao/18_disease.md", "Weakening Sickness", None, ("line",)),
    ("tianxia.talent.music.rallying_song_bonus_action_1_cp_or_expend_focus", "02_aspects_of_the_dao/48_music.md", "Rallying Song", None, ("line",)),
    ("tianxia.talent.sound.core_sonic_devastation_forbidden_silence#sonic_cage", "02_aspects_of_the_dao/65_sound.md", "Sonic Cage", None, ("line", "periodic")),
    ("tianxia.talent.alchemy.poison_pill_recipe_volatile", "02_aspects_of_the_dao/02_alchemy.md", "Poison Pill", "Venom Pill", ("dice_by_cl",)),
    ("tianxia.talent.alchemy.poison_pill_recipe_volatile", "02_aspects_of_the_dao/02_alchemy.md", "Poison Pill", "Nerve Pill", ("dice_by_cl",)),
    ("tianxia.talent.alchemy.poison_pill_recipe_volatile", "02_aspects_of_the_dao/02_alchemy.md", "Poison Pill", "Rotting Pill", ("dice_by_cl",)),
    ("TAL_FORCE_SET_ANCHOR", "02_aspects_of_the_dao/28_force.md", "Set Anchor", None, ("mark",)),
    # RETYPE106: Dawn Ward is parked, not retyped. The Bible bullet (55_radiance.md:48) prints
    # 1d10 + key mod (3d8 at CL 10) and Disadvantage on an Unclean attacker's next attack, while
    # the bound catalog text prints CL-band 1d8/2d8/3d8 dice and a +PB clause for Necrotic,
    # Radiant, Psychic-from-fear-or-possession, or Unclean-attacker damage. The reduction path
    # reads only_damage_types for the PB addend; no existing field gates a damage_modifier on
    # attacker kind or on a fear/possession damage source, so those clauses stay riders for
    # Karpal's new form. The park pins the typed reduction exactly as built on main.
    ("tianxia.talent.radiance.dawn_ward_ward_reaction_when_you_or_ally_within_30_ft_is_hit_1_cp", "02_aspects_of_the_dao/55_radiance.md", "Dawn Ward", None, ("dawn_ward_parked",)),
    # RETYPE80 parked: the Bible prints a willing bond mode, not a fight effect
    # (69_spirit_companions.md:23, 1-mile telepathy and constant direction sense).
    # No reviewed-final field or typed effect kind on main carries communication
    # or direction-known, so the row stays RIDERS_ONLY until Karpal designs that
    # form; this row pins the printed clauses and the inert shape.
    ("TAL_SPIRIT_COMPANIONS_COVENANT_BOND", "02_aspects_of_the_dao/69_spirit_companions.md", "Covenant Bond", None, ("parked",)),
    # FULLCOV1: stamped FULL (its reviewed_final row carried riders: []
    # before that field was stripped). The Bible entry is a ### heading
    # (01_air.md:71), so this row pins coverage and GM lines, not a bullet.
    ("tianxia.talent.air.feather_fall_breath_sky_step", "02_aspects_of_the_dao/01_air.md", "Feather-Fall Breath", None, ("full_stamped",)),
]

_typed_mechanics_cache = None


def _typed_mechanics():
    global _typed_mechanics_cache
    if _typed_mechanics_cache is None:
        _typed_mechanics_cache = json.loads(TYPED_AUTHORITY.read_text(encoding="utf-8"))["mechanics"]
    return _typed_mechanics_cache


def _typed_bible_line(path, name):
    for line in (TYPED_BIBLE / path).read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith(f"- **{name}"):
            return line
    raise AssertionError(f"{name} is not printed as a bullet in {path}")


def _typed_walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _typed_walk(child)
    elif isinstance(value, list):
        yield value
        for child in value:
            yield from _typed_walk(child)


def _typed_record_dice(effects):
    """Every die a record carries: a dice spec, or a CL-scaling row [min CL, max CL, count, sides]."""
    found = set()
    for node in _typed_walk(effects):
        if isinstance(node, dict) and isinstance(node.get("dice"), dict):
            spec = node["dice"]
            if isinstance(spec.get("count"), int) and isinstance(spec.get("sides"), int):
                found.add((spec["count"], spec["sides"]))
        elif (isinstance(node, list) and len(node) == 4 and all(isinstance(part, int) for part in node)
              and node[2] and node[3]):
            found.add((node[2], node[3]))
    return found


@pytest.mark.parametrize(
    "talent_id,bible_path,name,option_label,checks", TYPED_ROWS_VS_BIBLE,
    ids=[row[0] if row[3] is None else f"{row[0]}:{row[3]}" for row in TYPED_ROWS_VS_BIBLE])
def test_typed_rows_carry_their_bible_line(talent_id, bible_path, name, option_label, checks):
    record = _typed_mechanics()[talent_id]
    line = _typed_bible_line(bible_path, name) if "line" in checks or "periodic" in checks or "parked" in checks else None

    if "line" in checks:
        effects = record["effects"]
        printed_save = re.search(
            r"\b(Strength|Dexterity|Constitution|Intelligence|Wisdom|Charisma|Str|Dex|Con|Int|Wis|Cha) save",
            line, re.IGNORECASE)
        if printed_save:
            wanted = TYPED_ABILITIES[printed_save.group(1).lower()]
            assert any(str(node.get("ability", "")).upper() == wanted
                       for node in _typed_walk(effects) if isinstance(node, dict) and node.get("type") == "save"), (talent_id, wanted)

        for count, sides in {(int(c), int(s)) for c, s in re.findall(r"(\d+)d(\d+)", line)}:
            assert (count, sides) in _typed_record_dice(effects), (talent_id, count, sides)

        vocabulary = set(json.loads(TYPED_CONDITIONS.read_text(encoding="utf-8"))["conditions"])
        serialized = json.dumps(effects).lower()
        for word in re.findall(r"[A-Z][a-z]+", line):
            if word.lower() in vocabulary:
                assert word.lower() in serialized, (talent_id, word.lower())

    if "periodic" in checks:
        effects = record["effects"]
        restrained = [node for node in _typed_walk(effects) if isinstance(node, dict)
                      and node.get("type") == "condition" and node.get("condition") == "restrained"]
        assert restrained, "Sonic Cage does not restrain its target"
        assert not any("repeat_save" in node for node in restrained), "the Bible grants no repeat save against Sonic Cage"

        periodic = [node for node in _typed_walk(effects) if isinstance(node, dict)
                    and node.get("type") == "periodic_damage_state"]
        assert periodic, "Sonic Cage does not carry its start-of-turn damage"
        assert all(node.get("requires_condition") == "restrained" for node in periodic), periodic

        printed = {(int(count), int(sides)) for count, sides in re.findall(r"(\d+)d(\d+)", line)}
        assert printed, "the Bible line prints no damage dice"
        damages = [damage for node in periodic for damage in node.get("damage", [])]
        assert damages, "the periodic damage state has no damage row"
        for damage in damages:
            dice = damage.get("dice", {})
            assert (dice.get("count"), dice.get("sides")) in printed, (dice, printed)
            assert "thunder" in [kind.lower() for kind in damage.get("damage_types", [])], damage

    if "mark" in checks:
        section = bible_section(bible_path, name).text
        printed = re.search(r"Range:\*\* (\d+) ft", section)
        assert printed, f"{talent_id}: no printed range in {name!r}"
        assert record["range"]["feet"] == int(printed.group(1)), talent_id
        marks = [node for node in record["effects"] if node.get("type") == "mark"]
        assert marks and marks[0].get("mark") == "Pressure Anchor", talent_id
        assert marks[0].get("applies_to") in ("ally", "allies"), talent_id
        assert (marks[0].get("duration") or {}).get("kind") == "until_removed", talent_id
        authority = json.loads(TYPED_AUTHORITY.read_text(encoding="utf-8"))
        cap = authority["resources"]["pressure anchor"]
        assert cap["kind"] == "mark" and cap["max"] == "pb", cap

    if "dawn_ward_parked" in checks:
        # Parked state (RETYPE106): the Bible line still prints its own dice, which the typed
        # record does not carry, so this row deliberately uses its own check name instead of
        # "line". Pinning the divergence here means a future Karpal retype (attacker-kind gate
        # on the reduction, or a ruling that the Bible bullet governs the dice) must update
        # this row consciously instead of the typed reduction changing silently.
        printed = _typed_bible_line(bible_path, name)
        assert "1d10" in printed, talent_id
        assert record.get("coverage") == "CORE_WITH_RIDERS", talent_id
        effects = record["effects"]
        assert [node.get("type") for node in effects] == ["damage_modifier", "damage_modifier"], talent_id
        assert all(node.get("applies_to") == "ally" for node in effects), talent_id
        assert effects[0].get("dice_by_cl") == [[1, 9, 1, 10], [10, 20, 3, 8]], talent_id
        assert effects[0].get("formula") == "key_ability_modifier", talent_id
        assert effects[1].get("formula") == "pb", talent_id
        assert effects[1].get("only_damage_types") == ["necrotic", "radiant"], talent_id
        assert not any(node.get("type") == "disadvantage"
                       for node in _typed_walk(effects) if isinstance(node, dict)), talent_id
        # OLDDATATEXT3D: stored rider prose is gone; the parked clause's only
        # remaining text is the Bible line above (which never carried the old
        # catalog rider wording), so no rider phrase is pinned here.

    if "dice_by_cl" in checks:
        options = {option["label"]: option for option in record["options"]}
        on_fail = options[option_label]["effects"][0]["on_fail"]
        damage = next(row for row in on_fail if row.get("type") == "damage")
        table = damage["dice_by_cl"]
        assert dice_for_cl(table, 5) == {"count": 6, "sides": 8}, "CL 5 is the start of the Poison Pill's legal range"
        assert dice_for_cl(table, 9) == {"count": 6, "sides": 8}
        assert dice_for_cl(table, 10) == {"count": 8, "sides": 8}
        assert dice_for_cl(table, 15) == {"count": 10, "sides": 8}

    if "parked" in checks:
        # RETYPE80: printed at 69_spirit_companions.md:23 as a willing bond mode
        # with 1-mile simple telepathy and constant direction sense. No typed
        # effect kind or reviewed-final field on main carries communication or
        # direction-known, and the record prints no action, cost or save to
        # type, so it stays inert RIDERS_ONLY until Karpal designs that form.
        assert "telepathy" in line and "direction" in line, line
        assert record["source"]["path"] == "authority/bible/" + bible_path, talent_id
        assert record["source"]["line"] == 23, talent_id
        assert record["coverage"] == "RIDERS_ONLY", talent_id
        assert record["effects"] == [], talent_id
        assert record["activation"]["economy"] == "passive", talent_id
        # OLDDATATEXT3D: stored rider prose is gone (the GM clause reads the
        # Bible line asserted above at compile time), so only the inert
        # typed shape remains pinned here.

    if "full_stamped" in checks:
        # FULLCOV1: a stamped reviewed_final mechanic builds as FULL with
        # no rider GM lines, so the table does not dump its Bible entry
        # as manual clauses (factory_compiler._gm_lines and
        # tabletop_service._combat_preview both key that dump off
        # non-FULL coverage).
        from combat.factory_compiler import _gm_lines as shown_gm_lines
        from combat.tabletop_service import _combat_preview

        assert record["typing_status"] == "reviewed_final", talent_id
        assert record["coverage"] == "FULL", talent_id
        assert not record.get("riders"), talent_id
        assert shown_gm_lines(record.get("riders"), record, record.get("effects") or []) == [], talent_id
        preview = _combat_preview(record)
        assert preview and not preview["gm"] and not preview["text"], talent_id


# RETYPE92 build-time rows: acquisition belongs to the character compiler, so the
# fight-table record carries no combat effect. The builder skips a reviewed final
# silently (stderr only) when its printed text drifts, so pin the reviewed status.
RETYPE92_BUILD_ROWS = [
    "tianxia.talent.weapons.arsenal_student_repeatable",
    "SOURCE_BASE_SOURCE_TRAINING",
    "insight.expanded-dantian",
]


def test_retype92_build_rows_stay_reviewed_riders():
    mechanics = _typed_mechanics()
    for talent_id in RETYPE92_BUILD_ROWS:
        record = mechanics[talent_id]
        assert record["typing_status"] == "reviewed_final", talent_id
        assert record["coverage"] == "RIDERS_ONLY", talent_id
        assert record["effects"] == [], talent_id
        # OLDDATATEXT3D: rider strings are no longer stored; the GM clause
        # reads the printed entry at compile time (coverage stays
        # RIDERS_ONLY above, which is what keeps it a GM clause).
        assert not record.get("riders"), talent_id


def test_olddata_landed_fate_glass_clauses():
    """OLDDATAODRC2 (Bible 24_fate.md / 30_glass.md, PIN-verified): the structured
    fields behind the clauses that landed in riders_lane9. Gameplay readers for
    these forms live in test_save_against / test_check_modes / test_zones /
    test_p15_save_condition_duration; this pins the data they read."""
    mechanics = _typed_mechanics()

    def nodes(mechanic_id):
        return [node for node in _typed_walk(mechanics[mechanic_id]["effects"]) if isinstance(node, dict)]

    # Twist of Fate: Fate Die by realm breakthroughs (CL 5/10/15), not 5/11/17.
    twist = next(node for node in nodes("TAL_FATE_TWIST_OF_FATE") if node.get("type") == "roll_die")
    assert twist["die_by_cl"] == [[1, 4, 4], [5, 9, 6], [10, 14, 8], [15, 20, 10]]

    # Rewrite the Disaster: +1 Heaven's Notice (shared CL 15 heading), not 2.
    gains = [node for node in nodes("tianxia.talent.fate.calamity_finds_a_path_rewrite_the_disaster#rewrite_the_disaster") if node.get("type") == "gain_resource"]
    assert [node.get("flat") for node in gains] == [1]

    # Purity Edict: aura grows 10/15/20/25 at CL 1/5/11/17 and the Wisdom/death-save
    # advantage is the zone inside rule (a standalone death_save advantage granted
    # no Wisdom saves).
    purity = mechanics["tianxia.talent.fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#purity_edict"]
    assert purity["area"]["size_ft_by_cl"] == [[1, 4, 10], [5, 10, 15], [11, 16, 20], [17, 20, 25]]
    purity_zone = next(node for node in nodes("tianxia.talent.fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#purity_edict") if node.get("type") == "zone")
    rule = purity_zone["inside"][0]["rule"]
    assert rule["save_against"] == {"mode": "ADVANTAGE", "against": [], "abilities": ["WIS"], "next": False}
    assert rule["death_save_mode"] == {"mode": "ADVANTAGE", "first": False}
    assert not any(node.get("type") == "advantage" for node in nodes("tianxia.talent.fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#purity_edict"))

    # Quiet Mandate Edict: Deafened is the inside rule's cant_hear (continuous, not a
    # cast-time snapshot) and no Thunder Resistance the Bible never grants.
    quiet_zone = next(node for node in nodes("tianxia.talent.fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#quiet_mandate_edict") if node.get("type") == "zone")
    assert quiet_zone["inside"][0]["rule"] == {"silenced": True, "cant_hear": True}
    assert not any(node.get("type") == "resistance" for node in nodes("tianxia.talent.fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#quiet_mandate_edict"))
    assert mechanics["tianxia.talent.fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#quiet_mandate_edict"]["area"]["size_ft_by_cl"] == \
        [[1, 4, 10], [5, 10, 15], [11, 16, 20], [17, 20, 25]]

    # Moving Star Auspice: Unconscious is in the advantage's against list, not only its prose.
    moving = next(node for node in nodes("tianxia.talent.fate.auspices_action_in_combat_or_10_min_rite_touch_conc_1_hour_1_cp#moving_star_auspice") if node.get("type") == "advantage")
    assert moving["roll_target"]["against"] == ["incapacitated", "paralyzed", "stunned", "unconscious"]

    # Freedom Word: the advantage reaches escape checks only (hazards), not every
    # Strength/Dexterity check.
    freedom = next(node for node in nodes("tianxia.talent.fate.words_action_30_ft_unique#freedom_word") if node.get("type") == "advantage")
    assert freedom["hazards"] == ["grappled", "restrained"]

    # Jinxed Name: the failed-save curse repeats its Charisma save at turn end.
    jinxed = next(node for node in nodes("tianxia.talent.fate.words#jinxed_name")
                  if node.get("type") == "condition" and node.get("condition") == "jinxed_name"
                  and node.get("expires_on") == "CONCENTRATION_END")
    assert jinxed["repeat_save"] == {"ability": "CHA", "when": "end"}

    # Living Pane Sutra: one Blinded-save advantage row, not the same row twice.
    blinded = [node for node in nodes("tianxia.talent.glass.living_pane_sutra_spell_line_crack")
               if node.get("type") == "advantage" and (node.get("roll_target") or {}).get("against") == ["blinded"]]
    assert len(blinded) == 1


def test_background_catalog_uses_the_authority_rows_own_printed_section(tmp_path):
    (tmp_path / "FACTORY_MANIFEST.json").write_text("{}")
    importer = CoreCatalogImporter(tmp_path)
    choices = {r["record_id"]: r for r in importer._backgrounds()}
    rows = json.loads(BACKGROUND_AUTHORITY.read_bytes())["backgrounds"]
    assert len(rows) == 31
    for row in rows:
        rid = row["background_id"]
        source = row["source"]
        assert source["path"] == "authority/bible/01_cultivators_handbook/13_backgrounds.md"
        section = anchored_section(source["path"], source["anchor"], STORE_PATH)
        assert section is not None
        record = choices[rid]
        assert record["source"] == {
            "path": source["path"], "anchor": source["anchor"], "source_hash": section["source_file_sha256"],
        }
        assert record["summary"] == section["text"]
        assert record["raw_record"]["talent_ids"] == list(BACKGROUND_ROUTE_IDS[rid])
        assert all(talent_id in choices for talent_id in BACKGROUND_ROUTE_IDS[rid])
    # Every talent a Background grants is a real catalog talent of the granted Aspect.
    catalog = json.loads((TYPED_APP / "catalog_authority/cat3/generated/catalog_authority.v1.json").read_bytes())
    owners = {row["canonical_talent_id"]: row["owning_canonical_aspect_id"] for row in catalog["talents"]}
    assert {route: owners.get(talent) for route, (_aspect, _background, talent) in ROUTE_TARGETS.items()} == {
        route: aspect for route, (aspect, _background, _talent) in ROUTE_TARGETS.items()}


# Source-path rebind (SRCREBIND1): one row per rebound family (catalog talent,
# tianxia.talent, catalog base ability, the three base-ability-source rows, a
# split child inheriting its parent). Path and line are the pinned-Bible
# location resolve_bible finds for the id; the file hash is read back from the
# pinned Bible file itself, never copied here.
SOURCE_PATH_REBOUND = [
    ("tianxia.talent.air.clear_the_air_flowing_step", "02_aspects_of_the_dao/01_air.md", 91),
    ("tianxia.talent.ink.combat_strokes_mobility#ink_cloud", "02_aspects_of_the_dao/39_ink.md", 46),
    ("AIR_BASE_GATHER_CURRENT", "02_aspects_of_the_dao/01_air.md", 31),
    ("DREAMS_BASE_DREAMSCAPE", "02_aspects_of_the_dao/19_dreams.md", 43),
    ("FLOWERS_BASE_FRAGRANCE", "02_aspects_of_the_dao/26_flowers.md", 40),
    ("GRAVITY_BASE_WEIGHTED_STRIKE", "02_aspects_of_the_dao/31_gravity.md", 34),
    ("YANG_BASE_RISING_THREAD#rising_thread", "02_aspects_of_the_dao/84_yang.md", 31),
    # BIBLEPATHS1: one representative of each pre-Bible print compendium the last
    # pending reviews cited (the rest share the same resolver and the stale-path
    # test below covers every id).
    ("tianxia.subpath.body.adamant_thunderbolt_body.feature.thunder_runs_through_bone",
     "03_paths_and_subpaths/01_body_refining_subpaths.md", 2907),
    ("tianxia.tradition.spirit.mercy_flayer.feature.painless_martyr",
     "03_paths_and_subpaths/03_spirit_awakening_traditions.md", 2664),
]

@pytest.mark.parametrize(
    "mechanic_id,bible_path,line", SOURCE_PATH_REBOUND,
    ids=[row[0] for row in SOURCE_PATH_REBOUND])
def test_rebound_source_path_names_live_bible_file(mechanic_id, bible_path, line):
    source = _typed_mechanics()[mechanic_id]["source"]
    assert source["path"] == "authority/bible/" + bible_path
    assert source["line"] == line
    bible_file = TYPED_APP / source["path"]
    assert bible_file.is_file()
    assert source["file_sha256"] == hashlib.sha256(bible_file.read_bytes()).hexdigest()
    assert 1 <= source["line"] <= len(bible_file.read_text(encoding="utf-8").splitlines())


def test_text_at_line_resolves_each_printed_block_kind():
    # Moved here in SRCREBIND1RB3: main cut test_bible_entries.py to the
    # source.path test only (SDCUT2RB3), so this branch's resolver test
    # lives with the other SRCREBIND1 Bible tests. Assertions unchanged.
    if not (subpath_excerpts.APP / "authority/bible/PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")
    air = "02_aspects_of_the_dao/01_air.md"
    death = "02_aspects_of_the_dao/16_death.md"
    by_name = {}
    for entry in subpath_excerpts.bible_entries(death):
        by_name.setdefault(entry.name, []).append(entry)
    # Heading start: the whole section, as bible_section returns it.
    assert subpath_excerpts.bible_text_at_line(air, 57) == subpath_excerpts.bible_section(air, "Cutting Wind *(Cutting)*").text
    # Bullet inside a Cultivation Level entry span: that entry's text.
    assert subpath_excerpts.bible_text_at_line(death, 57) == by_name["Grave Chill"][0].text
    # Core-rules bullet with no printed Cultivation Level (a gap, not an
    # entry): the matcher's slice of that bullet.
    dreams = subpath_excerpts.bible_text_at_line("02_aspects_of_the_dao/19_dreams.md", 23)
    assert dreams.startswith("- **Dreamscape:**")
    # Prose line under a base-ability heading: the matcher's slice from it.
    regard = subpath_excerpts.bible_text_at_line("02_aspects_of_the_dao/69_spirit_companions.md", 36)
    assert regard.startswith("Read a spirit, vessel, shrine")
    # A blank or out-of-range line names no printed text.
    with pytest.raises(ValueError):
        subpath_excerpts.bible_text_at_line(air, 2)
    with pytest.raises(ValueError):
        subpath_excerpts.bible_text_at_line(air, 10**6)


def test_a_normal_force_sheet_receives_set_and_dismiss_anchor():
    """Ownership (SETANCHOR1F1): the catalog has no Set Anchor row, so the anchor
    record grants with the Force base abilities the catalog does grant automatically
    (`granted_with` in base_ability_sources.json, read into the mechanics by the
    builder and admitted by the factory compiler when a parent id is owned). A sheet
    carrying only those automatic ids -- what the creator writes for a character who
    learns Force -- must compile to the Set Anchor action; without the grant a player
    could never place an anchor."""
    from combat.factory_compiler import compile_character

    catalog_path = TYPED_APP / "catalog_authority/cat3/generated/catalog_authority.v1.json"
    if not catalog_path.is_file():
        pytest.skip("the generated catalog is not part of the public export")
    catalog = json.loads(catalog_path.read_bytes())
    automatic = [
        row.get("runtime_component_id") or row.get("candidate_record_id")
        for row in catalog["aspect_base_ability_authority"]
        if row.get("mapped_canonical_aspect_id") == "tianxia.aspect.force" and row.get("automatic_grant")
    ]
    assert automatic, "the catalog grants Force no automatic base abilities"
    sheet = {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Body Refining", "key_ability": "STR"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 16, "modifier": 3} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Stamina", "maximum": 60},
            "armor_class": {"base_value": 14},
            "hit_points": {"maximum": 80},
            "speed": {"walking_ft": 30},
            "technique_save_dc": 16,
            "technique_attack_bonus": 8,
        },
        "path_and_subpath": {"path_record_ids": ["tianxia.path.body_refining"]},
        "equipment": [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}],
        "aspects_and_talents": {
            "aspect_record_ids": ["tianxia.aspect.force"],
            "learned_talent_record_ids": [],
            "automatic_aspect_component_record_ids": automatic,
        },
    }
    bundle = compile_character(sheet, actor_id="actor:test.setanchor")
    rows = bundle["action_catalog"]
    wanted = "TAL_FORCE_SET_ANCHOR"
    assert any(
        str(row.get("source_definition_id") or "").endswith(wanted)
        or ((row.get("parameters") or {}).get("typed") or {}).get("source") == wanted
        for row in rows
    ), f"{wanted} never reaches a normal Force sheet"


def test_base_ability_printed_as_bold_bullet_in_base_section_is_kept():
    """OLDDATAOD7RB: the cat3 base matcher keeps a component the Bible prints
    as a bold bullet under the Aspect's base section, rebuilt from that
    bullet's passage. Cushion the Blow prints as a bullet under the
    bullet-only Counterpressure heading; Persistent Darkness prints as a
    bullet under the Darkness heading (which carries its own stat line)."""
    catalog_path = TYPED_APP / "catalog_authority/cat3/generated/catalog_authority.v1.json"
    if not catalog_path.is_file():
        pytest.skip("the generated catalog is not part of the public export")
    catalog = json.loads(catalog_path.read_bytes())
    by_id = {
        row.get("runtime_component_id") or row.get("candidate_record_id"): row
        for row in catalog["aspect_base_ability_authority"]
    }
    cushion = by_id["TAL_FORCE_CUSHION_THE_BLOW"]
    assert cushion["display_name"] == "Cushion the Blow"
    assert cushion["source_provenance"]["source_path"] == \
        "authority/bible/02_aspects_of_the_dao/28_force.md"
    assert "Reduce triggering damage" in cushion["full_description"]
    persistent = by_id["TAL_DARK_PERSISTENT_DARKNESS"]
    assert persistent["display_name"] == "Persistent Darkness"
    assert persistent["source_provenance"]["source_path"] == \
        "authority/bible/02_aspects_of_the_dao/15_dark.md"
    assert "Remove Concentration" in persistent["full_description"]


# Typed-vs-Bible economy rows (COVMAP2A): moved here from the deleted
# test_command4_typed_fields.py, unchanged. Each row's typed activation.economy
# must match the economy word the pinned Bible prints for that row itself.
ECON = {"Action": "action", "Bonus Action": "bonus_action", "Reaction": "reaction",
        "No Action": "no_action", "Free Action": "free_action"}
WORD = re.compile(r"\b(Bonus Action|No Action|Free Action|Reaction|Action)\b")
LEAD_BOLD = re.compile(r"^\s*(?:[-*]\s+|\d+\.\s+)?\*\*(.*?)\*\*")
PAREN = re.compile(r"\(([^),]*)")
STAT_BOLD = re.compile(r"\*\*(.+?)\*\*")


def printed_words(span, name):
    """The printed economy words for one row, or None when the row prints none of its own."""
    lines = span.splitlines()
    anchor = next((i for i, line in enumerate(lines) if name and name in line), None)
    if anchor is None:
        return None
    line = lines[anchor]
    if line.lstrip().startswith("#"):
        paren = PAREN.search(re.sub(r"^\s*#+", "", line))
    else:
        bold = LEAD_BOLD.match(line)
        paren = PAREN.search(bold.group(1)) if bold else None
    if paren and WORD.findall(paren.group(1)):
        return WORD.findall(paren.group(1))
    if line.lstrip().startswith(("-", "*")):
        # A bullet under a parent heading prints its own economy only in its bold lead above. The heading's
        # stat line is the parent ability's word (Darkness's Action is not Persistent Darkness's), so a
        # bullet with none of its own prints no standalone economy word.
        return None
    head = next((i for i in range(anchor, -1, -1) if lines[i].startswith("#")), None)
    if head is None:
        return None
    following = [line for line in lines[head + 1:] if line.strip()]
    if not following or not following[0].lstrip().startswith("**"):
        return None
    bolds = STAT_BOLD.findall(following[0].split("|")[0])
    return WORD.findall(bolds[0]) if bolds and WORD.findall(bolds[0]) else None


# Rows whose printed own word the typed authority must match: a heading row's stat line, or a bullet whose
# bold lead prints the word. Bullet augments and modes under a parent heading print no standalone word, so
# they are not pinned here (COVMAP2AF8: inheriting the parent heading's Action hid the Persistent Darkness
# variant from every menu). Pins the 22 remaining economy fixes and the 8 rows already agreeing.
ECONOMY_TABLE = [
    "BLACKSMITH_BASE_QUENCH_THE_MARK",
    "DREAMS_BASE_DREAM_SEED",
    "DREAMS_BASE_DROWSY_THOUGHT",
    "HARVESTING_GATHERING_BASE_READ_THE_SIGN",
    "LIFE_BASE_LIFE_INITIATION",
    "PROTECTION_BASE_AEGIS",
    "PROTECTION_BASE_ARMORED_AEGIS",
    "PROTECTION_BASE_BARRIER_WARD",
    "PROTECTION_BASE_WARD",
    "TAL_ILLUSION_MISDIRECTION_RESPONSES",
    "tianxia.talent.lightning.court_of_charged_paths_domain",
    "TAL_WAX_SEAL_WOUND",
    "TAL_WAX_WAXEN_SHELL",
    "tianxia.subpath.body.jujutsu.feature.redirect_force",
    "tianxia.subpath.body.sun_piercing_bow_body.feature.sky_pinning_arrow",
    "tianxia.subpath.body.thousand_fold_steel_body.feature.quench_the_impact",
    "tianxia.subpath.body.vermilion_gate_guardian_body.feature.guardian_at_the_gate",
    "tianxia.subpath.body.white_elephant_sovereign_body.feature.shelter_beneath_the_tusks",
    "tianxia.subpath.qi.banner_cultivator.feature.advancing_standard",
    "tianxia.subpath.qi.banner_cultivator.feature.imperial_standard_of_heaven",
    "tianxia.subpath.qi.banner_cultivator.feature.rally_the_line",
    "tianxia.subpath.qi.blood_moon_execution_saber_cultivator.feature.blood_moon_falls_on_the_condemned",
    "PUPPETRY_BASE_RAISE_THE_VESSEL",
    "tianxia.talent.beastmastery.meat_shield_bonus_action_0_cp",
    "TAL_DAEMONIC_CULTIVATION_DEVOUR_ESSENCE",
    "tianxia.talent.the_piercing_needle.court_of_measured_openings_martial_domain",
    "tianxia.talent.magma.core_volcanic_cataclysms#blackglass_river",
    "tianxia.talent.magma.volcanic_control_siege_arts#lava_flow",
    "tianxia.talent.monkey_style.court_of_the_laughing_sage_domain",
    "tianxia.talent.sand.core_dune_glass_arts#devouring_dune_mouth",
    "TALISMANS_BASE_EMERGENCY_STROKE",
]


@pytest.fixture(scope="module")
def rules_text():
    return json.loads((TYPED_APP / "authority/typed_mechanics/rules_text.json").read_text(encoding="utf-8"))


def _rules_span(rules_text, key):
    """Split children read their parent passage: rules_text is keyed by parent ids."""
    return rules_text[key.split("#")[0]]


@pytest.mark.parametrize("key", ECONOMY_TABLE)
def test_typed_economy_matches_printed_own_word(key, rules_text):
    record = _typed_mechanics()[key]
    resolved = resolve_bible(key, _rules_span(rules_text, key))
    assert resolved is not None, f"{key}: no Bible span"
    words = printed_words(resolved[0], record.get("name") or "")
    assert words is not None, f"{key}: no own printed economy word"
    allowed = {ECON[word] for word in words}
    typed = record["activation"]["economy"]
    assert typed in allowed, f"{key}: printed {words}, typed {typed}"


# Augment bullets under a parent ability ride the parent's activation: Persistent Darkness and Persistent Meld
# print "(may apply on your turn after casting, no Action)" under Darkness and Meld, and Clinging Seal rides
# Press Seal's failed save. Their typed economy is therefore passive. The engine's modifier filters skip any
# modifier whose economy is an action, bonus action or reaction, so one standalone economy here silently
# removes the augment from every menu (COVMAP2AF8 hid the Persistent Darkness variant this way).
AUGMENT_BULLET_ROWS = [
    "TAL_DARK_PERSISTENT_DARKNESS",
    "TAL_DARK_PERSISTENT_MELD",
    "TAL_WAX_CLINGING_SEAL",
]


@pytest.mark.parametrize("key", AUGMENT_BULLET_ROWS)
def test_augment_bullet_rows_carry_passive_economy(key):
    record = _typed_mechanics()[key]
    typed = record["activation"]["economy"]
    assert typed == "passive", f"{key}: augment bullet carries {typed}, not passive"


# OLDDATATRAIN1 reader rows: the play readers that parse printed text follow the Bible's
# grammar now (augment bullets priced "(+N CP)" under a group heading, "starting turn
# inside" zone clauses, bullet titles and typed tags as a record's category). Rows are
# by id against the typed record and the printed text; no printed sentence is quoted.
AUGMENT_RESTORED_ROWS = [
    "TAL_DARK_PERSISTENT_DARKNESS",
    "FLOWERS_BASE_FRAGRANCE",
    "tianxia.talent.life.purification_mastery_resuscitation#break_enchantment",
    "tianxia.talent.life.deep_root_restoration_golden_marrow_meridian_repair#deep_root_restoration",
    "tianxia.talent.life.greater_mend_greater_invigorate_pulse_array_treatment#greater_invigorate",
    "tianxia.talent.life.greater_mend_greater_invigorate_pulse_array_treatment#greater_mend",
    "tianxia.talent.life.purification_mastery_resuscitation#greater_purification",
    "tianxia.talent.life.purification_mastery_resuscitation#meridian_unbinding",
    "tianxia.talent.life.purification_mastery_resuscitation#mind_cooling_pulse",
    "tianxia.talent.force.hammerfall_impact_augment_1_cp",
    "tianxia.talent.dark.pure_darkness_pitch_black",
]
NO_CONCENTRATION_ROWS = ["TAL_DARK_PERSISTENT_DARKNESS", "FLOWERS_BASE_FRAGRANCE"]
START_PRINTED_ROWS = [
    "tianxia.talent.flowers.calming_perfume_1_cp",
    "DISEASE_BASE_RAISE_THE_QUARANTINE_VEIL",
    "tianxia.talent.illusion.illusion_domain_court_of_false_premises_domain",
    "tianxia.talent.illusion.potent_phantasm_phantasm",
    "tianxia.talent.magma.volcano_sovereign_incarnation_sovereign_form",
    "tianxia.talent.yang.twofold_rising_seal_breaking_warmth_flame_mantle",
    "tianxia.talent.radiance.heavenly_radiance",
]
PROTECTED_CASES = [
    ("tianxia.talent.metal.sovereign_metal_techniques#domain_of_ten_thousand_blades", True),
    ("tianxia.talent.sword.core_sword_souls_crescents#sword_prison", False),
]


@pytest.mark.parametrize("key", AUGMENT_RESTORED_ROWS)
def test_augment_gate_reads_bible_grammar_and_typed_tags(key):
    from combat.factory_compiler import _augment_traits

    record = _typed_mechanics()[key]
    traits = _augment_traits(key, record.get("modifier") or {})
    assert traits.get("augment") is True, f"{key}: augment gate closed on Bible text"


@pytest.mark.parametrize("key", NO_CONCENTRATION_ROWS)
def test_augment_concentration_removal_reads_bible_wording(key):
    from combat.factory_compiler import _augment_traits

    record = _typed_mechanics()[key]
    traits = _augment_traits(key, record.get("modifier") or {})
    assert traits.get("no_concentration") is True, f"{key}: concentration-removal trait lost"


@pytest.mark.parametrize("key", START_PRINTED_ROWS)
def test_start_printed_reads_bible_wording(key, rules_text):
    from combat.factory_compiler import _START_PRINTED

    assert _START_PRINTED.search(rules_text[key]), f"{key}: no Bible start-of-turn clause read"


@pytest.mark.parametrize("key,expected_protected", PROTECTED_CASES,
                         ids=[row[0] for row in PROTECTED_CASES])
def test_protected_power_reads_bible_title_and_typed_tags(key, expected_protected, rules_text):
    from combat.observer_information import protected_power

    record = _typed_mechanics()[key]
    typed = {"tags": record.get("tags") or []}
    assert bool(protected_power(typed, _rules_span(rules_text, key))) is expected_protected, key


# OLDDATAOD20: reviewed finals are keyed to their Bible passage (typing text and
# evidence locator), including split children keyed to the parent passage and a
# native Path feature. One row per mechanic id; no printed prose is quoted here.
REKEYED_ROWS = [
    ("tianxia.talent.alchemy.antidote_pill_calming_heart_pill_common_bonus_action#antidote_pill", "tianxia.talent.alchemy.antidote_pill_calming_heart_pill_common_bonus_action"),
    ("TAL_YANG_KINDLED_RESPONSES#complete_breath", "TAL_YANG_KINDLED_RESPONSES"),
    ("tianxia.path.qi_cultivation.feature.qi_armor", "tianxia.path.qi_cultivation.feature.qi_armor"),
    ("tianxia.talent.earth.earthbind_line_sink_the_wheel_rut_foundation#earthbind_line", "tianxia.talent.earth.earthbind_line_sink_the_wheel_rut_foundation"),
]


@pytest.mark.parametrize("mechanic_id,passage_id", REKEYED_ROWS,
                         ids=[row[0] for row in REKEYED_ROWS])
def test_reviewed_final_is_keyed_to_its_bible_passage(mechanic_id, passage_id):
    entry = helper.bible_text(passage_id)
    assert entry is not None, f"{passage_id}: no Bible passage"
    _text, provenance = entry
    record = _typed_mechanics()[mechanic_id]
    assert record["typing_status"] == "reviewed_final", mechanic_id
    if "#" in mechanic_id:
        # Split children share their parent's typed source (builder
        # apply_splits copies it verbatim); the parent passage hash from
        # resolve_bible only matches when the parent row itself switched
        # to the Bible text, which a parser_only split parent never did.
        parent = _typed_mechanics()[mechanic_id.split("#")[0]]
        assert record["source"]["text_sha256"] == parent["source"]["text_sha256"], mechanic_id
    else:
        assert record["source"]["text_sha256"] == provenance["text_sha256"], mechanic_id
    locator = f"APP/{provenance['path']}:{provenance['line']}"
    for tree in (record.get("effects"), record.get("options"), record.get("modifier")):
        for node in _typed_walk(tree):
            if isinstance(node, dict) and isinstance(node.get("evidence"), str):
                if "#" in mechanic_id:
                    m = re.match(r"APP/(.+):(\d+)$", node["evidence"])
                    assert m and m.group(1) == provenance["path"] and provenance["line"] <= int(m.group(2)) <= provenance["end_line"], (mechanic_id, node["evidence"])
                else:
                    assert node["evidence"] == locator, (mechanic_id, node["evidence"])
    if mechanic_id == "tianxia.talent.earth.earthbind_line_sink_the_wheel_rut_foundation#earthbind_line":
        seal = (record.get("area") or {}).get("printed_recipient_seal") or {}
        assert list(seal.get("payload_scopes", {}).values()) == ["hostile"]
