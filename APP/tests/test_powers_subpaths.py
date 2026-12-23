"""Path and subpath abilities (group F) working in a small fight, one table per shape."""
from tests.foundation_fight import *
from tests.h1_support import force_save
from tests.test_powers_answers import ActionIntent, DiceSpec, resolving_defenses
from combat import effect_cover, typed_reactions, zones
from combat.gate2_runtime_models import Position

QI = "tianxia.subpath.qi."
BODY = "tianxia.subpath.body."


def _at(a):
    return (a.position.x, a.position.y)


def _conditions(a):
    return sorted(c.condition_id.split(".")[-1] for c in a.conditions.values())


def _stamina(f, n=6, pool="stamina"):
    f.me.resource_maximums = {**f.me.resource_maximums, "resource:core." + pool: 9}
    f.me.resources = {**f.me.resources, "resource:core." + pool: n}


def _intent(f, actor, target):
    return ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version,
                        actor_id=actor, target_ids=(target,))


def _buttons(f, start):
    f.e.state.current_actor_id = ME
    return sorted({c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(start)})


def _press(f, start, cell=None):
    names = _buttons(f, start)
    f.me_uses(next((n for n in names if cell and n.endswith(" " + cell)), names[0]))


def _swing(f, die):
    """A foe's melee attack declared and then resolved, so "when attacked" answers get their moment."""
    spec = {"attack_bonus": 5, "damage": DiceSpec(count=1, sides=4, modifier=16), "damage_type": "SLASHING", "reach_ft": 5,
            "source_definition_id": "test:attack"}
    i = _intent(f, FOE, ME)
    f.me.reaction_available = True
    f.e.state.current_actor_id = FOE
    script(f.e, [die, 4, die, 4, 4, 4])
    f.e._active_intent = i
    typed_reactions.on_attacked(f.e, f.foe, f.me, spec, i)
    with resolving_defenses(f.e, spec):
        hit = f.e._resolve_attack_spec(f.foe, f.me, spec, i, source_definition_id="test:attack", attack_index=1)
    f.e._active_intent = None
    return hit


def test_paid_moves():
    for fid, button, target, mover, cost in (
            ("cloud_walker.feature.heavenly_leap", "Heavenly Leap: Alone to 0,10", None, ME, 3),
            ("kite_cultivator.feature.wind_tether", "Wind Tether", ALLY, ALLY, 2)):
        f = Fight([QI + fid], qi=9)
        who = f.e.state.actors[mover]
        before = _at(who)
        f.me_uses(button, target)
        assert f.pool("qi") == 9 - cost, fid
        assert _at(f.e.state.actors[mover]) != before or f.me.movement_remaining_ft >= 120, fid


def test_self_layer():
    f = Fight([QI + "empyreal_administrator.feature.empyreal_investiture"], qi=9)
    ac = f.me.armor_class + f.e._ac_modifier(f.me)
    f.me_uses("Empyreal Investiture: Empyreal Layer", ME)
    assert f.me.armor_class + f.e._ac_modifier(f.me) == ac + 1
    losses = []
    for new_round in (False, False, True):
        if new_round:
            f.next_round()
        hp = f.me.current_hp
        f.foe_hits(20)
        losses.append(hp - f.me.current_hp)
    assert losses == [16, 20, 16], losses


def test_walls():
    for fid, button, qi, ac, hp in (
            ("mason_cultivator.feature.raise_barrier", "Raise Barrier: Low Wall", 1, 15, 40),
            ("mason_cultivator.feature.raise_barrier", "Raise Barrier: Tall Wall", 1, 15, 40),
            ("kiln_cultivator.feature.fortress_urn", "Fortress Urn: Wall Urn", 4, 16, 50)):
        f = Fight([QI + fid], qi=9)
        _press(f, button + " at", "5,5")
        zone = list(zones.typed_zones(f.e))[-1]
        stats = effect_cover.stats(zone)
        assert f.pool("qi") == 9 - qi and (stats["ac"], stats["hp"]) == (ac, hp), (button, stats)
    f = Fight([QI + "kiln_cultivator.feature.fortress_urn"], qi=9)
    _press(f, "Fortress Urn: Sanctuary Urn at", "3,7")
    assert len(list(zones.typed_zones(f.e))) == 1 and f.pool("qi") == 5


