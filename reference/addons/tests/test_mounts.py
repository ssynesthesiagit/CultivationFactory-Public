"""The stripped Beastmastery mount add-on tests, moved out of APP/tests/test_mounts.py (STRIPALL 2026-12-07).

Not collected or run: reference/ is never imported by APP. Helpers stay in the APP test module.

The talent lists and display-name constants the moved tests build on (the APP test module no longer defines them):
RELAY_TALENTS and CHARGE_TALENTS use the old mounts ids (mounts.MOUNT_TRAINING, mounts.BEASTBACK,
mounts.GREAT_CHARGE are in reference/addons/combat/ext/mounts.py); CHARGE, STRIKE and OVERRUN are the
Great Beast Charge row names."""
RELAY_TALENTS = ["TAL_BEASTMASTERY_BEAST_TAMER", mounts.MOUNT_TRAINING, mounts.BEASTBACK]
CHARGE_TALENTS = ["TAL_BEASTMASTERY_RUN_DOWN", "TAL_BEASTMASTERY_TRAMPLING_LINE", mounts.GREAT_CHARGE]
CHARGE = "Great Beast Charge"
STRIKE = "Great Beast Charge: the closing attack"
OVERRUN = "Great Beast Charge: Overrun through the target"
from tests.test_mounts import *  # kept fixtures and helpers live in the APP test module


def dex_save(e, dc, half=True):
    me, mount, foe = actors(e)
    action = ActionDefinition(source_definition_id="action:test.blast", display_name="Test blast", owner_id=FOE, economy=EconomyKind.ACTION,
                              resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=60)
    intent = ActionIntent(intent_id="t", decision_id="d", candidate_id="c", state_version=0, actor_id=FOE, target_ids=(MOUNT,), destination=None)
    row = {"type": "save", "ability": "DEX", "on_fail": [{"type": "damage", "flat": 12, "damage_types": ["fire"]}],
           "on_success": [{"type": "half_damage"}] if half else []}
    ctx = typed_executor.Context(e, foe, action, intent, {"effects": [row], "numbers": {"save_dc": dc}}, [mount], mount)
    hp = mount.current_hp
    typed_executor.run_effects(ctx, [row])
    return hp - mount.current_hp


def test_skillful_riding_a_passed_half_damage_save_takes_none_and_a_failed_one_half(plain_bundle):
    e = fight(plain_bundle)
    assert dex_save(e, bm.PASSES) == 0
    e = fight(plain_bundle)
    assert dex_save(e, bm.FAILS) == 6
    assert any("Skillful Riding" in line for line in riders(e))


def test_a_save_that_is_all_or_nothing_is_left_alone(plain_bundle):
    e = fight(plain_bundle)
    assert dex_save(e, bm.FAILS, half=False) == 12


def test_without_the_rider_the_mount_takes_the_ordinary_half(plain_bundle):
    e = fight(plain_bundle)
    take(e, "Dismount")
    assert dex_save(e, bm.PASSES) == 6


def test_shove_from_the_saddle_uses_the_mounts_strength(full_bundle):
    e = fight(full_bundle)
    me, mount, foe = actors(e)
    for ability in ("STR", "DEX"):
        foe.saving_throws[ability] = -40  # the save cannot be passed, so the Shove lands
    assert "Mount: Shove (Prone)" in names(e)
    take(e, "Mount: Shove (Prone)")
    dc = 8 + int(me.proficiency_bonus) + mounts._str_mod(mount)
    assert any(f"{mount.display_name} shoves {foe.display_name} (DC {dc})" in line for line in riders(e)), riders(e)
    assert any(c.condition_id == mounts.PRONE for c in foe.conditions.values())
    assert not failed_lines(e)


def rig(e, mount_bonus=None, foe_bonus=None):
    me, mount, foe = actors(e)
    if mount_bonus is not None:
        mount.saving_throws["STR"] = mount_bonus
    if foe_bonus is not None:
        foe.saving_throws["STR"] = foe_bonus
        foe.skills["Athletics"] = foe_bonus
    return me, mount, foe


