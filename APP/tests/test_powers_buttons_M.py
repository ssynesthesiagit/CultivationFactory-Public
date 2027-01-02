"""Buttons that used to spend the turn and do nothing (group M): one test per shared shape."""
from combat.gate2_runtime_models import Position, RuntimeObjectState
from combat.zones import edge_save, typed_zones
from tests.foundation_fight import *
from tests.h1_support import ready, use
from tests.test_powers_answers import SWORD_KIT

T = "tianxia.talent."
SMITH = ["BLACKSMITH_BASE_READ_THE_FLAW", "BLACKSMITH_BASE_SET_EDGE", "BLACKSMITH_BASE_CLOSE_THE_CRACK"]
ARRAY = ["FORMATIONS_BASE_SET_ARRAY", T + "formations.gate_pulse_prepared_mastery#formation_step",
         T + "formations.gate_pulse_prepared_mastery#shifting_gates"]
CORPSE = T + "death.withering_field_corpse_explosion#corpse_explosion"
WORDS = T + "fate.words#exorcising_name"
SOOTHE = T + "fate.words_action_30_ft_unique#soothe_word"
JAB = "Jian (Straight Sword) attack"


def offers(f, text):
    return [c for c in f.e.legal_candidates() if text in c.display_name]


def again(f):
    """The same fighter with a whole turn to spend, played from the menu (area and teleport rules apply to players)."""
    f.e.typed_control_modes = {ME: "MANUAL"}
    f.e.state.current_actor_id = ME
    ready(f.e)
    me = f.e.state.actors[ME]
    me.action_available = me.bonus_action_available = True


def lost(f, button, target):
    before = f.e.state.actors[FOE].current_hp
    use(f.e, button, target)
    return before - f.e.state.actors[FOE].current_hp


def test_a_mark_is_earned_and_then_pays_for_a_benefit():
    """Forge Marks: nothing to spend before a reading; then one sword hit gains PB, or a construct is mended."""
    hits = []
    for edged in (False, True):
        f = Fight(SMITH, cl=10, kit=SWORD_KIT, seed="H2")
        f.foe.armor_class = 1
        assert not offers(f, "Set Edge") and not offers(f, "Close the Crack")
        use(f.e, "Read the Flaw", FOE)
        if edged:
            use(f.e, "Set Edge")
        again(f)
        hits.append((lost(f, JAB, FOE), [m for m in f.e.state.actors[ME].modifiers.values() if m.target_field == "typed_on_hit"]))
    assert hits[1][0] == hits[0][0] + 4 and not hits[1][1]
    f = Fight(SMITH, cl=10)
    f.e.state.actors[ALLY].creature_types = type(f.e.state.actors[ALLY].creature_types)(["construct"])
    f.foe.armor_class = 1
    use(f.e, "Read the Flaw", FOE)
    again(f)
    f.e.state.actors[ALLY].current_hp = 10
    use(f.e, "Close the Crack: A Construct", ALLY)
    assert 10 + 4 + 2 + 4 <= f.e.state.actors[ALLY].current_hp <= 10 + 32 + 2 + 4


def test_blood_paid_is_given_back_twice_over():
    """Vital Transfusion: the user loses the roll and the ally regains double."""
    f = Fight([T + "blood.vital_transfusion"], cl=10)
    f.e.state.actors[ALLY].current_hp = 1
    before = f.e.state.actors[ME].current_hp
    use(f.e, "Vital Transfusion", ALLY)
    paid = before - f.e.state.actors[ME].current_hp
    assert 3 + 2 <= paid and f.e.state.actors[ALLY].current_hp == min(1 + 2 * paid, f.e.state.actors[ALLY].maximum_hp)


def test_a_blast_centred_on_remains():
    """Corpse Explosion: only a death servant's or a defeated creature's square can be chosen, in either damage type."""
    f = Fight([CORPSE], cl=10, qi=5)
    servant = next(a for a in f.e.state.actors.values() if (a.summon or {}).get("command_group") == "death")
    cells = lambda: {(c.area.center.x, c.area.center.y) for c in offers(f, "Corpse Explosion")}
    assert cells() == {(servant.position.x, servant.position.y)}
    assert {c.display_name.split(" at ")[0] for c in offers(f, "Corpse Explosion")} == {"Corpse Explosion: Necrotic", "Corpse Explosion: Piercing"}
    foe = f.e.state.actors[FOE]
    foe.current_hp, foe.active, foe.action_available, foe.bonus_action_available = 0, False, False, False
    assert cells() == {(servant.position.x, servant.position.y), (foe.position.x, foe.position.y)}


