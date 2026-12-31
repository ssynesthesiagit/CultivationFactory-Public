import json
from types import SimpleNamespace
import pytest
from combat import aspect_versions, immortal
from story import arts, atlas, body, book, courses, dao, days, gm, inns, journal, manuals, masterworks, mind, mortal, nearby, own, pace, standing, stones, table, tales, treasures, wilds

from tests.story_play import LEFT, QI, Sheets, disciple, gathered, pick, play, scene_is, unthreatened, vow

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_immortal_arts_in_a_scene(play):
    """A piece paid for in the Workshop must reach both readers, and its price must outlast the scene."""
    assert set(own.IMMORTAL) == set("""persistent_seal planar_gate_lock reveal_source reveal_path reveal_value permanent_revelation_mark false_signature trace_erasure
        deviation_hidden_injury_symptom_relief planar_world_crossing regional_domain persistent_domain domain_sovereignty material_creation vessel_creation resource_creation
        wealth_creation day_creation permanent_creation living_creation soul_bearing_creation ascension_material_creation omen_reading destined_arrival root_restoration soul_sight
        memory_mark death_soul_boundary soul_transfer ascension_gate world_law_appeal realm_mandate heavenly_law_alteration known_name_required trace_remains named_harm_only
        direct_line_of_command detectably_created debt_created fate_scar known_name memory_fracture memory_offering true_name_required higher_authority_notice""".split())
    assert all(25 <= len(text.split()) <= 60 for text in own.IMMORTAL.values())
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    source, stats = {"name": "Qi Sensing", "effects": []}, {"cl": 15, "pb": 5, "mod": 4}
    shop = SimpleNamespace(who=stats, source=lambda d: source, art=lambda d: source, shown=lambda d: {"use": "Action", "lines": immortal.lines(d, source, stats)})
    design = dict(name="Road Sign", picture="A stone turns.", idea="Find danger.", source="tianxia.path.qi.feature.qi_sensing", dao="FATE", factors=["omen_reading"], burdens=["debt_created", "fate_scar"])
    art = own.raised(shop, design, ((), ()))
    scene.actor["body"].update(raised=[art], pools={"Qi": 30})
    told, paid = arts.called(scene.actor, design["name"])
    for text in (paid["text"], told):
        assert "for the Story" not in text and all(own.IMMORTAL[key] in text for key in design["factors"] + design["burdens"])
    with world.saving():
        for _ in range(4):
            arts.spend(scene, paid)
    assert any("Road Sign" in promise["about"] for promise in scene.promises())
    assert [mark["weight"] for mark in scene.actor["data"]["marks"] if mark["from"] == "fate_scar"] == [1]  # a grave one would silence the Foundation


def test_cultivating_in_a_private_room_is_not_booking_a_night(play):
    who, world = disciple(play, coin=1000)
    scene = gm.Scene(world, who["party"], who["player"])
    guest = play.stage(who, ("GO", inns.lodging(scene)["name"]))
    words = "I cultivate in my private room for two hours."
    picture, prompts = nearby.Picture(guest, words), []
    assert picture.choose(words, lambda _, prompt, shape: prompts.append(prompt) or "SIT") == ("cultivate", "2 | ")
    assert "SIT:" in prompts[0] and " · sleep" not in prompts[0]
    room = next(row for row in picture.here if row.kind == "sleep" and row.name == "Private room")
    assert picture.choose(room.move, None) == ("sleep", "Private room |  | until")


def test_arts_cost_qi_and_are_learned_by_days_of_practice(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    card = "Clear the Air\nRequires: CL 5+ (Cultivation Level)\n1/Long Rest\nWhen you breathe in\nYou push the air aside, and nothing that was thrown arrives. It lasts a breath."
    assert arts.gist(arts.short(card, "Clear the Air")) == "When you breathe in. You push the air aside, and nothing that was thrown arrives."
    who, world = disciple(play, aspect="Way of Ash", learned=["ASH_TAL_CINDER_BURST"], abilities=dict.fromkeys(mortal.ABILITIES, 12))
    seen = play.game.view(who["party"], who["player"])["arts"]
    assert all(art.get("plain") and art["text"] for art in seen["known"])
    costly, third = next(one for one in seen["known"] if one["cost"]), seen["open"][0]
    assert seen["pools"] == [{"name": "Qi", "left": 2, "most": 2}] and {"Qi Sensing", "Cinder Brand"} <= {one["name"] for one in seen["known"]}
    left = 2
    while left >= costly["cost"]:
        left -= costly["cost"]
        assert play.act(who, "Ash.", "TIME | 1 minute", text=f"I use {costly['name'].lower()} on the post")["arts"]["pools"][0]["left"] == left
        assert f"uses {costly['name']}, which takes {costly['cost']} Qi" in play.asked[-2] and f"{costly['name']} (costs {costly['cost']})" in play.asked[-2]
    assert play.act(who, "Nothing.", "TIME | 1 minute", text=f"I use {costly['name']} on the post")["arts"]["pools"][0]["left"] == left and "too little Qi" in play.asked[-2]
    play.act(who, "Nothing.", "TIME | 1 minute", text=f"I use {third['name']} on the post")
    assert f"has never learned {third['name']}" in play.asked[-2]
    assert (seen := play.act(who, "Morning.", "TIME | 1 minute", kind="sleep"))["arts"]["pools"][0]["left"] == 2 and not seen["you"]["filled"]  # out of the day that ends

    def sits(*answers, before=0, **turn):
        """What is left, the hours of cultivation since the last night, and the hours that this took."""
        with world.saving():
            unthreatened(world, who)
            world.change(who["player"], data=world.thing(who["player"])["data"] | {"spent": {"Qi": before}})
        start, seen = world.now, play.act(who, *answers, "It gathers.", "TIME | 1 minute", **turn)
        return seen["arts"]["pools"][0]["left"], seen["you"]["sat"], (world.now - start) // 60

    assert sits("SIT", before=2, text="I meditate for two hours") == (2, 2, 2) and "All of their Qi is back." in play.asked[-2]
    assert sits("SIT", before=2, text="I cultivate for three hours") == (0, 5, 3)  # it comes back once between two nights
    assert sits("SIT", text="I spend the whole day cultivating")[1:] == (10, 5)
    before = world.now
    refused = play.act(who, "SIT", text="I cultivate for an hour")
    assert world.now == before and refused["you"]["sat"] == 10
    assert "no hours left today" in next(row["text"] for row in reversed(refused["lines"]) if row["kind"] == "gm")
    assert sits(before=2, kind="sleep")[:2] == (2, 0)  # sleep brings half, and the meditation of the new day the rest
    assert sits(before=2, kind="cultivate", text="2") == (0, 2, 2)
    assert sits(before=1, kind="sleep")[:2] == (2, 0) and sits(before=2, kind="cultivate", text="2") == (2, 2, 2)
    start = world.now
    with world.saving():
        unthreatened(world, who)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    seen = play.act(who, "Nothing comes.", "TIME | 3 weeks", kind="practise", text=third["name"])
    assert seen["arts"]["practice"] == 5 and third["name"] in {one["name"] for one in seen["arts"]["open"]} and (world.now - start) // 1440 == 2
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "It comes.", "TIME | 3 weeks", kind="practise", text=f"{third['name']}={third['asks'][0]['id']}")  # it leaves something to whoever learns it
    assert third["name"] in {one["name"] for one in seen["arts"]["known"]} and (world.now - start) // 1440 == 3 and world.bodies.which == "gate"

    # A technique of their own: the first try fails badly, and each one after it takes half as long
    assert seen["own"] is None
    world.bodies.kept[seen["you"]["name"]]["level"] = 5
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"merit": 0, "coin": 9000, "marks": []})
    offers = lambda: own.offers(gm.Scene(world, who["party"], who["player"]))
    [group] = offers()  # five of the six jobs come to nothing
    [offer] = group["rows"]
    assert (offer["days"], offer["dc"], offer["price"], offer["unit"], offer["can"]) == (6, 13, 40, "GT", True)
    start, design = world.now, json.dumps(offer["design"] | {"name": "Red Rain", "picture": "Sparks come down like rain."})
    for die, days, coin, made in ((1, 6, 7000, 0), (8, 9, 5000, 0), (20, 12, 1000, 1)):  # the first season is free
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high, die=die: die if (low, high) == (1, 20) else low)
        seen = play.act(who, "Sparks.", "TIME | 3 weeks", kind="forge", text=design)
        assert ((world.now - start) // 1440, seen["you"]["coin"], seen["own"]["made"], len(seen["scars"]["marks"]), seen["own"]["begun"]) == (days, coin, made, 1, ["Red Rain"] * (not made)) and "Sparks come down like rain." in play.asked[-2]
        assert made or [(row["design"]["name"], row["days"]) for row in offers()[0]["rows"]] == [("Red Rain", 3)]  # the very move that would not hold is there to be tried again
    assert play.act(who, "Sparks.", "TIME | 1 minute", text="I use Red Rain on the post")["arts"]["pools"][0]["left"] == 0 and "Their own move" in play.asked[-2]
    with world.saving():  # and it is still theirs a level later
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"attained": {QI: 99999}})
    seen = play.act(who, "It opens.", "TIME | 1 minute\nREST | long", kind="rise", text=f"mat | {Sheets.ARTS[3]}= |  |  |  |  |  |  | ")
    assert seen["you"]["level"] == 6 and "Red Rain" in {one["name"] for one in seen["arts"]["known"]}


