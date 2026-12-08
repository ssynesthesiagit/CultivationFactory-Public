"""TABIKSEATS1: each machine's game reads model seats from its own data root, with no per-machine setting."""
import json

from agent_seats.providers import ProviderRegistry


def _write(root, pid):
    (root / "seat_providers.json").write_text(json.dumps(
        {"providers": [{"id": pid, "kind": "cli", "command": ["codex", "exec", "-"], "timeout_s": 5}]}))


def test_the_game_reads_seats_from_its_data_root(tmp_path, monkeypatch):
    monkeypatch.delenv("FACTORY_SEAT_PROVIDERS", raising=False)
    _write(tmp_path, "sol")
    seats = ProviderRegistry(data_dir=tmp_path).load()
    assert seats["sol"]["command"] == ["codex", "exec", "-"]  # a named command stays a PATH lookup on this machine


def test_a_data_root_without_seats_has_none(tmp_path, monkeypatch):
    monkeypatch.delenv("FACTORY_SEAT_PROVIDERS", raising=False)
    assert ProviderRegistry(data_dir=tmp_path).load() == {}


def test_the_env_path_still_overrides_for_tests(tmp_path, monkeypatch):
    other = tmp_path / "other"; other.mkdir()
    _write(tmp_path, "root"); _write(other, "override")
    monkeypatch.setenv("FACTORY_SEAT_PROVIDERS", str(other / "seat_providers.json"))
    assert list(ProviderRegistry(data_dir=tmp_path).load()) == ["override"]
