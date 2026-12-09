"""One fight setup reads each rules file once (SETUPA2, plan A2 of the setup-speed plan).

A normal setup used to ask combat/rules/terrain.json, feature_blocks.json (+ feature_blocks.d/*.json), objects.json
and authority/typed_mechanics/rules_text.json thousands of times, re-reading or re-statting the files on every call.
``CombatService.create_factory_match`` now runs inside one ``read_queries.file_snapshot_scope``: each reader checks
its files once for the whole setup, an edit made after the setup is seen by the next read, and under
``sharing_off`` nothing is shared. Synthetic character only (tests/factory_character_support.py SHEET).

A directory is checked by its glob and a file by its stat and its read: ``Path.is_dir()`` and ``Path.glob()`` both
stat a directory themselves, so those stats are not a second check. Negative control:
``test_one_setup_checks_each_rules_file_once`` fails on main, where nothing shares the readers across one setup
(terrain.json is read, and feature_blocks.d globbed, many times in one setup).
"""
import json
import os
import shutil
import zipfile
from collections import Counter
from pathlib import Path
from stat import S_ISDIR

from combat import object_rules, status_text, typed_reactions, zones
from combat.gate5_service import CombatService
from tests.factory_character_support import SHEET

ROOT = Path(__file__).resolve().parents[1]
COUNTS = Counter()


class CountedPath(type(Path())):
    """A path that records how often its file is statted, read or globbed (children keep the class).

    A directory is checked by its glob, a file by its stat and its read: ``Path.is_dir()`` stats the directory and
    ``Path.glob()`` stats it once more inside pathlib, so counting directory stats would count one check twice
    (lead ruling 2026-12-07, SETUPA2R). Stat and read are therefore recorded for files only; glob for both.
    """

    def stat(self, *args, **kwargs):
        result = super().stat(*args, **kwargs)
        if not S_ISDIR(result.st_mode):
            COUNTS["stat", self.name] += 1
        return result

    def read_text(self, *args, **kwargs):
        COUNTS["read", self.name] += 1
        return super().read_text(*args, **kwargs)

    def glob(self, *args, **kwargs):
        COUNTS["glob", self.name] += 1
        return super().glob(*args, **kwargs)


def _count_readers(monkeypatch):
    """Point the four readers at counted paths of the real files, with their file caches cold."""
    COUNTS.clear()
    monkeypatch.setattr(zones, "RULES_PATH", CountedPath(zones.RULES_PATH))
    monkeypatch.setattr(typed_reactions, "RULES_PATH", CountedPath(typed_reactions.RULES_PATH))
    monkeypatch.setattr(typed_reactions, "_CACHE", {})
    monkeypatch.setattr(object_rules, "RULES_PATH", CountedPath(object_rules.RULES_PATH))
    monkeypatch.setattr(object_rules, "_CACHE", {})
    monkeypatch.setattr(status_text, "RULES_TEXT_PATH", CountedPath(status_text.RULES_TEXT_PATH))


def _setup(tmp_path, seed):
    folder = tmp_path / "portable_characters" / "left"
    if not folder.exists():
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(SHEET))
    combat = CombatService(ROOT, tmp_path)
    assert combat.create_factory_match(project_ids=["left"], match_seed=seed)["match_id"]


def test_one_setup_checks_each_rules_file_once(tmp_path, monkeypatch):
    _count_readers(monkeypatch)
    _setup(tmp_path, "SETUPA2-ONCE")
    repeated = {key: count for key, count in COUNTS.items() if count > 1}
    assert not repeated, f"rules files checked more than once in one setup: {repeated}"
    # The setup did ask the feature blocks (and parsed them once, their cache being cold).
    assert COUNTS["glob", "feature_blocks.d"] == 1
    assert COUNTS["read", "feature_blocks.json"] == 1


def test_sharing_off_setup_shares_nothing(tmp_path, monkeypatch):
    from combat.read_queries import sharing_off

    _count_readers(monkeypatch)
    with sharing_off():
        _setup(tmp_path, "SETUPA2-OFF")
    # Without sharing every ask checks the files again: the same setup globs the feature blocks many times.
    assert COUNTS["glob", "feature_blocks.d"] > 1


def _copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return target


def _edit(path, change):
    """Rewrite a JSON file and move its modification time on, so mtime-keyed readers see a new version."""
    before = path.stat().st_mtime_ns
    doc = json.loads(path.read_text(encoding="utf-8"))
    change(doc)
    path.write_text(json.dumps(doc), encoding="utf-8")
    os.utime(path, ns=(before + 10**9, before + 10**9))


def test_rules_edited_after_a_setup_are_read_fresh(tmp_path, monkeypatch):
    rules = tmp_path / "rules"
    terrain = _copy(zones.RULES_PATH, rules / "terrain.json")
    objects = _copy(object_rules.RULES_PATH, rules / "objects.json")
    blocks = _copy(typed_reactions.RULES_PATH, rules / "feature_blocks.json")
    shutil.copytree(typed_reactions.RULES_PATH.parent / "feature_blocks.d", rules / "feature_blocks.d")
    printed = _copy(status_text.RULES_TEXT_PATH, tmp_path / "rules_text.json")
    monkeypatch.setattr(zones, "RULES_PATH", terrain)
    monkeypatch.setattr(object_rules, "RULES_PATH", objects)
    monkeypatch.setattr(typed_reactions, "RULES_PATH", blocks)
    monkeypatch.setattr(status_text, "RULES_TEXT_PATH", printed)
    monkeypatch.setattr(typed_reactions, "_CACHE", {})
    monkeypatch.setattr(object_rules, "_CACHE", {})
    _setup(tmp_path, "SETUPA2-FRESH")

    _edit(terrain, lambda doc: doc.update(zz_fresh_probe=1))
    _edit(objects, lambda doc: doc.update(zz_fresh_probe=1))
    _edit(blocks, lambda doc: doc["features"].update(zz_fresh_probe={"block": "probe"}))
    _edit(printed, lambda doc: doc.update(zz_fresh_probe="Probe text."))
    assert zones.terrain_rules()["zz_fresh_probe"] == 1
    assert object_rules.rules()["zz_fresh_probe"] == 1
    assert "zz_fresh_probe" in typed_reactions.rules()["features"]
    assert status_text.printed_rules()["zz_fresh_probe"] == "Probe text."


def test_scope_shares_until_it_ends_and_never_under_sharing_off(tmp_path, monkeypatch):
    from combat.read_queries import file_snapshot_scope, sharing_off

    path = tmp_path / "terrain.json"
    path.write_text('{"version": 1}', encoding="utf-8")
    monkeypatch.setattr(zones, "RULES_PATH", path)
    with file_snapshot_scope():
        first = zones.terrain_rules()
        path.write_text('{"version": 2}', encoding="utf-8")
        with file_snapshot_scope():  # a nested scope reuses the outer one
            assert zones.terrain_rules() is first
        with sharing_off():
            assert zones.terrain_rules()["version"] == 2
            assert zones.terrain_rules() is not zones.terrain_rules()
            with file_snapshot_scope():  # inert under sharing_off
                assert zones.terrain_rules() is not zones.terrain_rules()
        assert zones.terrain_rules() is first and first["version"] == 1
    assert zones.terrain_rules()["version"] == 2
    assert zones.terrain_rules() is not zones.terrain_rules()  # outside a scope every read is fresh
    with sharing_off(), file_snapshot_scope():
        assert zones.terrain_rules() is not zones.terrain_rules()
