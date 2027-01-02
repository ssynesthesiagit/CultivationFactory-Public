"""Pin printed summon lifetimes and automatic-Dodge history at the table/engine boundary.

Corpse Servant lasts until destroyed or dismissed, not until its summoner falls.
Its survival, uncommanded Dodge and state are checked through commit/reload/replay.
The generic owner-defeat seam is tested separately with synthetic source metadata;
that test is not authority to opt any printed ability into the policy.
"""

from tests.table_act_support import menu_aim
import json


from combat import summons
from combat import mounts
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.generic_reactions_support import FOE as SHARED_FOE, foe_bundle
from tests.h1_support import ROOT, sheet
from tests.persistence_support import replays

OWNER, ALLY, FOE, SECOND = [FACTORY_ACTOR_PREFIX + "mmx89-" + name
                            for name in ("owner", "ally", "foe", "second")]
SERVANT = "tianxia.talent.death.corpse_servant_corpse_command"
LAVA = "tianxia.talent.magma.volcanic_control_siege_arts#lava_flow"


def table_fixture(tmp_path, *, owner_hp=1, abilities=None, plan=None, seed="MMX89", rounds=20,
                  display_name="MMX89 defeated summoner"):
    """A 2v2 in which the summoner stands beside an ally, so its side survives its death -- the case
    a fight actually reaches.  The summoner starts at ``owner_hp`` and the foe opens with a committed
    Lava Flow onto its square, so the defeat arrives on the real damage path inside a real step.
    ``abilities`` chooses what the summoner brought and ``plan`` which creatures of it it brought, so
    the same fight can check the printed lifetimes of several creature kinds."""
    docs = [sheet(abilities or [SERVANT], cl=17, primary="Stamina"), sheet([], cl=17),
            sheet([LAVA], cl=17), sheet([], cl=17)]
    hp = {OWNER: owner_hp}
    for actor_id, doc in zip((OWNER, ALLY, FOE, SECOND), docs):
        doc["identity"]["display_name"] = actor_id.rsplit("-", 1)[-1].title()
        doc["identity"]["proficiency_bonus"] = 4
        doc["ability_scores_and_statistics"]["hit_points"]["maximum"] = hp.get(actor_id, 500)
        doc["ability_scores_and_statistics"]["technique_attack_bonus"] = 100
    ids = [OWNER, ALLY, FOE, SECOND]
    for actor_id, doc in zip(ids, docs):
        sheet_file = tmp_path / "character_sheets" / f"{actor_id.removeprefix(FACTORY_ACTOR_PREFIX)}.json"
        sheet_file.parent.mkdir(parents=True, exist_ok=True)
        sheet_file.write_text(json.dumps(doc))
    bundles = [compile_character(doc, actor_id=actor_id, summon_plan=plan if index == 0 else None)
               for index, (actor_id, doc) in enumerate(zip(ids, docs))]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, ids, {OWNER: "team:factory", ALLY: "team:factory", FOE: "team:opponents", SECOND: "team:opponents"},
        {OWNER: {"x": 3, "y": 6}, ALLY: {"x": 2, "y": 6}, FOE: {"x": 4, "y": 6}, SECOND: {"x": 5, "y": 6}},
        combat.factory_arena("battlefield:factory_pillar_arena", include_retired=True), [OWNER, ALLY], [FOE, SECOND],
        control_modes={actor_id: "MANUAL" for actor_id in ids}, match_seed=seed,
        display_name=display_name, maximum_rounds=rounds)["match_id"]

    def commit(candidate_id, square=None):
        answers = []
        for _ in range(16):
            menu = table.state(mid)["menu"]
            result = table.act(mid, candidate_id, menu["decision_id"], menu["state_version"], 0, list(answers), **menu_aim(menu, candidate_id))
            if result["status"] == "COMMITTED":
                return result
            assert result["status"] == "REACTION_REQUIRED", result
            prompt = result["reaction"]
            choice = prompt.get("choice") or {}
            # SQUAREPICK1 (938f1759): a printed area is aimed on the map now, so its
            # square arrives as a second-stage choice instead of one menu row per cell.
            spatial = [o for o in choice.get("options", []) if o.get("cell")]
            if square is not None and spatial:
                wanted = [o for o in spatial if same_square(o["cell"], square)]
                assert wanted, f"{square} is not one of the offered squares: {[o['cell'] for o in spatial][:6]}"
                answers.append({**prompt["context"], "selection": "USE", "option_ids": [wanted[0]["id"]]})
                continue
            answer = {**prompt["context"], "selection": "DECLINE"}
            if choice and not choice.get("allow_decline"):
                answer.update(selection="USE", option_ids=(choice.get("preferred") or
                                                          [choice["options"][0]["id"]])[:1])
            answers.append(answer)
        raise AssertionError("too many reaction prompts")

    def end_turn():
        commit(table.state(mid)["menu"]["end_turn"])

    def play_to(actor_id, limit=40):
        for _ in range(limit):
            if table.state(mid)["menu"]["actor_id"] == actor_id:
                return
            end_turn()
        raise AssertionError(f"{actor_id}'s turn never came")

    def play_until(predicate, limit=40, what="the condition"):
        for _ in range(limit):
            if predicate(combat._load_session(mid).engine):
                return
            end_turn()
        raise AssertionError(f"{what} never came")

    def servants():
        engine = combat._load_session(mid).engine
        return summons.owned_by(engine, OWNER)

    return combat, table, mid, commit, end_turn, play_to, play_until, servants


