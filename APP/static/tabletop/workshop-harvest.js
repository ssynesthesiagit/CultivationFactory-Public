// Harvest on the Workshop page: your Ground, a source before you, and everything farther out.
import {h} from "./dom.js?v=tablelook1";
import {GRADES, TEMPERS, garden, virtues, wild} from "./workshop-art.js";
import {S, V, asks, card, choice, choices, gauge, lines, list, lotRow, open, risk, show} from "./workshop-parts.js";

const cutting = i => V.harvest.cuttings[i];
const fromCuttings = row => [{arg: "index", kind: "one", lots: cutting, title: "Which cutting", options: row.cuttings.map(i => [i])}];
asks({
  "harvest.claim": () => [{arg: "name", kind: "text", title: "What is it called?"}],
  "harvest.seek": () => [{arg: "name", kind: "text", title: "Where you look"}],
  "harvest.title": () => [{arg: "name", kind: "text", title: "Its name"}],
  "harvest.sow": () => [{arg: "seed", kind: "one", whole: true, title: "A seed, or one of your cuttings", lots: seed => seed.name ? V.seeds.find(s => s.name === seed.name) : cutting(seed.index),
    options: [...V.harvest.cuttings.map((_, index) => [{index}]), ...V.seeds.map(({name}) => [{name}])]}],
  "harvest.lay": row => [{arg: "name", kind: "one", title: "What it is", options: row.things.filter(t => t.available).map(t => [t.name, `${t.name}, ${t.years} years`])}],
  "harvest.pear": () => [{arg: "climb", kind: "one", title: "The ladder", options: [[true, "Climb"], [false, "Stay on the ground"]]},
    !V.harvest.pear && {arg: "stake", kind: "one", title: "Your stake", options: [[null, "Nothing"], ...V.lots.map(lot => [lot.index, lot.name])]}],
  "harvest.restore": () => [{arg: "kind", kind: "one", title: "What is gone", options: [["thing", "A thing"], ["species", "A kind of plant or beast"], ["vein", "A vein"], ["strain", "A strain in your Herbal"]]},
    {arg: "name", kind: "text", title: "Its name", known: [...Object.keys(V.harvest.herbal.squares), ...V.harvest.veins.map(v => v.name)]}],
  "harvest.order": () => [{arg: "name", kind: "text", title: "What you are after", known: V.materials.map(m => m.name)}],
  "harvest.doorstep": () => [{arg: "key", kind: "one", title: "Which square", options: Object.entries(V.harvest.herbal.squares).map(([key, lot]) => [key, lot.name])}],
  "harvest.leave": fromCuttings, "harvest.graft": fromCuttings,
});
const DARK = ["midnight", "new moon", "full moon", "asleep"];
const SAY = {step: n => GRADES[n], temper: n => TEMPERS[n + 2], years: n => `${Math.floor(n).toLocaleString("en-US")}`, guardian: () => "Somebody watches over it"};
const FACTS = [["step", "Grade"], ["phase", "Phase"], ["temper", "Temper"], ["virtue", "Virtue"], ["years", "Years"], ["nature", "Nature"], ["hour", "Its hour"], ["guardian", "Guardian"]];

const account = () => h("section", {class: "block"}, h("h2", {}, `What you owe the land: ${V.harvest.account.now}`), h("p", {class: "muted"}, V.harvest.account.words), gauge({...V.harvest.account, ends: ["it is owed", "it owes you"]}));

