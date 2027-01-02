"""Body subpath powers fire on their printed condition with the printed number. One table per shared rule."""
import pytest

from combat import needle, zones
from combat.dynamic_size import apply_growth
from combat.gate2_runtime_models import Position, RuntimeObjectState
from tests.foundation_fight import *
from tests.h1_support import ready
from tests.test_powers_fists_shields import buttons, fist
from tests.test_powers_subpaths import _conditions

BODY = "tianxia.subpath.body."
STAMINA = "resource:core.stamina"
HELD = "condition:typed.grappled"


def owns(sub, *names, cl=18, stamina=12):
    """A fighter with the named features of one subpath, or with all of them."""
    f = Fight([f"{BODY}{sub}.feature.{name}" for name in names] or [k for k in mechanics() if k.startswith(f"{BODY}{sub}.feature.")],
              cl=cl, stamina=stamina)
    f.me.resource_maximums = {**f.me.resource_maximums, STAMINA: 30}
    f.me.resources = {**f.me.resources, STAMINA: stamina}
    f.foe.saving_throws = {k: -40 for k in f.foe.saving_throws}
    return f


@pytest.fixture
def pick(monkeypatch):
    """Answers each menu with the first option that holds one of the wanted words."""
    wanted, real = [], needle.ask

    def ask(engine, intent, checkpoint, chooser, kind, options, **more):
        found = [o for w in wanted for o in options if w.lower() in str(o).lower()]
        return found[:more.get("maximum") or 1] or real(engine, intent, checkpoint, chooser, kind, options, **more)

    monkeypatch.setattr(needle, "ask", ask)
    return lambda *words: wanted.__setitem__(slice(None), words)


def press(f, name, target=FOE):
    """Uses the first button of that name (aimed at the foe when it can be); returns the foe's lost Hit Points."""
    ready(f.e)
    f.e.state.current_actor_id = ME
    label = next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(name))
    before = f.foe.current_hp
    try:
        f.me_uses(label, target)
    except (AssertionError, StopIteration, IndexError):
        f.me_uses(label)
    return before - f.foe.current_hp


def hit(f):
    before = f.foe.current_hp
    f.me_hits()
    return before - f.foe.current_hp


def lost(f, damage, kind="SLASHING", **attack):
    before = f.me.current_hp + f.me.temporary_hp
    f.foe_hits(damage, kind, **attack)
    return before - f.me.current_hp - f.me.temporary_hp


def my_turn(f):
    f.e._append_event("TURN_ENDED", "test", actor_id=ME, payload={})
    f.next_round()
    f.e.state.current_actor_id = ME
    f.e._system_start_turn()


def happens(f, kind, who, **more):
    typed_reactions.on_event(f.e, {"kind": kind, "actor": who, "subject": who, **more})


def give(f, who, condition, by=ME):
    f.e._apply_condition(who, condition, "test", by, expires_on="UNTIL_REMOVED", data={})


def test_no_feature_is_dropped_when_the_character_is_built():
    """A standing block beside a record used to hide the record's own reaction or button (Phase Flesh)."""
    for sub in ("kukishin", "ten_thousand_parasite_vessel", "thousand_eyed_calamity_body"):
        f = owns(sub)
        rows = str(f.e.typed_reaction_rows[ME])
        for key, mechanic in mechanics().items():
            if key.startswith(f"{BODY}{sub}.feature.") and mechanic["activation"]["economy"] == "reaction":
                assert key in rows, key


@pytest.mark.parametrize("sub, button, stamina, condition", [
    ("still_water_draw_body", "Heaven Divided", 7, "heaven_divided_stopped"),
    ("sun_piercing_bow_body", "Sky-Pinning", 3, "sky_pinned"),
])
def test_area_and_strike_buttons_cost_and_land(sub, button, stamina, condition):
    """The printed cost is paid, the foe is hurt and the failed save leaves its condition."""
    f = owns(sub)
    assert press(f, button) > 0
    assert condition in _conditions(f.foe) and f.me.resources[STAMINA] == 12 - stamina


