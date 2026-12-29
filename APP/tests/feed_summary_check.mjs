// The shipped Combat log renderer (tabletop.js feedClass .. appendTableLine) on a small DOM stand-in; no browser.
// renderLog() calls appendFeed once per increment, exactly as the table receives `events?after=N`, and returns each
// entry as the player reads it. Run directly (tests/test_feed_summary.py), it reads
// {increments: [[row, ...], ...], detail: false, open: false, grouped: false} on stdin and prints the entries as JSON.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {pathToFileURL} from 'node:url';
import {foldSummary, mapObjectFeed, summaryPieces, visibleParts} from '../static/tabletop/feed-presentation.js';
import {rollModeHover, rollModeLabel} from '../static/tabletop/roll_mode_display.js';

const node = () => ({
  children: [], className: '', dataset: {}, style: {}, title: '', textContent: '', hidden: false,
  addEventListener() {}, appendChild(child) { this.children.push(child); return child; },
  replaceChildren(...kids) { this.children = kids; this.textContent = ''; },
  prepend(...kids) { this.children.unshift(...kids); },
  get lastElementChild() { return this.children.at(-1) || null; },
});
const document = {createElement: node, createTextNode: text => ({textContent: String(text), children: []})};
const LINES = 'tt-feed-lines';
const text = item => (item.children || []).filter(kid => kid.className !== LINES).map(text).join('') + (item.textContent || '');
const source = readFileSync(new URL('../static/tabletop/tabletop.js', import.meta.url), 'utf8');
const start = source.indexOf('function feedClass(row)');
const code = source.slice(start, source.indexOf('\nfunction appendTableLine', start));

export function renderLog(increments, {detail = false, open = false, grouped = false} = {}) {
  if (grouped) increments = increments.map(rows => mapObjectFeed(rows));
  globalThis.document = document;  // rollModeLabel builds its label in its own module scope
  const feed = node();
  const {appendFeed, renderSummaryEntry} = new Function('$', 'document', 'settleFeed', 'mapObjectFeed', 'foldSummary',
    'summaryPieces', 'visibleParts', 'rollModeHover', 'rollModeLabel', code + '; return {appendFeed, renderSummaryEntry};')(
    id => id === '#ttFeed' ? feed : {checked: detail}, document, () => {}, mapObjectFeed, foldSummary, summaryPieces, visibleParts,
    rollModeHover, rollModeLabel);
  const original = JSON.stringify(increments);
  for (const rows of increments) appendFeed(rows);
  if (JSON.stringify(increments) !== original) throw new Error('the log changed the rows it was given');
  return feed.children.map(item => {
    const entry = item.summaryEntry;
    if (open && entry && entry.kind !== 'turn') {
      entry.open = true;
      renderSummaryEntry(entry);
    }
    const lines = item.children.find(kid => kid.className === LINES);
    return {text: text(item).trim(), hidden: item.hidden, className: item.className, title: item.title,
      type: item.dataset.type, sequences: entry ? entry.rows.map(row => row.event_sequence) : [],
      lines: lines ? lines.children.map(line => text(line).trim()) : []};
  });
}

if (import.meta.url === pathToFileURL(process.argv[1] || '').href) {
  if (process.env.NODE_TEST_CONTEXT) {
    test('a private reading appears in the summary only for its audience', () => {
      const row = {summary: '80% HP', brief: {kind: 'quiet'}, raw: {payload: {log: '80% HP', audience_actor_ids: ['reader']}}};
      const [entry] = foldSummary(null, [row]);
      assert.equal(visibleParts(entry, ids => ids.includes('reader'))[0].text, row.summary);
      assert.deepEqual(visibleParts(entry, ids => ids.includes('other')), []);
    });
    test('headline and outcomes occupy separate lines without losing the original roll or damage row', () => {
      const head = {actor: 'Bram Holt', targets: 'Aster Vale', ability: 'Test Strike'};
      const attack = {event_type: 'ATTACK_ROLLED'};
      const damage = {event_type: 'DAMAGE_COMMITTED'};
      const entry = {kind: 'action', parts: [
        {head}, {text: 'Hit.', row: attack}, {text: '6 slashing damage.', row: damage},
      ]};
      const pieces = summaryPieces(entry);
      assert.deepEqual(pieces, [
        {text: 'Bram Holt → Aster Vale: '}, {text: 'Test Strike', strong: true}, {text: '.'},
        {text: '\n'}, {text: 'Hit.', row: attack},
        {text: '\n'}, {text: '6 slashing damage.', row: damage},
      ]);
      assert.equal(pieces[4].row, attack);
      assert.equal(pieces[6].row, damage);
    });
  } else {
    const {increments, detail, open, grouped} = JSON.parse(readFileSync(0, 'utf8'));
    console.log(JSON.stringify(renderLog(increments, {detail, open, grouped})));
  }
}
