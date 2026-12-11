"""MMX74 (AUDIT6b Part 2 findings 1-3): player-facing text a newcomer can act on.

Saved-fight failures are distinct from stale turns. An unsupported saved format
now tells the player to start a new fight and offers an explicit manual delete.
The prior source-binding approval, continuation-token and copy checks were retired
by P20261010-06; current save behavior is covered in the persistence suite.

Finding 3: the Candlemaker "Last Wick Extinguishes" GM rider used "Restricted" and "Source-CL"
as if they were known categories. Neither is defined on any player-reachable surface, so the line
now explains both in plain words. Restricted is a classification its own source rules carry, not
something a GM judges by how dangerous an effect looks (``rules_text.json`` subpath tables:
"Controlled military, medical, sect, weapon, technical, political, inherited, or hazardous
instruction"; for Spirit Awakening, "Requires a hidden teacher, guarded manual, shrine, sect,
spirit pact, haunted location, initiation, profession, or controlled institution").

The error mapping is checked through the module's real entry point with node,
the unavailable-save dialog through the real frontend modules, and the rider where
the bug showed: on a compiled Candlemaker run through the engine, reading the GM_RIDER event the
fight feed renders.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
ERROR_TEXT = APP / "static" / "tabletop" / "error-text.js"
DIALOG_HARNESS = APP / "tests" / "saved_fight_unavailable.test.mjs"

# The exact-code branches sit above the 409 fallback, so a code with its own branch must never
# fall through to it. This is the text the fallback returns; nothing below may equal it.
STALE_REFRESH = "The fight or its choices have changed."


def _exported_saved_fight_message() -> str:
    """The message the frontend module itself exports for an unsupported save."""
    program = (
        f'import {{SAVED_FIGHT_UNSUPPORTED_MESSAGE}} from {json.dumps(str(ERROR_TEXT))};\n'
        'process.stdout.write(SAVED_FIGHT_UNSUPPORTED_MESSAGE);\n'
    )
    out = subprocess.run(["node", "--input-type=module", "-e", program], check=True,
                         capture_output=True, text=True, cwd=APP)
    return out.stdout


def _player_error(cases: list[dict]) -> list[str]:
    """Call the real ``playerError`` in node and return one message per case."""
    program = (
        f'import {{playerError}} from {json.dumps(str(ERROR_TEXT))};\n'
        f'const cases = {json.dumps(cases)};\n'
        'process.stdout.write(JSON.stringify(cases.map(c => playerError(c))));\n'
    )
    out = subprocess.run(["node", "--input-type=module", "-e", program], check=True,
                         capture_output=True, text=True, cwd=APP)
    return json.loads(out.stdout)


# ============================================================================================ 1+2 error mapping
def test_an_unsupported_saved_fight_has_a_clear_new_fight_message():
    message, = _player_error([{"code": "COMBAT_SAVED_FIGHT_UNSUPPORTED", "status": 409}])
    assert STALE_REFRESH not in message
    assert message == _exported_saved_fight_message()
    assert "older version" in message
    assert "can't continue" in message
    assert "start a new one" in message


def test_unsupported_save_notice_and_manual_deletion_through_real_frontend_modules():
    out = subprocess.run(["node", "--test", str(DIALOG_HARNESS)], capture_output=True, text=True, cwd=APP)
    assert out.returncode == 0, f"the dialog harness failed:\n{out.stdout}\n{out.stderr}"


def test_retired_fighter_is_not_described_as_a_stale_state_refresh():
    """COMBAT_FIGHTER_RETIRED is raised at setup time, so the fallback's "choose from the current
    turn's buttons" describes a screen that does not exist when it fires."""
    message, = _player_error([{"code": "COMBAT_FIGHTER_RETIRED", "status": 409}])
    assert STALE_REFRESH not in message, "a retired fighter is still answered as a stale-state refresh"
    assert "Wait for the table to refresh" not in message, "still tells the player to wait for a refresh"
    assert "retired" in message.lower()
    assert "Pick a different character" in message, "does not tell the player to choose another fighter"
    # The backend's message promises saved fights survive retirement; the toast must not imply otherwise.
    assert "still be opened" in message, "does not say the fights already saved with it survive"


def test_a_genuine_409_still_gets_the_stale_state_refresh_advice():
    """Named saved-format and retirement failures must not take over ordinary stale-state errors."""
    for code in ("COMBAT_STATE_VERSION_MISMATCH", "COMBAT_DECISION_STALE", "COMBAT_CONFLICT"):
        message, = _player_error([{"code": code, "status": 409}])
        assert STALE_REFRESH in message, f"{code} lost its 409 advice"
    # A bare 409 with no code at all must still reach the fallback too.
    message, = _player_error([{"code": "", "status": 409}])
    assert STALE_REFRESH in message, "a bare 409 lost the fallback advice"


