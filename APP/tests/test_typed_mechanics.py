"""Typed combat mechanics: the parser's reads and the text-fingerprint rules for model typing."""

import importlib.util
from pathlib import Path

import pytest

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


def _builder():
    path = Path(__file__).resolve().parents[1] / "tools/build_typed_mechanics_authority.py"
    spec = importlib.util.spec_from_file_location("typed_builder", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module



@pytest.mark.parametrize("chapter_title", ["Way of Unmaking"])
def test_option_sources_scope_shared_headings_to_the_mapped_book(tmp_path, monkeypatch, chapter_title):
    """Duplicate titles in other books must not override the selector's source."""
    from hashlib import sha256
    import json
    from non_aspect_authority import subpath_excerpts

    builder = _builder()
    target = tmp_path / "combat/rules/option_text_sources.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps({
        "choice_a": {"record": "ability.a", "rel_path": "a.md", "heading": "Overdraw"},
        "choice_b": {"record": "printed_option:b", "rel_path": "b.md", "heading": "Overdraw"},
    }))
    root = tmp_path / "authority/bible"
    root.mkdir(parents=True)
    pins = []
    for file, chapter, rule in (("a.md", "Disease", "First."), ("b.md", chapter_title, "Second.")):
        data = f"# {chapter}\n### Overdraw\n{rule}\n".encode()
        (root / file).write_bytes(data)
        pins.append(f"{sha256(data).hexdigest()}  {file}")
    (root / "PIN.txt").write_text("\n".join(["Fixture", *pins]))
    monkeypatch.setattr(builder, "APP", tmp_path)
    monkeypatch.setattr(subpath_excerpts, "APP", tmp_path)
    monkeypatch.setattr(builder, "sources", lambda: [{"id": "ability.a", "text": "Old."}, {"id": "ability.c", "text": "Unrelated."}])
    assert builder.bible_rules_texts() == {
        "ability.a": "### Overdraw\nFirst.", "printed_option:b": "### Overdraw\nSecond.", "ability.c": "Unrelated.",
    }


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
