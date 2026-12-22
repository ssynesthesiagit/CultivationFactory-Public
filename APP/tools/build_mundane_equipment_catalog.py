#!/usr/bin/env python3
"""Build the Mortal-grade (mundane) equipment catalog from Bible Book 6.

Inputs (pinned Bible, APP/authority/bible/):
  * 06_treasury_and_armory/01_economy_and_mundane_gear.md section 3 --
    the Complete Mundane Equipment Catalog (200 items) with Tianxia prices.
  * 06_treasury_and_armory/02_custom_forging_and_materials.md -- the Legal
    Weapon Chassis (32) and Legal Armor Chassis (13) tables, joined by name
    for weapon family/tags and armor category.

Prices are stored in Copper Cash (1 GT = 10 ST = 100 CC) exactly as printed.

Usage:
  python build_mundane_equipment_catalog.py --output authority/Tianxia_Mundane_Equipment_Catalog_R1.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
BOOK6_01 = "authority/bible/06_treasury_and_armory/01_economy_and_mundane_gear.md"
BOOK6_02 = "authority/bible/06_treasury_and_armory/02_custom_forging_and_materials.md"
SCHEMA = "TianxiaFoundry.MundaneEquipmentCatalog.v1"
PRICE_TOKEN = re.compile(r"(\d+)\s*(GT|ST|CC)")
CC_PER_UNIT = {"GT": 100, "ST": 10, "CC": 1}

# Weapon proficiency classes by item_id.  The Bible grants the classes
# (Body Refining: Simple & Martial weapons; Qi/Spirit paths: Simple weapons;
# Exotic weapons in Book 2) without listing which weapons belong to each
# class, and printed kit entries ("1 martial melee weapon", "simple weapon")
# resolve through these classes.  Kept as repo data until Karpal rules a
# Bible passage form for class membership.
# not printed in the Bible; replaced when the Bible prints the list
WEAPON_PROFICIENCY = {
    "tianxia.mortal.weapon.bang": ("simple", None),
    "tianxia.mortal.weapon.bi_shou": ("simple", "Simple melee"),
    "tianxia.mortal.weapon.bi_zhang_nu": ("simple", None),
    "tianxia.mortal.weapon.biao_qiang": ("simple", None),
    "tianxia.mortal.weapon.cha_hu_cha": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.chang_qiang": ("martial", None),
    "tianxia.mortal.weapon.chui": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.chui_jian_tong": ("martial", None),
    "tianxia.mortal.weapon.da_chui": ("martial", None),
    "tianxia.mortal.weapon.dan_gong": ("simple", "Simple ranged"),
    "tianxia.mortal.weapon.dao": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.duan_cha": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.duan_dao": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.duan_gong": ("simple", None),
    "tianxia.mortal.weapon.duan_jian": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.duan_qiang": ("simple", None),
    "tianxia.mortal.weapon.emei_ci": ("exotic", "Exotic martial melee"),
    "tianxia.mortal.weapon.fei_biao": ("simple", "Simple ranged or melee"),
    "tianxia.mortal.weapon.fu": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.gan_bang": ("simple", None),
    "tianxia.mortal.weapon.gang_cha": ("martial", None),
    "tianxia.mortal.weapon.ge": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.gong_jian": ("martial", "Martial ranged"),
    "tianxia.mortal.weapon.gou_shuang_gou": ("exotic", "Exotic martial melee"),
    "tianxia.mortal.weapon.gu_duo": ("simple", None),
    "tianxia.mortal.weapon.guandao_yanyuedao": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.gun": ("simple", "Simple melee"),
    "tianxia.mortal.weapon.hu_die_dao": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.ji": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.jian": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.jie_bian": ("exotic", "Exotic martial melee"),
    "tianxia.mortal.weapon.lang_ya_bang": ("martial", None),
    "tianxia.mortal.weapon.lian": ("simple", None),
    "tianxia.mortal.weapon.lian_jia_bang": ("martial", None),
    "tianxia.mortal.weapon.liu_xing_chui": ("exotic", "Exotic martial melee"),
    "tianxia.mortal.weapon.liu_ye_dao": ("martial", None),
    "tianxia.mortal.weapon.mao": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.mei_jian_dao": ("martial", None),
    "tianxia.mortal.weapon.nu_gong": ("martial", "Martial ranged"),
    "tianxia.mortal.weapon.qiang": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.ruan_bian": ("martial", None),
    "tianxia.mortal.weapon.san_jie_gun": ("exotic", "Exotic martial melee"),
    "tianxia.mortal.weapon.sheng_biao": ("exotic", "Exotic martial ranged/melee"),
    "tianxia.mortal.weapon.shou_chui": ("simple", None),
    "tianxia.mortal.weapon.shou_fu": ("simple", None),
    "tianxia.mortal.weapon.shou_nu": ("martial", None),
    "tianxia.mortal.weapon.tie_bian": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.tie_chi": ("simple", "Simple or martial melee"),
    "tianxia.mortal.weapon.tie_jian": ("martial", "Martial melee"),
    "tianxia.mortal.weapon.tong_zhu": ("exotic", "Exotic ranged"),
    "tianxia.mortal.weapon.xi_jian": ("martial", None),
    "tianxia.mortal.weapon.yue": ("martial", None),
    "tianxia.mortal.weapon.yue_ya_chan": ("exotic", "Exotic martial melee"),
    "tianxia.mortal.weapon.zhan_chui": ("martial", None),
    "tianxia.mortal.weapon.zhan_fu": ("martial", None),
    "tianxia.mortal.weapon.zhan_gao": ("martial", None),
    "tianxia.mortal.weapon.zhan_ma_dao": ("martial", None),
    "tianxia.mortal.weapon.zi_wu": ("exotic", "Exotic martial melee"),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def parse_price(text: str) -> int:
    tokens = PRICE_TOKEN.findall(text.strip())
    if not tokens or " ".join(f"{n} {u}" for n, u in tokens) != text.strip():
        raise SystemExit(f"unparseable Bible price: {text!r}")
    return sum(int(amount) * CC_PER_UNIT[unit] for amount, unit in tokens)


def price_display(price_cc: int) -> str:
    gt, rest = divmod(price_cc, 100)
    st, cc = divmod(rest, 10)
    return " ".join(p for p in (f"{gt} GT" if gt else "", f"{st} ST" if st else "", f"{cc} CC" if cc else "") if p)


def table_rows(lines: list[str], heading: str) -> list[list[str]]:
    """Rows of the markdown table under `heading` (a `### ...` line prefix)."""
    start = next(i for i, line in enumerate(lines) if line.startswith(heading))
    rows = []
    for line in lines[start + 1:]:
        if line.startswith("### ") or line.startswith("## "):
            break
        if line.startswith("| **"):
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def bold_name(cell: str) -> str:
    match = re.fullmatch(r"\*\*(.+)\*\*", cell)
    if not match:
        raise SystemExit(f"expected a bold table name, found {cell!r}")
    return match.group(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    book1 = APP / BOOK6_01
    book2 = APP / BOOK6_02
    lines1 = book1.read_text(encoding="utf-8").splitlines()
    lines2 = book2.read_text(encoding="utf-8").splitlines()

    weapon_chassis = {}
    for row in table_rows(lines2, "### Legal Weapon Chassis"):
        name = bold_name(row[0])
        weapon_chassis[name] = {"weapon_family": row[1], "tags": row[4]}
    armor_chassis = {}
    for row in table_rows(lines2, "### Legal Armor Chassis"):
        armor_chassis[bold_name(row[0])] = row[1]
    if len(weapon_chassis) != 32 or len(armor_chassis) != 13:
        raise SystemExit(f"Bible chassis count drift: weapons {len(weapon_chassis)}, armor {len(armor_chassis)}")

    items: list[dict] = []

    def priced(name: str, price_text: str) -> dict:
        price_cc = parse_price(price_text)
        return {"price_cc": price_cc, "price_display": price_display(price_cc)}

    # Weapons (58): the 32 chassis carry family/tags from Book 6 section 2.
    for row in table_rows(lines1, "### Weapon ("):
        name = bold_name(row[0])
        item = {
            "item_id": f"tianxia.mortal.weapon.{slug(name.split(' (')[0])}",
            "category": "weapon", "source": "bible_book6", "name": name,
            "damage": row[2], "properties": row[3], **priced(name, row[1]),
        }
        if row[4] != "—":
            item["weight"] = row[4]
        proficiency, proficiency_class = WEAPON_PROFICIENCY[item["item_id"]]
        item["proficiency"] = proficiency
        if proficiency_class is not None:
            item["proficiency_class"] = proficiency_class
        chassis = weapon_chassis.get(name)
        if chassis is not None:
            tags = [tag.strip() for tag in chassis["tags"].split(",")]
            if ("Melee" in tags) == ("Ranged" in tags):
                raise SystemExit(f"chassis tags for {name} do not settle melee/ranged: {chassis['tags']!r}")
            item.update({
                "weapon_family": chassis["weapon_family"], "tags": chassis["tags"],
                "attack_kind": "melee" if "Melee" in tags else "ranged",
            })
        else:
            item["attack_kind"] = "ranged" if "Ammunition" in row[3] else "melee"
        items.append(item)
    if sum(1 for i in items if "weapon_family" in i) != 32:
        raise SystemExit("expected the 32 Bible weapon chassis among the mundane weapons")

    # Armor (12) and Shield (1): category from Book 6 section 2.
    for heading, category in (("### Armor (", "armor"), ("### Shield (", "shield")):
        for row in table_rows(lines1, heading):
            name = bold_name(row[0])
            items.append({
                "item_id": f"tianxia.mortal.armor.{slug(name)}",
                "category": category, "source": "bible_book6",
                "armor_category": armor_chassis[name], "name": name,
                "armor_class": row[2], "strength": row[3], "stealth": row[4],
                "weight": row[5], "tianxia_forms": row[6], **priced(name, row[1]),
            })

    # Gear, tools, focuses, packs, instruments: name, price, weight as printed.
    for heading, category in (("### Gear (", "gear"), ("### Tool (", "tool"), ("### Focus (", "focus"),
                              ("### Pack (", "pack"), ("### Instrument (", "instrument")):
        for row in table_rows(lines1, heading):
            name = bold_name(row[0])
            base = name.split(" (")[0] if category == "instrument" else name
            # Pack ids keep the historical gear prefix (saved kits bind to them).
            id_category = "gear" if category == "pack" else category
            items.append({
                "item_id": f"tianxia.mortal.{id_category}.{slug(base)}",
                "category": category, "source": "bible_book6", "name": name,
                "weight": row[2], **priced(name, row[1]),
            })

    ids = [item["item_id"] for item in items]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate item ids")
    if len(items) != 200:
        raise SystemExit(f"expected the 200 Bible mundane items, found {len(items)}")

    catalog = {
        "schema_version": SCHEMA,
        "grade": "Mortal Item",
        "currency": {"base_unit": "Copper Cash (CC)", "silver_tael_cc": 10, "gold_tael_cc": 100},
        "pricing_rule": "Bible Book 6 mundane prices converted to Copper Cash (1 GT = 10 ST = 100 CC).",
        "sources": {
            "bible_book6_mundane": {"path": BOOK6_01, "sha256": sha256_file(book1)},
            "bible_book6_chassis": {"path": BOOK6_02, "sha256": sha256_file(book2)},
        },
        "counts": {category: sum(1 for item in items if item["category"] == category) for category in sorted({item["category"] for item in items})},
        "items": sorted(items, key=lambda item: item["item_id"]),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(catalog["counts"]))


if __name__ == "__main__":
    main()
