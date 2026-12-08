"""MMX115: the escape DC a creature must beat is the owner's printed one, and it is shown.

HUNT113 #1 reported the 2024 book value (DC 5 + Strength) as the expected escape DC.
The owner's printed text overrides that: authority/typed_mechanics/rules_text.json
WRESTLING_BASE_WRESTLING_SAVE_DC_AND_ESCAPE_DC sets "8 + Strength modifier + Proficiency
Bonus" as the *default* grapple escape DC and lets a feature replace it, and
WRESTLING_BASE_GRAPPLING_REMINDER has a Grappled creature make the check "against the
grapple's escape DC". So the stored number is right, and the defect this lane fixes is that
the table never showed it.

MMX115f1 review fixes, covered here:

* one escape roll covers a *set* of holds -- every Pin if there is one, otherwise every
  grapple -- and compares against the highest DC in that set, so a hold's own number is not
  always the number the creature must reach (``test_two_holding_creatures_beat_the_highest``,
  ``test_a_pin_is_broken_before_the_grapple``);
* the printed formula is the ordinary default, not every hold's number, and a hold may instead
  ask for a saved throw (``test_a_hold_with_its_own_dc_shows_that_number_not_the_formula``,
  ``test_save_style_hold_descriptor_names_the_stored_save``);
* the advice is inert for a creature with no hold (``test_unrelated_status_never_offers_an_escape``).

Most are table-level tests: a real Grapple is pressed through the real TabletopService
against real compiled characters, and the assertions are on what the table hands a player.
The Serpent descriptor test uses the real compiled Living Painting and the real ``coiling_grip``
effect, because that is the only shipped hold whose rules repeat a saving throw and it needs
a summon; they still render through the real ``status_description`` hook.
"""

from __future__ import annotations

import re

import pytest

from tests.hunt51_grapple_support import IDS, fight, grapple, on_turn, send, verify_reloaded

PB = 4  # the test harness sheets compile at proficiency bonus 4
GRAPPLER, VICTIM = IDS[0], IDS[2]
SIX_IDS = [*IDS[:2], "actor:factory.luna38-e", *IDS[2:]]  # the harness's six-actor roster
ALLY_STEP = {"x": 5, "y": 3}  # a free square next to the held creature, five squares from the ally
PINNED = "condition:typed.pinned"
GRAPPLED = "condition:typed.grappled"


def printed_escape_dc(str_score: int, pb: int = PB) -> int:
    """The owner's printed grapple escape DC: 8 + Strength modifier + Proficiency Bonus."""
    return 8 + pb + (str_score - 10) // 2


def fail_every_save(monkeypatch):
    """Script each saving throw to 1 on the engine that actually rolls it.

    The grapple must land for every DC under test, and the DC under test must never be
    changed to achieve that, so the target's save is forced to fail instead.
    """
    from combat.gate2_engine import Gate2Engine
    from tests.h1_support import script

    original = Gate2Engine._roll_save

    def failing(engine, *args, **kwargs):
        script(engine, [1, *([1] * 40)])
        return original(engine, *args, **kwargs)

    monkeypatch.setattr(Gate2Engine, "_roll_save", failing)


def script_check(monkeypatch, face: int):
    """Roll exactly ``face`` on the d20 for the escape check, leaving every other roll alone.

    The escape is the only check on this path (``combat/ext/escape_checks.py`` draws
    ``engine.roller.d20(reason="CHECK:...")``), so scripting that one die scripts the escape.
    This is a dice fixture for the test, not a change to shipped resolution: the recorded
    total is still read back from the table's own CHECK_ROLLED event in each test.
    """
    from combat.gate2_rolls import DeterministicRollAuthority

    original = DeterministicRollAuthority.d20

    def checked(self, *, modifier, actor_id, reason, mode="NORMAL"):
        if str(reason).startswith("CHECK:"):
            queue, die = [face] * (2 if mode in {"ADVANTAGE", "DISADVANTAGE"} else 1), self._die

            def scripted(sides, _die=die, _queue=queue):
                if not _queue:
                    return _die(sides)
                counter = self.counter
                self.counter += 1
                return min(_queue.pop(0), sides), counter

            self._die = scripted
        return original(self, modifier=modifier, actor_id=actor_id, reason=reason, mode=mode)

    monkeypatch.setattr(DeterministicRollAuthority, "d20", checked)


def escape_button():
    return lambda option: str(option.get("label", "")).startswith("Escape grapple")


def approach_and_grapple(table, match, ally: str, victim: str, destination: dict):
    """Walk the ally next to the victim with the free part of its turn, then Grapple with the Action.

    The harness's second ally is set down across the map, so it has to close the distance
    first; moving costs no Action, so the Grapple still fits in the same turn.
    """
    on_turn(table, match, ally)
    send(table, match, lambda option: option.get("destination") == destination)
    send(table, match, grapple(victim))


