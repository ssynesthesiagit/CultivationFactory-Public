"""Shared tabletop test helpers for APP tests.

``MAP`` is verbatim from the donor test module moved to
reference/addons/tests/ (REFHELPB3); used by test_tabletop_speed.py and
test_sysv2_objects.py. The ``table_fight``/``on_hold``/``answer_action``
helpers and the ``LEFT``/``ALLY``/``RIGHT``/``HOLD``/``PROJECTS`` constants
below are verbatim copies from tests/test_tabletop_hunt6.py, which is slated
for deletion in the ruthless test cut, so no survivor imports that test
module. ``ROOT`` and ``act`` are re-exported here because hunt6 importers
also took them from that module; their homes are tests.h1_support and
tests.lock2_support respectively.
"""
from tests.table_act_support import menu_aim
import json

from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.lock2_support import act

PROJECTS = {"left": "11111111", "ally": "22222222", "right": "33333333"}
LEFT, ALLY, RIGHT = [FACTORY_ACTOR_PREFIX + PROJECTS[name] for name in ("left", "ally", "right")]
HOLD = "system:combat.hold_position"


def table_fight(tmp_path, talents, *, cl=15, kit=None, ask=False, ally_talents=None, kits=None, control_modes=None, starts=None, primary=None, foe_types=(), ally_types=()):
    for name in ("left", "ally", "right"):
        owned = [] if name == "right" else ally_talents if name == "ally" and ally_talents is not None else talents
        document = sheet(owned, cl=cl, kit=(kits or {}).get(name, kit), **({'primary': primary} if primary is not None else {}))
        if name == "right" and foe_types:
            document["identity"]["creature_types"] = list(foe_types)
        if name == "ally" and ally_types:
            document["identity"]["creature_types"] = list(ally_types)
        document["identity"]["display_name"] = name.title()
        sheet_file = tmp_path / "character_sheets" / f"{PROJECTS[name]}.json"
        sheet_file.parent.mkdir(parents=True, exist_ok=True)
        sheet_file.write_text(json.dumps(document))
    from combat.tabletop import ButtonStore
    for name, project in PROJECTS.items():
        ButtonStore(tmp_path / "tabletop_buttons").save_reactions(project, {"all": "ask" if ask and name == "left" else "auto", "each": {}}, [])
    combat = CombatService(ROOT, tmp_path)
    combat.tabletop_maps.save({"display_name": "Hunt6 yard", "width_squares": 12, "height_squares": 8,
                              "walls": [], "starts": starts or {"team1": [[3, 4], [3, 5]], "team2": [[4, 4]]}})
    mid = combat.create_factory_match(project_ids=[PROJECTS["left"], PROJECTS["ally"]], opponent_actor_ids=[RIGHT],
                                     control_modes=control_modes or {a: "MANUAL" for a in (LEFT, ALLY, RIGHT)},
                                     arena_id="battlefield:map.hunt6-yard", match_seed="HUNT6-TABLE")["match_id"]
    table = TabletopService(combat, tmp_path)
    while table.state(mid)["menu"]["actor_id"] != LEFT:
        assert act(table, mid, "end")["status"] == "COMMITTED"
    return combat, table, mid


def on_hold(monkeypatch, callback):
    from combat.gate4_engine import Gate4ControllerEngine
    original = Gate4ControllerEngine._append_event
    def run(engine, event_type, *args, **kwargs):
        result = original(engine, event_type, *args, **kwargs)
        if event_type == "HOLD_POSITION_COMMITTED":
            # Synthetic damage/save inside the accepted action, outside the
            # event hook's recursion guard, with normal transactional pauses.
            callback(engine)
        return result
    monkeypatch.setattr(Gate4ControllerEngine, "_append_event", run)


def answer_action(table, mid, source, pick=None):
    state = table.state(mid)
    menu = state["menu"]
    cid = next(g["options"][0]["candidate_id"] for g in menu["actions"] if source in g["source_definition_id"])
    answers = []
    for _ in range(12):
        result = table.act(mid, cid, menu["decision_id"], menu["state_version"], state["last_sequence"], answers, **menu_aim(menu, cid))
        if result["status"] == "COMMITTED":
            return result
        prompt = result["reaction"]
        answer = {**prompt["context"], "selection": "USE"}
        if prompt.get("choice"):
            answer["option_ids"] = [pick or prompt["choice"]["options"][0]["id"]]
        answers.append(answer)
    raise AssertionError("too many reaction prompts")
MAP = {
    "display_name": "Courtyard", "width_squares": 16, "height_squares": 10,
    "walls": [
        {"shape": "rect", "points": [[6, 2], [8, 5]], "filled": True},
        {"shape": "circle", "points": [[12, 5], [13.2, 5]], "filled": True, "blocks": "sight"},
        {"shape": "line", "points": [[2.5, 8.5], [5.5, 8.5], [6.5, 9.5]]},
    ],
    "starts": {"team1": [[1, 4], [1, 6]], "team2": [[14, 4], [14, 6]]},
}
