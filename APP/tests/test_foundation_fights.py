"""Play a full fight with each Foundation and check its pool earns and spends points."""
import pytest

from non_aspect_authority.foundation_mechanics import verified_foundation_records
from tests.foundation_fight import ALLY, FOE, ME, RAY, Fight, _no_faults, _stand, foundation_fight_with, ready
from tests.h1_support import script, use


def _press_all(f, *ids):
    """Each button of these abilities once, at the first creature or place it can reach."""
    done = set()
    while True:
        _stand(f)
        ready(f.e)
        f.me.resources[f._pool()] = 1
        sources = [s for s in f.e.action_catalog if s not in done and any(i in s for i in ids)]
        left = f.e.action_candidates_for_sources(sources)
        if not left:
            return
        done.add(left[0].source_definition_id)
        use(f.e, left[0].display_name, (left[0].target_ids or (None,))[0], candidates=left)


@pytest.mark.parametrize("fid", verified_foundation_records())
def test_a_whole_fight_fills_the_pool_empties_it_and_never_breaks_down(fid, caplog):
    f = foundation_fight_with(RAY, fid, "Perfected")
    f.me.action_ids = type(f.me.action_ids)(a for a in f.me.action_ids if "FIRE_BASE" not in a)
    _press_all(f, fid, RAY)
    for held in (0, 1):
        _stand(f)
        f.e._system_start_turn()
        use(f.e, "Move to 3,2")
        for step in (f.me_hits, f.me_misses, lambda: f.foe_hits(24), lambda: f.foe_hits(24, who=ALLY), f.foe_misses,
                     *(lambda who=who, made=made: f.save(who, "WIS", success=made, condition="frightened") for who in (ME, ALLY) for made in (True, False)),
                     lambda: f.i_force_save(FOE, "WIS", condition="frightened"), lambda: f.heal(ALLY, 5), lambda: f.temp(ALLY, 5)):
            _stand(f)
            f.me.resources[f._pool()] = held
            step()
        f.my_turn_ends()
        f.next_round()
    def activity():
        return {e.event_type for e in f.e.events if (e.payload or {}).get("resource_id") == f._pool()}

    seen = activity()
    def answered():
        return {"RESOURCE_GAINED", "RESOURCE_SPENT"} <= seen | activity()

    if not answered():
        _no_faults(f, caplog)
        from combat import stealth
        kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "name": "weapon.jian", "quantity": 1}]}}
        f = Fight(fid, "Perfected", kit=kit)
        f.me_hits("Jian (Straight Sword) attack")
        f.foe_hits(15, who=ALLY, die=12, attack_bonus=0)
        _stand(f)
        f.foe_hits(12, die=12, attack_bonus=0)
    if not answered():
        _stand(f)
        f.fill(1)
        f.me.movement_remaining_ft = 30
        ready(f.e)
        jump = next((c for c in f.e.legal_candidates() if c.display_name.startswith("Jump to 3,5 ")), None)
        if jump:
            f.me_uses(jump.display_name)
    if not answered():
        _stand(f)
        f.fill(1)
        script(f.e, [19])
        stealth.hide(f.e, f.me, 4, "test:hide", inside="anywhere")
        f.me_hits()
    if not answered():
        _stand(f)
        script(f.e, [1])
        f.me_uses("Grapple", FOE)
        _press_all(f, fid)
        _stand(f)
        f.me_hits("Jian (Straight Sword) attack")
    assert answered()
    _no_faults(f, caplog)
