"""Play the same attack and treatments across Chakra ranks, with the ordinary fight menus."""
from unittest.mock import patch

from combat import giving, needle, save_context, typed_reactions
from combat.choice_presentation import space_choice
from tests import h1_support
from tests.foundation_fight import ALLY, FOE, Fight, picking, ready, script, use


def fighter(aspect, cl, *talents):
    original = h1_support.sheet

    def sheet(mids, **kw):
        record = original(mids, **kw)
        record["identity"].update(path="Chakra", path_ids=["tianxia.path.chakra"], key_ability="CON",
                                  proficiency_bonus=2 + (cl - 1) // 4)
        record["path_and_subpath"] = {"wheels": dict(open=["root", "heart", "crown", "furnace", "eye", "throat", "water"],
                                                     primary=["heart"], foundation=["furnace"],
                                                     center=[], apex=[], deepened=[])}
        record["ability_scores_and_statistics"]["primary_resource"]["name"] = "Chakra Points"
        return record

    with patch.object(h1_support, "sheet", sheet):
        fight = Fight([f"tianxia.talent.{aspect}.{name}" for name in talents], cl=cl)
    fight.me.resources["resource:core.chakra"] = 30
    fight.ally.current_hp = 8
    fight.foe.current_hp = fight.foe.maximum_hp
    fight.foe.armor_class = 8
    return fight


def play(fight, name, who=None):
    ready(fight.e)
    script(fight.e, [15] + [3] * 50)
    return use(fight.e, name, who)


def test_stages_survive_recovery_until_released():
    for cl, damage in ((1, 11), (10, 20), (20, 32)):
        fight = fighter("predator", cl, "killing_pounce", "hamstring_pounce", "blood_on_the_wind")
        play(fight, "Name the Prey", FOE)
        assert not typed_reactions.can_react(fight.e, fight.foe)
        play(fight, "Killing Pounce", FOE)
        assert fight.foe.maximum_hp - fight.foe.current_hp == damage
        fight.foe.current_hp = fight.foe.maximum_hp
        fight.next_round()
        assert ["Alone", "First Blood"] in [c.data.get("opened") for c in fight.foe.conditions.values()]
        play(fight, "Release Prey")
        assert not any("opened" in c.data for c in fight.foe.conditions.values())


def test_shelter_growth_and_beat_after_a_gift():
    for cl, shield in ((1, 6), (10, 18), (20, 32)):
        fight = fighter("vitality", cl, "lend_breath")
        with picking("Spend a Hit Die", "Advantage"), patch.object(save_context, "ask", needle.ask):
            play(fight, "Lend Breath: Shelter Pulse", ALLY)
        assert fight.ally.temporary_hp == shield
        assert giving.hit_dice_left(fight.e, fight.me) == cl - 1
        assert not fight.me.turn_flags.get("typed_once_turn:donation")
        assert any(c.data.get("rule", {}).get("next_near_source") == 5 for c in fight.ally.conditions.values())
        play(fight, "Lend Breath: Restore Pulse", ALLY)
        assert fight.ally.current_hp > 8
        assert any(c.data.get("rule", {}).get("next_near_source") == 5 for c in fight.ally.conditions.values())
        assert fight.me.turn_flags["typed_once_turn:donation"]


def test_a_step_offered_beside_another_benefit_is_picked_on_the_map():
    fight = fighter("vitality", 10, "lend_breath")
    # A patient who flies and climbs reaches a square two ways: each way keeps its square.
    fight.ally.fly_speed_ft = 30
    fight.e._apply_condition(fight.ally, "condition:test.air", "test", ALLY, expires_on="UNTIL_REMOVED",
                             data={"climb_virtual_wall": True, "climb_speed_ft": 30, "climb_without_check": True})
    with patch.object(fight.e, "_reaction_decision", wraps=fight.e._reaction_decision) as requests:
        play(fight, "Lend Breath: Restore Pulse", ALLY)
    asked = next(call.kwargs["context"] for call in requests.call_args_list
                 if "Advantage" in call.kwargs.get("context", {}).get("needle_options", ()))
    prompt = {"title": "Next beat", "reaction": "Next beat", "choice": {
        "allow_decline": True, "options": [{"id": key, "label": key} for key in asked["needle_options"]]}}
    choice = space_choice(prompt, {"reactor_id": ALLY, "choice_trigger": asked}, fight.e)["choice"]
    assert [option["id"] for option in choice["options"] if "cell" not in option] == ["Advantage"]
    assert len(choice["map_pick"]["cells"]) == len(choice["options"]) - 1 > 5


def test_blood_payment_can_trade_the_beat_for_one_strike():
    fight = fighter("vitality", 10, "heart_to_heart_transfer")
    fight.me.current_hp = 31
    fight.ally.reaction_available = True
    with picking("Give 3 HP for", "Attack instead"), patch.object(save_context, "ask", needle.ask):
        play(fight, "Lend Breath: Restore Pulse", ALLY)
    assert fight.me.current_hp == 28 and fight.me.temporary_hp == 4
    assert fight.me.resources["resource:core.chakra"] == 28
    assert fight.foe.current_hp < fight.foe.maximum_hp and not fight.ally.reaction_available
    assert not any(c.data.get("rule", {}).get("next_near_source") for c in fight.ally.conditions.values())


def test_combined_choices_on_one_treatment_and_one_hit():
    for aspect, talents, name, target, counts in (
        ("vitality", ("warm_palm_method", "shared_breath_step", "heart_to_heart_transfer",
                      "fever_burns_the_rot"), "Lend Breath: Restore Pulse", ALLY, [2, 1]),
        ("predator", ("low_grass_stalking", "hamstring_pounce", "killing_heat_does_not_cool",
                      "the_prey_shows_its_door"), "Killing Pounce", FOE, [1, 0]),
    ):
        fight = fighter(aspect, 10, *talents)
        fight.ally.reaction_available = True
        if target == FOE:
            play(fight, "Name the Prey", FOE)
            fight.next_round()
        with patch.object(fight.e, "_reaction_decision", wraps=fight.e._reaction_decision) as requests:
            play(fight, name, target)
        choosers = [call.args[2] for call in requests.call_args_list
                    if call.kwargs.get("context", {}).get("needle_options")]
        assert [choosers.count(a.entity_id) for a in (fight.me, fight.ally)] == counts


def test_a_guarded_prey_can_be_cut_off_for_one_hit_without_opening_the_stage():
    losses = []
    for pick in ("Alone instead", "Bloodied"):
        fight = fighter("predator", 10, "killing_pounce")
        fight.ally.team_id = fight.foe.team_id
        fight.foe.current_hp = fight.foe.maximum_hp // 2
        play(fight, "Name the Prey", FOE)
        fight.next_round()
        with picking(pick):
            play(fight, "Killing Pounce", FOE)
        assert not any("Alone" in c.data.get("opened", ()) for c in fight.foe.conditions.values())
        assert fight.me.turn_flags["typed_once_turn:stage"]
        assert any(c.data.get("rule", {}).get("no_help") for c in fight.foe.conditions.values()) == (pick == "Alone instead")
        losses.append(fight.foe.maximum_hp // 2 - fight.foe.current_hp)
    assert losses[1] - losses[0] == 4
