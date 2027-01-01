"""Join complete abilities to catalogue identities and their printed Bible passages."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
DATA = APP / "authority/typed_mechanics"
sys.path.insert(0, str(APP))

from non_aspect_authority.subpath_excerpts import bible_section, bible_section_at_line, bible_sections
from combat.typed_executor import slug
from tools.typed_mechanics_helpers import CATALOG, heading_tags, sources

NATIVE_SECTIONS = APP / "combat/rules/native_path_sections.json"
OUTPUT = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
# The printed rules text of every mechanic, for hover text at the table; Factory bookkeeping lines are left out.
RULES_TEXT = APP / "authority/typed_mechanics/rules_text.json"
_BOOKKEEPING_LINE = re.compile(r"^\s*(?:\*\*)?(?:Factory [A-Za-z ]+|Canonical Action Type|Classification)\s*:", re.I)


def _register_section(sections: dict, section, source_id: str) -> dict:
    path = "authority/bible/" + section.rel_path
    entry = {"line_start": section.line_start, "line_end": section.line_end,
             "source_file_sha256": section.file_sha256, "section_sha256": section.section_sha256}
    existing = sections.setdefault(path, {}).get(str(section.line_start), {})
    sections[path][str(section.line_start)] = {**existing, **entry, "text": section.text}
    return {**entry, "source_id": source_id, "path": path, "anchor": f"line:{section.line_start}",
            "source_hash": section.file_sha256}


def register_bible_section(sections: dict, book: str, heading_or_line: str | int, source_id: str) -> dict:
    """Register one PIN-verified section and return the record's source locator."""
    if type(heading_or_line) is int:
        section = bible_section_at_line(book, heading_or_line)
    else:
        section = bible_section(book, heading_or_line)
    return _register_section(sections, section, source_id)


def compile_catalog_sections(sections: dict) -> None:
    """Register the Methods, printed tool citations and Book 2 packet sources."""
    from non_aspect_authority.book import METHODS_BOOKS
    for book in METHODS_BOOKS:
        for heading in bible_sections(book, level=3):
            register_bible_section(sections, book, heading, heading.split(" — ", 1)[0])

    # Register the printed sections cited by the Tool Proficiency Registry.
    from character_creation.starting_proficiency_authority import tool_proficiency_registry

    registry = tool_proficiency_registry()
    if registry is None:
        raise ValueError("Cannot register sections for an invalid Tool Proficiency Registry")
    for row in [*registry["tools"], *registry["trades"]]:
        for citation in row["printed_in"]:
            register_bible_section(sections, citation["source_path"].removeprefix("authority/bible/"),
                                   citation["source_anchor"].removeprefix("heading:"), row.get("tool_id") or row.get("trade_id"))

    background_book = "01_cultivators_handbook/13_backgrounds.md"
    for heading in bible_sections(background_book, level=3):
        if re.match(r"^\d+\. ", heading):
            register_bible_section(sections, background_book, heading, heading)

    for aspect in json.loads(CATALOG.read_bytes())["aspects"]:
        path = aspect["source_provenance"]["source_path"]
        register_bible_section(sections, path.removeprefix("authority/bible/"), 1, aspect["canonical_aspect_id"])
        sections[path]["1"]["aspect_id"] = aspect["canonical_aspect_id"]

    packet_headings = {
        "25_fire.md": {
            "tianxia.aspect.fire": "Way of Fire",
            "FIRE_TAL_FLAME_LASH": "Flame Lash",
            "FIRE_TAL_BURNING_WEAPON": "Burning Weapon",
            "FIRE_TAL_FIRE_WARD": "Fire Ward",
            "FIRE_TAL_COMBUSTIVE_STEP": "Combustive Step",
            "FIRE_TAL_HEAT_HAZE": "Heat Haze *(Conflagration Talent)*",
            "FIRE_TAL_FIREBALL_ART": "Fireball Art",
        },
        "59_scoundrel.md": {
            "tianxia.aspect.scoundrel": "Way of the Scoundrel",
        },
        "71_sword.md": {
            "tianxia.aspect.sword": "Way of the Sword",
            "tianxia.talent.sword.severing_flying_formations_sword_step#sword_qi_step": ("Severing, Flying Formations & Sword-Step", "Sword-Qi Step"),
        },
    }
    for chapter, entries in packet_headings.items():
        for record_id, title in entries.items():
            heading, inline_name = title if isinstance(title, tuple) else (title, None)
            locator = register_bible_section(sections, "02_aspects_of_the_dao/" + chapter, heading, record_id)
            section = sections[locator["path"]][str(locator["line_start"])]
            if inline_name and not any(line.startswith(f"- **{inline_name} ") for line in section["text"].splitlines()):
                raise ValueError(f"{record_id}: missing inline entry {inline_name!r} under {heading!r}")
            section.setdefault("packet_record_ids", []).append(record_id)


