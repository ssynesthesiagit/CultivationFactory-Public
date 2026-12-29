"""Companions and mounts in a fight, and the crafting powers that act there. One table per shared rule."""
from combat import mounts, summons, typed_reactions
from combat.event_filters import _in_state
from combat.flight import profile
from combat.roll_modifiers import roll_modifiers
from combat.typed_executor import bears_mark
from tests.foundation_fight import Fight
from tests.h1_support import FOE, ME, ready, script, use

T = "tianxia.talent."
BEAST, SPIRIT, SMITH, RIDER = T + "beastmastery.", T + "spirit_companions.", T + "blacksmith.", "BEASTMASTERY_BASE_"
OATHS = SPIRIT + "combat_manifestations_weapon_spirits_oaths#"
HOSTING = SPIRIT + "deep_hosting_spirit_domains_multiple_bonds#"
BOND = [SPIRIT + "covenant_spirit", OATHS + "combat_manifestations"]
MARK = {"type": "mark", "mark": "Forge Mark", "applies_to": "target", "stacking": "PB", "duration": {"kind": "minutes", "amount": 1}}


def fight(*ids):
    return Fight(list(ids), qi=20, martial_focus=1, cl=17)


def mine(f, group):
    return next(a for a in f.e.state.actors.values() if summons.of_group(f.e, f.me, a, group))


def on_foot(f):
    """Off the warhorse a beast user starts on; it waits out of reach."""
    horse = mounts.mount_of(f.e, f.me)
    if horse:
        mounts.unbind(f.e, f.me, horse)
        place(f, horse, -3, -4)
    place(f, f.me, -1)
    return horse


def place(f, who, east, south=0):
    at = f.foe.position
    who.position = at.model_copy(update={"x": at.x + east, "y": at.y + south})
    f.e._append_event("MOVED_BY_TEST", "test", actor_id=ME, payload={})


def offered(f, name):
    ready(f.e)
    f.e.state.current_actor_id = ME
    f.e._append_event("LOOK", "test", actor_id=ME, payload={})
    return any(c.display_name == name for c in f.e.legal_candidates())


def strike(f, who, *dice):
    """The foe's own Unarmed Strike, with every Reaction window it opens."""
    ready(f.e)
    f.foe.action_available = f.me.reaction_available = True
    f.e.state.current_actor_id = FOE
    f.e._append_event("LOOK", "test", actor_id=FOE, payload={})
    script(f.e, list(dice))
    before = len(f.e.events)
    use(f.e, "Unarmed Strike", who.entity_id, actor_id=FOE)
    return f.e.events[before:]


def lost(f, act):
    before = f.foe.current_hp
    act()
    return before - f.foe.current_hp


# Every "while riding / beside my beast / two of them around it" clause reads these words.
def test_states_that_name_ones_own_creatures():
    f = fight(BEAST + "pack_encirclement_shared_guard")
    horse = mounts.mount_of(f.e, f.me)
    table = [("mounted", f.me, True), ("not mounted", f.me, False), ("not mounted|mounted", f.me, True), ("my beast_ally", horse, True),
             ("my beast_ally", f.ally, False), ("with 5 beast_ally", f.me, True), ("larger 1", horse, True), ("larger 2", horse, False)]
    assert [_in_state(f.e, f.me, who, state) for state, who, _ in table] == [want for *_, want in table]
    on_foot(f)
    place(f, horse, 1)
    assert _in_state(f.e, f.me, f.foe, "beset 1 beast_ally") and not _in_state(f.e, f.me, f.foe, "beset 2 beast_ally")
    f._give(FOE, MARK)
    assert _in_state(f.e, f.me, f.foe, "marked Forge Mark") and not _in_state(f.e, f.me, f.foe, "marked Analyzed")


# A button that needs a saddle, a spirit nearby or a caught target is not on the menu without it.
def test_a_button_waits_for_what_it_needs():
    f = fight(BEAST + "meat_shield_bonus_action_0_cp")
    assert offered(f, "Meat Shield: North")
    on_foot(f)
    assert not offered(f, "Meat Shield: North")
    f = fight("TAL_SPIRIT_COMPANIONS_BINDING_SEAL")
    f.foe.creature_types = ("spirit",)
    place(f, f.me, -1)
    assert not offered(f, "Binding Seal")
    f._give(FOE, {"type": "condition", "applies_to": "target", "condition": "restrained", "duration": "one_minute"})
    assert offered(f, "Binding Seal")


# A tamed or bound creature changes sides, counts as the owner's, and goes back when the hold breaks.
def test_a_bound_spirit_fights_for_its_binder_until_released():
    f = fight("TAL_SPIRIT_COMPANIONS_BINDING_SEAL", OATHS + "bind_the_violent_ghost")
    place(f, f.me, -1)
    f.foe.creature_types = ("spirit",)
    f.foe_hits(1)  # Bind the Violent Ghost: Advantage against a spirit that has hurt us
    home = f.foe.team_id
    f._give(FOE, {"type": "condition", "applies_to": "target", "condition": "restrained", "duration": "one_minute"})
    script(f.e, [2, 19])  # the 2 alone would fail
    f.me_uses("Binding Seal", FOE)
    assert f.foe.team_id == f.me.team_id and bears_mark(f.foe, ME, "Binding Seal")
    held = next(key for key, held in f.foe.conditions.items() if held.condition_id.endswith("bound_spirit"))
    f.e._remove_condition(f.foe, f.foe.conditions[held].condition_id, "test")
    assert f.foe.team_id == home


