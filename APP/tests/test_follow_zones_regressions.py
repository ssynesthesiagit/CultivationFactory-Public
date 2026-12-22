"""Hunt 82 #1-#2 (lane MMX62): an aura or self-centred area stays with the creature that made it.

Hunt 82 found both defects at the table and this file keeps them fixed at the same level:

  * ``combat/mounts.py`` put the rider (or the mount, or a creature carried along) on a new square and
    emitted the movement, but never reconciled the areas around it. Every other relocation in the app --
    ordinary movement in ``combat/typed_reactions.py``, a throw in ``combat/typed_executor.py``, and the
    plug-ins in ``combat/ext/`` that place a creature -- calls ``combat.zones.on_moved`` afterwards, so
    dismounting left the rider's aura standing on the square the rider had left.

  * ``combat/factory_compiler.py`` decided "moves with you" from narrow printed wording. Gravity Domain,
    Ink Domain and Aura of Unapproachable Elegance each print an area centred on its caster ("30-foot-radius
    aura centered on you", "the area within 5 feet of you") without the word "moves", so their areas were
    sealed into the table not following their owner. Each reviewed row now states the flag its printed text
    implies, and the compiler reads that flag, keeping the wording only as a last resort.

Movement regressions play a real fight through the tabletop, commit, reload from disk and replay.
The two authority/compiler checks separately pin the data that enables following.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from combat import zones
from combat import mounts
from combat.factory_compiler import compile_character
from combat.gate4_adapters import ManualControllerAdapter
from combat.gate5_service import CombatService, CombatServiceError
from combat.tabletop_service import TabletopService
from combat.target_knowledge import can_see, knowledge
from tests import r1i_service_support as rider_support
from tests.h1_support import ROOT
from tests.hunt15_support import LEFT as _H15_LEFT, RIGHT as _H15_RIGHT, act as _h15_act, fight as _h15_fight, reload as _h15_reload, turn as _h15_turn
from tests.hunt19_support import fight, reload
from tests.r1i_service_support import FOE, OWNER, SECOND
from tests.r10_fixup_support import cast_sender, commit, fixed_dice
from tests.test_hidden_targeting import LEFT as _HID_LEFT, RIGHT as _HID_RIGHT, STRIKE, table_fight as _hidden_table_fight, turn as _hidden_turn
from tests.lock2_support import act
from tests.tabletop_support import LEFT as _H6_LEFT, RIGHT as _H6_RIGHT, table_fight as _h6_table_fight
from tests.worker2_support import FOE as _W2_FOE, OWNER as _W2_OWNER, candidate, fixture as _w2_fixture, reload as _w2_reload, sealed_native_attack, settle, turn as _w2_turn

GRAVITY = "tianxia.talent.gravity.gravity_domain"
INK = "tianxia.talent.ink.ink_domain#ink_domain"
ELEGANCE = "tianxia.talent.beauty.aura_of_unapproachable_elegance_jewel_mind_reflection#aura_of_unapproachable_elegance"
RIDER_PACKAGE = "BEASTMASTERY_BASE_RIDER_PACKAGE"
RUN_DOWN = "tianxia.talent.beastmastery.run_down_skirmish_rider"
ASHFALL = "ASH_BASE_ASHFALL"
# A rule on moving more than ten feet through the ground, laid on Ashfall's terrain by the four tests on that mark.
THROUGH = {"who": "hostile", "min_ft": 10, "ability": "CON", "on_fail": [
    {"type": "condition", "condition": "reaction_denied", "applies_to": "target", "expires_on": "START_OF_TARGET_NEXT_TURN"}]}
CRUSHING = "tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts"
REVIEWED = Path(ROOT) / "authority" / "typed_mechanics" / "reviewed_final.d"

# The rider starts on its mount at this square (hunt19_support's regression yard, team1's first start).
START = (4, 4)

# ------------------------------------------------------------------ the mounted table the MMX64 regressions play
# One rider, its Warhorse, and a foe far out of the way.  Positions are the owner's because
# ``r1i_service_support.fixture`` takes them: the geometry is what these tests are about, so
# each one says where it puts the pair and why.
WIDE = {OWNER: {"x": 2, "y": 6}, FOE: {"x": 4, "y": 6}, SECOND: {"x": 17, "y": 12}}
SOUTH = {OWNER: {"x": 2, "y": 6}, FOE: {"x": 4, "y": 4}, SECOND: {"x": 17, "y": 12}}
NORTH = {OWNER: {"x": 2, "y": 11}, FOE: {"x": 4, "y": 11}, SECOND: {"x": 17, "y": 12}}


def mounted(tmp_path, owner_talents, *, positions, foe_talents=(), seed, wide=False):
    """A real fight whose owner rides a Warhorse, played through the tabletop."""
    combat, table, mid, _send, commit = rider_support.fixture(
        tmp_path, list(owner_talents) + [RIDER_PACKAGE], foe_talents=list(foe_talents),
        positions=positions, seed=seed, wide=wide)
    return combat, table, mid, commit


def ten_foot_ground(tmp_path, monkeypatch):
    """Ashfall's ground with the rule THROUGH, in a rules file of the test's own."""
    rules = zones.terrain_rules()
    rules["terrains"]["ash terrain"]["move_through"] = THROUGH
    path = tmp_path / "terrain_rules.json"
    path.write_text(json.dumps(rules), encoding="utf-8")
    monkeypatch.setattr(zones, "RULES_PATH", path)


def turn_to(table, mid, commit, actor_id):
    """Hand the turn round until ``actor_id`` is the one choosing."""
    for _ in range(30):
        if table.state(mid)["menu"]["actor_id"] == actor_id:
            return
        assert commit(table.state(mid)["menu"]["end_turn"])["status"] == "COMMITTED"
    raise AssertionError(f"{actor_id} never got a turn")


def press(table, mid, label, *, target=None, at=None):
    """Choose the printed button, by its own words rather than a hard-coded id."""
    state = table.state(mid)
    menu = state["menu"]
    group = next(g for g in menu["actions"] if g["label"] == label)
    if at is not None and group.get("placement_picker"):
        # Lazy placement: the placeholder carries no square, so bind the map choice to the square.
        return rider_support.place(table, mid, label, at)
    option = next(o for o in group["options"]
                  if (target is None or target in (o.get("target_ids") or []))
                  and (at is None or o.get("destination") == at))
    return table.act(mid, option["candidate_id"], menu["decision_id"], menu["state_version"],
                     state["last_sequence"], [])


def step(table, mid, x, y):
    """Walk the creature whose turn it is to one exact square."""
    state = table.state(mid)
    menu = state["menu"]
    move = next(m for m in menu["moves"] if m["destination"] == {"x": x, "y": y})
    return table.act(mid, move["candidate_id"], menu["decision_id"], menu["state_version"],
                     state["last_sequence"], [])


def pair(engine):
    """The owner and the mount it rides, as ``(rider, mount)`` from a reloaded fight."""
    rider = engine.state.actors[OWNER]
    return rider, mounts.mount_of(engine, rider)


def moments(engine, moment, target):
    """Every passive trigger of one kind that a named creature was the subject of."""
    return [e for e in engine.events if e.event_type == "PASSIVE_TRIGGERED"
            and e.payload.get("moment") == moment and target in (e.target_ids or ())]


def squares(cells):
    """Board squares as a set of plain ``(x, y)``, from tuples or from ``Position`` models alike."""
    return {(getattr(cell, "x", None) if hasattr(cell, "x") else cell[0],
             getattr(cell, "y", None) if hasattr(cell, "y") else cell[1]) for cell in cells}


def _owner(table, combat, mid):
    return combat._load_session(mid).engine.state.actors[table.state(mid)["menu"]["actor_id"]]


def _mine(engine, owner_id):
    """The owner's own area, the one the printed text says travels with it."""
    owned = [z for z in zones.typed_zones(engine) if z.owner_id == owner_id]
    assert owned, "the owner has no area on the table"
    return owned[0]


