"""Stat block records are components of a parent Talent, never selectable Talents."""


def test_stat_block_records_are_not_selectable_talents() -> None:
    from pathlib import Path as _Path

    from canonical_catalog import CanonicalCatalogAuthorityService
    from app.core import FoundryError

    service = CanonicalCatalogAuthorityService(_Path(__file__).resolve().parents[1])
    data = service._load()
    assert not [row for row in data["talents"] if str(row["display_name"]).endswith(" Stat Block")]
    for talent_id in ("TAL_DEATH_CORPSE_SERVANT_STAT_BLOCK", "TAL_DEATH_GRAVE_FORMATION_STAT_BLOCK"):
        finding = data["legacy_non_talent_by_id"][talent_id]
        assert finding["finding"] == "stat_block_component_of_parent_talent"
        try:
            service.get_talent(talent_id)
        except FoundryError as exc:
            assert "not a selectable Talent" in str(exc)
        else:  # pragma: no cover
            raise AssertionError("stat block was returned as a talent")
    assert service.get_talent("TAL_DEATH_CORPSE_SERVANT")["display_name"] == "Corpse Servant"
    assert data["counts"]["canonical_talents"] == len(data["talents"])
