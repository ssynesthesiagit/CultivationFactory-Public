"""Versioned initial-creation attainment; global milestones remain separate."""
from copy import deepcopy


CANONICAL_PATH_IDS = (
    "tianxia.path.body_refining",
    "tianxia.path.qi_cultivation",
    "tianxia.path.spirit_awakening",
)


def native_path_progressions(path_records, cl):
    """Derive entries from authenticated Path records, never authored totals."""
    entries = []
    for record in path_records:
        authority = record.get("compatibility", {}).get("factory", {}).get("stage2_authority") or {}
        progression = (authority.get("progression_by_cl") or {}).get(str(cl)) or {}
        feature_ids = progression.get("feature_record_ids") or []  # most levels past 20 bring no feature of the Path
        entries.append({"path_id": record["record_id"], "cl": cl, "automatic_feature_record_ids": list(feature_ids), "source": deepcopy(authority.get("path_index_source") or {})})
    return sorted(entries, key=lambda entry: entry["path_id"])
