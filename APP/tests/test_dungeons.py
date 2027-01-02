"""Replay a seed, finish without secrets, and keep discoveries across visits."""
import json
from types import SimpleNamespace

from combat.land import build
from dungeons import STYLES, bag, events, foes, generate, jars, parties, plots, run, things


def _expedition(floor, party, **more):
    return dict(id="r", floor=floor, style=floor["style"], seed=floor["seed"], level=floor["level"], size=7, difficulty="standard", party=party, status="exploring",
                match=None, depth=1, count=0, been=[], stir=0, hunts=0, here=floor["entrance"], seen=[floor["entrance"]], roll=None, message="", cover={},
                bag=json.loads(json.dumps(bag.EMPTY)),
                **{k: [] for k in ("searched", "rested", "found", "opened", "solved", "passed", "refused", "glimpsed", "known", "offer")}) | more


def test_every_people_can_be_heard_and_leaves_something():
    assert all(len(folk["doors"]) == 4 and folk["carries"] for folk in foes.DENIZENS.values())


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
            assert plan["end"] in reached
            assert reached == {k for k, r in rooms.items() if r["kind"] != "secret"}
            found, opened = [], []
            for key in reached:
                events.discover(rooms[key], rooms, found, opened)
                assert all(set(rooms[k]["requires"]) <= set(found) for k in opened)
            assert set(opened) == set(rooms) - reached
            plot = plan["plot"]
            saved = dict(here=plan["entrance"])
            for here in plot["route"]:
                assert here in plot["ways"][saved["here"]].values()
                saved["here"] = here
                plots.advance(plot, saved)
                if here in plot["fights"]:
                    plots.advance(plot, saved, "fight")
                if here in plot["challenges"]:
                    plots.advance(plot, saved, "solve")
            if choices := plots.actions(plot, saved):
                plots.advance(plot, saved, choices[0]["id"])
            assert plots.goal(plot, saved) == "won"
            # A vault without its key, or a wish nobody can grant, would be a promise the floor breaks.
            dealt = [t for r in things.furnish(plan)["rooms"].values() for t in r["things"]]
            held = [find for t in dealt for find in t["holds"] + t["under"]]
            assert {t["key"] for t in dealt if t["kind"] == "vault"} <= {f["key"] for f in held if "key" in f}
            assert {t["wants"] for t in dealt if t["kind"] == "person"} <= {f["curio"] for f in held if f.get("wanted")}


def test_fight_uses_the_room_the_party_walked_into():
    floor = generate("tomb", "ink", 4)
    for room in floor["rooms"].values():
        plan = room["plan"]
        saved = dict(opened=[], seen=[], cover={})
        board = run._board(saved, room)
        assert [board["width_squares"], board["height_squares"]] == plan["size"]
        assert saved["cover"][room["id"]] == [[int(p["x"]), int(p["y"])] for p in board["props"]]
        if "chamber" in plan:
            assert set(plan["chamber"]["doors"]) == set(run._doors(saved, room))
            assert build(plan, int(room["id"]))[1]["way"]


def test_only_found_doors_reach_the_page_and_the_search_survives_reload(tmp_path, monkeypatch):
    table = SimpleNamespace(buttons=SimpleNamespace(get=lambda pid: {}), token_urls=lambda ids: {"one": "scout.png"})
    state = SimpleNamespace(combat=SimpleNamespace(userdata_root=tmp_path), agent_seats=SimpleNamespace(table=table))
    hero = dict(id="one", name="Scout", body=dict(hp=12, level=3, skills={"Perception": 7}, scores=dict.fromkeys(run.mortal.ABILITIES, 16), pools={}), data={})
    monkeypatch.setattr(run, "_hero", lambda combat, pid: hero)
    opts = dict(style="kiln", seed="0", level=3, size=7)
    floor = generate(**opts)
    room = floor["rooms"][floor["entrance"]]
    monkeypatch.setattr(run.tokens, "prepare", lambda *_: None)
    here = run.start(state, opts | dict(party=["one"]))
    monkeypatch.setattr(run, "generate", lambda *args: (_ for _ in ()).throw(AssertionError("redrew saved rooms")))
    door = room["hidden"][0]
    secret = floor["rooms"][room["exits"][door]]
    assert door not in here["rooms"][-1]["exits"]
    assert secret["name"] not in json.dumps(here) and secret["find"] not in json.dumps(here)
    monkeypatch.setattr(run.mortal.chance, "randint", lambda *_: 20)
    run.act(state, here["id"], "search")
    found = run.view(state, here["id"])
    assert found["party"][0]["portrait"] == "scout.png"
    assert found["rooms"][-1]["exits"][door] is None
    assert "search" not in {row["id"] for row in found["actions"]}


