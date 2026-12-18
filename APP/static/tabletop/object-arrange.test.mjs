// SOL201 (owner 2026-10-08): several objects sharing one 5-foot square, laid out naturally and identically everywhere.
import test from 'node:test';
import assert from 'node:assert/strict';
import {arrangeObjects, arrangeSquare, FOOTPRINT_FILL, layoutTokenFields, nudgeFor, SQUARE_CAPACITY, squareRoom} from './object-arrange.js?v=sol201';
import {tableObjectTokens} from './object-presentation.js?v=rel6-2';

// Every mix of tiny and small objects that fits one square, two to four of them.
const MIXES = [["tiny", "tiny"], ["tiny", "small"], ["small", "small"], ["tiny", "tiny", "tiny"], ["small", "tiny", "tiny"],
  ["tiny", "tiny", "tiny", "tiny"]];

test('every mix that fits is within the square budget, and nothing bigger shares', () => {
  for (const mix of MIXES) assert.ok(mix.reduce((sum, size) => sum + FOOTPRINT_FILL[size], 0) <= SQUARE_CAPACITY, mix.join("+"));
  assert.ok(FOOTPRINT_FILL.medium + FOOTPRINT_FILL.tiny > SQUARE_CAPACITY);
});

test('the layout is deterministic: same map and square, same layout; it depends on the seed', () => {
  const items = [{id: 1, footprint: "small"}, {id: 2, footprint: "tiny"}, {id: 3, footprint: "tiny"}];
  const a = arrangeSquare(items, "temple|4,5"), b = arrangeSquare([...items].reverse(), "temple|4,5");
  assert.deepEqual([...a.entries()].sort(), [...b.entries()].sort(), "input order must not matter");
  const others = Array.from({length: 12}, (_, i) => JSON.stringify([...arrangeSquare(items, `temple|${i},9`).entries()]));
  assert.ok(new Set(others).size > 1, "different squares get different jitter");
  // The table's ids ("object:map.7") order a square exactly like the editor's (7).
  const table = arrangeSquare(items.map(row => ({...row, id: `object:map.${row.id}`})), "temple|4,5");
  for (const [id, layout] of a) assert.deepEqual(table.get(`object:map.${id}`), layout);
});

test('shared objects never overlap and always stay inside their square, over many seeds', () => {
  for (const mix of MIXES) {
    for (let seed = 0; seed < 300; seed += 1) {
      const items = mix.map((footprint, index) => ({id: index + 1, footprint}));
      const layout = [...arrangeSquare(items, `m${seed}|${seed % 7},${seed % 11}`).values()];
      for (const row of layout) {
        assert.ok(row.shared && row.scale < 1);
        assert.ok(row.cx - row.radius >= -1e-9 && row.cx + row.radius <= 1 + 1e-9, `${mix} seed ${seed} x`);
        assert.ok(row.cy - row.radius >= -1e-9 && row.cy + row.radius <= 1 + 1e-9, `${mix} seed ${seed} y`);
        assert.ok(Math.abs(row.turn) <= 11);
      }
      for (let i = 0; i < layout.length; i += 1) for (let j = i + 1; j < layout.length; j += 1) {
        const gap = Math.hypot(layout[i].cx - layout[j].cx, layout[i].cy - layout[j].cy) - layout[i].radius - layout[j].radius;
        assert.ok(gap >= -1e-6, `${mix} seed ${seed}: items ${i} and ${j} overlap by ${-gap}`);
      }
    }
  }
});

test('the larger item stands toward the back (north) of a shared square', () => {
  for (let seed = 0; seed < 50; seed += 1) {
    const layout = arrangeSquare([{id: 1, footprint: "tiny"}, {id: 2, footprint: "tiny"}, {id: 3, footprint: "small"}], `s${seed}|1,1`);
    assert.ok(layout.get(3).cy < layout.get(1).cy && layout.get(3).cy < layout.get(2).cy);
  }
});

test('a lone object is drawn exactly as before: no offset, no scale, its own rotation', () => {
  const [tokenA] = tableObjectTokens([{id: "object:map.1", x: 2, y: 3, kind: "crate", rotation: 90, hp: 10, max_hp: 10}], new Set(), [], null, 10, "m");
  assert.equal(tokenA.scale, undefined);
  assert.equal(tokenA.offsetX, undefined);
  assert.equal(tokenA.rotation, 90);
  assert.deepEqual(layoutTokenFields(arrangeSquare([{id: 1, footprint: "small"}], "x").get(1)), {});
});

test('shared tokens get a scale, offsets inside the square, and their own rotation plus a small turn', () => {
  const objects = [{id: "object:map.1", x: 2, y: 3, kind: "crate", rotation: 90, footprint: "small", hp: 10, max_hp: 10},
                   {id: "object:map.2", x: 2, y: 3, kind: "barrel", footprint: "small", hp: 4, max_hp: 4}];
  const tokens = tableObjectTokens(objects, new Set(), [], null, 10, "cellar");
  const layouts = arrangeObjects(objects, "cellar");
  for (const token of tokens) {
    assert.ok(token.scale > 0.4 && token.scale < 1);
    // The token box may be larger than the drawing (its art has margins); the drawing's centre stays in the square.
    const layout = layouts.get(token.id);
    assert.ok(Math.abs(token.offsetX + token.scale / 2 - layout.cx) < 1e-9 && layout.cx > 0 && layout.cx < 1);
    assert.equal(token.x, 2);
  }
  assert.equal(tokens[0].rotation, (90 + layouts.get("object:map.1").turn + 360) % 360);
});

