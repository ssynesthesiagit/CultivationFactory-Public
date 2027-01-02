// Levelling up, one choice on a screen. The server holds the rules (`look`: its steps, what comes by itself, what is missing);
// the page holds the level aimed at and the choices, and shows the first screen, one step, or what comes of it all.
import {api, enc} from "/static/tabletop/api.js";
import {armTips, h, put} from "/static/tabletop/dom.js";
import {renderReadableRules} from "/static/tabletop/rules.js";
import {createDesigns, reforged} from "/static/tabletop/designs.js";
import {text} from "/static/create/net.js";
import {createPicker} from "/static/create/options.js";
import {compare} from "/static/create/sheet-side.js";

const $ = id => document.getElementById(id), page = $("page"), say = words => put($("said"), words);
const id = new URLSearchParams(location.search).get("project"), sheetPage = `/tabletop/sheet?project=${enc(id)}`;
const ask = (what, body) => api(`/api/tabletop/characters/${enc(id)}/advancement/leveling${what}`, {body});
const TOP_FITS = 6, START = "start", END = "end";
let look = null, choices = {}, designs = {}, at = START, view = null, asking = null, stale = false, thinking = false;
const draft = more => ({level: look.level, choices, designs, ...more});
const texts = new Map(), advice = new Map(); // what is printed about an option; what was said about a step

// ---------------------------------------------------------------- where we are
const picksOf = step => choices[step.slot] || [];
const names = step => step.designs ? step.designs.map(one => one.name).join(", ") : picksOf(step).map(pick => step.options.find(option => option.id === pick)?.name).filter(Boolean).join(", ");
const aside = step => step.aside && !picksOf(step).length, steps = () => look.steps.filter(step => !aside(step) || at === step.slot); // a rare choice has no screen before it is asked for
const screens = () => [START, ...steps().map(step => step.slot), END];
const go = (screen, replace) => { put($("trouble"), ""); history[replace ? "replaceState" : "pushState"](null, "", `#${encodeURIComponent(screen)}`); show(screen); };
const beside = by => screens()[screens().indexOf(at) + by];
const onward = async () => { await asking; go(beside(1)); }; // what was just chosen can bring another screen
const open = step => !step.optional && (step.designs || picksOf(step)).length < step.needs;
const levelOf = step => look.level > look.from + 1 && step.level ? `Level ${step.level}` : "";

/** Every change: shown at once, then asked about; one question at a time. */
function change(level, next, made = designs) {
  look.level = level;
  choices = next;
  designs = made;
  stale = true;
  view?.update();
  return asking ||= (async () => {
    while (stale) {
      stale = false;
      const answer = await ask("/look", draft());
      if (!stale) { asking = null; take(answer); }
    }
  })().finally(() => { asking = null; });
}

function take(answer) {
  look = answer;
  ({choices, designs} = look);
  if (look.dropped?.length) say(`Let go, because it no longer fits: ${look.dropped.map(gone => gone.name).join(", ")}.`);
  if (screens().includes(at)) paint(); else go(steps().find(open)?.slot || END, true);
}

const actions = {
  choose(places, option, took) {
    say(`${option.name} ${took ? "taken" : "let go"}`);
    for (const slot in places) advice.delete(slot);
    change(look.level, {...choices, ...places});
  },
  clear() {}, takeOff() {}, tryOn() {}, change: async () => "",
  known: record => texts.get(record),
  async text(record) { if (!texts.has(record)) texts.set(record, await text(record)); return texts.get(record); },
};

// ---------------------------------------------------------------- the screens
const button = (label, onclick, look = "") => h("button", {type: "button", class: `btn ${look}`, onclick}, label);

function startView() {
  const title = h("h1", {tabindex: -1}), number = h("output"), body = h("div", {class: "screen"});
  const less = h("button", {type: "button", class: "btn", "aria-label": "One level fewer", onclick: () => change(look.level - 1, choices)}, "−");
  const more = h("button", {type: "button", class: "btn", "aria-label": "One level more", onclick: () => change(look.level + 1, choices)}, "+");
  const upTo = h("div", {class: "up-to"}, h("span", null, "Up to level"), h("div", {class: "stepper"}, less, number, more)), rest = h("div", {class: "screen-rest"});
  const all = button("Choose everything for me", async () => { all.disabled = true; take(await ask("/fill", draft())); go(END); }), next = button("Start", onward, "btn-accent");
  body.append(title, upTo, rest);
  return {nodes: [body, h("div", {class: "steer"}, all, next)], title, update() {
    put(title, `Level ${look.from} → ${look.level}`);
    put(number, look.level);
    less.disabled = look.level <= look.from + 1;
    more.disabled = look.level >= look.top;
    all.disabled = false;
    const mine = steps();
    const bonus = look.rises.map(({label, from, to}) => h("div", null, h("span", null, label), h("span", null, h("span", {class: "was"}, `${from} → `), h("span", {class: "now"}, to))));
    rest.replaceChildren(...[
      h("section", null, h("h2", null, "This comes by itself"), h("div", {class: "lines"}, bonus, look.told.map(row => h("div", null, h("span", null, row.label), h("span", {class: "now"}, row.name))))),
      features(),
      h("section", null, h("h2", null, mine.length === 1 ? "You choose one thing" : `You choose ${mine.length} things`), h("div", {class: "lines"}, mine.map(line))),
      ...look.steps.filter(aside).map(step => h("button", {type: "button", class: "text-btn", onclick: () => { at = step.slot; go(step.slot); }}, step.aside)),
      (Object.keys(choices).length > 0 || Object.keys(designs).length > 0) && h("button", {type: "button", class: "text-btn", onclick: () => { advice.clear(); change(look.level, {}, {}); }}, "Start over")].filter(Boolean));
  }};
}