def test_the_watch_grows_with_the_party_on_every_floor_and_on_the_hunt(tmp_path, monkeypatch):
    """Two heroes once met as many enemies as four."""
    table = SimpleNamespace(buttons=SimpleNamespace(get=lambda pid: {}), token_urls=lambda ids: {})
    state = SimpleNamespace(combat=SimpleNamespace(userdata_root=tmp_path), agent_seats=SimpleNamespace(table=table))
    monkeypatch.setattr(run, "_hero", lambda combat, pid: dict(id=pid, name=pid, body=dict(hp=12, level=10), data={}))
    monkeypatch.setattr(run, "_show", lambda state, here, floor: here)
    monkeypatch.setattr(run.tokens, "prepare", lambda *_: None)
    worth = lambda foes: round(sum(f["level"] for f in foes) / 10)
    for heroes in (2, 3, 4):
        here = run.start(state, dict(style="kiln", seed="4", level=10, difficulty="dire", party=[str(n) for n in range(heroes)]))
        assert {worth(r["foes"]) for r in here["floor"]["rooms"].values() if r["foes"]} == {heroes}
        here["stir"] = run.FULL
        run._hunted(here, here["floor"])
        assert worth(here["watch"]) == heroes
        run._deeper(state, here, here["floor"], None, "")
        assert here["level"] == 11 and here["difficulty"] == "dire"
        assert {round(sum(f["level"] for f in r["foes"]) / 11) for r in here["floor"]["rooms"].values() if r["foes"]} == {heroes}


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

    from random import Random
    from dungeons import foes

    # Select groups directly so a change of layout cannot remove a rare beast from this check.
    found = set()
    for style, band in (("ant_front", "hive"), ("boneport", "treasure_eaters"), ("dunesong", "predators"),
                        ("prism", "hive"), ("pumpgarden", "herd_and_hunter")):
        theme = STYLES[style]
        for difficulty, (_, _, count, weights) in DIFFICULTIES.items():
            for seed in range(16):
                level = 18 if difficulty == "dire" else 12
                group, _ = foes.group(Random(seed), theme, band, level, difficulty, "lord")
                assert sum(f["level"] for f in group) >= level * count
                assert all(level-2 <= f["level"] <= min(20, level+2) for f in group)
                assert all("template" not in other.get("build", {}) for other in group[1:])
                leader = group[0]
                build = leader.get("build", {})
                if form := build.get("template"):
                    assert form in theme["templates"] and form in weights
                    assert build["cl"] + beast.worth(beast.TEMPLATES[form]) <= leader["level"]
                    made = beast.build(**build)
                    assert creatures._strength(made["body"], made["template"])[0] <= leader["level"]
                    if form not in found:
                        page = creatures.sheet(build)
                        assert made["template"]["trait"] in {row["name"] for row in page["own_abilities"].values()}
                        found.add(form)
    assert found == set(beast.TEMPLATES)


