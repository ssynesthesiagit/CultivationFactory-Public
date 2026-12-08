"""CATDRIFT1: a code-shipped supplement pack's install identity comes from its records only.

``supplement_pack_identity`` is ``<declared>+<12 hex>``. The hex ignores the version label and
record hash each projection carries (they are rewritten under the identity), and nothing outside
the records (such as the whole Bible section store) feeds it. Synthetic projections only, so this
runs on public CI.
"""
import pytest

from catalog.service import _SEMVER, _exact_pack_version_matches, supplement_pack_identity


def _projection(**overrides):
    record = {
        "record_id": "tianxia.subpath.example",
        "pack_version": "1.0.0",
        "display_name": "Example Subpath",
        "source": {"path": "owner/example.json", "source_hash": "a" * 64},
        "record_hash": "b" * 64,
        "raw_record": {"canonical_id": "tianxia.subpath.example"},
    }
    record.update(overrides)
    return record


def test_identity_keeps_declared_version_and_is_valid_semver():
    identity = supplement_pack_identity("1.0.0", [_projection()])
    declared, digest = identity.split("+")
    assert declared == "1.0.0" and len(digest) == 12
    assert _SEMVER.fullmatch(identity)


def test_version_label_and_record_order_do_not_change_identity():
    other = _projection(record_id="tianxia.subpath.other", display_name="Other")
    before = supplement_pack_identity("1.0.0", [_projection(), other])
    relabelled = [other, _projection(pack_version="1.0.0+0123456789ab", record_hash="c" * 64)]
    assert supplement_pack_identity("1.0.0", relabelled) == before


def test_any_installed_content_change_changes_identity():
    before = supplement_pack_identity("1.0.0", [_projection()])
    assert supplement_pack_identity("1.0.0", [_projection(display_name="Edited Subpath")]) != before
    assert supplement_pack_identity("1.0.0", [_projection(source={"path": "owner/example.json", "source_hash": "d" * 64})]) != before


@pytest.mark.parametrize("version_range, matches", [
    ("==1.1.0", True),
    ("1.1.0", True),
    ("==1.1.0+0123456789ab", True),
    ("==1.1.0+ba9876543210", False),
    ("==1.0.0", False),
])
def test_pack_ranges_compare_the_declared_version_unless_they_name_an_identity(version_range, matches):
    assert _exact_pack_version_matches("1.1.0+0123456789ab", version_range) is matches
