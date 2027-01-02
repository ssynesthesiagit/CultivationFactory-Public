"""Player-visible rolls, combat and permanent changes of the God-Corpse Labyrinth."""
import json
from random import Random

from combat import creatures, divinity as d
from combat.factory_compiler import compile_character
from combat.gate4_engine import Gate4ControllerEngine
from combat.source_authority import effective_level
from tests.h1_support import ROOT, ME, FOE, sheet, script, use, finish_direct_setup


def fight(name=None, *, part=None, record=None, enemy=None, seed="lab"):
    one = sheet([], name="One", cl=6)
    two = sheet([], name="Two", cl=10)
    if name:
        record = d.new(gifts=[dict(gift=name, size="Crumb")], native=True)
    if record:
        one["divinity"] = record
    if enemy:
        two["divinity"] = enemy
    field = json.loads((ROOT / "combat_gate1/generated/Battlefield.json").read_text())
    if part:
        field["labyrinth"] = part
    engine = Gate4ControllerEngine(ROOT, match_seed=seed, battlefield=field,
        typed_bundles=(compile_character(one, actor_id=ME), compile_character(two, actor_id=FOE)),
        roster_setup={"primary_actor_ids":[ME,FOE], "team_by_actor":{ME:"team:factory",FOE:"team:opponents"},
                      "starting_positions":{ME:{"x":2,"y":6},FOE:{"x":3,"y":6}}})
    finish_direct_setup(engine)
    return engine


def turn(engine, aid):
    if engine.state.current_actor_id != aid:
        engine.end_turn()
    return engine.state.actors[aid]


def test_every_gift_ruin_and_beat_shows_its_own_page():
    from combat.status_text import printed_rules
    rows = {**d.GIFTS, **{k: v for k, v in d.RUINS.items() if "sign" in v}, **{p["beat"]["name"]: p["beat"] for p in d.PARTS.values()}}
    for name, row in rows.items():
        assert printed_rules()[row["record"]].startswith(f"### {name}\n"), name


def test_the_body_keeps_its_level_and_the_blow_uses_its_size():
    e = fight("Great Fist", enemy=d.new(ruins=["Chaff"]))
    actor = turn(e, ME)
    assert effective_level(e, actor) == 6
    events = use(e, "Great Fist", FOE)
    assert next(ev.payload for ev in events if ev.event_type == "DAMAGE_COMMITTED")["realm_factor"] == 2
    assert any(ev.event_type == "SAVE_AUTO_FAILED" for ev in events)
    assert any(ev.payload.get("held") for ev in events)


def test_a_failed_hold_draws_even_the_user_and_wax_only_takes_contact():
    e = fight(record=d.new(gifts=[dict(gift="Great Fist",size="Crumb")],wax=True))
    turn(e, ME)
    script(e, [1]*30)
    events = use(e, "Great Fist", FOE)
    assert any("god chose One" in ev.payload.get("log","") for ev in events)
    assert sum(ev.payload.get("gained",0) for ev in events) == 1
    assert any(ev.target_ids == (ME,) and ev.event_type == "DAMAGE_COMMITTED" for ev in events)


def test_the_gates_are_optional_and_stop_payment_and_recovery():
    ordinary = fight()
    assert not any("gates" in a.display_name for a in ordinary.action_catalog.values())
    e = fight("Great Fist")
    a = turn(e, ME)
    pool = "resource:core.qi"
    e._spend_resource(a,pool,1,"practice")
    left = a.resources[pool]
    use(e,"Close the gates")
    assert not e._can_pay(a, [(pool,1)])
    e._gain_resource(a,pool,1,"practice")
    assert a.resources[pool] == left
    use(e,"Open the gates")
    assert e._can_pay(a, [(pool,1)])


def test_the_three_sizes_stop_small_hits_and_let_the_threshold_through():
    for size, numbers in d.SIZES.items():
        e = fight(record=d.new(gifts=[dict(gift="Not Enough",size=size)], native=True))
        a = turn(e,ME)
        script(e,[20])
        use(e,"Not Enough")
        amount = numbers["threshold"]
        assert e._commit_damage(a, amount-1, "FIRE", "fire", ME, None, reaction_depth=0) == 0
        assert e._commit_damage(a, amount, "FIRE", "fire", ME, None, reaction_depth=0) == amount


def test_every_beat_warns_and_spares_only_those_who_brace():
    for part in d.PARTS:
        e = fight(part=part)
        first = int(e.state.rules["first_beat"])
        a, b = e.state.actors.values()
        e._spend_resource(b,"resource:core.qi",1,"practice")
        for _ in range(2*first):
            e.end_turn()
        assert any(ev.payload.get("warning") == first for ev in e.events), part
        assert any(ev.payload.get("beat") == part for ev in e.events)
        assert any(ev.actor_id == a.entity_id and ev.event_type == "REACTION_RESOLVED" for ev in e.events)
        assert [ev.actor_id for ev in e.events if ev.event_type == "SAVE_ROLLED"] == [b.entity_id], part
        assert any(ev.event_type == "DAMAGE_COMMITTED" and b.entity_id in ev.target_ids for ev in e.events), part