def test_only_the_hardest_watch_has_a_leader_from_the_next_realm():
    from random import Random
    from dungeons import foes

    over = set()
    for difficulty in ("standard", "hard", "dire"):
        for level in (3, 4, 9):
            edge = 4 if level < 5 else 9
            for seed in range(20):
                group, _ = foes.group(Random(seed), STYLES["kiln"], "forge_brothers", level, difficulty, "lord")
                assert all(f["level"] <= edge for f in group[1:])
                assert group[0]["level"] <= edge + (difficulty != "standard")
                if group[0]["level"] > edge:
                    over.add((difficulty, level))
    assert over == {(d, n) for d in ("hard", "dire") for n in (3, 4, 9)}


def test_a_beast_fights_in_the_realm_the_watch_paid_for():
    """Dire leaders once counted a realm too low and nests in a low Gun mountain one too high: the doubled damage turned around."""
    from random import Random
    from combat import creatures
    from combat.realm_bands import rank
    from creatures import beast
    from dungeons import foes

    kinds = set()
    for key, style in STYLES.items():
        for level in (3, 10):
            group, _ = foes.group(Random(level), style, style["denizens"][0], level, "hard", "fight")
            for foe in group:
                if build := foe.get("build"):
                    card = creatures._built_card(beast.build(**build))
                    assert rank(card["cultivation_level"]) == rank(foe["level"]), (key, level, build)
                    kinds.add("nest" if build.get("gun") else "leader" if build.get("template") else "plain")
    assert kinds == {"nest", "leader", "plain"}


def test_gun_mountains_keep_their_own_beasts_nests_and_keepers(catalog_environment):
    from random import Random
    from combat import creatures
    from app.api import create_app
    from creation import gun, sheet
    from creatures import beast

    nests, keeper = set(), None
    for style in (s for s in STYLES.values() if "mountain" in s):
        for band in style["denizens"]:
            for seed in range(6):
                group, _ = foes.group(Random(seed), style, band, 12, "dire", "fight")
                for foe in group:
                    build = foe.get("build", {})
                    if build.get("animal") in beast.GUN_WILDS:
                        assert beast.GUN_WILDS[build["animal"]]["mountain"] == style["mountain"]
                    elif "gun" in build and build["gun"] not in nests:
                        nests.add(build["gun"])
                        page = creatures.sheet(build)
                        assert len(page["gun"]) == gun.INDEX["stages"][build["gun"]]["count"]
                        assert page["identity"]["cultivation_level"] <= foe["level"]
                    elif foe.get("path") == "Gun":
                        keeper = keeper or foe
    assert nests == set(foes.NESTS["dire"])
    home = gun.INDEX["mountains"][keeper["mountain"].lower()]
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    page = sheet.grown(rules, foes.draft(rules, keeper), "actor:factory.guest-1")[0]
    own = [gun.KINDS[row["kind"]]["family"] in home for row in page["gun"]]
    assert sum(own) * 2 > len(own)  # most of them were bred at home


def test_a_deleted_fight_starts_over_and_a_drawn_one_sends_the_party_back_a_room(tmp_path, monkeypatch):
    floor = things.furnish(generate("kiln", "fire", 3, 7))
    held = next(r for r in floor["rooms"].values() if r["kind"] == "battle")
    before, other = [key for key in held["exits"].values() if key != floor["end"]]
    hero = dict(id="scout-01", name="Scout", portrait="", body=dict(hp=12, level=3, skills={}, scores=dict.fromkeys(run.mortal.ABILITIES, 10), pools={}, paths={}), data={"project": "scout-01"})
    saved = _expedition(floor, [hero], seen=[floor["entrance"], before, other], here=before, solved=[other])
    result = SimpleNamespace(winning_team_id=None, reason="Maximum round limit reached.")
    engine = SimpleNamespace(state=SimpleNamespace(actors={}, terminal_result=result))
    state = SimpleNamespace(combat=SimpleNamespace(userdata_root=tmp_path, _load_session=lambda match: SimpleNamespace(engine=engine),
                                                   _match_dir=lambda match: tmp_path / match))
    from combat.tabletop_service import TabletopService
    state.agent_seats = SimpleNamespace(table=TabletopService(None, tmp_path))
    monkeypatch.setattr(run.tokens, "prepare", lambda *_: None)
    monkeypatch.setattr(run.arena, "over", lambda combat, match: True)
    monkeypatch.setattr(run, "_fight", lambda state, expedition, room: expedition.update(status="fighting", match="m"))
    run._save(state, saved)
    move = next("go:" + d for d, k in floor["rooms"][before]["exits"].items() if k == held["id"])
    assert run.act(state, "r", move)["facing"] == "seen"
    assert run.act(state, "r", "attack")["match"] == "m"
    page = run.view(state, "r")
    assert (page["here"], page["match"], page["actions"][0]["id"]) == (held["id"], None, "attack")
    (tmp_path / "m").mkdir()
    assert run.act(state, "r", "attack")["match"] == "m"
    page = run.view(state, "r")
    assert (page["here"], page["status"], page["match"]) == (before, "exploring", None)
    assert move in {a["id"] for door in page["doors"] for a in door["actions"]}


