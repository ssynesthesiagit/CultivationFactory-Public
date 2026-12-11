#!/usr/bin/env python3
"""Build the starting-kit authority: printed Background kits and Path kits as catalog items.

Each Background's printed "You begin with ..." sentence (Background_Core_Authority_v1)
is split into its printed entries and each entry is bound to the Mortal equipment
catalog.  The builder fails unless the entries rebuild the printed sentence exactly,
so nothing is dropped or invented.

Entry specifications (``BACKGROUND_KITS``):
  "Name"            one catalog item (catalog display name), shown with the printed words
  "Name*N"          N of that item (printed quantity)
  "Name*?"          quantity not printed; one is given and ``quantity_printed`` is false
  "A + B"           several catalog items for one printed entry
  "A | B"           closed choice (local model picks; first option is the fallback)
  "@category"       closed choice over a catalog category (see ``CATEGORY_MENUS``)
  "~"               kept verbatim as a trinket (no catalog item, value 0)
  "coin:1d20:GT"    printed coin with no printed amount: a seeded roll (owner ruling 2026-09-22)
Choice options may themselves be "~text" trinkets.

Path kits follow the 5.5e "choose A or B" pattern (owner-approved draft
EQUIPMENT_AND_TREASURE_DRAFT_2026-09-22 §3).  Coin is in Copper Cash.

Usage:
  python build_starting_kit_authority.py --output authority/Tianxia_Starting_Kit_Authority_R1.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
CATALOG_PATH = "authority/Tianxia_Mundane_Equipment_Catalog_R1.json"
BACKGROUND_AUTHORITY_PATH = "non_sphere_authority/authority/Background_Core_Authority_v1.json"
SCHEMA = "TianxiaFoundry.StartingKitAuthority.v1"
PREFIX = "You begin with "

TRAVEL = "Clothes, Traveler’s"
FINE = "Clothes, Fine"
ARTISAN_TOOLS = (
    "Alchemist’s Supplies", "Brewer’s Supplies", "Calligrapher’s Supplies", "Carpenter’s Tools",
    "Cartographer’s Tools", "Cobbler’s Tools", "Cook’s Utensils", "Glassblower’s Tools", "Jeweler’s Tools",
    "Leatherworker’s Tools", "Mason’s Tools", "Painter’s Supplies", "Potter’s Tools", "Smith’s Tools",
    "Tinker’s Tools", "Weaver’s Tools", "Woodcarver’s Tools",
)

BACKGROUND_KITS: dict[str, list[tuple[str, str]]] = {
    "tianxia.background.abandoned_orphan": [
        ("worn common clothes", TRAVEL), ("a small knife", "Bi Shou (Dagger)"), ("thieves' tools", "Thieves’ Tools"),
        ("a bedroll", "Bedroll"), ("a hidden pouch", "Pouch"), ("three days of poor rations", "Rations*3"),
        ("one keepsake from the life you lost or never had", "~"),
    ],
    "tianxia.background.ancestral_shrine_keeper": [
        ("plain ritual clothes", "Robe"), ("incense", "~"), ("calligrapher’s supplies", "Calligrapher’s Supplies"),
        ("a family or shrine token", "~"), ("a small bell", "Bell"), ("a pouch of offerings", "Pouch"),
        ("a copied list of names", "~"),
    ],
    "tianxia.background.artisan_s_child": [
        ("work clothes", TRAVEL), ("one artisan’s tool", "@artisan_tool"), ("a measuring cord", "String"),
        ("chalk or charcoal", "~"), ("repair scraps", "~"), ("a half-finished object", "~"),
        ("a promise owed to or by your teacher", "~"),
    ],
    "tianxia.background.beast_hunter": [
        ("travel clothes", TRAVEL), ("a hunting knife", "Bi Shou (Dagger)"),
        ("a simple ranged weapon or spear", "@simple_ranged | Duan Qiang (Spear)"),
        ("trapper’s tools or leatherworker’s tools", "~trapper’s tools | Leatherworker’s Tools"),
        ("a coil of cord", "Rope"), ("trail rations", "Rations*?"), ("a trophy from a beast you survived", "~"),
    ],
    "tianxia.background.border_scout": [
        ("travel clothes", TRAVEL), ("a shortbow or simple ranged weapon", "Duan Gong (Shortbow) | @simple_ranged"),
        ("a map case", "Case, Map or Scroll"), ("chalk or trail markers", "~"), ("a weather cloak", "~"),
        ("five days of rations", "Rations*5"), ("a warning token from a border post", "~"),
    ],
    "tianxia.background.clan_heir": [
        ("quality clothes", FINE), ("a clan token", "~"), ("writing tools", "Ink + Ink Pen"), ("a family letter", "~"),
        ("a signet or seal", "~"), ("a small inherited keepsake", "~"),
    ],
    "tianxia.background.criminal_runner": [
        ("practical dark clothes", TRAVEL), ("thieves’ tools", "Thieves’ Tools"), ("a small knife", "Bi Shou (Dagger)"),
        ("a coded token", "~"), ("a concealed pouch", "Pouch"), ("cheap travel papers", "~"),
        ("one sealed message you were never supposed to read", "~"),
    ],
    "tianxia.background.cursed_bloodline": [
        ("travel clothes", TRAVEL), ("a hooded cloak", "~"), ("a family token", "~"),
        ("a charm meant to hide or suppress your mark", "~"), ("ink and paper", "Ink + Paper"),
        ("a small weapon", "@small_weapon"),
    ],
    "tianxia.background.dream_touched": [
        ("soft travel clothes", TRAVEL), ("a dream journal", "Book"), ("ink", "Ink"), ("a sleeping mat", "Bedroll"),
        ("incense", "~"), ("a small charm against nightmares", "~"),
        ("one strange object you do not remember obtaining", "~"),
    ],
    "tianxia.background.exiled_noble": [
        ("worn fine clothes", FINE), ("a concealed family token", "~"), ("a small weapon", "@small_weapon"),
        ("a letter you have not decided whether to destroy", "~"), ("enough coin to look respectable once", "coin:1d20:GT"),
    ],
    "tianxia.background.forest_hermit": [
        ("weathered travel clothes", TRAVEL), ("a staff or simple weapon", "Gun (Staff) | @simple_weapon"),
        ("an herbalism kit", "Herbalism Kit"), ("a waterskin", "Waterskin"), ("a bedroll", "Bedroll"),
        ("five days of trail rations", "Rations*5"), ("a pouch of useful herbs", "Pouch"),
    ],
    "tianxia.background.furnace_laborer": [
        ("work clothes", TRAVEL), ("heavy gloves", "~"), ("a simple tool from your trade", "@artisan_tool"),
        ("a waterskin", "Waterskin"), ("a whetstone or chalk line", "~"),
        ("a scar from work that should have broken you", "~"),
    ],
    "tianxia.background.herb_gatherer": [
        ("travel clothes", TRAVEL), ("an herbalism kit", "Herbalism Kit"), ("drying paper", "Paper"),
        ("small jars", "~"), ("a gathering knife", "Bi Shou (Dagger)"), ("a field pouch", "Pouch"),
        ("a packet of common medicinal herbs", "~"),
    ],
    "tianxia.background.imperial_scholar": [
        ("scholar's robes", "Robe"), ("calligrapher's supplies", "Calligrapher’s Supplies"),
        ("a writing brush", "Ink Pen"), ("ink", "Ink"), ("a seal or school token", "~"),
        ("a copybook of laws or histories", "Book"), ("travel papers", "~"),
    ],
    "tianxia.background.jambudvipan_mystic": [
        ("travel robes", "Robe"), ("prayer beads or a meditation cord", "~"), ("an herbalism kit", "Herbalism Kit"),
        ("incense", "~"), ("a small ritual text", "Book"), ("a satchel of medicinal roots", "Pouch"),
    ],
    "tianxia.background.merchant_clan_scion": [
        ("fine travel clothes", FINE), ("a ledger", "Book"), ("writing tools", "Ink + Ink Pen"),
        ("a merchant token", "~"), ("a purse of mixed coin", "coin:1d20:GT"), ("a trade sample", "~"),
        ("one letter of introduction", "~"),
    ],
    "tianxia.background.military_brat": [
        ("sturdy clothes", TRAVEL), ("a simple weapon", "@simple_weapon"), ("a bedroll", "Bedroll"),
        ("a whetstone", "~"), ("a unit token or old insignia", "~"), ("field rations", "Rations*?"),
    ],
    "tianxia.background.monastery_novice": [
        ("simple robes", "Robe"), ("a staff", "Gun (Staff)"), ("prayer beads or training beads", "~"),
        ("a begging bowl", "~"), ("sandals", "~"), ("a copied verse", "~"),
    ],
    "tianxia.background.northern_steppe_rider": [
        ("riding clothes", TRAVEL), ("a shortbow or simple weapon", "Duan Gong (Shortbow) | @simple_weapon"),
        ("a riding kit", "~"), ("a weather cloak", "~"), ("a clan token", "~"), ("dried meat", "Rations*?"),
        ("a horsehair charm", "~"),
    ],
    "tianxia.background.puppeteer_s_child": [
        ("performer’s clothes", "Costume"), ("woodcarver’s tools", "Woodcarver’s Tools"), ("carving knives", "~"),
        ("paint", "~"), ("string", "String"), ("a small puppet or doll", "~"), ("a repair kit", "~"),
    ],
    "tianxia.background.river_child": [
        ("practical clothes", TRAVEL), ("a fishing line or net", "~fishing line | Net"),
        ("a river knife", "Bi Shou (Dagger)"), ("waterproof wrapping", "~"),
        ("a small charm for safe crossings", "~"), ("a coil of rope", "Rope"),
    ],
    "tianxia.background.sect_servant": [
        ("plain sect-issued clothes", TRAVEL), ("a work knife", "Bi Shou (Dagger)"),
        ("a cleaning or cooking kit", "~cleaning kit | Cook’s Utensils"), ("a copied schedule", "~"),
        ("a hidden scrap of overheard instruction", "~"), ("a servant token", "~"),
    ],
    "tianxia.background.shinobi_apprentice": [
        ("dark travel clothes", TRAVEL), ("a simple weapon", "@simple_weapon"), ("a climbing cord", "Rope"),
        ("a poisoner’s kit", "Poisoner’s Kit"), ("thieves’ tools", "Thieves’ Tools"),
        ("smoke pellets with no combat effect unless a printed rule allows", "~"), ("coded training notes", "~"),
    ],
    "tianxia.background.spirit_medium": [
        ("ritual clothes", "Robe"), ("incense", "~"), ("a bell or spirit token", "Bell | ~spirit token"),
        ("chalk or ash", "~"), ("a pouch of offerings", "Pouch"),
        ("a charm given by someone who believed you", "~"),
    ],
    "tianxia.background.talisman_apprentice": [
        ("work robes", "Robe"), ("calligrapher’s supplies", "Calligrapher’s Supplies"), ("blank paper", "Paper"),
        ("practice talisman scraps with no supernatural effect", "~"), ("ink", "Ink"), ("a straightedge", "~"),
        ("a sealed lesson you cannot yet read", "~"),
    ],
    "tianxia.background.temple_initiate": [
        ("simple robes", "Robe"), ("prayer beads", "~"), ("calligrapher’s supplies", "Calligrapher’s Supplies"),
        ("incense", "~"), ("a temple token", "~"), ("a small ritual text", "Book"),
        ("a charm against misfortune", "~"),
    ],
    "tianxia.background.traveling_performer": [
        ("performer’s clothes", "Costume"), ("a costume piece or mask", "~"),
        ("one instrument or performer’s kit", "@musical_instrument | ~performer’s kit"), ("travel papers", "~"), ("a small blade", "Bi Shou (Dagger)"),
        ("a collection bowl", "~"),
        ("a rumor learned from an audience member who thought you were not listening", "~"),
    ],
    "tianxia.background.village_child": [
        ("plain work clothes", TRAVEL), ("a farming tool or staff", "Lian (Sickle) | Shovel | Gun (Staff)"),
        ("a blanket", "Blanket"), ("a waterskin", "Waterskin"), ("five days of simple food", "Rations*5"),
        ("a village charm", "~"), ("a small gift from someone who hoped you would return", "~"),
    ],
    "tianxia.background.wandering_healer": [
        ("plain travel clothes", TRAVEL), ("a healer’s kit or herbalism kit", "Healer’s Kit | Herbalism Kit"),
        ("bandages", "~"), ("needle and thread", "~"), ("a small knife", "Bi Shou (Dagger)"),
        ("a medicine pouch", "Pouch"), ("a list of patients you could not save", "~"),
    ],
    "tianxia.background.war_refugee": [
        ("patched clothes", TRAVEL), ("a blanket", "Blanket"), ("a small weapon", "@small_weapon"),
        ("a family keepsake", "~"), ("travel rations", "Rations*?"), ("a waterskin", "Waterskin"),
        ("something you carried from home when you should have dropped it", "~"),
    ],
    "tianxia.background.workshop_apprentice": [
        ("work clothes", TRAVEL), ("one artisan’s tool", "@artisan_tool"), ("chalk or measuring string", "~chalk | String"),
        ("a repair kit", "~"), ("a half-finished project", "~"), ("a debt or promise owed to your teacher", "~"),
    ],
}

# Background wealth (owner direction 2026-09-22): the CL treasure budget is only the
# Factory's centre line; real fortunes vary widely with birth and luck.  The budget is
# multiplied by the Background's tier and by a seeded 1d20 fortune roll.
WEALTH_TIERS = {"destitute": 0.25, "poor": 0.5, "modest": 1.0, "comfortable": 2.0, "wealthy": 3.0, "rich": 4.0}
FORTUNE_ROLL = [  # (lowest d20 result, multiplier, label)
    (1, 0.1, "ruined"), (2, 0.4, "hard times"), (5, 0.7, "lean"), (9, 1.0, "ordinary"),
    (13, 1.3, "fortunate"), (17, 1.8, "prosperous"), (20, 3.0, "windfall"),
]
BACKGROUND_WEALTH = {
    "tianxia.background.abandoned_orphan": "destitute", "tianxia.background.war_refugee": "destitute",
    "tianxia.background.sect_servant": "destitute", "tianxia.background.river_child": "destitute",
    "tianxia.background.criminal_runner": "poor", "tianxia.background.village_child": "poor",
    "tianxia.background.furnace_laborer": "poor", "tianxia.background.herb_gatherer": "poor",
    "tianxia.background.monastery_novice": "poor", "tianxia.background.forest_hermit": "poor",
    "tianxia.background.beast_hunter": "poor", "tianxia.background.military_brat": "poor",
    "tianxia.background.spirit_medium": "poor", "tianxia.background.dream_touched": "poor",
    "tianxia.background.cursed_bloodline": "poor", "tianxia.background.puppeteer_s_child": "poor",
    "tianxia.background.traveling_performer": "poor", "tianxia.background.wandering_healer": "poor",
    "tianxia.background.artisan_s_child": "modest", "tianxia.background.workshop_apprentice": "modest",
    "tianxia.background.border_scout": "modest", "tianxia.background.northern_steppe_rider": "modest",
    "tianxia.background.talisman_apprentice": "modest", "tianxia.background.temple_initiate": "modest",
    "tianxia.background.ancestral_shrine_keeper": "modest", "tianxia.background.jambudvipan_mystic": "modest",
    "tianxia.background.shinobi_apprentice": "modest", "tianxia.background.imperial_scholar": "comfortable",
    "tianxia.background.exiled_noble": "wealthy", "tianxia.background.clan_heir": "rich",
    "tianxia.background.merchant_clan_scion": "rich",
}

# Path kits (draft §3).  Entries use the same specification language.
PATH_KITS = {
    "tianxia.path.body_refining": {
        "model": "5.5e Fighter/Monk",
        "option_a": [
            "Lacquered Lamellar",
            "Jian (Straight Sword) | Dao (Saber / Broadsword) | Qiang (Spear) | Chui (Hammer) | Guandao / Yanyuedao (Reclining Moon Blade)",
            "Shield | @martial_melee",
            "Biao Qiang (Javelin)*4",
            "Explorer’s Pack",
        ],
        "option_a_coin_cc": 100,
        "option_b_coin_cc": 1550,
    },
    "tianxia.path.qi_cultivation": {
        "model": "5.5e Wizard/Sorcerer",
        "option_a": [
            "Lacquered Leather",
            "Gun (Staff) | Bi Shou (Dagger)*2",
            "Qi Focus (Jade Orb)",
            "Scholar’s Pack",
        ],
        "option_a_coin_cc": 50,
        "option_b_coin_cc": 550,
    },
    "tianxia.path.spirit_awakening": {
        "model": "5.5e Cleric/Druid",
        "option_a": [
            "Gun (Staff) | Lian (Sickle)",
            "Spirit Tablet (Amulet) | Spirit Tablet (Emblem) | Spirit Tablet (Reliquary)",
            "Herbalism Kit",
            "Priest’s Pack",
        ],
        "option_a_coin_cc": 90,
        "option_b_coin_cc": 500,
    },
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def category_menus(items: list[dict]) -> dict[str, list[str]]:
    weapons = [item for item in items if item["category"] == "weapon"]

    def ranged(item: dict) -> bool:
        return item.get("attack_kind") == "ranged" or "ranged" in (item.get("proficiency_class") or "").lower()

    def ids(rows) -> list[str]:
        return [row["item_id"] for row in rows]

    by_name = {item["name"]: item for item in items}
    return {
        "simple_weapon": ids(w for w in weapons if w["proficiency"] == "simple"),
        "simple_ranged": ids(w for w in weapons if w["proficiency"] == "simple" and ranged(w)),
        "small_weapon": ids(
            w for w in weapons
            if w["proficiency"] == "simple" and not ranged(w) and re.search(r"\bLight\b", w["properties"])
        ),
        "martial_melee": ids(w for w in weapons if w["proficiency"] == "martial" and not ranged(w)),
        "artisan_tool": [by_name[name]["item_id"] for name in ARTISAN_TOOLS],
        "musical_instrument": ids(item for item in items if item["category"] == "instrument"),
    }


def resolve_entry(spec: str, printed: str | None, by_name: dict[str, dict], menus: dict[str, list[str]]) -> dict:
    def item_ref(text: str) -> dict:
        text = text.strip()
        if text.startswith("@"):
            menu = text[1:]
            if menu not in menus or not menus[menu]:
                raise SystemExit(f"unknown or empty category menu: {text}")
            return {"kind": "category", "menu": menu}
        if text.startswith("~"):
            return {"kind": "trinket", "text": text[1:] or printed}
        name, _, quantity = text.partition("*")
        if name not in by_name:
            raise SystemExit(f"catalog item not found: {name!r} (for {printed!r})")
        row = {"kind": "item", "item_id": by_name[name]["item_id"], "quantity": 1 if quantity in ("", "?") else int(quantity)}
        if quantity == "?":
            row["quantity_printed"] = False
        return row

    if spec.startswith("coin:"):
        _, dice, unit = spec.split(":")
        count, sides = (int(part) for part in dice.split("d"))
        entry = {"kind": "coin", "roll": {"count": count, "sides": sides}, "unit": unit,
                 "note": "The printed kit names coin without an amount; owner ruling 2026-09-22 sets 1d20 Gold Taels."}
    elif spec == "~":
        entry = {"kind": "trinket"}
    elif "|" in spec:
        options = []
        for option in spec.split("|"):
            parts = [item_ref(part) for part in option.split("+")]
            options.append(parts[0] if len(parts) == 1 else {"kind": "bundle", "items": parts})
        entry = {"kind": "choice", "options": options, "fallback_index": 0}
    elif spec.startswith("@"):
        entry = {"kind": "choice", "options": [item_ref(spec)], "fallback_index": 0}
    elif "+" in spec:
        entry = {"kind": "bundle", "items": [item_ref(part) for part in spec.split("+")]}
    else:
        entry = item_ref(spec)
    if printed is not None:
        entry = {"printed": printed, **entry}
    return entry


def rebuild_sentence(phrases: list[str]) -> str:
    return PREFIX + ", ".join(phrases[:-1]) + ", and " + phrases[-1] + "."


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    catalog_file = APP / CATALOG_PATH
    background_file = APP / BACKGROUND_AUTHORITY_PATH
    catalog = json.loads(catalog_file.read_text(encoding="utf-8"))
    backgrounds = json.loads(background_file.read_text(encoding="utf-8"))["backgrounds"]
    by_name = {item["name"]: item for item in catalog["items"]}
    menus = category_menus(catalog["items"])

    if set(BACKGROUND_KITS) != {row["background_id"] for row in backgrounds}:
        raise SystemExit("background kit table does not cover exactly the Background authority")
    background_kits = {}
    for row in backgrounds:
        raw = row["starting_equipment"]["raw_authority"]
        entries = BACKGROUND_KITS[row["background_id"]]
        if rebuild_sentence([printed for printed, _ in entries]) != raw:
            raise SystemExit(f"printed kit does not rebuild exactly: {row['background_id']}")
        background_kits[row["background_id"]] = {
            "display_name": row["display_name"],
            "raw_authority": raw,
            "raw_authority_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "entries": [resolve_entry(spec, printed, by_name, menus) for printed, spec in entries],
            "wealth_tier": BACKGROUND_WEALTH[row["background_id"]],
        }
    path_kits = {}
    for path_id, kit in PATH_KITS.items():
        path_kits[path_id] = {
            "model": kit["model"],
            "option_a": {"entries": [resolve_entry(spec, None, by_name, menus) for spec in kit["option_a"]], "coin_cc": kit["option_a_coin_cc"]},
            "option_b": {"entries": [], "coin_cc": kit["option_b_coin_cc"]},
            "fallback_option": "option_a",
        }
    authority = {
        "schema_version": SCHEMA,
        "rules": {
            "starting_kit": "Printed Background kit plus the kit of the character's highest Path (ties: the Method's first Path), option A or B.",
            "choices": "Every choice is a closed menu; the local model picks, and the first option is the deterministic fallback.",
            "trinkets": "Printed entries with no catalog item are kept verbatim with value 0; nothing is invented.",
            "unprinted_quantity": "Where the printed kit names an item without a quantity, one is given (quantity_printed false).",
            "currency": "Coin in Copper Cash (1 ST = 10 CC, 1 GT = 100 CC); low-gold economy.",
        },
        "sources": {
            "catalog": {"path": CATALOG_PATH, "sha256": sha256_file(catalog_file)},
            "path_kit_design": "docs/plans/EQUIPMENT_AND_TREASURE_DRAFT_2026-09-22.md §3",
        },
        "wealth": {
            "rule": "Treasure budget = CL budget x Background wealth tier x seeded 1d20 fortune multiplier; the Realm grade cap still applies.",
            "tiers": WEALTH_TIERS,
            "fortune_roll": [{"min_roll": low, "multiplier": mult, "label": label} for low, mult, label in FORTUNE_ROLL],
        },
        "category_menus": menus,
        "background_kits": background_kits,
        "path_kits": path_kits,
    }
    args.output.write_text(json.dumps(authority, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    kinds: dict[str, int] = {}
    for kit in background_kits.values():
        for entry in kit["entries"]:
            kinds[entry["kind"]] = kinds.get(entry["kind"], 0) + 1
    print(json.dumps({"backgrounds": len(background_kits), "entry_kinds": kinds, "menus": {k: len(v) for k, v in menus.items()}}))


if __name__ == "__main__":
    main()
