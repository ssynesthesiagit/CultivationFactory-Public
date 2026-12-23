"""The Story: what the game master records stays in the world, and the dice decide who lives."""
import pytest

from story import book, dao, gm, models, mortal, table, trial

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


@pytest.fixture
def play(tmp_path, monkeypatch):
    """A table whose game master answers from a script: one passage, then its records, for each turn."""
    script, prompts = [], []

    def ask(model, system, talk, on_text=None, **_):
        if talk[-1].startswith(gm.OFFER[:60]) and str(script[0]).split(" ")[0] not in gm.OFFERS:
            return ""  # choices are scripted only where a test looks at them
        prompts.append("\n".join(talk))
        answer = script.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if on_text:
            on_text(answer)
        return answer

    def no_embedding(self, texts):
        raise OSError

    monkeypatch.setattr(models, "ask", ask)
    monkeypatch.setattr(table.Table, "_embed", no_embedding)

    class Play:
        game = table.Table(tmp_path)
        asked, left = prompts, script

        def born(self, *answers, party=None):
            return self._run(answers or ("A gate.", "A cart.", "TIME | 5 minutes"), lambda: self.game.begin(mortal.draw("empire"), party))

        def act(self, who, *answers, kind="you", text="I act."):
            self._run(answers, lambda: self.game.play(who["party"], who["player"], text, kind))
            return self.game.view(who["party"], who["player"])

        def _run(self, answers, start):
            script.extend(answers)
            out = start()
            for party in list(self.game.live):
                while self.game.live[party]["busy"]:
                    self.game.wait(party, self.game.live[party]["turn"], 0.05)
            with self.game.world.turn:
                assert not script, "the turn asked fewer times than expected"
            return out

    return Play()


def test_every_background_draws_a_complete_mortal():
    for past in mortal.backgrounds():
        life = mortal.draw("empire", past["name"])
        cost = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
        assert sum(cost[score] for score in life["bought"].values()) == 27 and set(life["rise"]) <= set(life["rises"])
        assert life["abilities"] == {key: score + life["rise"].get(key, 0) for key, score in life["bought"].items()}
        assert set(past["skills"]) <= set(life["trained"]) and life["equipment"] and life["coin"] > 0
        assert not [one for one in (*life["trained"], *life["equipment"]) if one.startswith(("1 ", "one ")) or " or " in one]


def test_what_is_recorded_is_still_there_after_a_restart(play, tmp_path):
    who = play.born()
    purse = play.game.world.thing(who["player"])["data"]["coin"]
    play.act(who, "Wen Tao sells you a bell.", "TIME | 2 hours\nCOIN | you | -1 CC | a bell\nPERSON | Wen Tao | bell seller, blind in one eye | sells stolen bells | here\n"
                                               "ITEM | cracked bell | rings flat | you\nFACT | Wen Tao | knows every barge by its sound\nPROMISE | you | bring Wen Tao his brother's letter | dawn")
    again = table.Table(tmp_path)
    seen = again.view(who["party"], who["player"])
    wen = next(one for one in seen["known"] if one["name"] == "Wen Tao")
    assert wen["facts"] == ["knows every barge by its sound"] and wen["here"] and "stolen" not in str(seen["known"])
    assert "cracked bell" in [item["name"] for item in seen["you"]["items"]] and seen["you"]["coin"] == purse - 1
    prompt = gm.Scene(again.world, who["party"], who["player"]).records("I look for the bell seller.", None)
    assert "Wen Tao" in prompt and "sells stolen bells" in prompt and "brother's letter" in prompt


def test_a_failed_check_hurts_and_death_is_final(play, monkeypatch):
    who = play.born()
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 1 if high == 20 else high)
    call = "CHECK | Athletics | 13 | the jump | plain | 2d6, the drop"
    seen = play.act(who, call.replace("2d6", "9d6"), OSError())  # the game master falls silent after a killing roll
    assert seen["you"]["state"] != "dead" and seen["you"]["hp"] == seen["you"]["max_hp"]
    seen = play.act(who, call, f"{call}\n\nYou fall.", "TIME | 1 minute")
    assert seen["you"]["hp"] == 0 and "You fall." in [line["text"] for line in seen["lines"]]
    if seen["you"]["state"] != "dead":  # a tough mortal bleeds first: two rolls of 1 are four failures
        play.act(who, kind="cling")
        seen = play.act(who, "The well rope stops.", "TIME | 1 minute", kind="cling")
    assert seen["you"]["state"] == "dead"
    play.act(who, "Rain.", "HEAL | you | 2d6 | a miracle")
    assert play.game.world.thing(who["player"])["state"] == "dead" and play.game.lives()[0]["state"] == "dead"


