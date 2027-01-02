"""Warleader, Protection and Life powers fire on their printed condition with the printed number. One table per shape."""
import pytest

from tests.foundation_fight import *
from combat.life_state import rows as life_rows
from combat.typed_executor import condition_immune, level, set_level

LIFE = "tianxia.talent.life."
WAR = "tianxia.talent.warleader."
WARD = "tianxia.talent.protection."
MEND = "LIFE_BASE_MEND_THE_PULSE"
PURIFY = "LIFE_BASE_PURIFY_THE_PULSE"
SHOUT = "WARLEADER_BASE_FIERCE_SHOUT"
SANCTUM = WARD + "absolute_adaptation_anti_magic_sanctuary#"
ARRAY = LIFE + "greater_mend_greater_invigorate_pulse_array_treatment#pulse_array_treatment"


def buttons(f, *parts):
    f.e.state.current_actor_id = ME
    ready(f.e)
    return sorted({c.display_name for c in f.e.legal_candidates()
                   if any(p in c.display_name for p in parts) and "Augment" not in c.display_name})


def press(f, name, target=None, dice=()):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, list(dice))
    use(f.e, name, target)


def conditions(actor):
    return {c.condition_id.split("typed.")[-1] for c in actor.conditions.values()}


def mark(f, who, name):
    f._give(who, {"type": "mark", "mark": name, "applies_to": "target", "duration": {"kind": "until_removed"}})


def afflict(f, who, condition):
    f._give(who, {"type": "condition", "condition": condition, "applies_to": "target", "duration": {"kind": "until_removed"}})


def turn_of(f, who):
    f.e.state.current_actor_id = who
    f.e._system_start_turn()


def step_away(actor, squares):
    actor.position = actor.position.model_copy(update={"y": actor.position.y + squares})


# Base rebukes on an adjacent foe: Vitality Rebuke is a touch there (one d20), Aegis Rebuke is ranged (two). Damage dice all 5, key +2. A miss does nothing.
@pytest.mark.parametrize("ability,button,cl,kinds,d20,dealt,damage_type,pushed", [
    ("LIFE_BASE_VITALITY_REBUKE", "Vitality Rebuke: 60 feet", 1, (), 15, 7, "FORCE", False),
    ("LIFE_BASE_VITALITY_REBUKE", "Vitality Rebuke: 60 feet", 11, (), 15, 17, "FORCE", False),
    ("LIFE_BASE_VITALITY_REBUKE", "Vitality Rebuke: 60 feet", 11, ("Undead",), 15, 17, "RADIANT", False),
    ("LIFE_BASE_VITALITY_REBUKE", "Vitality Rebuke: 60 feet", 11, (), 2, 0, None, False),
    ("LIFE_BASE_VITALITY_REBUKE", "Vitality Rebuke: 60 feet", 11, ("Undead",), 20, 32, "RADIANT", False),
    ("PROTECTION_BASE_AEGIS_REBUKE", "Aegis Rebuke", 11, (), 15, 17, "FORCE", True),
    ("PROTECTION_BASE_AEGIS_REBUKE", "Aegis Rebuke", 11, (), 2, 0, None, False),
])
def test_rebuke(ability, button, cl, kinds, d20, dealt, damage_type, pushed):
    f = Fight([ability], cl=cl)
    f.foe.creature_types = kinds
    f.foe.armor_class = 10 if d20 > 2 else 40
    f.foe.current_hp = f.foe.maximum_hp
    at, mark_ = f.foe.position, len(f.e.events)
    press(f, button, FOE, [d20] * (2 if pushed else 1) + [5] * 6)
    assert f.foe.maximum_hp - f.foe.current_hp == dealt
    assert {x.payload["damage_type"] for x in f.e.events[mark_:] if (x.payload or {}).get("damage_type")} == ({damage_type} if damage_type else set())
    assert (f.foe.position != at) == pushed


# Riders on Mend the Pulse that reach more creatures: who besides the chosen target (here: myself) gets healed.
@pytest.mark.parametrize("talent,squares_away,marked,healed", [
    (LIFE + "shared_infirmary_hand_1_cp", 0, False, True),
    (LIFE + "shared_infirmary_hand_1_cp", 3, False, False),
    (ARRAY, 4, True, True),
    (ARRAY, 4, False, False),
])
def test_mend_reaches(talent, squares_away, marked, healed):
    f = Fight([MEND, talent], cl=11)
    step_away(f.ally, squares_away)
    if marked:
        mark(f, ALLY, "Pulse Seal")
    f.me.current_hp -= 40
    f.ally.current_hp -= 40
    mine, theirs = f.me.current_hp, f.ally.current_hp
    name = next((b for b in buttons(f, "Mend the Pulse") if "+" in b), None)
    assert name
    press(f, name, ME, [5] * 12)
    assert f.me.current_hp - mine == 17
    assert f.ally.current_hp - theirs == (17 if healed else 0)


