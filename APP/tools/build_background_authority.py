#!/usr/bin/env python3
"""Build the Background authority and the Background Talent routes from Bible Book 1 chapter 13.

Each printed Background becomes one row of Background_Core_Authority_v1.json; each printed
"Aspect & Talent" choice becomes one route row (CAT1 registry, copied into CAT3) that names the
canonical Aspect and the catalog Talent it grants. Run it before the other builders.

Usage: python tools/build_background_authority.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from catalog_authority.aspect_identity import _key, resolve_aspect_id  # noqa: E402
from non_aspect_authority.subpath_excerpts import bible_sections  # noqa: E402

BOOK = "01_cultivators_handbook/13_backgrounds.md"
BACKGROUNDS = APP / "non_aspect_authority/authority/Background_Core_Authority_v1.json"
ROUTES = APP / "catalog_authority/cat1/data/background_origin_talent_routes.v1.json"
CATALOG = APP / "catalog_authority/cat3/generated/catalog_authority.v1.json"
HEADING = re.compile(r"\d+\. (.+?) \*\((\w+) ×[\d.]+\)\*")
ABILITIES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")
LANGUAGE = re.compile(r"(\d+) (?:[\w/]+ )*languages?")
# Ids saved characters already carry, where the printed name gives another slug.
SAVED_ASPECT = {"harvesting_gathering": "harvesting_and_gathering"}
SAVED_ROUTE = {"protection.protected_health": "protection.ward"}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.replace("’", "'").casefold()).strip("_")


def canonical(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def commit(row: dict, field: str) -> dict:
    row.pop(field, None)
    return {**row, field: hashlib.sha256(canonical(row)).hexdigest()}


def field(text: str, label: str) -> str:
    return re.search(rf"\*\*{re.escape(label)}[^*]*\*\*\s*([^|\n]+)", text)[1].strip()


def proficiencies(printed: str) -> tuple[list[str], int]:
    """Printed tools and trades (one string per choice), and the number of free languages."""
    parts = [part.strip() for group in printed.split(";")
             for part in ([group] if ", or " in group else re.split(r",| \+ ", group))]
    languages = [LANGUAGE.fullmatch(part) for part in parts]
    return [part for part, found in zip(parts, languages) if not found], sum(int(m[1]) for m in languages if m)


def talent_choices(printed: str):
    """(printed Aspect, printed Talent) pairs in printed order."""
    for part in re.split(r"\s+·\s+", printed.replace("*", "")):
        aspect, inside, after = re.fullmatch(r"([^(]+?)\s*\((.*?)\):?\s*(.*)", part).groups()
        inside = re.sub(r"^(?:Dormant|Preparatory)(?: — |$)", "", inside)
        for name in re.split(r",\s*or\s+|,\s*|\s+or\s+", inside or after.removeprefix("— choose 1 talent: ")):
            yield aspect, name.strip(" .")


def talent_id(talents: list[dict], name: str) -> str:
    """The catalog Talent printed under this name, or the one whose text prints it."""
    wanted = _key(name)

    def names(row):
        title = re.sub(r"\s*\([^)]*\)\s*$", "", row["display_name"])
        return {_key(title), *(_key(part) for part in re.split(r"\s*(?:/|·|,|&| and )\s*", title))}

    def printed(row):
        from tools.typed_mechanics_helpers import _position_entry, _source
        return _position_entry({"source": _source(row["source_provenance"])})[0]

    def bold(row):
        return {_key(part) for part in re.findall(r"\*\*([^*]+?)\*\*", printed(row))}

    for test in (lambda row: wanted in names(row), lambda row: wanted in bold(row),
                 lambda row: f" {wanted} " in f" {_key(printed(row))} "):
        found = [row["canonical_talent_id"] for row in talents if test(row)]
        if found:
            if len(found) > 1:
                print("several Talents print", name, found)
            return found[0]
    raise KeyError(name)


def build() -> tuple[list[dict], list[dict]]:
    catalog = json.loads(CATALOG.read_text())
    talents: dict[str, list[dict]] = {}
    for row in catalog["talents"]:
        talents.setdefault(row["owning_canonical_aspect_id"], []).append(row)
    old = json.loads(ROUTES.read_text())
    version = old["records"][0]["source_provenance"]
    backgrounds, routes = [], {}
    for title, section in bible_sections(BOOK, level=3).items():
        heading = HEADING.fullmatch(title)
        if not heading:
            continue
        name, text = heading[1], section.text
        path = "authority/bible/" + BOOK
        printed = field(text, "Aspect & Talent")
        line = section.line_start + text[:text.index("**Aspect & Talent")].count("\n")
        route_ids = []
        for label, talent in talent_choices(printed):
            aspect_id = resolve_aspect_id(label)
            short = aspect_id.removeprefix("tianxia.aspect.")
            tail = f"{SAVED_ASPECT.get(short, short)}.{slug(talent)}"
            route_id = "tianxia.background_talent." + SAVED_ROUTE.get(tail, tail)
            route_ids.append(route_id)
            routes.setdefault(route_id, {
                "acquisition_route": "background-talent-selection",
                "background_aspect_choice_id": "tianxia.background_aspect." + SAVED_ASPECT.get(short, short),
                "background_only": True,
                "background_route_record_id": route_id,
                "canonical_aspect_id": aspect_id,
                "canonical_aspect_name": label,
                "canonical_talent_id": talent_id(talents[aspect_id], talent),
                "display_name": f"{talent} ({label})",
                "ordinary_training_presentation": False,
                "selection_disposition": "BACKGROUND_ORIGIN_ONLY",
                "source_provenance": {**version, "source_anchor": f"line:{line}",
                                      "source_file_sha256": section.file_sha256},
                "source_text": "",
            })
        allowed = sorted(field(text, "Abilities:").split(", "), key=ABILITIES.index)
        tools, languages = proficiencies(field(text, "Tools/Languages:"))
        backgrounds.append({
            "ability_score_grants": {"modes": [
                {"allowed_ability_ids": allowed, "choose_distinct": 1, "increases": [2]},
                {"allowed_ability_ids": allowed, "choose_distinct": 2, "increases": [1, 1]}], "resolved": True},
            "api_visible": True,
            "background_aspect_talent_routes": {"background_talent_separate_from_ordinary_talents": True,
                                                "route_ids": route_ids},
            "background_id": "tianxia.background." + slug(name),
            "creator_selectable": True,
            "display_name": name,
            "origin_insight": {"suggested_options": field(text, "Suggested Origins:").split(", ")},
            "schema": "Tianxia.BackgroundCoreAuthority.v1",
            "skills": {"expertise_skill_names": [], "fixed_skill_names": field(text, "Skills:").split(", "),
                       "resolved": True},
            "source": {"anchor": f"line:{section.line_start}", "path": path,
                       "source_file_sha256": section.file_sha256},
            "starting_equipment": {"resolved": True},
            "tools_languages_trades": {"fixed_proficiencies": tools, "free_choice_count_detected": languages,
                                       "resolved": True},
            "wealth_tier": heading[2].casefold(),
        })
    records = [commit(routes[key], "record_commitment_sha256") for key in sorted(routes)]
    return sorted(backgrounds, key=lambda row: row["background_id"]), records


def main() -> None:
    bible = APP / "authority/bible"
    pin = bible / "PIN.txt"
    files = sorted(path for path in bible.rglob("*") if path.suffix in (".md", ".py"))
    listing = "".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(bible)}\n" for path in files)
    pin.write_text(pin.read_text().splitlines()[0] + "\n" + listing)
    backgrounds, routes = build()
    BACKGROUNDS.write_bytes(canonical(
        {"backgrounds": backgrounds, "count": len(backgrounds), "schema": "Tianxia.BackgroundCoreCatalog.v1"}))
    for path, key in ((ROUTES, "records"), (CATALOG, "background_only_routes")):
        document = json.loads(path.read_text())
        document[key] = routes
        document["counts"]["background_only_routes"] = len(routes)
        path.write_bytes(canonical(document if path == CATALOG else commit(document, "registry_commitment_sha256")))
    print(f"backgrounds {len(backgrounds)}, background Talent routes {len(routes)}")


if __name__ == "__main__":
    main()
