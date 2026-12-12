"""A failed lock entry releases the OS lock; a deleted fight's writes are not found."""
from pathlib import Path

import pytest

from agent_seats.runner import SeatRunner
from combat import gate3_storage
from combat.diagnostics import CombatGate1Error
from combat.gate5_service import CombatService, CombatServiceError
from combat.tabletop import TabletopError
from combat.tabletop_service import TabletopService

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("failure", ["stale_diagnostic"])
def test_failed_writer_lock_entry_does_not_keep_the_match_locked(tmp_path, monkeypatch, failure):
    # The lock metadata write itself carries no fsync (PERFG3: it only
    # diagnoses a stale lock file, the OS flock is the authority), so the
    # remaining entry-failure mode is the stale-lock diagnostic write.
    path = tmp_path / "match" / ".writer.lock"
    path.parent.mkdir()
    if failure == "stale_diagnostic":
        path.write_text('{"pid":123,"match_id":"match:retry"}\n', encoding="utf-8")
    retained = gate3_storage.LocalMatchWriterLock(path, "match:retry", diagnostic_dir=path.parent / "Diagnostics")

    def io_failure(*args, **kwargs):
        raise OSError("injected lock metadata I/O failure")

    with monkeypatch.context() as patch:
        patch.setattr(gate3_storage, "atomic_write_bytes", io_failure)
        with pytest.raises(OSError, match="injected lock metadata I/O failure") as caught:
            with retained:
                pytest.fail("entry must not succeed when lock metadata cannot be saved")

    # Keep both the failed context and its traceback alive. Release must be
    # deterministic, not depend on garbage collection of an exception object.
    assert caught.value.__traceback__ is not None
    try:
        with gate3_storage.LocalMatchWriterLock(path, "match:retry"):
            assert path.is_file()
        assert retained._handle is None
        assert path.read_bytes() == b""
    finally:
        if retained._handle is not None:
            retained.__exit__(None, None, None)


def test_delete_respects_writer_and_retained_store(tmp_path):
    combat = CombatService(ROOT, tmp_path)
    session = combat.persistence.create_match(match_seed="DELETE-OWNERSHIP-PROBE", maximum_rounds=3)
    combat._read_metadata(session.match_id, session)
    table = TabletopService(combat, tmp_path)
    seats = SeatRunner.__new__(SeatRunner)
    seats.table = table

    with session.store.writer_lock():
        with pytest.raises(TabletopError) as error:
            table.delete_match(session.match_id)
        assert error.value.code == "TABLETOP_BUSY"
        assert session.store.match_dir.is_dir()
        assert session.store.genesis_path.is_file()
        assert session.store.match_lock_path.is_file()
        with pytest.raises(CombatGate1Error) as metadata_error:
            combat._write_metadata(session.match_id, {"match_id": session.match_id})
        assert metadata_error.value.diagnostic.code == "MATCH_STORAGE_LOCKED"
        with pytest.raises(CombatGate1Error) as seat_error:
            seats._write_playback(session.match_id, True)
        assert seat_error.value.diagnostic.code == "MATCH_STORAGE_LOCKED"

    table.delete_match(session.match_id)
    assert not session.store.match_dir.exists()
    with pytest.raises(FileNotFoundError):
        with session.store.writer_lock():
            pass
    with pytest.raises(FileNotFoundError):
        with session.mechanical.command_boundary():
            pass
    with pytest.raises(FileNotFoundError):
        session.mechanical.export()
    with pytest.raises(FileNotFoundError):
        seats._write_playback(session.match_id, True)
    assert not session.store.match_dir.exists()

    with pytest.raises(CombatServiceError) as error:
        combat._read_metadata(session.match_id, session)
    assert error.value.diagnostic.code == "COMBAT_MATCH_NOT_FOUND"
    with pytest.raises(CombatServiceError) as error:
        combat._write_metadata(session.match_id, {"match_id": session.match_id})
    assert error.value.diagnostic.code == "COMBAT_MATCH_NOT_FOUND"
    assert not session.store.match_dir.exists()


def test_table_and_seat_writes_after_delete_are_not_found_and_leave_no_folder(tmp_path):
    # A table action or seat pause after delete must not re-create the folder through its lock file.
    combat = CombatService(ROOT, tmp_path)
    session = combat.persistence.create_match(match_seed="DELETE-TABLE-PROBE", maximum_rounds=3)
    table = TabletopService(combat, tmp_path)
    seats = SeatRunner.__new__(SeatRunner)
    seats.table = table
    table.delete_match(session.match_id)
    assert not session.store.match_dir.exists()

    with pytest.raises(TabletopError) as act_error:
        table.act(session.match_id, "candidate", "decision", 1, 0)
    assert act_error.value.code == "TABLETOP_MATCH_NOT_FOUND"
    with pytest.raises(TabletopError) as cancel_error:
        table.cancel_placement(session.match_id, "candidate", "decision", 1)
    assert cancel_error.value.code == "TABLETOP_MATCH_NOT_FOUND"
    with pytest.raises(TabletopError) as pause_error:
        seats.set_paused(session.match_id, True)
    assert pause_error.value.code == "TABLETOP_MATCH_NOT_FOUND"
    assert not session.store.match_dir.exists()