def test_the_new_branches_do_not_shadow_the_older_exact_code_branches():
    """The named saved-format failure must not take over transient saves or missing fights."""
    still_mapped, = _player_error([{"code": "COMBAT_MATCH_NOT_FOUND", "status": 404}])
    assert "no longer available" in still_mapped
    not_ready, = _player_error([{"code": "COMBAT_CONTENT_NOT_READY", "status": 409}])
    assert "still being saved" in not_ready
    # Retirement is a setup choice and keeps its own recovery advice.
    retired, = _player_error([{"code": "COMBAT_FIGHTER_RETIRED", "status": 409}])
    assert "cannot be reopened" not in retired
    assert "start a new one" not in retired, "a setup-time retirement is answered as an unsupported saved fight"


def test_the_new_branches_contain_no_jargon_or_internal_ids():
    """Change standard 13: a player who knows only basic D&D must be able to act on this."""
    messages = _player_error([{"code": "COMBAT_SAVED_FIGHT_UNSUPPORTED", "status": 409},
                              {"code": "COMBAT_FIGHTER_RETIRED", "status": 409}])
    for message in messages:
        for term in ("COMBAT_", "409", "engine version", "recommended_action", "gate5"):
            assert term not in message, f"{term!r} is not plain words: {message}"
        for term in ("compatibility", "token", "integrity", "schema"):
            assert term not in message.lower(), f"{term!r} is system jargon: {message}"


# ============================================================================================ 3 Candlemaker GM rider
# Mirrors the Candlemaker harness in tests/test_riders_c8.py: a real Spirit Awakening character
# owning the Candlemaker features, run through the engine. dc=40 makes the target's Wisdom save
# fail, which is the branch that emits this rider.
CM = "tianxia.tradition.spirit.candlemaker.feature."
CM_ALL = [CM + k for k in ("wick_of_the_self", "candle_against_the_dark", "funeral_light",
                           "last_flame", "thousand_year_lantern")]
ME = "actor:factory.mmx74"
FOE = "an_eui_early_book1_cl5"  # the Gate 2 sparring partner, as tests/test_riders_c8.py uses


def _candlemaker_rider():
    from combat.factory_compiler import compile_character
    from combat.gate2_runtime_models import ActionIntent
    from combat.gate4_engine import Gate4ControllerEngine

    authority = json.loads((APP / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
    mods = {"STR": 1, "DEX": 2, "CON": 2, "INT": 1, "WIS": 4, "CHA": 1}

    def sheet(ids):
        return {
            "identity": {"proficiency_bonus": 6, "cultivation_level": 18, "path": "Spirit Awakening", "key_ability": "WIS"},
            "ability_scores_and_statistics": {
                "abilities": [{"ability": a, "score": 10 + 2 * m, "modifier": m} for a, m in mods.items()],
                "primary_resource": {"name": "Resonance", "maximum": 60}, "armor_class": {"base_value": 14},
                "hit_points": {"maximum": 90}, "speed": {"walking_ft": 30}, "technique_save_dc": 40,
                "technique_attack_bonus": 9},
            "path_and_subpath": {"path_feature_record_ids": list(ids)},
        }

    engine = Gate4ControllerEngine(
        APP, match_seed="MMX74",
        typed_bundles=(compile_character(sheet(CM_ALL), actor_id=ME, typed_authority=authority),),
        roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 6, "y": 6}}})

    def turn():
        engine.state.current_slot_index = engine.state.initiative_order.index(ME)
        engine.state.current_actor_id = ME
        engine._system_start_turn()
        actor = engine.state.actors[ME]
        actor.action_available = actor.bonus_action_available = actor.reaction_available = True

    def use(name, target=None):
        matches = [c for c in engine.legal_candidates()
                   if c.display_name == name and (target is None or target in (c.target_ids or ()))]
        assert matches, f"{name!r} is not legal; legal: {sorted(c.display_name for c in engine.legal_candidates())}"
        candidate = matches[0]
        before = len(engine.events)
        engine.execute_intent(ActionIntent(
            intent_id=f"mmx74-{name}-{before}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
            state_version=candidate.state_version, actor_id=ME,
            target_ids=(target,) if target else (candidate.target_ids or ()),
            destination=candidate.destination))
        return engine.events[before:]

    turn()
    use("Thousand-Year Lantern")
    for _ in range(3):
        turn()
        use("Wick of the Self", FOE)
    foe = engine.state.actors[FOE]
    foe.maximum_hp = foe.current_hp = 500  # it survives the 10d10 so the rider branch is reached
    events = use("Last Wick Extinguishes (Fire)", FOE)
    return [(getattr(e, "payload", None) or {}).get("rider", "")
            for e in events if e.event_type == "GM_RIDER"]


@pytest.fixture(scope="module")
def rider_text():
    riders = [text for text in _candlemaker_rider() if text]
    assert riders, "the failed-save branch emitted no GM_RIDER for Last Wick Extinguishes"
    return "\n".join(riders)










