"""STAMINABOUNDS1: a Stamina Guard that soaks a hit to 0 leaves every fighter's resources in bounds.

The post-deploy playtest of 9e1403a3ef stalled in round 2. The seat runner stopped on
"resource out of bounds: resource:core.stamina" during the AI seat's automatic turn, and
nothing after sequence 66 was committed.

The fighter out of bounds is the defender, not the fighter whose turn it is. A Body Refining
character with the Protection sphere owns Living Bulwark Body. Its reward for a Stamina Guard
that reduces a hit to 0 returns Stamina once per round. That reward was written straight into
the pool, past the maximum when the pool was full or nearly full, and the engine's bounds
check then stopped the attacker's action. This is the smallest typed state with those
features: one such defender at full Stamina and one attacker. Synthetic sheets only.
"""
import pytest

from combat.ext import br_variants as bv
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from tests import stamina_guard_support as support
from tests import test_body_refining_riders as riders
from tests.body_refining_support import ROOT

FOE, GUARD, IRON, WARD = support.FOE, support.GUARD, support.IRON, support.WARD
LIVING_BULWARK = "tianxia.brvariant.protection.living-bulwark-body"
PROTECTION = "tianxia.sphere.protection"
REWARD = 4
STAMINA = bv.STAMINA

# The dice of the guard reward timing tests: the attacker goes first and hits, and the guard's soak dice roll high.
fixed_dice = support.fixed_dice


def _out_of_bounds(engine):
    """Every resource of every fighter that the engine's own bound (ActorState.validate_bounds) refuses."""
    seen = []
    for actor in engine.state.actors.values():
        for resource_id, held in sorted(actor.resources.items()):
            maximum = actor.resource_maximums.get(resource_id)
            retained = actor.turn_flags.get("resource_round_retained_excess:" + resource_id, 0)
            if maximum is None or not 0 <= held <= max(maximum, retained):
                seen.append(f"{actor.display_name} ({actor.entity_id}) holds {held} of {resource_id}, "
                            f"allowed 0..{maximum}")
    return seen


def test_a_hit_soaked_to_zero_commits_and_leaves_every_resource_in_bounds(tmp_path, fixed_dice):
    document = support._fighter("Ward", sphere="protection", features=[IRON, GUARD])
    # The stalled defender's bonus. The guard spends about one Stamina per 5.5 damage, so a light hit costs less than this.
    document["identity"]["proficiency_bonus"] = REWARD
    rows, mine = riders.variants(document, actor_id=WARD)
    assert LIVING_BULWARK in [row.get("feature_id") for row in rows], [row.get("feature_id") for row in rows]
    foe = compile_character(support._fighter("Attacker"), actor_id=FOE)
    combat, table, mid = support._table_fight(tmp_path, mine, foe=foe)
    before = combat._load_session(mid).engine
    ward = before.state.actors[WARD]
    full = ward.resource_maximums[STAMINA]
    start = len(before.events)
    assert before.state.current_actor_id == FOE, before.state.initiative_order
    assert ward.resources[STAMINA] == full > 0, f"{ward.display_name} starts at {ward.resources[STAMINA]}/{full} Stamina"

    try:
        support._play(table, mid, target=WARD, source_suffix=".natural.unarmed_strike")
    except ValueError as error:  # the engine's bounds check raises pydantic's ValidationError, a ValueError
        pytest.fail(f"The attack did not commit. {ward.display_name} ({WARD}) began it at {full}/{full} of {STAMINA} "
                    f"and owns the reward that returns {REWARD}. {type(error).__name__}: {error}")

    after = CombatService(ROOT, tmp_path)._load_session(mid).engine
    events = after.events[start:]
    observed = support._observed(events, ())
    guards = [e for e in events if e.event_type == "REACTION_RESOLVED" and e.source_definition_id == GUARD
              and e.actor_id == WARD]
    assert len(guards) == 1 and guards[0].payload["pending_after"] == 0, observed
    gains = [e for e in events if e.event_type == "RESOURCE_GAINED" and e.actor_id == WARD
             and e.payload.get("resource_id") == STAMINA]
    assert len(gains) == 1 and gains[0].source_definition_id == LIVING_BULWARK, observed
    spend, reward = guards[0].payload["spend"], gains[0].payload["requested"]
    assert reward == REWARD and 0 < spend < reward, (
        f"the reward ({reward}, expected {REWARD}) must be larger than the guard's spend ({spend}), "
        f"or full Stamina is never passed and this proves nothing; {observed}")
    assert gains[0].payload["gained"] == spend and gains[0].payload["current"] == full, (gains[0].payload, observed)
    assert after.state.actors[WARD].resources[STAMINA] == full, (after.state.actors[WARD].resources, observed)
    assert not _out_of_bounds(after), f"{_out_of_bounds(after)}; {observed}"


def test_the_stamina_reward_is_paid_through_the_engines_one_gain_rule():
    rows, _ = riders.variants(riders.sphere(PROTECTION))
    actor = riders.make_actor(resources={STAMINA: 3})
    engine = riders.make_engine(rows, actor)
    asked = []
    engine._gain_resource = lambda target, resource, amount, source: asked.append(
        (target.entity_id, resource, int(amount), source))

    bv.rider_guard_zero(engine, "REACTION_RESOLVED", {"actor_id": riders.ACTOR,
                                                      "payload": {"pending_after": 0, "spend": 1}})

    seen = (f"{actor.display_name} ({actor.entity_id}) holds {actor.resources[STAMINA]} of {STAMINA}; "
            f"gain rule asked {asked}; events {engine.events}")
    assert asked == [(riders.ACTOR, STAMINA, bv._pb(engine, riders.ACTOR), LIVING_BULWARK)], seen
    assert actor.resources[STAMINA] == 3, f"the rider wrote the pool itself: {seen}"
    assert not [event for event in engine.events if event[0] == "RESOURCE_GAINED"], f"hand-made event: {seen}"