/* ---- your Ground ---- */
function ground() {
  const g = V.harvest.ground;
  if (!g.beds) return {scene: wild({}), work: [h("h2", {}, "You have no Ground yet"), h("p", {class: "muted"}, "A piece of earth that is yours, with a few beds in it. What grows there gets older every day, also while you are away."), choices("harvest", g.acts, {main: true}), account()]};
  const pair = S.pair && g.crosses.find(c => String(c.args.beds) === String(S.pair));
  const scene = garden({beds: g.beds, borders: g.borders, pairs: g.crosses.map(c => c.args.beds), picked: S.bed, pair: pair && S.pair,
    onBed: i => open({bed: S.bed === i && !pair ? null : i, pair: null}), onPair: beds => open({pair: beds, bed: null, child: null})});
  return {scene, work: pair ? crossing(g, pair) : S.bed != null && g.beds[S.bed] ? bed(g, g.beds[S.bed]) : whole(g)};
}
const pace = n => n > 1 ? `${n.toLocaleString("en-US")} times as fast` : n === 1 ? "at ordinary Speed" : n === .5 ? "at half Speed" : `${1 / n} times slower`;
function whole(g) {
  return [h("section", {class: "block"}, h("h2", {}, g.name), h("p", {class: "muted"}, `${g.depth_name}, depth ${g.depth} of 9. Everything in it grows ${g.slowed.length && g.speed >= 1 ? "only " : ""}${pace(g.speed)}${g.slowed.length ? `, because ${g.slowed.join(" and ")}` : ""}.${g.deepening ? ` It is being deepened: ${g.deepening} days to go.` : ""}`),
    h("p", {class: g.winter.hungry ? "warn" : ""}, g.winter.words), g.guardian && h("p", {}, `${g.guardian.name || g.guardian} keeps watch.`), g.wall.chance != null && h("p", {class: "muted small"}, `The wall holds against ${g.wall.chance} of 100 thieves.`)),
  choices("harvest", [...(g.winter.hungry ? [g.winter.act] : []), ...g.acts]), h("p", {class: "muted small"}, "Press a bed to plant, feed or pick. Press the ring between two plants to cross them."), account()];
}
function bed(g, b) {
  const name = b.heirloom && {act: "title", args: {bed: b.bed}, title: "Give it a name of its own", available: true};
  return [h("section", {class: "block"}, h("div", {class: "row"}, h("h2", {}, b.empty ? "An empty bed" : b.name), h("button", {type: "button", class: "link", onclick: () => open({bed: null})}, "The whole Ground")),
    b.facts?.virtue ? lotRow({...b.facts, name: [b.grade, b.words].filter(Boolean).join(", ")}) : b.words && h("p", {class: "muted"}, b.words),
    b.border && h("p", {}, b.border), b.ripens && h("p", {}, `It ripens in ${b.ripens.toLocaleString("en-US")} days.`), b.fuel != null && h("p", {class: b.fuel ? "" : "gold"}, b.fuel ? `Fuel for ${b.fuel} more ${b.fuel > 1 ? "years" : "year"}.` : "The fire goes out at the turn of the year unless you feed it."), b.nature && b.nature !== "Still" && h("p", {class: "muted"}, `By nature a ${b.nature}.`)),
  b.panel && risk("harvest", b.panel), choices("harvest", [...b.acts, ...(name ? [name] : [])])];
}
function crossing(g, row) {
  const [a, b] = row.args.beds.map(i => g.beds[i]), into = g.beds.find(one => one.empty), child = row.children.find(c => `${c.phase}${c.virtue}` === S.child) || (row.children.length === 1 || row.by_dice ? row.children[0] : null);
  const names = row.children.map(c => c.virtue), phases = [...new Set(row.children.map(c => c.phase))];
  const say = row.by_dice ? {phase: child.phase} : child && {phase: child.phase, virtue: child.virtue};
  const act = {...row, title: "Cross them", why: row.why || (!into ? "You need an empty bed for the child." : !child ? "Choose what you hope for." : null), args: {...row.args, into: into?.bed, ...say}, children: null};
  act.available = !act.why;
  const options = row.by_dice ? phases.map(phase => row.children.find(c => c.phase === phase)) : row.children;
  return [h("section", {class: "block"}, h("div", {class: "row"}, h("h2", {}, row.title), h("button", {type: "button", class: "link", onclick: () => open({pair: null})}, "Back")), virtues(a.facts.virtue, b.facts.virtue, row.by_dice ? [] : names),
    h("p", {class: "muted"}, row.by_dice ? "These two stand opposite each other. Nobody can say what their child will do, only its Phase." : "The child lies between its parents on the circle.")),
  h("div", {class: "lots"}, options.map(c => lotRow({...c, step: Math.max(a.facts.step, b.facts.step), name: row.by_dice ? `A ${c.phase} herb` : c.name || "A new herb", virtue: row.by_dice ? "" : c.virtue}, {would: row.by_dice ? "" : c.name ? "You know this one." : c.words, pressed: child === c, onclick: () => show({child: `${c.phase}${c.virtue}`})}))),
  choice("harvest", act, {main: true})];
}
asks({"harvest.cross": row => row.available ? [{arg: "name", kind: "text", title: "What you would call it", optional: true}] : []});

