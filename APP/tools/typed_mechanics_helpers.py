"""Pure and source-loading helpers shared by typed-mechanics tests and builder.

This module deliberately excludes the builder's private model-proposal inputs. The Bible reading lives in
non_aspect_authority/subpath_excerpts.py, so a test that needs one printed block imports that module and not this
one, whose row gathering opens the catalog and the pinned Bible.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from factory_authoring.insight_sources import ORIGIN_KIND, ORIGIN_PREFIX, TREASURE_KIND, catalog_insight_sources
from factory_authoring.rider_coverage import coverage as _coverage
from factory_authoring.roll_targets import ROLL_TARGET_TYPES
from combat.roll_mode_semantics import require_roll_target
from non_aspect_authority.subpath_excerpts import BIBLE_ROOT, bible_file_sha, bible_index, bible_section_at_line, bible_sections, resolve_bible

APP = Path(__file__).resolve().parents[1]


CATALOG = APP / "catalog_authority/cat3/generated/catalog_authority.v1.json"


REVIEWED_FINAL = APP / "authority/typed_mechanics/reviewed_final.json"


BASE_ABILITY_SOURCES = APP / "authority/typed_mechanics/base_ability_sources.json"  # Dreamscape, Fragrance


_FINAL_FIELDS = ("effects", "options", "modifier", "activation", "range", "area", "cost", "use_limit", "duration", "target", "after", "min_cp_cost",
                 "min_cl", "weapon_delivery")


def _source(provenance: dict, text: str) -> dict:
    return {
        "path": provenance.get("source_path"),
        "line": provenance.get("source_line"),
        "file_sha256": provenance.get("source_file_sha256"),
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }


_DELIVERY_TYPES = {"attack", "save", "half_damage", "spend_resource"}


def split_reaction_menu(mechanic: dict, row: dict, text: str) -> None:
    """A reaction's printed "Choose one" menu as one option each: the reaction row
    runs its common effects plus the one option picked (combat/factory_compiler.py _generic_reaction) instead of
    every option at once. The options came up short of the earlier typing in about half the reactions (Flowing
    Response lost its AC bonus), so an earlier-typed top-level effect no option accounts for is kept as common,
    and a reaction whose unaccounted effect sits inside an effect the options also cover is left whole."""
    import copy

    from factory_authoring.typed_mechanics import apply_cl_scaling
    from factory_authoring.typed_structure import (_all, _substantive, build_options, drop_cost_restatement, fix_misread_effects,
                                                   graft_options, has_choose_one_menu, mandatory_core, option_area)

    if not has_choose_one_menu(text):
        return
    common, options = build_options(row.get("common_effects") or [], row["options"], text)
    if len(options) < 2:
        return
    prior = mechanic["effects"]
    core = mandatory_core(prior, options)
    if _substantive(core):
        common, options = core, graft_options(core, options, text)
    kinds = lambda effects: {r.get("type") for r in _all(effects) if isinstance(r, dict)} - _DELIVERY_TYPES  # noqa: E731
    covered = kinds(common).union(*(kinds(option["effects"]) for option in options))
    carried = [r for r in prior if isinstance(r, dict) and kinds([r]) - covered]
    if any(kinds([r]) & covered for r in carried):
        return
    # The earlier typing sometimes lists one printed line twice (Staff of One's "Gain +1 AC").
    carried = [r for index, r in enumerate(carried)
               if not r.get("evidence") or (r.get("type"), r.get("evidence")) not in {(c.get("type"), c.get("evidence")) for c in carried[:index]}]
    tidy = lambda effects: fix_misread_effects(drop_cost_restatement(effects, mechanic.get("cost")), adds_to_technique=False)  # noqa: E731
    # As for actions, each option is the whole tree that runs when it is picked (build_options/graft_options put
    # the common part in it); the kept earlier-typed effects go into every option too.
    mechanic["effects"] = tidy([*common, *copy.deepcopy(carried)])
    mechanic["options"] = [{**option, "effects": tidy([*option["effects"], *copy.deepcopy(carried)])} for option in options]
    for tree in [mechanic, *mechanic["options"]]:  # the printed CL table again
        apply_cl_scaling(tree, text)
    for option in mechanic["options"]:
        area = option_area(option, mechanic)
        if area:
            option["area"] = area
    mechanic["coverage"] = _coverage(mechanic, typed=True)


def split_branch_menu_record(mechanic: dict, row: dict, text: str) -> None:
    """A "Choose one" menu printed inside one save or attack outcome ("Failed Save: Choose one: ...") as one option each
    (Court of the Ninth Grave applied Speed -10 and "cannot take Reactions" together). ``has_choose_one_menu``
    leaves that menu to nobody, so no split above ever ran on it and the typing put every bullet in the one outcome. Each option is
    the whole tree that runs when it is picked, as for the top-level menus, with only its own bullet in the menu's place
    (factory_authoring/typed_structure.py split_branch_menu). Left as typed: a record the options proposals or the earlier typing
    give nothing to hang the choice on."""
    from factory_authoring.typed_mechanics import apply_cl_scaling
    from factory_authoring.typed_structure import (branch_menu, drop_cost_restatement, fix_misread_effects, has_choose_one_menu,
                                                   mark_deferred, option_area, split_branch_menu)

    menu = branch_menu(text)
    if menu is None or has_choose_one_menu(text):
        return
    split = split_branch_menu(mechanic["effects"], row, text, menu, mechanic.get("riders"))
    if split is None:
        return
    usable_now = mechanic["activation"].get("economy") in ("action", "bonus_action")
    tidy = lambda effects: fix_misread_effects((mark_deferred if usable_now else list)(  # noqa: E731
        drop_cost_restatement(effects, mechanic.get("cost"))), adds_to_technique=False)
    mechanic["effects"] = tidy(split["effects"])
    mechanic["options"] = [{"label": option["label"], "effects": tidy(option["effects"]), "riders": option["riders"]} for option in split["options"]]
    mechanic["riders"] = split["riders"]
    for tree in [mechanic, *mechanic["options"]]:  # the printed CL table again
        apply_cl_scaling(tree, text)
    for option in mechanic["options"]:
        area = option_area(option, mechanic)
        if area:
            option["area"] = area
    mechanic["coverage"] = _coverage(mechanic, typed=True)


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
    """Every typed mechanic's original text and identity, gathered one way for the builder,
    the MiMo tool and the review tool: Aspect talents and base abilities (canonical
    catalog), Cultivation Insights (the selected canonical source occurrence),
    Path features (path index sections) and Subpath / Tradition features (printed
    sections of the pinned Bible)."""
    catalog = json.loads(CATALOG.read_bytes())
    rows: list[dict] = []
    for row in catalog["talents"]:
        text = row.get("full_exact_source_text")
        if text:
            rows.append({"id": row["canonical_talent_id"], "name": row["display_name"], "kind": "talent", "text": text,
                         "aspect_id": row.get("owning_canonical_aspect_id"), "tags": list(row.get("tags") or []),
                         "source": _source(row.get("source_provenance") or {}, text)})
    for row in catalog["aspect_base_ability_authority"]:
        text = row.get("effect") or ""
        rows.append({"id": row["candidate_record_id"], "name": row["display_name"], "kind": "base_ability", "text": text,
                     "aspect_id": row.get("mapped_canonical_aspect_id"), "source": _source(row.get("source_matrix_provenance") or {}, text)})
    rows.extend(catalog_insight_sources(catalog))
    for heading, section in bible_sections("01_cultivators_handbook/14_origin_insights.md", level=3).items():
        name = re.sub(r"^\d+\.\s+", "", heading)
        rows.append({"id": ORIGIN_PREFIX + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_"), "name": name, "kind": ORIGIN_KIND,
                     "text": section.text, "aspect_id": None, "insight_selectable": True, "bible": True,
                     "source": {"path": "authority/bible/" + section.rel_path, "line": section.line_start, "end_line": section.line_end,
                                "file_sha256": section.file_sha256, "text_sha256": section.section_sha256}})
    treasures = json.loads((APP / "authority/Tianxia_Treasure_Catalog_Authority_R1.json").read_bytes())
    for table, book, key in (("wondrous", "bible_treasures", "treasure_id"), ("consumables", "bible_consumables", "consumable_id")):
        for row in treasures[table]:
            section = bible_section_at_line(treasures["sources"][book]["path"].removeprefix("authority/bible/"), row["source"]["line_start"])
            rows.append({"id": row[key], "name": row["name"], "kind": TREASURE_KIND, "text": section.text, "aspect_id": None, "bible": True,
                         "source": {"path": "authority/bible/" + section.rel_path, "line": section.line_start, "end_line": section.line_end,
                                    "file_sha256": section.file_sha256, "text_sha256": hashlib.sha256(section.text.encode("utf-8")).hexdigest()}})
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
    reviewed = load_finals()
    for item in gear["items"]:
        if item["item_id"] in reviewed:
            line, text = next((n, row) for n, row in enumerate(lines, 1) if row.startswith(f"| **{item['name']}** |"))
            rows.append({"id": item["item_id"], "name": item["name"], "kind": TREASURE_KIND, "text": text, "aspect_id": None, "bible": True,
                         "source": {"path": book["path"], "line": line, "end_line": line, "file_sha256": book["sha256"],
                                    "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}})
    # Base abilities the catalog read from the wrong heading or left out (Dreamscape, the Flower Aspect's
    # Fragrance): their printed text from the compendium, with its path, line and hash.
    fixes = json.loads(BASE_ABILITY_SOURCES.read_text(encoding="utf-8")).get("abilities") or {} if BASE_ABILITY_SOURCES.is_file() else {}
    for record_id, fix in fixes.items():
        # The printed text comes from the pinned Bible (the stored
        # copy in this file was deleted); the fix row keeps only its locator.
        resolved = _position_entry({"source": fix["source"]}) or resolve_bible(record_id, "")
        if resolved is not None:
            text, provenance = resolved
            source = {"path": provenance["path"], "line": provenance["line"],
                      "file_sha256": provenance["file_sha256"], "text_sha256": provenance["text_sha256"]}
        else:
            section = bible_section_at_line(fix["source"]["path"].removeprefix("authority/bible/"), fix["source"]["line"])
            text = section.text
            source = {**_source({"source_path": fix["source"]["path"], "source_line": section.line_start,
                                  "source_file_sha256": fix["source"]["file_sha256"]}, text)}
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
        # Cite the pinned Bible (Book 4) bullet the feature prints on; the
        # text hash stays the gathered structured text reviews bind to.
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


def load_finals() -> dict[str, dict]:
    """Load each reviewed record once; filenames never decide which review runs.

    The base file and shards share one record-ID namespace. Reject duplicate
    ownership (even identical reviews) and duplicate JSON keys before building.
    Exact printed-text admission remains the builder's responsibility.
    """
    def require_roll_targets(value: Any, filename: Path, key: str, location: str = "") -> None:
        if isinstance(value, list):
            for index, child in enumerate(value):
                require_roll_targets(child, filename, key, f"{location}[{index}]")
        elif isinstance(value, dict):
            if value.get("type") in ROLL_TARGET_TYPES:
                if "roll_target" not in value:
                    raise ValueError(f"reviewed_final: {filename.name}: {key}: {location} missing roll_target")
                require_roll_target(value, f"reviewed_final: {filename.name}: {key}: {location}")
            for field, child in value.items():
                if field != "roll_target":
                    require_roll_targets(child, filename, key, f"{location}.{field}" if location else field)

    finals: dict[str, dict] = {}
    owners: dict[str, Path] = {}
    paths = ([REVIEWED_FINAL] if REVIEWED_FINAL.is_file() else [])
    paths += sorted((REVIEWED_FINAL.parent / "reviewed_final.d").glob("*.json"))
    for path in paths:
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError(f"reviewed_final: duplicate JSON key {key!r} in {path.name}")
                result[key] = value
            return result

        for key, final in (json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique).get("mechanics") or {}).items():
            if key in owners:
                raise ValueError(f"reviewed_final: duplicate owner for {key}: {owners[key].name} and {path.name}")
            require_roll_targets(final, path, key)
            owners[key] = path
            finals[key] = final
    return finals
