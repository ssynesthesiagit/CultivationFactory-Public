"""Typed combat mechanics: the parser's reads and the text-fingerprint rules for model typing."""


from factory_authoring.typed_mechanics import type_mechanic

PALM = """#### Mountain-Moving Palm
Prerequisite: CL 15+
Action Type: Action
Area: 60-foot cone
Cost: Expend Martial Focus
Use Limit: Once per long rest
Release a palm strike of overwhelming physical pressure.
Creatures and unattended objects inside make Strength saving throws.
Failed Save:
take 8d8 Force damage;
move 30 feet away from you;
fall Prone.
Successful Save:
take half damage;
move 10 feet away;
remain standing.
Temporary Barriers take double damage."""


def test_a_bible_title_parenthetical_types_its_action_cost_and_duration():
    """Shadow Mantle's printed "(Bonus Action, Conc 1 min, 3 CP)" is its header: the parser must not
    type it an inferred free passive with no cost or duration."""
    mechanic = type_mechanic(
        "tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_mantle", "Shadow Mantle",
        "- **Shadow Mantle *(Bonus Action, Conc 1 min, 3 CP)*:** Gain +2 AC.",
        kind="talent", aspect_id=None, source={})
    assert mechanic["activation"] == {
        "economy": "bonus_action", "trigger": None, "requirement": None, "source": "printed_action_type"}
    assert mechanic["cost"] == [[{"resource": "cp", "amount": 3, "amount_formula": None}]]
    assert mechanic["duration"] == {"kind": "minutes", "amount": 1, "concentration": True}
