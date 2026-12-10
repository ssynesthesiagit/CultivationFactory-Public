"""Native non-combat checks with typed GM requests and controller-owned spending.

The GM supplies purpose/DC/ability/skill, never dice, success or completion.
"""
from copy import deepcopy
from ..journey import require, integer
from ..fact_consent_admission import read
from ..gate2_rolls import DeterministicRollAuthority
from ..journey_decisions import autonomous
from ..sheet_fields import canonical_skill_name

SOURCE = 'journey:noncombat_check'
KEY = 'journey:check'


def seal_tools(bundle, info):
    """Seal native tool training once, independent of any particular Aspect."""
    import json
    tools = (info['owner_sheet'].get('ability_scores_and_statistics') or {}).get('tool_proficiencies',[])
    if isinstance(tools,str): tools = json.loads(tools)
    names = sorted({name for name in tools if type(name) is str and name.strip()})
    if not names: return None
    bundle = deepcopy(bundle)
    bundle['journey_tool_proficiencies'] = names
    return bundle


def schema(session, source, subject, kind):
    if source == SOURCE and kind == 'request':
        return {'value_type': 'document', 'authority': 'table_owner', 'maximum_seconds': 31536000,
                'description': 'Noncombat check purpose, DC, ability, skill and explicit institutional/recovery context.'}


def command(session, aid, kind, payload):
    if kind not in ('check_start', 'check_settle'): return None
    actor = session.state['actors'][aid]
    require(not actor['incapacitated'], 'An incapacitated creature cannot attempt this check.')
    states = actor.setdefault('source_states', {})
    if kind == 'check_start':
        require(set(payload) == {'scope'} and KEY not in states, 'Choose a new requested check before rolling.')
        receipt = read(session, SOURCE, aid, 'request', payload['scope'], aid)
        require(receipt is not None, 'The GM must request this non-combat check.')
        spec = {**receipt['value'], 'check_kind':receipt['value'].get('check_kind','ability'),
                'person':receipt['value'].get('person',''),'problem':receipt['value'].get('problem','')}
        require(set(spec) == {'purpose', 'ability', 'skill', 'dc', 'sect_context', 'role', 'duty', 'institution', 'recovery','check_kind','person','problem'}
                and all(type(spec[k]) is str for k in ('purpose', 'ability', 'skill', 'role', 'duty', 'institution', 'recovery','check_kind','person','problem'))
                and bool(spec['purpose'].strip()) and spec['ability'] in ('STR','DEX','CON','INT','WIS','CHA')
                and spec['check_kind'] == 'ability' and integer(spec['dc']) and type(spec['sect_context']) is int and spec['sect_context'] in (0,1)
                and spec['recovery'] in ('', 'ordinary_exhaustion', 'stress', 'mental_fatigue'), 'Supply a typed check request, with source-qualified context.')
        used = states.setdefault('journey:used_checks', [])
        require(receipt['receipt_id'] not in used, 'This requested check has already been rolled.')
        bonus = 0
        mode = 'NORMAL'
        template = actor['bundle']['actor_template']
        # Saves can include proficiency; plain ability checks use the score's modifier.
        modifier = session.ability_modifier(aid, spec['ability'])
        skills = actor['bundle'].get('skills', template.get('skills', {}))
        skill = canonical_skill_name(spec['skill'])
        if skill in skills:
            modifier = skills[skill]
        elif spec['skill'] in actor['bundle'].get('journey_tool_proficiencies',()):
            modifier += template['proficiency_bonus']
        pending = {'scope': payload['scope'], 'spec': deepcopy(spec), 'mode': mode, 'receipt': receipt['receipt_id']}
        roller = DeterministicRollAuthority(session.state['journey_id'], session.state.get('roll_counter', 0))
        result = roller.d20(modifier=modifier + bonus - 2*actor['exhaustion'], actor_id=aid, reason=SOURCE + ':' + payload['scope'], mode=mode)
        session.state['roll_counter'] = roller.counter
        pending['total'] = result.total
        pending['natural'] = result.natural_result
        used.append(receipt['receipt_id'])
        states[KEY] = pending
        session.emit('JOURNEY_CHECK_ROLLED', aid, scope=payload['scope'], roll=result.model_dump(mode='json'))
    else:
        require(set(payload) == set() and KEY in states,
                'Settle the pending check before its result is declared.')
        pending = states[KEY]
        total = pending['total']
        session.emit('JOURNEY_CHECK_RESOLVED', aid, scope=pending['scope'], total=total,
                     success=int(total >= pending['spec']['dc']))
        del states[KEY]
    return True


def choices(session, aid):
    pending = session.state['actors'][aid].get('source_states', {}).get(KEY)
    if not pending or session.state['phase'] != 'travel': return None
    rows = [{'id':'check:finish', 'kind':'check_settle','auto_select':0,'payload':{},
             'label':'Declare the check result'}]
    for row in rows: row['auto_select'] = int(autonomous(session,aid))
    return rows


def block_auto(session, aid):
    if not autonomous(session,aid) and session.state['actors'][aid].get('source_states',{}).get(KEY): return True


def pending_decision(session, aid, kind, payload):
    ids = session.state['actors'] if kind in ('enter_combat','finish') else (aid,)
    for target in ids:
        if session.state['actors'][target].get('source_states', {}).get(KEY):
            require(target == aid and kind == 'check_settle', 'Resolve this pending check before beginning another activity.')


def auto_priority(session,aid,option):
    if option['kind'] == 'check_settle':
        return -100
    if option['kind'] == 'check_start': return -30


def pending_display(session,aid):
    pending=session.state['actors'][aid].get('source_states',{}).get(KEY)
    if pending is None:return None
    return {'pending_check':{'purpose':pending['spec']['purpose'],'natural':pending['natural'],
        'total':pending['total']}}


def requested_checks(session,aid):
    actor=session.state['actors'][aid]
    if session.state['phase']!='travel' or actor['incapacitated'] or actor.get('source_states',{}).get(KEY):return None
    from ..fact_consent_admission import visible_records
    used=actor.get('source_states',{}).get('journey:used_checks',())
    return [{'id':'check:start:'+r['receipt_id'],'kind':'check_start','auto_select':int(autonomous(session,aid)),
        'payload':{'scope':r['scope']},
        'label':'Attempt '+r['value'].get('purpose','the requested non-combat check')+'; roll the d20, then declare the result'}
        for r in visible_records(session,SOURCE,aid,'request',aid) if r['receipt_id'] not in used]
