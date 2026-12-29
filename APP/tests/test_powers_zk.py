"""Spirits, vows and offerings: one test per shared rule built for them, each with what must not happen."""
from combat import objects, senses, typed_executor, typed_reactions
from tests.foundation_fight import *
from tests.test_powers_answers import declared
from tests.test_powers_path_spirit import P, buttons, has, press
from tests.test_powers_wd_spirit import fight, named

YANG = "tianxia.talent.yang.sovereign_completion_arts#dawn_commands_the_fallen_breath"
INVISIBLE = "tianxia.talent.illusion.high_tier_glamers_control#greater_invisibility"
GAZE = "tianxia.path.qi_cultivation.feature.nine_heavens_gaze"


def test_a_tax_is_paid_or_the_blessing_waits():
    """Catches: the tax taken from nobody, the check rolled by the wrong creature, or a passed check still costing the blessing."""
    for pool, die, left, seen in ((9, 3, 4, True), (4, 3, 0, False), (4, 19, 0, True)):
        f = fight("halo_eater", "empty_heaven_maw", allies=[INVISIBLE])
        f.ally.team_id = f.foe.team_id  # the ally plays the foe that blesses itself
        f._give(ALLY, {"type": "mark", "mark": "Vacant Halo", "applies_to": "target"})
        f.ally.resources["resource:core.resonance"] = pool
        ready(f.e); f.e.state.current_actor_id = ALLY; script(f.e, [die]); use(f.e, "Greater Invisibility", ALLY, actor_id=ALLY)
        assert (f.ally.resources["resource:core.resonance"], named(f, ALLY, "typed.invisible")) == (left, seen), (pool, die)


def test_a_sense_through_walls_sees_but_only_so_far():
    """Catches: the wall sense never read by sight, or read at any distance; and the always-on form missing at CL 20."""
    for cl, at_once in ((17, False), (20, True)):
        f = Fight([GAZE], cl=cl, primary="Qi")
        typed_reactions.on_event(f.e, {"kind": "initiative", "actor": f.me, "subject": f.me})
        assert ("barrier_sight" in senses.of(f.e, f.me)) is at_once
    ground = f.me.position
    f.e.grid.opaque |= {(ground.x + 2, y) for y in range(f.e.grid.height)}
    for x, sees in ((ground.x + 4, True), (ground.x + 8, False)):
        f.foe.position = f.foe.position.model_copy(update={"x": x, "y": ground.y})
        assert senses.physical_sight(f.e, f.me, f.foe) is sees


def test_a_saved_breath_strikes_once():
    """Catches: a bonus on the next hit given by a Reaction lost at once, or paid on every hit."""
    f = Fight([YANG], cl=20, primary="Qi")
    f.e.typed_reaction_rows[ME][:] = [r for r in f.e.typed_reaction_rows[ME] if r["feature_id"] == YANG]  # its other answers keep the Reaction
    f.foe_hits(f.me.current_hp + 3)
    assert f.me.current_hp > 0
    lost = []
    for _ in range(2):
        before = f.foe.current_hp
        press(f, "Unarmed Strike", FOE, (12, 3, 3, 3, 3, 3, 3))
        lost.append(before - f.foe.current_hp)
    assert lost[0] >= lost[1] + 4


def test_harm_to_the_body_left_behind_calls_the_spirit_home():
    """Catches: the empty body a dummy with its own Hit Points, or the projection outliving a blow to it."""
    f = Fight([P + "astral_projection", P + "mind_spike"], cl=20, primary="Resonance")
    home = f.me.position
    press(f, "Astral Projection", ME)
    assert "Mind Spike" not in buttons(f) and "Unarmed Strike" not in buttons(f)
    f.me.position = home.model_copy(update={"y": home.y + 4})
    before, body = f.me.current_hp, next(iter(f.e.state.objects.values()))
    objects.deal(f.e, f.foe, body, [(12, "SLASHING")], "test:attack")
    assert (before - f.me.current_hp, f.me.position) == (12, home)


def effect(f, by, who, row):
    run = typed_reactions.generic_reaction_context(f.e, f.e.state.actors[by], f.e.state.actors[who],
                                           {"feature_id": P + "mind_spike", "effects": [row], "numbers": {"cl": 18, "save_dc": 18, "pb": 5}})
    typed_executor.run_effects(run, [row])


def test_a_reaction_may_lay_down_an_area():
    """Catches: an area made by a Reaction compiled away, which left it paid for and the ground empty."""
    f = fight("echo_step_disciple", "echo_counter")
    f.me.reaction_available = True
    declared(f, ME, 0, 3)
    assert len(f.e.state.zones) == 1


def test_a_named_mark_is_found_and_taken():
    """Catches: "remove your mark" finding nothing, or taking another creature's mark with it."""
    f = fight("law_of_near_and_far", "name_what_is_near")
    for who in (FOE, ALLY):
        effect(f, ME, who, {"type": "mark", "mark": "Resonance", "applies_to": "target"})
    effect(f, ME, FOE, {"type": "end_effect", "applies_to": "target", "conditions": ["mark:resonance"], "select": "any"})
    assert not named(f, FOE, "mark.resonance") and named(f, ALLY, "mark.resonance")


def test_a_refused_moment_comes_later():
    """Catches: a condition held back landing anyway, or never coming when the Well lets it go."""
    f = fight("well_of_hours", "refuse_the_moment", "the_well_has_no_bottom")
    f.me.reaction_available = True
    effect(f, FOE, ALLY, {"type": "condition", "condition": "prone", "applies_to": "target", "duration": "one_minute"})
    assert not has(f, ALLY, "condition:typed.prone")
    for _ in range(2):  # the user's turn, then the ally's
        use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
    assert has(f, ALLY, "condition:typed.prone")


def test_refused_damage_waits_until_the_next_refusal():
    """Catches: refusing a blow stopping the fight with an error, or the held damage never landing."""
    f = fight("well_of_hours", "refuse_the_moment")
    f.foe_hits(1)
    assert f.me.current_hp == f.me.maximum_hp
    f.next_round()
    f.me.reaction_available = True
    f.foe_hits(1)
    assert f.me.current_hp == f.me.maximum_hp - 1


def test_non_damage_fall_waits_once_then_lands_on_the_protected_creature():
    f = fight("well_of_hours", "refuse_the_moment")
    f.e.state.rules["zero_hp"] = "dying_2024"
    before = f.pool("resonance")
    f.save(ALLY, "WIS", False, on_fail=[{"type": "reduce_to_zero", "applies_to": "target", "failures": 1}])
    assert f.pool("resonance") == before - 6 and f.ally.current_hp == f.ally.maximum_hp
    f.e.state.current_actor_id = ME
    for _ in range(2):
        use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
    assert f.ally.life_state == "DYING" and f.me.current_hp == f.me.maximum_hp