def _at(zone):
    return (zone.center.x, zone.center.y)


def _cast(table, mid, label):
    return send(table, mid, label)([])


def send(table, mid, label, *, target=None):
    state = table.state(mid)
    menu = state["menu"]
    group = next(g for g in menu["actions"] if g["label"] == label)
    option = next(o for o in group["options"] if target is None or o.get("target_ids") == [target])
    return lambda answers: table.act(mid, option["candidate_id"], menu["decision_id"], menu["state_version"],
                                    state["last_sequence"], answers)


def _walk(table, mid, goal):
    """Walk the creature whose turn it is as far along as the table offers toward ``goal``."""
    state = table.state(mid)
    menu = state["menu"]
    start = menu["moves"][0]["path"][0]
    move = min(menu["moves"],
               key=lambda m: (max(abs(m["destination"]["x"] - goal[0]), abs(m["destination"]["y"] - goal[1])),
                              -abs(m["destination"]["x"] - start["x"]) - abs(m["destination"]["y"] - start["y"])))
    table.act(mid, move["candidate_id"], menu["decision_id"], menu["state_version"], state["last_sequence"])
    return (move["destination"]["x"], move["destination"]["y"])


def _fresh(combat, tmp_path, mid):
    """Reload from disk: the fight state, and proof the fight still verifies and replays."""
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.mechanical.replay()["status"] == "PASS", "the fight still replays from its committed events"
    assert session.verify()["status"] == "PASS", "the reloaded fight still verifies"
    return session.engine


# -------------------------------------------------------------------------------------- #1 dismounting takes the areas along
def test_dismounting_recentres_the_riders_aura_on_the_square_the_rider_stepped_to(tmp_path):
    """A rider with an aura that prints "aura centered on you" dismounts: the aura ends up under the rider,
    not on the square they left. 5.5e "During your move, you can ... dismount" is ordinary movement."""
    combat, table, mid = fight(tmp_path, [RIDER_PACKAGE, GRAVITY])
    assert _cast(table, mid, "Gravity Domain")["status"] == "COMMITTED"

    engine = _fresh(combat, tmp_path, mid)
    owner = engine.state.actors[table.state(mid)["menu"]["actor_id"]]
    zone_id = _mine(engine, owner.entity_id).zone_id
    assert (owner.position.x, owner.position.y) == START
    assert _at(_mine(engine, owner.entity_id)) == START, "'aura centered on you': it starts centred on its owner"

    assert _cast(table, mid, "Dismount")["status"] == "COMMITTED", "the table offered a dismount"

    reloaded = _fresh(combat, tmp_path, mid)
    rider = reloaded.state.actors[owner.entity_id]
    zone = reloaded.state.zones[zone_id]
    stepped = (rider.position.x, rider.position.y)
    assert stepped != START, "dismounting really did move the rider"
    assert mounts.mount_of(reloaded, rider) is None, "and the rider really did dismount"
    assert _at(zone) == stepped, "the aura followed the rider down"
    assert _at(zone) != START, "and is no longer on the square it was cast on"
    assert zone.affected_cells, "and still covers its squares"


def test_aura_stays_put_when_a_different_creature_moves(tmp_path):
    """The other side of the same seam: an aura only travels for the creature that cast it, so a
    different creature walking across the board must leave it standing.  The previous version of this
    test ended the turn without moving anyone, which could not tell that apart (MMX64)."""
    combat, table, mid = fight(tmp_path, [RIDER_PACKAGE, GRAVITY])
    assert _cast(table, mid, "Gravity Domain")["status"] == "COMMITTED"
    engine = _fresh(combat, tmp_path, mid)
    owner_id = table.state(mid)["menu"]["actor_id"]
    zone_id = _mine(engine, owner_id).zone_id

    # A different creature, on its own turn, really walks.
    while table.state(mid)["menu"]["actor_id"] == owner_id:
        assert act(table, mid, "end")["status"] == "COMMITTED"
    assert table.state(mid)["menu"]["actor_id"] != owner_id
    stranger_walked = _walk(table, mid, (11, 7))

    reloaded = _fresh(combat, tmp_path, mid)
    stranger = reloaded.state.actors[table.state(mid)["menu"]["actor_id"]]
    assert (stranger.position.x, stranger.position.y) == stranger_walked, "the other creature really moved"
    assert (stranger.position.x, stranger.position.y) != START, "and it moved off the aura's square too"
    assert _at(reloaded.state.zones[zone_id]) == START, "an aura that follows its owner only moves when its owner does"


