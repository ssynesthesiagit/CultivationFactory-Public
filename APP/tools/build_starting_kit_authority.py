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
  "coin:1d20:GT"    printed coin with no printed amount: a seeded roll
Choice options may themselves be "~text" trinkets.

Path kits follow the 5.5e "choose A or B" pattern.  Coin is in Copper Cash.

Usage:
  python build_starting_kit_authority.py --output authority/Tianxia_Starting_Kit_Authority_R1.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from path_keys import BY_SHORT_NAME, PATHS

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
        ("brush & ink", "Ink Pen + Ink"), ("school seal/token", "~"),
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
    "tianxia.background.canal_hauler": [
        ("patched work clothes", TRAVEL), ("hauling strap", "~"), ("50 feet of rope", "Rope"),
        ("Gun (staff)", "Gun (Staff)"), ("straw sandals", "~"), ("wage tally", "~"),
        ("2 days poor rations", "Rations*2"),
    ],
    "tianxia.background.registry_debtor": [
        ("grey debtor's clothes", TRAVEL), ("opened iron collar", "~"), ("copy of the debt with three seals", "~"),
        ("brush & ink", "Ink Pen + Ink"), ("worn work knife", "Bi Shou (Dagger)"),
        ("2 days poor rations", "Rations*2"),
    ],
    "tianxia.background.executioner_s_child": [
        ("dark plain clothes", TRAVEL), ("hood", "~"),
        ("Fu (short axe) or Duan Dao (short saber)", "Fu (Short Axe) | Duan Dao (Short Saber)"),
        ("whetstone & oil", "~whetstone + Oil"), ("office token", "~"), ("small book of names", "Book"),
    ],
    "tianxia.background.corpse_carrier": [
        ("undyed hemp clothes", TRAVEL), ("face cloth", "~"), ("shoulder pole", "Pole"), ("spade", "Shovel"),
        ("burial cloth", "~"), ("incense", "~"), ("paper money", "~"), ("small bell", "Bell"),
    ],
    "tianxia.background.sumo_stable_novice": [
        ("mawashi belt", "~"), ("cotton robe", "Robe"), ("wooden clogs", "~"), ("stew pot", "Pot, Iron"),
        ("pouch of purifying salt", "Pouch"), ("stable token", "~"), ("5 days rations", "Rations*5"),
    ],
    "tianxia.background.ronin_s_child": [
        ("faded house robe with the crest cut out", "Robe"),
        ("Duan Jian (short sword) in a worn scabbard", "Duan Jian (Short Sword)"), ("whetstone", "~"),
        ("paper umbrella", "~"), ("letter of dismissal", "~"),
    ],
    "tianxia.background.tide_diver": [
        ("white diving wrap", "~"), ("headcloth", "~"), ("weighted rope", "Rope"),
        ("Duan Cha (short trident)", "Duan Cha (Short Trident)"), ("shell knife", "Bi Shou (Dagger)"),
        ("net bag", "~"), ("1 flawed pearl (1 GT)", "~"),
    ],
    "tianxia.background.elephant_keeper": [
        ("cotton wrap", "~"), ("hooked goad", "~"), ("simple weapon", "@simple_weapon"), ("brass bell", "Bell"),
        ("grooming brush", "~"), ("lamp oil", "Oil"), ("festival paint", "~"), ("flower garland", "~"),
    ],
    "tianxia.background.formation_mason": [
        ("dusty work wrap", "~"), ("Shou Chui (light hammer) & chisel", "Shou Chui (Light Hammer) + ~chisel"),
        ("measuring cord", "String"), ("chalk", "~"), ("plumb bob", "~"), ("rubbing of a temple floor", "~"),
        ("chip of a broken stone", "~"),
    ],
    "tianxia.background.fire_temple_tender": [
        ("scorched robe", "Robe"), ("long iron tongs", "~"), ("covered ember pot", "~"), ("tinder", "Tinderbox"),
        ("lamp oil", "Oil"), ("sandalwood", "~"), ("prayer cord", "~"),
    ],
    "tianxia.background.blood_debt_hostage": [
        ("riding clothes in another clan's colors", TRAVEL), ("half of a broken oath arrow", "~"),
        ("simple weapon", "@simple_weapon"), ("riding kit", "~"), ("weather cloak", "~"),
        ("dried meat", "Rations*?"),
    ],
    "tianxia.background.storm_struck": [
        ("weather cloak with a burned hole", "~"), ("travel clothes", TRAVEL), ("charred Gun (staff)", "Gun (Staff)"),
        ("lump of melted buckle", "~"), ("storm charm", "~"), ("3 days rations", "Rations*3"),
    ],
}

# Background wealth: the CL treasure budget is only the
# Factory's centre line; real fortunes vary widely with birth and luck.  The budget is
# multiplied by the Background's tier and by a seeded 1d20 fortune roll.
WEALTH_TIERS = {"destitute": 0.25, "poor": 0.5, "modest": 1.0, "comfortable": 2.0, "wealthy": 3.0, "rich": 4.0}
FORTUNE_ROLL = [  # (lowest d20 result, multiplier, label)
    (1, 0.1, "ruined"), (2, 0.4, "hard times"), (5, 0.7, "lean"), (9, 1.0, "ordinary"),
    (13, 1.3, "fortunate"), (17, 1.8, "prosperous"), (20, 3.0, "windfall"),
]

# Path kits (Book 1 ch.12, Path Starting Kits).  Entries use the same specification language.
PATH_KITS = {
    BY_SHORT_NAME["Body"]: {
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
    BY_SHORT_NAME["Qi"]: {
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
    BY_SHORT_NAME["Spirit"]: {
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
for path_id, path in PATHS.items():
    if path_id not in PATH_KITS:
        PATH_KITS[path_id] = PATH_KITS[BY_SHORT_NAME[path["index"]["path_profile"].get("starting_kit", "Body")]]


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
                 "note": "The printed kit names coin without an amount; the Factory gives 1d20 Gold Taels."}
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
            "wealth_tier": row["wealth_tier"],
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
