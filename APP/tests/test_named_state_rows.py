"""Named-state retypes (NAMEDSTATE1A): Spiritual Pressure choices and
Emotional Pulse (qi_pulse), through real table commits.

Synthetic fixtures only (r1i_service_support portable sheets); the printed
expectations are read back from the pinned Bible in this repo.
"""
from pathlib import Path

from tests.h1_support import sheet
from combat.factory_compiler import compile_character
from tests.r1i_service_support import fixture, candidate, reload, OWNER, FOE

ROOT = Path(__file__).parents[1]
MIND_SPIKE = "tianxia.path.spirit_awakening.feature.mind_spike"
PULSE = "tianxia.subpath.qi.emotion_cultivator.feature.emotional_pulse"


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
    # Finish this turn first: the second cast is on the user's next turn, when
    # the mark from the first cast is still running.
    commit(table.state(mid)["menu"]["end_turn"])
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


def test_spiritual_pressure_buttons_wait_for_cl5():
    """The standing-pressure buttons are offered only from CL5, Mind Spike's own gate."""
    from combat.ext import menus

    menu = {"type": "menu", "id": "spiritual_pressure", "name": "Spiritual Pressure",
            "options": ["Heavy Soul"], "min_cl": 5}
    info = {"owned_ids": ["feature"], "mechanics": {"feature": {"effects": [menu]}},
            "numbers": {"cl": 4, "pb": 2}, "short": "spirit", "actor_id": "actor:owner"}

    assert menus.toggles(info) is None
    assert menus.toggles({**info, "numbers": {"cl": 5, "pb": 2}})


def _lists(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _lists(value)
    elif isinstance(node, list):
        yield node
        for value in node:
            yield from _lists(value)


def test_every_spiritual_pressure_option_has_a_typed_effect():
    """A listed choice must do something: no option without an effect or a GM line."""
    import json

    authority = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
    unbacked = []
    for mechanic_id, mechanic in authority["mechanics"].items():
        for row in _lists(mechanic):
            menus = [item for item in row if isinstance(item, dict) and item.get("type") == "menu"
                     and str(item.get("id", "")).startswith("spiritual_pressure")]
            for menu in menus:
                backed = {item.get("option") for item in row
                          if isinstance(item, dict) and item.get("option")
                          and item.get("menu") in (None, menu.get("id"))}
                backed |= set((menu.get("gm") or {}).keys())
                missing = set(menu.get("options") or []) - backed
                if missing:
                    unbacked.append(f"{mechanic_id}: {menu.get('id')}: {sorted(missing)}")
    assert not unbacked, "menu options with no effect: " + "; ".join(unbacked)


def _printed_pulse_of_fear():
    text = (ROOT / "authority/bible/03_paths_and_subpaths/02_qi_cultivation_subpaths.md").read_text()
    lines = text.splitlines()
    head = next(i for i, row in enumerate(lines) if row.strip() == "#### CL3 — Emotional Pulse")
    assert "**Saving Throw:** Wisdom" in "\n".join(lines[head:head + 8])
    fear = next(i for i, row in enumerate(lines) if row.strip() == "##### Pulse of Fear")
    window = "\n".join(lines[fear:fear + 8])
    assert "**Failed Save:** Frightened of you until the start of your next turn." in window
    assert "**Successful Save:** Cannot take Reactions until the start of its next turn." in window


def _pulse_of_fear_candidate(table, mid):
    for group in table.state(mid)["menu"]["actions"]:
        labels = [group["label"]] + [str(o.get("label", "")) for o in group["options"]]
        if any("Pulse of Fear" in label for label in labels):
            return next(o["candidate_id"] for o in group["options"] if FOE in o.get("target_ids", []))
    raise AssertionError("no Pulse of Fear candidate in the menu")


def _frightened(engine, actor_id):
    return [c for c in engine.state.actors[actor_id].conditions.values()
            if c.condition_id == "condition:typed.frightened"]


def test_pulse_of_fear_failed_save_frightens_until_start_of_your_next_turn(tmp_path):
    _printed_pulse_of_fear()
    # DC 100: the foe always fails the Wisdom save, so the failed-save
    # branch (Frightened of you) lands on the target.
    combat, table, mid, send, commit = fixture(tmp_path / "fail", [PULSE], owner_dc=100)
    commit(_pulse_of_fear_candidate(table, mid))

    engine = reload(tmp_path / "fail", mid)
    assert _frightened(engine, FOE), "Pulse of Fear (failed save) did not Frighten the target"

    # It lasts until the start of your (the user's) next turn.
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        commit(table.state(mid)["menu"]["end_turn"])
    engine = reload(tmp_path / "fail", mid)
    assert not _frightened(engine, FOE), "Pulse of Fear did not end at the start of the user's next turn"


def test_pulse_of_fear_successful_save_does_not_frighten(tmp_path):
    _printed_pulse_of_fear()
    # DC 1: the foe always succeeds the Wisdom save, so only the
    # successful-save branch applies; the failed-save Frightened must not land.
    combat, table, mid, send, commit = fixture(tmp_path / "success", [PULSE], owner_dc=1)
    commit(_pulse_of_fear_candidate(table, mid))

    engine = reload(tmp_path / "success", mid)
    assert not _frightened(engine, FOE), "Pulse of Fear (successful save) Frightened the target anyway"
