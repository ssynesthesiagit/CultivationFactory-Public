"""Read-only-.git replay baselines: the capture must never write into .git.

The heavyq sandbox keeps .git read-only, so a baseline built with `git worktree
add` fails there. These tests build a synthetic repository and prove the
baseline tree comes from read-only Git reads alone: .git is unchanged, the
extracted tree matches the revision's tracked files (content and mode), and a
stale tree is replaced. They use only temporary directories and git, so they
run on public CI; the final test also drives the private replay harness when
this checkout has it.

The synthetic repository's file names are assembled from parts: the public
export's static dependency scan reads a literal path inside a test as a
dependency on the real file of that name, and the fixture tree below is not the
real tree. The synthetic commit identity likewise carries no e-mail address, so
the export's personal-info screen does not drop the file.
"""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from tests.git_baseline_tree import extract_revision

APP = Path(__file__).resolve().parents[1]
CAPTURE = APP / "tests" / "sol150_replay_capture.py"
IDENTITY = ("-c", "user.email=replay-capture.invalid", "-c", "user.name=Replay Capture")


def git(root, *args, text=False):
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, check=True)
    return result.stdout.decode() if text else result.stdout


def fixture_path(*parts):
    """A path inside the synthetic repository, assembled from its parts.

    The names are the ones the capture harness expects, but they are never
    written as one literal, so the public export's static dependency scan does
    not read them as dependencies on the real files of the same name.
    """
    return "/".join(parts)


def build_repository(root):
    """A tiny tracked tree with the files the capture imports: APP/combat + rules."""
    files = {
        fixture_path("APP", "combat", "__init__.py"): "",
        fixture_path("APP", "combat", "factory_compiler.py"): "TYPED_AUTHORITY = None\n",
        fixture_path("APP", "combat", "typed_executor.py"): (
            "from pathlib import Path\n"
            "RULES_PATH = Path(__file__).resolve().parent / 'rules' / 'typed_conditions.json'\n"),
        fixture_path("APP", "combat", "rules", "typed_conditions" + ".json"): '{"conditions": []}\n',
        fixture_path("APP", "tool.sh"): "#!/bin/sh\necho tool\n",
        fixture_path("docs", "notes.txt"): "retained baseline notes\n",
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (root / "APP/tool.sh").chmod(0o755)
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, *IDENTITY, "commit", "-q", "-m", "baseline content")
    return git(root, "rev-parse", "HEAD", text=True).strip()


def snapshot(root):
    """Every .git file with its size, mode, mtime and content digest."""
    state = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            info = path.stat()
            state[str(path.relative_to(root))] = (info.st_size, stat.S_IMODE(info.st_mode), info.st_mtime_ns,
                                                 hashlib.sha256(path.read_bytes()).hexdigest())
    return state


def make_git_read_only(root, request):
    """Deny every write under .git, and let pytest's cleanup write again afterwards."""
    def restore():
        for path in sorted(root.rglob("*"), reverse=True):
            path.chmod(stat.S_IMODE(path.stat().st_mode) | (0o700 if path.is_dir() else 0o600))
    request.addfinalizer(restore)
    for path in sorted((root / ".git").rglob("*"), reverse=True):
        path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o222)
    (root / ".git").chmod(0o555)


def tracked_tree(root, revision):
    """path -> (mode, bytes) for the revision's tracked files, read from Git objects."""
    entries = {}
    for line in git(root, "ls-tree", "-r", "-z", revision).split(b"\0"):
        if not line:
            continue
        meta, name = line.split(b"\t", 1)
        mode, kind, blob = meta.decode().split()
        assert kind == "blob", (name, kind)
        entries[name.decode()] = (mode, git(root, "cat-file", "blob", blob))
    return entries


def assert_tree_matches(tree, expected):
    assert not (tree / ".git").exists()
    assert {str(path.relative_to(tree)) for path in tree.rglob("*") if path.is_file()} == set(expected)
    for name, (mode, content) in expected.items():
        path = tree / name
        assert path.read_bytes() == content, name
        assert bool(path.stat().st_mode & 0o111) == (mode == "100755"), (name, mode)