# -------------------------------------------------------------------------------------- #2 the areas state that they follow
def _label_for(table, mid, talent):
    """The button the table prints for this ability, so the test never hard-codes a display name."""
    stem = talent.rsplit(".", 1)[-1].replace("_", " ")
    return next(g["label"] for g in table.state(mid)["menu"]["actions"]
                if stem.split()[-1].title() in g["label"] or stem.title() in g["label"])


def _follows_after_walking(tmp_path, talent):
    """Cast the area, walk, and report where the area ended up relative to its owner."""
    combat, table, mid = fight(tmp_path, [talent])
    label = _label_for(table, mid, talent)
    assert _cast(table, mid, label)["status"] == "COMMITTED", f"{label} did not cast"
    engine = _fresh(combat, tmp_path, mid)
    owner_id = table.state(mid)["menu"]["actor_id"]
    zone = _mine(engine, owner_id)
    assert zones.moves_with_owner(zone), "the compiled area says it moves with its owner"
    assert _at(zone) == START, "and it is centred on its owner to begin with"

    assert act(table, mid, "end")["status"] == "COMMITTED", "end the casting turn"
    state = table.state(mid)
    while state["menu"]["actor_id"] != owner_id:
        assert act(table, mid, "end")["status"] == "COMMITTED"
        state = table.state(mid)
    walked = _walk(table, mid, (9, 4))
    reloaded = _fresh(combat, tmp_path, mid)
    return reloaded, owner_id, zone.zone_id, walked


def test_gravity_domain_area_follows_its_owner_when_they_walk(tmp_path):
    """"Area: 30-foot-radius aura centered on you." An area centred on its caster travels with it."""
    engine, owner_id, zone_id, walked = _follows_after_walking(tmp_path, GRAVITY)
    zone = engine.state.zones[zone_id]
    owner = engine.state.actors[owner_id]
    assert (owner.position.x, owner.position.y) == walked, "the owner really walked"
    assert _at(zone) == walked, "the Domain followed its owner"
    assert _at(zone) != START, "and is no longer on the square it was cast on"
    assert zone.affected_cells, "and still covers its squares"


def test_ink_domain_area_follows_its_owner_when_they_walk(tmp_path):
    """Ink Domain states its printed area ("30-foot-radius aura centered on you") without a zone effect of
    its own, so the flag has to be readable from the area itself."""
    engine, owner_id, zone_id, walked = _follows_after_walking(tmp_path, INK)
    zone = engine.state.zones[zone_id]
    assert (engine.state.actors[owner_id].position.x, engine.state.actors[owner_id].position.y) == walked
    assert _at(zone) == walked, "the Ink Domain followed its owner"
    assert _at(zone) != START, "and is no longer on the square it was cast on"
    assert zone.affected_cells


def test_aura_of_unapproachable_elegance_follows_its_owner_when_they_walk(tmp_path):
    """"creatures bearing your Beauty Mark treat the area within 5 feet of you as difficult terrain": an
    area measured from its caster is centred on that caster."""
    engine, owner_id, zone_id, walked = _follows_after_walking(tmp_path, ELEGANCE)
    zone = engine.state.zones[zone_id]
    assert (engine.state.actors[owner_id].position.x, engine.state.actors[owner_id].position.y) == walked
    assert _at(zone) == walked, "the aura followed its owner"
    assert _at(zone) != START, "and is no longer on the square it was cast on"
    assert zone.affected_cells


def test_the_ground_an_aura_covers_moves_with_its_owner(tmp_path):
    """The point of an aura that follows: the ground it covers travels with its caster, so the squares it
    helps stop being the squares it helped. Without the fix the area is still standing on the square it was
    cast on, helping a place its owner walked away from."""
    combat, table, mid = fight(tmp_path, [GRAVITY])
    assert _cast(table, mid, "Gravity Domain")["status"] == "COMMITTED"
    engine = _fresh(combat, tmp_path, mid)
    owner_id = table.state(mid)["menu"]["actor_id"]
    zone = _mine(engine, owner_id)
    zone_id = zone.zone_id
    cast_cells = {(c.x, c.y) for c in zone.affected_cells}
    assert START in cast_cells, "the owner starts inside their own aura"

    assert act(table, mid, "end")["status"] == "COMMITTED"
    state = table.state(mid)
    while state["menu"]["actor_id"] != owner_id:
        assert act(table, mid, "end")["status"] == "COMMITTED"
        state = table.state(mid)
    walked = _walk(table, mid, (11, 4))

    reloaded = _fresh(combat, tmp_path, mid)
    moved = reloaded.state.zones[zone_id]
    owner = reloaded.state.actors[owner_id]
    walked_cells = {(c.x, c.y) for c in moved.affected_cells}
    assert (owner.position.x, owner.position.y) == walked, "the owner really walked"
    assert walked != START, "and left the square it cast on"
    assert walked_cells != cast_cells, "the ground the aura covers moved with its owner"
    assert (owner.position.x, owner.position.y) in walked_cells, "the owner is still inside their own aura"


