"""AUTO89r1f1 -- the Court of the Crawling Fever at the table, through an enemy's turn, a reload and the table's
own stepping.

This file was written for three defects of the older \"you and allies you choose\" Court (``AUTO89r1.review.md``):
an enemy's turn reopening the maker's selection, overlapping Courts hiding each other's chosen allies, and saved
fights from before the choice existed. CRAWLFEVER-BIBLE1 (2026-12-02) moved the Court to the pinned Bible, which
prints no choice at all (``APP/authority/bible/02_aspects_of_the_dao/18_disease.md``, Court of the Crawling Fever):

    Allies: Advantage vs Disease, Resistance to Poison/Necrotic, and Immunity to your tokens and Disease zones.
    Enemies: Sofiuifr turn owdmys oaby (Cnfkiuvwdgwp) or uyrg 3d8 Nwmfwlvy/Pseata/Padbiad, pubm 1 Clpgdhcmu
    Tcbbh, and ryncct Snuhewub (rnch bndafy on dtkourl).

So there is no stored answer left to protect, and the tests of it are gone with it (a fight saved under the older
rule starts fresh; nothing reads its ``court_allies``). What stays is everything that was never about the choice:

* ``test_the_court_survives_an_enemy_turn_and_a_reload`` -- the full table lifecycle: an enemy turn start tests
  that enemy, asks nobody anything, leaves the aura with its one start trigger and does not republish it, and
  every ally in the aura is still covered after the table's commit and reload.
* ``test_overlapping_courts_cover_every_ally_in_them`` -- two makers on one team, both creation orders: each maker
  is the other's ally, every ally in both auras is covered, and two Courts halve a packet once, not twice.
* the three stepping tests -- the table's own ``auto_step`` path, where the Court must never put a question to
  anybody, for a hand-played maker, an AI maker and an \"Ask me\" maker.

Every fight here is a real ``CombatService`` + ``TabletopService`` match from real compiled Factory sheets, and the
Court is raised through the table's own menu -- never by poking the engine.
"""

from __future__ import annotations

import json

import pytest

from combat.ext import disease
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT
from tests.test_auto89f1_disease import (ALLY, CRAWLING_KEY, COURT, COURT_CHOICE, FOE, MARK, OUTSIDER, SOW,
                                         TEAMS, WARDEN, _bundle, _court_questions, _court_zone, _disease_bases,
                                         _end_turn, _engine, _raise_court, _session, _turn_of)
from tests.test_auto89f1_disease import _roster as _older_module_roster

SEED = "AUTO89R1F1-COURT"
# A second Disease cultivator on the Warden's own team, so two Courts of the Crawling Fever can overlap.
SEPTIC = "actor:factory.f1-septic"
# Every ally and both makers stand inside both auras, and so does the Foe, so it is tested by both Courts'
# turn-start saves. All cells are free on battlefield:factory_pillar_arena (the fixture asserts this).
PLACES = {WARDEN: {"x": 2, "y": 6}, SEPTIC: {"x": 4, "y": 6}, ALLY: {"x": 3, "y": 6},
          OUTSIDER: {"x": 5, "y": 6}, FOE: {"x": 6, "y": 6}, MARK: {"x": 6, "y": 8}}
# This file's own roster: a *copy* of the older module's TEAMS plus the second maker, never the shared dictionary
# itself. Mutating the imported one would add a sixth actor to a primary roster that this module builds six
# bundles for but test_auto89f1_disease builds only five for, which its own _start then rejects as
# C3C_DYNAMIC_ROSTER_UNKNOWN. pytest imports the two files under different module names (there is no
# tests/__init__.py), so that corruption can hide until anything imports them as one package -- see
# test_this_files_roster_does_not_touch_the_older_modules_own.
COURT_TEAMS = {**TEAMS, SEPTIC: "team:factory"}


