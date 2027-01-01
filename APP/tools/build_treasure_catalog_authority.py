#!/usr/bin/env python3
"""Build the treasure catalog from the pinned Bible's treasury chapters.

The checked-in authority supplies published IDs and legacy metadata not printed
in the Bible. A renamed entry or changed mechanical field requires reconciliation before
regenerating; new IDs are appended in chapter order.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_treasure_weapon_authority import sha256_bytes, slug  # noqa: E402

CATALOG = "authority/Tianxia_Treasure_Catalog_Authority_R1.json"
TREASURY = "authority/bible/06_treasury_and_armory"
WONDROUS = f"{TREASURY}/04_treasures_and_artifacts.md"
CONSUMABLES = f"{TREASURY}/03_consumables_pills_and_talismans.md"
_ENTRY = re.compile(
    r"^### (?P<name>[^\n]+)\n(?P<meta>\*\*Grade:\*\* [^\n]+)\n"
    r"(?P<body>.*?)(?=^#{1,3} |^---$|\Z)", re.M | re.S,
)
_FIELD = re.compile(r"\*\*([A-Za-z ]+):\*\* (.+)|\*(Aspects|Set): (.+)\*")
_TO_A_TAEL = {"GT": 1, "ST": 10, "CC": 100}
_ENHANCEMENT = re.compile(
    r"\*\*\+(\d+) enhancement bonus to (Strength|Dexterity|Constitution|Intelligence|Wisdom|Charisma)\*\*",
    re.I,
)


def _gold(printed: str) -> int | float:
    """A printed price in gold taels: 8 ST is 0.8 and 5 CC is 0.05."""
    amount, coin = printed.split()
    number, parts = int(amount.replace(",", "")), _TO_A_TAEL[coin]
    return number / parts if number % parts else number // parts


def _entries(raw: bytes):
    """Every printed entry with a market price: Immortal entries are priceless and
    the Treasure Set headings only name their pieces."""
    text = raw.decode("utf-8")
    for match in _ENTRY.finditer(text):
        start = text.count("\n", 0, match.start()) + 1
        section = match[0].rstrip()
        fields = {}
        for part in match["meta"].split(" · "):
            field = _FIELD.fullmatch(part)
            if field is None:
                raise SystemExit(f"unreadable metadata for {match['name']}: {part!r}")
            fields[field[1] or field[3]] = field[2] or field[4]
        if fields["Grade"] == "Immortal" or "Set Type" in fields:
            continue
        yield match["name"], fields, match["body"].strip(), {
            "line_start": start, "line_end": start + section.count("\n"),
        }


def _worn_forms(raw: bytes) -> dict[str, str]:
    """The pinned chapter's Typical Worn Forms column, indexed by printed form."""
    forms = {}
    table = raw.decode("utf-8").partition("| Body Slot | Typical Worn Forms |")[2].split("\n\n", 1)[0]
    for match in re.finditer(r"^\| \*\*([^*]+)\*\* \| ([^|]+) \|", table, re.M):
        slot, printed = match.groups()
        slot = slot.removesuffix(" (2)")
        for form in printed.partition(" *(")[0].split(", "):
            form = form.strip().casefold()
            # Plural "lenses" does not establish that a single viewing
            # lens is a worn form. Match the other regular singular/plurals.
            if not form.endswith("ses"):
                forms[form[:-1] if form.endswith("s") else form + "s"] = slot
            forms[form] = slot
    return forms


def _wondrous(name: str, fields: dict, body: str, forms: dict[str, str]) -> dict:
    item_type, _, detail = fields["Type"].partition(" (")
    detail = detail.removesuffix(")")
    body_slot = detail if detail in forms.values() else ""  # otherwise the object's kind, e.g. Needle Case
    attunement = fields["Attunement"]
    slots = 0 if attunement == "No Attunement" else int(attunement.split()[0])
    # An explicit slot wins. For old unbracketed entries, match the form,
    # not stray body-part words in the name or rules (e.g. Hand Furnace).
    # A set with its own printed wearing locations is not an ordinary ring.
    title = name.casefold().split(" of ", 1)[0]
    named_slot = next((slot for form, slot in forms.items()
                       if title == form or title.endswith((" " + form, "-" + form))), "")
    inferred_slot = forms.get(item_type.casefold(), named_slot)
    if re.search(r"\bworn on the [^.!?\n]+, [^.!?\n]+", body, re.I):
        inferred_slot = ""
    row = {
        "item_type": item_type, "attunement_slots": slots,
        "value_gt": _gold(fields["Appraisal"]),
        "body_slot": body_slot or inferred_slot,
    }
    if match := _ENHANCEMENT.search(body):
        if not row["body_slot"] or not slots:
            raise SystemExit("ability-enhancing treasure must print a body slot and attunement cost")
        amount, ability = match.groups()
        row["ability_enhancement"] = {"ability": ability[:3].upper(), "bonus": int(amount)}
    return row


def _consumable(_name: str, fields: dict, _body: str) -> dict:
    price, batch = fields["Price"].split(" per ")
    quantity, unit = batch.split(" ", 1)
    return {
        "family": fields["Family"], "activation": fields["Activation"],
        "batch_price_gt": _gold(price),
        "batch_quantity": int(quantity), "batch_unit": unit,
    }


