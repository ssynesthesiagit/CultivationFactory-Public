from combat import furnace
from combat.trades import alchemy as al


def rolls(*values):
    stream = iter(values)

    def dice(n, sides):
        result = [next(stream) for _ in range(n)]
        assert all(1 <= x <= sides for x in result)
        return result

    return dice


def mei():
    sheet = {
        "identity": {"cultivation_level": 11, "proficiency_bonus": 4, "key_ability": "INT", "name": "Mei"},
        "ability_scores_and_statistics": {"abilities": [{"ability": "INT", "score": 20}]},
        "aspects_and_talents": {
            "aspect_record_ids": ["tianxia.aspect.alchemy"],
            "learned_talent_record_ids": [
                "tianxia.talent.alchemy.pill_spirit_creation_advanced_pill_forging_core_recipes_realm_evolution"
            ],
        },
    }
    record = {
        "lots": [
            dict(name=name, phase=phase, step=step, temper=temper, virtue=v, quality="Normal")
            for name, phase, step, temper, v in [
                ("Seam-gum pine", "Wood", 3, 1, "Mends"),
                ("river otter's gall", "Water", 2, 1, "Opens"),
                ("creek jade", "Earth", 2, -1, "Shows"),
                ("tumble-sage", "Fire", 2, 1, "Carries"),
            ]
        ]
    }
    a = al._state(record, sheet)
    a["fires"].append(dict(name="Snow That Burns", stage=3, kept=[], hungry=0, fed=0, out=0, eats="Stills"))
    al._deed(a, 4)
    al.furnace(record, sheet, rolls(), step=3)
    return record, sheet


def cook(*values):
    r, s = mei()
    d = rolls(14, *values)
    assert al.fire(r, s, d, seats=[0, 1, 2, 3], high=True, flame=0)["hours"] == 4
    covered = al.assistant(r, s, d, late=True, cp=4)
    assert covered["dc"] == 22 and covered["lean"] == 0 and covered["success"] is None
    assert "check" not in al.view(r, s)["work"]
    lid = al.lid(r, s, d, lift=True)
    assert lid["check"]["total"] == 28 and lid["choices"][2] == 17
    return r, s, al.last(r, s, d, want=2, refined="power")


def test_bright_swallow():
    r, s, result = cook(13)
    assert result["last"]["total"] == 18 and result["ap"] == 75
    p = result["pill"]
    assert p["lines"] == 5 and p["band"] == "Bright" and p["price"] == 200
    assert p["strength"] == "Strong" and p["dice"] == [9, 8] and p["bonus"] == 8
    assert p["road"] == "Carries" and "Deafened" in p["effect"]
    assert [l["pinches"] for l in r["lots"]] == [4, 4, 4]


def test_last_roll_crack():
    r, s, result = cook(6, 2, 4, 5)
    assert result["last"]["total"] == 11 and result["backlash"] == [2, 4, 5]
    assert r["alchemy"]["furnace"]["cracks"] == 1 and not r["alchemy"]["pills"]


def fight():
    from tests import athletics_sweep_support as s

    r, _, _ = cook(13)
    al.belt(r, mei()[1], rolls(), pill=0)
    sheet = s._sheet("tianxia.aspect.alchemy", ["tianxia.talent.alchemy.lid_down"], s.BOW_KIT, cl=11, dc=17)
    sheet["ability_scores_and_statistics"]["abilities"][0]["modifier"] = 5
    b = s.compile_character(
        sheet, actor_id=s.ME, owner_items=[dict(kind="trades", item_uid="trades", name="Trades", record=r)]
    )
    from tests.h1_support import ALLY, finish_direct_setup

    e = s.Gate4ControllerEngine(
        s.ROOT,
        match_seed="MEI",
        typed_bundles=(b, s.foe_bundle(cl=11), s.foe_bundle(ALLY, cl=11)),
        roster_setup={
            "primary_actor_ids": [s.ME, s.FOE, ALLY],
            "team_by_actor": {s.ME: "team:a", ALLY: "team:a", s.FOE: "team:b"},
            "starting_positions": {s.ME: {"x": 3, "y": 6}, s.FOE: {"x": 4, "y": 6}, ALLY: {"x": 17, "y": 6}},
        },
    )
    finish_direct_setup(e)
    e.state.current_slot_index = e.state.initiative_order.index(s.ME)
    e.state.current_actor_id = s.ME
    e._system_start_turn()
    s._foe(e).maximum_hp = s._foe(e).current_hp = 160
    e.state.actors[ALLY].maximum_hp = 100
    s._use(e, "Field Furnace at 4,5", None)
    assert furnace._pot_on_map(e, s._me(e)).current_hp == 55
    return e


