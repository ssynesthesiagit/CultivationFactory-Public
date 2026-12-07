"""Regression checks for the shared pinned-Bible Markdown section reader (N1)."""
from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from hashlib import sha256
import json
from pathlib import Path

import pytest

from non_sphere_authority import subpath_excerpts
from tools import rebuild_subpath_excerpts


def _write_synthetic_bible(root: Path) -> None:
    sample = root / "authority/bible/book/sample.md"
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_text(
        "\n".join(
            [
                "# Chapter One",
                "",
                "Lead text.",
                "",
                "## Alpha Section",
                "",
                "Alpha body.",
                "",
                "```markdown",
                "## Fake Fenced Heading",
                "Not a real section.",
                "```",
                "",
                "---",
                "",
                "### Nested Child",
                "",
                "Child body.",
                "",
                "",
                "## Beta & Gamma",
                "",
                "Beta body.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    duplicates = root / "authority/bible/book/duplicates.md"
    duplicates.write_text(
        "\n".join(
            [
                "# Duplicate Test",
                "",
                "## First Group",
                "",
                "### Repeated",
                "",
                "One.",
                "",
                "## First-Group",
                "",
                "### Repeated",
                "",
                "Two.",
                "",
            ]
        ),
        encoding="utf-8",
    )
    bible = root / "authority/bible"
    pins = [f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(bible).as_posix()}"
            for path in (sample, duplicates)]
    (bible / "PIN.txt").write_text("\n".join(["synthetic Bible", *pins, ""]), encoding="utf-8")


def test_bible_section_and_sections_read_synthetic_markdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_synthetic_bible(tmp_path)
    monkeypatch.setattr(subpath_excerpts, "APP", tmp_path)
    subpath_excerpts._read_book.cache_clear()
    subpath_excerpts._pins.cache_clear()

    sample_bytes = (tmp_path / "authority/bible/book/sample.md").read_bytes()
    read_calls = 0
    real_read_bytes = Path.read_bytes

    def counting_read_bytes(self: Path) -> bytes:
        nonlocal read_calls
        if self == tmp_path / "authority/bible/book/sample.md":
            read_calls += 1
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", counting_read_bytes)

    alpha = subpath_excerpts.bible_section("book/sample.md", "Alpha Section")
    expected_text = "\n".join(
        [
            "## Alpha Section",
            "",
            "Alpha body.",
            "",
            "```markdown",
            "## Fake Fenced Heading",
            "Not a real section.",
            "```",
            "",
            "---",
            "",
            "### Nested Child",
            "",
            "Child body.",
        ]
    )
    assert alpha == subpath_excerpts.BibleSection(
        text=expected_text,
        rel_path="book/sample.md",
        line_start=5,
        line_end=18,
        file_sha256=sha256(sample_bytes).hexdigest(),
        section_sha256=sha256(expected_text.encode("utf-8")).hexdigest(),
    )
    with pytest.raises(FrozenInstanceError):
        alpha.line_end = 19
    assert subpath_excerpts.bible_section("book/sample.md", "alpha section") is alpha
    assert subpath_excerpts.bible_section("book/sample.md", "beta and gamma").text == "## Beta & Gamma\n\nBeta body."

    level2 = subpath_excerpts.bible_sections("book/sample.md", 2)
    assert list(level2.keys()) == ["Alpha Section", "Beta & Gamma"]
    assert level2["Alpha Section"] == alpha
    assert level2["Beta & Gamma"].text == "## Beta & Gamma\n\nBeta body."
    children = subpath_excerpts.bible_sections("book/sample.md", 3)
    assert list(children) == ["Nested Child"]
    assert children["Nested Child"].text == "### Nested Child\n\nChild body."
    assert subpath_excerpts.bible_sections("book/sample.md", 5) == {}
    # Cached per process by file path: parsed once despite repeated section reads.
    assert read_calls == 1


def test_bible_reader_errors_on_missing_heading_missing_file_and_escape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_synthetic_bible(tmp_path)
    outside = tmp_path / "authority/outside.md"
    outside.write_text("## Secret\n\nMust not be read.\n", encoding="utf-8")
    monkeypatch.setattr(subpath_excerpts, "APP", tmp_path)
    subpath_excerpts._read_book.cache_clear()
    subpath_excerpts._pins.cache_clear()

    with pytest.raises(ValueError, match="missing Bible heading"):
        subpath_excerpts.bible_section("book/sample.md", "No Such Heading")
    with pytest.raises(ValueError, match="missing Bible heading"):
        subpath_excerpts.bible_section("book/sample.md", "Fake Fenced Heading")
    with pytest.raises(ValueError, match="missing Bible heading"):
        subpath_excerpts.bible_section("book/sample.md", "   ")

    with pytest.raises(FileNotFoundError):
        subpath_excerpts.bible_section("book/missing.md", "Alpha Section")
    with pytest.raises(FileNotFoundError):
        subpath_excerpts.bible_sections("book/missing.md", 2)

    for bad_path in ("../outside.md", "book/../../outside.md", str(outside), "", "."):
        with pytest.raises(ValueError):
            subpath_excerpts.bible_section(bad_path, "Secret")
        with pytest.raises(ValueError):
            subpath_excerpts.bible_sections(bad_path, 2)

    for bad_level in (0, 7, True):
        with pytest.raises(ValueError):
            subpath_excerpts.bible_sections("book/sample.md", bad_level)

    with pytest.raises(ValueError, match="2 Bible headings match"):
        subpath_excerpts.bible_section("book/duplicates.md", "Repeated")
    assert subpath_excerpts.bible_section("book/duplicates.md", "First Group").text.startswith("## First Group\n")
    with pytest.raises(ValueError, match="2 Bible headings match"):
        subpath_excerpts.bible_section("book/duplicates.md", "first group")
    with pytest.raises(ValueError, match="duplicate level-3 heading"):
        subpath_excerpts.bible_sections("book/duplicates.md", 3)
    first = subpath_excerpts.bible_section("book/duplicates.md", "First Group")
    second = subpath_excerpts.bible_section("book/duplicates.md", "First-Group")
    assert subpath_excerpts.bible_section("book/duplicates.md", "Repeated", within=first).text.endswith("One.")
    assert subpath_excerpts.bible_sections("book/duplicates.md", 3, within=second)["Repeated"].text.endswith("Two.")
    with pytest.raises(ValueError, match="different file"):
        subpath_excerpts.bible_sections("book/sample.md", 3, within=first)


@pytest.mark.parametrize(("pin_entry", "message"), [
    ("", "missing from Bible PIN.txt"),
    ("0" * 64 + "  book.md\n", "PIN.txt SHA-256 mismatch"),
], ids=["unlisted", "mismatched"])
def test_bible_reader_rejects_unverified_source(tmp_path, monkeypatch, pin_entry, message):
    bible = tmp_path / "authority/bible"
    bible.mkdir(parents=True)
    (bible / "book.md").write_text("# Example\n", encoding="utf-8")
    (bible / "PIN.txt").write_text("synthetic Bible\n" + pin_entry, encoding="utf-8")
    monkeypatch.setattr(subpath_excerpts, "APP", tmp_path)
    subpath_excerpts._read_book.cache_clear()
    subpath_excerpts._pins.cache_clear()

    with pytest.raises(ValueError, match=message) as error:
        subpath_excerpts.bible_section("book.md", "Example")
    assert "book.md" in str(error.value)


@pytest.mark.parametrize(("rel", "parent1", "parent2", "heading", "level", "lines"), [
    ("03_paths_and_subpaths/02_qi_cultivation_subpaths.md", "CL14 — Heavenly Leap", "CL14 — Quicksilver Step", "Carry a Companion", 5, (911, 12349)),
    ("03_paths_and_subpaths/03_spirit_awakening_traditions.md", "CL18 — World of One", "CL6 — Banishment Strike", "Failed Save", 4, (140, 413)),
    ("04_methods_and_foundations/02_foundations_rules_and_catalog.md", "1. Ancient Desolate Sacred Body", "2. Origin-Spirit Body", "Resource", 3, (63, 154)),
    ("07_immortal_arts_and_mythic/02_common_dao_aspects.md", "Dao Divinity: Destruction", "Dao Divinity: Binding", "1. Divinity Header", 3, (31, 411)),
    ("07_immortal_arts_and_mythic/03_restricted_dao_aspects.md", "Dao Divinity: Fate", "Dao Divinity: Time", "1. Divinity Header", 3, (22, 905)),
])
def test_scoped_repeated_pinned_headings(rel, parent1, parent2, heading, level, lines):
    bible = subpath_excerpts.APP / "authority/bible"
    if not (bible / "PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")
    for parent_name, line in zip((parent1, parent2), lines):
        parent = subpath_excerpts.bible_section(rel, parent_name)
        child = subpath_excerpts.bible_section(rel, heading, within=parent)
        assert child.line_start == line
        assert subpath_excerpts.bible_sections(rel, level, within=parent)[heading] == child
    book = subpath_excerpts._read_book(bible, rel)
    assert all(not book.section(i).text.splitlines()[-1].strip() == "---"
               for i in range(len(book.headings)))


def test_pinned_subpath_divider_boundaries():
    bible = subpath_excerpts.APP / "authority/bible"
    if not (bible / "PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")
    body = "03_paths_and_subpaths/01_body_refining_subpaths.md"
    qi = "03_paths_and_subpaths/02_qi_cultivation_subpaths.md"
    assert subpath_excerpts.bible_section(body, "CL3 - Titan's Frame").line_end == 43
    assert subpath_excerpts.bible_section(qi, "CL10 — Nine-Gate Exploitation").line_end == 4025
    insights = "05_cultivation_insights/01_path_and_general_insights.md"
    assert subpath_excerpts.bible_section(insights, "Elemental Dominion").line_end == 1013
    for rel in subpath_excerpts._pins(bible):
        if rel.endswith(".md"):
            book = subpath_excerpts._read_book(bible, rel)
            for i in range(len(book.headings)):
                assert book.section(i).text.splitlines()[-1].strip() != "---", (rel, book.headings[i].raw)


def test_rebuild_subpath_excerpts_uses_shared_reader_helpers() -> None:
    assert rebuild_subpath_excerpts.Heading is subpath_excerpts.Heading
    assert rebuild_subpath_excerpts._read_book is subpath_excerpts._read_book
    assert rebuild_subpath_excerpts._books is subpath_excerpts._books
    assert rebuild_subpath_excerpts._section_end is subpath_excerpts._section_end

    source = Path(rebuild_subpath_excerpts.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    defined_classes = {node.name for node in tree.body if isinstance(node, ast.ClassDef)}
    defined_funcs = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    assert "Heading" not in defined_classes
    assert {"_read_book", "_books", "_section_end"}.isdisjoint(defined_funcs)


def test_bible_reader_reads_pinned_bible_and_rebuild_matches_catalogs() -> None:
    app = subpath_excerpts.APP
    bible = app / "authority/bible"
    if not (bible / "PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")

    rel = "01_cultivators_handbook/01_welcome_and_core_rules.md"
    vocab = subpath_excerpts.bible_section(rel, "Core Cultivation Vocabulary")
    assert vocab.text.startswith("## Core Cultivation Vocabulary\n")
    source = (bible / rel).read_bytes()
    printed_lines = source.decode("utf-8").split("\n")
    assert vocab.rel_path == rel
    assert vocab.text == "\n".join(printed_lines[vocab.line_start - 1:vocab.line_end])
    assert vocab.file_sha256 == sha256(source).hexdigest()
    assert vocab.section_sha256 == sha256(vocab.text.encode("utf-8")).hexdigest()
    level2 = subpath_excerpts.bible_sections(rel, 2)
    assert level2["Core Cultivation Vocabulary"] == vocab

    with pytest.raises(ValueError, match="missing Bible heading"):
        subpath_excerpts.bible_section(rel, "Nonexistent Heading For Test")
    with pytest.raises(FileNotFoundError):
        subpath_excerpts.bible_section("01_cultivators_handbook/does_not_exist.md", "Core Cultivation Vocabulary")

    rebuilt_index, rebuilt_owner = rebuild_subpath_excerpts.build_excerpts(app)
    for filename, excerpts in (
        (rebuild_subpath_excerpts.INDEX_EXCERPTS, rebuilt_index),
        (rebuild_subpath_excerpts.OWNER_EXCERPTS, rebuilt_owner),
    ):
        expected = (json.dumps(excerpts, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        installed = (app / rebuild_subpath_excerpts.AUTHORITY / filename).read_bytes()
        assert installed == expected, filename
