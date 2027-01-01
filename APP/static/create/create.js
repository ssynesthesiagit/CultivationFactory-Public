// Making a character. One draft, one answer of the server about it (`look`), and three places that show them:
// the chapters on the left, the open chapter, and the character so far on the right.
import {armTips, h, icon, put} from "/static/tabletop/dom.js";
import {createDesigns, reforged} from "/static/tabletop/designs.js";
import {agreed, taking, withKept} from "./draft.js";
import * as net from "./net.js";
import {createPicker, createScores, pinButton} from "./options.js";
import {changeWords, compare, createSheet} from "./sheet-side.js";

const $ = id => document.getElementById(id), page = $("page"), say = text => put($("said"), text);
const ORDER = ["idea", "path", "dao", "origin", "body", "arts", "gear", "person"];
const TITLES = {idea: "The idea", path: "Path", dao: "Dao", origin: "Origin", body: "Body", arts: "Arts", gear: "Gear", person: "Person"};
const ABOUT = {path: "How you cultivate. It decides your hit points, your pool and how you fight.", dao: "The Aspects of the Dao you walk with. Your arts come from them.", origin: "Who you were before the sect took you in.",
  body: "What your body and mind are good at.", arts: "What you can do, in a fight and outside it.", gear: "What you carry when the story begins.", person: "Who people meet when they meet you."};
const LISTS = {
  lessons: {title: "Lessons", empty: "Your Gu are your teachers. Choose your Heart Gu and the others under Dao first."},
  aspects: {title: "Aspects", hint: "An Aspect teaches you its base arts at once, and opens the rest of its arts to you."},
  talents: {title: "Arts", hint: "Every level brings one art, and has room for five extra ones if you like. An art goes into the lowest level that can hold it.", empty: "Your arts come from your Aspects. Choose one under Dao first."},
  manuals: {title: "Martial manuals", hint: "Books that came to you on the way. Each teaches finished techniques, and owning one costs you nothing."},
  techniques: {title: "Techniques from your manuals", hint: "The first technique out of each of five manuals costs you nothing. Any other takes the place of one of the five extra arts of a level. You can do it just as it is written, and in no other way. It makes the art it comes from easier to study."},
  insights: {title: "Growth", hint: "Better scores, or an Insight that changes how you play."}, backgrounds: {title: "Background", hint: "Where you grew up: your coin, what you were trained in, a first art and better scores."}, origins: {title: "Origin Insight", hint: "What those years left in you: a small gift, and one thing you are trained in."},
  wondrous: {title: "Wondrous treasures", whole: true, unfolded: true, search: "Name or Aspect"}, consumables: {title: "Pills, talismans and other supplies", whole: true, unfolded: true, search: "Name or Aspect"}};
const HINTS = {key: "Sets your attack bonus and how hard your arts are to resist.", method: "How you breathe and gather power. It changes the size of your pool.", background_ability: "One score by 2, or two scores by 1.", subpath: "The school within your Path. It brings its own features as you grow.", foundation: "What your power stands on from level 5."};
// What a character makes itself: its place in the draft, the words around it, and who knows the rules of it.
const MADE = {joined: {title: "Joined Moves", one: "Joined Move", hint: "Choose who leads and who joins.", ask: (...what) => net.joined(draft, ...what)},
  forged: {title: "Forged Techniques", one: "Forged Technique", hint: "Moves nobody else has, made from the arts you know. Begin with a good one and change it as you like.", ask: (...what) => net.forge(draft, ...what)},
  immortal: {title: "Immortal Arts", one: "Immortal Art", hint: "An ability you have, raised by a Dao. One at level 15 and another with each level after it.", ask: (...what) => net.immortal(draft, ...what)}};
const FIELDS = [["name", "Name", 1], ["title", "Title", 1], ["concept", "In one sentence", 2], ["fights", "How they fight", 3], ["looks", "Looks", 3], ["manner", "Manner", 3], ["past", "Past", 4]];

let options = null; // GET /start
let draft = null, look = null, past = [], view = null, chapter = "", asking = null, stale = false, heard = null, failed = "", work = null, asks = false; // heard: the draft that look answers; asks: the player made the last change
const texts = new Map(), tries = new Map();

