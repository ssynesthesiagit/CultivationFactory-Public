"""Gifts and talents of Cultivation Levels 21 to 40: an amount or a die that is kept and used later."""
from combat import typed_reactions
from combat.attack_reach import _is_melee
from tests import foundation_fight
from tests.foundation_fight import ALLY, FOE, Fight
from tests.h1_support import mechanics


def _aspect(name, *more):
    return [key for key, row in mechanics().items() if row.get("aspect_id") == "tianxia.aspect." + name and row["kind"] == "base_ability"] + list(more)


def _held(fighter, state):
    return next((held.data for held in fighter.conditions.values() if held.condition_id == "condition:typed.state." + state), None)


def test_the_kept_fate_die_goes_to_the_other_side_once():
    fight = Fight(_aspect("fate", "tianxia.talent.fate.the_other_face_of_the_coin"), cl=21, qi=20, resonance=20)
    foundation_fight.script(fight.e, [10, 4])
    total = fight.e._roll_save(fight.ally, "WIS", 14, "test:save").total  # Twist of Fate for the ally, the die is kept
    raised = _held(fight.me, "fate_die_added")["holds"]
    assert total >= 14 and raised == 4
    assert typed_reactions.on_d20_pending(fight.e, fight.foe, "attack", opponent=fight.me)["bonus"] == -raised
    assert _held(fight.me, "fate_die_added") is None


def test_healing_beyond_the_maximum_waits_in_the_seal_and_takes_the_next_blow():
    fight = Fight(_aspect("life", "tianxia.talent.life.the_pulse_under_the_scar"), cl=21, qi=20, resonance=20)
    fight.me_uses("Read the Pulse", target=ALLY)
    fight.me_uses("Mend the Pulse", target=ALLY)
    kept = _held(fight.ally, "pulse_under_the_scar")["absorbs"]
    full = fight.ally.current_hp
    fight.foe_hits(kept + 5, "SLASHING", who=ALLY)
    assert kept > 0 and fight.ally.current_hp == full - 5


def test_a_blow_stopped_to_the_last_point_leaves_the_bell_silent():
    fight = Fight(["tianxia.path.body_refining.feature.stamina_guard", "tianxia.subpath.body.iron_shirt.feature.bell_strike",
                   "tianxia.subpath.body.iron_shirt.feature.the_bell_still_rings"], cl=23, primary="Stamina", stamina=20)
    fist = next(key for key, action in fight.e.action_catalog.items() if action.owner_id == FOE and action.attack_count and _is_melee(action))
    fight.foe_hits(17, "SLASHING", source=fist)  # three dice of the Guard take exactly 17
    assert fight.me.current_hp == fight.me.maximum_hp and not fight.me.conditions
    fight.foe_hits(17, "SLASHING", source=fist)
    assert _held(fight.me, "bell_ringing")["holds"] == 7
