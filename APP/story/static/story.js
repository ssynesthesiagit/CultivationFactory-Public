import { paper } from "/story/static/papers.js";
import { checkBuild, ownBuild } from "/static/tabletop/build-check.js";
import { openPictureDialog } from "/static/tabletop/portrait.js";
import { createViewerStore } from "/static/tabletop/viewer-identity.js";

const page = document.querySelector("#page");
const HOURS = [["卯", "Rabbit", 5], ["辰", "Dragon", 7], ["巳", "Snake", 9], ["午", "Horse", 11], ["未", "Goat", 13], ["申", "Monkey", 15],
  ["酉", "Rooster", 17], ["戌", "Dog", 19], ["亥", "Pig", 21], ["子", "Rat", 23], ["丑", "Ox", 1], ["寅", "Tiger", 3]];
const TITLES = new Set("auntie uncle clerk sergeant steward old young master mister madam lady lord captain elder brother sister inspector doctor senior junior deacon ledger little the and house hall".split(" "));
const wide = matchMedia("(min-width: 861px)");
let token, home, view, tab, card = null, older = [], playing = 0, held = 0, follows = true;

// Small tools

function el(tag, props = {}, ...inside) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...inside.flat(9).filter(one => one !== null && one !== undefined && one !== false));
  return node;
}
const icon = name => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon"); svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = `<use href="#${name}"></use>`;
  return svg;
};
const button = (text, onclick, className = "") => el("button", { type: "button", className, onclick }, text);

async function session() { token = (await (await fetch("/api/session")).json()).token; }

/** Every question to the game goes through here. While the game restarts, or the phone has no signal, it is asked again until there is an answer. */
async function call(path, body, method = "POST") {
  const away = document.querySelector("#away"), once = `${Date.now()} ${Math.random()}`; // an answer that is lost on the way is asked for again
  const ask = async () => {
    for (;;) {
      const answer = await fetch(`/api/story${path}`, body === undefined ? {} : { method, headers: { "content-type": "application/json", "x-foundry-token": token }, body: JSON.stringify({ ...body, once }) }).catch(() => null);
      const said = await answer?.text().catch(() => null) ?? null; // null: the signal went before all of it had come
      away.hidden = said !== null && answer.status !== 502; // 502: the phone's relay finds no game
      if (away.hidden) return [answer, said];
      await new Promise(done => setTimeout(done, 1000));
    }
  };
  let [answer, said] = await ask();
  if (answer.status === 403) { await session(); [answer, said] = await ask(); } // the game was restarted after this page loaded
  if (body === undefined && ![...document.querySelectorAll("textarea")].some(one => one.value)) checkBuild(answer.headers.get("X-Factory-Build"), ownBuild(import.meta.url)); // after an update of the game the page loads again, but never while somebody writes
  const data = await new Response(said).json().catch(() => ({}));
  if (!answer.ok) throw new Error(typeof data.detail === "string" ? data.detail : data.detail?.message || "The Factory did not accept that. Reload the page and try again.");
  return data;
}

// The game master

async function showMasters(world) {
  const mine = playing, outside = world === undefined;
  const { chosen, masters } = await call(outside ? "/masters" : `/masters?world=${world}`);
  if (mine !== playing) return;
  const now = masters.find(one => one.id === chosen);
  document.querySelector("#master-name").replaceChildren(el("span", {}, "Game master: "), now.name);
  const choose = async id => {
    await call("/masters", { id, world }, "PUT");
    if (mine === playing) showMasters(world);
  };
  const pick = one => el("button", { type: "button", className: "master", ariaPressed: String(one.id === chosen), onclick: () => choose(one.id) },
    el("strong", {}, one.name), el("span", {}, one.about), el("span", {}, one.ready ? "Ready" : one.local ? "Not running" : "Not installed"));
  document.querySelector("#master-list").replaceChildren(
    el("p", {}, outside ? "New worlds start with this game master." : "This choice applies to everyone in this world."),
    el("p", {}, "With friends, use DeepSeek through Command Code or a local game master."), ...masters.map(pick));
}

// A model takes a turn only after a person has played.
async function addPlayer(one) {
  const list = el("ul"), issue = el("p", { className: "wrong", role: "alert" }), mine = playing;
  const over = el("dialog", { className: "gates players", ariaLabel: "Add a player", onclose: () => over.remove() },
    el("div", { className: "gates-head" }, el("h2", {}, "Add a player"), button("Close", () => over.close(), "quiet")),
    el("p", {}, `Who will play beside ${one.name}? They'll take a turn after each move you or a friend makes in this world.`), list, issue);
  document.body.append(over); over.showModal();
  try {
    const { masters } = await call("/masters");
    for (const row of masters.filter(m => m.local || m.id === "deepseek-friends")) {
      const choose = el("button", { type: "button", disabled: !row.ready, onclick: async () => {
        for (const b of list.querySelectorAll("button")) b.disabled = true;
        issue.textContent = "";
        choose.replaceChildren("Drawing a character…");
        try {
          await call(`/lives/${one.id}/players`, { model: row.id });
          over.close();
          if (mine === playing) await refreshPlayers();
        } catch (problem) {
          issue.textContent = problem.message;
          choose.replaceChildren(row.name);
          for (const b of list.querySelectorAll("button[data-ready]")) b.disabled = false;
        }
      } }, el("strong", {}, row.name), el("span", {}, row.about), el("span", {}, row.ready ? "Ready" : "Not ready"));
      if (row.ready) choose.dataset.ready = "yes";
      list.append(el("li", {}, choose));
    }
  } catch (problem) { issue.textContent = problem.message; }
}

async function refreshPlayers() {
  if (!view) return route();
  if (await see(view.you.id, playing)) show();
}

function playerControls(one) {
  if (one.state === "dead") return null;
  if (!one.played_by) return button("Add a player", () => addPlayer(one));
  const issue = el("span", { className: "wrong", role: "alert" });
  const doIt = async (action, event) => {
    const clicked = event.currentTarget;
    clicked.disabled = true;
    try {
      await call(`/lives/${one.id}/player`, { action }, "PUT");
      if (action === "take" && view?.you.id !== one.id) location.hash = one.id;
      else await refreshPlayers();
    } catch (problem) { issue.textContent = problem.message; clicked.disabled = false; }
  };
  return el("div", { className: "act-row" },
    el("span", { className: "muted" }, `${one.played_by}${one.resting ? " · resting" : ""}`),
    button(one.resting ? "Let it play" : "Let it rest", event => doIt(one.resting ? "play" : "rest", event)),
    button("Take it over myself", event => doIt("take", event), "quiet"), issue);
}

// The threshold

/** The ways to begin a life, and what the paper is called that each one carries. */
const STARTS = {
  trial: { name: "Take the trial", slip: "Trial candidate slip", seal: "准考", reason: "Reason for coming", head: "You are born a mortal", text: "You have no power yet. At the trial you can win a place where they teach it." },
  school: { name: "At a school", slip: "Pupil's slip", seal: "入學", reason: "How you came by your place", head: "There is a place for you", text: "The school has been paid. Tonight it wakes the power in its new pupils, and you are one of them." },
  road: { name: "Wander", slip: "Road pass", seal: "路引", reason: "Reason for leaving", head: "You are on the road", text: "You belong to nobody. Some months ago power came to you on the road, without any sect. You have been on your own with it since." },
  town: { name: "Find your own way", slip: "Lodging slip", seal: "投宿", reason: "Reason for leaving", head: "You have a mat and a question", text: "You have no power, and nobody over you. People say it can be woken without a sect, and in every town there is somebody who knows how." },
};
const day = world => world.clock.split(",")[0];

function threshold() {
  view = null;
  const [fresh, known] = home.worlds, world = known || fresh;  // the first one is the world that nobody has been born in yet
  document.body.dataset.view = "threshold";
  document.querySelector("#rail-place").hidden = document.querySelector("#hours").hidden = true;
  const living = home.lives.filter(one => one.state !== "dead"), dead = home.lives.filter(one => one.state === "dead");
  const life = one => {
    const line = el("li", {}, el("a", { className: "life", href: `#${one.id}` },
      el("span", { className: "hanzi", lang: "zh-Hant" }, one.hanzi), el("span", { className: "life-text" }, el("strong", {}, one.name),
        el("span", {}, one.background))),
      el("button", { type: "button", className: "quiet", ariaLabel: `Delete ${one.name}`, onclick: () => line.replaceChildren(...sure) }, "Delete"),
      one.state !== "dead" && el("div", { className: "returns" }, playerControls(one)),
      ...one.returns ? [el("div", { className: "returns" }, el("p", {}, "This soul reached the Foundation Realm. It comes round again."), button("Find a body", () => again(one.id), "primary"))] : []);
    const whole = [...line.children], wrong = el("p", { className: "wrong", role: "alert" });
    const sure = [el("div", { className: "sure" }, el("p", {}, `Delete ${one.name}? You can't play them again. The world keeps what they did.`), wrong, el("div", { className: "act-row" },
      button("Delete", async () => {
        try { await call(`/lives/${one.id}`, {}, "DELETE"); await route(); } catch (problem) { wrong.textContent = problem.message; }
      }, "danger"), button("Keep", () => line.replaceChildren(...whole))))];
    return line;
  };
  /** One land: who of yours lives there or what people talk about, and the ways to begin. */
  const land = one => {
    const here = living.filter(life => life.world === world.number && life.region === one.key).map(life => life.name);
    return el("article", { className: "door" }, el("div", { className: `gate ${one.key}`, ariaHidden: "true" }),
      el("div", { className: "door-text" }, el("h3", {}, `${one.name}, ${one.native}`), el("p", {}, one.line),
        el("p", { className: "muted" }, here.length ? `${new Intl.ListFormat("en").format(here)} ${here.length > 1 ? "live" : "lives"} here.` : `${world.season[one.key]}. ${world.talk[one.key] || ""}`)),
      el("ul", { className: "starts" }, Object.entries(one.starts).map(([start, text]) => el("li", {},
        el("button", { type: "button", onclick: () => birth({ world, land: one.key, start }) }, el("strong", {}, STARTS[start].name), el("span", {}, text))))));
  };
  /** A beginning that somebody has written for a few friends: whoever presses the button begins it for all of them. */
  const tale = one => {
    const wrong = el("p", { className: "wrong", role: "alert" }), begins = button("Begin", async () => {
      begins.disabled = true;
      begins.textContent = "The first morning is being written";
      try { await call(`/tales/${one.key}`, {}); await route(); } catch (problem) { wrong.textContent = problem.message; begins.disabled = false; begins.textContent = "Begin"; }
    }, "primary");
    return el("article", { className: "door-text" }, el("h2", {}, one.title), el("p", {}, one.line), wrong, begins,
      el("p", { className: "muted" }, `For ${new Intl.ListFormat("en").format(one.heroes)}, in a world of their own. Afterwards they stand under “Go on with a life”, and each player opens their own.`));
  };
  page.replaceChildren(
    ...home.tales.map(tale),
    ...(living.length ? [el("section", { className: "lives" }, el("h1", {}, "Go on with a life"), el("ul", {}, living.map(life)))] : []),
    el("section", { className: "doors" },
      el(living.length ? "h2" : "h1", {}, living.length ? "Begin another" : "Where are you born?"),
      el("p", { className: "muted" }, known ? `In the world you have been playing in: the reign of ${world.reign}, ${day(world)}. You can change to a new world on the next page.` : `In a new world: the reign of ${world.reign}, ${day(world)}.`),
      el("div", { className: "door-row" }, home.regions.map(land))),
    ...(dead.length ? [el("section", { className: "lives the-dead" }, el("h2", {}, "The dead"), el("ul", {}, dead.map(life)))] : []),
    el("details", { className: "credits" }, el("summary", {}, "Credits"), el("p", {}, "This work includes material from the System Reference Document 5.2.1 (“SRD 5.2.1”) by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode. Many of the animals in this world are built on it.")));
  scrollTo(0, 0);
}

// The birth: a mortal drawn at random, on the form every candidate carries

const COST = { 8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9 }, POINTS = 27;

const again = id => { location.hash = `again-${id}`; };

function faceBox(land, person, face, keep) {
  const draw = () => box.replaceChildren(...face?.picture ? [el("img", { src: face.picture, alt: "" })] : ["Give them a face", el("small", {}, "Click to paint or upload")]);
  const save = async made => { await keep(made); face = made; draw(); };
  const box = button("", () => {
    const { name, lean, age, born, wears } = person();
    const look = face?.look ?? `${[`A ${lean === "f" ? "woman" : "man"} of ${age}`, born?.sign || born?.likeness, wears].filter(Boolean).join(", ")}.`;
    openPictureDialog({ info: { summary: { name }, picture_url: face?.picture, token_circle: face?.circle, token_look: look.slice(0, 500) },
      keeps: { paint: request => call("/face", { ...request, land }), save, remove: () => save(null) } });
  }, "face-box");
  box.title = "Edit picture and token";
  draw();
  return box;
}

/** One life, whose scores the player may buy anew. ``spent``: the scores already bought, kept when only the background changes. ``past``: the dead one whose soul wakes in it.
 * ``born`` and ``core``: what the player wants them to be born as, kept from slip to slip.
 * ``gate``: the house they want to enter. ``start``: one of STARTS, or the party to walk over to. ``drawn``: the life on the slip, if it is not a new one. ``who``: what the player has written about them. ``before``: the page as it was before the game master wrote on it. */
async function birth({ world, land, gate = land, background = "", spent = null, past = null, start = "trial", born = {}, core = null, face = null, drawn = null, who = "", before = null }) {
  const { houses, tribe, tribes, starts: beginnings } = home.regions.find(one => one.key === land);
  const besideWhom = value => home.lives.find(one => String(one.party) === value && one.region === land && one.world === world.number);
  const at = value => besideWhom(value)?.sect || (["trial", "school"].includes(value) ? gate : land);
  const friend = besideWhom(start);
  if (!friend && !beginnings[start]) start = "trial";
  const how = friend ? friend.school ? "school" : "trial" : start, house = at(start);
  const [slipped, latest] = drawn ? [drawn, home] : await Promise.all([call(`/draw?region=${encodeURIComponent(house)}&world=${world.number}${background ? `&background=${encodeURIComponent(background)}` : ""}`), call("")]);
  home = latest; world = home.worlds.find(one => one.number === world.number);  // a friend may have begun a life since the page was loaded
  let { bought, rise, rises, ...life } = structuredClone(slipped);
  if (!drawn) Object.assign(life, { born: { ...born, ...life.signs[born.people] && { sign: life.signs[core ? "house" : born.people] } } }, core && { core });
  document.body.dataset.view = "birth";
  const paper = STARTS[how], anew = more => birth({ world, land, gate, background: kinds.value, past, start: beside.value, born: life.born, core: life.core, who: own(), face, ...more });
  const name = el("input", { id: "name", value: life.name, maxLength: 40, autocomplete: "off", spellcheck: false });
  const beside = el("select", { id: "beside", onchange: async () => {
    await anew({ spent, ...at(beside.value) === house && { drawn: onSlip(), who: told.value.trim(), before } });
    page.querySelector("#beside").focus({ preventScroll: true });
  } }, past ? el("option", { value: "trial" }, "Alone") : Object.keys(beginnings).map(value => el("option", { value, selected: value === start }, STARTS[value].name)),
    home.lives.filter(one => one.world === world.number && one.region === land && one.state !== "dead" && (one.trial === "waiting" || !past && one.school)).map(one => el("option", { value: one.party, selected: String(one.party) === start }, `Beside ${one.name}`)));
  const kinds = el("select", { id: "background", onchange: () => anew({ spent }) }, el("option", { value: "" }, "Any background"),
    home.backgrounds.map(one => el("option", { value: one, selected: one === background }, one)));
  const lands = el("select", { id: "land", onchange: event => anew({ spent, land: event.target.value, gate: event.target.value }) }, home.regions.map(one => el("option", { value: one.key, selected: one.key === land }, one.name)));
  const worlds = el("select", { id: "world", onchange: event => anew({ spent, world: home.worlds[event.target.value], start: STARTS[beside.value] ? beside.value : "trial" }) }, home.worlds.map((one, at) => el("option", { value: at, selected: one === world }, at ? `${one.reign}, ${day(one)}` : "A new world")));
  const sex = el("select", { id: "sex" }, [["f", "Woman"], ["m", "Man"]].map(([value, text]) => el("option", { value, selected: value === life.lean }, text)));
  const age = el("select", { id: "age", ariaLabel: "Age" }, Array.from({ length: 84 }, (_, more) => el("option", { value: 16 + more, selected: 16 + more === life.age }, 16 + more)));
  const told = el("textarea", { id: "who", rows: 6, maxLength: 3000, value: who || life.who || "", placeholder: "Looks, temper, habits, history. A few words are enough.", oninput: () => { write.textContent = offer(); } });
  const untouched = () => before && told.value === life.who;
  const own = () => untouched() ? before.who : told.value.trim();  // what the game master wrote belongs to one slip only
  const offer = () => untouched() ? "Write it differently" : told.value.trim() ? "Let the game master fill it out" : "Let the game master write it";
  const now = () => ({ ...life, name: name.value.trim() || life.name, lean: sex.value, age: Number(age.value), start: how }), onSlip = () => ({ ...now(), bought, rise, rises });
  /** One question about what they were born as. Every answer changes the slip. */
  const being = (id, label, none, chosen, take) => el("label", { htmlFor: id }, label, el("select", { id, onchange: async event => {
    const { core, ...rest } = life, value = event.target.value;
    life = { ...rest, ...take(value, core) };
    await anew({ spent, drawn: onSlip(), who: told.value.trim(), before });
    page.querySelector(`#${id}`).focus({ preventScroll: true });
  } }, none && el("option", { value: "" }, none), home.born[id].filter(one => one.id !== "Human").map(one => el("option", { value: one.id, selected: one.id === chosen }, one.name))));
  const { people, hunger } = life.born ||= {}, thirst = hunger && { hunger }, called = (kind, id) => home.born[kind].find(one => one.id === id);
  const beings = [being("people", "People", "Human", people, value => ({ born: { ...thirst, ...value && { people: value, ...life.signs[value] ? { sign: life.signs[value] } : { likeness: home.born.likeness[0].id } } } })),
    life.born.likeness && being("likeness", "Likeness", "", life.born.likeness, value => ({ born: { ...thirst, people, likeness: value } })),
    people === "Yao" && being("core", "Core from birth", "None", life.core?.id, value => ({ born: { ...life.born, sign: life.signs[value ? "house" : "Yao"] }, ...value && { core: { id: value } } }))];
  const devil = el("details", { open: !!hunger }, el("summary", {}, "An unusual birth"),
    el("p", {}, "A devil lives on something of other people’s, the last word for example, and goes hungry without it. It makes nobody stronger. It comes up all the time, and it changes how the whole game is played. An ordinary life is the better one to begin with."),
    being("hunger", "Devil's hunger", "None", hunger, (value, core) => { const { hunger, ...others } = life.born; return { born: { ...others, ...value && { hunger: value } }, ...core && { core } }; }));
  const write = button(offer(), async () => {
    const from = untouched() ? before : { world, land, gate, background, past, drawn: onSlip(), who: own() };
    write.disabled = begin.disabled = other.disabled = told.readOnly = true;
    write.textContent = "The game master is writing";
    try {
      const made = await call("/who", { life: { ...from.drawn, start: now().start }, text: from.who, world: world.number });
      await birth({ ...from, spent, face, start, background: background && made.background, drawn: made, who: "", before: from });
    } catch (problem) { wrong.textContent = problem.message; write.disabled = other.disabled = told.readOnly = false; write.textContent = offer(); settle(); }
  });
  const wrong = el("p", { className: "wrong", role: "alert" });
  const starts = past ? "Open your eyes" : "Begin this life";
  const begin = button(starts, async () => {
    slip.classList.add("stamped");
    begin.disabled = other.disabled = true;
    if (Number(beside.value)) begin.textContent = "Walking over to them";
    try {
      const [made] = await Promise.all([call("/lives", { face, life: { ...now(), who: told.value.trim() }, party: Number(beside.value) || null, past: past?.id, world: world.number }), new Promise(done => setTimeout(done, 700))]);
      location.hash = made.player;
    } catch (problem) { wrong.textContent = problem.message; begin.disabled = other.disabled = false; begin.textContent = starts; slip.classList.remove("stamped"); }
  }, "primary");
  const other = button(past ? "Look for another body" : "Draw another life", () => anew({ face: null }));
  const field = (label, value) => el("div", {}, el("dt", {}, label), el("dd", {}, value));
  const slip = el("section", { className: "slip", ariaLabel: paper.slip },
    el("div", { className: "slip-name" }, faceBox(land, now, face, made => { face = made; }),
      el("div", { lang: "zh-Hant", ariaHidden: "true" }, signs(life.hanzi))),
    el("div", { className: "slip-form" },
      el("h2", {}, paper.slip),
      el("label", { htmlFor: "name" }, "Name", name), life.meaning && el("p", { className: "slip-meaning" }, `Means ${life.meaning}`),
      el("dl", {}, field("Age", age), field("Trade", life.background), people && field("People", `${people}, ${life.born.sign || life.born.likeness}`), field("From", life.home[0].toUpperCase() + life.home.slice(1)), life.born.likeness && field("What shows", called("likeness", life.born.likeness).text), life.core && field("Born with a Demonic Core", `${called("core", life.core.id).name}: ${called("core", life.core.id).text}`), hunger && field("A devil's hunger", `${hunger}. ${called("hunger", hunger).text}`), field(paper.reason, how === "school" ? life.place : life.reason), start === "town" && field("Why no sect", life.against), field("Family", life.kin), field("Dated", `${day(world)}, ${world.reign}`)),
      el("div", { className: "seal", lang: "zh-Hant", ariaHidden: "true" }, signs(paper.seal))));
  if (spent) Object.assign(bought, spent);
  const mod = score => { const bonus = Math.floor((score - 10) / 2); return bonus < 0 ? `−${-bonus}` : `+${bonus}`; };
  const left = el("p", { className: "points", role: "status" }), hp = field("Hit points", "");
  const buy = (key, by) => { bought[key] += by; spent = bought; settle(); };
  const rows = Object.keys(life.abilities).map(key => ({ key, bonus: el("strong"), score: el("span"),
    more: el("button", { type: "button", ariaLabel: `Raise ${key}`, onclick: () => buy(key, 1) }, "+"), less: el("button", { type: "button", ariaLabel: `Lower ${key}`, onclick: () => buy(key, -1) }, "−") }));
  const pairs = rises.flatMap((one, at) => rises.slice(at + 1).map(other => [`${one} ${other}`, `+1 ${one}, +1 ${other}`]));
  const lifts = el("select", { id: "rise", onchange: event => { rise = event.target.value; settle(); } }, [...rises.map(one => [one, `+2 ${one}`]), ...pairs].map(([value, text]) => el("option", { value, selected: value === rise }, text)));
  /** Everything the points and the background's increase decide: the scores, the hit points, and what can still be bought. */
  function settle() {
    const free = POINTS - Object.values(bought).reduce((sum, score) => sum + COST[score], 0);
    left.textContent = free === 1 ? "1 point left" : `${free} points left`;
    begin.disabled = free > 0;
    for (const { key, bonus, score, more, less } of rows) {
      life.abilities[key] = bought[key] + (key === rise ? 2 : Number(rise.split(" ").includes(key)));
      bonus.textContent = mod(life.abilities[key]);
      score.textContent = life.abilities[key];
      more.disabled = !(COST[bought[key] + 1] - COST[bought[key]] <= free);
      less.disabled = bought[key] === 8;
    }
    hp.lastChild.textContent = Math.max(1, 6 + Math.floor((life.abilities.CON - 10) / 2));
  }
  settle();
  const chosen = houses.find(one => one.house === house), whose = one => `A ${one.size} ${one.order} at ${one.town}. It teaches ${new Intl.ListFormat("en").format(one.ways)}.`;
  /** Every house of the land that takes new people, the largest first: the sects and orders, or the great families, as the land calls them. */
  const look = () => {
    const kin = one => ["clan", "kin", "line"].includes(one.order), halves = [houses.filter(one => !kin(one)), houses.filter(kin)], list = el("ul", {}), which = el("div", { className: "act-row" });
    const show = half => {
      which.replaceChildren(...halves.filter(all => all.length).map((all, at) => button(`${all.length} ${all.length === 1 ? all[0].order : tribes[at]}`, () => show(at))));
      which.children[half].ariaPressed = "true";
      list.replaceChildren(...["vast", "great", "middling", "small"].flatMap(size => halves[half].filter(one => one.size === size)).map(one => el("li", {}, el("button", { type: "button", ariaPressed: String(one === chosen), onclick: () => { over.close(); anew({ spent, gate: one.house }); } },
        el("strong", {}, one.sect), el("span", {}, one.known), one.entry && el("span", {}, one.entry), el("span", { className: "muted" }, whose(one))))));
      over.scrollTop = 0;
    };
    const over = el("dialog", { className: "gates", ariaLabel: `The ${tribe}s of this land` },
      el("div", { className: "gates-head" }, el("h2", {}, `${houses.length} ${tribe}s take new people`), button("Close", () => over.close(), "quiet"), which), list);
    show(Number(kin(chosen)));
    over.addEventListener("close", () => over.remove());
    document.body.append(over); over.showModal();
  };
  const door = chosen && (how === "trial" || how === "school") && el("section", { className: "birth-gate" },
    el("h2", {}, chosen.sect), el("p", { className: "muted" }, whose(chosen)), el("p", { className: "birth-line" }, chosen.known), chosen.entry && el("p", {}, chosen.entry), el("p", {}, chosen.creed), how === "trial" && el("p", {}, el("strong", {}, "The trial. "), chosen.trial),
    el("details", {}, el("summary", {}, `Who leads it: ${chosen.head.name}, ${chosen.head.title}`), el("p", {}, chosen.head.fame), el("p", {}, el("strong", {}, "The one law. "), chosen.law)),
    !friend && houses.length > 1 && button(`Look at all ${houses.length} ${tribe}s`, look));
  page.replaceChildren(el("section", { className: "birth" },
    el("div", { className: "birth-head" }, ...past ? [el("h1", {}, `You were ${past.name}`), el("p", {}, "You drank the bowl of forgetting and spilled all of it. Whoever is on this slip died tonight, and nobody has covered the face yet. You will remember everything and carry nothing. The 27 points in the six scores are yours to move.")]
      : [el("h1", {}, paper.head), el("p", {}, `${paper.text} Take the life on the slip, draw another, or write under it who you want to be. The 27 points in the six scores are yours to move.`)]),
    el("div", { className: "birth-how" }, el("label", { htmlFor: "land" }, "Land", lands), el("label", { htmlFor: "background" }, "Background", kinds), el("label", { htmlFor: "sex" }, "Sex", sex), ...beings, el("label", { htmlFor: "beside" }, "Start", beside), !past && el("label", { htmlFor: "world" }, "World", worlds)),
    door,
    slip,
    el("div", { className: "birth-who" }, el("label", { htmlFor: "who" }, past ? "Who they were" : "Who you are", told), el("div", {}, write, before && button("Undo", () => birth({ ...before, spent, face, start }), "quiet"))),
    el("div", { className: "birth-facts" },
      el("div", { className: "points-row" }, left, button("Set all to 8", () => { for (const { key } of rows) bought[key] = 8; spent = bought; settle(); }, "quiet")),
      el("ul", { className: "scores" }, rows.map(({ key, bonus, score, more, less }) => el("li", {}, el("span", {}, key), more, bonus, score, less))),
      el("p", { className: "points-how" }, "A step up to 13 costs 1 point, to 14 or 15 it costs 2. All 27 have to be spent before the life begins."),
      el("label", { htmlFor: "rise" }, `${life.background} adds`, lifts),
      el("dl", {}, hp, field("Trained in", life.trained.join(", ")),
        field(`Insight: ${life.insight.name}`, life.insight.text), field(land === "ocean" ? "What the net brought up" : "Carries", life.equipment.join(", ")), field(`${land === "ocean" ? "Still in your hand" : "From home"}: ${life.keepsake.name}`, life.keepsake.text)),
      devil),
    el("div", { className: "birth-act" }, wrong, other, begin)));
  if (drawn) write.focus({ preventScroll: true }); else scrollTo(0, 0);
}