def test_a_word_frees_and_a_word_primes_the_next_heal():
    """Exorcising Name: a fresh save and 4d8 to the foe. Soothe Word: PB more on one heal only."""
    seen = set()
    for seed in range(4):
        f = Fight([WORDS], cl=10, seed=f"M{seed}")
        f.save(ALLY, "wis", success=False, condition="dominated")
        again(f)
        script(f.e, [2 + 6 * seed])
        took = lost(f, "Exorcising Name: Radiant", ALLY)
        free = not any(c.condition_id == "condition:typed.dominated" for c in f.e.state.actors[ALLY].conditions.values())
        assert (4 <= took <= 32) if free else took == 0
        seen.add(free)
    assert True in seen
    f = Fight([SOOTHE], cl=10)
    use(f.e, "Soothe Word", ALLY)
    f.e.state.actors[ALLY].current_hp = 10
    for total in (19, 24):
        f._give(ALLY, {"type": "healing", "flat": 5, "applies_to": "target"})
        assert f.e.state.actors[ALLY].current_hp == total


def test_a_talent_that_adds_a_choice_to_a_base_button():
    """Drowsy Thought adds its CL 5 press to Dream Seed; Shifting Gates adds a boundary only enemies must save to cross."""
    for cl, pressed in ((4, False), (10, True)):
        assert bool(offers(Fight(["DREAMS_BASE_DROWSY_THOUGHT"], cl=cl), "Press Aggressively")) == pressed
    stopped = set()
    for seed in range(3):
        f = Fight(ARRAY, cl=10, seed=f"M{seed}")
        use(f.e, next(c.display_name for c in offers(f, "Set Array") if (c.destination.x, c.destination.y) == (4, 6)))
        again(f)
        use(f.e, "Shifting Gates")
        cells = {(p.x, p.y) for p in next(iter(typed_zones(f.e))).affected_cells}
        east = max(x for x, y in cells if y == 6)
        out, into = Position(x=east + 1, y=6), Position(x=east, y=6)
        stopped.add(bool(edge_save(f.e, f.e.state.actors[FOE], out, into)))
        assert not edge_save(f.e, f.e.state.actors[ALLY], out, into)
    assert True in stopped


def test_a_teleport_that_names_where_it_may_land():
    """Formation Step only from and to your array; I Will Come only beside an ally."""
    for centre, inside in (((4, 6), True), ((12, 6), False)):
        f = Fight(ARRAY, cl=10)
        assert not offers(f, "Formation Step")
        use(f.e, next(c.display_name for c in offers(f, "Set Array") if (c.destination.x, c.destination.y) == centre))
        again(f)
        cells = {(p.x, p.y) for p in next(iter(typed_zones(f.e))).affected_cells}
        landings = {(c.destination.x, c.destination.y) for c in offers(f, "Formation Step")}
        assert bool(landings) == inside and landings <= cells
    f = Fight([T + "guardian.heaven_defying_bulwark_stand_against_the_calamity_i_will_come#i_will_come"], cl=10)
    again(f)
    ally = f.e.state.actors[ALLY].position
    cells = [c.destination for c in offers(f, "I Will Come")]
    assert cells and all(max(abs(p.x - ally.x), abs(p.y - ally.y)) <= 2 for p in cells)


def test_something_planted_is_flared_by_its_bearer_only():
    """Banked Ember: the flare appears only on the creature holding the ember and arms its next hit."""
    f = Fight([T + "fire.banked_ember"], cl=10)
    assert not offers(f, "Flare")
    use(f.e, "Banked Ember: Plant in a creature or its weapon", ALLY)
    again(f)
    assert {c.target_ids for c in offers(f, "Flare")} == {(ALLY,)}
    use(f.e, "Banked Ember: Flare: Fire damage on the bearer's next attack", ALLY)
    assert any(m.target_field == "typed_on_hit" for m in f.e.state.actors[ALLY].modifiers.values())


