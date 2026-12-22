"""MGR-T14-ling-base-aegis-1: the base Aegis record's refusal path, at the table.

An Aegis is "a protective cultivation effect placed on one creature. ... An unwilling creature may make a Wisdom
saving throw to resist receiving an Aegis." An unwilling recipient is resolved by that printed save, so these tests
drive the real CombatService/TabletopService through ``combat/ext/protection.py`` and the documented refusal branch of
``combat/ext/willing_targets.py``: real compiled actions from the real sheet, no injected rows, no engine patching.

The owner's Cultivation Save DC is the branch a save takes: ``owner_dc=50`` is no d20 can beat (the Aegis lands on a
failed resist save) and ``owner_dc=2`` is no d20 can fail (the unwilling creature resists). Nothing below branches on
which way a roll fell.
"""
from __future__ import annotations

from combat.ext import protection
from tests.r1i_service_support import FOE, OWNER, SECOND
from tests.test_auto_protection_wards import (BASE, TRIVIAL, UNREADABLE, option, play, printed, reload, saves,
                                              table_fixture)

CONSENT = "choice:willing.consent"
NEAR = {OWNER: {"x": 4, "y": 6}, FOE: {"x": 12, "y": 6}, SECOND: {"x": 5, "y": 6}}  # touch range for the ally


def bears_aegis(engine, who: str) -> bool:
    return bool(protection.aegises(engine.state.actors[who], OWNER))


def test_the_record_is_the_one_this_lane_owns():
    """The printed source of every assertion below, read from the built authority the fight loads."""
    assert "An unwilling creature may make a Wisdom saving throw to resist receiving an Aegis." in printed("PROTECTION_BASE_AEGIS")


def test_a_willing_creature_is_asked_and_gains_the_aegis_without_any_save(tmp_path):
    """A creature that accepts is given the Aegis and is never made to save: the save is the printed refusal path."""
    combat, table, mid = table_fixture(tmp_path, BASE, allies=[SECOND], positions=NEAR)
    _, prompts = play(table, mid, option(table, mid, "Aegis: Armored Aegis", target=SECOND), {CONSENT: "accept"})
    assert [row["context"]["reaction_source_id"] for row in prompts] == [CONSENT], "the recipient's own answer is asked"
    engine = combat._load_session(mid).engine
    assert bears_aegis(engine, SECOND), "an accepting creature gains the Aegis"
    assert not saves(engine, SECOND), "a willing creature is never made to save"
    assert not protection.aegises(engine.state.actors[OWNER], OWNER), "the target chosen is the only recipient"
    assert reload(tmp_path, mid) is not None


def test_an_unwilling_creature_that_passes_its_wisdom_save_resists_the_aegis(tmp_path):
    """"An unwilling creature may make a Wisdom saving throw to resist receiving an Aegis." A save it passes is a
    resistance: it keeps its turn, spends nothing and bears no Aegis, including after a cold reload."""
    combat, table, mid = table_fixture(tmp_path, BASE, allies=[SECOND], owner_dc=TRIVIAL, positions=NEAR)
    play(table, mid, option(table, mid, "Aegis: Armored Aegis", target=SECOND), {CONSENT: "refuse"})
    engine = combat._load_session(mid).engine
    rolls = saves(engine, SECOND)
    assert rolls and [row["ability"] for row in rolls] == ["WIS"], "the printed Wisdom save, made by the unwilling creature"
    assert rolls[-1]["success"] and rolls[-1]["dc"] == TRIVIAL, "it really passed against the creator's Save DC"
    assert not bears_aegis(engine, SECOND), "a creature that resisted does not gain the Aegis"
    assert not protection.aegises(engine.state.actors[OWNER], OWNER), "the creator is not a second recipient"
    cold = reload(tmp_path, mid).state.actors[SECOND]
    assert not protection.aegises(cold, OWNER), "the refusal survives a commit and reload"


def test_an_unwilling_creature_that_fails_its_wisdom_save_still_gains_the_aegis(tmp_path):
    """A failed resist save is not a resistance: the Aegis lands, and it is still there after a cold reload."""
    combat, table, mid = table_fixture(tmp_path, BASE, allies=[SECOND], owner_dc=UNREADABLE, positions=NEAR)
    play(table, mid, option(table, mid, "Aegis: Armored Aegis", target=SECOND), {CONSENT: "refuse"})
    engine = combat._load_session(mid).engine
    rolls = saves(engine, SECOND)
    assert rolls and [row["ability"] for row in rolls] == ["WIS"]
    assert not rolls[-1]["success"] and rolls[-1]["dc"] == UNREADABLE, "it really failed against the creator's Save DC"
    assert bears_aegis(engine, SECOND), "a creature that failed to resist still receives the Aegis"
    cold = reload(tmp_path, mid).state.actors[SECOND]
    assert protection.aegises(cold, OWNER), "the Aegis placed over a failed resist survives a commit and reload"


def test_only_the_chosen_creature_is_asked(tmp_path):
    """"placed on one creature": the refusal question and the Aegis both belong to the selected recipient alone."""
    combat, table, mid = table_fixture(tmp_path, BASE, allies=[SECOND], owner_dc=TRIVIAL, positions=NEAR)
    _, prompts = play(table, mid, option(table, mid, "Aegis: Armored Aegis", target=SECOND), {CONSENT: "refuse"})
    assert len(prompts) == 1, "one question is asked of one creature"
    engine = combat._load_session(mid).engine
    for other in (OWNER, FOE):
        assert not protection.aegises(engine.state.actors[other], OWNER), f"{other} is not a recipient"
        assert not saves(engine, other), f"{other} is never made to save"


def test_a_character_without_the_aegis_record_is_never_asked_about_one(tmp_path):
    """Wrong-owner control and default inertness: a caster that owns no Aegis record at all is offered no Aegis
    action, so no consent question and no resist save exist in its fight -- the refusal path cannot reach a
    character that does not own the row, and no other character's fight changes."""
    combat, table, mid = table_fixture(tmp_path, [], allies=[SECOND], positions=NEAR)
    offered = [row["label"] for row in table.state(mid)["menu"]["actions"] if row["label"].startswith("Aegis:")]
    assert not offered, f"a caster owning no Aegis record is offered none, found {offered}"
    engine = combat._load_session(mid).engine
    assert not saves(engine, OWNER) and not saves(engine, SECOND), "nobody is asked, so nobody is made to save"
    assert not protection.aegises(engine.state.actors[SECOND], OWNER), "and no mark appears from nowhere"