def same_square(cell, square):
    """Whether a map-pick cell (its x, y and optional altitude) is the square a fixture names."""
    return (cell is not None and cell.get("x") == square.get("x") and cell.get("y") == square.get("y")
            and int(cell.get("z") or 0) == int(square.get("z") or 0))


def lava_onto(table, mid, square):
    """The foe's committed area attack centered on ``square`` (the printed ability, the printed menu).

    SQUAREPICK1 (938f1759) aims a printed area on the map: the menu offers one "choose a square"
    row and the square itself is answered as a second-stage choice, so ``commit`` takes the square.
    """
    group = next(g for g in table.state(mid)["menu"]["actions"] if "Lava Flow" in g["label"])
    return group["options"][0]["candidate_id"]


def verify_reload(combat, table, mid):
    """Everything the fight recorded survives a commit, a reload from disk, verify and replay."""
    session = combat._load_session(mid)
    current = session.engine.state.model_dump(mode="json")
    fresh = CombatService(combat.source_root, combat.userdata_root)._load_session(mid)
    assert fresh.engine.state.model_dump(mode="json") == current
    assert replays(session)
    assert table.state(mid)["match_id"] == mid


# ------------------------------------------------------------------ HUNT97 #1
def test_table_corpse_servants_outlive_the_defeated_summoner_until_destroyed_or_dismissed(tmp_path):
    combat, table, mid, commit, end_turn, play_to, play_until, servants = table_fixture(tmp_path)
    creatures = servants()
    assert len(creatures) == 4 and all(c.active for c in creatures)  # the Death Control Limit is PB
    order = combat._load_session(mid).engine.state.initiative_order
    assert [c.entity_id for c in creatures] == order[order.index(OWNER) + 1: order.index(OWNER) + 5]
    orphan_ids = {c.entity_id for c in creatures}
    assert all("lifetime" not in c.summon for c in creatures)

    play_to(FOE)
    square = combat._load_session(mid).engine.state.actors[OWNER].position.model_dump(mode="json")
    commit(lava_onto(table, mid, square), square)  # the real damage path defeats it inside a committed step
    play_until(lambda e: not e.state.actors[OWNER].active, what="the summoner's defeat")
    engine = combat._load_session(mid).engine
    assert engine.state.actors[ALLY].active  # the side survives, so the fight is not over
    assert engine.state.terminal_result is None
    before = engine.state.event_sequence

    for _ in range(6):  # a full round, so every creature's own slot comes round again
        end_turn()
    engine = combat._load_session(mid).engine  # the service reloads from disk: read that copy
    creatures = servants()

    assert any(c.active for c in creatures) and all(c.summon["status"] == "present" for c in creatures if c.active)  # the lava may have taken some
    dismissals = [e for e in engine.events[before:] if e.event_type == "SUMMON_DISMISSED"
                  and e.actor_id in orphan_ids]
    assert not dismissals
    defaults = [e for e in engine.events[before:] if e.actor_id in orphan_ids
                and e.event_type == "COMPANION_DEFAULT_APPLIED"]
    assert {e.actor_id for e in defaults} == orphan_ids
    assert all(e.payload["behavior"] == "DODGE" for e in defaults)
    verify_reload(combat, table, mid)


