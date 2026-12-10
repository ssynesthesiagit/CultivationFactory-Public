"""STEPSCAN1: the hot candidate lookups must ask for their facts by key, not scan the fight.

The 2026-12 AI-step profile (STEPPLAN1, step 3) measured 32 s of 348 s in queries
that ran for every legal candidate: reach_bonus's current reach, the
retired-weapon check in item_uses and weapon_delivery's available weapons. Each walked the
whole action catalog (or every creature) on every call, so big fights slowed
down with every fighter added. They now read the owner's own catalog rows
(catalog_queries.owned_actions, built once per candidate pass) and the
retired-item hooks declare the fight fact they need (hook present=), so a fight
without a broken weapon skips them. The vessel kit lookup this file also
measured lived in the stripped puppeteer add-on (reference/addons) and is gone.
Synthetic fight from the shipped built-in roster only.
"""
from pathlib import Path

from combat import item_uses
from combat.ext import reach_bonus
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
            reach_bonus.current_reach(engine, actor, attack)
            reach_bonus.melee_reach(engine, actor)
            reach_bonus.natural_reach_ft(engine, actor)
            item_uses.destroyed_opportunity(engine, actor, engine.state.actors[LEE])
            available_weapons(engine, actor, words=(f"word-{call}",))
        # One owner index per candidate pass (two walks: its identity signature and the index itself),
        # never one walk per query. Before STEPSCAN1 this was 42 walks for these 36 calls.
        assert CountingCatalog.walks <= 2, CountingCatalog.walks
