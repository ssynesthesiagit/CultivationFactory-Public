"""Service-level regression for the optional Bitter Trace save replacement (review LUNA74r, finding 3).

The engine-level regressions live in tests/test_review_sw-monkey_style.py. This file covers what
only the service can show: that the table offers both choices, that the replacement's button
explains the trade, and that choosing it survives a real persistence commit and reload -- the mark
it guarantees and the ordinary attack damage it keeps.
"""
import json
import zipfile
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
AUTH = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]
SPHERE = "tianxia.sphere.poison"
BITTER_TRACE = "tianxia.talent.poison.bitter_trace"
LEFT, RIGHT = "actor:factory.left", "actor:factory.right"


def _poison_sheet(armor_class=None):
    from tests.test_auto_docket import _sheet

    bases = [key for key, row in AUTH.items()
             if row.get("sphere_id") == SPHERE and row.get("kind") == "base_ability"]
    sheet = _sheet([*bases, BITTER_TRACE], [SPHERE])
    if armor_class is not None:
        stats = dict(sheet["ability_scores_and_statistics"])
        stats["armor_class"] = {"base_value": armor_class}
        sheet = {**sheet, "ability_scores_and_statistics": stats}
    return sheet


@pytest.fixture
def in_range(tmp_path):
    """A committed service match, played through the API until Deliver the Dose is on the table.

    The fighters start 75 feet apart and the ability reaches 60, so the character walks into range
    the way a player would: every step here is a service submit or a committed auto step.

    The right-hand fighter's armour is set to 1 so the replacement attack lands on any roll but a
    natural 1 (the same low-armour trick as the engine-level duel in
    tests/test_rider_utility_ai_choices.py): this file proves the replacement survives a commit,
    not that a seeded d20 beats an armour class after however many rolls the approach consumed.
    """
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService

    for project, sheet in (("left", _poison_sheet()), ("right", _poison_sheet(armor_class=1))):
        folder = tmp_path / "portable_characters" / project
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(sheet))

    service = CombatService(APP, tmp_path)
    table = TabletopService(service, tmp_path)
    match_id = service.create_factory_match(
        project_ids=["left"], opponent_actor_ids=[RIGHT], match_seed="MMX19-BITTER-TRACE",
        control_modes={LEFT: "MANUAL", RIGHT: "LOCAL_AUTO"})["match_id"]

    menu = _await_variant_button(service, table, match_id, 0)
    return service, table, match_id, menu


def _await_variant_button(service, table, match_id, first_turn):
    """Play service submits and auto steps until Deliver the Dose is offered on the left turn."""
    for turn in range(first_turn, first_turn + 24):
        menu = table.state(match_id).get("menu") or {}
        buttons = [group["label"] for group in menu.get("actions") or []]
        if menu.get("actor_id") == LEFT and "Deliver the Dose" in buttons:
            return menu
        if menu.get("actor_id") == LEFT:
            engine = service._load_session(match_id).engine
            rival = engine.state.actors[RIGHT].position
            moves = [option for option in menu.get("moves") or [] if option.get("destination")]
            if moves:
                nearest = min(moves, key=lambda option: max(abs(option["destination"]["x"] - rival.x),
                                                            abs(option["destination"]["y"] - rival.y)))
                service.submit_intent(match_id, {
                    "intent_id": f"mmx19-approach-{turn}", "decision_id": menu["decision_id"],
                    "candidate_id": nearest["candidate_id"], "state_version": menu["state_version"],
                    "actor_id": LEFT, "target_ids": [], "destination": nearest["destination"]}, [], None)
                continue
            # Movement spent and still nothing to press: end the turn and let the fight come back around.
            service.submit_intent(match_id, {
                "intent_id": f"mmx19-end-{turn}", "decision_id": menu["decision_id"],
                "candidate_id": next(candidate.candidate_id for candidate in engine.legal_candidates()
                                     if candidate.actor_id == LEFT and candidate.display_name == "End turn"),
                "state_version": menu["state_version"], "actor_id": LEFT, "target_ids": []}, [], None)
            continue
        table.auto_step(match_id, 0)
    pytest.fail("Deliver the Dose never became available at the table")


def _button(menu, label):
    return next(group for group in menu["actions"] if group["label"] == label)


def _base_record():
    return next(key for key, row in AUTH.items()
                if row.get("sphere_id") == SPHERE and row.get("kind") == "base_ability"
                and row.get("name") == "Deliver the Dose")


def _walk_effects(rows):
    for row in rows or []:
        if isinstance(row, dict):
            yield row
            for branch in ("on_hit", "on_miss", "on_fail", "on_success", "effects"):
                yield from _walk_effects(row.get(branch) or [])


def _normalised(text):
    return " ".join(str(text or "").split())


def _save_phrase():
    """The last words of the base card's save clause, read from the runtime card itself.

    The printed card's prose is scrambled in the public copy, so the expected words cannot be
    written here; the table builds the base button from this same card (record_display), and
    the save clause is the sentence two before the Failed Save field (the explainer sentence
    sits between them). Privately this is exactly the printed save phrase.
    """
    from factory_authoring.record_display import record_display

    text = record_display(_base_record())["text"]
    sentences = [s.strip() for s in _normalised(text).split(". ") if s.strip()]
    failed = next(i for i, s in enumerate(sentences) if s.startswith("Failed Save:"))
    return " ".join(sentences[failed - 2].split()[-3:])


