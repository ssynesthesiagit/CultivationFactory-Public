"""Spirit Companions: Bind the Violent Ghost's negative guard, through accepted table actions.

"When placing a Binding Seal on a spirit that has attacked you or your allies during the current scene, you have
Advantage on the Binding check or the spirit has Disadvantage on its saving throw ... This advantage does not apply if
you provoked the spirit through betrayal, taboo violation, or unjustified aggression."

Binding Seal is typed data (a Wisdom save, its mark on a failure) and its reviewed target names no
side, so a binder may seal their own bonded spirit. The positive half -- marking a spirit that attacked
the binder's side, asking the binder the printed provoked exception at the seal's saving throw, and
removing the mark on a "provoked" answer -- was implemented only by the stripped
combat/ext/spirit_seals.py add-on (STRIPALL 2026-12-07, commit 4bcdd42fcd, now in
reference/addons/combat/ext/spirit_seals.py). Its positive table tests were cut with that add-on and
stay accepted debt until a typed-data lane reimplements them in the engine. The typed save row still
reads the binder's "Violent Ghost" mark through disadvantage_if_marked, so the negative test below
stays: a binder without the talent is never marked, never asked, and the seal's saving throw stays
NORMAL. Each case runs a real character at the table, casts Binding Seal through TabletopService,
reloads the saved fight from disk and reads the printed save.
"""
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r10_fixup_support import cast_sender, commit, fixed_dice
from tests.lock2_support import act
from tests.tabletop_support import ALLY, HOLD, LEFT, on_hold, table_fight

SEAL = 'TAL_SPIRIT_COMPANIONS_BINDING_SEAL'
COVENANT = 'tianxia.talent.spirit_companions.covenant_spirit'
MANIFESTATION = 'tianxia.talent.spirit_companions.battle_manifestation'
VIOLENT = 'tianxia.talent.spirit_companions.bind_the_violent_ghost'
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


def test_a_binder_without_the_talent_is_never_asked_and_never_marked(tmp_path, monkeypatch):
    combat, table, mid = binder(tmp_path, monkeypatch, extra=())
    fixed_dice(monkeypatch, [1] * 200)
    engine = load(combat, tmp_path, mid)
    assert not [row for row in engine.state.actors[SPIRIT].conditions.values()
                if row.condition_id == mark_id('Violent Ghost', LEFT)]
    assert commit(cast_sender(combat, table, mid, 'Binding Seal', target=SPIRIT)) == []
    assert seal_save(load(combat, tmp_path, mid)).payload['mode'] == 'NORMAL'