/** The features these levels bring, one line each, the whole text a tap away. */
function features() {
  const rows = look.brings.flatMap(({level, features: own}) => own.map(feature => ({...feature, level})));
  return rows.length ? h("section", null, h("h2", null, rows.length === 1 ? "New feature" : "New features"), h("div", {class: "brings"}, rows.map(row => {
    const body = h("div", {class: "option-more printed", hidden: true}), head = h("button", {type: "button", class: "option-head", "aria-expanded": "false", onclick: async () => {
      body.hidden = !body.hidden;
      head.setAttribute("aria-expanded", String(!body.hidden));
      if (body.childElementCount) return;
      const printed = await actions.text(row.id);
      if (printed.html) body.innerHTML = printed.html; else body.replaceChildren(renderReadableRules(document, printed.text));
    }}, h("b", null, row.name), look.level > look.from + 1 && h("small", null, `Level ${row.level}`), h("span", {class: "option-line"}, row.line));
    return h("article", {class: "option"}, head, body);
  }))) : null;
}

/** One choice as a line that leads to its screen. */
const line = step => h("button", {type: "button", onclick: () => go(step.slot)}, h("span", null, step.label, levelOf(step) && h("small", {class: "was"}, ` ${levelOf(step)}`)),
  h("span", {class: open(step) ? "is-open" : names(step) ? "now" : "was"}, names(step) || (open(step) ? "Still open" : "Only if you like")));

function stepView(slot) {
  const step = () => look.steps.find(row => row.slot === slot), first = step();
  const title = h("h1", {tabindex: -1}, first.label), said = h("p", {class: "advice", role: "status"}), picker = createPicker(first.label, actions);
  const suggest = button("Suggest", () => advise(slot)), next = button("Next", onward, "btn-accent");
  return {nodes: [h("div", {class: "screen"}, h("div", null, levelOf(first) && h("p", {class: "muted"}, levelOf(first)), title, h("p", {class: "purpose"}, first.line)), said, picker.node), h("div", {class: "steer"}, button("Back", () => go(beside(-1))), suggest, next)], title, update() {
    const row = step();
    if (!row) return;
    const fits = row.fits.slice(0, TOP_FITS), place = option => fits.includes(option.id) ? fits.indexOf(option.id) : TOP_FITS;
    put(said, advice.get(slot) || "");
    picker.update({title: row.label, unfolded: true, options: row.options.map(option => ({...option, best: fits.includes(option.id)})).sort((a, b) => place(a) - place(b)), tabs: [{slots: [row]}]}, {choices});
    put(suggest, thinking ? "Thinking …" : look.ai === "ready" ? "Suggest" : `Suggest (AI ${look.ai})`);
    suggest.disabled = thinking;
    next.disabled = open(row);
    put(next, row.optional && !picksOf(row).length ? "Not now" : "Next");
  }};
}

/** The arts a character makes itself: the same builder as in creation and on the sheet. */
const MAKES = {joined: ["Joined Move", "/joined"], forged: ["technique", "/forge"], immortal: ["Immortal Art", "/raise"]};
function makeView(slot) {
  const step = () => look.steps.find(row => row.slot === slot), first = step(), title = h("h1", {tabindex: -1}, first.label), said = h("p", {class: "advice", role: "status"}), [one, where] = MAKES[slot];
  const made = createDesigns({title: "New", one, hint: "", ask: (design, job) => ask(where, draft({design, job})), save: list => { advice.delete(slot); change(look.level, choices, slot === "forged" ? reforged(designs, list) : {...designs, [slot]: list}); }});
  const suggest = button("Suggest", () => advise(slot)), next = button("Next", onward, "btn-accent");
  return {nodes: [h("div", {class: "screen"}, h("div", null, title, h("p", {class: "purpose"}, first.line)), said, made.node), h("div", {class: "steer"}, button("Back", () => go(beside(-1))), suggest, next)], title, update() {
    const row = step();
    if (!row) return;
    put(said, advice.get(slot) || "");
    if (!stale && !asking) made.update(row.designs, row.needs);
    put(suggest, thinking ? "Thinking …" : look.ai === "ready" ? "Suggest" : `Suggest (AI ${look.ai})`);
    suggest.hidden = slot === "joined";
    suggest.disabled = thinking || row.designs.length >= row.needs;
    next.disabled = open(row);
    put(next, row.optional && !row.designs.length ? "Not now" : "Next");
  }};
}

