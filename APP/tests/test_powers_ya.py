"""Weapon and fist styles: one table per shared rule, played through the real engine."""
import pytest

from combat.deferred_damage import store
from combat.gate2_runtime_models import Position
from combat.typed_executor import Context, teleport_subject
from combat.weapon_delivery import own_strike
from tests.foundation_fight import ALLY, FOE, ME, Fight, ready, script, use

T = "tianxia.talent."
BOW = "weapon.gong_jian"
SNIPE = "TAL_SNIPER_SNIPER_TRAINING"


def fight(ids, *carried, ft=5, **kw):
    kit = {"kit": {"starting_kit": {"items": [{"item_id": "tianxia.mortal." + i, "name": i, "quantity": 2} for i in carried]}}} if carried else {}
    f = Fight(list(ids), **{"cl": 11, "focus": 1, "cp": 5, "primary": "Body", **kit, **kw})
    f.foe.position = Position(x=f.me.position.x, y=f.me.position.y + ft // 5)
    f.ally.position = Position(x=f.me.position.x + 1, y=f.me.position.y)
    return f


def buttons(f, *words):
    f.e.state.current_actor_id = ME
    ready(f.e)
    return sorted({c.display_name for c in f.e.legal_candidates() if all(w in c.display_name for w in words)})


def press(f, *words, dice=(15,), at=FOE):
    name = buttons(f, *words)[0]
    script(f.e, [*dice, *[3] * 30])
    use(f.e, name, at)
    return f


def foe_strikes(f, who=ME, die=15):
    ready(f.e)
    f.e.state.current_actor_id, f.foe.action_available, f.me.reaction_available = FOE, True, True
    start = len(f.e.events)
    script(f.e, [die, *[3] * 20])
    use(f.e, "Unarmed Strike", who, actor_id=FOE)
    return f.e.events[start:]


def states(who): return {c.condition_id.rsplit("typed.", 1)[-1] for c in who.conditions.values()}
def attacks(f): return [x for x in f.e.events if x.event_type == "ATTACK_ROLLED" and x.actor_id == ME]


# Why: every Snipe talent changes a Snipe Shot; the whole style is dead when that attack is no button.
@pytest.mark.parametrize("talent,word,left", [
    ("sniper.snipe_talents_apply_1_to_a_snipe_shot#pinning_shot", "Pinning", None),
    ("sniper.snipe_talents_apply_1_to_a_snipe_shot#head_shot", "Head", None),
    ("sniper.sovereign_marksmanship#sever_the_name_from_the_distance", "Sever", "no_invisible"),
])
def test_a_snipe_talent_rides_the_snipe_shot(talent, word, left):
    f = fight([SNIPE, T + talent], BOW, ft=30, cl=17)
    before = f.foe.current_hp
    press(f, "Snipe Shot", word)
    assert f.foe.current_hp < before and (left is None or left in states(f.foe))


# Why: a shot at a creature that teleports answers the landing itself; no step of a path exists to answer.
def test_a_teleport_is_a_moment():
    f = fight([SNIPE, T + "sniper.core_precision_arts#severing_the_flight_line"], BOW, ft=30)
    f.e.state.current_actor_id = FOE
    script(f.e, [15, *[3] * 20])
    teleport_subject(Context(f.e, f.foe, next(iter(f.e.action_catalog.values())), None, {"numbers": {}}, [f.foe], f.foe, {}), f.foe,
                     Position(x=f.foe.position.x + 4, y=f.foe.position.y))
    assert len(attacks(f)) == 1 and "prone" in states(f.foe)


# Why: a palm wave is a button of its own, with its own reach by level.
@pytest.mark.parametrize("cl,ft,reaches", [(3, 30, True), (3, 60, False), (10, 60, True)])
def test_an_unarmed_strike_at_range(cl, ft, reaches):
    f = fight(["TAL_IRON_FIST_BREATH_EXTENDED_STRIKE"], ft=ft, cl=cl)
    assert bool(buttons(f, "Breath-Extended")) is reaches


# Why: a talent used "instead of Open the Gate" takes that once-a-turn moment, the Opened mark with it.
def test_a_talent_in_place_of_open_the_gate():
    f = fight([T + "iron_fist.open_hand_disarm_unique"], cl=3)
    press(f, "Open-Hand Disarm", at=None)
    press(f, "Unarmed Strike (Iron Fist)", dice=(15, 3, 3, 18, 2))
    assert any(x.event_type == "CHECK_ROLLED" for x in f.e.events) and not any("opened" in s for s in states(f.foe))


# Why: what happens to the owner is answered on whoever did it, and each action only by the talents that name it.
RIVER = "TAL_FLOWING_RIVER_"
@pytest.mark.parametrize("talent,action,mark", [
    (RIVER + "TURNING_GUARD", "Dodge", True), (RIVER + "CURRENT_BETWEEN_STEPS", "Disengage", True), (RIVER + "CURRENT_BETWEEN_STEPS", "Dodge", False)])
def test_an_action_of_ones_own_is_a_moment(talent, action, mark):
    f = fight([talent], focus=0)
    press(f, action, at=None)
    foe_strikes(f, die=4)
    assert any(x.event_type == "PASSIVE_TRIGGERED" and x.source_definition_id == talent for x in f.e.events) is mark


# Why: a second printed use in one ability is spent apart from the first, and never on the hit that opened it.
def test_the_strike_after_a_bounce_is_its_own_use():
    f = fight([T + "monkey_style.stone_skipping_strike_link_or_action_30_90_ft_thrown_skip"])
    f.ally.team_id, f.ally.position = f.foe.team_id, Position(x=f.me.position.x + 1, y=f.me.position.y + 1)
    lost = []
    for target in (FOE, FOE, ALLY):
        who = f.e.state.actors[target]
        before = who.current_hp
        press(f, "Unarmed Strike", at=target)
        lost.append(before - who.current_hp)
    assert lost[0] == lost[1] < lost[2]


# Why: a method talent asks for a weapon by its armory tags, the words its buttons already read.
@pytest.mark.parametrize("weapon,talent,method,fires", [
    ("zi_wu", "hook_catch_and_turn", "Hooking: Pull", True), ("gou_shuang_gou", "hook_catch_and_turn", "Hooking: Pull", False),
    ("jie_bian", "foundation_arsenal_mastery#binding_line", "Hooking: Pull", True), ("chui", "iron_against_iron", "Breaking", True)])
def test_a_landed_method_asks_for_its_weapon(weapon, talent, method, fires):
    f = press(fight([T + "weapons." + talent, "WEAPONS_BASE_APPLY_WEAPON_METHOD"], "weapon." + weapon), method)
    assert any(x.event_type == "PASSIVE_TRIGGERED" and talent in x.source_definition_id for x in f.e.events) is fires


# Why: a power made "with your weapon" uses one that is in the hand, not a chair nobody picked up.
def test_a_strike_of_ones_own_uses_the_held_weapon():
    f = fight([T + "weapons.iron_against_iron"], "weapon.bi_shou")
    assert "bi_shou" in own_strike(f.e, f.me, "weapon").source_definition_id


# Why: stored damage is spent by half and dealt in full.
def test_held_harm_is_returned():
    f = fight([T + "guardian.take_the_blow_guardian_s_reprisal_punishment_returned#punishment_returned"])
    store(f.e, f.me, 20, "blow", FOE)
    before = f.foe.current_hp
    press(f, "Unarmed Strike", dice=(15, 3, 2))
    assert before - f.foe.current_hp >= 20 and [c.data["amount"] for c in f.me.conditions.values()] == [10]
