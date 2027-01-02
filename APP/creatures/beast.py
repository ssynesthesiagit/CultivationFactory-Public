#!/usr/bin/env python3
"""Make Tianxia animals, Spirit Beasts, dragons, sapient NPCs, folds and Divine Aspect cards. Python 3.9+."""
import argparse
import copy
import json
from fractions import Fraction
from pathlib import Path
from path_keys import PATHS, BY_SHORT_NAME
import random
import re

HERE = Path(__file__).resolve().parent
FAUNA = json.loads((HERE / 'animals.json').read_text(encoding='utf-8'))
ANIMALS = FAUNA['bodies']
GREAT = json.loads((HERE / 'great.json').read_text(encoding='utf-8'))
DRAGON_PACK = json.loads((HERE / 'dragons.json').read_text(encoding='utf-8'))
DRAGONS = DRAGON_PACK['templates']
SERPENT_PACK = json.loads((HERE / 'serpents.json').read_text(encoding='utf-8'))
SERPENTS = SERPENT_PACK['templates']
SPIRIT_PACKS = {'serpents': SERPENT_PACK, **json.loads((HERE / 'spirit_beasts.json').read_text(encoding='utf-8'))}
PEOPLE_PACKS = json.loads((HERE / 'peoples.json').read_text(encoding='utf-8'))


def _templates(packs):
    return {key: dict(t, frame=pack['frame'], family=family) for family, pack in packs.items()
            for key, t in pack['templates'].items()}


SPIRITS = _templates(SPIRIT_PACKS)
PEOPLES = _templates(PEOPLE_PACKS)
DESERT = _templates(json.loads((HERE / 'desert_dead.json').read_text(encoding='utf-8')))
GUN_WILDS = _templates(json.loads((HERE / 'gun_wilds.json').read_text(encoding='utf-8')))
PACKS = {**SPIRIT_PACKS, **PEOPLE_PACKS}
BODIES = {**SPIRITS, **PEOPLES, **DESERT, **GUN_WILDS}
FAMILIES = {name: pack['templates'] for name, pack in PACKS.items()}
FAMILIES.update(gun_wilds=GUN_WILDS, dragon=DRAGONS, serpent=SERPENTS, spirit_beasts=SPIRITS, peoples=PEOPLES,
                jambudvipa={k: t for k, t in PEOPLES.items() if t['origin'] == 'Jambudvipa'})
DRAGON_DAOS = json.loads((HERE / 'dragon_mythic.json').read_text(encoding='utf-8'))
TEMPLATES = json.loads((HERE / 'beast_templates.json').read_text(encoding='utf-8'))
DIVINE = json.loads((HERE / 'divine.json').read_text(encoding='utf-8'))
ASPECTS = DIVINE['aspects']
PLANES = json.loads((HERE / 'demiplanes.json').read_text(encoding='utf-8'))
GRAPH = json.loads((HERE / 'imprints.json').read_text(encoding='utf-8'))
ROWS = GRAPH['rows']
COLUMNS = GRAPH['columns']
WILD = json.loads((HERE / 'wild_daos.json').read_text(encoding='utf-8'))
METHODS, DAOS = WILD['methods'], WILD['daos']
SKILLS = {'STR': ('Athletics',), 'DEX': ('Acrobatics', 'Stealth'), 'WIS': ('Perception', 'Survival', 'Insight', 'Medicine'),
          'CHA': ('Deception', 'Persuasion', 'Performance'), 'INT': ('Investigation', 'History'),}


def bounds(p):
    """What an Imprint takes in, or whom it shelters, and what breaks it."""
    return [('**Meal:** ' if p['core'] == 'demonic' else '**Shelter:** ') + p['link'], '**What breaks it:** ' + p['limit']]


def imprint(row, column):
    """Look up a single witnessed exception, independently of the animal overlay."""
    source = ROWS[row]
    if column not in source['cells']:
        raise ValueError(f"{row} takes: {', '.join(source['cells'])}.")
    return dict(row=row, column=column, core=source['core'], source=source['verb'],
                destination=COLUMNS[column]['verb'], **source['cells'][column])


def kind_of_core(core):
    """"demonic" or "tennin": which kind of Core this Imprint ("flame.mend") belongs to; None for no Core."""
    return ROWS[core.split('.')[0]]['core'] if core else None


def core_features(core, pb, size, con):
    """The powers all Cores of a kind share, with the numbers of their bearer: its PB, the size of its Hit Dice, its Constitution."""
    return {key: value.format(bite=f'{pb}d{size}', pb=pb, heal=max(1, size + mod(con))) for key, value in GRAPH['features'][core].items()}


def _pick(body, row, core, rng):
    """Draw only an incident this body can perform. Explicit pairs bypass casting."""
    nature = ROWS[row]['core'] if row else core or 'demonic'
    options = [(r, c) for r, source in ROWS.items()
               if source['core'] == nature and (not row or r == row)
               for c, cell in source['cells'].items()
               if 'needs' not in cell or cell['needs'] in body['supports']]
    if not options:
        raise ValueError(f"No natural fit for {body['name']} in {row}. Choose another incident.")
    return rng.choice(options)


def mod(score):
    return (score - 10) // 2


def _rescale(text, old_mod, delta):
    """Update primary hits, Bloodied alternatives and save damage, not extra dice."""
    def damage(match):
        lead, avg, dice, bonus = match.groups()
        # A naked die with a nonzero attack ability is fixed, e.g. Boulder Toss.
        if not bonus and old_mod:
            return match[0]
        flat = int((bonus or '0').replace(' ', '')) + delta
        suffix = f' + {flat}' if flat > 0 else f' - {-flat}' if flat else ''
        return f'{lead}{int(avg) + delta} ({dice}{suffix})'

    text = re.sub(r'Attack Roll: ([+-]\d+)', lambda m: f'Attack Roll: {int(m[1])+delta:+}', text)
    return re.sub(r'(Hit: |[—,] ?or |Failure: )(\d+) \((\d+d\d+)( [+-] \d+)?\)', damage, text)


def _apply_pb(body, pb):
    """Use one active PB. Treat any already higher printed natural roll as a floor."""
    prior = body['pb']
    body['pb'] = pb
    gain = pb - prior
    if gain <= 0:
        return
    scores = body['scores']
    for key, value in body['saves'].items():
        if value > mod(scores[key]):
            body['saves'][key] += gain
    for key, skills in SKILLS.items():
        for skill in skills:
            if skill in body['skills']:
                ranks = (body['skills'][skill] - mod(scores[key])) // prior
                body['skills'][skill] += ranks * gain
    if 'Perception' in body['skills']:
        body['passive'] = 10 + body['skills']['Perception']
    if body['initiative'] > mod(scores['DEX']):
        body['initiative'] += gain
    for field in ('traits', 'actions', 'bonus_actions', 'reactions'):
        if field in body:
            body[field] = re.sub(r'(Attack Roll: \+|DC )(\d+)', lambda m: f'{m[1]}{int(m[2])+gain}', body[field])


