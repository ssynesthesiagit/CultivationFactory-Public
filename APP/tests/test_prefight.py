"""Buffs cast before a fight (pre-fight rules: up to 2 persistent buffs for each entry;
rulings: 10 minutes or longer, Melds included, paid from the starting CP, at most one Concentration, the AI picks its best
two). combat/prefight.py (cast as the match is made, Gate2Engine.__init__), CombatService._with_prefight."""

import pytest

from combat import prefight
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from tests.synthetic_character_support import DARK, ME, QI, _sheet
from tests.synthetic_printed_rules_support import use_synthetic_printed_rules

NIGHT_SIGHT = "tianxia.talent.stars.night_sight_meridian_bonus_action_1_hour_1_cp"  # 1 Qi, 1 hour, no Concentration
KARMIC_SIGHT = "tianxia.talent.karma.karmic_sight_action_60_ft_conc_10_min_1_cp"  # 1 Qi, Concentration, up to 10 minutes
RAPID_MELD = "tianxia.talent.dark.rapid_meld_cl_5"
SHEET = _sheet([*DARK, "TAL_DARK_DARKVISION", "TAL_DARK_CLEARSIGHT", NIGHT_SIGHT, KARMIC_SIGHT, RAPID_MELD],
               aspects=["tianxia.aspect.dark", "tianxia.aspect.stars", "tianxia.aspect.karma"])

# Synthetic printed wording for the Melds and the Night-Sight option read by the hover test. Written for this test.
PRINTED_HOVER = {
    "TAL_DARK_CLEARSIGHT": "## Clearsight - Meld\n\nSynthetic clause: you are immune to negative effects created by your Darkness talents.\n",
    "TAL_DARK_DARKVISION": "## Darkvision - Meld\n\nSynthetic clause: Darkvision out to 60 feet for the fighter.\n",
    NIGHT_SIGHT: "## Night-Sight Meridian\n\nSynthetic clause: Dim Light does not impose Disadvantage on sight checks.\n",
    KARMIC_SIGHT: "## Karmic Sight\n\nSynthetic clause: You glimpse the weight of a creature's deeds; holding this sight takes Concentration.\n",
}

def _compiled():
    return compile_character(SHEET, actor_id=ME)


def _bundle(picks=None):
    """A compiled character prepared with the player's (or the AI's) picks."""
    return CombatService._with_prefight(object.__new__(CombatService), _compiled(), None if picks is None else {ME: picks})


def _named(bundle, name):
    return next(option["action_id"] for option in bundle["prefight"]["options"] if option["name"] == name)


def test_the_options_are_long_buffs():
    options = {option["name"]: option for option in _compiled()["prefight"]["options"]}
    assert {"Night-Sight Meridian", "Karmic Sight", "Meld: Clearsight", "Meld: Darkvision"} <= set(options)
    assert not any(name.startswith("Darkness") for name in options)  # an area to place is not a buff cast beforehand
    assert not any(name.startswith("Rapid Meld") for name in options)  # the same Meld cast faster is no second choice before a fight
    assert options["Meld: Clearsight"]["costs"] == [] and options["Meld: Clearsight"]["concentration"] is True
    persistent = options["Meld: Clearsight + Persistent Meld"]
    assert persistent["costs"] == [[QI, 2]] and persistent["concentration"] is False
    assert options["Karmic Sight"]["concentration"] is True and options["Night-Sight Meridian"]["concentration"] is False


def test_the_ai_picks_two_different_buffs_without_concentration():
    bundle = _bundle()
    assert [next(o["name"] for o in bundle["prefight"]["options"] if o["action_id"] == pick) for pick in bundle["prefight"]["picks"]] == \
        ["Meld: Darkvision, 120 feet (2 CP) + Persistent Meld", "Meld: Clearsight + Persistent Meld"]


def test_the_ai_does_not_begin_a_fight_in_a_form_that_cannot_attack():
    walker = _sheet([*DARK, "tianxia.subpath.qi.cloud_walker.feature.wind_walk"], aspects=["tianxia.aspect.dark"])
    bundle = compile_character(walker, actor_id=ME)["prefight"]
    mist = next(o for o in bundle["options"] if o["name"] == "Wind Walk")  # still there for whoever wants to travel in it
    assert prefight.choose([mist], {QI: 20}) == []


@pytest.mark.parametrize("names, why", [
    (["Meld: Clearsight + Persistent Meld", "Night-Sight Meridian", "Karmic Sight"], "At most 2"),
    (["Meld: Clearsight", "Karmic Sight"], "Concentration"),
])
def test_the_rules_for_a_players_picks(names, why):
    bundle = _compiled()
    with pytest.raises(ValueError, match=why):
        prefight.validate([_named(bundle, name) for name in names], bundle["prefight"]["options"], prefight.starting_pools(bundle))
    with pytest.raises(ValueError, match="Not enough CP"):
        prefight.validate([_named(bundle, "Night-Sight Meridian")], bundle["prefight"]["options"], {QI: 0})


def test_each_option_carries_its_printed_rules_for_the_hover(tmp_path, monkeypatch):
    # A Meld's hover is the chosen Meld's own text, not the general Meld rule.
    use_synthetic_printed_rules(tmp_path, monkeypatch, PRINTED_HOVER)
    options = {option["name"]: option for option in _compiled()["prefight"]["options"]}
    assert "immune to negative effects created by your Darkness talents" in options["Meld: Clearsight"]["description"]
    assert "Darkvision out to 60 feet" in options["Meld: Darkvision"]["description"]
    assert "Dim Light does not impose Disadvantage" in options["Night-Sight Meridian"]["description"]
    assert options["Night-Sight Meridian"]["duration"] == "1 hour"
    assert all(option["description"].strip() for option in options.values())