// ---------------------------------------------------------------- the draft
const chapterOf = id => look.chapters.find(c => c.id === id);
const optionsOf = slot => slot.options || look.lists[slot.list] || [];
let names = new Map(); // id -> name, for everything that can be chosen in this answer

/** What the pool holds with the Method chosen now. A Narrow Channel can leave a low level nothing. */
function poolNow() {
  const pool = draft.choices.method && look.sheet.summary?.resource;
  if (!pool) return "";
  return pool.maximum ? ` At level ${draft.level} yours holds ${pool.maximum} ${pool.name}.` : ` At level ${draft.level} this one leaves you no ${pool.name}. It grows with every level.`;
}

/** A chapter as the page shows it: slots over one shared list are chosen from it together. */
function groupsOf(id) {
  const groups = new Map(), at = level => `Level ${level}`;
  for (const slot of chapterOf(id).slots.filter(slot => !slot.designs)) {
    const key = slot.list || slot.slot;
    if (!groups.has(key)) groups.set(key, {title: slot.label.replace(/^./, c => c.toUpperCase()), hint: HINTS[slot.slot.split(":")[0]], ...LISTS[slot.list], ...(slot.line && {hint: slot.line}), ...(slot.told && {hint: "", told: slot.told}), key, options: optionsOf(slot), tabs: [{slots: []}]});
    groups.get(key).tabs[0].slots.push(slot);
  }
  if (groups.has("method")) groups.get("method").hint += poolNow();
  const aspects = groups.get("aspects"), growth = groups.get("insights"), later = chapterOf("arts").slots.filter(slot => slot.more === "aspects");
  if (aspects && draft.choices.aspect) aspects.tabs = [{label: "Your first", slots: aspects.tabs[0].slots}, {label: "Learned later", empty: "None yet", hint: "Each takes one of your extra arts, and brings an art of its own.", slots: later}];
  const paths = (draft.choices.path || []).map(id => names.get(id)), own = option => paths.some(name => option.group?.includes(name));
  if (aspects) aspects.options = [...aspects.options].sort((a, b) => own(b) - own(a));
  if (groups.has("talents")) groups.get("talents").since = learnedAspects();
  if (growth) growth.tabs = growth.tabs[0].slots.map(slot => ({label: at(slot.level), slots: [slot]}));
  return [...groups.values()];
}
/** Where each known Aspect comes from, by name: it is why its arts are open. */
const learnedAspects = () => new Map(look.chapters.flatMap(c => c.slots).flatMap(slot => (draft.choices[slot.slot] || slot.picked).flatMap(id =>
  slot.slot === "background_talent" ? [[names.get(slot.options.find(option => option.id === id)?.aspect), "from your Background"]]
    : id.startsWith("tianxia.aspect.") ? [[names.get(id), slot.slot === "aspect" ? "your first Aspect" : `learned at level ${slot.level}`]] : [])));
const pickedIn = groups => groups.flatMap(g => g.key === "scores" ? topScores() : g.tabs.flatMap(tab => tab.slots.flatMap(slot => draft.choices[slot.slot] || []).filter(id => g.options.some(o => o.id === id)).map(id => names.get(id))));
const madeIn = id => chapterOf(id).slots.filter(slot => slot.designs);
const topScores = () => (draft.choices.scores || []).map(p => p.split(":")).sort((a, b) => b[1] - a[1]).slice(0, 2).map(p => p.join(" "));
const picksOf = id => id === "person" ? [draft.name, draft.title].filter(Boolean) : [...pickedIn(groupsOf(id)), ...madeIn(id).flatMap(slot => slot.designs.map(one => one.name))];
const needed = () => look.chapters.filter(c => c.id !== "idea"); // a character can do without an idea
const doneShare = () => needed().filter(c => c.done).length / needed().length;

/** Every change goes through here: shown at once, then asked about. */
function change(next, {undo = true} = {}) {
  asks = undo;
  if (undo) { past = [...past.slice(-30), draft]; notice(""); }
  draft = next;
  tries.clear();
  paint();
  return refresh();
}

