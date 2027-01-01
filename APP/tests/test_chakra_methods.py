"""Real Wheel buttons and hit/save windows on an isolated Chakra sheet."""
import pytest
from tests import h1_support as h
from tests.foundation_fight import Fight, ME, ALLY, FOE
from unittest.mock import patch

PATH = "tianxia.path.chakra"
FEATURE = PATH + ".feature."
CP = "resource:core.chakra"


def fight(*ids, method=None, cl=10, moves=(), center=(), also=(), **kw):
    original = h.sheet

    def sheet(mids, **opts):
        sheet = original([mid for mid in mids if not mid.startswith(FEATURE)], **opts)
        if not mids:
            return sheet
        sheet["identity"].update(path="Chakra", key_ability="WIS", proficiency_bonus=2 + (cl - 1) // 4)
        if method:
            sheet["identity"]["primary_method_id"] = f"METHOD-{method}"
        sheet["ability_scores_and_statistics"]["primary_resource"] = {"name": "Chakra Points", "maximum": 30}
        sheet["path_and_subpath"] = {"path_record_ids": [PATH], "path_feature_record_ids": [FEATURE + n for n in (*moves, *also)],
                                    "wheels": {"open": [h.mechanics()[FEATURE + n]["move"] for n in moves], "primary": [], "foundation": [], "center": list(center)}}
        return sheet

    with patch.object(h, "sheet", sheet):
        return Fight(["insight." + n for n in ids] or [FEATURE + "chakra_awakening"], cl=cl, **kw)


@pytest.mark.parametrize("level,price", [(1, 0), (10, 2), (20, 4)])
def test_seed_pays_with_temporary_hp_first_and_only_once(level, price):
    f = fight(method=136, cl=level)
    f.me.temporary_hp = 2
    f.me_hits()
    f.me_hits()
    assert f.me.temporary_hp == 0
    assert f.me.maximum_hp - f.me.current_hp == price
    assert sum(e.event_type == "DAMAGE_COMMITTED" and e.payload["damage_type"] == "FIRE" for e in f.e.events) == 1


def test_shared_aim_keeps_advantage_but_only_the_first_shot_gets_damage():
    f = fight("two-tracks-in-the-mud", cl=4, moves=["tigers_mark"])
    button = next(c.display_name for c in f.e.legal_candidates() if "Choose a shooter" in c.display_name)
    f.me_uses(button, FOE)
    f.me_hits()
    f.me_hits()
    assert [e.payload["mode"] for e in f.e.events if e.event_type == "ATTACK_ROLLED"] == ["ADVANTAGE"] * 2
    assert sum(e.event_type == "DAMAGE_COMMITTED" and e.payload["damage_type"] == "PIERCING" for e in f.e.events) == 1


def test_rescue_restores_points_and_uses_the_wheel_for_the_round():
    f = fight("a-breath-in-reserve", cl=12, moves=["sink_the_heel"])
    f.me.resources[CP] = 1
    f.save(ALLY, "CON", False, "prone")
    assert f.me.resources[CP] == 5 and f.me.reaction_available
    assert not any(c.condition_id.endswith(".prone") for c in f.ally.conditions.values())
    assert f.me.turn_flags["once_per_round:typed." + FEATURE + "sink_the_heel"] == f.e.state.round_number


def test_take_the_weight_protects_before_damage_and_does_not_use_a_reaction():
    f = fight(method=133)
    f.ally.current_hp = 20
    f.foe_hits(24, who=ALLY)
    assert f.ally.current_hp == 20 and f.me.reaction_available
    assert 0 < f.me.maximum_hp - f.me.current_hp < 24
    assert f.foe.current_hp < f.foe.maximum_hp



def test_bloodied_healing_rerolls_each_one_only_once_and_returns_a_donated_die():
    from combat import typed_executor as te
    from tests.foundation_fight import script
    f = fight("warm-hands-remember", cl=1)
    f.ally.current_hp = 5
    ctx = te.context(f.e, f.me, "test:restore", [f.ally])
    script(f.e, [1, 1, 1, 5])
    te.block_healing(ctx, {"type": "healing", "applies_to": "target", "dice": {"count": 2, "sides": 8},
                           "reroll_ones_if": "bloodied", "recover_rerolled_hit_die": True})
    assert f.ally.current_hp == 11
    ctx.typed.update(reroll_ones=True, recover_rerolled_hit_die=True)
    script(f.e, [1, 7])
    assert te._spent_hit_dice(ctx, {"hit_dice": 1}, f.me) == 7
    assert not f.me.turn_flags.get("_round_hit_dice_spent")


def test_flood_plays_two_open_buttons_with_no_bonus_action_or_points():
    f = fight("flood-through-seven-gates", cl=16, moves=["sink_the_heel", "share_the_beat", "tigers_mark"])
    f.me.resources[CP] = 1
    f.e._system_start_turn()
    used = [key for key, value in f.me.turn_flags.items() if key.startswith("once_per_round:typed.") and value == f.e.state.round_number]
    assert len(used) == 2 and "once_per_round:typed." + FEATURE + "share_the_beat" in used
    assert f.me.resources[CP] == 19 and f.me.bonus_action_available

def test_child_armor_protects_both_recipients():
    f = fight("the-child-behind-you", cl=8, moves=["share_the_beat"])
    f.me_uses("Share the Beat", ALLY)
    for creature in (f.me, f.ally):
        assert [m.value for m in creature.modifiers.values() if m.target_field == "armor_class"] == [2]


def joined(cl, opened, *insights):
    from tests.test_chakra_path import bout, combat
    original = combat._sheet

    def sheet(*args, **kw):
        doc = original(*args, **kw)
        doc["aspects_and_talents"]["cultivation_insight_record_ids"] = ["insight." + name for name in insights]
        return doc

    with patch.object(combat, "_sheet", sheet):
        return bout(cl, opened)


@pytest.mark.parametrize("cl,expected", [(12, 10), (17, 20), (20, 20)])
def test_falling_releases_the_ally_before_the_circuit_step(cl, expected):
    from tests.test_chakra_path import picking
    with picking("Rising"):
        f = joined(cl, ["eye", "water", "root"], "a-hand-on-the-gunwale")
    f._give(ALLY, {"type": "condition", "condition": "restrained", "applies_to": "target"})
    assert any(c.condition_id.endswith(".restrained") for c in f.ally.conditions.values())
    f.me_uses("Slip the Net: Slip through")
    assert f.ally.temporary_hp == expected
    assert not any(c.condition_id.endswith(".restrained") for c in f.ally.conditions.values())


def test_burning_blood_gives_no_shield_for_the_gunwale_to_answer():
    from combat.gate2_engine import lose_hp
    from tests.test_chakra_path import picking
    with picking("Rising"):
        f = joined(12, ["eye", "water", "root"], "a-hand-on-the-gunwale")
    lose_hp(f.e, f.me, f.me.current_hp // 2 + 1, "cost")
    with picking("points"):
        f.me_uses("Slip the Net: Slip through")
    assert f.me.temporary_hp == f.ally.temporary_hp == 0


def test_opening_can_keep_the_credit_and_read_the_enemy():
    from combat.wheel_moves import LAST
    f = joined(10, ["water", "eye", "heart"], "read-the-next-blow", "red-milk-of-the-banyan")
    assert f.me.turn_flags[LAST] == "water"
    assert any("Vulnerabilities" in str(x.payload.get("log")) for x in f.e.events)
    for cp in [38, 37]:
        f.next_round()
        f.me_uses("Slip the Net: Take an ally", ALLY)
        assert f.me.resources[CP] == cp


def test_paid_assist_rolls_the_die_and_relays_to_a_different_ally():
    from tests.foundation_fight import script, typed_reactions
    f = fight("a-quiet-seat", cl=4, moves=["still_the_mind"])
    roll = f.e.roller.d20(modifier=2, actor_id=ME, reason="SAVE:test:wave:DEX", mode="NORMAL")
    script(f.e, [4])
    with f.e.d20_scope({"kind": "save", "actor_id": ME, "ability": "DEX", "source_id": "test:wave"}):
        result = typed_reactions.on_save(f.e, f.me, "DEX", roll.total + 5, roll, "test:wave")
    assert result.total == roll.total + 5 and f.me.resources[CP] == 29
    assert any(c.condition_id.endswith(".save_against") for c in f.ally.conditions.values())



@pytest.mark.parametrize("center,remaining", [([], 29), (["water"], 30)])
def test_extra_companion_move_uses_button_price_and_preserves_normal_use(center, remaining):
    from tests.foundation_fight import typed_reactions
    f = fight("the-other-bank", cl=8, moves=["slip_the_net"], center=center)
    intent = f.e._active_intent = f._intent(FOE, ALLY)
    typed_reactions.on_attacked(f.e, f.foe, f.ally, {"source_definition_id": "test:attack", "reach_ft": 5}, intent)
    assert f.me.resources[CP] == remaining and not f.me.reaction_available
    assert "once_per_round:typed." + FEATURE + "slip_the_net" not in f.me.turn_flags
    assert any(e.event_type == "MOVEMENT_COMMITTED" for e in f.e.events[f.mark:])


def test_the_way_through_the_door_is_retraced(monkeypatch):
    from combat import needle
    from combat.gate2_runtime_models import RuntimeObjectState
    from tests.test_powers_vessels import duel
    original = h.sheet

    def sheet(ids, **kw):
        return original([*ids, "insight.anchor-in-the-breath"] if ids else [], **kw)

    monkeypatch.setattr(h, "sheet", sheet)
    f = duel(monkeypatch, 5, "phasing.narrow_step_method")
    start = f.me.position
    f.me_uses("Slip the Body")
    f.e.grid.blocked = set(f.e.grid.blocked) | {(x, start.y - 1) for x in range(16)}
    f.e.state.objects["door"] = RuntimeObjectState(
        object_id="door", object_kind="door", position=start.model_copy(update={"y": start.y - 1}), unattended=True, flammable=True,
        component=dict(kind="door", material="wood", blocks=True, interaction="simple_door", door_open=0, door_locked=1, door_jammed=0))
    ask = needle.ask

    def cross(*args, **kw):
        if args[4] == "choice:needle.rider_step":
            return [f"cell:{start.x},{start.y - 2}"]
        return args[5][:1] if "return_through" in args[4] else ask(*args, **kw)

    monkeypatch.setattr(needle, "ask", cross)
    f.me_uses("Drive the Phase: Pierce")
    paths = [x.payload["path"] for x in f.e.events if x.event_type == "MOVEMENT_COMMITTED"]
    assert len(paths) == 2 and paths[1] == paths[0][::-1]
    assert f.me.position == start and f.me.temporary_hp == 8