def test_damage_answers():
    f = Fight([QI + "heaven_devouring_black_cauldron.feature.swallow_the_residue"], qi=9)
    losses = []
    for kind in ("SLASHING", "FIRE", "FIRE"):
        hp = f.me.current_hp
        f.foe_hits(20, kind)
        losses.append(hp - f.me.current_hp)
    assert losses[0] == 20 and losses[1] < 20 and losses[2] == 20, losses
    assert f.me.resources.get("resource:named.essence") == 1 and f.pool("qi") == 8
    f = Fight([QI + "mercurial_cultivator.feature.mercurial_adaptation"], qi=9)
    before, hp = _at(f.me), f.me.current_hp
    f.foe_hits(20, "COLD")
    assert hp - f.me.current_hp == 10 and f.pool("qi") == 6 and _at(f.me) != before
    hp = f.me.current_hp
    f.foe_hits(20, "COLD")
    assert hp - f.me.current_hp == 10 and f.pool("qi") == 6, "the resistance lasts its minute, at no second price"


def test_own_hit_riders():
    f = Fight([QI + "devil_heart_second_furnace.feature.devil_qi_augment"], qi=9, devil_qi=3)
    f.me_misses()
    assert f.me.resources.get("resource:named.devil_qi") == 3, "nothing on a miss"
    f.next_round()
    f.me_hits()
    f.me_hits()
    assert f.me.resources.get("resource:named.devil_qi") == 2, "once a turn"
    mason = "cremation_cinder_heart.feature."
    for die, repeats in ((2, True), (19, False)):
        f = Fight([QI + mason + "cremation_prison", QI + mason + "ash_sentence"], qi=30)
        f.e.state.current_actor_id = ME
        script(f.e, [2] + [3] * 12 + [die] + [3] * 6)
        _press(f, "Cremation", "4,6")
        f.e.state.current_actor_id = FOE
        script(f.e, [die] * 30)
        zones.on_turn_start(f.e, f.foe)
        marks = [c.data for c in f.foe.conditions.values() if c.data and c.data.get("rule")]
        assert marks, die
        assert any(d.get("repeat_save") for d in marks) == repeats, (die, marks)


def test_throw():
    f = Fight([BODY + "jujutsu.feature.throw"])
    _stamina(f)
    assert not _buttons(f, "Throw"), "needs a creature you grapple"
    f.e._apply_condition(f.foe, "condition:typed.grappled", "test:grab", ME, expires_on="UNTIL_REMOVED")
    before, hp = _at(f.foe), f.foe.current_hp
    script(f.e, [2, 2, 2, 3, 4, 5])
    f.me_uses("Throw", FOE)
    assert _at(f.foe) != before and f.foe.current_hp < hp
    assert "prone" in _conditions(f.foe) and "grappled" not in _conditions(f.foe)


def test_shake_off_conditions():
    for fid, button, target, condition in (
            (BODY + "five_viscera_immortal_furnace.feature.refine_the_impure", "Refine the Impure: Poisoned", None, "poisoned"),
            ("tianxia.path.spirit_awakening.feature.spiritual_exorcism", "Spiritual Exorcism", ME, "frightened")):
        f = Fight([fid], qi=6)
        _stamina(f)
        _stamina(f, pool="resonance")
        f.save(ME, "CON", False, condition)
        assert condition in _conditions(f.me), fid
        script(f.e, [18, 18])
        f.me_uses(button, target)
        assert condition not in _conditions(f.me), (fid, _conditions(f.me))