@pytest.mark.parametrize("sealed,healed", [(True, 27), (False, 22)])
def test_spring_sutra_die(sealed, healed):
    f = Fight([MEND, LIFE + "the_unbroken_spring_sutra"], cl=17)
    if sealed:
        mark(f, ALLY, "Pulse Seal")
    f.ally.current_hp = 5
    press(f, buttons(f, "Mend the Pulse")[0], ALLY, [5] * 8)
    assert f.ally.current_hp - 5 == healed


def test_greater_purification_lowers_exhaustion_once():
    f = Fight([PURIFY, LIFE + "purification_mastery_resuscitation#greater_purification"], cl=11)
    set_level(f.e, f.ally, 2, "test")
    afflict(f, ALLY, "poisoned")
    name = next(b for b in buttons(f, "Greater Purification") if "Poisoned" in b)
    press(f, name, ALLY)
    assert level(f.ally) == 1 and "poisoned" not in conditions(f.ally)
    afflict(f, ALLY, "poisoned")
    buttons(f)
    assert not [c for c in f.e.legal_candidates() if "Greater Purification" in c.display_name and c.target_ids == (ALLY,)]


@pytest.mark.parametrize("target,spent", [(ALLY, True), (ME, False)])
def test_adrenaline_surge_uses_the_allys_reaction(target, spent):
    f = Fight([MEND, LIFE + "adrenaline_surge_1_cp_on_ally_life_ability"], cl=11)
    f.me.current_hp -= 40
    f.ally.current_hp -= 40
    f.ally.reaction_available = True
    press(f, buttons(f, "Adrenaline Surge")[0], target)
    assert (not f.ally.reaction_available) == spent


def test_revitalizing_thread_heals_each_turn_while_concentrating():
    f = Fight([MEND, LIFE + "revitalizing_thread_conc_1_min"], cl=11)
    f.ally.current_hp -= 40
    before = f.ally.current_hp
    press(f, buttons(f, "Revitalizing Thread")[0], ALLY)
    assert f.ally.current_hp == before
    turn_of(f, ALLY)
    assert f.ally.current_hp - before == 4
    turn_of(f, ME)
    assert f.ally.current_hp - before == 4
    f.e._end_concentration(f.me, "test")
    turn_of(f, ALLY)
    assert f.ally.current_hp - before == 4


@pytest.mark.parametrize("damage_type,taken", [("FIRE", 10), ("POISON", 10), ("SLASHING", 20)])
def test_adaptation(damage_type, taken):
    f = Fight(["PROTECTION_BASE_AEGIS", SANCTUM + "adaptation"], cl=11)
    before = f.me.resources["resource:core.qi"]
    press(f, buttons(f, "Adaptation")[0], ALLY)
    assert before - f.me.resources["resource:core.qi"] == 4
    hp = f.ally.current_hp
    f.foe_hits(20, damage_type, who=ALLY)
    assert hp - f.ally.current_hp == taken


def test_sanctuary_protects_allies_only():
    f = Fight([SANCTUM + "sanctuary_without_borders"], cl=12)
    for condition in ("frightened", "restrained"):
        afflict(f, ALLY, condition)
    press(f, "Sanctuary Without Borders")
    turn_of(f, ALLY)
    assert f.ally.temporary_hp == 4 and not conditions(f.ally) & {"frightened", "restrained"}
    afflict(f, FOE, "frightened")
    turn_of(f, FOE)
    assert f.foe.temporary_hp == 0 and "frightened" in conditions(f.foe)


# Shout riders: which shouts offer them, what they cost and how far they reach.
def test_quick_commands_and_breath_support():
    roar = WAR + "frightful_roar_shout_expend_focus"
    f = Fight([SHOUT, roar, WAR + "quick_commands_expend_focus", WAR + "breath_support"], cl=11)
    offered = buttons(f, "Fierce Shout", "Frightful Roar")
    assert not [b for b in offered if "Roar" in b and "Quick Commands" in b]
    action = lambda name: next(a for a in f.e.action_catalog.values() if a.display_name == name)
    wide = action(next(b for b in offered if b.startswith("Fierce") and "Breath Support" in b))
    assert (wide.parameters["typed"]["area"]["shape"], wide.parameters["typed"]["area"]["size_ft"]) == ("cone", 30)
    name = next(b for b in offered if b.startswith("Fierce") and "Quick Commands" in b)
    focus = f.me.resources["resource:core.martial_focus"]
    press(f, name)
    assert focus - f.me.resources["resource:core.martial_focus"] == 1
    assert action(name).economy.name == "BONUS_ACTION"