def test_books_and_people_teach_what_nobody_would_find_out_alone(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    again = [copy for row in aspect_versions.every().values() for copies in row["version"].get("repeats", {}).values() for copy in copies]
    assert again and all(arts.art(copy)["text"] for copy in again)  # an art that a version lets one learn a second time is the same art
    who, world = disciple(play, "Way of Ash", coin=100000)
    air, (fire, *_) = ([key for key, art in manuals.teachable().items() if (art["of"], art["level"]) == (way, 1)] for way in ("Way of Air", "Way of Fire"))
    view = lambda: play.game.view(who["party"], who["player"])
    knows = lambda key: arts.art(key)["name"] in {one["name"] for one in view()["arts"]["known"]}

    def gets(*what, by=who, copy="Audit Copy", **more):
        with world.saving():
            world.learns([by["player"]], book := treasures.lay(world, treasures.made(manuals.written(*what, copy=copy), **more), by["player"], "empire"))
        return world.thing(book)["name"], lambda: play.game.view(by["party"], by["player"])["manuals"]["books"][book], lambda: world.thing(book)

    def does(kind, what, good, by=who):
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high if good else low)
        return play.act(by, "Leaves.", "TIME | 1 minute", kind=kind, text=what)

    # A torn one: whoever looks through it closely finds out, and the rest of it is in some city
    torn, now, thing = gets("art", air[0], "torn")
    does("examine", torn, False)
    assert "cannot tell" in play.asked[-2] and not now()["look"]["ready"] and manuals.UNKNOWN in thing()["about"] and not now()["mend"]
    play.act(who, "Rain.", "TIME | 1 day")
    worth = treasures.price(thing())
    with monkeypatch.context() as there:  # the only city that they know is the one around them
        there.setattr(atlas, "here", lambda scene: atlas.read("empire", "cities")["Heiquan"])
        there.setattr(atlas, "known", lambda scene, every, ways=1: [every[title] | atlas.told(scene, every[title], ways) for title in ("Heiquan",) if title in every])
        does("examine", torn, True)
    city = now()["mend"]["city"]
    assert city in thing()["about"] and city in play.asked[-2] and not now()["mend"]["can"] and treasures.price(thing()) < worth
    with monkeypatch.context() as there:
        there.setattr(atlas, "here", lambda scene: atlas.called(scene.land["house"], city))
        coin, dc = view()["you"]["coin"], int(now()["dc"])
        assert does("mend", torn, True)["you"]["coin"] == coin - 25 * 60 and int(now()["dc"]) == dc - manuals.TORN
    assert does("train", torn, True)["arts"]["practice"] == 4 and knows(air[0]) and now()["shut"] == "You know it already." and arts.does(arts.art(air[0])) in play.asked[-2]

    # A false one leaves something in whoever believes it to the end
    false, now, _ = gets("art", air[1], "false")
    seen = does("train", false, False)
    assert [mark["name"] for mark in seen["scars"]["marks"]] == ["What the Audit Copy Taught"] and not knows(air[1]) and now()["shut"].startswith("Nothing in it")
    other, now, _ = gets("art", air[2], "false")
    assert len(does("train", other, True)["scars"]["marks"]) == 1 and "seen it in time" in play.asked[-2] and not knows(air[2])

    # An art of another Way opens that Way to them, and what describes a version of one is only read
    whole, now, _ = gets("art", air[3], "whole")
    does("train", whole, False)
    met = lambda: world.bodies.ways.of(world.thing(who["player"])["data"]["project"])
    assert met()[air[3]] == {"how": "read", "from": whole} and "tianxia.aspect.air" in met()
    how, now, _ = gets("version", "version.air.breath_bound_scripture", "whole")
    assert (now()["dc"], now()["days"], now()["shut"]) == ("", 2, "") and not [line for line in does("train", how, False)["lines"][-2:] if line["kind"] == "roll"]
    assert met()["version.air.breath_bound_scripture"]["from"] == how and now()["shut"] == "You know what stands in it."

    # A whole Way, and somebody who shares another one with them
    way, now, _ = gets("way", "tianxia.aspect.air", "whole", known=True)
    assert now()["twice"] and [first["key"] for first in now()["firsts"]] == world.bodies.first(None, "")
    does("train", f"{way}={now()['firsts'][1]['key']}", True)
    assert knows("tianxia.talent.air.clear_the_air_flowing_step") and "tianxia.aspect.air" in world.bodies.of(world.thing(who["player"]))["learned"]
    with world.saving():
        hu = world.add("person", "Old Hu", "A cook.", place=world.thing(who["player"])["place"], region="empire", data={"dao": "Way of Ash", "level": 3})
        world.feels(hu, who["player"], 4, "They carried him home.")
    lesson = view()["manuals"]["teachers"][0]["said"]
    assert lesson.endswith("from Old Hu") and "WHO HERE WOULD TEACH" in manuals.page(gm.Scene(world, who["party"], who["player"]))
    assert not does("taught", lesson, True)["manuals"]["teachers"] and knows(next(key for key, art in manuals.teachable().items() if lesson == f"Learn {art['name']} from Old Hu")) and "Old Hu has spent" in play.asked[-2]
    assert view()["arts"]["practice"] == 2
    for art in [row for row in view()["arts"]["open"] if not row["asks"]][:2]:
        does("practise", art["name"], True)
    assert gets("art", fire, "whole")[1]()["shut"].startswith("Not before your next level")

    # A scripture takes the place of the last one, and a sect has copied some for its own
    going, now, _ = gets("method", "METHOD-003", "whole")
    old = view()["arts"]["method"]["name"]
    assert does("train", going, False)["arts"]["method"]["name"] == old and now()["shut"].startswith("Not before") and world.thing(who["player"])["data"]["worn"] == 1
    with world.saving():
        world.set("clock", world.thing(who["player"])["data"]["turns"])  # a week until another try, and a fresh shelf
    assert does("train", going, True)["arts"]["method"]["name"] == dao.methods()["METHOD-003"]["name"] != old and now()["shut"] == "It is the one that carries you now."
    assert len([ware for ware in view()["standing"]["shelf"] if ware["name"].startswith("Fair Copy of ")]) >= 3  # now and then a version of a Way as well

    # What describes a version of a Way is of no use without the leaves that say how it goes
    halved, now, thing = gets("version", "version.water.salt_bitter_scripture", "torn")
    does("train", halved, False)
    assert now()["shut"].startswith("The leaves that say how it goes") and now()["mend"]["city"] == thing()["data"]["leaves"] in play.asked[-2] and "version.water.salt_bitter_scripture" not in met()

    # Somebody whom the sect has sent away wakes by a book, alone
    alone = play.born()
    with world.saving():
        world.change(alone["player"], data={**world.thing(alone["player"])["data"], "trial": "refused"})
    false, now, _ = gets("method", "METHOD-003", "false", by=alone)
    [mark] = does("train", false, False, by=alone)["scars"]["marks"]
    assert [len(does("treat", mark["name"], True, by=alone)["scars"]["marks"]) for _ in range(2)] == [1, 0]  # and it leaves a mortal as it leaves anybody
    waking, now, _ = gets("method", "METHOD-003", "whole", by=alone, copy="Lock Keeper's Book")
    woke = manuals.WOKE[True].format(name=world.thing(alone["player"])["name"])
    assert now()["wakes"] and woke not in str(play.asked) and does("train", waking, True, by=alone)["you"]["trial"] == "weighing" and woke in play.asked[-2]
    seen = play.ways(alone)
    assert all((row["paths"], [one["id"] for one in row["scriptures"]["Qi Cultivation"]]) == (["Qi Cultivation"], ["METHOD-003"]) for row in seen["offer"]["ways"])
    seen = play.act(alone, "Heat.", "TIME | 1 hour", kind="vow", text=vow(seen, seen["offer"]["ways"][0]["name"], "Qi Cultivation", "option_a"))
    assert (seen["you"]["trial"], seen["you"]["level"]) == ("sectless", 1) and f"has done it alone, by a book, the {waking}" in play.asked[-2] and "book" not in world.thing(alone["player"])["data"]