def test_an_active_form_offers_its_own_buttons():
    """Buttons printed inside a form exist only while the form holds."""
    for sub, form, inner in (("thousand_eyed_calamity_body", "Thousand-Eyed", "Calamity Gaze"),
                             ("ten_thousand_parasite_vessel", "Ten", "Brood Tide")):
        f = owns(sub)
        if "resource:named.brood" in f.me.resources:
            f.me.resources["resource:named.brood"] = 5
        assert not any(inner in name for name in buttons(f)), inner
        press(f, form)
        ready(f.e)
        assert any(inner in name for name in buttons(f)), inner


def test_coils_are_chosen_and_kept_by_paying(pick):
    """Speed follows the open coils; the end of the turn takes the price or closes them."""
    f = owns("seven_coiled_serpent_spine")
    for words, speed, coils, left in ((("Seven Coil", "Spend"), 80, 7, 12), (("Four Coil", "Spend"), 40, 4, 10), (("Three Coil",), 40, 3, 9), (("Four Coil", "Spend"), 40, 4, 9)):
        pick(*words)
        my_turn(f)
        assert f.e._effective_speed(f.me) == speed and f.me.resources[STAMINA] == left  # the turn before was paid for
        assert f"coil_{coils}" in _conditions(f.me) and f"coil_{coils + 1}" not in _conditions(f.me)
    f.me.resources[STAMINA] = 0
    happens(f, "turn_end", f.me)
    assert "coil_1" not in _conditions(f.me)


def test_a_held_creature_is_crushed_by_the_coils(pick):
    """The state "held" is a creature this fighter grapples, and nobody else."""
    f = owns("seven_coiled_serpent_spine")
    pick("Seven Coil", "Spend")
    my_turn(f)
    before = f.foe.current_hp
    happens(f, "creature_turn_start", f.foe)
    assert f.foe.current_hp == before
    give(f, f.foe, HELD)
    happens(f, "creature_turn_start", f.foe)
    assert f.foe.current_hp < before


def test_a_grip_is_paid_for_only_while_somebody_is_held(pick):
    f = owns("flesh_crucible", "crushing_grip")
    pick("spend", "pay", "use")
    for held in (False, True):
        if held:
            give(f, f.foe, HELD)
        before, stamina = f.foe.current_hp, f.me.resources[STAMINA]
        my_turn(f)
        assert (f.foe.current_hp < before) == held == (f.me.resources[STAMINA] < stamina)


@pytest.mark.parametrize("sub, mode", [("thousand_eyed_calamity_body", "NORMAL"), ("white_elephant_sovereign_body", "NORMAL"), ("sumo", "ADVANTAGE")])
def test_an_unseen_attacker_gains_nothing(sub, mode):
    """Eyes that are open, and a remembered attacker, take away the Advantage of being unseen; other bodies do not."""
    f = owns(sub)
    typed_reactions.on_own_event(f.e, f.me, None, "initiative")
    f.foe_hits(5)
    give(f, f.foe, "condition:typed.invisible", FOE)
    assert f.e._attack_mode(f.foe, f.me) == mode


def test_a_summoning_ability_keeps_what_it_does_to_its_user():
    """Vanishing Flesh calls the Afterimage and also makes its user Invisible until a hit."""
    f = owns("shinobi")
    press(f, "Vanishing Flesh")
    assert {"invisible", "creature_passage", "vanishing_flesh"} <= set(_conditions(f.me))
    hit(f)
    assert "invisible" not in _conditions(f.me)
    happens(f, "turn_end", f.me)
    assert "invisible" in _conditions(f.me)


def test_reactions_that_answer_damage(pick):
    """Each pays, lowers the damage as printed and leaves its state."""
    f = owns("kukishin", "phase_flesh", cl=5)
    assert lost(f, 20, source=fist(f)) == 10 and f.me.resources[STAMINA] == 10 and "phase_flesh" in _conditions(f.me)
    f = owns("ten_thousand_parasite_vessel", "brood_substitution", "internal_brood")
    f.me.resources["resource:named.brood"] = 4
    pick("Brood Sub", "Use")
    start = f.me.position
    assert lost(f, 30) < 30 and f.me.position != start and any("swarm_shell" in key for key in f.e.state.actors)


def test_armor_class_that_lasts_until_a_save(pick):
    """Break the Guard lowers the real Armor Class that attacks are rolled against."""
    f = owns("stone_fist")
    pick("Break the Guard")
    before = f.e._ac_modifier(f.foe)
    hit(f)
    assert f.e._ac_modifier(f.foe) == before - 2


