"""The creatures of the bestiary as fighters (combat/creatures.py): their printed powers do something, and they fight on the board."""
from pathlib import Path

import pytest

from combat import creatures, table_advance
from combat.factory_compiler import compile_character
from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService
from combat.tabletop_service import TabletopService
from creatures import beast

from tests import h1_support as h1
from tests.factory_character_support import SHEET
from tests.test_fighter_picker import _install

ROOT = Path(__file__).resolve().parents[1]


def test_every_creature_has_a_picture(tmp_path):
    """One without its picture would stand on the map as two letters."""
    assert not [kind["kind"] for kind in creatures.kinds() if not (ROOT / kind["token_url"].lstrip("/")).is_file()]
    combat = CombatService(ROOT, tmp_path)
    grown = FACTORY_ACTOR_PREFIX + combat.add_creature({"animal": "sky_dragon", "adult": True, "core": "base"})
    assert TabletopService(combat, tmp_path)._tokens_for([grown, f"{grown}.summon.wolf.1"]) == {grown: "/static/tabletop/creature_icons/sky_dragon.adult.webp"}


def test_no_printed_power_is_silent():
    """A power with neither effects nor a row that calls it a matter of the Story would be a button that does nothing."""
    silent = []
    for kind in creatures.kinds():
        body = creatures._Body(beast.build(animal=kind["animal"], adult=kind["adult"], core="base", seed=0))
        silent += [(kind["kind"], row["name"]) for row in body.records.values()
                   if not row["effects"] and not row.get("blocks") and row["name"] not in body.table]
    assert not silent


def test_named_beasts_compile_both_defenses_and_their_warning():
    named = [row for row in creatures.kinds() if row.get("great")]
    assert {row["great"] for row in named} == set(beast.GREAT)
    for card in named:
        sheet = creatures.sheet(beast.great_build(card["great"]))
        bundle = compile_character(sheet, actor_id="actor:factory.hunt")
        answers = {r["kind"]: r for r in bundle["typed_reactions"] if r["name"] == "Refusal"}
        assert answers["own_d20_fail"]["effects"] == [{"type": "set_outcome", "outcome": "success", "applies_to": "self"}]
        assert answers["damaged"]["effects"] == [{"type": "damage_modifier", "flat": 50, "applies_to": "self"}]
        assert answers["damaged"]["costs"] == answers["own_d20_fail"]["costs"]
        assert all(row["use_limit"] == "once_per_scene" for row in answers.values())
        assert any(r["name"] == beast.GREAT[card["great"]]["title"] and r["effects"] for r in sheet["own_abilities"].values())


def test_a_template_raises_the_strength_a_creature_is_listed_with():
    listed = {form["name"]: form["strength"] for form in creatures.forms("wolf", False)}
    assert (listed["Ordinary"], listed["Dire"], listed["Ancient"], listed["Primordial"]) == ("CR 1/4", "CR 1/2", "CR 2", "CR 6")
    assert {form["name"]: form["strength"] for form in creatures.forms("river_dragon", True)}["Primordial"] == "CL 25–28"


@pytest.mark.parametrize("build", [{"core": "demonic"}, {"core": "tennin", "cl": 7}, {"core": "demonic", "cl": 20}])
def test_a_core_and_a_practice_come_with_their_pools_and_buttons(build):
    sheet = creatures.sheet({"animal": "wolf", "seed": 3, **build})
    bundle = compile_character(sheet, actor_id="actor:factory.wolf")
    names = {row["display_name"] for row in bundle["action_catalog"]}
    assert sheet["creature"]["imprint"]["name"] in {row["name"] for row in sheet["own_abilities"].values()}
    if build.get("cl"):
        assert sheet["creature"]["cultivation"]["dao"]["name"] in names
        assert sheet["creature"]["cultivation"]["maximum"] in {row["maximum"] for row in bundle["actor_template"]["resources"] if row["resource_id"].startswith("resource:core.")}


