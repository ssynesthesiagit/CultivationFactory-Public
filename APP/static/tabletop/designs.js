// The arts a character makes itself (Forged Techniques, Immortal Arts): what it has, good ones to begin with, and a bench to change one.
// The same on the creation page and in the Grow tab. The server says what fits, what it costs and what it does; see creation/forging.py.
import {api} from "./api.js";
import {h, icon, put} from "./dom.js";

const WORDS = {name: ["Name", 1], idea: ["What it is for", 2], picture: ["What is seen", 2]};
/** The design without what the server says about it. */
const bare = ({own, why_not, lines, use, cost, made_of, ...design}) => design;
/** What it is made of, to compare. */
const pieces = design => JSON.stringify({...bare(design), name: "", idea: "", picture: ""});
/** What it is for and what is seen follow every change of a piece; a name somebody gave and what the player has `typed` on this bench stay. */
const changed = (shown, typed, part) => ({...bare(shown), ...Object.fromEntries(Object.keys(WORDS).filter(key => !typed.has(key) && (key !== "name" || shown.name === shown.own.name)).map(key => [key, ""])), ...part});

/** An Immortal Art raised from a Forged Technique follows its new name: `designs` with `now` as its techniques. */
export function reforged(designs, now) {
  const before = designs.forged || [], same = designs.immortal && before.length === now.length;
  const renamed = key => before.reduce((source, old, i) => source.split("@")[0] === `forged:${old.name}` ? source.replace(`forged:${old.name}`, `forged:${now[i].name}`) : source, key);
  return {...designs, forged: now, ...same && {immortal: designs.immortal.map(art => ({...art, source: renamed(art.source), second_source: renamed(art.second_source || "")}))}};
}

