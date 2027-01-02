"""Way of Unmaking: Ruin Channel and what works on top of it, all as data on general parts."""
import pytest

from combat import item_uses, typed_reactions
from combat.penalty_instances import armor_class
from combat.save_adjustments import _bonus
from combat.typed_executor import check_mode
from tests.foundation_fight import ALLY, FOE, ME, Fight
from tests.h1_support import give, ready, script, use

RC = "TAL_UNMAKING_RUIN_CHANNEL"
T = "tianxia.talent.unmaking."
ARTS = T + "foundation_ruin_anti_structure_arts#"
FORMS = T + "first_second_ruin_forms#"
STRAIN = "resource:named.black_vein_strain"
DAGGER = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.bi_shou", "name": "Bi Shou (Dagger)", "quantity": 1}]}}
DART = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fei_biao", "name": "Fei Biao (Flying Dart)", "quantity": 10}]}}


def fight(*talents, **kw):
    return Fight([RC, *talents], qi=5, **kw)


def channel(f, button="Unarmed Strike"):
    """Use Ruin Channel, then hit with ``button`` (or its weapon's attack); the events of the hit."""
    ready(f.e)
    f.me_uses("Ruin Channel")
    ready(f.e)
    mark = len(f.e.events)
    f.me_hits(next(c.display_name for c in f.e.legal_candidates()
                   if c.display_name == button or c.display_name.startswith(button) and c.display_name.endswith("attack")))
    return f.e.events[mark:]


def next_turn(f):
    f.e.state.current_actor_id = ME
    f.e._close_turn(ME)
    f.e.state.round_number += 1
    f.e._system_start_turn()


def dealt(events, source):
    return [e.payload["damage_type"] for e in events if e.event_type == "DAMAGE_COMMITTED" and str(e.source_definition_id).endswith(source)]


def names(creature):
    return {c.condition_id.split(".")[-1] for c in creature.conditions.values()}


def cracks(f):
    return [c.data["count"] for c in f.me.conditions.values() if c.condition_id.startswith(item_uses.CRACK)]


@pytest.mark.parametrize("talents, turns, hp_lost, strain", [
    ((), 1, 4, 0),                                                     # unspent: PB self-damage at your next turn
    ((T + "ruin_sheath_method_channel",), 1, 0, 0),                    # Sheath: still up after one turn
    ((T + "ruin_sheath_method_channel",), 2, 0, 1),                    # Sheath: pays Strain instead of PB
])
def test_a_state_pays_its_price_when_its_time_runs_out_unspent(talents, turns, hp_lost, strain):
    f = fight(*talents)
    f.me_uses("Ruin Channel")
    hp = f.me.current_hp
    for _ in range(turns):
        next_turn(f)
    assert (hp - f.me.current_hp, f.me.resources[STRAIN]) == (hp_lost, strain)


@pytest.mark.parametrize("kit, button, strain, crack", [(None, "Unarmed Strike", 1, []), (DAGGER, "Bi Shou", 0, [1])])
def test_the_next_hit_takes_the_dice_and_its_channel_price_once(kit, button, strain, crack):
    f = fight(**({"kit": kit} if kit else {}))
    events = channel(f, button)
    assert dealt(events, RC) == ["FORCE"] and (f.me.resources[STRAIN], cracks(f)) == (strain, crack)
    assert "ruin_channel" not in names(f.me)


def test_a_weapon_breaks_at_its_third_crack():
    f = fight(kit=DAGGER)
    seen = []
    for _ in range(3):
        channel(f, "Bi Shou")
        seen.append(cracks(f))
        next_turn(f)
    assert seen == [[1], [2], []] and "destroyed_item" in names(f.me)