/** One question at a time; what changed meanwhile is asked about next. */
function refresh() {
  stale = true;
  return asking ||= (async () => {
    try {
      while (stale && draft) {
        stale = false;
        const answer = await net.lookAt(draft);
        if (!draft) return;
        look = answer;
        if (failed) notice(failed = "");
        names = new Map([...Object.values(look.lists), ...look.chapters.flatMap(c => c.slots.map(s => s.options || []))].flat().map(o => [o.id, o.name]));
        if (!stale) draft = heard = agreed(draft, look);
        if (look.dropped.length) notice(`Let go, because it no longer fits: ${look.dropped.map(d => d.name).join(", ")}.`);
        if (!stale && asks && look.dropped.length > 1 && !confirm(`${look.dropped.length} things you chose would go with that: ${look.dropped.map(d => d.name).join(", ")}.\n\nLet them all go?`)) takeBack();
        paint();
      }
    } catch { notice(failed = "The rules did not answer. What you chose is still here: choose on, or load the page again."); } finally { asking = null; }
  })();
}

const actions = {
  kept: slot => draft.kept.includes(slot),
  pin: slot => change({...draft, kept: actions.kept(slot) ? draft.kept.filter(s => s !== slot) : [...draft.kept, slot]}),
  choose(places, option, took) {
    say(`${option.name} ${took ? "taken" : "let go"}`);
    change({...draft, choices: {...draft.choices, ...places}, kept: [...draft.kept.filter(s => !(s in places)), ...Object.keys(places).filter(s => places[s].length)]});
  },
  /** All arts of a long list at once; the Aspects among their places stay. */
  clear(slots, isMine) {
    const choices = {...draft.choices};
    for (const {slot} of slots) if (!(choices[slot] = (choices[slot] || []).filter(id => !isMine(id))).length) delete choices[slot];
    say("All let go");
    change({...draft, choices, kept: draft.kept.filter(key => !(key in draft.choices) || key in choices)});
  },
  /** What the character makes itself, as the player left it. Only the one just made or changed is kept from the AI and the dice. */
  make(kind, designs, note, name) {
    const names = (draft.designs?.[kind] || []).map(one => one.name), before = new Set(names), now = designs.map(one => one.name);
    const made = kind === "forged" ? reforged(draft.designs || {}, designs) : {...draft.designs, [kind]: designs};
    say(`${name} ${note}`);
    change({...draft, designs: made, kept: [...draft.kept.filter(key => !before.has(key) || now.includes(key) && key !== name), ...now.includes(name) ? [name] : []]});
  },
  known: id => texts.get(id),
  name: id => names.get(id),
  async text(id) { if (!texts.has(id)) texts.set(id, await net.text(id)); return texts.get(id); },
  async tried(slots, option, known) {
    const next = taking(slots, draft.choices, option, known);
    if (!next) return null;
    const key = JSON.stringify(next);
    if (!tries.has(key)) tries.set(key, net.lookAt({...draft, choices: {...draft.choices, ...next}}, true));
    return (await tries.get(key)).sheet;
  },
  async tryOn(slots, option, known) {
    const mine = actions.trying = {}, sheet = await actions.tried(slots, option, known);
    if (sheet && mine === actions.trying) side.tryOn(sheet, slots.some(s => draft.choices[s.slot]?.includes(option.id)) ? `Without ${option.name}` : option.name);
  },
  takeOff() { actions.trying = null; side.takeOff(); },
  async change(slots, option, known) { const sheet = await actions.tried(slots, option, known); return sheet ? changeWords(compare(look.sheet, sheet)).replace(/^./, c => c.toUpperCase()) || "Changes no number on the sheet." : ""; },
};

