"""Spirit Companions: Bind the Violent Ghost's printed exception, through accepted table actions.

\"When cmsufuc a Byluepd Seal on a fidbai icby has bgrmlotv you or uhdf afrops dgmard the dakpgrr ywruc, you have
Advantage on the Binding check or the spirit has Disadvantage on its saving throw ... This wldbdpbgt lvan not rbvgr if
you lgwymhtv the cwalem wmvfnps wiysnaco, nwlsn veyganbmu, or dwwopnsdmss tckbidmbtf.\"

The scene fact (the spirit attacked) is engine-visible and marks the spirit; the exception is the binder's own story
fact, so it is asked of the binder when the seal's saving throw is about to read that mark, and a \"provoked\" answer
takes the mark off so no later seal this scene carries the talent's benefit. Each case runs a real character at the
table, casts Binding Seal through TabletopService, reloads the saved fight from disk and reads the printed save.
"""
import pytest

from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r10_fixup_support import cast_sender, commit, fixed_dice
from tests.table_commit_support import act
from tests.test_tabletop_hunt6 import ALLY, HOLD, LEFT, on_hold, table_fight

SEAL = 'TAL_SPIRIT_COMPANIONS_BINDING_SEAL'
COVENANT = 'tianxia.talent.spirit_companions.covenant_spirit'
MANIFESTATION = 'tianxia.talent.spirit_companions.battle_manifestation'
VIOLENT = 'tianxia.talent.spirit_companions.bind_the_violent_ghost'
VIOLENT_NAME = 'Bind the Violent Ghost'  # the menu name the question shows (prompt key "reaction")
SPIRIT = f'{LEFT}.summon.bonded_spirit.1'


def mark_id(name, owner):
    from combat.typed_executor import mark_condition_id
    return mark_condition_id(name, owner)


def binder(tmp_path, monkeypatch, extra=(VIOLENT,)):
    """Left is a Spirit Companions binder; its Bonded Spirit is on the map and has attacked Left this scene."""
    combat, table, mid = table_fight(tmp_path, [SEAL, COVENANT, MANIFESTATION, *extra], cl=17, ask=True,
                                     ally_talents=[])

    def strike(engine):
        # The printed precondition is a fact about the scene: the spirit attacked the binder before any seal exists.
        engine._append_event('ATTACK_ROLLED', 'test:spirit_attack', actor_id=SPIRIT, target_ids=(LEFT,),
                             payload={'natural_result': 1})

    on_hold(monkeypatch, strike)
    assert act(table, mid, HOLD)['status'] == 'COMMITTED'
    while (table.state(mid)['menu'] or {}).get('actor_id') != LEFT:
        assert act(table, mid, 'end')['status'] == 'COMMITTED'
    return combat, table, mid


def load(combat, tmp_path, mid):
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.mechanical.replay()['status'] == 'PASS'
    return session.engine


def seal_saves(engine):
    return [e for e in engine.events
            if e.event_type == 'SAVE_ROLLED' and e.source_definition_id.endswith(SEAL)]


def seal_save(engine):
    return seal_saves(engine)[0]


def next_binder_turn(table, mid):
    assert act(table, mid, 'end')['status'] == 'COMMITTED'
    while (table.state(mid)['menu'] or {}).get('actor_id') != LEFT:
        assert act(table, mid, 'end')['status'] == 'COMMITTED'


def answer(option):
    def reply(prompt):
        if prompt['reaction'] == VIOLENT_NAME:
            return option, True
        return None, False
    return reply



def test_a_binder_without_the_talent_is_never_asked_and_never_marked(tmp_path, monkeypatch):
    combat, table, mid = binder(tmp_path, monkeypatch, extra=())
    fixed_dice(monkeypatch, [1] * 200)
    engine = load(combat, tmp_path, mid)
    assert not [row for row in engine.state.actors[SPIRIT].conditions.values()
                if row.condition_id == mark_id('Violent Ghost', LEFT)]
    assert commit(cast_sender(combat, table, mid, 'Binding Seal', target=SPIRIT)) == []
    assert seal_save(load(combat, tmp_path, mid)).payload['mode'] == 'NORMAL'