# -------------------------------------------------------------------------------------- the data says so, not the wording
def test_each_reviewed_row_states_in_data_that_its_area_follows_its_owner():
    """The printed text is the source, and the row carries it. Without these the compiler can only guess
    from wording, which is what left the three areas stuck."""
    rows = {
        "gravity_canvas.json": (GRAVITY, "zone"),
        "review_sw-imbuement.json": (INK, "area"),
        "riders_lane3.json": (ELEGANCE, "zone"),
    }
    for filename, (mid, where) in rows.items():
        reviewed = json.loads((REVIEWED / filename).read_text())["mechanics"][mid]
        if where == "zone":
            stated = [e for e in reviewed["effects"] if e.get("type") == "zone"]
            assert stated and all(e.get("follows_owner") is True for e in stated), f"{mid} states no follow flag"
        else:
            assert reviewed["area"].get("follows_owner") is True, f"{mid}'s area states no follow flag"


def test_the_compiler_reads_that_flag_instead_of_guessing_from_wording():
    """All three compile to an area that follows, from the flag alone."""
    from tests.h1_support import sheet

    for mid, path, primary in ((GRAVITY, "Gravity", "Chi"), (INK, "Imbuement", "Resonance"),
                               (ELEGANCE, "Beauty", "Charm")):
        doc = sheet([mid], cl=12, primary=primary, score=18)
        doc["identity"]["path"] = path
        bundle = compile_character(doc, actor_id="actor:probe")
        specs = [(a.get("parameters") or {}).get("typed", {}).get("zone_spec")
                 for a in bundle["action_catalog"]]
        specs = [s for s in specs if isinstance(s, dict)]
        assert specs, f"{mid} compiled no area"
        assert any(s.get("follows_owner") is True for s in specs), f"{mid}'s area does not follow its owner"
        assert any(s.get("centered_on_self") is True for s in specs), f"{mid}'s area is not centred on its owner"


# -------------------------------------------------------------------------------------- the plug-in stays inert
def test_a_character_with_none_of_these_areas_is_still_relocated_by_the_mount_rules(tmp_path):
    """Nothing in ``mounts._move``'s new call keys on who moved: a fighter with none of the three
    abilities is moved by exactly the same code, commits, reloads, and owns no area for the call to
    do anything with.  The previous version of this test only built an engine and read its starting
    zones, never running the patched relocation (MMX64)."""
    combat, table, mid, commit = mounted(tmp_path, [], positions=WIDE, seed="MMX64-INERT")
    engine = _fresh(combat, tmp_path, mid)
    rider, mount = pair(engine)
    start = (rider.position.x, rider.position.y)
    assert mount is not None, "the fighter starts in the saddle"
    assert not [z for z in zones.typed_zones(engine) if z.owner_id == OWNER], \
        "a fighter with none of these abilities owns no area"

    assert press(table, mid, "Dismount")["status"] == "COMMITTED", "the table offered a dismount"

    reloaded = _fresh(combat, tmp_path, mid)
    rider, mount = pair(reloaded)
    stepped = (rider.position.x, rider.position.y)
    assert stepped != start, "the relocation the mount rules make really happened"
    assert mount is None, "and the fighter really did get off the mount"
    assert not [z for z in zones.typed_zones(reloaded) if z.owner_id == OWNER], \
        "and still owns no area, so the new call had nothing to reconcile"


# ================================================================================ MMX64 (pre-merge review of 2939c051..c272540b)
# The review found two places where the fix trusts a default: ``_move`` calls ``on_moved`` with
# ``forced=True`` unless a caller says otherwise, and the two willing steps -- mounting and dismounting,
# which the printed rules call ordinary movement -- said nothing, so a creature could step off its mount
# to dodge a named terrain's "moving more than 10 feet through" save.  The tests below play this at the
# table, commit, reload from disk, and re-verify.
# The Brute Overrun regressions that stood here were removed with the STRIPALL cut of Run Down/Overrun
# (see combat/mounts.py; old code in reference/addons/combat/ext/mounts.py).

def _zone_of(engine, owner, seen=()):
    """The one area ``owner`` owns that is not in ``seen`` -- so a foe who has laid down two is still
    told apart by the test that laid them down."""
    fresh = [z for z in zones.typed_zones(engine) if z.owner_id == owner and z.zone_id not in seen]
    assert len(fresh) == 1, f"expected one new area from {owner}, found {len(fresh)}"
    return fresh[0]


def test_crushing_field_cannot_be_placed_inside_the_arena_pillar(tmp_path):
    """Keep casting legality separate from the clear-yard charge regressions."""
    combat, table, mid, commit = mounted(tmp_path, [RUN_DOWN], positions=NORTH,
                                       foe_talents=[CRUSHING], seed="SOL148-PILLAR-ORIGIN")
    turn_to(table, mid, commit, FOE)
    assert (6, 10) in combat._load_session(mid).engine.grid.blocked
    from combat.needle import cell_id
    from combat.gate2_runtime_models import Position
    from combat.placement_menu import CHOICE
    state = table.state(mid)
    menu = state["menu"]
    group = next(g for g in menu["actions"] if g["label"] == "Crushing Field")
    # Lazy placement: the placeholder has no square, so ask the map choice which origins it offers.
    probe = table.act(mid, group["options"][0]["candidate_id"], menu["decision_id"], menu["state_version"],
                      state["last_sequence"], [])
    assert probe["status"] == "REACTION_REQUIRED", probe
    assert probe["reaction"]["context"]["reaction_source_id"] == CHOICE, probe
    offered = {o["id"] for o in probe["reaction"]["choice"]["options"]}
    assert cell_id(Position(x=6, y=10), include_altitude=True) not in offered, "a stone pillar blocks the field's origin"
    assert cell_id(Position(x=4, y=10), include_altitude=True) in offered, "a nearby clear origin remains available"