@pytest.mark.parametrize("core", ["demonic", "tennin"])
def test_a_person_carries_a_core_with_the_powers_a_beast_has_from_it(core):
    beast_of = creatures.sheet({"animal": "wolf", "seed": 3, "core": core})
    imprint = beast_of["creature"]["imprint"]
    person = compile_character(table_advance.apply(SHEET, {"being": {"core": "{row}.{column}".format(**imprint)}}), actor_id="actor:factory.person")
    powers = {row["display_name"] for row in person["core_powers"]}
    assert imprint["name"] in powers and powers <= {row["name"] for row in beast_of["own_abilities"].values()}
    buttons = lambda bundle: {row["display_name"].split(":")[0] for row in bundle["action_catalog"]} & powers
    assert buttons(person) == buttons(compile_character(beast_of, actor_id="actor:factory.wolf")) != set()


def test_a_dragon_fights_with_the_realm_gifts_of_its_page():
    """From Cultivation Level 21 on its page promises the gifts of the Mythic Realms: the fight must hold every one of them."""
    sheet = creatures.sheet({"animal": "underworld_dragon", "adult": True, "core": "base", "seed": 3, "cl": 40})
    held = {row["display_name"].rpartition(": ")[2] for row in compile_character(sheet, actor_id="actor:factory.dragon")["realm_gifts"]}
    assert held >= set(sheet["creature"]["cultivation"]["mythic"]["gifts"])


def test_a_huge_beast_fills_its_squares_and_bites(tmp_path):
    _install(tmp_path, "5f1c2d3e", SHEET)
    combat = CombatService(ROOT, tmp_path)
    beast_id = combat.add_creature({"animal": "tyrannosaurus_rex", "core": "base", "cl": 15, "seed": 0, "name": "Grey"})
    assert beast_id == combat.add_creature({"animal": "tyrannosaurus_rex", "core": "base", "cl": 15, "seed": 0, "name": "Grey"}), "the same build is the same fighter"
    with pytest.raises(ValueError):  # what the rules cannot make is no fighter, and the list of the others still opens
        combat.add_creature({"animal": "wolf", "core": "base", "cl": 25})
    assert combat.add_creature({"animal": "sky_dragon", "adult": True, "template": "ancient", "core": "base", "cl": 25}), "a dragon's cultivation goes on past 20, whatever its body"
    [made] = [row for row in combat.creatures_made() if row["project_id"] == beast_id]
    assert made["display_name"] == "Grey"
    assert TabletopService(combat, tmp_path).sheet(beast_id)["summary"]["name"] == "Grey"
    me = FACTORY_ACTOR_PREFIX + beast_id
    match = combat.create_factory_match(project_ids=["5f1c2d3e"], opponent_actor_ids=[me], match_seed="BEAST",
                                        control_modes={me: "LOCAL_AUTO", FACTORY_ACTOR_PREFIX + "5f1c2d3e": "LOCAL_AUTO"})
    [shown] = [row for row in combat.presentation(match["match_id"])["actors"] if row["entity_id"] == me]
    assert (shown["footprint"]["width_cells"], len(shown["footprint"]["occupied_cells"])) == (3, 9)
    session = combat._load_session(match["match_id"])
    for _ in range(30):
        combat.local_step(match["match_id"], session=session, include_match=False)
        if any(event.actor_id == me and event.event_type == "DAMAGE_COMMITTED" for event in session.engine.events):
            break
    else:
        pytest.fail("the beast never bit")


