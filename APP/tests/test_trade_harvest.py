"""Harvest as it is played: the printed examples with their dice, what a fight uses up, and whole fights."""

import json

import pytest

from combat.trades.harvest import ACTS, TABLE, view

T = "tianxia.talent.harvesting_gathering."
BASE = "HARVESTING_GATHERING_BASE_"


def play(rolls, record, **extra):
    sheet = dict(cl=12, pb=4, gathering=9, charisma=6) | extra

    def dice(n, sides):
        result = [rolls.pop(0) for _ in range(n)]
        assert all(1 <= value <= sides for value in result)
        return result

    def act(name_of_act, **kw):
        receipt = ACTS[name_of_act](record, sheet, dice, **kw)
        text = receipt["message"]
        assert receipt["done"], text
        assert text.endswith(".") and not any(char.isdigit() or char in "[]()" for char in text) and "DC" not in text
        view(record, sheet)
        return receipt

    return act


def test_the_smiling_aconite():
    record = {"lots": []}
    rolls = [20, 6, 8, 5]
    act = play(rolls, record, cl=7, pb=3)
    act("find", name="Smiling aconite", years=100, guardian=1)
    act("read")
    act("wait")
    first = act("pull", hand="Word")
    assert (first["total"], first["dc"], first["gained"][0]["quality"]) == (23, 18, "Pure")
    alive = act("pull", aim="alive")
    assert (alive["total"], alive["dc"]) == (25, 22)
    more = act("pull", aim="more")
    assert (more["total"], more["dc"]) == (22, 26)
    real, false = record["lots"]
    assert false["step"] == 1 and false["seems"] == real  # it looks exactly like the first one
    assert more["secret"] and "ommon" not in more["message"] and not rolls


def test_strolling_ginseng_ripens_for_three_nights():
    rolls = [94, 11, 7, 5, 20, 3, 20, 12, 14]
    food = dict(name="Earth", phase="Earth", step=4, quality="Normal", temper=0, virtue="Feeds")
    record = {"lots": [food.copy(), food.copy()], "harvest": {"rank": 2}}
    act = play(rolls, record)
    act("find", name="Strolling ginseng", guardian=1)
    read = act("read")
    assert (read["total"], read["dc"]) == (20, 18)
    known = read["learned"]
    assert (known["nature"], known["hour"], known["years"]) == ("Runner", "midnight", 9460) and "guardian" not in known
    for _ in range(2):
        act("feed", index=0)
        act("advance", days=30)
    ripe = act("feed", life=4)
    assert (ripe["years"], ripe["step"], ripe["pay"], ripe["events"][0]["miles"]) == (10000, 5, {"life": 4}, 100)
    act("night", choice="cover")  # two parties with competing claims
    assert act("settle", choice="persuade")["total"] == 26
    assert act("settle", choice="fight")["encounter"]["count"] == 3
    act("settle", choice="won")
    act("night", choice="meet")  # the family that watered it
    act("settle", choice="promise")
    act("night", choice="cover")
    first = act("pull", hand="Snare")
    assert (first["total"], first["dc"]) == (29, 28)
    slip = act("pull", aim="cleaner")
    assert (slip["total"], slip["dc"]) == (31, 32)
    assert [lot["quality"] for lot in record["lots"]] == ["Normal", "Bruised"]
    act("settle", choice="give", index=1)
    assert len(record["lots"]) == 1 and record["harvest"]["source"]["returns"] - record["harvest"]["day"] == 30 and not rolls


def test_crossing_and_a_vein():
    assert len(TABLE["materials"]) == 72 and len(TABLE["unique"]) == 14
    record = {"lots": [], "harvest": {"rank": 1}}
    rolls = [14, 16, 2, 12, 3, 5, 17]
    act = play(rolls, record)
    act("claim", name="Hearth")
    record["harvest"]["ground"]["beds"][:2] = [
        dict(name="A", kind="plant", phase="Wood", temper=1, virtue="Hardens", step=2, years=50),
        dict(name="B", kind="plant", phase="Earth", temper=2, virtue="Opens", step=2, years=40),
    ]
    child = act("cross", beds=[0, 1], into=2)["child"]
    assert (child["phase"], child["temper"], child["virtue"], child["years"]) == ("Fire", 2, "Wakes", 4)
    act("seek")
    act("dig")
    assert record["lots"][0]["quality"] == "Pure" and record["harvest"]["veins"]["home"]["breath"] == 12 and not rolls