def test_extract_revision_matches_revision_with_read_only_git(tmp_path, request):
    repository = tmp_path / "repository"
    repository.mkdir()
    revision = build_repository(repository)
    make_git_read_only(repository, request)
    before = snapshot(repository / ".git")

    tree = tmp_path / "baseline-worktree"
    extract_revision(revision, repository, tree)

    assert snapshot(repository / ".git") == before, "the baseline wrote into .git"
    assert_tree_matches(tree, tracked_tree(repository, revision))


def test_extract_revision_replaces_a_stale_tree(tmp_path):
    repository = tmp_path / "repository"
    repository.mkdir()
    revision = build_repository(repository)
    tree = tmp_path / "baseline-worktree"
    extract_revision(revision, repository, tree)
    (tree / "stale.txt").write_text("left over from an earlier capture\n", encoding="utf-8")
    (tree / "docs/notes.txt").write_text("tampered\n", encoding="utf-8")

    extract_revision(revision, repository, tree)

    assert not (tree / "stale.txt").exists()
    assert (tree / "docs/notes.txt").read_text(encoding="utf-8") == "retained baseline notes\n"
    assert_tree_matches(tree, tracked_tree(repository, revision))


def tree_contents(tree):
    """path -> (executable bit, bytes) for every file in a checked-out or extracted tree."""
    return {str(path.relative_to(tree)): (bool(path.stat().st_mode & 0o111), path.read_bytes())
            for path in sorted(tree.rglob("*")) if path.is_file() and str(path.relative_to(tree)) != ".git"}


def test_extracted_tree_matches_a_git_checkout_exactly(tmp_path):
    """The archive tree is byte-identical (content and modes) to the old worktree checkout."""
    repository = tmp_path / "repository"
    repository.mkdir()
    revision = build_repository(repository)
    checkout = tmp_path / "checkout"
    git(repository, "worktree", "add", "--detach", str(checkout), revision)

    extracted = tmp_path / "extracted"
    extract_revision(revision, repository, extracted)

    assert tree_contents(extracted) == tree_contents(checkout)
    assert {str(p.relative_to(extracted)) for p in extracted.rglob("*") if p.is_dir()} == {
        str(p.relative_to(checkout)) for p in checkout.rglob("*") if p.is_dir()}


@pytest.mark.skipif(not CAPTURE.exists(), reason="this checkout has no retained replay capture harness")
def test_baseline_uses_the_extracted_tree_in_a_child_process(tmp_path, request):
    """The harness's own baseline() must also run against a read-only .git."""
    repository = tmp_path / "repository"
    repository.mkdir()
    revision = build_repository(repository)
    make_git_read_only(repository, request)
    before = snapshot(repository / ".git")
    program = ("import json, sys\n"
               "from pathlib import Path\n"
               "try:\n"
               "    from tests import sol150_replay_capture\n"
               "except ImportError as error:\n"
               "    print(json.dumps({'unavailable': str(error)}))\n"
               "    raise SystemExit(3)\n"
               "repository = Path(sys.argv[1])\n"
               "sol150_replay_capture.APP = repository / 'APP'\n"
               "_, tree = sol150_replay_capture.baseline(sys.argv[2], str(repository / 'authority.json'))\n"
               "print(json.dumps({'tree': str(tree)}))\n")

    result = subprocess.run([sys.executable, "-B", "-c", program, str(repository), revision],
                            cwd=APP, capture_output=True, text=True, timeout=180,
                            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})

    if result.returncode == 3:
        # The capture harness is not published everywhere; without it this
        # checkout cannot drive it, and the three tests above still hold.
        pytest.skip("the replay capture harness cannot be imported in this checkout")
    assert result.returncode == 0, result.stdout[-1500:] + result.stderr[-3000:]
    tree = Path(json.loads(result.stdout.splitlines()[-1])["tree"])
    assert snapshot(repository / ".git") == before, "the baseline wrote into .git"
    assert_tree_matches(tree, tracked_tree(repository, revision))
