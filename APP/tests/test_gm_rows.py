"""GMTYPE1 round 2: the one gm row retyped to its pinned-Bible clause.

Heaven-Piercing Nail's movement-denial option was a sealed-text GM note
(\"cannot maintain one ... technique of the GM's choice\"). The pinned Bible
(46_metal.md, Heaven-Piercing Nail) prints the clause instead: \"awktpm to
the tyaoaa (Rdynmoapyd, Fly Seten 0, logoubwklrooh tmmgfsi vhhav fnifk via
Aawlbg Str odef)\". The row now rides the general ``action_restraint`` form
(Restrained with an Action Strength escape, UNTIL_REMOVED), so it runs at
table level on the printed trigger and not otherwise. Printed text is read
from the pinned Bible line, not rules_text.json.
"""
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.test_r4_integration import P, F, fixture, reach, send, candidate

NAIL = "TAL_METAL_HEAVEN_PIERCING_NAIL"
NAME = "Heaven-Piercing Nail"
PINNED = "Pinned to the ground (Restrained until freed by an Action Strength check)"


def bible_line():
    for line in (ROOT / "authority/bible/02_aspects_of_the_dao/46_metal.md").read_text().splitlines():
        if "Heaven-Piercing Nail" in line and "Str save" in line:
            return line
    raise AssertionError("Heaven-Piercing Nail clause not found in the pinned Bible")


def preference_candidate(table, mid, label):
    name = "Choose Heaven-Piercing Nail: " + label
    return next(o["candidate_id"] for g in table.state(mid)["menu"]["actions"] for o in g["options"]
                if o.get("label", g["label"]) == name)


def drive_nail(tmp_path, foe_score, answer_label, seed):
    combat, table, mid = fixture(tmp_path, [NAIL], foe_ac=1, foe_score=foe_score, seed=seed)
    reach(table, mid, P)
    # Standing choices must not silently answer the player's later save choice.
    assert send(table, mid, preference_candidate(table, mid, "Cannot teleport"))["status"] == "COMMITTED"
    result = send(table, mid, candidate(table, mid, NAME, F))
    assert result["status"] == "REACTION_REQUIRED", result
    prompt = result["reaction"]
    answer = {**prompt["context"], "selection": "USE", "option_ids": [answer_label]}
    assert send(table, mid, candidate(table, mid, NAME, F), [answer])["status"] == "COMMITTED"
    return table, mid


def test_pinned_printed_in_bible_and_applied_on_failed_save(tmp_path):
    line = bible_line()
    assert "pinned to the ground" in line and "Restrained" in line and "freed via Action Str save" in line, line
    table, mid = drive_nail(tmp_path, 14, PINNED, seed="GMTYPE1-PINNED")
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    foe = loaded.engine.state.actors[F]
    held = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.restrained"]
    assert held, foe.conditions
    assert held[0].data.get("action_escape", {}).get("ability") == "str", held[0].data
    assert loaded.mechanical.replay()["status"] == "PASS"
    # UNTIL_REMOVED: still pinned after the user's next turn ends (printed end is the escape check).
    reach(table, mid, F)
    reach(table, mid, P)
    assert send(table, mid, table.state(mid)["menu"]["end_turn"])["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert any(c.condition_id == "condition:typed.restrained"
               for c in loaded.engine.state.actors[F].conditions.values())
    assert loaded.mechanical.replay()["status"] == "PASS"


def test_not_pinned_on_successful_save(tmp_path):
    bible_line()
    table, mid = drive_nail(tmp_path, 500, "Speed reduced by 10 feet", seed="GMTYPE1-NOT-PINNED")
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    foe = loaded.engine.state.actors[F]
    assert not any(c.condition_id == "condition:typed.restrained" for c in foe.conditions.values())
    assert loaded.mechanical.replay()["status"] == "PASS"
