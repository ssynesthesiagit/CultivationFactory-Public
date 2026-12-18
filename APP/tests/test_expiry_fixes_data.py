"""Expiry review (fix/expiry-clock).  ~30 rows typed with the bare ``until_end_of_turn`` -- which the engine can only read as a
guess ("this turn" for a buff on the user's side, "the affected creature's next turn" for a foe) -- were read against the printed
words and given the expiry those words state: "until the end of *your* next turn" (the user's turn: END_OF_SOURCE_TURN_AT),
"its next turn" (the affected creature's), "the start of your next turn", or "the rest of the turn" (END_OF_CURRENT_TURN).  The
rows live in authority/typed_mechanics/reviewed_final.d/expiry_fixes.json (a few in the files that already reviewed the same
talent); the builder skips an override whose printed text has changed since, so the first tests here guard against a silently
dropped fix, and the rest cast three of the talents for real."""

import copy
import json
import re
from functools import lru_cache
from pathlib import Path

import pytest

from combat import typed_executor
from combat.factory_compiler import TYPED_AUTHORITY, compile_character
from tests.h1_support import FOE as H1_FOE
from combat.gate2_runtime_models import ActionIntent
from combat.on_hit_data import seal_on_hit
from non_aspect_authority import subpath_excerpts as sx
from tests.auto_support import ME, _engine
from tests.test_zones import SHEET

APP = Path(__file__).resolve().parents[1]
OVERRIDES = APP / "authority/typed_mechanics/reviewed_final.d"
FIXES = OVERRIDES / "expiry_fixes.json"

SRC, HOLDER, START = "until_end_of_your_next_turn", "until_end_of_next_turn", "until_start_of_next_turn"
THIS = "END_OF_CURRENT_TURN"

