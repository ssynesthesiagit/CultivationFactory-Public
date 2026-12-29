import test from "node:test";
import assert from "node:assert/strict";
import {strikes} from "./strikes.js";

test("a counter and successive blows keep their own weapon and colour", () => {
  const row = (event_type, actor_id, damage_type) => ({event_type, actor_id, target_ids: [actor_id === "a" ? "b" : "a"],
    raw: {transaction_id: 1, payload: {damage_type, hp_damage: 5}}});
  const events = [row("ATTACK_ROLLED", "a"), row("REACTION_RESOLVED", "b"), row("DAMAGE_COMMITTED", "b", "FIRE"),
    row("DAMAGE_COMMITTED", "a", "BLUDGEONING"), row("ATTACK_ROLLED", "a"), row("DAMAGE_COMMITTED", "a", "PIERCING")];
  const pictures = events.flatMap(strikes(events, id => ({x: id === "a" ? 0 : 1, y: 0, size: 1})));
  assert.deepEqual(pictures.map(p => p.kind), ["blast", "guard", "hit", "hit", "bolt", "hit"]);
  assert.equal(pictures[1].to.x, 1);
  assert.notEqual(pictures[0].tint, pictures[2].tint);
});