# Pay with the Hilt: only behind a cracked weapon, and the Crack that breaks it takes the whole blow and charges a fist.
def test_a_cracked_weapon_takes_the_blow():
    f = fight(T + "pay_with_the_hilt", kit=DAGGER, cl=21)
    f.me.maximum_hp = f.me.current_hp = 900
    f.me.resources["resource:core.qi"] = 20
    lost = []

    def blow():
        hp = f.me.current_hp
        f.foe_hits(80)
        lost.append(hp - f.me.current_hp)

    blow()
    channel(f, "Bi Shou")
    blow()
    assert cracks(f) == [2] and "ruin_channel" not in names(f.me)
    blow()
    assert lost[0] == 80 and 20 <= lost[1] <= 74 and lost[2] == 0
    assert {"destroyed_item", "ruin_channel"} <= names(f.me)


def test_a_would_crack_line_can_stop_the_crack_and_a_mend_clears_one():
    f = fight(T + "weapon_pays_first_channel_1_turn", kit=DAGGER)  # 2 x PB instead of the Crack
    hp = f.me.current_hp
    channel(f, "Bi Shou")
    assert (cracks(f), hp - f.me.current_hp) == ([], 8)
    channel(f, "Bi Shou")  # once a turn: the same turn's second Crack lands
    assert cracks(f) == [1]
    assert item_uses.mend_crack(f.e, f.me, source="test") and cracks(f) == []


@pytest.mark.parametrize("talent, button, kit, holds", [
    (T + "black_vein_palm_black_vein", "Unarmed Strike", None, lambda f, e: f.me.resources[STRAIN] == 2 and dealt(e, "black_vein") == ["FORCE"]),
    (T + "ruin_bitten_edge_channel", "Bi Shou", DAGGER, lambda f, e: [m.value for m in f.foe.modifiers.values()] == [-10]),  # it cracked
    (T + "ruin_needle_channel", "Fei Biao", DART, lambda f, e: "reaction_denied" in names(f.foe)),
    (T + "wound_that_refuses_execution", "Unarmed Strike", None,  # an event line's damage counts as an Unmaking talent's
     lambda f, e: [m.target_field for m in f.foe.modifiers.values()] == ["healing_reduction"]),
])
def test_chapter_lines_answer_the_channelled_hit(talent, button, kit, holds):
    f = fight(talent, **({"kit": kit} if kit else {}))
    assert holds(f, channel(f, button))


def test_second_ruin_form_adds_pb_to_the_internal_channel():
    f = fight(FORMS + "second_ruin_form_black_palm_vessel")
    f.me_uses("Second Ruin Form: Black Palm Vessel")
    assert dealt(channel(f), "black_palm_vessel") == ["FORCE"]  # the +PB, beside the form's own 1/turn dice


def test_a_one_cp_event_line_is_paid_from_the_path_pool_and_refunded_on_the_kill():
    f = fight(ARTS + "shred_the_temporary_shape")
    f.foe.creature_types = ("Construct",)
    assert dealt(channel(f), "shred_the_temporary_shape") == ["FORCE"] and f.me.resources["resource:core.qi"] == 4
    typed_reactions.on_event(f.e, {"kind": "own_kill", "actor": f.me, "subject": f.e.state.actors[FOE], "source_id": "test"})
    assert f.me.resources["resource:core.qi"] == 5


# Way of Beauty (same shared parts: one-use roll modes, level amounts, "either condition" targets).

ADORN = "BEAUTY_BASE_ADORN_THE_MOMENT"
GRACE = "tianxia.talent.beauty.courtly_grace_shared_spotlight_beautiful_warning#"
CHECK, ARMOR = "Adorn the Moment: Advantage on the next check", "Adorn the Moment: AC against the next attack"