def test_a_manual_reaches_the_sheet_the_fight_and_the_next_level(play, monkeypatch, tmp_path):
    from app.api import create_app
    from tests.conftest import ROOT, Settings
    from combat.gate5_service import FACTORY_ACTOR_PREFIX
    from tests.test_anchor_range_reference import _advance, _accept
    from creation import core
    from creation.dice import Dice
    from catalog.service import CatalogService

    who, world = disciple(play)
    state = create_app(Settings.from_env(ROOT, tmp_path / "factory")).state
    CatalogService(state.db).rebuild_core(ROOT)
    world.bodies = bodies = body.Bodies(state, state.agent_seats.table)
    monkeypatch.setattr(core, "Dice", lambda _: Dice(1))  # the same two in every run: some of those the dice make are asked something before a fight
    project = bodies._make("Lin", "Way of Air", 1, {"path": [body._id(QI)], "aspect": ["tianxia.aspect.air"], "second_path": [], "versions": []})
    book, key = "manual.ash.what_the_house_left_behind", "manual.ash.soot_in_the_teeth"
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"project": project})
        item = treasures.made(manuals.written("techniques", book, "whole", copy="Fair Copy"), known=True)
        world.learns([who["player"]], treasures.lay(world, item, who["player"], "empire"))
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    play.act(who, "Leaves.", "TIME | 1 minute", kind="train", text=item["name"])
    assert bodies._sheet(project)["manuals"] == [{"id": book, "learned": []}]
    view = play.act(who, "Ash.", "TIME | 1 minute", kind="train", text=item["name"] + "=" + key)
    one, sheet = gm.Scene(world, who["party"], who["player"]).actor, bodies._sheet(project)
    assert sheet["manuals"] == [{"id": book, "learned": [key]}] and view["arts"]["practice"] == 4
    assert not {"tianxia.aspect.ash", "ASH_BASE_ASHFALL", *manuals.library.techniques()[key]["with"]} & (arts.held(one) | arts.met(one))
    me = FACTORY_ACTOR_PREFIX + project
    foe = FACTORY_ACTOR_PREFIX + bodies._make("Wu", "Way of Ash", 1, {})
    match = state.combat.create_factory_match(project_ids=[project], opponent_actor_ids=[foe], control_modes={me: "MANUAL", foe: "MANUAL"}, match_seed="ASH")["match_id"]
    _advance(bodies.table, match, me)
    _accept(state.combat, bodies.table, match, lambda action: "Soot in the Teeth" in action.display_name)
    after = play.act(who, "Smoke.", "TIME | 1 minute", text="I use Soot in the Teeth.")
    assert after["arts"]["pools"][0]["left"] == view["arts"]["pools"][0]["left"] - 1
    ahead = bodies.ahead(one, QI)
    assert ahead["study_limit"] == 5 and {row["id"] for row in ahead["study"]} == {"manual.ash.grey_snow", "manual.ash.the_warm_fingerprint"}
    bodies.rise(one, QI, ahead["arts"][0]["key"], study="manual.ash.grey_snow manual.ash.the_warm_fingerprint")
    assert one["body"]["level"] == 2 and arts.spare(one) == 3


