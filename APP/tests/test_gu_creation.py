"""Make a keeper through the same creation and saved-sheet routes the page uses."""
import pytest

from app.api import create_app
from combat.living_sources import PATH
from creation import core, gu
from creation.leveling import Leveling


def draft(cl):
    return {"id": "jars", "name": "Reed", "story": {}, "level": cl, "power": "heroic", "kept": [], "choices": {"path": [PATH], "depth": ["read"]}}


@pytest.mark.parametrize("cl", [1, 7, 20])
def test_keeper_survives_creation(catalog_environment, monkeypatch, cl):
    state = create_app(catalog_environment["settings"]).state
    rules = state.creation.rules()
    if cl == 7:
        from random import Random
        from tests.test_creation_mind import writer
        from creation import mind
        from story import models
        monkeypatch.setattr(models, "ask", writer(Random(13)))
        model = next(row for row in models.DEFAULTS if row["id"] == "qwen4-tabik")
        made = mind.imagine(rules, {**draft(cl), "idea": "A Gu keeper", "kept": ["path", "depth"]}, lambda part: None, model)
    else:
        made = core.fill(rules, draft(cl), seed=13)
    look = core.look(rules, made)
    assert not look["missing"] and not look["dropped"], (look["missing"], look["dropped"])
    project = state.creation.make(made)
    saved = Leveling(state.creation).stand(project)["sheet"]
    table = state.agent_seats.table
    assert table.sheet(project)["gu"]["places"]["used"] == (3 if cl == 1 else gu.places(cl))
    assert not table.advancement(project)["aspects"]
    if cl >= 7:
        assert saved["path_and_subpath"]["joined_moves"]
    assert saved["path_and_subpath"]["depth"] == gu.reading("jars")
    assert not saved["aspects_and_talents"]["aspect_record_ids"]
    assert len(saved["aspects_and_talents"]["learned_talent_record_ids"]) >= cl + 2
    assert sum(not row["heart"] for row in saved["gu"]) == (3 if cl == 1 else gu.places(cl))
    assert sum(row["heart"] for row in saved["gu"]) == 1 + (cl >= 15)


def test_the_clan_fills_the_places_at_each_grade(catalog_environment):
    from creation.dice import Dice
    from creation.walk import Walk

    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    for level in range(1, 21):
        walk = Walk.__new__(Walk)
        walk.level, walk.draft, walk.dice = level, draft(level), Dice(level)
        walk.fills, walk.finished, walk.quiet = ["dao"], set(), True
        walk.wanted, walk.choices, walk.missing = walk.draft["choices"], {}, []
        gu.first(walk)
        stock = walk.draft["gu"]
        assert gu.awake_places(stock) == (3 if level == 1 else gu.places(level))
        assert sum(row["heart"] for row in stock) == 1 + (level >= 15)
        if level == 1:
            assert sum(gu.KINDS[row["kind"]]["family"] in walk.choices["clan_families"] for row in stock) >= 3
        if level >= 5:
            assert sum(row["grade"] == gu.highest(level) and not row["heart"] for row in stock) == 2


def test_raise_keeps_the_chosen_temper_and_the_joined_move():
    from tests.test_gu import keeper, insect
    sheet = keeper(12)
    sheet["gu"].append(insect("anvil_beetle", temper="Lame"))
    sheet["path_and_subpath"].update(depth="Middling", joined_moves=[{"lead": 4, "supporters": [1]}])
    stock, moves = gu.change(sheet, "raise", [4, 2], "Lame")
    assert stock[2]["grade"] == "Tended" and stock[2]["temper"] == "Lame"
    assert moves == [{"lead": 2, "supporters": [1]}]
    assert len(sheet["gu"]) == 5


def test_sleep_wake_and_a_heart_that_takes_no_place():
    from tests.test_gu import keeper
    sheet = keeper(15)
    sheet["path_and_subpath"]["depth"] = "Deep"
    sheet["gu"], _ = gu.change(sheet, "sleep", [1])
    jars = gu.jars(sheet)
    assert jars["places"] == {"used": 1, "of": 10}
    assert "action" not in jars["list"][0] and jars["list"][1]["action"] == "wake"
    sheet["gu"], _ = gu.change(sheet, "wake", [1])
    assert gu.jars(sheet)["places"]["used"] == 2


