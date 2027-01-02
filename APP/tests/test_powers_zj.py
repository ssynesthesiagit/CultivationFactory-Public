"""Spirits' Natures, cut healing, answered teleports and areas, marked walls and holds: one test per shared rule built for them,
each with what must not happen."""
import pytest

from combat import life_state, needle, objects, typed_reactions
from combat.effect_cover import WallSection
from combat.typed_executor import absent, reaction_walks
from tests.foundation_fight import *
from tests.test_cost_alternatives import SWORD_KIT

CALL = "SPIRIT_COMPANIONS_BASE_MANIFEST_THE_SPIRIT_NATURE"


def parts(*names):
    return [next(key for key in mechanics() if key.endswith(name)) for name in names]


def fight(*names, foes=(), nature=None):
    """I own ``names``; with ``foes`` the ally is my enemy, owns those, and the usual foe is my friend."""
    f = Fight(parts(*names), allies=parts(*foes), cl=20, primary="wis", **({"picks": {CALL: nature}} if nature else {}))
    if foes:
        f.ally.team_id, f.foe.team_id = f.foe.team_id, f.me.team_id
    for who in (f.me, f.ally):
        who.resources.update(who.resource_maximums)
    f.e.typed_reaction_rows[ME] = [row for row in f.e.typed_reaction_rows[ME] if any(row["feature_id"].endswith(name) for name in names)]
    return f


def mark(f, who, name):
    f.e._apply_condition(f.e.state.actors[who], f"condition:typed.mark.{name}.{ME}", "test", ME, expires_on="CONCENTRATION_END")


def press(f, name, target=None, dice=(2,), who=ME, best=lambda c: 0):
    ready(f.e)
    f.e.state.current_actor_id = who
    script(f.e, list(dice) * 30)
    c = max((c for c in f.e.legal_candidates() if c.actor_id == who and c.display_name.startswith(name) and (target is None or not c.target_ids or target in c.target_ids)), key=best)
    f.e.execute_intent(ActionIntent(intent_id=name, decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=who, target_ids=c.target_ids, destination=c.destination))


@pytest.mark.parametrize("nature,kind", [("fire", "FIRE"), ("ice", "COLD")])
def test_a_spirit_acts_through_the_nature_chosen_for_it(nature, kind):
    """Catches: a bonded spirit offered another Aspect's abilities, its bolt dealing another Nature's damage, or a learned talent missing."""
    f = fight(CALL, "first_nature_expression_repeatable", "an_offering_of_breath", nature=nature)
    ids = {a.source_definition_id for a in f.e.action_catalog.values() if a.owner_id == ME and "::" in (a.source_definition_id or "")}
    aspects = {mechanics()[key.split("::")[2].partition("#opt")[0]]["aspect_id"].rpartition(".")[2] for key in ids}
    assert aspects == {nature} and any("first_nature" in key for key in ids)
    offering = next(f.e.action_catalog[k] for k in f.me.action_ids if f.e.action_catalog[k].display_name == "An Offering of Breath")
    simple = offering.parameters["typed"]["effects"][-1]["of"]
    assert CALL in simple and len(simple) > 1 and all("first_nature" not in key for key in simple)
    press(f, "Manifest the Spirit Nature", FOE, (15, 4, 4, 4, 4))
    assert {e.payload["damage_type"] for e in f.e.events if e.event_type == "DAMAGE_COMMITTED"} == {kind}


@pytest.mark.parametrize("die,healed,shield", [(2, 5, 10), (20, 6, 16)])
def test_cut_healing_cuts_pools_and_temporary_hit_points_too(die, healed, shield):
    """Catches: No Dawn in the Wound halving Hit Points only, or halving them after a successful save."""
    f = fight("#no_dawn_in_the_wound")
    mark(f, FOE, "waning_mark")
    press(f, "No Dawn in the Wound", FOE, (die,))
    f.foe.temporary_hp = f.foe.resources["resource:core.stamina"] = 0
    f.e._gain_resource(f.foe, "resource:core.stamina", 10, "test")
    f.temp(FOE, 20)
    assert (f.foe.resources["resource:core.stamina"], f.foe.temporary_hp) == (healed, shield)


def test_two_questions_of_one_use_stay_apart(monkeypatch):
    """Catches: Twofold Waning's second pick given the answer to its first, which the table refuses ("End turn" too)."""
    f, keys, ask = fight("#twofold_waning"), [], needle.ask
    f.ally.team_id = f.foe.team_id
    press(f, "Twofold Waning", FOE)
    monkeypatch.setattr(needle, "ask", lambda engine, intent, key, *rest, **more: keys.append(key) or ask(engine, intent, key, *rest, **more))
    f._give(FOE, {"type": "spend_mark", "mark": "Waning Mark", "applies_to": "target"})
    assert len(keys) == len(set(keys)) == 2