# ------------------------------------------------------------------ HUNT97 #2
def test_table_the_companion_default_line_is_readable_and_survives_reload(tmp_path):
    """An uncommanded creature "takes the Dodge action" (summons.json).  The line says that in
    words, and the status it applies does not carry the internal source id either."""
    combat, table, mid, commit, end_turn, play_to, play_until, servants = table_fixture(tmp_path, owner_hp=500)
    play_to(OWNER)
    end_turn()  # no command: the first servant Dodges and its turn passes by itself
    fresh = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
    events = fresh.events(mid, 0)["events"]
    applied = [e for e in events if e["event_type"] == "COMPANION_DEFAULT_APPLIED"]
    assert applied, "the uncommanded creature's default was not recorded"
    summaries = [e["summary"] for e in applied]
    assert any("not commanded" in line and "Dodge" in line for line in summaries), summaries
    for line in summaries:
        assert "Summon Default" not in line and "companion default" not in line
    conditions = [e for e in events if e["event_type"] == "CONDITION_APPLIED"
                  and e.get("source_definition_id") == "system:combat.summon_default"]
    assert conditions
    for event in conditions:
        assert "Summon Default" not in event["summary"], event["summary"]
        assert "it was not commanded" in event["summary"], event["summary"]
    verify_reload(combat, table, mid)


# ------------------------------------------------------------------ the owner rule, at the seam
def _servant_engine(tmp_path=None, rider=False):
    """One summoner, its creatures and a foe, on the real compiled engine."""
    from combat.gate2_engine import Gate2Engine
    from tests.h1_support import sheet as _sheet

    if rider:
        from tests import review_sw_beastmastery_support as bm
        bundle = compile_character({**bm.SHEET, "equipment": [],
                                   "aspects_and_talents": {"aspect_record_ids": [bm.BEASTMASTERY],
                                                           "learned_talent_record_ids": [],
                                                           "automatic_aspect_component_record_ids":
                                                               ["BEASTMASTERY_BASE_RIDER_PACKAGE"]}},
                                  actor_id=bm.ME)
        return bm.engine(bundle), bm.ME, SHARED_FOE
    bundle = compile_character(_sheet([SERVANT], cl=10), actor_id=OWNER)
    engine = Gate2Engine(ROOT, match_seed="MMX89-SEAM",
                         typed_bundles=(bundle, foe_bundle()),
                         roster_setup={"primary_actor_ids": [OWNER, SHARED_FOE], "team_by_actor": {OWNER: "team:factory", SHARED_FOE: "team:opponents"},
                                       "starting_positions": {OWNER: {"x": 3, "y": 6}, SHARED_FOE: {"x": 12, "y": 6}}})
    return engine, OWNER, SHARED_FOE


def _turn_of(engine, actor_id):
    engine.state.current_slot_index = engine.state.initiative_order.index(actor_id)
    engine.state.current_actor_id = actor_id
    engine._system_start_turn()


def test_a_mount_outlives_the_rider_who_falls():
    """5.5e Mounted Combat: the bond that ends is the saddle.  The mount is left standing where it
    stands, unbound and acting for itself -- so the owner rule leaves it alone."""
    engine, rider, _ = _servant_engine(rider=True)
    mount = next(a for a in engine.state.actors.values()
                 if (a.summon or {}).get("owner") == rider and (a.summon or {}).get("mountable"))
    assert mounts.mount_of(engine, engine.state.actors[rider]) is not None
    engine._defeat(engine.state.actors[rider], "test:rider-falls", final=True)
    _turn_of(engine, mount.entity_id)
    assert mount.active and mount.summon["status"] == "present"
    assert mounts.mount_of(engine, engine.state.actors[rider]) is None
