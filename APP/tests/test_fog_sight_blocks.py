"""Darkness a fighter can't see through blocks its fog-of-war view like a wall (owner 2026-09-30); the table's
per-fighter blocks follow the fight's own sight rules."""

from combat import zones, senses
from combat.gate2_runtime_models import Position
from tests.h1_support import FOE as H1_FOE
from combat.tabletop_service import TabletopService
from tests.dark_duel_support import ME, _do, _engine


def test_the_enemy_cannot_see_into_tabiks_darkness_but_its_owner_can():
    engine, _bundle = _engine([], foe_at=(12, 1))
    _do(engine, "Darkness", at=(8, 6))
    zone = next(z for z in zones.typed_zones(engine) if z.owner_id == ME)
    cells = {(c.x, c.y) for c in zone.affected_cells}
    assert not zones._inside(engine, engine.state.actors[H1_FOE], zone)
    assert all(not senses.perceives_cell(engine, engine.state.actors[H1_FOE], Position(x=x, y=y))
               for x, y in cells)  # every square of it is dark to the foe outside


def test_no_darkness_no_blocks():
    engine, _bundle = _engine([])
    viewer = engine.state.actors[H1_FOE]
    assert senses.perceives_cell(engine, viewer, viewer.position)
    assert not zones._heavy(engine)


def test_one_sight_ray_is_walked_once_per_pass(monkeypatch):
    # Opening a fight asks for every viewer's sight of every square, and each
    # answer walked the same ground ray twice: once for perceives and again
    # for the lighting check inside it. One pass must walk it once, while an
    # airborne viewer's near-side and surface rays stay distinct questions.
    from combat import lighting
    from combat.read_queries import read_frame

    engine, _bundle = _engine([])
    viewer = engine.state.actors[H1_FOE]
    calls = []
    original = engine.grid.line_of_sight_between_cell_sets

    def counted(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(engine.grid, "line_of_sight_between_cell_sets", counted)
    with read_frame(engine):
        assert senses.perceives(engine, viewer, senses.cell_probe(viewer.position))
        assert lighting.perceivable(engine, viewer, viewer.position)
    assert len(calls) == 1

    calls.clear()
    airborne = viewer.model_copy(update={"position": Position(
        x=viewer.position.x, y=viewer.position.y, z=2)})
    plain = senses.cell_probe(viewer.position)
    near_side = senses.cell_probe(viewer.position)
    near_side.near_side = True
    with read_frame(engine):
        senses.physical_sight(engine, airborne, plain)
        senses.physical_sight(engine, airborne, near_side)
    # The plain surface ray walks segment_clear, not the grid ray counted
    # here; the near-side ray must still walk its own grid ray (1), not
    # reuse the surface ray's memoised answer (0).
    assert len(calls) == 1, "an airborne near-side ray must not reuse the surface ray's answer"


def test_plugin_toggle_labels_find_their_owning_ability_text():
    from combat.tabletop import _toggle_description

    # No ability has a "Crawling Fever: ..." button any more (the Bible's Court has no choice). The label only
    # probes the general rule: a button named for part of an ability's name finds the ability whose name contains it.
    text = _toggle_description("Crawling Fever: any option", {})
    assert text and "Court of the Crawling Fever" in text
    assert "Hidden Strike" in (_toggle_description("Hidden Strike: Sever Awareness", {}) or "")


def test_a_reactions_standing_choice_is_listed_as_a_free_choice_not_an_action():
    from combat.tabletop import auto_buttons

    row = {"source_definition_id": "action:typed.x.flowing_response.step2", "display_name": "Flowing Response: Empty Step",
           "economy": "NONE", "target_kind": "SELF", "costs": [],
           "parameters": {"setting_only": True, "typed": {"effects": [{"type": "flowing_choice"}], "numbers": {}, "riders": []}}}
    button = next(b for b in auto_buttons({"action_catalog": [row]}, {"cultivation_level": 5}) if b["label"] == row["display_name"])
    assert button["group"] == "no_action" and "choice" in button["tags"]
    assert "Flowing Response" in button["description"]
    assert button["description"].endswith("Choosing this option takes no action and costs nothing; it stays selected until you change it.")
