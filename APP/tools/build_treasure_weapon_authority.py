#!/usr/bin/env python3
"""Build the treasure-weapon authority from Bible Book 6, section 2.

Section 2 builds a cultivation weapon in order: legal weapon chassis,
Primary Material, finished grade and Refinement Bonus, enchantments within
the grade's capacity, final entry.  This builder extracts every material
and enchantment from APP/authority/bible/06_treasury_and_armory/
02_custom_forging_and_materials.md with its exact line span and section
hash, binds each chassis to the Mortal equipment catalog, and records the
grade table and the CL treasure budget.

Four enchantments state their chassis limit in their printed Chassis clause;
they are pinned in ``CHASSIS_REQUIREMENTS`` (checked against the text).
Material opposition ("Air and teleportation effects unless stabilized") is
printed in the material entry and pinned as keywords in
``OPPOSED_KEYWORDS``; the Factory adds no stabilizing Secondary Material,
so an opposed enchantment is never offered.

Usage:
  python build_treasure_weapon_authority.py --output authority/Tianxia_Treasure_Weapon_Authority_R1.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
BIBLE_BOOK6 = "authority/bible/06_treasury_and_armory/02_custom_forging_and_materials.md"
CATALOG_PATH = "authority/Tianxia_Mundane_Equipment_Catalog_R1.json"
SCHEMA = "TianxiaFoundry.TreasureWeaponAuthority.v1"

sys.path.insert(0, str(APP))

from factory_authoring.treasure_grades import GRADES, treasure_grade_table  # noqa: E402

def extra_capacity(text: str) -> int:
    """"The weapon's enchantment capacity increases by +1 Equivalent Bonus"."""
    found = re.search(r"enchantment capacity increases by \+(\d+)", text)
    return int(found[1]) if found else 0


# Refinement Bonus from the pinned Bible's grade table; enchantment capacity
# and Commercial Appraisal base values kept in the one shared table.
GRADE_TABLE = treasure_grade_table()
MATERIAL_CEILING = {"Mortal": "Spiritual", "Spiritual": "Saint", "Saint": "Sovereign", "Sovereign": "Imperial", "Imperial": "Immortal", "Immortal": "Bespoke"}
# Realm signature grade caps (Book 1 ch.12, Permitted Starting Realm).  Immortal Artifacts have no market.
REALM_CAP_BY_CL = [(1, "Spiritual"), (5, "Saint"), (10, "Sovereign"), (15, "Imperial")]
# Baseline treasure budget in Gold Taels (Book 1 ch.12, Starting Treasure Budgets by CL).
BUDGET_BY_CL = [(1, 200), (3, 400), (5, 2400), (8, 4400), (10, 4200), (13, 24200), (15, 24200), (18, 142000), (20, 160000)]

# Enchantments whose printed Chassis clause limits the chassis (quoted phrase must appear).
CHASSIS_REQUIREMENTS = {
    "Returning Inscription": {"any_of": ["Thrown"], "phrase": "thrown attack"},
    "Pursuing-Star Inscription": {"any_of": ["Ranged", "Thrown"], "with_enchantments": ["Returning Inscription", "Flying Sword Command"], "phrase": "lacks a ranged attack"},
    "Long-Reach Inscription": {"any_of": ["Melee"], "phrase": "If the weapon is a melee weapon"},
    "Thousand-Li Pursuit Inscription": {"any_of": ["Ranged", "Thrown"], "with_enchantments": ["Flying Sword Command"], "phrase": "can be applied only to a ranged weapon"},
}
# Material opposition, as keywords matched against an enchantment's name.
OPPOSED_KEYWORDS = {
    "Black Iron": ["Air", "Space"],
    "Spirit-Beast Bone": ["Fire", "Flame"],
    "Cloudwood": ["Weight", "Mountain", "Earth"],
    "White Jade Composite": ["Thunder", "Lightning"],
    "Storm Iron": ["Ice", "Frost"],
    "Moon Silver": ["Solar", "Sun", "Yang"],
    "Sun Copper": ["Yin", "Cold", "Frost", "Ice", "Moon"],
    "River Jade": ["Weight", "Mountain"],
    "Thunderwood": ["Rot", "Drain", "Corrosion", "Decay"],
    "Frost Jade": ["Fire", "Flame"],
    "Spirit Bamboo": ["Weight", "Mountain"],
    "Mountain-Root Jade": ["Air", "Teleportation", "Space", "Cloud"],
    "Star Silver": ["Dark", "Shadow", "Moonless"],
    "Ghost Iron": ["Radiant", "Sun"],
    "Phoenix-Ash Steel": ["Deep Yin", "Moonless", "Yin"],
    "Voidglass Alloy": ["Thunder", "Lightning"],
    "Blood Jade": ["Purification", "Radiant"],
    "Deepsea Cold Iron": ["Fire", "Flame"],
    "Soul Jade": ["Devouring"],
    "Heaven-Splitting Stone": ["Illusion", "Mirror"],
    "Cloud-Void Crystal": ["Weight", "Mountain"],
    "Demon-Heart Iron": ["Radiant", "Purification"],
    "Mirror-Sea Silver": ["Thunder", "Lightning"],
    "Phoenix-Blood Scarlet Gold": ["Deep Yin", "Moonless", "Yin"],
    "Immortal-Tear Verdant Gold": ["Devouring"],
    "Feathered Celestial Green Gold": ["Weight", "Mountain"],
    "Primordial Mother-Weight Essence": ["Air", "Space"],
    "Enlightenment Tree Heartwood": ["Devouring", "Corruption"],
    "World-Heart Crystal": ["Devouring"],
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _entries(lines: list[str], start: int, end: int) -> list[dict]:
    """Bible list entries (`- **Name** ...`) between two headings."""
    rows = []
    i = start
    while i < end:
        # Entries open with `- **Name** *(...`; nested sub-bullets do not.
        name_match = re.match(r"- \*\*(.+?)\*\* \*\(", lines[i])
        if name_match:
            j = i + 1
            while j < end and not re.match(r"- \*\*.+?\*\* \*\(", lines[j]) and not lines[j].startswith("#") and lines[j].strip() != "---":
                j += 1
            last = j - 1
            while last > i and not lines[last].strip():
                last -= 1
            section = "\n".join(lines[i:last + 1])
            rows.append({
                "name": name_match.group(1).strip(),
                "rest": lines[i][name_match.end() - 2:].strip() + (("\n" + "\n".join(lines[i + 1:last + 1])) if last > i else ""),
                "text": section,
                "source": {"line_start": i + 1, "line_end": last + 1, "section_sha256": sha256_bytes(section.encode("utf-8"))},
            })
            i = j
        else:
            i += 1
    return rows


def _groups(lines: list[str], start: int, end: int) -> list[tuple[str, int, int]]:
    """(heading text, start, end) for each `####` group in the range."""
    heads = [(lines[i].strip(), i) for i in range(start, end) if lines[i].startswith("#### ")]
    return [
        (heading, i, heads[k + 1][1] if k + 1 < len(heads) else end)
        for k, (heading, i) in enumerate(heads)
    ]


def _group_name(heading: str) -> str:
    return re.sub(r"\s*\(\d+\)\s*$", "", heading[5:]).strip()


def chassis_tags(item: dict) -> list[str]:
    family = str(item.get("weapon_family") or "")
    properties = str(item.get("properties") or "")
    tags = str(item.get("tags") or "")
    group = family.split("/")[0].strip()
    result = {"Any"}
    result.add("Ranged" if group == "Projectile" or "Ammunition" in properties else "Melee")
    if group in {"Short", "Long", "Soft", "Projectile"}:
        result.add(group)
    for word, tag in (("Thrown", "Thrown"), ("Ammunition", "Ammunition"), ("Reach", "Reach"), ("Heavy", "Heavy")):
        if word in properties:
            result.add(tag)
    if "Hidden" in tags or "Concealable" in tags or "Concealed" in properties:
        result.add("Concealable")
    if "Light" in properties or "Paired" in properties:
        result.add("Paired")
    if any(word in properties + " " + tags for word in ("Armor-Breaking", "Sword-Breaker", "Heavy-Headed", "Smash")):
        result.add("Armor-Breaking")
    return sorted(result)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    book_path = APP / BIBLE_BOOK6
    raw = book_path.read_bytes()
    lines = raw.decode("utf-8").split("\n")

    def index_of(prefix: str) -> int:
        return next(i for i, line in enumerate(lines) if line.startswith(prefix))

    mat_start, mat_end = index_of("### Primary Weapon Materials"), index_of("### Weapon Enchantments")
    ench_start, ench_end = mat_end, index_of("## 3. Armor Forging")
    chassis_start, chassis_end = index_of("### Legal Weapon Chassis"), index_of("### Primary Weapon Materials")
    chassis_names = []
    for line in lines[chassis_start:chassis_end]:
        if line.startswith("| **"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            chassis_names.append(re.fullmatch(r"\*\*(.+)\*\*", cells[0]).group(1))

    materials = []
    for heading, gstart, gend in _groups(lines, mat_start, mat_end):
        grade = _group_name(heading).split()[0]
        for row in _entries(lines, gstart, gend):
            header = re.match(r"\*\(Ceiling:\s*([^·]+?)\s*·\s*Affinities:\s*([^)]*)\)\*\s*—\s*\*\*[^*]+:\*\*\s*(.*)", row["rest"], re.S)
            if header is None:
                raise SystemExit(f"unparseable material header for {row['name']}: {row['rest'][:120]!r}")
            prop = re.search(r"\*\*Material Property\s*[—-]\s*([^.*]+)\.\*\*\s*(.*)", row["rest"], re.S)
            if prop is None:
                raise SystemExit(f"material property missing for {row['name']}")
            opposed_match = re.search(r"\(Opposed:\s*([^)]*)\)", row["rest"])
            opposed = opposed_match.group(1).strip() if opposed_match else "None"
            if opposed != "None" and row["name"] not in OPPOSED_KEYWORDS:
                raise SystemExit(f"material {row['name']} has opposition {opposed!r} but no pinned keywords")
            property_text = re.sub(r"\s*\(Opposed:[^)]*\)\s*$", "", prop.group(0)).strip()
            materials.append({
                "material_id": f"tianxia.treasure.material.{slug(row['name'])}",
                "name": row["name"],
                "grade": grade,
                "normal_ceiling": header.group(1).strip(),
                "affinities": [a.strip() for a in header.group(2).split(",") if a.strip()],
                "preferred_enchantments": "",
                "opposed_text": opposed,
                "opposed_keywords": OPPOSED_KEYWORDS.get(row["name"], []),
                "property_name": prop.group(1).strip(),
                "property_text": property_text,
                "extra_capacity": extra_capacity(property_text),
                "source": row["source"],
            })
    if len(materials) != 38:
        raise SystemExit(f"expected the 38 Bible weapon materials, found {len(materials)}")

    enchantments = []
    skipped_immortal: list[str] = []
    for heading, gstart, gend in _groups(lines, ench_start, ench_end):
        family = _group_name(heading)
        for row in _entries(lines, gstart, gend):
            header = re.match(r"\*\(\+(\d+) eq · Min ([^·)]+?)(?:\s*·.*?)?\)\s*:\*\s*(.*)", row["rest"], re.S)
            if header is None:
                raise SystemExit(f"unparseable enchantment header for {row['name']}: {row['rest'][:120]!r}")
            minimum = header.group(2).strip()
            if minimum.startswith("Immortal"):
                skipped_immortal.append(row["name"])
                continue
            grade = minimum.replace(" Treasure", "").strip()
            if grade not in GRADES:
                raise SystemExit(f"bad enchantment grade for {row['name']}: {minimum!r}")
            text = header.group(3).strip()
            requirement = CHASSIS_REQUIREMENTS.get(row["name"])
            if requirement and requirement["phrase"].lower() not in text.lower():
                raise SystemExit(f"pinned chassis requirement phrase not in the text of {row['name']}")
            enchantments.append({
                "enchantment_id": f"tianxia.treasure.enchantment.{slug(row['name'])}",
                "name": row["name"],
                "minimum_grade": grade,
                "equivalent_bonus": int(header.group(1)),
                "family": family,
                "aspect_influences": [],
                "preferred_materials": "",
                "prerequisite": None,
                "chassis_requirement": {key: value for key, value in (requirement or {}).items() if key != "phrase"} or None,
                "text": text,
                "source": row["source"],
            })
    if len(enchantments) != 77:
        raise SystemExit(f"expected the 77 Bible weapon enchantments, found {len(enchantments)}")
    missing = set(CHASSIS_REQUIREMENTS) - {e["name"] for e in enchantments}
    if missing:
        raise SystemExit(f"pinned chassis requirements name unknown enchantments: {missing}")

    catalog_file = APP / CATALOG_PATH
    catalog = json.loads(catalog_file.read_text(encoding="utf-8"))
    by_name = {item["name"]: item for item in catalog["items"] if item["category"] == "weapon"}
    chassis = []
    for name in chassis_names:
        item = by_name[name]
        chassis.append({
            "item_id": item["item_id"], "name": item["name"], "damage": item.get("damage"), "properties": item.get("properties"),
            "weapon_family": item.get("weapon_family"), "compatibility_tags": chassis_tags(item),
        })
    if len(chassis) != 32:
        raise SystemExit(f"expected the 32 Bible weapon chassis, found {len(chassis)}")

    authority = {
        "schema_version": SCHEMA,
        "sources": {
            "bible_book6": {"path": BIBLE_BOOK6, "sha256": sha256_bytes(raw)},
            "catalog": {"path": CATALOG_PATH, "sha256": sha256_bytes(catalog_file.read_bytes())},
        },
        "grades": GRADE_TABLE,
        "grade_order": list(GRADES),
        "realm_cap_by_cl": REALM_CAP_BY_CL,
        "budget_gt_by_cl": BUDGET_BY_CL,
        "counts": {"chassis": len(chassis), "materials": len(materials), "enchantments": len(enchantments), "immortal_artifact_enchantments_excluded": len(skipped_immortal)},
        "chassis": chassis,
        "materials": materials,
        "enchantments": enchantments,
    }
    Path(args.output).write_text(json.dumps(authority, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(authority["counts"]), sha256_bytes(Path(args.output).read_bytes()))


if __name__ == "__main__":
    main()
