"""The short life of a rare body, through the buttons of the Gu page."""
from app.api import create_app
from combat.living_sources import PATH
from creation import core, tide
from creation.leveling import Leveling


def test_the_tide_gives_levels_and_takes_the_time(catalog_environment, monkeypatch):
    state = create_app(catalog_environment["settings"]).state
    project = state.creation.make(core.fill(state.creation.rules(), {"id": "tide", "name": "Reed", "story": {}, "level": 9, "power": "heroic", "kept": [],
                                                                    "choices": {"path": [PATH], "spiritual_body": ["red_spring"]}}, seed=7))
    table = state.agent_seats.table

    def gu():
        return table.sheet(project)["gu"]

    def do(way, pick=None):
        after = table.give_gu(project, {"do": "tide", "way": way, "pick": pick})
        return after["told"], after["rises"], after["summary"]["cultivation_level"]

    def choices(way):
        return next(row["of"] for row in gu()["tide"]["ways"] if row["do"] == way)

    own = len(gu()["list"])
    assert "level 10 in 6 months" in gu()["tide"]["line"] and gu()["depth"] == "Brimming"
    assert do("out")[2] == 8 and do("out")[2] == 7 and len(gu()["list"]) == own
    assert Leveling(state.creation).look(project)["top"] == 7  # the levels let out come first
    assert do("wait") == ("The tide carries you to level 8.", False, 8) and do("wait")[1:] == (False, 9)
    monkeypatch.setattr(tide, "randint", lambda low, high: low)
    assert "bursts you" in do("wait")[0] and "in 6 months" in gu()["tide"]["line"]
    monkeypatch.setattr(tide, "randint", lambda low, high: high)
    assert do("wait")[1:] == (True, 9)
    do("seal")
    assert gu()["depth"] == "Bottomless" and do("wait") == do("wait") == ("", False, 9) and gu()["depth"] == "Brimming"
    do("feed", choices("feed")[0]["id"])
    assert "in a year" in gu()["tide"]["line"] and len(gu()["list"]) == own - 1
    table.give_gu(project, {"do": "add", "ids": ["tianxia.gu.double_clasp"]})
    do("turn", choices("turn")[0]["id"])
    assert gu()["depth"] == "Bottomless" and [row["do"] for row in gu()["tide"]["ways"]] == ["turn"]
    do("turn", choices("turn")[0]["id"])  # with the other half, back again
    assert gu()["depth"] == "Deep" and not choices("turn")