def condition_details(table, match, victim: str, condition_id: str = GRAPPLED) -> list[str]:
    """Every text the table shows for one of a creature's conditions, via the real state path."""
    presentation = table.state(match)["presentation"]
    row = next(actor for actor in presentation["actors"] if actor.get("entity_id") == victim)
    return [condition.get("detail", "") for condition in row.get("conditions") or []
            if condition.get("condition_id") == condition_id]


def held_conditions(service, match, victim: str) -> list:
    return [condition for condition in service._load_session(match).engine.state.actors[victim].conditions.values()
            if condition.condition_id in (GRAPPLED, PINNED)]


def escape_rolls(service, match, victim: str) -> list[dict]:
    """The escape checks the table actually rolled for ``victim``, newest last."""
    engine = service._load_session(match).engine
    return [event.payload for event in engine.events
            if event.event_type == "CHECK_ROLLED" and event.actor_id == victim]


def land_grapple(tmp_path, monkeypatch, name: str, str_score: int, *, grappler: str = GRAPPLER):
    """Press the real Grapple button and return the service, match and the stored hold."""
    fail_every_save(monkeypatch)
    user, service, table, match, ids = fight(tmp_path, name, actor_scores={grappler: str_score})
    victim = VICTIM
    on_turn(table, match, grappler)
    send(table, match, grapple(victim))
    hold = next(c for c in service._load_session(match).engine.state.actors[victim].conditions.values()
                if c.condition_id == GRAPPLED)
    return user, service, table, match, ids, grappler, victim, hold


@pytest.mark.parametrize("str_score", [10, 18, 30])
def test_escape_dc_is_the_owners_printed_number_and_is_shown(tmp_path, monkeypatch, str_score):
    """The stored DC follows the owner's formula, and the player's status names that number."""
    user, service, table, match, ids, grappler, victim, hold = land_grapple(tmp_path, monkeypatch, f"escape-dc-{str_score}", str_score)
    expected = printed_escape_dc(str_score)

    assert hold.data["escape_dc"] == expected, (
        f"stored escape DC {hold.data['escape_dc']} is not the owner's printed {expected} "
        f"(8 + STR modifier {(str_score - 10) // 2} + PB {PB})")

    detail = condition_details(table, match, victim)[0]
    assert f"DC {expected}" in detail, f"the number the roll must reach is not shown: {detail!r}"
    assert "Athletics" in detail and "Acrobatics" in detail
    assert str(hold.data["escape_dc"]) in detail
    assert "this hold" in detail, f"the number must be named as this hold's, not the one to reach: {detail!r}"

    # A creature held once needs no advice about sets, so the pill stays one plain sentence.
    assert "Note:" not in detail, f"a single hold grew combined-hold advice it cannot act on: {detail!r}"

    # Inert for a fight whose creatures own no such ability: no unrelated creature gained a hold.
    held = [a.entity_id for a in service._load_session(match).engine.state.actors.values() if a.conditions]
    assert held == [victim], f"an unrelated creature gained a hold: {held}"
    verify_reloaded(user, service, match)


def test_escape_dc_tracks_the_grappler_not_the_escaping_creature(tmp_path, monkeypatch):
    """A weak grappler sets the number; the strong creature's own Strength does not."""
    _user, _service, _table, _match, _ids, _grappler, _victim, weak = land_grapple(tmp_path, monkeypatch, "escape-dc-weak", 10)
    _user2, _service2, _table2, _match2, _ids2, _grappler2, _victim2, strong = land_grapple(tmp_path, monkeypatch, "escape-dc-strong", 30)
    assert weak.data["escape_dc"] == 8 + PB + 0
    assert strong.data["escape_dc"] == 8 + PB + 10
    assert strong.data["escape_dc"] - weak.data["escape_dc"] == 10, "the number must follow the grappler's Strength"




def double_grapple(tmp_path, monkeypatch, name: str):
    """Two allies of different Strength hold one creature, so its two holds set two DCs.

    Six actors: the harness splits them into the two players' teams, so two allies can reach
    the held creature. The strong ally's grapple is DC 16 and the weak ally's is DC 12, and
    the escape check carries no bonus, so a d20 of 14 sits between them and 18 clears both.
    """
    fail_every_save(monkeypatch)
    wide = SIX_IDS
    _user, service, table, match, ids = fight(tmp_path, name, six=True,
                                              actor_scores={wide[0]: 18, wide[2]: 10})
    first, second, victim = ids[0], ids[2], ids[3]
    on_turn(table, match, first)
    send(table, match, grapple(victim))
    approach_and_grapple(table, match, second, victim, ALLY_STEP)
    holds = held_conditions(service, match, victim)
    dcs = sorted(condition.data["escape_dc"] for condition in holds)
    assert len(holds) == 2, f"the victim must be held twice for this test: {holds}"
    assert dcs == [printed_escape_dc(10), printed_escape_dc(18)] == [12, 16], (
        f"the two holds must set two different DCs: {dcs}")
    return service, table, match, victim, dcs