def test_run_down_overrun_carries_the_pair_through_the_hostiles_space(full_bundle):
    e = fight(full_bundle)
    me, mount, foe = rig(e, foe_bonus=-40)
    start, pool = (mount.position.x, mount.position.y), me.movement_remaining_ft
    take(e, "Mount: Overrun (Action)")
    assert (mount.position.x, mount.position.y) != start and cells(e, me) < cells(e, mount)
    assert not (cells(e, mount) & cells(e, foe)) and me.movement_remaining_ft < pool
    assert me.turn_flags.get("mount_overrun_target") == FOE
    e._assert_invariants()
    assert not failed_lines(e)


def test_a_failed_overrun_moves_nothing(full_bundle):
    e = fight(full_bundle)
    me, mount, foe = rig(e, mount_bonus=-60)
    me.skills["Animal Handling"] = -60  # Acrobatic Mount: the rider's Animal Handling stands in for the mount's Athletics
    start = (mount.position.x, mount.position.y)
    take(e, "Mount: Overrun (Action)")
    assert (mount.position.x, mount.position.y) == start and not me.turn_flags.get("mount_overrun_target")


def test_acrobatic_mount_swaps_in_the_riders_animal_handling(full_bundle, plain_bundle):
    e = fight(full_bundle)
    me, mount, foe = rig(e, mount_bonus=-60)  # the mount alone would always lose
    me.skills["Animal Handling"] = 60
    take(e, "Mount: Overrun (Action)")
    assert me.turn_flags.get("mount_overrun_target") == FOE
    assert "Mount: Overrun (Action)" not in names(fight(plain_bundle))  # the talent, not the Package, gives the Overrun


def test_overrun_is_a_bonus_action_when_the_mount_has_taken_its_action(full_bundle):
    e = fight(full_bundle)
    rig(e, foe_bonus=-40)
    take(e, "Mount: Dodge")
    assert "Mount: Overrun (Action)" not in names(e)
    assert "Mount: Overrun (Bonus Action)" in names(e)


def test_trampling_line_offers_its_four_choices_once_after_a_won_overrun(full_bundle):
    e = fight(full_bundle)
    me, mount, foe = rig(e, foe_bonus=-40)
    assert not [n for n in names(e) if n.startswith("Trampling Line")]
    take(e, "Mount: Overrun (Action)")
    menu = [n for n in names(e) if n.startswith("Trampling Line")]
    assert len(menu) == 4
    hp = foe.current_hp
    take(e, "Trampling Line: Bludgeoning damage")
    assert foe.current_hp == hp - 4  # PB
    assert not [n for n in names(e) if n.startswith("Trampling Line")]  # once per turn


def test_shared_saddle_rhythm_follows_a_mount_action_once_a_round(full_bundle):
    e = fight(full_bundle)
    me, mount, _ = actors(e)
    assert not [n for n in names(e) if n.startswith("Shared Saddle Rhythm")]
    take(e, "Mount: Dodge")
    picks = [n for n in names(e) if n.startswith("Shared Saddle Rhythm")]
    assert len(picks) == 3
    take(e, "Shared Saddle Rhythm: mount gains Temporary HP")
    assert mount.temporary_hp == 4
    assert not [n for n in names(e) if n.startswith("Shared Saddle Rhythm")]


def test_mounted_offense_gives_advantage_against_a_smaller_unmounted_creature(full_bundle, plain_bundle):
    def modes(b):
        e = fight(b)
        me, mount, foe = actors(e)
        attack = next(a for a in e.action_catalog.values() if a.owner_id == ME and a.economy == EconomyKind.ACTION
                      and (a.parameters or {}).get("typed", {}).get("effects", [{}])[0].get("type") == "attack")
        ctx = typed_executor.Context(e, me, attack, ActionIntent(intent_id="t", decision_id="d", candidate_id="c", state_version=0, actor_id=ME,
                                                                target_ids=(FOE,), destination=None), attack.parameters["typed"], [foe], foe)
        return mounts.mounted_offense(ctx, foe)

    assert modes(full_bundle) == "ADVANTAGE"
    assert modes(plain_bundle) is None  # the talent is what grants it