// The play page

/** The whole view of a life, unless another one has been opened in the meantime. */
async function see(player, mine) {
  const seen = await call(`/lives/${player}`).catch(() => { if (mine === playing) location.hash = ""; });
  if (mine !== playing || !seen) return false;
  view = seen;
  return true;
}

async function play(player) {
  const mine = ++playing;
  older = []; card = null; painted.clear(); sending = false;
  if (!await see(player, mine)) return;
  showMasters(view.world);
  tab = "you";
  document.body.dataset.view = "play";
  const box = el("textarea", { id: "say", rows: 1, placeholder: "What do you do?", ariaLabel: "What you do or say", enterKeyHint: "send", oninput: grow, onfocus: () => fold(false),
    onkeydown: event => { if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); send("you"); } } });
  page.replaceChildren(
    el("section", { className: "story", id: "story" }, el("div", { className: "scroll", id: "scroll" }, el("div", { className: "lines", id: "lines" }), el("div", { className: "now", id: "now" }), el("div", { className: "choices", id: "choices" }), el("div", { id: "rest" })),
      el("div", { className: "act folded", id: "act" }, el("div", { id: "reader", hidden: true }), el("div", { id: "hail" }), el("p", { id: "trial", hidden: true }), el("p", { className: "wrong", id: "wrong", role: "alert" }), el("p", { className: "thinking", id: "next", role: "status", hidden: true }, "A friend is being answered. Your words come next."), el("div", { id: "instead", hidden: true }), el("form", { id: "composer", onsubmit: event => { event.preventDefault(); send("you"); } }, box,
        el("div", { className: "act-row" }, el("button", { type: "button", id: "fold", ariaLabel: "Open the box to write in", onclick: () => document.querySelector(".folded") ? box.focus() : fold(true) }, icon("back")), button("Ask the game master", () => send("ask"), "quiet"), el("button", { type: "button", id: "climb", onclick: () => send("climb", "") }, icon("bell"), "Take the trial"), el("button", { className: "primary" }, "Act"))))),
    el("aside", { className: "side", id: "side", ariaLabel: "Character, place and journal" }));
  const scroll = document.querySelector("#scroll"), keep = new ResizeObserver(() => { if (follows && mine === playing) follow(); });
  scroll.addEventListener("scroll", () => {  // where the text got shorter the browser itself goes up to its end, and that is nobody reading
    follows = Math.abs(scroll.scrollTop - held) < 8 || scroll.scrollTop < held && scroll.scrollTop > scroll.scrollHeight - scroll.clientHeight - 2;
  });
  for (const each of [scroll, ...scroll.children]) keep.observe(each);
  show(); follow();
  if (wide.matches) box.focus();
  let seen = -1, latest;
  while (mine === playing) {
    let live;
    try { live = await call(`/lives/${player}/live?seen=${seen}`); } catch { await new Promise(done => setTimeout(done, 1000)); continue; }
    if (mine !== playing) return;
    if (live.turn === seen) continue;
    const settled = seen >= 0 && (!live.busy || live.who !== view.you.id && live.who !== telling);  // a friend may begin before this page has seen the end of what came first
    seen = live.turn;
    if (live.busy && !settled && live.who !== view.you.id) continue;  // nothing of it is told here before it has happened
    if (settled) wrong("");
    if (live.error) { wrong(live.error); if (live.lost && !box.value) { box.value = live.lost; grow(); } }
    if (settled) {
      const before = view.fight?.match, last = view.lines.at(-1)?.id || 0;
      if (!await see(player, mine)) return;
      show();
      const fresh = taste.every && view.lines.find(line => ["gm", "look"].includes(line.kind) && line.id > last);
      if (fresh) read(fresh.id);
      if (view.fight?.match && !before && view.fight.mine !== null) board();
    }
    if (latest !== undefined && live.picture && live.picture !== latest) hail(live.picture);
    latest = live.picture || 0;
    now(live);
  }
}

function grow() { const box = document.querySelector("#say"); box.style.height = "auto"; box.style.height = `${box.scrollHeight + 2}px`; }
/** On a phone the composer is a strip under the story. It opens like the keyboard, when one wants to write, and folds when that is done. */
function fold(small) {
  document.querySelector("#act").classList.toggle("folded", small);
  document.querySelector("#fold").ariaLabel = small ? "Open the box to write in" : "Make the box small";
}
function wrong(text) { document.querySelector("#wrong").textContent = text; }

/** Put the player's newest turn at the top of the view. Its text then stays still while the rest of it comes in below. What friends do comes in below it too, and the view goes down only as far as it takes to read that. */
function follow() {
  const box = document.querySelector("#scroll"), rest = document.querySelector("#rest"), y = one => one.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
  const told = [...document.querySelectorAll("#lines > :is(.passage, .aside-answer)")], last = told.at(-1), own = telling === view.you.id && document.querySelector("#now").firstElementChild || told.findLast(one => !one.theirs) || last;
  if (!own) return;
  const top = start => {
    while (start.previousElementSibling?.matches(".said, .roll, .landscape, .arrive:has(+ .landscape)")) start = start.previousElementSibling;
    return y(start) - 16;
  };
  const at = last ? Math.max(top(own), Math.min(top(last), y(rest) - box.clientHeight)) : top(own);
  rest.style.height = `${Math.max(0, at + box.clientHeight - y(rest))}px`;
  box.scrollTop = at;
  held = box.scrollTop; follows = true;
}

async function send(kind, text = document.querySelector("#say").value.trim()) {
  if (sending) return;
  const box = document.querySelector("#say");
  if (!text && (kind === "you" || kind === "ask")) return box.focus();
  wrong("");
  if (!wide.matches) { box.blur(); fold(true); lower(); } // the answer needs the room the keyboard or the sheet takes
  const mine = playing, next = document.querySelector("#next");
  next.hidden = !telling || telling === view.you.id; // while a friend is being answered, this waits and comes next
  sending = true; still();
  const marked = kind === "you" ? document.querySelector("[data-decision], #rise")?.marked() : undefined;
  const refused = await call(`/lives/${view.you.id}/turn`, { text, kind, marked }).then(() => "", problem => problem.message);
  if (mine !== playing) return;
  next.hidden = true; sending = false; still();
  if (refused) return wrong(refused);
  box.value = ""; grow(); follow();
  document.querySelector("#hail").replaceChildren();
}

/** Nobody does two things at once: the buttons and the choices rest while your own turn is on its way, waits for a friend's or is being told. */
let telling = 0, sending = false;
function still() {
  for (const each of document.querySelectorAll("#composer button:not(#fold), #instead button")) each.disabled = sending || telling === view.you.id;
  document.querySelector("#choices").inert = sending;
}

/** Put words in the composer for the player to finish. */
function suggest(text) {
  const box = document.querySelector("#say");
  box.value = text; grow(); box.focus(); box.setSelectionRange(text.length, text.length);
  lower();
}

function show() {
  const at = document.activeElement;  // whoever is typing goes on where they were
  document.querySelector("#lines").replaceChildren(...(view.more && !older.done ? [button("Show what came before", before, "quiet")] : []), ...drawn([...older, ...view.lines]), view.elapsed && el("p", { className: "arrive" }, view.elapsed));
  rail(); composer(); choices(); side();
  if (at.isConnected) at.focus({ preventScroll: true });
}

/** What the game master offers after the last passage. Typing something else always works. */
function choices() {
  if (view.you.played_by) return document.querySelector("#choices").replaceChildren();
  if (view.game) return document.querySelector("#choices").replaceChildren(el("strong", {}, view.game.score), ...view.game.moves.map(text => button(view.game.beats[text] ? text + " · beats " + view.game.beats[text] : text, () => send("you", text), "choice")));
  const last = view.lines.findLast(line => line.kind === "gm"), named = id => view.others.find(one => one.id === id)?.name, to = last?.data?.to;
  const offered = !document.querySelector("#composer").hidden && last?.data?.choices || [], asked = view.you.question;
  const controls = el("div", { className: "act-row" },
    view.delves.here && upright() && !view.fight && openings(view.delves),
    !view.delves.here && offered.length > 0 && !asked && view.lines.findLast(line => line.kind === "gm" || line.kind === "look" && line.who === view.you.id).kind === "gm" && button("Take a good look around", () => send("look", ""), "quiet"),
    view.arts && !view.you.awakened && button("What can I do?", aboutYou, "quiet"),
    view.lines.length > 0 && button("What happened today?", today, "quiet"),
    view.skip && button("Let time go by until something happens", () => send("skip", ""), "quiet"));
  document.querySelector("#choices").replaceChildren(...(view.offer ? [same(`way ${view.you.id} ${view.offer.ways.map(one => one.name)}`, reading)] : "open" in view.you ? [same(`form ${view.you.id}`, forming)] : [view.great?.lot && bidding(), blind(), signboard(), asked?.number === 1 && el("p", {}, `${view.you.school ? "This is the lesson before the waking." : view.you.way ? "Something in you has opened, and it has the shape of everything you did." : "It is over. Someone has written down everything you did."} What you answer now decides which Ways come to you.`), asked && el("p", {}, `Question ${asked.number} of ${asked.of}. `, el("strong", {}, asked.text)), ...(!view.fight && !document.querySelector("#composer").hidden ? view.search.map(one => button(`Search ${one.name}`, () => send("search", String(one.id)), "choice")) : []), (to === view.you.id ? named(last.who) : named(to)) && !document.querySelector("#composer").hidden && el("p", { className: "muted" }, to === view.you.id ? `${named(last.who)} is waiting for what you say.` : `It is for ${named(to)} to answer. You can wait for that, or do something else.`), ...offered.map(text => button(text, () => send("you", text), "choice")), controls.childElementCount && controls, recap.of === sofar() && recap.card, view.you.awakened && waking(), calm() && view.journal?.fight.length && same(`saw ${view.you.id} ${JSON.stringify(view.journal.fight)}`, sights)].filter(Boolean)));
  document.querySelector("#say").placeholder = asked || view.standing?.errand?.problem ? "Or say it in your own words" : offered.length ? "Or do something else" : "What do you do?";
}

/** Where they are and what they did today, for whoever has looked away from the story. It is no move, and the answer stands until something new has happened. */
let recap = {};
const sofar = () => `${view.you.id} ${view.lines.at(-1)?.id}`;
async function today() {
  if (recap.of !== sofar()) {
    const mine = recap = { of: sofar(), card: el("section", { className: "aside-answer today", role: "status" }, el("p", { className: "thinking" }, "Reading back over the day.")) };
    choices();
    call(`/lives/${view.you.id}/today`).then(({ now, did, open }) => mine.card.replaceChildren(el("h3", {}, "What happened today"), ...prose(now),
      el("ul", {}, did.map(([when, what]) => el("li", {}, el("strong", {}, `${when}. `), what))), ...open.length ? [el("p", {}, el("strong", {}, "Still open")), el("ul", {}, open.map(one => el("li", {}, one)))] : []),
    problem => { mine.of = ""; mine.card.replaceChildren(el("p", { className: "wrong" }, problem.message)); }).then(() => mine.card.scrollIntoView({ block: "nearest" }));
  }
  follows = false;
  recap.card.scrollIntoView({ block: "nearest" });
}

/** What the button says that hands a fight on the board over to the game: everybody gives only their own character, and then those whose players have left. */
const lets = ({ over, given, hands }) => over ? "Go on" : hands ? given ? `Let the game play ${hands} too` : "Let the game play for me" : "Let the rest play out";

/** Somebody is about to go at somebody, or already does: the player fights on the board, has the game play it out, looks on or steps in. */
function blows() {
  const { sides, names, mine, friend, beside, aside, joins, bout, sprung, bet, waits, laid, match, over, given, hands } = view.fight, hall = view.halls.find(one => one.now), does = (text, how, looks) => button(text, () => send("fight", how), looks), rest = text => does(text, ""), enter = joins.map(side => does(waits ? `Stand with ${waits}` : `Step in for ${names[side]}`, String(side), side === friend ? "primary" : ""));
  if (friend) enter.reverse();
  return el("section", { className: "blows" }, el("p", {}, el("strong", {}, mine === null ? `${sides[0]}, against ${sides[1]}. ` : `${beside && `With ${beside}, against `}${sides[1 - mine]}. `), view.fight.sign, " ", sprung.trim(), " ", !over && !match && aside && `${aside} `, over ? "The fight is over." : bout ? view.fight.call : "In earnest: whoever goes down may die.", view.great?.strong ? ` Push ${view.great.number} of ${view.great.of}: ${view.great.left[0]} of ${view.great.strong[0]} stand with ${mine === null ? waits : "you"}, ${view.great.left[1]} of ${view.great.strong[1]} against ${mine === null ? "them" : "you"}.` : view.great?.prize && view.great.of ? ` Round ${view.great.number} of ${view.great.of}, for the ${view.great.prize.name}.${(view.great.meets || []).filter(one => one.round > view.great.number).map(one => ` You and ${one.name} can meet in round ${one.round}.`).join("")}` : hall ? ` Bout ${hall.now} of 2, for the signboard.` : view.you.cave ? ` For the cave ${view.you.cave.event}.` : "", given && hands && ` The game plays for you now, and it goes on when ${hands} is done on the board.`, waits && ` It begins when ${waits} is ready.`, laid && bet && ` You have ${laid[1]} ${bet.unit} on ${names[laid[0]]}.`),
    el("div", { className: "act-row" }, ...waits ? match && !over && mine !== null ? [button("Go to the board", board, "primary")] : enter : over ? [rest(lets(view.fight))] : mine === null ? match ? [] : friend === null ? [does("Watch", "", "primary"), ...enter] : [...enter, rest("Let it play out")] : match ? [button("Go back to the board", board, "primary"), rest(lets(view.fight))] : [does("Fight on the board", "board", "primary"), rest("Quick battle")], view.great?.enters && button("Put your name down too", () => send("bouts", ""))),
    mine !== null && !waits && !over && !match && el("p", { className: "muted" }, "In a quick battle you stay here: the game fights it out for you by the same rules, and you read how it went."), bet && wager(names, bet, waits));
}

/** Money on one of two others, before they begin. */
function wager(names, { unit, has, pays }, waits) {
  const stake = el("input", { id: "stake", type: "number", min: 1, max: has, required: true, inputMode: "numeric" });
  return el("details", {}, el("summary", {}, waits ? "Bet on it" : "Watch with a bet on it"), el("form", { className: "blows", onsubmit: event => event.preventDefault() },
    el("label", { htmlFor: "stake" }, `How much, of your ${has} ${unit}, and on whom?`), stake,
    el("div", { className: "act-row" }, ...names.map((name, side) => button(`${name}, pays ${pays[side]} for 1`, () => stake.reportValidity() && (waits ? send("you", `I put ${stake.value} ${unit} on ${name}.`) : send("fight", `bet ${side} ${stake.value}`)))))));
}

/** What is being sold right now. Whoever names the most has it, for a little more than the next one was ready to pay. */
function bidding() {
  const { name, lot, asked, unit, has, number, of, most: mine, named, waits } = view.great;
  const shown = el("details", {}, el("summary", {}, el("strong", {}, lot.name), `, number ${number} of ${of} in ${name}`), ...lines(lot.text));
  if (!unit) return el("section", { className: "blows" }, shown, el("p", { className: "muted" }, "This sale is held for others, and you can only look on."));
  if (mine !== null) return el("section", { className: "blows" }, shown, el("p", {}, `You go up to ${mine} ${unit}. It waits until ${waits.join(" and ")} ${waits.length > 1 ? "have" : "has"} said how far they go.`), el("div", { className: "act-row" }, button("Don't wait for them", () => send("bid", String(mine)))));
  const most = el("input", { id: "most", type: "number", min: asked, max: has, required: true, inputMode: "numeric", placeholder: asked });
  return el("form", { className: "blows", onsubmit: event => { event.preventDefault(); send("bid", most.value); } }, shown,
    el("label", { htmlFor: "most" }, `The most you would pay. It opens at ${asked} ${unit}, and you have ${has}.${named.length ? ` ${named.join(" and ")} ${named.length > 1 ? "have" : "has"} already said how far they go.` : ""}`),
    el("div", { className: "act-row" }, most, el("button", { className: "primary", disabled: has < asked }, "Bid"), button("Let it go", () => send("bid", "0"))));
}

const bought = (text, { can, text: price }, act) => { const one = button(`${text}, ${price}`, act); one.disabled = !can; return one; };

/** The Stone Yard: a stone under the saw, or those on the blocks today. What is in them shows when they are cut. */
function blind() {
  const { under, bench } = view.stones || {};
  if (under) return el("section", { className: "blows" }, el("p", {}, el("strong", {}, `${under.name}, cut a hand deep. `), `You paid ${under.paid} for it.`), el("p", {}, under.window),
    el("div", { className: "act-row" }, button("Cut on", () => send("cut", ""), "primary"), under.by ? button(`Sell it to ${under.by} for ${under.offer}`, () => send("deal", "")) : null));
  if (bench?.length) return el("details", { className: "blind" }, el("summary", {}, el("strong", {}, "Blind stones"), `, ${bench.length} on the blocks today`), el("ul", { className: "plain" }, bench.map(one => el("li", { className: "entry" },
    el("strong", {}, one.name), el("p", {}, `${one.look}. ${one.seen}.`.replace(/^./, start => start.toUpperCase())), el("p", { className: "muted" }, `${one.bed}: ${one.about}`.replace(/^./, start => start.toUpperCase())), bought("Buy it", one.cost, () => send("stone", one.name))))));
}

