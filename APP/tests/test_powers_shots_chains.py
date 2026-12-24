"""Weapon, Sniper, Barrage, Dual Wielding and Chains powers fire on their printed condition with the printed number. One table per shape."""
from combat import typed_executor, typed_reactions
from combat.gate2_runtime_models import ActionIntent, DiceSpec, Position
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, amount, ready, script, use

SNIPER, CHAINS = "tianxia.talent.sniper.", "tianxia.talent.chains."
BARRAGE = "tianxia.talent.barrage."
LOCK = CHAINS + "drag_down_the_flying_crane_lock_the_weapon_hand#lock_the_weapon_hand"


def kit(item):
    return {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + item, "name": item, "quantity": 1}]}}


def buttons(f):
    ready(f.e)
    return {c.display_name for c in f.e.legal_candidates() if c.actor_id == ME}


def place(f, who, east, south=0):
    at = f.me.position
    f.e.state.actors[who].position = Position(x=at.x + east, y=at.y + south)


def press(f, name, target, dice):
    ready(f.e)
    before = len(f.e.events)
    script(f.e, dice)
    use(f.e, name, target)
    return [e.payload for e in f.e.events[before:] if str(e.event_type).endswith("ATTACK_ROLLED")]


def test_shots_that_ignore_cover():
    """Both take 2 off a covered target's AC, cost what is printed, and Redirection's CP form waits for CL 5."""
    rows = (
        (SNIPER + "qi_line_sight_supernatural_trajectories#through_the_wrong_door", "Through the Wrong Door", "focus", 5, True),
        (BARRAGE + "redirection_blitz", "Redirection: For 1 CP", "cp", 5, True),
        (BARRAGE + "redirection_blitz", "Redirection: For 1 CP", "cp", 3, False),
    )
    for ability, button, pool, cl, offered in rows:
        f = Fight([ability], cl=cl, kit=kit("gong_jian"), focus=1, cp=3)
        place(f, FOE, 6)
        f.e.grid.cover = frozenset({*f.e.grid.cover, (f.me.position.x + 3, f.me.position.y)})
        assert (button in buttons(f)) is offered, (button, cl)
        if not offered:
            continue
        had = amount(f.e, ME, pool)
        if button.startswith("Redirection"):  # it bends the next shot
            use(f.e, button)
            [roll] = press(f, "Gong Jian (Bow and Arrow) attack", FOE, [12])
        else:
            [roll] = press(f, button, FOE, [12])
        assert (roll["target_ac"], roll["cover_bonus"]) == (f.foe.armor_class, 0), button
        assert had - amount(f.e, ME, pool) == 1, button


def test_own_side_buttons():
    """Perfect Shot: Advantage on the next attack only. Sovereign Arsenal Tempo: +20 Speed and +3d10 on ranged hits only."""
    f = Fight([SNIPER + "perfect_shot_bonus_action_expend_focus"], cl=5, kit=kit("gong_jian"), focus=1)
    place(f, FOE, 6)
    ready(f.e); use(f.e, "Perfect Shot")
    assert amount(f.e, ME, "focus") == 0
    bow = "Gong Jian (Bow and Arrow) attack"
    modes = [press(f, bow, FOE, [3, 15])[0]["mode"], press(f, bow, FOE, [3])[0]["mode"]]
    assert modes == ["ADVANTAGE", "NORMAL"]

    for item, button, east, extra in (("gong_jian", bow, 6, 1), ("jian", "Jian (Straight Sword) attack", 1, 0)):
        f = Fight([BARRAGE + "sovereign_arsenal_tempo_martial_mastery_apex_grounded_barrage"], cl=15, kit=kit(item), focus=1)
        place(f, FOE, east)
        speed = f.e._effective_speed(f.me)
        ready(f.e); use(f.e, "Sovereign Arsenal Tempo")
        assert f.e._effective_speed(f.me) == speed + 20 and amount(f.e, ME, "focus") == 0
        before = len(f.e.events)
        press(f, button, FOE, [15])
        assert sum(str(e.event_type).endswith("PASSIVE_TRIGGERED") and e.payload["on_event"] != "attacked" for e in f.e.events[before:]) == extra, item
        assert "Sovereign Arsenal Tempo" not in buttons(f)  # once per Long Rest