// ---------------------------------------------------------------- the AI and the dice
const chapterWith = slot => look.chapters.find(c => c.slots.some(s => s.slot === slot))?.id;
async function imagine(chapters, wish) {
  const list = chapters || ORDER.slice(1), stop = new AbortController();
  past = [...past, draft];
  work = {list, got: new Set(), stop};
  notice("");
  paint();
  try {
    const before = draft, answers = net.imagine(before, {chapters, wish}, stop.signal);
    change({...draft, choices: Object.fromEntries(Object.entries(draft.choices).filter(([slot]) => actions.kept(slot) || !list.includes(chapterWith(slot)))), designs: list.includes("arts") ? Object.fromEntries(Object.entries(draft.designs || {}).filter(([, made]) => Array.isArray(made)).map(([kind, made]) => [kind, made.filter(one => actions.kept(one.name))]).filter(([, made]) => made.length)) : draft.designs, said: Object.fromEntries(Object.entries(draft.said || {}).filter(([id]) => !list.includes(id)))}, {undo: false});
    for await (const part of answers) {
      if (part.say || Object.keys(part.choices || {}).length) work.got.add(part.chapter);
      work.now = work.got.size ? list.find(id => !work.got.has(id)) : part.chapter;
      if (part.say) say(`${TITLES[part.chapter]}: ${part.say}`);
      const next = part.draft ? {...withKept(before, draft, part.draft), said: draft.said} : withKept(before, draft, {...draft, ...part, choices: {...draft.choices, ...part.choices}, designs: {...draft.designs, ...part.designs}, story: {...draft.story, ...part.story}});
      if (part.say) next.said = {...draft.said, [part.chapter]: part.say};
      if (part.draft || Object.keys(part.choices || {}).length) change(next, {undo: false}); else { draft = next; paint(); }
    }
    await asking;
  } catch { if (!stop.signal.aborted) notice("The AI stopped before it was done. What it chose so far is still here: ask it again, or fill the open ones."); }
  work = null;
  paint();
}

async function roll(chapters) {
  work = {dice: true, list: chapters || ORDER.slice(1), got: new Set(), stop: new AbortController()};
  paint();
  try { const asked = draft, next = await net.fill(asked, chapters); work = null; await change({...withKept(asked, draft, next), said: Object.fromEntries(Object.entries(draft.said || {}).filter(([id]) => chapters && !chapters.includes(id)))}); say("The dice have chosen."); }
  catch { work = null; notice("The dice fell off the table. Roll again."); paint(); }
}

// ---------------------------------------------------------------- shared parts
function levelAndPower(level, power, changed) {
  const number = h("output"), range = h("input", {type: "range", min: 1, max: options.levels.length, value: level, "aria-label": "Level", oninput: () => { shown(+range.value); }, onchange: () => changed({level: +range.value})});
  const shown = n => { put(number, [`Level ${n}`, options.levels[n - 1].realm].filter(Boolean).join(", ")); range.style.setProperty("--at", (n - 1) / (options.levels.length - 1)); range.setAttribute("aria-valuetext", number.textContent); };
  const line = h("span", {class: "hint"}), radios = options.powers.map(p => h("label", {class: "segment"}, h("input", {type: "radio", name: "power", value: p.id, checked: p.id === power, onchange: () => { put(line, p.line); changed({power: p.id}); }}), h("span", null, p.name)));
  shown(level);
  put(line, options.powers.find(p => p.id === power).line);
  return h("div", {class: "frame"}, h("div", {class: "level"}, number, range), h("fieldset", {class: "power"}, h("legend", {class: "sr-only"}, "How strong"), h("div", {class: "segments"}, radios), line));
}

const inlay = share => h("span", {class: "inlay", "aria-hidden": "true", style: {"--fill": share}});

function area(attrs) {
  const node = h("textarea", {class: "input", ...attrs});
  return node;
}

