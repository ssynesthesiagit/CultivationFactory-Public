"""Shared rules that were wrong for a player: what a phrase or event filter hears, a lasting resistance, a raised HP,
prices that were never charged, and base abilities that now do all they print."""
import json
import re

import pytest

from combat import event_filters, reaction_triggers, typed_amounts
from combat.canonical import canonical_bytes
from combat.factory_compiler import TYPED_AUTHORITY, compile_character
from combat.gate2_engine import MAP_PICK
from combat.gate4_models import ReactionDecision
from combat.roll_modifiers import roll_modifiers
from combat.action_legality import _candidate_rules
from combat.option_text import CHOICE_LINE, compiled_words
from combat.refusal_words import _why
from combat.tabletop import engine_button_description
from tests.foundation_fight import *
from tests.h1_support import bundle, mechanics, sheet

QI, ST = "resource:core.qi", "resource:core.stamina"
ASH, EARTH, FIRE = "tianxia.talent.ash.", "tianxia.talent.earth.", "tianxia.talent.fire."
SMITH = "tianxia.talent.blacksmith."
PALACES = "tianxia.talent.formations.master_of_nine_palaces_automatic_realm_evolution_at_cl_10"
THREAD = "THREAD_BASE_DRAW_THE_LINE"
CUTTING = "tianxia.talent.thread.cutting_thread_passive_0_cp_mundane_1_cp_qi"
STAFF = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.gun", "name": "Gun (Staff)", "quantity": 1}]}}
VEST = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.armor.light_lamellar_vest", "name": "Light Lamellar Vest", "quantity": 1}]}}


def fight(ids, cl=10, **more):
    f = Fight(ids, cl=cl, **more)
    for pool in (QI, ST):
        f.me.resources[pool] = f.me.resource_maximums[pool] = 30
    return f


def button(f, start):
    f.e.state.current_actor_id = ME
    ready(f.e)
    return next((c.display_name for c in f.e.legal_candidates() if c.display_name.startswith(start)), None)


def press(f, start, target=None, dice=(15, 3, 3, 3, 3, 3, 3, 3)):
    """A new turn of mine, then the first button of that name; returns the Qi it cost."""
    f.next_round()
    name, held = button(f, start), f.me.resources[QI]
    script(f.e, list(dice))
    f.me_uses(name, target)
    return held - f.me.resources[QI]


def lost(who, act):
    before = who.current_hp
    act()
    return before - who.current_hp


@pytest.mark.parametrize("trigger", [
    "A creature within 30 feet uses a technique",
    "A creature within 30 feet that you can see uses a technique",  # words between the range and the verb
])
def test_a_technique_reaction_is_read_however_the_creature_is_described(trigger):
    assert reaction_triggers.classify_trigger(trigger).kind == "technique_used"


@pytest.mark.parametrize("event", [
    {"source_id": "passive:POISON_BASE_DELIVER_THE_DOSE"},  # a save forced by a named rider
    {"source_id": "POISON_BASE_DELIVER_THE_DOSE"},          # a technique event names the ability itself
])
def test_on_event_of_hears_the_ability_however_it_was_delivered(event):
    f = Fight(["POISON_BASE_DELIVER_THE_DOSE"], qi=10)
    line = {"of": ["POISON_BASE_DELIVER_THE_DOSE"]}
    assert event_filters.fits(f.e, f.me, line, {"actor": f.me, "subject": f.foe, **event})


def test_a_count_that_is_already_a_number_is_used():  # a repeat save printing "count": 1 crashed the fight
    assert typed_amounts.formula_value(1, {}) == (1, None)


@pytest.mark.parametrize("name,cost", [("Draw the Line: Pull", 0), ("Draw the Line: Pull (Qi Thread)", 1)])
def test_printed_price_is_charged(name, cost):
    f = fight([THREAD])
    script(f.e, [15, 3, 3, 3])
    f.me_uses(name, FOE)
    assert 30 - f.me.resources[QI] == cost


@pytest.mark.parametrize("base,talent,extra,shaped", [
    ("ASH_BASE_ASHFALL", ASH + "smothering_cloud_ashfall_talent", "Ashfall + Smothering Cloud at", 4),
    ("FIRE_BASE_CONFLAGRATION", FIRE + "wildfire_trail_conflagration_talent", "Conflagration + Wildfire Trail at", 3),
])
def test_an_area_talent_adds_its_printed_price(base, talent, extra, shaped):
    f = fight([base, talent])
    assert press(f, extra) == press(f, extra.split(" + ")[0] + " at") + shaped


