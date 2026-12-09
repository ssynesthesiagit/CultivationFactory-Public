import csv

from cat1_test_support import *
from catalog_authority.cat3.bible_source import PINNED_FILES, SOURCE_PACK


def test_cat1_registries_are_whole_committed_and_unique():
    spheres = load("canonical_spheres.v1.json")
    talents = load("canonical_talents.v1.json")
    aliases = load("sphere_aliases_and_labels.v1.json")
    assert len(spheres["records"]) == 85
    assert registry_ok(spheres) and registry_ok(talents)
    assert all(record_ok(row) for row in spheres["records"])
    assert all(record_ok(row) for row in talents["records"])
    ids = [row["canonical_talent_id"] for row in talents["records"]]
    assert len(ids) == len(set(ids)) == talents["counts"]["canonical_talents"]
    assert aliases["records"] == []


def test_every_cat1_row_cites_the_pinned_bible():
    for row in load("canonical_spheres.v1.json")["records"]:
        cited = row["source_provenance"]
        assert cited["source_pack"] == SOURCE_PACK
        assert cited["source_path"].startswith("authority/bible/")
        assert cited["source_line"] <= cited["source_line_end"]
    for row in load("canonical_talents.v1.json")["records"]:
        cited = row["source_provenance"]
        relative = cited["source_path"].removeprefix("authority/bible/")
        assert cited["source_pack"] == SOURCE_PACK
        assert PINNED_FILES[relative] == cited["source_file_sha256"]
        assert cited["source_line"] <= cited["source_line_end"]
        assert row["minimum_cl"] >= 1


def test_every_talent_belongs_to_a_registered_sphere():
    spheres = {row["canonical_sphere_id"] for row in load("canonical_spheres.v1.json")["records"]}
    talents = load("canonical_talents.v1.json")["records"]
    assert {row["owning_canonical_sphere_id"] for row in talents} <= spheres


def test_fencing_owner_ruling_stays_on_the_piercing_needle():
    spheres = load("canonical_spheres.v1.json")["records"]
    assert not any(row["display_name"] == "Fencing" for row in spheres)
    needle = next(row for row in spheres if row["display_name"] == "The Piercing Needle")
    with (ROOT / "catalog_authority/cat3/source/TALENT_ID_REGISTRY.csv").open(encoding="utf-8", newline="") as stream:
        registry = list(csv.DictReader(stream))
    fencing = [row for row in registry if row["talent_id"].startswith("TAL_FENCING_")]
    assert len(fencing) == 39
    assert {row["sphere_id"] for row in fencing} == {needle["canonical_sphere_id"]}


def test_harvesting_sphere_is_one_row():
    spheres = load("canonical_spheres.v1.json")["records"]
    assert len([row for row in spheres if row["normalized_key"] == "harvesting_gathering"]) == 1


def test_sphere_ids_and_display_names_are_unique():
    spheres = load("canonical_spheres.v1.json")["records"]
    assert len(spheres) == 85
    assert len({row["canonical_sphere_id"] for row in spheres}) == 85
    assert len({fold(row["display_name"]) for row in spheres}) == 85


def test_background_only_routes_stay_separate_from_ordinary_talents():
    sphere_ids = {row["canonical_sphere_id"] for row in load("canonical_spheres.v1.json")["records"]}
    talents = load("canonical_talents.v1.json")["records"]
    routes = load("background_origin_talent_routes.v1.json")["records"]
    assert len(routes) == 77
    assert not any(row.get("background_only") for row in talents)
    assert all(
        row["background_only"] and row["ordinary_training_presentation"] is False
        and row["selection_disposition"] == "BACKGROUND_ORIGIN_ONLY"
        and row["canonical_sphere_id"] in sphere_ids
        for row in routes
    )