// ---------------------------------------------------------------- the first page
async function showStart() {
  [draft, look, view, chapter, past, work] = [null, null, null, "", [], null];
  document.body.dataset.view = "start";
  document.title = "New character";
  document.querySelector(".brand").href = "/";
  options = await net.start();
  const level = {level: 1, power: "heroic"};
  const begin = how => {
    draft = {id: Date.now().toString(36) + Math.random().toString(36).slice(2, 7), ...level, idea: idea.value.trim(), name: "", title: "", story: {}, choices: {}, kept: [], said: {}};
    history.pushState(null, "", address(draft.id, how === "self" ? "path" : "idea"));
    openDraft(how);
  };
  const way = (how, name, about) => h("div", null, h("button", {type: how === "ai" ? "submit" : "button", class: `btn${how === "ai" ? " btn-accent" : ""}`, onclick: how === "ai" ? null : () => begin(how)}, name), h("p", {class: "hint"}, about));
  const idea = area({id: "idea", rows: 3, placeholder: "In a few words, or leave it empty"});
  const more = h("button", {type: "button", class: "more", onclick: () => think()}), ideas = h("div", {class: "examples", role: "group", "aria-label": "Ideas"}, more);
  const think = async () => {
    more.disabled = true;
    put(more, "Thinking of people…");
    try { ideas.replaceChildren(...(await net.ideas(level)).map(text => h("button", {type: "button", onclick: () => { idea.value = text; idea.focus(); }}, text)), more); put(more, "Other ideas"); }
    catch { put(more, "No ideas came. Try again"); }
    more.disabled = false;
  };
  idea.addEventListener("keydown", event => { if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) begin("ai"); });
  page.replaceChildren(h("div", {class: "start"},
    h("form", {class: "ask-idea", onsubmit: event => { event.preventDefault(); begin("ai"); }}, h("h1", null, h("label", {for: "idea"}, "Who walks in?")), idea, ideas,
      levelAndPower(1, level.power, part => Object.assign(level, part)),
      h("div", {class: "begin"}, way("ai", "Let the AI make it", "Reads your idea and explains its choices."), way("dice", "Roll the dice", "A whole character in one throw. Change what you like."), way("self", "Build it yourself", "Every choice with what it means in play."))),
    options.drafts.length ? h("section", {class: "drafts"}, h("h2", null, "Go on with"), options.drafts.map((row, i) => {
      const card = h("article", {class: `draft${i ? "" : " is-latest"}`}, inlay(row.done / row.of), h("a", {href: address(row.id, "idea")}, h("b", null, row.name || row.idea || "Not named yet"), h("span", null, `Level ${row.level}, ${row.done === row.of ? "ready to create" : `${row.of - row.done} chapters open`}`)),
        h("button", {type: "button", class: "icon-btn", "aria-label": `Delete ${row.name || row.idea || "this draft"}`, onclick: async () => { await net.drop(row.id); card.remove(); }}, icon("trash")));
      return card;
    })) : h("div", {class: "scene", "aria-hidden": "true"})));
  think();
}

// ---------------------------------------------------------------- the chapters
const side = createSheet({openName: () => toggleSheet() || go("person")});
const menu = new Map(ORDER.map(id => {
  const picks = h("span", {class: "menu-picks"}), mark = h("span", {class: "menu-mark"});
  return [id, {picks, mark, node: h("a", {href: `#${id}`}, h("span", {class: "menu-name"}, TITLES[id]), mark, picks)}];
}));
const missing = h("p", {class: "missing"}), ending = h("p", {class: "missing"}), fillOpen = h("button", {type: "button", class: "btn", onclick: () => { closeSheets(); roll(); }}, "Fill the open ones"), create = h("button", {type: "button", class: "btn btn-accent create", onclick: finish}, "Create");
const line = h("p", {class: "notice", role: "status"}), notice = text => put(line, text);

const wish = area({rows: 1, id: "wish", placeholder: "Again, but sneakier", "aria-label": "Tell the AI what to change", onkeydown: event => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); askAi(); } }});
const scope = h("select", {class: "input", "aria-label": "What to change", onchange: () => paint()}, h("option", {value: "one"}), h("option", {value: "all"}, "Everything"));
const askButton = h("button", {type: "button", class: "btn", onclick: askAi}, "Ask the AI"), dice = h("button", {type: "button", class: "btn", onclick: () => { closeSheets(); roll(only() || (look.missing.length ? undefined : ORDER.slice(1))); }}), undo = h("button", {type: "button", class: "btn btn-quiet", onclick: takeBack}, "Undo");
const working = h("div", {class: "working"}), workLine = h("p", {role: "status"}), meter = h("i"), stop = h("button", {type: "button", class: "btn", onclick: () => work?.stop.abort()}, "Stop");
working.append(workLine, h("span", {class: "meter"}, meter), stop);
const composer = h("section", {class: "composer", "aria-label": "Let the AI or the dice choose"}, line, working, h("div", {class: "composer-row"}, wish, scope, undo, askButton, dice));
const bar = h("div", {class: "bar"}, h("button", {type: "button", class: "bar-sheet", "aria-controls": "sheet", "aria-expanded": "false", onclick: () => toggleSheet()}, h("b"), h("span")), h("button", {type: "button", class: "btn", onclick: () => { document.body.dataset.pulled = document.body.dataset.pulled === "ask" ? "" : "ask"; }}, "AI or dice"), h("button", {type: "button", class: "btn btn-accent", onclick: finish}, "Create"));

