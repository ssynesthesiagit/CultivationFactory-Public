import json
import re

import pytest

from combat.trades import formations as f


def rolls(*values):
    stream = iter(values)

    def dice(n, sides):
        result = [next(stream) for _ in range(n)]
        assert all(1 <= x <= sides for x in result)
        return result

    return dice


BO = dict(
    identity=dict(cultivation_level=12, proficiency_bonus=4, key_ability="INT"),
    ability_scores_and_statistics=dict(abilities=[dict(ability="INT", modifier=5)]),
)


F = "tianxia.talent.formations."


def start():
    record = {"lots": []}
    f.kit(record, BO, rolls(), name="The Cord", kind="flags", phase="Fire", virtue="Kills")
    return record


def test_tomb_and_flag():
    r = start()
    party = [dict(name="Bo", dex=2), dict(name="Lan", dex=4)]
    d = rolls(5, 2, 14, 3, 5, 6, 9, 4, 7, 2, 15, 4, 7, 2, 6, 1, 5, 4, 4, 3, 15, 2, 4, 7, 5, 8, 4, 11, 13, 1, 16)
    f.enter(r, BO, d, place="Tomb", step=3, party=party)
    assert f.read(r, BO, d)["known"] == {"0": "View", "backwards": True}
    assert f.door(r, BO, d, right=3)["gate"] == "Open"
    assert f.read(r, BO, d)["known"] == {}
    harm = f.door(r, BO, d, right=0)
    assert [p["damage"] for p in harm["party"]] == [13, 6]
    life = f.door(r, BO, d, right=1)
    assert life["eye"] and [p["healing"] for p in life["party"]] == [12, 11]
    loot = f.eye(r, BO, d, act="rob")
    assert not loot["page"] and loot["total"] == 24
    assert [(l["phase"], l["virtue"]) for l in loot["lots"]] == [("Metal", "Kills"), ("Water", "Hides")]
    assert f.feed(r, BO, d, index=1)["weight"] == 6
    assert f.feed(r, BO, d)["weight"] == 7
    assert f.feed(r, BO, d)["request"]["name"] == "Blood"
    assert f.feed(r, BO, d, action="pay")["next_dc"] == 27
    assert r["formations"]["payments"][0]["max_hp"] == -8
    assert f.feed(r, BO, d, action="pull")["weight"] == 10


def test_discovery_and_circle():
    layout = {g: f.lot(1, p, "Mends") for g, p in zip(f.GATES, f.PHASES)}
    layout["View"]["virtue"] = "Kills"
    for phases in (f.PHASES, f.PHASES[::-1]):
        for l, p in zip(layout.values(), phases):
            l["phase"] = p
        result = f.balance(layout)
        assert result["closed"] and result["crossings"] == ["The Knife Pays the Doctor"]
        assert not f.balance(layout, ["View"])["closed"]


def test_lost_ground():
    r = start()
    r["lots"].append(f.lot(3, "Earth", "Shows"))
    result = f.feed(r, BO, rolls(1, 6, 4, 2), index=1, party=[dict(name="Lan", hp=2, str=4)])
    assert "burned" not in result and f.view(r, BO)["sites"]["Camp"]["lodged"] == "Death"
    page = f.view(r, BO)
    assert page["body"][0]["name"] == "Death lives in you" and page["panel"]["stop"] is None


def test_nine_squares_protects_fed_stones():
    r = start()
    d = rolls(19, 4)
    f.squares(r, BO, d, opponent=BO, stakes="the tap")
    f.squares(r, BO, d, first=0, paint=("Water", "Metal"))
    for i, p in [(4, "Earth"), (0, "Fire"), (5, "Fire")]:
        f.squares(r, BO, d, cell=i, phase=p)
    assert not f.squares(r, BO, d, cell=3, phase="Wood")["taken"]
    assert f.squares(r, BO, d, cell=6, phase="Metal")["taken"] == [3]


