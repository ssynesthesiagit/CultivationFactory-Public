"""Earth, sand, metal, magma, glass, fire, ash, smoke and wax: one table per shared rule their entries lean on."""
from combat import effect_cover, zones
from combat.effect_cover import covered_levels
from combat.typed_executor import bears_mark
from combat.weapon_delivery import available_weapons
from tests.h1_support import ALLY, FOE, ME, script, use
from tests.test_powers_uf_ink import MINUTE, damage, fight, holds, place, press
from tests.test_reaction_effects_r6 import _typed_action, _use

T = "tianxia.talent."
ASH, EARTH, FIRE, GLASS, MAGMA, METAL, SMOKE, WAX = (T + one + "." for one in ("ash", "earth", "fire", "glass", "magma", "metal", "smoke", "wax"))
PANES = GLASS + "palace_lens_array_break_the_proud_weapon_ten_angle_refraction_testimony#"
RAISED = GLASS + "raised_pane_scripture_projected_action_60_ft_conc_1_min_1_cp"
FIREBALL = [{"type": "save", "ability": "dex", "dc": "technique_save_dc", "applies_to": "target", "on_success": [{"type": "half_damage"}],
             "on_fail": [{"type": "damage", "dice": {"count": 10, "sides": 6}, "damage_types": ["fire"], "applies_to": "target"}]}]


def ground(f, word):
    """The squares of my ground of this kind, east and south of me."""
    here = f.me.position
    return {(cell.x - here.x, cell.y - here.y) for zone in zones.owned(f.e, f.me, word) for cell in zone.affected_cells}


def foe_technique(f, effects, who, dice, tags=()):
    action = _typed_action(f.e, FOE, effects, save_dc=14)
    action.parameters["typed"].update(tags=list(tags), source="test.technique")
    f.foe.action_available = f.me.reaction_available = True
    script(f.e, list(dice))
    before = len(f.e.events)
    _use(f.e, FOE, action, who)
    return f.e.events[before:]


def foe_strikes(f, who, dice):
    f.e.state.current_actor_id = FOE
    f.foe.action_available = f.me.reaction_available = True
    script(f.e, list(dice))
    before = len(f.e.events)
    use(f.e, "Unarmed Strike", who, actor_id=FOE)
    return f.e.events[before:]


def test_ground_changes_kind():
    """Shape the Crust: one patch goes from lava to obsidian and back; without the change both kinds would lie on one square."""
    f = fight("TAL_MAGMA_MAGMA_INITIATION", "TAL_MAGMA_SHAPE_THE_CRUST", MAGMA + "lava_spit_action_15_ft_cone_1_cp")
    place(f, FOE, 9)
    press(f, "Lava Spit", at=(1, 0))
    lava = ground(f, "molten terrain")
    assert lava and not ground(f, "obsidian terrain")
    press(f, "Shape the Crust: Cool one patch of Molten Terrain into Obsidian Terrain", at=min(lava))
    cooled = ground(f, "obsidian terrain")
    assert cooled and cooled <= lava and not cooled & ground(f, "molten terrain")
    press(f, "Shape the Crust: Re-melt Obsidian Terrain into Molten Terrain", at=min(cooled))
    assert min(cooled) in ground(f, "molten terrain")


def test_a_summons_mark_is_its_owners():
    """The clone's and the attendant's marks were their own, so no power of the summoner could answer them."""
    for ability, button, grip, name in ((ASH + "ash_clone", "Ash Clone", "Cinder Strike", "Ashen Brand"),
                                        (WAX + "procession_of_wax_attendants_effigy_talent", "Procession of Wax Attendants", "Wax Grasp", "Impressed")):
        f = fight(ability)
        press(f, button)
        servant = next(a for a in f.e.state.actors.values() if a.summon)
        place(f, FOE, 8)
        servant.position = f.foe.position.model_copy(update={"y": f.foe.position.y - 1})
        servant.action_available = True
        f.e.state.current_actor_id = servant.entity_id
        script(f.e, [18, 3, 3])
        use(f.e, grip, FOE, actor_id=servant.entity_id)
        assert bears_mark(f.foe, ME, name), button


def test_a_broken_clone_leaves_its_ground():
    """Final Collapse: the burst also leaves ash where the clone stood."""
    f = fight(ASH + "ash_clone")
    press(f, "Ash Clone")
    clone = next(a for a in f.e.state.actors.values() if a.summon)
    f.foe_hits(400, who=clone.entity_id)
    assert len(ground(f, "ash terrain")) > 9


def test_a_reaction_reads_the_techniques_tags():
    """Flaw Within answers a Domain, not a plain technique; before, a Reaction never saw a technique's tags."""
    for tags, answered in (((), False), (("Domain",), True)):
        f = fight(GLASS + "thousand_pane_palace_flaw_within_the_golden_technique_glass_coffin#flaw_within_the_golden_technique")
        f._give(FOE, {"type": "mark", "mark": "Faultline Mark", "applies_to": "target"})
        foe_technique(f, FIREBALL, ALLY, [1] + [4] * 30, tags)
        assert bears_mark(f.foe, ME, "Faultline Mark") is not answered


def test_a_hit_is_turned_on_the_attackers_side(monkeypatch):
    """Command the Hidden Blade: a failed save sends the same blow into another foe; the hit path used to stop with an error here."""
    from combat import event_filters

    monkeypatch.setattr(event_filters, "weapon_words", lambda typed: {"metal"})
    f = fight(METAL + "core_metal_supremacy#command_the_hidden_blade", two_foes=True)
    place(f, ALLY, 1, 1)
    events = foe_strikes(f, ME, [18, 1] + [3] * 9)
    assert not damage(events, ME) and damage(events, ALLY)