const only = () => chapter !== "idea" && scope.value === "one" ? [chapter] : undefined;
const closeSheets = () => { document.body.dataset.pulled = ""; bar.firstChild.setAttribute("aria-expanded", "false"); };
function toggleSheet() {
  if (!matchMedia("(max-width: 860px)").matches) return false;
  const open = document.body.dataset.pulled !== "sheet";
  document.body.dataset.pulled = open ? "sheet" : "";
  bar.firstChild.setAttribute("aria-expanded", open);
  return true;
}
function askAi() { closeSheets(); const text = wish.value.trim(); wish.value = ""; imagine(only() || (look.missing.length && !text ? undefined : ORDER.slice(1)), text); }
function takeBack() { const last = past.at(-1); past = past.slice(0, -1); notice(""); change(last, {undo: false}); say("Taken back"); }

function go(id) { if (location.hash === `#${id}`) return; location.hash = id; }

function chapterView(id) {
  const parts = new Map(), said = h("p", {class: "said"}), box = h("div", {class: "choices"}), next = ORDER[ORDER.indexOf(id) + 1];
  const node = h("div", {class: `chapter chapter-${id}`}, h("h1", {tabindex: -1}, TITLES[id]), h("p", {class: "about-chapter"}, ABOUT[id]), said, box, next ? h("a", {class: "btn next", href: `#${next}`}, `Next: ${TITLES[next]}`) : ending);
  const person = id === "person" ? personFields() : null, needs = h("p", null, "What you may carry comes from your ", h("a", {href: "#path"}, "Path"), " and your ", h("a", {href: "#origin"}, "Background"), ". Choose them first."); // only Gear can have nothing to choose
  return {node, update() {
    if (id === "dao") put(node.querySelector(".about-chapter"), look.keeper ? "Your dantian, your Heart Gu and the Gu of your clan." : ABOUT.dao);
    put(said, draft.said?.[id] || "");
    node.classList.toggle("is-working", Boolean(work?.list.includes(id) && !work.got.has(id)));
    const groups = groupsOf(id);
    for (const group of groups) {
      if (!parts.has(group.key)) parts.set(group.key, group.key === "scores" ? createScores(actions) : createPicker(group.title, actions));
      parts.get(group.key).update(group, draft, look.sheet.summary);
    }
    const crafts = madeIn(id).map(slot => {
      const kind = slot.slot, known = parts.has(kind);
      if (!known) parts.set(kind, createDesigns({...MADE[kind], save: (...what) => actions.make(kind, ...what), extra: one => { const pin = pinButton(actions, one.name, one.name); pin.update(); return pin.node; }}));
      parts.get(kind).update(...known && heard?.designs !== draft.designs ? [] : [slot.designs, slot.needs]);
      return parts.get(kind);
    });
    const nodes = [...groups.map(g => parts.get(g.key).node), ...crafts.map(part => part.node), ...person ? [person.node] : groups.length ? [] : [needs]];
    for (const gone of [...box.children].filter(n => !nodes.includes(n))) gone.remove();
    nodes.forEach((n, i) => { if (box.children[i] !== n) box.insertBefore(n, box.children[i] || null); }); // what stays is not moved: it may hold the focus
    person?.update();
  }};
}

