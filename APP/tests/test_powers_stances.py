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
    f = Fight(["TAL_BERSERKER_DREADNOUGHT", "TAL_BERSERKER_MARAUDER"])
    f.me_uses("Dreadnought")
    assert mods(f.me, "armor_class") == [-2] and "adrenaline" in conds(f.me)
    assert not [row for row in f.e.legal_candidates() if row.display_name == "Marauder"], "one Adrenaline talent a turn"


def test_on_kill_drop_and_mark():
    f = Fight([T + "berserker.savage_focus_sanguine_invigoration#sanguine_invigoration"])
    f.foe.current_hp = 1; f.me_hits()
    assert f.me.temporary_hp == 10
    f = Fight([T + "warleader.core_shouts_morale_miracles#legion_unending", "WARLEADER_BASE_SET_THE_STANDARD"])
    f.me.resources["resource:named.momentum_mark"] = 2
    f.e.typed_reaction_rows[ME] = [row for row in f.e.typed_reaction_rows[ME] if "legion" in row["feature_id"]]  # no Brace first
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


def test_saber_methods():
    """A character fights with the one method picked for the Aspect; until then with the first printed."""
    from character_creation.feature_choices import picked_components

    methods = [f"SABERS_BASE_{name}_METHOD" for name in ("BATTLEFIELD_DAO", "DUAN_DAO_CLOSE_CUT", "EXECUTION_SABER", "CAVALRY_CRESCENT", "CRUEL_EDGE")]
    owned = {"automatic_aspect_component_record_ids": ["SABERS_BASE_SABER_LINE_PRESSURE", *methods]}
    for picked, kept in (({}, methods[0]), ({"saber_method": [methods[4]]}, methods[4])):
        assert picked_components({**owned, **picked}) == ["SABERS_BASE_SABER_LINE_PRESSURE", kept]
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao", "name": "Dao", "quantity": 1}]}}
    for method, walk, pressed, lost, pushed, wounds in (  # the first method is always there: walking 10 feet adds PB
            (methods[2], 0, False, 6, 0, 0), (methods[2], 0, True, 14, 0, 0), (methods[3], 20, False, 10, 1, 0),
            (methods[3], 10, False, 10, 0, 0), (methods[4], 0, False, 6, 0, 1)):
        f = Fight([method], kit=kit)
        if pressed:
            f._give(FOE, {"type": "mark", "mark": "Guard Pressured", "applies_to": "target"})
        end, before = f.me.position, (f.foe.current_hp, f.foe.position.x)
        f.e.state.current_actor_id = ME; ready(f.e)
        if walk:
            f.me.position = end.model_copy(update={"y": end.y + walk // 5}); use(f.e, f"Move to {end.x},{end.y}")
        script(f.e, [15, 4, 1, 1, 1]); use(f.e, "Dao (Saber / Broadsword) attack", FOE)
        assert (before[0] - f.foe.current_hp, f.foe.position.x - before[1], conds(f.foe).count("saber_wound")) == (lost, pushed, wounds), (method, walk)


def test_barrage():
    """One more shot as a Bonus Action once the Attack action shot; a second hit in the turn sets off the hit counters."""
    talent = T + "barrage."
    focus, blowback, pin = (talent + name for name in ("blitz_focus_hammering_shots_focus", "blowback_barrage_mobile_barrage_blitz", "pinning_volley_blitz"))
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.duan_gong", "name": "Duan Gong", "quantity": 1},
                                      {"item_id": "tianxia.mortal.gear.arrows_20", "name": "Arrows (20)", "quantity": 1}]}}
    for ids, button, held, damage, left, pushed, state in (
            ([], "Barrage", 0, 3, 0, 0, ""),
            ([focus + "#hammering_shots"], "Hammering Shots", 1, 3 + 2 + 4, 0, 0, ""),
            ([focus + "#blitz_focus"], "Barrage", 0, 3, 1, 0, ""),
            ([blowback], "Barrage", 0, 3 + 1, 0, 2, ""),
            ([pin], "Barrage", 0, 3, 0, 0, "restrained")):
        f = Fight(["BARRAGE_BASE_BARRAGE", *ids], kit=kit, focus=held)
        f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 6})
        f.e.state.current_actor_id = ME; ready(f.e)
        shot = f"Duan Gong (Shortbow): {button}"
        assert shot not in {row.display_name for row in f.e.legal_candidates()}
        script(f.e, [15, 3]); use(f.e, "Duan Gong (Shortbow) attack", FOE)
        before, at = f.foe.current_hp, f.foe.position.x
        script(f.e, [15, 3, 1, 1]); use(f.e, shot, FOE)
        got = (before - f.foe.current_hp, f.me.resources[FOCUS], f.foe.position.x - at)
        assert got == (damage, left, pushed) and state in conds(f.foe), (ids, button, got, conds(f.foe))


def test_a_step_through_an_area_whose_rows_only_carry_modifiers():
    f = Fight([T + "death.court_of_the_ninth_grave_death_domain"], cl=17, resonance=20, primary="Resonance")
    f.me_uses(next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Court of the Ninth Grave")))
    assert zones.typed_zones(f.e)
    here = f.foe.position
    assert zones.edge_save(f.e, f.foe, here, here.model_copy(update={"x": here.x + 1})) is None