def test_three_turns_of_patience(monkeypatch):
    from combat import field_pickups as field, needle, zones
    from combat.gate2_engine import ac_now
    from tests import h1_support as h

    original = h.sheet

    def character(*args, **kwargs):
        sheet = original(*args, **kwargs)
        sheet["identity"]["proficiency_bonus"] = 3
        sheet["ability_scores_and_statistics"]["technique_attack_bonus"] = 7
        return sheet

    monkeypatch.setattr(h, "sheet", character)
    pieces = iter(["Hide", "Tendon", "Horn"])

    def answer(engine, *args, **kw):
        options = args[4]
        if "Cut" in options:
            return ["Cut" if engine.state.actors[h.ME].turn_flags[field.TIMER]["stage"] == 3 else "Let it hang"]
        return [next(pieces) if "Hide" in options else options[0]]

    monkeypatch.setattr(needle, "ask", answer)
    opening = field.opening

    def start(engine, actor):
        if actor.entity_id == h.ME:
            h.script(engine, [1, 2, 1, 1, 1, 4, 9])
        opening(engine, actor)

    monkeypatch.setattr(field, "opening", start)
    talents = [
        "tianxia.talent.harvesting_gathering." + key
        for key in ("three_things_grow_here", "people_have_seams", "warm_off_the_bone", "let_it_hang")
    ]
    engine = h.duel(["HARVESTING_GATHERING_BASE_READ_THE_SIGN", *talents], cl=7, score=18, dc=15, foe_cl=6)
    owner, ox = engine.state.actors[h.ME], engine.state.actors[h.FOE]
    ox.armor_class = 15
    ox.current_hp = ox.maximum_hp = 110
    ox.saving_throws["CON"] = 5
    cells = owner.turn_flags[field.PICKUPS]
    assert list(cells.values()) == [["Fire"], ["Wood"], ["Metal"]]
    cp = h.amount(engine, h.ME, "cp")
    h.use(engine, "Let It Hang", h.FOE)
    assert owner.turn_flags[field.TIMER]["stage"] == 0

    def strike(rolls, hp):
        left = h.script(engine, rolls)
        h.use(engine, "Reaping Stroke", h.FOE)
        assert ox.current_hp == hp, (left, [(e.event_type, str(e.payload)[:160]) for e in engine.events[-12:]])
        assert not left, left

    def next_turn(stage):
        engine.end_turn()
        assert owner.turn_flags[field.TIMER]["stage"] == stage
        engine.end_turn()
        assert engine.state.current_actor_id == h.ME

    strike([13, 5, 6, 3, 5, 6], 87)
    assert ac_now(engine, ox) == 14 and ac_now(engine, owner) == 15
    next_turn(1)
    start = owner.position
    owner.position = needle.position_of(next(iter(cells)))
    zones.on_moved(engine, owner, start, owner.position)
    owner.position = start
    strike([7, 4, 7, 2, 6, 3, 8, 14], 53)
    assert engine._effective_speed(owner) == 45
    next_turn(2)
    strike([3], 53)
    next_turn(3)
    strike([16, 1, 5, 4, 4, 5, 5, 5, 5, 5, 4, 4, 4, 4, 3], 0)
    assert h.amount(engine, h.ME, "cp") == cp - 4
    assert cells[needle.cell_id(ox.position)] == ["Earth"]
def test_lots_and_promises_are_spent_only_at_commit(tmp_path):
    from factory_authoring.owner_items import OwnerItemStore
    from tests import h1_support as h

    herb = dict(name="Pear", step=4, quality="Pure", phase="Earth", temper=1, virtue="Mends")
    record = {"lots": [herb], "harvest": {"promises": ["Ox"]}}
    play([], record)("seal", indices=[0])
    items = [dict(kind="trades", record=record, item_uid="trades", name="Trades")]
    store = OwnerItemStore(tmp_path)
    store._save("h1", items)
    ids = ["tianxia.talent.harvesting_gathering." + name for name in ("given_not_taken", "keep_the_root_alive")]
    engine = h.duel(ids, cl=31, owner_items=items, ally_mids=[])
    owner = engine.state.actors[h.ME]
    assert owner.resources["resource:item.harvest.pure_lot"] == 1
    assert owner.resources["resource:item.harvest.perfect_lot"] == 0
    assert owner.resources["resource:item.harvest.beast_promise"] == 1
    option = next(c for c in engine.legal_candidates() if c.display_name.startswith("Given, Not Taken"))
    events = h.use(engine, option.display_name)
    assert any(e.event_type == "SUMMON_APPEARED" for e in events)
    assert store.items("h1") == items
    store.record_uses(events)
    saved = store.items("h1")[0]["record"]
    assert saved["harvest"]["promises"] == [] and saved["lots"] == [herb]
    h.ready(engine)
    events = h.use(engine, "Keep the Root Alive: Pure Lot", h.ALLY)
    store.record_uses(events)
    saved = store.items("h1")[0]["record"]
    assert not saved["lots"]


