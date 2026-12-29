"""The pick-one versions of the Aspects (the Bible's Optional Cultivation Variants): something given up for something gained, at
most one for each Aspect. A character holds one like a talent of the Aspect; its row in the typed authority says which talents it
closes (``never``), which base arts it takes away (``without``), which talents it brings (``gives``: the player picks among them) and
which abilities come with it, each from a Cultivation Level on (``brings``). ``never``, ``without`` and ``brings`` may also name
one part of a talent or an art (``x#part``)."""
from __future__ import annotations

from typing import Any, Iterable

from rule_files import rule_json

from .factory_compiler import TYPED_AUTHORITY


def held(talents: Iterable[str]) -> dict[str, dict[str, Any]]:
    """The versions among these talents."""
    mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
    return {key: mechanics[key] for key in talents if key.startswith("version.")}


def every() -> dict[str, dict[str, Any]]:
    return held(rule_json(TYPED_AUTHORITY)["mechanics"])


def given_up(talents: Iterable[str]) -> set[str]:
    """The base arts that the versions among these talents take away."""
    return {key for row in held(talents).values() for key in row["version"].get("without", ())}


def closed(talent_id: str, talents: Iterable[str]) -> str | None:
    """The name of the version among these talents that closes this one."""
    for row in held(talents).values():
        if talent_id in row["version"].get("never", ()):
            return row["name"]
        for gift in row["version"].get("gives", ()):
            if gift.get("exclusive") and talent_id in gift["of"] and set(gift["of"]).intersection(talents):
                return row["name"]
    return None


def refused(version_id: str, talents: Iterable[str]) -> str | None:
    """Why somebody with these talents cannot follow this version."""
    mechanics = rule_json(TYPED_AUTHORITY)["mechanics"]
    version = mechanics[version_id]
    other = next((row["name"] for row in held(talents).values() if row["aspect_id"] == version["aspect_id"]), None)
    if other:
        return f"You follow {other}. Each Aspect has one version at most."
    for gift in version["version"].get("gives", ()):
        if gift.get("exclusive") and set(gift["of"]).intersection(talents):
            return "Choose this version before learning its signature talent."
    lost = [mechanics[key]["name"] for key in version["version"].get("never", ()) if key in talents]
    return f"You know {' and '.join(lost)}, which it closes." if lost else None