def _roster(*, second_maker=False, ask_maker=False, stable_concentration=False):
    warden = _bundle([*_disease_bases(), SOW, COURT], WARDEN, "Fever Warden", attack_bonus=100,
                     con_score=30 if stable_concentration else None)
    if ask_maker:  # the sheet's Reactions setting "Ask me": the player answers this character's own prompts
        warden["reaction_plan"] = {**warden["reaction_plan"], "mode": "ask", "ask": True}
    roster = [
        warden,
        _bundle([*_disease_bases(), SOW, COURT], SEPTIC, "Second Warden", attack_bonus=100) if second_maker else
        _bundle([], SEPTIC, "Second Warden", no_base=True, armor_class=2),
        _bundle([], ALLY, "Fever Ally", no_base=True, armor_class=2),
        _bundle([], OUTSIDER, "Second Ally", no_base=True, armor_class=2),
        _bundle([*_disease_bases(), SOW], FOE, "Bloat", attack_bonus=100),
        _bundle([], MARK, "Wasting Hand", no_base=True, armor_class=2),
    ]
    return [b for b in roster if b]


def _start(root, *, second_maker=False, ask_maker=False, positions=None, maker_mode="MANUAL", control_modes=None,
           stable_concentration=False):
    combat = CombatService(ROOT, root)
    table = TabletopService(combat, root)
    # Only the Warden may be handed to the table's own stepping: the manual helpers that walk the initiative
    # (``_turn_of``/``_end_turn``) need an ``end_turn`` candidate, which an AI-controlled actor's menu does not carry.
    modes = control_modes if control_modes is not None else {
        WARDEN: maker_mode, SEPTIC: "MANUAL", ALLY: "MANUAL", OUTSIDER: "MANUAL", FOE: "MANUAL", MARK: "MANUAL"}
    mid = combat._finish_factory_match(
        _roster(second_maker=second_maker, ask_maker=ask_maker, stable_concentration=stable_concentration),
        list(COURT_TEAMS), COURT_TEAMS, positions or PLACES,
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"],
        [WARDEN, SEPTIC], [FOE, MARK], control_modes=modes,
        match_seed=SEED, display_name="AUTO89r1f1 Court", maximum_rounds=20)["match_id"]
    return combat, table, mid


def _fight(root, **kw):
    return _start(root, **kw)


def test_this_files_roster_does_not_touch_the_older_modules_own():
    """This module adds a sixth Disease cultivator to its roster, and it must do that on a copy.

    ``TEAMS`` is imported from ``test_auto89f1_disease``, whose own ``_start`` builds five bundles and passes
    ``list(TEAMS)`` as its primary roster. Writing ``SEPTIC`` into the imported dictionary would leave that older
    module with a six-actor primary roster and no template for the sixth, which
    ``gate2_engine._create_match`` rejects as ``C3C_DYNAMIC_ROSTER_UNKNOWN`` -- silently breaking valid tests in
    another file. The corruption hides in an ordinary combined run because pytest imports the two files under
    different module names (there is no ``tests/__init__.py``), so each gets its own ``TEAMS``; it appears as soon as
    both are imported as one package, which is what importing them under ``tests.`` does.
    """
    import sys

    # the module object this file's TEAMS was imported from, whatever name pytest gave that module
    owner = next(mod for mod in list(sys.modules.values())
                 if getattr(mod, "TEAMS", None) is TEAMS and getattr(mod, "__name__", "").endswith("test_auto89f1_disease"))
    assert owner.__name__ != __name__, "this test must live in the module that owns the second maker"
    assert SEPTIC not in TEAMS, "this file added its second maker to the older module's roster"
    assert SEPTIC in COURT_TEAMS, "this file's own roster must carry the second maker"
    assert COURT_TEAMS is not TEAMS, "this file must extend a copy, never the shared dictionary"
    assert COURT_TEAMS[SEPTIC] == TEAMS[WARDEN], "the second maker fights on the Warden's own team"

    # the older module's own roster still matches the bundles its own _start builds for it
    assert len(_older_module_roster()) == len(TEAMS)
    assert len(_roster(second_maker=False)) == len(COURT_TEAMS)
    assert sorted(b["actor_id"] for b in _roster(second_maker=True)) == sorted(COURT_TEAMS)


