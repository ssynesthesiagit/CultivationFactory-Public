"""Spatial save seams are explicit, scoped, read-only and event-attributable."""
import json
import zipfile
import pytest
from combat import typed_executor as te
from combat.gate2_runtime_models import ActionDefinition, EconomyKind, Position
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests import lock8_support as S
from tests.test_lock2_persistence import act

SOURCE = 'test:spatial_save'
OWNER, TARGET = 'actor:factory.aaaaaaaa', 'actor:factory.bbbbbbbb'


def test_actual_large_target_exposes_nonanchor_volume():
    from combat.footprints import ActorFootprintDefinition
    e=S.fight(S.bundle('SAND_BASE_SCOURING_HAND'),foe_at=(7,6))
    target=e.state.actors[S.FOE]
    e.actor_footprints[S.FOE]=ActorFootprintDefinition.rectangle(2,2,footprint_id='test:large-target',source_definition_id='test:large-target')
    e.grid.blocked.clear();e.grid.opaque.clear();e.grid.blocked.add((7,6))
    before=e.state.model_dump(mode='json'),len(e.events),e.roller.counter
    assert e.cover_from([(5,6)],S.ME,target,target_cells=[(7,6)])['blocked']
    assert not e.cover_from([(5,6)],S.ME,target)['blocked']
    assert (e.state.model_dump(mode='json'),len(e.events),e.roller.counter)==before


def test_cover_query_points_bodies_large_footprints_and_physical_blockage(monkeypatch):
    from combat.footprints import ActorFootprintDefinition
    e=S.fight(S.bundle('SAND_BASE_SCOURING_HAND'),foe_at=(7,6),ally=S.bundle('SAND_BASE_SCOURING_HAND',actor_id=S.ALLY),ally_at=(5,6))
    a,t=e.state.actors[S.ME],e.state.actors[S.FOE]
    before=e.state.model_dump(mode='json'),list(e.events),e.roller.counter
    assert e.cover_from([(3,6)],S.ME,t)=={'bonus':2,'blocked':False}
    assert e.cover_from([(6,6)],S.ME,t)=={'bonus':0,'blocked':False}
    e.grid.cover.add((6,6));e._cover_three_quarters={(6,6)}
    assert e.cover_from([(5,6)],S.ME,t)['bonus']==5
    e.grid.opaque.add((6,6))
    assert e.cover_from([(5,6)],S.ME,t)=={'bonus':5,'blocked':False}
    e.grid.blocked.add((6,6))
    assert e.cover_from([(5,6)],S.ME,t)['blocked']
    e.grid.blocked.clear();e.grid.opaque.clear()
    assert not e.cover_from([(5,6)],S.ME,t,target_cells=[(7,6),(7,7)])['blocked']
    footprint=ActorFootprintDefinition.rectangle(2,2,footprint_id='test:large',source_definition_id='test:large')
    old=e._footprint
    monkeypatch.setattr(e,'_footprint',lambda who: footprint if getattr(who,'entity_id',who)==S.ME else old(who))
    assert e.cover_from([(5,6)],S.ME,t)['bonus']==5  # explicit point unaffected by source size
    assert (e.state.model_dump(mode='json'),e.events,e.roller.counter)==before


