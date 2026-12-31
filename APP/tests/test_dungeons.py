"""Replay a seed, finish without secrets, and keep discoveries across visits."""
import json
from types import SimpleNamespace

from combat.land import build
from dungeons import STYLES, generate, run


def test_replay_and_reach_the_keeper_without_any_secret():
    for style in STYLES:
        for size in (7, 10, 14):
            plan = generate(style, "river", 5, size)
            assert plan == generate(style, "river", 5, size)
            rooms = plan["rooms"]
            reached = set()
            todo = [plan["entrance"]]
            while todo:
                key = todo.pop()
                if key not in reached:
                    reached.add(key)
                    room = rooms[key]
                    todo.extend(to for d, to in room["exits"].items() if d not in room["hidden"])
            assert len(reached) == size - 1 and plan["end"] in reached
            assert all(rooms[key]["kind"] != "secret" for key in reached)


def test_fight_uses_the_room_the_party_walked_into():
    floor = generate("tomb", "ink", 4)
    room = next(r for r in floor["rooms"].values() if r["kind"] == "battle")
    plan = room["plan"]
    board, report, wrong = build(plan, int(room["id"]))
    assert report["way"] and not wrong
    assert [board["width_squares"], board["height_squares"]] == plan["size"]
    assert len(board["walls"]) >= 8 + len(plan["chamber"]["doors"])
    assert sorted(board["materials"][0]["cells"]) == sorted(plan["chamber"]["hazards"])
    assert all(d not in plan["chamber"]["doors"] for d in room["hidden"])


def test_only_found_doors_reach_the_page_and_the_search_survives_reload(tmp_path, monkeypatch):
    table = SimpleNamespace(buttons=SimpleNamespace(get=lambda pid: {}), token_urls=lambda ids: {"one": "scout.png"})
    state = SimpleNamespace(combat=SimpleNamespace(userdata_root=tmp_path), agent_seats=SimpleNamespace(table=table))
    hero = dict(id="one", name="Scout", body=dict(hp=12, level=3, skills={"Perception": 7}, scores=dict.fromkeys(run.mortal.ABILITIES, 16), pools={}), data={})
    monkeypatch.setattr(run, "_hero", lambda combat, pid: hero)
    opts = dict(style="kiln", seed="glow", level=3, size=7)
    floor = generate(**opts)
    room = next(r for r in floor["rooms"].values() if r["hidden"] and r["kind"] != "secret")
    monkeypatch.setattr(run.tokens, "prepare", lambda *_: None)
    first = run.start(state, opts | dict(party=["one"]))
    direction = next(d for d, k in floor["rooms"][first["here"]]["exits"].items() if k == room["id"])
    here = run.act(state, first["id"], "go:" + direction)
    door = room["hidden"][0]
    secret = floor["rooms"][room["exits"][door]]
    assert door not in here["rooms"][-1]["exits"]
    assert secret["name"] not in json.dumps(here) and secret["find"] not in json.dumps(here)
    monkeypatch.setattr(run.mortal.chance, "randint", lambda *_: 20)
    run.act(state, first["id"], "search")
    found = run.view(state, first["id"])
    assert found["party"][0]["portrait"] == "scout.png"
    assert found["rooms"][-1]["exits"][door] is None
    assert "search" not in {row["id"] for row in found["actions"]}


def test_next_fight_keeps_wounds_chakra_and_daily_uses_after_a_short_rest():
    from path_keys import CORE_IDS
    pool = CORE_IDS["chakra"]
    hero = dict(body=dict(hp=27, level=3, pools={"Chakra Points": 13}, paths={}), data={})
    actor = SimpleNamespace(current_hp=16, resources={pool: 12, run.arena.HIT_DICE: 0})
    run._after(hero, actor, {"daily": [0, "long rest", "Daily power"], "short": [0, "short rest", "Brief power"]})
    run.mortal.rest(hero, False)
    next_fight = run._starting(hero)
    assert next_fight["current_hp"] == 16
    assert next_fight["cp"] == {pool: 12, run.arena.HIT_DICE: 0, "daily": 0}