/** The AI's pick for one step, or that of the rules of thumb while it sleeps or works for somebody else. */
async function advise(slot) {
  thinking = true;
  view.update();
  await asking;
  const {picks, designs: made, why, ai} = await ask("/suggest", draft({slot})).finally(() => { thinking = false; }), step = look.steps.find(row => row.slot === slot);
  const now = made ? null : step.optional ? [...new Set([...picksOf(step), ...picks])].slice(-step.needs) : picks;
  advice.set(slot, why || (ai === "ready" ? "This is the one that fits." : `The AI is ${ai}. By the rules of thumb, this fits ${look.name} best.`));
  look.ai = ai;
  if (made) change(look.level, choices, {...designs, [slot]: [...designs[slot] || [], ...made]}); else change(look.level, {...choices, [slot]: now});
  scrollTo(0, 0);
}

function endView() {
  const title = h("h1", {tabindex: -1}), rest = h("div", {class: "screen-rest"}), numbers = h("div", {class: "lines"}), up = button("Level up", null, "btn-accent");
  let known = "";
  const count = async () => {
    const key = JSON.stringify(draft());
    if (key === known) return;
    known = key;
    numbers.replaceChildren(h("p", {class: "muted"}, "Adding up the new sheet …"));
    const {before, after} = await ask("/sheets", draft()), said = compare({summary: before, buttons: []}, {summary: after, buttons: []});
    if (key === known) numbers.replaceChildren(...said.numbers.map(({label, from, to}) => h("div", null, h("span", null, label), h("span", null, from != null && h("span", {class: "was"}, `${from} → `), h("span", {class: "now"}, to)))));
  };
  return {nodes: [h("div", {class: "screen"}, title, rest), h("div", {class: "steer"}, button("Back", () => go(beside(-1))), up)], title, update() {
    const missing = steps().filter(open);
    put(title, missing.length ? "Almost there" : `${look.name}, level ${look.level}`);
    put(up, missing.length ? `${missing.length} still open` : "Level up");
    up.onclick = missing.length ? () => go(missing[0].slot) : rise;
    rest.replaceChildren(h("section", null, h("h2", null, "Old and new"), numbers), h("section", null, h("h2", null, "What you chose"), h("p", {class: "muted"}, "Tap a line to change it."), h("div", {class: "lines"}, steps().map(line))), features() || "");
    if (!asking) count();
  }};
}

async function rise() {
  const {level, name} = look;
  view = null;
  document.body.dataset.view = "done";
  const title = h("h1", {tabindex: -1}, `${name} breaks through …`), acts = h("div", {class: "ways-in"});
  page.replaceChildren(h("div", {class: "finish"}, title, acts));
  await asking;
  await ask("/rise", draft({level})).catch(error => { show(END); throw error; });
  put(title, `${name} is level ${level}.`);
  acts.replaceChildren(h("a", {class: "btn btn-accent", href: sheetPage}, "Open the sheet"), level < look.top ? h("a", {class: "btn", href: `${location.pathname}?project=${enc(id)}`}, "Level up again") : "");
  title.focus();
}

// ---------------------------------------------------------------- drawing
function paint() {
  const list = screens();
  view?.update();
  put($("count"), at === START ? "" : `${list.indexOf(at)} of ${list.length - 1}`);
  $("chapters").replaceChildren(...[[START, `Level ${look.from} → ${look.level}`, ""], ...steps().map(step => [step.slot, step.label, names(step) || levelOf(step), open(step)]), [END, "Old and new", ""]].map(([screen, label, picks, isOpen]) =>
    h("a", {href: `#${encodeURIComponent(screen)}`, "aria-current": screen === at ? "step" : null}, h("span", {class: "menu-name"}, label), isOpen === undefined ? null : h("span", {class: `menu-mark${isOpen ? "" : " is-done"}`}), h("span", {class: "menu-picks"}, picks))));
}

function show(screen) {
  at = screen;
  view = screen === START ? startView() : screen === END ? endView() : look.steps.find(step => step.slot === screen).designs ? makeView(screen) : stepView(screen);
  page.replaceChildren(...view.nodes);
  paint();
  scrollTo(0, 0);
  view.title.focus({preventScroll: true});
}

function route() {
  const screen = decodeURIComponent(location.hash.slice(1)) || START;
  if (look.steps.some(step => step.slot === screen)) at = screen; // the screen of a rare choice is there while it is looked at
  show(screens().includes(screen) ? screen : START);
}

async function begin() {
  look = await ask("/look", {});
  document.title = `Level up ${look.name}`;
  put($("who"), look.name);
  $("home").href = sheetPage;
  if (look.from >= look.top) return page.replaceChildren(h("div", {class: "finish"}, h("h1", null, `${look.name} stands at level ${look.top}.`), h("p", null, look.top < 40 ? "The tide in this body decides when the next level comes. See the Gun page." : "There is no level above it."), h("a", {class: "btn btn-accent", href: sheetPage}, "Back to the sheet")));
  ({choices, designs} = look);
  addEventListener("popstate", route);
  route();
}
addEventListener("unhandledrejection", ({reason}) => { put($("trouble"), `${reason.message} What you chose is still here.`); view?.update(); });
armTips();
begin();