def test_open_gates_in_compiled_fight():
    from tests.h1_support import duel, ME, FOE, give, use, ready, script, amount, mechanics
    from combat import zones, objects

    r = start()
    f.arrange(r, BO, rolls(), lots={"Harm": 0}, flags={})
    e = duel(
        [k for k in mechanics() if k.startswith("FORMATIONS_BASE_")],
        cl=7,
        dc=15,
        owner_items=[dict(kind="trades", record=r, item_uid="trades", name="Trades")],
    )
    give(e, ME, qi=20)
    ready(e)
    foe = e.state.actors[FOE]
    hp = foe.current_hp
    use(e, "Set Array: Locking Gate at 1,6")
    assert amount(e, ME, "qi") == 17
    z = next(z for z in e.state.zones.values() if z.active)
    assert foe.current_hp == hp
    eye = next(obj for obj in e.state.objects.values() if obj.component["name"] == "Array Eye")
    assert eye.current_hp == 26
    script(e, [2, 5, 6])
    zones.on_turn_start(e, foe)
    assert hp - foe.current_hp == 15
    objects.deal(e, foe, eye, [(12, "FORCE")], "test:blow")
    assert e.state.objects[eye.object_id].current_hp == 26
    node = e.state.objects[z.trigger_profile["ring"]["nodes"]["Harm"]]
    objects.deal(e, foe, node, [(20, "FORCE")], "test:blow")
    assert "Harm" not in z.trigger_profile["ring"]["active"]
    foe.position = z.center.model_copy(update={"x": 2, "y": 5})
    objects.deal(e, foe, eye, [(12, "FORCE")], "test:blow")
    assert e.state.objects[eye.object_id].current_hp == 14


def test_crooked_floor_and_committed_flag(tmp_path):
    from tests.h1_support import duel, ME, FOE, give, use, ready, mechanics, script
    from combat import zones, objects
    from factory_authoring.owner_items import OwnerItemStore

    r = start()
    r["formations"]["set"]["flags"]["0"] = f.lot(2, "Earth", "Kills")
    f.arrange(r, BO, rolls(), lots={}, flags={"Block": 0})
    items = [dict(kind="trades", record=r, item_uid="trades", name="Trades")]
    store = OwnerItemStore(tmp_path)
    store._save("h1", items)
    e = duel([k for k in mechanics() if k.startswith("FORMATIONS_BASE_")], cl=7, dc=15, owner_items=items)
    give(e, ME, qi=20)
    ready(e)
    foe = e.state.actors[FOE]
    use(e, "Set Array: Crooked Floor at 3,5")
    z = next(z for z in e.state.zones.values() if z.active)
    assert "slide" in z.trigger_profile
    script(e, [2])
    zones.on_turn_start(e, foe)
    assert any(c.data.get("rule", {}).get("speed_zero") for c in foe.conditions.values()), str(foe.conditions)[
        :300
    ]
    node = e.state.objects[z.trigger_profile["ring"]["nodes"]["Block"]]
    objects.deal(e, foe, node, [(20, "FORCE")], "test:break")
    assert "torn" not in store.items("h1")[0]["record"]["formations"]
    store.record_uses(e.events)
    assert store.items("h1")[0]["record"]["formations"]["torn"] == ["0"]
    script(e, [1])
    use(e, "Crooked Floor", FOE)
    assert not e.state.actors[ME].bonus_action_available


def test_vein_month_and_restitution():
    r = start()
    sheet = dict(BO, aspects_and_talents={"learned_talent_record_ids": ["talent#vein_tapping_anchors"]})

    def act(action, *values, place="Town", **kw):
        return f.vein(r, sheet, rolls(*values), place=place, action=action, **kw)

    assert act("survey", 88, 15, 2, 3)["vein"]["phase"] == "Fire"
    assert act("tap", 10)["success"]
    f.advance(r, sheet, rolls(), days=30)
    assert act("month", 10, 2)["poor"] == 2
    assert act("settle", accept=True, sleepers=["Bo"])["ap"] == {"Bo": 75}
    assert act("cut", 12)["lss"] == 15
    assert r["formations"]["dead"] == {"Town": 2}
    act("survey", 90, 18, 3, 1, place="Hill")
    act("bend", 16, place="Hill", destination="Town", miles=5)
    assert not r["formations"]["dead"]