/** What the others did in the last fight, and the one thing that the player wants to have seen. */
function sights() {
  const { fight, twice } = view.journal, one = pick("What do you think back on?", fight.map(each => ({ key: each.said, name: `${each.name}, by ${each.who}`, means: `${each.about} To see how it is done: Cultivation against ${each.dc}.` })));
  return el("details", { className: "blind" }, el("summary", {}, el("strong", {}, "What you saw in the fight"), `, ${fight.length === 1 ? "one thing" : `${fight.length} things`} that you cannot do`),
    el("div", { className: "entry" }, el("p", { className: "muted" }, `You can go through the fight again for an hour and try to see how one of these is done. It seldom comes to anything, and you have one try for each fight.${twice ? " You roll twice and keep the better one." : ""} All of them stand in your journal, and there may be manuals on them.`),
      one, button("Think back on it", () => send("ponder", one.chosen))));
}

/** The board lies over the story. When the fight there is over, the button at its top goes on with the story. */
function board() {
  const { names, mine: side, match, actor } = view.fight, mine = playing, title = el("strong", {}, `Against ${names[1 - side]}`), seat = `story-${view.you.id}`;
  createViewerStore({ viewId: seat, storage: sessionStorage }).bindPlayer(match, [actor]); // the board need not ask who plays whom
  const on = button(lets(view.fight), () => { shut(); send("fight", ""); });
  const cover = el("section", { id: "board", ariaLabel: "The board" }, el("header", {}, title, on, button("Leave the board", shut)),
    el("iframe", { title: "The board", src: `/tabletop?match=${match}&view=${seat}` }));
  history.pushState("board", "");
  document.body.append(cover);
  const look = async () => {
    const { fight } = await call(`/lives/${view.you.id}`);
    if (mine !== playing || !cover.isConnected) return cover.remove();
    if (!fight) return shut();  // a friend has gone on with the story
    on.textContent = lets(fight);
    if (fight.over) { title.textContent = "The fight is over"; on.className = "primary"; on.nextSibling.remove(); }
    else setTimeout(look, 2000);
  };
  setTimeout(look, 2000);
}
const shut = () => history.back(); // the browser's own Back closes the board as well, and a picture

/** A list to choose one thing from, with what it means under it. ``fill`` gives it its rows and keeps the choice if it is still there. */
function pick(label, rows, change = () => {}) {
  const box = el("select", { onchange: () => { say(); change(); } }), title = el("span", {}, label), means = el("span"), all = el("label", { className: "pick" }, title, box, means);
  const say = () => means.replaceChildren(rows.find(one => one.key === box.value)?.means || "");
  all.fill = (fresh, name = label) => {
    const kept = box.value;
    rows = fresh; title.textContent = name; all.hidden = !rows.length;
    box.replaceChildren(...rows.map(one => el("option", { value: one.key, selected: one.key === kept }, one.name)));
    say();
  };
  Object.defineProperty(all, "chosen", { get: () => box.value });
  all.fill(rows);
  return all;
}
const asked = art => art.asks.map(one => ({ key: one.id, name: one.name, means: one.text }));  // an art that leaves something to whoever learns it
/** The art that a new Way begins with, and what it leaves open of the Way. */
function begins(firsts) {
  const of = pick("Of these, yours", []), fits = () => of.fill(firsts.filter(one => one.key === art.chosen).flatMap(asked));
  const art = pick("The art it begins with", firsts.map(each => priced(each)), fits), all = el("div", {}, art, of);
  fits();
  return Object.defineProperty(all, "chosen", { get: () => [art.chosen, of.chosen].filter(Boolean).join("=") });
}
const priced = (one, pool = paid(one), from = "") => ({ key: one.key, name: from ? `${one.name}, of the ${from}` : one.name, means: `${one.cost ? `It takes ${one.cost} ${pool}. ` : ""}${one.inward ? `${one.inward} ` : ""}${one.about}` });

/** Each Way can take one lasting version. The arts chosen alongside it must still be open. */
function versions(rows, change) {
  const all = el("div"), picks = new Map();
  const chosen = () => [...picks.values()].map(box => box.chosen).filter(Boolean);
  function fill(aspects, learned) {
    const keep = new Map(picks);
    picks.clear();
    for (const key of new Set(aspects)) {
      const open = rows[key]?.filter(one => !one.never.some(art => learned.includes(art)));
      if (!open?.length) continue;
      const box = keep.get(key) || pick(open[0].group, [], change);
      box.fill([{ key: "", name: "As everybody walks it", means: "You can choose a version at a later level. Once chosen, it stays." },
        ...open.map(one => ({ key: one.id, name: one.name, means: one.line }))]);
      picks.set(key, box);
    }
    all.replaceChildren(...picks.values());
    all.hidden = !picks.size;
  }
  const closed = () => Object.values(rows).flat().filter(one => chosen().includes(one.id)).flatMap(one => one.never);
  return { all, fill, closed, text: () => chosen().join(" ") };
}

/** What an art is paid with: its own pool, or any that they have. */
const paid = one => one.of || view.arts.pools.map(each => each.name).join(" or ");

/** What the player is about to fill in, under a name that says what it asks. It is the same node every time, so that nothing is lost when a friend's turn draws the page anew. */
const begun = new Map(), same = (asks, make) => begun.get(asks) || begun.set(asks, make()).get(asks);

/** The Ways that come closest to who somebody is. The player takes one of them, or says that none is theirs, and with it a path, a scripture, gear or coin, and three arts, and may say what they know about themselves. */
function reading() {
  const { ways, kits, rests, odd } = view.offer, alone = Boolean(view.you.way);
  const taken = name => form.querySelector(`[name=${name}]:checked`).value, way = () => ways.find(one => one.name === taken("way")), open = () => way().opens[path.chosen], homes = () => view.offer.homes.filter(one => open().homes.includes(one.id));
  const card = (name, value, checked, title, ...text) => el("label", { className: "way" }, el("input", { type: "radio", name, value, checked }),
    el("span", {}, el("strong", {}, title), text));
  const books = el("fieldset"), kit = el("fieldset"), known = el("textarea", { id: "known", rows: 2, maxLength: 240 }), none = el("textarea", { id: "none", rows: 2, maxLength: 600 });
  const path = pick(Object.values(ways[0].scriptures)[0][0].paths.length > 1 ? "The path you begin with" : "Your path", [], () => paths());
  const home = pick("What home taught you", [], () => arts()), first = pick("", [], () => arts()), second = pick("And one more", [], () => arts()), trains = el("div"), trained = new Map();
  const left = { home: pick("Of these, yours", [], () => arts()), first: pick("Of these, yours", [], () => arts()), second: pick("Of these, yours", []) };  // what the three leave open
  /** What hangs on the path: the scriptures, and the gear. */
  function paths() {
    books.replaceChildren(el("legend", {}, alone ? "Three scriptures came down this road before you. You hear the first pages of one." : "The first pages of a scripture are read to you. Say which."),
      ...way().scriptures[path.chosen].map((one, at) => card("book", one.id, !at, one.name, el("span", {}, one.text.replace(`The ${one.name}`, "It").replace(/\b(the|a) cultivator\b/, "you")),
        ...one.paths.length > 1 ? [el("span", {}, `With it you walk ${one.paths.join(" and ")} from the first day, and every level takes ${one.takes} times as much on each.`)] : [],
        el("span", { className: "muted" }, one.paths.map(each => one.more[each] ? `Room for ${2 * Math.abs(one.more[each])} ${one.more[each] > 0 ? "more" : "less"} ${PATHS[each].pool}, and the difference grows with your level.` : `Room for as much ${PATHS[each].pool} as anybody has.`).join(" ")))));
    kit.replaceChildren(el("legend", {}, alone ? "This was kept for whoever came through. Take one." : "Whoever is new there is given one of these."),
      ...Object.entries(kits[path.chosen]).map(([option, text], at) => card("kit", option, !at, at ? "Coin" : "Gear", el("span", {}, text))));
    arts();
  }
  /** What hangs on the way and on home: the arts, each to be taken once. */
  function arts() {
    const { pool } = PATHS[path.chosen], known = view.offer.arts[path.chosen];
    home.fill(homes().map(one => ({ ...priced({ ...known[one.art], name: one.name }, pool, one.way), key: one.id })));
    const of = homes().find(one => one.id === home.chosen), free = (keys, ...not) => keys.filter(key => ![of.art, ...not].includes(key)).map(key => known[key]);
    first.fill(free(Object.keys(open().firsts)).map(one => priced(one, pool)), `Your first art of the ${way().name}`);
    second.fill([...free(open().arts, first.chosen).map(one => priced(one, pool)), ...of.way === way().name ? [] : free(of.arts[path.chosen], first.chosen).map(one => priced(one, pool, of.way))]);
    const drills = Object.fromEntries([...of.trains[path.chosen], ...open().trains].map(ask => [ask.id, ask])), learned = [of.art, first.chosen, second.chosen];
    trains.replaceChildren(...Object.values(drills).map(ask => {
      const box = trained.get(ask.id) || pick(ask.name, []);
      trained.set(ask.id, box);
      box.fill(ask.options.filter(one => !learned.includes(one.id)).map(one => known[one.id] ? { ...priced(known[one.id], pool), name: `${one.name}, one more art` } : { key: one.id, name: one.name }));
      box.ask = ask.id;
      return box;
    }));
    const both = of.way === way().name, had = () => [left.home.chosen, left.first.chosen];
    left.home.fill(both ? [] : asked({ asks: of.asks[path.chosen] }));
    left.first.fill(asked({ asks: open().firsts[first.chosen] }));
    left.second.fill(asked(known[second.chosen]).filter(one => !had().includes(one.key)));
  }
  const turn = () => { path.fill(way().paths.map(one => ({ key: one, name: one, means: `${PATHS[one].means} It rests on your ${rests[one]}. ${odd[one] || ""}` }))); paths(); };
  const form = el("form", { className: "reading", onchange: event => { if (event.target.name === "way") turn(); },
    onsubmit: event => { event.preventDefault(); send("vow", form.marked().vow); } },
  el("fieldset", {}, el("legend", {}, "These Ways come closest to who you are. Take one, or say that none of them is yours."), ways.map((one, at) => card("way", one.name, !at, `${one.name}, ${one.kind === "plain" ? "a plain skill" : "a power"}`,
    one.why && el("span", { className: "deed" }, one.why), el("span", {}, one.does), el("span", { className: "muted" }, `When it goes wrong: ${one.wrong}`)))),
  el("div", { className: "group" }, el("label", { htmlFor: "none" }, "None of them is yours? Say what you want instead, and others come. Or ask about any Way."), none, button("Say it", () => none.value.trim() ? send("you", plainly(none.value)) : none.focus())),
  path, books, kit, home, left.home, first, left.first, second, left.second, trains, el("div", { className: "group" }, el("label", { htmlFor: "known" }, "What do you know about yourself by now? You may leave it empty."), known), el("button", { className: "primary" }, alone || view.you.school ? "Wake" : "Swallow it"));
  form.dataset.decision = "vow";
  form.marked = () => ({ vow: [taken("way"), path.chosen, taken("book"), taken("kit"), ...Object.entries({ home, first, second }).map(([name, art]) => [[art.chosen, left[name].chosen].filter(Boolean).join("="), ...name === "second" ? [...trains.children].map(box => `${box.ask}=${box.chosen}`) : []].join(" ")), plainly(known.value)].join(" | ") });
  turn();
  return form;
}

/** After Heaven's storm: the Foundation that everything stands on, or in a higher realm what forms in them there, and what else the level brings. */
function forming() {
  const { foundations, form: high } = view.standing.ripe, reach = reaching(view.standing.ripe);
  const form = el("form", { className: "reading", onsubmit: event => { event.preventDefault(); send("settle", form.marked().settle); } },
    el("p", { className: "dao" }, "The storm is over, and something in you is open and waits for a form."),
    high ? el("section", { className: "group" }, el("h3", {}, `The ${high.realm.replace(/^The /, "")}`), el("p", {}, `This is how it is told: ${high.is}`), high.gift ? el("p", {}, el("strong", {}, `${high.gift.name}, which is always there`)) : null, ...high.gift ? lines(high.gift.text) : [])
      : el("fieldset", {}, el("legend", {}, "This will be your Foundation. You choose it once. A crack makes the next breakthroughs harder until days of treatment have closed it."), foundations.map((one, at) => el("label", { className: "way" }, el("input", { type: "radio", name: "form", value: one.id, checked: !at }),
      el("span", {}, el("strong", {}, one.name), el("span", {}, one.about), el("span", { className: "muted" }, `${one.saying} Grade: ${one.grade}.`.trim()),
        el("span", { className: one.crack ? "at-odds" : "deed" }, one.crack ? `You have not proved it, so it forms with a crack. ${one.crack}` : "It takes its form whole."), does(one))))),
    reach.all, el("button", { className: "primary" }, "Let it take this form"));
  form.dataset.decision = "settle";
  form.marked = () => ({ settle: reach.text(form.querySelector("[name=form]:checked")?.value) });
  return form;
}
const does = one => el("details", {}, el("summary", {}, "What it does"), one.does.map(each => el("p", {}, el("strong", {}, `${each.name}${each.from > 1 ? `, from level ${each.from}` : ""}. `), each.text)));
/** What a Method is like, what it does to the qi in a body and on the way up, and what else comes with it. */
const method = one => [el("p", {}, one.text), ...`${one.holds}; ${one.rises}`.split("; ").map(line => el("p", { className: "muted" }, `${line}.`)), one.does.length ? does(one) : null];
const PATHS = { "Body Refining": { pool: "Stamina", means: "Flesh and bone become the weapon." }, "Qi Cultivation": { pool: "Qi", means: "You breathe in the world's qi and shape it." }, "Spirit Awakening": { pool: "Resonance", means: "The soul wakes, and you hear things." }, "Chakra": { pool: "Chakra Points", means: "You turn the Wheels in your body as you move." } };

const plainly = text => text.replace(/\s+/g, " ").trim();

/** What somebody did when it counted, in their own words. What it says about them is theirs to find out. */
function self(idle) {
  const { words, deeds, odds, ripe } = view.nature;
  if (!words && !deeds.length) return null;
  const say = () => {
    const said = el("textarea", { id: "known", rows: 3, maxLength: 240, required: true });
    return el("form", { className: "entry", onsubmit: event => { event.preventDefault(); if (plainly(said.value)) send("know", plainly(said.value)); } },
      el("label", { htmlFor: "known" }, "What have you understood about yourself? If your deeds bear it out, gain 1d4 on every breakthrough and a quarter of a level of attainment."), said, el("button", { className: "primary" }, "Say it to yourself"));
  };
  return el("section", { className: "group self" }, el("h3", {}, "Yourself"), words && el("p", { className: "dao" }, words),
    idle && ripe ? same(`self ${view.you.id} ${words}`, say) : null,
    odds && el("p", { className: "at-odds" }, odds),
    deeds.length ? el("div", {}, el("p", { className: "muted" }, "When it counted"), el("ul", {}, deeds.map(text => el("li", {}, text)))) : null);
}

async function before() {
  const box = document.querySelector("#scroll"), from = box.scrollHeight - box.scrollTop;
  const { lines, more } = await call(`/lives/${view.you.id}?before=${(older[0] || view.lines[0]).id}`);
  older = [...lines, ...older]; older.done = !more;
  show(); box.scrollTop = box.scrollHeight - from;
}

/** The transcript as elements; small changes that follow each other share one line. */
function drawn(lines) {
  const out = [];
  for (const line of lines) {
    if (line.kind === "gm") out.push(Object.assign(passage(line.text, line.id), { theirs: line.who && line.who !== view.you.id }), ...line.data?.picture ? [picture(line.id)] : []);
    else if (line.kind === "look" || line.data?.type === "talk") out.push(passage(line.text, line.id));
    else if (line.kind === "you") out.push(said(line.by, line.text));
    else if (line.kind === "ask") out.push(el("p", { className: "said aside" }, line.text));
    else if (line.kind === "aside") out.push(el("div", { className: "aside-answer" }, el("p", { className: "muted" }, "The game master, outside the story"), ...prose(line.text)));
    else if (line.data?.paper) out.push(paper(el, line.data.paper));
    else if (line.kind === "roll") out.push(rolled(line.data));
    else if (line.data?.type === "dao") out.push(el("div", { className: "turning" }, el("p", {}, line.text.split(":")[0]), el("p", { className: "dao" }, line.data.dao)));
    else if (line.data?.type === "refused") out.push(el("div", { className: "refused" }, el("p", {}, `${line.text}. There are other ways to wake, and you find them under Ways. Or you leave this life here.`), button("Begin another life", () => { location.hash = ""; })));
    else if (line.data?.type === "go" && line.data.text) {  // a place is a new chapter, and somebody who comes or leaves is a note
      out.push(el("p", { className: "arrive" }, line.text));
      if (line.data.painting) out.push(landscape(line.data.painting));
    }
    else {
      const mark = el("span", { className: `mark ${line.data?.type || ""}` }, line.data?.type === "death" ? `${line.text} (rolled ${line.data.die})` : line.text);
      if (out.at(-1)?.className === "marks") out.at(-1).append(mark); else out.push(el("p", { className: "marks" }, mark));
    }
  }
  return out;
}
/** The picture of a passage. The same node every time, so that it does not flash when the lines are drawn again. */
const painted = new Map(), source = name => `/api/story/lives/${view.you.id}/pictures/${name}`;
function picture(line) {
  if (!painted.has(line)) painted.set(line, el("button", { type: "button", className: "picture", ariaLabel: "See the picture large", onclick: () => large(line) }, el("img", { src: source(`line-${line}`), alt: "", width: 1152, height: 768 })));
  return painted.get(line);
}
function large(line) {
  const cover = el("dialog", { id: "large", ariaLabel: "The picture", onclick: shut, oncancel: event => { event.preventDefault(); shut(); } }, el("img", { src: source(`line-${line}`), alt: "" }));
  history.pushState("picture", "");
  document.body.append(cover); cover.showModal();
}
/** A picture that was painted while the story went on lies further up. It is shown above the composer until the next turn. */
function hail(line) {
  const box = document.querySelector("#scroll").getBoundingClientRect(), at = painted.get(line)?.isConnected && painted.get(line).getBoundingClientRect();
  document.querySelector("#hail").replaceChildren(...at && at.top < box.bottom - 80 && at.bottom > box.top + 80 ? [] : [button("", () => large(line), "hail")]);
  document.querySelector("#hail .hail")?.append(el("img", { src: source(`line-${line}`), alt: "", width: 1152, height: 768 }), "A picture has been painted");
}
function passage(text, line) {
  const parts = prose(text);
  parts[0].prepend(el("button", { type: "button", className: "aloud", "data-line": line, disabled: !line, ariaLabel: "Read this aloud", title: "Read this aloud", ariaPressed: String(line === aloud), onclick: () => line === aloud ? hush() : read(line) }, icon("speaker")));
  return el("div", { className: "passage" }, ...parts);
}
const said = (who, text) => el("p", { className: "said" }, view.others.length || who !== view.you.name ? el("strong", {}, `${who} `) : null, text);
/** A name one sign under the other. What stands above or below a sign, as in Devanagari, stays with it. */
const signs = name => [...new Intl.Segmenter().segment(name)].map(({ segment }) => el("span", {}, segment));
const sentence = text => text[0].toUpperCase() + text.slice(1);
function rolled(roll) {
  if (roll.paid) return el("div", { className: "roll passed" }, el("span", { className: "die" }, icon("die")), el("p", {}, sentence(roll.text).replace(/[^.!?]$/, "$&.")));
  return el("div", { className: `roll ${roll.passed ? "passed" : "failed"}` }, el("span", { className: "die" }, icon("die"), el("b", {}, roll.kept)),
    el("p", {}, el("strong", {}, `${roll.skill} ${roll.total}, needed ${roll.dc}. ${roll.passed ? "Success." : "Failure."}`), " ",
      sentence(roll.text.split("At stake: ")[1]).replace(/[^.!?]$/, "$&."), roll.dice.length > 1 ? ` Rolled ${roll.dice.join(" and ")} with ${roll.edge}.` : ""));
}

// Reading aloud. Who reads, and whether every new passage is read, is kept on this device.

const speaker = el("audio", { onended: passed, onplaying: () => told(""), onwaiting: () => told("The voice is on its way"), onpause: () => speaker.paused && told("Paused"), onerror: () => aloud && byItself() });
const taste = JSON.parse(localStorage.getItem("story-voice") || "{}");
let aloud = 0; // the passage that is being read
const liked = change => localStorage.setItem("story-voice", JSON.stringify(Object.assign(taste, change)));

function read(line) {
  hush();
  aloud = line;
  const by = el("select", { ariaLabel: "Who reads", onchange: () => { liked({ by: by.value }); read(aloud); } }, Object.entries(view.voices).map(([key, name]) => el("option", { value: key, selected: key === taste.by }, name)));
  const every = el("input", { type: "checkbox", checked: taste.every, onchange: () => liked({ every: every.checked }) });
  document.querySelector("#reader").replaceChildren(el("button", { type: "button", id: "halt", onclick: () => speaker.paused ? speaker.play() : speaker.pause() }), by,
    el("button", { type: "button", className: "quiet", ariaLabel: "Stop reading", onclick: hush }, icon("close")), el("label", { className: "tick" }, every, "Read every new passage"), el("span", { id: "reads", role: "status" }));
  document.querySelector("#reader").hidden = false;
  told("The voice is on its way");
  speaker.src = `/api/story/lives/${view.you.id}/voice/${by.value}/${line}`;
  speaker.play().catch(why => why.name === "NotAllowedError" && told("Press play to listen")); // everything else comes with the error event
}
function told(how) {
  if (!aloud) return;
  document.querySelector("#reads").textContent = how;
  document.querySelector("#halt").replaceChildren(icon(speaker.paused ? "play" : "pause"));
  document.querySelector("#halt").ariaLabel = speaker.paused ? "Go on reading" : "Pause";
  document.querySelectorAll(".aloud").forEach(one => { one.ariaPressed = String(Number(one.dataset.line) === aloud); });
}
function hush() {
  aloud = 0;
  speaker.removeAttribute("src"); speaker.load();
  (window.PhoneVoice || window.speechSynthesis)?.cancel();
  document.querySelector("#reader")?.toggleAttribute("hidden", true);
  document.querySelectorAll(".aloud").forEach(one => { one.ariaPressed = "false"; });
}
function passed() {
  const next = taste.every && view.lines.find(line => line.kind === "gm" && line.id > aloud);
  if (next) read(next.id); else hush();
}
/** The voice on the game's computer cannot run: the device reads with its own. In the phone app that is the phone's (PhoneVoice), which a page cannot reach otherwise. */
function byItself() {
  const line = aloud, text = [...older, ...view.lines].find(one => one.id === line).text.replace(/[◇*]/g, ""), done = window.voicePassed = () => line === aloud && passed();
  told("Reading with this device's own voice");
  document.querySelector("#halt").hidden = true;
  if (window.PhoneVoice) return PhoneVoice.speak(text);
  if (!window.speechSynthesis) return told("There is no voice right now");
  speechSynthesis.speak(Object.assign(new SpeechSynthesisUtterance(text), { lang: "en-US", onend: done, onerror: () => line === aloud && told("There is no voice right now") }));
}