@pytest.mark.parametrize("talents,checks,shared", [((), 1, False), ((GRACE + "courtly_grace", GRACE + "shared_spotlight"), 2, True)])
def test_a_next_check_mode_is_spent_by_the_checks_it_covers(talents, checks, shared):
    # Adorn: Advantage on the next check (two with Courtly Grace), or AC against the next attack; Shared Spotlight gives both people.
    f = Fight([ADORN, *talents], qi=5)
    ready(f.e)
    target = ALLY if shared else ME
    use(f.e, ARMOR, target)
    assert [armor_class(f.e, c) for c in (f.me, f.ally)] == [2, 2 if shared else 0]  # +2 from CL 10
    ready(f.e)
    use(f.e, CHECK, target)
    for left in range(checks, 0, -1):
        assert check_mode(f.me, "DEX", "Acrobatics", engine=f.e) == "ADVANTAGE", left
        f.e._append_event("CHECK_ROLLED", "test", actor_id=ME, payload={"ability": "DEX", "skill": "Acrobatics"})
    assert check_mode(f.me, "DEX", "Acrobatics", engine=f.e) == "NORMAL"


@pytest.mark.parametrize("command,applied", [("Stop or Wait", {"commanded"}), ("Kneel", {"prone", "commanded"})])
def test_a_target_may_need_either_a_mark_or_a_condition(command, applied):
    # Red Lip Command reaches only a Charmed or Beauty-Marked creature; the obeying target loses its turn's action.
    f = Fight([ADORN, "tianxia.talent.beauty.red_lip_command"], qi=5)
    ready(f.e)
    give(f.e, ME, cp=2)
    label = f"Red Lip Command: {command}"
    assert label not in {c.display_name for c in f.e.legal_candidates()}
    f.e._apply_condition(f.foe, "condition:typed.charmed", "test", ME, expires_on="UNTIL_REMOVED", data={})
    ready(f.e)
    script(f.e, [1])
    use(f.e, label, FOE)
    assert applied <= names(f.foe)


@pytest.mark.parametrize("tempo,speed,fear", [("March", 35, 0), ("Calm", 30, 1)])
def test_an_area_carries_its_bonus_to_allies_only(tempo, speed, fear):
    # Keep the Measure: March adds Speed, Calm adds to saves against Frightened and Charmed, for allies in the area.
    f = Fight(["MUSIC_BASE_KEEP_THE_MEASURE"], qi=5)
    ready(f.e)
    use(f.e, f"Keep the Measure: {tempo}")
    assert (f.e._effective_speed(f.ally), _bonus(f.e, f.ally, "WIS", ["frightened"])) == (speed, fear)
    assert (f.e._effective_speed(f.foe), _bonus(f.e, f.foe, "WIS", ["frightened"])) == (30, 0)


def test_a_broken_wall_takes_the_technique_that_raised_it_along():
    """The Ruin that breaks what a foe made locks what it was made with ("pick": "made_it"); the wall knows the blow by its Aspect."""
    from combat.gate4_engine import Gate4ControllerEngine
    from tests.h1_support import ROOT, bundle, finish_direct_setup
    from tests.turn_support import end_turn

    e = Gate4ControllerEngine(ROOT, match_seed="A", typed_bundles=(bundle(["UNMAKING_BASE_UNMAKING_INITIATION", "TAL_UNMAKING_BLACK_TRACE"]),
                                                                   bundle(["ICE_BASE_CRYSTALLIZE_PATH"], actor_id=FOE)),
                              roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                            "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 6, "y": 6}}})
    finish_direct_setup(e)

    def turn_of(who):
        while e.deciding_actor().entity_id != who:
            end_turn(e)

    def offered(word):
        return [c.display_name for c in e.legal_candidates() if word in c.display_name]

    turn_of(FOE)
    use(e, next(n for n in offered("Crystallize Path") if " 5,6" in n), None, actor_id=FOE)
    wall = next(z for z in e.state.zones.values() if z.active)
    turn_of(ME)
    script(e, [19] + [9] * 9)
    use(e, next(n for n in offered("Black Trace: Crack") if f"{wall.center.x},{wall.center.y}" in n), None, actor_id=ME)
    turn_of(FOE)
    assert not offered("Crystallize Path")
    e.state.round_number += 10
    end_turn(e)
    turn_of(FOE)
    assert offered("Crystallize Path")