def test_melee_answers():
    sky = BODY + "sky_treading_tendon_school.feature.pursuit_without_horizon"
    for moved, answers in ((15, True), (5, False)):
        f = Fight([sky])
        _stamina(f)
        f.foe.position = Position(x=4 + moved // 5, y=6, z=0)
        f.me.reaction_available = True
        f.e.state.current_actor_id = FOE
        script(f.e, [15, 4, 4, 4])
        typed_reactions.on_creature_event(f.e, f.foe, "moved", moved_ft=moved)
        assert (f.me.resources["resource:core.stamina"] == 4) == answers, moved
        assert (f.foe.current_hp < 2000) == answers, moved
    for fid in ("white_heron_crescent_body.feature.one_legged_guard",
                "hundred_hand_battle_mandala.feature.circle_of_uncounted_arms"):
        f = Fight([BODY + fid])
        _stamina(f)
        state = (dict(f.me.resources), f.me.current_hp)
        _swing(f, f.me.armor_class - 5)
        assert dict(f.me.resources) != state[0], (fid, "the answer is paid")
        assert state[1] - f.me.current_hp < 20, (fid, "the attack is turned or softened")


def test_reversal():
    for who in (ME, ALLY):
        f = Fight([QI + "yin_yang_cultivator.feature.reversal"], qi=9)
        f.me.reaction_available = True
        f.e.state.current_actor_id = FOE
        f.e._active_intent = _intent(f, FOE, who)
        script(f.e, [10, 10, 10, 4, 4, 4])
        force_save(f.e, who, "CON", dc=15, typed=True, condition="poisoned", forcer=FOE)
        f.e._active_intent = None
        assert f.pool("qi") == 7 and "poisoned" not in _conditions(f.e.state.actors[who]), who


def test_hearth():
    hearth = QI + "hearthfire_cultivator.feature."
    f = Fight([hearth + "kindled_hearth"], qi=9)
    _press(f, "Kindled Hearth", "3,6")
    f.e.state.current_actor_id = FOE
    script(f.e, [1, 20])
    force_save(f.e, ALLY, "WIS", dc=15, typed=True, condition="frightened", forcer=FOE)
    assert "frightened" not in _conditions(f.ally), "advantage takes the 20"
    f = Fight([hearth + "kindled_hearth", hearth + "carry_the_hearth"], qi=9)
    f.e.state.current_actor_id = ME
    assert not any("Carry the Hearth" in c.display_name for c in f.e.legal_candidates()), "there is no Hearth yet"
    _press(f, "Kindled Hearth", "3,6")
    f.me_uses("Carry the Hearth")
    assert f.pool("qi") == 4
    losses = []
    for who, die in ((f.ally, 10), (f.foe, 2), (f.foe, 19)):
        f.e.state.current_actor_id = who.entity_id
        hp = who.current_hp
        script(f.e, [die, 6, 6])
        zones.on_turn_start(f.e, who)
        losses.append(hp - who.current_hp)
        f.next_round()
    assert f.ally.temporary_hp == 4 and losses == [0, 12, 6], (f.ally.temporary_hp, losses)


def test_rain_forms():
    rain = QI + "raincaller_cultivator.feature."
    for form in ("Heavy", "Restorative", "Driving", "Cleansing"):
        f = Fight([rain + "call_rain", rain + "shape_the_rain"], qi=9)
        names = [n for n in _buttons(f, "Call Rain") if form in n]
        assert names, form
        f.me_uses(next((n for n in names if n.endswith(" 4,6")), names[0]))
        assert len(list(zones.typed_zones(f.e))) == 1, form
        who = f.ally if form == "Restorative" else f.foe
        before = _at(f.foe)
        f.e.state.current_actor_id = who.entity_id
        script(f.e, [2, 3, 3])
        zones.on_turn_start(f.e, who)
        if form == "Restorative":
            assert f.ally.temporary_hp > 0
        if form == "Driving":
            assert _at(f.foe) != before