def test_page_keeps_first_stage_after_a_failed_extension():
    r = start()
    r["lots"] += [f.lot(2, "Earth", "Opens") for _ in range(4)]
    f.arrange(r, BO, rolls(), lots={g: i for i, g in enumerate(f.GATES[:5])}, flags={})
    for _ in range(3):
        f.victory(r, BO, rolls())
    assert f.write(r, BO, rolls(6), name="Mill", gates=f.GATES[:3])["success"]
    assert not f.write(r, BO, rolls(8), name="Mill", gates=f.GATES[3:5])["success"]
    page = r["formations"]["known"]["Mill"]
    assert page["step"] == 1 and len(page["lots"]) == 3 and not r["formations"]["arrangement"]


def test_clock_turns_before_touch_and_a_named_gate_reaches_the_enemy():
    from tests.h1_support import duel, ME, FOE, give, use, ready, mechanics, script, amount
    from combat import zones

    r = start()
    f.witness(r, BO, rolls(), deed="two")
    name = "The Butcher's Clock"
    f.diagram(r, BO, rolls(), action="find", name=name)
    f.diagram(r, BO, rolls(12), action="learn", name=name)
    f.diagram(r, BO, rolls(), action="ready", names=[name])
    e = duel(
        [k for k in mechanics() if k.startswith("FORMATIONS_BASE_") or k.endswith(".name_the_gate")],
        cl=31,
        dc=20,
        owner_items=[dict(kind="trades", record=r, item_uid="trades", name="Trades")],
    )
    give(e, ME, qi=30)
    ready(e)
    use(e, "Set Array: Locking Gate at 1,6")
    z = next(z for z in e.state.zones.values() if z.active and "ring" in z.trigger_profile)
    ring = z.trigger_profile["ring"]
    assert amount(e, ME, "qi") == 20 and ring["rest"] == 0
    foe = e.state.actors[FOE]
    zones.on_turn_start(e, foe)
    assert ring["rest"] == 1 and ring["knows"][FOE] == ["Life"]
    before = foe.current_hp
    script(e, [1] + [1] * 28)
    use(e, "Name the Gate")
    assert before - foe.current_hp == 28  # the Death Gate, as a computer picks it


def table(talents, record=None, *, cl=12, dc=18, at=None, allies=0, answers=None):
    """The master (ME), ``allies`` with sabers and one foe on a map; ``answers`` are what the master's side says when asked."""
    from combat.gate4_engine import Gate4ControllerEngine
    from combat.gate4_models import ReactionDecision
    from tests.h1_support import ROOT, ME, FOE, bundle, finish_direct_setup, foe_bundle, give, mechanics, ready

    base = [k for k in mechanics() if k.startswith("FORMATIONS_BASE_")]
    items = [dict(kind="trades", record=record, item_uid="trades", name="Trades")] if record else None
    friends = [f"actor:factory.a{i}" for i in range(1, allies + 1)]
    sabers = ["tianxia.talent.sabers.forward_cut_entry_action_0_cp"]
    at = {ME: (3, 6), FOE: (4, 6)} | {a: (1 + i, 9) for i, a in enumerate(friends)} | (at or {})
    e = Gate4ControllerEngine(
        ROOT,
        match_seed="table",
        typed_bundles=(
            bundle([*talents, *base], cl=cl, dc=dc, owner_items=items, name="Mei"),
            *(bundle(sabers, actor_id=a, cl=cl, name=a[-2:]) for a in friends),
            foe_bundle(cl=cl),
        ),
        roster_setup=dict(
            primary_actor_ids=[ME, *friends, FOE],
            surprised=[],
            team_by_actor={**{a: "team:a" for a in (ME, *friends)}, FOE: "team:b"},
            starting_positions={a: dict(x=x, y=y) for a, (x, y) in at.items()},
        ),
    )

    def decide(q):
        options = list(q["legal_option_ids"])
        need = max(1, (q.get("extension_choice") or {}).get("minimum_selections", 1))
        said = next(([v] for k, v in (answers or {}).items() if q["reaction_source_id"].endswith("." + k)), options[:need])
        return ReactionDecision(
            checkpoint=q["checkpoint"],
            reactor_id=q["reactor_id"],
            reaction_source_id=q["reaction_source_id"],
            selection="USE",
            option_ids=tuple(said),
        ), None

    e.set_reaction_provider(decide)
    finish_direct_setup(e)
    e.state.current_slot_index = e.state.initiative_order.index(ME)
    e.state.current_actor_id = ME
    e._system_start_turn()
    foe = e.state.actors[FOE]
    foe.armor_class, foe.maximum_hp, foe.current_hp = 10, 2000, 2000
    give(e, ME, qi=30)
    ready(e)
    return e, foe


