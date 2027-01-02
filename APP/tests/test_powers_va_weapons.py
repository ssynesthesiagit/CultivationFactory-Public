"""Weapon arts: one check for each shared rule they brought in. Each number is the one the Bible prints."""
import re

from combat import needle
from combat.flight import profile
from combat.gate2_runtime_models import Position
from combat.movement_speeds import speed
from tests.foundation_fight import Fight
from tests.h1_support import FOE, ME, ready, script, use

T = "tianxia.talent."
FIST = "Unarmed Strike"


def _fight(*ids, weapon=None, **more):
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + weapon, "name": weapon.title(), "quantity": more.pop("quantity", 1)}]}} if weapon else None
    return Fight([i if i.isupper() else T + i for i in ids], cl=17, qi=20, stamina=20, focus=1, **({"kit": kit} if kit else {}))


def _press(fight, button, *dice):
    """What each packet of my attack did."""
    seen = len(fight.e.events)
    ready(fight.e)
    script(fight.e, list(dice))
    use(fight.e, button, FOE)
    return [row.payload["hp_damage"] for row in fight.e.events[seen:] if row.event_type == "DAMAGE_COMMITTED"]


def _mark(fight, name):
    fight._give(FOE, {"type": "mark", "mark": name, "applies_to": "target", "duration": {"kind": "until_removed"}})


def _turn(fight, who):
    use(fight.e, "End turn", None, actor_id=fight.e.state.current_actor_id)
    while fight.e.state.current_actor_id != who:
        use(fight.e, "End turn", None, actor_id=fight.e.state.current_actor_id)


def _ac_when_attacked(fight):
    """My Armor Class as the foe's own attack is rolled against it."""
    _turn(fight, FOE)
    seen = len(fight.e.events)
    script(fight.e, [2, 1, 1])
    use(fight.e, FIST, ME, actor_id=FOE)
    return next(row.payload["target_ac"] for row in fight.e.events[seen:] if row.event_type == "ATTACK_ROLLED")


def _marks(fight, name):
    return [row.data.get("count", 1) for row in fight.foe.conditions.values() if f"mark.{name}" in row.condition_id]


def _tap(fight):
    fight.foe.position = Position(x=4, y=6)  # a finish pushes it away
    return _press(fight, FIST, 15)


def _highest_jump(fight):
    ready(fight.e)
    return max(int(found[1]) for row in fight.e.legal_candidates() if (found := re.match(r"Jump to .* at (\d+) ft", row.display_name)))


def test_armor_class_against_an_attack_that_is_being_rolled():  # the +1 used to refuse the foe's attack
    plain, posture = (_fight(*ids, weapon="qiang") for ids in ((), ("spear.heart_of_the_spear_stance_evolution#hold_the_line",)))
    _turn(posture, ME)  # each turn begins with the choice of posture; nobody answering takes Hold the Line
    assert _ac_when_attacked(posture) == _ac_when_attacked(plain) + 1


def test_a_guard_is_stronger_against_an_attacker_that_bears_my_mark():
    took = []
    for marked in (False, True):
        fight = _fight("sword.sword_guard_hand_reaction_when_you_adjacent_ally_takes_damage_from_a_foe_in_reach_1_cp_stamina_or_focus", weapon="jian")
        if marked:
            _mark(fight, "Sword Intent")
        before = fight.me.current_hp
        fight.foe_hits(60)
        took.append(before - fight.me.current_hp)
    assert took[0] - took[1] == 4  # the Proficiency Bonus


def test_a_mark_stops_at_its_printed_number():  # "max 2 per target" used to have no limit
    fight = _fight("sabers.cleaves_hewing_entries_cruel_edges#cruel_draw_cut", weapon="dao")
    seen = []
    for _ in range(3):
        _press(fight, "Dao (Saber / Broadsword) attack + Cruel Draw Cut", 15, 2, 2)
        seen += _marks(fight, "saber_wound")
        _turn(fight, ME)
    assert seen == [1, 2, 2]


