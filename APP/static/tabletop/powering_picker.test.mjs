// node --test APP/static/tabletop/powering_picker.test.mjs
//
// POOLPICK regression (owner 2026-09-25, Q19): clicking each "Which pool pays" dropdown used to
// reload the whole sheet per change, blocking the next. The fix lives in powering_picker.js: an
// optimistic, debounced, in-order batched save with rollback on rejection. These tests pin that
// contract with a fake clock and a manually-controlled `post`, so no network or real timers run.

import test from "node:test";
import assert from "node:assert/strict";
import { PoweringPicker, POWERING_DEBOUNCE_MS } from "./powering_picker.js";

function fakeClock() {
  let now = 0;
  let nextId = 1;
  const jobs = new Map();
  return {
    setTimeout(fn, ms) { const id = nextId++; jobs.set(id, { fn, at: now + (ms || 0) }); return id; },
    clearTimeout(id) { jobs.delete(id); },
    advance(ms) {
      now += ms;
      for (const [id, job] of [...jobs]) { if (job.at <= now) { jobs.delete(id); job.fn(); } }
    },
    get pending() { return jobs.size; },
  };
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

// Drain the microtask queue so a `.then/.catch` handler scheduled by `post` runs before the next assert.
const tick = async () => { await Promise.resolve(); await Promise.resolve(); };

const baseChoices = { "act:lotus": "Qi", "act:empty": "Qi", "act:hunger": "Stamina" };

test("a change is applied optimistically before the save resolves", () => {
  const post = deferred();
  const calls = [];
  const picker = new PoweringPicker({
    choices: { ...baseChoices },
    post: (p) => { calls.push(p); return post.promise; },
    clock: fakeClock(),
  });
  const changed = picker.set("act:lotus", "Stamina");

  // The local model moves to the new pool straight away -- no awaiting the server.
  assert.equal(changed, true, "set reports the value changed");
  assert.equal(picker.choices["act:lotus"], "Stamina", "the optimistic choice is visible immediately");
  assert.deepEqual(picker.pending, { "act:lotus": "Stamina" }, "the edit is queued for save");
  assert.equal(calls.length, 0, "no request has fired yet");
});

test("setting the same value is a no-op: no pending edit, no save", () => {
  const calls = [];
  const clock = fakeClock();
  const picker = new PoweringPicker({
    choices: { ...baseChoices }, post: (p) => { calls.push(p); return Promise.resolve({}); }, clock,
  });
  const changed = picker.set("act:lotus", "Qi"); // already Qi
  assert.equal(changed, false);
  assert.equal(calls.length, 0);
  assert.equal(clock.pending, 0);
});

test("several quick changes coalesce into one batched request, in entry order", async () => {
  const calls = [];
  const clock = fakeClock();
  const picker = new PoweringPicker({
    choices: { ...baseChoices }, post: (p) => { calls.push(p); return Promise.resolve({}); }, clock,
  });
  picker.set("act:lotus", "Stamina");   // Qi -> Stamina
  picker.set("act:hunger", "Qi");       // Stamina -> Qi
  picker.set("act:empty", "Stamina");   // Qi -> Stamina

  assert.equal(calls.length, 0, "nothing has gone out yet");
  assert.equal(clock.pending, 1, "one debounce timer is armed");

  clock.advance(POWERING_DEBOUNCE_MS + 1);

  // One request, carrying every choice in its final, coalesced state.
  assert.equal(calls.length, 1, "one batched request for the whole burst");
  assert.deepEqual(calls[0], { "act:lotus": "Stamina", "act:empty": "Stamina", "act:hunger": "Qi" });
  assert.equal(Object.keys(picker.pending).length, 0);
  await tick();
  assert.equal(picker.inFlight, false);
});

test("a change made while a save is in flight is sent on the next in-order request", async () => {
  const first = deferred();
  const second = deferred();
  const calls = [];
  let which = 0;
  const post = (p) => { calls.push(p); which += 1; return which === 1 ? first.promise : second.promise; };
  const clock = fakeClock();
  const picker = new PoweringPicker({ choices: { ...baseChoices }, post, clock });

  picker.set("act:lotus", "Stamina");          // optimistic
  clock.advance(POWERING_DEBOUNCE_MS + 1);     // fires the batched request
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0], { "act:lotus": "Stamina", "act:empty": "Qi", "act:hunger": "Stamina" });
  assert.equal(picker.inFlight, true);

  // While the first request is in flight, a new change is queued (not sent yet).
  picker.set("act:hunger", "Qi");
  clock.advance(POWERING_DEBOUNCE_MS + 1);     // the debounce timer fires, but inFlight blocks a send
  assert.equal(calls.length, 1, "no second request until the first resolves");
  assert.deepEqual(picker.pending, { "act:hunger": "Qi" });

  // When the first request resolves, the queued change is sent next -- in order.
  first.resolve({});
  await tick();
  assert.equal(calls.length, 2, "queued changes go out on the next request");
  assert.deepEqual(calls[1], { "act:lotus": "Stamina", "act:empty": "Qi", "act:hunger": "Qi" });
  assert.deepEqual(picker.choices, { "act:lotus": "Stamina", "act:empty": "Qi", "act:hunger": "Qi" });

  second.resolve({});
  await tick();
  assert.equal(picker.inFlight, false);
});