def test_reading_a_manual_helps_only_its_parts(play, monkeypatch):
    who, world = disciple(play, "Way of Ash")
    scene = gm.Scene(world, who["party"], who["player"])
    one = scene.actor
    move = manuals.library.techniques()["manual.ash.soot_in_the_teeth"]
    one["body"].update(books={move["book"]: None}, open=[move["base"], *move["with"], Sheets.ARTS[1]])
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    with world.saving():
        assert [arts.practise(scene, [], row["name"])[0]["edge"] for row in arts.open_to(one)] == ["advantage", "advantage", ""]


def test_an_overheard_technique_leads_to_its_manual(play):
    who, world = disciple(play)
    seen = play.act(who, "The porter speaks of Soot in the Teeth.", "TIME | 1 minute")
    lead = next(row for row in seen["journal"]["closed"] if row["name"] == "Soot in the Teeth")
    assert "What the House Left Behind" in lead["about"]
    # Visiting the library is not asking for an unrelated search that takes an hour.
    scene = gm.Scene(world, who["party"], who["player"])
    choose = lambda words: nearby.Picture(scene, words).choose(words, pick(lead["said"]))
    assert choose("I use the library slip.") is None
    assert choose(lead["said"]) == ("seek", lead["said"])
    found = play.act(who, "The keeper points.", "TIME | 1 minute", kind="seek", text=lead["said"])
    assert "What the House Left Behind" in next(row["note"] for row in found["journal"]["closed"] if row["name"] == lead["name"])


def test_sword_practice_leaves_a_question_the_disciple_can_answer_or_let_go(play, monkeypatch):
    who, world = disciple(play, aspect="Way of the Sword")
    monkeypatch.setattr(pace, "left", LEFT)
    monkeypatch.setattr(gm, "ENOUGH", 99)
    scene = lambda: gm.Scene(world, who["party"], who["player"])

    def sit():
        with world.saving():
            unthreatened(world, who)
        seen = play.act(who, "The blade turns.", "TIME | 1 minute", kind="cultivate", text="2 |  | ")
        assert "Meridian Regulation" in seen["sits"]["progress"]
        question, *answers = scene().actor["data"]["reflection"]
        assert any(line["text"].startswith(question) for line in seen["lines"])
        assert scene().offered()["choices"][:3] == answers
        return question, answers

    first, replies = sit()
    now = world.now
    seen = play.act(who, "The training post stands.", "TIME | 1 minute", text=replies[0])
    assert seen["arts"]["lesson"] and "reflection" not in scene().actor["data"] and world.now == now
    second, _ = sit()
    play.act(who, "The sword goes back into its sheath.", "TIME | 1 minute", text="I answer: I would ask her first.")
    assert scene().actor["data"]["calm"] and "reflection" not in scene().actor["data"]
    third, _ = sit()
    assert len({first, second, third}) == 3
    play.act(who, "You sleep.", "TIME | 1 minute", kind="sleep")
    assert "reflection" not in scene().actor["data"]