# (mechanic, field, path to the row inside it, what the row must say): a duration kind, or the explicit expires_on THIS.
ROWS = [
    ("tianxia.talent.air.empty_lung_edict_ten_thousand_arrow_reversal", "effects", (0, "on_fail", 0), SRC),
    ("tianxia.talent.air.empty_lung_edict_ten_thousand_arrow_reversal", "effects", (0, "on_fail", 1), SRC),
    ("tianxia.talent.air.empty_lung_edict_ten_thousand_arrow_reversal", "effects", (0, "on_fail", 2), SRC),  # Silenced: was typed "its next turn"
    ("tianxia.talent.daemonic_cultivation.black_sun_over_the_dantian_corrupt_the_righteous_law#black_sun_over_the_dantian", "effects", (0, "on_fail", 1), SRC),
    # Approved creature selection now precedes Bell's save; its failed-save
    # misalignment still ends with the caster's next turn.
    ("tianxia.talent.metal.sovereign_metal_techniques#bell_of_shattered_weapons", "effects", (1, "on_fail", 1), SRC),
    # on_hit[0] is the 8d8 Piercing damage the sw-lightning review added ("Hit: the target takes 8d8 Piercing damage and must make a
    # Constitution saving throw"); the save whose Failure runs "until the end of your next turn" is the row after it
    ("tianxia.talent.metal.sovereign_metal_techniques#heaven_piercing_nail", "effects", (2, "on_hit", 1, "on_fail", 0, "options", 3, "effects", 0), SRC),
    ("TAL_WRESTLING_THE_HOLD_HEAVEN_COULD_NOT_ESCAPE", "effects", (0, "on_fail", 0), SRC),
    ("TAL_WRESTLING_THE_HOLD_HEAVEN_COULD_NOT_ESCAPE", "effects", (0, "on_fail", 1), SRC),
    ("TAL_WRESTLING_THE_HOLD_HEAVEN_COULD_NOT_ESCAPE", "effects", (0, "on_fail", 2), SRC),
    # Three Sovereign Venoms' Nerve/Marrow rows are no longer typed options: rider lane C7 moved the whole feature (all three Venoms,
    # asked, one per creature) into combat/ext/hundred_venom.py, which applies every Venom row until the end of the user's next turn;
    # tests/test_riders_c7.py::test_a_new_sovereign_venom_replaces_the_old_one checks that expiry on the table.
    ("tianxia.subpath.qi.sound_cultivator.feature.requiem_of_the_heavens", "options", (0, "effects", 1, "on_fail", 2), SRC),  # stun: typed under the Psychic option
    ("tianxia.subpath.qi.sound_cultivator.feature.shattering_note", "effects", (0, "on_fail", 3), SRC),  # qi5_clear_concentration sits at 2
    ("tianxia.talent.jester.mocking_heaven_s_decree_the_whole_court_laughs_ten_thousand_masks#the_whole_court_laughs", "effects", (0, "on_fail", 0), SRC),
    ("tianxia.talent.jester.mocking_heaven_s_decree_the_whole_court_laughs_ten_thousand_masks#the_whole_court_laughs", "effects", (0, "on_fail", 1), SRC),  # Flustered: was typed "its next turn"
    ("tianxia.talent.lightning.when_potential_becomes_judgment", "options", (1, "effects", 0), SRC),
    ("tianxia.talent.lightning.when_potential_becomes_judgment", "options", (1, "effects", 1), SRC),
    ("tianxia.talent.music.sovereign_compositions#heartstring_severing_prelude", "effects", (0, "on_fail", 0), SRC),
    ("tianxia.talent.puppetry.joint_catching_needle_tension", "modifier", ("effects", 0), SRC),
    ("tianxia.talent.imbuement.the_edict_that_names_the_world_again_world_law_artifice_miracle", "options", (3, "effects", 0), "one_minute"),
    ("tianxia.tradition.spirit.heartbinder.feature.heart_s_rebuke", "modifier", ("effects", 0), HOLDER),
    # Beast King's Technique moved to combat/ext/beast_aspects.py (rider lane C7); Wolf's Advantage still ends with the ally's next
    # turn: tests/test_riders_c7.py::test_beast_kings_wolf_gives_an_ally_advantage_until_the_end_of_that_allys_next_turn
    ("tianxia.tradition.spirit.echo_step_disciple.feature.three_step_soul_execution", "effects", (0, "final_save", "on_fail", 2), SRC),  # C8: the save rides the plug-in row
    ("tianxia.talent.sword.sword_drawing_stance_hand_bonus_action", "modifier", ("effects", 0), START),
    # "until the end of the turn" / "for the remainder of the turn": bounded to the turn, whoever holds it
    ("tianxia.talent.magma.furnace_step_bonus_action_1_cp", "effects", (2,), THIS),
    ("tianxia.talent.magma.furnace_step_bonus_action_1_cp", "effects", (0,), THIS),  # "Speed increases by 10 feet": once (the parser's second copy of it is gone)
    ("TAL_YIN_YIN_SINKING_STEP", "effects", (0,), THIS),  # RETYPE138: the passage and Opportunity Attack clauses are now the one creature_passage row
    ("foundation.dragon_wind_vessel_v0_2E.dragon_marrow_drive", "modifier", ("effects", 1), THIS),
    # Tread the Empty Sky's row was a misread attack (the feature makes none; its "no Opportunity Attacks from creatures 10 feet
    # below you" needs altitude); rider lane C7 removed it and left the feature to the GM until the table has flight.
    # "Make one Sabers Cultivation Attack ... On hit, it takes 6d8 slashing damage and its movement is reduced by 20 feet until the end
    # of the turn": the sw-sabers review moved the reduction from a top-level row (which also slowed on a miss) into the attack's on_hit
    ("tianxia.talent.sabers.sovereign_saber_arts#kingfisher_beheads_the_retreat", "effects", (0, "on_hit", 1), THIS),
    ("tianxia.subpath.qi.formation_breaking_halberd_cultivator.feature.break_the_rank", "effects", (0, "on_success", 0), THIS),
    ("tianxia.talent.chains.grappling_chain_chain_counter_lash#chain_counter", "options", (3, "effects", 0, "on_fail", 0), THIS),
]


@lru_cache(maxsize=None)
def _mechanics() -> dict:
    return json.loads(TYPED_AUTHORITY.read_text(encoding="utf-8"))["mechanics"]


def _row(key: str, field: str, path: tuple):
    node = _mechanics()[key][field]
    for part in path:
        node = node[part]
    return node


def _id(row) -> str:
    key, field, path, _ = row
    return f"{key.rsplit('.', 1)[-1]}:{field}" + "".join(f"[{part}]" for part in path)


@pytest.mark.parametrize("key, field, path, expected", ROWS, ids=[_id(row) for row in ROWS])
def test_the_row_states_the_expiry_its_printed_words_do(key, field, path, expected):
    row = _row(key, field, path)
    if expected == THIS:
        assert row.get("expires_on") == THIS
        return
    duration = row.get("duration")
    kind = duration.get("kind") if isinstance(duration, dict) else duration
    assert kind == expected, f"{key}: {row.get('evidence')!r} is typed {kind!r}"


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
            if field in ("text_sha256", "reviewed_by"):
                continue
            if value is None:  # a full-record review (sw-spirit_companions: Sword Drawing Stance) states the nulls; the builder drops the field
                assert field not in _mechanics()[key], f"{key}.{field} is null in the override but was built in"
                continue
            # The builder seals even nested extra_damage after applying the override.
            expected = copy.deepcopy(value)
            seal_on_hit({"reviewed": expected})
            assert _without_derived(_mechanics()[key][field], expected) == _without_derived(expected, expected), f"{key}.{field} was not built in (rebuild, or the printed text changed)"
        assert _mechanics()[key]["typing_status"] == "reviewed_final"

    # Missing generated seals and mismatched reviewed seals must still be detected.
    built = {"type": "extra_damage", "on_hit_bonus": None}
    assert _without_derived({"type": "extra_damage"}, built) != built
    reviewed = {"type": "extra_damage", "on_hit_bonus": {"trigger": "hit"}}
    assert _without_derived(built, reviewed) != reviewed


