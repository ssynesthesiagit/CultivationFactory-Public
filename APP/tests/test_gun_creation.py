"""Make a keeper through the same creation and saved-sheet routes the page uses."""
import pytest

from app.api import create_app
from combat.living_sources import PATH
from creation import core, gun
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
        made = mind.imagine(rules, {**draft(cl), "idea": "A Gun keeper", "kept": ["path", "depth"]}, lambda part: None, model)
    else:
        made = core.fill(rules, draft(cl), seed=13)
    look = core.look(rules, made)
    assert not look["missing"] and not look["dropped"], (look["missing"], look["dropped"])
    project = state.creation.make(made)
    saved = Leveling(state.creation).stand(project)["sheet"]
    table = state.agent_seats.table
    used, room = table.sheet(project)["gun"]["title"].split(",")[0].removeprefix("Places ").split("/")
    assert int(used) == int(room) >= 4
    assert not table.advancement(project)["aspects"]
    if cl >= 7:
        assert saved["path_and_subpath"]["joined_moves"]
    assert saved["path_and_subpath"]["depth"] == gun.reading("jars")
    assert not saved["aspects_and_talents"]["aspect_record_ids"]
    assert len(saved["gun"]) >= cl + 6  # the Heart, three of the clan, three more, then one a level
    assert sum(row["heart"] for row in saved["gun"]) == 1 + (cl >= 15)


def test_what_a_keeper_is_born_with(catalog_environment):
    from creation.dice import Dice
    from creation.walk import Walk

    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    for level in (1, 15):
        walk = Walk.__new__(Walk)
        walk.level, walk.draft, walk.dice, walk.menus = level, draft(level), Dice(level), rules.menus
        walk.fills, walk.finished, walk.quiet = ["dao"], set(), True
        walk.wanted, walk.choices, walk.missing, walk.have, walk.features = walk.draft["choices"], {"path": [PATH]}, [], {"talents": set()}, []
        gun.first(walk)
        assert len(walk.choices["heart"]) == 1 + (level >= 15)
        assert all(gun.KINDS[key]["family"] in walk.choices["clan_families"] and gun.KINDS[key]["rank"] == 1 for key in walk.choices["clan_gun"])
        assert len(walk.choices["clan_gun"]) == 3
    assert gun.birth({"choices": {"depth": ["Bottomless"]}})["depth"] == "Bottomless"


def test_raise_keeps_the_chosen_temper_and_the_joined_move():
    from tests.test_gun import keeper, insect
    sheet = keeper(12)
    sheet["gun"].append(insect("anvil_beetle", temper="Lame"))
    sheet["path_and_subpath"].update(depth="Middling", joined_moves=[{"lead": 4, "supporters": [1]}])
    stock, moves = gun.change(sheet, "raise", [4, 2], "Lame")
    assert stock[2]["rank"] == 2 and stock[2]["temper"] == "Lame"
    assert moves == [{"lead": 2, "supporters": [1]}]
    assert len(sheet["gun"]) == 5


def test_sleep_wake_and_a_heart_that_takes_no_place():
    from tests.test_gun import keeper
    sheet = keeper(15)
    sheet["path_and_subpath"]["depth"] = "Deep"
    sheet["gun"], _ = gun.change(sheet, "sleep", [1])
    jars = gun.jars(sheet)
    assert jars["title"] == "Places 1/14"
    assert "action" not in jars["list"][0] and jars["list"][1]["action"] == "wake"
    sheet["gun"], _ = gun.change(sheet, "wake", [1])
    assert gun.jars(sheet)["title"] == "Places 2/14"


