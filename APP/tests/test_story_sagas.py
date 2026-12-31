"""A world changes whether or not a character looks. Only the moment they saw goes in their journal."""
from time import perf_counter

from story import atlas, crossing, days, gm, hidden, inns, journal, pace, powers, purse, sagas
from story.world import DAY, World
from tests.story_play import Sheets, play


STORY = """# The Bell Founder
Shape: Follow one cracked mould.
Lands: empire, jambudvipa
Wakes: 5 5
True: A false bottom holds the missing silver.
Weight: The bell is never lost.

## People
- Wen Pei | founder, she, 43 | empire, Baizha | 8 body | Wants: A file. Knows: The weight. Hides: A key. Says: "Lift."

## 1. The casting | 8
Tells: The furnace is cold.
World: news | empire, Baizha | Nobody rang the bell.
World: sky | empire | Rust falls.
World: price | empire | grain 3
World: war | empire, Jiubao | Tea Gate
World: shut | empire, Jiubao
Meet: empire, Baizha | Wen Pei holds out the rope. She asks {name} to pull. | The rope wakes the watch.
Asks: Has {name} rung the bell? -> B
Else: 2

## 2. A journey | 12
Tells: She has gone.
World: goes | Wen Pei | jambudvipa, Kosal
World: rumour | empire | The bell is broken.
Else: A

## A. Ash | end
Tells: The last fire is out.
World: dead | Wen Pei
World: ruler | empire, Baizha | The Founders
World: peace | empire, Jiubao | Tea Gate
World: open | empire, Jiubao
World: price | empire | lodging 2
World: custom | empire, Baizha | They wear bells.
Later: Every door has a rope.

## B. The alarm | end
Tells: The watch comes.
World: custom | empire, Baizha | They keep watch in pairs.
Later: The bell still rings.
"""

GO_ON = sagas.go_on


def start(world, monkeypatch, count=1):
    books = {str(n): sagas._read(STORY) for n in range(count)}
    monkeypatch.setattr(sagas, "book", lambda: books)
    world.set("sagas", None)
    today = world.now // DAY
    sagas.go_on(world, today)
    world.set("clock", world.now + 5 * DAY)
    sagas.go_on(world, today + 5)
    return today


def test_sagas_keep_dates_and_change_the_price_paid_even_after_a_year_away(play, monkeypatch):
    monkeypatch.setattr(sagas, "go_on", GO_ON)
    who, world = play.born(), play.game.world
    with world.saving():
        scene = gm.Scene(world, who["party"])
        world.set("clock", 70 * DAY)
        start(world, monkeypatch)
        assert "Rust falls" in days.season(scene.land, world.now, world)["sky"]
        assert "Tea Gate" in powers.card(world, "empire", "Jiubao")["terms"]
        assert "Jiubao" in powers.card(world, "steppe", "Tea Gate")["terms"]
        assert powers.shut(world, "empire", "Jiubao") and powers.open_(world, "empire", "strife")
        assert sagas.prices(scene)("sack of grain", 17) == 51
        world.set("clock", 500 * DAY)
        sagas.go_on(world, 500)
        state = world.setting("sagas")
        end = state["ended"]["0"]
        assert not state["live"] and (end["act"], end["since"]) == ("A", 95)
        person = world.thing(end["people"]["Wen Pei"])
        assert (person["state"], person["region"], person["at"]) == ("dead", "jambudvipa", 75 * DAY)
        assert world.one("SELECT at FROM event WHERE text='The bell is broken.'")["at"] == 83 * DAY
        assert not powers.shut(world, "empire", "Jiubao") and not powers.open_(world, "empire", "strife")
        assert powers.ruler(world, "empire", "Baizha")["head"] == "The Founders"
        assert "They wear bells." in next(card["heard"] for card in crossing.cities(scene) if card["title"] == "Baizha")
        assert "They wear bells." in sagas.here(scene) and "Every door has a rope." in sagas.here(scene)
        assert "Every door has a rope." not in sagas.customs(state, "empire", "Baizha", 94 + atlas.YEAR * atlas.SEASON)
        assert not sagas.sky(world, "empire") and sagas.prices(scene)("grain", 17) == 17
        inn = next(row for row in inns.near(scene).values() if row["kind"] == "inns")
        scene.on_go([], inn["name"])
        price = inns.beds(scene, 0)["Common floor"]
        scene.actor["data"]["coin"] = 100
        purse.sleep(scene, [], "Common floor")
        assert scene.actor["data"]["coin"] == 100 - 2 * price


