"""DELETE2 startup probes: migrated scratch databases; no GUI or live services."""
import json
import copy
import hashlib
from pathlib import Path

import pytest

from app.api import create_app
from app.core import FoundryError, Settings
from project_store.deletion_queue import ProjectDeletionQueue, hidden_project_ids, project_matches
from project_store.permanent_deletion import PermanentProjectDeletion
from project_store.service import ProjectStore
from character_library_archive import CharacterLibraryArchiveService
from tests.factory_character_support import factory_match
from tests.test_project_permanent_deletion import seed, project_state, insert

ROOT = Path(__file__).resolve().parents[1]
PID = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"
THIRD = "00000000-0000-4000-8000-000000000003"


@pytest.fixture(scope="module")
def persisted_bindings(tmp_path_factory):
    """Real saved MatchLock/Genesis documents, without loading or replaying."""
    from combat.gate3_storage import Gate3Persistence
    session = factory_match(Gate3Persistence(ROOT, tmp_path_factory.mktemp("delete2-bindings")),
                            "DELETE2-BINDINGS", maximum_rounds=2)
    return {name: json.loads((session.store.match_dir / name).read_text())
            for name in ("MatchLock.json", "GenesisState.json")}


def write_bindings(match, persisted_bindings, actor_id="actor:factory." + PID, opponent_id="actor:factory." + OTHER):
    docs = copy.deepcopy(persisted_bindings)
    docs["MatchLock.json"]["match_id"] = "scratch-fight"
    genesis = docs["GenesisState.json"]
    genesis["match_id"] = genesis["state"]["match_id"] = "scratch-fight"
    slots = [(0, actor_id), (1, opponent_id)]
    for slot, new_id in slots:
        old = docs["MatchLock.json"]["actor_ids"][slot]
        docs["MatchLock.json"]["actor_ids"][slot] = new_id
        actor = genesis["state"]["actors"].pop(old)
        actor["entity_id"] = new_id
        genesis["state"]["actors"][new_id] = actor
    for name, doc in docs.items():
        (match / name).write_text(json.dumps(doc))
    return docs