def _start_triggers(engine, owner_id):
    """The start-of-turn triggers on the aura ``owner_id`` raised. The Bible's Court has exactly one: "Enemies:
    Starting turn inside save (Constitution) ..." (18_disease.md)."""
    zone = next((z for z in disease._zones_of(engine, CRAWLING_KEY) if z.owner_id == owner_id), None)
    if zone is None:
        return []
    return [t for t in (zone.trigger_profile or {}).get("triggers") or [] if "start" in (t.get("on") or [])]


def _published(engine):
    """Every ZONE_CREATED publication of a Court aura, in order."""
    return [(e.payload or {}).get("zone", {}).get("zone_id")
            for e in engine.events if e.event_type == "ZONE_CREATED"
            and COURT in str((e.payload or {}).get("zone", {}).get("source_definition_id", ""))]


def _tested_the_foe(engine):
    """The Court's own start trigger fired on the Foe: the printed enemy save was really made."""
    return any(e.event_type == "PASSIVE_TRIGGERED" and COURT in str(e.source_definition_id) and FOE in e.target_ids
               for e in engine.events)


# ----------------------------------------------------------------------------------------- the table lifecycle
def test_the_court_survives_an_enemy_turn_and_a_reload(tmp_path):
    """The whole printed lifecycle, end to end: the maker raises the Court and is asked nothing, an enemy then
    starts its turn inside the aura and is tested by it, and that turn asks nobody anything and leaves the aura as
    it found it.

    The bug this catches: an enemy turn start that re-runs the Court's setup -- a second start trigger, a
    republished aura, or a question put to the maker on somebody else's turn -- and a Court whose allies lose
    their benefits across the table's commit and reload.
    """
    combat, table, mid = _fight(tmp_path)
    asked = _raise_court(table, mid, state=_walk_to(table, combat, mid, WARDEN))
    # Bible, 18_disease.md, "Allies: ...": no ally is chosen, so raising the Court asks nothing
    assert _court_questions(asked) == [], asked
    engine = _engine(combat, mid)
    assert "court_allies" not in (_court_zone(engine).trigger_profile or {}), _court_zone(engine).trigger_profile
    published = _published(engine)

    # An enemy starts its turn inside the aura. Every question the table asks across that turn start is collected.
    during_enemy_turn: list[dict] = []
    for _ in range(14):
        state = table.state(mid)
        if state["menu"]["actor_id"] == FOE:
            break
        during_enemy_turn.extend(_end_turn(table, mid, state, lambda prompt: during_enemy_turn.append(prompt) and None))
    else:
        raise AssertionError("the Foe never came up")

    assert _court_questions(during_enemy_turn) == [], \
        "the maker was asked about its Court during an enemy's turn: " + json.dumps(_court_questions(during_enemy_turn))
    engine = _engine(combat, mid)
    assert _start_triggers(engine, WARDEN) != [], "the Court's own start trigger went missing"
    assert len(_start_triggers(engine, WARDEN)) == 1, \
        f"the Court gained a second start trigger: {_start_triggers(engine, WARDEN)}"
    assert _published(engine) == published, "an enemy's turn start republished the aura"

    # the printed save still works: the enemy is still tested by the aura when it starts its turn inside it
    assert _tested_the_foe(engine), "the Foe standing its turn inside the Court was never tested by it"

    # and every ally in the aura is still covered after the table's own commit and reload (Bible: "Allies:", so
    # nobody is chosen and the maker is not among them)
    reloaded = _engine(combat, mid)
    assert disease.court_covers(reloaded, reloaded.state.actors[ALLY]) is True
    assert disease.court_covers(reloaded, reloaded.state.actors[OUTSIDER]) is True
    assert disease.court_covers(reloaded, reloaded.state.actors[WARDEN]) is False
    assert disease.court_covers(reloaded, reloaded.state.actors[FOE]) is False
    assert _session(combat, mid).verify()["status"] == "PASS"