function personFields() {
  const read = key => (key === "name" || key === "title" ? draft[key] : draft.story?.[key]) || "";
  let later = 0;
  const rows = FIELDS.map(([key, label, lines]) => {
    const pin = pinButton(actions, key, label), id = `person-${key}`;
    const field = lines === 1 ? h("input", {id, class: "input"}) : area({id, rows: lines});
    field.addEventListener("input", () => {
      const value = field.value, kept = [...draft.kept.filter(s => s !== key), ...value ? [key] : []];
      draft = key === "name" || key === "title" ? {...draft, [key]: value, kept} : {...draft, story: {...draft.story, [key]: value}, kept};
      clearTimeout(later);
      later = setTimeout(() => change(draft, {undo: false}), 400);
      paint();
    });
    return {key, field, pin, node: h("div", {class: "field"}, h("label", {for: id}, label), pin.node, field)};
  });
  return {node: h("div", {class: "person"}, rows.map(r => r.node)), update: () => rows.forEach(({key, field, pin}) => { if (field.value !== read(key)) field.value = read(key); pin.update(); pin.node.hidden = !read(key); })};
}

function ideaView() {
  const idea = area({id: "idea", rows: 2, value: "", placeholder: "Say who this is. The AI builds on it."}), rows = new Map(ORDER.slice(1).map(id => {
    const picks = h("span", {class: "over-picks"}), said = h("span", {class: "over-said"}), state = h("span", {class: "over-state"});
    return [id, {picks, said, state, node: h("a", {href: `#${id}`, class: "over"}, h("b", null, TITLES[id]), picks, state, said)}];
  }));
  const concept = h("p", {class: "concept"}), fights = h("p");
  idea.value = draft.idea;
  let later = 0;
  idea.addEventListener("input", () => { draft = {...draft, idea: idea.value}; clearTimeout(later); later = setTimeout(() => change(draft, {undo: false}), 400); });
  return {node: h("div", {class: "chapter chapter-idea"}, h("h1", {tabindex: -1}, h("label", {for: "idea"}, TITLES.idea)), idea, concept, fights, h("div", {class: "overview"}, [...rows.values()].map(r => r.node)), levelAndPower(draft.level, draft.power, part => change({...draft, ...part}))),
    update() {
      put(concept, draft.story?.concept || "");
      put(fights, draft.story?.fights || "");
      for (const [id, row] of rows) {
        const c = chapterOf(id), waiting = work && work.list.includes(id) && !work.got.has(id), now = waiting && work.now === id;
        row.node.classList.toggle("is-working", Boolean(waiting));
        row.node.classList.toggle("is-now", Boolean(now));
        put(row.picks, picksOf(id).join(", "));
        put(row.said, draft.said?.[id] || (c.done ? "" : id === "dao" && look.keeper ? "Choose your first Gu." : ABOUT[id]));
        put(row.state, now ? "Choosing" : c.done || work ? "" : "Open");
      }
    }};
}

// ---------------------------------------------------------------- painting
function missingLine() {
  const open = needed().filter(c => !c.done).map(c => c.id === "person" ? "a name" : TITLES[c.id]);
  const spare = look.chapters.flatMap(c => c.slots).filter(s => s.optional && !s.picked.length && !s.designs?.length && optionsOf(s).some(o => o.legal !== false)).map(s => s.label);
  return open.length ? `Still open: ${open.join(", ").replace(/, ([^,]*)$/, " and $1")}. Create fills ${open.length > 1 ? "them" : "it"} too.` : `Everything is chosen.${spare.length ? ` Left empty: ${spare.join("; ")}.` : ""}`;
}

function paint() {
  if (!look || !view) return;
  const busy = Boolean(work);
  for (const [id, item] of menu) {
    const c = id === "idea" ? null : chapterOf(id), waiting = work?.list.includes(id) && !work.got.has(id);
    item.node.toggleAttribute("aria-current", id === chapter);
    put(item.picks, c ? picksOf(id).join(", ") : draft.idea);
    item.mark.className = `menu-mark${c && c.done && !waiting ? " is-done" : ""}`;
    item.mark.textContent = "";
    if (c) item.mark.append(h("span", {class: "sr-only"}, waiting ? "being chosen" : c.done ? "done" : "open"));
  }
  view.update();
  side.show(look.sheet, draft, doneShare());
  put(missing, missingLine());
  put(ending, missingLine());
  fillOpen.hidden = busy || !look.missing.length;
  put(scope.firstChild, chapter === "idea" ? "" : `Only ${TITLES[chapter]}`);
  scope.hidden = chapter === "idea";
  put(dice, only() ? "Roll this chapter" : look.missing.length ? "Fill the open ones" : "Roll all again");
  composer.classList.toggle("is-busy", busy);
  undo.disabled = !past.length;
  if (busy) {
    put(workLine, work.dice ? "The dice are rolling." : !work.now ? "Reading your idea." : work.now === "idea" ? "Finding out who this is." : `Choosing: ${TITLES[work.now]}`);
    meter.style.setProperty("--fill", work.got.size / work.list.length);
    stop.hidden = Boolean(work.dice);
  }
  const s = look.sheet.summary;
  put(bar.querySelector("b"), draft.name || "Not named yet");
  put(bar.querySelector("span"), s?.hit_points.maximum ? `HP ${s.hit_points.maximum}, AC ${s.armor_class}` : `Level ${draft.level}`);
}