def test_a_class_includes_the_exercise_and_earns_credit_at_once(play):
    key = "jambudvipa/coats"
    who, world = disciple(play, land=key)
    name = play.game.view(who["party"], who["player"])["sect"]["afternoon"]
    teacher = world.named(name, "person")["id"]
    first, second, *_ = courses.read(key)[name]["lessons"]
    before = world.now
    seen = play.act(who, "The benches fill. You feel the inner heat.", "TIME | 1 hour\nITEM | inner heat | a sensation | you", text="I go to the afternoon class.")
    assert not world.named("inner heat", "item")
    assert not seen["sect"]["afternoon"] and seen["arts"]["lesson"] == first["gives"]
    assert seen["journal"]["work"] == [] and seen["standing"]["merit"] == 1
    assert world.now == before + 2 * gm.HOUR and not any(line["kind"] == "roll" for line in seen["lines"])
    assert next(row for row in seen["sect"]["courses"] if row["name"] == name)["next"] == second["gives"]
    with world.saving():
        world.set("clock", (world.now // gm.DAY + len(courses.read(key))) * gm.DAY + 10 * gm.HOUR)
    before = world.bond(teacher, who["player"])
    seen = play.act(who, "The work is passed round.", "TIME | 1 hour", kind="course", text=name)
    card = next(row for row in seen["sect"]["courses"] if row["name"] == name)
    assert card["manner"] and not card["holds"] and card["lessons"] == [{"title": row["title"], "gives": row["gives"]} for row in (first, second)]
    assert seen["arts"]["lesson"] == second["gives"] and not seen["journal"]["work"]
    assert world.bond(teacher, who["player"]) == before + 1 and seen["standing"]["merit"] == 2
    assert world.remembers(teacher, known_to=who["player"])


def test_a_lesson_in_the_morning_and_an_art_heard_of_over_tea(play, monkeypatch):
    who, world = disciple(play, "Way of Ash", merit=100)
    scene = gm.Scene(world, who["party"], who["player"])
    lessons, mornings = set(), []
    with world.saving():
        for day in range(40):
            world.set("clock", day * gm.DAY + 8 * gm.HOUR)
            lessons.add(tales.lesson(scene))
            if (key := journal._talk(scene)) in manuals.teachable() and manuals.teachable()[key]["of"] != "Way of Ash":
                mornings.append((world.now, key))
        morning, key = mornings[0]
        world.set("clock", morning)
    name, lesson = arts.art(key)["name"], tales.lesson(scene)
    assert len(lessons) == 40 and lesson.startswith("Today's lesson for the beginners")
    seen = play.act(who, "Tea is served.", "TIME | 2 hours")
    assert lesson in play.asked[-2] and name in play.asked[-2] and not seen["journal"]["closed"]
    seen = play.act(who, f'"I saw him use {name} once," says the porter.', "TIME | 1 minute", text="I listen.")
    heard, = seen["journal"]["closed"]
    note = f"In {seen['you']['name']}'s journal: {name}"
    assert lesson in play.asked[-2] and note in [line["text"] for line in seen["lines"]]
    assert heard["from"].startswith("Only heard of:") and heard["said"] == f"Look for a manual on {name}"
    seen = play.act(who, f'"That was {name}," he says, and shows you the scar.', "TIME | 1 minute", text="I ask what it did to him.")
    assert heard["about"] in play.asked[-2] and [line["text"] for line in seen["lines"]].count(note) == 1
    seen = play.act(who, "The ink is wet.", "TIME | 1 minute", kind="seek", text=heard["said"])
    copy = next(book["name"] for book in seen["library"]["floors"][0]["books"] if book["name"].endswith(name))
    seen = play.act(who, "You pay.", "TIME | 1 minute", kind="library", text=f"copy | {copy}")
    assert seen["standing"]["merit"] == 40
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "At last it comes.", "TIME | 1 minute", kind="train", text=copy)
    assert world.now > morning + gm.DAY and name in [art["name"] for art in seen["arts"]["known"]]
    with world.saving():
        world.change(who["party"], place=world.add("place", "The Halfway Inn", region="empire"))
    assert "Today's lesson for the beginners" not in gm.Scene(world, who["party"], who["player"]).page(None)


def test_what_the_others_do_in_a_fight_goes_into_the_journal_and_seldom_opens(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, "Way of Ash", coin=100000, merit=100)
    fire, water = ([key for key, art in manuals.teachable().items() if (art["of"], art["level"]) == (way, 1)] for way in ("Way of Fire", "Way of Water"))
    way, version = "tianxia.aspect.water", "version.water.mercy_rain_scripture"
    book = lambda: play.game.view(who["party"], who["player"])["journal"]

    def fights(name, *keys):
        world.bodies.brings = {"arts": list(keys), "versions": Sheets.VERSIONS[2:]}
        world.bodies.goes = {"won": 1, "story": f"ROUND 1\n{name}:\n  " + "\n  ".join(arts.art(key)["name"] for key in keys)}
        play.stage(who, ("PERSON", name, "a tall disciple, twenty-two", "", "here"))
        play.engage(who, f"{name} | you | bout", "He swings.", "I agree to a bout.")
        return play.act(who, "He is down.", "TIME | 1 minute", kind="fight", text="")["journal"]

    def does(kind, what, good):
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high if good else low)
        return play.act(who, "An hour.", "TIME | 1 minute", kind=kind, text=what)["journal"]

    seen = fights("Kuang Ren", fire[0], water[0])
    assert len(seen["fight"]) == 3 == len(seen["closed"]) and not seen["open"] and {one["dc"] for one in seen["fight"]} == {journal.SIGHT + 1}
    seen = does("ponder", seen["fight"][0]["said"], False)
    assert not seen["fight"] and not seen["open"] and "too fast" in play.asked[-2]  # one try for each fight, and it stays in the journal
    said = next(one["said"] for one in fights("Ma Dou", water[0])["fight"] if one["name"] == arts.art(water[0])["name"])
    world.bodies.ways.strike(world.thing(who["player"])["name"], water[0])  # struck out on the sheet, and still before their eyes
    seen = does("ponder", said, True)
    assert {key for key, row in world.bodies.ways.of(world.thing(who["player"])["name"]).items() if row["how"] == "seen"} == {water[0], way}  # and with the art its Way
    alone = next(one for one in seen["open"] if one["name"] == "The Way of Water")
    seen = does("learn", f"{alone['said']}={alone['firsts'][0]['key']}", True)
    assert "Way of Water" in [one["name"] for one in seen["ways"]] and next(one for one in seen["open"])["shut"].startswith("It belongs to a Way of yours")

    # A failed enquiry in town leaves the journal closed and costs no coin.
    asked = lambda key: next(one for one in book()["closed"] if one["name"].startswith(manuals.subject(manuals.kind_of(key), key)["name"]))
    with monkeypatch.context() as there:
        there.setattr(atlas, "here", lambda scene: atlas.read("empire", "cities")["Heiquan"])
        does("seek", asked(version)["said"], False)
        assert "said" not in asked(version)
    assert not manuals.books(gm.Scene(world, who["party"], who["player"])) and world.thing(who["player"])["data"]["coin"] == 100000
    play.act(who, "Somebody speaks of the Way of Thunder and of the Way of Lightning.", "TIME | 1 minute", text="I listen.")
    assert [one["from"] for one in book()["closed"] if one["name"] == "The Way of Lightning"] == [f"Only heard of: {world.thing(world.thing(who['player'])['place'])['name']}"]
    play.act(who, kind="note", text="The bald one leans left.")
    assert [note["text"] for note in book()["notes"]] == ["The bald one leans left."] and not play.act(who, kind="note", text="The bald one leans left.")["journal"]["notes"]


def test_four_pieces_of_a_jade_tablet_teach_an_inheritance(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = disciple(play, "Way of Ash")
    title = "The West Wind"
    work = dict(land="empire", way="Way of Air", grade=1, founder="A sailor.", broken="Lost at sea.", voice="Breathe.", whole="The tide turns.",
                parts=[(kind, "A corner of jade.") for kind in ("library", "person", "clan", "auction")])
    monkeypatch.setattr(masterworks, "every", lambda: {title: work})
    monkeypatch.setattr(masterworks, "drawn", masterworks.drawn.__wrapped__)
    def studies(one, book, key, torn):
        move = manuals.library.techniques()[key]
        one["body"]["techniques"] = [arts.art(move["base"]) | {"key": key, "name": move["name"]}]
    monkeypatch.setattr(world.bodies, "studies", studies, raising=False)
    pieces = masterworks.drawn(world.reign)
    assert len({row["land"] for row in pieces.values()}) == 4
    with world.saving():
        for row in pieces.values():
            item = treasures.made(row["spec"], known=True)
            world.learns([who["player"]], treasures.lay(world, item, who["player"], "empire"))
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 2 if high == 100 else high)
    for index, part in enumerate((3, 1, 4, 2), 1):
        body = world.bodies.kept[world.thing(who["player"])["name"]]
        body["level"] = 5 if index < 4 else 6
        spec = pieces[title, part]["spec"]
        choice = "=" + manuals.library.books()[spec["id"]]["techniques"][0]["id"] if spec["teaches"] == "techniques" else ""
        seen = play.act(who, "The founder speaks.", "TIME | 1 minute", kind="train", text=manuals.name(spec) + choice)
        assert len(seen["journal"]["tablets"][0]["learned"]) == index
        assert world.thing(who["player"])["data"].get("attained", {}).get(QI, 0) == (0, 10, 10, 30)[index - 1]
    assert any(key in dao.versions() for key in arts.met(gm.Scene(world, who["party"], who["player"]).actor))