/** Paragraphs in which every person, place and thing you know can be opened. */
function prose(text) {
  const { names, parts } = known();
  const words = new Set(text.match(/\p{L}+/gu));
  const find = names.size && new RegExp(`(?<![\\p{L}\\p{N}])(${[...names.keys()].sort((a, b) => b.length - a.length).map(one => one.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})(?![\\p{L}\\p{N}])`, "gun");
  return text.split(/\n\s*\n|\n/).filter(part => part.trim()).map(part => {
    if (part.startsWith("◇ ")) return el("p", { className: "arrive" }, part.slice(2)); // the story has gone on to another day or place
    const line = el("p");
    let from = 0;
    if (find) for (const hit of part.matchAll(find)) {
      if (parts.has(hit[0]) && words.has(hit[0].toLowerCase())) continue;
      line.append(part.slice(from, hit.index), el("button", { type: "button", className: "name", onclick: () => open(names.get(hit[0])) }, hit[0]));
      from = hit.index + hit[0].length;
    }
    line.append(part.slice(from));
    return line;
  });
}
function known() {
  if (view.names) return view.names;
  const names = new Map(), parts = new Map();
  for (const one of view.known) {
    if (one.kind === "item" && !one.name.includes(" ")) continue; // a "blanket" in the prose is rarely that blanket
    names.set(one.name, one.id);
    if (one.kind === "person" && !/(^| )\p{Ll}/u.test(one.name)) for (const part of one.name.split(" ")) if (part.length > 2 && !TITLES.has(part.toLowerCase())) parts.set(part, parts.has(part) ? 0 : one.id);
  }
  for (const [part, id] of parts) {
    if (id && !names.has(part)) names.set(part, id);
    else parts.delete(part);
  }
  return view.names = { names, parts };
}
/** A school is beaten, and its board is held out. */
function signboard() {
  const hall = view.halls.find(one => one.now === 3);
  return hall && el("section", { className: "blows" }, el("p", {}, el("strong", {}, `${hall.title} is beaten. `), `${hall.master} holds out the signboard to you. Take it, and there is no school there any more. Hand it back, and they owe you something, and show you what they show nobody.`),
    el("div", { className: "act-row" }, button("Take the signboard", () => send("sign", "take"), "primary"), button("Hand it back", () => send("sign", "hand"))));
}

function now(live) {
  const inside = [];
  if (live.busy) {
    if (live.you) inside.push(live.kind === "ask" ? el("p", { className: "said aside" }, live.you) : said(view.you.name, live.you));
    inside.push(...live.rolls.map(rolled));
    if (live.who !== view.you.id) inside.push(el("p", { className: "thinking" }, `${view.others.find(one => one.id === live.who)?.name || "Somebody"} is doing something`));
    else inside.push(live.text ? passage(live.text) : el("p", { className: "thinking" }, live.kind === "open" ? "The game master is setting the scene" : live.kind === "fight" ? "The fight is under way" : live.rolls.length ? "The game master is seeing it through" : "The game master is deciding"));
  }
  const box = document.querySelector("#scroll"), turn = document.querySelector("#now");
  if (live.busy && live.who === view.you.id && !turn.firstElementChild && box.scrollHeight - box.scrollTop - box.clientHeight < 140) follows = true; // a new turn, and nobody is reading further up
  turn.replaceChildren(...inside);
  document.querySelector("#choices").hidden = live.busy && live.who === view.you.id;
  if (live.busy && !document.querySelector("#composer").hidden) document.querySelector("#instead").hidden = true;
  telling = live.busy ? live.who : 0;
  still();
}

/** What stands in place of the composer when this character cannot act. A fight that has not begun stands above it. */
function composer() {
  const you = view.you, instead = document.querySelector("#instead");
  let inside = null;
  if (view.soul.returns) inside = [el("p", {}, `${you.name} is dead. But a soul from the Foundation Realm comes round again: somewhere tonight somebody has just died, and the body is still warm.`), button("Find a body", () => again(you.id), "primary")];
  else if (you.state === "dead") inside = [el("p", {}, `${you.name} is dead. The world keeps what they did.`), button("Begin another life", () => { location.hash = ""; }, "primary")];
  else if (you.played_by) inside = [playerControls(you)];
  else if (you.dying) inside = [el("p", {}, `${you.name} is dying. Each roll of 10 or more is a success. Three successes and the bleeding stops, three failures and this life is over.`),
    el("p", { className: "tally" }, `Successes ${you.dying.good} of 3. Failures ${you.dying.bad} of 3.`), button("Hold on", () => send("cling", ""), "primary")];
  else if (view.fight) inside = [blows()];
  else if (you.beaten) inside = [el("section", { className: "blows" }, el("p", {}, "You lie there beaten and helpless. You can speak, and what becomes of you is for whoever still stands to say. If nobody does anything to you, you are back on your feet in an hour."), el("div", { className: "act-row" }, button("Lie still for an hour", () => send("rest", ""))))];
  document.querySelector("#composer").hidden = Boolean(inside) && !you.dying && !(inside[0]?.className === "blows" && !view.fight?.match);
  document.querySelector("#climb").hidden = !view.gate;
  instead.hidden = !inside?.length;
  const tried = document.querySelector("#trial"), { climb, storm } = you, errand = view.standing?.errand;
  tried.replaceChildren(...errand?.depth ? [el("strong", {}, errand.title), ` · Depth ${errand.room.number}, ${errand.room.title}. ${errand.gate}`]
    : errand?.problem ? [el("strong", {}, errand.title + ". "), errand.problem]
    : errand ? [el("strong", {}, `${errand.own ? errand.own.head : STANDING[view.standing.kind].on}: ${errand.title}. `), `With ${[errand.lead, errand.mate].filter(Boolean).join(" and ")}.${errand.room ? ` Room ${errand.room.number}: ${errand.room.title}.` : ""}`]
    : storm?.part ? [el("strong", {}, `Heaven's storm. ${storm.won} of 3 answers have held, ${storm.lost} of 3 have not. `), "What it holds against you is true. Own it, and you roll twice and keep the better one. Turn from it, and you keep the worse. Meet it with what you can do, or give up something dear for good.", storm.guard && !storm.over ? ` ${storm.guard.name} stands beside you.` : ""]
    : you.trial === "climbing" && climb.event ? [el("strong", {}, `The trial, ${climb.event} of ${climb.events.length}. `), you.tells, " You can look around or stop to catch your breath."] : []);
  tried.hidden = you.state === "dead" || !tried.firstChild;
  instead.replaceChildren(...(inside || []));
}

function rail() {
  const { place, clock, season, hour, you } = view;
  const spot = document.querySelector("#rail-place"), hours = document.querySelector("#hours");
  spot.hidden = hours.hidden = false;
  spot.replaceChildren(el("h1", {}, place.name), el("p", {}, place.in || view.region.name), el("p", { className: "rail-clock" }, clock), el("p", { className: "rail-sky", title: season.about }, `${season.name}: ${season.sky}`));
  const at = HOURS.findIndex(([, , from]) => from === (Math.floor((hour + 1) / 2) * 2 - 1 + 24) % 24);
  hours.replaceChildren(...HOURS.map(([sign, beast], index) => el("li", { className: index === at ? "current" : "", ariaCurrent: index === at ? "time" : null },
    el("span", { lang: "zh-Hant" }, sign), index === at && el("span", { className: "hour-name" }, `Hour of the ${beast}`))),
    ...(you.trial === "waiting" ? [el("li", { className: "bell" }, icon("bell"), el("span", { className: "hour-name" }, "Trial bell"))] : []));
}

// The side: you, who and what is here, the journal, or one card

const row = (one, note) => el("li", {}, el("button", { type: "button", className: "row", onclick: () => open(one.id) }, el("strong", {}, one.name), note && el("span", {}, note)));
const toward = bond => !bond ? "" : bond.score <= -4 ? "Hates you" : bond.score < 0 ? "Wary of you" : bond.score === 0 ? "" : bond.score < 4 ? "Warm to you" : "Trusts you";
const group = (title, rows, empty) => rows.length || empty ? el("section", { className: "group" }, el("h3", {}, title), rows.length ? el("ul", {}, rows) : el("p", { className: "muted" }, empty)) : null;

/** On a phone the side is a sheet over the story, and the phone's own Back closes it. */
function lift() { if (!wide.matches && !document.body.classList.contains("side-open")) history.pushState("sheet", ""); document.body.classList.add("side-open"); }
function lower() { if (history.state === "sheet") history.back(); else document.body.classList.remove("side-open"); }

function aboutYou() {
  tab = "you"; card = null; side(); lift();
  document.querySelector("#side .side-page").scrollTop = 0;
}

function open(id) { card = id; side(); lift(); }

/** The side is drawn anew whenever somebody has moved. What stood open there stays open, and it stays where it was read. */
function side() {
  const box = document.querySelector("#side");
  if (["standing", "sect"].includes(tab) && !view[tab]) tab = "you";
  const what = `${view.you.id} ${card || tab}`, before = box.dataset.what === what && box.querySelector(".side-page"), down = before ? before.scrollTop : 0;
  const title = each => each.parentElement.dataset.art || each.textContent;
  const opened = before ? [...before.querySelectorAll("details[open] > summary")].map(title) : [];
  box.dataset.what = what;
  const choose = key => el("button", { type: "button", role: "tab", ariaSelected: String(tab === key && !card), onclick: () => { tab = key; card = null; side(); lift(); } }, { standing: STANDING[view.standing?.kind]?.tab, sect: view.sect && view.sect.order[0].toUpperCase() + view.sect.order.slice(1), you: "You", here: "Here", map: "Map", journal: "Journal" }[key]);
  const one = card && view.known.find(each => each.id === card);
  box.replaceChildren(el("div", { className: "tabs", role: "tablist" }, [...view.standing ? ["standing"] : [], ...view.sect ? ["sect"] : [], "you", "here", "map", "journal"].map(choose),
    el("button", { type: "button", className: "side-close", ariaLabel: "Close", onclick: lower }, icon("close"))),
    el("div", { className: "side-page" }, (one ? about(one) : { standing, sect, you, here, map, journal }[tab]()).filter(Boolean)));
  for (const each of box.querySelectorAll("details > summary")) if (opened.includes(title(each))) each.parentElement.open = true;
  box.querySelector(".side-page").scrollTop = down;
}

function depth(one) {
  const part = one.room.number, shut = one.left < 0, far = one.left !== null && one.left <= part;
  return el("section", { className: "group" }, el("h3", {}, one.title), el("strong", {}, `Depth ${part} · ${one.room.title}`), el("p", {}, one.about),
    one.gate && el("p", { className: far ? "at-odds" : "" }, one.gate, far && !shut ? " The gate will close before you can reach it." : ""),
    el("p", {}, one.heart ? "You have come through the heart." : one.clear ? "You know the way through." : "Say how you go on. A failed roll leaves you here."),
    upright() && el("div", { className: "act-row" },
      one.gather && button("Search for six hours", () => send("depth", "gather")),
      !far && button(`Turn back, ${part === 1 ? "a day" : part + " days"}`, () => send("depth", "back")),
      far && button(!shut ? "Wait for the gate to shut" : one.try ? "Wait to try again" : "Wait until it opens", () => send("depth", "wait")),
      shut && !one.try && button("Try a way out", () => suggest("I try to escape by "))),
    shut && one.try > 0 && el("p", {}, `You can try again in ${one.try} days.`));
}

/** What the character lives by: the errands on offer, what they pay, what that buys, and the next level. */
const RISK = ["", "One chance in three of trouble.", "Two chances in three of trouble.", "Expect trouble."];
const STANDING = {
  disciple: { tab: "Duties", on: "On duty", board: "Duty board", empty: ({ at }) => `The board hangs in ${the(at)}. Go back there to read it.`, take: "Take this duty", buys: "What merit buys", mat: "Try on your mat",
    with: mate => `${mate} was sent with you. Finish for merit. If trouble comes up, how you handle it decides whether you earn it.` },
  sectless: { tab: "Work", on: "On a job", board: "Quiet work", empty: ({ at, clerk, town }) => `${clerk} gives out the work, at ${the(at)} in ${town}. Go back to the town to hear of it.`, take: "Take this job", buys: "What gold buys", mat: "Try where you are",
    with: mate => `${mate} came along for a share. Finish for pay. If trouble comes up, how you handle it decides whether you get paid.` },
  refused: { tab: "Ways", on: "On the way", board: "What people speak of", empty: () => "In every town there is somebody who knows of such things. Nobody here can tell you more.", take: "Try this way",
    with: mate => `${mate} knows the way. Walk away or fail the test, and it is closed to you for good.` } };
const the = place => place.replace(/^(The )?/, "the ");
const HEAT = [[0, "Nobody is looking for you."], [1, "There is talk about you."], [6, "People are asking for you by name."], [14, "You are hunted."]];
const WANTS = { beasts: "what comes out of a beast", plants: "plants that hold qi", books: "books that teach something", relics: "weapons and strange old things" };
/** How far they are to the next level of a path. */
const climbs = ({ name, level, attained, needed, fed }, several) => !fed ? [el("p", { className: "muted" }, `${name}, level ${level}. Your Method does not feed this path.`)] : !needed ? [el("p", {}, `There is no step above this one${several ? ` in ${name}` : ""}.`)]
  : [el("p", {}, el("strong", {}, `${attained} of ${needed}`), ` attainment to level ${level + 1}${several ? ` in ${name}` : ""}`), el("progress", { max: needed, value: attained, ariaLabel: `Attainment${several ? ` in ${name}` : ""}` })];
function counter(shelf) {
  const wish = el("input", { required: true, placeholder: "A light blade for the Way of Water", autocomplete: "off" });
  return [el("form", { className: "entry", onsubmit: event => { event.preventDefault(); send("wish", wish.value); } },
    el("label", {}, "Ask the dealer to find", wish), el("p", { className: "muted" }, "A quarter above the price, a fifth down now. It takes one to three seasons."),
    el("button", {}, "Place an order")),
    group("On the shelf this week", shelf.toSorted((a, b) => (a.use || "Z").localeCompare(b.use || "Z")).map(one => el("li", { className: "entry" },
      el("details", {}, el("summary", {}, one.use && one.use + " · ", el("strong", {}, one.name)), ...lines(one.text)),
      el("div", { className: "act-row" }, bought("Buy", one.cost, () => send("buy", one.name)), button("Lay aside for ⅕", () => send("aside", one.name))))))];
}

function accounts(idle) {
  const days = many => many === 1 ? "one day" : `${many} days`;
  const { season, orders, beds, hand, smith, dealers, trade } = view.money, { pay_merit } = view.you;
  return [el("p", { className: "muted" }, season),
    trade ? el("p", {}, `In trade here · ${trade}`) : null,
    idle && view.sect && !view.money.inside && button(pay_merit ? "Pay dues in coin instead" : "Use merit for dues first", () => send("dues", pay_merit ? "coin" : "merit")),
    idle && hand && el("section", { className: "group" }, el("h3", {}, hand), el("div", { className: "act-row" },
      ["Pay", "Bargain", "Refuse", "Trick", "Run", "Fight"].map(how => button(how, () => send("claim", how))))),
    group("Laid aside", orders.map(row => {
      const amount = el("input", { type: "number", min: 1 / row.scale, step: 1 / row.scale, max: row.due / row.scale, inputMode: "decimal", required: true });
      return el("li", { className: "entry" }, el("strong", {}, row.name), el("p", {}, `${row.town} · ${row.due ? row.owed + " left" : "Paid"} · ${row.days ? "Ready in " + days(row.days) + " · " : ""}Held for ${days(row.left)}`),
        row.here && idle && (row.due ? el("form", { className: "entry", onsubmit: event => { event.preventDefault(); send("instalment", row.id + " " + Math.round(amount.valueAsNumber * row.scale)); } },
          el("label", {}, `Amount in ${row.unit}`, amount), el("div", { className: "act-row" }, el("button", {}, "Pay part"), button("Pay what I can", () => send("instalment", String(row.id)))))
          : !row.days && button("Collect", () => send("instalment", String(row.id)))));
    })),
    idle && group("At the smith", smith.map(row => el("li", { className: "entry" }, row.name, button("Mend for " + row.price, () => send("smith", String(row.id)))))),
    idle && group("With the dealer", dealers.map(row => el("li", { className: "entry" }, `${row.name} · ${row.price}`, button("Lay aside for ⅕", () => send("aside", String(row.id)))))),
    idle && Object.keys(beds).length > 0 && el("div", { className: "act-row" }, Object.entries(beds).map(([name, price]) => button(`${name} · ${price}`, () => send("sleep", name))))];
}

function library(idle) {
  const { places, title, keeper, terms, entry, floors, give } = view.library;
  const act = (action, text, name = "") => idle && button(text, () => send("library", action + " | " + name));
  const nearby = idle && group("Libraries nearby", places.map(name => el("li", {}, act("visit", name, name))));
  if (!title) return [nearby];
  return [el("h3", {}, title), el("p", {}, keeper, terms && ". " + terms),
    el("div", { className: "act-row" }, ...Object.entries(entry).map(([key, text]) => act(key, text)), give && act("return", "Return " + give, give)),
    ...floors.map(floor => el("details", { open: floor.number === 1 && !!floor.books },
      el("summary", {}, "Floor " + floor.number + (floor.books ? "" : " · closed")), el("p", {}, floor.words),
      floor.books && group("On the shelves", floor.books.map(book => {
        const first = begins(book.firsts);
        return el("li", { className: "entry" }, el("strong", {}, book.name), el("p", {}, book.about), book.why && el("p", { className: "muted" }, book.why),
          !!book.moves.length && el("details", {}, el("summary", {}, "What is in it"), ...techniques(book.moves, idle && book.actions.train, key => send("library", "train | " + book.name + "=" + key))),
          idle && first, el("div", { className: "act-row" }, ...Object.entries(book.actions).map(([key, text]) => key === "train"
            ? idle && !book.moves.length && button(text, () => send("library", "train | " + book.name + "=" + first.chosen))
            : idle && Object.assign(act(key, text, book.name), { disabled: key === "copy" && book.poor }))));
      }), "The shelves are empty."))), nearby];
}

function trades(free) {
  return view.livelihood.length ? el("section", { className: "group" }, el("h3", {}, "How you earn your keep"),
    ...view.livelihood.flatMap(({ line, work }) => [el("p", {}, line), free && work ? button(work, () => send("you", work)) : null])) : null;
}

