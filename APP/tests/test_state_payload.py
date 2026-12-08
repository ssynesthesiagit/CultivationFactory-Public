"""A state carries its chosen payload; if_state applies exactly that choice.

The pick comes from the existing menu / menu_pick machinery (no new menu mechanism):
a Digestive Mantle activation picks one benefit, the Mantle state records it, and an
if_state gated on that payload runs only the chosen benefit. Re-picking replaces the
payload (never stacks); a state with no payload behaves exactly as before.
"""
from pathlib import Path

from combat.ext.states import slug
from tests.auto_worker1_support import LEFT, act, fight, reload

BIBLE = Path(__file__).resolve().parents[1] / "authority/bible/02_aspects_of_the_dao/35_hunger.md"
MENU = "mantle_benefit"


def printed_benefits():
    """Every basic Mantle benefit name, read from the bullets printed under the Digestive Mantle line."""
    lines = BIBLE.read_text().splitlines()
    start = next((i for i, line in enumerate(lines) if "one basic Mantle benefit" in line), None)
    assert start is not None, "Digestive Mantle prints one basic Mantle benefit"
    names = []
    for line in lines[start + 1:]:
        if not line.startswith("- **"):
            break
        names.append(line[len("- **"):].split(":**", 1)[0])
    assert "Beast Strength" in names and "Thick Hide" in names, names
    return names


def actions(benefits):
    """One synthetic activation whose choice is made by the real menu/menu_pick rows."""
    def pick(label):
        return {"effects": [{"type": "menu_pick", "menu": MENU, "option": label}]}

    def gated(label, granted):
        return {"type": "if_state", "names": ["digestive_mantle"],
                "payload": {"menu_id": MENU, "pick": label},
                "effects": [{"type": "state", "name": granted}]}

    ignite = {"effects": [
        {"type": "menu", "id": MENU, "name": "Digestive Mantle", "count": 1,
         "label": "Choose one benefit", "options": list(benefits)},
        {"type": "state", "name": "digestive_mantle", "duration": "one_minute"},
        *[gated(label, f"{slug(label)}_granted") for label in benefits],
    ]}

    return [
        (f"Pick {label}", pick(label)) for label in benefits
    ] + [
        ("Ignite Mantle", ignite),
        # A second printed option is its own action with its own source: it must still replace the state.
        ("Ignite Mantle Again", ignite),
        ("Plain State", {"effects": [
            {"type": "state", "name": "plain_state"},
            {"type": "if_state", "names": ["plain_state"], "effects": [{"type": "state", "name": "plain_granted"}]},
        ]}),
    ]


def states(actor, suffix):
    return [c for c in actor.conditions.values() if c.condition_id == "condition:typed.state." + suffix]


def test_state_records_pick_replaces_it_and_if_state_applies_only_it(tmp_path):
    benefits = printed_benefits()
    combat, table, mid = fight(tmp_path, [], extra_actions=actions(benefits))

    act(table, mid, f"Pick {benefits[1]}")
    act(table, mid, "Ignite Mantle")
    actor = reload(combat, mid).state.actors[LEFT]
    mantle = states(actor, "digestive_mantle")
    assert len(mantle) == 1
    assert mantle[0].data["payload"] == {"menu_id": MENU, "pick": benefits[1]}
    assert states(actor, "thick_hide_granted")
    assert not states(actor, "beast_strength_granted")

    # Choosing again replaces the payload: one state, the new pick, never a stack.
    act(table, mid, f"Pick {benefits[0]}")
    act(table, mid, "Ignite Mantle")
    actor = reload(combat, mid).state.actors[LEFT]
    mantle = states(actor, "digestive_mantle")
    assert len(mantle) == 1
    assert mantle[0].data["payload"] == {"menu_id": MENU, "pick": benefits[0]}
    assert states(actor, "beast_strength_granted")


def test_a_different_option_replaces_the_state_never_stacks(tmp_path):
    benefits = printed_benefits()
    combat, table, mid = fight(tmp_path, [], extra_actions=actions(benefits))

    act(table, mid, f"Pick {benefits[0]}")
    act(table, mid, "Ignite Mantle")
    act(table, mid, f"Pick {benefits[1]}")
    act(table, mid, "Ignite Mantle Again")
    actor = reload(combat, mid).state.actors[LEFT]
    mantle = states(actor, "digestive_mantle")
    assert len(mantle) == 1
    assert mantle[0].data["payload"] == {"menu_id": MENU, "pick": benefits[1]}
    assert states(actor, "thick_hide_granted")


def test_state_without_payload_is_unchanged(tmp_path):
    combat, table, mid = fight(tmp_path, [], extra_actions=actions(printed_benefits()))
    act(table, mid, "Plain State")
    actor = reload(combat, mid).state.actors[LEFT]
    plain = states(actor, "plain_state")
    assert len(plain) == 1
    assert "payload" not in plain[0].data
    assert states(actor, "plain_granted")
