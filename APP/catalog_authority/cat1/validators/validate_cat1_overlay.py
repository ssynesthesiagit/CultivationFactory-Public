"""Verify the CAT1 registries in this tree; counts are derived, not pinned."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def canonical_bytes(o):
    return (json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def record_ok(r):
    b = {k: v for k, v in r.items() if k != "record_commitment_sha256"}
    return hashlib.sha256(canonical_bytes(b)).hexdigest() == r.get("record_commitment_sha256")


def registry_ok(o):
    b = {k: v for k, v in o.items() if k != "registry_commitment_sha256"}
    return hashlib.sha256(canonical_bytes(b)).hexdigest() == o.get("registry_commitment_sha256")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    a = ap.parse_args()
    root = Path(a.root).resolve()
    data = root / "catalog_authority" / "cat1" / "data"
    names = {
        "aspects": "canonical_aspects.v1.json",
        "talents": "canonical_talents.v1.json",
        "labels": "aspect_aliases_and_labels.v1.json",
        "mixed": "mixed_candidate_classification.v1.json",
        "background": "background_origin_talent_routes.v1.json",
    }
    regs = {k: json.loads((data / v).read_text(encoding="utf-8")) for k, v in names.items()}
    r = {k: v["records"] for k, v in regs.items()}
    assert all(registry_ok(v) for v in regs.values())
    assert all(record_ok(x) for rows in r.values() for x in rows)
    aspect_ids = [x["canonical_aspect_id"] for x in r["aspects"]]
    assert len(aspect_ids) == len(set(aspect_ids)) == 85
    assert not any(x["display_name"] == "Fencing" for x in r["aspects"])
    piercing = next(x for x in r["aspects"] if x["display_name"] == "The Piercing Needle")
    fencing = next(x for x in r["labels"] if x["label"] == "Fencing")
    assert fencing["canonical_aspect_id"] == piercing["canonical_aspect_id"]
    harvest = next(x for x in r["aspects"] if x["display_name"] == "Harvesting Gathering")
    assert next(x for x in r["labels"] if x["label"] == "Harvesting-Gathering")["canonical_aspect_id"] == harvest["canonical_aspect_id"]
    talent_ids = [x["canonical_talent_id"] for x in r["talents"]]
    assert len(talent_ids) == len(set(talent_ids))
    assert all(x["owning_canonical_aspect_id"] in set(aspect_ids) for x in r["talents"])
    fencing_talents = [x for x in r["talents"] if x["legacy_source_aspect_label"] == "Fencing"]
    assert all(x["owning_canonical_aspect_id"] == piercing["canonical_aspect_id"] for x in fencing_talents)
    confirmed = {x["candidate_record_id"] for x in r["mixed"] if x["cat1_classification"] == "CONFIRMED_SELECTABLE_TALENT"}
    assert confirmed == set(talent_ids)
    assert not any(x["cat1_classification"] == "AMBIGUOUS_REQUIRES_AUTHORITY_DECISION" and x["owner_selectable_output"] for x in r["mixed"])
    route_ids = [x["background_route_record_id"] for x in r["background"]]
    assert len(route_ids) == len(set(route_ids))
    print(json.dumps({"result": "PASS", "aspects": len(r["aspects"]), "talents": len(r["talents"]), "mixed": len(r["mixed"]), "background_only": len(r["background"]), "fencing_mapped": len(fencing_talents)}, sort_keys=True))


if __name__ == "__main__":
    main()