@pytest.mark.parametrize("amount", [30, 50])
def test_a_reaction_to_healing_knows_the_amount(amount):
    """Catches: The Action Cannot Stay Small adding nothing, or a fixed number, to the healing it doubles."""
    f = fight("#the_action_cannot_stay_small")
    mark(f, ALLY, "kindled_mark")
    f.e.typed_reaction_rows[ME] = [row for row in f.e.typed_reaction_rows[ME] if "double the healing" in str(row.get("name"))]
    f.ally.maximum_hp, f.ally.current_hp, f.me.reaction_available = 900, 100, True
    life_state.heal_to(f.e, f.ally, amount, "test", ALLY)
    assert (f.ally.current_hp, f.me.reaction_available) == (100 + 2 * amount, False)


@pytest.mark.parametrize("die,stopped", [(2, True), (20, False)])
def test_a_teleport_is_cut_short_only_on_a_failed_save(die, stopped):
    """Catches: Incomplete Departure leaving the teleport whole, undoing it, or cutting it after a successful save."""
    f = fight("#incomplete_departure", foes=["TAL_SPACE_FOLD_STEP"])
    mark(f, ALLY, "waning_mark")
    start = f.ally.position.x, f.ally.position.y
    press(f, "Fold Step", dice=(die,), who=ALLY, best=lambda c: abs(c.destination.x - 3) + abs(c.destination.y - 7))
    gone = max(abs(f.ally.position.x - start[0]), abs(f.ally.position.y - start[1]))
    whole = fight(foes=["TAL_SPACE_FOLD_STEP"])
    press(whole, "Fold Step", who=ALLY, best=lambda c: abs(c.destination.x - 3) + abs(c.destination.y - 7))
    full = max(abs(whole.ally.position.x - start[0]), abs(whole.ally.position.y - start[1]))
    assert 0 < gone <= full and (gone < full) is stopped and not f.me.reaction_available


@pytest.mark.parametrize("caught", [True, False])
def test_an_area_is_answered_only_when_it_catches_more_than_one(caught):
    """Catches: The World Receives the Blow never offered while an area's damage falls, or offered against one creature's blow."""
    f = fight("#the_world_receives_the_blow", foes=["#lava_burst"])
    if not caught:
        f.foe.position = f.foe.position.model_copy(update={"x": 12, "y": 1})
    press(f, "Lava Burst", ME, who=ALLY, best=lambda c: (c.destination.x, c.destination.y) == (4, 6))
    assert f.me.reaction_available is not caught


def test_a_vulnerable_wall_takes_double_damage():
    """Catches: the mark that doubles damage read on placed objects only, not on walls."""
    for marked, lost in ((True, 20), (False, 10)):
        f = fight("#the_action_cannot_stay_small", foes=["humble_wall_action_30_ft_1_min_1_cp"])
        if marked:
            mark(f, ALLY, "overkindled_mark")
        press(f, "Humble Wall", who=ALLY)
        zone = next(iter(f.e.state.zones.values()))
        wall = WallSection(zone, zone.affected_cells[0])
        before = wall.current_hp
        objects.deal(f.e, f.me, wall, [(10, "FORCE")], "test:blow")
        assert before - wall.current_hp == lost


def test_a_broken_piece_of_a_wall_bursts():
    """Catches: the fight stopping with an error when a blast breaks a raised wall and its fragments should fly."""
    f = fight("TAL_DESTRUCTION_DESTRUCTIVE_BLAST", "#calamity_chain_reaction", foes=["humble_wall_action_30_ft_1_min_1_cp"])
    f.ally.position = f.ally.position.model_copy(update={"x": 4, "y": 2})
    press(f, "Humble Wall", who=ALLY)
    for hurt in (0, 16):  # the first blast leaves the piece one hit point
        press(f, "Destructive Blast (at a wall)", dice=(18, 8, 8, 8, 8, 8, 8, 8, 8))
        assert f.ally.maximum_hp - f.ally.current_hp == hurt


@pytest.mark.parametrize("walked,blow", [(True, "Jian (Straight Sword) attack"), (False, "Jian (Straight Sword) attack"), (True, "Unarmed Strike")])
def test_a_method_granted_by_a_hit_takes_effect(walked, blow):
    """Catches: Thousand-Change Weapon Step asking for a method that then does nothing, or granting it without the 10 feet walked,
    or stopping the fight when the blow is struck with a bare fist, which has no method."""
    f = Fight(parts("#thousand_change_weapon_step"), cl=20, kit=SWORD_KIT)
    f.ally.position = f.ally.position.model_copy(update={"x": 1, "y": 1})
    if walked:
        for y in (7, 8, 7, 6):
            f.me.movement_remaining_ft = 30
            press(f, f"Move to 3,{y}")
    press(f, blow, FOE, (15,), best=lambda c: "+" not in c.display_name)
    assert any(m.target_field == "attack_mode_vs" for m in f.foe.modifiers.values()) is (walked and blow != "Unarmed Strike")