def sure_hit(e, name):
    """Every attack roll of the action called ``name`` is made to hit."""
    for action in e.action_catalog.values():
        if action.display_name == name and isinstance(action.parameters.get("typed"), dict):
            action.parameters["typed"]["numbers"] = {**action.parameters["typed"]["numbers"], "attack_bonus": 40}


def one_rider_fight(seed="MOUNT-ONE-RIDER"):
    e = fight(rider_bundle([mounts.ONE_RIDER]), seed=seed)
    me, mount, foe = actors(e)
    me.resources[mounts.FOCUS] = me.resource_maximums.get(mounts.FOCUS, 3) or 3
    return e, me, mount, foe


def test_one_rider_one_beast_binds_the_pair_in_one_rhythm():
    e, me, mount, foe = one_rider_fight()
    assert e._ac_modifier(mount) == 0
    take(e, "One Rider, One Beast")
    # Owner text: both gain +2 AC, Advantage on Dexterity saves, ignore nonmagical difficult terrain; neither provokes Opportunity Attacks
    # from movement; the higher Speed for both.
    for who in (me, mount):
        assert any(c.condition_id == mounts.RHYTHM for c in who.conditions.values()), who.entity_id
    assert e._ac_modifier(mount) == e._ac_modifier(me) == 2  # the beast gets what the rider's typed action gives the rider
    assert me.turn_flags.get("disengaged")
    assert mounts._partner(e, me) is mount and mounts._partner(e, mount) is me
    assert not failed_lines(e)
    e._assert_invariants()


def test_one_rider_one_beast_lends_the_slower_one_the_higher_speed():
    e, me, mount, foe = one_rider_fight()
    mount.summon["trained"] = False  # an independent mount steers itself, so the rider's own 30 ft is what the rhythm raises
    assert e._effective_speed(me) == 30
    take(e, "One Rider, One Beast")
    assert e._effective_speed(me) == e._effective_speed(mount) == 60


def test_one_rider_one_beast_follow_up_after_a_hit_once_a_turn():
    e, me, mount, foe = one_rider_fight()
    take(e, "One Rider, One Beast")
    assert not [n for n in names(e) if "the other" in n]  # nothing has hit yet
    take(e, "Grab an improvised weapon")
    sure_hit(e, "Improvised weapon attack")
    take(e, "Improvised weapon attack")
    assert foe.current_hp < foe.maximum_hp and me.turn_flags.get("rhythm_open") == MOUNT
    menu = [n for n in names(e) if n.startswith("One Rider, One Beast: the other")]
    assert len(menu) == 2  # the foe is already at the mount's side: no nearer square to move to, so only the two Shoves
    from combat.gate2_runtime_models import Position

    foe.position = Position(x=12, y=6)  # (the foe backs away)
    assert "One Rider, One Beast: the other moves 10 ft (Reaction)" in names(e)
    before = mount.position
    take(e, "One Rider, One Beast: the other moves 10 ft (Reaction)")
    assert not mount.reaction_available and me.turn_flags.get("rhythm_used")
    assert mount.position != before and cells(e, me) < cells(e, mount)  # the mount closed on the foe, the rider still on it
    assert not [n for n in names(e) if n.startswith("One Rider, One Beast: the other")]  # once per turn
    assert not failed_lines(e)
    e._assert_invariants()


def test_the_rhythm_needs_the_beasts_reaction():
    e, me, mount, foe = one_rider_fight()
    take(e, "One Rider, One Beast")
    take(e, "Grab an improvised weapon")
    sure_hit(e, "Improvised weapon attack")
    mount.reaction_available = False
    take(e, "Improvised weapon attack")
    assert not [n for n in names(e) if n.startswith("One Rider, One Beast: the other")]


def test_the_rhythm_follow_up_can_be_the_beasts_shove():
    e, me, mount, foe = one_rider_fight()
    rig(e, foe_bonus=-40)  # the foe's Strength and Dexterity saves always fail
    foe.saving_throws["DEX"] = -40
    take(e, "One Rider, One Beast")
    take(e, "Grab an improvised weapon")
    sure_hit(e, "Improvised weapon attack")
    take(e, "Improvised weapon attack")
    take(e, "One Rider, One Beast: the other Shoves, Prone (Reaction)")
    assert any(c.condition_id == mounts.PRONE for c in foe.conditions.values())
    assert not mount.reaction_available and any("shoves" in line for line in riders(e))
    assert not failed_lines(e)


