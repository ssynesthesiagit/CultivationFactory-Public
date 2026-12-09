"""Compiler v2: rulebook alignment and additive release integrity."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import zipfile

import pytest

from bible_sections import STORE_PATH, section_store
import factory_authoring.final_compiler_release as release
from factory_authoring.final_character_materializer import FINAL_CHARACTER_DEFAULT_STATE_ROOT

SOURCE = release.SOURCE_PATH


def _module():
    spec = importlib.util.spec_from_file_location("final_compiler_v2_under_test", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_source_matches_its_release_pin() -> None:
    assert release.verified_source() == SOURCE


@pytest.mark.parametrize(("case", "error"), [
    ("mixed registry", None),
    ("changed excerpt", "RULES_PACKET_EXCERPT_NOT_FOUND"),
    ("other section", "RULES_PACKET_EXCERPT_NOT_FOUND"),
    ("unlisted path", "RULES_PACKET_SOURCE_NOT_ACTIVE"),
    ("unlisted line", "RULES_PACKET_SOURCE_NOT_ACTIVE"),
    ("changed file hash", "RULES_PACKET_SOURCE_NOT_FOUND"),
])
def test_bible_rules_packets(tmp_path, case, error):
    compiler = _module()
    path = "authority/bible/01_cultivators_handbook/04_body_refining.md"
    sections = section_store(STORE_PATH)[path]
    guard = sections["63"]
    # The zip deliberately lists the absent Bible path. It cannot authorize it.
    absent = "authority/bible/other.md"
    corpus = tmp_path / "p2a.zip"
    with zipfile.ZipFile(corpus, "w") as archive:
        archive.writestr("_CANON_AUTHORITY_MANIFEST.json", json.dumps({
            "schema_version": "HF05ZVK-R1F.CanonAuthorityManifest.P2A.v1",
            "active_packet_sources": ["legacy.md", absent],
        }))
        archive.writestr("legacy.md", "Legacy rules")
        archive.writestr(absent, guard["text"])

    excerpt = guard["text"].splitlines()[0]
    if case == "changed excerpt":
        excerpt = excerpt[:-1] + "!"
    elif case == "other section":
        excerpt = sections["89"]["text"]
    packets = [
        {"packet_id": "legacy", "name": "Legacy", "authority": "tianxia_rules", "source_path": "legacy.md",
         "source_text": "Legacy rules", "source_text_sha256": hashlib.sha256(b"Legacy rules").hexdigest()},
        {"packet_id": "guard", "name": "Stamina Guard", "authority": "tianxia_rules",
         "source_path": absent if case == "unlisted path" else path,
         "source_section": "line:64" if case == "unlisted line" else "line:63",
         "modern_source_sha256": "0" * 64 if case == "changed file hash" else guard["source_file_sha256"],
         "source_text": excerpt, "source_text_sha256": hashlib.sha256(excerpt.encode()).hexdigest()},
    ]
    if error:
        with pytest.raises(compiler.BuildError, match=f"^{error}:guard"):
            compiler.verify_packets({"packets": packets}, corpus)
    else:
        assert compiler.verify_packets({"packets": packets}, corpus) == {p["packet_id"]: p for p in packets}


def test_cl20_is_the_immortal_realm() -> None:
    compiler = _module()
    assert [compiler.realm_for_cl(cl) for cl in (1, 5, 10, 15, 19, 20)] == [
        "Mortal", "Foundation", "Core Formation", "Nascent Soul", "Nascent Soul", "Immortal",
    ]
    assert compiler.REALM_RANK["Immortal"] == 5 and "True Immortality" not in compiler.REALM_RANK


def test_quality_floors_and_sphere_cap_are_not_legality_checks() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    for code in (
        "MEANINGFUL_ACTION_MINIMUM_NOT_MET",
        "COMPOSITE_MINIMUM_NOT_MET",
        "RECORDED_ART_MINIMUM_NOT_MET",
        "SPHERE_DIVERSITY_OVERRIDE_REQUIRED",
        "SPHERE_DIVERSITY_EXCEPTIONAL_MAX_EXCEEDED",
    ):
        assert code not in text


def test_cp_minimum_and_level1_bonus_rules_are_present() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    assert 'max(rcl*key_mod,2*rcl)' in text  # RAW-015 Qi/Resonance minimum
    assert "LEVEL_1_SPHERE_BONUS_TALENT_COUNT_INVALID" in text  # Q01 free-Sphere talent


def test_published_release_matches_its_tree_pin() -> None:
    root = release.release_root(FINAL_CHARACTER_DEFAULT_STATE_ROOT)
    if not root.is_dir():
        pytest.skip("compiler v2 release is not published on this host")
    assert release.tree_sha256(root) == release.FACTORY_ROOT_SHA256
    assert (root / release.COMPILER_RELATIVE_PATH).read_bytes() == SOURCE.read_bytes()