/* ---- a Taking ---- */
function taking() {
  const s = V.harvest.source;
  if (!s) return {scene: wild({}), work: [h("h2", {}, "Nothing stands in front of you"), h("p", {class: "muted"}, "A plant, a beast or a stone that is worth taking is found on the road. When you stand before one, you read it here, wait for its hour and choose the Hand."), account()]};
  const scene = wild({name: s.name, words: s.at_hour ? "this is its hour" : "", hour: s.at_hour, night: s.at_hour && DARK.includes(s.facts.hour?.value), held: s.basket.length > 0, gone: s.gone});
  const known = FACTS.filter(([key]) => s.facts[key]).map(([key, title]) => h("div", {}, h("dt", {}, title), h("dd", {class: s.facts[key].known ? "" : "faint"}, s.facts[key].known ? SAY[key]?.(s.facts[key].value) ?? s.facts[key].value ?? "none" : "not read yet")));
  return {scene, work: [h("section", {class: "block"}, h("h2", {}, s.name), s.sign && h("p", {}, s.sign), !s.gone && h("dl", {class: "grid"}, known), s.gone && h("p", {class: "muted"}, `You have taken from this one.${s.again > 0 ? ` It is there again in ${s.again} days.` : ""}`), s.hidden && h("p", {class: "muted"}, "You have hidden it. Nobody else finds it.")),
    s.basket.length > 0 && list("In your basket", h("div", {class: "lots"}, s.basket.map(lot => lotRow(lot)))), s.panel && risk("harvest", s.panel, s.panel.title === s.name ? s.panel.stop ? "Once more?" : "Which Hand?" : s.panel.title), choices("harvest", s.acts), account()]};
}

/* ---- farther out ---- */
function far() {
  const t = V.harvest, o = t.order, empty = t.ground.beds?.find(b => b.empty)?.bed;
  const hunt = o ? card(o.name, o.place, h("p", {class: "num"}, `${o.leads} ${o.leads === 1 ? "lead" : "leads"}`), o.prices?.length > 0 && lines(o.prices), choices("harvest", o.choices))
    : card("Nothing you are after", "Name a thing, and ask until you know where it is.", choices("harvest", [{act: "order", args: {}, title: "Hunt for one thing", available: true}]));
  const veins = t.veins.map(v => card(v.name, `${v.grade} ${v.phase.toLowerCase()}, ${v.virtue.toLowerCase()}. Gallery ${v.gallery} of 6, Breath ${v.breath}.`, lines(v.so_far.slice(-3)),
    choices("harvest", v.choices.map(row => row.act === "quicken" ? {...row, args: {...row.args, bed: empty}, available: row.available && empty != null, why: row.why || (empty == null ? "No bed of yours is empty." : null)} : row))));
  const you = [t.leaf && "You are turning into what you grow.", ...t.status.lines, t.status.sheltered && "The land shelters you and up to ten companions."].filter(Boolean);
  const pear = t.pear && h("p", {class: "num"}, `You ${t.pear.score[0]}, they ${t.pear.score[1]}. This pear is worth ${t.pear.worth}.`);
  const acts = t.acts.filter(row => row.act !== "pear");
  return {list: [list("Where you are", [h("div", {class: "cards"}, choices("harvest", acts), card("One Pear, Two Ladders", "Two people, one pear, and nobody says who climbs.", pear, choices("harvest", t.acts.filter(row => row.act === "pear"))), hunt)]),
    veins.length > 0 && list("Veins you know", [h("div", {class: "cards"}, veins)]),
    t.cuttings.length > 0 && list("Cuttings", [h("div", {class: "lots"}, t.cuttings.map(c => lotRow({...c, name: c.title || c.name}, {would: c.words})))]),
    (you.length > 0 || t.promises.length > 0) && list("You", [lines(you), t.promises.length > 0 && h("p", {}, `They have promised to come when you call: ${t.promises.join(", ")}.`)]), h("div", {class: "narrow"}, account())]};
}

export const harvest = {
  parts: [["ground", "Your Ground"], ["taking", "A Taking"], ["far", "Farther out"]], rank: () => V.harvest.rank.number,
  view: () => ({ground, taking, far})[S.part.harvest](),
};