def test_returning_to_a_beast_keeps_the_gift_clock_and_promise():
    record = {"lots": []}
    rolls = [1, 1, 13, 50, 13, 13]
    act = play(rolls, record, talents=["Given, Not Taken"])
    act("find", name="Ox", creature="Monstrosity", level=12, guardian=1)
    for i in range(3):
        act("pull")
        act("stop")
        act("find", name="Kettle-moss", guardian=1)
        act("find", name="Ox", creature="Monstrosity", level=12)
        assert view(record, dict(cl=12, pb=4, gathering=9))["source"]["gone"]
        if i < 2:
            act("advance", days=183)
    assert record["harvest"]["promises"] == ["Ox"]
    assert [lot["quality"] for lot in record["lots"]] == ["Pure"] * 3
    assert not rolls


def test_one_order_takes_three_leads_and_every_price():
    record = {"lots": []}
    rolls = [19, 1, 19, 2, 19, 3, 1, 8]
    act = play(rolls, record)
    act("order", name="Grandmother Ginger")
    for _ in range(3):
        act("ask")
    assert len(act("go")["prices"]) == 2
    assert act("settle_price")["pay"] == {"gt": 1000} and not record["lots"]
    act("settle_price")
    assert record["lots"][0]["name"] == "Grandmother Ginger" and not rolls
    assert act("use", name="Grandmother Ginger")["rest"] == "long"


def test_the_land_collects_and_a_year_beside_a_plant_cures_it():
    record = {"lots": [], "harvest": {"accounts": {"home": -6}}}
    act = play([1, 3, 12], record)
    act("find", name="Ox", creature="Monstrosity", level=12, dead=True, hunted=True)
    h = record["harvest"]
    assert h["accounts"]["home"] == 0 and h["leaf"]["step"] == 3
    h["cuttings"] = [dict(h["leaf"], kind="plant", years=100)]
    act("leave", index=0)
    act("advance", days=364)
    assert h["leaf"]
    act("advance", days=1)
    assert "leaf" not in h


@pytest.mark.parametrize("cl", [12, 20])
def test_a_whole_fight_against_an_ordinary_cultivator(cl):
    """The computer plays both. The harvester uses what its chapter gives it, and the fight ends."""
    from combat.gate4_context import build_decision_context
    from combat.gate4_controller import LocalDeterministicController
    from combat.gate4_policy import PolicyLibrary
    from tests import h1_support as h

    rows = json.loads((h.ROOT / "catalog_authority/cat3/generated/catalog_authority.v1.json").read_text())["talents"]

    def talents(aspect):
        return [row["canonical_talent_id"] for row in rows if row["owning_canonical_aspect_id"] == "tianxia.aspect." + aspect
                and row["minimum_cl"] <= cl and row["canonical_talent_id"] in h.mechanics()]

    lots = [dict(name="Pear", step=4, phase="Earth", temper=1, virtue="Mends", quality=q, sealed=None) for q in ("Pure", "Perfect")]
    trades = dict(kind="trades", item_uid="trades", name="Trades", record={"lots": lots, "harvest": {"rank": 2, "promises": ["Ox"]}})
    both = [
        h.bundle([BASE + "READ_THE_SIGN", BASE + "REAPING_STROKE", *talents("harvesting_gathering")], cl=cl, score=18, owner_items=[trades]),
        h.bundle(["FIRE_BASE_IGNITE", "FIRE_BASE_CONFLAGRATION", *talents("fire")], actor_id=h.FOE, cl=cl, score=18),
    ]
    engine = h.Gate4ControllerEngine(h.ROOT, match_seed="harvest", typed_bundles=both, roster_setup={
        "primary_actor_ids": [h.ME, h.FOE], "surprised": [], "team_by_actor": {h.ME: "team:a", h.FOE: "team:b"},
        "starting_positions": {h.ME: {"x": 3, "y": 6}, h.FOE: {"x": 9, "y": 6}}})
    h.finish_direct_setup(engine)
    for actor in engine.state.actors.values():
        actor.maximum_hp = actor.current_hp = 40 + 10 * cl
    policy, controller, used = PolicyLibrary(h.ROOT).fallback(), LocalDeterministicController(), set()
    for _ in range(400):
        if engine.state.terminal_result:
            break
        context = build_decision_context(engine, policy, for_ai=True)
        intent = controller.choose_primary_action(context).intent
        chosen = next(c for c in context.legal_candidates if c.candidate_id == intent.candidate_id)
        if chosen.actor_id == h.ME:
            used.add(chosen.display_name.split(" — ")[0])
        engine.execute_intent(intent)
    assert engine.state.terminal_result and engine.state.round_number <= 12
    assert len(used & {row["display_name"] for row in rows if row["owning_canonical_aspect_id"].endswith("harvesting_gathering")}) >= 2, used
