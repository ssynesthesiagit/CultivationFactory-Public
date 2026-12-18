"""Compiler v2: rulebook alignment and repo-only release publishing."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from bible_sections import STORE_PATH, section_store
import factory_authoring.final_compiler_release as release

SOURCE = release.SOURCE_PATH


def _module():
    spec = importlib.util.spec_from_file_location("final_compiler_v2_under_test", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ensure_release_publishes_repo_compiler_and_validators(tmp_path) -> None:
    compiler_path = release.ensure_release(tmp_path)
    assert compiler_path.is_file()
    assert compiler_path.read_bytes() == SOURCE.read_bytes()
    for name in ("validate_item_integration_p2e.py", "validate_semantic_requirements.py"):
        published = compiler_path.parent / "validators" / name
        assert published.is_file(), name
        assert published.read_bytes() == (SOURCE.parent / "validators" / name).read_bytes()


@pytest.mark.parametrize(("case", "error"), [
    ("clean bible registry", None),
    ("mixed registry", "RULES_PACKET_SOURCE_NOT_FOUND:legacy"),
    ("changed excerpt", "RULES_PACKET_EXCERPT_NOT_FOUND:guard"),
    ("other section", "RULES_PACKET_EXCERPT_NOT_FOUND:guard"),
    ("unlisted path", "RULES_PACKET_SOURCE_NOT_ACTIVE:guard"),
    ("unlisted line", "RULES_PACKET_SOURCE_NOT_ACTIVE:guard"),
    ("changed file hash", "RULES_PACKET_SOURCE_NOT_FOUND:guard"),
])
def test_bible_rules_packets(case, error):
    compiler = _module()
    path = "authority/bible/01_cultivators_handbook/04_body_refining.md"
    sections = section_store(STORE_PATH)[path]
    guard = sections["63"]
    absent = "authority/bible/other.md"

    excerpt = guard["text"].splitlines()[0]
    if case == "changed excerpt":
        excerpt = excerpt[:-1] + "!"
    elif case == "other section":
        excerpt = sections["89"]["text"]
    guard_packet = {"packet_id": "guard", "name": "Stamina Guard", "authority": "tianxia_rules",
                    "source_path": absent if case == "unlisted path" else path,
                    "source_section": "line:64" if case == "unlisted line" else "line:63",
                    "modern_source_sha256": "0" * 64 if case == "changed file hash" else guard["source_file_sha256"],
                    "source_text": excerpt, "source_text_sha256": hashlib.sha256(excerpt.encode()).hexdigest()}
    packets = [guard_packet]
    if case == "mixed registry":
        packets.insert(0, {"packet_id": "legacy", "name": "Legacy", "authority": "tianxia_rules", "source_path": "legacy.md",
                           "source_text": "Legacy rules", "source_text_sha256": hashlib.sha256(b"Legacy rules").hexdigest()})
    if error:
        with pytest.raises(compiler.BuildError, match=f"^{error}"):
            compiler.verify_packets({"packets": packets})
    else:
        assert compiler.verify_packets({"packets": packets}) == {p["packet_id"]: p for p in packets}


def test_cl20_is_the_immortal_realm() -> None:
    compiler = _module()
    assert [compiler.realm_for_cl(cl) for cl in (1, 5, 10, 15, 19, 20)] == [
        "Mortal", "Foundation", "Core Formation", "Nascent Soul", "Nascent Soul", "Immortal",
    ]
    assert compiler.REALM_RANK["Immortal"] == 5 and "True Immortality" not in compiler.REALM_RANK


def test_quality_floors_and_aspect_cap_are_not_legality_checks() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    for code in (
        "MEANINGFUL_ACTION_MINIMUM_NOT_MET",
        "COMPOSITE_MINIMUM_NOT_MET",
        "RECORDED_ART_MINIMUM_NOT_MET",
        "ASPECT_DIVERSITY_OVERRIDE_REQUIRED",
        "ASPECT_DIVERSITY_EXCEPTIONAL_MAX_EXCEEDED",
    ):
        assert code not in text


def test_cp_minimum_and_level1_bonus_rules_are_present() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    assert 'max(rcl*key_mod,2*rcl)' in text  # RAW-015 Qi/Resonance minimum
    assert "LEVEL_1_ASPECT_BONUS_TALENT_COUNT_INVALID" in text  # Q01 free-Aspect talent


def test_write_build_writes_the_four_command5_outputs(tmp_path) -> None:
    compiler = _module()
    surfaces = {
        "Tianxia_GM_Character_Model_v1.json": {"schema_version": "Tianxia_GM_Character_Model_v1"},
        "Tianxia_GM_Character_View_Model_v2.json": {"schema_version": "Tianxia_GM_Character_View_Model_v2"},
        "C2B3_Character_GM_Deep_Audit.json": {"schema_version": "audit"},
    }
    out = tmp_path / "Build"
    compiler.write_build(out, surfaces)
    for name in (*surfaces, "PACKAGE_MANIFEST.json"):
        assert (out / name).is_file(), name
    manifest = json.loads((out / "PACKAGE_MANIFEST.json").read_text(encoding="utf-8"))
    assert {row["path"] for row in manifest["files"]} >= set(surfaces)
