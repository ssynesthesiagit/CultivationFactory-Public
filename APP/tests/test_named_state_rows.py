"""Named-state retypes (NAMEDSTATE1A): Spiritual Pressure choices and the
Seventy-Two Earthly Transformations state, through real table commits.

Synthetic fixtures only (r1i_service_support portable sheets); the printed
expectations are read back from the pinned Bible / rules text in this repo.
"""
import json
from pathlib import Path

from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.r1i_service_support import fixture, candidate, reload, OWNER, FOE

ROOT = Path(__file__).parents[1]
MIND_SPIKE = "tianxia.path.spirit_awakening.feature.mind_spike"
MONKEY = "tianxia.talent.monkey_style.seventy_two_earthly_transformations"


def _printed_spiritual_pressure_line():
    lines = (ROOT / "authority/bible/01_cultivators_handbook/06_spirit_awakening.md").read_text().splitlines()
    line = next(row for row in lines if row.startswith("- **Spiritual Pressure:**"))
    # The six printed choices and the printed end, read from the Bible itself.
    for name in ("Heavy Soul", "Stilled Intent", "Shaken Purpose", "Opened Spirit", "Repelled Heart", "Revealed Disturbance"):
        assert name in (ROOT / "authority/bible/01_cultivators_handbook/06_spirit_awakening.md").read_text()
    assert "until the start of your next turn" in line
    heavy = next(row for row in lines if "**Heavy Soul:**" in row)
    assert "Speed reduced by **10 feet**" in heavy
    return line


def _speed_mods(engine, actor_id, value=-10):
    return [m for m in engine.state.actors[actor_id].modifiers.values()
            if m.target_field == "speed_ft" and m.value == value]


def test_spiritual_pressure_heavy_soul_lands_and_ends_at_start_of_your_next_turn(tmp_path):
    _printed_spiritual_pressure_line()

    def spirit(bundles):
        doc = sheet([MIND_SPIKE], cl=17, dc=100, primary="Resonance")
        doc["identity"].update(path="Spirit Awakening", display_name="Lin")
        doc["ability_scores_and_statistics"]["primary_resource"]["maximum"] = 100
        bundles[0] = compile_character(doc, actor_id=OWNER, reaction_plan={"ask": True})

    combat, table, mid, send, commit = fixture(tmp_path, [MIND_SPIKE], bundle_transform=spirit)
    # The standing Spiritual Pressure choice is offered as a free pick button.
    commit(candidate(table, mid, "Spiritual Pressure: Heavy Soul"))
    # First cast: the foe always fails (DC 100) and becomes Resonance Marked.
    commit(candidate(table, mid, "Mind Spike", FOE))
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    # Second cast against the already-marked foe also imposes one ordinary
    # Spiritual Pressure effect: the picked Heavy Soul (Speed -10 feet).
    commit(candidate(table, mid, "Mind Spike", FOE))

    engine = reload(tmp_path, mid)
    assert _speed_mods(engine, FOE), "Heavy Soul's Speed reduction is not on the target"

    # It lasts until the start of your (the user's) next turn: pass the foe's
    # and the third actor's turns and reach the owner's next turn.
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    engine = reload(tmp_path, mid)
    assert not _speed_mods(engine, FOE), "Heavy Soul did not end at the start of the user's next turn"


def test_monkey_transformation_state_and_template_benefit_share_the_printed_hour(tmp_path):
    rules = json.loads((ROOT / "authority/typed_mechanics/rules_text.json").read_text())
    printed = rules[MONKEY]
    assert "Duration: 1 hour" in printed
    assert "Armored Beast: +3 AC, Speed reduced by 10 feet" in printed
    assert "Transform into one ordinary or supernatural beast form you have studied." in printed

    def monkey(bundles):
        doc = sheet([MONKEY], cl=17, primary="Stamina")
        doc["identity"].update(display_name="Sun")
        doc["ability_scores_and_statistics"]["primary_resource"]["maximum"] = 100
        bundles[0] = compile_character(doc, actor_id=OWNER, reaction_plan={"ask": True})

    combat, table, mid, send, commit = fixture(tmp_path, [MONKEY], bundle_transform=monkey)
    commit(candidate(table, mid, "Armored Beast"))

    engine = reload(tmp_path, mid)
    actor = engine.state.actors[OWNER]
    states = [c for c in actor.conditions.values()
              if c.condition_id == "condition:typed.state.seventy_two_earthly_transformations"]
    assert states, "the transformation state is not on the user"
    benefits = _speed_mods(engine, OWNER)
    assert benefits, "Armored Beast's printed Speed reduction is not running"
    # The benefit carries the same one-hour end as the state itself, so it
    # holds only while the transformation runs.
    assert benefits[0].expires_on == states[0].expires_on
    assert states[0].expires_on and states[0].expires_on != "UNTIL_REMOVED"
