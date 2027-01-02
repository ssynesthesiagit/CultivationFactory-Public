"""Weapon, stance and save passives: one table per shape, so a row that stops compiling or firing is caught."""
import pytest

from tests.foundation_fight import ALLY, FOE, ME, Fight, force_save, ready, script, use

KENSEI = "tianxia.subpath.body.kensei.feature.severing_palm"
JOINT_LOCK = "tianxia.subpath.body.mantis_style.feature.joint_lock"
VOID_SHELL = "tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#void_shell"
PUSH = [{"type": "forced_movement", "distance_ft": 15, "applies_to": "target"}]


def press(f, name, dice=(1,) * 6):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, list(dice))
    use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(name)), FOE)


def held(who):
    return {c.condition_id.removeprefix("condition:typed.") for c in who.conditions.values()}


def foe_save(f, ability, condition=None, on_fail=None):
    """The foe forces a save and I roll 2 then 11 (Advantage keeps the 11)."""
    f.e.state.current_actor_id = FOE
    script(f.e, [2, 11])
    return force_save(f.e, ME, ability, dc=15, typed=True, condition=condition, forcer=FOE, on_fail=on_fail).payload


@pytest.mark.parametrize("ability,condition,on_fail", [
    ("insight.careful-grip-disciple", "disarmed", None),
    ("insight.mountain-core-stability", "prone", None),
    ("insight.mountain-core-stability", None, PUSH),
])
def test_save_advantage(ability, condition, on_fail):
    assert foe_save(Fight([ability]), "STR", condition, on_fail)["mode"] == "ADVANTAGE"
    assert foe_save(Fight([ability]), "STR", "frightened")["mode"] == "NORMAL"


def test_mountain_core_stops_one_weaker_push_and_shortens_the_rest():
    f = Fight(["insight.mountain-core-stability"], foe_cl=1)
    start = f.me.position
    f.e.state.current_actor_id = FOE
    for squares in (0, 1):  # a foe of a lower level cannot move it once a round; after that 15 feet are one 5-foot square, not three
        script(f.e, [1, 1])
        force_save(f.e, ME, "STR", dc=15, typed=True, forcer=FOE, on_fail=PUSH)
        assert start.x - f.me.position.x == squares


def test_breath_braced_body_adds_pb_to_one_save_a_round():
    f = Fight(["tianxia.talent.air.breath_braced_body_sleeve_fan_method_breath_current"])
    f.e.state.current_actor_id = FOE
    made = []
    for _ in range(2):  # 10 + 2 misses DC 15 by less than Proficiency Bonus
        script(f.e, [10])
        made.append(force_save(f.e, ME, "STR", dc=15, typed=True, condition="prone", forcer=FOE).payload["success"])
    assert made == [True, False]


def test_far_shot_removes_long_range_disadvantage():
    f = Fight(["TAL_SNIPER_FAR_SHOT"])
    assert any(row.get("block") == "attack_mode_removal" and "DISADVANTAGE:long_range" in row["remove"]
               for row in f.e.typed_passive_rows[ME])


def test_severing_palm_rides_an_unarmed_hit():
    f = Fight([KENSEI], stamina=10, primary="Stamina")
    f.me_hits()
    assert f.pool("stamina") == 6 and "reaction_denied" in held(f.foe)


def test_meridian_pincer_on_a_failed_joint_lock():
    f = Fight([JOINT_LOCK, "insight.meridian-pincer-method"], stamina=10, primary="Stamina")
    press(f, "Grapple")
    press(f, "Joint Lock")
    assert [m.value for m in f.foe.modifiers.values() if m.target_field == "speed_ft"] == [-30]
    assert "concentration_mode" in held(f.foe)


def test_no_purchase_body_hinders_opportunity_attacks_from_void_shell():
    f = Fight([VOID_SHELL, "tianxia.talent.void.core_void_nullification#no_purchase_body"], qi=5)
    f.me_uses("Void Shell")
    assert "opportunity_attack_mode" in held(f.me)


def test_soft_weapon_pull_back_after_a_flexible_weapon_miss():
    staff = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jie_bian", "name": "Jie Bian", "quantity": 1}]}}
    f = Fight(["tianxia.talent.weapons.soft_weapon_discipline"], kit=staff)
    f.foe.armor_class = 40
    press(f, "Jie Bian", (2, 2))
    assert "opportunity_attack_mode" in held(f.me)


@pytest.mark.parametrize("extra,mode", [
    ([], "DISADVANTAGE"),
    (["tianxia.talent.brute.alternative_maneuvers"], "NORMAL"),
])
def test_shove_aside_pushes_to_the_side(extra, mode):
    f = Fight(["BRUTE_BASE_SHOVE_ASIDE", *extra], cl=5)
    script(f.e, [2, 18, 18])
    start = f.foe.position
    use(f.e, "Shove Aside", FOE)
    check = [x.payload for x in f.e.events if x.event_type == "CHECK_ROLLED"][-1]
    assert check["actor"]["mode"] == mode
    assert (f.foe.position.x - start.x, abs(f.foe.position.y - start.y)) == (0, 1)


def test_disarm_contests_the_weapon_attack_roll():
    axe = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}
    f = Fight(["BRUTE_BASE_DISARM"], cl=5, kit=axe)
    f.foe.action_ids = (*f.foe.action_ids, *(a for a in f.me.action_ids if ".weapon.fu" in a))
    press(f, "Disarm", (2, 18))
    assert "disarmed" in held(f.foe)
    assert f.foe.current_hp == f.foe.maximum_hp


