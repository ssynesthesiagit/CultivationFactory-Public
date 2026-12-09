"""Generate Pack Echo through real table commits and cold replay."""
import pytest

from combat.factory_compiler import compile_character
from tests.cw2_service_support import add_action
from tests.h1_support import sheet
from tests.worker2_support import (OWNER, ALLY, FOE, fixture, candidate, settle,
                                   reload, turn, sealed_native_attack)

FEATURE = "foundation.beast_echo_marrow_v0_2A"
GENERATE = FEATURE + ".generate_pack_echo"
IRON = "tianxia.path.body_refining.feature.iron_fist"
PALM = "TAL_BRUTE_MOUNTAIN_MOVING_PALM"
ECHO = "resource:foundation.pack_echo"


def setup(tmp_path, *, label="Humanoid", nearby=False, owned=True, natural=False, forged=False):
    mids = ([GENERATE] if owned else []) + ([IRON] if natural else []) + ([PALM] if forged else [])
    document = sheet(mids)
    if forged:
        document["forged_techniques"] = [{"technique_id": "constructed:echo.projection",
            "name": "Projection control", "action_type": "action",
            "primary_sphere_effect": {"talent_id": PALM}, "cp_cost": {"final": 1},
            "base_form": {"form_id": "projection"}, "augments": [], "drawbacks": []}]
    if owned:
        document["foundation"] = {"foundation_id": "beast_echo_marrow_v0_2A",
            "stage": "Awakened", "resource": {"name": "Pack Echo",
                "resource_id": "foundation.resource.beast_echo_marrow_v0_2A", "current": 0, "maximum": 1}}
    bundle = compile_character(document, actor_id=OWNER)
    foe = sheet([])
    foe["identity"]["creature_types"] = [label]
    foe["ability_scores_and_statistics"]["hit_points"]["maximum"] = 600
    foe["ability_scores_and_statistics"]["armor_class"]["base_value"] = 1

    def prepare(bundles):
        sealed_native_attack(bundles[0], "Control hit", attack_bonus=100, attacks=3,
                             count=1, sides=2, modifier=0)
        add_action(bundles[0], "Layered hit", [{"type": "attack", "attack_kind": "unarmed",
            "count": 1, "on_hit": [
                {"type": "damage", "flat": 1, "damage_types": ["bludgeoning"]},
                {"type": "extra_damage", "flat": 2, "damage_types": ["bludgeoning"]}]}])

    return fixture(tmp_path, [], owner_bundle=bundle, foe_sheet=foe,
        bundle_transform=prepare, seed="REDOBEAST1-GENERATE", ask=False,
        positions={OWNER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6},
                   ALLY: {"x": 4, "y": 7} if nearby else {"x": 18, "y": 12}})


def gains(engine):
    return [e for e in engine.events if e.event_type == "RESOURCE_GAINED"
            and e.source_definition_id == "passive:" + GENERATE]


def hit(combat, table, mid, name="Control hit"):
    settle(table, mid, candidate(combat, mid, name, target=FOE).candidate_id)




@pytest.mark.parametrize("label,nearby,owned", [
    ("Humanoid", False, True), ("Demon", False, True),
    ("Beast-aspected", False, False), ("Humanoid", True, True),
    # Printed trigger lists beast-aspected/predator/monstrosity/spirit/demon beast, not plain Beast.
    ("Beast", False, True),
])
def test_nonqualifying_hit_and_nonowner_are_inert(tmp_path, label, nearby, owned):
    combat, table, mid = setup(tmp_path, label=label, nearby=nearby, owned=owned)
    hit(combat, table, mid)
    assert not gains(reload(tmp_path, mid))


def confirmed_scope_hit(combat, table, mid, tmp_path, action):
    """Exercise the first actual hit, not a seed-dependent attempted attack.

    A miss may retry next turn; a hit that fails to generate fails immediately.
    No source, ownership, roll or resource receipt is fabricated.
    """
    for _ in range(3):
        before = len(reload(tmp_path, mid).events)
        hit(combat, table, mid, action.display_name)
        e = reload(tmp_path, mid)
        damage = [x for x in e.events[before:] if x.event_type == "DAMAGE_COMMITTED"
                  and x.actor_id == OWNER and FOE in x.target_ids]
        if damage:
            assert gains(e), {"damage": [x.payload for x in damage],
                "rolls": [x.payload for x in e.events[before:] if x.event_type == "ATTACK_ROLLED"]}
            return
        assert not gains(e)  # A miss must not generate.
        turn(table, mid, ALLY)
        turn(table, mid, OWNER)
    raise AssertionError("Scenario had no confirmed hit in three attempts")