def test_finds_reach_the_heros_sheet_and_go_down_with_the_party(tmp_path, monkeypatch):
    table = SimpleNamespace(buttons=SimpleNamespace(get=lambda pid: {}), token_urls=lambda ids: {})
    state = SimpleNamespace(combat=SimpleNamespace(userdata_root=tmp_path), agent_seats=SimpleNamespace(table=table))
    monkeypatch.setattr(run.tokens, "prepare", lambda *_: None)
    floor = things.furnish(generate("kiln", "fire", 3, 7))
    who = "0" * 8 + "-0000-4000-8000-" + "0" * 12
    owned = lambda: len(bag._store(state).items(who))
    saved = _expedition(floor, [dict(_scout(who), portrait="")], stir=7)
    saved["bag"]["keys"].append("a key of this floor")
    saved["party"][0]["data"]["hurt"] = 4
    run._landing(state, saved, saved["floor"])
    run._save(state, saved)
    assert run.act(state, "r", "pick:0")["bag"]["treasures"]
    below = run.act(state, "r", "deeper")
    assert (below["depth"], below["level"], below["stir"]["now"], below["bag"]["keys"]) == (2, 4, 0, [])
    assert below["party"][0]["hp"] == 6 and below["bag"]["treasures"] and not owned()
    assert run.act(state, "r", "leave")["status"] == "left" and owned() == 1

    saved = json.loads(run._file(state, "r").read_text()) | dict(status="exploring")
    run._fallen(state, saved)
    assert not owned() and saved["bag"]["coin"] == 0 and saved["status"] == "lost"


def test_living_gun_of_the_fallen_go_home_with_a_keeper():
    from creation.gun import KINDS
    ranks = [[key for key, row in KINDS.items() if row["rank"] == rank][0] for rank in (1, 2, 3, 4)]
    stock = {str(i): dict(kind=key) for i, key in enumerate([*ranks, "a Gun from before the book changed"])}
    beast = SimpleNamespace(entity_id="beast", team_id=run.arena.TEAMS[1], current_hp=0)
    engine = SimpleNamespace(state=SimpleNamespace(actors={"beast": beast}), typed_passive_rows={"beast": [dict(block="living_sources", stock=stock)]})
    given = []
    state = SimpleNamespace(combat=SimpleNamespace(_factory_owner_sheet=lambda pid: {}),
                            agent_seats=SimpleNamespace(table=SimpleNamespace(give_gun=lambda pid, body: given.extend(body["ids"]))))
    keeper = dict(id="k", name="Keeper", data={}, body=dict(level=9, pb=3, key="WIS", skills={}, scores=dict.fromkeys(run.mortal.ABILITIES, 30), paths={jars.PATH: {}}))
    saved = dict(party=[keeper], bag={})
    everyone_lives = SimpleNamespace(randrange=lambda n: 0)
    assert jars.catch(saved, engine, everyone_lives) == ranks[:0:-1]  # three jars for PB 3, and the strongest go in first
    assert jars.home(state, saved) and not saved["bag"]["jars"] and set(given) <= set(ranks[1:])
    saved = dict(party=[dict(keeper, body=dict(keeper["body"], paths={}))], bag={})
    assert jars.catch(saved, engine, everyone_lives) == []  # nobody there knows how


