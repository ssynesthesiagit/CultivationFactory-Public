"""MGR-T14 -- Written Rebuke (tianxia.tradition.spirit.echo_scribe.feature.written_rebuke).

The assigned record's delivered clause chain on the one trigger the codebase can legally wire (a Resonance Marked
creature's audible/named technique): real source acquisition (the Resonance Mark comes from the sibling Name on the
Page action, a committed table action, not an injected condition), the triggering creature's action through the
engine, the committed reaction choice, the Charisma save, the `4d8 + Wisdom modifier` Psychic damage and Strike the
Phrase's Disadvantage on the triggering attack roll.

Controls are the same chain without the licensing fact: no Resonance Mark, and a creature that owns a sibling Echo
Scribe feature but not Written Rebuke. Neither may offer, spend or deliver the rebuke.

The engine harness is tests/test_riders_c8.py's own (the committed regression for this feature lives there);
the marked foe is a compiled fighter owning the catalog Water Lash.  The
service/table harness of tests/test_a2_group_traditions_2.py currently cannot offer its probe actions at all on this
base (every probe candidate is missing -> StopIteration in ``use``), which that file's own tests show too; a table
commit/cold-reload variant is reported as a residual rather than shipped as a failing test.
"""

from tests.test_riders_c8 import ES, ROOT, turn, use, payloads, ME
from tests.thrum_grave_support import TYPED_FOE, bundle as tradition_bundle
from tests.h1_support import bundle as catalog_bundle

FEATURES = [ES + "written_rebuke", ES + "name_on_the_page"]  # Name on the Page is the native Resonance Mark producer
SIBLING_ONLY = [ES + "ink_remembers", ES + "name_on_the_page"]  # tradition without Written Rebuke
RESONANCE = "resource:core.resonance"


def _duel(ids):
    """The scribe (dc 40) against a compiled foe owning the catalog Water Lash attack."""
    from combat.gate4_engine import Gate4ControllerEngine

    foe = catalog_bundle(['WATER_BASE_WATER_LASH'], actor_id=TYPED_FOE, cl=5)
    engine = Gate4ControllerEngine(
        ROOT, match_seed="C8", typed_bundles=(tradition_bundle(ids, dc=40), foe),
        roster_setup={"primary_actor_ids": [ME, TYPED_FOE],
                      "team_by_actor": {ME: "team:a", TYPED_FOE: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, TYPED_FOE: {"x": 4, "y": 6}}})
    turn(engine, ME)
    return engine


def _mark_foe(engine):
    """The mark is placed by the sibling feature's own committed action, through its Charisma save."""
    use(engine, "Name on the Page", TYPED_FOE)
    foe = engine.state.actors[TYPED_FOE]
    assert [c for c in foe.conditions.values() if "resonance" in c.condition_id], "the mark must be committed natively"


def _scribe_reacted(events):
    return [e for e in events if e.event_type == "REACTION_RESOLVED" and e.actor_id == ME]


def _attack(engine):
    """The marked creature spends its turn on a real named technique aimed at the scribe."""
    me, foe = engine.state.actors[ME], engine.state.actors[TYPED_FOE]
    turn(engine, TYPED_FOE)
    me.reaction_available = True
    hp, before = foe.current_hp, me.resources[RESONANCE]
    events = use(engine, "Water Lash", ME, actor_id=TYPED_FOE)
    return events, me, foe, hp, before


def test_written_rebuke_strike_costs_3_resonance_damages_and_grants_disadvantage():
    engine = _duel(FEATURES)
    _mark_foe(engine)
    events, me, foe, hp, before = _attack(engine)

    assert me.resources[RESONANCE] == before - 3  # Cost: 3 Resonance, paid once for one Reaction
    assert foe.current_hp < hp  # failed Charisma save: 4d8 + Wisdom modifier Psychic damage
    first = payloads(events, "ATTACK_ROLLED")[0]
    assert len(first.get("dice") or ()) == 2  # Strike the Phrase: the triggering attack roll has Disadvantage


def test_written_rebuke_is_not_offered_spent_or_delivered_without_the_mark():
    engine = _duel(FEATURES)  # no Name on the Page, so no Resonance Mark
    events, me, foe, hp, before = _attack(engine)

    assert me.resources[RESONANCE] == before  # no cost may be paid without the trigger's licensing fact
    assert not _scribe_reacted(events)  # the scribe never answers
    assert len(payloads(events, "ATTACK_ROLLED")[0].get("dice") or ()) == 1  # no Disadvantage on the roll


def test_written_rebuke_is_not_offered_spent_or_delivered_without_owning_the_feature():
    engine = _duel(SIBLING_ONLY)  # wrong owner: tradition owned, mark placed, feature absent
    _mark_foe(engine)
    events, me, foe, hp, before = _attack(engine)

    assert me.resources[RESONANCE] == before  # a sibling Echo Scribe feature may not pay for this one
    assert not _scribe_reacted(events)
    assert len(payloads(events, "ATTACK_ROLLED")[0].get("dice") or ()) == 1