def _grow(body, key, new):
    """Apply one score change. Keep printed proficiency and exceptional bonuses."""
    old = body['scores'][key]
    delta = mod(new) - mod(old)
    body['scores'][key] = new
    body['saves'][key] += delta
    for skill in SKILLS.get(key, ()):
        if skill in body['skills']:
            body['skills'][skill] += delta
    if key == 'DEX':
        body['ac'] += delta
        body['initiative'] += delta
    if key == 'WIS':
        body['passive'] += delta
    if key == 'CON':
        n, die, bonus = re.fullmatch(r'(\d+)d(\d+)([+-]\d+)?', body['hit_dice']).groups()
        gain = int(n) * delta
        body['hp'] += gain
        flat = int(bonus or 0) + gain
        body['hit_dice'] = f'{n}d{die}' + (f'{flat:+}' if flat else '')
    for field in ('traits', 'actions', 'bonus_actions', 'reactions'):
        if field not in body:
            continue
        if key == body['attack_key']:
            body[field] = _rescale(body[field], mod(old), delta)
        if key == body['dc_key']:
            body[field] = re.sub(r'\bDC (\d+)', lambda m: f'DC {int(m[1])+delta}', body[field])
    return {'ability': key, 'before': old, 'after': new}


# A wild NPC deepens one familiar act. Only dice, cost and reach change with Realm.
REALMS = ('Mortal', 'Foundation', 'Core Formation', 'Nascent Soul', 'Immortal')
POOLS = {name: PATHS[key]['points'] for name, key in BY_SHORT_NAME.items()}
POWER = {  # printed CP and dice: Mortal through Immortal
    'strike':  ((2, '3d10'), (4, '6d10'), (7, '11d8'), (12, '15d10'), (15, '16d10')),
    'control': ((1, '2d8'),  (3, '5d8'),  (6, '8d8'),  (10, '11d10'), (12, '13d10')),
    'area':    ((2, '3d6'),  (4, '6d6'),  (7, '9d8'),  (12, '14d10'), (15, '16d10')),
    'guard':   ((1, '1d10'), (2, '3d10'), (3, '5d10'), (5, '9d10'),   (6, '11d10')),
    'heal':    ((1, '2d8'),  (3, '4d8'),  (6, '7d8'),  (10, '10d10'), (12, '12d10')),
}


def dragon_body(key, *, adult=False):
    """Resolve a dragon's anatomy once, before the normal Core and Path changes."""
    frame, t = DRAGON_PACK['frame'], DRAGONS[key]
    age = 'Adult' if adult else 'Young'
    if adult:
        t = {**t, **frame['adult'], **t['adult']}
        t['traits'] += '\n\n' + frame['scale']
        t['bonus_actions'] += '\n\n' + t['trick']
        t['reactions'] += '\n\n' + frame['cross'].format(dice=t['breath_dice'])
    name = age + ' ' + key.replace('_', ' ').title()
    return dict(_resolve_body(frame, t, name), dragon_age=age, dragon_template=t['template'])


def spirit_body(key):
    t = BODIES[key]
    body = _resolve_body(t['frame'], t, t['name'])
    body['anatomy'] = t['template']
    if 'level' in t:
        body['level'] = t['level']
    if 'gun' in t:
        body.update({k: t[k] for k in ('gun', 'mountain', 'rank', 'take', 'village')})
    if 'sign' in t:
        body.update(sign=t['sign'], approach=t['approach'])
    return body