def test_forced_fall_from_outside_fires_the_hostile_zone_entry(tmp_path, monkeypatch):
    """A fall is forced, but entering Crushing Field still deals damage and knocks Prone."""
    from tests.tabletop_support import HOLD, on_hold

    combat, table, mid, commit = mounted(tmp_path, [], positions=SOUTH,
                                       foe_talents=[CRUSHING], seed="SOL87-FORCED-ENTRY")
    turn_to(table, mid, commit, FOE)
    assert press(table, mid, "Crushing Field", at={"x": 1, "y": 2})["status"] == "COMMITTED"
    turn_to(table, mid, commit, OWNER)
    before = _fresh(combat, tmp_path, mid)
    rider, mount = pair(before)
    mount_id = mount.entity_id
    field_id = _zone_of(before, FOE).zone_id
    assert not squares(before._actor_cells(rider)) & squares(before.state.zones[field_id].affected_cells)
    hp = rider.current_hp

    def knock_prone(engine):
        engine._apply_condition(engine.state.actors[mount_id], mounts.PRONE, "test:prone",
                                FOE, expires_on="STAND_UP")

    on_hold(monkeypatch, knock_prone)
    fixed_dice(monkeypatch, [1] * 40)
    assert act(table, mid, HOLD)["status"] == "COMMITTED"
    reloaded = _fresh(combat, tmp_path, mid)
    rider = reloaded.state.actors[OWNER]
    falls = [e for e in reloaded.events if e.event_type == "MOVEMENT_COMMITTED"
             and e.actor_id == OWNER and e.payload.get("thrown_from") == mount_id]
    assert len(falls) == 1 and falls[0].payload["forced"] is True
    assert squares(reloaded._actor_cells(rider)) & squares(reloaded.state.zones[field_id].affected_cells)
    assert mounts.mount_of(reloaded, rider) is None
    assert rider.current_hp < hp
    entries = moments(reloaded, "enter", OWNER)
    assert entries and entries[-1].sequence > falls[0].sequence
    assert any(c.condition_id == mounts.PRONE for c in rider.conditions.values())


def test_walking_then_willingly_dismounting_past_the_mark_asks_the_terrain_save(tmp_path, monkeypatch):
    """Terrain with a save for moving more than 10 feet through it: the distance is read from the walk the creature chose.  Ten feet of walking plus the five feet of a dismount is
    more than ten, so the save is asked -- which it was not while a dismount was filed as forced
    movement (MMX64).  "During your move, you can ... dismount" is ordinary movement."""
    ten_foot_ground(tmp_path, monkeypatch)
    combat, table, mid, commit = mounted(tmp_path, [], positions=SOUTH,
                                         foe_talents=[ASHFALL], seed="MMX64-DISMOUNT-THRESHOLD")
    turn_to(table, mid, commit, FOE)
    assert press(table, mid, "Ashfall", at={"x": 6, "y": 6})["status"] == "COMMITTED"

    turn_to(table, mid, commit, OWNER)
    assert step(table, mid, 3, 6)["status"] == "COMMITTED"
    assert step(table, mid, 4, 6)["status"] == "COMMITTED"
    walked = _fresh(combat, tmp_path, mid)
    assert not moments(walked, "move_through", OWNER), "ten feet of walking is not more than ten feet"
    assert press(table, mid, "Dismount")["status"] == "COMMITTED"

    reloaded = _fresh(combat, tmp_path, mid)
    rider, mount = pair(reloaded)
    assert mount is None, "the rider really did dismount"
    dismounted = [e for e in reloaded.events
                  if e.event_type == "MOVEMENT_COMMITTED" and e.actor_id == OWNER
                  and e.payload.get("dismounting") and e.sequence > 0]
    assert dismounted, "the dismount is on the record"
    saves = moments(reloaded, "move_through", OWNER)
    assert saves, "fifteen feet through Ash Terrain asks the save"
    assert all(s.sequence > dismounted[-1].sequence for s in saves), \
        "and it is the dismount's own five feet that carried the day past the mark"


def test_a_willing_dismount_short_of_the_mark_does_not_ask_the_save(tmp_path, monkeypatch):
    """The other side of that threshold, so the test above is about the mark and not about dismounting:
    five feet of walking plus five feet of dismounting is ten feet, and ten is not *more than* ten."""
    ten_foot_ground(tmp_path, monkeypatch)
    combat, table, mid, commit = mounted(tmp_path, [], positions=SOUTH,
                                         foe_talents=[ASHFALL], seed="MMX64-DISMOUNT-UNDER")
    turn_to(table, mid, commit, FOE)
    assert press(table, mid, "Ashfall", at={"x": 6, "y": 6})["status"] == "COMMITTED"

    turn_to(table, mid, commit, OWNER)
    assert step(table, mid, 3, 6)["status"] == "COMMITTED"
    assert press(table, mid, "Dismount")["status"] == "COMMITTED"

    reloaded = _fresh(combat, tmp_path, mid)
    rider, mount = pair(reloaded)
    assert mount is None, "the rider really did dismount"
    assert not moments(reloaded, "move_through", OWNER), "ten feet through Ash Terrain is not more than ten"


def test_willingly_mounting_past_the_mark_asks_the_terrain_save(tmp_path, monkeypatch):
    """The same mark, reached the other way round, for the other willing step.  Five feet of walking
    plus the five feet of a dismount is ten feet and asks nothing; stepping back into the saddle is a
    fifth foot of movement the rider chose, which carries the day past ten.  Mounting is "During your
    move, you can mount a creature that is within 5 feet of you" -- ordinary movement (MMX64)."""
    ten_foot_ground(tmp_path, monkeypatch)
    combat, table, mid, commit = mounted(tmp_path, [], positions=SOUTH,
                                         foe_talents=[ASHFALL], seed="MMX64-MOUNT-THRESHOLD")
    turn_to(table, mid, commit, FOE)
    assert press(table, mid, "Ashfall", at={"x": 6, "y": 6})["status"] == "COMMITTED"

    turn_to(table, mid, commit, OWNER)
    mount_id = pair(_fresh(combat, tmp_path, mid))[1].entity_id  # it is still in the saddle here
    assert step(table, mid, 3, 6)["status"] == "COMMITTED"
    assert press(table, mid, "Dismount")["status"] == "COMMITTED"
    ridden = _fresh(combat, tmp_path, mid)
    rider = ridden.state.actors[OWNER]
    assert mounts.mount_of(ridden, rider) is None, "the rider is on foot"
    assert not moments(ridden, "move_through", OWNER), "ten feet through Ash Terrain is not more than ten"

    assert press(table, mid, "Mount", target=mount_id)["status"] == "COMMITTED", "the rider mounts again"

    reloaded = _fresh(combat, tmp_path, mid)
    rider = reloaded.state.actors[OWNER]
    mount = reloaded.state.actors[mount_id]
    assert mounts.mount_of(reloaded, rider) is mount, "the rider is back in the saddle"
    assert rider.position == mount.position, "and the pair shares one square again"
    assert moments(reloaded, "move_through", OWNER), \
        "so the fifteen feet of willing movement through Ash Terrain asked the save"