def native_path_texts(sections: dict) -> dict[str, str]:
    """The printed text of the Path features that have no pack record of their own."""
    texts = {}
    for fid, place in json.loads(NATIVE_SECTIONS.read_bytes()).items():
        source = register_bible_section(sections, place["book"], place["heading"], "source.native_path." + fid)
        texts[fid] = sections[source["path"]][str(source["line_start"])]["text"]
    return texts


def table_rows(text: str, column: str):
    """(name, words) of each table row that prints a rule. The column holds its name, alone or as "**Name.** words"."""
    head = None
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")] if line.startswith("|") else None
        if not (cells and head):
            head = cells
        elif column in head and not set(line) <= set("|-: "):
            _, name, words = re.fullmatch(r"(\*\*)?(.+?)\.?(?:\*\*(.*))?", cells[head.index(column)]).groups(default="")
            fields = {title: re.sub(r"^\*\*([^*]+)\*\*$", r"\1", cell) for title, cell in zip(head, cells)
                      if title != column and not re.fullmatch(r"d\d+", title)}
            if not words and len(fields) == 1:
                words = fields.popitem()[1]
            yield name, "\n".join([*([words.strip().rstrip(".") + "."] if words else []),
                                   *(f"**{title}:** {cell}" for title, cell in fields.items())])


def bible_rules_texts(source_rows: list[dict], native_texts: dict[str, str]) -> dict[str, str]:
    """Printed text, including option and native Path entries with separate locators."""
    texts = {row["id"]: row["text"] for row in source_rows}
    # Most locators are keyed by record. A standing choice uses its effect key
    # so the table can resolve the same record from the action's typed effect.
    mappings = json.loads((APP / "combat/rules/option_text_sources.json").read_text(encoding="utf-8"))
    for key, spec in mappings.items():
        book = spec["rel_path"]
        parent = bible_section(book, spec["within"]) if "within" in spec else None
        section = bible_section(book, spec["heading"], within=parent)
        text = section.text
        if "rows" in spec:
            # Each row of the section's tables is a rule of its own, and its key ends in its name.
            also = [bible_section(book, heading).text.replace("### ", "#### ") for heading in spec.get("also", ())]
            texts.update((key + slug(name), "\n\n".join((f"### {name}\n{words}", *also))) for name, words in table_rows(text, spec["rows"]))
            continue
        if "item" in spec:
            label = f"- **{spec['item']}:**"
            matches = [line.strip() for line in text.splitlines() if line.lstrip().startswith(label)]
            if len(matches) != 1:
                raise ValueError(f"{key}: expected one {label} in {book}:{section.line_start}")
            text = f"### {spec['item']}\n{matches[0].removeprefix(label).strip()}"
        texts[spec.get("record", key)] = text
    texts.update(native_texts)
    return texts


def add_granted_sections(rows: list[dict], texts: dict[str, str]) -> None:
    """A feature that only says "You gain A and B" carries the sections of its own chapter part that print them."""
    for row in rows:
        gained = re.search(r"(?m)^You gain ([A-Z][^.\n]*)\.$", texts.get(row["id"], ""))
        if not gained:
            continue
        book = (APP / row["source"]["path"]).read_text(encoding="utf-8").split("\n")
        start = max((n for n in range(row["source"]["line"]) if book[n].startswith("## ")), default=0)
        end = next((n for n in range(start + 1, len(book)) if book[n].startswith(("# ", "## "))), len(book))
        part = "\n".join(book[start:end])
        for name in re.split(r",? and |, ", gained[1]):
            if found := re.search(rf"(?ms)^### {re.escape(name)}\n.*?(?=^#{{1,3}} |\Z)", part):
                texts[row["id"]] += "\n\n" + found[0].strip()


def check_area_recipients(key, node, inherited=False):
    """Options can share the parent's geometry; a zone trigger is its own delivery."""
    if isinstance(node, list):
        for part in node:
            check_area_recipients(key, part, inherited)
    elif isinstance(node, dict):
        shape = node.get("area")
        area = shape.get("size_ft") or shape.get("part_of") if isinstance(shape, dict) else inherited or node.get("area_size_ft")
        if area and isinstance(node.get("effects"), list):
            # "target" is whoever set the trigger off: it says nothing about who may.
            unnamed = {None, "target"} if inherited and node.get("on") and not node.get("who") else {None}
            for row in node["effects"]:
                if isinstance(row, dict) and row.get("applies_to") in unnamed:
                    raise ValueError(f"{key}: area effect {row.get('type')} needs applies_to")
        for name, part in node.items():
            check_area_recipients(key, part, name in ("triggers", "move_through") or
                                  (area and name in ("options", "answers", "upgrades")))


