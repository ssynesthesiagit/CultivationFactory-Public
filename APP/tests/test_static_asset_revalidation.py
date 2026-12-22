"""Conditional reads validate the actual stamped deployment bytes."""

import pytest

from app.static_build import BUILD_HEADER, StaticBuild


@pytest.fixture
def assets(tmp_path):
    folder = tmp_path / "static/tabletop"
    folder.mkdir(parents=True)
    (folder / "tabletop.html").write_text('<script src="/static/tabletop/main.js"></script>')
    (folder / "main.js").write_text('import "./child.js"; const value = "first";\n')
    (folder / "child.js").write_text('export const value = 1;\n')
    return tmp_path, StaticBuild(tmp_path, nonce="fixed-test-build")


@pytest.mark.parametrize("form", ["weak", "strong", "list", "star"])
def test_matching_validator_reuses_stamped_bytes(assets, form):
    _, build = assets
    initial = build.response_for("/static/tabletop/main.js")
    assert initial.status_code == 200
    assert f"?v={build.build}".encode() in initial.body
    etag = initial.headers["etag"]
    condition = {"weak": etag, "strong": etag.removeprefix("W/"),
                 "list": f'"unrelated,opaque", {etag}', "star": "*"}[form]
    cached = build.response_for("/static/tabletop/main.js", if_none_match=condition)
    assert cached.status_code == 304
    assert cached.body == b""
    assert "content-length" not in cached.headers
    for key in ("etag", "cache-control", "vary", BUILD_HEADER):
        assert cached.headers[key] == initial.headers[key]


def test_new_process_build_invalidates_prior_validator(assets):
    root, old_build = assets
    prior = old_build.response_for("/tabletop")
    new_build = StaticBuild(root, nonce="different-process")
    current = new_build.response_for("/tabletop", if_none_match=prior.headers["etag"])
    assert current.status_code == 200
    assert current.headers["etag"] != prior.headers["etag"]
    assert f"?v={new_build.build}".encode() in current.body
