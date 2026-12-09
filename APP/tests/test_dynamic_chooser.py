"""Dynamic choices (F9): who decides, and options read from live state.

Printed text (authority/bible/02_aspects_of_the_dao/02_alchemy.md, Smoke of Returning Breath):
"When you use *Medicinal Smoke*, the target also chooses one: end **Deafened**, end **Blinded**
caused by smoke/powder/poison/irritation, stand from **Prone** freely, or gain **Advantage** on its
next Constitution save before the start of your next turn."

The choice belongs to the creature the smoke lands on, not the caster, and its options are the
conditions that creature actually bears. These tests run the shipped typed row from the compiled
authority on a real engine, answering through the engine's own choice transport.
"""

from combat import typed_executor
from combat.gate2_runtime_models import ActionIntent, ReactionDecision
from combat.typed_executor import Context
from tests import h1_support as H1
from tests.h1_support import ALLY, ME, ROOT

SMOKE = "TAL_ALCHEMY_SMOKE_OF_RETURNING_BREATH"
BIBLE = ROOT / "authority/bible/02_aspects_of_the_dao/02_alchemy.md"
PRONE_OPTION = "stand_from_prone"
# Medicinal Smoke is one printed option of Field Formula; the compiler names that action's row "Field Formula: Medicinal Smoke".
SMOKE_ACTION = "Field Formula: Medicinal Smoke"


def _bible_line():
    return next(line for line in BIBLE.read_text().splitlines() if "Smoke of Returning Breath" in line)


def _engine():
    """A real duel: ME owns the Smoke talent, ALLY is beside ME, and the Gate 4 engine has choice transport."""
    engine = H1.duel(SMOKE, ally_mids=SMOKE)
    engine.state.actors[ALLY].maximum_hp = engine.state.actors[ALLY].current_hp = 300
    return engine


def _answers(engine, pick):
    """Answer every choice through the engine's transport, recording who was asked and what was offered."""
    asked = []

    def provider(request):
        asked.append(request)
        options = list(request["legal_option_ids"])
        chosen = pick(options) if callable(pick) else options[:1]
        return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                reaction_source_id=request["reaction_source_id"],
                                selection="DECLINE" if chosen is None else "USE",
                                option_ids=tuple(chosen or ())), None

    engine.set_reaction_provider(provider)
    return asked


def _context(engine, target):
    me = engine.state.actors[ME]
    action = next((row for row in engine.action_catalog.values()
                   if row.owner_id == me.entity_id and row.display_name == SMOKE_ACTION), None)
    assert action is not None, f"{SMOKE_ACTION!r} is not in the action catalog for ME"
    intent = ActionIntent(intent_id="i-smoke", decision_id="d-smoke", candidate_id="c-smoke",
                          state_version=engine.state.state_version, actor_id=me.entity_id,
                          target_ids=(target.entity_id,))
    return Context(engine, me, action, intent, {"source": action.source_definition_id,
                                               "numbers": {"pb": 4, "cl": 10}}, [target], target, {})


def _row():
    return H1.mechanics()[SMOKE]["effects"][0]


def test_smoke_of_returning_breath_asks_the_blinded_ally_and_removes_one_condition():
    assert "the target also chooses one" in _bible_line()
    engine = _engine()
    ally = engine.state.actors[ALLY]
    engine._apply_condition(ally, "condition:typed.blinded", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    engine._apply_condition(ally, "condition:typed.deafened", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    asked = _answers(engine, lambda options: [next(o for o in options if o != PRONE_OPTION)])
    typed_executor.run_effects(_context(engine, ally), [dict(_row())])

    (choice,) = asked
    assert choice["reactor_id"] == ALLY, "the creature the smoke lands on chooses, not the caster"
    remaining = [c.condition_id for c in ally.conditions.values()
                 if c.condition_id in ("condition:typed.blinded", "condition:typed.deafened")]
    assert len(remaining) == 1, remaining


def test_two_eligible_conditions_offer_two_options_and_only_the_chosen_one_ends():
    engine = _engine()
    ally = engine.state.actors[ALLY]
    engine._apply_condition(ally, "condition:typed.blinded", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    engine._apply_condition(ally, "condition:typed.deafened", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    before = {c.instance_id: c.condition_id for c in ally.conditions.values()}
    asked = _answers(engine, lambda options: [[o for o in options if o != PRONE_OPTION][0]])
    typed_executor.run_effects(_context(engine, ally), [dict(_row())])

    offered = [o for o in asked[0]["legal_option_ids"] if o != PRONE_OPTION]
    assert len(offered) == 2
    held = {c.instance_id for c in ally.conditions.values()}
    assert before[offered[0]] not in {before[i] for i in held}
    assert before[offered[1]] in {before[i] for i in held}


def test_a_row_with_static_options_is_unchanged():
    engine = _engine()
    ally = engine.state.actors[ALLY]
    engine._apply_condition(ally, "condition:typed.blinded", "test:smoke", ME, expires_on="UNTIL_REMOVED")
    asked = _answers(engine, lambda options: [options[1]])
    row = {"type": "choose_effects", "applies_to": "target", "count": 1,
           "options": [
               {"label": "quiet", "display_label": "Quiet", "effects": [{"type": "condition", "condition": "silenced", "applies_to": "target"}]},
               {"label": "down", "display_label": "Down", "effects": [{"type": "condition", "condition": "prone", "applies_to": "target"}]},
           ]}
    typed_executor.run_effects(_context(engine, ally), [row])

    assert asked[0]["legal_option_ids"] == ["quiet", "down"], "static options are not mixed with live state"
    held = {c.condition_id for c in ally.conditions.values()}
    assert "condition:typed.prone" in held and "condition:typed.silenced" not in held
    assert "condition:typed.blinded" in held