def test_a_state_can_hold_a_climb_or_swim_speed():
    fight = _fight("monkey_style.seventy_two_earthly_transformations")
    fight.me_uses("Seventy-Two Earthly Transformations: Aquatic Beast")
    assert speed(fight.e, fight.me, "swim") == 60


def test_who_flies_on_wings_of_its_own_hovers_with_powerful_wings():
    hovers = []
    for more in ((), ("athletics.powerful_wings_technique",)):
        bird = _fight("monkey_style.seventy_two_earthly_transformations", *more)
        bird.me_uses("Seventy-Two Earthly Transformations: Golden Cicada, Sparrow or Fish")
        eater = _fight("hunger.maw_of_ten_thousand_courses_nine_beast_sovereign_course_sovereign_mantles#nine_beast_sovereign_course", *more)
        eater.me.resources["resource:named.satiety"] = 4
        eater.me_uses("Digestive Mantle: Iron Stomach")
        eater.me_uses("Nine-Beast Sovereign Course: Winged Hunger")
        hovers.append([profile(fight.e, fight.me).hover for fight in (bird, eater)])
    assert hovers == [[False, False], [True, True]]


def test_the_war_ape_reaches_25_feet_and_hits_harder():
    fight = _fight("monkey_style.seventy_two_earthly_transformations")
    plain = _press(fight, FIST, 15)
    fight.me_uses("Seventy-Two Earthly Transformations: Colossal War-Ape")
    fight.foe.position = Position(x=8, y=5)
    assert _press(fight, FIST + " (extended reach)", 15, 5, 5, 5, 5) == [*plain, 20]


def test_each_weapon_of_a_pair_has_its_own_bonus_once_a_turn():
    fight = _fight("dual_wielding.court_of_twin_moons_martial_domain", weapon="bi_shou", quantity=2)
    fight.me_uses("Court of Twin Moons")
    pressed = ("Bi Shou (Dagger) attack", "Bi Shou (Dagger) attack", "Bi Shou (Dagger) (copy 2) Paired Strike")
    first, again, other = (_press(fight, button, 15, 2, 3, 3) for button in pressed)
    assert [len(packets) for packets in (first, again, other)] == [2, 1, 2]


def test_a_blow_reads_the_marks_the_foe_bore_before_it():  # the mark it leaves itself must not earn the second effect
    effects = []
    for marked in (False, True):
        fight = _fight("TAL_BERSERKER_BATTER", "berserker.heaven_shaking_batter_exertion_ruin")
        if marked:
            _mark(fight, "Battered")
        button = next(row.display_name for row in fight.e.legal_candidates() if row.display_name.endswith("Batter"))
        _press(fight, button, 15, *[2] * 30)
        effects.append((fight.foe.position.x, any(row.condition_id.endswith("prone") for row in fight.foe.conditions.values())))
    assert effects == [(7, False), (7, True)]  # one of the printed effects (the push), then two (and Prone)


def test_a_form_can_multiply_a_jump():
    fight = _fight("spear.spear_sovereign_zenith_martial_mastery_apex", weapon="qiang")
    before = _highest_jump(fight)
    fight.me_uses("Spear-Sovereign Zenith")
    assert _highest_jump(fight) == 2 * before


def test_a_chain_opens_on_one_hit_and_finishes_on_the_next(monkeypatch):  # opener and finish used to share one use a turn
    offered = []

    def answer(engine, intent, cp, chooser, cid, options, **more):
        offered.append(more.get("name"))
        labels = more.get("labels") or {}
        return [next(option for option in options if str(labels.get(option, option)).startswith("Tap"))]

    monkeypatch.setattr(needle, "ask", answer)
    fight = _fight("MONKEY_STYLE_BASE_FINISH")
    first, second, third = (_tap(fight) for _ in range(3))
    assert sum(second) - sum(first) == 4 and third == first and offered == ["Finish the Chain"]
