"""Group C (poison, disease, death, blood, retribution, pressure points, berserker): each row proves an ability that
did nothing now does its printed thing in a fight. One test per shape."""
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, bundle, ready, script, use

from combat import motion
from combat import typed_executor as T
from combat.typed_executor import bears_mark
from combat.typed_reactions import on_turn_start

PP = "tianxia.talent.pressure_points."
SEAL = PP + "seal_talents_consume_1_point_on_target#grip_seal"
SAVAGE = "tianxia.talent.berserker.savage_focus_sanguine_invigoration"
HEAVY = "tianxia.talent.berserker.heavy_swing_exertion"
POISON = "tianxia.talent.poison."
CORE = POISON + "core_venom_formulas_cultivation_severing_toxin#"
BODY = POISON + "delayed_lingering_venom_body_arts#"
VENOM = POISON + "venom_sovereign_incarnation_apex_attrition"
DIS = "tianxia.talent.disease."


def fight(ids, cl=10, **pools):
    f = Fight(ids, focus=1, cl=cl, qi=30, **pools)
    f.foe.armor_class = 1
    return f


def held(actor):
    return {c.condition_id.removeprefix("condition:typed.").split(".actor")[0] for c in actor.conditions.values()}


def press(f, button, target=None, dice=()):
    """Take the button on a fresh turn; returns the foe's lost HP."""
    ready(f.e)
    hp = f.foe.current_hp
    script(f.e, dice)
    use(f.e, button, target)
    return hp - f.foe.current_hp


def apply(f, subject, *effects, dc=15):
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = T.Context(f.e, f.foe, action, None, {"numbers": {"pb": 4, "save_dc": dc}}, [subject], subject, {})
    T.run_effects(ctx, list(effects))


def test_batter_and_its_exertions():
    """Catches: Batter compiling to no button, Brutal Strike paying on a miss, an 'already Battered' rider on a fresh foe."""
    smash = "TAL_BERSERKER_LEG_SMASHER"
    f = fight(["TAL_BERSERKER_BATTER", "TAL_BERSERKER_BRUTAL_STRIKE", smash, HEAVY])
    saves = lambda: sum(e.event_type == "SAVE_ROLLED" for e in f.e.events)
    press(f, "Unarmed Strike: Batter + Leg-Smasher", FOE, (15, 3))
    assert bears_mark(f.foe, ME, "Battered") and saves() == 0
    press(f, "Unarmed Strike: Batter + Leg-Smasher", FOE, (15, 3, 2))
    assert saves() == 1
    press(f, "Unarmed Strike: Batter + Heavy Swing", FOE, (15, 3, 2))
    assert "stunned" in held(f.foe)
    plain = press(f, "Unarmed Strike: Batter", FOE, (15, 3))
    assert press(f, "Unarmed Strike: Batter + Brutal Strike", FOE, (15, 3)) == plain + 10
    f.foe.armor_class = 60
    assert press(f, "Unarmed Strike: Batter + Brutal Strike", FOE, (2,)) == 0


def test_adrenaline_buttons():
    """Catches: the Adrenaline talents having no button, so the base ability does nothing."""
    for talent, button, mark in (("TAL_BERSERKER_BERSERK", "Berserk", "held_defense"),
                                 ("TAL_BERSERKER_JUGGERNAUT", "Juggernaut", "body_adrenaline_juggernaut"),
                                 ("TAL_BERSERKER_DREADNOUGHT", "Dreadnought", "save_against"),
                                 ("TAL_BERSERKER_MARAUDER", "Marauder", None)):
        f = fight([talent])
        speed = f.e._effective_speed(f.me)
        press(f, button)
        assert "state.adrenaline" in held(f.me), button
        assert mark is None or mark in held(f.me), button
        if button == "Marauder":
            assert f.e._effective_speed(f.me) == speed + 15
        if button == "Juggernaut":
            assert motion.ignores_difficult(f.e, f.me) and motion.floors_speed(f.e, f.me)


