"""A shipped owner Subpath upgrade must supersede its old catalog version."""
import json
from dataclasses import replace
from pathlib import Path

from app.core import Database, Settings
from catalog.service import CatalogService, CoreCatalogImporter


ROOT = Path(__file__).resolve().parents[1]
PACK_ID = "tianxia.owner.subpaths.synthetic_upgrade"
SUBPATH_ID = "tianxia.subpath.qi.synthetic_upgrade"


def test_upgraded_owner_subpath_offers_only_the_new_pack_version(tmp_path):
    # Build a valid five-tier document rather than relying on an owner pack or
    # editing database rows: both versions enter through the real import path.
    document = {
        "schema": "Tianxia.OwnerSubpaths.v1",
        "pack_id": PACK_ID,
        "pack_version": "1.0.0",
        "entries": [{
            "canonical_id": SUBPATH_ID,
            "display_name": "Synthetic Upgrade",
            "owning_path_id": "tianxia.path.qi_cultivation",
            "catalog_order": 1,
            "access": {},
            "prerequisites": {"minimum_cl": 3},
            "feature_progression": [
                {
                    "canonical_id": f"{SUBPATH_ID}.feature.tier_{level}",
                    "display_name": f"Synthetic Tier {level}",
                    "granted_at_cl": level,
                    "source_markdown": f"### Synthetic Tier {level}\nA synthetic feature.",
                }
                for level in (3, 6, 10, 14, 18)
            ],
        }],
    }
    owner = tmp_path / "owner"
    owner_dir = owner / "non_sphere_authority/authority/owner_subpaths.d"
    owner_dir.mkdir(parents=True)
    source = owner_dir / "synthetic.json"
    factory = tmp_path / "factory"
    factory.mkdir()
    (factory / "FACTORY_MANIFEST.json").write_text("{}", encoding="utf-8")
    settings = Settings.from_env(ROOT, tmp_path / "data")
    settings = replace(settings, security_dir=tmp_path / "data/security", factory_zip=None, fixture_path=None)
    db = Database(settings)
    db.migrate()
    catalog = CatalogService(db)
    importer = CoreCatalogImporter(factory, owner_root=owner)

    source.write_text(json.dumps(document), encoding="utf-8")
    catalog._rebuild_owner_subpaths(importer, factory)
    old_choices = [row for row in catalog.legal_choices(content_type="subpath") if row["pack_id"] == PACK_ID]
    assert [(row["record_id"], row["pack_version"]) for row in old_choices] == [(SUBPATH_ID, "1.0.0")]

    document["pack_version"] = "1.1.0"
    source.write_text(json.dumps(document), encoding="utf-8")
    catalog._rebuild_owner_subpaths(importer, factory)

    with db.connection() as conn:
        states = {
            row["version"]: row["lifecycle_state"]
            for row in conn.execute(
                "SELECT version, lifecycle_state FROM content_packs WHERE pack_id=?", (PACK_ID,)
            )
        }
    assert states == {"1.0.0": "superseded", "1.1.0": "published"}
    choices = [row for row in catalog.legal_choices(content_type="subpath") if row["pack_id"] == PACK_ID]
    assert [(row["record_id"], row["pack_version"]) for row in choices] == [(SUBPATH_ID, "1.1.0")]
