"""Publish the repository final compiler (compiler v2) tree.

The final-character materializer runs compiler v2 as a standalone
subprocess, so ``ensure_release`` copies v2, its sibling validators, its
shared Bible section reader, the shared Proficiency Bonus module with its
pinned Bible reader and the one Bible file that reader parses into a plain
derived tree under the state root. Everything comes from repository files;
no Factory bundle is read and no hash pin gates the copy.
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
BASE_FACTORY_DIR = _RELEASE["base_factory_dir"]
COMPILER_RELATIVE_PATH = _RELEASE["compiler_relative_path"]
SOURCE_PATH = relative_path(DESCRIPTOR.trust.app_root, _RELEASE["source_path"])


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


def release_root(state_root: Path) -> Path:
    return Path(state_root) / "vendor" / "releases" / RELEASE_ID / BASE_FACTORY_DIR


def release_compiler(state_root: Path) -> Path:
    return release_root(state_root) / COMPILER_RELATIVE_PATH


def ensure_release(state_root: Path) -> Path:
    """Publish the derived v2 tree from repository files and return its compiler path."""

    target = release_root(state_root)
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".compiler-v2-", dir=target.parent))
    try:
        staged = staging / BASE_FACTORY_DIR
        compiler = staged / COMPILER_RELATIVE_PATH
        compiler.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE_PATH, compiler)
        validators_target = compiler.parent / "validators"
        validators_target.mkdir(parents=True, exist_ok=True)
        for validator in sorted((SOURCE_PATH.parent / "validators").glob("*.py")):
            shutil.copyfile(validator, validators_target / validator.name)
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
            DESCRIPTOR.trust.app_root / "non_aspect_authority/subpath_excerpts.py",
            compiler.with_name("subpath_excerpts.py"),
        )
        for bible_rel in (Path("PIN.txt"), Path("01_cultivators_handbook/01_welcome_and_core_rules.md")):
            bible_target = staged / "authority/bible" / bible_rel
            bible_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(DESCRIPTOR.trust.app_root / "authority/bible" / bible_rel, bible_target)
        if target.exists():
            shutil.rmtree(target)
        os.rename(staged, target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target / COMPILER_RELATIVE_PATH