def test_pack_leaders_use_their_theme_and_pay_for_their_template():
    from combat import creatures
    from creatures import beast
    from dungeons import DIFFICULTIES

    found = set()
    for style, theme in STYLES.items():
        for difficulty, (_, _, count, weights) in DIFFICULTIES.items():
            for seed, level in (("0", 2), ("0", 12), ("1", 12), ("3", 10)):
                floor = generate(style, seed, level, difficulty=difficulty)
                for room in floor["rooms"].values():
                    if not room["foes"]:
                        continue
                    leader, *pack = room["foes"]
                    assert len(pack) == count - 1
                    assert all("template" not in other.get("build", {}) for other in pack)
                    build = leader.get("build", {})
                    if form := build.get("template"):
                        assert form in theme["templates"] and form in weights
                        assert form != "primordial" or room["kind"] == "lord"
                        assert build["cl"] + 1 + beast.TEMPLATES[form]["hd"] // 4 <= level
                        made = beast.build(**build)
                        assert creatures._strength(made["body"], made["template"])[0] <= level
                        if form not in found:
                            page = creatures.sheet(build)
                            assert made["template"]["trait"] in {row["name"] for row in page["own_abilities"].values()}
                            found.add(form)
    assert found == set(beast.TEMPLATES)


def test_a_drawn_fight_sends_the_party_back_a_room(tmp_path, monkeypatch):
    floor = generate("kiln", "glow", 3, 7)
    held = next(r for r in floor["rooms"].values() if r["foes"])
    before = next(k for d, k in held["exits"].items() if d not in held["hidden"])
    hero = dict(id="one", name="Scout", portrait="", body=dict(hp=12, level=3, skills={}, scores=dict.fromkeys(run.mortal.ABILITIES, 10), pools={}), data={"project": "one"})
    saved = dict(id="r", style="kiln", seed="glow", level=3, size=7, difficulty="standard", party=[hero], status="fighting", match="m",
                 seen=[before, held["id"]], here=held["id"], cover={}, searched=[], opened=[], rested=[], solved=[], loot=[], roll=None, message="")
    result = SimpleNamespace(winning_team_id=None, reason="Maximum round limit reached.")
    engine = SimpleNamespace(state=SimpleNamespace(actors={}, terminal_result=result))
    state = SimpleNamespace(combat=SimpleNamespace(userdata_root=tmp_path, _load_session=lambda match: SimpleNamespace(engine=engine)))
    state.agent_seats = SimpleNamespace(table=SimpleNamespace(buttons=SimpleNamespace(get=lambda pid: {})))
    monkeypatch.setattr(run.arena, "over", lambda combat, match: True)
    run._save(state, saved)
    page = run.view(state, "r")
    assert (page["here"], page["status"], page["match"]) == (before, "exploring", None)
    assert any(a["id"].startswith("go:") and run._doors(saved, floor["rooms"][before])[a["id"][3:]] == held["id"] for a in page["actions"])


def test_each_room_uses_the_partys_current_players_and_leaves_foes_to_the_ai(tmp_path, monkeypatch):
    from agent_seats import SeatRunner
    from tests.test_hunt5_player_choices import PLAYER, fixture

    combat, table, mid, *_ = fixture(tmp_path, "TAL_FLOWING_RIVER_FLOWING_RESPONSE", melee_attack=True)
    state = SimpleNamespace(agent_seats=SeatRunner(table, background=False))
    table.buttons.save_player("scout-02", "LOCAL_TACTICS")
    party = [dict(id=pid, body=dict(level=3, hp=20, pools={}), data={"project": pid}) for pid in ("h5-player", "scout-02")]
    expedition = dict(id="test", seed="glow", party=party, opened=[], cover={})
    rooms = [r for r in generate("kiln", "glow", 3, 14)["rooms"].values() if r["foes"] and all("build" in f for f in r["foes"])]
    matches = []
    monkeypatch.setattr(combat, "create_factory_match", lambda **kwargs: matches.append(kwargs) or {"match_id": mid})
    run._fight(state, expedition, rooms[0])
    scout = run.arena.actor(party[1])
    assert matches[0]["control_modes"] == {PLAYER: "MANUAL", scout: "LOCAL_AUTO"}
    assert matches[0]["computer_players"] == {scout: "tactics"}
    assert matches[0]["opponent_actor_ids"] == [f"actor:factory.guest-{foe['seed']}" for foe in rooms[0]["foes"]]

    table.control(mid, actor_id=PLAYER, controller_mode="SUGGESTED")
    run._fight(state, expedition, rooms[1])
    assert matches[1]["control_modes"] == {PLAYER: "SUGGESTED", scout: "LOCAL_AUTO"}


def test_a_model_gets_a_manual_slot_and_its_own_seat_before_play(tmp_path):
    from agent_seats import SeatRunner

    requests = []
    combat = SimpleNamespace(create_factory_match=lambda **kw: requests.append(kw) or {"match_id": "room"})
    runner = SeatRunner(SimpleNamespace(combat=combat), background=False)
    runner.set_paused = lambda mid, paused: requests.append(paused)
    runner.set_seat = lambda *seat: requests.append(seat)
    runner.start_fight({"scout-01": "MODEL:local"})
    assert requests == [{"control_modes": {"actor:factory.scout-01": "MANUAL"}, "computer_players": {}},
                        True, ("room", "actor:factory.scout-01", "MODEL", "local"), False]


