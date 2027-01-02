"""The same owned facts inform both computer players."""
from combat import ai_tactics
from combat.factory_compiler import _expected_damage
from tests.h1_support import ME, duel, ready


def profile(*skills, bonus=True):
    engine = duel(skills, cl=15)
    actor = ready(engine)
    actor.bonus_action_available = bonus
    for pool in actor.resources:
        actor.resources[pool] = actor.resource_maximums[pool]
    return ai_tactics.owned_profile(engine, actor, tuple(engine.state.actors.values()), engine.legal_candidates())


def test_later_hits():
    event = dict(type="on_event", event="own_hit", of=["stroke"], effects=[dict(type="extra_damage", flat=7)])
    assert _expected_damage([event], {}) == 0
    assert ai_tactics.boost({"on_hit": [["stroke"], 7]}, {"origin": "stroke", "damage": 20}) == .35
    assert not ai_tactics.boost({"on_hit": [["stroke"], 7]}, {"origin": "other", "damage": 20})


def test_centred_reach():
    rows = profile("TAL_IRON_FIST_THOUSAND_HAND_WAR_BODY")["actions"]
    assert any(row.get("area", {}).get("centred") and row["range"] == 15 for row in rows.values())


def test_stored_dice():
    rows = profile("TAL_LIGHTNING_LIGHTNING_LASH", "tianxia.talent.lightning.core_circuit_storm_techniques")["actions"]
    assert any(row.get("scaled") == 36 for row in rows.values())


def test_a_choice_that_depends_on_the_target_is_read():
    """Restorative Waters offers what the target suffers from: its row lists no options of its own."""
    rows = profile("tianxia.talent.water.living_current_water_pressure#restorative_waters")["actions"]
    assert any("restorative_waters" in key.lower() for key in rows)


def test_unarmed_sequence():
    strike = dict(type="attack", attack_kind="unarmed", count=3, on_hit=[dict(type="damage", weapon_damage=True)])
    assert _expected_damage([strike], {}, weapon={"damage": dict(count=1, sides=12, modifier=5)}) == 34
    from types import SimpleNamespace
    from combat.tactics.exchange import Blow, cost
    receipt = profile("TAL_IRON_FIST_FLOWING_COMBINATION")
    pool = receipt["renewing"][0]
    turn = SimpleNamespace(ctx=SimpleNamespace(tactics=receipt), me=SimpleNamespace(resources={pool: 1}), dao=SimpleNamespace(thrift=1))
    assert cost(turn, [(pool, 1)]) == 0
    assert Blow("foe", 1, 10, 5, 10, 1).finish(10) > 0


def test_first_command():
    skill = "tianxia.talent.fire.firebird_avatar"
    def call(bonus):
        return next(row["damage"] for row in profile(skill, bonus=bonus)["actions"].values() if row.get("calls"))
    assert (call(True), call(False)) == (36, 12)  # 24 now, half credit for next turn


def test_an_edge_helps_only_the_rolls_it_is_for():
    feint = next(row for row in profile("TAL_FENCING_FEINT")["actions"].values() if row.get("this_turn") and row.get("roll"))
    assert ai_tactics.boost(feint, {"attack_bonus": 9}) and not ai_tactics.boost(feint, {"save": "dex"})
    assert ai_tactics.boost({"roll": "save"}, {"save": "dex"}) and not ai_tactics.boost({"roll": "save"}, {"attack_bonus": 9})