def test_infested_creatures_feed_the_vessel(pick):
    """Paying for a technique wakes the infestation: damage, no healing, and Parasite Sovereignty's gift."""
    f = owns("ten_thousand_parasite_vessel")
    f.me.resources["resource:named.brood"], f.me.current_hp = 4, 30
    pick("Infesting", "Use", "Regain")
    hit(f)
    assert "infested" in _conditions(f.foe)
    mine, theirs = f.me.current_hp, f.foe.current_hp
    happens(f, "technique_paid", f.foe)
    assert f.foe.current_hp < theirs and f.me.current_hp == mine + 4
    assert "gnawed" in _conditions(f.foe) and "infested" not in _conditions(f.foe)


@pytest.mark.parametrize("cl, form, more", [(5, "Edge", True), (5, "Spine", False)])
def test_tempering_form_decides_the_strike(pick, cl, form, more):
    """Only the Edge adds damage, and only the Spine takes some off a hit."""
    f = owns("thousand_fold_steel_body", "body_forged_in_three_forms", cl=cl)
    pick(form)
    my_turn(f)
    assert hit(f) == (7 if more else 3)
    assert (lost(f, 20) < 20) != more


def test_a_returned_step_strikes_harder_once():
    """Hollow Step's return gives one harder strike, then nothing."""
    f = owns("kukishin", "hollow_step")
    plain = hit(owns("kukishin", "hollow_step"))
    press(f, "Hollow Step")
    my_turn(f)
    if "hollow_return" not in _conditions(f.me):
        press(f, "Hollow Step")
        my_turn(f)
    assert hit(f) > plain


def test_a_swap_and_a_mark():
    """Shadow Exchange trades places for 1 Stamina; Eye of the Mantis helps the first attack only."""
    f = owns("shinobi")
    press(f, "Shadow Afterimage")
    my_turn(f)
    start, stamina = f.me.position, f.me.resources[STAMINA]
    press(f, "Shadow Exchange")
    assert f.me.position != start and f.me.resources[STAMINA] == stamina - 1
    image = next(who for who in f.e.state.actors if "afterimage" in f.e.state.actors[who].display_name.lower())
    f._give(image, {"type": "condition", "condition": "teleport_bound", "applies_to": "target"})
    my_turn(f)
    stood = {who.entity_id: who.position for who in f.e.state.actors.values()}
    press(f, "Shadow Exchange")
    assert {who.entity_id: who.position for who in f.e.state.actors.values()} == stood  # nobody moves when one of the two cannot
    f = owns("mantis_style")
    press(f, "Eye of")
    f.me_hits(), f.me_hits()
    assert [e.payload["mode"] for e in f.e.events if e.event_type == "ATTACK_ROLLED"] == ["ADVANTAGE", "NORMAL", "NORMAL"]  # the second is Rapid Pincer's


def test_a_big_one_and_a_small_one_change_places():
    """Each ends up on the other's squares and neither stands in the other, whichever of the two is the big one."""
    for big in (ME, FOE):
        f = owns("shinobi")
        apply_growth(f.e, f.e.state.actors[big], "Large", "action:test.growth", source_actor_id=ME, expires_on="START_OF_SOURCE_NEXT_TURN")
        mine, theirs = set(f.e._actor_volume(f.me)), set(f.e._actor_volume(f.foe))
        f._give(FOE, {"type": "swap_places", "applies_to": "target"})
        here, there = set(f.e._actor_volume(f.me)), set(f.e._actor_volume(f.foe))
        assert here & theirs and there & mine and not here & there


def test_an_elephant_king_strikes_with_a_larger_die():
    """A state may carry a larger unarmed die."""
    f = owns("white_elephant_sovereign_body", "world_bearing_elephant_king")
    plain = hit(owns("white_elephant_sovereign_body", "world_bearing_elephant_king"))
    press(f, "World-Bearing")
    assert hit(f) >= plain + 5