def capture_preserved(db):
    """Independent DELETE1 oracle: capture before the target exists.

    Never consult deletion's ownership walk or ownership path constants.
    """
    with db.connection() as conn:
        rows = {table: [tuple(r) for r in conn.execute(f'SELECT * FROM "{table}"')]
                for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    files = {p.relative_to(db.settings.data_dir).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in db.settings.data_dir.rglob("*") if p.is_file()
             and not p.name.startswith("foundry.sqlite3")}
    return rows, files


def assert_preserved(db, expected):
    rows, files = expected
    with db.connection() as conn:
        for table, before in rows.items():
            after = [tuple(r) for r in conn.execute(f'SELECT * FROM "{table}"')]
            for row in before:
                assert after.count(row) == before.count(row), table
    for relative, digest in files.items():
        assert hashlib.sha256((db.settings.data_dir / relative).read_bytes()).hexdigest() == digest, relative


def request(db, pid=PID):
    return ProjectDeletionQueue(db).request(pid, requested_by="scratch-owner", confirmation=pid)


def failure_reason(db):
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM project_deletion_requests WHERE project_id=?", (PID,)).fetchone()
        assert row["status"] == "failed"
        return row["reason"]


def test_request_undo_hide_is_durable_and_idempotent(fresh_db):
    store = seed(fresh_db, state="completed")
    seed(fresh_db, OTHER, state="saved_draft")
    before = project_state(fresh_db, PID)
    queue = ProjectDeletionQueue(fresh_db)
    with pytest.raises(FoundryError, match="Confirm"):
        queue.request(PID, requested_by="owner", confirmation=OTHER)
    assert request(fresh_db)["queued"]
    assert project_state(fresh_db, PID) == before
    assert hidden_project_ids(fresh_db) == {PID}
    assert [row["project_id"] for row in store.list_projects()] == [OTHER]
    with fresh_db.connection() as conn:
        original = tuple(conn.execute("SELECT * FROM project_deletion_requests").fetchone())
    request(fresh_db)
    with fresh_db.connection() as conn:
        assert tuple(conn.execute("SELECT * FROM project_deletion_requests").fetchone()) == original
    assert queue.hidden_cards()[0]["working_name"] == f"Character {PID}"
    assert ProjectDeletionQueue(fresh_db).undo(PID)["changed"]
    assert not queue.undo(PID)["changed"]
    assert not hidden_project_ids(fresh_db)
    assert {row["project_id"] for row in store.list_projects()} == {PID, OTHER}
    assert not list(fresh_db.settings.data_dir.glob("backups/deleted-characters/*.zip"))


def test_startup_deletes_exact_project_independent_oracle_and_restore(fresh_db):
    seed(fresh_db, OTHER, "saved_draft")
    seed(fresh_db, THIRD, "saved_draft")
    for relative in ("security/test-key", "vendor/test-vendor.bin", "shared-private.bin", "Combat/shared.bin"):
        path = fresh_db.settings.data_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"scratch preservation " + relative.encode())
    preserved = capture_preserved(fresh_db)
    store = seed(fresh_db, state="completed")
    before = project_state(fresh_db, PID)
    request(fresh_db)
    # The real application startup processes before constructing services/cache
    # warmers. Retained projects are saved drafts so startup cleanup is inert.
    app = create_app(settings=fresh_db.settings)
    result = app.state.startup_deletions[0]
    assert result["status"] == "deleted" and result["cleanup_pending"] is None
    assert project_state(fresh_db, PID)[0] == {}
    assert PID in hidden_project_ids(fresh_db)  # retained fights stay hidden
    assert_preserved(fresh_db, preserved)
    store.restore_project_permanently(fresh_db.settings.data_dir / result["backup"])
    assert project_state(fresh_db, PID) == before
    assert PID not in hidden_project_ids(fresh_db)
    assert_preserved(fresh_db, preserved)


def test_midway_failure_restores_and_keeps_failed_card(fresh_db, monkeypatch):
    seed(fresh_db, OTHER, "saved_draft")
    preserved = capture_preserved(fresh_db)
    seed(fresh_db)
    before = project_state(fresh_db, PID)
    request(fresh_db)
    original = PermanentProjectDeletion.delete_rows
    def fail(self, conn, schema, rows):
        original(self, conn, schema, rows)
        raise OSError("scratch injected failure")
    monkeypatch.setattr(PermanentProjectDeletion, "delete_rows", fail)
    queue = ProjectDeletionQueue(fresh_db)
    assert queue.process_at_startup()[0]["status"] == "failed"
    assert project_state(fresh_db, PID) == before
    assert_preserved(fresh_db, preserved)
    assert "scratch" not in failure_reason(fresh_db)
    # Neither ordinary shutdown nor startup cleanup may erase this card.
    store = ProjectStore(fresh_db)
    store.cleanup_temporary_projects(reason="scratch startup")
    assert queue.hidden_cards()[0]["deletion_status"] == "failed"
    assert project_state(fresh_db, PID) == before
    assert not queue.process_at_startup()  # failure is not silently retried
    assert queue.undo(PID)["changed"]


def test_unfinished_run_refused_at_startup_and_shown(fresh_db):
    seed(fresh_db, state="saved_draft", run_status="WAITING_FOR_RESPONSE")
    before = project_state(fresh_db, PID)
    request(fresh_db)
    app = create_app(settings=fresh_db.settings)
    assert app.state.startup_deletions[0]["status"] == "failed"
    assert "Cancel or finish" in failure_reason(fresh_db)
    assert project_state(fresh_db, PID) == before
    assert app.state.project_deletion_queue.hidden_cards()[0]["deletion_reason"]


