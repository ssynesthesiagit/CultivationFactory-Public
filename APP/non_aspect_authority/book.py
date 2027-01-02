"""The Methods and the Foundations, read from their entries in Book 4: an entry in the book is all that a new one needs."""
from __future__ import annotations

from functools import cache
import re
from typing import Any

from catalog_authority.aspect_identity import resolve_aspect_id
from path_keys import PATHS as PATH_TABLE
from non_aspect_authority.subpath_excerpts import BibleSection, bible_sections

METHODS_BOOKS = ("04_methods_and_foundations/01_cultivation_methods_catalog.md", "04_methods_and_foundations/03_gun_methods.md")
METHODS_BOOK = METHODS_BOOKS[0]
FOUNDATIONS_BOOK = "04_methods_and_foundations/02_foundations_rules_and_catalog.md"
PATHS = {row["name"]: row["compact"] for row in PATH_TABLE.values()}
POOLS = {row["compact"]: (row["resource_id"], row["points"]) for row in PATH_TABLE.values()}
# What a Method's Resource Shape adds to the greatest size of a pool, in Proficiency Bonuses.
SHAPES = {"Burst": -1, "Neutral": 0, "Narrow Channel": -1, "Deep Reservoir": 1, "Great Reservoir": 2, "Strained Reservoir": 2, "Overdrawn Reservoir": 3}
# A circulation runs from the day the Method is learned; the great one opens with the Golden Core.
CIRCULATIONS = {"Circulation": 1, "Great Circulation": 10}
SCOPES = {1: "SINGLE_PATH", 2: "DUAL_PATH", 3: "TRIPLE_ORTHODOX_PATH"}

# The first thirty Foundations were saved into characters under these ids; a later one is called by its name alone.
FIRST_FOUNDATIONS = (
    "heavy_gold_body_v0_2C", "origin_spirit_body_v0_2B", "red_lotus_ash_returning_v0_2B", "tide_moon_vessel_v0_2B",
    "jade_furnace_meridian_v0_2B", "FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR", "moon_mirror_still_water_v0_2B", "nine_red_gates_body_v0_2D",
    "dragon_wind_vessel_v0_2E", "black_seam_second_skin_v0_2B", "nine_bitter_heartfire_v0_2B", "heavenly_body_v0_2F",
    "first_bone_bell_body_v0_2B", "white_crane_cloud_step_v0_2B", "true_blackblood_physique_v0_2C", "golden_mandate_seal_v0_2B",
    "sword_bones_v0_2B", "taiyin_lunar_body_v0_2B", "karma_knot_root_v0_2B", "verdant_returning_spring_v0_2B",
    "seven_star_sword_heart_v0_2B", "weak_reed_tendons_v0_2B", "furnace_heart_record_v0_2B", "dream_mirror_soul_anchor_v0_2B",
    "star_sovereign_core_imprint_v0_2B", "iron_oath_skin_v0_2B", "beast_echo_marrow_v0_2A", "ash_born_remnant_core_v0_2B",
    "mud_lotus_dantian_v0_2A", "glass_heart_meridian_v0_2A",
)


def _head(section: BibleSection) -> dict[str, str]:
    """The ``**Name:** value`` parts of the line below an entry's heading."""
    return dict(re.findall(r"\*\*(.+?):\*\* (.*?)(?= · \*\*|$)", section.text.splitlines()[1]))


def _lines(text: str) -> dict[str, str]:
    """The ``- **Name:** value`` lines of an entry, those one step in as well."""
    return dict(re.findall(r"^ *- \*\*(.+?):\*\* (.+)$", text, re.M))


