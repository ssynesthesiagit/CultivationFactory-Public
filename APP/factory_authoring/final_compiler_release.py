"""Additive release of the rulebook-aligned final compiler (compiler v2).

The pinned HF05ZVK Factory tree is never modified: Command 5 and the compiler
selection authority keep using it unchanged.  The final-character materializer
instead runs a derived copy containing the repository compiler v2, its
shared Bible section reader, the shared Proficiency Bonus module with its
pinned Bible reader and the one Bible file that reader parses for it.
Base tree, v2 source and derived tree are each verified against fixed pins
before use.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

from app.core import FoundryError, sha256_json
from character_creation.release_descriptor import DESCRIPTOR, relative_path
_RELEASE = DESCRIPTOR.data["final_compiler"]

RELEASE_ID = _RELEASE["release_id"]
BASE_FACTORY_BUNDLE = _RELEASE["base_factory_bundle"]
BASE_FACTORY_DIR = _RELEASE["base_factory_dir"]
BASE_FACTORY_ROOT_SHA256 = _RELEASE["base_factory_root_sha256"]
COMPILER_RELATIVE_PATH = _RELEASE["compiler_relative_path"]
SOURCE_PATH = relative_path(DESCRIPTOR.trust.app_root, _RELEASE["source_path"])
# Fixed pins for the released v2 source and the derived dependency tree.
COMPILER_SHA256 = _RELEASE["compiler_sha256"]
FACTORY_ROOT_SHA256 = _RELEASE["factory_root_sha256"]


def _invalid(message: str, **details: object) -> FoundryError:
    return FoundryError("FINAL_COMPILER_RELEASE_INVALID", message, details=details or None, status_code=503)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(131072), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_sha256(root: Path) -> str:
    """Hash every regular dependency file by relative POSIX path (bytecode excluded)."""

    root = Path(root)
    files: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise _invalid("The compiler dependency tree contains a symlink.", path=str(path))
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            files[path.relative_to(root).as_posix()] = _file_sha256(path)
    return sha256_json(files)


def base_root(state_root: Path) -> Path:
    return Path(state_root) / "vendor" / "extracted" / BASE_FACTORY_BUNDLE / BASE_FACTORY_DIR


def release_root(state_root: Path) -> Path:
    return Path(state_root) / "vendor" / "releases" / RELEASE_ID / FACTORY_ROOT_SHA256 / BASE_FACTORY_DIR


def release_compiler(state_root: Path) -> Path:
    return release_root(state_root) / COMPILER_RELATIVE_PATH


def verified_source() -> Path:
    if SOURCE_PATH.is_symlink() or not SOURCE_PATH.is_file() or _file_sha256(SOURCE_PATH) != COMPILER_SHA256:
        raise _invalid("The repository compiler v2 source does not match its release pin.")
    return SOURCE_PATH


def ensure_release(state_root: Path) -> Path:
    """Publish (or re-verify) the derived v2 tree and return its compiler path."""

    source = verified_source()
    target = release_root(state_root)
    if target.exists():
        if target.is_symlink() or tree_sha256(target) != FACTORY_ROOT_SHA256:
            raise _invalid("The published compiler v2 tree does not match its release pin.", root=str(target))
        return target / COMPILER_RELATIVE_PATH
    base = base_root(state_root)
    if base.is_symlink() or not base.is_dir() or tree_sha256(base) != BASE_FACTORY_ROOT_SHA256:
        raise _invalid("The pinned base Factory tree is missing or changed.", root=str(base))
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".compiler-v2-", dir=target.parent))
    try:
        staged = staging / BASE_FACTORY_DIR
        shutil.copytree(base, staged, symlinks=False, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        compiler = staged / COMPILER_RELATIVE_PATH
        shutil.copyfile(source, compiler)
        shutil.copyfile(DESCRIPTOR.trust.app_root / "bible_sections.py", compiler.with_name("bible_sections.py"))
        # The compiler's Proficiency Bonus comes from proficiency_bonus.py,
        # which reads its table through subpath_excerpts.py from the pinned
        # Bible; carry both modules and that one Bible file (with its pin
        # list) in the derived tree so the pinned subprocess stays standalone.
        shutil.copyfile(
            DESCRIPTOR.trust.app_root / "proficiency_bonus.py",
            compiler.with_name("proficiency_bonus.py"),
        )
        shutil.copyfile(
            DESCRIPTOR.trust.app_root / "non_sphere_authority/subpath_excerpts.py",
            compiler.with_name("subpath_excerpts.py"),
        )
        for bible_rel in (Path("PIN.txt"), Path("01_cultivators_handbook/01_welcome_and_core_rules.md")):
            bible_target = staged / "authority/bible" / bible_rel
            bible_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DESCRIPTOR.trust.app_root / "authority/bible" / bible_rel, bible_target)
        if tree_sha256(staged) != FACTORY_ROOT_SHA256:
            raise _invalid("The derived compiler v2 tree does not match its release pin.")
        os.rename(staged, target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target / COMPILER_RELATIVE_PATH