def test_a_guard_against_shots_ignores_a_blade(pick):
    """A trigger printed for effects from afar does not answer a melee hit."""
    for far in (True, False):
        f = owns("heaven_devouring_maw_body", "swallow_the_technique")
        pick("Swallow the Tech", "Use")
        assert (lost(f, 12, "FIRE", **({"range_ft": 60} if far else {"source": fist(f)})) < 12) == far


DAO = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao", "name": "Dao", "quantity": 1}]}}


def fighter(*features, cl=20, **kit):
    f = Fight([one if one.startswith("tianxia") else BODY + one for one in features], cl=cl, stamina=30, **kit)
    f.me.resource_maximums = {**f.me.resource_maximums, STAMINA: 30}
    f.me.resources = {**f.me.resources, STAMINA: 30}
    return f


def stand(f, me, foe):
    f.me.position, f.foe.position, f.ally.position = Position(x=me[0], y=me[1]), Position(x=foe[0], y=foe[1]), Position(x=1, y=12)
    f.e.state.state_version += 1


def offered(f, name):
    ready(f.e)
    return [c for c in f.e.legal_candidates() if c.display_name.startswith(name)]


def aim(f, name, x, y):
    f.e.state.current_actor_id = ME
    c = next(c for c in offered(f, name) if (c.destination.x, c.destination.y) == (x, y))
    f.e.execute_intent(ActionIntent(intent_id="i", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=ME, target_ids=c.target_ids or (), destination=c.destination))


def wall(f, x, hp):
    for y in range(14):
        f.e.state.objects[f"wall{y}"] = RuntimeObjectState(object_id=f"wall{y}", object_kind="wall", position=Position(x=x, y=y), current_hp=hp,
                                                           maximum_hp=hp, ac=1, unattended=True, flammable=False,
                                                           component={"blocks": True, "name": "Wall"})
    zones.sync_walls(f.e)
    f.e.state.state_version += 1


def test_a_way_through_a_barrier_opens_only_when_the_strike_breaks_it():
    """The walk, the barrier and the creatures passed are three systems that must agree on where the way ended."""
    for hp, end, cut in ((1, 12, True), (500, 3, False)):
        f = fighter("still_water_draw_body.feature.heaven_divided_before_sound", kit=DAO)
        stand(f, (1, 6), (7, 7))
        f.foe.armor_class = 1
        wall(f, 4, hp)
        aim(f, "Heaven Divided Before Sound", 12, 6)
        assert (f.me.position.x, f.foe.current_hp < f.foe.maximum_hp) == (end, cut)


def test_a_rush_needs_speed_and_never_ends_inside_a_creature(monkeypatch):
    """A held fighter stopped on its foe's square, and no later save of that fight could be read."""
    from combat import typed_reactions

    def hold(engine, actor, *_):
        engine._apply_condition(actor, HELD, "test", FOE, expires_on="END_OF_SCENE", data={})

    for held, end in ((True, 1), (False, 3)):
        f = fighter("still_water_draw_body.feature.heaven_divided_before_sound", kit=DAO)
        stand(f, (1, 6), (4, 6))
        if held:
            hold(f.e, f.me)
        monkeypatch.setattr(typed_reactions, "on_passed", lambda engine, actor, cell: hold(engine, actor) if cell.x == 4 else None)
        aim(f, "Heaven Divided Before Sound", 10, 6)
        assert f.me.position.x == end, held
        f.e._assert_invariants()


@pytest.mark.parametrize("fallen", [True, False])
def test_attacks_the_first_target_did_not_need_are_made_at_another(monkeypatch, fallen):
    """Two of three attacks were lost when the first felled its target, or a push took it out of reach."""
    from combat import attack_completion
    f = fighter("tianxia.path.body_refining.feature.extra_attack", cl=11, kit=DAO)
    f.ally.team_id, f.ally.maximum_hp, f.ally.current_hp = f.foe.team_id, 500, 500
    attack, rest = "Dao (Saber / Broadsword) attack", "Dao (Saber / Broadsword) attack (rest of the Attack action)"
    assert not [c for c in f.e.legal_candidates() if c.display_name == rest]
    if fallen:
        f.foe.current_hp = 1
    else:
        monkeypatch.setattr(attack_completion, "notify", lambda *args, **more: setattr(f.foe, "position", Position(x=9, y=6)))
    script(f.e, [19])
    use(f.e, attack, FOE)
    for left in (2, 1):
        assert f.me.turn_flags["special_attack_rest"] == left
        use(f.e, rest, ALLY)
    assert not [c for c in f.e.legal_candidates() if c.display_name == rest]