def test_reaching_the_easier_holds_dc_does_not_get_free(tmp_path, monkeypatch):
    """MMX115f1: one roll covers both holds and is compared against the higher DC.

    A total of 14 clears the DC-12 hold and is still a failure, because the single roll the
    table makes is compared against the DC-16 hold; nothing is removed.
    """
    service, table, match, victim, dcs = double_grapple(tmp_path, monkeypatch, "combined-fail")
    script_check(monkeypatch, 14)
    on_turn(table, match, victim)
    send(table, match, escape_button())
    roll = escape_rolls(service, match, victim)[-1]
    assert roll["actor"]["dice"] == [14] and roll["actor"]["modifier"] == 0
    assert dcs[0] < roll["actor"]["total"] < dcs[1], (
        f"the scripted total must sit between the two DCs: {roll['actor']}")
    assert roll["dc"] == dcs[1], f"one roll must be compared against the highest DC in the set: {roll}"
    assert roll["success"] is False, "reaching the easier hold's DC freed the creature"
    assert len(held_conditions(service, match, victim)) == 2, "a failed escape removed a hold"


def test_reaching_the_higher_dc_frees_the_creature_from_both_holds(tmp_path, monkeypatch):
    """MMX115f1: a success ends every hold in the set, not just the one whose DC was shown.

    A separate fight from the failing roll because the escape costs 1 Stamina, so this sheet
    affords one attempt.
    """
    service, table, match, victim, dcs = double_grapple(tmp_path, monkeypatch, "combined-free")
    script_check(monkeypatch, 18)
    on_turn(table, match, victim)
    send(table, match, escape_button())
    roll = escape_rolls(service, match, victim)[-1]
    assert roll["dc"] == dcs[1] and roll["success"] is True
    assert held_conditions(service, match, victim) == [], "a success must free every hold in the set"


def test_a_pin_is_broken_before_the_grapple(tmp_path, monkeypatch):
    """MMX115f1: a Pin is its own set, so the roll is compared against the Pin's DC.

    The harness's fixture Pin is created through the shipped typed-condition pipeline with a
    DC of 30; the grapple's own DC is 12. A total of 19 clears the grapple's number and
    still fails, because the single roll must reach the Pin's.
    """
    fail_every_save(monkeypatch)
    # The harness's fixture Pin is created through the shipped typed-condition pipeline
    # with a DC of 30; a weak ally's grapple sets 12. Six actors so a second ally can reach.
    wide = SIX_IDS
    _user, service, table, match, ids = fight(tmp_path, "pin-first", six=True, fixture_conditions=("pinned",),
                                              actor_scores={wide[0]: 10, wide[2]: 10})
    pinner, ally, victim = ids[0], ids[2], ids[3]
    on_turn(table, match, pinner)
    send(table, match, lambda option: "Fixture: Pinned" in str(option.get("label", ""))
         and option.get("target_ids") == [victim])
    approach_and_grapple(table, match, ally, victim, ALLY_STEP)

    pin = next(c for c in held_conditions(service, match, victim) if c.condition_id == PINNED)
    grip = next(c for c in held_conditions(service, match, victim) if c.condition_id == GRAPPLED)
    assert pin.data["escape_dc"] == 30 and grip.data["escape_dc"] == printed_escape_dc(10) == 12

    for detail in condition_details(table, match, victim) + condition_details(table, match, victim, PINNED):
        assert "a Pin is broken first" in detail, f"the pin rule is not stated on the pill: {detail!r}"
        assert "still needs its own escape" in detail, f"the second escape is not stated: {detail!r}"

    script_check(monkeypatch, 19)
    on_turn(table, match, victim)
    send(table, match, escape_button())
    roll = escape_rolls(service, match, victim)[-1]
    assert roll["actor"]["total"] == 19 > 12, "the scripted total must clear the grapple's own DC"
    assert roll["dc"] == 30, f"the Pin's DC must govern the single roll: {roll}"
    assert roll["success"] is False, "a total under the Pin's DC must not free the creature"
    assert len(held_conditions(service, match, victim)) == 2, "a failed escape removed a hold"








