"""Map-owner Source CL validation for collected objects."""
import pytest


@pytest.mark.parametrize('cl',[-1,True,1.5,'18'])
def test_map_rejects_unvalidated_object_authority(tmp_path,cl):
    from combat.tabletop import TabletopMapStore,TabletopError
    with pytest.raises(TabletopError,match='Source CL'):
        TabletopMapStore(tmp_path).save({'display_name':'Bad source','width_squares':8,'height_squares':8,
            'walls':[],'terrain':[],'starts':{'team1':[[1,1]],'team2':[[6,6]]},
            'objects':[{'id':1,'kind':'wall_section','x':4,'y':4,'source_cl':cl}]})
