"""Hunt 5's portable-sheet fixture: player decisions during another actor's action."""

import json
import zipfile

import pytest

from combat.factory_compiler import compile_character
from combat.gate4_adapters import ManualControllerAdapter
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.test_carry import KIT
from tests.persistence_support import replays

PLAYER = FACTORY_ACTOR_PREFIX + "h5-player"
FOE = FACTORY_ACTOR_PREFIX + "h5-foe"


def fixture(tmp_path, mechanic, *, melee_attack=False):
    documents = [sheet([mechanic], cl=15, kit={"starting_kit": KIT}),
                 sheet([], cl=15, kit={"starting_kit": KIT})]
    for pid, document in zip(("h5-player", "h5-foe"), documents):
        folder = tmp_path / "portable_characters" / pid
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(document))
    bundles = [compile_character(documents[0], actor_id=PLAYER, reaction_plan={"ask": True}),
               compile_character(documents[1], actor_id=FOE)]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    arena = combat.factory_arena("battlefield:factory_pillar_arena", include_retired=True)
    mid = combat._finish_factory_match(
        bundles, [PLAYER, FOE], {PLAYER: "team:factory", FOE: "team:opponents"},
        {PLAYER: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}, arena, [PLAYER], [FOE],
        control_modes={PLAYER: "MANUAL", FOE: "MANUAL"}, match_seed="H5-CHOICES",
        display_name="Off-turn choices", maximum_rounds=10)["match_id"]

    def act(cid, answers=()):
        menu = table.state(mid)["menu"]
        return table.act(mid, cid, menu["decision_id"], menu["state_version"], 0, list(answers))

    menu = table.state(mid)["menu"]
    if menu["actor_id"] == FOE:
        assert act(menu["end_turn"])["status"] == "COMMITTED"
    assert act(table.state(mid)["menu"]["end_turn"])["status"] == "COMMITTED"
    menu = table.state(mid)["menu"]
    assert menu["actor_id"] == FOE
    if melee_attack:
        # Only a caller whose mechanic answers a melee attack roll asks for
        # this pick (Flowing Response, asked at ATTACK_DECLARED): a ranged or
        # thrown pick asks nothing, so select the melee weapon candidate from
        # the engine, cross-checked against the menu. Same filter as
        # tests/test_reaction_ask_binding.py's foe attack. Every other caller
        # keeps the original first-damage pick below, which is the foe action
        # the event-cursor and seat tests were written and green against.
        engine = combat._load_session(mid).engine
        melee = {c.candidate_id for c in engine.legal_candidates()
                 if c.actor_id == FOE and ".weapon." in c.source_definition_id
                 and (engine.action_catalog[c.source_definition_id].range_ft or 5) <= 5
                 and PLAYER in (c.target_ids or ())}
        cid = next((o["candidate_id"] for g in menu["actions"] for o in g["options"]
                    if o["candidate_id"] in melee), None)
        assert cid is not None, "fixture foe has no melee weapon attack on the player"
    else:
        cid = next(o["candidate_id"] for g in menu["actions"] for o in g["options"]
                   if PLAYER in o.get("target_ids", []) and (o.get("expected_damage") or 0) > 0)
    real = combat.controller

    class AttackController:
        def choose_primary_action(self, context):
            return ManualControllerAdapter(lambda _context: (cid, ())).choose_primary_action(context)

        def __getattr__(self, name):
            return getattr(real, name)

    combat.controller = AttackController()
    return combat, table, mid, cid, act


@pytest.mark.parametrize("mechanic", ["AIR_BASE_GATHER_CURRENT"])
@pytest.mark.parametrize("auto_turn", [False, True])
def test_ai_owned_choices_remain_automatic(tmp_path, mechanic, auto_turn):
    combat, table, mid, cid, act = fixture(tmp_path, mechanic)
    combat.set_controller_mode(mid, actor_id=PLAYER, controller_mode="LOCAL_AUTO")
    if auto_turn:
        combat.set_controller_mode(mid, actor_id=FOE, controller_mode="LOCAL_AUTO")
    result = table.auto_step(mid, 0) if auto_turn else act(cid)
    assert result["status"] == "COMMITTED"
    assert replays(combat._load_session(mid))