def test_army_moves_as_one():
    f = Fight([WAR + "sovereign_command_immortal_legions#army_moves_as_one"], cl=15)
    at = f.ally.position
    f.ally.reaction_available = True
    press(f, "Army Moves as One")
    assert f.ally.position != at and not f.ally.reaction_available


def test_militant_will_helps_allies_against_fear_and_charm():
    f = Fight(["WARLEADER_BASE_SET_THE_STANDARD", WAR + "standards#militant_will"], cl=11)
    press(f, "Set the Standard")

    def resists(who, condition):  # 11 + 2 misses DC 15 by two
        script(f.e, [11])
        force_save(f.e, who, "WIS", dc=15, typed=True, condition=condition, forcer=FOE)
        return next(e.payload["success"] for e in reversed(f.e.events) if e.event_type == "SAVE_ROLLED")
    turn_of(f, FOE)
    assert [resists(who, against) for who in (ME, ALLY) for against in ("frightened", "poisoned")] == [True, False] * 2
    turn_of(f, ME)  # the Standard stands for a minute
    assert resists(ME, "frightened") and resists(ALLY, "frightened")


def test_imperial_mandate_stops_fear_in_the_domain():
    f = Fight([WAR + "warleader_domain_court_of_moving_banners_domain",
               WAR + "sovereign_command_immortal_legions#imperial_mandate_of_the_living_line"], cl=15)
    press(f, buttons(f, "Court of Moving Banners")[0])
    assert [condition_immune(f.e, who, "frightened") for who in (f.me, f.ally, f.foe)] == [True, True, False]


@pytest.mark.parametrize("owned", [True, False])
def test_unending_loyalty_lengthens_recall_spirit(owned):
    ids = [WAR + "core_shouts_morale_miracles#recall_spirit"]
    if owned:
        ids.append(WAR + "sovereign_command_immortal_legions#unending_loyalty")
    f = Fight(ids, cl=17)
    f.e.state.rules["zero_hp"] = "dying_2024"
    f.e._commit_damage(f.ally, f.ally.current_hp, "FORCE", "test:blow", FOE, None, reaction_depth=0)
    for _ in range(3):
        f.e._commit_damage(f.ally, 1, "FORCE", "test:blow", FOE, None, reaction_depth=0)
    assert ("unending_loyalty" in life_rows(f.e, f.me)) == owned
    f.e.state.round_number += 4
    assert bool(buttons(f, "Recall Spirit")) == owned
    if owned:
        press(f, "Recall Spirit")
        assert f.ally.current_hp == 36


MOMENTUM, SHOWN = "WARLEADER_BASE_MOMENTUM_MARKS", "resource:named.momentum_mark"


@pytest.mark.parametrize("standard,held,by,die,armor,lost,left,stepped", [
    (True, 0, ALLY, 15, None, 7, 0, 0),   # an ally's hit under the Standard earns one, and Strike spends it
    (False, 0, ALLY, 15, None, 3, 0, 0),  # and without a Standard none
    (False, 1, ALLY, 15, None, 7, 0, 0),  # Strike on My Count: + Proficiency Bonus
    (False, 1, FOE, 15, 10, 0, 0, 0),     # Brace on My Count: the hit loses its damage
    (False, 1, FOE, 2, 30, 0, 0, 5),      # Step on My Count: the missed ally moves 5 feet
])
def test_command_responses_spend_momentum(standard, held, by, die, armor, lost, left, stepped):
    f = Fight([MOMENTUM, "WARLEADER_BASE_SET_THE_STANDARD"], cl=5)
    turn_of(f, ME)
    if standard:
        use(f.e, "Set the Standard", None)
    f.ally.position = f.foe.position.model_copy(update={"y": f.foe.position.y + 1})
    f.ally.armor_class = armor or f.ally.armor_class
    turn_of(f, by)
    f.me.resources[SHOWN] = held  # after the turn began: Step on My Count answers that too
    struck = f.foe if by == ALLY else f.ally
    before, place = struck.current_hp, f.ally.position
    script(f.e, (die,) + (4,) * 6)
    use(f.e, "Unarmed Strike", struck.entity_id, actor_id=by)
    assert (before - struck.current_hp, f.me.resources[SHOWN], f.e.grid.distance_ft(place, f.ally.position)) == (lost, left, stepped)
