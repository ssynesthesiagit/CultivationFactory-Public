"""Buffs cast before a fight (pre-fight rules: up to 2 persistent buffs for each entry;
rulings: 10 minutes or longer, Melds included, paid from the starting CP, at most one Concentration, the AI picks its best
two). combat/prefight.py (cast as the match is made, Gate2Engine.__init__), CombatService._with_prefight.

STRIPALL 2026-12-07: the compiled "Meld: <talent>" action rows came from the retired combat/ext/docket_senses.py
compile_actions hook, and the ``meld_set`` effect that marked a chosen Meld is gone with it (HOOKCUT5A f9f5ca2fb8). The
Meld branch of combat/prefight.py is still live, so the Melds below are plain-data test rows in the shape that hook
produced: the rules for a pre-fight pick are exercised against them, and what a pick does is read from what the live
engine records (the CP paid, the Concentration opened, the typed sense it grants). engine gap: Meld pre-fight options --
no compiled sheet offers a "Meld: <talent>" row and no pick produces a condition:typed.meld_set, so senses.meld_of only
reports the meld_start a fight made without pre-fight buffs starts with.
"""

import pytest

from combat import prefight, senses
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionDefinition
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService
from tests.generic_reactions_support import FOE, foe_bundle
from tests.synthetic_character_support import DARK, ME, QI, ROOT, _my_turn, _sheet
from tests.synthetic_printed_rules_support import use_synthetic_printed_rules

NIGHT_SIGHT = "tianxia.talent.stars.night_sight_meridian_bonus_action_1_hour_1_cp"  # 1 Qi, 1 hour, no Concentration
KARMIC_SIGHT = "tianxia.talent.karma.karmic_sight_action_60_ft_conc_10_min_1_cp"  # 1 Qi, Concentration, up to 10 minutes
SHEET = _sheet([*DARK, "TAL_DARK_DARKVISION", "TAL_DARK_CLEARSIGHT", NIGHT_SIGHT, KARMIC_SIGHT],
               aspects=["tianxia.aspect.dark", "tianxia.aspect.stars", "tianxia.aspect.karma"])

# Synthetic printed wording for the Melds and the Night-Sight option read by the hover test. Written for this test.
PRINTED_HOVER = {
    "TAL_DARK_CLEARSIGHT": "## Clearsight - Meld\n\nSynthetic clause: you are immune to negative effects created by your Darkness talents.\n",
    "TAL_DARK_DARKVISION": "## Darkvision - Meld\n\nSynthetic clause: Darkvision out to 60 feet for the fighter.\n",
    "TAL_DARK_DARK_SLAUGHTER": "## Dark Slaughter - Meld\n\nSynthetic clause: While the target stands inside an area of your Darkness, synthetic effect applies.\n",
    "TAL_DARK_HIDE_IN_DARKNESS": "## Hide in Darkness - Meld\n\nSynthetic clause: While the target stands inside an area of your Darkness, synthetic effect applies.\n",
    NIGHT_SIGHT: "## Night-Sight Meridian\n\nSynthetic clause: Dim Light does not impose Disadvantage on sight checks.\n",
    KARMIC_SIGHT: "## Karmic Sight\n\nSynthetic clause: You glimpse the weight of a creature's deeds; holding this sight takes Concentration.\n",
}

CLEARSIGHT = "action:test.prefight.clearsight"
CLEARSIGHT_PERSISTENT = "action:test.prefight.clearsight.persistent"
DARKVISION = "action:test.prefight.darkvision"
DARKVISION_PERSISTENT = "action:test.prefight.darkvision.persistent"
DARK_SLAUGHTER = "action:test.prefight.dark_slaughter"
HIDE_IN_DARKNESS = "action:test.prefight.hide_in_darkness"


def _meld(action_id, name, talent, *, qi=0, concentration=True, feet=60):
    """One "Meld: <talent>" row: an Action, no CP of its own, Persistent Meld's 2 CP off Concentration."""
    typed = {"effects": [{"type": "gain_sense", "sense": "darkvision", "range_ft": feet, "concentration": concentration}],
             "numbers": {"cl": 10, "pb": 4, "save_dc": 16},
             "duration": {"kind": "hours", "amount": 1, **({"concentration": True} if concentration else {})}}
    return ActionDefinition(source_definition_id=action_id, display_name=name, owner_id=ME, economy="ACTION",
                            resolution_kind="TYPED", target_kind="SELF", costs=((QI, qi),) if qi else (),
                            parameters={"meld_talent": talent, "typed": typed})


CLEARSIGHT_ROWS = [
    _meld(CLEARSIGHT, "Meld: Clearsight", "TAL_DARK_CLEARSIGHT"),
    _meld(CLEARSIGHT_PERSISTENT, "Meld: Clearsight (Persistent)", "TAL_DARK_CLEARSIGHT", qi=2, concentration=False, feet=120),
    _meld(DARKVISION, "Meld: Darkvision", "TAL_DARK_DARKVISION"),
    _meld(DARKVISION_PERSISTENT, "Meld: Darkvision (Persistent)", "TAL_DARK_DARKVISION", qi=2, concentration=False, feet=120),
    _meld(DARK_SLAUGHTER, "Meld: Dark Slaughter", "TAL_DARK_DARK_SLAUGHTER"),
    _meld(HIDE_IN_DARKNESS, "Meld: Hide in Darkness", "TAL_DARK_HIDE_IN_DARKNESS"),
]


