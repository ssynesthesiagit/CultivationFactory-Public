#!/usr/bin/env python3
"""Build the treasure-armour authority from Bible Book 6, section 3.

Section 3 builds cultivation armour in order: armour or shield profile,
Primary Material, finished grade and Refinement Bonus, enhancements within
the grade's capacity, final entry.  This builder extracts every material
and enhancement from APP/authority/bible/06_treasury_and_armory/
02_custom_forging_and_materials.md with its exact line span and section
hash, and binds each profile to the Mortal equipment catalog.

The Bible states enhancement compatibility as a printed ``Fits:`` clause.
The builder turns that prose into profile predicates with the closed
vocabulary of the Enhancement Compatibility Rules and fails on any phrase
it does not know.  Bible armour materials print no profile restriction and
no opposition, so every material fits every profile and none is opposed.
Immortal materials and Immortal Artifact enhancements are excluded: they
have no market (Bible Book 6, section 1).

Usage:
  python build_treasure_armor_authority.py --output authority/Tianxia_Treasure_Armor_Authority_R1.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_treasure_weapon_authority import (  # noqa: E402
    BIBLE_BOOK6,
    BUDGET_BY_CL,
    CATALOG_PATH,
    MATERIAL_CEILING,
    REALM_CAP_BY_CL,
    _entries,
    _group_name,
    _groups,
    extra_capacity,
    sha256_bytes,
    slug,
)

APP = Path(__file__).resolve().parents[1]
SCHEMA = "TianxiaFoundry.TreasureArmorAuthority.v1"

sys.path.insert(0, str(APP))

from factory_authoring.treasure_grades import GRADES, treasure_grade_table  # noqa: E402

# Refinement Bonus from the pinned Bible's grade table; enchantment capacity
# and Commercial Appraisal base values kept in the one shared table.
GRADE_TABLE = treasure_grade_table()

# Prose word -> profile predicate.  "cat:X" is an armour category, "tag:X" a
# construction tag (any of several tags separated by "|"), "shield" the Shield.
WORDS = {
    "light": "cat:light", "medium": "cat:medium", "heavy": "cat:heavy",
    "shield": "shield", "shield only": "shield",
    "lamellar": "tag:Lamellar", "lamellar lacing": "tag:Lamellar", "scale": "tag:Lamellar",
    "plate": "tag:Plate|Interlocking Plate", "ring": "tag:Ring",
    "hide": "tag:Hide|Leather", "leather": "tag:Hide|Leather", "flexible": "tag:Flexible",
    "beast-compatible": "tag:Beast-Compatible", "cloth": "tag:Cloth", "padded": "tag:Cloth",
    "layered": "tag:Layered", "robe-compatible": "tag:Robe-Compatible", "robe-integrated": "tag:Robe-Compatible",
    "concealable": "tag:Concealable", "hidden": "tag:Hidden Plate|Concealable", "hidden plate": "tag:Hidden Plate",
    "metal-compatible": "tag:Metal-Compatible", "metal": "tag:Metal-Compatible", "mountain": "tag:Mountain",
    "mirror": "tag:Mirror", "ceremonial": "tag:Ceremonial", "full-coverage": "tag:Full Coverage",
    "helmet-compatible": "tag:Helmet-Compatible|Helmeted", "helmeted": "tag:Helmet-Compatible|Helmeted",
    "hooded": "tag:Helmet-Compatible|Helmeted",
    "any": "cat:light|medium|heavy", "any worn": "cat:light|medium|heavy",
    # "full-coverage heavy armor": every Full Coverage profile is heavy.
    "full-coverage heavy": "tag:Full Coverage",
}
# Whole phrases whose meaning is not a plain list.
PHRASES = {
    "any armor that normally imposes stealth disadvantage": ["stealth"],
    "any armor with a collar, mask, hood, or helmet": ["cat:light|medium|heavy"],
    "light or medium armor; concealable heavy armor by explicit formula": ["cat:light|medium"],
    "any metal-compatible armor or shield": ["tag:Metal-Compatible", "shield"],
}
# Bible armour materials print no profile restriction: every profile fits.
ANY_PROFILE = ["cat:light|medium|heavy", "shield"]


def predicates(prose: str) -> list[str]:
    text = prose.strip().rstrip(".").lower()
    if text in PHRASES:
        return list(PHRASES[text])
    text = re.sub(r"\b(profiles?|armor)\b", "", text)
    parts = [part.strip() for part in re.split(r",\s*(?:and\s+|or\s+)?|\s+or\s+|\s+and\s+", text) if part.strip()]
    result = []
    for part in parts:
        if part not in WORDS:
            raise SystemExit(f"unknown compatibility phrase {part!r} in {prose!r}")
        result.append(WORDS[part])
    return sorted(set(result))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    book_path = APP / BIBLE_BOOK6
    raw = book_path.read_bytes()
    lines = raw.decode("utf-8").split("\n")

    def index_of(prefix: str) -> int:
        return next(i for i, line in enumerate(lines) if line.startswith(prefix))

    chassis_start, chassis_end = index_of("### Legal Armor Chassis"), index_of("### Primary Armor Materials")
    mat_start, mat_end = chassis_end, index_of("### Armor Enhancements")
    enh_start, enh_end = mat_end, index_of("## 4. Worked Forging Examples")

    catalog_file = APP / CATALOG_PATH
    catalog = json.loads(catalog_file.read_text(encoding="utf-8"))
    catalog_by_name = {item["name"]: item for item in catalog["items"] if item["category"] in {"armor", "shield"}}

    chassis = []
    for line in lines[chassis_start:chassis_end]:
        if not line.startswith("| **"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        name = re.fullmatch(r"\*\*(.+)\*\*", cells[0]).group(1)
        item = catalog_by_name[name]
        chassis.append({
            "item_id": item["item_id"],
            "name": name,
            "armor_category": cells[1],
            "armor_class": cells[2],
            "strength": cells[3],
            "stealth": cells[4],
            "weight": cells[5],
            "construction_tags": [tag.strip() for tag in cells[6].split(",") if tag.strip()],
        })
    if len(chassis) != 13 or {row["name"] for row in chassis} != set(catalog_by_name):
        raise SystemExit(f"expected the 13 Bible armour profiles, found {len(chassis)}")

    materials = []
    for heading, gstart, gend in _groups(lines, mat_start, mat_end):
        grade = _group_name(heading).split()[0]
        if grade not in MATERIAL_CEILING or grade == "Immortal":
            raise SystemExit(f"unexpected material grade {grade!r} in {heading!r}")
        for row in _entries(lines, gstart, gend):
            header = re.match(r"\*\(Ceiling:\s*([^·]+?)\s*·\s*Affinities:\s*([^)]*)\)\*\s*—\s*\*\*([^:*]+):\*\*\s*(.*)", row["rest"], re.S)
            if header is None:
                raise SystemExit(f"unparseable material header for {row['name']}: {row['rest'][:120]!r}")
            if "(Opposed:" in row["rest"]:
                raise SystemExit(f"material {row['name']} prints opposition with no pinned keywords")
            materials.append({
                "material_id": f"tianxia.treasure.armor_material.{slug(row['name'])}",
                "name": row["name"],
                "grade": grade,
                "normal_ceiling": header.group(1).strip(),
                "compatible_profiles": "",
                "compatibility": list(ANY_PROFILE),
                "affinities": [a.strip() for a in header.group(2).split(",") if a.strip()],
                "preferred_enhancements": "",
                "opposed_text": "None",
                "opposed_keywords": [],
                "property_name": header.group(3).strip(),
                "property_text": header.group(4).strip(),
                "extra_capacity": extra_capacity(header.group(4).strip()),
                "source": row["source"],
            })
    if len(materials) != 33:
        raise SystemExit(f"expected the 33 Bible armor materials, found {len(materials)}")

    enhancements = []
    for heading, gstart, gend in _groups(lines, enh_start, enh_end):
        family = _group_name(heading)
        for row in _entries(lines, gstart, gend):
            header = re.match(r"\*\(\+(\d+) eq · Min ([^·)]+?)\s*·\s*\*Fits:\s*([^*]+?)\*\s*\)\s*:\*\s*(.*)", row["rest"], re.S)
            if header is None:
                raise SystemExit(f"unparseable enhancement header for {row['name']}: {row['rest'][:120]!r}")
            grade = header.group(2).replace(" Treasure", "").strip()
            if grade not in GRADES:
                raise SystemExit(f"bad enhancement grade for {row['name']}: {grade!r}")
            enhancements.append({
                "enhancement_id": f"tianxia.treasure.armor_enhancement.{slug(row['name'])}",
                "name": row["name"],
                "minimum_grade": grade,
                "equivalent_bonus": int(header.group(1)),
                "compatibility_text": header.group(3).strip(),
                "compatibility": predicates(header.group(3)),
                "family": family,
                "aspect_influences": [],
                "preferred_materials": "",
                "text": header.group(4).strip(),
                "source": row["source"],
            })
    if len(enhancements) != 60:
        raise SystemExit(f"expected 60 Bible armor enhancements, found {len(enhancements)}")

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
        "counts": {"chassis": len(chassis), "materials": len(materials), "enhancements": len(enhancements)},
        "chassis": chassis,
        "materials": materials,
        "enhancements": enhancements,
    }
    Path(args.output).write_text(json.dumps(authority, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(authority["counts"]), sha256_bytes(Path(args.output).read_bytes()))


if __name__ == "__main__":
    main()
