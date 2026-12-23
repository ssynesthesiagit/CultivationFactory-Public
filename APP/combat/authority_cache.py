"""Read-only, once-per-process setup for repeated character compilation.

The private containers remain dict/list instances for existing readers. They
reject normal mutation methods; deepcopy and pickle return ordinary independent mutable
containers when a compiler needs to edit a selected record or effect tree.
They are a defensive internal convention, not a security boundary.
"""

from __future__ import annotations

import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any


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

    def __reduce_ex__(self, _protocol: int) -> tuple:
        return dict, (), None, None, iter(self.items())


class _FrozenList(list):
    __setitem__ = __delitem__ = append = clear = extend = insert = pop = remove = reverse = sort = __iadd__ = __imul__ = _read_only

    def __copy__(self) -> list:
        return list(self)

    def __deepcopy__(self, memo: dict[int, Any]) -> list:
        result: list = []
        memo[id(self)] = result
        result.extend(copy.deepcopy(value, memo) for value in self)
        return result

    def __reduce_ex__(self, _protocol: int) -> tuple:
        return list, (), None, iter(self)


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return _FrozenDict((key, _freeze(item)) for key, item in value.items())
    if isinstance(value, list):
        return _FrozenList(_freeze(item) for item in value)
    return value


@lru_cache(maxsize=2)
def read_authority(path: Path) -> tuple[Any, str]:
    """Read-only authority data and the SHA-256 of its bytes, read once per process."""
    source = path.read_bytes()
    return _freeze(json.loads(source)), hashlib.sha256(source).hexdigest()