def test_an_awake_lotus_fills_its_keeper_again():
    """Nectar that a fight has used was gone until the next camp, whatever lotus the keeper bore."""
    from creation.gun import KINDS
    lotus = {row["refills"]: dict(kind=key, rank=row["rank"], awake=True, heart=False) for key, row in KINDS.items() if "refills" in row}
    sheet = dict(gun=[lotus[2]], identity=dict(cultivation_level=17))
    state = SimpleNamespace(combat=SimpleNamespace(_factory_owner_sheet=lambda pid: sheet))
    keeper = dict(id="k", name="Keeper", data={}, body=dict(level=17, paths={jars.PATH: {}}))

    def filled(rest):
        keeper["data"]["spent"] = {"Nectar": 9}
        return bool(jars.lotus(state, dict(party=[keeper]), rest)) and not keeper["data"]["spent"]
    assert [filled(False), filled(True), filled(True), filled(True)] == [False, True, True, False]  # twice a day, in a rest
    sheet.update(gun=[lotus["scene"]], identity=dict(cultivation_level=25))
    assert filled(False)  # the greatest, after every fight


def test_an_elixir_gives_back_what_the_catalog_says():
    """The rule reads the catalog's own sentence, and a new wording there once left the elixir empty."""
    hero = dict(_scout(1), data=dict(spent={"Qi": 9}))
    hero["body"]["pb"] = 3
    elixir = bag.treasures.made(dict(kind="consumable", item_name="Meridian-Cleansing Elixir"), 1)
    elixir["text"] = bag.treasures.text(elixir)
    assert bag.usable(elixir, hero)
    bag.treasures.swallow(hero, elixir, 0)
    assert hero["data"]["spent"] == {"Qi": 3}


def test_party_costs_volunteers_and_answers(monkeypatch):
    party = [dict(id=name, name=name, body=dict(hp=20, level=3, skills={}, scores=dict.fromkeys(run.mortal.ABILITIES, 10),
                                       pools={"Stamina": 3}), data={}) for name in ("Rain", "Snow")]
    monkeypatch.setattr(run.mortal.chance, "randint", lambda *_: 1)
    cases = [("21", "try:Sleight of Hand", [1, 1]), ("14", "trial:1", [0, 1]),
             ("49", "pay", [0, 0]), ("24", "offer", [0, 0]), ("0", "open", [0, 0]), ("6", "answer", [0, 0])]
    for seed, move, damage in cases:
        floor = things.furnish(generate("kiln", seed, 3, 7))
        room = next(r for r in floor["rooms"].values() if r["challenge"])
        event = room["challenge"]
        for hero in party:
            hero["data"] = {}
        saved = _expedition(floor, party, here=room["id"], seen=[room["id"]])
        saved["bag"]["curios"].append(dict(curio="a copper tally", worth=5))
        can = lambda: {a["id"].removeprefix("obstacle:") for a in run._actions(saved, floor, room)}
        if move == "open":
            assert "open" not in can()
            saved["seen"].append(event["key_room"])
        if move == "answer":
            move += ":" + str(event["options"].index(event["correct"]))
        assert move in can()
        run._challenge(None, saved, floor, room, move)
        assert [one["data"].get("hurt", 0) > 0 for one in party] == [bool(one) for one in damage]
        assert ("rest" in can()) == (not any(damage))
        has = [c["curio"] for c in saved["bag"]["curios"]]
        assert ("a copper tally" in has) == (move != "offer")
        assert run.arts.left(party[0])["Stamina"] == 3 - (move == "pay")
        if room["stash"]:
            assert (room["stash"] in has) == (not any(damage))


