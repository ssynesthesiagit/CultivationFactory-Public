"""Open every printed seed from the owner's Items table in a real fight."""

import pytest

from combat import effect_cover, speech, typed_executor, zones
from factory_authoring.owner_items import make_item
from factory_authoring.treasure_catalog import authority
from tests.h1_support import ALLY, FOE, ME, attack, ready, duel, script, use


@pytest.mark.parametrize("row", authority()["arrays"], ids=lambda r: r["name"])
def test_open(row):
    item = make_item({"kind": "wondrous", "item_name": row["name"]})
    e = duel([], ally_mids=[], owner_items=[item])
    owner, ally, foe = (e.state.actors[k] for k in (ME, ALLY, FOE))
    if row["name"] == "The Tiger Eats the Jar":
        foe.current_hp = owner.current_hp
    script(e, [1] * 100)
    use(e, row["name"] + " at 4,6")
    (z,) = [z for z in e.state.zones.values() if "keys" in z.trigger_profile]
    data = z.trigger_profile
    assert set(data["keys"]) == {ME, ALLY}
    hp, dc = {"Sovereign": (120, 17), "Imperial": (200, 19), "Immortal": (350, 21)}[row["grade"]]
    assert (data["centre_object"]["ac"], data["centre_object"]["hp"], data["numbers"]["save_dc"]) == (19, hp, dc)
    assert not z.concentration_link
    ready(e)
    assert not any(c.display_name.startswith(row["name"] + " at ") for c in e.legal_candidates())
    name = row["name"]
    if name == "The Borrowed Noon":
        foe.creature_types = ("Undead",)
    if name == "The Farmer's Theft":
        foe.resources["resource:core.qi"] = 8
        foe.resource_maximums["resource:core.qi"] = 8
        owner.resources["resource:core.qi"] = 0
    if name == "Four Seasons at Each Other's Throats":
        ally.current_hp -= 10
    if name == "The Hill Goes Up":
        assert owner.position.z == ally.position.z == foe.position.z == 12
    before = foe.current_hp
    zones.on_turn_start(e, foe)
    zones.on_turn_start(e, owner)
    if name == "The Burial of Ten Thousand Swords":
        assert before - foe.current_hp == 9
        script(e, [16, 1, 1, 1, 1, 1])
        assert attack(e, ME, FOE, bonus=30)
        assert before - foe.current_hp == 14
    if name in ("The Sea on a Table", "The Wedding Table of the Dead", "The Borrowed Noon"):
        assert before - foe.current_hp == 6
    if name == "The Sea on a Table":
        from combat.swimming import in_water

        assert in_water(e, foe, foe.position) and not in_water(e, owner, owner.position)
    if name == "One Last Wall":
        assert z.duration_rounds == 1 and data["wall"]["blocks_movement"]
    if name == "A Room with No Door":
        start = foe.position
        foe.position = start.model_copy(update={"x": 13})
        zones.on_moved(e, foe, start, foe.position)
        assert (foe.position.x, foe.position.y) == (0, 6)
    if name == "The Guard That Was Never Paid":
        assert [
            (e.state.actors[k].armor_class, e.state.actors[k].current_hp, e.state.actors[k].speed_ft) for k in data["guards"]
        ] == [(20, 90, 30)] * 3
    if name == "The Farmer's Theft":
        assert (foe.resources["resource:core.qi"], owner.resources["resource:core.qi"]) == (3, 5)
    if name == "The Board":
        assert e.grid.distance_ft(owner.position, z.center) <= 60
        assert max(abs(owner.position.x - 3), abs(owner.position.y - 6)) in range(1, 7)
    if name == "The Tiger Eats the Jar":
        assert typed_executor.absent(foe)
        zones.on_moment(e, foe, "end")
        zones.on_moment(e, foe, "end")
        assert data["sealed"] and not z.active
        from combat.victory import decide

        assert decide(e)[1] == owner.team_id
    if name == "The Kitchen Ledger":
        ally.current_hp -= 15
        foe.resources["resource:core.qi"] = 3
        e._spend_resource(foe, "resource:core.qi", 2, "test")
        assert ally.current_hp == ally.maximum_hp - 5
    if name == "Honest Scales":
        e._commit_damage(owner, 12, "FORCE", "test", FOE, None, reaction_depth=0)
        assert [a.maximum_hp - a.current_hp for a in (owner, ally)] == [6, 6]
    if name == "The Silent Court":
        assert speech.silenced(foe) and not speech.silenced(owner)
        assert e.effective_costs(foe, "test", (("resource:core.qi", 1),))[0][1] == 3
    if name == "A Crowd of Paper":
        script(e, [19, 19, 4])
        assert not attack(e, FOE, ME, bonus=30)
        assert attack(e, FOE, ME, bonus=30)
    if name == "The Valley That Is Not There":
        invisible = lambda: any(c.condition_id == "condition:typed.invisible" for c in owner.conditions.values())
        assert invisible()
        attack(e, ME, FOE)
        assert not invisible()
    if name == "Four Seasons at Each Other's Throats":
        assert ally.maximum_hp - ally.current_hp == 4
        for _ in range(3):
            zones.on_turn_start(e, owner)
        assert before - foe.current_hp == 18
    if name == "Yesterday":
        owner.current_hp -= 10
        ally.current_hp -= 10
    if name == "Catch the Sky's Hand":
        ready(e)
        assert not any(c.display_name.startswith("Release " + name) for c in e.legal_candidates())
        for _ in range(3):
            assert e._commit_damage(owner, 12, "LIGHTNING", "test", FOE, None, reaction_depth=0) == 0
        use(e, "Release " + name, FOE)
        assert before - foe.current_hp == 24
    if z.active:
        effect_cover.damage_section(e, z, z.center, hp, "test", "FORCE")
        assert not z.active
    if name == "Yesterday":
        assert owner.current_hp == owner.maximum_hp and ally.current_hp == ally.maximum_hp
    if name == "The Hill Goes Up":
        assert owner.position.z == ally.position.z == foe.position.z == 0
