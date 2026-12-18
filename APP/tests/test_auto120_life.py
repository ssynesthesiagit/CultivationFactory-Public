"""AUTO120 Life: eligibility gates that the printed text requires, at the table.

Every case drives the real ability through ``TabletopService`` and then cold-reloads the saved
session, so each assertion reads committed fight state rather than an in-memory shortcut.  The
cases differ in what they commit: the offer-time gates below commit the setup action and then read
which casts the table offers, while the cast cases (``test_life_seal_reaches_a_sealed_ally_at_range``,
the Life-Seal Reach permission cases and the restraint cases) commit the ability itself and assert
its effect.
"""
import pytest

from tests.cw2_service_support import add_action
from tests.worker2_support import OWNER, ALLY, FOE, candidate, fixture, reload

P = 'tianxia.talent.life.'
ESCAPE_CHOICE = 'choice:needle.life_escape_skill'
# 35 feet from the owner on (3, 6), beyond touch, in sight: since the sight-line work (fix/los-lines, merged in
# acfaa01fb) Pillar Arena's pillar squares block sight, and (10, 10) is behind the pillar at (7, 10).
FAR_ALLY = {'x': 10, 'y': 8}


def _injury(bundles):
    for bundle in bundles:
        add_action(bundle, 'Prepare injury', [{'type': 'damage', 'flat': 10, 'damage_types': ['force'], 'applies_to': 'target'}])


def _named(engine, name, target):
    return [c for c in engine.legal_candidates()
            if getattr(engine.action_catalog.get(c.source_definition_id), 'display_name', '') == name
            and c.target_ids == (target,)]






@pytest.mark.parametrize('owned,expected', [(False, False), (True, True)])
def test_esoteric_vitality_lifts_mend_undead_construct_limit(tmp_path, owned, expected):
    """"Mend the Pulse has no effect on undead or constructs unless a talent says otherwise."

    Esoteric Vitality: "Mend the Pulse ... can affect undead, constructs, animated objects,
    and artificial bodies that possess an animating pattern."
    """
    def as_construct(bundles):
        bundles[1]['actor_template']['creature_types'] = ['Construct']

    talents = [P + 'esoteric_vitality'] if owned else []
    combat, table, mid = fixture(tmp_path, talents, bundle_transform=as_construct, seed=f'AUTO120-EV{int(owned)}')
    engine = reload(tmp_path, mid)
    assert engine.state.actors[ALLY].creature_types == ('Construct',)
    assert bool(_named(engine, 'Mend the Pulse', ALLY)) is expected


def test_no_life_hook_failure_is_logged(tmp_path):
    """The candidate_allowed gate must not raise: a swallowed hook failure is a silent rule loss.

    The dispatcher records a failing hook into ``_ext_failures_logged`` while it builds the
    candidate list, so the list has to be generated *on this engine* before the set is read --
    otherwise the assertion passes without ever calling the hook.
    """
    combat, table, mid = fixture(tmp_path, ['LIFE_BASE_BORROWED_BREATH', P + 'latent_healing'],
                                 bundle_transform=_injury, seed='AUTO120-CLEAN')
    engine = reload(tmp_path, mid)
    engine.legal_candidates()  # the hook under test runs here, not at reload time
    assert engine.legal_candidates(), 'the fixture produced no candidates at all'
    assert not getattr(engine, '_ext_failures_logged', set()), getattr(engine, '_ext_failures_logged', set())


def _seal(bundles):
    for bundle in bundles:
        add_action(bundle, 'Seal ally', [{'type': 'mark', 'mark': 'Pulse Seal',
                                          'applies_to': 'target', 'expires_on': 'UNTIL_REMOVED'}])


def _mend_casts(engine):
    return sorted({getattr(engine.action_catalog.get(c.source_definition_id), 'display_name', '')
                   for c in engine.legal_candidates()
                   if (a := engine.action_catalog.get(c.source_definition_id)) is not None
                   and 'Mend the Pulse' in a.display_name})




