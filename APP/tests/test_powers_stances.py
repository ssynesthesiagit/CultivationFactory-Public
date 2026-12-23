"""Stance, needle and shadow powers, each tried in a real fight."""
import tests.foundation_fight as ff
from combat import needle, typed_reactions, zones
from combat.source_compilation import forced_distance
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, ready, script, use

T = "tianxia.talent."
QI, FOCUS = "resource:core.qi", "resource:core.martial_focus"


def conds(who): return " ".join(c.condition_id for c in who.conditions.values())
def mods(who, field): return [m.value for m in who.modifiers.values() if m.target_field == field]


def test_dose_riders():
    for ability, cp, wanted in (
            (T + "poison.numbing_dose_1_cp_when_target_fails_save_vs_deliver_the_dose", 1, ("reaction_denied",)),
            (T + "poison.toxic_cloud_paralytic_dose_corrosive_dose#paralytic_dose", 2, ("reaction_denied", "held_fast", "bound_balance"))):
        f = Fight([ability], qi=5, focus=1)
        before = f.me.resources[QI]
        script(f.e, [15, 4, 1, 4, 4, 4])
        f.me_hits("Deliver the Dose")
        assert before - f.me.resources[QI] >= cp, ability
        assert all(w in conds(f.foe) for w in wanted), (ability, conds(f.foe))
        assert ability.endswith("paralytic_dose") or -10 in mods(f.foe, "speed_ft"), ability


def test_turn_and_initiative_openers():
    f = Fight([T + "poison.mild_inoculation"], qi=5, focus=1)
    assert f.me.conditions, "mild inoculation"
    for ability in ("TAL_BERSERKER_DREADNOUGHT", "TAL_BERSERKER_MARAUDER"):
        f = Fight([ability])
        f.me.turn_flags.clear(); f.me.conditions.clear(); f.me.modifiers.clear()
        f.e.state.round_number += 1
        typed_reactions.on_turn_start(f.e, f.me)
        assert -2 in mods(f.me, "armor_class") and "adrenaline" in conds(f.me), (ability, conds(f.me))


def test_berserker_openers_share_one_a_round():
    f = Fight(["TAL_BERSERKER_DREADNOUGHT", "TAL_BERSERKER_MARAUDER"])
    f.me.turn_flags.clear(); f.me.modifiers.clear()
    f.e.state.round_number += 1
    typed_reactions.on_turn_start(f.e, f.me)
    assert mods(f.me, "armor_class") == [-2]


def test_on_kill_drop_and_mark():
    f = Fight([T + "berserker.savage_focus_sanguine_invigoration#sanguine_invigoration"])
    f.foe.current_hp = 1; f.me_hits()
    assert f.me.temporary_hp == 10
    f = Fight([T + "warleader.core_shouts_morale_miracles#legion_unending", "WARLEADER_BASE_SET_THE_STANDARD"])
    f.me.resources["resource:named.momentum_mark"] = 2
    for standard, hp, marks in ((False, 0, 2), (True, 5, 1)):
        if standard:
            f.me_uses("Set the Standard")
        f.ally.current_hp = 5; f.foe_hits(20, who=ALLY)
        assert (f.ally.current_hp, f.me.resources["resource:named.momentum_mark"]) == (hp, marks), standard
    for response, event, more in (("overcommit_step", "moved", {"moved_ft": 15}), ("overexpose", "became_hidden", {})):
        f = Fight(["TAL_YANG_OVERBRIGHT_TRAIL", "TAL_YANG_OVERKINDLED_RESPONSES#" + response])
        f._give(FOE, {"type": "mark", "mark": "Overkindled Mark", "applies_to": "target"})
        f.e.state.current_actor_id = FOE; script(f.e, [1] * 4)
        typed_reactions.on_creature_event(f.e, f.foe, event, **more)
        assert "exposed.hidden.anyone" in conds(f.foe), (response, conds(f.foe))


def test_weight_shift_stances():
    anchor, mountain = T + "gravity.weight_arts#anchor_stance", "insight.mountain-stance"
    for ids, reduced in (([anchor], 10), ([mountain, anchor], 15)):
        f = Fight(ids, qi=5, focus=1)
        assert forced_distance(f.e, f.me, f.foe, 30) is None
        f.me_uses("Weight Shift: Body Heavying")
        assert forced_distance(f.e, f.me, f.foe, 30) == reduced, ids


def test_crushing_focus_once_a_turn():
    f = Fight(["insight.crushing-focus", T + "gravity.weight_arts#anchor_stance"], qi=5, focus=1)
    for wanted in (4, 0):  # once a turn
        hp = f.foe.current_hp
        f.e.state.current_actor_id = ME; ready(f.e); script(f.e, [1] * 6); f.me.bonus_action_available = True
        use(f.e, "External Weight Shift: Unwilling: Burden", FOE)
        assert hp - f.foe.current_hp == wanted


def test_counter_while_lightened():
    real_script, real_ask = ff.script, needle.ask
    ff.script = lambda e, d: real_script(e, [2, 18, 4, 4, 4, 4, 4, 4])
    needle.ask = lambda *a, **k: None
    try:
        for shift, hurt in (("Body Lightening", True), ("Body Heavying", False)):
            f = Fight([T + "gravity.weight_arts_counters#moon_falling_counter"], qi=5, focus=1)
            f.me_uses("Weight Shift: " + shift)
            hp = f.foe.current_hp
            f.foe_misses()
            assert (f.foe.current_hp < hp) == hurt, shift
    finally:
        ff.script, needle.ask = real_script, real_ask


def test_shaped_darkness():
    for shape, moves, wanted in (("Snagging Darkness", False, "restrained"), ("Shadow Slick", True, "PASSIVE_TRIGGERED")):
        f = Fight(["TAL_DARK_SNAGGING_DARKNESS", "TAL_DARK_SHADOW_SLICK"]); f.me.resources[QI] = 5
        f.e.state.current_actor_id = ME; f.e._append_event("TURN_STARTED", "test", actor_id=ME, payload={})
        f.me_uses("Shape Darkness: " + shape); f.me_uses(f"Darkness at {f.me.position.x},{f.me.position.y}")
        n = len(f.e.events)
        f.e.state.current_actor_id = FOE; ready(f.e); script(f.e, [1] * 8)
        if moves:
            f.me.position = f.me.position.model_copy(update={"x": f.me.position.x - 3})
            f.foe.position = f.foe.position.model_copy(update={"y": 0}); ready(f.e)
            far = max((c for c in f.e.legal_candidates() if c.display_name.startswith("Move") and c.destination),
                      key=lambda c: c.destination.x - f.me.position.x - abs(c.destination.y - f.me.position.y))
            use(f.e, far.display_name)
        else:
            zones.on_turn_start(f.e, f.foe)
        assert wanted in (conds(f.foe) + " " + " ".join(x.event_type for x in f.e.events[n:])), shape
