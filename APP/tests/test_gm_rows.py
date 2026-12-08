"""GMTYPE1 round 2: the one gm row retyped to its pinned-Bible clause.

Heaven-Piercing Nail's movement-denial option was a sealed-text GM note
("cannot maintain one ... technique of the GM's choice"). The pinned Bible
(46_metal.md, Heaven-Piercing Nail) prints the clause instead: "pinned to
the ground (Restrained, Fly Speed 0, teleportation blocked until freed via
Action Str save)". The row is Restrained + cannot_teleport (both UNTIL_REMOVED) plus an
``escape_option`` of kind save (Str), so it runs at table level on the
printed trigger and not otherwise. Printed text is read
from the pinned Bible line, not rules_text.json.
"""
from combat.flight import profile
from combat.gate5_service import CombatService
from combat.typed_executor import condition_rules
from tests.h1_support import ROOT
from tests.test_r4_integration import P, F, fixture, reach, send, candidate

NAIL = "TAL_METAL_HEAVEN_PIERCING_NAIL"
NAME = "Heaven-Piercing Nail"
PINNED = "Ptlabc to the kslbum (Rbidnlfmpg, Fly Sprci 0, ycsohtkgbnmnb ocvarhb ebubu hlbgs by a Spghdbli myfi)"


def bible_line():
    for line in (ROOT / "authority/bible/02_aspects_of_the_dao/46_metal.md").read_text().splitlines():
        if "Heaven-Piercing Nail" in line and "Str save" in line:
            return line
    raise AssertionError("Heaven-Piercing Nail clause not found in the pinned Bible")


def preference_candidate(table, mid, label):
    name = "Choose Heaven-Piercing Nail: " + label
    return next(o["candidate_id"] for g in table.state(mid)["menu"]["actions"] for o in g["options"]
                if o.get("label", g["label"]) == name)


def fly_configure(bundles):
    # The foe must really fly before the pin, or "Fly Speed 0" is never tested (its Speed is 0 either way).
    bundles[1]["actor_template"].update(fly_speed_ft=30)


def drive_nail(tmp_path, foe_score, answer_label, seed, *, flying=False, before=None):
    combat, table, mid = fixture(tmp_path, [NAIL], foe_ac=1, foe_score=foe_score, seed=seed,
                                 configure=fly_configure if flying else None)
    reach(table, mid, P)
    if before is not None:
        before(combat._load_session(mid))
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
    flight = {}

    def record_fly_speed(loaded):
        flight["speed"] = profile(loaded.engine, loaded.engine.state.actors[F]).speed_ft

    table, mid = drive_nail(tmp_path, 14, PINNED, seed="GMTYPE1-PINNED", flying=True, before=record_fly_speed)
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    foe = loaded.engine.state.actors[F]
    assert flight["speed"] > 0, "the foe must have Fly Speed before the pin, or Fly Speed 0 proves nothing"
    held = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.restrained"]
    assert held, foe.conditions
    # The Bible's escape is a Str SAVE ("freed via Action Str save"), so it rides the general escape_option kind save.
    option = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.escape_option"]
    assert option and option[0].data["kind"] == "save" and option[0].data["abilities"] == ["STR"], foe.conditions
    assert "action_escape" not in held[0].data, held[0].data
    assert profile(loaded.engine, foe).speed_ft == 0, "Bible: Fly Speed 0 while pinned"
    assert any(r.get("no_teleport") for r in condition_rules(foe)), "Bible: teleportation blocked while pinned"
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