def test_the_expiry_review_is_the_only_review_of_its_mechanics():
    """A mechanic reviewed in two files gets the later file's (the builder warns 'reviewed twice'); this file's keys must have
    one owner, or the fixes would silently lose to (or shadow) another review's."""
    mine = set(json.loads(FIXES.read_text(encoding="utf-8"))["mechanics"])
    for path in sorted(OVERRIDES.glob("*.json")):
        if path != FIXES:
            assert not mine & set(json.loads(path.read_text(encoding="utf-8"))["mechanics"]), path.name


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
        engine.state.actors[H1_FOE].saving_throws.update({ability: foe_save_bonus for ability in ("STR", "DEX", "CON", "INT", "WIS", "CHA")})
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


def _end_turn(engine) -> None:
    engine.end_turn()


def test_empty_lung_edict_lasts_to_the_end_of_the_casters_next_turn_not_the_foes():
    """'Until the end of your next turn, the target cannot take Reactions, has Disadvantage on attack rolls and is Silenced':
    typed as the bare until_end_of_turn, a foe lost all three when ITS next turn ended -- one turn (a whole round for the
    creature that acts first) short of what is printed."""
    engine = _cast("tianxia.aspect.air", "tianxia.talent.air.empty_lung_edict_ten_thousand_arrow_reversal", "Empty-Lung Edict")
    caster, foe = engine.state.actors[ME], engine.state.actors[H1_FOE]
    goal = f"END_OF_SOURCE_TURN_AT:{caster.turns_started + 1}"
    # The "once per long rest per target" record (a fight-long mark, rider lane C9 2026-09-30) is not one of the three effects.
    assert {k: v for k, v in _held(foe).items() if not k.startswith("mark.")} == {"reaction_denied": goal, "silenced": goal, "attack_mode": goal}
    while engine.state.current_actor_id != ME or caster.turns_started < 2:  # through the foe's turn, into the caster's next
        _end_turn(engine)
        assert _held(foe), "gone before the end of the caster's next turn"
    assert engine.state.current_actor_id == ME and caster.turns_started == 2
    _end_turn(engine)  # the end of the caster's next turn
    assert not [name for name in _held(foe) if name in ("reaction_denied", "silenced", "attack_mode")]


def test_the_hold_heaven_could_not_escape_grapples_until_the_end_of_the_casters_next_turn():
    engine = _cast("tianxia.aspect.wrestling", "TAL_WRESTLING_THE_HOLD_HEAVEN_COULD_NOT_ESCAPE", "The Hold Heaven Could Not Escape",
                   foe_save_bonus=-40)
    caster, foe = engine.state.actors[ME], engine.state.actors[H1_FOE]
    goal = f"END_OF_SOURCE_TURN_AT:{caster.turns_started + 1}"
    held = _held(foe)
    assert held["grappled"] == goal and held["restrained"] == goal


def test_the_whole_court_laughs_success_imposes_nothing_because_the_printed_line_has_only_a_fail_clause():
    """'Fail = 8d10 Psychic, Flustered, Speed 0, and no Bonus Actions until end of your next turn.' There is no success clause, so a
    Foil who rolls a natural 1 and then makes the Charisma save must not be Flustered (no Reactions, Disadvantage) until the Jester's
    next turn. A success row here made a previously inert condition live, so the row is pinned to the printed text."""
    row = _row("tianxia.talent.jester.mocking_heaven_s_decree_the_whole_court_laughs_ten_thousand_masks#the_whole_court_laughs", "effects", (0,))
    assert row["type"] == "save" and row["ability"] == "cha"
    assert not row.get("on_success"), row.get("on_success")
    assert "flustered" in [r.get("condition") for r in row["on_fail"]]  # the Fail branch still carries the Flustered row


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
        kind = duration.get("kind") if isinstance(duration, dict) else duration
        if kind not in known:
            unknown.append(f"{mid}: printed {printed!r}, typed kind {kind!r}")
    assert checked, "no Bible-resolved mechanic printed a Duration header"
    assert not unknown, f"{len(unknown)} typed duration kinds outside the engine table:\n" + "\n".join(unknown)
