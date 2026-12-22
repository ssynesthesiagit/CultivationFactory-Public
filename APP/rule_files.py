"""The game's own rule and text files, each read once per process.

They ship with the program and change only with a new version, which restarts it, so nothing looks at the
disk again after the first read. The path is the cache key: a test points a reader at its own file. The
documents are shared by every reader; copy one before editing it.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any


@lru_cache(maxsize=None)
def rule_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