def test_a_rider_thrown_off_a_prone_mount_lands_in_terrain_without_being_offered_the_save(tmp_path, monkeypatch):
    """The other half of the printed line, and the twin of the dismount test above.  The ground
    asks its save for movement of more than 10 feet that the creature chose.  A rider walks ten feet
    through it and is then thrown off a mount knocked Prone: the fall is five more feet of the same
    turn, into the same ground, and it is not movement the rider chose, so it does not carry the day
    past the mark and the save is not offered.  File that fall as willing and the test fails, which is
    the point: being pushed or pulled in still enters the ground you land in, but the moving-through
    save is for movement the creature chose.

    The mount is knocked Prone inside a committed table action, the way the existing mount regressions
    set up the conditions they need, so the throw is the mount rules' own reaction."""
    from tests.tabletop_support import HOLD, on_hold

    ten_foot_ground(tmp_path, monkeypatch)
    combat, table, mid, commit = mounted(tmp_path, [], positions=SOUTH,
                                         foe_talents=[ASHFALL], seed="MMX64-FORCED-THROUGH")
    turn_to(table, mid, commit, FOE)
    # Laid so the ground the rider walks into and the square it is thrown onto are both inside it.
    assert press(table, mid, "Ashfall", at={"x": 5, "y": 5})["status"] == "COMMITTED"
    ashfall_id = _zone_of(_fresh(combat, tmp_path, mid), FOE).zone_id

    turn_to(table, mid, commit, OWNER)
    mount_id = pair(_fresh(combat, tmp_path, mid))[1].entity_id
    assert step(table, mid, 3, 6)["status"] == "COMMITTED"
    assert step(table, mid, 4, 6)["status"] == "COMMITTED"
    walked = _fresh(combat, tmp_path, mid)
    assert not moments(walked, "move_through", OWNER), "ten feet of walking is not more than ten feet"

    def knock_prone(engine):
        engine._apply_condition(engine.state.actors[mount_id], mounts.PRONE, "test:prone",
                                engine.state.actors[FOE].entity_id, expires_on="STAND_UP")

    on_hold(monkeypatch, knock_prone)
    fixed_dice(monkeypatch, [1])  # the rider fails the DC 10 Dexterity save to stay in the saddle
    assert act(table, mid, HOLD)["status"] == "COMMITTED"

    reloaded = _fresh(combat, tmp_path, mid)
    rider = reloaded.state.actors[OWNER]
    assert reloaded.state.actors[mount_id].active, "the mount is still there"
    assert mounts.mount_of(reloaded, rider) is None, "the rider was thrown out of the saddle"
    falls = [e for e in reloaded.events if e.event_type == "MOVEMENT_COMMITTED"
             and e.actor_id == OWNER and e.payload.get("thrown_from")]
    assert falls, "the fall is on the record"
    assert falls[-1].payload.get("forced") is True, "and filed as the forced movement it is"
    assert squares(reloaded._actor_cells(rider)) & squares(reloaded.state.zones[ashfall_id].affected_cells), \
        "it landed inside the named terrain, which forced movement does reach"
    assert not moments(reloaded, "move_through", OWNER), \
        "but a forced step is not offered the moving-through save, which is for willing movement"


