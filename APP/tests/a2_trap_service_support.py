"""Trap service fixture helpers for the A2 trap tests (copied from the reference
trap_service helper bodies; the APP tests may not import reference/)."""
from combat.fight_setup import SOURCE
from combat.gate5_service import CombatService
from tests.cw2_service_support import add_action, seal
from tests.h1_support import ROOT
from tests.r1i_service_support import force_ai_candidate
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, turn

AERIAL = 'TAL_TRAP_AERIAL_RIGGING'

ROAD = 'TAL_TRAP_THE_EMPTY_ROAD_WAS_NEVER_EMPTY'

def setup(tmp_path, talents, *, height=2, hover=False, cl=15, str_save=-100,
          dex_save=-100, foe_x=5, foe_y=7, legacy=False, immune=False, raised=False, grounded=False, ally_x=4, foe_fly_speed=10, restore_focus=False):
    def tune(bundles):
        if restore_focus:
            add_action(bundles[0], 'Prepare focus', [{'type': 'gain_resource',
                'resource_id': 'resource:core.martial_focus', 'flat': 1, 'applies_to': 'self'}])
        b = bundles[2]
        b['actor_template'].update(fly_speed_ft=foe_fly_speed, hover=hover, armor_class=0,
                                   saving_throws={'DEX': dex_save, 'STR': str_save})
        if immune:
            add_action(bundles[0], 'Prepare piercing immunity', [{'type': 'immunity', 'damage_types': ['piercing'], 'applies_to': 'target', 'duration': 'until_removed'}])
        if grounded:
            add_action(bundles[0], 'Prepare grounded flight', [{'type': 'condition', 'condition': 'a2_trap_test_grounded',
                'duration': 'until_removed', 'applies_to': 'target', 'condition_data': {'fly_speed_zero': 1}}])
        for a in b['action_catalog']:
            for eff in a['parameters'].get('typed', {}).get('effects', []):
                if eff.get('type') == 'trap_escape':
                    eff['bonus'] = 100
        bundles[0]['actor_template']['saving_throws']['DEX'] = -100
        bundles[1]['actor_template']['saving_throws']['DEX'] = -100
        if raised:
            for friendly in bundles[:2]:
                friendly['actor_template'].update(fly_speed_ft=10, hover=True)
        if legacy:
            for a in bundles[0]['action_catalog']:
                a['parameters'].pop('trap_runtime', None)
        for b in bundles:
            seal(b)
    return fixture(tmp_path, talents, cl=cl, seed='A2TRAP-SERVICE', bundle_transform=tune,
                   positions={OWNER: {'x': 3, 'y': 6, 'z': 3 if raised else 0},
                              ALLY: {'x': ally_x, 'y': 6, 'z': 3 if raised else 0},
                              FOE: {'x': foe_x, 'y': foe_y, 'z': height}})

def pick(combat, table, mid, title):
    settle(table, mid, candidate(combat, mid, title).candidate_id)

def move(combat, table, mid, actor, xyz, *, auto=False, picks=None):
    turn(table, mid, actor)
    e = combat._load_session(mid).engine
    cs = [c for c in e.legal_candidates() if c.kind.value == 'MOVE' and c.destination
          and (c.destination.x, c.destination.y, c.destination.z) == xyz]
    assert cs, (actor, xyz)
    if auto:
        force_ai_candidate(combat, mid, actor, cs[0].candidate_id)
    return settle(table, mid, cs[0].candidate_id, picks, auto=auto)

def send(table, mid, answers=()):
    state = table.state(mid)
    menu = state["menu"]
    if menu.get("manual"):
        cid = next(o["candidate_id"] for g in menu["actions"] if g["source_definition_id"] == SOURCE for o in g["options"])
        return table.act(mid, cid, menu["decision_id"], menu["state_version"], state["last_sequence"], list(answers))
    return table.auto_step(mid, state["last_sequence"], list(answers))

def cold(tmp_path, mid):
    fresh = CombatService(ROOT, tmp_path)._load_session(mid)
    assert fresh.verify()['status'] == 'PASS'
    assert fresh.mechanical.replay()['status'] == 'PASS'
    return fresh.engine