def test_saga_meeting_is_an_ordinary_matter_with_the_founder_in_person(play, monkeypatch):
    monkeypatch.setattr(sagas, "go_on", GO_ON)
    who, world = play.born(), play.game.world
    with world.saving():
        scene = gm.Scene(world, who["party"])
        start(world, monkeypatch)
        monkeypatch.setattr(hidden, "falls", lambda chance: chance == 1 / 4)
        hand, place, more = pace._matter(scene, world.now)
        assert "Wen Pei holds out the rope." in hand and "Wen Pei: founder" in hand
        pace.go(scene, dict(more, at=world.now, night=False, place=place))
        wen = world.thing(more["who"])
        assert (wen["place"], wen["data"]["path"], wen["data"]["age"]) == (scene.place["id"], "Body Refining", 43)
        assert "A key." in sagas.page(scene) and scene.party["data"]["behind"] == "The rope wakes the watch."
        assert not sagas.meet(scene, "Bao", world.now)
        world.change(wen["id"], state="dead")
        assert "Wen Pei is dead" in sagas.page(scene)


def test_a_saga_question_turns_the_world_and_the_town_remembers(play, monkeypatch):
    monkeypatch.setattr(sagas, "go_on", GO_ON)
    who, world = play.born(), play.game.world
    with world.saving():
        start(world, monkeypatch)
        scene = gm.Scene(world, who["party"])
        def answer(system, question, shape):
            assert system == gm.DEED and f"1. Has {scene.actor['name']} rung the bell?" in question and '"SAGA | " [0-1]' in shape
            return "SAGA | 1"
        scene.save(gm.deeds(scene, "I ring the bell.", [], answer))
        assert world.setting("sagas")["ended"]["0"]["act"] == "B"
        assert "They keep watch in pairs." in sagas.here(scene)
        assert world.notes(powers._place(world, "empire", "Baizha"), "fact")[-1] == f"{scene.actor['name']} has rung the bell."


def test_saga_meetings_are_each_players_own_and_the_player_sees_only_the_first_sentence(play, monkeypatch):
    monkeypatch.setattr(sagas, "go_on", GO_ON)
    left, world = play.born(), play.game.world
    right = play.born("A visitor.", "TIME | 1 minute", party=left["party"])
    with world.saving():
        start(world, monkeypatch)
        a, b = (gm.Scene(world, who["party"], who["player"]) for who in (left, right))
        more, _ = sagas.meet(a, "Bao", world.now)
        pace.begins(a, more)
        a.keep()
        assert not journal.memories(b) and sagas.meet(b, "Bao", world.now)
        assert "A false bottom" in sagas.page(a)
        view = play.game.view(left["party"], left["player"])
        assert view["memories"] == [dict(name=f"Day 6, {a.place['name']}", about="Wen Pei holds out the rope.")]
        assert all(word not in str(view) for word in ("The Bell Founder", "A false bottom", "The rope wakes", "Follow one cracked mould"))
        a.save([["SAGA", "1"]])
        assert not sagas.meet(b, "Bao", world.now) and "They keep watch in pairs." in sagas.here(b)


def test_idle_saga_days_do_no_writes_and_four_slots_reopen_on_the_exact_day(tmp_path, monkeypatch):
    world = World(tmp_path)
    with world.saving():
        world.set("clock", 0)
        start(world, monkeypatch, 6)
        assert len(world.setting("sagas")["live"]) == 4
        writes, start_time = world.db.total_changes, perf_counter()
        for _ in range(1000):
            sagas.go_on(world, 6)
        assert world.db.total_changes == writes and perf_counter() - start_time < .25
        world.bodies = Sheets(tmp_path)
        world.set("clock", 100 * DAY)
        sagas.go_on(world, 100)
        assert sorted(row["since"] for row in world.setting("sagas")["ended"].values()) == [25] * 4 + [45] * 2
    world.db.close()


def test_a_town_emptied_during_a_blockade_can_be_visited_for_what_remains(tmp_path, monkeypatch):
    world = World(tmp_path)
    world.bodies = Sheets(tmp_path)
    tale = sagas.book()["straight-on"]
    monkeypatch.setattr(sagas, "book", lambda: {"straight-on": tale})
    with world.saving():
        world.set("clock", 0)
        sagas.go_on(world, 0)
        while not powers.shut(world, "ocean", "Breastbone"):
            day = world.sagas["due"]
            world.set("clock", day * DAY)
            sagas.go_on(world, day)
        hero = world.add("player", "Shen")
        from types import SimpleNamespace
        scene = SimpleNamespace(world=world, actor=world.thing(hero))
        sagas.settle(scene, "straight-on", 2)
        assert not powers.shut(world, "ocean", "Breastbone")
        assert world.thing(powers._place(world, "ocean", "Breastbone"))["state"] == "ruin"
        assert tale["acts"]["C"]["Later"] in sagas.customs(world.sagas, "ocean", "Breastbone", day + atlas.YEAR * atlas.SEASON)
    world.db.close()