def test_bench_prices_two_supporters_and_runs_the_move():
    from tests.test_gu import keeper, insect, bout, names
    from tests import h1_support as h
    sheet = keeper(12)
    sheet["gu"][3] = insect("gate_snail", "Crowned")
    bench = gu.Joined(12, sheet["gu"], sheet["aspects_and_talents"]["learned_talent_record_ids"])
    move = {"lead": 0, "call": "tianxia.talent.anvil_beetle.heel_stamp", "supporters": [1, 3], "name": "The Bell"}
    assert bench.answer(move)["design"]["cost"] == "6 Nectar: 3 + 1 + 2"
    offers = bench.answer()["suggestions"]
    assert len(offers) == 3 and all(len(one["supporters"]) == 2 for one in offers)
    assert bench.why_not({**move, "supporters": [2]})
    sheet["path_and_subpath"]["joined_moves"] = [move]
    engine, _ = bout(sheet)
    assert "The Bell" in names(engine)
    h.use(engine, "The Bell", h.FOE)
    assert "The Bell" not in names(engine)


def test_jars_and_saved_move_follow_the_keeper_up_a_level(catalog_environment):
    state = create_app(catalog_environment["settings"]).state
    made = core.fill(state.creation.rules(), draft(14), seed=7)
    project = state.creation.make(made)
    table = state.agent_seats.table
    jars = table.gu(project, {"do": "sleep", "ids": [1]})["gu"]
    assert not jars["list"][1]["awake"]
    move = {**made["designs"]["joined"][0], "name": "The bell at sunset"}
    table.gu(project, {"do": "joined", "designs": [move]})
    level = Leveling(state.creation)
    assert level.look(project, 15, {})["steps"]
    level.rise(project, 15, {"second_heart": ["2"]})
    sheet = table.sheet(project)
    assert sum(row["heart"] for row in sheet["gu"]["list"]) == 2
    assert not sheet["gu"]["list"][1]["awake"]
    assert sheet["gu"]["joined"]["designs"][0]["name"] == move["name"]
    assert any(row["label"] == move["name"] and row["gu_rank"] == -10 for row in sheet["buttons"])
    given = table.give_gu(project, {"do": "add", "ids": [sheet["gu"]["kinds"][0]["id"]]})["gu"]["list"]
    assert len(given) == len(sheet["gu"]["list"]) + 1


def test_level_into_the_land_and_into_the_valley(catalog_environment):
    state = create_app(catalog_environment["settings"]).state
    level = Leveling(state.creation)
    for cl in (20, 25):
        made = core.fill(state.creation.rules(), {**draft(cl), "id": f"jars-{cl}"}, seed=13)
        project = state.creation.make(made)
        level.rise(project, cl + 1, {})
        land = level.stand(project)["sheet"]["land"]
        assert sum(land["grain"].values()) == 8 + 2 * (cl - 20)
        assert len(land["laws"]) == (2 if cl == 25 else 0)
        assert land["fields"]


def test_undying_at_the_bench_and_replanting_a_field(catalog_environment):
    state = create_app(catalog_environment["settings"]).state
    form = draft(26)
    call = "undying.the_last_coal_of_winter"
    form["choices"].update({"undying:21": [call], "undying:26": ["undying.grandfather_doorstep"]})
    made = core.fill(state.creation.rules(), form, seed=13)
    project = state.creation.make(made)
    table = state.agent_seats.table
    level = Leveling(state.creation)
    lead = len(level.stand(project)["sheet"]["gu"])
    move = {"lead": lead, "call": call, "supporters": [lead + 1]}
    answer = table.gu(project, {"do": "bench", "design": move})
    assert "Honey" in answer["design"]["cost"]
    table.gu(project, {"do": "field", "index": 0, "value": "Wild Corner"})
    assert level.stand(project)["sheet"]["land"]["fields"][0]["beast"] == "wolf"


def test_three_nights_at_the_spring():
    trial = gu.three_nights(15, [22, 21, 22], failures=1, prepared=True, open_night=True)
    assert trial == {"dc": 22, "successes": 2, "advantage": [True, True, False], "opened": True, "gu_level": 1}
    loss = gu.three_nights(15, [20, 19, 19], answers=True, season=True)
    assert loss["advantage"] == [False, True, True] and loss["guest_dies"] and loss["spring_closed"]
    assert (loss["exhaustion"], loss["halve_pools_months"], loss["next_dc"]) == (3, 1, 22)
    assert gu.three_nights(15, [19, 18, 17])["dead"]