def test_two_turns():
    from tests import athletics_sweep_support as s
    from tests.h1_support import script, use

    e = fight()
    me, foe = s._me(e), s._foe(e)
    foe.saving_throws["DEX"] = 3
    queue = script(e, [9, 4, 6, 7, 2, 3, 5])
    use(e, "Field Formula: Corrosive Dregs", s.FOE, s.ME)
    assert not queue and foe.current_hp == 128 and me.resources[furnace.BOIL] == 1, (foe.current_hp, queue, me.resources)
    assert e._effective_speed(foe) == foe.speed_ft - 10
    e.state.round_number += 1
    e._system_start_turn()
    assert me.resources[furnace.BOIL] == 2
    queue = script(e, [11, 2, 5, 6, 1, 4, 4])
    use(e, "Field Formula: Corrosive Dregs", s.FOE, s.ME)
    # Chapter line 446 ends the coat before this turn. The build example carries it over.
    assert not queue and foe.current_hp == 101 and me.resources[furnace.BOIL] == 3, (foe.current_hp, queue, me.resources)
    assert any(c.data.get("label") == "Fever" for c in foe.conditions.values())
    from tests.h1_support import ALLY

    bo = e.state.actors[ALLY]
    bo.current_hp = 12
    script(e, [4, 4, 4, 4, 5, 5, 5, 5, 5])
    use(e, "Belt: Seam-gum pine", ALLY, s.ME)
    assert bo.current_hp == 61 and me.resources[furnace.BOIL] == 3


def test_lid():
    from tests import athletics_sweep_support as s
    from tests.h1_support import script

    e = fight()
    script(e, [1])
    s._use(e, "Lid Down")
    assert furnace._inside(e, s._foe(e))


def test_furnace_break_returns_prisoner_and_spends_a_crack():
    from combat import objects, typed_executor
    from tests import athletics_sweep_support as s
    from tests.h1_support import script

    e = fight()
    script(e, [1])
    s._use(e, "Lid Down")
    me, foe = s._me(e), s._foe(e)
    pot = furnace._pot_on_map(e, me)
    assert typed_executor.absent(foe)
    objects.deal(e, foe, pot, [(70, "BLUDGEONING")], "test:break")
    assert not typed_executor.absent(foe)
    assert me.resources[furnace.BELT + "crack"] == 0
    assert not any(c.condition_id.endswith(".restrained") for c in foe.conditions.values())


def test_selling_and_catching_a_whole_pill():
    r, s = mei()
    a = r["alchemy"]
    for l in r["lots"]:
        l.update(step=4, temper=0)
    al.furnace(r, s, rolls(), step=4)
    al.fire(r, s, rolls(), seats=[0, 1, 2, 3])
    al.assistant(r, s, rolls(20), cp=4)
    al.lid(r, s, rolls(), lift=False)
    storm = al.last(r, s, rolls(20), want=3)
    assert storm["lines"] == 8 and storm["bolts"] == 2
    wake = al.tribulation(r, s, rolls(), bearer="furnace")
    assert a["furnace"]["cracks"] == 2 and wake["pill"]["lines"] == 9
    assert not a["pills"]
    al.catch(r, s, rolls(17))
    sale = al.sell(r, s, rolls(), place="Home", pill=0)
    assert sale["price"] == 5000 and sale["currency"] == "GT"