# What a bound spirit does to its binder's side is answered, and every act against its nature strains the bond.
def test_a_bound_spirits_acts_are_answered():
    f = fight("TAL_SPIRIT_COMPANIONS_BINDING_SEAL", OATHS + "punishing_seal", SPIRIT + "painful_binding_seal_restricted")
    place(f, f.me, -1)
    f._give(FOE, {"type": "mark", "mark": "Binding Seal", "applies_to": "target"})
    assert lost(f, lambda: strike(f, f.me, 4, 5)) > 0
    assert f.me.resources["resource:named.bond_strain"] == 2


# The Rider Package halves a failed Dexterity save's damage for the horse; Total Cover on one edge stops the blow from there.
def test_rider_and_horse_guard_each_other():
    f = fight(RIDER + "RIDER_PACKAGE")
    horse = mounts.mount_of(f.e, f.me)
    horse.maximum_hp = horse.current_hp = 100
    script(f.e, [1, 1])
    f._give(horse.entity_id, {"type": "save", "ability": "dex", "applies_to": "target", "on_success": [{"type": "half_damage", "applies_to": "target"}],
                              "on_fail": [{"type": "damage", "flat": 20, "applies_to": "target", "damage_types": ["fire"]}]})
    assert horse.current_hp == 90
    f = fight(BEAST + "meat_shield_bonus_action_0_cp")
    horse = mounts.mount_of(f.e, f.me)
    place(f, f.me, 1)
    horse.position = f.me.position
    whole = f.me.current_hp
    strike(f, f.me, 19, 4)
    assert f.me.current_hp == whole


# "You and your beast": each has its own next hit, and the beast's own attack is made from the owner's Reaction.
def test_the_first_pact_strikes_back_from_both():
    f = fight(BEAST + "the_first_pact_beneath_heaven")
    on_foot(f)
    f.foe_hits(70)
    assert f.me.current_hp == f.me.maximum_hp
    first = [e for e in f.e.events if e.event_type == "ATTACK_ROLLED" and e.actor_id == mine(f, "beast_ally").entity_id]
    assert len(first) == 1
    assert lost(f, f.me_hits) > 10 and lost(f, f.me_hits) < 10


# Two powers under one heading each keep their own uses.
def test_options_keep_their_own_uses():
    name = "Call Across the Wild Worlds & Sovereign Pack Mind: "
    f = fight(BEAST + "call_across_the_wild_worlds_sovereign_pack_mind")
    f.me_uses(name + "Sovereign Pack Mind")
    f.me.resources["resource:core.martial_focus"] = 1
    assert offered(f, name + "Call Across the Wild Worlds") and not offered(f, name + "Sovereign Pack Mind")


# A raised Save DC reaches only the powers it names; a choice on a power aimed at nobody lands on its user.
def test_a_devoured_pill_strengthens_its_eater():
    f = Fight([T + "alchemy.pill_devouring_volatile"], kit={"starting_kit": {"coin_cc": 1100}})
    f.me_uses(next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Pill Devouring")))
    raised = [sum(row["amount"] for row in roll_modifiers(f.e, f.me, "save_dc", source)) for source in ("ALCHEMY_BASE_FIELD_FORMULA", "test")]
    assert raised == [2, 0] and f.me.temporary_hp > 0
    assert f.me.resources["resource:item.silver_taels"] == 10 and not f.pool("pill_impurity")
    for _ in range(30):
        f.e.end_turn()
    assert f.pool("pill_impurity") == 1


# Fight start gives the spirit its body; a flying one really flies.
def test_a_spirit_body_carries_its_way_of_moving():
    f = fight(HOSTING + "spirit_body", *BOND)
    typed_reactions.on_event(f.e, {"kind": "initiative", "actor": f.me, "subject": f.me, "source_id": ""})
    assert profile(f.e, mine(f, "spirit")).speed_ft == 35


# Marks in the smith's court: two a round for anyone in it, more damage from marked arms, fire on a marked enemy.
def test_the_smiths_court_works_on_marked_gear():
    f = fight(SMITH + "furnace_court_of_the_thousandfold_temper_domain")
    place(f, f.me, -1)
    place(f, f.ally, 3)
    plain = lost(f, f.me_hits)
    f.me_uses("Furnace Court of the Thousandfold Temper")
    f.e._system_start_turn()
    assert bears_mark(f.me, ME, "Forge Mark") and bears_mark(f.foe, ME, "Forge Mark")
    assert lost(f, f.me_hits) > plain
    f.e.state.current_actor_id = FOE
    assert lost(f, f.e._system_start_turn) > 0


def test_cauldron_guard_step_does_not_provoke_from_a_second_enemy():
    from tests.foundation_fight import picking

    f = Fight(['tianxia.talent.alchemy.cauldron_guard_cauldron'], qi=5)
    f.ally.team_id = f.foe.team_id
    with picking('Cauldron Guard', 'Walk to 1,6'):
        f.foe_hits()
    assert f.me.position.x == 1
    assert f.ally.reaction_available
