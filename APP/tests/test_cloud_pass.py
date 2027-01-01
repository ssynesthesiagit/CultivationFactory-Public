from combat import falling, objects, zones
from combat.gate2_runtime_models import Position
from tests.foundation_fight import Fight


def test_breaking_a_pier_drops_the_whole_span():
    f = Fight([])
    objects._place(f.e, [dict(id=1, kind="bridge_pier", x=1, y=1, width_cells=3, length_cells=2, height_ft=15)])
    pier = f.e.state.objects["object:map.1"]
    assert (pier.ac, pier.current_hp) == (17, 200)
    f.me.position = Position(x=3, y=2, z=3)
    assert falling.supported(f.e, f.me)
    hp = f.me.current_hp
    objects.deal(f.e, f.foe, pier, [(200, "FORCE")], "system:combat.effect")
    assert f.me.position.z == 0 and f.me.current_hp < hp
    zones.sync_walls(f.e)
    assert not f.e.grid.roof_surfaces and not f.e.grid.wall_traversal_cost
    assert all(f.e.grid.base_movement_cost[x, y] == 2 for x in range(1, 4) for y in (1, 2))


def test_the_painting_starts_before_unfolding_and_is_kept(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from combat import portraits
    from combat.tabletop_service import TabletopService
    import io
    from PIL import Image

    table = TabletopService(None, tmp_path)
    pending = []
    monkeypatch.setattr(portraits, "paint_scene", lambda words, people, done, **size: pending.append((words, size, done)))
    actor = SimpleNamespace(entity_id="actor:guest", display_name="Blue silk", action_ids=["gift"], conditions={})
    effect = {"rule": {"dao_image": {"material": "Mirror panes", "aspects": ["metal"], "path": "stamina",
                                     "surround": "Paper cranes", "sign": "Frosted brows."}}}
    action = SimpleNamespace(parameters={"typed": {"numbers": {"cl": 31, "save_dc": 20}, "effects": [effect]}})
    engine = SimpleNamespace(action_catalog={"gift": action}, state=SimpleNamespace(zones={}))
    row = {"weapon_copies": []}
    table._dao_picture("fight", engine, actor, row)
    table._dao_picture("fight", engine, actor, row)
    assert len(pending) == 2 and "dao_picture" not in row
    words, size, done = pending[0]
    assert all(word in words for word in ("Mirror panes", "looks over mountains", "Blue silk"))
    assert size["width"] > size["height"]
    raw = io.BytesIO()
    sample = Image.new("RGB", (320, 256), "white")
    sample.paste("silver", (80, 64, 240, 192))
    sample.paste("black", (100, 80, 220, 176))  # Dark armour enclosed by a silver rim.
    sample.paste("white", (110, 100, 142, 150))  # Enclosed sky between two swirls.
    sample.save(raw, "PNG")
    done(raw.getvalue())
    words, board_size, spirit = pending[1]
    assert size["seed"] == board_size["seed"]
    assert all("Blue silk" in words and "Paper cranes" in words and "Frosted brows" in words
               and "fighting stance" in words for words, _, _ in pending)
    assert "Mirror panes" in words and "solid white" in board_size["land"] and "foreground" not in words
    spirit(raw.getvalue())
    table._dao_picture("next", engine, actor, row)
    assert len(pending) == 2 and row["dao_spirit"] != row["dao_picture"]
    spirit = Image.open(next(table._picture_store().root.glob("*-spirit.png")))
    assert spirit.getpixel((0, 0))[3] == 0 and spirit.getpixel((200, 160))[3] == 255
    assert spirit.getpixel((166, 157))[3] == 0
    engine.action_catalog["weapon"] = SimpleNamespace(display_name="Long saber attack")
    table._dao_picture("next", engine, actor, {"weapon_copies": ["weapon"]})
    assert len(pending) == 4 and "Long saber" in pending[-1][0] and pending[-1][1]["seed"] == size["seed"]


def test_a_saved_breach_still_has_rubble_and_no_wall(tmp_path, monkeypatch):
    from tests import test_son198_object_catalog_engine as yard

    monkeypatch.setattr(yard, "OBJECTS", [dict(id=1, kind="rampart", x=8, y=4, hp=1,
                                               width_cells=3, length_cells=1, height_ft=15)])
    service, _, match = yard.start_fight(tmp_path)
    session = service._load_session(match)
    engine = session.engine
    assert engine.grid.roof_geometry.roof_at(10, 4)
    yard.destroy_object(engine, session, "object:map.1")
    restored = yard.CombatService(yard.ROOT, tmp_path)._load_session(match).engine
    assert restored.state.objects["object:map.1"].destroyed
    assert not restored.grid.roof_geometry.roof_at(10, 4)
    assert (10, 4) not in restored.grid.blocked
    assert restored.grid.base_movement_cost[10, 4] == 2
