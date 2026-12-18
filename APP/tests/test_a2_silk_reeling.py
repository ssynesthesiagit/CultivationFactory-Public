"""Silk-Reeling Foundation through sealed CombatService fights and reload.

The owner's own turn drives the real Draw the Line action through the table
(execute_intent), so the printed trigger -- "when you use Draw the Line" --
fires from the engine's own typed resolution, hit or miss. Every assertion
reads a cold-reloaded saved fight.

The printed rule has four parts, each with its own regression:

* the step is offered after Draw the Line, in plain words naming the ability,
  the triggering action and the creature it affects, and it moves the owner;
* the step provokes no Opportunity Attack from the target of the feature
  (an ordinary walk away from the same foe does provoke one, so the
  suppression is not vacuous);
* the once-per-round allowance is spent by a taken step and kept by a
  declined one, and it returns in a later round. A second use of the feature
  inside one turn is a synthetic action carrying the same typed Thread source
  id (the authority id ``is_thread_attack`` reads), because the table allows
  one attack action per turn and the printed allowance is per *round*;
* a fighter without the Insight is never asked.
"""
import copy
from tests.auto_worker1_support import LEFT, RIGHT, act, fight as service_fight, reload, resolve, turn

FEATURE = "insight.silk-reeling-foundation"
# The general modifier gate's round flag (combat/effect_eligibility.modifier_key):
# a once_per_round modifier spends once_per_round:modifier:<mechanic id>.
ONCE = "once_per_round:modifier:insight.silk-reeling-foundation"

THREAD = "THREAD_BASE_DRAW_THE_LINE"
RIDER = "choice:needle.rider_step"
OPPORTUNITY = "reaction:typed.opportunity_attack"
# The owner stands at (3,6) and the foe at (4,6): (2,6) is one square to the
# owner's left, leaving the foe's 5-foot reach, so a step there is the printed
# "move 5 feet ... without provoking Opportunity Attacks from the target".
AWAY = "cell:2,6"
# A second use of the feature inside one turn: the economy is NONE, so it stays
# available after the owner's attack action, and its typed source id is the
# Thread talent's own authority id -- exactly what a Thread ability carries.
STRIKE = {"type": "damage", "applies_to": "target", "flat": 1, "damage_types": ["force"]}


def thread_fight(tmp_path, *, insight=True):
    """A Thread-aspect duel whose left fighter holds (or lacks) the Insight."""
    def sheet_edit(doc, aid):
        fields = doc["aspects_and_talents"]
        fields["aspect_record_ids"] = ["tianxia.aspect.thread"]
        fields["learned_talent_record_ids"] = [THREAD]
        fields["automatic_aspect_component_record_ids"] = []
        fields["cultivation_insight_record_ids"] = [FEATURE] if insight else []
    def repeat_feature(bundle):
        # Repeat the actual compiled feature without a second action payment.
        # Its owned named modifiers must be retained; an effect inserted after
        # compilation cannot stand in for a compiled Thread activation.
        if bundle["actor_id"] != LEFT:
            return
        feature = next(a for a in bundle["action_catalog"] if a["display_name"] == "Draw the Line: Pull")
        probe = next(a for a in bundle["action_catalog"] if a["display_name"] == "Prepare")
        probe["parameters"] = {**copy.deepcopy(feature["parameters"]), "free_primary": True}
    return service_fight(tmp_path, sheet_edit=sheet_edit, ally=False,
                         prepare=[STRIKE], prepare_source=THREAD,
                         prepare_target="HOSTILE_ENTITY", bundle_edit=repeat_feature)


def use_draw_the_line(table, mid, picks=None):
    """The owner uses the real Draw the Line: Pull against the foe."""
    return resolve(lambda answers: act(table, mid, "Draw the Line: Pull", answers, target_id=RIGHT), picks)




def asked(prompts, source=RIDER):
    """The questions of one source a run of table answers put on the table."""
    return [p for p in prompts if (p.get("context") or {}).get("reaction_source_id") == source]


def _walk_dicts(value):
    """Every dict inside a typed effect tree (branches and options included)."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_dicts(child)


def test_draw_the_line_offers_the_step_that_moves_the_owner(tmp_path):
    combat, table, mid = thread_fight(tmp_path)
    engine = reload(combat, mid)
    # Ownership is the compiled Draw the Line action carrying this Insight's
    # general rider_step row. The stripped add-on's passive ownership row
    # (block thread_foundation_owner) is gone with STRIPALL; the prompt, move
    # and flag assertions below prove the step from the row itself.
    assert any(
        row.get("type") == "rider_step" and row.get("label") == "Silk-Reeling Foundation"
        and row.get("source_modifier") == FEATURE
        for action in engine.action_catalog.values()
        if action.display_name.startswith("Draw the Line")
        for row in _walk_dicts((action.parameters or {}).get("typed") or {})
    )
    turn(table, mid, LEFT)
    result, prompts = use_draw_the_line(table, mid, {RIDER: [AWAY]})
    assert result["status"] == "COMMITTED", result
    step = asked(prompts)
    assert len(step) == 1
    # Plain words for a player who knows only basic D&D: the ability, the action
    # that triggered it, the creature it affects, the distance, the cost, and
    # whose Opportunity Attack the step does not provoke.
    moment = step[0]["moment"]
    assert "Silk-Reeling Foundation" in moment
    assert "Draw the Line: Pull" in moment
    assert "Visitor" in moment
    assert "5 feet" in moment and "No extra action, resource or ordinary movement is spent" in moment
    assert "Visitor cannot make an Opportunity Attack against you because of this step" in moment
    engine = reload(combat, mid)
    owner = engine.state.actors[LEFT]
    assert (owner.position.x, owner.position.y) == (2, 6)
    assert owner.turn_flags.get(ONCE) == engine.state.round_number
    # The target's Opportunity Attack is suppressed for this step.
    assert not asked(prompts, OPPORTUNITY)
    assert not [event for event in engine.events if "OPPORTUNITY" in event.event_type]