function standing() {
  const { kind, merit, heat, paths, shares, works, ripe, home, city, camp, errand, board, costs, shelf, wants, books, chamber } = view.standing, { dc, bonus, astray } = view.standing.wall || {}, { purse, light = [] } = view.you, dice = light.map(one => one.die), words = STANDING[kind], fed = paths.filter(one => one.fed && one.needed);
  const still = !errand && upright(), rises = still || errand?.depth && upright(), free = home && still, door = view.door, crew = view.crew, member = camp && crew?.title === camp;
  const given = camp ? { ...STANDING.sectless, board: member ? `Jobs for ${camp}` : `Joining ${camp}`, take: member ? "Take this job" : "Ask to be taken in" } : city ? { ...STANDING.sectless, board: `Work in ${city.name.replace(/^The /, "the ")}, from ${city.clerk}` } : words;
  const reach = ripe && rises && !ripe.gate && same(`next ${view.you.id} ${JSON.stringify(ripe)}`, () => reaching(ripe)), marked = () => ({ rise: reach ? reach.text() : "" }), goes = where => send("rise", `${where} | ${marked().rise}`);
  const rooms = view.caves.rooms.toSorted((a, b) => b.mine - a.mine), mine = rooms.find(one => one.mine);
  const question = el("input", { id: "question", required: true, autocomplete: "off", placeholder: "Who shut the old gate, and why?" });
  return [kind === "refused" ? el("p", {}, "A body can be woken without a sect. It is against the law, and nobody will help you if it goes wrong.") : el("div", { className: "ledger" }, el("p", {}, el("strong", {}, kind === "disciple" ? merit : view.money.inside ? "Carry your share" : purse), kind === "disciple" ? " merit" : ""),
    ...paths.length ? paths.flatMap(one => climbs(one, paths.length > 1)) : [el("p", {}, "Your qi is settling.")], shares && el("p", { className: "muted" }, shares),
    ...works ? paths.filter(one => one.fed && one.name !== works).map(one => el("p", {}, `You work on ${works}. `, button(`Work on ${one.name}`, () => send("works", one.name)))) : [],
    view.scars.shuts && fed.some(one => one.attained >= one.needed) ? el("p", { className: "at-odds" }, `You have gathered enough, and nothing moves. ${view.scars.shuts} has to heal first, and that takes days of treatment. It stands under "You".`) : null,
    kind === "sectless" ? el("p", { className: "muted" }, HEAT.findLast(([from]) => heat >= from)[1]) : null),
  ...caveBoard(),
  crew && el("section", { className: "group" }, el("h3", {}, `${crew.title}, ${crew.rank}`), el("p", {}, `${crew.jobs} jobs done. Your share: ${crew.share} times the pay. ${crew.next}`),
    still && member && crew.rival && button("Challenge the boss", () => send("challenge", ""))),
  trades(still), view.great?.what ? greatDay(free) : null,
  errand?.depth ? depth(errand) : errand ? el("section", { className: "group" }, el("h3", {}, `${errand.far ? "Far from home" : errand.own ? errand.own.head : given.on}: ${errand.title}`), el("p", {}, errand.about), errand.law ? el("p", {}, `What holds for everybody in here: ${errand.law}`) : null,
    errand.room && el("p", {}, el("strong", {}, `Room ${errand.room.number}: ${errand.room.title}.`), errand.room.behind.length ? ` Behind you: ${errand.room.behind.join(", ")}.` : ""),
    el("p", { className: "muted" }, errand.room ? `With ${[errand.lead, errand.mate].filter(Boolean).join(" and ")}. Going on takes a roll, and if it fails you are still in this room. Looking around takes an hour and no roll.` : errand.lead ? `${errand.lead} has taken this on, and ${errand.mate} came along.` : errand.far ? `${errand.mate} went with you. Explore together. How you face the danger decides what you bring home.` : errand.own ? `${errand.mate} went with you. Walk away or fail the test, and ${errand.own.else}.` : given.with(errand.mate)),
    view.others.some(one => !one.state) && el("p", {}, `You are all in it together. ${errand.room ? "Any of you can lead the way, and every roll counts" : "Any of you can do the work or answer the trouble that comes of it"}. ${errand.alone ? `What comes of it is ${errand.lead ? `${errand.lead}'s` : "yours"} alone.` : `You all learn from it, and what is paid goes to ${errand.lead || "you"}.`}`)) : null,
  ripe && rises ? el("section", { className: "group" }, el("h3", {}, `You can try for ${ripe.gate ? `the ${ripe.gate}` : `level ${ripe.level}`}${paths.length > 1 ? ` in ${ripe.path}` : ""}`), reach ? reach.all : el("p", {}, "This is the wall where most people stop. If it gives way, Heaven sends a storm that knows what you have done. Three answers that hold bring you through it. After three that do not, the realm stands open in you and will not settle until you have healed. Sleep first, and make ready what you can: with nothing it is harder, with two things easier."),
    ripe.gate ? el("ul", { className: "plain" }, ripe.readies.map(one => el("li", { className: "entry" }, el("p", {}, one.text), one.act ? Object.assign(button(one.act, () => send("ready", one.how)), { disabled: !one.can }) : null))) : null,
    ...shelf.filter(item => item.use === "Break through").map(item => el("p", {}, `${item.name}, ${item.cost.text}. ${item.text}`)),
    el("p", {}, `It takes ten hours and one roll: a d20 ${bonus < 0 ? "−" : "+"} ${Math.abs(bonus)}${dice.length ? `, and ${dice.join(" + ")} from what you have understood,` : ""} against `, el("strong", {}, dc), `.${20 + bonus + dice.reduce((sum, die) => sum + Number(die.slice(2)), 0) < dc ? " Even the best throw does not reach that today. Cultivate, and turn over what you have lived through." : ""}`),
    view.sits?.site ? el("p", {}, "The roll includes +" + view.sits.site + " from this place.") : null,
    el("p", {}, ripe.gate ? "Failing costs half of your attainment, and it always leaves something in the body." : "Failing costs half of your attainment. Whoever misses by 5 or more carries something away from it in the body."),
    el("p", { className: astray ? "at-odds" : "muted" }, astray ? `${astray}: your qi has gone the wrong way. You roll twice and keep the worse one, or once where nothing disturbs you. Treat it first.` : "Where nothing disturbs you, you roll twice and keep the better one."),
    el("div", { className: "act-row" }, Object.assign(button(!home ? "Try where you are" : mine ? `Try in ${the(mine.title)}` : words.mat, () => goes("mat")), { marked, id: "rise" }), home ? bought(chamber, costs.chamber, () => goes("chamber")) : null)) : null,
  still && door ? el("section", { className: "group" }, el("h3", {}, `The gate of the ${door.sect}`), el("p", {}, door.line), door.entry && el("p", {}, door.entry), el("p", {}, door.creed), el("p", {}, el("strong", {}, "The one law."), ` ${door.law}`),
    door.trial ? el("p", {}, el("strong", {}, "The trial."), ` ${door.trial}`) : el("p", {}, "You have qi already, so there is no trial for you. One of theirs who has come as far as you meets you in the ring, and if you win that bout they take you in."),
    door.shut ? el("p", { className: "muted" }, door.shut) : el("div", { className: "act-row" }, button(door.trial ? "Ask for the trial" : "Ask to be taken in", () => send("door", "")))) : null,
  errand ? null : group(given.board, board.map(one => el("li", { className: "entry" }, el("strong", {}, one.title), el("p", {}, one.about),
    el("p", { className: "muted" }, `${one.place}, ${one.hours} hours. ${one.pay && `${one.pay}. `}${RISK[one.danger]}`),
    still && button(given.take, () => send("errand", one.title)))), camp ? "They have no work for you today." : words.empty(view.standing)),
  free && costs.pill ? el("section", { className: "group" }, el("h3", {}, view.money.inside ? "Ask at the fire" : words.buys),
    el("form", { className: "entry", onsubmit: event => { event.preventDefault(); send("study", question.value.trim()); } }, el("label", { htmlFor: "question" }, `Two hours ${view.money.inside ? "with a teller at" : "in"} ${the(books)}, to find out`), question,
      el("button", { disabled: !costs.reading.can }, `${view.money.inside ? "Listen" : "Read"}, ${costs.reading.text}`)),
    fed.length ? el("div", { className: "entry" }, el("p", {}, "A cultivation pill, for 50 attainment"), bought("Swallow one", costs.pill, () => send("pill", ""))) : null) : null,
  view.riddles.length ? group("What nobody can explain", view.riddles.map(one => riddle(one, still && one.here))) : null,
  view.schemes.length ? group("What you are looking into", view.schemes.map(one => scheme(one, still && one.here))) : null,
  rooms.length ? group(`Better places to sleep: ${view.caves.are}`, [el("li", {}, el("p", {}, view.caves.custom)), ...rooms.map(one => el("li", { className: "entry" }, el("strong", {}, one.title), el("p", {}, one.about), one.lives && el("p", {}, one.lives),
    el("p", { className: "muted" }, `${one.mine ? "Yours" : `${one.holder} holds it, ${one.rung}`}. A night in it gives ${one.gives} attainment.${one.shut && !one.mine ? ` ${one.shut}` : ""}`),
    free && !one.shut && button(`Ask for it: ${one.by}`, () => send("cave", one.title))))]) : null,
  free && wants ? el("section", { className: "group" }, el("h3", {}, `What the ${view.region.tribe} buys`), el("p", {}, `This week it is out of ${wants.plant}, which grows near ${wants.town}, and gives ${wants.worth} to whoever brings one.`),
    el("p", {}, "Each sale of the same kind brings less. When the counter runs out of coin it offers goods in trade. Look under You."), el("div", { className: "act-row" }, button("Show it on the map", () => { road = wants.title; tab = "map"; side(); lift(); }, "quiet"))) : null,
  ...library(still),
  still && shelf.length ? counter(shelf) : null];
}

/** The house that has taken the character in: what it owes them and they owe it, who teaches them, and what they have to answer for. */
const ENDS = { fine: "a fine", work: "days of work that nobody wants to do", pain: "a beating", shame: "shame before everybody, and a rank lost", out: "the gate, for good" };
function sect() {
  const { name, order, size, head, creed, law, home, rank, wears, rights, stipend, month, next, turns, faults, called, master, masters, petition, eased, reads } = view.sect, idle = upright() && !view.standing?.errand, free = home && idle;
  const small = text => el("p", { className: "muted" }, text), days = many => many === 1 ? "a day" : `${many} days`, task = one => [el("strong", {}, one.title), el("p", {}, one.about), small(`${one.place}, ${one.hours} hours. ${RISK[one.danger]}`)];
  return [el("header", {}, el("h2", {}, rank), small(`${name}, a ${size} ${order}. At its head: ${head}. You wear ${wears}.`)), el("p", {}, rights),
    el("section", { className: "group" }, el("h3", {}, "What the house tells you"), el("p", {}, creed), el("p", {}, el("strong", {}, "The one law. "), law)),
    called ? el("section", { className: "group" }, el("h3", { className: "at-odds" }, `You are called before ${called.judge}`), el("p", {}, `Written down against you: ${faults.join("; ")}.`),
      el("p", {}, `You have ${days(called.days)} to come to ${the(called.at)}. It ends with ${ENDS[called.ends[0]]} if you own up, and as it stands with ${called.ends[0] === called.ends[1] ? "the same" : ENDS[called.ends[1]]}. Whoever stays away is judged without being heard.`),
      small(`Arguing takes ${called.rolls.argue.skill} against ${called.rolls.argue.dc}: it can take two steps off, or put one on. A lie takes ${called.rolls.lie.skill} against ${called.rolls.lie.dc}: you walk free, or it ends two steps worse.${master ? ` If ${master.name} thinks well of you, they come and speak for you, and you roll twice and keep the better one.` : ""}`),
      free && el("div", { className: "act-row" }, button("Own up", () => send("hearing", "own")), button("Argue", () => send("hearing", "argue")), button("Lie", () => send("hearing", "lie")))) : null,
    el("section", { className: "group" }, el("h3", {}, `${month.done} of ${month.owed} services done this month`), el("p", {}, `The month has ${days(month.days)} left. Turns of duty, work from the board and what your master asks all count. Whoever has done them gets ${stipend} merit, and whoever has not has it written down against them.`),
      !called && faults.length ? el("p", { className: "at-odds" }, `Written down against you: ${faults.join("; ")}.`) : null),
    free && turns.length ? group("Your turns this week", turns.map(one => el("li", { className: "entry" }, el("strong", {}, one.title), el("p", {}, one.about), small(`${one.place}, ${one.hours} hours. ${one.skill} against 12, and ${one.pays} merit if it is done well.`), button("Do your turn", () => send("chore", one.title))))) : null,
    next ? el("section", { className: "group" }, el("h3", {}, `The next rank: ${next.name}`),
      next.lacks.length ? el("p", {}, `To be tried for it you need ${new Intl.ListFormat("en").format(next.lacks)}.`) : next.wait ? el("p", {}, `They will try you again in ${days(next.wait)}.`) : next.test ? el("div", { className: "entry" }, ...task(next.test), idle && button("Take the test", () => send("errand", next.test.title))) : el("p", {}, called ? "Nobody is tried who has been called to account." : `You can be tried for it. Go back to ${the(name)}.`)) : null,
    master ? el("section", { className: "group" }, el("h3", {}, `Your master: ${master.name}`), el("p", {}, `${master.way}, level ${master.level}. Works at ${master.place}. At every level you reach they teach you something, and you roll twice and keep the better one.`), el("p", {}, `A pupil may never do this: ${master.forbids}`),
      master.ask ? el("div", { className: "entry" }, ...task(master.ask), small(`They wait for it ${days(master.days)} more.`), idle && button("Do it for them", () => send("errand", master.ask.title))) : small("They have asked nothing of you at the moment."),
      free && el("details", {}, el("summary", {}, "Leave this master"), el("p", {}, "They will not forget it."), button("Tell them", () => send("quit", "master")))) : null,
    free && button("Spar with a disciple of my level · one hour", () => send("you", "I ask for a friendly bout.")),
    group("Afternoon classes", view.sect.courses.map(one => {
      const follow = one.follow ? "Stop following" : "Follow";
      return el("li", { className: "entry" }, el("strong", {}, `${one.name} · ${one.way}`), el("p", {}, one.about),
        one.manner && el("p", {}, one.manner), one.holds && el("p", {}, one.holds),
        ...one.lessons.map(lesson => el("p", {}, el("strong", {}, `${lesson.title}. `), `You learned ${lesson.gives}.`)),
        one.finished && small("You have finished this course."),
        one.next && small(`Next you learn ${one.next}. Two hours including the exercise. One merit and advantage the next time you practise an art.`),
        free && !one.finished && button(`${follow} these classes`, () => send("course", `${follow.toLowerCase()} | ${one.name}`)),
        free && view.sect.afternoon === one.name && button(`Go to class this afternoon at ${one.place}`, () => send("course", one.name)));
    })),
    group("Who takes pupils", masters.map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", {}, `${one.way}, level ${one.level}. Works at ${one.place}.`), el("p", {}, one.takes),
      small(one.wait ? `They have said no, and can be asked again in ${days(one.wait)}.` : one.free ? `${one.skill} against ${one.dc}${one.edge ? ", rolled twice for the better one, because you walk their Way" : ""}. It gets easier or harder by what you have done when it counted.` : "They would have to think something of you first. Turns of duty where they work are a way to that."),
      free && one.free && button("Ask to be their pupil", () => send("pupil", one.name))))),
    free ? el("section", { className: "group" }, el("h3", {}, `Ask something of the ${view.region.tribe}`), small(petition.wait ? `You can hand in a petition again in ${days(petition.wait)}.` : `One petition in ten days. How much comes of it is thrown with a d${petition.die}, and a higher rank throws a better die.`),
      eased || reads ? el("p", {}, [eased && `On your next duty you can reroll a failed check ${eased === 1 ? "once" : "twice"}.`, reads && `You can read ${reads === 1 ? "once" : `${reads} times`} without paying.`].filter(Boolean).join(" ")) : null,
      petition.wait ? null : el("div", { className: "act-row" }, ...[["medicine", "To see the physician"], ["leave", "Leave from service"], ["backup", "Help on a duty"], ["archive", "To read for nothing"]].map(([what, text]) => button(text, () => send("petition", what))))) : null,
    free ? el("details", {}, el("summary", {}, `Leave the ${order} for good`), el("p", {}, `You give back what you wear. Your rank, your merit and your room are gone, your master is no longer yours, and whoever cultivates without a ${view.region.tribe} is hunted. You cannot come back.`), button("Walk out by the gate", () => send("quit", "house"))) : null];
}

/** Something that has happened in a town: what everybody has seen, what the character has found out, and whom people suspect. */
function riddle(one, free) {
  const { title, about, town, days, pays, more, found, who } = one;
  return el("li", { className: "entry" }, el("strong", {}, title), el("p", {}, about), el("p", { className: "muted" }, `${town}, for ${days === 1 ? "a day" : `${days} days`} now. The town pays ${pays} to whoever finds out who did it.`),
    ...found.map(({ place, text }) => el("p", {}, el("strong", {}, `${place}. `), text)),
    free && more && button(found.length ? "Look further into it" : "Look into it", () => send("trace", title)),
    el("details", { open: found.length > 0 }, el("summary", {}, "Whom people suspect"), ...who.map(each => el("div", { className: "suspect" }, el("p", {}, el("strong", {}, `${each.name}. `), each.about), free && each.say && button(`Say before everybody that it was ${each.name}`, () => send("accuse", each.name))))),
    free && who.some(each => each.say) && el("p", { className: "muted" }, "People listen to you once. Whoever accuses the wrong one is not heard again."));
}

/** Something odd that the character has begun to look into: what anybody can see, what they have found out, and in the end what is behind it. */
function scheme({ title, about, town, more, found, truth, sides }, free) {
  return el("li", { className: "entry" }, el("strong", {}, title), el("p", {}, about), el("p", { className: "muted" }, `${town}. Nobody else thinks anything of it.`),
    ...found.map(({ place, text }) => el("p", {}, el("strong", {}, `${place}. `), text)), truth ? el("p", {}, el("strong", {}, "What is behind it. "), truth) : null,
    free && more && button("Look further into it", () => send("trace", title)), free && sides ? el("div", { className: "act-row" }, ...sides.map(text => button(text, () => send("side", text)))) : null);
}

/** What is held next, or opens. On the day itself one can go there. */
function greatDay(free) {
  const { what, name, about, at, when, prize, open } = view.great;
  return el("section", { className: "group" }, el("h3", {}, `${name}, ${when}`), el("p", {}, about), el("p", { className: "muted" }, { bouts: `At ${at}, two by two, with an hour in between. Every bout you win is paid, each better than the one before. Losing puts you out.`, sale: `At ${at}, one thing after the other. Others want them too, and nobody knows how much.`, opening: `At ${at}. It is on the board for that one day.`, war: `At ${at}. Three pushes, with an hour of quiet between them. You and whoever stands beside you fight in earnest, and the others around you do as well. If you stand to the end, it is paid.` }[what]),
    prize ? el("details", {}, el("summary", {}, what === "sale" ? "The best of it: " : "For whoever is left: ", el("strong", {}, prize.name)), ...lines(prize.text)) : null,
    free && open ? button({ bouts: "Put your name down", sale: "Go to the sale", war: "Go out with them" }[what], () => send(what, "")) : null, free && open && what === "bouts" ? button("Only watch", () => send(what, "Watch"), "quiet") : null);
}

/** What the next level lets the character choose: an art, and at some levels a school of their path, an insight or a higher score, a form of what their path brings, or an art of theirs that a Dao raises. */
function reaching({ level, arts, study = [], study_limit, many, schools, scores, insights, versions: rows, forms, raised }) {
  const pages = (study_limit ? study : []).map(one => el("label", { className: "tick" }, el("input", { type: "checkbox", value: one.id, onchange: () => {
    const full = chosen().length === study_limit;
    for (const label of pages) label.firstChild.disabled = full && !label.firstChild.checked;
  }}), one.name + " · " + one.line));
  const chosen = () => pages.filter(label => label.firstChild.checked).map(label => label.firstChild.value);
  const picks = Array.from({ length: many }, (_, at) => ({ art: pick(at ? "And one that has waited" : "The art it opens", [], () => fits()), of: pick("Of these, yours", []) })), walks = versions(rows, () => fits());
  const shapes = forms.map(one => ({ id: one.id, of: pick(`${one.name}, for good`, one.options.map(each => ({ key: each.id, name: each.name, means: each.text }))) })), high = pick("The Immortal Art you raise", raised.map(one => priced(one)));
  const which = pick("With", []), school = pick("Your school", schools.map(one => ({ key: one.id, name: one.name, means: `${one.about}\n\n${one.text}` })));
  const more = pick("What grows with it", [...scores.map(key => ({ key, name: `+2 ${key}`, means: "" })), ...insights.map(one => ({ key: one.id, name: one.name, means: one.text }))], () => ability());
  const ability = () => which.fill((insights.find(one => one.id === more.chosen)?.scores || []).map(key => ({ key, name: `+1 ${key}` })));
  function fits() {
    const taken = walks.closed();
    for (const { art, of } of picks) {
      art.fill(arts.filter(one => !taken.includes(one.key)).map(one => priced(one)));
      of.fill(asked(arts.find(one => one.key === art.chosen)));
      taken.push(art.chosen);
    }
    walks.fill(Object.keys(rows), picks.map(({ art }) => art.chosen));
  }
  ability(); fits();
  return { all: [...many ? picks.flatMap(({ art, of }) => [art, of]) : [el("p", {}, level > view.you.level ? "Your Ways have no art left for this level. It waits until you have come across another Way." : "This path is catching up with a higher one of yours, and a level like that brings no new art.")], ...pages.length ? [el("p", {}, `Techniques from your books (up to ${study_limit}), each in the place of an art you could practise`), ...pages] : [], walks.all, ...shapes.map(one => one.of), high, school, more, which],
    text: (form = "") => [picks.map(({ art, of }) => `${art.chosen}=${of.chosen}`).join(" "), school.chosen, ...which.chosen ? [more.chosen, which.chosen] : ["", more.chosen], form, walks.text(), shapes.map(({ id, of }) => `${id}=${of.chosen}`).join(" "), high.chosen, chosen().join(" ")].join(" | ") };
}

const lines = text => text.split("\n").filter(Boolean).map(line => el("p", {}, line));
/** What the character can do with qi, and what they can practise. */
const art = (one, ...acts) => {
  const title = el("strong", {}, one.name, one.cost ? " · " + one.cost + " " + paid(one) : "");
  const rule = el("details", { "data-art": one.key }, el("summary", {}, one.plain ? "The rule" : title), el("p", {}, one.text));
  if (!one.plain) rule.append(...acts.filter(Boolean));
  return el("li", { className: "entry" }, one.plain ? [title, ...lines(one.plain), rule, ...acts] : rule);
};
const pools = () => view.arts.pools.map(pool => el("p", {}, el("strong", {}, pool.left + " of " + pool.most), " " + pool.name));

/** What somebody can do who has just woken, until they do the first thing with it. */
function waking() {
  const own = one => !one.aspect || one.aspect === view.way.record;
  const list = some => [...Map.groupBy(some, one => one.plain || one.text)].map(([text, same]) => el("li", { className: "entry" }, el("strong", {}, same.map(one => one.name).join(", ")), ...lines(text),
    el("div", { className: "act-row" }, ...same.map(one => button(same.length > 1 ? `Try ${one.name}` : "Try it", () => suggest(`I try ${one.name} `))))));
  const home = view.arts.known.filter(one => !own(one));
  return el("section", { className: "group waking" }, el("h3", {}, "What you can do now"),
    el("p", {}, el("strong", {}, view.you.aspect + ". "), view.way.does), el("ul", {}, ...list(view.arts.known.filter(own))),
    home.length > 0 && el("h3", {}, "What you brought from home"), home.length > 0 && el("ul", {}, ...list(home)),
    pools(), el("p", { className: "muted" }, view.arts.recovery), button("All about you", aboutYou));
}

const treasure = (one, idle) => el("li", {}, el("details", { name: "arts" }, el("summary", {}, el("strong", {}, one.label)), ...lines(one.treasure),
  ...Array.from({ length: idle && one.workings }, (_, i) => button("Use " + (i + 1), () => send("you", `I use ${one.name}, working ${i + 1}.`))),
  el("div", { className: "act-row" }, one.workings ? null : one.jade ? idle && button("Read it", () => send("train", "jade " + one.id)) : one.eat ? idle && button("Eat it", () => send("eat", one.name)) : idle || view.standing?.errand ? button("Use it", () => suggest(`I use the ${one.name} `)) : null, idle && view.standing?.buys?.[one.name] ? button(`Sell it, ${view.standing.buys[one.name]}`, () => send("sell", one.name)) : null, button("More", () => open(one.id)))));
function arts(idle) {
  const { known, versions, practice, lesson, open, insights, method: carried, foundation } = view.arts;
  return [
    el("section", { className: "group" }, el("h3", {}, `Your scripture: ${carried.name}`), ...method(carried)),
    ...versions.map(one => el("section", { className: "group" }, el("h3", {}, `${one.group}: ${one.name}`), ...lines(one.line))),
    foundation && el("section", { className: "group" }, el("h3", {}, `Foundation: ${foundation.name}`), el("p", {}, foundation.about),
      el("p", { className: "muted" }, { Refined: "It is Refined, and goes deeper once more at level 15.", Perfected: "It is Perfected, as deep as it goes." }[foundation.stage] || "It goes deeper by itself at level 10, and once more at level 15."),
      foundation.silent && el("p", { className: "at-odds" }, `It is strained. None of its powers answers you until you have mended this: ${foundation.silent}.`), does(foundation)),
    ...view.heights.map(one => el("section", { className: "group" }, el("h3", {}, `Your Way in you: ${one.name}`), ...lines(one.text))),
    ...insights.map(one => el("section", { className: "group" }, el("h3", {}, `Insight: ${one.name}`), el("p", {}, one.text))),
    idle && practice > 0 && open.length ? el("section", { className: "group" }, el("h3", {}, "What you could learn"),
      el("p", { className: "muted" }, `Practice takes days, and a roll decides whether it was enough. You can still learn ${practice} this way before your next level.`),
      lesson && el("p", {}, `You were shown ${lesson}. With that the next one takes a day, and you roll twice and keep the better one.`),
      el("ul", {}, open.map(one => { const of = same(`yours ${view.you.id} ${one.name} ${JSON.stringify(one.asks)}`, () => pick("Of these, yours", asked(one))); return art(one, of, button("Practise it", () => send("practise", `${one.name}=${of.chosen}`))); }))) : null,
    idle && same(`writing ${view.you.id} ${view.you.coin} ${JSON.stringify(view.writing)} ${known.map(row => row.name)}`, () => writing(view.writing)),
    idle && view.own && same(`own ${view.you.id} ${view.you.purse} ${view.you.merit} ${JSON.stringify(view.own)}`, () => making(view.own))];
}