/** `ask(design, job)` answers what the builder shows; `save(designs, note, name)` takes the new list; `extra(design)` adds buttons to one that is made. */
export function createDesigns({title, hint, one, ask, save, extra = () => []}) {
  let made = [], places = 0, jobs = [], offers = null, job = "", bench = null, asked = 0;
  const tally = h("span", {class: "tally"}), list = h("div", {class: "made-list"}), work = h("div", {class: "bench"}), said = h("p", {class: "note", role: "status"});
  const more = h("button", {type: "button", class: "btn", onclick: () => offer("")}, "Make one");
  const node = h("section", {class: "choice designs", "aria-label": title, tabindex: -1}, h("header", null, h("h2", null, title), tally), h("p", {class: "hint"}, hint), list, work, said, more);

  /** Only the answer to the last question counts. */
  async function question(design, forJob) {
    const mine = ++asked;
    node.classList.add("is-asking");
    try {
      const answer = await ask(design, forJob);
      if (mine !== asked) return null;
      jobs = answer.jobs;
      put(said, "");
      return answer;
    } catch (error) { if (mine === asked) put(said, error.message || "The rules did not answer. Try again."); return null; } finally { if (mine === asked) node.classList.remove("is-asking"); }
  }

  async function offer(forJob) {
    job = forJob;
    bench = null;
    offers ||= [];
    draw();
    const answer = await question(null, forJob);
    if (!answer) return;
    offers = answer.suggestions;
    draw();
    work.scrollIntoView({block: "nearest"});
  }

  async function shape(design, at) {
    const answer = await question(design, "");
    if (!answer) return;
    const opened = bench?.at !== at;
    bench = {...(opened ? {before: answer.design, typed: new Set()} : bench), at, design: answer.design, groups: answer.groups};
    offers = null;
    draw();
    if (opened) work.scrollIntoView({block: "nearest"});
  }

  function keep(designs, note, name) { made = designs; offers = bench = null; asked++; put(said, ""); node.classList.remove("is-asking"); draw(); save(made.map(bare), note, name); node.focus({preventScroll: true}); }
  const take = (shown, at) => keep(at < 0 ? [...made, shown] : made.map((old, i) => i === at ? shown : old), at < 0 ? "made" : "changed", shown.name);

  /** The bench is done. What the player did not type stays as it was while the pieces are the same. For other pieces the AI says it anew; while it cannot, the server's words stay. */
  async function finish() {
    const {at, before, typed} = bench, design = {...bench.design, ...Object.fromEntries(Object.keys(WORDS).map(key => [key, bench.design[key].trim() || bench.design.own[key]]))};
    const open = design.supporters ? [] : ["idea", "picture"].filter(key => !typed.has(key));
    if (pieces(design) === pieces(before)) for (const key of open) design[key] = before[key];
    else if (open.length) {
      const mine = ++asked;
      node.classList.add("is-asking");
      put(said, "Saying it anew …");
      const words = await api("/api/creation/reword", {body: {design, before: {idea: before.idea, picture: before.picture}}}).catch(() => ({}));
      if (mine !== asked) return;
      for (const key of open) design[key] = words[key] || design[key];
    }
    take(design, at);
  }

  const face = (shown, acts, lead) => h("article", {class: "made"}, lead && h("p", {class: "made-job"}, lead),
    h("h3", null, shown.name), h("p", {class: "made-cost"}, [shown.use, shown.cost].filter(Boolean).join(", ")), shown.picture && h("p", {class: "made-picture"}, shown.picture),
    h("ul", {class: "made-lines"}, shown.lines.map(line => h("li", null, line))), h("p", {class: "made-of"}, shown.made_of.join(", ")), shown.why_not.map(why => h("p", {class: "note"}, why)), h("div", {class: "made-acts"}, acts));
  const act = (label, run, accent) => h("button", {type: "button", class: `btn${accent ? " btn-accent" : ""}`, onclick: run}, label);
  const jobName = id => jobs.find(row => row.id === id)?.name;

  function drawOffers() {
    const tab = (id, name) => h("button", {type: "button", class: "filter", "aria-pressed": String(job === id), onclick: () => offer(id)}, name);
    return [h("header", null, h("h3", null, "What should it do?"), h("button", {type: "button", class: "icon-btn", "aria-label": "Close", onclick: () => { offers = null; draw(); more.focus(); }}, icon("close"))),
      h("div", {class: "kinds", role: "group", "aria-label": "What it should do"}, tab("", "One of each"), jobs.map(row => tab(row.id, row.name))),
      offers.length ? h("div", {class: "offers"}, offers.map(shown => face(shown, [act(`Take ${shown.name}`, () => take(shown, -1), true), act("Change it first", () => shape(bare(shown), -1))], jobName(shown.job))))
        : h("p", {class: "muted"}, node.classList.contains("is-asking") ? "Trying what goes together." : job ? "Nothing this character knows does that." : "Nothing this character knows can be made into one yet. Arts that strike, hold, shelter or heal can."),
      offers.length ? act("Show others", () => offer(job)) : ""];
  }

  /** One piece: a tap puts it in or takes it out. */
  function piece(group, row) {
    const {design} = bench, value = group.one ? row.id : row.chosen ? design[group.key].filter(id => id !== row.id) : [...design[group.key] || [], row.id];
    const [key, inside] = group.key.split("."), next = inside ? {[key]: {...design[key], [inside]: value}} : {[key]: value};
    const closed = Boolean(row.why_not), pick = h("button", {type: "button", class: "piece-pick", dataset: {piece: `${group.key} ${row.id}`}, "aria-pressed": String(row.chosen), disabled: closed, onclick: () => (group.one && row.chosen) || shape(changed(design, bench.typed, next), bench.at)},
      h("b", null, row.name), row.price && h("small", null, row.price), h("span", null, closed ? row.why_not : row.line), !closed && row.gives && h("span", {class: "piece-gives"}, h("b", null, "In a technique: "), row.gives));
    return h("div", {class: `piece${row.chosen ? " is-taken" : ""}${closed ? " is-closed" : ""}`}, pick,
      row.chosen && row.choices && h("select", {class: "input", "aria-label": row.name, onchange: event => shape(changed(design, bench.typed, {choices: {...design.choices, [row.id]: event.target.value}}), bench.at)},
        row.choices.map(choice => h("option", {value: choice.id, selected: choice.id === row.choice}, choice.name))));
  }

  const unfolded = new Set(), shut = new Set();
  function drawGroup(group) {
    const open = group.rows.filter(row => !row.why_not), closed = group.rows.length - open.length, long = open.length > 14, chosen = group.rows.filter(row => row.chosen).map(row => row.name).join(", ");
    const rows = unfolded.has(group.key) ? group.rows : open, box = h("div", {class: "pieces"}), groups = [...new Set(rows.map(row => row.group || ""))];
    box.append(...groups.flatMap(name => [name && h("h4", null, name), ...rows.filter(row => (row.group || "") === name).map(row => piece(group, row))]).filter(Boolean));
    const node = h("details", {class: "piece-group", open: shut.has(group.key) ? false : shut.has(`+${group.key}`) || !long, ontoggle: () => { shut.delete(node.open ? group.key : `+${group.key}`); shut.add(node.open ? `+${group.key}` : group.key); }},
      h("summary", null, h("b", null, group.title), h("span", null, chosen || `${open.length} to choose from`)), group.hint && h("p", {class: "hint"}, group.hint), box,
      closed > 0 && h("button", {type: "button", class: "btn btn-quiet", onclick: () => { unfolded.has(group.key) ? unfolded.delete(group.key) : unfolded.add(group.key); draw(); }}, unfolded.has(group.key) ? "Only what fits" : `Also show the ${closed} that do not fit, and why`));
    return node;
  }

  function drawBench() {
    const {design, groups, at} = bench;
    const words = Object.entries(WORDS).filter(([key]) => !design.supporters || key !== "idea").map(([key, [label, rows]]) => {
      const field = h(rows > 1 ? "textarea" : "input", {class: "input", rows: rows > 1 ? rows : null, "data-piece": key, oninput: () => { design[key] = field.value; bench.typed.add(key); }});
      field.value = design[key];
      return h("label", {class: "design-word"}, h("span", null, label), field);
    });
    return [h("div", {class: "bench-now"}, h("div", {class: "design-words"}, words), h("p", {class: "made-cost"}, `${design.use}, ${design.cost}`), h("ul", {class: "made-lines"}, design.lines.map(line => h("li", null, design.supporters ? [h("b", null, line.slice(0, line.indexOf(":") + 1)), line.slice(line.indexOf(":") + 1)] : line))), design.why_not.map(why => h("p", {class: "note"}, why)),
      h("div", {class: "made-acts"}, h("button", {type: "button", class: "btn btn-accent", disabled: design.why_not.length > 0, onclick: finish}, at < 0 ? "Take it" : "Keep the changes"), act("Leave it", () => { bench = null; asked++; put(said, ""); node.classList.remove("is-asking"); draw(); node.focus({preventScroll: true}); }))),
      h("div", {class: "piece-groups"}, groups.map(drawGroup))];
  }

  function draw() {
    const focus = work.contains(document.activeElement) && document.activeElement.dataset.piece;
    put(tally, `${made.length} of ${places} made`);
    list.replaceChildren(...made.map((shown, at) => bench?.at === at ? "" : face(shown, [act("Change", () => shape(bare(shown), at)), act("Let go", () => keep(made.filter((_, i) => i !== at), "let go", shown.name)), extra(shown)])).filter(Boolean));
    work.hidden = !offers && !bench;
    work.replaceChildren(...(offers ? drawOffers() : bench ? drawBench() : []).flat().filter(Boolean));
    if (focus) work.querySelector(`[data-piece="${CSS.escape(focus)}"]`)?.focus({preventScroll: true});
    more.hidden = !work.hidden || made.length >= places;
    put(more, made.length ? `Make another ${one}` : `Make ${/^[AEIOU]/.test(one) ? "an" : "a"} ${one}`);
  }

  /** `shown`: what the server says to the list as it is now. While a change is still being asked about there is no such answer, and the list stays as the player left it. */
  return {node, update(shown = made, most = places) { made = shown; places = most; if (bench?.at >= made.length) bench = null; draw(); }};
}
