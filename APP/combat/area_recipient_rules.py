"""Catalogue-backed martial classification and owner area recipient rulings.

Used by area_recipients for compilation, old bundles, reactions and previews.
Names never classify abilities: Aspect ids resolve through catalogue metadata.
Body Refining traditions are martial schools. Qi and Spirit traditions require
exclusively martial Aspect synergies or leans.
"""
import json
import re
from functools import lru_cache
from pathlib import Path
from .read_queries import file_snapshot
from .subpath_acquisition import progression_index

APP = Path(__file__).resolve().parents[1]
OVERRIDES = APP / "combat/rules/area_recipient_overrides.json"


@lru_cache(maxsize=1)
def martial_catalogue():
    """Return Aspect metadata, aliases and unambiguously martial feature ids."""
    catalogue = json.loads((APP / "catalog_authority/cat3/generated/catalog_authority.v1.json").read_text())
    spheres, aliases = {}, {}
    for row in catalogue["spheres"]:
        header = row["full_exact_source_text"].split("###", 1)[0]
        match = re.search(r"(?im)^Sphere Type:\s*(.+)$", header)
        sphere_type = match.group(1) if match else ""
        sid = row["canonical_sphere_id"]
        # Power Aspect with Martial Expressions (Sound) is still a power
        # Aspect; explicit Martial / Hybrid Martial type declarations qualify.
        martial = bool(re.match(r"(?:Hybrid\s+)?Martial\b", sphere_type, re.I))
        spheres[sid] = {"name": row["display_name"], "sphere_type": sphere_type, "martial": martial}
        for name in [row["display_name"], *row.get("aliases", [])]:
            aliases[name.casefold()] = sid
            aliases["tianxia.sphere." + re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")] = sid
    features, uncertain = set(), {}
    # Legacy forged bundles omit Aspect but retain their primary talent id.
    # Resolve that id through catalogue membership, never through its name.
    for row in catalogue["talents"]:
        if spheres.get(row["owning_canonical_sphere_id"], {}).get("martial"):
            features.add(row["canonical_talent_id"])
    for row in catalogue["automatic_base_abilities"]:
        if spheres.get(row["mapped_canonical_sphere_id"], {}).get("martial"):
            features.update(value for key in ("candidate_record_id", "runtime_component_id")
                            if (value := row.get(key)))
    for row in catalogue["automatic_base_ability_aliases"]:
        if row["canonical_component_id"] in features:
            features.add(row["legacy_id"])
    for row in progression_index(APP).values():
        identity = row["identity"]
        linked = identity.get("sphere_synergies", identity.get("sphere_lean", []))
        # PATHS_AND_SUBPATHS: "Body Refining Subpaths (42 Martial Schools)".
        martial = row["owning_path_id"] == "tianxia.path.body_refining" or (
            bool(linked) and all(
                spheres.get(aliases.get(s.casefold()), {}).get("martial") for s in linked))
        for feature in row["feature_progression"]:
            fid = feature["canonical_id"]
            if martial:
                features.add(fid)
            else:
                uncertain[fid] = linked
    return spheres, aliases, frozenset(features), uncertain


def is_martial(typed):
    """Resolve typed Aspect/primary Forge Aspect, or the indexed source feature."""
    spheres, aliases, features, _ = martial_catalogue()
    sid = typed.get("sphere", typed.get("sphere_id"))
    sid = aliases.get(str(sid).casefold(), sid)
    source = ability_source(typed)
    # Derived actions inherit the classification of their indexed parent.
    parent = source.partition("#")[0] if isinstance(source, str) else source
    return bool(spheres.get(sid, {}).get("martial") or
                parent in features or typed.get("forged_from") in features)


def ability_source(typed):
    """Typed actions use source strings; authority mechanics use source objects."""
    source = typed.get("source")
    return source if isinstance(source, str) else typed.get("mechanic_id")


@lru_cache(maxsize=1)
def _read_overrides(path, mtime_ns, size):
    data = json.loads(Path(path).read_text())
    for row in data["abilities"].values():
        if row["recipients"] not in {"enemies", "everyone"} or not row.get("reason"):
            raise ValueError("Area recipient overrides need enemies/everyone and a reason")
    return data["abilities"]


def recipient_override(typed):
    """Current owner ruling; edits apply to future actions, including old fights.

    The tiny file is parsed only on change. No character/fight state is stored.
    A ruling outranks an action's printed scope and a zone trigger's reviewed
    roster (area_recipients.scoped_area, zones._applies).
    """
    entries = file_snapshot(('area_recipient_overrides', OVERRIDES), _current_overrides)
    source = ability_source(typed)
    return entries.get(source)


def _current_overrides():
    stat = OVERRIDES.stat()
    return _read_overrides(str(OVERRIDES), stat.st_mtime_ns, stat.st_size)