test("set all at once is optimistic, batched and coalesced", () => {
  const calls = [];
  const clock = fakeClock();
  const picker = new PoweringPicker({
    choices: { ...baseChoices }, post: (p) => { calls.push(p); return Promise.resolve({}); }, clock,
  });
  const changed = picker.setAll("Stamina");
  assert.equal(changed, true);
  assert.equal(picker.choices["act:lotus"], "Stamina");
  assert.equal(picker.choices["act:empty"], "Stamina");
  assert.equal(picker.choices["act:hunger"], "Stamina"); // already was
  assert.deepEqual(picker.pending, { "act:lotus": "Stamina", "act:empty": "Stamina" },
    "no pending entry for the unchanged one");

  clock.advance(POWERING_DEBOUNCE_MS + 1);
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0], { "act:lotus": "Stamina", "act:empty": "Stamina", "act:hunger": "Stamina" });
});

test("on rejection, un-acked edits roll back to the saved choices and the failure is toasted", async () => {
  const errors = [];
  const rolled = [];
  const calls = [];
  const clock = fakeClock();
  const picker = new PoweringPicker({
    choices: { ...baseChoices },
    post: (p) => { calls.push(p); return Promise.reject(new Error("not a choosable ability")); },
    clock,
    onRollback: () => { rolled.push(1); },
    toast: (message, ms) => { errors.push({ message, ms }); },
  });
  picker.set("act:lotus", "Stamina");          // optimistic
  clock.advance(POWERING_DEBOUNCE_MS + 1);     // fire -> request rejects
  assert.equal(calls.length, 1);

  await tick();
  // The failed edit reverted; the other choices are untouched; the user is told why.
  assert.equal(picker.choices["act:lotus"], "Qi", "optimistic pick rolled back to the saved pool");
  assert.equal(picker.choices["act:hunger"], "Stamina");
  assert.equal(Object.keys(picker.pending).length, 0);
  assert.equal(picker.inFlight, false);
  assert.equal(rolled.length, 1, "the listener is told to repaint the dropdowns to saved values");
  assert.match(errors[0].message, /Not saved: not a choosable ability/);
  assert.equal(errors[0].ms, 3400);
});

test("a queued change still sends in order after an in-flight save rejects", async () => {
  const first = deferred();
  const second = deferred();
  const calls = [];
  let which = 0;
  const post = (p) => { calls.push(p); which += 1; return which === 1 ? first.promise : second.promise; };
  const clock = fakeClock();
  const rolled = [];
  const toast = [];
  const picker = new PoweringPicker({
    choices: { ...baseChoices }, post, clock,
    onRollback: () => rolled.push(1), toast: (m) => toast.push(m),
  });

  picker.set("act:lotus", "Stamina");      // optimistic
  clock.advance(POWERING_DEBOUNCE_MS + 1);
  assert.equal(calls.length, 1);
  picker.set("act:hunger", "Qi");           // queued while in flight
  first.reject(new Error("server refused"));
  await tick();
  assert.equal(picker.choices["act:lotus"], "Qi", "the rejected lotus edit rolled back");
  assert.equal(Object.keys(picker.pending).length, 0);          // it was sent as part of the batch
  assert.equal(toast.length, 1, "the failure is reported once");

  // The queued hunger edit (still optimistic) is sent next, in order.
  await tick();
  assert.equal(calls.length, 2);
  assert.deepEqual(calls[1], { "act:lotus": "Qi", "act:empty": "Qi", "act:hunger": "Qi" });
  second.resolve({});
  await tick();
  assert.equal(picker.choices["act:hunger"], "Qi", "the queued edit is confirmed once the second request succeeds");
  assert.equal(picker.inFlight, false);
});

test("flush() drains pending and resolves when the in-flight request settles", async () => {
  const first = deferred();
  const second = deferred();
  const calls = [];
  let which = 0;
  const post = (p) => { calls.push(p); which += 1; return which === 1 ? first.promise : second.promise; };
  const clock = fakeClock();
  const picker = new PoweringPicker({ choices: { ...baseChoices }, post, clock });
  picker.set("act:lotus", "Stamina");
  const p = picker.flush();    // drains immediately, returns the in-flight promise
  assert.equal(calls.length, 1);
  assert.equal(picker.inFlight, true);
  first.resolve({});
  await tick();
  assert.equal(picker.inFlight, false);
  await p;                     // flush() promise resolves after the handler runs
  assert.equal(calls.length, 1);
});

test("adopt() re-seeds from a fresh sheet and clears pending edits", () => {
  const calls = [];
  const clock = fakeClock();
  const picker = new PoweringPicker({
    choices: { ...baseChoices }, post: (p) => { calls.push(p); return Promise.resolve({}); }, clock,
  });
  picker.set("act:lotus", "Stamina");   // pending, not yet sent
  const fresh = { "act:lotus": "Qi", "act:empty": "Stamina" };
  picker.adopt(fresh);
  assert.deepEqual(picker.choices, fresh);
  assert.deepEqual(picker.saved, fresh);
  assert.equal(Object.keys(picker.pending).length, 0, "pending edits are cleared");
  assert.equal(clock.pending, 0, "a pending debounce timer is cancelled");
});

test("flush waits for a second edit queued during an in-flight save (POOLPICKR)", async () => {
  const clock = fakeClock();
  const calls = [];
  const first = deferred();
  const second = deferred();
  const post = (payload) => { calls.push(payload); return calls.length === 1 ? first.promise : second.promise; };
  const picker = new PoweringPicker({ choices: { ...baseChoices }, post, clock });
  picker.set("act:lotus", "Stamina");
  clock.advance(POWERING_DEBOUNCE_MS);              // first save in flight
  picker.set("act:empty", "Stamina");               // edit while the first save is in flight
  let flushed = false;
  const done = picker.flush().then(() => { flushed = true; });
  first.resolve({});
  await tick(); await tick();
  assert.equal(calls.length, 2, "the queued edit is sent after the first save settles");
  assert.equal(flushed, false, "flush must not resolve while the second save is still in flight");
  second.resolve({});
  await done;
  assert.equal(flushed, true);
  assert.equal(picker.hasPending, false);
});
