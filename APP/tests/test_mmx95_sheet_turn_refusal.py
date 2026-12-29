"""MMX95: the pop-out sheet was told "It is not <name>'s turn to act." for an action the table would
have accepted (owner playtest 2026-10-03 23:01, live round 24, 42e43e14).

These service tests check the unchanged server contract, separately from client regressions:

  1. An ordinary legal action commits, and repeating its obsolete decision is refused as stale.
     This does not create a client placement or exercise multiple windows.
  2. Every refusal states its real cause. TABLETOP_STALE, TABLETOP_PENDING and TABLETOP_NOT_YOUR_TURN
     are three different problems and each says so.

MMX95f1 review fix. The review found the augment half of the claim below was unsupported, and these
tests now check the real thing. combat/tabletop.py _augment_button() emits ``augment: True`` and NO
``shape``, so an augment never matched the client's ``if (button.shape && button.variant_of)`` branch;
it goes down the ordinary action path, where its own free toggle candidate is submitted. The claim
that augment clicks "committed nothing" was wrong: the dead lookup MMX95 added could not have run.
What is real is that a client's augment press submits exactly one toggle candidate, in both
directions, so ``test_the_real_augment_toggle_turns_it_on_and_off`` drives the engine and the
fixture-drift test keeps the JavaScript regression honest about the payload it is handed.
"""

import json

import pytest

from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopError, TabletopService
from tests.test_factory_live_match import _install, ROOT
from tests.placement_support import act_with_square


def table_match(tmp_path):
    for side in ("left", "right"):
        _install(tmp_path, side)
    combat = CombatService(ROOT, tmp_path)
    combat.tabletop_maps.save({"display_name": "MMX95 yard", "width_squares": 12, "height_squares": 8,
        "walls": [], "starts": {"team1": [[3, 4]], "team2": [[4, 4]]}})
    modes = {FACTORY_ACTOR_PREFIX + side: "MANUAL" for side in ("left", "right")}
    view = combat.create_factory_match(project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"],
        control_modes=modes, match_seed="MMX95-TABLE")
    return combat, TabletopService(combat, tmp_path), view["match_id"]


def first_action(table, mid):
    """The menu's first non-move action group that asks nothing back, as a client would read it."""
    state = table.state(mid)
    menu = state["menu"]
    group = next(g for g in menu["actions"] if g["options"] and g["label"] != "Ready")
    return state, menu, group


# ---------------------------------------------------------------- unchanged server decision contract

def test_a_legal_service_action_commits_and_its_old_decision_is_stale(tmp_path):
    """Unchanged server contract; no client placement or second window is created here."""
    combat, table, mid = table_match(tmp_path)
    state, menu, group = first_action(table, mid)

    candidates = {option["candidate_id"] for option in group["options"]}
    assert candidates, "the action group offers legal candidates"

    # Submit an ordinary candidate from the current service menu.
    result = table.act(mid, group["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"],
                       state["last_sequence"], source=group['source_definition_id'], destination=group['options'][0].get('destination'))
    assert result["status"] == "COMMITTED"

    # And the table afterwards agrees the fight moved on -- so a refusal on the NEXT request is
    # stale-state, not a turn.
    state2 = table.state(mid)
    assert state2["menu"]["decision_id"] != menu["decision_id"]
    with pytest.raises(TabletopError) as stale:
        table.act(mid, group["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"],
                  state2["last_sequence"], source=group['source_definition_id'], destination=group['options'][0].get('destination'))
    assert stale.value.code == "TABLETOP_STALE"


def test_a_window_that_is_behind_is_told_the_table_moved_on_not_that_the_turn_ended(tmp_path):
    """What the browser said instead: "It is not Tabik Damu's turn to act." for a fighter mid-turn."""
    combat, table, mid = table_match(tmp_path)
    state, menu, group = first_action(table, mid)
    table.act(mid, group["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"],
              state["last_sequence"], source=group['source_definition_id'], destination=group['options'][0].get('destination'))

    # A second window still holds the decision it read before that commit.
    with pytest.raises(TabletopError) as refused:
        table.act(mid, group["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"],
                  state["last_sequence"], source=group['source_definition_id'], destination=group['options'][0].get('destination'))
    assert refused.value.code == "TABLETOP_STALE"
    message = str(refused.value)
    assert "moved on" in message, message
    for wrong in ("turn to act", "not your turn", "turn to move"):
        assert wrong not in message, f"a stale window must not be told about turns: {message!r}"


def test_the_same_fighter_may_act_again_on_the_same_turn(tmp_path):
    """The guard that was mislabelled: it is the same turn, so the second action is simply legal."""
    combat, table, mid = table_match(tmp_path)
    state, menu, group = first_action(table, mid)
    table.act(mid, group["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"],
              state["last_sequence"], source=group['source_definition_id'], destination=group['options'][0].get('destination'))
    state2, menu2, group2 = first_action(table, mid)
    assert menu2["actor_id"] == menu["actor_id"], "the fighter did not lose the turn by acting"
    result = act_with_square(table, mid, state2, group2["options"][0]["candidate_id"])
    assert result["status"] == "COMMITTED"