def test_monthly_fire_and_cure():
    r, s = mei()
    a = r["alchemy"]
    al.advance(r, s, rolls(), days=30)
    assert a["fires"][0]["hungry"] == 1
    al.advance(r, s, rolls(), days=60)
    assert not a["fires"]
    al.illness(r, s, rolls(5, 2), name="Widower's Winter")
    assert al.fingers(r, s, rolls(20))["facts"] == {"phase": "Earth", "step": 3, "temper": 1}
    a["pills"].append(dict(phase="Wood", step=3, lean=-1, virtue="Mends"))
    assert al.cure(r, s, rolls(), pill=0)["exhaustion_days"] == 7


def test_belt_commits_keep_the_other_loop():
    r, s, _ = cook(13)
    a = r["alchemy"]
    al.belt(r, s, rolls(), pill=0)
    al.rest(r, s, rolls(), long=True, pages=[0])
    assert [p["lines"] for p in a["belt"]] == [5, 1]
    items = [dict(kind="trades", record=r)]
    furnace.settle(items, furnace.BELT + "loop.0")
    assert [p["loop"] for p in a["belt"]] == [1]
    furnace.settle(items, furnace.BELT + "loop.1")
    assert not a["belt"]


def test_prisoner_burns_and_repeats():
    from tests import athletics_sweep_support as s
    from tests.h1_support import script

    e = fight()
    foe = s._foe(e)
    script(e, [1])
    s._use(e, "Lid Down")
    e.state.current_slot_index = e.state.initiative_order.index(s.FOE)
    e.state.current_actor_id = s.FOE
    before = foe.current_hp
    script(e, [2, 3, 4, 5, 6, 7, 8, 1])
    e._system_start_turn()
    assert foe.current_hp == before - 36, (before, foe.current_hp)
    script(e, [20])
    e._expire_typed_for_checkpoint("END_OF_TURN", s.FOE)
    assert not furnace._inside(e, foe)
    assert not any(c.condition_id.endswith(".restrained") for c in foe.conditions.values())


def test_owner_store_only_spends_a_committed_belt_use(tmp_path):
    from tests import athletics_sweep_support as s
    from tests.h1_support import ALLY, use
    from factory_authoring.owner_items import OwnerItemStore

    e = fight()
    r, sheet, _ = cook(13)
    al.belt(r, sheet, rolls(), pill=0)
    store = OwnerItemStore(tmp_path)
    store._save("sweep", [dict(kind="trades", record=r)])
    s._ready(e)
    e.state.actors[ALLY].current_hp = 1
    events = use(e, "Belt: Seam-gum pine", ALLY, s.ME)
    assert furnace.carried(store.items("sweep"))["belt"]
    store.record_uses(events)
    assert not furnace.carried(store.items("sweep"))["belt"]


def test_a_sealed_cup_cannot_leak_a_failed_roll():
    r, s = mei()
    al.fire(r, s, rolls(), seats=[0, 1, 2, 3], high=True)
    al.assistant(r, s, rolls(1), late=True)
    al.lid(r, s, rolls(), lift=False)
    assert "check" not in al.view(r, s)["work"]
    result = al.last(r, s, rolls(1, 2, 3), want=3)
    assert result["backlash"] == [1, 2, 3] and "last" not in result


def test_burned_twice_and_nine_or_nothing():
    r, s = mei()
    s["aspects_and_talents"]["cultivation_insight_record_ids"] = ["insight.burned-twice", "insight.nine-or-nothing"]
    al.fire(r, s, rolls(), seats=[0, 1, 2, 3], high=True, flame=0)
    al.assistant(r, s, rolls(14), late=True, cp=4)
    assert al.lid(r, s, rolls(), lift=True)["choices"][4] == 27
    result = al.last(r, s, rolls(6), want=2)
    assert result["pill"]["lines"] == 1 and not r["alchemy"]["furnace"]["cracks"]