def _constant(words: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", re.sub("['’]", "", words).upper()).strip("_")


def _source(section: BibleSection) -> dict[str, Any]:
    return {"path": f"authority/bible/{section.rel_path}", "source_hash": section.file_sha256,
            "anchor": f"lines:{section.line_start}-{section.line_end}"}


def _method(heading: str, section: BibleSection, partner: str = "") -> dict[str, Any]:
    key, name = heading.split(" — ", 1)
    head, said = _head(section), section.text.split("\n", 2)[2].strip()
    lines = _lines(said)
    paths, _, shared = head["Granted Path(s)"].partition(" (at least ")
    if partner:
        key = f"METHOD-{int(key[7:]) + list(p for p in PATHS if p != paths.split()[0]).index(partner)}"
        paths, name = paths.split()[0] + ", " + partner, f"{name} ({partner})"
        head["Routing"] += " (owner distributed)"
    granted = {PATHS[path]: least or ("at least " + shared.rstrip(")") if shared else None)
               for path, least in re.findall(r"([^,(]+?)(?: \(min (.+?)\))?(?:, |$)", paths)}
    mode, rule = re.fullmatch(r"(\w+) \((.+)\)", head["Routing"]).groups()
    shape = lambda kind, path: lines.get(f"{next(one for one in PATHS if PATHS[one] == path)} {kind} Shape") or lines[f"{kind} Shape"]
    key_of = lambda words: words.split(" — ")[0].split(",")[0]
    pools = [shape("Resource", path) for path in granted]
    return {
        "method_id": key, "number": int(key.removeprefix("METHOD-")), "name": name, "source": _source(section),
        "acquisition": {"access_tier": _constant(head["Access"].split(" (")[0])},
        "attainment_scope": SCOPES[len(granted)], "ap_routing_mode": mode.upper(), "allocation_rule": _constant(rule),
        "ap_cost_multiplier": int(head["AP Cost"].split("×")[0]),
        "explicit_ap_grants": [{"path_id": path, "grants_attainment_points": path in granted, "minimum_commitment": granted.get(path)} for path in POOLS],
        "per_path_resource_profiles": [
            {"path_id": path, "resource_id": POOLS[path][0], "resource_name": POOLS[path][1], "delta_proficiency_bonus_units": SHAPES[key_of(words)],
             "shape_key": key_of(words), "source_text": words} for path, words in zip(granted, pools)],
        "per_path_breakthrough_profiles": [
            {"path_id": path, "shape_key": key_of(words), "source_text": words} for path in granted for words in [shape("Breakthrough", path)]],
        "resource_shape": lines["Resource Shape"], "breakthrough_shape": lines["Breakthrough Shape"], "foundation_shape": lines["Foundation Shape"],
        "features": [
            {"id": f"method.{key.removeprefix('METHOD-')}.{_constant(found[1] + ' ' + found[2]).lower()}", "name": found[2], "kind": found[1],
             "cl": CIRCULATIONS[found[1]], "text": found[3], "line": section.line_start + index}
            for index, line in enumerate(section.text.splitlines()) if (found := re.fullmatch(r"- \*\*((?:Great )?Circulation): (.+?):\*\* (.+)", line))],
        "text": said,
    }


@cache
def methods() -> dict[str, dict[str, Any]]:
    rows = []
    for book in METHODS_BOOKS:
        for heading, section in bible_sections(book, 3).items():
            paths = _head(section)["Granted Path(s)"]
            if "and one other Path" in paths:
                rows.extend(_method(heading, section, name) for name in PATHS if name != paths.split()[0])
            else:
                rows.append(_method(heading, section))
    return {row["method_id"]: row for row in sorted(rows, key=lambda row: row["number"])}


def _foundation(heading: str, section: BibleSection) -> dict[str, Any]:
    number, name = re.fullmatch(r"(\d+)\. (.+)", heading).groups()
    head, lines = _head(section), _lines(section.text)
    repairs = section.text.split("### Repair Practices\n")[1].split("\n###")[0]
    legal = re.search(r"^- \*\*Legal Aspects:\*\*\n((?:  - .+\n?)+)", section.text, re.M)
    return {
        "foundation_id": FIRST_FOUNDATIONS[int(number) - 1] if int(number) <= len(FIRST_FOUNDATIONS) else _constant(name).lower(),
        "catalog_number": int(number), "display_name": name, "grade": head["Grade"], "stage": head["Default Stage"], "source": _source(section),
        **({"seated_wheels": head["Seated Wheel"].partition(" (")[0].lower().split(" or ")} if "Seated Wheel" in head else {}),
        "compatible_path_ids": [key for words, key in PATHS.items() if words in head["Primary Path"] + head["Secondary Fit"]],
        "foundation_resource": f"{lines['Name']} {lines['Starting'].split()[0]}/{lines['Maximum']}",
        "affinity_aspect_ids": sorted(map(resolve_aspect_id, re.findall(r"  - (.+)", legal[1]))),
        "repair_practice_names": re.findall(r"^- \*\*(?:Repair(?: Practice)?(?::| —) |Foundation (?=Mending))?([^:]+):\*\*", repairs, re.M),
    }


@cache
def foundations() -> dict[str, dict[str, Any]]:
    rows = (_foundation(*entry) for entry in bible_sections(FOUNDATIONS_BOOK, 2).items() if re.match(r"\d+\. ", entry[0]))
    return {row["foundation_id"]: row for row in rows}