/** Open the writing desk only when the player asks to start a page. */
function writing(books) {
  const path = `/lives/${view.you.id}/writing`, desk = el("div", { className: "entry" });
  const start = button("Begin a page", async () => {
    start.disabled = true;
    const arts = await call(path, {});
    if (!arts.length) return desk.replaceChildren("Learn an art you can perform, then put it on paper.");
    const field = (caption, limit = 60) => el("label", {}, caption, el(limit === 60 ? "input" : "textarea", { rows: 2, maxLength: limit }));
    const title = field("Book title"), about = field("What kind of book is it?", 180), fights = field("How you fight with it", 360);
    const name = field("Technique name"), line = field("What it looks like", 240), panel = el("div");
    const book = pick("Book", [...books.filter(row => row.pages < 8).map(row => ({ key: String(row.id), name: row.name + " · " + row.pages + " of 8" })), { key: "", name: "A new book" }], changeBook);
    const base = pick("Art", arts, () => { name.lastChild.value = ""; line.lastChild.value = ""; show([]); });
    let current, serial = 0;
    function changeBook() {
      current = books.find(row => String(row.id) === book.chosen);
      title.lastChild.value = current?.name || "";
      about.lastChild.value = current?.about || "";
      fights.lastChild.value = current?.fights || "";
      show([]);
    }
    async function show(built) {
      const request = ++serial, keys = built.map(row => row.key);
      panel.replaceChildren(el("p", { className: "muted" }, "Reading the page…"));
      const offer = await call(path, { base: base.chosen, with: keys });
      if (request !== serial) return;
      const { more, choices, days, price, aspect } = offer;
      name.lastChild.placeholder = offer.name;
      title.lastChild.placeholder = `${view.you.name}'s ${offer.name}`;
      about.lastChild.placeholder = "A notebook bound in thread.";
      fights.hidden = !(current?.pages >= 3 && new Set([...current.ways, aspect]).size >= 2);
      const options = values => [...new Set(values)].filter(Boolean).map(key => ({ key, name: key }));
      const option = pick("How to use it", options(choices.map(row => row.option)), preview);
      const damage = pick("Damage", [], preview), summary = el("p", {}), selected = () => choices.find(row => row.option === option.chosen && row.damage === damage.chosen);
      function preview() {
        damage.fill(options(choices.filter(row => row.option === option.chosen).map(row => row.damage)));
        summary.textContent = selected().made + ".";
      }
      preview();
      const add = pick("Add a talent", [{ key: "", name: "Choose a talent" }, ...more], () => {
        if (add.chosen) show([...built, more.find(row => row.key === add.chosen)]);
      });
      const write = () => send("scribe", JSON.stringify({ item: Number(book.chosen), base: base.chosen, with: keys,
        option: option.chosen, damage: damage.chosen, title: title.lastChild.value.trim(), about: about.lastChild.value.trim(),
        name: name.lastChild.value.trim(), says: line.lastChild.value.trim(), fights: fights.lastChild.value.trim() }));
      panel.replaceChildren(el("div", { className: "act-row" }, built.map(row => button("Remove " + row.name, () => show(built.filter(part => part !== row))))),
        ...(more.length ? [add] : []), option, damage, name, line, fights,
        el("h4", {}, "What the page teaches"), summary, ...offer.about.map(text => el("p", {}, text)),
        bought(`Write it · ${days} days`, { can: view.you.coin >= price * 100, text: price + " GT" }, write));
    }
    desk.replaceChildren(book, title, about, base, panel);
    changeBook();
  });
  desk.append(start);
  return el("section", { className: "group" }, el("h3", {}, "Write it down"),
    el("p", { className: "muted" }, "Each page teaches one art with up to three talents. You can add pages to the original. Copies keep the pages they had when you made them."), desk);
}

/** A technique of one's own: what they have begun, and what else their arts would make. */
function making({ places, made, begun }) {
  const found = el("div", {}), left = places - made;
  const ask = async () => {
    const groups = await call(`/lives/${view.you.id}/own`);
    found.replaceChildren(...groups.flatMap(({ name, rows }) => [el("h4", {}, name), el("ul", {}, rows.map(sketch))]), ...groups.length ? [] : [el("p", { className: "muted" }, "Nothing that you know would make a new move yet. Another art may change that.")]);
  };
  return el("section", { className: "group" }, el("h3", {}, "A technique of your own"),
    el("p", { className: "muted" }, left ? `A move that nobody has taught you, made out of the arts you know. You have made ${made} and can still make ${left}. It stays with you for good, so choose with care.${begun.length ? ` You have worked on ${begun.join(", ")}, and the next try at it takes half as long.` : ""}` : "You have made as many as you can carry at your level."),
    left ? el("div", { className: "act-row" }, button("What would your arts make?", ask)) : null, found);
}
function sketch({ design, lines: does, cost, dc, days: takes, price, unit, cores, can }) {
  const name = el("input", { value: design.name, maxLength: 60, ariaLabel: "Its name", autocomplete: "off" }), looks = el("textarea", { rows: 2, maxLength: 240, value: design.picture, ariaLabel: "What it looks like" });
  return el("li", {}, el("details", { name: "own" }, el("summary", {}, el("strong", {}, design.name), ` ${cost} ${paid(design)}`), el("p", {}, design.idea), ...does.map(line => el("p", {}, line)),
    el("label", {}, "Its name", name), el("label", {}, "What it looks like", looks),
    el("p", { className: "muted" }, `It takes ${takes} days, and Cultivation against ${dc}. If it fails, half of the price is gone and the next try at this move takes half as long. If it fails badly, it hurts you.${cores.length ? ` You can put this in instead of coin, for what it is worth: ${cores.join(", ")}.` : ""}`),
    bought("Work on it", { can, text: `${price} ${unit}` }, () => send("forge", JSON.stringify({ ...design, name: name.value.trim() || design.name, picture: looks.value.trim() || design.picture })))));
}

const long = takes => !takes ? "some days" : takes === 1 ? "a day" : `${takes} days`;

/** The techniques of a book: what each does, what it is made of, and how far one has come with it. */
function techniques(moves, ready, learn) {
  return moves.map(move => el("div", { className: "entry" }, el("p", {}, el("strong", {}, move.name), " · " + move.made), el("p", {}, move.says),
    move.learned || move.missing || move.wait ? el("p", { className: "muted" }, move.learned ? "You know it." : move.missing ? "It is on the missing leaves." : move.wait) : ready && button(`Study it · Cultivation against ${move.dc}`, () => learn(move.key))));
}

/** A book that somebody carries: what it teaches, in what state it is, and what it takes to learn from it. */
function book(one, idle) {
  const { look, mend, seal, moves, read, study, pages, donate, shut, kind, method: taught, dc, twice, days: takes, wakes, firsts } = view.manuals.books[one.id], first = same(`first ${one.id} ${JSON.stringify(firsts)}`, () => begins(firsts));
  const small = text => el("p", { className: "muted" }, text), can = (ready, text, act) => Object.assign(button(text, act), { disabled: !ready });
  return el("li", {}, el("details", { name: "arts" }, el("summary", {}, el("strong", {}, one.label)), ...lines(one.treasure), ...taught ? method(taught) : [],
    mend && small(mend.here ? `The missing leaves are somewhere in this city. Finding them takes three hours and ${mend.skill} against ${mend.dc}, and whoever has them wants ${mend.cost}.` : `The missing leaves are in ${mend.city}. Without them everything in it is harder to learn, and what one makes up for them can stay in the body.`),
    look && small(`Two hours and ${look.skill} against ${look.dc} show whether it is whole and true.`),
    small(shut || `Learning from it takes ${long(takes)}${dc && `, and Cultivation against ${dc}`}.${twice ? " You roll twice and keep the better one." : ""}${kind === "method" ? " Failing exhausts you." : ""}${look ? " If something is wrong with it, that comes out then, and it may hurt you." : ""}`),
    ...techniques(moves, idle && !shut, key => send("train", one.name + "=" + key)),
    ...idle ? view.writing.filter(row => row.id === one.id).map(row => same(`retitle ${row.id} ${row.name}`, () => {
      const title = el("input", { value: row.name, maxLength: 60, ariaLabel: "Book title" });
      return el("details", {}, el("summary", {}, "Rename the original"), title,
        button("Save title", () => { if (title.value.trim()) send("retitle", row.id + " " + title.value.trim()); }));
    })) : [],
    idle && !shut && first,
    el("div", { className: "act-row" }, idle && look && can(look.ready, look.ready ? "Look through it" : "Look again tomorrow", () => send("examine", one.name)),
      idle && seal && button(seal, () => send("examine", one.name)),
      idle && !!pages && can(view.you.coin >= pages * 200, `Copy by hand · ${long(pages)}, ${2 * pages} GT`, () => send("copy", String(one.id))),
      idle && !!pages && !!view.manuals.recipients.length && el("details", {}, el("summary", {}, "Give it to someone"),
        el("div", { className: "act-row" }, view.manuals.recipients.map(who => button(who.name, () => send("givebook", one.id + " " + who.id))))),
      idle && donate && view.library.title && button(`Leave it with ${view.library.title}`, () => send("donate", String(one.id))),
      idle && study && button("Listen to the founder", () => send("train", one.name)),
      idle && mend?.here && can(mend.can, mend.ready ? `Find the leaves, ${mend.cost}` : "Ask again tomorrow", () => send("mend", one.name)),
      idle && read && button("Read it · 2 hours", () => send("train", one.name)),
      idle && !moves.length && !shut && button(wakes ? "Try to wake by it" : { art: "Learn it", way: "Open this Way", version: "Read it", method: "Go over to it" }[kind], () => send("train", `${one.name}=${first.chosen}`)),
      idle && view.standing?.buys?.[one.name] && button(`Sell it, ${view.standing.buys[one.name]}`, () => send("sell", one.name)), button("More", () => open(one.id)))));
}

/** What somebody in the Foundation Realm can do for the life after this one. */
function leaving() {
  const things = view.you.items.map(item => el("label", { className: "tick" }, el("input", { type: "checkbox", name: "thing", value: item.id }), item.name));
  const gold = el("input", { id: "gold", type: "number", min: 0, max: Math.floor(view.you.coin / 100), placeholder: 0, inputMode: "numeric" }), where = el("input", { id: "where", required: true, autocomplete: "off", placeholder: "Under the third stone of the well" });
  return el("section", { className: "group" }, el("h3", {}, "The life after this one"),
    el("p", {}, "When this body dies, your soul wakes in another. It remembers everything and carries nothing. What you hide, only you will know of."),
    view.soul.tablet ? el("div", { className: "entry" }, el("p", {}, "A jade tablet takes ten hours to write, once in a life. Whoever has qi and reads it gains 5d100 attainment from the first half and 10d100 from the rest."), button("Write a jade tablet", () => send("inscribe", ""))) : null,
    el("form", { className: "entry", onsubmit: event => { event.preventDefault(); const all = [...event.target.querySelectorAll(":checked")].map(one => one.value); if (all.length || Number(gold.value)) send("hide", `${all.join(",")} | ${gold.value} | ${where.value.trim()}`); } },
      el("fieldset", {}, el("legend", {}, "Hide something here"), things), el("label", { htmlFor: "gold" }, "Gold taels"), gold, el("label", { htmlFor: "where" }, "Where exactly"), where, el("button", {}, "Hide it")));
}

/** What a night does not take away: exhaustion, injuries that want days of treatment, scars, and what Heaven has given. */
function stays(idle) {
  const { worn, marks, gifts } = view.scars;
  return [worn ? el("p", { className: "at-odds" }, `You are exhausted: −${worn} on every roll. Each night takes back 2 of it.`) : null,
    marks.length ? group("What stays in your body", marks.map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", {}, one.feels),
      el("p", { className: "muted" }, `${sentence(one.grade)}. ${sentence(one.takes)}.${{ qi: " It flares when much qi goes through you.", night: " It costs you hit points every night." }[one.flares] || ""}`),
      one.days ? el("p", {}, `${one.treats} Medicine or Cultivation against ${one.dc}, easier with somebody at your side.`) : null,
      one.days && idle ? Object.assign(button(one.ready ? `Treat it, ${one.days === 1 ? "a day" : `${one.days} days`}` : "Not before tomorrow", () => send("treat", one.name)), { disabled: !one.ready }) : null))) : null,
    gifts.length ? group("What Heaven has left you", gifts.map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", {}, one.text),
      el("p", { className: "muted" }, `When you miss by 4 or less on ${one.touches.join(" or ")}, it adds 1d4, once between two nights.${one.used ? " Used today." : ""}`)))) : null];
}

/** What they were born as, if they are anything but human, or live on a hunger. */
function birthright() {
  return view.born.length ? group("What you were born as", view.born.map(one => el("li", { className: "entry" }, el("strong", {}, `${one.kind}: ${one.name}`), el("p", {}, one.text)))) : null;
}

/** The Core that has formed in somebody who should have died: what it does alone, and what all of its kind do. */
function core() {
  const one = view.core;
  return one && el("section", { className: "group" }, el("h3", {}, `${one.kind}: ${one.name}`), el("p", {}, one.from), el("p", {}, one.text),
    el("p", { className: "muted" }, one.sleeps ? "It sleeps until your qi wakes." : `In a fight: ${one.action}. It stays in you as long as you live.`), !one.sleeps && el("details", {}, el("summary", {}, `What every ${one.kind} does`), ...one.shares.map(each => el("p", {}, el("strong", {}, `${each.name}.`), ` ${each.text}`))));
}

/** The Foundations that are forming: what somebody has seen of each, what it is called, and how it is proved. */
function grows(idle) {
  const { all, town } = view.forming;
  return all.length ? group("What is forming in you", all.map(one => el("li", { className: "entry" }, el("strong", {}, one.name || "It has no name yet"), el("p", {}, one.sign), ...one.named ? [
    el("p", {}, one.about), el("p", { className: "muted" }, `${one.saying} Grade: ${one.grade}.`.trim()), does(one),
    one.proved ? el("p", { className: "deed" }, "Proved. It will take its form whole.") : one.proofs.length ? el("p", {}, `A Foundation takes its form after Heaven's storm, at level 5. It has to hold in earnest before that. ${one.proofs.length > 1 ? "There are two ways to prove it, and one is enough" : "One way to prove it is left"}. Fail the proof or walk away, and that way is gone.`)
      : el("p", { className: "at-odds" }, `It could not be proved, and can only form with a crack. ${one.crack}`),
    ...one.proofs.map(proof => el("div", { className: "entry" }, el("strong", {}, proof.title), el("p", {}, proof.about), el("p", { className: "muted" }, `${proof.place}, ${proof.hours} hours. It may turn ugly.`),
      idle && (proof.here ? button("Prove it here", () => send("errand", proof.title)) : el("p", { className: "muted" }, "You need a town around you for this."))))]
    : [idle && (town ? Object.assign(button(one.ready ? "Ask what it is, 1 hour" : "Ask again tomorrow", () => send("name", "")), { disabled: !one.ready }) : el("p", { className: "muted" }, "Somebody in a town may know what it is.")), el("p", { className: "muted" }, "Medicine, Cultivation or Insight against 12.")]))) : null;
}

/** Hours of cultivation: how many, where, and what to turn over meanwhile. */
function sitting() {
  const { left, hour, cave, chamber, watch, back, mulls, grove, practices } = view.sits, { costs } = view.standing, qi = view.arts.pools.map(pool => pool.name).join(" and ");
  if (!left) return el("section", { className: "group" }, el("h3", {}, "Cultivate"), el("p", { className: "muted" }, `${view.sits.progress} You have cultivated for ten hours since you last slept.`));
  const form = same(`sit ${view.you.id} ${JSON.stringify(view.sits)}`, () => el("form", { className: "entry" },
    el("label", { htmlFor: "sitting" }, `For how many hours? You have ${left} left before you sleep.`), el("input", { id: "sitting", type: "number", min: 1, max: left, value: Math.min(left, 2), required: true, inputMode: "numeric" }),
    Object.keys(practices).length ? el("label", {}, "What do you practise?", el("select", { name: "wheel", required: true },
      Object.entries(practices).map(([wheel, work]) => el("option", { value: wheel }, work)))) : null,
    grove ? el("label", {}, "What do you give here?", el("input", { name: "deed", type: "text" })) : null,
    mulls.length ? el("fieldset", {}, el("legend", {}, "What do you turn over meanwhile?"), mulls.map((one, index) => el("label", { className: "tick" }, el("input", { type: "radio", name: "mull", value: one.key, checked: !index }),
      el("span", {}, `You ${one.what}. `, el("span", { className: "muted" }, `${one.sat} of ${one.takes} hours towards +${one.die} on every breakthrough.`))))) : null));
  const sits = where => form.reportValidity() && send("cultivate", `${form.querySelector("#sitting").value} | ${form.querySelector("input:checked")?.value || ""} | ${where}${form.elements.wheel ? ` | ${form.elements.wheel.value}` : ""}${grove ? ` | ${form.elements.deed.value}` : ""}`);
  form.onsubmit = event => { event.preventDefault(); sits(""); };
  return el("section", { className: "group" }, el("h3", {}, "Cultivate"),
    el("p", {}, view.sits.progress),
    el("p", {}, `Every hour gathers ${hour} attainment${Object.keys(practices).length ? " through work" : ""}${cave ? ` in ${the(cave)}, twice what it would elsewhere` : grove ? `, or ${2 * hour} if you do as the place asks` : hour > view.you.level ? ", " + (hour / view.you.level) + " times the usual amount" : ""}.${back ? ` Two hours bring back all your ${qi}, once between two nights.` : ""}`),
    el("p", {}, (view.sits.site ? "+" + view.sits.site + " to a breakthrough here." : "No extra points on a breakthrough here.") + (view.sits.calm ? " Ten undisturbed hours give advantage." : chamber ? " A paid chamber doubles attainment and gives you quiet." : "")),
    watch ? el("p", { className: "at-odds" }, `Nobody keeps watch here. Perception or Survival against ${watch}, or something comes too near and the hours are lost. A friend at your side makes it easier.`) : null,
    el("p", { className: "muted" }, mulls.length ? "What you have lived through can become an insight: a die that is thrown with every breakthrough, for good." : "Nothing that you have lived through is waiting to be understood. A win over somebody as strong as you, a book, a teacher, a far place, a war or a loss can stay with you."),
    form, el("div", { className: "act-row" }, button(cave ? `Cultivate in ${the(cave)}` : "Cultivate", () => sits(""), "primary"), chamber && !cave ? bought(`In ${the(chamber)}`, costs.chamber, () => sits("chamber")) : null));
}

/** Whether there is time for something that takes hours or days. */
const upright = () => !document.querySelector("#composer").hidden && view.you.trial !== "weighing" && !view.you.storm && !view.you.beaten;
const calm = () => upright() && view.you.trial !== "climbing" && !view.standing?.errand;

function you() {
  const one = view.you, idle = calm();
  const face = one.face && { picture: `${source(one.id)}?v=${one.face_version}`, circle: one.token_circle, look: one.looks };
  const box = faceBox(view.region.key, () => one, face, async made => {
    await call(`/lives/${one.id}/face`, made || {});
    if (await see(one.id, playing)) side();
  });
  return [box, el("header", { className: "plate" }, el("span", { className: "hanzi", lang: "zh-Hant", ariaHidden: "true" }, signs(one.hanzi)),
    el("div", {}, el("h2", {}, one.name), el("p", {}, `${one.background}, ${one.age}`), el("p", {}, one.level ? view.standing?.paths.map(each => `${each.name}, level ${each.level}`).join("; ") || `${one.path}, level ${one.level}` : one.path ? `${one.path}, only just awake` : "Mortal, level 0"))),
  !one.played_by && !one.state && el("section", { className: "group" }, playerControls(one),
    group("Model players", [...view.others, ...view.elsewhere].filter(other => other.played_by && !other.state).map(other => el("li", { className: "entry" }, el("strong", {}, other.name), playerControls(other))))),
  view.arts && group("What you can do", view.arts.known.map(one => art(one, idle || view.standing?.errand ? button("Use it", () => suggest(`I use ${one.name} `)) : null))),
  ...view.arts ? pools() : [],
  view.arts && el("p", { className: "muted" }, view.arts.recovery),
  view.standing ? null : trades(upright()),
  view.way ? el("section", { className: "group" }, el("h3", {}, view.way.name), el("p", { className: "muted" }, view.way.principle),
    view.way.name === one.aspect ? null : el("p", {}, `You woke to the ${one.aspect}. This is the Way that leads you now. It decides how well your scripture suits you, and what Heaven finds in you.`),
    idle ? view.way.even.map(name => el("p", {}, `You have learned as much of the ${name}. `, button("Let that one lead", () => send("lead", name)))) : null) : null,
  ...Object.entries(one.creeds || {}).map(([name, words]) => el("p", {}, el("strong", {}, name + " · "), words)),
  self(idle), ...accounts(idle),
  el("div", { className: "life-points" }, el("p", {}, el("strong", {}, `${one.hp} of ${one.max_hp}`), " hit points"),
    el("p", { className: "pips", ariaHidden: "true" }, Array.from({ length: one.max_hp }, (_, index) => el("i", { className: index < one.hp ? "" : "lost" }))),
    view.arts?.used.length ? el("p", {}, el("strong", {}, "Used up: "), view.arts.used.join(", ")) : null),
  el("ul", { className: "scores" }, Object.entries(one.mods).map(([key, bonus]) => el("li", {}, el("span", {}, key), el("strong", {}, bonus.replace("-", "−"))))),
  idle && view.wall.text ? el("p", {}, view.wall.text) : null,
  idle ? el("div", { className: "act-row" }, ...view.wall.shut ? [button("Wait for the gate", () => send("sleep", ""))] : [button("Rest an hour", () => send("rest", "")), button("Sleep", () => send("sleep", ""))]) : null,
  (idle || upright() && view.standing?.errand?.depth) && view.sits && !view.wall.shut ? sitting() : null,
  one.light?.length ? group("What you have understood", one.light.map(each => el("li", { className: "entry" }, el("strong", {}, each.name), el("p", { className: "muted" }, `You ${each.from}. ${each.die} on every breakthrough.`)))) : null,
  ...stays(idle),
  birthright(), core(),
  grows(idle),
  ...view.arts ? arts(idle) : [],
  el("p", {}, el("strong", {}, one.purse), " in the purse"),
  idle && group("Who would teach you", view.manuals.teachers.map(each => el("li", { className: "entry" }, el("strong", {}, each.said), el("p", {}, each.about), el("p", { className: "muted" }, `It takes ${each.dc ? `some days, and Cultivation against ${each.dc}` : long(each.days)}.${each.twice ? " You roll twice and keep the better one." : ""}`), button("Learn it", () => send("taught", each.said))))),
  group("Languages", (view.tongues.rows || []).map(row => el("li", { className: "entry" },
    el("strong", {}, row.name), el("span", {}, row.step),
    row.words.length > 0 && el("details", {}, el("summary", {}, row.name + " · " + row.words.length + " words"),
      el("p", {}, row.words.map(word => word.replace(" | ", " — ")).join("\n")))))),
  ...idle ? (view.tongues.jade || []).map(name => button("Use the " + name + " tablet overnight", () => send("tongue", "use|" + name + "|1"))) : [],
  group("Books", one.items.filter(item => view.manuals.books[item.id]).map(item => book(item, idle))),
  group("Treasures", one.items.filter(item => item.treasure && !view.manuals.books[item.id]).map(item => treasure(item, idle))),
  group("Carrying", one.items.filter(item => !item.treasure).map(item => row(item, item.cargo)), "Nothing."),
  ...idle ? view.soul.tablets.map(tablet => el("section", { className: "group" }, el("h3", {}, tablet.name),
    el("p", {}, `Reading ${tablet.part} takes ten hours and brings ${tablet.dice} attainment. What goes beyond your next level is lost.`), button("Read it", () => send("tablet", String(tablet.id))))) : [],
  ...idle && view.soul.leaves ? [leaving()] : [],
  el("section", { className: "group" }, el("h3", {}, "Trained in"), el("p", {}, `${one.trained.join(", ")}.`), ...(one.knacks || []).map(text => el("p", {}, text))),
  el("section", { className: "group" }, el("h3", {}, `Insight: ${one.insight.name}`), el("p", {}, one.insight.text)),
  el("section", { className: "group" }, el("h3", {}, "Who you are"), one.who && el("p", {}, one.who), el("p", {}, `From ${one.home}. ${one.reason} ${one.kin || ""}`)),
  view.soul.past ? el("section", { className: "group" }, el("h3", {}, `The life before: ${view.soul.past.name}`), el("p", {}, view.soul.past.dao), el("p", { className: "muted" }, view.soul.past.end)) : null];
}

