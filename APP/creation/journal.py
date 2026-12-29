"""The journal on the character sheet: what the character knows of the Dao, what stands open to it and what does not, and what it saw in its last fight on the board.

What the others used in that fight is written down by itself, and one thing of it can be worked out by thinking back, as hard as in the Story (story/journal.py).
"""
from __future__ import annotations

from collections import defaultdict
import re
from typing import Any

from fastapi import APIRouter, Body

from combat import aspect_versions, table_advance
from combat.gate5_service import FACTORY_ACTOR_PREFIX
from combat.journal_feed import journal_since
from factory_authoring import path_access
from path_keys import sheet_key
from rule_files import rule_json
from story import arts, journal, manuals

from .ways import CLOSED, HOW

USED = re.compile(r"action:typed\.\w+\.")  # stands before an art in the log of a fight


def _watch(leveling: Any, project_id: str, mine: set[str]) -> None:
    """Write down what the others used in the last finished fight. A character of the Story does that there."""
    state, combat, me = leveling.creation.state, leveling.table.combat, FACTORY_ACTOR_PREFIX + project_id
    match = next((row["match_id"] for row in combat.list_matches() if row["status"] == "COMPLETE" and me in (row["participant_control_modes"] or ())), "")
    if match == leveling.ways.fight(project_id)["match"] or state.living_in_story(project_id):
        return
    used, seen, records = defaultdict(set), {}, rule_json(arts.RECORD)["mechanics"]
    for event in journal_since(combat._match_dir(match), 0)[0]:
        used[str(event["actor_id"])].add(USED.sub("", event["source_definition_id"] or ""))
    for actor in used.keys() - {me}:
        other = actor.removeprefix(FACTORY_ACTOR_PREFIX)
        if state.character_sheets.path(other).is_file():  # beasts have none, and somebody may have been deleted since
            sheet = combat._factory_owner_sheet(other)
            have = table_advance.known(sheet)
            keys = journal.shown([{"key": key, "aspect": records[key].get("aspect_id")} for key in used[actor] if key in records], aspect_versions.held(have["talents"]))
            seen |= {key: {"who": sheet["identity"]["display_name"], "level": have["cl"]} for key in keys if key not in mine}
    for key in seen.keys() - leveling.ways.of(project_id).keys():
        leveling.ways.write(project_id, key, "witnessed", seen[key]["who"])
    leveling.ways.fought(project_id, match, seen)


def look(leveling: Any, project_id: str) -> dict[str, Any]:
    """The journal on the character sheet: the Aspects it knows, with the arts that its level has opened, and what else it has come across."""
    now, menus = leveling.stand(project_id), leveling.creation.rules().menus
    have = {**table_advance.known(now["sheet"]), "taught": now["taught"]}
    mine = {*have["aspects"], *have["talents"]}
    _watch(leveling, project_id, mine | now["ways"])
    versions = {row["id"]: {**row, "aspect": aspect_id} for aspect_id, rows in menus.versions.items() for row in rows}
    held = {row["aspect_id"]: versions[key] for key, row in aspect_versions.held(have["talents"]).items()}
    aspects = {row["id"]: row for row in menus.aspects}

    def waits(key: str) -> str:
        """Why it cannot be learned now."""
        if key in aspects:
            return " ".join(table_advance.aspect_status(key, have)["reasons"])
        if key in versions:
            return (aspect_versions.refused(key, have["talents"]) or "") if versions[key]["aspect"] in have["aspects"] else f"First comes the Aspect itself, {versions[key]['group']}."
        return f"It asks for level {least}." if (least := menus.talents[key]["minimum"]) > have["cl"] else ""

    def opened(aspect_id: str) -> list[str]:
        rows = [menus.talents[key] for key in menus.talents_of.get(aspect_id, ()) if key not in have["talents"]]
        return [row["option"]["name"] for row in rows if row["open"] and table_advance.talent_status(row["record"], have)["legal"] and not path_access.blocked(row["option"]["id"], have["paths"], owned_ids=have["talents"], learned=have["aspects"])]

    of = lambda key: versions.get(key) or (menus.talents[key]["option"] if key in menus.talents else {**aspects[key], "group": ""})
    met = [{"id": key, "name": menus.names[key], "kind": "version" if key in versions else "art" if key in menus.talents else "aspect", "of": of(key)["group"], "line": of(key)["line"], **row, "waits": waits(key)}
           for key, row in leveling.ways.of(project_id).items() if key not in mine]
    fight = [{"id": key, "name": menus.names[key], "of": of(key)["group"], "line": of(key)["line"], "who": row["who"], "dc": journal.hard(key, row["level"])} for key, row in leveling.ways.fight(project_id)["of"].items()]
    return {"known": [{"id": key, "name": aspects[key]["name"], "line": aspects[key]["line"], "version": held.get(key), "open": opened(key)} for key in sorted(have["aspects"], key=lambda key: aspects[key]["name"])],
            "met": met, "how": HOW, "closed": [*CLOSED], "fight": fight, "roll": _roll(now, have), "all": [{"id": key, "name": row["name"], "known": key in have["aspects"]} for key, row in aspects.items()]}


def _roll(now: dict[str, Any], have: dict[str, Any]) -> str:
    """The Cultivation Check with which it thinks back on a fight."""
    bonus = have["pb"] + (table_advance.current_scores(now["sheet"])[sheet_key(now["sheet"])] - 10) // 2
    return f"1d20{bonus:+}{' advantage' * any(row['name'] == journal.SHARPER for row in now['saved']['insights'])}"


def routes(leveling: Any) -> APIRouter:
    router = APIRouter(prefix="/api/tabletop/characters/{project_id}/advancement/ways", tags=["leveling"])

    @router.post("/look")
    def seen(project_id: str) -> dict[str, Any]:
        return look(leveling, project_id)

    @router.post("/aspect")
    def aspect(id: str = Body(..., embed=True)) -> dict[str, Any]:
        """All of one Aspect that can be written down."""
        menus = leveling.creation.rules().menus
        return {"versions": [{"id": row["id"], "name": row["name"]} for row in menus.versions.get(id, ())], "arts": [{"id": key, "name": menus.talents[key]["option"]["name"]} for key in menus.talents_of.get(id, ())]}

    @router.post("/write")
    def write(project_id: str, id: str = Body(...), how: str = Body(...), source: str = Body("")) -> dict[str, Any]:
        leveling.ways.write(project_id, id, how, source)
        return look(leveling, project_id)

    @router.post("/strike")
    def strike(project_id: str, id: str = Body(..., embed=True)) -> dict[str, Any]:
        leveling.ways.strike(project_id, id)
        return look(leveling, project_id)

    @router.post("/ponder")
    def ponder(project_id: str, id: str = Body(...), passed: bool = Body(...)) -> dict[str, Any]:
        """One thing out of the last fight, and there is one try for each fight. The dice fall on the sheet."""
        now, ways = leveling.stand(project_id), leveling.ways
        have, fight = table_advance.known(now["sheet"]), ways.fight(project_id)
        for key in journal.with_it(id, {*have["aspects"], *have["talents"]} | now["ways"]) if passed else ():
            ways.write(project_id, key, "seen", fight["of"][id]["who"])
        ways.fought(project_id, fight["match"], {})
        return look(leveling, project_id)

    return router
