"""Read-only, source-content-keyed setup for repeated character compilation.

The authority is large, while an individual compiler consumes only a small
part of it. The entry is keyed by the file's stat (resolved path, mtime_ns,
size): content is re-read and hashed only when the stat changes, and JSON
parsing is reused when the digest is unchanged. One entry bounds retained data in each interpreter. No
cache files, mutable combat state, compiled bundles, or validation results are
shared between tests or workers.

The private containers remain dict/list instances for existing readers. They
reject normal mutation methods; deepcopy returns ordinary independent mutable
containers when a compiler needs to edit a selected record or effect tree.
They are a defensive internal convention, not a security boundary.
"""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from authority_records import Authority, boundary_read


def _read_only(*_args: Any, **_kwargs: Any) -> None:
    raise TypeError("Cached authority is read-only; deepcopy the records to edit them.")


class _FrozenDict(dict):
    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = __ior__ = _read_only

    def __copy__(self) -> dict:
        return dict(self)

    def __deepcopy__(self, memo: dict[int, Any]) -> dict:
        result: dict = {}
        memo[id(self)] = result
        result.update((copy.deepcopy(key, memo), copy.deepcopy(value, memo)) for key, value in self.items())
        return result


class _FrozenList(list):
    __setitem__ = __delitem__ = append = clear = extend = insert = pop = remove = reverse = sort = __iadd__ = __imul__ = _read_only

    def __copy__(self) -> list:
        return list(self)

    def __deepcopy__(self, memo: dict[int, Any]) -> list:
        result: list = []
        memo[id(self)] = result
        result.extend(copy.deepcopy(value, memo) for value in self)
        return result


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return _FrozenDict((key, _freeze(item)) for key, item in value.items())
    if isinstance(value, list):
        return _FrozenList(_freeze(item) for item in value)
    return value


class _AuthorityCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: tuple[str, int, int] | None = None
        self._source_sha256: str | None = None
        self._value: Any = None

    def read(self, path: Path) -> tuple[Any, str]:
        # path.stat() raises for a deleted file, so a missing file never uses an older snapshot.
        st = path.stat()
        key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
        with self._lock:
            if key == self._key:
                return self._value, self._source_sha256
            source = path.read_bytes()
            digest = hashlib.sha256(source).hexdigest()
            if digest != self._source_sha256:
                value = _freeze(json.loads(source))
                # A parse failure never publishes a partial or invalid entry.
                self._value = value
                self._source_sha256 = digest
            self._key = key
            return self._value, digest


_CACHE = _AuthorityCache()


def read_authority(path: Path) -> tuple[Any, str]:
    """Return read-only authority data and the SHA-256 of its current bytes."""
    return _CACHE.read(path)


def read_record_authority(path: Path) -> Authority:
    """Record-aware reader for compiler and typed-number consumers.

    Parsing/freshness still uses the identical content-keyed cache. Only this
    explicit boundary exempts the underlying IO from raw-reader tracing.
    """
    with boundary_read():
        value, digest = _CACHE.read(path)
    return Authority(value, digest)