@pytest.mark.parametrize("path,cl", [("qi_cultivation", 15), ("body_refining", 12), ("chakra", 10)])
def test_spring_preserves_the_character_and_only_the_chosen_fires(catalog_environment, path, cl):
    from combat.table_advance import apply, path_levels
    from creation.sheet import grown

    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    original = "tianxia.path." + path
    made = core.fill(rules, {**draft(cl), "choices": {"path": [original]}}, seed=10000 + 100 * cl)
    before, _ = grown(rules, made, "draft")
    options = gu.roads(before)
    guest, base = options["guests"][0]["id"], options["hearts"][0]["id"]
    for road in ("keep", "pour"):
        record = gu.come_late(before, road, guest, base=base)
        sheet = apply(before, record)
        assert sheet["identity"]["cultivation_level"] == cl and gu.level_of(sheet) == 1
        for field in ("hit_points", "abilities", "skills"):
            assert sheet["ability_scores_and_statistics"][field] == before["ability_scores_and_statistics"][field]
        assert sheet["gu"][0]["kind"] == guest and gu.awake_places(sheet["gu"]) == 3
        heart, = [row for row in sheet["gu"] if row["heart"]]
        assert record["levels"][-1]["path_levels"] == {original: cl, PATH: 1}
        pools = sheet["ability_scores_and_statistics"]["primary_resource"]["definitions"]
        if road == "keep":
            assert path_levels(sheet) == {original: cl, PATH: 1} and heart["kind"] == guest
            assert len(pools) == 2
            assert sheet["aspects_and_talents"]["aspect_record_ids"] == before["aspects_and_talents"]["aspect_record_ids"]
        else:
            assert path_levels(sheet) == {PATH: 1} and sheet["path_and_subpath"]["half_ap"]
            assert heart["base"] == base and len(heart["talents"]) <= 5
            assert not sheet["aspects_and_talents"]["aspect_record_ids"]
            assert [pool["name"] for pool in pools] == ["Nectar"]


@pytest.mark.parametrize("road", ["keep", "pour"])
def test_each_step_after_the_spring_feeds_one_path(catalog_environment, road):
    state = create_app(catalog_environment["settings"]).state
    qi, rules, table, leveling = "tianxia.path.qi_cultivation", state.creation.rules(), state.agent_seats.table, Leveling(state.creation)
    made = state.creation.make(core.fill(rules, {**draft(5), "choices": {"path": [qi]}}, seed=3))
    table.give_gu(made, {"do": "spring", "road": road, "guest": gu.kinds("Wild")[0]["id"]})

    def step(path, **wanted):
        seen = leveling.look(made, 0, {"advance_path": [path], **wanted}, fill=True)
        assert not seen["missing"] and not seen["dropped"], seen
        leveling.rise(made, seen["level"], seen["choices"], seen["designs"])
        sheet = leveling.stand(made)["sheet"]
        return seen, sheet, sheet["identity"]

    before = leveling.stand(made)["sheet"]
    first = leveling.look(made)
    assert (first["from"], first["level"], first["top"]) == (1, 2, 2) and first["name"].endswith("Gu")
    offered, = (row for row in first["steps"] if row["slot"] == "advance_path") if road == "keep" else [None]
    assert road == "pour" or [row["id"] for row in offered["options"]] == [PATH, qi]
    for level in range(2, 6):  # the fire that lies behind catches up: lessons, and nothing of the character's own
        seen, sheet, who = step(PATH)
        assert (who["path_levels"][PATH], who["cultivation_level"]) == (level, 5)
        assert not any(slot.startswith(("rise:", "talent:", "training:")) for slot in seen["choices"])
        assert sheet["ability_scores_and_statistics"]["abilities"] == before["ability_scores_and_statistics"]["abilities"]
    school = sheet["path_and_subpath"]["subpath_record_ids"]
    assert sum(key.startswith("tianxia.subpath.gu") or ".gu" in key for key in school) == 1, school
    if road == "keep":
        seen, sheet, who = step(qi)
        assert who["path_levels"] == {qi: 6, PATH: 5} and who["cultivation_level"] == 6 and "talent:6" in seen["choices"]
    seen, sheet, who = step(PATH)
    assert who["path_levels"][PATH] == 6 == who["cultivation_level"]
    seen, sheet, who = step(PATH)
    assert who["path_levels"][PATH] == 7 == who["cultivation_level"]
    lessons = [key for key in sheet["aspects_and_talents"]["learned_talent_record_ids"] if gu.CALLS.get(key, {}).get("aspect_id") in gu.KINDS]
    assert len(lessons) >= 7 and bool(sheet["path_and_subpath"].get("joined_moves")) in (True, False)
    table.undo_level(made)
    assert leveling.stand(made)["sheet"]["identity"]["cultivation_level"] == 6
