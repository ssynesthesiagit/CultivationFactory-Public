"""Check the published Origin and native Art records available without a Factory archive."""
from hashlib import sha256
import zipfile

from combat import origin_acquisition
from combat.ext import background_origins
from non_sphere_authority import subpath_excerpts


def test_origin_records_read_pinned_bible_without_zip(tmp_path, monkeypatch):
    def forbid_archive(*args, **kwargs):
        raise AssertionError("Origin lookup opened an archive")

    monkeypatch.setattr(zipfile, "ZipFile", forbid_archive)
    monkeypatch.setattr(subpath_excerpts, "APP", tmp_path)
    origin_acquisition.source_records.cache_clear()
    records = origin_acquisition.source_records()
    sections = sorted(records.values(), key=lambda row: row["line_start"])
    assert len(sections) == 50
    for number, row in enumerate(sections, start=1):
        lines = row["text"].splitlines()
        assert lines[0] == f"### {number}. {row['name']}"
        assert len(lines) == row["line_end"] - row["line_start"] + 1
        assert row["source_path"] == "authority/bible/01_cultivators_handbook/14_origin_insights.md"
        assert row["file_sha256"] == "9a6df48face8c5b785adfa1a4db12e99c244d8b77e6abdf6eee3b0f9ebe23e19"
        assert sha256(row["text"].encode()).hexdigest() == row["section_sha256"]
    # One commitment to the 50 printed sections lets public CI check the shipped
    # wording even when the source chapter is absent from its export.
    text = "\n\n".join(row["text"] for row in sections)
    assert sha256(text.encode()).hexdigest() == "615b7a2e4703d8d5955d577f15cb4a2f7b8d80b76a53d292e753c2028442bbbf"

    for kind in ("street_hardened", "hunger_memory", "no_one_saves_you", "quick_hands"):
        key = origin_acquisition.PREFIX + kind
        sheet = {"background_and_origin": {"background_record_id": "tianxia.background.abandoned_orphan",
                                           "origin_record_id": key}}
        assert origin_acquisition.selected_origin(sheet)["section_sha256"] == records[key]["section_sha256"]
        assert background_origins.acquisition(sheet) is None


def test_unreviewed_quick_hands_does_not_grant_table_advantage(tmp_path):
    from tests.test_mgr_t14_background_origins import LEFT, checked

    engine, roll = checked(tmp_path, "quick_hands", "DEX", "Sleight of Hand", ["hide_on_body", "hand_sized_object"])
    assert roll.mode == "NORMAL"
    assert not any(row.get("block") == "background_origin" for row in engine.typed_passive_rows.get(LEFT, []))


def test_native_sources_quote_the_six_pinned_sections_without_zip(tmp_path, monkeypatch):
    from character_creation.constructed_arts.sources import published_block, published_section
    from combat.table_growth import native_sources

    def forbid_archive(*args, **kwargs):
        raise AssertionError("Native Art lookup opened an archive")

    monkeypatch.setattr(zipfile, "ZipFile", forbid_archive)
    monkeypatch.setattr(subpath_excerpts, "APP", tmp_path)
    digests = {}
    for path in ("body_refining", "qi_cultivation", "spirit_awakening"):
        rows = native_sources("tianxia.path." + path, 15)
        assert len(rows) == 2
        for row in rows:
            source = row["progression"]["source"]
            text = row["published_text"]
            assert source["path"].startswith("authority/bible/01_cultivators_handbook/")
            assert published_block(None, row["source"]) == published_section(None, source) == text
            assert published_section(None, {**source, "section_sha256": "0" * 64}) == ""
            assert published_section(None, {**source, "line_end": source["line_end"] + 1}) == ""
            assert row["action_surface"]["normalized_procedure"] == [text]
            digests[row["record_id"]] = sha256(text.encode()).hexdigest()
            if row["display_name"] == "Qi Armor":
                assert row["action_surface"]["effect"]["ac_bonus"] == 5
            if path == "spirit_awakening":
                dependency, = row["source_dependencies"]
                assert published_section(None, dependency["source"]) == dependency["published_text"]
                assert dependency["source"]["section_sha256"] == "0dc217c8bcdded41164fc8282c188f77e72aa7cec3b162d8ed106cc760723f20"
    joined = "\n".join(digests[key] for key in sorted(digests))
    assert sha256(joined.encode()).hexdigest() == "781d5e306e1b38fcf643471d21c415404da1f514195e8f7b48e29bfec1410313"