def test_a_divine_beast_works_its_miracle_once_a_scene(monkeypatch):
    rows = creatures.rows()["divine"]
    assert not [(aspect, part) for aspect in creatures.divinities() for part in ("law", "miracle")
                if not {"story", "effects", "blocks", "when", "options"} & set(rows[f"{aspect}.{part}"])]
    monkeypatch.setattr(h1, "sheet", lambda aspect, **_: creatures.sheet({"animal": "wolf", "core": "base", "divine": aspect}))
    engine = h1.duel("fire")
    miracles = [row.display_name for row in engine.legal_candidates() if row.display_name.startswith("The Miracle")]
    h1.use(engine, miracles[0])
    burnt = engine.state.actors[h1.FOE].current_hp
    h1.use(engine, "End turn")
    h1.script(engine, [1])
    h1.use(engine, "End turn", actor_id=h1.FOE)
    assert engine.state.actors[h1.FOE].current_hp < burnt, "the second sun bursts as the wolf's next turn starts"
    assert not [row.display_name for row in engine.legal_candidates() if row.display_name.startswith("The Miracle")]
    h1.use(engine, "End turn")
    openings = lambda: [row.display_name for row in engine.legal_candidates() if row.source_definition_id.startswith("system:blessing.")]
    h1.use(engine, openings()[0], actor_id=h1.FOE)
    h1.use(engine, "End turn", actor_id=h1.FOE)
    h1.use(engine, "End turn")
    assert engine.state.current_actor_id == h1.FOE and not openings(), "its opening is fulfilled once"


def test_a_swallowed_creature_breaks_free_and_the_toad_bites_again(monkeypatch):
    monkeypatch.setattr(h1, "sheet", lambda animal, **_: creatures.sheet({"animal": animal, "core": "base"}))
    engine = h1.duel("giant_toad")
    foe = engine.state.actors[h1.FOE]
    foe.position = foe.position.model_copy(update={"x": 5})  # the toad is two squares wide
    h1.script(engine, [19])
    h1.use(engine, "Bite")
    h1.use(engine, "End turn")
    h1.use(engine, "End turn", actor_id=h1.FOE)
    h1.use(engine, "Swallow")
    h1.use(engine, "End turn")
    h1.script(engine, [20])
    h1.use(engine, "Break free", actor_id=h1.FOE)
    h1.use(engine, "End turn", actor_id=h1.FOE)
    h1.use(engine, "Bite")


@pytest.mark.parametrize("animal, attack, allowed", [("giant_crocodile", "Tail", False), ("great_serpent", "Coil", True)])
def test_a_natural_attack_respects_the_creature_it_holds(monkeypatch, animal, attack, allowed):
    monkeypatch.setattr(h1, "sheet", lambda animal, **_: creatures.sheet({"animal": animal, "core": "base"}))
    engine = h1.duel(animal)
    foe = engine.state.actors[h1.FOE]
    foe.position = foe.position.model_copy(update={"x": 6})
    offered = lambda: any(c.display_name == attack and h1.FOE in c.target_ids for c in engine.legal_candidates())
    assert offered()
    engine._apply_condition(foe, "condition:typed.grappled", "test", h1.ME, expires_on=None)
    assert offered() is allowed


def test_a_flyer_killed_outright_in_the_air_falls_dead_and_the_fight_goes_on(monkeypatch):
    monkeypatch.setattr(h1, "sheet", lambda animal, **_: creatures.sheet({"animal": animal, "core": "base"}))
    engine = h1.duel("giant_eagle")
    engine.state.rules = {**engine.state.rules, "zero_hp": "dying_2024"}
    eagle = engine.state.actors[h1.ME]
    h1.use(engine, next(row.display_name for row in engine.legal_candidates() if row.display_name.startswith("Fly to") and row.display_name.endswith(" at 60 ft.")))
    engine._commit_damage(eagle, 400, "SLASHING", "test:blow", h1.FOE, None, reaction_depth=0)
    assert not eagle.active and eagle.position.z == 0