def test_rider_on_a_chain_lash_hit():
    """Lock the Weapon Hand: 2 CP and Disadvantage on a failed save after a hit; nothing on a miss."""
    for die, spent in ((19, 2), (2, 0)):
        f = Fight([LOCK, "TAL_CHAINS_CHAIN_LASH_BASE"], cl=5, kit=kit("jie_bian"), cp=4)
        f.foe.armor_class = 15
        press(f, "Chain Lash: Strike only", FOE, [die, die, 1, 1, 1])
        assert 4 - amount(f.e, ME, "cp") == spent
        assert ("condition:typed.weapon_locked" in {held.condition_id for held in f.foe.conditions.values()}) is bool(spent)


def shove(f, who, by, feet):
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    target = f.e.state.actors[who]
    f.e.state.current_actor_id = by
    effect = {"type": "forced_movement", "applies_to": "target", "distance_ft": feet}
    typed_executor.BLOCKS[effect["type"]](typed_executor.Context(
        f.e, f.e.state.actors[by], action, None, {"numbers": {"pb": 4, "save_dc": 15}}, [target], target, {}), effect)


def test_reactions_that_hold_a_shoved_ally():
    """Rescue Line takes 25 ft off an ally's push (2 CP), Chain the Falling Star halts it and pulls them to me (6 CP); a pushed foe is left alone."""
    rows = (
        (CHAINS + "chain_armor_rescue_line_chain_the_door_chain_script_seal#rescue_line", 5, ALLY, 2, "held"),
        (CHAINS + "chain_the_falling_star_seal_the_crossing_gate_prison_of_nine_gates#chain_the_falling_star", 15, ALLY, 6, "pulled"),
        (CHAINS + "chain_armor_rescue_line_chain_the_door_chain_script_seal#rescue_line", 5, FOE, 0, "shoved"),
    )
    for ability, cl, pushed, spent, ends in rows:
        f = Fight([ability], cl=cl, kit=kit("jie_bian"), cp=20)
        place(f, ALLY, 6)
        place(f, FOE, 6, 1)
        before = f.e.state.actors[pushed].position
        f.me.reaction_available = True
        shove(f, pushed, FOE if pushed == ALLY else ALLY, 20)
        assert 20 - amount(f.e, ME, "cp") == spent, (ability, pushed)
        after = f.e.state.actors[pushed].position
        nearer = f.e.grid.distance_ft(f.me.position, after) < f.e.grid.distance_ft(f.me.position, before)
        assert ("held" if after == before else "pulled" if nearer else "shoved") == ends, (ability, pushed)


def test_returning_blade_knocks_a_shot_down():
    """Shoot the Returning Blade: a Reaction that stops a ranged attack when its roll beats the shot's."""
    for die, stopped in ((20, True), (2, False)):
        f = Fight([SNIPER + "sovereign_marksmanship#shoot_the_returning_blade"], cl=15, kit=kit("gong_jian"))
        place(f, FOE, 6)
        f.me.reaction_available = True
        f.e.state.current_actor_id = FOE
        script(f.e, [10, die])
        spec = {"attack_bonus": 5, "damage": DiceSpec(count=1, sides=4, modifier=8), "damage_type": "PIERCING",
                "range_ft": 60, "source_definition_id": "test:bow"}
        intent = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version,
                              actor_id=FOE, target_ids=(ME,))
        f.e._typed_pending_attack = {"attacker": FOE, "target": ME, "action_name": "bow", "bonus": 5, "reach": 60}
        typed_reactions.on_attacked(f.e, f.foe, f.me, spec, intent)
        assert ((FOE, ME) in getattr(f.e, "_typed_negated", set())) is stopped
        assert f.me.reaction_available is False


def test_chain_breakers_lesson():
    """Advantage on checks to escape a hold (not other checks), from the first turn and after it."""
    f = Fight([CHAINS + "chain_utility_mastery#chain_breaker_s_lesson"], cl=5, kit=kit("jie_bian"))
    for _ in range(2):
        for hold in ("grappled", "restrained", "bound"):
            assert typed_executor.check_modes(f.me, "STR", "Athletics", engine=f.e, hazards=(hold,)) == {"ADVANTAGE"}, hold
        assert typed_executor.check_modes(f.me, "STR", "Athletics", engine=f.e) == set()
        ready(f.e); use(f.e, "End turn")
        while f.e.state.current_actor_id != ME:
            use(f.e, "End turn", actor_id=f.e.state.current_actor_id)
