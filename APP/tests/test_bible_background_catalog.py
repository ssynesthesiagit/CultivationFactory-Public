"""Background packets retain the printed section and all ordered character choices."""
import json

from bible_sections import STORE_PATH, anchored_section
from catalog.service import BACKGROUND_AUTHORITY, CoreCatalogImporter
from non_sphere_authority.background_route_links import BACKGROUND_ROUTE_IDS


def test_background_catalog_uses_the_authority_rows_own_printed_section(tmp_path):
    (tmp_path / "FACTORY_MANIFEST.json").write_text("{}")
    importer = CoreCatalogImporter(tmp_path)
    choices = {r["record_id"]: r for r in importer._backgrounds()}
    rows = json.loads(BACKGROUND_AUTHORITY.read_bytes())["backgrounds"]
    assert len(rows) == 31
    for row in rows:
        rid = row["background_id"]
        source = row["source"]
        assert source["path"] == "authority/bible/01_cultivators_handbook/13_backgrounds.md"
        section = anchored_section(source["path"], source["anchor"], STORE_PATH)
        assert section is not None
        record = choices[rid]
        assert record["source"] == {
            "path": source["path"], "anchor": source["anchor"], "source_hash": section["source_file_sha256"],
        }
        assert record["summary"] == section["text"]
        assert record["raw_record"]["talent_ids"] == list(BACKGROUND_ROUTE_IDS[rid])
        assert all(talent_id in choices for talent_id in BACKGROUND_ROUTE_IDS[rid])
