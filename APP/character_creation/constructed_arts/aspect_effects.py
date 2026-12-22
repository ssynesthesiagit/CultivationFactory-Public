"""Authority-bound base Aspect Effects shared by creation-time and table forging.

These use the same stable mechanic IDs as combat, with published text and source
hashes from the typed authority. Knowing an Aspect grants its base abilities.
"""
from typing import Any, Iterable


def _typed_row(effect_id: str, mechanic: dict[str, Any], printed: dict[str, str]) -> dict[str, Any] | None:
    binding = mechanic.get("source") or {}
    source_hash = binding.get("text_sha256") or binding.get("file_sha256")
    if not binding.get("path") or not source_hash:
        return None
    return {
        "talent_id": effect_id, "aspect_id": mechanic["aspect_id"],
        "display_name": mechanic.get("name") or effect_id,
        "record_hash": source_hash,
        "source": {"source_id": "typed_mechanics_authority", "path": binding["path"],
                   "source_hash": source_hash},
        "published_text": printed.get(effect_id, ""),
    }


def base_effect_rows(aspect_ids: Iterable[str], mechanics: dict[str, Any],
                     printed: dict[str, str]) -> list[dict[str, Any]]:
    known = set(aspect_ids)
    rows = []
    for effect_id, mechanic in sorted(mechanics.items()):
        if (mechanic.get("kind") != "base_ability" or mechanic.get("aspect_id") not in known
                or not mechanic.get("effects")):
            continue
        if (row := _typed_row(effect_id, mechanic, printed)) is not None:
            rows.append(row)
    return rows


def part_rows(row: dict[str, Any], mechanics: dict[str, Any], printed: dict[str, str]) -> list[dict[str, Any]]:
    """A talent printed as several abilities supplies each ability's effect under that ability's own id."""
    return [_typed_row(part, {**mechanics[part], "aspect_id": row["aspect_id"]}, printed)
            for part in mechanics[row["talent_id"]]["split_into"]]


def known_forging_talent_ids(
    talent_ids: Iterable[str], aspect_ids: Iterable[str],
    mechanics: dict[str, Any], printed: dict[str, str],
) -> set[str]:
    """Return exactly the learned talents and Aspect-granted base effects known now.

    Creation-time proposal and causal Stage 2 compilation share this rule so
    a generated technique cannot select a source the compiler rejects.
    """
    return {part for talent in talent_ids for part in (mechanics.get(talent) or {}).get("split_into") or [talent]} | {
        row["talent_id"] for row in base_effect_rows(aspect_ids, mechanics, printed)
    }
