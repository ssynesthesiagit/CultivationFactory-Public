"""Aspect Insights, group J: one table per shape, a row per ability, with the case where nothing may fire."""
import re

import pytest

from combat import creature_types, typed_reactions
from combat.typed_reactions import _typed
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, force_save, ready, script, use

T = "tianxia.talent."
MOMENTUM, ESSENCE = "resource:named.momentum_mark", "resource:named.devoured_essence"


def buttons(f):
    ready(f.e)
    return [c.display_name for c in f.e.legal_candidates()]


def press(f, name, target=FOE, dice=(15,) + (1,) * 12):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, dice)
    use(f.e, name, target)


def has(actor, word):
    return any(word in str(c) for c in actor.conditions)


def foe_save(f, ability, die, condition="restrained"):
    f.e.state.current_actor_id = FOE
    script(f.e, [die, die])
    force_save(f.e, ME, ability, dc=15, typed=True, condition=condition, forcer=FOE)


# ---- an event answers ------------------------------------------------------------------------------------------------

def test_warleader_standard_at_initiative_and_first_set():
    f = Fight(["insight.emergency-commander", "insight.battlefield-scribe", "WARLEADER_BASE_SET_THE_STANDARD",
               "WARLEADER_BASE_MOMENTUM_MARKS#momentum_marks"])
    typed_reactions.on_own_event(f.e, f.me, None, "initiative")
    assert has(f.me, "warleader_standard")
    start = f.me.resources[MOMENTUM]
    for _ in range(2):
        press(f, "Set the Standard", None)
        f.next_round()
    assert f.me.resources[MOMENTUM] == start + 1  # once a fight


@pytest.mark.parametrize("condition,spent", [("frightened", 1), ("prone", 0)])
def test_no_rout_commander(condition, spent):
    f = Fight(["insight.no-rout-commander", "WARLEADER_BASE_MOMENTUM_MARKS#momentum_marks"])
    f.me.resources[MOMENTUM] = 2
    f.ally.position = type(f.ally.position)(x=3, y=10)
    f.save(ALLY, "WIS", success=False, condition=condition)
    assert f.me.resources[MOMENTUM] == 2 - spent
    assert (f.ally.position.y < 10) is bool(spent)


@pytest.mark.parametrize("kind,extra,essence", [("demon", 4, 2), (None, 0, 0)])
def test_demon_slaying_demon(monkeypatch, kind, extra, essence):
    monkeypatch.setattr(creature_types, "labels", lambda actor: {kind} if kind and actor.entity_id == FOE else set())
    f = Fight(["insight.demon-slaying-demon"])
    dealt = []
    for _ in range(2):
        before = f.foe.current_hp
        f.me_hits()
        dealt.append(before - f.foe.current_hp)
    assert dealt[0] - dealt[1] == extra  # PB, once a turn
    f.foe.current_hp = 1
    f.next_round()
    f.me_hits()
    assert f.me.resources.get(ESSENCE, 0) == essence


@pytest.mark.parametrize("sign,marked", [("Thunder", True), (None, False)])
def test_storm_partner(sign, marked):
    f = Fight(["insight.storm-partner", "WEATHER_BASE_GATHER_WEATHER", "TAL_LIGHTNING_LIGHTNING_LASH"], qi=30)
    if sign:
        at = f"Gather Weather: {sign} at {f.foe.position.x},{f.foe.position.y}"
        press(f, next(b for b in buttons(f) if b.startswith(at)), None)
        f.next_round()
    press(f, "Lightning Lash", dice=(18, 18) + (3,) * 8)
    assert has(f.foe, "conductive") is marked


@pytest.mark.parametrize("insight,die,prone", [(True, 9, False), (False, 9, True), (True, 19, True)])
def test_impossible_recovery(insight, die, prone):
    f = Fight((["insight.impossible-recovery"] if insight else []) + ["TAL_DRUNKEN_STYLE_SWAYING_GUARD"])
    f.me.armor_class = 25 if die == 9 else 10
    f._give(ME, {"type": "condition", "condition": "prone", "applies_to": "target"})
    f._give(FOE, {"type": "mark", "mark": "Off-Rhythm", "applies_to": "target", "duration": {"kind": "until_removed"}})
    f.foe.action_available, f.me.reaction_available, f.e.state.current_actor_id = True, True, FOE
    script(f.e, (die, die) + (4,) * 12)
    use(f.e, "Unarmed Strike", ME, actor_id=FOE)
    assert has(f.me, "prone") is prone


