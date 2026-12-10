"""STEPSCAN1: four hot candidate hooks must ask for their facts by key, not scan the fight.

The 2026-12 AI-step profile (STEPPLAN1, step 3) measured 32 s of 348 s in four
queries that ran for every legal candidate: vessel's kit lookup, reach_bonus's
current reach, item_lifecycle's retired-weapon check and weapon_delivery's
available weapons. Each walked the whole action catalog (or every creature) on
every call, so big fights slowed down with every fighter added. They now read
the owner's own catalog rows (catalog_queries.owned_actions, built once per
candidate pass) and the vessel/retired-item hooks declare the fight fact they
need (hook present=), so a fight without a puppeteer or a broken weapon skips
them. Synthetic fight from the shipped built-in roster only.
"""
from pathlib import Path

from combat import ext
from combat import attack_reach as reach_bonus
from combat.ext import vessel
from combat import item_uses
from combat.gate2_runtime_content import AN, LEE
from combat.gate4_engine import Gate4ControllerEngine
from combat.read_queries import candidate_pass
from combat.weapon_delivery import available_weapons

ROOT = Path(__file__).resolve().parents[1]


class CountingCatalog(dict):
    """The engine's action catalog, counting every whole-catalog walk."""

    walks = 0

    def values(self):
        CountingCatalog.walks += 1
        return super().values()

    def items(self):
        CountingCatalog.walks += 1
        return super().items()

    def __iter__(self):
        CountingCatalog.walks += 1
        return super().__iter__()


def _fight():
    ext._load()
    return Gate4ControllerEngine(
        ROOT, match_seed="stepscan1:keyed-hooks",
        roster_setup={"primary_actor_ids": [AN, LEE],
                      "team_by_actor": {AN: "team:left", LEE: "team:right"}})


def test_hot_hook_lookups_do_not_walk_the_catalog_per_call():
    engine = _fight()
    engine.action_catalog = CountingCatalog(engine.action_catalog)
    actor = engine.state.actors[AN]
    attack = next(a for a in dict.values(engine.action_catalog) if a.owner_id == AN)
    with candidate_pass(engine):
        CountingCatalog.walks = 0
        for call in range(6):
            vessel.kit(engine, actor)
            reach_bonus.current_reach(engine, actor, attack)
            reach_bonus.melee_reach(engine, actor)
            reach_bonus.natural_reach_ft(engine, actor)
            item_uses.destroyed_opportunity(engine, actor, engine.state.actors[LEE])
            available_weapons(engine, actor, words=(f"word-{call}",))
        # One owner index per candidate pass (two walks: its identity signature and the index itself),
        # never one walk per query. Before STEPSCAN1 this was 42 walks for these 36 calls.
        assert CountingCatalog.walks <= 2, CountingCatalog.walks


def _selected(engine, point):
    with candidate_pass(engine):
        return set(ext._selected(point, (engine,)))


def test_vessel_and_retired_item_hooks_skip_fights_without_their_fact():
    engine = _fight()
    assert not any(retired for actor in engine.state.actors.values()
                   for retired in map(item_uses.retirement_record, actor.conditions.values()))
    assert vessel.vessel_candidates not in _selected(engine, "candidate_allowed")
    assert vessel.ai_raise_vessel not in _selected(engine, "ai_candidate_allowed")
    assert item_uses.destroyed_delivery not in _selected(engine, "candidate_allowed")
    assert item_uses.destroyed_opportunity not in _selected(engine, "opportunity_allowed")

    # A retirement record anywhere in the fight brings both retired-weapon checks back.
    actor = engine.state.actors[AN]
    engine._apply_condition(actor, item_uses.DESTROYED, "test:stepscan1", AN, expires_on="UNTIL_REMOVED",
                            data={"label": "Test weapon is destroyed.", "disables_action": "test:weapon"},
                            unavoidable=True)
    assert item_uses.destroyed_delivery in _selected(engine, "candidate_allowed")
    assert item_uses.destroyed_opportunity in _selected(engine, "opportunity_allowed")

    # A puppeteer's kit row in the catalog brings both vessel hooks back.
    template = next(a for a in engine.action_catalog.values() if a.owner_id == AN)
    kit_row = template.model_copy(update={
        "source_definition_id": "action:typed.stepscan1.vessel.raise",
        "parameters": {**(template.parameters or {}), "vessel_kit": True, "vessel_raise": True}})
    engine.action_catalog = {**engine.action_catalog, kit_row.source_definition_id: kit_row}
    assert vessel.vessel_candidates in _selected(engine, "candidate_allowed")
    assert vessel.ai_raise_vessel in _selected(engine, "ai_candidate_allowed")