def test_option_presentations_quote_pinned_sections_without_zip(tmp_path, monkeypatch):
    from tools import build_typed_mechanics_authority as builder

    # Exercise the shipped locators using a tiny pinned edition that public CI can build.
    # Several old selectors now cite the same parent section.
    chapters = {
        "18_disease": {"Court of the Crawling Fever *(Disease Domain)*": ["tianxia.talent.disease.court_of_the_crawling_fever"]},
        "40_iron_fist": {"Open the Gate": ["Breath-Checking Strike", "Centerline Impact", "Hooking Step"]},
        "54_qiweaving": {
            "The Five Qiweaving Packages *(Base Abilities)*": [
                "Broad Unweave", "Certain Unweave", "Rapid Unweave", "Persistent Qi Bond", "Lingering Turbulence"],
            "Qi Bond Talents": ["Bond Talents"],
            "Unweaving Talents": ["Unweaving Talents"],
            "Modulation, Harmonic & Turbulence Talents": ["Modulation Talents", "Harmonic Talents", "Turbulence Talents"],
        },
        "55_radiance": {
            "Dawnmark Scripture & Purifying Radiance": ["Burning Purification"],
            "Heavenly Radiance — The Undying Dawn *(Sovereign Form)*": ["Dawn Wave", "Solar Aura"],
        },
        "75_unmaking": {"Core Unmaking Rules": ["unmaking.overdraw"]},
    }
    expected = {}
    pins = ["Synthetic Bible"]
    root = tmp_path / "authority/bible"
    (root / "02_aspects_of_the_dao").mkdir(parents=True)
    for chapter, sections in chapters.items():
        path = f"02_aspects_of_the_dao/{chapter}.md"
        blocks = []
        for heading, choices in sections.items():
            text = f"### {heading}\nSynthetic rule from {chapter}."
            blocks.append(text + "\n\n---")
            for choice in choices:
                key = choice if choice.startswith("tianxia.") else "printed_option:" + choice
                expected[key] = text
        data = ("\n\n".join(blocks) + "\n").encode()
        (root / path).write_bytes(data)
        pins.append(f"{sha256(data).hexdigest()}  {path}")
    path = "03_paths_and_subpaths/01_body_refining_subpaths.md"
    beast_forms = "### Beast Forms\nSynthetic rule from 01_body_refining_subpaths."
    data = (beast_forms + "\n\n---\n").encode()
    (root / path).parent.mkdir()
    (root / path).write_bytes(data)
    pins.append(f"{sha256(data).hexdigest()}  {path}")
    expected["printed_option:Beast Forms"] = beast_forms
    # Both parents print Features and a bold item of the same name.
    path = "04_methods_and_foundations/02_foundations_rules_and_catalog.md"
    item = "- **Refined: Golden Blood Root:** Quote only this item."
    data = (f"## 1. Ancient Desolate Sacred Body\n### Features\n  {item}\n  - **Sibling:** Other rule.\n"
            "## 2. Other Foundation\n### Features\n  - **Refined: Golden Blood Root:** Wrong parent.\n").encode()
    (root / path).parent.mkdir()
    (root / path).write_bytes(data)
    pins.append(f"{sha256(data).hexdigest()}  {path}")
    expected["foundation.ancient_desolate_sacred_body_v0_2C.refined_golden_blood_root"] = item
    (root / "PIN.txt").write_text("\n".join(pins))
    monkeypatch.setattr(subpath_excerpts, "APP", tmp_path)

    def forbid_archive(*args, **kwargs):
        raise AssertionError("Option presentation opened an archive")

    monkeypatch.setattr(zipfile, "ZipFile", forbid_archive)
    assert builder.presentation_texts([]) == expected
