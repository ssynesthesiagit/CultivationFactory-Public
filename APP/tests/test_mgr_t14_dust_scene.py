"""Scene end without a Dust owner is inert for every actor."""
from combat.gate5_service import CombatService
from tests.h1_support import ROOT, sheet

SOURCE = 'tianxia.subpath.qi.dust_cultivator.feature.primordial_dust'
PARENT = 'tianxia.subpath.qi.dust_cultivator'
OWNER = 'actor:factory.dust'
FOE = 'actor:factory.foe'


def game(tmp_path, monkeypatch, owned=True):
    monkeypatch.setattr(CombatService, '_factory_owner_sheet',
        lambda self, pid: sheet([SOURCE] if pid == 'dust' and owned else [], cl=18, name=pid))
    arena = {'stable_id':'battlefield:scene-dust','display_name':'Dust scene',
        'width_squares':12,'height_squares':12,'square_size_ft':5,
        'terrain_regions':[],'starting_positions':{}}
    monkeypatch.setattr(CombatService, 'factory_arenas', lambda self: {'scene':arena})
    def cold():return CombatService(ROOT,tmp_path)
    def create():return cold().create_journey(project_ids=['dust','foe'],arena_id='scene',
        positions={OWNER:{'x':2,'y':2},FOE:{'x':8,'y':8}},base_paces={OWNER:30,FOE:30})
    return cold,create


def test_scene_end_without_dust_is_inert(tmp_path,monkeypatch):
    cold,create=game(tmp_path,monkeypatch,owned=False)
    before=create();jid=before['journey_id']
    after=cold().journey_end_scene(jid,before['revision'],'The table owner ends this scene.')
    assert cold().journey_state(jid)==after
    for aid in before['actors']:
        assert PARENT not in after['actors'][aid].get('source_states',{})
        assert after['actors'][aid]['resources']==before['actors'][aid]['resources']


