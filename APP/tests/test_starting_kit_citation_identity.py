"""A Background citation edit must preserve both the kit bytes and constructed identity."""
import json
import shutil
import sys

from character_creation.constructed_arts.records import construct_starting_kit
from factory_authoring import starting_kits
from tools import build_starting_kit_authority as builder


def test_background_citation_preserves_starting_kit_identity(tmp_path, monkeypatch):
    background_id = "tianxia.background.abandoned_orphan"
    path_id = "tianxia.path.qi_cultivation"
    background = tmp_path / builder.BACKGROUND_AUTHORITY_PATH
    background.parent.mkdir(parents=True)
    background.write_text(json.dumps({"backgrounds": [{
        "background_id": background_id, "display_name": "Test Background", "wealth_tier": "modest",
        "starting_equipment": {"raw_authority": "You begin with a token, and a cord."},
        "source": {"path": "before.md", "anchor": "line:1"},
    }]}))
    catalog = tmp_path / builder.CATALOG_PATH
    catalog.parent.mkdir(parents=True)
    catalog.write_text(json.dumps({"items": []}))
    monkeypatch.setattr(builder, "ARTISAN_TOOLS", ())
    monkeypatch.setattr(builder, "BACKGROUND_KITS", {background_id: [("a token", "~"), ("a cord", "~")]})
    monkeypatch.setattr(builder, "PATH_KITS", {path_id: {
        "model": "test", "option_a": [], "option_a_coin_cc": 0, "option_b_coin_cc": 50,
    }})
    monkeypatch.setattr(starting_kits, "CATALOG_SHA256", builder.sha256_file(catalog))
    output = tmp_path / starting_kits.KIT_AUTHORITY_PATH
    monkeypatch.setattr(builder, "APP", tmp_path)
    monkeypatch.setattr(starting_kits, "APP_ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["build_starting_kit_authority", "--output", str(output)])
    inputs = dict(background_id=background_id,
                  path_id=path_id, path_option="option_b",
                  picks={}, seed="same character")
    builder.main()
    changed = tmp_path / "changed"
    other_catalog = changed / builder.CATALOG_PATH
    other_catalog.parent.mkdir(parents=True)
    shutil.copyfile(catalog, other_catalog)
    other_background = changed / builder.BACKGROUND_AUTHORITY_PATH
    other_background.parent.mkdir(parents=True)
    data = json.loads(background.read_bytes())
    data["backgrounds"][0]["source"] = {"path": "new-source.md", "anchor": "line:14"}
    other_background.write_text(json.dumps(data), encoding="utf-8")
    other_output = changed / starting_kits.KIT_AUTHORITY_PATH
    monkeypatch.setattr(builder, "APP", changed)
    monkeypatch.setattr(sys, "argv", ["build_starting_kit_authority", "--output", str(other_output)])
    builder.main()
    assert other_output.read_bytes() == output.read_bytes()

    starting_kits._authorities.cache_clear()
    try:
        original_id = construct_starting_kit(**inputs)["kit_id"]
        starting_kits._authorities.cache_clear()
        monkeypatch.setattr(starting_kits, "APP_ROOT", changed)
        assert construct_starting_kit(**inputs)["kit_id"] == original_id
    finally:
        starting_kits._authorities.cache_clear()