def test_heaven_crushing_pays_only_on_a_battered_foe():
    hurt = []
    for battered in (False, True):
        f = fight(["TAL_BERSERKER_HEAVEN_CRUSHING_EXERTION", "TAL_BERSERKER_BATTER"], cl=20)
        if battered:
            press(f, "Unarmed Strike: Batter", FOE, (15, 3))
        hurt.append(press(f, "Heaven-Crushing Exertion", None, (15,) + (3,) * 9))
        assert bears_mark(f.foe, ME, "Battered")
    assert hurt[1] == hurt[0] + 24


def test_savage_refills_focus_only_after_a_kill():
    focus = "resource:core.martial_focus"
    for killed in (False, True):
        f = fight([SAVAGE])
        f.me.resources[focus] = 0
        if killed:
            apply(f, f.me, {"type": "state", "name": "savage_ready", "applies_to": "target", "duration": "until_end_of_turn"})
        press(f, "Savage")
        assert f.me.resources[focus] == int(killed)
    f = fight([SAVAGE])
    f.foe.current_hp = 1
    press(f, "Unarmed Strike", FOE, (15,))
    assert any(e.payload.get("condition_id") == "condition:typed.state.savage_ready" for e in f.e.events
               if e.event_type == "CONDITION_APPLIED")


def test_point_reach():
    """Meridian Flick and Chamber of Nine Gates: a foe out of reach becomes a legal Precision Contact."""
    for talent, button, square in ((PP + "meridian_flick", "Meridian Flick", 6),
                                   (PP + "chamber_of_nine_gates_domain", "Chamber of Nine Gates", 9)):
        f = fight(["PRESSURE_POINTS_BASE_PRECISION_CONTACT", talent], stamina=10)
        f.foe.position = f.foe.position.model_copy(update={"x": square})
        reach = lambda: any(c.display_name == "Precision Contact" and c.actor_id == ME for c in f.e.legal_candidates())
        assert not reach(), button
        press(f, button)
        ready(f.e)
        assert reach(), button


def test_point_care_and_counters():
    f = fight([PP + "foundation_points_seals_counterpoints#empty_hand_anesthetic",
               PP + "counterpoints_diagnostics#pulse_diagnosis_gentle_release"])
    press(f, "Empty-Hand Anesthetic", ALLY)
    assert f.ally.temporary_hp > 0 and "save_against" in held(f.ally)
    apply(f, f.ally, {"type": "save", "ability": "con", "applies_to": "target", "dc": "technique_save_dc", "on_success": [],
                      "on_fail": [{"type": "condition", "condition": "poisoned", "applies_to": "target",
                                   "duration": "one_minute"}]}, dc=12)
    assert "poisoned" in held(f.ally)
    press(f, "Pulse Diagnosis & Gentle Release", ALLY, (20,))
    assert "poisoned" not in held(f.ally)
    rows = bundle([PP + "foundation_points_seals_counterpoints#interrupting_point"])["typed_reactions"]
    row = next(r for r in rows if r.get("name") == "Interrupting Point")
    assert (row["kind"], row["requires_mark"], row["range_ft"]) == ("technique_used", "Point", 30)


def test_seals_need_a_point_and_disarm():
    """Catches Grip Seal's failed save applying nothing (Sealed Grip Scripture is built on it)."""
    for name, button in ((SEAL, "Grip Seal"), (PP + "foundation_points_seals_counterpoints#sealed_grip_scripture",
                                                "Sealed Grip Scripture")):
        compiled = bundle(["PRESSURE_POINTS_BASE_TOUCH_THE_POINT", SEAL, name])["action_catalog"]
        compiled = compiled.values() if isinstance(compiled, dict) else compiled
        actions = [a if isinstance(a, dict) else a.model_dump() for a in compiled]
        hit = next(a for a in actions if a["display_name"] == f"Touch the Point + {button}")["parameters"]["typed"]
        save = next(e for e in hit["effects"][0]["on_hit"] if e["type"] == "save")
        assert [e["condition"] for e in save["on_fail"]] == ["disarmed"], button