def _rows(raw: bytes, existing: list[dict], kind: str, parse_fields, guarded_fields: tuple) -> list[dict]:
    identity = "treasure_id" if kind == "wondrous" else "consumable_id"
    by_name = {row["name"]: row for row in existing}
    next_number = max((row["number"] for row in existing), default=0) + 1
    defaults = {} if kind == "wondrous" else {"tags": []}
    rows, seen, differences = [], set(), {}
    for name, fields, body, source in _entries(raw):
        # Set weapons, armor and shields are equipment, not Wondrous Treasures.
        if fields.get("Type", "").startswith(("Weapon", "Armor", "Shield")):
            continue
        if name in seen:
            raise SystemExit(f"duplicate Bible entry: {name}")
        seen.add(name)
        old = by_name.get(name)
        if old is None:
            old = {**defaults, "number": next_number,
                   identity: f"tianxia.treasure.{kind}.{next_number:03d}.{slug(name)}"}
            next_number += 1
        row = {**old, **parse_fields(name, fields, body), "name": name, "grade": fields["Grade"], "text": body,
               "aspect_influences": [aspect.strip() for aspect in fields["Aspects"].split(",")],
               "source": source}
        if name in by_name:
            changed = [key for key in guarded_fields if old[key] != row[key]]
            if changed:
                differences[name] = ", ".join(changed)
        rows.append(row)
    differences.update((name, "missing by name") for name in by_name.keys() - seen)
    if differences:
        label = "Wondrous" if kind == "wondrous" else "consumable"
        details = "\n".join(f"{name}: {reason}" for name, reason in sorted(differences.items()))
        raise SystemExit(f"STOPPED: {len(differences)} existing {label} rows differ from the Bible\n{details}")
    return sorted(rows, key=lambda row: row["number"])


SHELF = f"{TREASURY}/05_the_last_shelf.md"


def lifetime_pills(app):
    chapter = (app / SHELF).read_text().split("## 2.")[0]
    rules = json.loads((app / "combat/rules/lifetime_pills.json").read_text())
    for match in re.finditer(r"^\*\*(.+?)\*\*\n(.+\n\*Recipe:\* .+)$", chapter, re.M):
        name, text = match.groups()
        rule = rules[name]
        start = chapter.count("\n", 0, match.start()) + 1
        yield {"name": name, "text": text, "grade": "Immortal", "item_type": "Pill",
               "family": "Pills of the Last Furnace", "batch_quantity": 1, "batch_unit": "pill",
               "activation": "Action" if "action" in rule else "Outside combat",
               "consumable_id": "tianxia.treasure.pill." + slug(name), "lifetime": rule,
               "source": {"path": SHELF, "line_start": start, "line_end": start + 2}}


def folded_arrays(app):
    lines = (app / SHELF).read_text().splitlines()
    start = lines.index("## 2. Folded Arrays")
    opening = "\n".join(lines[start + 2:lines.index("### Sovereign Arrays")]).strip()
    for i in range(start, lines.index("## 3. Where They Are")):
        line = lines[i]
        if line.startswith("### ") and line.endswith(" Arrays"):
            grade = line.split()[1]
        if match := re.fullmatch(r"\*\*(.+?)\*\* · (.+)", line):
            name = match[1]
            yield {"name": name, "treasure_id": "tianxia.treasure.array." + slug(name),
                   "item_type": "Folded Array", "family": "Array Seed", "grade": grade, "attunement_slots": 1,
                   "text": "\n".join(lines[i:i+3]) + "\n\n" + opening,
                   "source": {"line_start": i + 1, "line_end": i + 3}}


def build(app: Path, baseline: dict, *, expected_counts=(440, 176)) -> dict:
    """Resolve printed data against the catalog's published names and IDs."""
    wondrous = (app / WONDROUS).read_bytes()
    consumables = (app / CONSUMABLES).read_bytes()
    forms = _worn_forms(wondrous)
    rows = {
        "wondrous": _rows(wondrous, baseline["wondrous"], "wondrous",
                          lambda name, fields, body: _wondrous(name, fields, body, forms),
                          ("grade", "attunement_slots")),
        "consumables": _rows(consumables, baseline["consumables"], "consumable", _consumable,
                             ("grade", "activation", "family", "batch_price_gt", "batch_quantity", "batch_unit")),
    }
    rows["pills"], rows["arrays"] = list(lifetime_pills(app)), list(folded_arrays(app))
    wondrous_count, consumable_count = expected_counts
    if [row["number"] for row in rows["wondrous"]] != list(range(1, wondrous_count + 1)):
        raise SystemExit(f"expected Wondrous Treasures 1-{wondrous_count}, found {len(rows['wondrous'])}")
    # Legacy consumable numbers have gaps for excluded Immortal entries.
    if len({row["number"] for row in rows["consumables"]}) != consumable_count:
        raise SystemExit(f"expected {consumable_count} consumables, found {len(rows['consumables'])}")
    return {
        **baseline, **rows,
        "sources": {
            "bible_treasures": {"path": WONDROUS},
            "arrays": {"path": SHELF},
            "bible_consumables": {"path": CONSUMABLES},
        },
        "counts": {kind: len(entries) for kind, entries in rows.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=APP / CATALOG)
    args = parser.parse_args()
    baseline = json.loads((APP / CATALOG).read_text(encoding="utf-8"))
    authority = build(APP, baseline)
    args.output.write_text(json.dumps(authority, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(authority["counts"]), sha256_bytes(args.output.read_bytes()))


if __name__ == "__main__":
    main()
