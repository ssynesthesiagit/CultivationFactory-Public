"""What a Sovereign Form or Domain changes only while it runs: a basic strike's damage, and abilities it makes free or quicker."""
import pytest

from combat.gate2_engine import Gate2Engine
from tests.foundation_fight import Fight, script
from tests.h1_support import last
from tests.generic_reactions_support import foe_bundle
from tests.test_powers_puppets import _buttons, _use
from tests.test_summons import FOE, OWNER, ROOT, _sheet, _turn_of, compile_character

T = "tianxia.talent."
DREAM = T + "dreams.dream_sovereign_incarnation_sovereign_form"


def _fight(*talents):
    engine = Gate2Engine(ROOT, match_seed="FORMS", typed_bundles=(compile_character(_sheet(list(talents), cl=17), actor_id=OWNER), foe_bundle()),
                         roster_setup={"primary_actor_ids": [OWNER, FOE], "team_by_actor": {OWNER: "team:a", FOE: "team:b"},
                                       "starting_positions": {OWNER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}})
    enemy = engine.state.actors[FOE]
    enemy.maximum_hp = enemy.current_hp = 400
    _turn_of(engine, OWNER)
    return engine, engine.state.actors[OWNER], enemy


@pytest.mark.parametrize("form, form_name, strike, name, dice", [
    (DREAM, "Dream-Sovereign", "TAL_DREAM_DREAM_NEEDLE", "Dream Needle", 6),
    ("TAL_AIR_SKY_SOVEREIGN_INCARNATION", "Sky-Sovereign", "AIR_BASE_WIND_LASH", "Wind Lash", 6),  # a strike with a choice of extras
    (T + "shadow.shadow_sovereign_incarnation_phantom_subterfuge_apex", "Shadow-Sovereign", T + "shadow.shadow_fang", "Shadow Fang", 5),  # two targets
])
def test_a_form_makes_the_basic_strike_stronger_while_it_runs(form, form_name, strike, name, dice):
    for running, count in ((False, 4), (True, dice)):
        engine, _owner, enemy = _fight(form, strike)
        if running:
            _use(engine, form_name)
        script(engine, [19, *[5] * 30])
        _use(engine, name)
        assert enemy.maximum_hp - enemy.current_hp == 5 * count + 2


@pytest.mark.parametrize("form, form_name, ability, name, kind", [
    (T + "scoundrel.court_of_ten_thousand_empty_sleeves_domain", "Court of Ten Thousand Empty", "TAL_SCOUNDREL_DIRTY_TRICK", "Dirty Trick", "bonus action"),
    ("TAL_AIR_SKY_SOVEREIGN_INCARNATION", "Sky-Sovereign", "AIR_BASE_WIND_LASH", "Wind Lash", "free"),
])
def test_a_form_makes_an_ability_quicker_once_a_turn(form, form_name, ability, name, kind):
    engine, _owner, _enemy = _fight(form, ability)
    quick = lambda: [row for row in _buttons(engine, name) if row.display_name.endswith(f"({kind})")]
    assert not quick()
    _use(engine, form_name)
    if kind == "bonus action":
        _turn_of(engine, OWNER)  # the form took this turn's Bonus Action
    row = quick()[0]
    _use(engine, row.display_name)
    assert not quick() and [other for other in _buttons(engine, name)]  # the Action is still there


def test_a_form_makes_a_teleport_free_and_longer():
    bundle = compile_character(_sheet([T + "ash.ash_sovereign_incarnation", T + "ash.ashen_step"], cl=17), actor_id=OWNER)
    steps = {row["display_name"]: row for row in bundle["action_catalog"] if row["display_name"].startswith("Ashen Step")}
    assert {name: (bool(row["costs"]), row["parameters"]["typed"]["effects"][0]["distance_ft"]) for name, row in steps.items()} == {
        "Ashen Step": (True, 30), "Ashen Step (no cost)": (False, 60)}


@pytest.mark.parametrize("form, form_name, armor, resisted", [
    (T + "axes.mountain_felling_axe_body_sovereign_incarnation", "Mountain-Felling Axe Body", 0, "slashing"),
    (T + "iron_fist.sovereign_iron_body_zenith_sovereign_iron_body_incarnation", "Sovereign Iron-Body Zenith", 3, "force"),
    (T + "spear.spear_sovereign_zenith_martial_mastery_apex", "Spear-Sovereign Zenith", 3, "slashing"),
    (T + "water.ocean_sovereign_incarnation_tidal_architect_apex", "Ocean-Sovereign Incarnation", 3, "bludgeoning"),
])
def test_a_form_gives_its_printed_defences(form, form_name, armor, resisted):
    fight = Fight([form], cl=17)

    def struck():
        hp = fight.me.current_hp
        fight.foe_hits(20, resisted.upper())
        return last(fight.e, "ATTACK_ROLLED").payload["target_ac"], hp - fight.me.current_hp
    before, _ = struck()
    fight.me_uses(form_name)
    assert struck() == (before + armor, 10)
