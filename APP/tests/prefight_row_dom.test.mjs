import assert from "node:assert/strict";
import test from "node:test";
import {createPrefightRow, renderPrefightList} from "../static/tabletop/prefight_row.js";

function element(tag) {
  return {tag, children: [], append(...children) { this.children.push(...children); },
    appendChild(child) { this.children.push(child); }};
}
const documentRef = {createElement: element};

test("rendered pre-fight option row titles its printed effect, cost, and duration", () => {
  const {row, tick} = createPrefightRow({name: "Night-Sight Meridian", duration: "1 hour",
    description: "Dim Light does not impose Disadvantage on sight-based Perception checks."}, "1 CP", documentRef);
  assert.equal(row.tag, "label");
  assert.equal(row.className, "tt-prefight-row");
  assert.match(row.title, /Night-Sight Meridian \(1 CP; 1 hour\)/);
  assert.match(row.title, /Dim Light does not impose Disadvantage/);
  assert.equal(tick.tag, "input");
  assert.match(row.children[1].textContent, /1 CP · 1 hour/);
});

test("the list has one fold per ability, also for an ability with one choice, and the heading names what is chosen", () => {
  const meld = (at, name, extra = "") => ({action_id: `action:meld#opt${at}${extra && "+p"}`, name: `Meld: ${name}${extra}`, duration: "1 hour",
    variant: {base_key: `action:meld#opt${at}`, base_label: `Meld: ${name}`, choices: []}});
  const options = [meld(0, "Clearsight"), meld(0, "Clearsight", " + Persistent Meld"), meld(1, "Darkvision, 120 feet (2 CP)"),
    {action_id: "action:night", name: "One With The Night", duration: "10 minutes"}];
  const chosen = new Set(["action:meld#opt0+p"]);
  const list = renderPrefightList(documentRef, options, id => chosen.has(id),
    (option, heading) => createPrefightRow(option, "2 Stamina", documentRef, heading).row);
  const text = fold => [fold.children[0].textContent, ...fold.children[1].children.map(row => row.children[1].textContent)];
  assert.deepEqual(list.nodes.map(text), [
    ["Meld · Clearsight + Persistent Meld", "Clearsight · 2 Stamina · 1 hour", "Clearsight + Persistent Meld · 2 Stamina · 1 hour",
      "Darkvision, 120 feet · 2 Stamina · 1 hour"],
    ["One With The Night", "2 Stamina · 10 minutes"]]);
  chosen.add("action:night");
  list.refresh();
  assert.equal(list.nodes[1].children[0].textContent, "One With The Night · chosen");
});