def test_bench_prices_two_supporters_and_runs_the_move():
    from tests.test_gun import keeper, insect, bout, names
    from tests import h1_support as h
    sheet = keeper(12)
    sheet["gun"][3] = insect("gate_snail", 3)
    bench = gun.Joined(12, sheet["gun"])
    move = {"lead": 0, "supporters": [1, 3], "name": "The Bell"}
    assert bench.answer(move)["design"]["cost"] == "6 Nectar: 3 + 1 + 2"
    offers = bench.answer()["suggestions"]
    assert len(offers) == 3 and all(len(one["supporters"]) == 2 for one in offers)
    assert bench.why_not({**move, "supporters": [0]})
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
    _, bundle, summary = table._bundle_and_summary(project)  # the sheet shows the Nectar a fight starts with: depth, realm and Gun that hold more
    assert summary["resources"][0]["maximum"] == next(row["maximum"] for row in bundle["actor_template"]["resources"] if row["resource_id"] == "resource:core.nectar") != summary["resource"]["maximum"]
    jars = table.gun(project, {"do": "sleep", "ids": [1]})["gun"]
    assert not jars["list"][1]["awake"]
    move = {**made["designs"]["joined"][0], "name": "The bell at sunset"}
    table.gun(project, {"do": "joined", "designs": [move]})
    level = Leveling(state.creation)
    assert level.look(project, 15, {})["steps"]
    level.rise(project, 15, {"second_heart": ["2"]})
    sheet = table.sheet(project)
    assert sum(row["heart"] for row in sheet["gun"]["list"]) == 2
    assert not sheet["gun"]["list"][1]["awake"]
    assert sheet["gun"]["joined"]["designs"][0]["name"] == move["name"]
    assert any(row["label"] == move["name"] and row["gun_rank"] == -11 for row in sheet["buttons"])
    given = table.give_gun(project, {"do": "add", "ids": [gun.kinds(1)[0]["id"]]})["gun"]["list"]
    assert len(given) == len(sheet["gun"]["list"]) + 1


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


def test_immortal_gun_at_the_bench_and_replanting_a_field(catalog_environment):
    state = create_app(catalog_environment["settings"]).state
    form = draft(26)
    first, second = [row["id"] for row in gun.immortals() if row["rank"] == 6 and gun.CALLS[row["id"]]["activation"]["economy"] == "action"][:2]
    form["choices"].update({"immortal_gun:21": [first], "immortal_gun:26": [second]})
    made = core.fill(state.creation.rules(), form, seed=13)
    project = state.creation.make(made)
    table = state.agent_seats.table
    level = Leveling(state.creation)
    kinds = [row["kind"] for row in level.stand(project)["sheet"]["gun"]]
    move = {"lead": kinds.index(first), "supporters": [kinds.index(second)]}
    answer = table.gun(project, {"do": "bench", "design": move})
    assert "Honey" in answer["design"]["cost"]
    table.gun(project, {"do": "field", "index": 0, "value": "Wild Corner"})
    assert level.stand(project)["sheet"]["land"]["fields"][0]["beast"] == "wolf"


def test_three_nights_at_the_spring():
    trial = gun.three_nights(15, [22, 21, 22], failures=1, prepared=True, open_night=True)
    assert trial == {"dc": 22, "successes": 2, "advantage": [True, True, False], "opened": True, "gun_level": 1}
    loss = gun.three_nights(15, [20, 19, 19], answers=True, season=True)
    assert loss["advantage"] == [False, True, True] and loss["guest_dies"] and loss["spring_closed"]
    assert (loss["exhaustion"], loss["halve_pools_months"], loss["next_dc"]) == (3, 1, 22)
    assert gun.three_nights(15, [19, 18, 17])["dead"]


