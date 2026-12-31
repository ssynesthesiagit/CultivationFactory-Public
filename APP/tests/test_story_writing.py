"""A book keeps the art that its author put on the page."""
import json
from collections import Counter

from combat.factory_compiler import compile_character
from story import arts, body, gm, libraries, manuals, mortal, purse, treasures, writing
from story.world import DAY
from tests.story_play import QI, disciple, play
from tests.test_manuals import ARMS, _sheet

AIR = "AIR_BASE_WIND_LASH"
GALE = "tianxia.talent.air.gale_push_drawing_breath_vector"
ASH = "ASH_BASE_ASHFALL"
SOOT = "tianxia.talent.ash.soot_in_the_lungs_ashfall_talent"


def _scene(world, who):
    return gm.Scene(world, who["party"], who["player"])


def _write(scene, **more):
    with scene.world.saving():
        writing.record(scene, [], json.dumps(dict(base=AIR, option="Push 5 ft", damage="bludgeoning", name="Red Wind", title="Two Fans") | more))
        scene.keep()
    return writing.originals(scene)[0]


def test_one_fighter_writes_a_page_and_another_uses_it_in_a_fight(play, monkeypatch, tmp_path):
    """A pupil must be able to fight with a gift after the original has changed."""
    from app.api import create_app
    from catalog.service import CatalogService
    from creation import core
    from creation.dice import Dice
    from tests.conftest import ROOT, Settings
    from tests.test_auto_docket import _fight, _do

    author, world = disciple(play, learned=[ASH, SOOT, AIR], coin=10000)
    start = world.now
    draft = {"base": ASH, "with": [SOOT], "damage": "fire", "name": "Red Sky",
             "says": "Ash falls from one sleeve.", "title": "Two Fans", "about": "A pair of paper fans."}
    seen = play.act(author, "They dry the ink.", "TIME | 1 hour", kind="scribe", text=json.dumps(draft))
    assert seen["you"]["coin"] == 8000 and world.now - start == 4 * DAY and draft["says"] in play.asked[-2]
    [original] = seen["writing"]
    seen = play.act(author, "Dry ink.", "TIME | 1 minute", kind="copy", text=str(original["id"]))
    assert seen["you"]["coin"] == 7800 and world.now - start == 5 * DAY
    child, _ = disciple(play)
    scene = _scene(world, author)
    with world.saving():
        writing.retitle(scene, f"{original['id']} Winter Sky")
    updated = _write(scene, item=original["id"], title="")
    assert manuals.of(updated)["name"] == "Winter Sky"
    copy = next(item for item in manuals.books(scene) if item["id"] != original["id"])
    book = copy["data"]["treasure"]["book"]
    assert book["name"] == "Two Fans"
    [move] = book["techniques"]
    assert updated["data"]["treasure"]["book"]["techniques"][:1] == [move] and len(manuals.of(updated)["techniques"]) == 2
    assert manuals._has(scene.actor, copy["data"]["treasure"])
    state = create_app(Settings.from_env(ROOT, tmp_path / "factory")).state
    CatalogService(state.db).rebuild_core(ROOT)
    world.bodies = bodies = body.Bodies(state, state.agent_seats.table)
    monkeypatch.setattr(core, "Dice", lambda _: Dice(1))  # the same pupil in every run
    project = bodies._make("Lin", "Way of Air", 1, {"path": [body._id(QI)], "aspect": ["tianxia.aspect.air"], "second_path": [], "versions": []})
    with world.saving():
        pupil = world.thing(child["player"])
        scene.hand([], copy, pupil)
        world.change(pupil["id"], data=pupil["data"] | {"project": project})
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    read = play.act(child, "Leaves.", "TIME | 1 minute", kind="train", text=copy["name"])
    assert read["journal"]["books"][0]["name"] == book["name"]
    assert move["id"] in {row["id"] for row in bodies.ahead(_scene(world, child).actor, QI)["study"]}
    play.act(child, "Ash.", "TIME | 1 minute", kind="train", text=copy["name"] + "=" + move["id"])
    assert bodies._sheet(project)["manuals"] == [dict(id=book["id"], book=book, learned=[move["id"]])]
    engine = _fight(bodies._sheet(project), seed="ASH")
    _do(engine, "Red Sky")
    assert engine.state.zones
    # The later edition adds a second choice at the next level without replacing the first.
    one = _scene(world, child).actor
    newer = updated["data"]["treasure"]["book"]
    second = newer["techniques"][1]
    bodies.studies(one, newer)
    ahead = bodies.ahead(one, QI)
    assert [row["id"] for row in ahead["study"]] == [second["id"]]
    bodies.rise(one, QI, "", study=second["id"])
    assert bodies._sheet(project)["manuals"][0]["learned"] == [move["id"], second["id"]]