function showChapter(id) {
  chapter = id;
  if (!failed) notice("");
  view = id === "idea" ? ideaView() : chapterView(id);
  page.replaceChildren(view.node, composer);
  closeSheets();
  paint();
  scrollTo(0, 0);
  menu.get(id).node.scrollIntoView({block: "nearest", inline: "center"});
}

// ---------------------------------------------------------------- addresses
const address = (id, at) => `/create${id ? `?draft=${id}` : ""}${at ? `#${at}` : ""}`;

async function openDraft(how) {
  options ||= await net.start();
  await refresh();
  document.body.dataset.view = "make";
  document.title = `${draft.name || "New character"}`;
  document.querySelector(".brand").href = $("to-start").href = address();
  $("chapters").replaceChildren(...[...menu.values()].map(m => m.node));
  $("sheet").replaceChildren(...side.nodes, h("div", {class: "side-foot"}, side.trying, missing, fillOpen, create));
  if (!bar.isConnected) document.body.append(bar);
  showChapter(ORDER.includes(location.hash.slice(1)) ? location.hash.slice(1) : "idea");
  if (how) page.querySelector("h1").focus({preventScroll: true});
  if (how === "ai") imagine(); else if (how === "dice") roll();
}

async function route() {
  const id = new URLSearchParams(location.search).get("draft"), at = location.hash.slice(1) || "idea";
  if (!id) return showStart();
  if (draft?.id === id) { if (at !== chapter && ORDER.includes(at)) { showChapter(at); page.querySelector("h1").focus({preventScroll: true}); } return; }
  draft = await net.draft(id);
  if (!draft) { history.replaceState(null, "", address()); return showStart(); }
  past = [];
  openDraft();
}

async function finish() {
  closeSheets();
  const name = draft.name;
  document.body.dataset.view = "done";
  const picture = inlay(doneShare()), title = h("h1", {tabindex: -1}, name || "Your character"), text = h("p", {role: "status"}, "Writing down every art, attack and rule. This takes a few seconds."), acts = h("div", {class: "ways-in"});
  page.replaceChildren(h("div", {class: "finish"}, picture, title, text, acts));
  requestAnimationFrame(() => picture.style.setProperty("--fill", 1));
  try {
    const made = await net.make(draft), final = made.name || name;
    put(title, final || "Ready");
    put(text, "Ready to play.");
    acts.replaceChildren(h("a", {class: "btn btn-accent", href: `/tabletop/sheet?project=${encodeURIComponent(made.project_id)}`}, "Open the sheet"), h("a", {class: "btn", href: "/tabletop"}, "Go to a fight"), h("a", {class: "btn", href: address()}, "Make another"));
    draft = null;
    title.focus();
  } catch {
    put(text, "It could not be created. Nothing is lost: go back, change something or try again.");
    acts.replaceChildren(h("button", {type: "button", class: "btn btn-accent", onclick: () => { document.body.dataset.view = "make"; showChapter(chapter); }}, "Back to the character"));
  }
}

addEventListener("popstate", route);
addEventListener("keydown", event => { if (event.key === "Escape") closeSheets(); if (event.key === "z" && (event.ctrlKey || event.metaKey) && !event.target.matches("input, textarea") && past.length) { event.preventDefault(); takeBack(); } });
armTips();
route();