def test_life_seal_reach_reaches_a_sealed_ally_at_range(tmp_path):
    """The reach itself works: a Pulse Seal bearer beyond touch is mended from across the room.

    The ally stands 35 feet away -- outside the 5-foot touch range -- and is injured, so the cast
    can only resolve through Life-Seal Reach's printed remote range.  This commits the cast and
    then cold-reloads, so it proves the healing happened, not merely that a button appeared.
    """
    from tests.worker2_support import settle

    combat, table, mid = fixture(tmp_path, [P + 'life_seal_reach', 'LIFE_BASE_MEND_THE_PULSE'],
                                 bundle_transform=lambda bundles: (_seal(bundles), _injury(bundles)),
                                 owner_path='Qi Cultivation', ally_position=FAR_ALLY,
                                 seed='AUTO120-LSRUSE')
    settle(table, mid, candidate(combat, mid, 'Seal ally', target=ALLY).candidate_id)
    settle(table, mid, candidate(combat, mid, 'Prepare injury', target=ALLY).candidate_id)
    engine = reload(tmp_path, mid)
    ally = engine.state.actors[ALLY]
    assert engine._distance_actor_to_actor(engine.state.actors[OWNER], ally) > 5, 'the ally is in touch range'
    assert ally.current_hp < ally.maximum_hp, 'the ally is not injured'
    reach = [c for c in engine.legal_candidates()
             if getattr(engine.action_catalog.get(c.source_definition_id), 'display_name', '') == 'Mend the Pulse + Life-Seal Reach'
             and c.target_ids == (ALLY,)]
    assert reach, 'Life-Seal Reach did not offer a cast on a Pulse Seal bearer'
    assert engine.action_catalog[reach[0].source_definition_id].range_ft == 120
    before_hp = ally.current_hp
    before_qi = engine.state.actors[OWNER].resources['resource:core.qi']
    settle(table, mid, reach[0].candidate_id)
    engine = reload(tmp_path, mid)
    assert engine.state.actors[ALLY].current_hp > before_hp, 'the remote mend healed nobody'
    assert engine.state.actors[OWNER].resources['resource:core.qi'] < before_qi, 'the mend was free'

# ------------------------------------------------------------------ Life-Seal Reach: the printed permission
SUBPATH = 'tianxia.subpath.qi.abyssal_depths_cultivator.feature.deep_s_embrace'
REACH = P + 'life_seal_reach'
PERMISSION = {'talent_id': REACH, 'record_id': 'gm-note-2026-10-06',
              'note': 'Forged Meridian Breathing: the GM ruled this Body Refiner\'s Life Seal stays physically joined '
                      'to whoever wears the Pulse Seal.'}


def _remote_mend(tmp_path, talents, path, seed, **kw):
    """Commit the reach on a sealed, injured ally 35 feet away and return the reloaded engine."""
    from tests.worker2_support import settle

    combat, table, mid = fixture(tmp_path, talents, bundle_transform=lambda b: (_seal(b), _injury(b)),
                                 owner_path=path, ally_position=FAR_ALLY, seed=seed, **kw)
    settle(table, mid, candidate(combat, mid, 'Seal ally', target=ALLY).candidate_id)
    settle(table, mid, candidate(combat, mid, 'Prepare injury', target=ALLY).candidate_id)
    engine = reload(tmp_path, mid)
    before = engine.state.actors[ALLY].current_hp
    reach = [c for c in engine.legal_candidates()
             if getattr(engine.action_catalog.get(c.source_definition_id), 'display_name', '') == 'Mend the Pulse + Life-Seal Reach'
             and c.target_ids == (ALLY,)]
    if not reach:
        return None, before
    settle(table, mid, reach[0].candidate_id)
    return reload(tmp_path, mid), before











# ------------------------------------------------------------------ Meridian Unbinding: mundane restraints
NET_TALENT = 'tianxia.talent.trap.net_dart_or_snare'
NOOSE_TALENT = 'tianxia.talent.trap.noose_snare'


