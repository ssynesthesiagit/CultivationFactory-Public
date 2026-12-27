"""GROUP G (Foundations still without data, spirit awakening traditions): one table per shape, one row per ability,
so a data change that stops a feature firing or changes its price or number is caught by a real fight."""
import pytest

from tests.foundation_fight import *
from combat.movement_speeds import speed
from tests.h1_support import use

P = "tianxia.tradition.spirit."
RES = "resource:core.resonance"


def spirit(ability, **pools):
    f = Fight([P + ability], **pools)
    f.me.resources[RES] = f.me.resource_maximums[RES] = 30
    return f


def buttons(f):
    return [c.display_name for c in f.e.legal_candidates()]


def press(f, start, target=None):
    f.e.state.current_actor_id = ME
    ready(f.e)
    f.me_uses(next(name for name in buttons(f) if name.startswith(start)), target)


def has(who, condition):
    return any(c.condition_id.split(".")[-1] == condition for c in who.conditions.values())


def taken(f):
    return [x.payload["hp_damage"] for x in f.e.events if x.event_type == "DAMAGE_COMMITTED"]


def new_turn(f):
    f.next_round()
    f.e._append_event("TURN_STARTED", "test", actor_id=ME, payload={})


@pytest.mark.parametrize("ability,button,price,condition", [
    ("sovereign_will.feature.commanding_voice", "Commanding Voice: Silence", 1, "silenced"),
    ("sovereign_will.feature.commanding_voice", "Commanding Voice: Kneel", 1, "cannot_stand"),
    ("sovereign_will.feature.edict_of_heaven", "Edict of Heaven: No Reaction", 5, "reaction_denied"),
    ("sovereign_will.feature.edict_of_heaven", "Edict of Heaven: No Escape", 5, "held_at_distance"),
    ("sovereign_will.feature.edict_of_heaven", "Edict of Heaven: No Passage", 5, "deny_teleport"),
    ("thrum_of_the_grave.feature.dead_march", "Dead March", 3, "reaction_denied"),
])
def test_save_or_obey(ability, button, price, condition):
    for die, lands in ((1, True), (20, False)):
        f = spirit(ability)
        script(f.e, (die,))
        press(f, button, None if button.startswith("Edict") else FOE)
        assert f.me.resources[RES] == 30 - price
        assert has(f.foe, condition) is lands
        assert not has(f.ally, condition)


def test_possession_old_guard_turns_the_hit():
    f = Fight([P + "ancestral_channeler.feature.possession_by_the_past"], favor=2)
    f.foe_hits(9, die=12, attack_bonus=3)  # 15 against AC 14: +Wisdom modifier turns it
    assert f.me.current_hp == f.me.maximum_hp and f.me.resources["resource:named.favor"] == 1


def test_sever_one_thread_once_a_fight():
    f = spirit("fate_reader.feature.sever_one_thread")
    for _ in range(2):
        f.save(ME, "WIS", success=False, condition="frightened")
        f.next_round()
    assert f.me.resources[RES] == 20


def test_gravebeat_adds_pb_once_a_turn_to_a_marked_foe():
    f = spirit("thrum_of_the_grave.feature.gravebeat")
    press(f, "Gravebeat")
    mark = [{"type": "mark", "mark": "Resonance", "applies_to": "target", "duration": {"kind": "until_end_of_your_next_turn"}}]

    def hurt(kind, marking=()):
        before = f.foe.current_hp
        hit = {"type": "damage", "applies_to": "target", "flat": 10, "formula": "none", "damage_types": [kind]}
        f.i_force_save(FOE, "WIS", success=False, on_fail=[*marking, hit])
        return before - f.foe.current_hp

    assert hurt("psychic") == 10
    assert hurt("necrotic", mark) == 10 + f.me.proficiency_bonus
    assert hurt("psychic") == 10


@pytest.mark.parametrize("how", ["foe_misses", "made_save"])
def test_eyes_in_the_wings_presses_once_a_round(how):
    f = spirit("seraphic_molter.feature.eyes_in_the_wings")
    press(f, "Eyes in the Wings")
    for _ in range(2):
        f.foe_misses() if how == "foe_misses" else f.save(ME, "WIS", success=True)
    assert [x.payload["value"] for x in f.e.events if x.event_type == "MODIFIER_APPLIED"] == [-10]


def test_burn_away_ends_the_chosen_affliction():
    f = spirit("seraphic_molter.feature.burn_away_the_lesser_self")
    f.save(ME, "WIS", success=False, condition="charmed")
    f.foe.position = f.foe.position.model_copy(update={"x": 11})  # far from whoever caused it, who is marked all the same
    with picking("Charmed"):
        press(f, "Burn Away the Lesser Self")
    assert not has(f.me, "charmed") and any("mark.resonance" in c.condition_id for c in f.foe.conditions.values()) and f.me.resources[RES] == 25