def test_one_studio_paints_the_whole_floor_once_while_a_fight_opens(tmp_path, monkeypatch):
    import io
    import threading
    from contextlib import contextmanager
    from PIL import Image
    from combat import portraits
    from combat.tabletop_service import TabletopService
    from dungeons import tokens

    started, release = threading.Event(), threading.Event()
    paints, sessions, matches = [], [], []
    table = TabletopService(None, tmp_path)
    def begin(**kwargs):
        matches.append(kwargs)
        return {"match_id": "battle"}
    state = SimpleNamespace(agent_seats=SimpleNamespace(table=table, start_fight=begin))

    @contextmanager
    def studio():
        sessions.append(True)
        with (tmp_path / "turn").open("w") as turn:
            yield "test", turn

    def paint(url, graph, timeout):
        paints.append(graph["7"]["inputs"]["seed"])
        started.set()
        assert release.wait(10)
        output = io.BytesIO()
        Image.new("RGB", (128, 128), "navy").save(output, "PNG")
        return output.getvalue()

    monkeypatch.setattr(portraits, "_brief_studio", studio)
    monkeypatch.setattr(portraits, "_painted", paint)
    plan = generate("glacier", "2", 12, 10, "hard")
    room = next(r for r in plan["rooms"].values() if r["kind"] == "battle")
    foes = list(tokens.nearby(plan))
    tokens.prepare(state, plan)
    worker = tokens._worker
    try:
        assert started.wait(5)
        tokens.prepare(state, plan)
        party = dict(party=[], cover={}, opened=[], id="run", seed="3")
        run._fight(state, party, room)
        faces = matches[0]["battlefield"]["tabletop"]["dungeon_tokens"]
        assert party["match"] == "battle" and not table._tokens_for(list(faces), faces)
    finally:
        release.set()
        worker.join(10)
    assert not worker.is_alive()
    assert paints == [foe["seed"] for foe in foes]
    assert len(table._tokens_for(list(faces), faces)) == len(room["foes"])
    for foe in foes:
        with Image.open(table.token_path(tokens.key(foe))) as picture:
            assert picture.size == (512, 512) and picture.getpixel((0, 0))[3] == 0
    tokens.prepare(state, plan)
    assert tokens._worker is None and len(sessions) == 1


def test_a_busy_card_leaves_the_floor_to_the_processor_one_picture_a_time(tmp_path, monkeypatch):
    import io
    from contextlib import contextmanager
    from PIL import Image
    from combat import portraits
    from combat.tabletop_service import TabletopService
    from dungeons import tokens

    card, sizes = [], []

    @contextmanager
    def studio():
        card.append(len(card) == 2)  # the other program ends after the second picture
        with (tmp_path / "turn").open("w") as turn:
            yield "test", turn if card[-1] else None

    def paint(url, graph, timeout):
        sizes.append(graph["6"]["inputs"]["width"])
        output = io.BytesIO()
        Image.new("RGB", (128, 128), "navy").save(output, "PNG")
        return output.getvalue()

    monkeypatch.setattr(portraits, "_brief_studio", studio)
    monkeypatch.setattr(portraits, "_painted", paint)
    plan = generate("glacier", "2", 12, 10, "hard")
    count = len(list(tokens.nearby(plan)))
    tokens.prepare(SimpleNamespace(agent_seats=SimpleNamespace(table=TabletopService(None, tmp_path))), plan)
    worker = tokens._worker
    if worker:
        worker.join(10)
    assert card == [False, False, True] and not tokens._pending
    assert sizes == [448, 448] + [768] * (count - 2)


def test_summons_use_their_kind_even_when_a_power_renames_the_group(tmp_path):
    from combat import summons
    from combat.tabletop_service import TabletopService
    source, row = next((k, r) for k, r in summons.rules()["sources"].items() if r.get("group") == "second_bonded_spirit")
    actors = {i: SimpleNamespace(entity_id=i, summon=s) for i, s in (
        ("spirit", {"group": row["group"], "source": source}), ("pet", {"group": "beast1.cat"}))}
    urls = TabletopService(None, tmp_path)._summon_tokens("fight", SimpleNamespace(state=SimpleNamespace(actors=actors)))
    assert "/" + row["creature"] + "/" in urls["spirit"]
    assert urls["pet"].endswith("/cat.webp")