def test_every_page_offered_in_three_ways_has_one_action():
    """A player must never pay for a blank page or get several moves for one choice."""
    records = arts.rule_json(arts.RECORD)["mechanics"]
    for way in ("air", "ash", "dark"):
        aspect = "tianxia.aspect." + way
        one = {"body": {"arts": [key for key, row in records.items() if row.get("aspect_id") == aspect and "#" not in key]}}
        pages = []
        for art in writing.offers(one):
            base = art["key"]
            for built in [[], *([row["key"]] for row in writing.offers(one, base)["more"])]:
                for choice in writing.offers(one, base, built)["choices"]:
                    design = writing._design(base, built, choice["option"], choice["damage"])
                    pages.append(dict(design, id=f"manual.check.{len(pages)}", name=art["name"], says="Watch."))
        assert pages
        for at in range(0, len(pages), 48):
            batch = pages[at:at + 48]
            book = dict(id="manual.check", techniques=batch, aspect=aspect, cl=1)
            keys = [row["id"] for row in batch]
            sheet = _sheet([], manuals=[dict(id=book["id"], book=book, learned=keys)],
                           equipment=[{"starting_kit": {"items": [{"item_id": f"tianxia.mortal.{arm}", "wielded": True} for arm in ARMS]}}])
            actions = compile_character(sheet, actor_id="actor:me")["action_catalog"]
            found = {(row["parameters"]["typed"].get("source"), row["display_name"].split(":")[0]) for row in actions if row["parameters"].get("typed")}
            assert Counter(source for source, _ in found if source in keys) == Counter(keys)


def test_one_technique_waits_for_its_level(play, monkeypatch):
    """The harder technique must wait even when the first page is open."""
    who, world = disciple(play)
    scene = _scene(world, who)
    source = next(book for book in manuals.library.books().values() if book["cl"] == 1 and len(book["techniques"]) >= 2 and manuals.describe(book)["grade"] == 1)
    monkeypatch.setattr(manuals, "subject", manuals.subject.__wrapped__)  # keep synthetic pages out of the shared cache
    pages = [dict(row, id=f"manual.test.{i}", cl=level) for i, (row, level) in enumerate(zip(source["techniques"], (1, 5)))]
    book = dict(source, id="manual.test", form="paper", techniques=pages, land="empire")
    monkeypatch.setitem(manuals.library.books(), book["id"], book)
    for page in pages:
        monkeypatch.setitem(manuals.library.techniques(), page["id"], page | {"book": book["id"], "aspect": book["aspect"]})
    spec = manuals.passed_on(mortal.chance, "techniques", book["id"])
    assert spec["copy"] == "Loose Sheet" and spec["state"] != "torn"
    item = treasures.made(spec, known=True)
    with world.saving():
        treasures.lay(world, item, who["player"], "empire")
    assert item["worth"] == 5000
    card = libraries._book(scene, next(iter(libraries.every("empire").values())), spec)
    assert [move["wait"] for move in card["moves"]] == ["", "It asks for level 5."]
    assert "Study " + pages[1]["name"] not in manuals.meant(scene)
    start = world.now
    assert "level 5" in manuals.train(scene, [], item["name"] + "=" + pages[1]["id"])[1] and world.now == start
    scene.actor["body"]["level"] = 5
    assert "Study " + pages[1]["name"] in manuals.meant(scene)


def test_a_copy_brings_half_as_much_after_a_sale(play, monkeypatch):
    """Changing towns must keep the discount while only the first town knows the author's style."""
    who, world = disciple(play, learned=[AIR, GALE], coin=10000)
    scene = _scene(world, who)
    from tests.story_play import pick, selected
    kind, draft = selected(writing, scene, "I write down how I throw the wind with Gale Push in it", pick("Wind Lash"))
    assert kind == "scribe" and json.loads(draft)["with"] == [GALE + "#gale_push"]
    with world.saving():
        writing.record(scene, [], draft)
        writing.copy(scene, [], str(writing.originals(scene)[0]["id"]))
        item = manuals.books(scene)[-1]
        first = sum(purse.counter(scene, item))
        purse.sold(scene, [], item)
        assert item["data"]["treasure"]["book"]["by"] in writing.page(scene)
        assert sum(purse.counter(scene, item)) < first // 2  # this town has also just bought a book
        monkeypatch.setattr(purse, "place", lambda scene: "Another town")
        assert sum(purse.counter(scene, item)) == first // 2 and not writing.page(scene)


def test_a_later_hero_finds_the_authors_book(play):
    """A gift earns lasting entry and the final version must survive the author's death."""
    who, world = disciple(play, learned=[AIR, ASH], coin=10000)
    scene = _scene(world, who)
    original = _write(scene)
    lib = next(iter(libraries.every("empire").values()))
    with world.saving():
        scene.on_go([], lib["title"], "A reading room.", lib["town"])
        writing.copy(scene, [], str(original["id"]))
        writing.leave(scene, [], str(manuals.books(scene)[-1]["id"]))
        scene.keep()
    assert libraries._up(scene.actor, lib, world.now + 1000 * DAY) >= 1
    assert any("book" in row for row in libraries.shelf(world, lib, 1))
    for i in range(3):
        updated = _write(scene, item=original["id"], base=ASH, option="", damage="", name=f"Ember {i}", fights="Keep moving. Cover the road in ash.")
    final = manuals.of(updated)
    assert final["form"] == "legacy" and "Way of Ash" in final["of"] and final["fights"] in final["says"]
    assert treasures.price(updated) == 15000
    with world.saving():
        scene.dies(scene.actor, "Old age")
        scene.keep()
    later, _ = disciple(play)
    reader = _scene(world, later)
    found = [libraries._book(reader, lib, spec) for lib in libraries.every("empire").values() for spec in libraries.shelf(world, lib, 1)
             if spec["id"] == final["id"] and len(spec["book"]["techniques"]) == 4]
    assert len(found) == 1 and scene.actor["name"] in found[0]["about"] and found[0]["moves"][0]["key"] == final["techniques"][0]["id"]