def test_plain_buttons_now_do_their_one_thing():
    """Reverse Gravity flies for the turn, Terrain Trasher breaks 8d10, Throne of Borrowed Bones casts Death from the servant."""
    f = Fight([T + "gravity.weight_arts_counters#reverse_gravity_step"], cl=10)
    use(f.e, "Reverse Gravity Step")
    assert any(c.condition_id == "condition:typed.general_flight" for c in f.e.state.actors[ME].conditions.values())
    f = Fight([T + "brute.mountain_swing_throw_meridian_lever_reversal_terrain_trasher"], cl=10, focus=1)
    f.e.state.objects["wall"] = RuntimeObjectState(object_id="wall", object_kind="wall", position=Position(x=3, y=5),
                                                   unattended=True, flammable=False, component={}, ac=10, current_hp=100, maximum_hp=100)
    again(f)
    use(f.e, next(c.display_name for c in offers(f, "Terrain Trasher") if c.target_ids == ("wall",)))
    assert 100 - 80 <= f.e.state.objects["wall"].current_hp <= 100 - 8
    chill = T + "death.grave_chill_mark_for_the_grave_withering#grave_chill"
    f = Fight([T + "death.throne_of_borrowed_bones_black_procession_road_soul_treasury", chill, CORPSE, "TAL_METAL_NEEDLE_FLICK"], cl=15)
    servant = next(a for a in f.e.state.actors.values() if a.summon)
    servant.position, f.foe.position = Position(x=14, y=6), Position(x=19, y=6)  # 80 ft from me, 25 ft from the servant
    again(f)
    use(f.e, next(c.display_name for c in offers(f, "Throne") if "Treasury: Throne" in c.display_name))
    again(f)
    reach = lambda name: any(FOE in c.target_ids for c in offers(f, name))
    assert reach("Grave Chill") and not reach("Needle Flick")  # both 60 ft; only Death leaves the servant's hands


def test_a_charge_that_ends_in_the_technique():
    """Living Battering Ram: move up to the foe; a won contest damages and shoves it."""
    seen = set()
    for seed in ("H1", "H2", "H3", "H4"):
        f = Fight(["TAL_BRUTE_LIVING_BATTERING_RAM"], cl=10, seed=seed)
        f.e.state.actors[FOE].position = Position(x=6, y=6)
        again(f)
        took = lost(f, "Living Battering Ram", FOE)
        foe = f.e.state.actors[FOE].position
        assert f.e.state.actors[ME].position.x > 3 and (took > 0) == ((foe.x, foe.y) != (6, 6))
        seen.add(took > 0)
    assert True in seen


def test_battering_ram_and_living_weapon_use_strength_for_damage(monkeypatch):
    from tests import h1_support
    sheet = h1_support.sheet

    def strong(*args, **kwargs):
        data = sheet(*args, **kwargs)
        scores = data["ability_scores_and_statistics"]["abilities"]
        next(a for a in scores if a["ability"] == "STR").update(score=20, modifier=5)
        return data

    monkeypatch.setattr(h1_support, "sheet", strong)
    f = Fight(["TAL_BRUTE_LIVING_BATTERING_RAM"], cl=10)
    again(f)
    script(f.e, [19, 19, 1, 1, 1, 1, 1])
    assert lost(f, "Living Battering Ram", FOE) == 3 + 5  # 3d6 + Strength, not INT (+2)

    f = Fight([T + "wrestling.slam_talents_apply_via_establish_work_the_hold#living_weapon"], cl=12)
    f.ally.team_id = f.foe.team_id
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, [1] * 12)
    use(f.e, "Grapple", FOE)
    script(f.e, [19] + [1] * 20)
    before = f.ally.current_hp
    assert lost(f, "Living Weapon: Establish the Hold", FOE) == 3 + 5
    assert before - f.ally.current_hp == 3 + 5


def test_a_set_edge_hardens_as_often_as_the_smiths_proficiency():
    f = Fight(SMITH, cl=10, qi=20, kit=SWORD_KIT)
    f.me_uses("Set the Workpiece", ME)
    f.me_uses("Set Edge", ME)

    def edge():
        return [c.data["amount"] for c in f.me.conditions.values() if c.data.get("hardens")]

    f.me_hits(JAB)
    once = edge()
    for _ in range(f.me.proficiency_bonus + 1):  # it counts on the first hit of each turn
        f.next_round()
        f.me_hits(JAB)
    assert once == [f.me.proficiency_bonus + 2] and edge() == [f.me.proficiency_bonus * 3]