def until(e, who):
    from tests.h1_support import use

    while e.state.current_actor_id != who:
        use(e, "End turn", actor_id=e.state.current_actor_id)


def the_ring(e):
    z = next(z for z in reversed(e.state.zones.values()) if z.active and "ring" in z.trigger_profile)
    return z, z.trigger_profile["ring"]


def test_the_worked_example_in_play():
    """One round of a master of level 7: Harm, Life, the Pulse, and a Lot that Carries through three gates."""
    from tests.h1_support import ME, FOE, script, use

    r = start()
    r["formations"]["arrangement"] = {
        gate: dict(f.lot(step, phase, virtue), temper=temper)
        for gate, step, phase, virtue, temper in [
            ("Harm", 2, "Fire", "Kills", 1),
            ("Block", 2, "Earth", "Carries", 0),
            ("Death", 1, "Metal", "Shows", -1),
        ]
    }
    answers = dict(rest_gate="N", slide="NE", turn_ring="-1", directed_movement="south", step_0="cell:2,7", step_1="cell:1,8")
    e, foe = table([], r, cl=7, dc=15, at={ME: (3, 2)}, answers=answers)
    use(e, "Set Array: Crooked Floor at 1,6")
    z, ring = the_ring(e)
    assert ring["temper"] == 0 and sorted(ring["active"]) == ["Block", "Harm"]
    script(e, [1, 5, 6])
    until(e, FOE)
    assert foe.current_hp == 2000 - 19
    script(e, [3, 4])
    use(e, "Move to 2,5", actor_id=FOE)
    assert foe.current_hp == 2000 - 12
    until(e, ME)
    script(e, [1, 1, 20, 2, 7, 5, 3])
    use(e, "Crooked Floor", FOE)
    assert (foe.position.x, foe.position.y) == (1, 8)
    assert foe.current_hp == 2000 - 12 - 6 - 8 and set(ring["knows"][FOE]) == set(f.GATES)


def test_a_whole_country_is_a_ring():
    from tests.h1_support import FOE, mechanics

    territory = [k for k, row in mechanics().items() if "formations" in k and '"territory"' in json.dumps(row)]
    e, foe = table([F + "the_country_has_a_ring", *territory], start(), cl=36, dc=20)
    z, ring = the_ring(e)
    assert ring["country"] and not ring["nodes"]
    until(e, FOE)
    assert ring["knows"][FOE]


def test_people_are_gates():
    from tests.h1_support import FOE, script, use

    friends = {f"actor:factory.a{i}": at for i, at in enumerate([(5, 6), (4, 7), (4, 5), (5, 5)], 1)}
    r = start()
    f.drill(r, BO, rolls(), people=["a1", "a2", "a3", "a4"])
    e, foe = table([F + "stand_where_i_tell_you"], r, allies=4, at=friends)
    use(e, "Stand Where I Tell You", FOE)
    z, ring = the_ring(e)
    harm = next(who for who, gate in ring["people"].items() if gate == "Harm")
    until(e, harm)
    script(e, [20, 20] + [1] * 20)
    use(e, "Unarmed Strike", FOE, actor_id=harm)
    assert ring["knows"][FOE] == ["Harm"]