# ---- a d20 changed, or an effect ended -------------------------------------------------------------------------------

def test_sword_spirit_once_a_fight():
    from tests.equipment_sheet_support import _kit
    f = Fight(["insight.legacy-sword-spirit-companion"], kit={"starting_kit": _kit("tianxia.mortal.weapon.jian")})
    for held in (False, True):
        foe_save(f, "DEX", 11)
        assert has(f.me, "restrained") is held


@pytest.mark.parametrize("condition", ["restrained", "grappled"])
def test_cut_the_snare(condition):
    f = Fight(["insight.cut-the-snare"])
    f.save(ME, "STR", success=False, condition=condition)
    press(f, "Cut the Snare: Cultivation Check", None, dice=(19,))
    assert not has(f.me, condition)


# ---- an upgrade on another ability -----------------------------------------------------------------------------------

def test_threaded_weapon_adept():
    f = Fight(["insight.threaded-weapon-adept", "THREAD_BASE_THREADED_STRIKE"], qi=30)
    assert any("Threaded Strike: Follow the Sleeve and Draw the Guard" in b for b in buttons(f))


def test_dawn_ward_adept():
    ward = T + "radiance.dawn_ward_ward_reaction_when_you_or_ally_within_30_ft_is_hit_1_cp"
    lost = []
    for ids in ([ward], ["insight.dawn-ward-adept", ward]):
        f = Fight(ids, qi=30)
        f.foe_hits(40)
        lost.append(f.me.maximum_hp - f.me.current_hp)
    assert lost[0] > lost[1]


@pytest.mark.parametrize("button,cp", [("Gentle Dawn: End Frightened", 1), ("Purifying Radiance: Cleanse an ally", 2)])
def test_dawn_physician_and_the_cleanse(button, cp):
    f = Fight(["insight.dawn-physician", T + "radiance.gentle_dawn_purification_action_30_ft_1_cp",
               T + "radiance.dawnmark_scripture_purifying_radiance#purifying_radiance"], qi=30)
    f.save(ALLY, "CON", success=False, condition="poisoned")
    press(f, button, ALLY, dice=(20,))
    assert f.ally.temporary_hp == 4 and f.me.resources["resource:core.qi"] == 30 - cp
    assert has(f.ally, "poisoned") is button.startswith("Gentle")


def test_heartstring_physician_once_for_each_creature():
    f = Fight(["insight.heartstring-physician", T + "music.choruses_echoes_counter_harmonies#healing_hymn"], qi=30)
    granted = []
    for _ in range(2):
        f.ally.current_hp, f.ally.temporary_hp = 10, 0
        press(f, next(b for b in buttons(f) if b.startswith("Healing Hymn")), None, dice=(3,) * 12)
        assert f.ally.current_hp > 10
        granted.append(f.ally.temporary_hp)
        f.next_round()
    assert granted == [4, 0]


@pytest.mark.parametrize("ids,dice", [([], "24"), (["insight.star-sundering-preparation"], "26")])
def test_star_sundering_preparation(ids, dice):
    f = Fight(ids + [T + "unmaking.fifth_sixth_ruin_forms#sixth_ruin_form_star_sundering_cut"], cl=17)
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and "Sundering" in a.display_name)
    assert re.findall(r"'count': (\d+), [^}]{0,40}'sides': 10", str(_typed(f.e, action.source_definition_id)))[0] == dice


@pytest.mark.parametrize("sand,hp", [(True, 1), (False, 0)])
def test_dune_sovereign_s_mercy(sand, hp):
    f = Fight(["insight.dune-sovereign-s-mercy", "SAND_BASE_GATHER_SAND"], cl=15)
    if sand:
        at = f"Gather Sand: Action, conjured at {f.me.position.x},{f.me.position.y}"
        press(f, next(b for b in buttons(f) if b.startswith(at)), None)
    f.foe_hits(f.me.current_hp + 5)
    assert f.me.current_hp == hp


def test_dawn_physician_quick_cleanse_ends_charm_not_blindness():
    f = Fight(["insight.dawn-physician", T + "radiance.dawnmark_scripture_purifying_radiance#purifying_radiance"], qi=30)
    for condition in ("blinded", "charmed"):
        f.save(ALLY, "CON", success=False, condition=condition)
    press(f, "Purifying Radiance: Cleanse as a Bonus Action (once per scene)", ALLY, dice=(20,))
    assert not has(f.ally, "charmed") and has(f.ally, "blinded")
    assert f.me.action_available and not f.me.bonus_action_available