test('a nudge moves one object within its square, is clamped there, and round-trips through nudgeFor', () => {
  const items = [{id: 1, footprint: "small"}, {id: 2, footprint: "small"}];
  const base = arrangeSquare(items, "m|0,0").get(1);
  const nudged = arrangeSquare([{...items[0], nudge: [5, -4]}, items[1]], "m|0,0").get(1);
  // It goes all the way to the nudged spot unless that would touch its neighbour; then it stops against it.
  const target = [Math.min(1 - base.radius, base.cx + 0.05), Math.max(base.radius, base.cy - 0.04)];
  const other = arrangeSquare([{...items[0], nudge: [5, -4]}, items[1]], "m|0,0").get(2);
  const reached = Math.abs(nudged.cx - target[0]) < 1e-9 && Math.abs(nudged.cy - target[1]) < 1e-9;
  const touching = Math.abs(Math.hypot(nudged.cx - other.cx, nudged.cy - other.cy) - nudged.radius - other.radius) < 1e-4;
  assert.ok(reached || touching);
  assert.ok(Math.hypot(nudged.cx - base.cx, nudged.cy - base.cy) > 0 || touching);
  const far = arrangeSquare([{...items[0], nudge: [400, 400]}, items[1]], "m|0,0").get(1);
  assert.ok(far.cx + far.radius <= 1 + 1e-9 && far.cy + far.radius <= 1 + 1e-9, "never pushed out of its square");
  // Dropping the object 6 hundredths right of where it stands adds 6 to its nudge.
  assert.deepEqual(nudgeFor({x: 3 + base.cx + 0.06, y: 7 + base.cy}, [3, 7], base, [0, 0]), [6, 0]);
  assert.deepEqual(nudgeFor({x: 3 + nudged.cx, y: 7 + nudged.cy}, [3, 7], nudged, [5, -4]), [5, -4]);
});

test('a packed square refuses another object and says why in plain words', () => {
  const presets = {presets: {crate: {size: "small"}, barrel: {size: "medium", footprint: "small"}, meditation_cushion: {size: "tiny"},
                   statue: {size: "medium"}}};
  const names = {crate: "Crate", barrel: "Barrel", meditation_cushion: "Meditation cushion", statue: "Stone statue"};
  const crate = {kind: "crate"}, barrel = {kind: "barrel"};
  assert.deepEqual(squareRoom([crate], barrel, presets, names), {ok: true});
  const full = squareRoom([crate, barrel], {kind: "meditation_cushion"}, presets, names);
  assert.equal(full.ok, false);
  assert.match(full.reason, /^No room: the crate and barrel already take up this 5-foot square/);
  assert.match(full.reason, /2 small ones/);
  assert.equal(squareRoom([{kind: "meditation_cushion"}], {kind: "statue"}, presets, names).ok, false);
  assert.match(squareRoom([{kind: "door", mount_axis: "h"}], crate, presets, names).reason, /door, gate or window fills its opening/);
});

test('saved nudges never make two objects overlap, whatever was dragged where', () => {
  const mixes = [["tiny", "tiny"], ["small", "small"], ["small", "tiny", "tiny"], ["tiny", "tiny", "tiny", "tiny"]];
  for (const mix of mixes) for (let seed = 0; seed < 200; seed += 1) {
    // Every object dragged hard toward the centre (the case that used to stack two cushions).
    const items = mix.map((footprint, index) => ({id: index + 1, footprint, nudge: [((seed * 7 + index * 13) % 81) - 40, ((seed * 11 + index * 5) % 81) - 40]}));
    const layout = [...arrangeSquare(items, `n${seed}|1,2`).values()];
    for (const row of layout) assert.ok(row.cx - row.radius >= -1e-9 && row.cx + row.radius <= 1 + 1e-9 && row.cy - row.radius >= -1e-9 && row.cy + row.radius <= 1 + 1e-9);
    for (let i = 0; i < layout.length; i += 1) for (let j = i + 1; j < layout.length; j += 1) {
      const gap = Math.hypot(layout[i].cx - layout[j].cx, layout[i].cy - layout[j].cy) - layout[i].radius - layout[j].radius;
      assert.ok(gap >= -1e-6, `${mix} seed ${seed}: nudged items ${i} and ${j} overlap by ${-gap}`);
    }
  }
  // Two cushions both pushed onto the square's centre: the second stops against the first.
  const both = arrangeSquare([{id: 1, footprint: "tiny", nudge: [40, 40]}, {id: 2, footprint: "tiny", nudge: [-40, -40]}], "m|3,3");
  const [a, b] = [both.get(1), both.get(2)];
  assert.ok(Math.hypot(a.cx - b.cx, a.cy - b.cy) >= a.radius + b.radius - 1e-6);
});