def test_a_gate_lives_in_the_master():
    from tests.h1_support import ME, FOE, attack

    r = start()
    r["formations"]["sites"]["Camp"] = dict(step=3, born=0, lodged="Harm", lost=[])
    e, foe = table([], r)
    until(e, FOE)
    attack(e, FOE, ME, bonus=30)
    assert foe.current_hp == 2000 - 4


def test_what_a_lot_would_do_there():
    r = start()
    sheet = dict(BO, identity=dict(BO["identity"], cultivation_level=20, proficiency_bonus=6))
    r["lots"] = [f.lot(3, "Metal", "Kills"), f.lot(2, "Fire", "Binds"), f.lot(3, "Earth", "Mends"), f.lot(2, "Wood", "Mends")]
    f.arrange(r, sheet, rolls(), lots={"Harm": 0})
    fire, earth, wood = f.offers(r, sheet, "Fright")
    binds = "Whoever fails takes 4 more Fire. It can't Dash, Disengage or teleport."
    assert fire["fits"] and fire["words"] == f"Weight 4. {binds} Silences Harm."
    assert earth["words"].endswith("Feeds Harm. Something answers across the Eye.")
    assert not wood["fits"] and wood["words"] == "Metal breaks the Wood beside it."
    assert f.offers(r, sheet, "Eye")[0]["words"] == "Only the ninth Lot goes under the Eye."
    f.arrange(r, sheet, rolls(), lots={"Fright": 1})
    page = f.view(r, sheet)["array"]
    harm = next(g for g in page["gates"] if g["gate"] == "Harm")
    assert harm["words"].startswith("5d8 Slashing, Dexterity save DC 20 for half.") and harm["fed"]
    assert page["answers"] and not any(row["known"] for row in page["crossings"])
    assert all(row["known"] for row in f.view(r, sheet, open_book=True)["array"]["crossings"])


def test_a_year_of_flags():
    """Three flags eat, the set opens its eyes, goes hungry, is stolen; every sentence is a plain one."""
    r, said = start(), []

    def high(n, sides):
        return [sides] * n

    def do(act, **kw):
        out = f.ACTS[act](r, BO, high, **kw)
        said.append(out["message"])
        return out

    for flag in range(3):
        r["lots"].append(f.lot(2, "Wood", "Mends"))
        do("feed", index=len(r["lots"]) - 1)
        panel = f.view(r, BO)["panel"]
        assert panel["so_far"] and panel["choices"][0]["chance"] == 60 and "weight 4" in panel["stop"]["gives"]
        do("feed", action="pull")
    spirit = f.view(r, BO)["set"]["spirit"]
    assert spirit["phase"] == "Wood" and spirit["wants"] == "It wants a Water Lot within thirty days."
    do("advance", days=95)
    assert "friends" in f.view(r, BO)["set"]["spirit"]["words"]
    r["lots"].append(f.lot(1, "Water", "Opens"))
    do("treat", index=len(r["lots"]) - 1)
    assert not r["formations"]["set"]["hungry"]
    do("arrange", flags={"Rest": 0, "Life": 1})
    gone = do("lose")["set"]
    assert not r["formations"]["arrangement"]
    do("gain", set=dict(gone, owner="Han"))
    assert f.view(r, BO)["set"]["owner"] == "Han"
    assert not [x for x in said if re.search(r"\d|[()\[\]]|the player", x)]