# ---------------------------------------------------------------- every refusal names its real cause

def test_a_saved_question_is_reported_as_a_question_not_as_a_turn(tmp_path):
    """A pending Ask-me choice is a saved question; a different action says so, in those words."""
    combat, table, mid = table_match(tmp_path)
    state, menu, _ = first_action(table, mid)
    table._save_pending_action(mid, {"schema": "TabletopPendingAction.v2", "method": "act",
        "request": {"candidate_id": menu["actions"][0]["options"][0]["candidate_id"],
                    "decision_id": menu["decision_id"], "state_version": menu["state_version"], "after": 0},
        "reactions": [], "reaction": {"reaction": "Something", "context": {"reactor_id": menu["actor_id"]}}})

    group = next(g for g in menu["actions"] if g["options"])
    with pytest.raises(TabletopError) as pending:
        table.act(mid, "a-different-candidate", menu["decision_id"], menu["state_version"], 0, source='system:combat.turn')
    assert pending.value.code == "TABLETOP_PENDING"
    message = str(pending.value)
    assert "choice" in message or "question" in message, message
    assert "turn" not in message.lower(), f"a saved question is not a turn: {message!r}"


def test_an_ai_controlled_fighter_is_the_only_thing_reported_as_a_turn(tmp_path):
    combat, table, mid = table_match(tmp_path)
    state = table.state(mid)
    menu = state["menu"]
    actor = menu["actor_id"]
    group = next(g for g in menu["actions"] if g["options"])
    combat._load_session(mid)  # a readable session before the mode flips
    table.combat.set_controller_mode(mid, actor_id=actor, controller_mode="LOCAL_AUTO")

    with pytest.raises(TabletopError) as refused:
        table.act(mid, group["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"],
                  state["last_sequence"], source=group['source_definition_id'], destination=group['options'][0].get('destination'))
    assert refused.value.code == "TABLETOP_NOT_YOUR_TURN"
    assert "AI" in str(refused.value), str(refused.value)


def test_the_four_refusals_are_four_different_sentences(tmp_path):
    """A refusal the player cannot act on is the bug. Each cause must be distinguishable."""
    combat, table, mid = table_match(tmp_path)
    state, menu, group = first_action(table, mid)
    seen = set()

    with pytest.raises(TabletopError) as illegal:
        table.act(mid, "no-such-candidate", menu["decision_id"], menu["state_version"], 0, source='system:combat.turn')
    assert illegal.value.code == "TABLETOP_STALE"
    seen.add(str(illegal.value))

    with pytest.raises(TabletopError) as stale:
        table.act(mid, group["options"][0]["candidate_id"], "an-old-decision", menu["state_version"], 0, source=group['source_definition_id'], destination=group['options'][0].get('destination'))
    assert stale.value.code == "TABLETOP_STALE"
    seen.add(str(stale.value))

    # A saved Ask-me question is in play; a different action is the third distinct refusal.
    table._save_pending_action(mid, {"schema": "TabletopPendingAction.v2", "method": "act",
        "request": {"candidate_id": "the-question-this-window-is-answering",
                    "decision_id": menu["decision_id"], "state_version": menu["state_version"], "after": 0},
        "reactions": [], "reaction": {"reaction": "Something", "context": {"reactor_id": menu["actor_id"]}}})
    with pytest.raises(TabletopError) as pending:
        table.act(mid, group["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"], 0, source=group['source_definition_id'], destination=group['options'][0].get('destination'))
    assert pending.value.code == "TABLETOP_PENDING"
    seen.add(str(pending.value))

    actor = menu["actor_id"]
    table.combat.set_controller_mode(mid, actor_id=actor, controller_mode="LOCAL_AUTO")
    with pytest.raises(TabletopError) as ai:
        table.act(mid, group["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"], 0, source=group['source_definition_id'], destination=group['options'][0].get('destination'))
    assert ai.value.code == "TABLETOP_NOT_YOUR_TURN"
    seen.add(str(ai.value))

    assert len(seen) == 4, f"each cause says something different: {seen}"


# ---------------------------------------------------------------- the shape data the sheet relies on