function languages(free) {
  const { school, friends, hire, hired } = view.tongues;
  if (!school) return [];
  const act = (what, name, days = 1) => send("tongue", [what, name, days].join("|"));
  const days = (what, name, price) => {
    const count = el("input", { type: "number", value: 1, min: 1, required: true, ariaLabel: "Days" });
    return el("form", { className: "act-row tuition", onsubmit: e => { e.preventDefault(); act(what, name, count.value); } },
      el("label", {}, "Days", count), el("button", {}, (what === "hire" ? "Hire" : "Lessons") + " · " + price + " CC a day"));
  };
  return [group("Teacher of languages", school.map(row => el("li", { className: "entry" }, el("strong", {}, row.name),
    free && days("lesson", row.name, 60), free && el("div", { className: "act-row" },
      row.book && button("Word book · 3 GT", () => act("book", row.name)), row.jade && button("Jade tablet · 80 GT", () => act("jade", row.name)))))),
    (hire || hired) && el("section", { className: "group" }, el("h3", {}, "Interpreter"),
      hired ? el("p", {}, hired) : free && days("hire", "Interpreter", 40)),
    free && group("An evening with a friend", friends.map(ask => el("li", { className: "entry" }, button(ask, () => send("tongue", ask)))))];
}

function streets(free) {
  const act = (what, value = "") => send("doorway", what + " | " + value);
  const current = view.doors.find(row => row.here);
  const streets = ["inns", "shops", "homes"].map(kind => group({inns: "Inns", shops: "Shops", homes: "Homes"}[kind],
    view.doors.filter(row => row.kind === kind).map(row => el("li", { className: "entry" },
      el("strong", {}, row.name), row.kind === "homes"
        ? el("p", {}, row.mine ? (row.days ? `Rented · ${row.days} days left` : "Your own roof") : `${row.rooms} ${row.rooms === 1 ? "room" : "rooms"} · ${row.buy} or ${row.rent} a season`)
        : el("p", {}, [row.person, row.trade, row.price].filter(Boolean).join(" · ")),
      row.here ? el("p", { className: "muted" }, "You are here") : free && button(row.mine ? "Go home" : "Visit", () => act("visit", row.name))))));
  if (!current || !free) return streets;
  const offer = el("input", { required: true, autocomplete: "off" });
  const room = current.kind === "homes", inn = current.kind === "inns";
  return [el("section", { className: "group" },
    room ? el("div", { className: "entry" },
      current.seller && !current.mine && el("p", {}, "For sale by " + current.seller),
      (!current.mine || current.days > 0) && el("div", { className: "act-row" },
        button("Buy · " + current.buy, () => act("buy")), button((current.mine ? "Renew" : "Rent a season") + " · " + current.rent, () => act("rent"))),
      current.mine && button("Sleep at home", () => send("sleep", "")),
      (current.works || []).map(work => el("div", { className: "entry" },
        el("p", {}, work.about), work.done ? el("strong", {}, work.name + " · built") : button(`Add ${work.name} · ${work.price}`, () => act("improve", work.name)))))
    : el("form", { className: "entry", onsubmit: event => { event.preventDefault(); act("offer", offer.value); } },
      el("label", {}, inn ? "What you did for the host" : "What you offer the keeper", offer),
      el("button", {}, inn ? "Ask for a month’s keep" : "Bargain")),
    inn && el("div", { className: "act-row" }, Object.entries(view.money.beds).map(([name, price]) => button(`${name} · ${price}`, () => send("sleep", name)))),
    current.kind === "shops" && view.standing && counter(view.standing.shelf)), ...streets];
}

function here() {
  const all = view.known.filter(one => one.here), idle = upright(), free = idle && !view.standing?.errand;
  const town = [streets(free), library(free)];
  return [el("h2", {}, view.place.name), el("p", {}, view.place.about), view.daily && el("p", {}, view.daily), ...(view.library.title ? town.reverse() : town).flat(), ...languages(free),
    group("People", all.filter(one => one.kind === "person").map(one => row(one, toward(one.bond) ? `${one.about.replace(/\.$/, "")}. ${toward(one.bond)}.` : one.about)), "Nobody you know by name."),
    free && view.stones?.at ? button(`Go to ${the(view.stones.at)}`, () => send("yard", "")) : null,
    group("Beside you", view.others.map(other => el("li", { className: "row" }, el("strong", {}, other.name), el("span", {}, other.state === "dead" ? "Dead" : other.wears)))),
    free && view.free && view.others.some(other => other.state !== "dead") ? button("Go your own way", () => send("part", "")) : null,
    group("Played by others", view.elsewhere.filter(other => other.near).map(other => el("li", { className: "entry" }, el("strong", {}, other.name), free && button("Go to them", () => send("join", String(other.id)))))),
    group("Hidden here", view.soul.hidden.filter(one => one.here).map(one => el("li", { className: "entry" }, el("strong", {}, one.things), el("p", {}, `It is ${one.about}. Nobody else knows of it.`), idle && button("Take it back", () => send("unearth", String(one.id)))))),
    group("Lying here", view.known.filter(one => one.kind === "item" && one.at === view.place.name && !one.state).map(one => row(one, one.about))),
    group("Nearby", view.known.filter(one => one.kind === "place" && one.id !== view.place.id && (one.at === view.place.in || one.at === view.place.name)).map(one => row(one)))];
}

/** A painted map that can be drawn closer and pushed about, at first as large as it was painted. What is laid on it keeps its size, and the map stays where it was when the page is drawn again. */
const charts = {};
function chart(name, [wide, high], middle, marks) {
  const at = charts[name] ??= { close: 1 };
  const sheet = el("div", { className: "sheet" }, el("img", { src: `/story/static/map-${name}.jpg`, width: wide, height: high, alt: "", draggable: false }), ...marks);
  const pane = el("div", { className: "pane", onscroll: () => { at.left = pane.scrollLeft; at.top = pane.scrollTop; }, onpointermove: event => event.pointerType === "mouse" && event.buttons === 1 && pane.scrollBy(-event.movementX, -event.movementY),
    onwheel: event => { event.preventDefault(); draw(at.close * Math.exp(event.deltaY / -200), event); },
    ontouchmove: event => { const [one, two] = event.touches; if (!two) return; event.preventDefault();
      const wide = Math.hypot(one.clientX - two.clientX, one.clientY - two.clientY), was = apart; apart = wide; if (was) draw(at.close * wide / was, { clientX: (one.clientX + two.clientX) / 2, clientY: (one.clientY + two.clientY) / 2 }); }, ontouchend: () => { apart = 0; } }, sheet);
  let apart = 0;
  const draw = (close, spot) => {
    const box = pane.getBoundingClientRect(), x = spot ? spot.clientX - box.left : box.width / 2, y = spot ? spot.clientY - box.top : box.height / 2;
    const now = Math.min(3, Math.max(box.width / wide, box.height / high, close)), left = (pane.scrollLeft + x) * now / at.close - x, top = (pane.scrollTop + y) * now / at.close - y;
    at.close = now; size(); pane.scrollTo(left, top);
  };
  const size = () => { sheet.style.width = `${at.close * wide}px`; sheet.classList.toggle("far", at.close < .8); sheet.classList.toggle("close", at.close > 2); };
  size();
  requestAnimationFrame(() => { if (at.left === undefined) draw(at.close); pane.scrollTo(at.left ?? sheet.clientWidth * middle[0] / 100 - pane.clientWidth / 2, at.top ?? sheet.clientHeight * middle[1] / 100 - pane.clientHeight / 2); });
  return el("div", { className: "land" }, pane, el("div", { className: "zooms" },
    el("button", { type: "button", className: "zoom", ariaLabel: "Farther away", onclick: () => draw(Math.ceil(at.close) - 1) }, "\u2212"), el("button", { type: "button", className: "zoom", ariaLabel: "Closer", onclick: () => draw(Math.floor(at.close) + 1) }, "+")));
}
const laid = (mark, [left, top]) => { mark.style.left = `${left}%`; mark.style.top = `${top}%`; return mark; };

/** The land with its cities, far places and schools, or all of Tianxia with the lands one can go to: painted, for whoever has earned the map, and otherwise the names that they have heard. Each place has the level it has, whoever comes; the colour says what that means for this character. */
function countryside() {
  const { grid: [width, height], trail, sites } = view.country;
  const paper = el("canvas", { width, height, className: "tracks" }), ink = paper.getContext("2d");
  for (const [cell, soil] of Object.entries(trail)) {
    ink.fillStyle = "fjg".includes(soil) ? "#a2c676" : "~=".includes(soil) ? "#93cbe7" : "#ffe1a1";
    ink.fillRect(...cell.split(" ").map(Number), 1, 1);
  }
  const glyph = one => one.empty ? "◌" : /fort|post|watch|tower/.test(one.kind) ? "♜" : /shrine|temple|hall/.test(one.kind) ? "⌂" : /harbour|ferry|bridge|boat|lake|wharf/.test(one.kind) ? "≈" : "◆";
  return [paper, ...sites.map(one => laid(el("span", { className: "hamlet", title: one.name + ", " + one.kind }, glyph(one)), one.at)),
    laid(el("span", { className: "footprint", title: view.place.name }), view.map.spot)];
}

function nearby(busy) {
  const { around, actions, signs, sleep } = view.country;
  return group("Around here", [
    ...signs.map(text => el("li", { className: "entry" }, text)),
    ...Object.entries(actions).map(([key, text]) => el("li", { className: "entry" }, busy ? text : button(text, () => send("local", key)))),
    ...sleep && !busy ? [el("li", { className: "entry" }, button("Sleep here", () => send("sleep")))] : [],
    ...around.map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", { className: "muted" }, one.direction + ", " + one.hours + (one.hours === 1 ? " hour" : " hours")),
      !busy && button(view.region.key === "ocean" ? "Go there" : "Walk there", () => send("walk", one.key))))
  ]);
}

let road = "", abroad = false;
const REALMS = [1, 5, 10, 15, 20, 21, 26, 31, 36, 40];  // the level at which each begins
/** A section through the ground. Only the chambers this traveller remembers are inked in. */
const landscape = src => el("img", { className: "landscape", src, alt: "" });

function lamp(oil) {
  return el("small", {}, oil ? `Light left · ${Math.floor(oil / 60)} h ${oil % 60} min` : "No light left");
}

function openings({ ways, oil }) {
  return el("section", { className: "openings" }, el("h3", {}, "Ways on"), lamp(oil),
    ...Object.entries(ways).map(([text, known]) => button(known ? `${text.replace(/\.$/, "")} · to ${known}` : text, () => send("delve", text), "quiet")));
}

function caveBoard() {
  const { sites, oil, buy, guide } = view.delves;
  if (!sites || !Object.keys(sites).length) return [];
  return [el("section", { className: "group" }, el("h3", {}, "Great caves"), lamp(oil),
    guide && upright() && el("div", { className: "entry" }, el("p", {}, "A guide wants company on a short trip below."), button(guide, () => send("errand", guide))),
    buy && upright() && button("Buy lamp oil · 6 h · 5 CC", () => send("delve", "Buy lamp oil")),
    ...Object.entries(sites).map(([name, jobs]) => el("section", {}, el("h4", {}, name),
      ...Object.entries(jobs).map(([key, words]) => el("div", { className: "entry" }, el("p", {}, words),
        upright() && button(key, () => send("delve", key), "quiet"))))))];
}

function quarters({ title, painting, rooms, ways, offers, oil }) {
  const cave = oil !== undefined;
  const here = view.place.name, top = Math.min(...rooms.map(room => room.depth)), levels = Math.max(...rooms.map(room => room.depth)) - top + 1;
  const rows = Array.from({ length: levels }, (_, i) => rooms.filter(room => room.depth === i + top));
  const gap = level => Math.max(70, 114 - level * 8), edges = [16];
  rows.forEach((row, i) => edges.push(edges[i] + gap(top + i)));
  const width = 22 + 116 * Math.max(3, ...rows.map(row => row.length)), height = edges.at(-1) + 12;
  const ink = (tag, attrs, text) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (text) node.textContent = text;
    return node;
  };
  const paper = ink("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": `${title}. You are in ${here}.` });
  const chart = el("div", { className: "burrows" }, paper);
  if (width > 370) paper.style.minWidth = `${width * .9}px`;
  chart.style.height = `min(52dvh, ${height}px)`;
  const colours = ["#87b4a1", "#d89672", "#b09cc7", "#8ea7ce", "#b8aa84"];
  const holders = [...new Set(rooms.map(room => room.side))], colour = side => colours[holders.indexOf(side) % colours.length];
  const points = new Map(), routes = new Set();
  const seam = i => {
    let d = `M0 ${edges[i]}`;
    for (let x = 0; x < width; x += 64) d += ` q32 ${9 * Math.sin(x * .03 + i)} 64 ${5 * Math.cos(x * .04 + i)}`;
    return d;
  };
  rows.forEach((row, i) => {
    const y = (edges[i] + edges[i + 1]) / 2;
    const d = seam(i);
    paper.append(ink("path", { d: d + ` V${height} H0 Z`, fill: "#100e17", opacity: i ? .105 : Math.min(.6, .08 * top) }),
      ink("path", { d, class: "stratum" }), ink("text", { x: 12, y: y + 4, class: "depth" }, cave ? "" : String(i + top)));
    row.forEach((room, j) => {
      const x = 20 + (j + .5) * (width - 20) / row.length;
      points.set(room.name, { x, y: y + 8 * Math.sin(i * 19 + j * 3.8), room });
    });
  });
  const spot = points.get(here);
  const unknown = cave ? rooms.flatMap(room => Array.from({ length: room.unknown }, (_, i) => ({
    from: room.name, status: "open", angle: (i % 2 ? -1 : 1) * (1 + Math.floor(i / 2) * .55)
  }))) : ways.filter(way => !points.has(way.to));
  unknown.forEach(({ status, exit, from, angle: bearing }, i, unseen) => {
    const spot = points.get(from || here), angle = bearing ?? i * 2 * Math.PI / unseen.length + .25;
    const x = Math.max(14, Math.min(width - 14, spot.x + Math.cos(angle) * 84)), y = spot.y + Math.sin(angle) * 40;
    const d = `M${spot.x} ${spot.y} Q${(spot.x + x) / 2} ${y + 4} ${x} ${y}`;
    paper.append(ink("path", { d, class: "tunnel" }), ink("path", { d, class: `thread ${status}` }),
      ink("text", { x, y: y + 4, class: "depth" }, exit ? "↑" : "?"));
  });
  for (const [name, a] of points) for (const [to, status] of Object.entries(a.room.ways)) {
    const b = points.get(to), key = [name, to].sort().join("|");
    if (routes.has(key) || to === here && b.room.ways[name]) continue;
    routes.add(key);
    const long = Math.abs(a.y - b.y) < 20 && Math.abs(a.x - b.x) > 180;
    const mid = (a.y + b.y) / 2 - (long ? 54 : 12);
    const d = `M${a.x} ${a.y} C${a.x + 12} ${mid} ${b.x - 16} ${mid} ${b.x} ${b.y}`;
    paper.append(ink("path", { d, class: "tunnel" }), ink("path", { d, class: `thread ${name === here ? status : "past"}` }));
    if (cave && status === "untried") paper.append(ink("text", { x: (a.x + b.x) / 2, y: mid + 2, class: "depth" }, "?"));
  }
  for (const [name, { x, y, room }] of points) {
    const tint = colour(room.side), r = Math.min(54, 37 + name.length), h = 22 + name.length % 7;
    const hollow = ink("g", { transform: `translate(${x} ${y})` });
    const d = `M${-r} 3 Q${-r - 3} ${-h} -13 ${-h} C9 ${-h - 5} ${r - 3} ${-h + 1} ${r} -3 Q${r + 3} ${h} 8 ${h} Q${-r + 4} ${h + 5} ${-r} 3Z`;
    hollow.append(ink("title", {}, `${name} · ${room.side}`), ink("path", { d, fill: "var(--cf-panel)" }), ink("path", { d, fill: tint, "fill-opacity": ".2", stroke: name === here ? "var(--cf-gold-text)" : tint, "stroke-width": name === here ? 2.6 : 1.2 }));
    const lines = [""];
    for (const word of name.split(" ")) {
      if (lines.at(-1) && lines.at(-1).length + word.length > 13) lines.push("");
      lines[lines.length - 1] += (lines.at(-1) ? " " : "") + word;
    }
    lines.forEach((line, i) => hollow.append(ink("text", { y: 4 + (i - (lines.length - 1) / 2) * 13, "font-size": Math.min(12, 3.2 * r / line.length, 1.8 * h / lines.length) }, line)));
    paper.append(hollow);
  }
  requestAnimationFrame(() => chart.scrollTo(spot.x * paper.clientWidth / width - chart.clientWidth / 2, spot.y * paper.clientHeight / height - chart.clientHeight / 2));
  if (cave) return [el("h2", {}, title), chart, el("p", {}, "? marks an untried opening."), upright() && openings(view.delves)];
  const go = (text, key, style) => upright() && button(text, () => send("vast", key), style);
  const paths = ways.map(({ to, how, status, price }) => el("li", { className: "entry" }, el("strong", {}, to), el("p", {}, how),
    status === "shut" ? el("p", { className: "muted" }, "Shut for now") : status === "held" ? el("div", { className: "act-row" }, price ? go(`Pay ${price} CC`, "Pay for " + to) : null, go("Fight the guard", "Fight for " + to))
      : go(status === "earn" ? "Try to earn passage" : "Go this way", to)));
  return [el("h2", {}, title), painting && landscape(painting), chart,
    group(here, paths), group("While you are here", offers.map(([key, how]) => el("li", { className: "entry" }, go(key, key), el("p", { className: "muted" }, how))))];
}

