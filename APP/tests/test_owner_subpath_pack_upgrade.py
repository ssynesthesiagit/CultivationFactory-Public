"""A shipped owner Subpath upgrade must supersede its old catalog version.

Owner Subpath packs install under `<declared>+<12 hex of their records>` (CATDRIFT1).
"""
import json
import shutil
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
    # Packs install as `<declared>+<content digest>` (CATDRIFT1); compare the declared part.
    assert [(row["record_id"], row["pack_version"].split("+")[0]) for row in old_choices] == [(SUBPATH_ID, "1.0.0")]

    document["pack_version"] = "1.1.0"
    source.write_text(json.dumps(document), encoding="utf-8")
    catalog._rebuild_owner_subpaths(importer, factory)

    with db.connection() as conn:
        states = {
            row["version"].split("+")[0]: row["lifecycle_state"]
            for row in conn.execute(
                "SELECT version, lifecycle_state FROM content_packs WHERE pack_id=?", (PACK_ID,)
            )
        }
    assert states == {"1.0.0": "superseded", "1.1.0": "published"}
    choices = [row for row in catalog.legal_choices(content_type="subpath") if row["pack_id"] == PACK_ID]
    assert [(row["record_id"], row["pack_version"].split("+")[0]) for row in choices] == [(SUBPATH_ID, "1.1.0")]


IDENTITY_PACK_ID = "tianxia.owner.subpaths.synthetic_identity"
IDENTITY_SUBPATH_ID = "tianxia.subpath.qi.synthetic_identity"
OWNER_DIR = "non_sphere_authority/authority/owner_subpaths.d"


def _identity_document(display_name: str) -> dict:
    return {
        "schema": "Tianxia.OwnerSubpaths.v1",
        "pack_id": IDENTITY_PACK_ID,
        "pack_version": "1.0.0",
        "entries": [{
            "canonical_id": IDENTITY_SUBPATH_ID,
            "display_name": display_name,
            "owning_path_id": "tianxia.path.qi_cultivation",
            "catalog_order": 1,
            "access": {},
            "prerequisites": {"minimum_cl": 3},
            "feature_progression": [
                {
                    "canonical_id": f"{IDENTITY_SUBPATH_ID}.feature.tier_{level}",
                    "display_name": f"Synthetic Tier {level}",
                    "granted_at_cl": level,
                    "source_markdown": f"### Synthetic Tier {level}\nA synthetic feature.",
                }
                for level in (3, 6, 10, 14, 18)
            ],
        }],
    }


def test_changed_owner_record_under_same_declared_version_installs_as_new_row(tmp_path):
    # CATDRIFT1: the install identity is `<declared>+<12 hex of the records>`, so a changed
    # record installs without a hand version bump (main raised OWNER_SUBPATH_PACK_VERSION_HASH_CONFLICT).
    owner = tmp_path / "owner"
    (owner / OWNER_DIR).mkdir(parents=True)
    source = owner / OWNER_DIR / "synthetic.json"
    factory = tmp_path / "factory"
    factory.mkdir()
    (factory / "FACTORY_MANIFEST.json").write_text("{}", encoding="utf-8")
    settings = Settings.from_env(ROOT, tmp_path / "data")
    settings = replace(settings, security_dir=tmp_path / "data/security", factory_zip=None, fixture_path=None)
    db = Database(settings)
    db.migrate()
    catalog = CatalogService(db)
    importer = CoreCatalogImporter(factory, owner_root=owner)

    def versions():
        with db.connection() as conn:
            return {row["version"]: row["lifecycle_state"] for row in conn.execute(
                "SELECT version, lifecycle_state FROM content_packs WHERE pack_id=?", (IDENTITY_PACK_ID,))}

    source.write_text(json.dumps(_identity_document("Synthetic Identity")), encoding="utf-8")
    first = catalog._rebuild_owner_subpaths(importer, factory)[0]
    assert first["pack_version"].startswith("1.0.0+") and len(first["pack_version"]) == len("1.0.0+") + 12

    source.write_text(json.dumps(_identity_document("Synthetic Identity (edited)")), encoding="utf-8")
    second = catalog._rebuild_owner_subpaths(importer, factory)[0]
    assert second["pack_version"].startswith("1.0.0+") and second["pack_version"] != first["pack_version"]
    assert versions() == {first["pack_version"]: "superseded", second["pack_version"]: "published"}
    offered = [row for row in catalog.legal_choices(content_type="subpath") if row["pack_id"] == IDENTITY_PACK_ID]
    assert [(row["display_name"], row["pack_version"]) for row in offered] == [
        ("Synthetic Identity (edited)", second["pack_version"])]
    with db.connection() as conn:
        # The old row stays for projects locked to it.
        assert conn.execute(
            "SELECT COUNT(*) FROM catalog_records WHERE pack_id=? AND pack_version=?",
            (IDENTITY_PACK_ID, first["pack_version"]),
        ).fetchone()[0] == 1

    # Unchanged records install nothing.
    again = catalog._rebuild_owner_subpaths(importer, factory)[0]
    assert again["pack_version"] == second["pack_version"] and again["idempotent"] is True
    assert len(versions()) == 2


