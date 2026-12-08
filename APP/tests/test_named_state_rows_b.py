"""NAMEDSTATE1B: named-state rows retyped to the general state/if_state, condition and menu forms.

Each expected value is read from the pinned Bible's own printed line (the Bible is LAW), never
from the sealed rules text: Hymn of Stillness's failed save holds the target "until the start
of your next turn", and Calamity Finds a Path's failed save offers the five secondary effects
Prone, Disarmed, Restrained, Blinded or no Reactions.

Synthetic table only (tests.auto_worker1_support); no owner data, no add-ons from reference/.
"""
from pathlib import Path

from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, resolve, turn

BIBLE_TRADITIONS = Path(__file__).resolve().parents[1] / "authority/bible/03_paths_and_subpaths/03_spirit_awakening_traditions.md"
BIBLE_FATE = Path(__file__).resolve().parents[1] / "authority/bible/02_aspects_of_the_dao/24_fate.md"

HYMN = "tianxia.tradition.spirit.choir_of_the_unopened_eye.feature.hymn_of_stillness"
CALAMITY = "TAL_FATE_CALAMITY_FINDS_A_PATH"


def bible_line(path, needle):
    return next(line for line in path.read_text(encoding="utf-8").splitlines() if needle in line)


def condition_ids(engine, actor_id):
    return {condition.condition_id for condition in engine.state.actors[actor_id].conditions.values()}


def test_hymn_of_stillness_lands_on_the_target_and_ends_at_its_printed_time(tmp_path):
    printed = bible_line(BIBLE_TRADITIONS, "synchronized observation")
    assert "until the start of your next turn" in printed  # the condition's printed end
    # The Hymn is a Spirit Awakening ability paid in Resonance: a Qi-only pool cannot pay its
    # 3-Resonance cost, so the table never offers it.
    combat, table, mid = fight(tmp_path, [HYMN], cl=15, left_save_dc=100, left_resource="Resonance")
    # A "Choose one" ability compiles one action per printed option, named "<ability>: <option>".
    resolve(lambda answers: act(table, mid, "Hymn of Stillness: Reduce Speed", answers, target_id=RIGHT))
    engine = reload(combat, mid)
    assert "condition:typed.hymn_of_stillness" in condition_ids(engine, RIGHT)
    hymn = next(c for c in engine.state.actors[RIGHT].conditions.values()
                if c.condition_id == "condition:typed.hymn_of_stillness")
    assert hymn.expires_on == "START_OF_SOURCE_NEXT_TURN"  # the start of your next turn
    turn(table, mid, RIGHT)
    turn(table, mid, LEFT)  # the start of the source's next turn
    engine = reload(combat, mid)
    assert "condition:typed.hymn_of_stillness" not in condition_ids(engine, RIGHT)


def test_calamity_menu_runs_only_the_picked_effects(tmp_path):
    printed = bible_line(BIBLE_FATE, "Calamity Finds a Path (Action")
    for word in ("Prone", "Disarmed", "Restrained", "Blinded", "Reactions"):
        assert word in printed  # every menu option is a term the Bible prints
    combat, table, mid = fight(tmp_path, [CALAMITY], cl=15, left_save_dc=100)
    # Three picks are kept; choosing Blinded pushes the default Prone out.
    act(table, mid, "Choose Calamity Finds a Path: Blinded")
    resolve(lambda answers: act(table, mid, "Calamity Finds a Path", answers, target_id=RIGHT))
    engine = reload(combat, mid)
    assert "condition:typed.blinded" in condition_ids(engine, RIGHT)
    assert "condition:typed.prone" not in condition_ids(engine, RIGHT)