def whole_fight(tmp_path, cl):
    """A master with every talent of the Aspect up to ``cl`` against a fighter of the same level, the computer on both sides."""
    from combat.factory_compiler import TYPED_AUTHORITY
    from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
    from factory_authoring.owner_items import OwnerItemStore
    from tests.h1_support import ROOT, mechanics
    from tools.table_speed_probe import sheet

    levels = json.loads((ROOT / "catalog_authority/cat3/generated/catalog_authority.v1.json").read_bytes())["talents"]
    levels = {t["canonical_talent_id"]: t["minimum_cl"] for t in levels}
    people = tmp_path / "data/character_sheets"
    people.mkdir(parents=True)
    for name, aspects, key, pool in (("master", ["formations"], "INT", "Qi"), ("fighter", ["brute", "sabers"], "STR", "Stamina")):
        d = sheet()
        aspects = [f"tianxia.aspect.{a}" for a in aspects]
        own = [(k, row) for k, row in mechanics().items() if row.get("aspect_id") in aspects and "#" not in k]
        d["identity"].update(display_name=name, cultivation_level=cl, proficiency_bonus=2 + (cl - 1) // 4, key_ability=key)
        numbers = d["ability_scores_and_statistics"]
        next(a for a in numbers["abilities"] if a["ability"] == key).update(modifier=5, score=20)
        numbers["hit_points"]["maximum"] = 11 * cl
        numbers["primary_resource"] = dict(name=pool, maximum=2 * cl + 6)
        d["aspects_and_talents"] = dict(
            aspect_record_ids=aspects,
            learned_talent_record_ids=[k for k, row in own if levels.get(k, 99) <= cl],
            automatic_aspect_component_record_ids=[k for k, row in own if row["kind"] == "base_ability"],
        )
        (people / f"{name}.json").write_text(json.dumps(d))
    service = CombatService(ROOT, tmp_path / "data")
    r = start()
    r["formations"]["arrangement"] = {"Death": f.lot(3, "Metal", "Kills"), "Life": f.lot(3, "Wood", "Mends")}
    items = [dict(item_uid="trades", kind="trades", name="Trades", record=r)]
    OwnerItemStore(service.userdata_root / "owner_items")._save("master", items)
    foe = FACTORY_ACTOR_PREFIX + "fighter"
    match = service.create_factory_match(
        project_ids=["master"],
        opponent_actor_ids=[foe],
        control_modes={FACTORY_ACTOR_PREFIX + "master": "LOCAL_AUTO", foe: "LOCAL_AUTO"},
        match_seed="whole",
        maximum_rounds=4,
    )["match_id"]
    session = service._load_session(match)
    while session.engine.state.terminal_result is None:
        assert service.local_step(match, session=session, include_match=False)["status"] in ("COMMITTED", "MATCH_COMPLETE")
    told = " ".join(str(e.payload.get("text")) for e in session.engine.events if e.event_type == "PASSIVE_TRIGGERED")
    assert "touches fighter" in told


def test_whole_fight_level_12(tmp_path):
    whole_fight(tmp_path, 12)


def test_whole_fight_level_20(tmp_path):
    whole_fight(tmp_path, 20)


@pytest.mark.parametrize("gate, held", [("Harm", True), ("Life", False)])
def test_what_a_pulse_does_holds_until_a_kind_gate_touches_it(gate, held):
    from combat import formation_gates
    from tests.h1_support import FOE, ME, held as conditions, ready, script, use

    r = start()
    r["formations"]["arrangement"] = {"Life": dict(f.lot(2, "Wood", "Kills"), temper=0), "Harm": dict(f.lot(2, "Fire", "Kills"), temper=1)}
    e, foe = table(["tianxia.talent.formations.new_pattern_layers_layering#binding_array"], r, at={ME: (3, 2)})
    use(e, "Set Array: Binding Array at 4,6")
    ready(e)
    script(e, [2] * 9)
    use(e, "Binding Array", FOE)
    until(e, FOE)
    until(e, ME)
    assert conditions(foe, "condition:typed.restrained")
    formation_gates.resolve(e, the_ring(e)[0], foe, gate)
    assert bool(conditions(foe, "condition:typed.restrained")) == held