def relay_fight():
    e = fight(rider_bundle(RELAY_TALENTS, plan={"mount": "warhorse", "beasts": ["tiger"]}), seed="MOUNT-RELAY")
    return e, e.state.actors[ME], e.state.actors[MOUNT], e.state.actors[TIGER]


def test_beastback_relay_moves_the_rider_to_another_willing_mount_without_an_action():
    e, me, horse, tiger = relay_fight()
    assert mounts.mount_of(e, me) is horse and mounts.rider_of(e, tiger) is None
    assert "Beastback Relay: transfer to another mount" in names(e)
    take(e, "Beastback Relay: transfer to another mount", TIGER)
    assert mounts.mount_of(e, me) is tiger and mounts.rider_of(e, horse) is None and mounts.rider_of(e, tiger) is me
    assert cells(e, me) < cells(e, tiger) and not cells(e, me) & cells(e, horse)
    assert me.action_available and me.bonus_action_available and me.reaction_available  # "without spending an Action"
    assert me.movement_remaining_ft == 40  # 60 - 15 (half the rider's Speed to get on) is more than the Tiger's own 40
    assert "Beastback Relay: transfer to another mount" not in names(e)  # once, from the start of the turn
    assert not any(ev.event_type == "REACTION_WINDOW_OPENED" for ev in e.events)  # no Opportunity Attack for the transfer
    e._assert_invariants()
    assert not failed_lines(e)


def test_beastback_relay_needs_a_turn_that_began_in_the_saddle_and_a_free_mount_in_15_feet():
    e, me, horse, tiger = relay_fight()
    me.turn_flags["relay_open"] = False
    assert "Beastback Relay: transfer to another mount" not in names(e)  # the turn did not begin ridden
    me.turn_flags["relay_open"] = True
    from combat.gate2_runtime_models import Position

    tiger.position = Position(x=12, y=12)  # out of the 15 feet
    assert "Beastback Relay: transfer to another mount" not in names(e)


def test_only_the_riders_own_mountable_creatures_can_take_the_relay():
    e, me, horse, tiger = relay_fight()
    tiger.summon["mountable"] = False
    assert "Beastback Relay: transfer to another mount" not in names(e)
    plain = fight(rider_bundle([mounts.BEASTBACK]))  # no other beast at all
    assert "Beastback Relay: transfer to another mount" not in names(plain)


def charge_fight(foe_at=(10, 6)):
    e = fight(rider_bundle(CHARGE_TALENTS), foe_at=foe_at, seed="MOUNT-CHARGE")
    me, mount, foe = actors(e)
    sure_hit(e, STRIKE)
    return e, me, mount, foe


def test_great_beast_charge_is_the_riders_action_and_grants_the_mounts_speed_of_movement():
    from combat import motion

    e, me, mount, foe = charge_fight()
    assert CHARGE in names(e) and STRIKE not in names(e)  # the attack comes at the end, once the charge has begun
    assert not motion.ignores_difficult(e, me)
    before = me.movement_remaining_ft
    take(e, CHARGE, FOE)
    assert not me.action_available and me.movement_remaining_ft == before + 60  # up to the Warhorse's Speed
    assert motion.ignores_difficult(e, me)  # "ignore nonmagical difficult terrain"
    assert me.turn_flags["spark_step_ignore_oa_from"] == FOE  # "no Opportunity Attacks from one chosen creature"
    assert me.turn_flags["charge_open"] == FOE
    assert CHARGE not in names(e)
    assert not failed_lines(e)


def test_the_charge_provokes_nothing_from_the_chosen_creature_but_walking_away_does():
    def opportunity_windows(charge):
        e, me, mount, foe = charge_fight(foe_at=(4, 6))  # at the mount's side
        if charge:
            take(e, CHARGE, FOE)
        start = len(e.events)
        walk(e, (3, 10))
        return [ev for ev in e.events[start:] if ev.event_type == "REACTION_WINDOW_OPENED"]

    assert opportunity_windows(charge=False)  # the foe takes its Opportunity Attack as the pair leaves its reach
    assert not opportunity_windows(charge=True)


