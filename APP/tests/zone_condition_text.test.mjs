// node --test APP/tests/zone_condition_text.test.mjs
// The area reader must describe a condition, never show its internal key (AUDIT6 finding 1/2), say
// every effect the engine applies, and say it the same way the sheet's own condition hover does;
// the sheet's one unreachable "paying pool" toast must name a control a player can find (finding 3).
import test from 'node:test';
import assert from 'node:assert/strict';
import {zoneTooltip, zoneLook, effectText} from '../static/tabletop/zones.js';
import {CONDITIONS} from '../static/tabletop/zone-text.js';
import {playerError} from '../static/tabletop/error-text.js';

// Every condition key measured to reach the zone reader from the typed authority
// (authority/typed_mechanics/reviewed_final.d + combat/rules at 65cf60c9).
const ZONE_KEYS = ['blinded', 'bound', 'burning', 'flustered', 'frightened', 'no_bonus_actions', 'no_dash',
  'poisoned', 'prone', 'reaction_denied', 'restrained', 'sickened', 'silenced', 'smothered'];

// The three keys the old code rendered as bare fragments ("no bonus actions", "no dash", "reaction denied").
const FRAGMENT_KEYS = ['no_bonus_actions', 'no_dash', 'reaction_denied'];

// A zone whose trigger fails the save into these conditions, so the text is checked where a
// player reads it: the tooltip the table paints.
const tipFor = conditions => {
  const zone = {zone_id: 'zone:typed:actor:factory.x:9', owner_id: 'a', active: true, affected_cells: [{x: 1, y: 1}],
    trigger_profile: {kind: 'TYPED', name: 'Ashfall', visual: {material: 'ash'},
      triggers: [{name: 'Rending Field', on: ['enter'], who: 'hostile',
        effects: [{type: 'save', ability: 'dex', on_fail: conditions.map(condition => ({type: 'condition', condition}))}]}]}};
  const line = zoneTooltip(zone, zoneLook(zone), {round: 1, foe: true}).lines.find(text => text.startsWith('Rending Field:'));
  assert.ok(line, 'no trigger line in the tooltip');
  return line;
};

test('an area description says what each condition does, never the internal key', () => {
  for (const key of [...ZONE_KEYS, ...FRAGMENT_KEYS]) {
    const text = effectText([{type: 'condition', condition: key}]);
    assert.ok(text.length > 10, `${key} must read as a sentence, got ${JSON.stringify(text)}`);
    assert.ok(!text.includes('_'), `${key} leaked an internal key: ${text}`);
    assert.ok(!/^[a-z]+(?: [a-z]+)*$/.test(text), `${key} rendered as a bare fragment: ${text}`);
    assert.notEqual(text, key, `${key} rendered as its own key`);
  }
});

test('the three keys that used to leak as fragments now say what they deny', () => {
  assert.equal(effectText([{type: 'condition', condition: 'no_dash'}]), 'It can\'t benefit from the Dash action.');
  assert.equal(effectText([{type: 'condition', condition: 'no_bonus_actions'}]), 'It can\'t take Bonus Actions.');
  assert.match(effectText([{type: 'condition', condition: 'reaction_denied'}]), /take Reactions/);
});

test('a condition without a printed entry shows its name', () => {
  const text = effectText([{type: 'condition', condition: 'some_future_condition_key'}]);
  assert.equal(text, 'Some Future Condition Key');
  // A namespaced id resolves by its condition, as the sheet's own pill does.
  assert.equal(effectText([{type: 'condition', condition: 'condition:typed.no_dash'}]), 'It can\'t benefit from the Dash action.');
});

test('the zone tooltip a player hovers shows the plain reading, at the level the bug showed', () => {
  const line = tipFor(['prone', 'no_dash']);
  assert.ok(line.includes('Standing up costs movement equal to half its Speed'), line);
  assert.ok(line.includes('benefit from the Dash action'), line);
  assert.ok(!line.includes('_'), line);
});

test('the conditions that decide an attack say what the engine applies (MMX9r finding 1)', () => {
  // typed_conditions.json gives each of these an attack-roll mode the old text left out.
  const attack = {
    frightened: ['While the source of its fear is within its line of sight', 'Disadvantage on attack rolls and ability checks'],
    prone: ['attack rolls have Disadvantage', 'Advantage from within 5 feet and Disadvantage from farther away',
      'Standing up costs movement equal to half its Speed'],
    restrained: ['Speed becomes 0', 'attack rolls have Disadvantage', 'attack rolls against it have Advantage',
      'Disadvantage on Dexterity saving throws'],
    poisoned: ['Disadvantage on attack rolls and ability checks'],
    blinded: ['attack rolls against it have Advantage'],
  };
  for (const [condition, effects] of Object.entries(attack)) {
    const line = tipFor([condition]);
    for (const effect of effects) assert.ok(line.includes(effect), `${condition} hides "${effect}": ${line}`);
  }
});

test('Stunned says what the rules do, not what they do not do (MMX9r finding 2)', () => {
  // combat/rules/typed_conditions.json: Stunned auto-fails Strength and Dexterity saves only and
  // never sets Speed to 0; condition_text.READING says its Speed is unchanged.
  const stunned = tipFor(['stunned']);
  assert.ok(stunned.includes('automatically fails Strength and Dexterity saving throws'), stunned);
  assert.ok(!stunned.includes('Speed is unchanged'), stunned);
  assert.ok(!/Speed is 0/.test(stunned), `Stunned must not claim Speed 0: ${stunned}`);
  assert.ok(!/automatically fails saves\b/.test(stunned), `Stunned must not say it fails every save: ${stunned}`);
});

test('a lasting area never explains a condition with a code name or a workshop note', () => {
  // The reader is generated from combat/condition_text.py, so a file path or a lane in that
  // module would reach every player who hovers a zone.
  for (const [key, sentences] of Object.entries(CONDITIONS)) {
    const text = Array.isArray(sentences) ? sentences.join(' ') : sentences;
    assert.ok(!/combat\/|tools\/|\.py\b|gate[1-9]|reviewed_final|typed_[a-z]/.test(text), `${key} leaks a workshop note: ${text}`);
  }
});

test('a condition with its own entry in the Bible shows that entry', () => {
  const printed = {
    bleeding: 'Ongoing damage taken at the start of the target\'s turn',
    bound: 'cannot willingly move past a Tether\'s maximum length',
    hollowed: 'Cannot gain Temporary HP.',
    kindled: 'took Fire damage since the start of your last turn.',
  };
  for (const [key, words] of Object.entries(printed)) {
    assert.ok(CONDITIONS[key].join(' ').includes(words), `${key}: ${CONDITIONS[key].join(' ')}`);
  }
});

test('standard conditions with engine rules say what the table applies', () => {
  assert.match(tipFor(['paralyzed']), /critical hit/);
  assert.ok(tipFor(['unconscious']).includes('every effect of Paralyzed'));
  assert.ok(tipFor(['petrified']).includes('half damage'));
});

test('the paying-pool toast names the sheet control and defines the pools', () => {
  const text = playerError({code: 'POWERING_INVALID_POOL', status: 400});
  assert.ok(!/paying pool/i.test(text), `"paying pool" is undefined on this path: ${text}`);
  assert.ok(text.includes('Which pool pays'), `the toast must name the control the player finds: ${text}`);
  for (const pool of ['Stamina', 'Qi', 'Resonance']) {
    assert.ok(text.includes(pool), `the toast must say which pools exist: ${text}`);
  }
  assert.ok(text.includes('save again'), `the toast must say what to do next: ${text}`);
});