def test_one_characters_deed_reaches_another_later(play):
    first = play.born()
    play.act(first, "The granary burns.", "TIME | 5 minutes\nGO | West Granary | silos | Baizha\nEVENT | A mortal burned the west granary of Baizha | town")
    soon = play.born()
    assert "burned the west granary" not in play.asked[-2]
    with play.game.world.saving():
        play.game.world.set("clock", play.game.world.now + 120)
    play.act(soon, "People talk.", "TIME | 5 minutes")
    assert "burned the west granary" in play.asked[-2] and "elsewhere right now: " + play.game.world.thing(first["player"])["name"] in play.asked[-2]
    play.game.delete(first["player"])
    play.act(soon, "People still talk.", "TIME | 5 minutes")
    assert "elsewhere right now" not in play.asked[-2] and [one["id"] for one in play.game.lives()] == [soon["player"]]


def test_the_night_and_the_bell_are_kept_by_the_game(play):
    who = play.born()
    seen = play.act(who, "Cold floor.", "TIME | until dawn", kind="sleep")
    assert seen["clock"] == "Day 2, before dawn" and not seen["gate"]
    seen = play.act(who, "The court.", "TIME | 10 minutes\nGO | Foot of the Cloud Stair | the court | Baizha")
    assert seen["gate"]
    seen = play.act(who, "The bell.", "TIME | 3 days", kind="climb")
    assert seen["you"]["climb"]["event"] == 1 and seen["clock"] == "Day 2, early morning"


def test_a_world_settles_its_mysteries_once_and_only_the_game_master_is_told(play, tmp_path):
    who, page = play.born(), "p:empire:The Emperor and the Dragon Throne"
    truth = play.game.world.setting("truths")[page]
    assert all(sum(answer in truth for answer in block) == 1 for block in book.mysteries()[page])
    again = table.Table(tmp_path)
    assert again.world.setting("truths")[page] == truth
    prompt = gm.Scene(again.world, who["party"], who["player"]).records("Is the Emperor on the Dragon Throne still alive?", None)
    assert f"Secret: {truth}" in prompt and not [one for block in book.mysteries()[page] for one in block if one in prompt.replace(truth, "")]
    assert truth not in str(again.view(who["party"], who["player"]))


def test_choices_come_with_every_passage_and_a_mistake_can_be_put_right(play):
    who = play.born("A gate.", "A bunk is 2 CC.", "CHOICE | I knock.\nCHOICE | I climb the wall.", "TIME | 5 minutes\nCOIN | you | -2 CC | a bunk")
    seen = play.game.view(who["party"], who["player"])
    assert seen["lines"][0]["text"] == "A gate.\n\nA bunk is 2 CC."  # the scene, and then what happens in it
    assert seen["lines"][0]["data"] == {"who": who["player"], "choices": ["I knock.", "I climb the wall."]}
    assert "COIN" not in str(seen["lines"]) and not [line for line in seen["lines"] if line["kind"] == "mark"]  # a price is not yet a payment
    fixed = play.act(who, "I did charge you twice.\nCOIN | you | +2 CC | charged twice", kind="ask")
    assert fixed["you"]["coin"] == seen["you"]["coin"] + 2 and fixed["lines"][-2]["text"] == "I did charge you twice."


def test_a_turn_cut_off_by_a_restart_is_played_when_the_game_is_back(play, tmp_path):
    who = play.born()
    with play.game.world.saving():
        play.game.world.set("playing", {str(who["party"]): [who["player"], "I ring the bell.", "you"]})
    play.left.extend(("It rings.", "TIME | 1 minute"))
    again = table.Table(tmp_path)
    while play.left or again.live[who["party"]]["busy"]:
        again.wait(who["party"], again.live[who["party"]]["turn"], 0.05)
    with again.world.turn:
        assert [line["text"] for line in again.view(who["party"], who["player"])["lines"]][-2:] == ["I ring the bell.", "It rings."]
    assert not again.world.setting("playing")


