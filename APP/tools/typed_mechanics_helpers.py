"""Catalogue identities, Bible passages and printed heading tags."""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from functools import cache
from pathlib import Path

from factory_authoring.insight_sources import ORIGIN_KIND, ORIGIN_PREFIX, TREASURE_KIND, catalog_insight_sources
from non_aspect_authority.subpath_excerpts import BIBLE_ROOT, bible_file_sha, bible_index, bible_section_at_line, bible_sections, resolve_bible

APP = Path(__file__).resolve().parents[1]
CATALOG = APP / "catalog_authority/cat3/generated/catalog_authority.v1.json"
BASE_ABILITY_SOURCES = APP / "authority/typed_mechanics/base_ability_sources.json"  # Dreamscape, Fragrance


@cache
def _headings(path: str):
    headings = defaultdict(list)
    for number, line in enumerate(bible_index(BIBLE_ROOT).get_lines(path.removeprefix("authority/bible/")), 1):
        label = re.split(r"\s+\*\(|:\*\*|\*\*:", line.strip())[0]
        headings[label].append(number)
    return headings


def source_line(source: dict) -> int:
    path = source.get("source_path") or source["path"]
    return _headings(path)[source["heading"]][source.get("occurrence", 0)]


def _source(provenance: dict) -> dict:
    return {"path": provenance["source_path"], "line": source_line(provenance)}


_OWN_TAGS = re.compile(r"\*\(([^()]*)\)\*")
_TAG = re.compile(r"[A-Z][A-Za-z'’-]*(?: [A-Z][A-Za-z'’-]*){0,2}")
_FAMILY_HEADING = re.compile(r"#+\s+([A-Z][\w-]*) Talents\b")
_NOT_A_TAG = re.compile(r"^(?:Prereq|Requires|Expend|Cost|Passive|Action|Bonus Action|Reaction|Upgrades?|Free|CP|Stamina|LR|SR|Short Rest|Long Rest|Week|Touch|Self)\b")


def heading_tags(text: str, parent_text: str = "") -> list[str]:
    """The talent families an entry's printed title names: "### Bend the Blade *(Response, Redirection)*", "- **Spell
    Breaker *(Counter)*:** ...", and for a part, its own line's title and its group's heading ("### Counter Talents")."""
    tags = []
    for title in text.split("\n") if parent_text else text.split("\n", 1)[:1]:
        if title.startswith("- "):
            title = re.split(r":\*\*|\*\*:", title, maxsplit=1)[0]
        printed = _OWN_TAGS.search(title) if title.startswith(("#", "- ")) else None
        tags += [tag for part in re.split(r",|/|\bor\b", printed.group(1)) if _TAG.fullmatch(tag := part.strip())
                 and not _NOT_A_TAG.match(tag) and tag not in tags] if printed else []
    family = _FAMILY_HEADING.match(parent_text)
    if family and family.group(1) not in tags:
        tags.append(family.group(1))
    return tags or (heading_tags(parent_text) if parent_text else [])