def test_a_keepers_discovery_and_the_price_stay_with_them(play):
    who, world = disciple(play)
    one = world.thing(who["player"])
    name, tale = next((k, row) for k, row in treasures.divine().items() if row["land"] == "empire" and row["layers"][0][:2] == ["teach", "hour"])
    drawn = world.setting("bequests")
    treasures.bequeath(world)
    assert world.setting("bequests") == drawn
    with world.saving():
        item = next((key for key in drawn if world.thing(key)["name"] == name), None)
        if item:
            world.change(item, holder=one["place"])
        else:
            item = treasures.lay(world, treasures.made({"kind": "strange", "item_name": name}, origin=one["place"]), one["place"], "empire")
    search = play.act(who, "THE PLACE", "You reach under the mat.", "NONE", text="I search under the mats.")
    assert name in str(search["known"]) and tale["title"] not in str(search) and world.thing(item)["holder"] == one["place"]
    picked = play.act(who, text=f"I pick up {name}.")
    assert world.thing(item)["holder"] == one["id"] and name in picked["lines"][-1]["text"]
    now = world.now
    seen = play.act(who, "A question stirs.", text=f"I examine {name}.")
    card = next(row for row in seen["you"]["items"] if row["id"] == item)
    assert tale["layers"][0][2] in card["treasure"] and "one hour" in card["treasure"] and tale["maker"] not in str(seen) and world.now == now
    seen = play.act(who, "You catch the motion.", text=f"I use {name}, working 1.")
    assert world.now == now + gm.HOUR and seen["arts"]["lesson"] and tale["title"] not in str(seen)
    assert tale["voice"] not in treasures.text(world.thing(item), one)


def test_a_treasure_is_found_used_up_bought_and_left_by_the_dead(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play, merit=210, hurt=5)
    pill = {"name": "Nine-Breath Recovery Pill", "about": "It closes wounds.", "data": {"treasure": {"kind": "consumable", "item_name": "Nine-Breath Recovery Pill"}, "uses": 2}}
    has = lambda seen: [one["label"] for one in seen["you"]["items"] if "treasure" in one][1:]  # the first came with them from home
    with world.saving():
        treasures.lay(world, pill, world.thing(who["player"])["place"], "empire")
    seen = play.act(who, "A mat.", "TIME | 1 minute")
    assert "Hidden here" in play.asked[-2] and pill["name"] not in str(seen | {"standing": seen["standing"] | {"shelf": []}})  # another of the same kind is for sale
    seen = play.act(who, "THE PLACE", "Under the third mat lies a Nine-Breath Recovery Pill.", "NONE", text="I look under the mats.")
    assert "searches and finds it" in play.asked[-2] and not has(seen)
    seen = play.act(who, text="I pick up Nine-Breath Recovery Pill.")
    assert has(seen) == ["Nine-Breath Recovery Pill (2 left)"]
    swallow = lambda: play.act(who, "Nine-Breath Recovery Pill", "It is bitter.", "TIME | 1 minute\nHEAL | you | the pill\nGONE | recovery pill | swallowed", text="I swallow one of the pills.")
    with world.saving():
        for name, left in (("Firebolt Talisman", 2), (pill["name"], 1)):  # the pill is one of another lot
            world.learns([who["player"]], treasures.lay(world, treasures.made({"kind": "consumable", "item_name": name}, left), who["player"], "empire"))
    seen = play.act(who, "Nine-Breath Recovery Pill", "The pill burns away. Old Hu looks up.", "PERSON | Old Hu | a porter, sixty | | here", text="I swallow one of the pills.")
    assert f"It gives {seen['you']['name']} back" in play.asked[-2] and seen["you"]["hurt"] <= 1
    seen = play.act(who, "He puts it away.", "NONE", text="I give Firebolt Talisman to Old Hu.")
    assert has(seen) == ["Nine-Breath Recovery Pill (2 left)"]
    assert len(has(swallow())) == 1
    friend = world.thing(play.born("She looks up.", "TIME | 1 minute", party=who["party"])["player"])
    with world.saving():
        world.change(friend["id"], data={**friend["data"], "hurt": 9, "dying": {"good": 0, "bad": 2}})
        world.learns([who["player"]], treasures.lay(world, treasures.made({"kind": "consumable", "item_name": "Minor Qi-Returning Pill"}, 1), who["player"], "empire"))
    assert len(has(play.act(who, f"{pill['name']} | {friend['name']}", "She swallows.", "TIME | 1 minute", text="I put the last pill on her tongue."))) == 1
    assert not has(play.act(who, "Minor Qi-Returning Pill | Old Hu", "He swallows.", "TIME | 1 minute", text="I give Old Hu the other pill."))  # he has no Qi that the game counts
    assert "dying" not in world.thing(friend["id"])["data"]  # it works on whoever gets it
    wonder, blade, curio, far = seen["standing"]["shelf"][2:6]
    seen = play.act(who, "It is cold, for nine merit.", "TIME | 1 minute", text=f"I pay for the {blade['name']}.")
    assert blade["cost"] == {"text": "200 merit", "can": True} and curio["cost"]["text"].endswith(" merit") and far["cost"] == {"text": "2000 merit", "can": False} and seen["standing"]["merit"] == 10
    assert world.bodies.borne[seen["you"]["name"]][1:] == has(seen) == [blade["name"]] and blade["name"] not in str(seen["standing"]["shelf"])
    looks = "TIME | 1 minute\nPERSON | Old Hu | a porter, sixty | | here\nITEM | " + blade["name"] + " | | Old Hu"
    assert has(play.act(who, "He looks at it.", looks, text="I show Old Hu the blade.")) == [blade["name"]]
    play.act(who, "He has it.", OSError("now"), text=f"I give {blade['name']} to Old Hu.")
    assert not play.game.live[who["party"]]["eyes"]  # losing the record cannot block the friend
    seen = play.act(who, "NONE", "He bows.", "NONE")
    assert world.bodies.borne[seen["you"]["name"]][1:] == has(seen) == []
    assert has(play.act(who, "Nobody saw.", "NONE", text=f"I steal {wonder['name']}.")) == [wonder["name"]]
    play.stage(who, ("GONE", "Old Hu", "killed by a falling beam"))
    seen = play.game.view(who["party"], who["player"])
    assert next(one["at"] for one in seen["known"] if one["name"] == blade["name"]) == seen["place"]["name"]
    monkeypatch.setattr(treasures, "OWNED", {False: 1})
    lying = lambda: [item["name"] for item in world.things("kind='item' AND holder=? ORDER BY id", seen["place"]["id"])]
    play.act(who, "Old Hu", "In the left one.", "NONE", text="I pull off his boots.")
    assert world.named("Old Hu", "person")["data"]["searched"] and lying()[-1] in play.asked[-2]
    count = len(lying())
    play.act(who, "Old Hu", "Just the boots.", "NONE", text="I check his boots again.")
    assert len(lying()) == count  # nobody gets a second purse
    with world.saving():
        treasures.lay(world, pill, seen["place"]["id"], "empire")
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 1)
    seen = play.act(who, "THE PLACE", f"The {pill['name']} lies underneath.", "NONE", text="I look under him.")
    assert has(seen) == [wonder["name"]]
    play.act(who, text=f"I pick up {blade['name']}.")
    seen = play.act(who, text=f"I pick up {pill['name']}.")
    assert set(has(seen)) == {wonder["name"], blade["name"], f"{pill['name']} (2 left)"} and seen["skip"]


