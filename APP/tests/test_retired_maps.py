"""SOL213: retirement affects selection, never historical sealed arenas."""
import json
import zipfile

import pytest

from combat.canonical import canonical_sha256
from combat.gate5_service import CombatService, CombatServiceError, DEFAULT_FACTORY_ARENA, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.test_builtin_arenas import ROOT, RETIRED_IDS, CLASSIC
from tests.retired_arena_support import HistoricalArenaWriter
from tests.factory_character_support import SHEET


def _install(userdata, project_id):
    folder = userdata / "portable_characters" / project_id
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "current.zip", "w") as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(SHEET))


def test_retired_maps_cannot_create_new_fights(tmp_path):
    map_id = RETIRED_IDS[0]
    _install(tmp_path, "left")
    _install(tmp_path, "right")
    service = CombatService(ROOT, tmp_path)
    assert map_id not in {row["map_id"] for row in service.tabletop_maps.list()}
    assert "battlefield:map." + map_id not in service.factory_arenas()
    with pytest.raises(CombatServiceError, match="That arena is not available"):
        service.create_factory_match(project_ids=["left"],
            opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"], arena_id="battlefield:map." + map_id)
    assert DEFAULT_FACTORY_ARENA in service.factory_arenas()


def test_retired_classic_arena_rejected_for_new_fight_but_sealed_save_replays(tmp_path):
    arena_id = CLASSIC[0]
    for pid in ("left", "right"):
        _install(tmp_path, pid)
    kwargs = dict(project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"],
                  arena_id=arena_id, match_seed="SOL213b-SEALED-" + arena_id, maximum_rounds=2)
    reader = CombatService(ROOT, tmp_path)
    with pytest.raises(CombatServiceError, match="That arena is not available"):
        reader.create_factory_match(**kwargs)
    writer = HistoricalArenaWriter(ROOT, tmp_path)
    mid = writer.create_factory_match(**kwargs)["match_id"]
    writer.local_step(mid)
    sealed = writer._load_session(mid).engine.battlefield_document
    digest = canonical_sha256(sealed)
    assert "retired" not in sealed
    assert arena_id not in reader.factory_arenas()
    loaded = reader._load_session(mid)
    assert canonical_sha256(loaded.engine.battlefield_document) == digest
    assert loaded.verify()["status"] == reader.replay(mid)["status"] == "PASS"
    table = TabletopService(reader, tmp_path)
    state = table.state(mid)
    assert table.auto_step(mid, state["last_sequence"])["status"] == "COMMITTED"
    reloaded = CombatService(ROOT, tmp_path)
    assert canonical_sha256(reloaded._load_session(mid).engine.battlefield_document) == digest
    assert reloaded._load_session(mid).verify()["status"] == reloaded.replay(mid)["status"] == "PASS"