def test_poison_body_and_antidote():
    f = fight([CORE + "perfected_counterdose", CORE + "thousand_poison_immunity"], cl=15)
    apply(f, f.me, {"type": "condition", "condition": "poisoned", "applies_to": "target", "duration": "one_minute"})
    press(f, "Perfected Counterdose")
    assert "poisoned" not in held(f.me) and f.me.resources["resource:core.qi"] == 27
    for kind in ("POISON", "ACID"):
        hp = f.me.current_hp
        f.foe_hits(20, kind, die=15)
        assert hp - f.me.current_hp == 10, kind
    f = fight([BODY + "venom_body_method"], cl=15)
    apply(f, f.me, {"type": "save", "ability": "con", "applies_to": "target", "dc": "technique_save_dc", "on_success": [],
                    "on_fail": [{"type": "condition", "condition": "poisoned", "applies_to": "target",
                                 "duration": "one_minute"}]}, dc=2)
    assert f.me.temporary_hp > 0 and "poisoned" not in held(f.me)


def test_venom_sovereign_only_while_incarnate():
    f = fight(["POISON_BASE_DELIVER_THE_DOSE", VENOM + "#20_ft_speed", VENOM + "#deliver_the_dose",
               VENOM + "#virulent_presence"], cl=15)
    hp = f.foe.current_hp
    on_turn_start(f.e, f.foe)
    press(f, "Deliver the Dose", FOE, (15, 2, 2, 2, 2, 19))
    assert "mark.toxin_burden" not in held(f.foe) and f.foe.current_hp < hp
    button = next(a.display_name for a in f.e.action_catalog.values() if a.owner_id == ME and "Venom-Sovereign" in a.display_name)
    press(f, button)
    press(f, "Deliver the Dose", FOE, (15, 2, 2, 2, 2, 19))
    assert {"mark.dose_mark", "mark.toxin_burden"} <= held(f.foe)
    hp = f.foe.current_hp
    script(f.e, (2, 4, 4, 4, 4))
    on_turn_start(f.e, f.foe)
    assert hp - f.foe.current_hp == 16
    hp = f.foe.current_hp
    script(f.e, (19, 4, 4, 4, 4))
    on_turn_start(f.e, f.foe)
    assert hp - f.foe.current_hp == 8


def test_disease_riders():
    f = fight(["DISEASE_BASE_SOW_THE_FEVER_SEED", DIS + "plague_needle_1_cp"])
    press(f, "Unarmed Strike", FOE, (15, 3, 3, 3))
    assert "mark.contagion_token" in held(f.foe) and f.me.resources["resource:core.qi"] == 29
    f = fight(["DISEASE_BASE_RAISE_THE_QUARANTINE_VEIL", DIS + "plague_cloud_2_cp_on_outbreak_mode"])
    press(f, "Augment Raise the Quarantine Veil: Outbreak Mode: Plague Cloud")
    press(f, "Raise the Quarantine Veil: Outbreak Mode + Plague Cloud at 4,6", dice=(2, 3, 3, 3))
    on_turn_start(f.e, f.foe)
    assert "mark.contagion_token" in held(f.foe) and f.me.resources["resource:core.qi"] == 26


def test_grave_meridian_adds_cold_from_cl_5():
    for cl, kinds in ((4, ["necrotic"]), (10, ["necrotic", "cold"])):
        made = bundle(["TAL_DEATH_WITHERING_HAND", "tianxia.talent.death.grave_meridian_awakening_realm_evolution"], cl=cl)
        compiled = made["action_catalog"]
        compiled = compiled.values() if isinstance(compiled, dict) else compiled
        actions = [a if isinstance(a, dict) else a.model_dump() for a in compiled]
        hand = next(a for a in actions if a["display_name"] == "Withering Hand")["parameters"]["typed"]
        assert hand["effects"][0]["on_hit"][0]["damage_types"] == kinds
