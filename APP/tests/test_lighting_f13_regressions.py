"""Every batch-z failure must remain covered when compiler reference prose is absent."""
import json

import pytest

from combat import factory_compiler, lighting, senses, status_text, zones
from tests.lighting_darkness_support import synthetic_darkness_rules, use_printed_rules_file
from tests.lighting_support import ALLY, FOE, OWNER, ambient_light, fight, light, map_document
from tests.test_lighting_senses import (
    test_worked_example_e11_pure_darkness_clips_every_sense as check_pure_darkness,
)
from tests.worker2_support import candidate, reload, settle

NIGHT = ambient_light("night")
DARKVISION = [{"sense": "darkvision", "range_ft": 60}]


def darkness(tmp_path, **kwargs):
    document = map_document(20, 14, ambient=NIGHT, lights=[light(8, 6)])
    combat, table, mid = fight(tmp_path, document, senses=[], ally_senses=DARKVISION,
                               talents=["DARK_BASE_DARKNESS"],
                               positions={OWNER: {"x": 6, "y": 6}, ALLY: {"x": 17, "y": 6}, FOE: {"x": 2, "y": 2}},
                               **kwargs)
    settle(table, mid, candidate(combat, mid, "Darkness", at=(8, 6)).candidate_id)
    engine = reload(tmp_path, mid)
    return engine, engine.state.actors[OWNER], engine.state.actors[ALLY]


def check_torch(tmp_path):
    engine, owner, ally = darkness(tmp_path)
    torch = lighting._position_of((8, 6))
    assert lighting.base(engine, 8, 6) == lighting.BRIGHT          # the model paints the light
    assert lighting.seen_level(engine, owner, torch) == lighting.DARK   # the area resolves it for a viewer without Darkvision
    assert lighting.seen_level(engine, ally, torch) == lighting.DIM     # Darkvision raises the capped level one step
    assert len(zones.heavy_zones(engine)) == 1


def check_cap(tmp_path):
    engine, owner, ally = darkness(tmp_path)
    assert lighting.seen_level(engine, owner, lighting._position_of((6, 6))) == lighting.DARK
    assert lighting.seen_level(engine, ally, lighting._position_of((17, 6))) == lighting.DIM
    assert zones.dark_cell(engine, owner, senses.cell_probe(lighting._position_of((8, 6)))) is True
    assert zones.dark_cell(engine, owner, senses.cell_probe(lighting._position_of((2, 12)))) is False


def check_suppression(tmp_path, monkeypatch):
    engine, owner, ally = darkness(tmp_path)
    torch = lighting._position_of((8, 6))
    assert lighting.seen_level(engine, owner, torch) == lighting.DARK
    assert lighting.seen_level(engine, ally, torch) == lighting.DIM

    # A printed suppression: this viewer, and no one else, sees through the area. The deleted
    # darkness_lifted hook fed exactly this per-viewer answer into zones.dark_cell, the surviving seam.
    original = zones.dark_cell
    def suppressed(engine_, viewer, seen):
        if getattr(viewer, "entity_id", None) == OWNER:
            return False
        return original(engine_, viewer, seen)
    monkeypatch.setattr(zones, "dark_cell", suppressed)
    assert lighting.seen_level(engine, owner, torch) == lighting.BRIGHT
    assert lighting.seen_level(engine, ally, torch) == lighting.DIM


@pytest.mark.parametrize("check", [check_pure_darkness, check_torch, check_cap, check_suppression],
                         ids=["pure-darkness", "torch-cap", "occupied-square-cap", "printed-suppression"])
def test_lighting_darkness_survives_redacted_reference_inputs(tmp_path, monkeypatch, check):
    # Force the public-export failure even when running against owner reference
    # files. Retain all mechanical data: only reference text is replaced.
    authority = json.loads(factory_compiler.TYPED_AUTHORITY.read_text())
    authority["mechanics"]["DARK_BASE_DARKNESS"]["description"] = ["Redacted description."]
    authority["mechanics"]["DARK_BASE_DARKNESS"]["riders"] = []
    path = tmp_path / "redacted-lighting-authority.json"
    path.write_text(json.dumps(authority))
    rules = {**factory_compiler._rules_text(),
             "TAL_DARK_PURE_DARKNESS": "### Redacted talent\nRedacted description.",
             "TAL_DARK_PITCH_BLACK": "### Redacted talent\nRedacted description."}
    monkeypatch.setattr(factory_compiler, "TYPED_AUTHORITY", path)
    use_printed_rules_file(tmp_path, monkeypatch, rules, "redacted-rules.json")

    with synthetic_darkness_rules(tmp_path, monkeypatch):
        if check is check_suppression:
            check(tmp_path, monkeypatch)
        else:
            check(tmp_path)

    assert factory_compiler.TYPED_AUTHORITY == path
    assert status_text.printed_rules() == rules
    assert factory_compiler._rules_text() == rules