# ----------------------------------------------------------------------------------------- overlapping Courts
@pytest.mark.parametrize("first_maker", [WARDEN, SEPTIC])
def test_overlapping_courts_cover_every_ally_in_them(tmp_path, first_maker):
    """Two Disease cultivators on one team, two overlapping Courts, either creation order.

    Bible, 18_disease.md, Court of the Crawling Fever: "Allies: Advantage vs Disease, Resistance to
    Poison/Necrotic, and Immunity to your tokens and Disease zones." Each maker is the other maker's ally and
    stands in the other's aura, so both are covered; every other ally in the auras is covered whichever Court
    comes first in the area list; and a creature in two Courts has Resistance once, so a packet is halved once.

    The bug this catches: one Court hiding the other (the answer depending on which was raised first), a maker
    counted as its own ally, or two Courts quartering a packet.
    """
    from combat import typed_reactions

    combat, table, mid = _fight(tmp_path / first_maker, second_maker=True)
    second = SEPTIC if first_maker == WARDEN else WARDEN

    for maker in (first_maker, second):
        assert _court_questions(_raise_court(table, mid, state=_turn_of(table, mid, maker))) == []
    engine = _engine(combat, mid)
    wards = [z for z in disease._zones_of(engine, CRAWLING_KEY) if z.owner_id in (WARDEN, SEPTIC)]
    assert len(wards) == 2, wards
    for zone in wards:
        assert disease._inside(zone, engine.state.actors[ALLY]), "the fixture must put the ally inside both auras"
        assert disease._inside(zone, engine.state.actors[second]), "the fixture must put both makers inside both auras"

    # each maker is covered by the other maker's Court, never by its own
    for maker in (WARDEN, SEPTIC):
        assert disease.court_covers(engine, engine.state.actors[maker]) is True, maker
        assert disease._sheltered(engine, engine.state.actors[maker]) is True, maker
    assert disease.court_shields(engine, WARDEN, engine.state.actors[SEPTIC]) is True
    assert disease.court_shields(engine, SEPTIC, engine.state.actors[WARDEN]) is True
    assert disease.court_shields(engine, WARDEN, engine.state.actors[WARDEN]) is False
    assert disease.court_shields(engine, SEPTIC, engine.state.actors[SEPTIC]) is False
    # every other ally in the auras is covered; an enemy in them never is
    for ally in (ALLY, OUTSIDER):
        assert disease.court_covers(engine, engine.state.actors[ally]) is True, ally
        assert disease._sheltered(engine, engine.state.actors[ally]) is True, ally
    assert disease.court_covers(engine, engine.state.actors[FOE]) is False

    # "Resistance to Poison/Necrotic": halved once in two auras, and an enemy in them takes the whole packet
    sow = next(a for a in engine.state.actors[SEPTIC].action_ids if a.endswith(SOW))
    for ally in (ALLY, OUTSIDER):
        assert typed_reactions.defend(engine, engine.state.actors[ally], 12, "NECROTIC", sow, SEPTIC) == 6, ally
        assert typed_reactions.defend(engine, engine.state.actors[ally], 12, "POISON", sow, SEPTIC) == 6, ally
    assert typed_reactions.defend(engine, engine.state.actors[FOE], 12, "NECROTIC", sow, SEPTIC) == 12

    # and the overlap survives the table's commit and reload
    assert _session(combat, mid).verify()["status"] == "PASS"


# ----------------------------------------------------------------------------------------- the AI-step path
AI_MODES = {actor: "LOCAL_AUTO" for actor in COURT_TEAMS}
# The Warden is the one actor a test drives by hand; every other fighter is handed to the table's own stepping. A
# stepping test that leaves anybody on MANUAL proves nothing: ``CombatService.auto_step`` returns
# ``AWAITING_NON_AUTO_CONTROL`` for that actor and commits no intent at all, so no turn ever comes round.
STEPPED_MODES = {**AI_MODES, WARDEN: "MANUAL"}


