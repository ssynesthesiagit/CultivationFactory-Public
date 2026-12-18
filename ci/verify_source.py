from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from common import (
    APP_ROOT,
    BASELINE_PATH,
    REPOSITORY_ROOT,
    sha256_file,
    utc_now,
    write_json,
)


def publication_source_files(
    repository_root: Path = REPOSITORY_ROOT,
    app_root: Path = APP_ROOT,
) -> dict[str, Path]:
    """Return tracked and non-ignored candidate files under ``APP``.

    Runtime caches, retained evidence, and other ignored local state are not
    publication inputs and must not make source verification depend on the
    current workstation. Non-ignored untracked files remain visible so a new
    source file cannot silently bypass the accepted inventory.
    """

    completed = subprocess.run(
        [
            "git",
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            app_root.relative_to(repository_root).as_posix(),
        ],
        cwd=repository_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "Git could not enumerate publication source files: "
            + completed.stderr.decode("utf-8", errors="replace").strip()
        )
    actual: dict[str, Path] = {}
    for raw in completed.stdout.split(b"\0"):
        if not raw:
            continue
        repository_relative = raw.decode("utf-8")
        path = repository_root / repository_relative
        if not path.is_file():
            continue
        relative = path.relative_to(app_root).as_posix()
        if relative in actual:
            raise RuntimeError(f"Git repeated publication source path: {relative}")
        actual[relative] = path
    return actual


def commit_inventory(repository_root: Path, app_root: Path) -> tuple[str, dict[str, str], int]:
    """Hash APP blobs from HEAD, independently of the index and working tree.

    Git's object database is the development checkout authority. Never generate
    expected hashes from the files being checked: that would accept corruption.
    """
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD^{commit}"], cwd=repository_root, text=True,
    ).strip()
    prefix = app_root.relative_to(repository_root).as_posix() + "/"
    tree = subprocess.check_output(
        ["git", "ls-tree", "-r", "-z", commit, "--", prefix], cwd=repository_root,
    )
    expected: dict[str, str] = {}
    total_bytes = 0
    with subprocess.Popen(
        ["git", "cat-file", "--batch"], cwd=repository_root,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as process:
        assert process.stdin is not None and process.stdout is not None
        try:
            for entry in tree.split(b"\0"):
                if not entry:
                    continue
                metadata, raw_path = entry.split(b"\t", 1)
                mode, kind, oid = metadata.split()
                if kind != b"blob" or mode not in (b"100644", b"100755"):
                    raise ValueError(f"Unsupported source entry: {raw_path!r} ({mode!r})")
                relative = raw_path.decode("utf-8")[len(prefix):]
                process.stdin.write(oid + b"\n")
                process.stdin.flush()
                header = process.stdout.readline().split()
                if len(header) != 3 or header[0] != oid or header[1] != b"blob":
                    raise RuntimeError(f"Cannot read committed source blob: {relative}")
                remaining = int(header[2])
                total_bytes += remaining
                digest = hashlib.sha256()
                while remaining:
                    block = process.stdout.read(min(remaining, 1024 * 1024))
                    if not block:
                        raise RuntimeError(f"Truncated source blob: {relative}")
                    digest.update(block)
                    remaining -= len(block)
                if process.stdout.read(1) != b"\n":
                    raise RuntimeError(f"Invalid source blob delimiter: {relative}")
                expected[relative] = digest.hexdigest()
        finally:
            process.stdin.close()
        if process.wait() != 0:
            raise RuntimeError("Git could not read committed source blobs")
    if not expected:
        raise ValueError("Committed APP source inventory is empty")
    return commit, expected, total_bytes


def verify() -> dict[str, Any]:
    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    reference_commit, expected, expected_bytes = commit_inventory(REPOSITORY_ROOT, APP_ROOT)
    inventory = "".join(f"{digest}  {path}\n" for path, digest in sorted(expected.items()))
    inventory_commitment = hashlib.sha256(inventory.encode("utf-8")).hexdigest()
    source = {
        "source_tree_commitment_sha256": inventory_commitment,
        "file_count": len(expected),
        "total_bytes": expected_bytes,
    }
    actual = publication_source_files()
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    mismatches = []
    total_bytes = 0
    for relative, path in sorted(actual.items()):
        total_bytes += path.stat().st_size
        if relative in expected:
            digest = sha256_file(path)
            if digest != expected[relative]:
                mismatches.append(
                    {"path": relative, "expected_sha256": expected[relative], "actual_sha256": digest}
                )
    checks = {
        "checksum_inventory_commitment": inventory_commitment
        == source["source_tree_commitment_sha256"],
        "file_count": len(actual) == int(source["file_count"]),
        "total_bytes": total_bytes == int(source["total_bytes"]),
        "no_missing_files": not missing,
        "no_extra_files": not extra,
        "all_file_hashes": not mismatches,
    }
    return {
        "schema": "Tianxia.CI1P1.SourceVerification.v1",
        "verified_at_utc": utc_now(),
        "status": "PASS" if all(checks.values()) else "PRODUCT_FAILURE",
        "repository_root": str(REPOSITORY_ROOT),
        "application_directory": "APP",
        "reference": "commit",
        "reference_commit": reference_commit,
        "source_tree_commitment_sha256": inventory_commitment,
        "catalog_registry_commitment_sha256": baseline["catalog"]["registry_commitment_sha256"],
        "file_count": len(actual),
        "total_bytes": total_bytes,
        "checks": checks,
        "missing": missing,
        "extra": extra,
        "hash_mismatches": mismatches,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = verify()
    write_json(args.output.resolve(), report)
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