def test_unarmed_flurry_follows_an_unarmed_strike_as_a_bonus_action():
    f = Fight(["TAL_IRON_FIST_IRON_FIST_TRAINING", "IRON_FIST_BASE_UNARMED_FLURRY"], cl=5)

    def flurry():
        return any("Flurry" in c.display_name for c in f.e.legal_candidates())
    ready(f.e)
    assert not flurry()
    use(f.e, "Unarmed Strike (Iron Fist)", FOE)
    assert flurry()


def carrying(*weapons):
    return {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + w, "name": w, "quantity": 1} for w in weapons]}}


def test_the_opportunity_attack_is_made_with_the_weapon_in_hand():
    """A stowed weapon is never what an Opportunity Attack strikes with; a blinded fighter and an astral body make none."""
    from combat import carry, typed_reactions

    f = Fight([], kit=carrying("gong_jian", "bi_shou"))
    assert not any("bi_shou" in key for key in carry.weapon_grips(f.e, f.me))
    _row, action, _reach = typed_reactions.opportunity_profile(f.e, f.me)
    assert "bi_shou" not in action.parameters["typed"]["opportunity_of"]
    assert typed_reactions.opportunity_permitted_against(f.e, f.me, f.foe)
    f.e._apply_condition(f.me, "condition:typed.blinded", "test:blinded", FOE, expires_on="UNTIL_REMOVED", data={})
    assert not typed_reactions.opportunity_permitted_against(f.e, f.me, f.foe)
    f.e.state.actors[ME].conditions.clear()
    assert typed_reactions.opportunity_permitted_against(f.e, f.me, f.foe)
    f.e._apply_condition(f.me, "condition:typed.state.astral_projection", "test:projection", ME, expires_on="UNTIL_REMOVED", data={})
    assert not typed_reactions.opportunity_permitted_against(f.e, f.me, f.foe)
    # It is a Reaction: no version of it is a button of one's own turn.
    assert {str(a.economy) for a in f.e.action_catalog.values() if (a.parameters.get("typed") or {}).get("opportunity_of")} == {"REACTION"}


def test_an_attack_with_a_stowed_weapon_says_why_it_waits():
    from combat.tabletop_service import TabletopService

    f = Fight([], kit=carrying("gong_jian", "bi_shou"))
    stab = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.source_definition_id.endswith("weapon.bi_shou"))
    assert "before attacking" in TabletopService._source_refusal(f.e, f.me, stab)
    # A weapon in hand counted as ready with nobody in reach.
    cut = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.source_definition_id.endswith("natural.unarmed_strike"))
    assert TabletopService._source_refusal(f.e, f.me, cut) is None
    f.foe.position = f.foe.position.model_copy(update={"x": f.me.position.x + 6})
    assert "within reach" in TabletopService._source_refusal(f.e, f.me, cut)


def test_the_options_of_one_ability_count_once_for_a_broad_modifier():
    """Spear Thrust is four rows ("choose one"): a modifier of every Spear technique still reaches the plain weapon attack."""
    spear = "tianxia.talent.spear."
    f = Fight([spear + "charges_nets_spear_light#army_breaking_thrust", spear + "pinning_strike_1_turn_on_spear_hit_1_resource_or_focus"],
              kit=carrying("qiang"), primary="Stamina")
    carried = {a.display_name.split(" + ")[0] for a in f.e.action_catalog.values() if a.owner_id == ME and "Army-Breaking Thrust" in a.display_name}
    assert len({name for name in carried if name.startswith("Spear Thrust")}) == 4, carried


def test_a_melee_or_ranged_attack_is_a_melee_attack_beside_its_target():
    f = Fight(["TAL_LIGHTNING_LIGHTNING_LASH"])
    press(f, "Lightning Lash", (15, 4, 4, 4, 4, 4))
    assert [e.payload["mode"] for e in f.e.events if e.event_type == "ATTACK_ROLLED"] == ["NORMAL"]


@pytest.mark.parametrize("advance", [True, False])
def test_spear_thrust_can_draw_an_ally_only_after_stepping(monkeypatch, advance):
    from combat import needle, typed_reactions

    f = Fight(["SPEAR_BASE_SPEAR_THRUST", "tianxia.talent.spear.the_butt_of_the_spear"], kit=carrying("qiang"), cl=21)
    f.foe.position = f.foe.position.model_copy(update={"x": 5})
    origin, ally = f.me.position, f.ally.position

    def choose(engine, intent, checkpoint, actor, choice, options, **kw):
        if choice == "choice:needle.rider_step":
            return [options[1 if advance else 0]]
        return options[:1]

    monkeypatch.setattr(needle, "ask", choose)
    press(f, "Spear Thrust: Close Distance", (19, 5, 5, 5))
    assert (f.me.position != origin) == advance
    assert f.ally.position == (origin if advance else ally)
    assert typed_reactions._qualified_ac(f.e, f.foe, f.ally, {}, False)[0] == int(advance)


def test_an_art_that_adds_dice_to_a_spear_hit_keeps_the_spear_s_own():
    """Catches: "normal hit +9d8" dealing only the 9d8."""
    f = Fight(["tianxia.talent.spear.core_piercing_supremacy#formation_piercing_point"],
              kit={"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.qiang", "name": "qiang", "quantity": 1}]}})
    art = next(a for a in f.e.action_catalog.values() if a.display_name.startswith("Formation-Piercing Point") and "Reach" in a.display_name)
    hits = [h for e in art.parameters["typed"]["effects"] if e["type"] == "attack" for h in e["on_hit"] if h["type"] == "damage"]
    assert [bool(h.get("weapon_damage")) for h in hits] == [True, False]
