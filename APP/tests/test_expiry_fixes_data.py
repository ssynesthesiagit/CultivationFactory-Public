"""Expiry review (fix/expiry-clock).  ~30 rows typed with the bare ``until_end_of_turn`` -- which the engine can only read as a
guess ("this turn" for a buff on the user's side, "the affected creature's next turn" for a foe) -- were read against the printed
words and given the expiry those words state: "until the end of *your* next turn" (the user's turn: END_OF_SOURCE_TURN_AT),
"its next turn" (the affected creature's), "the start of your next turn", or "the rest of the turn" (END_OF_CURRENT_TURN).  The
rows live in authority/typed_mechanics/reviewed_final.d/expiry_fixes.json (a few in the files that already reviewed the same
talent); the builder skips an override whose printed text has changed since, so the first tests here guard against a silently
dropped fix, and the rest cast two of the talents for real."""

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
from combat.on_hit_data import seal_on_hit
from non_aspect_authority import subpath_excerpts as sx
from tests.auto_support import ME, _engine
from tests.test_zones import SHEET
from tools.build_typed_mechanics_authority import drop_source_pointers

APP = Path(__file__).resolve().parents[1]
OVERRIDES = APP / "authority/typed_mechanics/reviewed_final.d"
FIXES = OVERRIDES / "expiry_fixes.json"

SRC, HOLDER, START = "until_end_of_your_next_turn", "until_end_of_next_turn", "until_start_of_next_turn"


@lru_cache(maxsize=None)
def _mechanics() -> dict:
    return json.loads(TYPED_AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


def _without_derived(value, expected=None):
    """Ignore fields derived by the builder, not supplied by an expiry override.

    Movement directions, sealed trigger events/qualifiers and recipient seals are
    added after reviewed overrides and checked by their own source-binding tests.
    """
    if isinstance(value, dict):
        expected = expected if isinstance(expected, dict) else {}
        return {key: _without_derived(item, expected.get(key)) for key, item in value.items()
                if key != "direction" and (key not in {"trigger_events", "trigger_qualifiers", "printed_recipient_seal"} or key in expected)}
    if isinstance(value, list):
        expected = expected if isinstance(expected, list) else []
        return [_without_derived(item, expected[i] if i < len(expected) else None) for i, item in enumerate(value)]
    return value


def test_every_expiry_override_reached_the_built_authority():
    """The builder skips a reviewed override whose source text has changed (or whose key is gone) with only a warning on stderr,
    and the built file is what runs: each field the override supplies must be, whole, in the authority."""
    doc = json.loads(FIXES.read_text(encoding="utf-8"))
    assert doc["mechanics"]
    for key, override in doc["mechanics"].items():
        for field, value in override.items():
            field = "coverage" if field == "automation_coverage" else field  # the built schema's name for it
            if field in ("text_sha256", "reviewed_by"):
                continue
            if value is None:  # a full-record review (sw-spirit_companions: Sword Drawing Stance) states the nulls; the builder drops the field
                assert field not in _mechanics()[key], f"{key}.{field} is null in the override but was built in"
                continue
            # The builder seals even nested extra_damage after applying the override.
            expected = copy.deepcopy(value)
            seal_on_hit({"reviewed": expected})
            drop_source_pointers(expected)
            assert _without_derived(_mechanics()[key][field], expected) == _without_derived(expected, expected), f"{key}.{field} was not built in (rebuild, or the printed text changed)"
        assert _mechanics()[key]["typing_status"] == "reviewed_final"

    # Missing generated seals and mismatched reviewed seals must still be detected.
    built = {"type": "extra_damage", "on_hit_bonus": None}
    assert _without_derived({"type": "extra_damage"}, built) != built
    reviewed = {"type": "extra_damage", "on_hit_bonus": {"trigger": "hit"}}
    assert _without_derived(built, reviewed) != reviewed


# ---- three of the talents, cast for real ------------------------------------------------------------------------------------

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
    rules, base abilities) and their prose lines, so resolution goes through
    sx.bible_text_at_line, the one pinned-Bible line resolver, instead of
    heading/entry starts only.
    """
    rel = str(source.get("path") or "").removeprefix("authority/bible/")
    line = source.get("line")
    try:
        return sx.bible_text_at_line(rel, line)
    except ValueError:
        raise AssertionError(f"{mid}: no pinned Bible section or entry at {rel}:{line}") from None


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
