import test from "node:test";
import assert from "node:assert/strict";
import { markActive } from "./active.js";

test("Active tag follows the server flag and does not duplicate", () => {
  let tag = null;
  const classes = new Set();
  const element = {
    classList: { toggle: (key, value) => value ? classes.add(key) : classes.delete(key) },
    querySelector: selector => selector === ".choice-active-tag" ? tag : null,
    ownerDocument: { createElement: () => ({ remove() { tag = null; } }) },
    appendChild: child => { tag = child; },
  };
  markActive(element, true);
  assert.equal(tag.textContent, "Active");
  assert.ok(classes.has("is-choice-active"));
  const original = tag;
  markActive(element, true);
  assert.equal(tag, original);
  markActive(element, false);
  assert.equal(tag, null);
  assert.ok(!classes.has("is-choice-active"));
  markActive(element, undefined);
  assert.equal(tag, null);
  markActive(element, "false");
  assert.equal(tag, null);
});