def test_each_room_uses_the_partys_current_players_and_leaves_foes_to_the_ai(tmp_path, monkeypatch):
    from agent_seats import SeatRunner
    from tests.test_hunt5_player_choices import PLAYER, fixture

    combat, table, mid, *_ = fixture(tmp_path, "TAL_FLOWING_RIVER_FLOWING_RESPONSE", melee_attack=True)
    state = SimpleNamespace(agent_seats=SeatRunner(table, background=False))
    table.buttons.save_player("scout-02", "LOCAL_TACTICS")
    party = [dict(id=pid, body=dict(level=3, hp=20, pools={}), data={"project": pid}) for pid in ("h5-player", "scout-02")]
    expedition = dict(id="test", style="glacier", seed="glow", party=party, opened=[], cover={})
    rooms = [r for r in generate("glacier", "glow", 3, 14, plot="siege", denizens="predators")["rooms"].values() if r["foes"] and all("build" in f for f in r["foes"])]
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
    combat = SimpleNamespace(userdata_root=tmp_path, create_factory_match=lambda **kw: requests.append(kw) or {"match_id": "room"})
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
    plan = generate("glacier", "3", 12, 10, "hard", denizens="predators")
    room = next(r for r in plan["rooms"].values() if r["kind"] == "battle")
    foes = list(tokens.nearby(plan))
    tokens.prepare(state, plan)
    worker = tokens._worker
    try:
        assert started.wait(5)
        tokens.prepare(state, plan)
        party = dict(party=[], cover={}, opened=[], id="run", style="glacier", seed="3")
        run._fight(state, party, room)
        faces = matches[0]["battlefield"]["tabletop"]["dungeon_tokens"]
        assert party["match"] == "battle"
        assert all("/creature_icons/" in url for url in table._tokens_for(list(faces), faces).values())  # until its own is painted
    finally:
        release.set()
        worker.join(10)
    assert not worker.is_alive()
    assert paints == [foe["seed"] for foe in foes]
    painted = table._tokens_for(list(faces), faces)
    assert len(painted) == len(room["foes"]) and all("/token.png" in url for url in painted.values())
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
    plan = generate("glacier", "2", 12, 10, "hard", denizens="predators")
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


def _scout(who):
    return dict(id=who, name=f"Scout {who}", data=dict(project=f"scout-{who}"),
                body=dict(level=3, hp=10, skills={}, scores=dict.fromkeys(run.mortal.ABILITIES, 10), pools={}))


def test_two_bands_contest_one_find(monkeypatch):
    floor = parties.floor(generate("glacier", "6", 1, 7, "easy", plot="slay_the_keeper", denizens="predators"))
    a, b = [parties.enter(floor, [who], _scout) for who in (1, 2)]
    shelf = floor["plot"]["route"][0]
    assert not parties.move(floor, a, 4, shelf)["elapsed"] and a["here"] == floor["entrance"]
    assert parties.move(floor, a, 5, shelf)["elapsed"] == 5
    assert parties.move(floor, b, 5, shelf)["witnesses"] == [1, 2]
    assert not parties.claim(floor, a, "stash")["claims"]
    one, two = [run.arena.actor(p["party"][0]) for p in (a, b)]
    hit = SimpleNamespace(event_type="DAMAGE_COMMITTED", actor_id=one, target_ids=[two], payload=dict(hp_damage=10, remaining_hp=0))
    actors = {one: SimpleNamespace(current_hp=6, resources={}), two: SimpleNamespace(current_hp=0, resources={})}
    terminal = SimpleNamespace(winning_team_id=run.arena.TEAMS[0], reason="Victory")
    engine = SimpleNamespace(state=SimpleNamespace(actors=actors, terminal_result=terminal), events=[hit])
    monkeypatch.setattr(run.arena, "uses", lambda *_: {})

    def start(**setup):
        assert setup["project_ids"] == ["scout-1"] and setup["opponent_actor_ids"] == [two]
        assert set(setup["starts"]) == {one, two}
        return dict(match_id="duel")

    state = SimpleNamespace(agent_seats=SimpleNamespace(start_fight=start),
                            combat=SimpleNamespace(_load_session=lambda mid: SimpleNamespace(engine=engine)))
    assert not parties.fight(floor, a, 9, state, b)["elapsed"]
    out = parties.fight(floor, a, 10, state, b)
    assert out["casualties"] == [dict(who=2, by=1)] and out["witnesses"] == [1, 2]
    assert out["elapsed"] == 10 and run.mortal.hp(a["party"][0]) == 6
    assert not parties.claim(floor, b, "stash")["claims"]
    assert parties.claim(floor, a, "stash")["claims"] == [dict(who=1, room=shelf, find=floor["rooms"][shelf]["stash"])]
    assert not parties.claim(floor, a, "stash")["claims"]