# --- Merged from tests/test_hunt35_unseen_fear.py ---
# Astra regression: the locked native filter must use current sight, not memory.
@pytest.mark.parametrize('ai', [False, True])
@pytest.mark.parametrize('frightened,invisible', [
    pytest.param(True, True, id='unseen-fear'),
    pytest.param(True, False, id='visible-fear'),
    pytest.param(False, True, id='unseen-without-fear'),
])
def test_unseen_fear_source_allows_approach_commit_and_reload(tmp_path, ai, frightened, invisible):
    effects = []
    if invisible:
        effects.append({'type': 'condition', 'condition': 'invisible', 'applies_to': 'self', 'expires_on': 'UNTIL_REMOVED'})
    if frightened:
        effects.append({'type': 'condition', 'condition': 'frightened', 'applies_to': 'target', 'expires_on': 'UNTIL_REMOVED'})
    combat, table, mid = _h15_fight(tmp_path, effects=effects, target='HOSTILE_ENTITY', seed='HUNT35-UNSEEN-FEAR',
        positions={_H15_LEFT: {'x': 3, 'y': 6}, _H15_RIGHT: {'x': 5, 'y': 6}})
    _h15_turn(table, mid, _H15_RIGHT)
    assert _h15_act(table, mid, 'Test setup', target_id=_H15_LEFT)['status'] == 'COMMITTED'
    assert _h15_act(table, mid, 'end')['status'] == 'COMMITTED'
    engine = _h15_reload(combat, mid)
    observer, source = engine.state.actors[_H15_LEFT], engine.state.actors[_H15_RIGHT]
    assert can_see(engine, observer, source) is not invisible
    if invisible:
        assert knowledge(engine, observer, source).mode == 'LAST_OBSERVED'
    assert any(c.condition_id == 'condition:typed.frightened' for c in observer.conditions.values()) is frightened
    # Check the menu through a fresh service, not only the original session.
    fresh_combat = CombatService(combat.source_root, combat.userdata_root)
    fresh_table = TabletopService(fresh_combat, combat.userdata_root)
    assert fresh_table.state(mid)['menu']['moves'] == table.state(mid)['menu']['moves']
    assert fresh_combat._load_session(mid).verify()['status'] == 'PASS'
    # The xfail covers only the demonstrated native exclusion, not transaction
    # or replay failures once Astra admits the move.
    moves = table.state(mid)['menu']['moves']
    approach = {'x': 4, 'y': 6}
    allowed = not frightened or invisible
    if frightened and invisible and approach not in [m['destination'] for m in moves]:
        pytest.xfail('Astra lock item: native movement discards approaches to unseen fear sources')
    assert (approach in [m['destination'] for m in moves]) is allowed
    destination = approach if allowed else {'x': 2, 'y': 6}
    cid = next(m['candidate_id'] for m in moves if m['destination'] == destination)
    if ai:
        original = combat.controller
        class Controller:
            def choose_primary_action(self, context):
                return ManualControllerAdapter(lambda _: (cid, ())).choose_primary_action(context)
            def __getattr__(self, name):
                return getattr(original, name)
        combat.controller = Controller()
        combat.set_controller_mode(mid, actor_id=_H15_LEFT, controller_mode='LOCAL_AUTO')
        result = table.auto_step(mid, table.state(mid)['last_sequence'])
    else:
        state = table.state(mid)
        menu = state['menu']
        result = table.act(mid, cid, menu['decision_id'], menu['state_version'], state['last_sequence'], [])
    assert result['status'] == 'COMMITTED'
    loaded = _h15_reload(combat, mid)
    actor = loaded.state.actors[_H15_LEFT]
    assert actor.position.x == destination['x'] and actor.position.y == destination['y']
    assert any(c.condition_id == 'condition:typed.frightened' for c in actor.conditions.values()) is frightened
    assert can_see(loaded, actor, loaded.state.actors[_H15_RIGHT]) is not invisible
    assert CombatService(combat.source_root, combat.userdata_root)._load_session(mid).verify()['status'] == 'PASS'


# --- Merged from tests/test_loggap1_f17_haft.py ---
# A real parked Haft Guard survives a table commit and reload.
HAFT = 'tianxia.talent.axes.haft_guard_guard'
KIT = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.fu', 'name': 'Fu (Short Axe)', 'quantity': 1}]}}


def test_haft_guard_parked_reduction_commits_and_reloads(tmp_path):
    def prepare(bundles):
        sealed_native_attack(bundles[2], 'Melee Blow', damage_type='SLASHING',
                             count=1, sides=2, modifier=30, attack_bonus=100, range_ft=None)

    combat, table, mid = _w2_fixture(tmp_path, [HAFT], owner_kit=KIT, owner_ac=10,
                                foe_position={'x': 4, 'y': 6}, ally_position={'x': 4, 'y': 7},
                                bundle_transform=prepare, seed='ARMOR-THORNS-TYPED')
    _w2_turn(table, mid, _W2_FOE)
    before = _w2_reload(tmp_path, mid).state.actors[_W2_OWNER].current_hp
    c = candidate(combat, mid, 'Melee Blow', target=_W2_OWNER)
    try:
        prompts = settle(table, mid, c.candidate_id, picks={f'reaction:typed.{HAFT}:mode:0': 'first'})
    except CombatServiceError as exc:
        raise AssertionError(exc.to_dict()) from exc
    engine = _w2_reload(tmp_path, mid)
    assert any(HAFT in p['context']['reaction_source_id'] for p in prompts), f'Haft prompt missing: {prompts!r}'
    receipt = next(e for e in engine.events if e.event_type == 'REACTION_RESOLVED'
                   and e.source_definition_id == HAFT)
    assert receipt.payload['pending_damage_reduction'] > 0, receipt.payload
    damage = next(e.payload for e in engine.events if e.event_type == 'DAMAGE_COMMITTED'
                  and _W2_OWNER in e.target_ids and e.source_definition_id.startswith('action:test.native.'))
    assert before - engine.state.actors[_W2_OWNER].current_hp == damage['hp_damage'], damage
    assert damage['hp_damage'] < damage['rolled_or_pending_damage'], damage


# --- Merged from tests/test_r24_prop_delivery.py ---
# Prop attacks keep printed damage/cost without borrowing a stowed bow.
#
# The hidden-square regressions exposed that generic weapon-delivery inference
# bound Stone-Skipping Strike to an inventory bow. Its printed attack throws a
# suitable prop, including a held weapon; it does not shoot that bow.
@pytest.mark.parametrize('weapons', [('jian', 'gun'), ('jian', 'gun', 'gong_jian')],
                         ids=['no-bow', 'stowed-bow'])
def test_prop_attack_commits_printed_damage_and_cost_then_reloads(tmp_path, monkeypatch, weapons):
    combat, table, mid = _hidden_table_fight(tmp_path, left_weapons=weapons)
    _hidden_turn(table, mid, _HID_LEFT)
    before = combat._load_session(mid).engine
    actor = before.state.actors[_HID_LEFT]
    qi = actor.resources['resource:core.qi']
    fixed_dice(monkeypatch, [19] * 60)
    commit(cast_sender(combat, table, mid, STRIKE, target=_HID_RIGHT))
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    action = next(row for row in loaded.engine.action_catalog.values()
                  if row.owner_id == _HID_LEFT and row.display_name == STRIKE)
    assert not action.parameters['typed'].get('delivered_by')
    assert action.parameters['typed'].get('weapon') is None
    assert action.range_ft == 90
    assert action.parameters['typed']['range_ft'] == 30
    assert action.parameters['typed']['long_range_ft'] == 90
    attacks = [event for event in loaded.engine.events
               if event.event_type == 'ATTACK_ROLLED' and event.source_definition_id == action.source_definition_id]
    assert len(attacks) == 1 and attacks[0].payload['mode'] == 'DISADVANTAGE'
    damage = [event for event in loaded.engine.events
              if event.event_type == 'DAMAGE_ROLLED' and event.source_definition_id == action.source_definition_id]
    # CL10: the prop's own 4d6 + key modifier, rather than the bow's 1d8.
    assert damage and damage[-1].payload['expression'] == '4d6+2'
    # The Monkey Chain costs 0 CP unless a talent adds an augment (47_monkey_style.md:20).
    assert loaded.engine.state.actors[_HID_LEFT].resources['resource:core.qi'] == qi
    assert loaded.verify()['status'] == loaded.mechanical.replay()['status'] == 'PASS'