def test_replacing_two_attacks_leaves_the_rest_and_is_offered_once_a_turn():
    """The limit was lost once the Attack action itself was spent."""
    f = fighter("still_water_draw_body.feature.one_breath_three_horizons", "tianxia.path.body_refining.feature.extra_attack", kit=DAO)
    stand(f, (3, 6), (4, 6))
    aim(f, "One Breath, Three Horizons", 8, 6)
    assert f.me.turn_flags["special_attack_rest"] == 2 and not offered(f, "One Breath")


def test_phasing_crosses_matter_but_not_a_seal():
    """Walking, flying and falling all read the one passage rule; a seal is its only stop."""
    for sealed in (False, True):
        f = fighter("kukishin.feature.phase_flesh")
        stand(f, (4, 6), (12, 9))
        for y in range(14):
            f.e.grid.blocked.add((6, y))
            f.e.grid.material_regions[(6, y)] = [{"material": "stone", "terrain_type": "BLOCKED", "sealed": sealed, "bottom": 0, "top": None}]
        f.e._apply_condition(f.me, "condition:typed.state.phase_flesh", "test", ME, expires_on="END_OF_SCENE", data={"rule": {"phases": True}})
        f.e.state.current_actor_id, f.me.movement_remaining_ft = ME, 30
        ready(f.e)
        assert any(c.destination and c.destination.x > 6 for c in f.e.legal_candidates() if c.display_name.startswith("Move")) is not sealed


def test_a_swallowed_point_is_spent_as_the_type_it_was():
    """The pool holds numbers; the type of each point lives beside it."""
    maw = "heaven_devouring_maw_body.feature."
    f = fighter(maw + "swallow_hostile_power", maw + "regurgitate_calamity")
    f.me.resources = {**f.me.resources, "resource:named.devoured_essence": 0}
    f.foe_hits(24, "FIRE")
    start = len(f.e.events)
    aim_at = next(c for c in offered(f, "Regurgitate Calamity: One creature") if FOE in (c.target_ids or ()))
    f.foe.armor_class = 1
    f.me_uses(aim_at.display_name, FOE)
    assert {e.payload["damage_type"] for e in f.e.events[start:] if str(e.event_type) == "DAMAGE_COMMITTED"} == {"FIRE"}


def test_second_hook_only_locks_a_hold_just_won_by_trading_first_strike_dice():
    for held in (False, True):
        fight = owns('mantis_style', cl=27)
        fight.foe.armor_class = 1
        if held:
            fight._give(FOE, dict(type='condition', applies_to='target', condition='grappled', until_escape=True))
        with picking('only your ability modifier'):
            fight.me_hits()
        assert any(c.condition_id == 'condition:typed.restrained' for c in fight.foe.conditions.values()) == (not held)


def test_a_reserved_star_replaces_one_mark_and_waives_stamina_only_on_landing():
    f = owns("nine_star_meridian_body", "orbital_body", "a_star_in_reserve", "falling_star_descent", cl=23)
    f.me.resources["resource:named.celestial_mark"] = 3
    start = f.me.position
    with picking("Leave a star"):
        f.foe_hits(20)
    assert f.pool("celestial_mark") == 2
    assert f.me.position != start
    aim(f, "Falling-Star Descent: Land", start.x, start.y)
    assert f.me.position == start and not zones.owned(f.e, f.me, "Reserved Star")
    assert f.pool("stamina") == 12 and not f.pool("celestial_mark")
    assert any(len(roll.dice) == 26 for roll in f.e.rolls)


def test_a_surface_takes_the_strike_and_fracture_but_not_the_creatures_collision_bonus():
    f = owns("stone_fist", "overwhelming_blow", "find_the_mortar", "breaking_fist", cl=23)
    wall(f, 5, 500)
    f.me_hits()
    strike, fracture = [r.total for r in f.e.rolls if r.reason.startswith("DAMAGE:")]
    assert f.e.state.objects["wall6"].current_hp == 500 - 2 * strike - fracture
