"""A composed action prepares through the same draft check as commit, and saves nothing."""
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from combat.ext import blossom
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop import TabletopError
from combat.tabletop_service import TabletopService
from combat.typed_reactions import rules
from tests.h1_support import ROOT, sheet
from tests.hunt12_support import ME, FOE


@pytest.fixture
def footwork_registration(monkeypatch):
    """Exercise the real Footwork hooks without an optional rules-data file."""
    monkeypatch.setitem(rules()["features"], "TAL_FENCING_FOOTWORK",
                        {"block": "needle", "kind": "footwork"})


@pytest.fixture
def composed_choice(tmp_path, monkeypatch, footwork_registration):
    monkeypatch.setenv("CF_EMBED_MENU", "0")
    documents = [
        sheet(["TAL_FLOWERS_CULTIVATE_BLOSSOM", blossom.SEED, blossom.GARDEN, blossom.THORN],
              cl=18, primary="Stamina", score=18),
        sheet(["TAL_FENCING_FOOTWORK"], cl=18, primary="Stamina"),
    ]
    bundles = [compile_character(doc, actor_id=who, reaction_plan={"ask": True})
               for doc, who in zip(documents, [ME, FOE])]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, [ME, FOE], {ME: "team:factory", FOE: "team:opponents"},
        {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], [ME], [FOE],
        control_modes={ME: "MANUAL", FOE: "MANUAL"}, match_seed="ESC-COMPOSED-CHOICE",
        display_name="Composed choice regression", maximum_rounds=10)["match_id"]
    menu = table.state(mid)["menu"]
    if menu["actor_id"] != ME:
        assert table.act(mid, menu["end_turn"], menu["decision_id"], menu["state_version"], 0)["status"] == "COMMITTED"
        menu = table.state(mid)["menu"]
    sources = []
    for suffix in ("blossom.seed.poison", "blossom.pick.seed", "blossom.garden.off"):
        matches = [row["source"] for row in menu["composition"].values() if row["source"].endswith(suffix)]
        assert matches, f"Missing draft setting {suffix}: {menu['composition']}"
        sources.append(matches[0])
    # Drafted settings can change legality; select the owned sheet activation.
    source = next(source for source in combat._load_session(mid).engine.action_catalog
                  if source.endswith("blossom.cultivate_bloom"))
    payload = dict(actor_id=ME, decision_id=menu["decision_id"], state_version=menu["state_version"],
                   sources=sources, source_definition_id=source, request_id="cancel-composed-choice")
    options = [o for g in table.preview_composition(mid, payload)["menu"]["actions"] for o in g["options"]]
    # Cultivate Blossom is a CELL action: the occupant is resolved during
    # execution, not recorded in candidate.target_ids.
    chosen = next((o for o in options if (o.get("destination") or {}).get("x") == 4
                   and (o.get("destination") or {}).get("y") == 6), None)
    assert chosen is not None, "The composed menu must offer the enemy's square"
    return combat, table, mid, payload, chosen


@pytest.fixture
def drafted(composed_choice):  # noqa: F811
    combat, table, mid, payload, _ = composed_choice
    options = [o for g in table.preview_composition(mid, payload)["menu"]["actions"] for o in g["options"]]
    position = combat._load_session(mid).engine.state.actors[ME].position
    chosen = next(o for o in options if (o.get("destination") or {}).get("x") == position.x
                  and (o.get("destination") or {}).get("y") == position.y)
    return combat, table, mid, payload, chosen


def test_prepare_accepts_the_live_composed_candidate_and_journals_nothing(drafted):
    combat, table, mid, payload, chosen = drafted
    path = combat._load_session(mid).store.journal_path
    before = path.read_bytes()
    assert table.prepare_composition(mid, payload, chosen["candidate_id"], None) == {"status": "PREPARED"}
    assert path.read_bytes() == before, "preparation must not journal settings or an action"


def test_prepare_refuses_an_unknown_target_or_stale_draft_and_saves_nothing(drafted):
    combat, table, mid, payload, chosen = drafted
    path = combat._load_session(mid).store.journal_path
    before = path.read_bytes()
    with pytest.raises(TabletopError) as unknown:
        table.prepare_composition(mid, payload, "candidate:made-up", None)
    assert unknown.value.status_code == 422
    with pytest.raises(TabletopError):
        table.prepare_composition(mid, {**payload, "state_version": payload["state_version"] + 1},
                                  chosen["candidate_id"], None)
    assert path.read_bytes() == before


def test_http_prepare_with_composition_returns_prepared_and_saves_nothing(drafted, tmp_path, monkeypatch):
    from app.api import create_app
    from app.core import Settings
    from tests.h1_support import ROOT
    combat, _table, mid, payload, chosen = drafted
    monkeypatch.setattr(Draft202012Validator, "check_schema", classmethod(lambda cls, schema, format_checker=None: None))
    app = create_app(Settings.from_env(ROOT, tmp_path))
    app.state.agent_seats.background = False
    path = combat._load_session(mid).store.journal_path
    before = path.read_bytes()
    body = {"candidate_id": chosen["candidate_id"], "decision_id": payload["decision_id"],
            "state_version": payload["state_version"], "after": 0, "composition": payload}
    with TestClient(app) as client:
        headers = {"x-foundry-token": client.get("/api/session").json()["token"]}
        reply = client.post(f"/api/tabletop/matches/{mid}/prepare", json=body, headers=headers)
    assert reply.status_code == 200, reply.text
    assert reply.json() == {"status": "PREPARED"}
    assert path.read_bytes() == before, "the HTTP preparation must save nothing"
