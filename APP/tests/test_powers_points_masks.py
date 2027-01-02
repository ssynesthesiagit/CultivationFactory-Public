"""Pressure point, jester, protection and athletics powers: one table per shape, one row per ability, so a data change that
stops a talent firing, changes its number, or lets it fire without its condition is caught by a real fight."""
import pytest

from tests.foundation_fight import *
from combat import posture
from combat.attack_provenance import resolving_defenses
from combat.gate2_runtime_models import Position

PP = "tianxia.talent.pressure_points."
JOKE = "tianxia.talent.jester.punchline_talents_reaction_on_fulfilled_proposition#"
MASK = "tianxia.talent.jester.heroic_buffs_masks_court_hermit_step#"
WARD = "tianxia.talent.protection."
SPIN = "tianxia.talent.athletics.tumbling_recovery_capoeira_spin_technique#capoeira_spin"
SCENE = "JESTER_BASE_SET_THE_SCENE"
CONTACT = ["PRESSURE_POINTS_BASE_PRECISION_CONTACT", "PRESSURE_POINTS_BASE_TOUCH_THE_POINT"]


def conditions(actor):
    return {c.condition_id.split("typed.")[-1] for c in actor.conditions.values()}


def choose(monkeypatch, *words):
    """Answer each question with the first of these words it offers."""
    from combat import needle
    real = needle.ask

    def ask(engine, intent, cp, actor, kind, keys, **kw):
        labels = kw.get("labels") or {}
        offered = [key for word in words for key in keys if word in str(labels.get(key, key))]
        return offered[:1] or real(engine, intent, cp, actor, kind, keys, **kw)
    monkeypatch.setattr(needle, "ask", ask)


def does(f, name, target, dice):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, dice)
    use(f.e, name, target)


def buttons(f):
    f.e.state.current_actor_id = ME
    ready(f.e)
    return {c.display_name for c in f.e.legal_candidates()}


def healed(f, amount=20):
    f.foe.current_hp -= 100
    before = f.foe.current_hp
    f._give(FOE, {"type": "healing", "flat": amount, "applies_to": "target"})
    return f.foe.current_hp - before


@pytest.mark.parametrize("talent,choice,shows", [
    (PP + "eye_watering_point", "Eye-Watering Point", lambda f: "check_mode" in conditions(f.foe)),
    (PP + "stance_breaking_point", "Stance-Breaking Point", lambda f: "prone" in conditions(f.foe)),
    (PP + "weak_pulse_point", "Weak Pulse Point", lambda f: healed(f) == 14),
    (PP + "foundation_points_seals_counterpoints#stolen_pulse_step", "Stolen Pulse Step", lambda f: any(e.event_type == "MOVEMENT_GRANTED" for e in f.e.events)),
    ("PRESSURE_POINTS_BASE_NUMBING_POINT", "Numb Leg", lambda f: len(conditions(f.foe)) > 1),
])
def test_point_talents_need_a_hit(talent, choice, shows, monkeypatch):
    choose(monkeypatch, "Apply a Point", choice)
    hit, miss = Fight([*CONTACT, talent], cl=15), Fight([*CONTACT, talent], cl=15)
    miss.foe.armor_class = 40
    for f, die in ((hit, 15), (miss, 2)):
        does(f, "Precision Contact", FOE, [die, 3, 1, 3])
    assert shows(hit) and "mark.point.actor:factory.h1" in conditions(hit.foe)
    assert not conditions(miss.foe) and not any(e.event_type == "MOVEMENT_GRANTED" for e in miss.e.events)


@pytest.mark.parametrize("talent,choice,failed,damage", [
    ("seal_talents_consume_1_point_on_target#falling_gate_seal", "Falling Gate Seal", "prone", 0),
    ("sovereign_meridian_techniques#shut_the_heaven_gate", "Shut the Heaven Gate", "stunned", 12),
    ("foundation_points_seals_counterpoints#locked_breath_method", "Locked Breath Method", "silenced", 0),
])
def test_seals_spend_the_point(talent, choice, failed, damage, monkeypatch):
    """A Seal is offered only on a creature that bears my Point, and uses that Point up."""
    f = Fight([*CONTACT, "PRESSURE_POINTS_BASE_NUMBING_POINT", PP + talent], cl=15, focus=1)
    point = "mark.point.actor:factory.h1"
    choose(monkeypatch, "Close a Seal", choice, "Apply a Point", "Numb Leg")
    does(f, "Precision Contact", FOE, [15, 3])
    assert point in conditions(f.foe) and failed not in conditions(f.foe)
    hp = f.foe.current_hp
    f.next_round()
    does(f, "Precision Contact", FOE, [15, 3, 1, 3, 3, 3, 3])
    assert failed in conditions(f.foe) and point not in conditions(f.foe)
    assert hp - f.foe.current_hp >= damage