@pytest.mark.parametrize("path,cl", [("qi_cultivation", 15), ("body_refining", 12), ("chakra", 10)])
def test_spring_preserves_the_character_and_only_the_chosen_fires(catalog_environment, path, cl):
    from combat.table_advance import apply, path_levels
    from creation.sheet import grown

    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    original = "tianxia.path." + path
    made = core.fill(rules, {**draft(cl), "choices": {"path": [original]}}, seed=10000 + 100 * cl)
    before, _ = grown(rules, made, "draft")
    options = gun.roads(before)
    guest, base = options["guests"][0]["id"], options["hearts"][0]["id"]
    for road in ("keep", "pour"):
        record = gun.come_late(before, road, guest, base=base)
        sheet = apply(before, record)
        assert sheet["identity"]["cultivation_level"] == cl and gun.level_of(sheet) == 1
        for field in ("hit_points", "abilities", "skills"):
            assert sheet["ability_scores_and_statistics"][field] == before["ability_scores_and_statistics"][field]
        assert sheet["gun"][0]["kind"] == guest and sum(row["awake"] and not row["heart"] for row in sheet["gun"]) == 4
        heart, = [row for row in sheet["gun"] if row["heart"]]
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
    table.give_gun(made, {"do": "spring", "road": road, "guest": gun.kinds(1)[0]["id"]})

    def step(path, **wanted):
        seen = leveling.look(made, 0, {"advance_path": [path], **wanted}, fill=True)
        assert not seen["missing"] and not seen["dropped"], seen
        leveling.rise(made, seen["level"], seen["choices"], seen["designs"])
        sheet = leveling.stand(made)["sheet"]
        return seen, sheet, sheet["identity"]

    before = leveling.stand(made)["sheet"]
    first = leveling.look(made)
    assert (first["from"], first["level"], first["top"]) == (1, 2, 2) and first["name"].endswith("Gun")
    offered, = (row for row in first["steps"] if row["slot"] == "advance_path") if road == "keep" else [None]
    assert road == "pour" or [row["id"] for row in offered["options"]] == [PATH, qi]
    for level in range(2, 6):  # the fire that lies behind catches up: Gun, and nothing of the character's own
        seen, sheet, who = step(PATH)
        assert (who["path_levels"][PATH], who["cultivation_level"]) == (level, 5)
        assert not any(slot.startswith(("rise:", "talent:", "training:")) for slot in seen["choices"])
        assert sheet["ability_scores_and_statistics"]["abilities"] == before["ability_scores_and_statistics"]["abilities"]
    school = sheet["path_and_subpath"]["subpath_record_ids"]
    assert sum(key.startswith("tianxia.subpath.gun") or ".gun" in key for key in school) == 1, school
    if road == "keep":
        seen, sheet, who = step(qi)
        assert who["path_levels"] == {qi: 6, PATH: 5} and who["cultivation_level"] == 6 and "talent:6" in seen["choices"]
    seen, sheet, who = step(PATH)
    assert who["path_levels"][PATH] == 6 == who["cultivation_level"]
    seen, sheet, who = step(PATH)
    assert who["path_levels"][PATH] == 7 == who["cultivation_level"]
    assert len(sheet["gun"]) >= 7
    table.undo_level(made)
    assert leveling.stand(made)["sheet"]["identity"]["cultivation_level"] == 6


def test_a_recipe_uses_up_its_gun_and_the_moves_that_had_them():
    row = lambda kind, rank=1, heart=False: {"kind": f"tianxia.gun.{kind}", "rank": rank, "heart": heart, "awake": False, "temper": "Bold"}
    sheet = {"gun": [row("anvil_beetle", heart=True), row("little_lens"), row("blue_sickle"), row("gate_snail"), row("little_lens"), row("soot_mite")],
             "identity": {"cultivation_level": 9, "path_levels": {gun.PATH: 9}},
             "path_and_subpath": {"joined_moves": [{"lead": 2, "supporters": [3]}, {"lead": 0, "supporters": [3, 5]}]}}
    stock, moves = gun.change(sheet, "combine", ["tianxia.gun.silver_sickle"])
    assert [each["kind"].split(".")[-1] for each in stock] == ["anvil_beetle", "gate_snail", "soot_mite", "silver_sickle"]
    assert moves == [{"lead": 0, "supporters": [1, 2]}]