@pytest.mark.parametrize("ids,name,squares", [
    (["FIRE_BASE_CONFLAGRATION", FIRE + "wildfire_trail_conflagration_talent"], "Conflagration + Wildfire Trail at", 6),
    (["FORMATIONS_BASE_SET_ARRAY", PALACES], "Set Array: Locking Gate + Master of Nine Palaces", 3),
])
def test_every_piece_of_ground_is_a_question_of_its_own(ids, name, squares):
    """The second square was given the answer of the first one, which is no choice any more, and the fight stopped."""
    f, asked = fight(ids), []

    def answer(request):
        key, last = {k: request[k] for k in ("checkpoint", "reactor_id", "reaction_source_id")}, request["legal_option_ids"][-1:]
        if request["reaction_source_id"].startswith(MAP_PICK):
            asked.extend(last)
        return ReactionDecision(**key, selection="USE", option_ids=last), None
    f.e._gate4_reaction_provider = answer
    press(f, name)
    assert len(asked) == len(set(asked)) == squares


def test_a_trail_goes_out_with_the_area_it_grows_from():
    f = fight(["FIRE_BASE_CONFLAGRATION", FIRE + "wildfire_trail_conflagration_talent"])
    press(f, "Conflagration + Wildfire Trail at")
    assert len([z for z in f.e.state.zones.values() if z.active]) == 2
    f.e._end_concentration(f.me, "test")
    assert not [z for z in f.e.state.zones.values() if z.active]


def test_your_own_body_is_one_of_your_foundation_spaces():
    """Mountain-Root Body: the fist closes around you as well, and your body doesn't crumble with the spaces."""
    f = fight([EARTH + "the_ground_makes_a_fist_foundation", EARTH + "mountain_root_body_province_road_tremor_court_buried_foundation"], cl=17)
    press(f, "The Ground Makes a Fist")
    assert any("restrained" in c.condition_id for c in f.foe.conditions.values())
    assert button(f, "The Ground Makes a Fist")


def test_talisman_wall_has_ten_hit_points_for_each_talisman_paid():
    from combat.effect_cover import stats

    f = fight(["tianxia.talent.talismans.talisman_spirits_bombs_permanent_jade#talisman_wall"])
    spent = press(f, "Talisman Wall")
    assert spent > 0 and stats(list(f.e.state.zones.values())[0])["hp"] == 10 * spent


def test_blacksmith_marks_are_paid():
    """Rebuke and Tempering wait for their marks and use them up; Anvil-Quench takes every mark on its target."""
    from combat.mark_limits import count

    f = fight(["BLACKSMITH_BASE_FORGE_STRIKE", "BLACKSMITH_BASE_HAMMER_THE_MARK", SMITH + "anvil_quench_detonation_quench",
               SMITH + "tempering_sequence_forge", SMITH + "hammer_rebuke_flaw_quench"])
    mine = lambda: count(f.e, f.me, f.me, "Forge Mark")
    f.foe_misses()
    assert f.foe.current_hp == f.foe.maximum_hp and button(f, "Tempering Sequence") is None
    for _ in range(3):
        press(f, "Hammer the Mark", ME)
    held = mine()
    f.foe_misses()
    assert mine() == held - 1
    press(f, "Hammer the Mark", ME)
    press(f, "Tempering Sequence")
    assert mine() == 0
    for _ in range(2):
        press(f, "Forge-Strike: Cultivation", FOE)
    f.foe.current_hp = f.foe.maximum_hp = 500
    assert press(f, "Anvil-Quench Detonation", FOE) == 3 and count(f.e, f.foe, f.me, "Forge Mark") == 0 and f.foe.current_hp < 500


@pytest.mark.parametrize("weapon,prone", [("Gun (Staff) attack", True), ("Unarmed Strike", False)])
def test_sweeping_strike_rides_a_staff_hit_only(weapon, prone):
    f = fight(["tianxia.subpath.body.bojutsu.feature.sweeping_strike"], kit=STAFF)
    script(f.e, [15, 3, 2, 3, 3, 3])
    f.me_hits(weapon)
    assert any("prone" in key for key in f.foe.conditions) is prone


def test_silken_whip_gives_its_attack_once_cast():
    f = fight(["tianxia.subpath.qi.iron_cloth_cultivator.feature.silken_whip"])
    assert button(f, "Silken Whip attack") is None
    press(f, "Silken Whip")
    f.next_round()
    assert button(f, "Silken Whip attack")


def test_walking_fortress_rebounds_once_a_round():
    f = fight(["tianxia.talent.equipment.walking_fortress_scripture_sovereign_battle_dress_form"], cl=15,
              kit={"starting_kit": {"items": [{"item_id": "tianxia.mortal.armor.imperial_plate_battle_dress"}]}})
    press(f, "Walking Fortress Scripture: Fire")
    f.next_round()
    first = lost(f.foe, lambda: f.foe_hits(20))
    assert first > 0 and lost(f.foe, lambda: f.foe_hits(20)) == 0