# --- Merged from tests/test_ranged_attacks_close_combat_visibility.py ---
# Ranged attacks ignore adjacent enemies that cannot see the attacker.
def test_invisible_archer_is_not_disadvantaged_by_unseeing_adjacent_enemies(tmp_path):
    talent = "tianxia.talent.illusion.high_tier_glamers_control#greater_invisibility"
    kit = {"starting_kit": {"items": [
        {"item_id": "tianxia.mortal.weapon.gong_jian", "quantity": 1},
        {"item_id": "tianxia.mortal.gear.arrows_20", "quantity": 1},
    ]}}
    combat, table, match_id = _h6_table_fight(tmp_path, [talent], ally_talents=[], kit=kit)

    state = table.state(match_id)
    group = next(g for g in state["menu"]["actions"] if talent in g["source_definition_id"])
    own = next(o for o in group["options"] if _H6_LEFT in o["target_ids"])
    assert table.act(match_id, own["candidate_id"], state["menu"]["decision_id"],
                     state["menu"]["state_version"], state["last_sequence"])["status"] == "COMMITTED"
    for _ in range(12):
        if table.state(match_id)["menu"]["actor_id"] == _H6_RIGHT:
            break
        assert act(table, match_id, "end")["status"] == "COMMITTED"
    assert table.state(match_id)["menu"]["actor_id"] == _H6_RIGHT
    assert act(table, match_id, "end")["status"] == "COMMITTED"
    for _ in range(12):
        if table.state(match_id)["menu"]["actor_id"] == _H6_LEFT:
            break
        assert act(table, match_id, "end")["status"] == "COMMITTED"
    assert table.state(match_id)["menu"]["actor_id"] == _H6_LEFT
    # The willing caster, not every creature nearby, received Greater Invisibility.
    assert table.state(match_id)["menu"]["actor_id"] == _H6_LEFT
    staged = combat._load_session(match_id).engine
    assert staged._distance_actor_to_actor(staged.state.actors[_H6_LEFT], staged.state.actors[_H6_RIGHT]) <= 5
    assert not can_see(staged, staged.state.actors[_H6_RIGHT], staged.state.actors[_H6_LEFT])

    state = table.state(match_id)
    group = next(group for group in state["menu"]["actions"]
                 if ".weapon.gong_jian" in group["source_definition_id"]
                 and "#" not in group["source_definition_id"])
    option = next(option for option in group["options"] if _H6_RIGHT in option["target_ids"])
    assert table.act(match_id, option["candidate_id"], state["menu"]["decision_id"],
                     state["menu"]["state_version"], state["last_sequence"])["status"] == "COMMITTED"

    loaded = CombatService(combat.source_root, tmp_path)._load_session(match_id)
    attacker = loaded.engine.state.actors[_H6_LEFT]
    assert any("invisible" in condition.condition_id for condition in attacker.conditions.values())
    rolls = [event for event in loaded.engine.events
             if event.event_type == "ATTACK_ROLLED" and event.actor_id == _H6_LEFT and _H6_RIGHT in event.target_ids]
    assert rolls and all(event.payload["mode"] == "ADVANTAGE" for event in rolls)
    assert loaded.verify()["status"] == "PASS"
    assert loaded.mechanical.replay()["status"] == "PASS"


# --- Merged from tests/test_sol99_completed_rider_log.py ---
# Completed and mixed riders must not invite the GM to apply an effect twice.
PARRY = "tianxia.talent.sabers.guard_cutting_parry_parry_reaction_when_hit_in_melee_0_cp"


@pytest.mark.parametrize("reminder", [
    pytest.param("Reflexive Stealth: the Hide attempt failed.", id="failed-check"),
    pytest.param("Wall: 4 slashing damage; 6 of 10 hit points left.", id="completed-wall-damage"),
    pytest.param("Iron Marrow: Mira stays in place after winning the check.", id="prevented-movement"),
    pytest.param("Ren acts against its Intent and suffers Contradiction.", id="completed-trigger"),
    pytest.param("The defender moved out of the attack's reach or sight; the attack misses.", id="legacy-locked-attack-miss"),
    pytest.param("The defender left the effect before the Dexterity save; it is no longer affected.", id="legacy-locked-save-cancelled"),
    pytest.param("Ren is marked. Choose one learned characteristic.", id="mixed-outcome-and-manual-choice"),
    pytest.param("Choose one learned characteristic.", id="manual-only"),
])
def test_table_legacy_unflagged_riders_keep_their_text_without_claiming_nonapplication(tmp_path, reminder):
    combat, table, mid = _h15_fight(tmp_path, effects=[{"type": "rider", "evidence": reminder}])
    _h15_turn(table, mid, _H15_LEFT)
    assert _h15_act(table, mid, "Test setup")["status"] == "COMMITTED"
    engine = _h15_reload(combat, mid)
    raw = next(e.payload for e in engine.events if e.event_type == "GM_RIDER")
    assert raw["rider"] == reminder
    assert "automated" not in raw  # old saves remain unclassified, not rewritten
    fresh_table = TabletopService(CombatService(combat.source_root, combat.userdata_root), combat.userdata_root)
    line = next(r["summary"] for r in fresh_table.events(mid, 0)["events"] if r["event_type"] == "GM_RIDER")
    assert reminder in line
    assert "Resolve only effects that the recorded outcomes have not already applied." in line
    assert "the table has not applied it" not in line

