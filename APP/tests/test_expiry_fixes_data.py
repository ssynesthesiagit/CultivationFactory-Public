"""Printed durations and expiry during combat."""
import copy
import json
import re
from functools import lru_cache
from pathlib import Path

import pytest

from combat import typed_executor
from combat.factory_compiler import TYPED_AUTHORITY, compile_character
from tests.generic_reactions_support import FOE
from combat.gate2_runtime_models import ActionIntent
from non_aspect_authority import subpath_excerpts as sx
from tests.auto_support import ME, _engine
from tests.test_zones import SHEET

SRC, HOLDER, START = "until_end_of_your_next_turn", "until_end_of_next_turn", "until_start_of_next_turn"


@lru_cache(maxsize=None)
def _mechanics() -> dict:
    return json.loads(TYPED_AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


FAILS = 30  # the foe's saving throw (a d20 and a small modifier) against this DC never succeeds


@lru_cache(maxsize=None)
def _compiled(aspect: str, talent: str) -> dict:
    stats = {**SHEET["ability_scores_and_statistics"], "technique_save_dc": FAILS}
    return compile_character({**SHEET, "equipment": [], "ability_scores_and_statistics": stats,
                              "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": [talent]}}, actor_id=ME)


def _cast(aspect: str, talent: str, name: str, foe_save_bonus: int | None = None):
    engine = _engine(copy.deepcopy(_compiled(aspect, talent)), foe_at=(4, 6))
    if foe_save_bonus is not None:  # a talent whose DC is not technique_save_dc (Wrestling Save DC: 8 + Strength + Proficiency Bonus)
        engine.state.actors[FOE].saving_throws.update({ability: foe_save_bonus for ability in ("STR", "DEX", "CON", "INT", "WIS", "CHA")})
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    engine.execute_intent(ActionIntent(intent_id="cast", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
    return engine


def _held(foe) -> dict:
    """What the foe carries, by name, with the expiry each has."""
    held = {c.condition_id.removeprefix("condition:typed."): c.expires_on for c in foe.conditions.values()}
    held.update({m.target_field: m.expires_on for m in foe.modifiers.values() if m.expires_on})
    return held


def test_the_hold_heaven_could_not_escape_grapples_and_restrains_for_one_minute():
    engine = _cast("tianxia.aspect.wrestling", "TAL_WRESTLING_THE_HOLD_HEAVEN_COULD_NOT_ESCAPE", "The Hold Heaven Could Not Escape",
                   foe_save_bonus=-40)
    held = _held(engine.state.actors[FOE])
    assert held["grappled"] == held["restrained"] == "START_OF_SLOT_AT:11:1"  # ten rounds after round 1


# ------------------------------------------------------------------ Bible duration headers (COVMAP2D)
# Moved here from tests/test_expiry_clock.py in the COVMAP2DRB1 merge: main deleted that file (SDCUT5),
# and this table-driven expiry-data file is the existing home for checks that typed rows state the expiry
# their printed words do. The one change is reading mechanics through _mechanics() above.
_DURATION_HEADER = re.compile(r"\*\*Duration:\*\*\s*([^\n|]+)|\*\*(Conc up to[^\n*]*)\*\*")


def _known_duration_kinds() -> set[str]:
    """The engine's duration table, read from its single definition (``typed_executor.rules()``)."""
    table = typed_executor.rules()
    rounds = table.get("duration_rounds") or {}
    return (
        set(table.get("durations") or {})
        | set(table.get("duration_turns") or {})
        | {"scene"}  # lasts the whole fight (factory_compiler)
        | {kind for kind, per_unit in rounds.items() if type(per_unit) is int}
        | set(rounds.get("lasts_the_fight") or ())
    )


def _resolve_bible(mid: str, source: dict) -> str:
    """The pinned Bible text a typed row resolves to, by its source path and line.

    The matcher also slices printed bullets with no Cultivation Level (core
    rules, base abilities) and their prose lines, so a line that is no heading
    resolves to the block the matcher slices there.
    """
    rel = str(source.get("path") or "").removeprefix("authority/bible/")
    line = source.get("line")
    try:
        return sx.bible_section_at_line(rel, line).text
    except ValueError:
        return sx.bible_index(sx.BIBLE_ROOT).slice_entry_block(rel, line)[2]


def test_every_bible_duration_header_types_to_a_known_duration_kind():
    """COVMAP2D: every mechanic resolved to the pinned Bible whose entry prints a ``**Duration:**`` or
    ``**Conc up to ...**`` header types its duration with a kind the engine's duration table knows, so the
    printed length is the length the table counts. An unknown kind is collected and reported with its
    printed header, never skipped or weakened."""
    if not (sx.APP / "authority/bible/PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")
    mechanics = _mechanics()
    known = _known_duration_kinds()
    checked = 0
    unknown = []
    for mid, row in sorted(mechanics.items()):
        source = row.get("source") or {}
        if not str(source.get("path") or "").startswith("authority/bible/"):
            continue
        header = _DURATION_HEADER.search(_resolve_bible(mid, source))
        if not header:
            continue
        checked += 1
        printed = (header.group(1) or header.group(2)).strip().strip("*").strip()
        duration = row.get("duration")
        if duration is None:
            continue  # its parts or effects carry it
        kind = duration.get("kind") if isinstance(duration, dict) else duration
        if kind not in known:
            unknown.append(f"{mid}: printed {printed!r}, typed kind {kind!r}")
    assert checked, "no Bible-resolved mechanic printed a Duration header"
    assert not unknown, f"{len(unknown)} typed duration kinds outside the engine table:\n" + "\n".join(unknown)