# A fight saved by an earlier version cannot be finished any more: it must not keep a character for ever.
@pytest.mark.parametrize("saved,complete", [("unfinished", False), ("finished", True), ("earlier version", True)])
def test_only_a_fight_that_can_still_be_finished_blocks_deletion(fresh_db, saved, complete, persisted_bindings):
    seed(fresh_db, state="saved_draft")
    match = fresh_db.settings.data_dir / "Combat/Matches/scratch-fight"
    match.mkdir(parents=True)
    docs = write_bindings(match, persisted_bindings)
    name = "FactoryIntegration.json"
    data = {"factory_match": {"project_ids": [PID]}, "schema": "TianxiaFactoryCombatIntegration.v1",
            "match_id": "scratch-fight",
            "participant_control_modes": {a: "MANUAL" for a in docs["MatchLock.json"]["actor_ids"]}}
    (match / name).write_text(json.dumps(data))
    (match / "Manifest.json").write_text(json.dumps({"status": "COMPLETE" if saved == "finished" else "ACTIVE"}))
    if saved == "earlier version":
        docs["MatchLock.json"]["storage_schema_version"] = "TianxiaCombatMatchStorage.v1"
        (match / "MatchLock.json").write_text(json.dumps(docs["MatchLock.json"]))
    preserved = capture_preserved(fresh_db)
    request(fresh_db)
    queue = ProjectDeletionQueue(fresh_db)
    assert [done["status"] for done in queue.process_at_startup()] == (["deleted"] if complete else [])
    assert [card["deletion_status"] for card in queue.hidden_cards()] == ([] if complete else ["queued"])  # it goes through after the fight
    assert project_matches(fresh_db, {PID})[PID] == [("scratch-fight", complete)]
    for relative, digest in preserved[1].items():
        if relative.startswith("Combat/"):
            assert hashlib.sha256((fresh_db.settings.data_dir / relative).read_bytes()).hexdigest() == digest


def test_hidden_card_api_and_undo_no_duplicate_archive(fresh_db, monkeypatch, persisted_bindings):
    seed(fresh_db, state="saved_draft")
    CharacterLibraryArchiveService(fresh_db).archive(PID)
    app = create_app(settings=fresh_db.settings)
    endpoints = {route.path: route.endpoint for route in app.routes if hasattr(route, "methods")
                 and ("GET" in route.methods or route.path.endswith(("/delete-permanently", "/undo-delete")))}
    monkeypatch.setattr(app.state.combat, "factory_characters", lambda: [{"project_id": PID}, {"project_id": OTHER}])
    from combat.gate3_storage import encode_match_directory_name
    match_name = encode_match_directory_name("scratch-fight")
    match = fresh_db.settings.data_dir / "Combat/Matches" / match_name
    match.mkdir(parents=True)
    write_bindings(match, persisted_bindings)
    (match / "Manifest.json").write_text(json.dumps({"status": "ACTIVE"}))
    monkeypatch.setattr(app.state.combat, "list_matches", lambda: [{"match_id": "scratch-fight"}, {"match_id": "other-fight"}])
    endpoints["/api/character-library/{project_id}/delete-permanently"](PID, {"confirm_project_id": PID})
    assert endpoints["/api/projects"]() == []
    assert endpoints["/api/characters"]() == []
    assert endpoints["/api/character-library"]() == []
    assert endpoints["/api/combat/factory-characters"]() == [{"project_id": OTHER}]
    assert len(endpoints["/api/combat/matches"]()) == 2  # the deletion waits until this fight is finished
    (match / "Manifest.json").write_text(json.dumps({"status": "COMPLETE"}))
    assert endpoints["/api/combat/matches"]() == [{"match_id": "other-fight"}]
    cards = endpoints["/api/character-library/archived"]()
    assert len(cards) == 1 and cards[0]["deletion_status"] == "queued"
    assert endpoints["/api/character-library/{project_id}/undo-delete"](PID)["changed"]
    assert endpoints["/api/character-library/archived"]()[0]["archived_at"]
    assert len(endpoints["/api/combat/matches"]()) == 2
