"""Source-preserving Forge action profiles for published Air attacks.

These profiles introduce no damage dice, areas, conditions or action upgrades.
They retain a complete published effect, quoted from the pinned Bible Air
chapter, and apply the printed Ignore Resistance augment to its damage. Other
designs require their own complete source profile.
"""
from __future__ import annotations

from typing import Any, Mapping

from app.core import Database, FoundryError, sha256_bytes, sha256_json
from non_aspect_authority.subpath_excerpts import bible_section_at_line
from project_store.service import ProjectStore

_AIR_BOOK = "02_aspects_of_the_dao/01_air.md"
_AIR_SOURCE_PATH = "authority/bible/" + _AIR_BOOK
_PROFILES = {
    "tianxia.talent.air.downburst_seal_storm": ("burst", "Downburst Seal", 5),
    "tianxia.talent.air.heaven_splitting_gale_cutting_storm": ("line", "Heaven-Splitting Gale", 15),
}
_RESOURCE = {"tianxia.path.body_refining": "Stamina", "tianxia.path.qi_cultivation": "Qi", "tianxia.path.spirit_awakening": "Resonance"}


def _unresolved(message: str) -> FoundryError:
    return FoundryError("COMMAND4_FORGED_MECHANICS_UNRESOLVED", message)


def forged_action_projection(technique: Mapping[str, Any]) -> dict[str, Any]:
    primary = technique.get("primary_aspect_effect") or {}
    profile = _PROFILES.get(primary.get("talent_id"))
    if profile is None or technique.get("construction", {}).get("generator_version") != 3:
        raise _unresolved("This Forge design has no supported, explicit source-preserving action profile.")
    form, name, minimum_cl = profile
    cl = technique.get("cl_created")
    if type(cl) is not int or cl < minimum_cl or technique.get("base_form", {}).get("form_id") != form or technique.get("action_type") != "action":
        raise _unresolved("The Forge design must preserve the source's shape, activation and level requirement.")
    if technique.get("secondary_aspect_effects") or technique.get("drawbacks") or [r.get("augment_id") for r in technique.get("augments", [])] != ["ignore_resistance"]:
        raise _unresolved("This profile supports only the printed Ignore Resistance augment, with no secondary effects or Drawbacks.")
    source = primary.get("source") or {}
    source_path = source.get("factory_source_path") or source.get("path")
    source_hash = source.get("source_file_sha256") or source.get("source_hash")
    anchor = str(source.get("anchor") or "")
    anchor_line = int(anchor.split(":")[1]) if anchor.startswith("line:") and anchor.split(":")[1].isdigit() else None
    if anchor_line is None:
        raise _unresolved(f"The primary effect has no Bible Air anchor for {name}.")
    try:
        section = bible_section_at_line(_AIR_BOOK, anchor_line)
    except ValueError:
        raise _unresolved(f"The Bible Air source for {name} could not be resolved.")
    printed = section.text
    if primary.get("aspect_id") != "tianxia.aspect.air" or primary.get("talent_name") != name or source_path != _AIR_SOURCE_PATH or source_hash != section.file_sha256 or (anchor_line is not None and anchor_line != section.line_start) or not printed.startswith(f"### {name}") or primary.get("published_text") != printed:
        raise _unresolved(f"The primary effect is not the exact hash-verified Bible Air source for {name}.")
    resource = _RESOURCE.get(technique.get("powering_path_id"))
    cost = technique.get("cp_cost", {}).get("final")
    if resource is None or type(cost) is not int or cost != 4:
        raise _unresolved("The preserved Burst/Line plus Ignore Resistance profile requires its sealed four-point native resource cost.")
    dependencies = [{"source": {"path": _AIR_SOURCE_PATH, "anchor": f"line:{section.line_start}", "source_hash": section.file_sha256}, "text_sha256": sha256_bytes(printed.encode("utf-8"))}]
    immunity = "Damage from this technique ignores Resistance through the printed Ignore Resistance augment. Immunity and explicit Source Rule limits remain in force."
    if primary["talent_id"] == "tianxia.talent.air.heaven_splitting_gale_cutting_storm":
        fields = {
            "Range": "300 feet",
            "Target": "Creatures in the 300-foot line, 15 feet wide",
            "Area": "300-foot line, 15 feet wide",
            "Roll/Save/Check": "Dexterity saving throw against your Cultivation Save DC",
            "Effect": "On a failed save, a creature takes 14d10 slashing damage, is hurled 40 feet perpendicular to the line, is knocked Prone, and cannot take Reactions until the start of your next turn. Temporary Barriers and structures take double damage. " + immunity,
            "Failure": "On a successful save, a creature takes half damage and is pushed 15 feet. The damage still ignores Resistance, but not Immunity.",
            "Duration": "Damage and pushing resolve immediately; the failed-save Reaction restriction lasts until the start of your next turn.",
            "Limit": "The printed source defines no separate use limit for Heaven-Splitting Gale.",
            "Counterplay": "The printed Dexterity save reduces damage and pushing. " + immunity,
        }
    else:
        dice = "10d6" if cl >= 15 else "8d6" if cl >= 10 else "6d6"
        fields = {
            "Range": "60 feet",
            "Target": "Creatures in the 15-foot-radius, 40-foot-high cylinder",
            "Area": "15-foot-radius, 40-foot-high cylinder",
            "Roll/Save/Check": "Strength saving throw against your Cultivation Save DC",
            "Effect": f"On a failed save, a creature takes {dice} bludgeoning damage and is slammed Prone on the ground. A flying creature drops up to 40 feet first. " + immunity,
            "Failure": "On a successful save, a creature takes half damage and stays upright. The damage still ignores Resistance, but not Immunity.",
            "Duration": "Damage resolves immediately. Prone follows its ordinary condition rules.",
            "Limit": "The printed source defines no separate use limit for Downburst Seal.",
            "Counterplay": "The printed Strength save halves the damage and prevents Prone. " + immunity,
        }
    lines = [f"# {technique['name']}", "Action Type: Action", "Factory Combat Bucket: action", "Factory Routing: combat_action_row", "Timing: Action", f"Cost: {cost} {resource}"]
    lines.extend(f"{key}: {value}" for key, value in fields.items())
    return {
        "profile_id": "source-preserving-air-ignore-resistance.v1",
        "full_description": "\n".join(lines),
        "published_source_dependencies": dependencies,
        "action_fields": {
            {"Roll/Save/Check": "roll_save_check"}.get(key, key.lower()): value
            for key, value in fields.items()
        },
        "action_cost": [[{"resource": resource.lower(), "amount": cost}]],
    }


