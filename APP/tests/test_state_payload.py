"""A state carries its chosen payload; if_state applies exactly that choice.

The pick comes from the existing menu / menu_pick machinery (no new menu mechanism):
a Digestive Mantle activation picks one benefit, the Mantle state records it, and an
if_state gated on that payload runs only the chosen benefit. Re-picking replaces the
payload (never stacks); a state with no payload behaves exactly as before.
"""
from pathlib import Path

from tests.auto_worker1_support import LEFT, act, fight, reload

BIBLE = Path(__file__).resolve().parents[1] / "authority/bible/02_aspects_of_the_dao/35_hunger.md"
MENU = "mantle_benefit"


def printed_benefits():
    """The basic Mantle benefit names, read from the printed Digestive Mantle line."""
    text = BIBLE.read_text()
    mantle = [line for line in text.splitlines() if "one basic Mantle benefit" in line]
    assert mantle, "Digestive Mantle prints one basic Mantle benefit"
    names = [name for name in ("Beast Strength", "Thick Hide") if f"**{name}:**" in text]
    assert len(names) == 2
    return names


def actions(benefits):
    """One synthetic activation whose choice is made by the real menu/menu_pick rows."""
    def pick(label):
        return {"effects": [{"type": "menu_pick", "menu": MENU, "option": label}]}

    def gated(label, granted):
        return {"type": "if_state", "names": ["digestive_mantle"],
                "payload": {"menu_id": MENU, "pick": label},
                "effects": [{"type": "state", "name": granted}]}

    return [
        (f"Pick {label}", pick(label)) for label in benefits
    ] + [
        ("Ignite Mantle", {"effects": [
            {"type": "menu", "id": MENU, "name": "Digestive Mantle", "count": 1,
             "label": "Choose one benefit", "options": list(benefits)},
            {"type": "state", "name": "digestive_mantle", "duration": "one_minute"},
            *[gated(label, f"{label.replace(' ', '_').lower()}_granted") for label in benefits],
        ]}),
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


def test_state_without_payload_is_unchanged(tmp_path):
    combat, table, mid = fight(tmp_path, [], extra_actions=actions(printed_benefits()))
    act(table, mid, "Plain State")
    actor = reload(combat, mid).state.actors[LEFT]
    plain = states(actor, "plain_state")
    assert len(plain) == 1
    assert "payload" not in plain[0].data
    assert states(actor, "plain_granted")