def test_inhabitants_keep_the_body_and_advertise_their_ruins():
    for i, part in enumerate(d.PARTS):
        for state, n in (("Turning",0),("Grown",1),("Great",3)):
            record = d.inhabitant(state,i,part)
            page = creatures.sheet(dict(animal="wolf",cl=6,core="base",seed=i,divinity=record))
            assert page["identity"]["cultivation_level"] == 6
            assert d.signs(record) in page["creature"]["body"]["sign"]
            assert len(record["gifts"]) in ([2,3] if n == 3 else [n])
            assert all(g["gift"] in d.PARTS[part]["gifts"] for g in record["gifts"])
            if n == 3:
                assert record["gifts"][0]["size"] == "Marrow"
            assert len(set(record["ruins"])) == len(record["ruins"])


def test_a_meal_and_scene_roll_once_and_do_not_rewrite_the_input():
    r = d.new(con_mod=40,hollow=True,gifts=[dict(gift=name,size="Crumb") for name in list(d.GIFTS)[:3]])
    out, answer = d.eat(r,"Heart","Marrow",Random(1))
    assert out["gifts"][:2] == r["gifts"][1:] and len(answer["choose"]) == 2
    assert not r["ruins"] and "pieces" not in r
    for seed in range(24):
        old = d.new(stain=20,aspects=["Earth"],foundation=False)
        out, result = d.settle(old,2,Random(seed))
        assert result["roll"] and len(out["breaks"]) == 1 and "Fallen Stone" not in out["breaks"]
        assert not old["breaks"] and old["stain"] == 20
        assert d.settle(old,0,Random(seed))[1]["roll"] is None


def test_breaks_take_the_original_quarter_the_way_and_the_foundation():
    page = sheet(["tianxia.talent.earth.humble_wall_action_30_ft_1_min_1_cp"],cl=14)
    page["foundation"] = {"name":"Stone"}
    maximum = page["ability_scores_and_statistics"]["primary_resource"]["maximum"]
    aspect = page["aspects_and_talents"]["aspect_record_ids"][0]
    out = d.project(page,d.new(breaks=["Cracked Sea"]*2+["Dead Way","Fallen Stone"],silent=[aspect]))
    assert "foundation" not in out and not out["aspects_and_talents"]["learned_talent_record_ids"]
    assert out["ability_scores_and_statistics"]["primary_resource"]["maximum"] == maximum - 2*(maximum//4)
    e = fight(record=d.new(hollow=True))
    assert effective_level(e,e.state.actors[ME]) == 1


def test_final_blow_settles_one_scene_even_when_it_also_knocks_you_down():
    from combat.fight_summary import build_summary

    e = fight("Great Fist", enemy=d.new(stain=19, ruins=["Chaff"]))
    turn(e, ME)
    e.state.actors[FOE].current_hp = 1
    script(e, [20] * 30)
    use(e, "Great Fist", FOE)
    results = {a["entity_id"]: a["divinity"] for a in build_summary(e, "scene")["actors"]}
    assert e.state.terminal_result and len(results) == 2
    assert all(r["gained"] == 1 and r["roll"] == 20 for r in results.values())
    assert results[FOE]["break"] == "Hollow" and results[FOE]["record"]["hollow"]
    assert results[ME]["break"] is None


def test_dungeon_signs_give_the_country_and_the_inhabitants_weak_side(monkeypatch):
    from dungeons import STYLES, generate

    monkeypatch.setitem(STYLES, "god_eye", STYLES["tomb"])
    floor = generate("god_eye", "ink", 6)
    fights = [room for room in floor["rooms"].values() if room["foes"]]
    assert fights
    for room in fights:
        for foe in room["foes"]:
            record = foe.get("build", foe)["divinity"]
            assert record["part"] == "Eye" and d.signs(record) in room["text"]


def test_a_country_lord_has_a_court_and_a_discoverable_weakness():
    from creatures.residents import COUNTRIES
    from dungeons import generate

    ruler = COUNTRIES["Skull"][0]
    floor = generate("god_skull", "15", ruler["level"], 7, "easy", plot="slay_the_keeper")
    room = floor["rooms"][floor["end"]]
    assert room["foes"][0]["name"] == ruler["name"]
    assert room["name"] == ruler["place"]
    assert ruler["court"] in room["text"] and ruler["weakness"] in room["text"]


def test_an_absent_fighter_cannot_brace_or_use_a_reaction_gift():
    from combat.labyrinth import BRACE
    from combat.typed_executor import ABSENT

    e = fight("No", part="Skull", seed="5107-1")
    actor = e.state.actors[ME]
    gift, = e.gifts[ME]
    e._apply_condition(actor, ABSENT, "test", FOE, expires_on="UNTIL_REMOVED")
    assert not e.react(actor, BRACE, "Brace", None)
    assert not e.react(actor, gift.source_definition_id, gift.display_name, None)
    assert actor.reaction_available
    e._remove_condition(actor, ABSENT, "test")
    assert e.react(actor, gift.source_definition_id, gift.display_name, None)
    assert not actor.reaction_available


def test_the_questions_about_a_beat_name_the_beat(monkeypatch):
    from combat import reaction_words
    from combat.labyrinth import BEAT
    from combat.reaction_moment import Moment

    e = fight(part="Throat")
    actor, asked = turn(e, ME), []
    blow = Moment(e, "DAMAGE_APPLICATION", turn, {}, target=actor, attacker=actor, pending=8,
                  source_id=BEAT, source_actor_id=ME, damage_type="THUNDER", shells=0)
    assert reaction_words.window(blow, actor)["stakes"] == "The Beat of the word, Thunder."
    monkeypatch.setattr(Moment, "run", lambda m: asked.append(reaction_words.window(m, actor)))
    e.beat(immune=e.state.actors[FOE])
    assert asked[0]["title"] == "The Beat of the word is about to strike you"