def _corpus_save_sentence():
    """The base card's save sentence from the player-text corpus the button is built from.

    Loaded at runtime, not quoted: the public export scrambles that corpus in place, so a
    quoted private sentence fails there while the button (built from the same scrambled
    corpus) carries the scrambled sentence. The save line is the one above the "Failed Save:"
    field, whose label the scramble keeps, in either copy.
    """
    records = json.loads((APP / "authority/typed_mechanics/player_text.json").read_text())["records"]
    lines = [line.strip() for line in records[_base_record()].splitlines() if line.strip()]
    failed_at = next(index for index, line in enumerate(lines) if line.startswith("Failed Save:"))
    return _normalised(lines[failed_at - 1].split(". ", 1)[0].rstrip(".") + ".")


def _kept_damage_evidence():
    """The base damage effect's own evidence sentence, from the runtime authority row.

    The replacement button quotes this evidence verbatim (action_text._kept_damage), and the
    public copy carries the scrambled form of the same row, so reading it here matches both.
    """
    base = AUTH[_base_record()]
    return next(str(effect["evidence"]) for effect in _walk_effects(base["effects"])
               if effect.get("type") == "damage" and effect.get("evidence"))


def _corpus_damage_sentence():
    """The base row's attack-damage sentence, from the authority the variant is compiled from.

    Same runtime-corpus rule as the save sentence: the sentence the replacement button
    keeps is read from the loaded authority row, scrambled or not, never quoted here.
    """
    return _normalised(_kept_damage_evidence()).rstrip(" .") + "."


def test_the_table_offers_both_choices_and_the_replacement_button_explains_itself(in_range):
    _, _, _, menu = in_range
    base, variant = _button(menu, "Deliver the Dose"), _button(menu, "Deliver the Dose + Bitter Trace")
    # The base button carries the printed save sentence; the replacement must name that same
    # save as removed. Both expected sentences come from the runtime corpus (above) so the
    # check means the same thing on the private text and on the scrambled public copy. The
    # record_display save phrase is the same sentence's tail, read from the card the table
    # builds the button from, so both routes must agree with the button.
    assert base.get("description") and _corpus_save_sentence() in _normalised(base["description"])
    assert _save_phrase() in _normalised(base["description"])
    help_text = variant["description"]
    assert "removed" in help_text and "Constitution save" in help_text
    assert _corpus_damage_sentence() in _normalised(help_text)  # the damage the replacement still deals
    kept = _normalised(_kept_damage_evidence()).rstrip(".")
    assert kept in _normalised(help_text)  # the damage the replacement still deals, word for word
    mark = AUTH[BITTER_TRACE]["modifier"]["effects"][0]["mark"]
    assert f"1 {mark}" in help_text and "no save to fail" in help_text
    assert "Cost:" in help_text and "Failed Save" not in help_text


def test_the_chosen_replacement_survives_a_service_commit_and_reload(in_range, tmp_path):
    from combat.gate5_service import CombatService

    service, table, match_id, menu = in_range
    hp = maximum = rolls_before_hit = None
    # A natural 1 still misses, so keep choosing the replacement until one lands: only a hit
    # proves the damage and the guaranteed mark. The foe's saved hit points are read fresh
    # before the landing attempt, so a miss (or the rival's turn between attempts) is not
    # mistaken for the replacement's damage.
    for attempt in range(8):
        live = service._load_session(match_id).engine
        before = live.state.actors[RIGHT]
        hp, maximum, rolls_before_hit = before.current_hp, before.maximum_hp, len(live.rolls)
        group = _button(menu, "Deliver the Dose + Bitter Trace")
        option = group["options"][0]
        service.submit_intent(match_id, {
            "intent_id": f"mmx19-bitter-trace-{attempt}", "decision_id": menu["decision_id"],
            "candidate_id": option["candidate_id"], "state_version": menu["state_version"],
            "actor_id": LEFT, "target_ids": option.get("target_ids") or []}, [], None)
        if service._load_session(match_id).engine.state.actors[RIGHT].current_hp < hp:
            break
        menu = _await_variant_button(service, table, match_id, 100 + attempt * 24)
    else:
        pytest.fail("the replacement attack never landed: no damage to check after the reload")

    session = CombatService(APP, tmp_path)._load_session(match_id)  # a fresh service, reading saved state
    assert session.mechanical.replay()["status"] == "PASS"
    engine = session.engine
    foe = engine.state.actors[RIGHT]
    # The replacement keeps the ordinary attack damage...
    assert foe.current_hp < hp and foe.maximum_hp == maximum
    # ...and its guaranteed Dose Mark is still on the target after the commit.
    assert te_marks_bear(engine, foe)
    # No saving throw was rolled for the landing activation (rolls from earlier turns are
    # other activations' business, not the replacement's).
    assert not [roll for roll in engine.rolls[rolls_before_hit:] if roll.reason.startswith("SAVE:")]


def te_marks_bear(engine, foe):
    from combat import typed_executor as te

    return te.bears_mark(foe, LEFT, "Dose Mark")