def _resolve_body(frame, t, name):
    """Resolve a family's natural rolls before applying any individual changes."""
    scores = t['scores']
    mods = {k: mod(v) for k, v in scores.items()}
    pb, hd = t['pb'], t['hd']
    die = {'Tiny': 4, 'Small': 6, 'Medium': 8, 'Large': 10, 'Huge': 12, 'Gargantuan': 20}[t['size']]
    flat = hd * mods['CON']
    attack = mods[t['attack_key']]
    dc_key = t.get('dc_key', frame['dc_key'])
    dc = 8 + pb + mods[dc_key]
    skills = {k: mods[v] + pb for k, v in {**frame['skills'], **t['skills']}.items()}
    actions = ['Multiattack. ' + t['multiattack']] if t.get('multiattack') else []
    for i, (strike, reach, dice, damage, rider) in enumerate(t['attacks']):
        if 'strikes' in t:
            reach, dice = t['strikes'][i]
        n, sides = map(int, dice.split('d'))
        avg = n * (sides + 1) // 2 + attack
        mode, span = ('Ranged', 'range') if t.get('ranged') else ('Melee', 'reach')
        actions.append(f'{strike}. {mode} Attack Roll: {pb + attack:+}, {span} {reach} ft. '
                       f'Hit: {avg} ({dice} + {attack}) {damage} damage. ' + rider)
    if 'follow' in t:
        actions.append(t['follow'])
    if 'breath' in t:
        actions.append('Breath (Action instead of Multiattack; Recharge 5–6). ' + t['breath'])
    body = dict(name=name,
                kind=t.get('kind', frame['kind']), cr=frame['cr'], languages=t.get('languages', frame['languages']),
                size=t['size'], speed=t['speed'], pb=pb, ac=t['ac'], initiative=mods['DEX'],
                scores=scores.copy(), hp=t.get('hp', hd * (die + 1) // 2 + flat), hit_dice=f'{hd}d{die}{flat:+}',
                saves={k: v + (pb if k in t.get('saves', frame['saves']) else 0) for k, v in mods.items()},
                skills=skills, senses=t['senses'], passive=10 + skills['Perception'],
                attack_key=t['attack_key'], dc_key=dc_key,
                supports=frame['supports'] + t.get('supports', []),
                actions='\n\n'.join(a.strip() for a in actions).format(dc=dc, dice=t.get('breath_dice')))
    for k in ('traits', 'immunities', 'resistances', 'bonus_actions', 'reactions'):
        if k in t:
            body[k] = t[k].format(dc=dc)
    if 'traits' in frame:
        body['traits'] = frame['traits'] + '\n\n' + body['traits']
    if 'reaction' in frame:
        body['reactions'] += '\n\n' + frame['reaction'].format(dc=dc)
    return body


def _body_key(animal):
    key = animal.lower().replace('ā', 'a').replace(' ', '_')
    return key if key in ANIMALS else key.replace('-', '_')


def choices_for(animal):
    animal = _body_key(animal)
    if animal in BODIES:
        return BODIES[animal]['daos']
    if animal in DRAGONS:
        return DRAGONS[animal]['daos']
    if animal in FAMILIES:
        return [k for k in DAOS if any(k in t['daos'] for t in FAMILIES[animal].values())]
    return [k for k, v in DAOS.items() if animal == 'random' or animal in v['animals']]


def _path_features(path, cl, key, attack, special_core):
    """Only the combat features this wild encounter actually uses, not a PC sheet."""
    if path == 'Body':
        swings = 1 + sum(cl >= level for level in (5, 11, 17))
        damage = 'Force' if cl >= 17 else 'Bludgeoning'
        notes = [f'Attack: {swings} × Iron Fist ({attack:+}, 1d8+{key} {damage}, reach 5 ft). The Attack action, Multiattack and an Action art are alternatives.',
                 'Stomping Step: Bonus Action to Dash or Disengage.']
        if cl >= 2:
            notes.append('Stamina Guard: Reaction after Resistance, spend up to PB Stamina to prevent 1d10 damage per point. Cannot pay a voluntary cost.')
        if cl >= 5:
            notes.append('Body Tempering: Resist mundane physical damage. Hold breath 10× longer. Iron Fist counts as cultivated.')
        if cl >= 10:
            gain = 'twice PB' if cl >= 17 else 'PB'
            notes.append(f'Blood-Furnace Circulation: once per turn after a Stamina feature resolves, if above 0 HP restore {gain} HP (Temporary HP instead if full).')
        if cl >= 15:
            notes.append('Blood Pump: once per scene, spend 6 Stamina without an action to stay at 1 HP instead of 0, barring instant death.')
        if cl >= 20:
            notes.append('Immortal Body: regain 20 HP at turn start above 0. Once per scene at turn start alive at 0 HP, spend 10 Stamina to regain 20 HP and stand for 5 ft of movement. Ageless; no mundane sustenance, air or sleep.')
    elif path == 'Qi':
        notes = ['Sense active Qi and residue under an hour old within 30 ft. Qi Technique Potency is included once in damage.']
        if cl >= 5:
            notes.append(f'Qi Armor: Reaction on a ranged attack hit, {1 if cl >= 10 else 2} Qi for +5 AC against it and until your next turn starts.')
        if cl >= 10:
            core = special_core.title() if special_core else 'Golden'
            threshold, regen = ('twice PB', 2) if cl >= 17 else ('PB', 1)
            notes.append(f'Stable {core} Core: if below {threshold} Qi at initiative, refill to {threshold}. Below that at turn start, regain {regen} Qi. Reduce hostile Qi drain by {threshold} once per round.')
        if cl >= 11:
            notes.append('Qi efficiency: once per turn reduce one technique costing 2+ Qi by 1 (minimum 1).')
        if cl >= 15:
            notes.append('Nascent Continuity: once per scene, if starting a turn at 0 Qi regain PB Qi. Existing Exhaustion remains.')
        if cl >= 20:
            notes.append('Immortal Circulation: regain 5 Qi at turn start. Two Domain Armaments can share the field. Ageless; no mundane sustenance, air or sleep.')
    elif path == 'Spirit':
        feet = 60 if cl >= 17 else 30 if cl >= 11 else 10
        notes = [f'Spiritual Sense: perceive living souls and spirits within {feet} ft unless behind Total Cover or spiritually concealed.',
                 'Soulward Response: Reaction, once per round, spend 1 Resonance to add PB to a failed INT, WIS or CHA save. Does not stack with save proficiency.']
        if cl >= 11:
            notes.append('Soul Armor: resist Psychic damage; if Soulward Response turns failure into success, take no Psychic damage from that effect.')
        if cl >= 20:
            notes.append('Immortal Spirit: ageless; lower Source CL cannot Charm, Frighten, possess, erase memories or imprison the soul. A free soul can persist Unbodied for 30 days after bodily death.')
    else:
        notes = []
    return notes


TIMES = {'uses': 1, 'one': 1, 'two': 2, 'three': 3, 'four': 4}
BLOW = re.compile(r"([A-Z][\w’' -]*)\. \w[\w ]* (Attack Roll|Saving Throw): [^:]*?(?:Hit|Failure): (\d+)(?: \((\d+)d(\d+)(?: ([+-]) (\d+))?\))?")


def _bite(body, cl):
    """The blows of a beast grow with it: those of one turn deal about five for each level after the first together. Dice printed higher stay."""
    text = re.sub(r'Hit: (\d+) (?=[A-Z])', r'Hit: \1 (1d4) ', body.get('actions', ''))
    blows, best = {}, {}
    for name, kind, _, n, size, sign, flat in BLOW.findall(text):
        if n:
            blows[name] = int(n) * (int(size) + 1) / 2, int((sign or '') + (flat or '0'))
            if kind == 'Attack Roll':
                best[name] = sum(blows[name])
    if not best:
        return
    first = max(best, key=best.get)
    if cl >= 5 and 'Multiattack' not in text:
        text = f'Multiattack. It makes two {first} attacks. {text}'
    turn = re.split('Attack Roll|Saving Throw', text)[0]
    swings = {name: TIMES[found[1].lower()] for name in blows if (found := re.search(rf'({"|".join(TIMES)}) {name}', turn, re.I))} or {first: 1}
    dice, flat = (sum(blows[name][part] * n for name, n in swings.items()) for part in (0, 1))
    more = max(1, round((5 * min(cl, 20) - 5 - flat) / dice))

    def grown(match):
        lead, n, size, bonus = match.groups()
        n = int(n) * more
        return f"{lead}{n * (int(size) + 1) // 2 + int((bonus or '0').replace(' ', ''))} ({n}d{size}{bonus or ''})"
    body['actions'] = re.sub(r'(Hit: |[—,] ?or |Failure: )\d+ \((\d+)d(\d+)( [+-] \d+)?\)', grown, text)


# Book 7, Mythic Realms. Minimum CL, Realm, effective PB, cap, floor, Mandate.
MYTHIC = (
    (21, 'Void', 7, 28, 26, 9),
    (26, 'Dao Lord', 8, 30, 30, 12),
    (31, 'Heavenly Emperor', 9, 32, 34, 15),
    (36, 'Primordial', 10, 34, 38, 18),
    (40, 'Transcendence', 12, 40, 44, 21),
)


def _extra_hp(body, amount):
    """Fixed HP on the chosen track without inventing more recovery dice."""
    body['hp'] += amount
    dice, flat = re.fullmatch(r'(\d+d\d+)([+-]\d+)?', body['hit_dice']).groups()
    body['hit_dice'] = f"{dice}{int(flat or 0) + amount:+}"


def _mythic(art, rank, path, dc):
    """One cultivated leading Aspect. The species, Core and Divine tag do not vote."""
    _, _, _, cap, floor, mandate = MYTHIC[rank - 1]
    aspect = art['verb'].split('.')[0]
    a = DRAGON_DAOS[aspect]
    gifts = {'Mark': f"{a['types']} — {a['mark']} Apply once per turn on a hit, or on a failed Territory or Decree save, until your next turn starts."}
    movement, aura = a['movement'], a['aura']
    if path == 'Body':
        movement = re.sub(r'(Speed |\+)(\d+) ft', lambda m: f'{m[1]}{int(m[2])*2} ft', movement)
        aura = aura.replace('30-ft', '40-ft')
        rule = 'Wears the Dao. Doubled Speed grants and +10 ft aura included. Add PB damage to other weapon or unarmed hits. Mark lower-Realm melee attackers on hit without triggering Decrees.'
    elif path == 'Qi':
        rule = 'Projects the Dao. Double Aspect and Mythic ranges, not the mile of a World. Active Domain Armaments also project aura, Territory and Decree as one field. Ranged arts and Decrees ignore partial cover and lower-Realm spatial interference.'
    else:
        rule = 'Shares the Dao. Allies and bonded spirits within 60 ft (in Territory from CL 26) share movement, damage choices, hazard immunity and Resistance to these types (Immunity from CL 36). Soul Fragment and bonded spirits within one mile can project the same Territory and Decree.'
    hit = 28 if path == 'Body' else 26
    gifts['Dao Body'] = (f'Once per turn on an attack or technique hit, use at least {hit}d10 primary damage in the Mark types before bonuses, not extra dice. '
                         f'{movement}. Keep better natural speeds and senses. {aura} ' + rule)
    if rank >= 2:
        radius = 240 if path == 'Qi' else 120
        gifts['Dao Territory'] = (f"{a['domain']} · {radius} ft · DC {dc}. Permanent: " + a['territory'].format(radius=radius))
    if rank >= 3:
        gifts['Decree'] = f"{a['trigger']}: {a['punishment']}"
        gifts['Unbroken Sovereign Stand'] = (f'Once per encounter when a lower-Realm source would drop you to 0 HP, stay at 100 HP instead. Enemies within 60 ft take 34d10 in your Mark types, DC {dc} CON save for half.')
    if rank >= 4:
        gifts['Origin'] = a['pierce'] + '. ' + a['inheritance'] + ' Retain normal action and costs of any learned inheritance.'
    if rank == 5:
        gifts['Dao World'] = (f"Manifest or fold away once on your turn for free, up to one mile in combat: {a['world']}. {a['law']} This replaces the Decree damage inside, never adds a second punishment.")
    return dict(aspect=aspect, source=a['source'], floor=f'{floor}d10', cap=cap, mandate=mandate,
                concentrations=5+rank, gifts=gifts)


def _immortal_breath(animal, body, c):
    frame, t = DRAGON_PACK['frame'], DRAGONS[animal]['immortal']
    dc = max(c['dc'], 8 + body['pb'] + mod(body['scores']['CON']))
    dice = c['mythic']['floor'] if 'mythic' in c else '24d10'
    reach = 1200 if c['path'] == 'Qi' and c['cl'] > 20 else 600
    args = dict(range=reach, dice=dice, dc=dc, damage=t['damage'])
    body['traits'] += '\n\n' + frame['immortal'].format(cl=c['cl'], cost=12, pool=c['pool'])
    body['actions'] += '\n\nTrue Breath — ' + t['breath'].format(**args) + ' ' + frame['breach']
    body['reactions'] += '\n\n' + frame['counter'].format(**args)


def _cultivate(body, dao, cl, special_core):
    art = DAOS[dao]
    method = METHODS[art['method']]
    path, ability = method['path'], art['key']
    tier = min(cl, 20) // 5
    rank = sum(cl >= row[0] for row in MYTHIC)
    if rank:
        _, realm, pb, _, _, _ = MYTHIC[rank - 1]
    else:
        realm, pb = REALMS[tier], 2 + (cl - 1) // 4
    # An exceptional wild specimen, then its actual ASIs. Never lower natural scores.
    def train(key):
        trained = max(body['scores'][key], 16)
        for level, cap in ((4, 22), (8, 22), (12, 23), (16, 24), (19, 24),
                           (22, 28), (26, 30), (30, 30), (34, 32), (38, 34)):
            if cl >= level:
                trained = max(trained, min(cap, trained + 2))
        return _grow(body, key, trained)

    # The body that bites is trained with the ability its art is made of.
    if body['attack_key'] and body['attack_key'] != ability:
        train(body['attack_key'])
    change = train(ability)
    _bite(body, cl)
    _apply_pb(body, pb)
    key = mod(body['scores'][ability])
    attack = pb + key
    # The tougher whole track wins; never add animal and cultivator HP or dice.
    die = PATHS[BY_SHORT_NAME[path]]['hit_die']
    later = die // 2 + 1
    con = mod(body['scores']['CON'])
    # It has flesh where a person has arts: half as many dice again with each Realm.
    many = cl + cl * min(tier, 3) // 2
    hp = die + con + (many - 1) * max(1, later + con)
    if hp >= body['hp']:
        body['hp'] = hp
        body['hit_dice'] = f'{many}d{die}' + (f'{many*con:+}' if con else '')
    # Its hide hardens with each Realm it was not born to.
    body['ac'] += max(0, tier - min(match(body), 20) // 5)
    if path == 'Body':
        body['ac'] = max(body['ac'], 10 + attack)
    pool = POOLS[path]
    maximum = cl * key + pb * method['bonus_per_pb'] + 2 * rank
    if rank:
        vitality = 2 * (cl - 20) + 2 * max(0, cl - 30) + 2 * max(0, cl - 39)
        _extra_hp(body, vitality)
        mythic = _mythic(art, rank, path, 8 + attack)
        mythic.update(vitality=vitality, extra_cp=2*rank)
    cost, dice = POWER[art['scale']][tier]
    if rank and art['scale'] in ('strike', 'control', 'area'):
        dice = mythic['floor']
    distance = 2 if rank and path == 'Qi' else 1
    power = dice + (f'+{key}' if art['scale'] == 'guard' or (path == 'Qi' and art['scale'] != 'heal') else '')
    rule = art['rule'].format(attack=f'{attack:+}', dc=8 + attack, power=power,
                              reach=(30, 60, 120, 240, 480)[tier] * distance,
                              cone=(15, 20, 30, 60, 90)[tier] * distance, push=(5, 10, 20, 30, 60)[tier])
    signature = {k: art[k] for k in ('name', 'verb', 'practice', 'rumor', 'sign', 'counter', 'action')}
    signature.update(id=dao, cost=cost, rule=rule)
    result = dict(cl=cl, realm=realm, path=path, pb=pb, key=ability, training=change,
                method=art['method'], method_name=method['name'], pool=pool, maximum=maximum,
                attack=attack, dc=8 + attack, dao=signature,
                features=_path_features(path, cl, key, attack, special_core))
    if rank:
        result['mythic'] = mythic
    return result


def _cultivation_card(c):
    a = c['dao']
    out = [f"## {c['path']} CL {c['cl']} · {c['realm']} · {a['name']} ({a['id']})",
            f"{c['method_name']} · {c['key']} key · {c['maximum']} {c['pool']} · Attack {c['attack']:+} · DC {c['dc']}",
            f"**One Dao · {a['verb']}.** {a['practice']}",
            '**Before you meet it:** ' + a['rumor'], '**Tell:** ' + a['sign'],
            f"**{a['action']} · {a['cost']} {c['pool']}.** {a['rule']}",
            '**Counter:** ' + a['counter'],
            '**Path in play**\n\n' + '\n'.join('- ' + line for line in c['features']),
            'Spending the last point of the pool gives 1 Exhaustion.']
    if 'mythic' in c:
        m = c['mythic']
        out += [f"## Leading Dao · {m['aspect'].replace('_', ' ').title()} · {m['floor']} surge",
                f"+{m['vitality']} HP and +{m['extra_cp']} {c['pool']} included · Ability cap {m['cap']} · Concentration {m['concentrations']} · Mandate {m['mandate']}",
                'Ageless. No mundane sustenance, air or sleep; meditate 2 hours to rest. Shelter chosen allies within 10 ft against exposure. Realm gifts cost no CP or Concentration. Only equal or higher Realm authority can contest them (opposed Cultivation checks; defender wins ties).']
        out.extend(f'**{k}.** {v}' for k, v in m['gifts'].items())
        if c['cl'] >= 26:
            out.append('Exclude allies or fold the field inward outside combat. Entry means first voluntary entry on a turn, never forced movement or a moving boundary. Overlapping centers resolve once. Consequences cannot start a fresh tick, Mark, Decree or counter; apply the original event’s Mark only once.')
    return out



def fold(key, *, seed=None):
    """Return a location card. A random location never consumes the animal's draws."""
    if key == 'random':
        key = random.Random(seed).choice(list(PLANES))
    return dict(id=key, **copy.deepcopy(PLANES[key]))


def apply_plane(sheet, plane, *, seed=None):
    """Set one native origin. Home terrain is not an aura around the animal."""
    result = copy.deepcopy(sheet)
    result['plane'] = fold(plane, seed=seed)
    return result


def _plane_lines(p):
    echo = p['echo']
    return [f"**Law inside the fold · {p['verb']}.** {p['law']}",
            f"**Native echo · {echo['name']} (also works away).** {echo['rule']}",
            '**Counter:** ' + echo['counter']]


def fold_card(p):
    return '\n\n'.join([
        f"# {p['name']} · {p['kind']} ({p['id']})", p['origin'],
        '**At the seam:** ' + p['sign'], '**In:** ' + p['entry'],
        '**Clock:** ' + p['clock'], '**Out:** ' + p['exit'],
        *_plane_lines(p), '**Local custom:** ' + p['custom'], '**On arrival:** ' + p['hook']])


def divinity(aspect, *, seed=None):
    """Resolve one Divine expression, not a learned Way or another wild Dao."""
    if aspect == 'random':
        aspect = random.Random(seed).choice(list(ASPECTS))
    d = dict(id=aspect, **DIVINE['body'], **ASPECTS[aspect])
    d['manifest'] = (f"Action: up to three supernatural strokes, each {d['attack']:+} melee (15 ft) "
                     f"or ranged (240 ft), {d['damage']} {d['damage_type']} on a hit. "
                     "Replace at most one with the Miracle or one natural attack. No Multiattack, "
                     "technique or Weight of years on a divine stroke.")
    d['refusal'] = (f"Reaction: turn one failed save into a success OR prevent up to {d['ward']} damage "
                    "from one hit or effect after defenses. Cannot prevent a cost. Uses the shared Reaction budget.")
    d['presence'] = (f"One mile around the living beast, same plane. Divine effects only: Source CL {d['source_cl']}, "
                     f"DC {d['dc']}. Choose visible targets; a stated remote origin uses its own sight and range. "
                     "Closed seams and intact seals hold. A sustained Miracle defaults to one minute.")
    d['break'] = ("Deliberately fulfill the opening in its presence (Action unless the deed says otherwise). "
                  "For the rest of the scene the Law, Refusal and Miracle are silent. End pending or sustained "
                  "effects, not completed changes. The body and three strokes remain.")
    return d


def apply_divine(sheet, aspect, *, seed=None):
    """A single Divine body. Changing its expression never grants a second body."""
    result = copy.deepcopy(sheet)
    d = divinity(aspect, seed=seed)
    if 'divine' not in result:
        b = result['body']
        # Apply the floor beneath any physical AC bonus, in either fitting order.
        age = result.get('template', {}).get('ac', 0)
        b['ac'] = max(b['ac'], d['ac'] + age)
        b['saves'] = {k: max(value, d['save']) for k, value in b['saves'].items()}
        _extra_hp(b, d['hp'])
        result.setdefault('source_cl', 0)
    result['divine'] = d
    return result


def _divine_lines(d):
    return [f"## Divine {d['aspect']} · {d['title']} ({d['verb']})",
            f"**Divine body:** +{d['hp']} fixed HP, AC at least {d['ac']} before physical template, "
            f"saves at least +{d['save']}. Already included on fitted beasts; no extra Hit Dice.",
            '**Omen:** ' + d['sign'], '**Presence.** ' + d['presence'], '**Law.** ' + d['law'],
            f"**{d['stroke']}.** {d['manifest']}", '**Refusal.** ' + d['refusal'],
            '**Miracle · once per scene in place of one stroke.** ' + d['miracle'],
            '**Opening.** ' + d['opening'], d['break']]


def apply_template(sheet, template):
    """Fit one physical template to a resolved NPC, including a previously saved one."""
    result = copy.deepcopy(sheet)
    body = result['body']
    old = result.get('template', {})
    form = TEMPLATES[template]
    n, die, bonus = re.fullmatch(r'(\d+)d(\d+)([+-]\d+)?', body['hit_dice']).groups()
    n, die = int(n), int(die)
    added = form['hd'] - old.get('hd', 0)
    new = n + added
    con = mod(body['scores']['CON'])
    flat = int(bonus or 0) + added * con
    # Difference of whole averages preserves printed rounding and a Path's fixed HP.
    def average(dice):
        return dice * (die + 1) // 2

    body['hp'] += average(new) - average(n) + added * con
    body['hit_dice'] = f'{new}d{die}' + (f'{flat:+}' if flat else '')
    result.setdefault('source_cl', 0)
    result['hit_dice_available'] = max(0, result.get('hit_dice_available', n) + added)
    body['ac'] += form['ac'] - old.get('ac', 0)

    muscle = max(mod(body['scores'][k]) for k in ('STR', 'DEX', 'CON'))
    attack = body['pb'] + muscle
    impact = form['impact']
    # A carp or silkworm may have no printed attack. All bodies can strike.
    modifier = f'{muscle:+}' if muscle else ''
    slam = f'Body blow (Action): {attack:+} melee, reach 5 ft, 1d{die}{modifier} Bludgeoning.'
    weight = (f'Once on your turn add {impact}d{die} damage of the hit’s type to one natural attack, '
              'unarmed strike or body blow. Never add it to a technique or a Core effect.')
    rule = form['rule'].format(dc=8 + attack, crush=f'{impact * 2}d{die}')
    result['template'] = dict(form, id=template, rule=rule, blow=slam, weight=weight,
                              extra_damage=f'{impact}d{die}',
                              extra_hp=average(new) - average(new - form['hd']) + form['hd'] * con)
    return result


def _template_card(t):
    return [f"## {t['name']} · +{t['hd']} Hit Dice · +{t['extra_hp']} HP · +{t['ac']} AC (included)",
            t['cue'], '**Sign:** ' + t['sign'], t['blow'],
            '**Weight of years.** ' + t['weight'],
            f"**{t['trait']}.** {t['rule']}", '**Counter:** ' + t['answer']]


def great_build(key):
    """A named keeper of a land or a giant of the western forts, on its bestiary frame."""
    return {'animal': GREAT[key]['animal'], 'great': key, 'core': 'base'}


def match(body):
    """The level of a person this body is a match for."""
    return max(1, int(Fraction(body['cr']))) if body['cr'] != '—' else body.get('level', 4 * body['pb'] - 7)


def worth(template):
    """The levels a template adds: what its many hit points are worth, measured in fights against people."""
    return 1 + template['hd'] // 4 if template else 0


def build(animal='random', row=None, column=None, *, core=None, seed=None, name=None, deed=None,
          cl=0, dao=None, template=None, plane=None, divine=None, adult=False, great=None, gun=None, mountain=None, labyrinth=None, divinity=None, lodgers=None):
    """Generate an independent NPC. Wild cultivation is opt-in, never a side effect of a Core.
    gun: the stage of a ridden beast, its Gun drawn; lodgers: these Gun instead, rows as in a keeper's sheet["gun"]."""
    rng = random.Random(seed)
    animal = _body_key(animal)
    dragon = animal == 'dragon' or animal in DRAGONS
    if adult and not dragon:
        raise ValueError('Only dragons have an Adult body. See --list dragons.')
    limit = 40 if dragon else 20
    if not 0 <= cl <= limit or (dao and not cl):
        raise ValueError(f'Use --cl 1 through {limit} for this creature.')
    if animal == 'random':
        animal = rng.choice(DAOS[dao]['animals'] if dao else list(ANIMALS))
    elif animal in FAMILIES:
        choices = [k for k, t in FAMILIES[animal].items() if not dao or dao in t['daos']]
        if not choices:
            raise ValueError(f'No {animal} practice fits. See {animal} --list daos.')
        animal = rng.choice(choices)
    if dragon:
        body = dragon_body(animal, adult=adult)
    elif animal in BODIES:
        body = spirit_body(animal)
    elif animal in ANIMALS:
        body = copy.deepcopy(ANIMALS[animal])
    else:
        raise ValueError('Unknown body. See --list animals, --list spirit_beasts, --list dragons or --list peoples.')
    framed = animal not in ANIMALS
    if framed and not row and core is None:
        core = 'base'
    kind = body['kind'].split(' (')[0]
    tags = ['Beast', 'Swarm'] if kind.startswith('Swarm') else [kind]
    sheet = {'animal': animal, 'body': body, 'creature_types': tags, 'name': name or body['name'],
             'attribution': FAUNA['attribution'], 'adaptation': FAUNA['adaptation']}
    if animal in GUN_WILDS:
        tags.append(body['name'])
    tags.extend(DESERT.get(animal, {}).get('tags', ()))
    if great:
        rule = GREAT[great]
        sheet['great'] = rule
        sheet['name'] = name or rule['name']
        _extra_hp(body, rule['extra_hp'])
        for section in ('bonus_actions', 'reactions', 'sign', 'approach'):
            body.pop(section, None)
        body.update(name=rule['name'], traits=rule.get('traits', ''), actions=rule['attack'])
        if rule['land'] == 'west':
            body.update(size='Gargantuan', speed='45 ft.')
    if animal in PEOPLES:
        t = PEOPLES[animal]
        tags.extend(t.get('tags', ()))
        sheet['sapient'] = True
        sheet['people'] = {k: copy.deepcopy(t[k]) for k in ('family', 'origin', 'source', 'parley', 'nature') if k in t}
    if core == 'base':
        if row or column:
            raise ValueError('A base animal has no Imprint. Omit the row and column.')
    else:
        if row and core and ROWS[row]['core'] != core:
            raise ValueError(f"{row} belongs to the {ROWS[row]['core']} table.")
        if column is None:
            row, column = _pick(body, row, core, rng)
        power = imprint(row, column)
        if power['core'] == 'demonic':
            tags.append('Demon')
            # Chapter 17: a person's Core is not the wild demonic animal overlay.
            if animal not in PEOPLES:
                key = power['score']
                sheet['change'] = _grow(body, key, min(30, body['scores'][key] + 4))
        sheet['name'] = name or f"{body['name']} · {power['name']}"
        origin = power.pop('deed')
        sheet['deed'] = deed or origin
        sheet['imprint'] = power

    if cl:
        options = choices_for(animal)
        if dao and dao not in options:
            raise ValueError(f"{body['name']} practices: {', '.join(options)}.")
        nature = sheet['imprint']['core'] if 'imprint' in sheet else None
        practice = _cultivate(body, dao or rng.choice(options), cl, nature)
        sheet['cultivation'] = practice
        if dragon and cl >= 20:
            _immortal_breath(animal, body, practice)
        if not name:
            sheet['name'] = f"{body['name']} · {practice['dao']['name']}"

    pb = body['pb']
    count, size = map(int, re.match(r'(\d+)d(\d+)', body['hit_dice']).groups())
    if 'imprint' in sheet:
        sheet['core_features'] = core_features(sheet['imprint']['core'], pb, size, body['scores']['CON'])
    if framed:
        sheet['reactions_per_round'] = 2 if cl >= 31 else 1
    if cl or 'imprint' in sheet or framed:
        sheet['hit_dice_available'] = count
        sheet['source_cl'] = cl
        if 'Swarm' in tags:
            sheet['swarm'] = 'One will, one turn. The swarm cannot regain HP or gain Temporary HP.'
    if template:
        sheet = apply_template(sheet, template)
    if plane:
        sheet['plane'] = fold(plane, seed=seed)
    if divine:
        sheet = apply_divine(sheet, divine, seed=seed)
    if labyrinth or divinity:
        from combat.divinity import inhabitant, signs
        record = divinity or inhabitant(seed=seed, **labyrinth)
        sheet["divinity"] = record
        sheet["body"]["sign"] = " ".join(filter(None, (body.get("sign"), signs(record))))
        if record["hollow"]:
            for key in ("imprint", "core_features", "cultivation"):
                sheet.pop(key, None)
            sheet["creature_types"] = [t for t in tags if t not in ("Demon", "Tennin")]
    wild = body.get("gun", {})  # a beast of the Wilds is printed with the Gun it is born to
    if nest := gun or wild.get("stage"):
        from combat.typed_numbers import AUTHORITY_PATH
        from rule_files import rule_json
        data = rule_json(AUTHORITY_PATH)
        index = PATHS[BY_SHORT_NAME["Gun"]]["index"]
        stage = index["stages"][nest]
        level = (cl or match(body)) + stage["levels"]
        if not wild:
            _extra_hp(sheet["body"], stage["hp"] * (cl or sheet.get("hit_dice_available", count)))
        sheet["infestation"] = {"stage": nest, "level": level, "free": stage["free"]}
        if lodgers:
            sheet["gun"] = lodgers
            return sheet
        arts, shelf = data["mechanics"], data["gun"]
        top = min(5, sum(at <= level for at in index["ranks"]))
        kinds = [key for key, row in shelf.items() if max(1, top - 1) <= row["rank"] <= top and arts[key]["effects"] and not row.get("unique") and not row.get("access")]
        born = wild.get("own", [])
        for i in range(stage["count"]):
            families = index["mountains"][(mountain or body["mountain"]).lower()] if (mountain or wild) and rng.randrange(6) else ()
            key = born[i] if i < len(born) else rng.choice([k for k in kinds if shelf[k]["family"] in families] or kinds)
            kinds = [k for k in kinds if k != key]
            sheet.setdefault("gun", []).append({"kind": key, "rank": shelf[key]["rank"], "awake": True, "heart": False, "temper": rng.choice(index["tempers"])})
    return sheet


def mature_dragon(sheet):
    """Rebuild age-dependent rolls from a saved encounter, never draw another identity."""
    animal = sheet['animal']
    if animal not in DRAGONS:
        raise ValueError('Only a dragon can take --adult.')
    if sheet['body'].get('dragon_age') == 'Adult':
        return copy.deepcopy(sheet)
    imprint = sheet.get('imprint', {})
    practice = sheet.get('cultivation', {})
    result = build(animal, imprint.get('row'), imprint.get('column'), adult=True,
                   cl=practice.get('cl', 0), dao=practice.get('dao', {}).get('id'),
                   template=sheet.get('template', {}).get('id'),
                   divine=sheet.get('divine', {}).get('id'))
    automatic = sheet['body']['name']
    if practice or imprint:
        automatic += ' · ' + (practice['dao'] if practice else imprint)['name']
    if sheet['name'] != automatic:
        result['name'] = sheet['name']
    for key in ('deed', 'imprint', 'plane', 'divine'):
        if key in sheet:
            result[key] = copy.deepcopy(sheet[key])
    spent = int(sheet['body']['hit_dice'].split('d')[0]) - sheet['hit_dice_available']
    result['hit_dice_available'] = max(0, result['hit_dice_available'] - spent)
    return result


def card(sheet):
    b = sheet['body']

    def signed(stats):
        return ', '.join(f'{k} {v:+}' for k, v in stats.items())

    cultivated = 'cultivation' in sheet
    anatomy = b.get('dragon_template') or b.get('anatomy')
    base = anatomy or f"Base CR {b['cr']}"
    out = ['# ' + sheet['name'],
           f"{b['size']} {' / '.join(sheet['creature_types'])} · Base {b['name']} · {base} · PB +{b['pb']}"]
    if 'reactions_per_round' in sheet:
        n = sheet['reactions_per_round']
        budget = f"**{n} Reaction{'s' if n > 1 else ''} per round** shared across all features, one per event. Reset at turn start."
        if 'dragon_template' in b:
            budget += ' One Breath recharge (5–6).'
        out.append(budget)
    elif cultivated:
        out.append('One Reaction across all features.')
    if 'people' in sheet:
        person = sheet['people']
        out += [f"**Sapient · negotiate, never Tame.** {person['origin']} · {person['source']}",
                '**At the table.** ' + person['parley']]
        if 'nature' in person:
            n = person['nature']
            out.append(f"**Spirit Nature · {n['name']}.** {', '.join(n['aspects'])} (not grants). Offering: {n['offering']}. Taboo: {n['taboo']}.")
    if 'deed' in sheet:
        out.append(sheet['deed'])
    if 'change' in sheet:
        c = sheet['change']
        out.append(f"**Demonic change:** {c['ability']} {c['before']} → {c['after']}")
    if cultivated:
        c = sheet['cultivation']['training']
        if c['before'] != c['after']:
            out.append(f"**Cultivation:** {c['ability']} {c['before']} → {c['after']}")
    out += [f"**AC** {b['ac']} · **HP** {b['hp']} ({b['hit_dice']}) · **Initiative** {b['initiative']:+} · **Speed** {b['speed']}",
            ' · '.join(f'{k} {v} ({mod(v):+})' for k, v in b['scores'].items()),
            '**Saves:** ' + signed(b['saves']) + (' · **Skills:** ' + signed(b['skills']) if b['skills'] else ''),
            f"{b['senses']} Passive Perception {b['passive']} · Languages: {b['languages']}".strip()]
    for key in ('resistances', 'immunities', 'traits', 'actions', 'bonus_actions', 'reactions'):
        if key in b:
            text = b[key]
            if anatomy and key in ('actions', 'traits', 'bonus_actions', 'reactions'):
                text = re.sub(r'^([^.\n]+\.) ', r'**\1** ', text, flags=re.MULTILINE)
                out.append(f"### {key.replace('_', ' ').title()}\n\n{text}")
            else:
                out.append(f"**{key.replace('_', ' ').title()}:** {text}")
    if 'great' in sheet:
        out.append(sheet['great']['warning'] + '. ' + sheet['great']['rule'])
    if 'gun' in b:
        out.extend([b['sign'], '**How it fights.** ' + b['approach'], '**Take.** ' + b['take'], '**In the village.** ' + b['village']])
    elif 'sign' in b:
        out.extend(['**Sign.** ' + b['sign'], '**Approach.** ' + b['approach']])
    if 'swarm' in sheet:
        out.append(sheet['swarm'])
    if 'divine' in sheet:
        out.extend(_divine_lines(sheet['divine']))
    if 'plane' in sheet:
        home = sheet['plane']
        out.append(f"## Native of {home['name']} · {home['kind']} ({home['id']})")
        out.extend(_plane_lines(home))
    if 'template' in sheet:
        out.extend(_template_card(sheet['template']))
    if cultivated:
        out.extend(_cultivation_card(sheet['cultivation']))
    if 'imprint' in sheet:
        p = sheet['imprint']
        out += [f"## {p['core'].title()} Core · {p['name']} ({p['row']} / {p['column']})",
                f"{p['source']} → {p['destination']} · Source CL {sheet['source_cl']}" + ('' if cultivated else ' · No Path or CP'),
                f"**{p['action']}.** {p['rule']}", *bounds(p)]
        out.extend(f'**{k}.** {v}' for k, v in sheet['core_features'].items())
    if anatomy:
        return '\n\n'.join(out)
    citation = f"SRD 5.2.1 p. {b['page']}" if 'page' in b else f"Tianxia estimate based on {b['model']}"
    return '\n\n'.join(out + ['---', f'Base: {citation}. Reworked statistics and any Core are Tianxia adaptations.',
                              sheet['attribution']])


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        'Examples: wolf | boar point brace | fox word keep | wolf --core base --divine fire | tiger --cl 10 --dao stalk'))
    parser.add_argument('animal', nargs='?', help='body key, quoted name, family (e.g. foxes), spirit_beasts, peoples, jambudvipa, dragon, or random')
    parser.add_argument('row', nargs='?', choices=ROWS, metavar='row', help='incident from --list graph')
    parser.add_argument('column', nargs='?', help='response in that row; omit for a natural fit')
    parser.add_argument('--core', choices=['base', 'demonic', 'tennin'], help='default: demonic for animals, base for other bodies, or infer from row')
    parser.add_argument('--adult', action='store_true', help='generate a full-grown dragon instead of a Young one')
    parser.add_argument('--template', choices=TEMPLATES, metavar='type',
                        type=lambda value: value.lower().replace('_', '-').replace(' ', '-'),
                        help='one optional physical template; see --list templates')
    parser.add_argument('--divine', choices=[*ASPECTS, 'random'], metavar='aspect',
                        type=lambda v: v.lower().replace(' ', '_').replace('-', '_'),
                        help='Divine beast of one Aspect; alone: show its template. See --list divine')
    parser.add_argument('--plane', choices=[*PLANES, 'random'], metavar='fold',
                        help='alone: a demiplane; with an animal or --from: its native origin')
    parser.add_argument('--from', dest='saved', type=Path, metavar='FILE',
                        help='read a saved JSON beast and optionally fit a template, plane or Divine Aspect')
    parser.add_argument('--cl', type=int, default=0, help='CL 1–20 for animals, peoples and Spirit Beasts or 1–40 for dragons; omitted = uninitiated')
    parser.add_argument('--dao', choices=DAOS, metavar='practice', help='one practiced act from ANIMAL --list daos')
    parser.add_argument('--seed', type=int, help='local encounter seed, not a formation roll')
    parser.add_argument('--name', help='individual name')
    parser.add_argument('--deed', help='replace the example origin with an actual deed')
    parser.add_argument('--list', choices=['animals', 'graph', 'daos', 'templates', 'planes', 'divine', *PACKS, 'gun_wilds', 'spirit_beasts', 'peoples', 'jambudvipa', 'dragons'], help='list pack choices')
    parser.add_argument('--json', action='store_true')
    args = vars(parser.parse_args())
    listing = args.pop('list')
    as_json = args.pop('json')
    saved = args.pop('saved')
    if listing in PACKS or listing in ('gun_wilds', 'spirit_beasts', 'peoples', 'jambudvipa'):
        if as_json:
            groups = dict(gun_wilds=GUN_WILDS, spirit_beasts=SPIRIT_PACKS, peoples=PEOPLE_PACKS, jambudvipa=FAMILIES['jambudvipa'])
            print(json.dumps(PACKS.get(listing, groups.get(listing)),
                             ensure_ascii=False, indent=2))
        else:
            for key, t in FAMILIES[listing].items():
                b = spirit_body(key)
                feature = t['mountain'] + ' Mountain' if listing == 'gun_wilds' else t['follow'].split('.')[0]
                print(f"{key} | {t['template']} | AC {b['ac']} · {b['hp']} HP | {feature}")
        return
    if listing == 'dragons':
        if as_json:
            print(json.dumps(DRAGON_PACK, ensure_ascii=False, indent=2))
        else:
            for key, t in DRAGONS.items():
                b = dragon_body(key, adult=args['adult'])
                print(f"{key} | {t['template']} | AC {b['ac']} · {b['hp']} HP | {(t['adult'] if args['adult'] else t)['breath'].split('.')[0]}")
        return
    if listing == 'divine':
        if as_json:
            print(json.dumps(DIVINE, ensure_ascii=False, indent=2))
        else:
            for key, d in ASPECTS.items():
                print(f"{key} | {d['title']} | {d['verb']} | {d['stroke']} ({d['damage_type']})")
        return
    if listing == 'planes':
        if as_json:
            print(json.dumps(PLANES, ensure_ascii=False, indent=2))
        else:
            for key, p in PLANES.items():
                print(f"{key} ({p['kind']}) | {p['name']} | {p['verb']} | {p['echo']['name']}")
        return
    if listing == 'templates':
        if as_json:
            print(json.dumps(TEMPLATES, ensure_ascii=False, indent=2))
        else:
            for key, t in TEMPLATES.items():
                print(f"{key} (+{t['hd']} HD) | {t['trait']} | {t['cue']}")
        return
    if args['animal'] is None:
        if not (saved or listing or args['core'] or args['cl'] or args['dao'] or args['name']
                or args['deed'] or args['template'] or args['adult']):
            if args['divine'] and not args['plane']:
                d = divinity(args['divine'], seed=args['seed'])
                print(json.dumps(d, ensure_ascii=False, indent=2) if as_json else '\n\n'.join(_divine_lines(d)))
                return
            if args['plane'] and not args['divine']:
                site = fold(args['plane'], seed=args['seed'])
                print(json.dumps(site, ensure_ascii=False, indent=2) if as_json else fold_card(site))
                return
        args['animal'] = 'random'
    if listing == 'daos':
        keys = choices_for(args['animal'])
        if not keys:
            parser.error('Unknown body. See --list animals, --list spirit_beasts, --list dragons or --list peoples.')
        if as_json:
            print(json.dumps({k: DAOS[k] for k in keys}, ensure_ascii=False, indent=2))
        else:
            for key in keys:
                art = DAOS[key]
                print(f"{key} ({METHODS[art['method']]['path']}) | {art['name']} | {art['practice']}")
        return
    if listing == 'graph' and as_json:
        print(json.dumps(GRAPH, ensure_ascii=False, indent=2))
        return
    if listing:
        data = list(ANIMALS) if listing == 'animals' else [
            f"{r} ({v['core']}) | {v['cue']} | " + ', '.join(f"{k}: {p['name']}" for k, p in v['cells'].items())
            for r, v in ROWS.items()]
        print(json.dumps(data, ensure_ascii=False, indent=2) if as_json else '\n'.join(data))
        return
    try:
        if saved:
            if args['animal'] != 'random' or any(args[k] for k in ('row', 'core', 'cl', 'dao', 'name', 'deed')):
                parser.error('Use --from with --adult, --template, --plane, --divine or --json, without generation options.')
            sheet = json.loads(saved.read_text(encoding='utf-8'))
            if args['adult']:
                sheet = mature_dragon(sheet)
            if args['template']:
                sheet = apply_template(sheet, args['template'])
            if args['plane']:
                sheet = apply_plane(sheet, args['plane'], seed=args['seed'])
            if args['divine']:
                sheet = apply_divine(sheet, args['divine'], seed=args['seed'])
        else:
            sheet = build(**args)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(sheet, ensure_ascii=False, indent=2) if as_json else card(sheet))


if __name__ == '__main__':
    main()
