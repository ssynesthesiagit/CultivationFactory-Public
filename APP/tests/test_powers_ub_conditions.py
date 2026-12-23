"""What a condition or an area forbids: paying from a pool, teleporting out, turning Invisible, hiding, falling hurt. One test per shared rule."""
from combat import falling, stealth, typed_reactions
from combat.gate2_runtime_models import Position
from combat.typed_executor import teleport_save_held
from tests.foundation_fight import *

QI, STAMINA = "resource:core.qi", "resource:core.stamina"
SHADOWS = "tianxia.talent.shadow.sovereign_silhouette_techniques#world_of_living_shadows"
GRAVITY = "tianxia.talent.gravity.gravity_domain"
SWORDS = "tianxia.talent.sword.sovereign_sword_arts#myriad_sword_procession"
PRISON = "tianxia.talent.gravity.world_crushing_pressure_event_horizon_prison_ten_thousand_weight_body#event_horizon_prison"
VITAL = "tianxia.talent.life.vital_court_field_life_domain"
MEND = "LIFE_BASE_MEND_THE_PULSE"


def held(who, name): return any(c.condition_id == "condition:typed." + name for c in who.conditions.values())


def bind(f, who, rule):
    f.e._apply_condition(f.e.state.actors[who], "condition:typed.bound_rule", "test:bound", ME, expires_on="UNTIL_REMOVED", data={"rule": rule})


def cast(f, name):
    """Press my button of this name (over the foe when it is aimed at a square)."""
    f.e.state.current_actor_id = ME; ready(f.e)
    names = {c.display_name for c in f.e.legal_candidates()}
    f.me_uses(next(n for n in sorted(names) if n.startswith(name) and (" at " not in n or n.endswith(f"at {f.foe.position.x},{f.foe.position.y}"))))


# A sealed pool pays for nothing, action or reaction, while the others still do. Nine-Bell seals all, Dao-Sealing one Path's.
def test_a_sealed_pool_pays_for_nothing():
    for rule, open_pools in ((True, ()), ([STAMINA], (QI,))):
        f = Fight([VITAL], cl=17, qi=5)
        f.me.resources[STAMINA] = 5
        bind(f, ME, {"no_cp_spend": rule})
        for pool in (QI, STAMINA):
            assert f.e._can_pay(f.me, [(pool, 1)]) == typed_reactions._holds(f.e, f.me, pool) == (pool in open_pools), (rule, pool)


# "Teleporting out takes a Charisma save": a jump that lands inside the same area needs none.
def test_a_jump_inside_the_area_needs_no_save():
    f = Fight([PRISON], cl=17, qi=20)
    cast(f, "Event Horizon Prison")
    script(f.e, [1] * 4)
    near, far = (Position(x=f.foe.position.x + d, y=f.foe.position.y) for d in (1, 12))
    assert [teleport_save_held(f.e, f.foe, "test", to) for to in (near, far)] == [False, True]


# An area's rule holds for the side it names and only inside: no enemy turns Invisible in Living Shadows, allies fall unhurt in Gravity Domain.
def test_area_rules_reach_the_side_they_name():
    f = Fight([SHADOWS], cl=17, qi=20)
    cast(f, "World of Living Shadows")
    for who in (f.foe, f.ally):
        f._give(who.entity_id, {"type": "condition", "condition": "invisible", "applies_to": "target", "duration": "one_minute"})
    assert (held(f.foe, "invisible"), held(f.ally, "invisible")) == (False, True)
    f = Fight([GRAVITY], cl=17, qi=20)
    cast(f, "Gravity Domain")
    assert (falling.settings(f.ally)[1], falling.settings(f.foe)[1]) == (True, False)


# "Cannot hide" stops the Hide action itself.
def test_a_creature_denied_hiding_cannot_hide():
    f = Fight([VITAL], cl=17)
    f.me.active = f.ally.active = False  # nobody left to see it
    assert stealth.can_hide(f.e, f.foe)
    bind(f, FOE, {"hiding_denied": ["visual_concealment", "sound_reliance"]})
    assert not stealth.can_hide(f.e, f.foe)


# Disadvantage "against the Gravity of its maker" is only against that maker's techniques of that Aspect.
def test_a_save_penalty_against_one_makers_aspect():
    f = Fight([GRAVITY, VITAL], cl=17, qi=20)
    cast(f, "Gravity Domain")
    sources = {typed["aspect"]: a.source_definition_id for a in f.e.action_catalog.values() if a.owner_id == ME
               for typed in [a.parameters.get("typed") or {}] if typed.get("aspect") in ("tianxia.aspect.gravity", "tianxia.aspect.life")}
    for aspect, ability, dice in (("tianxia.aspect.gravity", "STR", 2), ("tianxia.aspect.life", "STR", 1), ("tianxia.aspect.gravity", "WIS", 1)):
        assert len(f.e._roll_save(f.foe, ability, 15, sources[aspect]).dice) == dice, (aspect, ability)


# "At the start of each of your turns choose one enemy inside bearing your mark": nobody without the mark.
def test_the_turn_start_choice_needs_the_mark():
    for marked in (True, False):
        f = Fight([SWORDS], cl=17, qi=20)
        cast(f, "Myriad Sword Procession")
        if marked:
            f._give(FOE, {"type": "mark", "mark": "Sword Intent", "applies_to": "target", "duration": {"kind": "minutes", "amount": 1}})
        before = f.foe.current_hp
        f.e._append_event("TURN_STARTED", "test", actor_id=ME, payload={})
        assert (f.foe.current_hp < before) == marked, marked


# "When an ally inside regains HP from your Life ability": the ally's healing, by that Aspect, once a round.
def test_healing_by_one_aspect_is_answered_once_a_round():
    f = Fight([VITAL, MEND], cl=17, qi=20)
    cast(f, "Vital Court Field")
    f.ally.current_hp = 1
    f.e.state.round_number += 1
    rises = []
    for _ in range(2):
        mark = len(f.e.events); f.me_uses("Mend the Pulse", ALLY)
        rises.append(sum(e.event_type == "HEALING_APPLIED" for e in f.e.events[mark:]))
    assert rises == [2, 1] and held(f.ally, "save_against")