function map() {
  if (view.delves.rooms) return quarters(view.delves);
  if (view.vast.rooms) return quarters(view.vast);
  const { roads, halls, cities, wilds, camps, springs, groves, veins, forbidden, crossings, stays, region, map: sheet, standing, you: { level, max_hp, trial } } = view, on = standing?.errand || halls.find(one => one.now), realm = level => REALMS.filter(from => from <= level).length, busy = trial === "climbing" || !upright();
  const which = el("div", { className: "lands" }, [region.name, "Tianxia"].map((text, number) => el("button", { type: "button", className: "quiet", ariaPressed: String(abroad === !!number), onclick: () => { abroad = !!number; side(); } }, text)));
  const sea = region.key === "ocean", desert = region.key === "desert", jungle = region.key === "jungle", days = many => many === 1 ? "a day" : `${many} days`;
  const ship = one => `By ship it takes ${days(one.days)}. ${one.poor ? "Work for your passage" : `The fare is ${one.fare}`}.`;
  const set = (kind, one, near = one.plant ? "Take it" : one.riddle ? "Find out what opens it" : "Go in") => !one.days ? button(near, () => send(kind, one.title), "primary") : sea ? button(`Sail there, ${days(one.days)}`, () => send(kind, one.title), "primary") : el("div", { className: "ways" }, one.poor ? null : button(`${jungle ? "Paddle" : "Ride"} there, ${days(one.days)}`, () => send(kind, one.title), "primary"), button(`Walk there, ${days(one.walk)}`, () => send(kind, `${one.title}, on foot`), one.poor ? "primary" : "quiet"));
  if (abroad) {
    const ways = crossings.map(way => el("li", { className: "entry" }, el("strong", {}, way.name), el("p", {}, way.line), el("p", { className: "muted" }, `${way.days} days away, ${way.by}. The passage costs ${way.fare}${way.works ? ", and whoever has not got it works for it on the way" : ""}. What you are here counts for nothing there, and it waits for you until you come back.`),
      on || busy || stays ? null : button(way.title, () => send("cross", way.title))));
    return [which, sheet.world_charted ? chart("world", [1444, 1076], sheet.world, [laid(el("span", { className: "town" }, region.name), sheet.world), ...crossings.map((way, number) => laid(button(way.name, () => ways[number].scrollIntoView({ behavior: "smooth", block: "center" }), "town"), way.at))])
      : el("p", {}, "You have never seen a map with all the lands on it. They are painted, and dear, and most of them are wrong."), stays && el("p", {}, stays), group("The other lands", ways)];
  }
  const about = el("section", { className: "group", id: "place" }), painted = new Set(sheet.painted);
  const mark = one => el("button", { type: "button", title: painted.has(one.title) && sheet.charted ? "" : one.plant?.name ?? one.title, ariaLabel: one.level === undefined ? one.title : `${one.title}, level ${one.level}`, onclick: () => choose(one),
    className: one.vast ? "stamp vast" : one.forbidden ? "stamp forbidden" : one.peace || one.grove || one.rich ? "stamp wild" : one.band ? "stamp" : one.bad ? "stamp wild" : one.level === undefined ? `city ${one.house ? "seat" : ""} ${one.here ? "here" : ""}` : `stamp ${one.plant ? "herb" : one.board ? "hall" : ""} ${realm(one.level) > realm(level) ? "over" : one.level > level ? "above" : ""}` }, one.vast ? "✦" : one.forbidden ? "禁" : one.peace ? "◈" : one.rich ? "泉" : one.grove ? "✳" : one.band ? "△" : one.bad ? "▲" : one.level ?? "");
  const stops = Array.from({ length: 24 }, () => el("i", { className: "stop" }));  // where a camp stands in the course of the year
  const every = [...cities, ...roads, ...halls, ...wilds, ...camps, ...springs, ...groves, ...veins, ...forbidden, ...view.vast.places], marks = new Map(every.map(one => [one, mark(one)]));
  const walk = one => one.walk ? button(`${sea ? "Sail" : "Walk"} there, ${one.walk}`, () => send("travel", one.title), "primary") : button(`Travel by way of ${one.town}`, () => send("travel", one.title), "primary");
  const goes = one => one.here ? el("p", { className: "muted" }, view.wall.text || "You are here.") : on ? el("p", { className: "muted" }, on.title === one.title ? "You are there." : "First comes what you have begun.") : !standing ? el("p", { className: "muted" }, "Nobody sets out who has the trial still ahead.") : stays && !one.shut ? el("p", { className: "muted" }, stays)
    : busy || one.shut ? null : one.grove || one.rich ? walk(one) : set(one.plant ? "gather" : one.riddle ? "fathom" : one.level === undefined ? "travel" : one.board ? "hall" : "errand", one);
  const ways = one => [el("p", {}, `The way there: ${one.by}.`), ...one.why.map(why => el("p", {}, why)), ...one.ways.map(way =>
    el("div", { className: "entry" }, el("strong", {}, way.name), el("p", {}, `${way.wait ? "Leaves in one to four days. " : ""}${days(way.days)} on the way, ${way.fare}. ${way.said}`),
      way.blocked ? el("p", { className: "muted" }, way.blocked) : on || busy || !standing || stays ? null : way.poor && !sea ? el("p", { className: "muted" }, "Not everyone has the fare.") : button(way.poor ? "Work for passage aboard a ship" : way.name, () => send("travel", one.title + way.how))))];
  const roam = one => {
    const form = same(`roam ${view.you.id} ${one.title}`, () => el("form", { className: "entry" },
      el("label", { htmlFor: "stay" }, "For how many days?"), el("input", { id: "stay", type: "number", min: 1, max: 30, value: 3, required: true, inputMode: "numeric" }),
      el("fieldset", {}, el("legend", {}, "What for?"), ["Look around", "Hunt", "Search", "Gather", "Lie in wait"].map((aim, index) => el("label", { className: "tick" }, el("input", { type: "radio", name: "aim", value: aim.toLowerCase(), checked: !index }), aim)))));
    const enter = () => form.reportValidity() && send("roam", `${one.title} for ${form.querySelector("#stay").value} days to ${form.querySelector(":checked").value}`);
    form.onsubmit = event => { event.preventDefault(); enter(); };
    return [el("p", {}, one.here ? "You are here." : sea ? ship(one) : `The way there: ${one.by}. ${one.poor ? `On foot it is ${days(one.walk)}, and ${jungle ? "dugouts" : desert ? "camels" : "horses"} cost more than you have` : `${jungle ? "Dugouts" : desert ? "Camels" : "Fresh horses and boats"} take ${days(one.days)} and cost ${one.fare}`}.`), el("p", {}, one.said), el("p", {}, one.live), el("p", { className: "muted" }, `Danger ${one.bad} of 5: ${one.how}.`), ...one.near.map(text => el("p", {}, text)),
      ...on || busy || !standing || stays ? [goes(one)] : [form, button("Go in", enter, "primary")]];
  };
  const hunts = one => {
    const { name, kind, town, pay, last, read } = one.beast, free = standing && !on && !busy && !stays;
    return [el("p", {}, `They call it ${name}: ${kind}. ${last}`), el("p", {}, `The people of ${town} give ${pay} for being rid of it.`), ...read.map(text => el("p", { className: "deed" }, text)),
      ...one.trail ? [el("p", {}, `Its trail can tell you ${one.trail.next}. Reading it takes ${one.trail.hours} hours and a roll of ${one.trail.skill} against ${one.trail.dc}. If that goes badly wrong, it comes to see who is there.`),
        free && one.days ? el("p", { className: "muted" }, "To read its trail:") : null, free ? set("track", one, "Read its trail") : null] : [el("p", {}, "Whoever knows all of that comes from where it does not look: in a fight you take it by surprise.")], free && one.days ? el("p", { className: "muted" }, "To go in after it at once:") : null];
  };
  const opens = one => [one.entry ? el("p", {}, `What opens it: ${one.entry}`) : null,
    one.riddle ? el("p", {}, `Nobody gets in who has not found out what opens it. Do what you think it is, or sit down before it and watch: that takes ${one.riddle.hours} hours and a roll of ${one.riddle.skill} against ${one.riddle.dc}, and every try makes the next one easier.`) : null];
  const meet = (one, here) => {
    const when = !one.left ? "tonight" : one.left === 1 ? "tomorrow night" : `in ${one.left} nights`;
    return el("div", { className: "entry" }, el("strong", {}, one.title), el("p", {}, `Every ${one.nights} nights, ${one.where}. Next ${when}.`),
      one.goods ? [one.goods.map(item => el("p", {}, item.name, ". ", item.money ? [Object.assign(button(`Buy, ${item.cost}`, () => send("buy", item.name)), { disabled: busy || !item.can }), !busy && button("Lay aside for ⅕", () => send("aside", item.name))]
        : button(`Offer ${item.cost}`, () => suggest(`For ${item.name} I offer `)))),
        Object.entries(one.buys).map(([name, price]) => el("p", {}, name, ". ", !busy && button(`Sell, ${price}`, () => send("sell", name)))),
        !busy && el("div", { className: "act-row" }, button("Go home", () => send("homeward", "")), button("Take precautions", () => suggest("On the way home I ")))]
        : here && !busy && standing && !on && !stays ? button(one.left ? `Wait for it, ${days(one.left)}` : "Spend the evening there", () => send("market", one.title)) : null);
  };
  const market = power => power.trades ? [el("p", {}, power.trades), el("ul", { className: "plain" }, Object.entries(power.holds).map(([name, trade]) => el("li", {}, el("strong", {}, name), `: ${trade}`)))] : [];
  const tells = one => one.peace ? [el("p", {}, `${one.host} welcomes you in the last room. ${one.peace}`), el("p", {}, one.grows), one.shut ? el("p", { className: "muted" }, "Someone with you is not welcome here.") : null] : one.band ? [el("p", {}, one.boss ? `${one.band}, led by ${one.boss}.` : `${one.band} have broken up.`),
    ...one.jobs.map(job => el("div", { className: "entry" }, el("strong", {}, job.title), el("p", {}, job.about)))] : one.plant ? [el("p", {}, one.plant.takes), el("p", {}, one.plant.text),
    el("p", {}, `Taking it is ${one.plant.hours} hours and one roll of ${one.plant.skill} against `, el("strong", {}, one.plant.dc), ". Either way, nothing is left there until it has grown again.")] : one.level === undefined ? [...one.meets.map(each => meet(each, one.here)), ...one.heard.map(text => el("p", {}, text)), one.house ? el("p", {}, `It lives by the ${one.house.sect}, a ${one.house.size} ${one.house.order}. ${one.house.known}`) : null, one.gate ? el("p", {}, one.gate) : null, one.camp ? el("p", {}, `${sea ? "It floats and shifts its moorings" : "It is a camp, and moves on"} in ${days(one.camp.moves)}. ${sheet.charted ? "The small dots are where it stands in the course of a year." : "In a year it goes once round."}`) : null, el("p", {}, one.power.rule), ...market(one.power), el("p", {}, `It lives by this: ${one.power.lives}`), el("p", { className: "muted" }, `${one.power.terms} ${one.power.office}`), one.been && !one.here ? el("p", { className: "muted" }, "You have been there before.") : null] : one.board ? [el("p", {}, `Over the door: ${one.board}. They teach the ${one.dao}.`),
    el("p", {}, `Whoever asks for the board fights two bouts: the best pupil first, then ${one.master}, who has come as far as ${one.rung}. If you lose, you go home with a bar cut into your arm. If you win, the board is yours, to take or to hand back.`),
    one.shut && standing ? el("p", { className: "muted" }, one.shut) : null] : one.level === "?" ? one.beast ? [] : [el("p", {}, "It is on no map, and nobody can tell you how deep it goes. What one sees before it is the only warning.")] : [
    el("p", {}, `What lives there has come as far as ${one.rung}. ${one.deep ? "Going on takes a roll against" : "The base difficulty of the danger is"} `, el("strong", {}, one.hard), one.hard > 20 ? ", and a 20 on the die always does it" : "", one.deep ? ". Looking around takes an hour and no roll." : ". Explore first, then face what you find."),
    one.harm ? el("p", {}, "Every failure costs ", el("strong", {}, one.harm), ` hit points. You have ${max_hp}.`) : null,
    one.grade ? el("p", {}, `What can be found there is of the ${one.grade} grade.${one.walked ? " You have come through it before." : ""}`) : null];
  const choose = one => {
    road = one.title;
    for (const [each, stamp] of marks) stamp.ariaCurrent = String(each === one);
    stops.forEach((stop, season) => { stop.hidden = !one.camp; if (one.camp) laid(stop, one.camp.stops[season]); });
    const card = one.vast ? [el("p", {}, one.by), ...one.entries.map(([i, hint]) => el("div", { className: "entry" }, el("p", {}, hint),
      on || busy || !standing || stays ? null : set("vast", { ...one, title: one.title + " / " + i })))] : one.rich ? [el("p", {}, one.rich + ". " + one.terms), el("p", {}, "From " + one.town + ", " + one.by + "."),
      one.veil !== null && el("p", {}, "Veil strength " + one.veil + ". " + one.hours + " hours left this season."), goes(one),
      one.here && !busy && !stays && el("div", { className: "act-row" }, view.seats.map(choice => button(choice, () => send("vein", choice))))] : one.forbidden ? [el("p", {}, one.said), one.gate && el("p", {}, one.gate), el("p", {}, `Outside ${one.town}.`),
      ...one.here ? [standing && !busy && !on && !stays && one.wait ? button("Wait until it opens", () => send("depth", "wait")) : one.enter && standing && !busy && !on && !stays ? button("Go in", () => send("errand", one.title), "primary") : goes(one)] : [...ways(one), on || !standing || stays ? goes(one) : null]] : one.grove ? [el("p", {}, `${one.km} km from ${one.town}: ${one.by}.`), goes(one)] : one.bad ? roam(one) : one.ways ? [...ways(one), ...tells(one), on || !standing || stays ? goes(one) : null] : [
      one.here ? null : !one.days ? el("p", { className: "muted" }, "It lies right before you.") : el("p", { className: "muted" }, sea ? ship(one) : `The way there: ${one.by}. ${jungle ? "Dugouts" : desert ? "Camels" : "Fresh horses and boats"} take ${days(one.days)} and cost ${one.fare}${one.plant || one.band || one.peace ? "" : ", there and back"}${one.poor ? ", which is more than you have" : ""}. On foot it is ${days(one.walk)}.`),
      ...tells(one), ...opens(one), ...one.beast ? hunts(one) : [], goes(one)];
    // A town and a place inside it share a pin at every zoom.
    const together = sheet.charted ? every.filter(other => other !== one && other.at[0] === one.at[0] && other.at[1] === one.at[1]) : [];
    about.replaceChildren(...[el("h2", {}, one.title), ...together.map(other => button(`Also here: ${other.title}`, () => choose(other), "quiet")), el("p", {}, one.about), ...card].filter(Boolean));
  };
  choose(every.find(one => one.title === road) || every.find(one => one.title === on?.title) || every.find(one => one.title === view.place.name) || every.find(one => one.here) || every[0]);
  const local = el("div", {}, ...caveBoard(), nearby(busy || on || stays));
  if (sheet.charted) return [which, chart(region.key, sheet.size, sheet.spot, [...countryside(), ...stops, ...every.map(one => laid(marks.get(one), one.at))]), local, about,
    el("p", { className: "muted" }, `A large red seal marks a forbidden land. 泉 marks a place rich in qi. A diamond is a spring where you are welcome, a star a place with a power of its own. A filled triangle is wild country, a hollow one a crew’s camp. A dot is a town, and a square is one that lives by a ${view.region.tribe}. A number is a dangerous place and says its level, which stays what it is, however far you come. Gold is above you. Red is a whole realm above you.`), roads.some(one => one.level === "?") ? el("p", { className: "muted" }, "A question mark is a place that is on nobody's map but yours, or the ground of a beast. Nobody can tell you how dangerous it is.") : null, roads.some(one => one.plant) ? el("p", { className: "muted" }, "A leaf is a plant that holds qi, for eating or for selling.") : null, halls.length ? el("p", { className: "muted" }, "A stamp that hangs from a beam is a school with a signboard.") : null];
  const rows = (title, some) => group(title, some.sort((one, two) => (one.days ?? 0) - (two.days ?? 0)).map(one => el("li", { className: "heard" }, marks.get(one), el("button", { type: "button", className: "quiet", onclick: () => { choose(one); about.scrollIntoView({ behavior: "smooth", block: "nearest" }); } }, el("span", {}, el("strong", {}, one.title), one.house && el("small", {}, one.house.sect), one.report && el("small", {}, one.report)), el("span", {}, one.here ? "You are here" : one.grove || one.rich ? one.walk || one.town : !one.days ? "Right before you" : sea ? days(one.days) : `${days(one.days)}, or ${one.walk} on foot`)))));
  return [which, el("p", {}, `You have no map of this land, only the names that you have heard. ${sheet.none}`), local, about, rows("Towns", cities), rows("Vast places", view.vast.places), rows("Forbidden lands", forbidden), rows("Springs", springs), rows("Places rich in qi", veins), rows("Groves", groves), rows("Wild country", wilds), rows("Crews’ camps", camps), rows("Dangerous places", roads.filter(one => !one.plant)), rows("Plants that hold qi", roads.filter(one => one.plant)), rows("Schools with a signboard", halls)];
}

/** The Ways, versions and arts that they have come across: what is theirs, what stands open, and what does not yet. */
function cultivation(match) {
  const { ways, open, closed } = view.journal, small = text => text && el("p", { className: "muted" }, text), idle = calm();
  const entry = (one, ...more) => el("li", {}, el("details", { name: "arts" }, el("summary", {}, el("strong", {}, one.name)), el("p", {}, one.about), small(`${one.from}.`), ...more));
  return [group("Your Ways", ways.filter(match).map(one => el("li", {}, el("details", { name: "arts" }, el("summary", {}, el("strong", {}, one.name), one.version && `, ${one.version}`), small(one.open.length ? `Open to you now: ${one.open.join(", ")}.` : "Nothing more of it is open to you at your level."))))),
    group("Manuals read", view.journal.books.filter(match).map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", {}, one.about)))),
    group("Scriptures read", view.journal.scriptures.filter(match).map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", {}, one.about), small(one.from)))),
    group("Voices in jade", view.journal.jade.filter(match).map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", {}, one.about)))),
    group("Jade tablets", view.journal.tablets.filter(match).map(one => el("li", { className: "entry" }, el("strong", {}, one.name),
      small("In hand: " + (one.held.join(", ") || "none") + ". Learned: " + (one.learned.join(", ") || "none") + "."), ...one.clues.map(small)))),
    group("Open to you", open.filter(match).map(one => {
      const first = begins(one.firsts || []);
      return entry(one, small(one.shut || `Learning it alone takes ${long(one.days)}, and Cultivation against ${one.dc}. A manual or a teacher would give you a second roll.`),
        idle && !one.shut && first, idle && !one.shut && button("Learn it alone", () => send("learn", `${one.said}=${first.chosen}`)));
    })),
    group("Not open to you yet", closed.filter(match).map(one => entry(one, small(one.note || "A manual on it would open it to you. Ask in the library of a sect, or in a city."), idle && one.said && button("Ask for a manual", () => send("seek", one.said)))))];
}

/** What the player writes down for themselves. */
function notes() {
  const text = same(`note ${view.you.id}`, () => el("textarea", { rows: 3, maxLength: 4000, ariaLabel: "A new note" }));
  return el("section", { className: "group" }, el("h3", {}, "Your own notes"),
    el("ul", { className: "plain" }, view.journal.notes.map(note => el("li", {}, el("p", { className: "note" }, note.text), button("Strike out", () => send("note", note.id))))),
    text, el("div", { className: "act-row" }, button("Write it down", () => { const said = text.value.trim(); if (said) { text.value = ""; send("note", said); } })));
}

const where = one => one.at ? `${one.held ? "With" : one.kind === "place" ? "In" : "Last at"} ${one.at}` : "";
let looking = "";
function journal() {
  const list = el("div", { className: "journal-lists" });
  const fill = () => {
    const match = one => !looking || `${one.name || one.things} ${one.about} ${(one.facts || []).join(" ")}`.toLowerCase().includes(looking.toLowerCase());
    const carried = new Set(view.you.items.map(item => item.id));
    const of = kind => view.known.filter(one => one.kind === kind && !carried.has(one.id) && match(one));
    const note = one => one.state || where(one);
    list.replaceChildren(...[
      group("The year", Object.entries(view.you.year || {}).filter(([name, about]) => match({name, about})).map(([name, date]) => el("li", { className: "entry" }, name + " · " + date))),
      group("Papers", view.papers.filter(one => match(one) || match({ name: one.place })).map(one => paper(el, one, true))),
      group("Things that stuck in my mind", view.memories.filter(match).map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", {}, one.about)))),
      ...view.journal ? cultivation(match) : [],
      group("What you found", view.country.findings.filter(match).map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", {}, one.about)))),
      group("Old stones", view.country.stones.filter(match).map(one => el("li", { className: "entry" }, el("strong", {}, one.name + ", " + one.land), el("p", {}, one.about)))),
      group("Roads learned by heart", view.lanes.filter(match).map(one => el("li", { className: "entry" }, el("strong", {}, one.name), el("p", { className: "verse" }, one.about.replaceAll(" / ", "\n")), button("Recite", () => suggest(`I recite the road to ${one.name}: ${one.about}`))))),
      group("Kept in mind", view.known.filter(one => one.pinned && match(one)).map(one => row(one, one.about))),
      group("Hidden", view.soul.hidden.filter(match).map(one => el("li", { className: "row" }, el("strong", {}, one.things), el("span", {}, `${one.place}: ${one.about}`)))),
      group("Earlier exercises · optional", (view.journal?.work || []).filter(match).map(one => el("li", { className: "row" }, el("strong", {}, one.about), el("span", {}, `${one.name}${one.done ? ", ready to show" : ""}`)))),
      group("Promises", view.promises.filter(match).map(one => el("li", { className: "row" }, el("strong", {}, one.about), el("span", {}, [one.name, one.state && `${one.state}`].filter(Boolean).join(", "))))),
      group("People", of("person").map(one => row(one, note(one)))), group("Places", of("place").map(one => row(one))),
      group("Powers", of("faction").map(one => row(one))), group("Things", of("item").map(one => row(one, note(one)))),
      group("Only heard of", of("rumour").map(one => row(one, (one.facts || [])[0]))),
      group("Heard from others", view.news.filter(one => !looking || one.text.toLowerCase().includes(looking.toLowerCase())).map(one => el("li", { className: "row" }, el("span", {}, one.text))))].filter(Boolean));
    if (!list.children.length) list.append(el("p", { className: "muted" }, looking ? "Nothing in the journal matches." : "People, places and promises are written here as you meet them."));
  };
  fill();
  const { on, lines } = view.pictures, paints = el("input", { type: "checkbox", checked: on, onchange: () => { view.pictures.on = paints.checked; call(`/lives/${view.you.id}/pictures`, { on: paints.checked }, "PUT"); } });
  const pictures = el("section", { className: "group" }, el("h3", {}, "Pictures"), el("label", { className: "tick" }, paints, "Paint the great moments"),
    el("div", { className: "gallery" }, lines.map(line => el("button", { type: "button", className: "picture", ariaLabel: "See the picture large", onclick: () => large(line) }, el("img", { src: source(`line-${line}`), alt: "", loading: "lazy", width: 1152, height: 768 })))));
  return [el("label", { className: "find" }, "Find in the journal", el("input", { type: "search", value: looking, oninput: event => { looking = event.target.value; fill(); } })), list, view.journal && notes(), pictures];
}

function about(one) {
  const mine = view.you.items.some(item => item.id === one.id);
  const list = (title, rows) => rows.length ? el("section", { className: "group" }, el("h3", {}, title), el("ul", { className: "plain" }, rows.map(text => el("li", {}, text)))) : null;
  return [el("button", { type: "button", className: "quiet back", onclick: () => { card = null; side(); } }, icon("back"), "Back"),
    one.face && el("img", { className: "face", src: source(one.id), alt: "" }), el("h2", {}, one.label || one.name), ...lines(one.treasure || one.about || "You know little of this yet."),
    el("p", { className: "muted" }, one.state ? `${one.state[0].toUpperCase()}${one.state.slice(1)}.` : mine ? "You carry it." : where(one) && `${where(one)}.`),
    one.bond && toward(one.bond) ? el("p", {}, `${toward(one.bond)}: ${one.bond.why}.`) : null,
    el("div", { className: "act-row" },
      one.kind === "person" && one.here ? button("Talk", () => suggest(`I say to ${one.name}, "`)) : null,
      one.here || mine ? button("Look closer", () => send("you", `I look closely at ${one.name}.`)) : null,
      one.kind === "place" && one.id !== view.place.id ? button("Go there", () => send("you", `I go to ${one.name}.`)) : null,
      el("button", { type: "button", ariaPressed: String(Boolean(one.pinned)), onclick: async () => { await call(`/things/${one.id}/pin`, { pinned: !one.pinned }, "PUT"); one.pinned = !one.pinned; side(); } }, icon("pin"), one.pinned ? "Kept in mind" : "Keep in mind")),
    list("What you know", one.facts), list("What happened", one.events), list("Changes", one.history)];
}

// Start

async function route() {
  playing++;
  hush();
  document.querySelector("#masters").open = false;
  document.querySelector("#master-name").textContent = "Game master";
  document.querySelector("#master-list").replaceChildren();
  document.body.classList.remove("side-open");
  const player = Number(location.hash.slice(1));
  if (player) return play(player);
  showMasters();
  home = await call("");
  const past = home.lives.find(one => one.returns && location.hash === `#again-${one.id}`);
  if (past) return birth({ world: home.worlds.find(one => one.number === past.world), land: past.region, past });
  threshold();
}
await session();
addEventListener("popstate", ({ state }) => { document.body.classList.toggle("side-open", state === "sheet"); // a picture opened from the journal goes back to it
  document.querySelectorAll("#board, #large").forEach(one => one.remove()); });
addEventListener("hashchange", route);
await route();
