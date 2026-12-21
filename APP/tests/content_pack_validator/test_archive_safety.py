from __future__ import annotations

from pathlib import Path
import zipfile

from tools.content_pack_validator import validate_content_pack


def _valid_pack_zip(fixture_root: Path, tmp_path: Path) -> Path:
    """The valid minimal pack as an archive, built from the tracked directory when absent.

    The sealed-artifact rule gitignores zip files, so a clean checkout carries
    valid/minimal_pack but not the archive these checks need.  Building the archive
    from the fixture that *is* tracked keeps the checks running instead of skipping.
    """
    archive = fixture_root / "valid" / "minimal_pack.zip"
    if archive.is_file():
        return archive
    source = fixture_root / "valid" / "minimal_pack"
    built = tmp_path / "valid" / "minimal_pack.zip"
    built.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(built, "w") as out:
        for path in sorted(source.rglob("*")):
            if path.is_file():
                out.write(path, "Tianxia_Content_Pack/" + path.relative_to(source).as_posix())
    return built


def test_resource_limit_fails_before_zip_decompression(fixture_root: Path, registry_path: Path,
                                                      tmp_path: Path) -> None:
    from tools.content_pack_validator import ValidationOptions

    result = validate_content_pack(
        _valid_pack_zip(fixture_root, tmp_path),
        ValidationOptions(
            primitive_registry=registry_path,
            maximum_uncompressed_bytes=10,
            maximum_single_file_bytes=10,
        ),
    )
    codes = {row.code for row in result.diagnostics}
    assert "ZIP_RESOURCE_LIMIT_BLOCKED" in codes
    assert result.verdict == "BLOCKED"
