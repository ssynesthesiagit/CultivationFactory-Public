"""Neutral people in a fight: nobody's enemy and nobody's ally, until they take a side."""

import json

from combat.gate2_runtime_models import ActionIntent
from combat.gate3_reducer import Gate3EventReducer
from combat.gate5_service import CombatService
from combat.relation_models import NEUTRAL_TEAM, RelationChange
from combat.relations import command_candidate, turn_sides
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, ROOT, duel, give, sheet, use
from tests.tabletop_support import ALLY as FRIEND, LEFT, PROJECTS, RIGHT

CLAP, STOMP = "TAL_BRUTE_THUNDEROUS_CLAP", "TAL_BRUTE_EARTHQUAKE_STOMP"  # "enemies only", "all creatures other than you"
FURNACE = "tianxia.talent.alchemy.world_within_the_furnace_sovereign_furnace"  # mends allies, burns enemies who start there
HEAT = "tianxia.talent.magma.volcanic_control_siege_arts#furnace_mantle"  # heat for each enemy who comes close


def take_side(engine, actor_id, team_id):
    """What the "On which side" buttons of the table do (CombatService.change_side)."""
    change = RelationChange(kind="ACTOR_SIDE", subject=actor_id, other=team_id)
    c = command_candidate(engine, change)
    engine.execute_intent(ActionIntent(intent_id=f"i-{team_id}", decision_id=c.decision_id, candidate_id=c.candidate_id,
                                       state_version=c.state_version, actor_id=c.actor_id, relation_change=change))


def hurt_by(button, side):
    engine = duel([CLAP, STOMP], ally_mids=[], cl=17, dc=30)
    give(engine, "actor:factory.h1", focus=1)
    take_side(engine, ALLY, side)
    return {target for event in use(engine, button) if event.event_type == "DAMAGE_COMMITTED" for target in event.target_ids}


def test_a_neutral_is_spared_what_hits_enemies_and_hurt_by_what_hits_everybody():
    assert hurt_by("Thunderous Clap", NEUTRAL_TEAM) == {FOE}
    assert hurt_by("Earthquake Stomp — Hits bystanders too: Factory character", NEUTRAL_TEAM) == {FOE, ALLY}


def test_who_turns_on_you_is_an_enemy_at_once():
    assert hurt_by("Thunderous Clap", "team:opponents") == {FOE, ALLY}


def hp_after_a_turn_beside(side):
    fight = Fight([FURNACE, HEAT], cl=20, primary="qi", allies=[], qi=30)
    me, one = fight.me.position, fight.ally
    one.team_id = side or one.team_id
    use(fight.e, f"World Within the Furnace: Burn Away Dross at {me.x},{me.y}")
    one.maximum_hp, one.current_hp = 2000, 1000
    fight.e.end_turn()
    while fight.e.deciding_actor() is not one:
        fight.e.end_turn()
    fight.e.end_turn()
    return one.current_hp - 1000


def test_a_neutral_is_neither_healed_nor_burned_beside_you():
    assert hp_after_a_turn_beside(None) > 0
    assert hp_after_a_turn_beside(NEUTRAL_TEAM) == 0
    assert hp_after_a_turn_beside("team:opponents") < 0


def test_a_friend_goes_over_when_the_hero_is_down_to_half_and_only_once(tmp_path):
    for name in ("left", "ally", "right"):
        document = sheet([])
        document["identity"]["display_name"] = name.title()
        path = tmp_path / "character_sheets" / f"{PROJECTS[name]}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(document))
    begun = CombatService(ROOT, tmp_path).create_factory_match(
        project_ids=[PROJECTS["left"], PROJECTS["ally"]], opponent_actor_ids=[RIGHT], control_modes=dict.fromkeys((LEFT, FRIEND, RIGHT), "MANUAL"),
        turns={FRIEND: {"team": "team:opponents", "when": LEFT}})["match_id"]

    engine = CombatService(ROOT, tmp_path)._load_session(begun).engine  # a fight read back from disk still knows who will turn

    def side_as_a_turn_begins():
        engine._system_start_turn()
        return engine.state.actors[FRIEND].team_id

    assert side_as_a_turn_begins() == "team:factory"
    engine.state.actors[LEFT].current_hp = engine.state.actors[LEFT].maximum_hp // 2
    before, first = engine.state.model_copy(deep=True), len(engine.events)
    assert side_as_a_turn_begins() == "team:opponents"
    for event in engine.events[first:]:  # the fight played again from its events: over by themselves, and only this once
        Gate3EventReducer().apply_event(before, event)
    assert (before.actors[FRIEND].team_id, before.turns) == ("team:opponents", {})
    take_side(engine, FRIEND, "team:factory")
    assert side_as_a_turn_begins() == "team:factory"


def test_two_go_over_at_the_same_moment_and_nobody_who_is_down():
    """Catches: the fight that was over, or stopped for good, as the first of the two left a side with nobody standing; a dying friend who joins the enemy."""
    engine = duel([], ally_mids=[])
    me, ally, foe = (engine.state.actors[i] for i in (ME, ALLY, FOE))
    me.team_id = ally.team_id = "team:factory"
    foe.team_id = "team:opponents"
    engine.state.turns = {ALLY: {"team": "team:opponents", "when": ME}, FOE: {"team": "team:factory", "when": ME}}
    me.current_hp, me.active = 0, False
    ally.life_state = "DYING"
    foe.life_state = "STABLE"
    turn_sides(engine)
    assert (ally.team_id, foe.team_id) == ("team:factory", "team:opponents")
    ally.life_state = foe.life_state = None
    turn_sides(engine)
    assert (ally.team_id, foe.team_id, engine.state.terminal_result) == ("team:opponents", "team:factory", None)
