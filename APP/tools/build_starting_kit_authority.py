#!/usr/bin/env python3
"""Build the starting-kit authority: printed Background kits and Path kits as catalog items.

The ``BACKGROUND_KITS`` table below is the typed kit spec: each printed entry
phrase is bound to the Mortal equipment catalog.  Background rows in
Background_Core_Authority_v1 carry only typed grants now; the displayed
Background text comes from the pinned Bible passage.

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
BACKGROUND_AUTHORITY_PATH = "non_aspect_authority/authority/Background_Core_Authority_v1.json"
SCHEMA = "TianxiaFoundry.StartingKitAuthority.v1"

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
        ("worn common clothes", TRAVEL), ("small knife", "Bi Shou (Dagger)"), ("thieves' tools", "Thieves’ Tools"),
        ("bedroll", "Bedroll"), ("hidden pouch", "Pouch"), ("3 days poor rations", "Rations*3"),
        ("1 keepsake", "~"),
    ],
    "tianxia.background.ancestral_shrine_keeper": [
        ("plain ritual clothes", "Robe"), ("incense", "~"), ("calligrapher’s supplies", "Calligrapher’s Supplies"),
        ("shrine token", "~"), ("small bell", "Bell"), ("offering pouch", "Pouch"),
        ("copied list of names", "~"),
    ],
    "tianxia.background.artisan_s_child": [
        ("work clothes", TRAVEL), ("one artisan’s tool", "@artisan_tool"), ("measuring cord", "String"),
        ("chalk/charcoal", "~"), ("repair scraps", "~"), ("half-finished object", "~"),
        ("teacher's promise", "~"),
    ],
    "tianxia.background.beast_hunter": [
        ("travel clothes", TRAVEL), ("hunting knife", "Bi Shou (Dagger)"),
        ("simple ranged weapon or spear", "@simple_ranged | Duan Qiang (Spear)"),
        ("Leatherworker's/Trapper's Tools", "~trapper’s tools | Leatherworker’s Tools"),
        ("cord", "Rope"), ("rations", "Rations*?"), ("beast trophy", "~"),
    ],
    "tianxia.background.border_scout": [
        ("travel clothes", TRAVEL), ("shortbow or simple ranged weapon", "Duan Gong (Shortbow) | @simple_ranged"),
        ("map case", "Case, Map or Scroll"), ("chalk/trail markers", "~"), ("weather cloak", "~"),
        ("5 days rations", "Rations*5"), ("border warning token", "~"),
    ],
    "tianxia.background.clan_heir": [
        ("Fine clothes", FINE), ("clan token", "~"), ("ink & pen", "Ink + Ink Pen"), ("family letter", "~"),
        ("signet seal", "~"), ("inherited keepsake", "~"),
    ],
    "tianxia.background.criminal_runner": [
        ("practical dark clothes", TRAVEL), ("thieves’ tools", "Thieves’ Tools"), ("small knife", "Bi Shou (Dagger)"),
        ("coded token", "~"), ("concealed pouch", "Pouch"), ("cheap travel papers", "~"),
        ("1 sealed unread message", "~"),
    ],
    "tianxia.background.cursed_bloodline": [
        ("travel clothes", TRAVEL), ("hooded cloak", "~"), ("family token", "~"),
        ("mark-hiding charm", "~"), ("ink and paper", "Ink + Paper"),
        ("small weapon", "@small_weapon"),
    ],
    "tianxia.background.dream_touched": [
        ("soft travel clothes", TRAVEL), ("dream journal", "Book"), ("ink", "Ink"), ("sleeping mat", "Bedroll"),
        ("incense", "~"), ("anti-nightmare charm", "~"),
        ("1 unexplained object", "~"),
    ],
    "tianxia.background.exiled_noble": [
        ("worn fine clothes", FINE), ("concealed family token", "~"), ("small weapon", "@small_weapon"),
        ("an undestroyed letter", "~"), ("purse (1d20 GT)", "coin:1d20:GT"),
    ],
    "tianxia.background.forest_hermit": [
        ("weathered travel clothes", TRAVEL), ("staff or simple weapon", "Gun (Staff) | @simple_weapon"),
        ("Herbalism Kit", "Herbalism Kit"), ("waterskin", "Waterskin"), ("bedroll", "Bedroll"),
        ("5 days rations", "Rations*5"), ("herb pouch", "Pouch"),
    ],
    "tianxia.background.furnace_laborer": [
        ("work clothes", TRAVEL), ("heavy gloves", "~"), ("trade tool", "@artisan_tool"),
        ("waterskin", "Waterskin"), ("whetstone or chalk line", "~"),
        ("work scar", "~"),
    ],
    "tianxia.background.herb_gatherer": [
        ("travel clothes", TRAVEL), ("Herbalism Kit", "Herbalism Kit"), ("drying paper", "Paper"),
        ("small jars", "~"), ("gathering knife", "Bi Shou (Dagger)"), ("field pouch", "Pouch"),
        ("common medicinal herbs", "~"),
    ],
    "tianxia.background.imperial_scholar": [
        ("scholar's robes", "Robe"), ("calligrapher's supplies", "Calligrapher’s Supplies"),
        ("brush & ink", "Ink Pen"), ("ink", "Ink"), ("school seal/token", "~"),
        ("law/history copybook", "Book"), ("travel papers", "~"),
    ],
    "tianxia.background.jambudvipan_mystic": [
        ("travel robes", "Robe"), ("prayer beads or meditation cord", "~"), ("Herbalism Kit", "Herbalism Kit"),
        ("incense", "~"), ("ritual text", "Book"), ("satchel of medicinal roots", "Pouch"),
    ],
    "tianxia.background.merchant_clan_scion": [
        ("fine travel clothes", FINE), ("a ledger", "Book"), ("ink & pen", "Ink + Ink Pen"),
        ("merchant token", "~"), ("purse of mixed coin", "coin:1d20:GT"), ("trade sample", "~"),
        ("letter of introduction", "~"),
    ],
    "tianxia.background.military_brat": [
        ("sturdy clothes", TRAVEL), ("a simple weapon", "@simple_weapon"), ("bedroll", "Bedroll"),
        ("whetstone", "~"), ("unit insignia", "~"), ("field rations", "Rations*?"),
    ],
    "tianxia.background.monastery_novice": [
        ("simple robes", "Robe"), ("a staff", "Gun (Staff)"), ("prayer/training beads", "~"),
        ("begging bowl", "~"), ("sandals", "~"), ("copied verse", "~"),
    ],
    "tianxia.background.northern_steppe_rider": [
        ("riding clothes", TRAVEL), ("shortbow or simple weapon", "Duan Gong (Shortbow) | @simple_weapon"),
        ("riding kit", "~"), ("weather cloak", "~"), ("clan token", "~"), ("dried meat", "Rations*?"),
        ("horsehair charm", "~"),
    ],
    "tianxia.background.puppeteer_s_child": [
        ("performer’s clothes", "Costume"), ("woodcarver’s tools", "Woodcarver’s Tools"), ("carving knives", "~"),
        ("paint", "~"), ("string", "String"), ("small puppet/doll", "~"), ("repair kit", "~"),
    ],
    "tianxia.background.river_child": [
        ("practical clothes", TRAVEL), ("fishing line or net", "~fishing line | Net"),
        ("river knife", "Bi Shou (Dagger)"), ("waterproof wrapping", "~"),
        ("crossing charm", "~"), ("coil of rope", "Rope"),
    ],
    "tianxia.background.sect_servant": [
        ("Plain sect clothes", TRAVEL), ("work knife", "Bi Shou (Dagger)"),
        ("cleaning/cooking kit", "~cleaning kit | Cook’s Utensils"), ("copied schedule", "~"),
        ("overheard instruction scrap", "~"), ("servant token", "~"),
    ],
    "tianxia.background.shinobi_apprentice": [
        ("dark travel clothes", TRAVEL), ("a simple weapon", "@simple_weapon"), ("climbing cord", "Rope"),
        ("Poisoner's Kit", "Poisoner’s Kit"), ("thieves’ tools", "Thieves’ Tools"),
        ("mundane smoke pellets", "~"), ("coded training notes", "~"),
    ],
    "tianxia.background.spirit_medium": [
        ("ritual clothes", "Robe"), ("incense", "~"), ("bell or spirit token", "Bell | ~spirit token"),
        ("chalk/ash", "~"), ("offering pouch", "Pouch"),
        ("charm from a believer", "~"),
    ],
    "tianxia.background.talisman_apprentice": [
        ("work robes", "Robe"), ("calligrapher’s supplies", "Calligrapher’s Supplies"), ("blank paper", "Paper"),
        ("practice scraps", "~"), ("ink", "Ink"), ("straightedge", "~"),
        ("sealed unreadable lesson", "~"),
    ],
    "tianxia.background.temple_initiate": [
        ("simple robes", "Robe"), ("prayer beads", "~"), ("calligrapher’s supplies", "Calligrapher’s Supplies"),
        ("incense", "~"), ("temple token", "~"), ("ritual text", "Book"),
        ("ward charm", "~"),
    ],
    "tianxia.background.traveling_performer": [
        ("performer’s clothes", "Costume"), ("costume piece or mask", "~"),
        ("1 musical instrument or performer's kit", "@musical_instrument | ~performer’s kit"), ("travel papers", "~"), ("small blade", "Bi Shou (Dagger)"),
        ("collection bowl", "~"),
        ("overheard rumor", "~"),
    ],
    "tianxia.background.village_child": [
        ("plain work clothes", TRAVEL), ("farming tool or staff", "Lian (Sickle) | Shovel | Gun (Staff)"),
        ("a blanket", "Blanket"), ("waterskin", "Waterskin"), ("5 days food", "Rations*5"),
        ("village charm", "~"), ("parting gift", "~"),
    ],
    "tianxia.background.wandering_healer": [
        ("plain travel clothes", TRAVEL), ("Healer's or Herbalism Kit", "Healer’s Kit | Herbalism Kit"),
        ("bandages", "~"), ("needle & thread", "~"), ("small knife", "Bi Shou (Dagger)"),
        ("medicine pouch", "Pouch"), ("list of lost patients", "~"),
    ],
    "tianxia.background.war_refugee": [
        ("patched clothes", TRAVEL), ("a blanket", "Blanket"), ("small weapon", "@small_weapon"),
        ("family keepsake", "~"), ("rations", "Rations*?"), ("waterskin", "Waterskin"),
        ("1 sentimental burden from home", "~"),
    ],
    "tianxia.background.workshop_apprentice": [
        ("work clothes", TRAVEL), ("one artisan’s tool", "@artisan_tool"), ("chalk/measuring string", "~chalk | String"),
        ("repair kit", "~"), ("half-finished project", "~"), ("debt/promise to teacher", "~"),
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
        entries = BACKGROUND_KITS[row["background_id"]]
        background_kits[row["background_id"]] = {
            "display_name": row["display_name"],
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