def _walk_to(table, combat, mid, actor, *, answer=lambda prompt: None, limit=40):
    """Advance the fight to ``actor``'s turn, whichever way each fighter is controlled.

    A hand-played fighter's menu carries an ``end_turn`` entry and is advanced through the table; an AI-controlled
    one has no such entry (``table.state`` returns an empty menu for it), so it is advanced by
    ``CombatService.auto_step`` -- which is what the table itself uses to step a fight.
    """
    for _ in range(limit):
        state = table.state(mid)
        if state["menu"]["actor_id"] == actor:
            return state
        if "end_turn" in state["menu"]:
            _end_turn(table, mid, state, answer)
        elif combat.auto_step(mid).get("status") != "COMMITTED":
            return None
    return None


def _step_until_actor(combat, mid, actor, *, limit=40):
    """Real Local Auto steps until ``actor`` is the one whose turn it is."""
    for _ in range(limit):
        if _engine(combat, mid).state.current_actor_id == actor:
            return True
        if combat.auto_step(mid).get("status") != "COMMITTED":
            return False
    return False


def _court_question_result(result):
    """An ``auto_step`` result that stopped the fight to ask the retired Court question."""
    return result.get("status") == "AWAITING_REACTION" and (
        (result.get("reaction_context") or {}).get("reaction_source_id") == COURT_CHOICE
        or "joins your Court" in json.dumps(result, default=str))


def test_the_table_steps_a_fight_and_the_court_never_asks_anybody(tmp_path):
    """The AI-step path, with the fight actually moving.

    The maker raises its Court on its own turn through the table's own menu; every other fighter is under Local AI,
    so the steps below commit real intents and turns really come round -- including an enemy starting its turn
    inside the Court. Checked against committed state after every step: the aura never gains a second start
    trigger, and no Court question is ever put to anybody (Bible, 18_disease.md: the Court's allies are everyone
    in the aura, so there is nothing to ask).
    """
    combat, table, mid = _fight(tmp_path / "auto-once", control_modes=STEPPED_MODES)
    asked = list(_raise_court(table, mid, state=_walk_to(table, combat, mid, WARDEN)))
    engine = _engine(combat, mid)
    _court_zone(engine)  # the aura is really up

    committed = 0
    for _ in range(30):
        state = table.state(mid)
        if state["menu"]["actor_id"] == WARDEN:
            _end_turn(table, mid, state, lambda prompt: asked.append(prompt) and None)
            continue
        result = combat.auto_step(mid)  # everyone else: the table steps it
        assert not _court_question_result(result), result
        committed += 1 if result.get("status") == "COMMITTED" else 0
        engine = _engine(combat, mid)
        if not any(z.owner_id == WARDEN for z in disease._zones_of(engine, CRAWLING_KEY)):
            break  # the maker let its Court go; there is nothing left to protect
        assert len(_start_triggers(engine, WARDEN)) == 1, f"the Court gained a second start trigger: {_start_triggers(engine, WARDEN)}"

    assert committed, "no Local Auto step committed anything: the fighters were not under AI control"
    assert _court_questions(asked) == [], "the maker was asked about its Court"
    engine = _engine(combat, mid)
    # an enemy really did start a turn inside the Court while the table was stepping it
    assert _tested_the_foe(engine), "stepping never reached an enemy turn start inside the Court"
    assert _session(combat, mid).verify()["status"] == "PASS"