def test_challenge_spends_time_once_and_reports_the_fallen(monkeypatch):
    floor = parties.floor(generate("kiln", "21", 3, 7))
    room = next(r for r in floor["rooms"].values() if r["challenge"])
    a, b = [parties.enter(floor, [who], _scout) for who in (1, 2)]
    a["here"] = b["here"] = room["id"]
    a["party"][0]["data"]["hurt"] = 9
    monkeypatch.setattr(run.mortal.chance, "randint", lambda *_: 1)
    assert not parties.challenge(floor, a, 9, "try:Sleight of Hand")["elapsed"]
    out = parties.challenge(floor, a, 10, "try:Sleight of Hand")
    assert out["elapsed"] == 10 and out["witnesses"] == [1, 2]
    assert out["casualties"] == [dict(who=1, by=room["name"])] and a["status"] == "lost"
    assert not parties.challenge(floor, b, 10, "try:Sleight of Hand")["elapsed"]


def test_the_champions_purse_waits_for_the_win(monkeypatch):
    monkeypatch.setattr(run.arena, "uses", lambda *_: {})
    purse = dict(success=True, text="They square off.", hurt=[], rest=False, give="Purse", take=False, fight="rivals", price="", failed=False)
    for winner, claims in ((None, []), (run.arena.TEAMS[0], ["Purse"])):
        floor = parties.floor(generate("kiln", "21", 3, 7))
        room = next(r for r in floor["rooms"].values() if r["challenge"])
        room.update(stash="", watch=[{}])
        party = parties.enter(floor, [1], _scout)
        party["here"] = room["id"]
        monkeypatch.setattr(parties.events, "attempt", lambda *_: dict(purse, solo=party["party"][0]))
        assert not parties.challenge(floor, party, 10, "champion")["claims"]
        actors = {run.arena.actor(party["party"][0]): SimpleNamespace(current_hp=6, resources={})}
        terminal = SimpleNamespace(winning_team_id=winner, reason="")
        out = parties.finish(floor, party, SimpleNamespace(state=SimpleNamespace(actors=actors, terminal_result=terminal), events=[]))
        assert [c["find"] for c in out["claims"]] == claims


def test_authored_ground_replaces_only_the_chosen_room():
    plan = generate("kiln", "fire", 3, 7)
    key = plan["entrance"]
    original = plan["rooms"][key]["plan"]
    for place in ("sutra_hall", "meadow"):
        site = dict(name="The Red Archive", place=place, size=[32, 24])
        floor = parties.floor(plan, {key: site})
        party = parties.enter(floor, [1], _scout)
        board = parties.board(floor, party, floor["rooms"][key])
        assert board["display_name"] == site["name"]
        assert board == build(site, int(key))[0]
        assert plan["rooms"][key]["plan"] == original


def test_open_ground_keeps_duel_distance_and_room_behind_both_sides():
    for size, gap in (("small", 23), ("medium", 35), ("large", 51)):
        board, report, _ = build(dict(place="meadow", size=size), 370)
        west, east = (side[0][0] for side in board["starts"].values())
        assert report["way"] and east - west == gap
        assert min(west, board["width_squares"] - east - 1) >= (14 if size == "large" else 16)