def build(rows: list[dict], texts: dict[str, str]) -> dict:
    catalog = json.loads(CATALOG.read_bytes())
    aspect_names = {row["canonical_aspect_id"]: row["canonical_aspect_name"] for row in catalog["memberships"]}
    records = {}
    for path in sorted((DATA / "abilities").glob("*.json")):
        book = json.loads(path.read_bytes())
        if duplicates := records.keys() & book.keys():
            raise ValueError(f"Duplicate abilities in {path.name}: {sorted(duplicates)}")
        records.update(book)

    living = json.loads((DATA / "living_aspects.json").read_bytes())
    for aspect, entry in living.items():
        aspect_names[aspect] = entry["name"]
        section = bible_section(entry["book"], entry["heading"].removeprefix("### "))
        for key in [entry["base"], *entry["lessons"]]:
            name = records[key]["name"]
            records[key]["family"] = entry["family"]
            line = (section.text.split("\n\n")[1] if key == entry["base"] else
                    next(line for line in section.text.splitlines() if line.startswith(f"- **{name}**")))
            # "- **Heavy Hand** *(Wild)* **Action** | **Range:** 30 ft. When ...": a record of its own has its name and its fields on top.
            own = re.sub(r"^(?:- )?\*\*.+?\*\* \*\(.+?\)\* ", "", line)
            texts[key] = f"### {name}\n" + re.sub(r"^(.*\| \*\*\w+:\*\* [^.|\n]+)\. ", r"\1\n", own)
            rows.append({"id": key, "name": name, "kind": "base_ability" if key == entry["base"] else "talent",
                         "aspect_id": aspect, "text": texts[key], "bible": True,
                         "source": {"path": "authority/bible/" + entry["book"], "line": section.line_start,
                                    "end_line": section.line_end, "text_sha256": section.section_sha256}})
    identities = {}
    for row in rows:
        identity = row.copy()
        key = identity.pop("id")
        identity.pop("text")
        identity["name"] = re.sub(r"\s*\*\([^)]*\)\*", "", row["name"]).rstrip(":")
        identity["source"] = {k: v for k, v in row["source"].items() if k != "file_sha256"}
        identities[key] = identity

    # Parts share a heading, except for core rules printed elsewhere in the chapter.
    for parent, parts in json.loads((DATA / "splits.json").read_bytes()).items():
        base = identities[parent]
        lines = texts[parent].split("\n")
        base["split_into"] = []
        for suffix, part in parts.items():
            key = f"{parent}#{suffix}"
            base["split_into"].append(key)
            source = base["source"]
            if "core_rule" in part:
                chapter = (APP / source["path"]).read_text(encoding="utf-8").split("\n")
                line, texts[key] = next((n, text.strip()) for n, text in enumerate(chapter, 1)
                                        if text.strip().startswith(part["core_rule"]))
                source = {**source, "line": line, "end_line": line}
            else:
                texts[key] = "\n".join(lines[n] for n in part["text_lines"])
            identities[key] = {"name": part["name"], "kind": base["kind"], "aspect_id": base["aspect_id"],
                               "source": source, "split_of": parent}

    # A version's menu and its standalone choices share the same upgrades.
    for parent, record in records.items():
        choices = record.get("version", {}).get("choices", {})
        for key, name in choices.items():
            base = identities[parent]
            identities[key] = {"name": name, "kind": "talent", "aspect_id": base["aspect_id"],
                               "source": base["source"], "choice_of": parent}
            texts[key] = texts[parent]
            choices[key] = {"name": name, "upgrades": records[key]["upgrades"]}

    if records.keys() != identities.keys():
        raise ValueError(f"Missing records: {sorted(identities.keys() - records.keys())}; "
                         f"unknown records: {sorted(records.keys() - identities.keys())}")
    mechanics = {}
    for key, identity in sorted(identities.items()):
        mechanic = {"mechanic_id": key, **identity, **records[key]}
        printed = heading_tags(texts.get(key, ""), texts.get(identity.get("split_of"), ""))
        if printed:
            mechanic["tags"] = list(dict.fromkeys([*printed, *mechanic.get("tags", [])]))
        check_area_recipients(key, mechanic)
        mechanics[key] = mechanic
    return {
        "release": "R1",
        "aspect_names": dict(sorted(aspect_names.items())),
        "living_aspects": living,
        "resources": json.loads((DATA / "resources.json").read_bytes()),
        "talents_without_source_text": sorted(row["canonical_talent_id"] for row in catalog["talents"]
                                              if not texts.get(row["canonical_talent_id"])),
        "mechanics": mechanics,
    }


def main() -> int:
    sections = {}
    native_texts = native_path_texts(sections)
    compile_catalog_sections(sections)
    rows = sources()
    texts = bible_rules_texts(rows, native_texts)
    add_granted_sections(rows, texts)
    data = build(rows, texts)
    payload = (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    OUTPUT.write_bytes(payload)
    (APP / "combat/rules/bible_sections.json").write_text(
        json.dumps(sections, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rules_text = {key: "\n".join(line for line in text.splitlines() if not _BOOKKEEPING_LINE.match(line)).strip()
                  for key, text in sorted(texts.items())}
    RULES_TEXT.write_text(json.dumps(rules_text, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")

    print(f"{OUTPUT.relative_to(APP)} {len(payload)} bytes sha256={hashlib.sha256(payload).hexdigest()} mechanics={len(data['mechanics'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