def _offered(bundle, rows=None):
    """The bundle's compiled buffs plus the plain-data Melds it may pick (the shape the retired hook compiled)."""
    compiled = (bundle.get("prefight") or {}).get("options") or []
    return [*prefight.options(list(rows if rows is not None else CLEARSIGHT_ROWS), ME), *compiled]


def _compiled():
    return compile_character(SHEET, actor_id=ME)


def _bundle(picks=None, rows=None):
    """A compiled character whose action catalog carries the Meld rows, prepared with the player's (or the AI's) picks."""
    bundle = _compiled()
    rows = list(rows if rows is not None else CLEARSIGHT_ROWS)
    bundle["action_catalog"] = [*bundle["action_catalog"], *(row.model_dump(mode="json") for row in rows)]
    bundle["prefight"] = {"options": _offered(bundle, rows), "picks": [], "chosen": False}
    bundle.pop("bundle_sha256", None)
    return CombatService._with_prefight(object.__new__(CombatService), bundle,
                                        None if picks is None else {ME: picks})


def _named(bundle, name):
    return next(option["action_id"] for option in bundle["prefight"]["options"] if option["name"] == name)


def _engine(bundle):
    engine = Gate4ControllerEngine(ROOT, match_seed="PREFIGHT", typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 10, "y": 6}}})
    _my_turn(engine)  # the buffs were cast as the match was made
    return engine


def _senses(actor):
    return [condition for condition in actor.conditions.values() if condition.condition_id == senses.SENSE]


def test_the_options_are_long_buffs_and_the_melds_by_their_ritual():
    compiled = {option["name"]: option for option in _compiled()["prefight"]["options"]}
    assert set(compiled) == {"Night-Sight Meridian", "Karmic Sight"}  # an area to place is not a buff cast beforehand
    melds = {option["name"]: option for option in prefight.options(CLEARSIGHT_ROWS, ME)}
    assert {"Meld: Clearsight", "Meld: Clearsight (Persistent)", "Meld: Darkvision"} <= set(melds)
    assert melds["Meld: Clearsight"]["costs"] == [] and melds["Meld: Clearsight"]["concentration"] is True  # Action; no CP cost
    assert [amount for _resource, amount in melds["Meld: Clearsight (Persistent)"]["costs"]] == [2]  # Persistent Meld's 2 CP
    assert melds["Meld: Clearsight (Persistent)"]["concentration"] is False
    assert melds["Meld: Clearsight"]["duration"] == "Concentration, up to 1 hour"
    assert melds["Meld: Darkvision"]["meld"] == "TAL_DARK_DARKVISION"
    assert compiled["Karmic Sight"]["concentration"] is True and compiled["Night-Sight Meridian"]["concentration"] is False


def test_unavailable_selection_error_does_not_echo_an_action_id():
    bundle = _bundle()
    with pytest.raises(ValueError, match="^That choice is not available for this fighter before the fight\\.$"):
        prefight.validate(["action:typed.private.internal_id"], bundle["prefight"]["options"], prefight.starting_pools(bundle))


def test_the_ai_picks_a_persistent_meld_and_a_buff_without_concentration():
    bundle = _bundle()
    assert [next(o["name"] for o in bundle["prefight"]["options"] if o["action_id"] == pick) for pick in bundle["prefight"]["picks"]] == \
        ["Meld: Clearsight (Persistent)", "Night-Sight Meridian"]
    assert bundle["senses"]["meld_start"] is None  # the chosen Meld, not a free one besides


def test_plug_ins_without_setup_choices_leave_pre_fight_bundle_unchanged():
    # The compiler writes exactly options/picks/chosen. Setup declarations are a
    # plug-in opt-in surfaced by CombatService.factory_prefight_options, which
    # reports an empty list while no plug-in declares one (combat/gate5_service.py).
    compiled = _compiled()
    assert set(compiled["prefight"]) == {"options", "picks", "chosen"}
    assert compiled["prefight"]["chosen"] is False
    prepared = _bundle()
    assert set(prepared["prefight"]) == {"options", "picks", "chosen"}
    assert prepared["prefight"]["chosen"] is True
    assert not [option for option in prepared["prefight"]["options"] if option["name"].startswith("setup-choice:")]