RETIRED_PACK = "tianxia.owner.subpaths.test_retired"


def test_owner_subpath_pack_no_longer_shipped_is_superseded_and_not_offered(tmp_path):
    # Moved unchanged from the deleted tests/test_supplement_pack_versions.py (CATDRIFT1).
    # Bootstrap with one extra owner document under a made-up pack id, then bootstrap
    # again without it, through the real rebuild path.  The unshipped pack must leave
    # legal_choices and become superseded; its rows stay so a locked character can read them.
    owner = tmp_path / "owner"
    shutil.copytree(ROOT / OWNER_DIR, owner / OWNER_DIR)
    template = json.loads(next((ROOT / OWNER_DIR).glob("*.json")).read_text(encoding="utf-8"))
    template["pack_id"] = RETIRED_PACK
    for index, row in enumerate(template["entries"]):
        row["canonical_id"] = f"tianxia.subpath.test_retired.{index}"
        for position, feature in enumerate(row["feature_progression"]):
            feature["canonical_id"] = f"{row['canonical_id']}.feature.{position}"
    retired_document = owner / OWNER_DIR / "zz_retired_fixture.json"
    retired_document.write_text(json.dumps(template, indent=2) + "\n", encoding="utf-8")

    factory = tmp_path / "factory"
    factory.mkdir()
    (factory / "FACTORY_MANIFEST.json").write_text("{}", encoding="utf-8")
    db = Database(Settings.from_env(ROOT, tmp_path / "data"))
    db.migrate()
    service = CatalogService(db)

    service._rebuild_owner_subpaths(CoreCatalogImporter(factory, owner_root=owner), factory)
    assert any(row["pack_id"] == RETIRED_PACK for row in service.legal_choices(content_type="subpath"))

    retired_document.unlink()
    service._rebuild_owner_subpaths(CoreCatalogImporter(factory, owner_root=owner), factory)
    offered = service.legal_choices(content_type="subpath")
    assert not any(row["pack_id"] == RETIRED_PACK for row in offered), offered
    with db.connection() as conn:
        state = conn.execute("SELECT lifecycle_state FROM content_packs WHERE pack_id=?", (RETIRED_PACK,)).fetchone()[0]
        kept = conn.execute("SELECT COUNT(*) FROM catalog_records WHERE pack_id=?", (RETIRED_PACK,)).fetchone()[0]
    assert state == "superseded"
    assert kept == len(template["entries"])

    retired_document.write_text(json.dumps(template, indent=2) + "\n", encoding="utf-8")
    service._rebuild_owner_subpaths(CoreCatalogImporter(factory, owner_root=owner), factory)
    assert any(row["pack_id"] == RETIRED_PACK for row in service.legal_choices(content_type="subpath"))
    with db.connection() as conn:
        states = conn.execute(
            "SELECT lifecycle_state FROM content_packs WHERE pack_id=?", (RETIRED_PACK,)
        ).fetchall()
    assert [row[0] for row in states] == ["published"]