def load_forged_action_binding(db: Database, project_id: str, record_id: str) -> dict[str, Any] | None:
    if not record_id.startswith("tianxia.constructed.forged_technique."):
        return None
    projects = ProjectStore(db)
    with db.connection() as conn:
        record = projects._resolve_locked_record(conn, project_id, record_id)
        if not isinstance(record, dict):
            raise _unresolved("The Forge design has no immutable record in this project.")
        projects._assert_constructed_art_snapshot_record(conn, project_id, record)
    technique = record["compatibility"]["factory"]["constructed_art"]["technique"]
    if technique.get("owner_project_id") != project_id:
        raise _unresolved("The Forge design belongs to a different project.")
    if technique.get("construction", {}).get("generator_version") != 3:
        return None
    if (technique.get("primary_aspect_effect") or {}).get("talent_id") not in _PROFILES:
        # No automated source-preserving profile for this design (only two Air profiles exist): the card stays
        # display-only like an older design instead of stopping finalize (2026-10-17: a seeded CL5 build forging a
        # non-Air technique stopped at NEEDS_REVIEW). A design claiming a known profile still fails closed below,
        # and a supplied binding for an unprofiled design still fails validation.
        return None
    projection = forged_action_projection(technique)
    source = record["source"]
    return {
        "authority": "rederived_project_locked_forged_technique",
        "project_id": project_id,
        "record_id": record_id,
        "record_hash": record["record_hash"],
        "record_sha256": sha256_json(record),
        "name": record["display_name"],
        "source": {"path": source["path"], "anchor": source["anchor"], "sha256": source["source_hash"]},
        **projection,
        "action_type": technique["action_type"],
        "source_text_sha256": sha256_bytes(projection["full_description"].encode("utf-8")),
        "grants_acquisition": False,
    }


def validate_forged_action_candidate(db: Database, project_id: str, candidate: Mapping[str, Any]) -> dict[str, Any] | None:
    supplied = candidate.get("constructed_forged_source_binding")
    if supplied is None:
        return None
    record_id = candidate.get("record_id")
    if not isinstance(record_id, str):
        raise _unresolved("The Forge candidate has no exact record identity.")
    expected = load_forged_action_binding(db, project_id, record_id)
    if expected is None or supplied != expected or any(candidate.get(key) != expected[key] for key in ("record_hash", "source", "name", "full_description")):
        raise _unresolved("The Forge candidate differs from its independently recompiled project record and Bible source profile.")
    return expected