RETORT, SIGNATURE, ECHOES = "#weapon_breaking_retort", "#one_weapon_ten_thousand_forms", "samsara_wheel_cultivator.feature.echoes_of_former_lives"


@pytest.mark.parametrize("own,signature,force", [([], None, set()), ([ECHOES], None, set()), ([SIGNATURE], "the sword", {"FORCE"}), ([SIGNATURE], "a spear", set())])
def test_a_reaction_strike_is_made_with_the_weapon_in_hand(own, signature, force):
    """Catches: Weapon-Breaking Retort striking with a bare fist while a sword is held, answering a hit, or stopping the fight for the
    owner of a power that asks which weapon struck (a Signature Weapon's 2d8 on a Method, the Proficiency Bonus of an untrained one)."""
    f = Fight(parts(RETORT, *own), cl=20, focus=1, kit=SWORD_KIT)
    f.foe.armor_class = 5  # easy to hit, trained in the sword or not
    if signature:
        with picking("Jian", "Breaking"):
            typed_reactions.on_own_event(f.e, f.me, None, "initiative")
        if signature == "a spear":
            typed_executor.active(f.e, f.me, "signature_weapon").data["weapon"] = signature
    for answer, kinds in ((f.foe_hits, set()), (f.foe_misses, {"PIERCING"} | force)):
        f.me.reaction_available, before = True, len(f.e.events)
        script(f.e, [15] * 9)
        answer(who=ME)
        assert {e.payload["damage_type"] for e in f.e.events[before:] if e.event_type == "DAMAGE_COMMITTED" and e.actor_id == ME} == kinds


@pytest.mark.parametrize("height", [0, 1])
def test_a_step_taken_as_a_reaction_starts_at_the_height_of_the_one_who_steps(height):
    f = fight()
    f.me.position = f.me.position.model_copy(update={"z": height})
    above = f.foe.position.model_copy(update={"z": height})
    walks = reaction_walks(f.e, f.me, 5)
    assert f.foe.position not in walks and (above in walks) == bool(height)


def test_what_strikes_every_tethered_enemy_needs_nobody_beside_its_user():
    """Catches: "every creature that ..." offered only next to an enemy, or missing the one out of sight."""
    f = Fight(parts("reel_in_the_prison"), cl=20, primary="Stamina")
    f.me.resources.update(f.me.resource_maximums)
    f.foe.position = f.foe.position.model_copy(update={"x": 11})
    for owner, name in ((ME, "state.prison_tether"), (FOE, "invisible")):
        f.e._apply_condition(f.foe, f"condition:typed.{name}", "test", owner, expires_on="CONCENTRATION_END")
    before = f.foe.current_hp
    press(f, "Reel in the Prison")
    assert f.foe.current_hp < before


def test_a_chain_laid_on_two_creatures_binds_both_and_not_its_user(monkeypatch):
    """Catches: Twin Tether with two chosen enemies asking no save of them and tying up its user instead."""
    f = fight("#twin_tether")
    f.ally.team_id = f.foe.team_id
    ask = needle.ask
    monkeypatch.setattr(needle, "ask", lambda engine, intent, key, actor, kind, options, **more:
                        [ALLY, FOE] if FOE in options else ask(engine, intent, key, actor, kind, options, **more))
    press(f, "Twin Tether", FOE)
    tied = {who.entity_id for who in (f.me, f.foe, f.ally) if any(c.condition_id.endswith("tied_together") for c in who.conditions.values())}
    assert tied == {FOE, ALLY}


def test_what_greater_mend_leaves_over_is_stored_in_the_pulse_seal():
    """Catches: a healing that stands in for the ability's own coming after what reads how much was left over."""
    f = fight("LIFE_BASE_MEND_THE_PULSE", "#greater_mend", "the_pulse_under_the_scar")
    mark(f, ALLY, "pulse_seal")
    f.ally.current_hp = f.ally.maximum_hp - 10
    press(f, "Mend the Pulse + Greater Mend", ALLY)
    kept = next(c for c in f.ally.conditions.values() if c.condition_id.endswith("pulse_under_the_scar"))
    assert f.ally.current_hp == f.ally.maximum_hp and kept.data["absorbs"] == 60