def _net_owner(bundles):
    """Prepare a separate hold through a table action for cleanup-isolation assertions."""
    add_action(bundles[0], 'Prepare unrelated grapple', [
        {'type': 'condition', 'condition': 'grappled', 'applies_to': 'target',
         'expires_on': 'UNTIL_REMOVED', 'hold_kind': 'ordinary_physical'},
    ])


def _net_fight(tmp_path, seed, owner_dc=30, extra=(), trap_talents=(NET_TALENT,), form='Net (Snare use)',
               ally_talents=(), ally_skills=None):
    """A real Trap net on ALLY, committed through the table and cold-reloaded.

    The trapper's Save DC is raised so the net reliably lands; the resulting ``netted`` marker and its
    Restrained row are the Trap plug-in's own printed record of a physical bond.
    """
    from tests.worker2_support import settle, turn

    combat, table, mid = fixture(tmp_path, [*trap_talents, P + 'meridian_unbinding', *extra],
                                 cl=20, owner_dc=owner_dc, bundle_transform=_net_owner, seed=seed,
                                 ally_talents=ally_talents, ally_skills=ally_skills)

    def set_trap():
        engine = combat._load_session(mid).engine
        return next(c for c in engine.legal_candidates()
                    if getattr(engine.action_catalog.get(c.source_definition_id), 'display_name', '') == 'Set Trap'
                    and c.destination and (c.destination.x, c.destination.y) == (3, 5))

    settle(table, mid, candidate(combat, mid, f'Trap form: {form}').candidate_id)
    settle(table, mid, set_trap().candidate_id)
    turn(table, mid, ALLY)
    walk = [c for c in combat._load_session(mid).engine.legal_candidates()
            if c.display_name == 'Move to 3,5' and c.actor_id == ALLY]
    settle(table, mid, walk[0].candidate_id)
    engine = reload(tmp_path, mid)
    held = {c.condition_id for c in engine.state.actors[ALLY].conditions.values()}
    assert 'condition:typed.restrained' in held, f'the net did not land: {held}'
    assert 'condition:typed.netted' in held, f'the trap recorded no netted marker: {held}'
    return combat, table, mid


def _escape_checks(engine):
    return [e.payload for e in engine.events
            if e.event_type == 'CHECK_ROLLED' and e.payload.get('check') == 'Escape']


def _conditions(engine, actor=ALLY):
    return {c.condition_id for c in engine.state.actors[actor].conditions.values()}


def _forced_checks(monkeypatch, natural):
    """One creature's CHECK: d20 is the given face, every other roll stays the seeded one."""
    from combat.gate2_rolls import DeterministicRollAuthority

    real = DeterministicRollAuthority.d20

    def dice(roller, **kwargs):
        while True:
            roll = real(roller, **kwargs)
            if kwargs['actor_id'] != ALLY or not kwargs['reason'].startswith('CHECK:') or roll.natural_result == natural:
                return roll

    monkeypatch.setattr(DeterministicRollAuthority, 'd20', dice)








# ------------------------------------------------------------------ the escape the treatment grants
ATHLETICS = [{'skill': 'Athletics', 'bonus': 12}]
ACROBATICS = [{'skill': 'Acrobatics', 'bonus': 12}]
IRON_BONE = 'tianxia.talent.metal.iron_bone_internal_method_hundred_needles_fan'


def _treat(combat, table, mid, label, picks=None):
    """Commit the owner's Meridian Unbinding on ALLY, answering its Remove Restrained choice."""
    from tests.worker2_support import settle, turn

    turn(table, mid, OWNER)
    purify = [c for c in combat._load_session(mid).engine.legal_candidates()
              if label in c.display_name and tuple(c.target_ids or ()) == (ALLY,)]
    assert purify, f'{label} was not offered on the patient'
    return settle(table, mid, purify[0].candidate_id, {'choice:needle.purify_extra': 'restrained', **(picks or {})})










