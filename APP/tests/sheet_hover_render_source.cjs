// A synthetic action row with a rules card.
// Synthetic replacement for the card fixture introduced in 9facb904ef05afe4b2eecf6cb952f82a20ffa48f.
// Keep presentation checks independent of authority prose/public-export rewrites.
const effects = ['a blue lantern appears;', 'gain a lantern glow;',
  'shed light for 10 feet;',
  'a nearby ally can see the glowing marker.'];
const summary = 'A test lantern glows around the bearer.';
const facts = [['Action', 'Bonus Action'], ['Duration', 'Until the next bell'],
  ['Cost', '7 Resonance']];
const printed = ['Lantern Parade', ...facts.map(([key, value]) => `${key}: ${value}`),
  summary, 'Lantern details:', ...effects].join('\n');
const text = [summary, ...facts.map(([key, value]) => `${key}: ${value}`), ...effects].join('\n');
const player_card = {title: 'Lantern Parade', text, facts,
  html: `<article class="player-card"><h3>Lantern Parade</h3><p>${summary}</p>
    <p class="card-facts">${facts.map(([key, value]) => key === 'Action' ? value : `${key}: ${value}`).join(' · ')}</p>
    <section><h4>Effects</h4><ul>${effects.map(effect => `<li>${effect}</li>`).join('')}</ul></section>
    <details><summary>Rules</summary><pre>${printed}</pre></details></article>`};
const row = {id: 'act:lantern-parade', label: 'Lantern Parade', economy: 'BONUS_ACTION',
  group: 'bonus', combat: {target_kind: 'SELF'}, detail: {cost: '7 Resonance', gm_riders: 3},
  description: text.replace(/\n/g, ' '), hover: {title: 'Lantern Parade', text, player_card}};
module.exports = {row};