def test_an_ai_makers_court_covers_every_ally_in_it_while_the_table_steps(tmp_path):
    """An AI maker on the AI-step path.

    Every fighter is under Local AI, so the fight really is being stepped by the table. When the maker's turn comes
    round, raising the Court needs no answer from anybody (Bible, 18_disease.md, "Allies: ..."): every ally
    standing in the aura is covered, and the whole thing is committed through the service's own intent path and
    reloaded. Stepping then continues and the Court stays as it was raised.

    The raise itself is submitted as the intent the maker's own legal candidates offer rather than left to the Local
    AI policy, because that policy does not select the Court in this fixture (measured: 90 committed steps, never
    raised). The storage and the commit are the production path either way.
    """
    from combat.gate2_runtime_models import ActionIntent

    # This checks a standing Court, so compile a Constitution modifier that passes the fixture's damage checks.
    # A separate regression retains the ordinary maker and checks that a failed save ends the Court.
    combat, table, mid = _fight(tmp_path / "ai-maker", control_modes=AI_MODES, stable_concentration=True)
    assert _step_until_actor(combat, mid, WARDEN), "the maker's own turn never came up under Local AI"

    session = combat._load_session(mid)
    assert WARDEN not in session.engine.typed_ask_reactors, "an AI maker must not be enrolled as a player to ask"
    candidate = next(c for c in session.engine.legal_candidates()
                     if c.display_name == "Court of the Crawling Fever" and c.actor_id == WARDEN)
    session.submit_intent(ActionIntent(intent_id="auto89r2f1-court", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=candidate.actor_id, target_ids=candidate.target_ids,
                                       destination=candidate.destination),
                          primary_decision_record=None, reaction_provider=None)

    engine = _engine(combat, mid)
    zone = _court_zone(engine)
    assert "court_allies" not in (zone.trigger_profile or {}), zone.trigger_profile  # nothing was answered or stored
    inside = [a.entity_id for a in engine.state.actors.values()
              if a is not engine.state.actors[WARDEN] and a.team_id == engine.state.actors[WARDEN].team_id
              and a.active and disease._inside(zone, a)]
    assert inside, "the fixture must put at least one ally inside the Court"
    for ally in inside:  # each one really has the printed benefits through a commit and reload
        assert disease.court_covers(_engine(combat, mid), _engine(combat, mid).state.actors[ally]) is True, ally
    assert disease.court_covers(engine, engine.state.actors[FOE]) is False  # an enemy is not an ally

    committed = 0
    for _ in range(12):
        result = combat.auto_step(mid)
        assert not _court_question_result(result), result
        if result.get("status") == "COMMITTED":
            committed += 1
    assert committed, "stepping stopped after the AI raised its Court"
    engine = _engine(combat, mid)
    assert engine.state.actors[WARDEN].concentration is not None
    assert len(_start_triggers(engine, WARDEN)) == 1, f"the Court gained a second start trigger: {_start_triggers(engine, WARDEN)}"
    assert _session(combat, mid).verify()["status"] == "PASS"


def test_an_ask_me_court_maker_is_asked_nothing_about_it_while_the_table_steps_the_fight(tmp_path):
    """A maker whose sheet says "Ask me" is a player playing it, and the Court still has nothing to ask that
    player: the Bible's allies are everyone in the aura (18_disease.md, "Allies: ..."). Neither raising the Court
    nor any AI step while it stands puts a Court question to anybody.

    The bug this catches: the retired "allies you choose" question coming back for the one kind of maker that is
    asked about its own abilities.
    """
    combat, table, mid = _fight(tmp_path / "ask-me-step", ask_maker=True, control_modes=STEPPED_MODES)
    during = list(_raise_court(table, mid, state=_walk_to(table, combat, mid, WARDEN)))
    assert _court_questions(during) == [], during
    engine = _engine(combat, mid)
    _court_zone(engine)  # the aura is really up

    committed = 0
    for _ in range(24):
        state = table.state(mid)
        if state["menu"]["actor_id"] == WARDEN:
            _end_turn(table, mid, state, lambda prompt: during.append(prompt) and None)
            continue
        result = combat.auto_step(mid)
        committed += 1 if result.get("status") == "COMMITTED" else 0
        during.extend([result["reaction"]] if result.get("status") == "AWAITING_REACTION" else [])

    assert committed, "no Local Auto step committed anything: the fighters were not under AI control"
    assert not [p for p in during if (p.get("context") or {}).get("reaction_source_id") == COURT_CHOICE], \
        "the table put a Court question to an Ask me player"
    engine = _engine(combat, mid)
    if any(z.owner_id == WARDEN for z in disease._zones_of(engine, CRAWLING_KEY)):  # unless its maker let it go
        assert len(_start_triggers(engine, WARDEN)) == 1, f"the Court gained a second start trigger: {_start_triggers(engine, WARDEN)}"
    assert _session(combat, mid).verify()["status"] == "PASS"