def test_the_picks_are_paid_and_take_effect_as_the_fight_is_made():
    bundle = _bundle()
    start = next(row["initial"] for row in bundle["actor_template"]["resources"] if row["resource_id"] == QI)
    engine = _engine(bundle)
    me = engine.state.actors[ME]
    assert [bundle["prefight"]["chosen"], bundle["senses"]["meld_start"]] == [True, None]
    assert me.resources[QI] == start - 3  # Persistent Meld 2 + Night-Sight Meridian 1
    granted = {condition.data["source"]: condition.data for condition in _senses(me)}
    assert granted[CLEARSIGHT_PERSISTENT]["range_ft"] == 120 and granted[CLEARSIGHT_PERSISTENT]["concentration"] is False
    assert me.concentration is None  # both picks are Persistent, or hold no Concentration
    receipt = [e for e in engine.events if e.source_definition_id == prefight.SOURCE and e.event_type == "PASSIVE_TRIGGERED"]
    assert [e.payload["trigger"] for e in receipt] == ["Cast before the fight: Meld: Clearsight (Persistent), Night-Sight Meridian"]
    before = len(engine.events)
    engine.state.current_actor_id = FOE
    engine._system_start_turn()  # a later turn casts nothing again
    assert not [e for e in engine.events[before:] if e.source_definition_id == prefight.SOURCE]


def test_a_ritual_meld_holds_concentration_and_a_player_may_pick_none():
    bundle = _bundle()
    engine = _engine(_bundle([_named(bundle, "Meld: Clearsight"), _named(bundle, "Night-Sight Meridian")]))
    me = engine.state.actors[ME]
    assert me.concentration is not None and me.concentration.source_definition_id == CLEARSIGHT
    granted = {condition.data["source"]: condition.data for condition in _senses(me)}
    assert granted[CLEARSIGHT]["concentration"] is True and granted[CLEARSIGHT]["range_ft"] == 60
    engine = _engine(_bundle([]))
    me = engine.state.actors[ME]
    assert senses.meld_of(engine, me) is None and me.concentration is None and not _senses(me)  # no Meld picked: none, not a free one


def test_two_different_melds_may_be_cast_before_a_fight():  # two Melds may be chosen; there is no one-Meld limit
    bundle = _bundle()
    picks = [_named(bundle, "Meld: Clearsight (Persistent)"), _named(bundle, "Meld: Darkvision (Persistent)")]
    assert prefight.validate(picks, bundle["prefight"]["options"], prefight.starting_pools(bundle)) == picks
    engine = _engine(_bundle(picks))
    granted = {condition.data["source"]: condition.data for condition in _senses(engine.state.actors[ME])}
    assert {CLEARSIGHT_PERSISTENT, DARKVISION_PERSISTENT} <= set(granted)
    assert {granted[CLEARSIGHT_PERSISTENT]["range_ft"], granted[DARKVISION_PERSISTENT]["range_ft"]} == {120}


@pytest.mark.parametrize("names, why", [
    (["Meld: Clearsight (Persistent)", "Night-Sight Meridian", "Karmic Sight"], "At most 2"),
    (["Meld: Clearsight", "Karmic Sight"], "Concentration"),
    (["Meld: Clearsight", "Meld: Clearsight (Persistent)"], "each Meld only once"),
])
def test_the_rules_for_a_players_picks(names, why):
    bundle = _bundle()
    with pytest.raises(ValueError, match=why):
        prefight.validate([_named(bundle, name) for name in names], bundle["prefight"]["options"], prefight.starting_pools(bundle))
    with pytest.raises(ValueError, match="Not enough CP"):
        prefight.validate([_named(bundle, "Night-Sight Meridian")], bundle["prefight"]["options"], {QI: 0})


def test_each_option_carries_its_printed_rules_for_the_hover(tmp_path, monkeypatch):  # the hover reads each option's printed rules
    use_synthetic_printed_rules(tmp_path, monkeypatch, PRINTED_HOVER)
    options = {option["name"]: option for option in _bundle()["prefight"]["options"]}
    clearsight = options["Meld: Clearsight"]
    darkvision = options["Meld: Darkvision"]
    assert "immune to negative effects created by your Darkness talents" in clearsight["description"]
    assert clearsight["description"].startswith("This affects this fighter.")
    assert "Darkvision out to 60 feet" in darkvision["description"]
    assert darkvision["description"].startswith("This affects this fighter.")
    persistent = options["Meld: Clearsight (Persistent)"]["description"]
    assert persistent.startswith("This affects this fighter.") and "immune to negative effects" in persistent
    catalog = {action["source_definition_id"]: action for action in _bundle()["action_catalog"]}
    for name in ("Meld: Dark Slaughter", "Meld: Hide in Darkness"):
        option = options[name]
        assert catalog[option["action_id"]]["target_kind"] == "SELF"
        assert "While the target stands inside an area of your Darkness" in option["description"]
        assert "unwilling creature" not in option["description"] and "Touch one creature" not in option["description"]
    regular = options["Night-Sight Meridian"]
    assert "Dim Light does not impose Disadvantage" in regular["description"]
    assert regular["costs"] == [[QI, 1]]
    assert regular["duration"] == "1 hour"
    options = list(options.values())
    assert options and all(isinstance(option.get("description"), str) for option in options)
    assert all(option["description"].strip() for option in options), [o["name"] for o in options if not o["description"].strip()]
