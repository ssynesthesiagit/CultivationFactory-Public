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


def compile_chapters(catalog):
    """Compile CAT1 chapters with regular level headings. An older chapter ("additions") keeps its saved rows and gains
    the headings they lack; a base ability with a registered ID keeps that one."""
    root = CATALOG.parents[2]
    registered = {(row["aspect_id"], row["source"]["heading"]): key for key, row in json.loads(
        (APP / "authority/typed_mechanics/base_ability_sources.json").read_bytes())["abilities"].items() if row.get("kind") != "aspect_version"}
    inventory = json.loads((root / "cat3/source/INSIGHT_GROUPING_INVENTORY.json").read_bytes())
    for entry in json.loads((root / "cat1/data/canonical_aspects.v1.json").read_bytes())["records"]:
        if not entry.get("compile_chapter"):
            continue
        aid, title = entry["canonical_aspect_id"], entry["exact_published_source_section"]
        path = entry["source_provenance"]["source_path"]
        for section, key in (("aspects", "canonical_aspect_id"), ("memberships", "canonical_aspect_id"),
                             ("talents", "owning_canonical_aspect_id"), ("insights", "owning_canonical_aspect_id"),
                             ("aspect_base_ability_authority", "mapped_canonical_aspect_id")):
            if entry["compile_chapter"] != "additions":
                catalog[section] = [row for row in catalog[section] if row.get(key) != aid]
        aspect = next((row for row in catalog["aspects"] if row["canonical_aspect_id"] == aid), None)
        printed_before = {row["display_name"] for section, key in (("talents", "owning_canonical_aspect_id"), ("insights", "owning_canonical_aspect_id"),
                          ("aspect_base_ability_authority", "mapped_canonical_aspect_id")) for row in catalog[section] if row.get(key) == aid}
        source = dict(source_path=path, source_section=title, source_anchor="chapter", source_column=1,
                      source_pack=entry["source_pack"], source_version=entry["source_version"])
        version = catalog["compiler_version"]
        grant = dict(automatic_grant=True, counts_as_advancement_talent=False, counts_as_talent_choice=False,
                     counts_as_training_talent=False, owner_removable=False)
        bases, talents = [], []
        chapter = (APP / path).read_text()
        prefix = "tianxia.talent." + aid.split(".")[-1] + "."
        for section in chapter.split("\n## ")[1:]:
            header = section.splitlines()[0]
            level = re.search(r"CL (\d+)", header)
            if not level and header != "Base Abilities":
                continue
            for part in section.split("\n### ")[1:]:
                heading, text = part.split("\n", 1)
                name, tag = re.fullmatch(r"(.*?)(?: \*([^*]+)\*)?", heading).groups("")
                key = registered.get((aid, "### " + name), prefix + slug(name))
                if name in printed_before:
                    continue
                ref = {**source, "heading": "### " + name, "source_anchor": "heading:### " + heading}
                if not text.startswith("**") and key.startswith(prefix):
                    continue  # a reference table between abilities
                if not level:
                    info = {**ref, "source_section": f"{title} > {header} > {name}"}
                    fields = {"action_type": text.split("**")[1], "range": text.split("Range:** ")[1].split("|")[0].splitlines()[0].strip()} if text.startswith("**") else {}
                    base = dict(**grant, candidate_record_id=key, runtime_component_id=key, source_row_id=key,
                                display_name=name, source_component_name=name, source_heading=name, source_label=title,
                                mapped_canonical_aspect_id=aid, source_provenance=info, source_matrix_provenance=info,
                                cat1_classification="BASE_ASPECT_ABILITY", confirmed_selectable_talent=False, owner_selectable_output=False,
                                catalog_role="source_verified_base_ability_packet", packet_type="source_verified_base_ability_packet",
                                qa2_prior_classification="aspect_base_ability", source_component_structured_fields=fields,
                                source_matrix_classification="BIBLE_BASE_ABILITY", source_matrix_implementation_path="bible_section",
                                source_matrix_projection_state="BIBLE", source_matrix=dict(classification="BIBLE_BASE_ABILITY",
                                current_projection_component_count=1, current_projection_state="BIBLE", implementation_path="bible_section", matrix_path=path))
                    catalog["aspect_base_ability_authority"].append(base)
                    bases.append(dict(base, legacy_source_rows=[], source_refs=[f"{path} :: {header} > {name}"]))
                    continue
                cl, secret = int(level[1]), "Inheritance" in header
                realm = "Nascent Soul" if secret else re.split(" Realm| Talents", header)[0]
                raw = text.split("|")[0].strip() if text.startswith("**Prerequisite:") else ""
                def predicate(kind, **values):
                    return dict(kind=kind, predicate_id=f"implicit:{key}:{kind}", resolution_status="resolved",
                                scope="acquisition", alternative_id=None, clause_id=None, **values)
                needs = [predicate("minimum_cl", value=cl), predicate("owning_aspect", display_name=title, target_id=aid)]
                if secret:
                    needs.append(predicate("acquisition_provenance", value="Secret Inheritance"))
                    for other in talents:
                        if f"*{other['display_name']}*" in raw:
                            needs.append(predicate("talent", display_name=other["display_name"], target_id=other["canonical_talent_id"]))
                talents.append(dict(canonical_talent_id=key, owning_canonical_aspect_id=aid, owning_canonical_aspect_name=title,
                    display_name=name, exact_heading=ref["heading"], name_tag=tag, source_provenance=ref,
                    compiler_version=version, minimum_cl=cl, realm_band=realm, section_realm=realm, source_text_end_column=1,
                    access_category="Secret Inheritance" if secret else "Open", acquisition_provenance_required=secret,
                    acquisition_routes=["secret-inheritance" if secret else "ordinary-aspect-talent"], ordinary_talent=not secret,
                    free_aspect_talent_eligible=not secret, automatic_grant=False, background_only=False, child_options=[],
                    creator_selectability_can_be_evaluated_safely=True, membership_kind="exact-authored-aspect-membership",
                    migration_aliases=[], preserved_legacy_id=None, prerequisite_clauses=[], prerequisite_evaluation_status="TYPED",
                    raw_prerequisite_text=raw, tags=[], typed_prerequisites=needs, unresolved_reason=None))
                catalog["memberships"].append(dict(canonical_aspect_id=aid, canonical_aspect_name=title, canonical_talent_id=key,
                    edge_kind="exact-authored-aspect-membership", membership_id=f"membership:{key}:{aid}"))
        catalog["talents"].extend(talents)
        if aspect:
            bases = aspect["automatic_base_abilities"] + bases
            talents = [row for row in catalog["talents"] if row["owning_canonical_aspect_id"] == aid]
            catalog["aspects"].remove(aspect)
        catalog["aspects"].append(dict(canonical_aspect_id=aid, display_name=title, aliases=[], source_provenance=source,
            compiler_version=version, automatic_base_abilities=bases, resolved_automatic_base_abilities=bases,
            automatic_base_ability_package=dict(automatic_grant_contract=grant, component_count=len(bases), status="resolved_source_bound"),
            talent_count=len(talents), ordinary_talent_count=sum(t["ordinary_talent"] for t in talents)))
        book = "authority/bible/05_cultivation_insights/02_aspect_cultivation_insights.md"
        printed = (APP / book).read_text()
        for item in inventory["insights"]:
            if item["aspect_ids"] != [aid] or item["name"] in printed_before:
                continue
            name, key = item["name"], item["stable_id"]
            heading = "### " + name
            line = printed.split(heading + "\n")[1].splitlines()[0]
            scores = line.split("** ")[-1].split(", ")
            group = dict(facet_ids=["aspect:" + aid], hierarchy_path=["Aspect"], leaf_label="Aspect", type="Aspect")
            ref = dict(source_file=book, source_record_id=key, source_status="Pinned Bible Book 5")
            shared = dict(display_name=name, record_id=key, compiler_version=version, insight_authority_type="Aspect",
                          insight_group=group, owning_canonical_aspect_id=aid, owning_canonical_aspect_ids=[aid],
                          selectable=True, source_occurrence_count=1, source_record_ids=[key])
            raw = dict(shared, name=name, canonical_id=key, ability_options=scores, ability_option_requirements=scores,
                       minimum_cl=int(re.search(r"CL (\d+)", line)[1]), owning_aspect_facet_ids=[aid], repeatable="No",
                       repeatable_maximum=1, source_authority=dict(source_path=book),
                       source_occurrences=[dict(raw_record=dict(record_id=key), source_reference=ref)])
            catalog["insights"].append(dict(shared, canonical_insight_id=key, collision_disposition="UNIQUE_CANONICAL_INSIGHT",
                hierarchy_path=["Aspect"], insight_group_label="Aspect", prerequisites=[dict(any_of=[aid])], raw_source_record=raw,
                restoration_lineage="preserved_current_authority", source_provenance=dict(ref, heading=heading, source_anchor="heading:"+heading, source_path=book),
                source_occurrences=[dict(ref, canonical_id=key, execution_status=None, selectable=True, source_family="Aspect", superseded_by=None)]))
        counts = catalog["counts"]
        counts.update(canonical_aspects=len(catalog["aspects"]), resolved_aspect_base_ability_aspects=len(catalog["aspects"]),
                      canonical_talents=len(catalog["talents"]), memberships=len(catalog["memberships"]),
                      ordinary_talents=sum(t["ordinary_talent"] for t in catalog["talents"]),
                      restricted_or_secret_talents=sum(t["access_category"] != "Open" for t in catalog["talents"]))
        for field in ("canonical_insights", "insight_source_occurrences", "insight_unique_source_catalog_ids", "selectable_insight_source_occurrences", "selectable_insights"):
            counts[field] = len(catalog["insights"])
        for field in ("resolved_aspect_base_ability_source_components", "resolved_aspect_base_ability_unique_components"):
            counts[field] = len(catalog["aspect_base_ability_authority"])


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
        if path == CATALOG:
            compile_chapters(document)
        document[key] = routes
        document["counts"]["background_only_routes"] = len(routes)
        path.write_bytes(canonical(document if path == CATALOG else commit(document, "registry_commitment_sha256")))
    print(f"backgrounds {len(backgrounds)}, background Talent routes {len(routes)}")


if __name__ == "__main__":
    main()