def test_cremation_touch_adds_fire_to_a_qi_hit():
    f = fight(["tianxia.subpath.qi.cremation_cinder_heart.feature.cremation_furnace_core", THREAD])
    press(f, "Draw the Line: Pull (Qi Thread)", FOE)
    assert "FIRE" in [event.payload.get("damage_type") for event in f.e.events if event.event_type == "DAMAGE_COMMITTED"]


@pytest.mark.parametrize("part", range(4))
def test_whoever_has_an_ability_can_enter_a_fight(part):
    """One row the compiler cannot read, or the fight store cannot keep, keeps its owner out of every fight. A realm gift's "$reach" is filled in when it is taken, a Gun's calls by the Gun that is called (the test below)."""
    chapters = {}
    for key, row in mechanics().items():
        if "$reach" not in str(row) and ".gun." not in key:
            chapters.setdefault(row.get("aspect_id") or key.rpartition(".")[0], []).append(key)
    seen = set()
    for ids in list(chapters.values())[part::4]:
        made = bundle(ids, cl=40)
        assert canonical_bytes(made)
        assert not _wordless_choices(made, seen)  # every button that picks something says what it picks


def test_whoever_owns_a_gun_can_enter_a_fight():
    from tests.test_gun import insect, keeper
    shelf, seen = json.loads(TYPED_AUTHORITY.read_bytes())["gun"], set()
    kinds, sheet = list(shelf), keeper(40)
    for start in range(0, len(kinds), 60):
        sheet["gun"] = [insect(key.removeprefix("tianxia.gun."), shelf[key]["rank"]) for key in kinds[start:start + 60]]
        made = compile_character(sheet, actor_id="keeper")
        assert canonical_bytes(made)
        assert not _wordless_choices(made, seen)


def _wordless_choices(made, seen):
    wordless = []
    for row in made["action_catalog"]:
        parameters = row["parameters"]
        if row["display_name"] in seen or not (parameters.get("setting_only") or (parameters.get("typed") or {}).get("option_label")):
            continue
        seen.add(row["display_name"])
        said = re.sub(r"Select .+? for your next .+?\. A new selection replaces your oldest one\.", "", engine_button_description(row))
        if said.replace(CHOICE_LINE, "").strip(" \n.").casefold() in ("", row["display_name"].casefold()):
            wordless.append(row["display_name"])
    return wordless


@pytest.mark.parametrize("effect, words", [
    ({"type": "extra_targets", "count": "all", "within_ft_of_first": 5, "effects": [{"type": "deny_invisible"}]}, "Reaches every creature within 5 feet of the first: "),
    ({"type": "contest_against", "actor_check": {"options": [{"label": "Strength (Athletics)"}, {"label": "Dexterity (Acrobatics)"}]}}, "You and it test Strength (Athletics) or Dexterity (Acrobatics) against"),
])
def test_a_choice_says_how_far_it_reaches_and_what_is_tested(effect, words):  # the button read "within None feet"
    assert compiled_words([effect], {}).startswith(words)


def test_every_refusal_rule_has_its_words():
    assert {f"{rule.__module__.rsplit('.', 1)[-1]}.{rule.__name__}" for rule in _candidate_rules()} <= set(_why())


def test_calamity_tempering_gives_two_benefits_however_the_calamity_is_spent():
    own = "tianxia.subpath.qi.tribulation_vessel.feature."
    rows = bundle([own + "gather_calamity", own + "calamity_tempering"], cl=20)["typed_passives"]
    assert sorted(row["event"] for row in rows if "two benefits" in str(row)) == ["aimed", "technique_used"]


def test_each_line_cuts_when_its_bearer_moves_and_one_action_cuts_them_all():
    f = Fight([THREAD, "THREAD_BASE_THREADED_STRIKE"], cl=10, qi=20)
    for _ in range(2):
        f.me_uses("Draw the Line: Snare", FOE)
    while f.e.deciding_actor() is not f.foe:
        use(f.e, "End turn", actor_id=f.e.deciding_actor().entity_id)
    f.me.reaction_available = f.ally.reaction_available = False
    life = f.foe.current_hp
    step = next(c for c in f.e.legal_candidates() if c.display_name.startswith("Move to"))
    use(f.e, step.display_name, actor_id=FOE)
    assert life - f.foe.current_hp == 2 * f.me.proficiency_bonus
    use(f.e, "Break free", actor_id=FOE)
    assert not [c for c in f.foe.conditions.values() if "thread_line" in c.condition_id]