def stocked(sheet, step, fire):
    """A record with a furnace, a strange fire and a belt of pills cooked by playing the acts."""
    record, d = {"lots": []}, lambda n, sides: [(sides + 1) // 2 + 2] * n
    a = al._state(record, sheet)
    al.furnace(record, sheet, d, step=step)
    a["fires"].append(dict(name=fire, stage=3, kept=[], hungry=0, fed=0, out=0, eats="Mends"))
    lot = lambda v, phase: dict(name=f"{v} {phase}", phase=phase, step=step, temper=0, virtue=v, quality="Normal")
    for virtue, road in [("Mends", "Mends"), ("Kills", "Kills"), ("Hardens", "Mends"), ("Turns", "Mends")]:
        record["lots"] = [lot(virtue, "Wood"), lot("Stills", "Water"), lot("Mends", "Metal"), lot(road, "Earth")]
        al.fire(record, sheet, d, seats=[0, 1, 2, 3], name=f"{virtue} pill")
        al.assistant(record, sheet, d, cp=3)
        al.lid(record, sheet, d, lift=True)
        al.last(record, sheet, d)
        al.belt(record, sheet, d, pill=0)
    return record


def whole_fight(catalog_environment, folder, level, step, fire):
    """An alchemist from creation, with a new talent, Insight and version chosen there, against an ordinary cultivator; the computer plays both."""
    from pathlib import Path

    from app.api import create_app
    from combat.factory_compiler import compile_character
    from combat.gate5_service import CombatService
    from creation import core, sheet as sheets
    from factory_authoring.owner_items import OwnerItemStore

    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    made = lambda who, level, **choices: sheets.grown(rules, core.fill(rules, dict(id="x", name=who, level=level, power="heroic", choices=dict(
        path=["tianxia.path.qi_cultivation"], **choices)), seed=5), who)[0]
    cook = made("cook", level, aspect=["tianxia.aspect.alchemy"], versions=["version.alchemy.poison_furnace"],
                **{"talent:9": ["tianxia.talent.alchemy.kept_in_the_cheek"], "rise:12": ["insight.burned-twice"]})
    block = cook["aspects_and_talents"]
    assert {"version.alchemy.poison_furnace", "tianxia.talent.alchemy.kept_in_the_cheek"} <= {*block["learned_talent_record_ids"]}
    assert "insight.burned-twice" in block["cultivation_insight_record_ids"]
    item = dict(kind="trades", item_uid="trades", name="Trades", record=stocked(cook, step, fire))
    me, foe = "actor:factory.cook", "actor:factory.foe"
    service = CombatService(Path(__file__).resolve().parents[1], folder)
    OwnerItemStore(service.userdata_root / "owner_items")._save("cook", [item])
    match = service._finish_factory_match(
        [compile_character(cook, actor_id=me, owner_items=[item]), compile_character(made("foe", level, aspect=["tianxia.aspect.athletics"]), actor_id=foe)],
        [me, foe], {me: "team:factory", foe: "team:opponents"}, {me: {"x": 3, "y": 6}, foe: {"x": 8, "y": 3}},
        service.factory_arena("battlefield:factory_pillar_arena", include_retired=True), [me], [foe], control_modes=None,
        match_seed="A", display_name="x", maximum_rounds=3)["match_id"]  # fmt: skip
    while not (state := service._load_session(match).engine.state).terminal_result:
        service.local_step(match)


def test_an_alchemist_of_level_12_fights_to_the_end(catalog_environment, tmp_path):
    whole_fight(catalog_environment, tmp_path, 12, 3, "Snow That Burns")


def test_an_alchemist_of_level_20_fights_to_the_end(catalog_environment, tmp_path):
    whole_fight(catalog_environment, tmp_path, 20, 4, "The Drowned Sun")


def bearer(**state):
    """A fight for an alchemist of CL 12 whose record says this."""
    from tests import athletics_sweep_support as s

    r, sheet = mei()
    r["alchemy"].update(state)
    sheet = s._sheet("tianxia.aspect.alchemy", [], s.BOW_KIT, cl=12, dc=17)
    b = s.compile_character(sheet, actor_id=s.ME, owner_items=[dict(kind="trades", item_uid="trades", name="Trades", record=r)])
    return s._engine(b)


def test_a_burst_furnace_and_too_many_pills_come_along_into_a_fight():
    from tests import athletics_sweep_support as s
    from tests.h1_support import use

    e = bearer(impurity=12, burns=["Wood", "Fire", "Earth", "Metal", "Water"])
    me = s._me(e)
    plain = s._me(bearer())
    assert me.armor_class == plain.armor_class + 2 and me.maximum_hp == plain.maximum_hp + 12 and me.speed_ft == plain.speed_ft - 5
    me.resources = {k: 0 if k.endswith(("cp", "stamina")) else v for k, v in me.resources.items()}
    use(e, "The Hollow Fills", s.ME, s.ME)
    assert sum(v for k, v in me.resources.items() if k.endswith(("cp", "stamina"))) == 8
    use(e, "Eat a raw Rare Lot", s.ME, s.ME)


def test_every_fire_bites_what_a_formula_hurts():
    from tests import athletics_sweep_support as s
    from tests.h1_support import use

    for fire in ("The Marsh Candle", "The Judge's Lamp"):
        e = bearer(fires=[dict(name=fire, stage=3, kept=[], hungry=0, fed=0, out=0, eats="Mends")])
        s._foe(e).saving_throws["DEX"] = -30
        s._foe(e).maximum_hp = s._foe(e).current_hp = 160
        events = use(e, "Field Formula: Corrosive Dregs", s.FOE, s.ME)
        assert sum(x.event_type == "DAMAGE_COMMITTED" for x in events) == 2 and s._legal(e)


def test_a_pill_makes_a_beast_of_you():
    from tests import athletics_sweep_support as s
    from tests.h1_support import use

    r, sheet = mei()
    lot = dict(name="shed snakeskin", phase="Water", step=3, temper=0, virtue="Turns", quality="Normal")
    r["lots"] = [lot, dict(lot, virtue="Stills"), dict(lot, virtue="Mends"), dict(lot, virtue="Mends")]
    d = lambda n, sides: [(sides + 1) // 2 + 2] * n
    al.fire(r, sheet, d, seats=[0, 1, 2, 3], name="Old skin")
    al.assistant(r, sheet, d, cp=3)
    al.lid(r, sheet, d, lift=True)
    al.last(r, sheet, d)
    al.belt(r, sheet, d, pill=0)
    e = bearer(belt=r["alchemy"]["belt"])
    use(e, "Belt: Old skin", s.ME, s.ME)
    assert any(c.data.get("unarmed_die") for c in s._me(e).conditions.values())


def test_a_named_pill_says_how_long_it_lasts():
    r, sheet = mei()
    r["lots"] = [dict(x, step=1, quality="Normal") for x in al.RULES["recipes"]["The Goat Follows You"]["seats"]]
    al.page(r, sheet, rolls(), name="The Goat Follows You")
    al.fire(r, sheet, rolls(), seats=[0, 1, 2, 3])
    al.assistant(r, sheet, rolls(15))
    al.lid(r, sheet, rolls(), lift=True)
    al.last(r, sheet, rolls())
    eaten = al.eat(r, sheet, rolls(), pill=0)
    assert eaten["hours"] == 8 and eaten["beast_ceiling"] == 4 and eaten["message"].endswith("stays.")


def test_the_workshop_page_words_every_lot_and_hides_what_is_not_found():
    r, sheet = mei()
    rows = al.offers(r, sheet, "seat:0")
    assert [row["index"] for row in rows] == [0, 1, 2, 3] and all(row["words"] for row in rows)
    assert al.offers(r, sheet, "mend")[0] == dict(index=0, fits=False, words="The furnace wants Metal or Earth, Rare.")
    lot = al.view(r, sheet)["lots"][0]
    assert lot["as_lord"] == dict(known=False, words="You haven't cooked anything that mends yet.") and lot["as_envoy"]["known"] is False
    assert al.view(r, sheet, open_book=True)["lots"][0]["as_lord"]["known"]