@pytest.mark.parametrize("talent,proposition,gains,damage", [
    ("after_you_honored_guest", "Come Closer", "prone", 18),
    ("excellent_idea", "Show Your Hand", "flustered", 0),
])
def test_punchline_needs_its_proposition(talent, proposition, gains, damage):
    for said, answered in ((proposition, True), ("Strike the Fool", False)):
        f = Fight([SCENE, JOKE + talent], cl=15)
        does(f, "Set the Scene: " + said, FOE, [])
        f.e.state.current_actor_id, hp, start = FOE, f.foe.current_hp, Position(x=9, y=6)
        script(f.e, [1, 4, 4, 4, 4])
        if talent == "after_you_honored_guest":
            f.foe.position = Position(x=6, y=6)
            typed_reactions.on_moved_geometry(f.e, f.foe, start, f.foe.position)
        else:
            typed_reactions.on_technique_start(f.e, f.foe, [f.me], {"numbers": {"_cost": 1, "_cp_cost": 1}, "effects": []})
        assert (gains in conditions(f.foe)) is answered and hp - f.foe.current_hp == (damage if answered else 0)


def test_mock_praise_raises_the_punchline_save_dc():
    for version in ([], ["version.jester.mock_praise_remonstrant"]):
        f = Fight([SCENE, JOKE + "excellent_idea", *version], cl=15)
        does(f, "Set the Scene: Show Your Hand", FOE, [])
        f.e.state.current_actor_id = FOE
        script(f.e, [16])  # Meets the ordinary DC, misses the upgraded DC by one.
        typed_reactions.on_technique_start(f.e, f.foe, [f.me], {"numbers": {"_cost": 1, "_cp_cost": 1}, "effects": []})
        assert ("flustered" in conditions(f.foe)) == bool(version)


@pytest.mark.parametrize("talent", [JOKE + "applaud_the_master", MASK + "the_audience_chooses_the_hero"])
def test_ignore_the_fool_guards_an_ally(talent):
    for who, guarded in ((ALLY, True), (ME, False)):
        f = Fight([SCENE, talent], cl=15)
        does(f, "Set the Scene: Ignore the Fool", FOE, [])
        target = f.e.state.actors[who]
        spec = {"attack_bonus": target.armor_class - 9, "damage": DiceSpec(count=1, sides=4, modifier=2), "damage_type": "SLASHING",
                "reach_ft": 5, "range_ft": 5, "source_definition_id": "test:a"}
        intent = ActionIntent(intent_id="y", decision_id="d", candidate_id="c", state_version=f.e.state.state_version, actor_id=FOE, target_ids=(who,))
        f.e.state.current_actor_id, f.e._active_intent = FOE, intent
        script(f.e, [10, 4, 4])
        typed_reactions.on_attacked(f.e, f.foe, target, spec, intent)
        with resolving_defenses(f.e, spec):
            hit = f.e._resolve_attack_spec(f.foe, target, spec, intent, source_definition_id="test:a", attack_index=1)
        assert hit is not guarded


def test_court_hermit_step_moves_once_for_focus():
    f = Fight([MASK + "dongfang_shuo_s_court_hermit_step"], cl=15, focus=1)
    start = f.me.position
    f.foe_misses(ME)
    moved = f.me.position
    assert f.e.grid.distance_ft(start, moved) == 30
    f.foe_misses(ME)
    assert f.me.position == moved


@pytest.mark.parametrize("talent,button,kind,taken", [
    ("energy_resistance_aegis_or_ward", "Aegis: Fire Resistance", "FIRE", 10),
    ("energy_resistance_aegis_or_ward", "Aegis: Fire Resistance", "COLD", 20),
])
def test_aegis_resistance_lasts_with_concentration(talent, button, kind, taken):
    f = Fight(["PROTECTION_BASE_AEGIS", WARD + talent], cl=15)
    does(f, button, ALLY, [])
    hp = f.ally.current_hp
    f.foe_hits(20, kind, who=ALLY)
    assert hp - f.ally.current_hp == taken
    f.e._end_concentration(f.me, "test")
    hp = f.ally.current_hp
    f.foe_hits(20, kind, who=ALLY)
    assert hp - f.ally.current_hp == 20


@pytest.mark.parametrize("condition,mode", [("restrained", "ADVANTAGE"), ("poisoned", "NORMAL")])
def test_slippery_aegis_saves(condition, mode):
    f = Fight(["PROTECTION_BASE_AEGIS", WARD + "slippery_aegis"], cl=15)
    does(f, "Aegis: Slippery", ALLY, [])
    f._save(FOE, ALLY, "STR", True, condition, None)
    assert [x for x in f.e.events if x.event_type == "SAVE_ROLLED"][-1].payload["mode"] == mode


@pytest.mark.parametrize("talent,mode,stand", [(SPIN, "NORMAL", 5), (None, "DISADVANTAGE", 15)])
def test_capoeira_spin_prone(talent, mode, stand):
    f = Fight([talent] if talent else [], cl=15)
    f.e._apply_condition(f.me, "condition:typed.prone", "test", FOE, expires_on=None)
    f.me_hits()
    roll = [x for x in f.e.events if x.event_type == "ATTACK_ROLLED"][-1].payload
    assert roll["mode"] == mode and posture.standing_cost(f.e, f.me, check_budget=False) == stand