def _gather_sources() -> list[dict]:
    catalog = json.loads(CATALOG.read_bytes())
    rows: list[dict] = []
    for row in catalog["talents"]:
        text, source = _position_entry({"source": _source(row["source_provenance"])})
        rows.append({"id": row["canonical_talent_id"], "name": row["display_name"], "kind": "talent", "text": text,
                     "aspect_id": row.get("owning_canonical_aspect_id"), "source": source})
    for row in catalog["aspect_base_ability_authority"]:
        rows.append({"id": row["candidate_record_id"], "name": row["display_name"], "kind": "base_ability", "text": "",
                     "aspect_id": row.get("mapped_canonical_aspect_id"), "source": _source(row["source_matrix_provenance"])})
    rows.extend(catalog_insight_sources(catalog, source_line))
    for heading, section in bible_sections("01_cultivators_handbook/14_origin_insights.md", level=3).items():
        name = re.sub(r"^\d+\.\s+", "", heading)
        rows.append({"id": ORIGIN_PREFIX + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_"), "name": name, "kind": ORIGIN_KIND,
                     "text": section.text, "aspect_id": None, "insight_selectable": True, "bible": True,
                     "source": {"path": "authority/bible/" + section.rel_path, "line": section.line_start, "end_line": section.line_end,
                                "file_sha256": section.file_sha256, "text_sha256": section.section_sha256}})
    treasures = json.loads((APP / "authority/Tianxia_Treasure_Catalog_Authority_R1.json").read_bytes())
    for table, book, key in (("wondrous", "bible_treasures", "treasure_id"), ("immortals", "bible_treasures", "treasure_id"), ("consumables", "bible_consumables", "consumable_id")):
        for row in treasures[table]:
            section = bible_section_at_line(treasures["sources"][book]["path"].removeprefix("authority/bible/"), row["source"]["line_start"])
            rows.append({"id": row[key], "name": row["name"], "kind": TREASURE_KIND, "text": section.text, "aspect_id": None, "bible": True,
                         "source": {"path": "authority/bible/" + section.rel_path, "line": section.line_start, "end_line": section.line_end,
                                    "file_sha256": section.file_sha256, "text_sha256": hashlib.sha256(section.text.encode("utf-8")).hexdigest()}})
    for row in treasures["arrays"]:
        text = row["text"].split("\n\n", 1)[0]
        rows.append({"id": row["treasure_id"], "name": row["name"], "kind": TREASURE_KIND,
                     "text": text, "aspect_id": None, "bible": True,
                     "source": {"path": treasures["sources"]["arrays"]["path"], "line": row["source"]["line_start"],
                                "end_line": row["source"]["line_end"], "text_sha256": hashlib.sha256(text.encode()).hexdigest()}})
    # Weapon enchantments, armour enhancements and item materials: each is a record bound to the item that carries it.
    for authority, columns in (("Weapon", (("enchantments", "enchantment_id"), ("materials", "material_id"))),
                               ("Armor", (("enhancements", "enhancement_id"), ("materials", "material_id")))):
        parts = json.loads((APP / f"authority/Tianxia_Treasure_{authority}_Authority_R1.json").read_bytes())
        book = parts["sources"]["bible_book6"]
        lines = (APP / book["path"]).read_text(encoding="utf-8").split("\n")
        for column, key in columns:
            for row in parts[column]:
                start, end = row["source"]["line_start"], row["source"]["line_end"]
                text = "\n".join(lines[start - 1:end])
                rows.append({"id": row[key], "name": row["name"], "kind": TREASURE_KIND, "text": text, "aspect_id": None, "bible": True,
                             "source": {"path": book["path"], "line": start, "end_line": end, "file_sha256": book["sha256"],
                                        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}})
    # Mundane gear with a reviewed use: its record cites its own row of the printed gear table.
    gear = json.loads((APP / "authority/Tianxia_Mundane_Equipment_Catalog_R1.json").read_bytes())
    book = gear["sources"]["bible_book6_mundane"]
    lines = (APP / book["path"]).read_text(encoding="utf-8").split("\n")
    base = json.loads(BASE_ABILITY_SOURCES.read_bytes())
    for item in gear["items"]:
        if item["item_id"] in base["mundane_gear"]:
            line, text = next((n, row) for n, row in enumerate(lines, 1) if row.startswith(f"| **{item['name']}** |"))
            rows.append({"id": item["item_id"], "name": item["name"], "kind": TREASURE_KIND, "text": text, "aspect_id": None, "bible": True,
                         "source": {"path": book["path"], "line": line, "end_line": line, "file_sha256": book["sha256"],
                                    "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}})
    # Base abilities the catalog read from the wrong heading or left out (Dreamscape, the Flower Aspect's
    # Fragrance): their printed text from the compendium, with its path, line and hash.
    for record_id, fix in base["abilities"].items():
        text, source = _position_entry({"source": {**fix["source"], "line": source_line(fix["source"])}})
        fixed = {"id": record_id, "name": fix["name"], "kind": fix.get("kind", "base_ability"), "text": text, "aspect_id": fix.get("aspect_id"),
                 "source": source,
                 **{key: fix[key] for key in ("granted_with", "path_id") if fix.get(key)}}
        rows = [row for row in rows if row["id"] != record_id] + [fixed]
    for index_path in sorted((APP / "non_aspect_authority/authority").glob("*.path_index.p2a.json")):
        index = json.loads(index_path.read_text(encoding="utf-8"))
        for feature in index.get("features") or []:
            resolved = resolve_bible(feature["canonical_id"], "")
            if resolved is None:
                continue
            text, provenance = resolved
            rows.append({"id": feature["canonical_id"], "name": feature["display_name"], "kind": "path_feature", "text": text,
                         "aspect_id": None, "path_id": index.get("canonical_id"), "source": provenance})
    index = json.loads((APP / "non_aspect_authority/authority/subpath_tradition_index_bible.json").read_bytes())
    for entry in index["entries"]:
        for feature in entry["feature_progression"]:
            key = feature["canonical_id"]
            text, provenance = resolve_bible(key, "")
            rows.append({"id": key, "name": feature["display_name"], "kind": "subpath_feature", "text": text,
                         "aspect_id": None, "subpath_id": entry["canonical_id"], "source": provenance,
                         "bible": True})
    # Optional owner-authored progressions share the builder's catalog source.
    from non_aspect_authority.owner_subpaths import owner_feature_sources
    additions = owner_feature_sources(APP)
    if {row["id"] for row in rows} & {row["id"] for row in additions}:
        raise ValueError("Owner-authored Subpath feature collides with a sealed mechanic")
    rows.extend(additions)
    # Foundation features: the playable Foundations' printed features,
    # by stage (non_aspect_authority/foundation_features.py reads the same verified catalog
    # records foundation_mechanics.py uses for initial/passive mechanics).
    from non_aspect_authority import foundation_features as ff

    for foundation_id, record, feature in ff.iter_all_features():
        text = "\n".join(f"**{key}:** {value}" for key, value in feature["fields"].items())
        text = f"#### {feature['name']}\n\n{text}\n"
        key = ff.feature_id(foundation_id, feature["name"])
        # Cite the pinned Bible (Book 4) bullet the feature prints on.
        resolved = resolve_bible(key, text)
        if resolved is None:
            raise ValueError(f"Foundation feature {key} has no pinned Bible locator")
        _bible_text, provenance = resolved
        rows.append({"id": key, "name": feature["name"], "kind": "foundation_feature",
                     "text": text, "aspect_id": None, "foundation_id": foundation_id, "stage": feature["stage"],
                     "source": {"path": provenance["path"], "line": provenance["line"],
                                "file_sha256": provenance["file_sha256"], "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}})
    from non_aspect_authority.book import methods

    for method in methods().values():
        for feature in method["features"]:
            text = f"#### {feature['name']}\n\n{feature['text']}\n"
            rows.append({"id": feature["id"], "name": feature["name"], "kind": "method_feature", "text": text, "aspect_id": None, "bible": True,
                         "source": {"path": method["source"]["path"], "line": feature["line"], "end_line": feature["line"], "file_sha256": method["source"]["source_hash"],
                                    "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}})
    return rows


def bible_text(key: str):
    """Return the Bible text and provenance for a source key, if it maps."""
    row = next((row for row in sources() if row["id"] == key), None)
    return (row["text"], row["source"]) if row and row.get("bible") else None


def _position_entry(row: dict) -> tuple[str, dict] | None:
    """The pinned Bible entry at the row's catalog line, cut as resolve_bible cuts it (one cut for every record).

    A title or text lookup can land on a same-named heading elsewhere (Fate Edicts, Spatial Domain), so the
    catalog's own line decides the passage. None when the row has no catalog line or the line starts no heading or bullet."""
    source = row.get("source") or {}
    if not source.get("path") or not source.get("line"):
        return None
    rel = str(source["path"]).removeprefix("authority/bible/")
    index, line = bible_index(BIBLE_ROOT), int(source["line"])
    lines = index.get_lines(rel)
    if not 1 <= line <= len(lines) or not re.match(r"#+\s|\s*([-*]|\d+\.)\s", lines[line - 1]):
        return None
    start, end, text = index.slice_entry_block(rel, line)
    return text, {"path": "authority/bible/" + rel, "line": start, "end_line": end,
                  "file_sha256": bible_file_sha(BIBLE_ROOT, rel), "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}


def sources() -> list[dict]:
    """Every typed record's identity and text. A record that maps to the pinned Bible takes its Bible passage
    as text and source (bible True); a record with no passage keeps its own text."""
    rows = _gather_sources()
    for row in rows:
        if row.get("bible"):
            continue
        entry = resolve_bible(row["id"], row["text"])
        if entry is None or entry[1]["line"] != (row.get("source") or {}).get("line"):
            entry = _position_entry(row) or entry
        if entry is None:
            continue
        row["text"], row["source"] = entry
        row["bible"] = True
    return rows


def source_texts() -> dict[str, str]:
    return {row["id"]: row["text"] for row in sources()}