@pytest.mark.parametrize("left,gained", [(3, 0), (0, 1)])
def test_a_demon_seed_feeds_only_on_the_cultivators_own_empty_pool(left, gained):
    """Catches: a limit in Cultivation Points that asks a Body Refiner for Qi they never have."""
    f = Fight(parts("second_furnace_demon_heart_seed"), cl=20, primary="Stamina")
    f.e._apply_condition(f.me, "condition:typed.state.demon_seed", "test", ME, expires_on="CONCENTRATION_END")
    f.me.resources["resource:core.stamina"] = left
    typed_reactions.on_turn_start(f.e, f.me)
    assert f.me.resources["resource:named.corruption"] == gained


def test_what_a_thief_really_took_goes_to_the_ally():
    """Catches: the thief keeping the stolen CP, or the ally given more than the enemy had left."""
    f = Fight(parts("nothing_up_either_sleeve"), cl=31, primary="wis")
    qi = "resource:core.qi"
    f.me.resources[qi] = f.me.resource_maximums[qi]
    f.foe.resource_maximums[qi], f.foe.resources[qi], f.ally.resources[qi] = 40, 5, 2
    script(f.e, [1] * 9)
    mine = f.me.resources[qi]
    typed_reactions.on_event(f.e, {"kind": "technique_paid", "actor": f.foe, "subject": f.foe, "amount": 9})
    assert (f.foe.resources[qi], f.ally.resources[qi], mine - f.me.resources[qi]) == (0, 7, 10)


def test_a_sharpened_ally_scores_critical_hits_on_the_struck_enemy_alone():
    """Catches: a benefit against "that enemy", given to allies, bound to the giver instead."""
    f = fight("the_tiger_rings_the_bell")
    f.foe.maximum_hp *= 100
    f.foe.current_hp = f.foe.maximum_hp // 4
    press(f, "The Tiger Rings the Bell", FOE)
    scopes = [c.data["scope"] for c in f.ally.conditions.values() if (c.data or {}).get("roll") == "critical"]
    assert [scope["target"] for scope in scopes] == [FOE]


def test_the_unnoticed_guest_is_seen_once_nobody_is_captivated():
    """Catches: Invisible offered with no Captivated enemy near, or staying when the last one wakes."""
    names = "BEAUTY_BASE_ADORN_THE_MOMENT", "BEAUTY_BASE_CATCH_THE_EYE", "the_unnoticed_guest"
    hidden = lambda f: any(c.condition_id.endswith("invisible") for c in f.ally.conditions.values())
    f = fight(*names)
    with picking("Unnoticed Guest"):
        press(f, "Adorn the Moment", ALLY)
    assert not hidden(f)
    f = fight(*names)
    press(f, "Catch the Eye: Beauty Mark and Captivated", FOE, (1,))
    with picking("Unnoticed Guest"):
        press(f, "Adorn the Moment", ALLY)
    assert hidden(f)
    f.e._remove_condition(f.foe, "condition:typed.captivated", "test")
    assert not hidden(f)


def test_what_a_techniques_button_leaves_ends_with_its_concentration():
    """Catches: "they hang 40 feet up" staying on the user after the technique it came from is over."""
    f = fight("nothing_underfoot_vector_storm")
    states = lambda: " ".join(c.condition_id for c in f.me.conditions.values())
    press(f, "Nothing Underfoot at 4,6", dice=(1,))
    f.e._remove_condition(f.me, next(c.condition_id for c in f.me.conditions.values() if c.condition_id.endswith("nothing_underfoot_new")), "test")
    press(f, "Nothing Underfoot: Lift")
    assert "nothing_underfoot_high" in states()
    f.e._end_concentration(f.me, "FAILED_DAMAGE_CHECK")
    assert "nothing_underfoot" not in states()


def test_a_swallowed_creature_comes_out_beside_the_one_who_falls():
    """Catches: a fight that stops, or a creature that stays away or comes out elsewhere, when the one who holds it inside falls."""
    f = fight("down_in_one_piece_mantle")
    f.e._apply_condition(f.me, "condition:typed.state.digestive_mantle", "test", ME, expires_on="CONCENTRATION_END")
    press(f, "Down in One Piece", FOE, dice=(1,))
    assert absent(f.foe)
    f.me.position = f.me.position.model_copy(update={"x": 12, "y": 9})
    f.me.current_hp, f.me.temporary_hp = 1, 0
    f._give(ME, {"type": "damage", "damage_type": "fire", "flat": 50, "applies_to": "target"})
    assert not f.me.active and not absent(f.foe) and f.e._distance_actor_to_actor(f.foe, f.me) == 5