def test_shielding_pinions_once_each_turn_and_only_three_types():
    f = spirit("seraphic_molter.feature.wingless_ascent")
    with picking("Shielding Pinions"):  # one of the three ways of each turn
        press(f, "Wingless Ascent")
    less = f.me.proficiency_bonus + 2  # Wisdom +2 on this sheet
    f.foe_hits(20, "PSYCHIC")
    f.foe_hits(20, "PSYCHIC")
    f.e.state.current_actor_id = ME
    ready(f.e)
    with picking("Shielding Pinions"):
        for _ in range(3):  # my turn, then the others': the ward is given again when mine starts
            use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
    f.foe_hits(20, "NECROTIC")
    f.foe_hits(20, "SLASHING")
    assert taken(f) == [20 - less, 20, 20 - less, 20]
    f.next_round()  # the others' turns: no second ward until mine starts
    f.foe_hits(20, "RADIANT")
    assert taken(f)[-1] == 20


@pytest.mark.parametrize("line,kind,flies", [("Kitsune, resist fire", "FIRE", True), ("Kappa, resist cold", "COLD", False)])
def test_true_yokai_form(line, kind, flies):
    f = Fight([P + "yokai_channeler.feature.true_yokai_form", P + "yokai_channeler.feature.yokai_mask#" + line.split(",")[0].lower()])
    f.me.resources[RES] = f.me.resource_maximums[RES] = 30
    press(f, "True Yokai Form: " + line)
    f.foe_hits(20, kind)
    assert taken(f) == [10] and (speed(f.e, f.me, "fly") > 0) is flies and f.me.resources[RES] == 24


@pytest.mark.parametrize("ability,start,pools,name,hp_pb,fly,strike", [
    ("mudang.feature.grand_mudang_procession", "Grand Mudang Procession", {}, "Grand Spirit Procession", 10, 40, "Spirit Strike"),
    ("soul_warden_necromancer.feature.lord_of_the_dead", "Lord of the Dead", {"soul_fragment": 1}, "Warden-Wraith", 12, 50, "Scythe"),
])
def test_summoned_helper(ability, start, pools, name, hp_pb, fly, strike):
    f = spirit(ability, **pools)
    press(f, start)
    made = next(a for i, a in f.e.state.actors.items() if i not in (ME, ALLY, FOE))
    assert made.display_name.startswith(name) and made.current_hp == hp_pb * f.me.proficiency_bonus and made.fly_speed_ft == fly
    assert f.me.resources[RES] == 20 and not f.me.resources.get("resource:named.soul_fragment")
    made.position = f.foe.position.model_copy(update={"x": f.foe.position.x + 1})
    f.e.state.current_actor_id = ME
    ready(f.e)
    before = f.foe.current_hp
    if name == "Warden-Wraith":  # the wraith strikes by my Bonus Action
        script(f.e, (15, 15, 5, 5, 5, 5))
        use(f.e, next(n for n in buttons(f) if strike in n), FOE)
    else:
        use(f.e, "Command " + name)
        f.e.state.current_actor_id, made.action_available = made.entity_id, True
        script(f.e, (15, 15, 5, 5, 5, 5))  # two d20 (it flanks), then the damage dice
        use(f.e, next(n for n in buttons(f) if strike in n), FOE, actor_id=made.entity_id)
    assert before - f.foe.current_hp == 22  # 4d10 (all fives) + Wisdom 2


@pytest.mark.parametrize("button", ["Ash-Veil Mercy", None])
def test_ash_mercy_boundary(button):
    f = Fight("red_lotus_ash_returning_v0_2B", "Refined", held=1, refined="refined_ash_mercy_boundary")
    if button:
        f.me_uses(button)
        assert f.me.temporary_hp >= f.me.proficiency_bonus
    else:  # Red Lotus Cautery: the temporary HP comes after the damage, so it soaks none of it
        f.foe_hits(24)
        assert f.me.temporary_hp == f.me.proficiency_bonus
        assert f.me.maximum_hp - f.me.current_hp == taken(f)[0]


@pytest.mark.parametrize("stage,refined,mode", [("Awakened", None, "NORMAL"), ("Refined", "refined_moon_well_root", "ADVANTAGE")])
def test_moon_well_root_against_magical_sleep(stage, refined, mode):
    f = Fight("taiyin_lunar_body_v0_2B", stage, refined=refined)
    f.save(ME, "WIS", success=True, condition="unconscious")
    assert [x.payload.get("mode") for x in f.e.events if x.event_type == "SAVE_ROLLED"] == [mode]
