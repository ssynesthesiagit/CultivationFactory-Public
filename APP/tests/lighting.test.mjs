import test from "node:test";
import assert from "node:assert/strict";
import {installDOM} from "./objects_dom_stub.mjs";
import {darkStretches, decodeLightCells} from "../static/tabletop/light_layer.js";
import {createBoard} from "../static/tabletop/board.js";

installDOM("<body></body>");

function fighter(x, y, light) {
  return {id: "a", x, y, name: "Test Fighter", hp: 10, maxHp: 10, object: false, kind: null, image: "", label: "",
    light, hidden: false, current: false, selected: false, targetable: false, down: false, unseen: false,
    yours: true, item: false, conditions: [], color: "#ffffff", size: 1, height: 1, scale: 1, badge: ""};
}

const context = (fills, stops = []) => ({clearRect(){}, fillRect(...args){fills.push([this.fillStyle, args]);},
  createRadialGradient(){return {addColorStop:(at,color)=>stops.push([at,color])};},
  save(){}, beginPath(){}, rect(){}, clip(){}, restore(){},
  set globalCompositeOperation(_) {}, set globalAlpha(_) {}, set filter(_) {}});

test("decodes the server's two-bit row-major light field", () => {
  assert.deepEqual([...decodeLightCells(btoa(String.fromCharCode(0b00111001)), 4)], [1, 2, 3, 0]);
});

test("dark squares in a viewer's sight line stay covered unless the viewer sees into them", () => {
  const cells = btoa(String.fromCharCode(0b01000000, 0));  // two rows of four: only the last square of the first row is lit
  const seen = Uint8Array.from([1, 0, 0, 1, 0, 0, 0, 0]);  // the viewer's own square and the lit one
  assert.deepEqual(darkStretches({cells}, seen, 4, 2).map(row => [...row]),
    [[[1, 0], [3, 0], [3, 1], [1, 1]], [[0, 1], [4, 1], [4, 2], [0, 2]]]);
  assert.deepEqual(darkStretches(undefined, seen, 4, 2), []);
});

test("legal area aims and hover cells are UI above crowns, roofs, fog and clouds", () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const board = createBoard(host);
  board.setMap({width: 8, height: 6, background: {style: "plain"},
    walls: [], trees: [], cells: {blocked: [], sight: []}});
  board.setHighlights({areas: [{x: 2, y: 3}, {x: 4, y: 3}],
    areaCells: [{x: 2, y: 3}, {x: 3, y: 3}], moves: [{x: 1, y: 1}]});
  const centers = host.querySelectorAll(".tt-mark-center");
  assert.equal(centers.length, 2);
  assert.ok(centers.every(mark => !/NaN|undefined/.test(mark.getAttribute("d"))));
  const siblings = board.element.children;
  const aiming = centers[0].parentNode;
  assert.ok(siblings.indexOf(aiming) > siblings.indexOf(host.querySelectorAll(".tt-scene").at(-1)), "aiming must remain legible above crowns, roofs and fog");
  assert.ok(siblings.indexOf(aiming) < siblings.indexOf(host.querySelector(".tt-fx")));
  // Movement retains its existing ground/roof bands; only targeting overlays
  // belong above the atmosphere, not ground scenery or unseen creatures.
  assert.notEqual(host.querySelector(".tt-mark-move").parentNode, aiming);
  board.setHighlights({});
  assert.equal(host.querySelectorAll(".tt-mark-center").length, 0);
});
