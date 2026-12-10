"""Burial Drum holds Concentration on the real Gate4 engine (owner ruling, combat/rules/concentration.json: any number of
Concentration techniques, including copies of the same one; duplicate buffs do not stack).

Cast -> Concentration starts and the drum shows in concentration_effects. Recast -> both copies stay held; the drum's effect
still applies once to a creature in the aura. Ending Concentration -> only that copy's aura goes.

It also holds the on-table regressions for Spirit Awakening tradition features
(PATHSPIRIT1): a Vessel manifest that must not damage its user, and The Earth
Beats Once's printed save damage.

Uses the Thrum of the Grave fight fixture from tests/thrum_grave_support.py (no browser, no live server).
"""
from combat import concentration
from combat.presentation import CombatPresentationProjector
from combat import zones
from tests.thrum_grave_support import BEATS, FOE, ME, TG_ALL, fight, fixed_d20, heal, mark_resonance, turn, use

P = "tianxia.tradition.spirit."
DRUM = P + "thrum_of_the_grave.feature.burial_drum"
RESONANCE = "resource:core.resonance"


def _is_drum(source_id):
    # Runtime ids carry the typed prefix: "action:typed.<hash>.<printed record id>".
    return str(source_id).endswith(DRUM)


def _drums(engine):
    return [z for z in zones.typed_zones(engine) if _is_drum(z.source_definition_id) and z.owner_id == ME]


def test_casting_burial_drum_starts_concentration_and_shows_it():
    engine = fight(TG_ALL, dc=40, foe_at=(5, 6))
    me = engine.state.actors[ME]
    me.resources[RESONANCE] = 20
    use(engine, "Burial Drum")
    assert me.concentration is not None and _is_drum(me.concentration.source_definition_id)
    assert len(_drums(engine)) == 1 and _drums(engine)[0].concentration_link is True
    shown = CombatPresentationProjector._concentration_effects({"concentration": {"source_definition_id": me.concentration.source_definition_id}}, [])
    assert len(shown) == 1


def test_recasting_burial_drum_keeps_both_copies_and_the_effect_applies_once():
    engine = fight(TG_ALL, dc=40, foe_at=(5, 6))
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    me.resources[RESONANCE] = 20
    use(engine, "Burial Drum")
    first = _drums(engine)[0].zone_id
    turn(engine, ME)  # a new turn: the action is back
    use(engine, "Burial Drum")
    # Both copies are held: the newest is current, the first is held, and each has its own aura.
    assert me.concentration is not None and _is_drum(me.concentration.source_definition_id)
    assert len(concentration.held(me)) == 1
    assert len(_drums(engine)) == 2 and first in {z.zone_id for z in _drums(engine)}
    # A creature in the aura gets one Wisdom save and one Gravebeat from one healing, not one per copy.
    foe.current_hp = 20
    heal(engine, FOE)
    assert foe.current_hp == 20 and me.resources[BEATS] == 1


def test_ending_concentration_removes_only_that_copys_aura():
    engine = fight(TG_ALL, dc=40, foe_at=(5, 6))
    me = engine.state.actors[ME]
    me.resources[RESONANCE] = 20
    use(engine, "Burial Drum")
    first = _drums(engine)[0].zone_id
    turn(engine, ME)  # a new turn: the action is back
    use(engine, "Burial Drum")
    engine._end_concentration(me, "TEST")  # the newest copy ends; the held one comes back as current
    assert [z.zone_id for z in _drums(engine)] == [first]
    assert me.concentration is not None and _is_drum(me.concentration.source_definition_id)
    engine._end_concentration(me, "TEST")
    assert _drums(engine) == [] and me.concentration is None


def _use_named(engine, prefix: str):
    """Activate the first legal candidate whose display name starts with prefix."""
    names = [c.display_name for c in engine.legal_candidates() if c.display_name.startswith(prefix)]
    assert names, f"no legal {prefix!r} candidate; legal: {sorted(c.display_name for c in engine.legal_candidates())}"
    return use(engine, names[0])


def test_mourners_embrace_does_not_damage_the_vessel_user_on_the_table() -> None:
    # PATHSPIRIT1F2: Mourner's Embrace (Bible line 4025) is one option of a
    # hostile creature's failed Charisma save: that creature may accept
    # 8d10 + Wisdom modifier Psychic damage. The Vessel's manifest row only
    # describes the field and its offices, so manifesting it must not deal
    # that damage to its user.
    engine = fight([P + "grief_eater.feature.vessel_of_ten_thousand_sorrows"])
    me = engine.state.actors[ME]
    before = me.current_hp
    events = _use_named(engine, "Vessel of Ten Thousand Sorrows")
    assert me.current_hp == before
    assert not any(e.event_type == "DAMAGE_COMMITTED" and ME in (e.target_ids or ()) for e in events)


def test_earth_beats_once_failed_save_deals_twelve_d10_on_the_table() -> None:
    # PATHSPIRIT1F1: The Earth Beats Once is typed as its printed Constitution
    # save (Bible lines 5065-5075): a failed save takes 12d10 + Wisdom modifier
    # damage. Rig every d20 to 1 so the foe's save fails against the sheet DC.
    engine = fight(TG_ALL)
    foe = engine.state.actors[FOE]
    foe.current_hp = 30
    mark_resonance(engine, FOE)
    fixed_d20(engine, 1)
    me = engine.state.actors[ME]
    resonance_before = me.resources["resource:core.resonance"]
    before = foe.current_hp
    events = _use_named(engine, "The Earth Beats Once")
    assert foe.current_hp < before
    assert me.resources["resource:core.resonance"] < resonance_before
    assert any(e.event_type == "DAMAGE_COMMITTED" and FOE in (e.target_ids or ()) for e in events)