def test_a_core_answers_with_what_serves_best(monkeypatch):
    """Auto keeps Stamina Guard for what the Imprint cannot stop whole; a gift costs what it mends; a pool with room is filled before a full one."""
    from tests import test_powers_path_body as body

    def carrying(core, **pools):
        made = h1.sheet
        with monkeypatch.context() as patch:
            patch.setattr(h1, "sheet", lambda *args, **how: table_advance.apply(made(*args, **how), {"being": {"core": core}}))
            return body._fight("stamina_guard", **pools)

    kiln = carrying("flame.mend")
    for kind, spent in (("FIRE", 0), ("SLASHING", 4)):
        before = kiln.pool("stamina")
        kiln.foe_hits(24, kind)
        assert before - kiln.pool("stamina") == spent, kind

    giver = carrying("sea.line")
    giver.ally.current_hp -= 5
    h1.use(giver.e, "Give Life: Give 50 HP", h1.ALLY)
    assert giver.me.maximum_hp - giver.me.current_hp == 5 and giver.ally.current_hp == giver.ally.maximum_hp

    kiln.me.resource_maximums["resource:core.qi"] = kiln.me.resources["resource:core.qi"] = 9  # a second Path, its pool still full
    before = kiln.pool("stamina")
    kiln._give(h1.ME, {"type": "gain_resource", "applies_to": "self", "resource_id": "cp", "flat": 1})
    assert kiln.pool("stamina") == before + 1


def test_holding_two_captives_withholds_the_crabs_movement_until_release(monkeypatch):
    from combat import movement_budget, movement_explanations
    monkeypatch.setattr(h1, 'sheet', lambda animal, **_: creatures.sheet({'animal': animal, 'core': 'base'}))
    e = h1.duel('crab_citizen', ally_mids='crab_citizen')
    crab = e.state.actors[h1.ME]
    foes = [a for a in e.state.actors.values() if a is not crab]
    for foe in foes:
        e._apply_condition(foe, 'condition:typed.grappled', 'test', h1.ME, expires_on=None)
    crab.movement_remaining_ft = 0
    movement_budget.start_turn(e, crab)
    assert e._effective_speed(crab) == 0
    assert 'Double Ledger' in str(movement_explanations.describer(e, h1.ME)(None))
    for foe in foes:
        e._remove_condition(foe, 'condition:typed.grappled', 'test')
    assert crab.movement_remaining_ft == e._effective_speed(crab) == 30


def test_a_ghost_is_both_a_ghost_and_undead(monkeypatch):
    monkeypatch.setattr(h1, 'sheet', lambda animal, **_: creatures.sheet({'animal': animal, 'core': 'base'}))
    assert set(h1.duel('hungry_ghost').state.actors[h1.ME].creature_types) == {'Ghost', 'Undead'}


def test_give_strength_needs_a_hit_point_to_give(monkeypatch):
    monkeypatch.setattr(h1, 'sheet', lambda animal, **_: creatures.sheet({'animal': animal, 'core': 'base'}))
    e = h1.duel('ananta_naga', ally_mids='crab_citizen')
    e.state.actors[h1.ALLY].current_hp -= 4
    for hp in (2, 1):
        e.state.actors[h1.ME].current_hp = hp
        assert any(c.display_name == 'Give Strength' for c in e.legal_candidates()) == (hp > 1)


def test_cover_cuts_the_shared_roll_before_saves():
    from combat.typed_executor import Context, _save_each
    from tests.foundation_fight import Fight, ME, FOE

    f = Fight([])
    intent = f.e._active_intent = f._intent(FOE, ME)
    ctx = Context(f.e, f.foe, next(iter(f.e.action_catalog.values())), intent,
                  {"reaction_damage_cuts": {ME: 8}}, [f.me, f.ally])
    damage = {"type": "damage", "applies_to": "target", "flat": 20, "damage_types": ["force"]}
    h1.script(f.e, [19, 19])
    _save_each(ctx, {"ability": "dex", "dc": 5, "on_fail": [damage], "on_success": [{"type": "half_damage"}]}, ctx.targets)
    assert [who.maximum_hp - who.current_hp for who in ctx.targets] == [6, 10]