def test_shaped_abilities_publish_talents_and_augments_in_separate_lists():
    """combat/zones.py _shaped is the contract the sheet path depends on: talent choices in
    "options", augment toggles in "augments", each carrying the button id the sheet sends back.

    Driven on the owner's own Darkness, so the contract is checked against real compiled data."""
    from tests.dark_duel_support import _engine

    engine, _ = _engine(["tianxia.talent.dark.darkness_augments_utility#clinging_darkness", "tianxia.talent.dark.eternal_darkness_shadow_walker",
                         "TAL_DARK_NUMBING_DARKNESS"])
    relevant = [action for action in engine.action_catalog.values()
                if (action.parameters or {}).get("zone_shape") or (action.parameters or {}).get("augment_toggle")]
    assert relevant, "Tabik's Darkness has shaping choices and augment toggles"

    menu = {"actor_id": "actor:factory.tabik", "manual": True,
            "actions": [{"source_definition_id": action.source_definition_id, "options": [{"candidate_id": "c"}]}
                        for action in relevant]}
    shapes = TabletopService._shapes(menu, engine)
    entries = [entry for rows in shapes.values() for entry in rows]
    assert entries, "the fight publishes a shape entry for the Darkness"

    for entry in entries:
        for talent in entry["options"]:
            assert talent["button_id"] and talent["button_id"].startswith("act:"), talent
            assert "talents" in talent, talent
        for augment in entry["augments"]:
            assert augment["button_id"] and augment["button_id"].startswith("act:"), augment
            assert "on" in augment, augment
        assert [row["button_id"] for row in entry["options"]] != [row["button_id"] for row in entry["augments"]]

    clinging = [row for entry in entries for row in entry["augments"] if row["name"] == "Clinging Darkness"]
    assert clinging, "Clinging Darkness is published as an augment toggle, not as a talent"
    assert clinging[0]["candidate_id"], "and it carries the free candidate that toggles it"


# ---------------------------------------------------------------- publication: a toggle's target must exist

# Every augment publishes a free toggle row that carries a typed effect, and the sheet resolves that
# row's target through the catalog (``augment_toggle`` -> the augmented action it turns on). The
# augmented base decides whether it is published at all: ``combat/action_publication.has_resolution``
# drops an action that runs nothing. A base whose area came only from words in its printed description
# compiled with no evidence of that area in the public copy, where the prose is scrambled, so the base
# dropped out of the catalog while its toggles -- which do carry effects -- stayed, and every one of
# them named an action the table no longer had.
#
# (base ability id, augment talent id): the augment's own talent, learned on an actor that also owns
# the ability it augments.
AUGMENT_TOGGLE_ACTORS = (
    ("DARK_BASE_DARKNESS", "tianxia.talent.dark.darkness_augments_utility"),
)


def _dangling_toggles(catalog):
    """Toggle rows whose target the catalog does not publish. Ids only: no printed wording is read."""
    return [action.source_definition_id for action in catalog.values()
            if (action.parameters or {}).get("augment_toggle")
            and action.parameters["augment_toggle"] not in catalog]


@pytest.mark.parametrize("base_id,augment_id", AUGMENT_TOGGLE_ACTORS)
def test_every_augment_toggle_names_an_action_the_catalog_still_publishes(base_id, augment_id):
    """The owner's own abilities, through the live harness. The public copy scrambles printed wording,
    which is exactly the copy where the base used to lose its zone and drop out."""
    from tests.h1_support import duel

    catalog = duel([base_id, augment_id], primary="Stamina", cl=10).action_catalog
    toggles = [action for action in catalog.values() if (action.parameters or {}).get("augment_toggle")]
    assert toggles, f"the actor for {base_id} compiled no augment toggles at all"
    assert not _dangling_toggles(catalog), (
        f"augment toggles name actions missing from the catalog: {_dangling_toggles(catalog)}")




# ---------------------------------------------------------------- the augment, with production's own payload

def _toggle_action(engine, needle):
    return next(action for action in engine.action_catalog.values()
                if (action.parameters or {}).get("augment_toggle")
                and (action.parameters or {}).get("augment_key")
                and needle in json.dumps(action.parameters, default=str).upper())


def test_the_real_augment_toggle_turns_it_on_and_off():
    """What a sheet press actually submits, in both directions, on the real engine: the augment's own
    free toggle candidate. The sheet advertises "turn on or off", so a press is a
    toggle and nothing else -- no cast, and no second press of the ability it augments."""
    from combat import loadout
    from combat.gate2_runtime_models import ActionIntent
    from tests.dark_duel_support import _engine, ME

    engine, _ = _engine(["tianxia.talent.dark.darkness_augments_utility#clinging_darkness"])
    toggle = _toggle_action(engine, "CLINGING")
    family = toggle.parameters["augment_toggle"]
    key = toggle.parameters["augment_key"]
    actor = engine.state.actors[ME]
    assert loadout.chosen(actor, family) in (None, []), "nothing is on to begin with"

    def press():
        candidate = next(c for c in engine.legal_candidates()
                         if c.source_definition_id == toggle.source_definition_id and c.actor_id == ME)
        assert candidate.candidate_id, "the toggle offers a free candidate"
        assert candidate.kind == "BONUS_ACTION", candidate.kind
        engine.execute_intent(ActionIntent(
            intent_id=f"augment-{engine.state.event_sequence}", decision_id=candidate.decision_id,
            candidate_id=candidate.candidate_id, state_version=candidate.state_version,
            actor_id=ME, target_ids=list(candidate.target_ids), destination=candidate.destination))
        return loadout.chosen(actor, family)

    assert press() == [key], "the first press turns it on"
    assert press() == [], "the second press turns it off"
    assert press() == [key], "and it can be turned on again"
