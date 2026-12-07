"""Published Bible sections shared by character construction and the final compiler."""
from functools import cache
import json
from pathlib import Path
import re


STORE_PATH = Path(__file__).resolve().parent / "combat/rules/bible_sections.json"


@cache
def section_store(store_path: Path) -> dict:
    """Load the generated section index once in this process."""
    return json.loads(store_path.read_bytes())


def anchored_section(path: str, anchor: str, store_path: Path) -> dict | None:
    """Look up the starting line in a packet's printed source anchor."""
    match = re.search(r"(?:^|:)lines?:([1-9]\d*)(?:-[1-9]\d*)?(?=:|$)", anchor) if isinstance(anchor, str) else None
    return section_store(store_path).get(path, {}).get(match[1]) if match else None