def test_the_hidden_step_spares_only_this_save():
    """Thousand-Chimney Escape avoids damage only if the landing leaves the area."""
    from combat import typed_executor

    for radius in (5, 30):
        f = fight("SMOKE_BASE_SMOKE_VEIL", SMOKE + "sovereign_smoke_arts#thousand_chimney_escape")
        press(f, "Smoke Veil", at=(0, 0))
        f.e.state.current_actor_id = FOE
        start, hp = f.me.position, f.me.current_hp
        intent = f.e._active_intent = f._intent(FOE, ME).model_copy(update={"destination": start})
        action = _typed_action(f.e, FOE, FIREBALL, save_dc=14)
        typed = {**action.parameters["typed"], "area": {"shape": "sphere", "size_ft": radius}}
        ctx = typed_executor.Context(f.e, f.foe, action, intent, typed, [f.me], f.me, {})
        script(f.e, [1] * 32)
        typed_executor.block_save(ctx, FIREBALL[0])
        assert f.me.position != start and f.pool("qi") == 15
        assert hp - f.me.current_hp == (0 if radius == 5 else 10)


def test_what_a_state_looks_past():
    """Palace Lens Array looks past Half Cover (2) and no better cover (5)."""
    f = fight(PANES + "palace_lens_array", RAISED)
    strike = next(iter(f.e.action_catalog.values()))
    f._give(ME, {"type": "condition", "condition": "state.lens_sight", "applies_to": "self", "duration": MINUTE,
                 "condition_data": {"rule": {"half_cover_ignored": True}}})
    assert [covered_levels(f.e, f.me, f.foe, strike, cover) for cover in (2, 5)] == [2, None]


def test_a_weapon_that_steps_cover_down():
    """Pursuant Shot: one grade less for the shots of the mandated weapon. The question for its name used to stop the fight."""
    f = fight("IMBUEMENT_BASE_PLACE_MANDATE", "tianxia.talent.imbuement.guided_vessel_venom_retuning")
    press(f, "Place Mandate: Pursuant Shot", target=ME)
    assert {arm.display_name: covered_levels(f.e, f.me, f.foe, arm, 5) for arm in available_weapons(f.e, f.me, ()).values()} == {
        "Unarmed Strike": 1, "Grab an improvised weapon": None}


def test_a_lens_dulls_one_attack_through_it():
    """A penalty in an answer is written as a plain number: -2 used to add nothing at all."""
    f = fight(PANES + "palace_lens_array", RAISED)
    press(f, "Raised Pane Scripture: Lens that dazzles attackers", at=(2, 0))
    place(f, FOE, 4)
    shot = [{"type": "attack", "attack_kind": "cultivation_ranged", "range_ft": 60, "on_hit": [{"type": "damage", "flat": 1, "damage_types": ["fire"]}]}]
    rolls = [next(e.payload["total"] for e in foe_technique(f, shot, ME, [11] + [20] * 6) if e.event_type == "ATTACK_ROLLED") for _ in range(2)]
    assert rolls[1] - rolls[0] == 2


def test_the_saved_ally_is_the_one_who_is_carried():
    """Earth Carries the Fallen moves the ally it saves and sets the ground under them; it used to move its user."""
    f = fight(EARTH + "burden_of_ten_thousand_steps_earth_carries_the_fallen_seal_the_fault_below#earth_carries_the_fallen", cl=12)
    mine, theirs = f.me.position, f.ally.position
    f.foe_hits(f.ally.maximum_hp + 5, who=ALLY)
    here = (f.ally.position.x - mine.x, f.ally.position.y - mine.y)
    assert f.me.position == mine and f.ally.position != theirs and f.ally.current_hp > 0
    assert here in ground(f, "set foundation")


def test_a_dash_is_an_act_to_answer():
    """Burden of Ten Thousand Steps answers 30 feet of walking and a Dash, and stays out of anything less."""
    f = fight(EARTH + "burden_of_ten_thousand_steps_earth_carries_the_fallen_seal_the_fault_below#the_burden_of_ten_thousand_steps")
    for act, stopped in (("Dodge", False), ("Dash", True)):
        f.e.state.current_actor_id = FOE
        f.foe.action_available = f.me.reaction_available = True
        script(f.e, [1] + [3] * 30)
        use(f.e, act, None, actor_id=FOE)
        assert holds(f.foe, "prone") is stopped, act


def test_a_hotter_burn_takes_the_place_of_a_weaker():
    """Ignite sets one Burn; Searing Brand's stronger one replaces it, it does not stack."""
    f = fight("FIRE_BASE_IGNITE", FIRE + "searing_brand_ignite_augment", cl=10)
    burns = lambda: [(c.data["burn"], c.data.get("burn_dice")) for c in f.foe.conditions.values() if (c.data or {}).get("burn")]
    seen = []
    for name in ("Ignite: Bonus vs Kindled", "Ignite: Bonus vs Kindled + Searing Brand"):
        f.e.state.round_number += 1
        press(f, name, FOE, dice=[18] + [3] * 20)
        seen.append(burns())
    assert [len(one) for one in seen] == [1, 1] and seen[0] != seen[1]