def test_a_blind_stone_is_cut_or_sold_and_what_is_in_it_stays_in_the_world(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(mind, "does", lambda *_: 0)  # everybody takes what they want
    who, world = play.born(), play.game.world
    has, scene = lambda: world.thing(who["player"])["data"], lambda: gm.Scene(world, who["party"], who["player"])

    def buys(inside):
        """The next day on which such a stone is on the blocks, and the first cut in it."""
        with world.saving():
            unthreatened(world, who)
            world.change(who["player"], data={**has(), "coin": 5000})
            world.set("clock", world.now // 1440 * 1440 + 1440 + 9 * 60)
            while not (there := [one for one in stones.bench(scene()) if one["inside"] == inside]):
                world.set("clock", world.now + 1440)
        seen = play.act(who, "A cut.", "TIME | 1 minute", text=f"I buy {there[0]['name']}.")
        assert seen["you"]["coin"] == 5000 - there[0]["price"] and there[0]["name"] == seen["stones"]["under"]["name"] and there[0]["name"] not in str(stones.bench(scene()))
        assert seen["stones"]["under"]["window"] in play.asked[-2] and "neither do you" in play.asked[-2]
        return there[0], seen["stones"]["under"]

    assert play.game.view(who["party"], who["player"])["stones"] == {"at": "The Stone Yard"}
    with world.saving():
        world.set("stones", [world.now // 1440, [one["name"] for one in stones.bench(scene())[1:]]])
        assert "nearly bare" in stones.comes(scene(), [])  # late in the day nobody else has bought a stone
        world.set("stones", [0, []])
    seen = play.act(who, "Awnings.", "TIME | 1 minute", text="Go to The Stone Yard.")
    assert "Somebody else's stone is just under the saw" in play.asked[-2] and seen["place"]["name"] == "The Stone Yard" and len(seen["stones"]["bench"]) == 5  # theirs is gone
    dearest = seen["stones"]["bench"][-1]["name"]
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 1})
    assert dearest in str(play.act(who, "They laugh.", "TIME | 1 minute", text=f"I buy {dearest}.")["stones"]["bench"]) and "gives nobody anything on trust" in play.asked[-2]

    stone, under = buys("thing")
    assert under["name"] in str(play.act(who, "Dust.", "TIME | 1 minute", text="I look at the stone.")["stones"]["under"]) and "is still choosing" in play.asked[-2]  # it waits
    had = {item["name"] for item in scene().items(who["player"])}
    seen = play.act(who, "It opens.", "TIME | 1 minute\nCOIN | you | +9 GT | the crystal", text="Cut on.")
    what = next(item for item in seen["you"]["items"] if item["name"] not in had)
    assert treasures.told([world.named(what["name"], "item")]) in play.asked[-2] and seen["you"]["coin"] == 5000 - stone["price"] and "under" not in seen["stones"]
    play.act(who, "A shadow.", "TIME | 1 minute", text="I wait.")
    assert f"{under['by']}, who wanted the" in play.asked[-2]

    stone, under = buys("thing")
    seen = play.act(who, "It opens.", "TIME | 1 minute", kind="deal", text="")  # whoever has bought it has what was in it
    found = world.one("SELECT * FROM thing WHERE kind='item' ORDER BY id DESC")
    assert world.thing(found["holder"])["name"] == under["by"] and found["name"] in play.asked[-2] and mortal.coins(seen["you"]["coin"] - 5000 + stone["price"]) == under["offer"]

    buys("light")
    seen = play.act(who, "It opens.", "TIME | 1 minute", kind="cut", text="")
    assert "for the crystal in" in str(seen["lines"][-1:]) + str(seen["lines"]) and "weighs it" in play.asked[-2]
    monkeypatch.setattr(pace, "left", LEFT)
    buys("alive")
    seen = play.act(who, "It opens.", "TIME | 1 minute", kind="cut", text="")
    assert "What was in it is alive" in play.asked[-2] and world.thing(who["party"])["data"]["scene"] in (2, 3) and world.thing(who["party"])["data"]["behind"]


def test_a_hidden_vein_is_found_veiled_and_shared(play, monkeypatch):
    from story import veins
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(wilds, "meets", lambda *_: "")
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # nobody they meet comes at them
    who, world = disciple(play, coin=5000, merit=60, attained={QI: 296})
    act = lambda kind, text: play.act(who, "Under the racks.", "TIME | 1 minute", kind=kind, text=text)
    title, flags = "The Dry Seam", "Spiritual Veiling Flags"
    assert act("buy", flags)["standing"]["merit"] == 10
    act("travel", "Xiazhou")
    assert title not in str(act("you", "Ask about signs of qi"))
    assert title not in str(act("you", "Follow the sign"))
    seen = act("you", "Follow the sign")
    assert seen["place"]["name"] == title
    card = lambda seen, title=title: next(one for one in seen["veins"] if one["title"] == title)
    seen = act("vein", "Plant " + flags)
    assert flags not in {item["name"] for item in seen["you"]["items"]} and card(seen)["veil"] == veins.FLAGS[1]
    seen = act("cultivate", "2 | ")
    assert gathered(seen) == 300 and card(seen)["hours"] == 38 and seen["sits"]["site"] == 1
    bonus = standing._bonus(gm.Scene(world, who["party"]).actor, QI)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if high == 20 else low)
    seen = act("rise", f"mat | {Sheets.ARTS[3]}= |  |  |  |  |  |  | ")
    roll = next(line["data"] for line in reversed(seen["lines"]) if line["kind"] == "roll")
    assert roll["bonus"] == bonus + 1 and len(roll["dice"]) == 2 and seen["you"]["level"] == 2
    assert card(seen)["hours"] == 28
    for breach in (1, 2):
        act("travel", "Xiazhou")
        with world.saving():
            world.set("clock", world.now + days.SEASON * 1440)
        seen = act("travel", title)
        row = veins.state(world, title)
        assert row["trace"] and row["breaches"] == breach and bool(row.get("visitor")) == (breach == 2), row
        assert card(seen)["hours"] == 40
    visitor = row["visitor"]
    seen = act("vein", "Share it")
    assert visitor in veins.state(world, title)["friends"] and seen["sits"]["hour"] == 4
    bought = next(one for one in veins.every("empire").values() if one["kind"] == "hidden" and one["title"] != title)
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        world.learns([who["player"]], wilds._place(scene, bought["title"], bought["about"], bought["at"], bought["by"], vein=True))
    seen = play.act(who, "Here it is.", "NONE", text=f"I travel to {bought['title']}.")
    assert seen["place"]["name"] == bought["title"] and card(seen, bought["title"])


def test_a_seat_at_a_held_vein_is_won_in_a_bout(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(wilds, "meets", lambda *_: "")
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # nobody they meet comes at them
    who, world = disciple(play, coin=5000)
    act = lambda kind, text: play.act(who, "On the cliff.", "TIME | 1 minute", kind=kind, text=text)
    seen = act("you", "I go to The Far Seat.")  # by way of Wanghai, days from here
    assert world.now > 1440 and "Wanghai" in play.asked[-2]
    assert seen["sits"]["hour"] == 1 and not seen["sits"]["site"] and "agreed or done yet" in play.asked[-2]
    act("travel", "Wanghai")
    seen = act("you", "I go to The Far Seat. Bout!")  # both halves of the sentence happen
    assert seen["fight"]["bout"] and seen["fight"]["names"][1] == "Lu Shan"
    seen = act("fight", "")
    assert not seen["fight"] and seen["sits"]["hour"] == 3 and seen["sits"]["site"] == 2
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    seen = act("cultivate", "2 | ")
    assert seen["you"]["marks"][0]["kind"] == "injury"


def test_jade_speaks_only_to_its_reader_and_breaks_on_the_last_use(play, monkeypatch):
    from story import slips, tongues
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    one, marks = scene.actor, []
    data = one["data"]
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    for kind in ("thought", "lesson", "word", "place", "person", "tongue", "false", "idle", "art", "method", "version"):
        row = next(r for r in slips.every().values() if r["kind"] == kind and r["land"] == "empire")
        title, gives = row["title"], row["gives"]
        item = treasures.made(dict(kind="slip", title=title, n=1))
        assert row["inside"] not in treasures.told([item]) and "hair crack" in item["about"]
        with world.saving():
            key = treasures.lay(world, item, one["id"], "empire")
            if kind in manuals.KINDS:
                spec = slips.book(item["data"]["treasure"])
                data.setdefault("unsealed", []).append(manuals.name(spec))
            _, text = manuals.train(scene, marks, f"jade {key}")
            assert row["inside"] in text and row["inside"] in slips.card(one, world.thing(key))
            assert world.thing(key)["state"] == "cracked" and world.thing(key)["holder"] is None
            if kind == "thought":
                assert data["mulls"][-1]["what"] == gives
            elif kind == "lesson":
                assert data["lesson"] == data["jade_notes"][title] == gives
            elif kind == "word":
                assert gives.split(" | ")[1] in data["jade_notes"][title]
            elif kind == "place":
                assert data["jade_notes"][title] in world.setting("found")
            elif kind == "person":
                assert world.named(gives.split(",")[0], "person")["data"]["wants"] == gives.split(" | ")[1]
            elif kind == "tongue":
                assert tongues.known(one)[gives] > 0
            elif kind == "false":
                assert data["marks"][-1]["feels"] in gives
            elif kind == "idle":
                assert title not in data["jade_notes"]
            elif kind == "method":
                assert spec["id"] in data.get("scriptures", {}) or one["body"]["method"] == gives
            else:
                assert spec["id"] in arts.held(one) | arts.met(one)


def test_a_broken_fighting_slip_still_counts_against_the_carving(play, monkeypatch):
    from story import slips
    import random
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    key = next(k for k in manuals._every("techniques", 1) if manuals.library.books()[k]["cl"] == 1)
    book = manuals.library.books()[key] | dict(form="slip", copies=1, uses=1, land="empire", outside="A white chip.")
    monkeypatch.setitem(manuals.library.books(), key, book)
    monkeypatch.setattr(manuals, "subject", manuals.subject.__wrapped__)
    monkeypatch.setattr(manuals, "_every", manuals._every.__wrapped__)
    assert key not in manuals._every("techniques", 1)
    row = slips.every.__wrapped__()[book["name"]]
    monkeypatch.setattr(slips, "every", lambda: {row["title"]: row})
    monkeypatch.setattr(world.bodies, "studies", lambda one, book, *args: one["data"].update(studied=book), raising=False)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    with world.saving():
        draw = lambda: slips.draw(world, random.Random(1), "empire", "road")
        item = treasures.lay(world, draw(), who["player"], "empire")
        assert not draw()
        slips.read(scene, [], world.thing(item))
        assert scene.actor["data"]["studied"] == key
        assert world.thing(item)["state"] == "cracked" and not draw()


def test_forbidden_pieces_have_real_homes_and_an_unnamed_picture(play, monkeypatch):
    from story import libraries
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    pieces = masterworks.drawn(world.reign)
    works = {name for name, work in masterworks.every().items() if "price" in work}
    for title in works:
        rows = [pieces[title, i] for i in range(1, 5)]
        assert len({r["land"] for r in rows}) == 4
        for row in rows:
            land, spot, kind = row["land"], row["spot"], row["kind"]
            assert kind in ("deep", "grave", "ruler", "beast", "vast", "forbidden")
            assert spot in dict(masterworks._spots(kind, land)) and spot not in libraries.every(land)
            assert not treasures.tradable(treasures.made(row["spec"]))
    assert works and not masterworks.journal(scene)
    assert not any(w in str(standing.shelf(scene)) for w in works)
    title = next(name for name in works if pieces[name, 1]["spec"]["teaches"] == "art")
    spec, other = pieces[title, 1]["spec"], pieces[title, 2]
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    with world.saving():
        for _ in range(2):
            masterworks.study(scene, [], spec)
        assert scene.actor["data"]["marks"][-1]["weight"] == 1
        clue, = masterworks.journal(scene)[0]["clues"]
        assert clue in pieces[title, 1]["text"] and other["spot"] not in clue and other["town"] not in clue
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
        for land in ("empire", "ladder"):
            lib = next(row for row in libraries.every(land).values() if len(row["floors"]) >= 4)
            choice, = masterworks.research(scene, lib).values()
            masterworks.trace(scene, [], lib, choice[0].split(" | ")[1])
            assert not masterworks.research(scene, lib)
        assert other["town"] in masterworks.journal(scene)[0]["clues"][0]