def test_six_answers_end_the_trial_and_the_way_that_is_taken_makes_a_disciple(play):
    who = play.born()
    play.act(who, "The first step.", "TIME | 1 minute", kind="climb")
    assert play.act(who, "Yes.", kind="ask")["lines"][-1]["text"] == "Yes."  # a question outside the story brings no next event
    for number in range(trial.EVENTS):
        seen = play.act(who, f"Outcome {number}.", f"Event {number}.", "TIME | 1 minute", text=f"Deed {number}.")
    assert seen["lines"][-1]["text"] == f"Outcome {number}.\n\nEvent {number}."
    assert seen["you"]["trial"] == "weighing" and seen["place"]["name"] == "The Night Field"
    names = list(dao.aspects())[:3]
    ways = "\n".join(f"ASPECT | {name} | you did it" for name in names)
    seen = play.act(who, f"DAO | You hold on.\n{ways}\nASPECT | Way of Nothing Known | no", kind="weigh")
    assert all(f"Deed {number}." in play.asked[-1] for number in range(trial.EVENTS))
    assert [way["name"] for way in seen["offer"]] == names
    before = mortal.check(seen["you"], seen["you"]["trained"][0], "10")["bonus"]
    path, purse = seen["offer"][1]["paths"][0], seen["you"]["coin"]
    kit = seen["you"]["offer"]["kits"][path]
    seen = play.act(who, "You wake.", "TIME | 1 hour", "The climb, summed up.", kind="vow", text=f"{names[1]} | {path} | gear")  # by now the old lines are folded
    you = seen["you"]
    assert set(kit["gear"]) <= {item["name"] for item in you["items"]} and you["coin"] == purse + 10 * int(kit["purse"].split()[0])
    assert (you["trial"], you["level"], you["aspect"], you["dao"]) == ("disciple", 1, names[1], "You hold on.") and seen["place"]["name"] == "Disciples' Terrace"
    assert you["hp"] == you["max_hp"] >= 7 and mortal.check(you, you["trained"][0], "10")["bonus"] == before + 2


def test_a_third_failed_roll_ends_the_trial_but_not_the_life(play, monkeypatch):
    who = play.born()
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 1)
    play.act(who, "The first step.", "TIME | 1 minute", kind="climb")
    for told in (["You slip.", "The next step."], ["You slip.", "The next step."], ["You fall."]):
        seen = play.act(who, "CHECK | Athletics | 16 | the step", *told, "TIME | 1 minute")
    assert "has failed it" in play.asked[-1] and (seen["you"]["trial"], seen["place"]["name"], seen["gate"]) == ("refused", "Foot of the Cloud Stair", False)
    assert play.act(who, "Rain.", "TIME | 1 hour")["you"]["state"] == ""


def test_a_dao_offers_a_choice_calls_its_shadow_and_changes_after_a_night(play):
    who = play.born()
    way = next(iter(dao.aspects()))
    one = play.game.world.thing(who["player"])["data"]
    mortal.awaken(one, "Qi Cultivation", way)
    with play.game.world.saving():
        play.game.world.change(who["player"], data={**one, "trial": "disciple", "dao": "You hold on.", "leaned": {"dao": 0, "shadow": 0}, "read": 0})
    seen = play.act(who, "The gate.", "CHOICE | I wait.\nDAO | I hold the gate.", "TIME | 1 minute")
    for _ in range(dao.FAR):
        assert "SHADOW" not in play.asked[-2]
        assert seen["lines"][-1]["data"]["dao"] == "I hold the gate."
        seen = play.act(who, "It holds.", "DAO | I hold the gate.", "TIME | 1 minute", text="I hold the gate.")
    assert "SHADOW" in play.asked[-2]
    seen = play.act(who, "You shut them in.", "SHADOW | I bar it.", "TIME | 1 minute", text="I hold the gate.")
    seen = play.act(who, "They burn.", "TIME | 1 minute", text="I bar it.")
    seen = play.act(who, "DAO | You hold on after it is dead. | You barred the gate.", "Morning.", "TIME | 1 minute", kind="sleep", text="")
    assert "I bar it." in play.asked[-3] and (seen["you"]["dao"], seen["you"]["wrong"]) == ("You hold on after it is dead.", True)