def test_the_charge_ends_with_one_melee_attack_with_its_damage_and_save():
    e, me, mount, foe = charge_fight(foe_at=(10, 6))
    foe.saving_throws["STR"] = -40
    take(e, CHARGE, FOE)
    walk(e, (8, 6))  # 5 ft from the foe: the pair's move
    assert STRIKE in names(e)
    hp = foe.current_hp
    take(e, STRIKE, FOE)
    assert hp - foe.current_hp >= 3  # at least 3d8's minimum of 3
    pushed = (foe.position.x, foe.position.y) != (10, 6)
    assert pushed or any(c.condition_id == mounts.PRONE for c in foe.conditions.values())  # Failed Save: Push 15 feet or knock Prone
    assert STRIKE not in names(e)  # one melee attack
    assert not failed_lines(e)
    e._assert_invariants()


def test_the_charge_pushes_five_feet_on_a_passed_save():
    e, me, mount, foe = charge_fight(foe_at=(10, 6))
    foe.saving_throws["STR"] = 40  # Successful Save: Push 5 feet
    foe.saving_throws["DEX"] = 40
    take(e, CHARGE, FOE)
    walk(e, (8, 6))
    take(e, STRIKE, FOE)
    assert (foe.position.x, foe.position.y) == (11, 6)
    assert not any(c.condition_id == mounts.PRONE for c in foe.conditions.values()) and not failed_lines(e)


def test_pack_attack_is_not_folded_into_the_charges_closing_attack():
    """Pack Attack is a line for tame creatures (its own typing); the charge's attack carries no advantage row from it."""
    import json

    e = fight(rider_bundle(CHARGE_TALENTS + ["tianxia.talent.beastmastery.pack_attack"]), foe_at=(10, 6), seed="MOUNT-CHARGE")
    rows = [a for a in e.action_catalog.values() if a.display_name == STRIKE]
    assert rows and all("pack_attack" not in json.dumps(a.parameters.get("typed")) for a in rows)


def test_the_charge_can_overrun_through_a_hostile_space_and_opens_trampling_line():
    e, me, mount, foe = charge_fight(foe_at=(4, 6))
    rig(e, foe_bonus=-40)
    assert OVERRUN not in names(e)  # only inside a charge
    take(e, CHARGE, FOE)
    assert OVERRUN in names(e) and "Mount: Overrun (Action)" in names(e)  # the charge's own, on top of the mount's action
    start = (mount.position.x, mount.position.y)
    take(e, OVERRUN, FOE)
    assert (mount.position.x, mount.position.y) != start and not cells(e, mount) & cells(e, foe) and cells(e, me) < cells(e, mount)
    assert me.turn_flags.get("mount_overrun_target") == FOE and not me.turn_flags.get("mount_action_used")
    assert OVERRUN not in names(e)  # one hostile creature's space
    assert [n for n in names(e) if n.startswith("Trampling Line")]
    assert not failed_lines(e)
    e._assert_invariants()


def test_the_charge_is_only_the_riders_while_mounted_on_a_controlled_mount():
    e, me, mount, foe = charge_fight()
    take(e, "Dismount")
    assert not {CHARGE, STRIKE, OVERRUN} & names(e)
    take(e, "Mount")
    mount.summon["trained"] = False
    assert not {CHARGE, STRIKE, OVERRUN} & names(e)


def test_the_relay_and_the_charge_are_no_longer_left_to_the_gm():
    b = rider_bundle(CHARGE_TALENTS + [mounts.BEASTBACK, mounts.ONE_RIDER, "TAL_BEASTMASTERY_DEFENSIVE_RIDER"])
    left = {name for rows in b["diagnostics"]["skipped"].values() for name in rows}
    assert not {"Great Beast Charge", "Beastback Relay", "One Rider, One Beast"} & left, left
    assert "Defensive Rider" not in left  # run since the lock round's retarget hook: combat/ext/mount_guard.py (tests/test_h2_mount_guard.py)
