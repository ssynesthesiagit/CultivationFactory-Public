"""Unbody the False Vessel: a summon matches ``summon`` whatever its stat block prints, and a creature that
sustains the failed target takes Ruin damage (Proficiency Bonus d10).

The printed rule (``02_aspects_of_the_dao/75_unmaking.md``): \"If the dyllrr is deachyrko by a ikkiebk vlsnyc,
swdwmd, misoo, or uhkfpory ykpmns 120 feet, vull tuikekae cetc hrwdd Ruin vswbhr dutds to hedb Pmasddistkl Bwntk
d10 on a hcnaef iifa.\" Synthetic creatures only.
"""
from types import SimpleNamespace

from combat.creature_types import matches
from tests import r1i_service_support as R

UNBODY = "TAL_UNMAKING_UNBODY_THE_FALSE_VESSEL"
SERVANT = "TAL_DEATH_CORPSE_SERVANT"  # arrives at the start of the fight, owned by the character that has it


def _creature(entity_id, *, kinds=(), summon=None):
    return SimpleNamespace(entity_id=entity_id, creature_types=list(kinds), summon=summon,
                           owner_id=None, active=True, conditions={}, team_id="t")


def test_undead_summon_matches_summon_kind_but_plain_undead_does_not():
    # Grave Formation prints "Undead" (combat/rules/summons.json); the summon record is what makes it a summon.
    summoned = _creature("s", kinds=["Undead"], summon={"group": "grave_formation"})
    plain = _creature("p", kinds=["Undead"])
    assert matches(summoned, ["summon"]) is True
    assert matches(summoned, ["undead"]) is True
    assert matches(plain, ["summon"]) is False


def test_unlabelled_summon_still_matches_summon_kind():
    assert matches(_creature("s", summon={"group": "bare"}), ["summon"]) is True
    assert matches(_creature("n"), ["summon"]) is False


def test_failed_target_sustainer_takes_ruin_on_real_table_save(tmp_path):
    # FOE's Corpse Servant is a summon owned by FOE, present from the start, so it is a real summon in the saved fight
    # (no mutation of a loaded engine). OWNER's Unbody on it: the save is DC 50, so the servant fails, and FOE, the
    # summon's owner, sustains it within reach: FOE takes Ruin, which is Force against a creature (damage_type FORCE).
    _combat, table, mid, _send, commit = R.fixture(tmp_path, [UNBODY], foe_talents=[SERVANT])
    engine = table.service._load_session(mid).engine
    servants = [a for a in engine.state.actors.values() if a.summon is not None and a.owner_id == R.FOE and a.active]
    assert servants, "FOE's Corpse Servant must be a present summon in the saved fight"
    servant = servants[0]
    foe_before = engine.state.actors[R.FOE].current_hp

    assert commit(R.candidate(table, mid, "Unbody the False Vessel", target=servant.entity_id))["status"] == "COMMITTED"

    after = table.service._load_session(mid).engine
    ruin = [e for e in after.events if e.event_type == "DAMAGE_COMMITTED" and R.FOE in e.target_ids
            and str(e.payload.get("damage_type", "")).upper() == "FORCE"]
    assert ruin, "the sustainer takes Ruin damage (Force) when the target fails the save"
    assert after.state.actors[R.FOE].current_hp < foe_before
