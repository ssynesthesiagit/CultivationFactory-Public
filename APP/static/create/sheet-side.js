// The character so far: the name plate, the key numbers and, drawn by the shared character sheet, everything it can do.
// show(sheet) draws it; tryOn(sheet, name) puts on the numbers a choice would give, until show() takes them off again.
import {createFight} from "/static/tabletop/character-sheet.js";
import {h, put, signed} from "/static/tabletop/dom.js";

const known = value => value ?? "—", BLANK = {abilities: ["STR", "DEX", "CON", "INT", "WIS", "CHA"].map(ability => ({ability})), skills: []}; // before a Path is chosen
const facts = sheet => sheet.summary || BLANK;
const NUMBERS = [["Hit points", s => s.hit_points?.maximum], ["Armor Class", s => s.armor_class], ["Speed", s => s.speed_ft && `${s.speed_ft} ft`],
  ["Initiative", s => s.initiative == null ? null : signed(s.initiative)], ["Technique attack", s => s.technique_attack_bonus == null ? null : signed(s.technique_attack_bonus)], ["Technique save", s => s.technique_save_dc && `DC ${s.technique_save_dc}`]];
const pools = s => s.resources?.length ? s.resources : s.resource ? [s.resource] : [];
const trained = s => s.skills.filter(row => row.proficiency !== "none");
const own = sheet => new Set(sheet.buttons.filter(b => b.kind !== "roll").map(b => b.label.split(/: | \+ /)[0])); // an art once, not each way to use it

/** What changes between two sheets, in words: [{label, from, to}], and the names of what is new and what is gone. */
export function compare(before, after) {
  const a = facts(before), b = facts(after), rows = NUMBERS.map(([label, read]) => [label, read(a), read(b)]);
  for (const [i, row] of b.abilities.entries()) if (a.abilities[i].score) rows.push([row.name, a.abilities[i].score, row.score]);
  for (const pool of pools(b)) rows.push([pool.name, pools(a).find(p => p.name === pool.name)?.maximum, pool.maximum]);
  const had = own(before), has = own(after), knew = trained(a).map(row => row.skill), knows = trained(b).map(row => row.skill);
  return {numbers: rows.filter(([, from, to]) => from !== to && to != null).map(([label, from, to]) => ({label, from, to})),
    gained: [...has].filter(name => !had.has(name)), trained: knows.filter(name => !knew.includes(name)),
    lost: [...[...had].filter(name => !has.has(name)), ...knew.filter(name => !knows.includes(name))]};
}

const some = list => list.length > 4 ? `${list.slice(0, 3).join(", ")} and ${list.length - 3} more` : list.join(", ");

export function changeWords({numbers, gained, trained, lost}) {
  return [...numbers.map(({label, from, to}) => from == null ? `${label} ${to}` : `${label} ${from} to ${to}`), gained.length && `gains ${some(gained)}`, trained.length && `trains ${some(trained)}`, lost.length && `loses ${some(lost)}`].filter(Boolean).join(", ");
}

export function createSheet({openName}) {
  const name = h("b"), title = h("span"), about = h("span", {class: "plate-about"});
  const cell = label => { const value = h("b"); return {value, node: h("div", {class: "number"}, h("span", null, label), value)}; };
  const cells = NUMBERS.map(([label]) => cell(label)), pool = h("div", {class: "state"}), scores = h("dl", {class: "scores"}), skills = h("p", {class: "trained"});
  const trying = h("p", {class: "trying"}), fightBox = h("div", {class: "side-fight"}), empty = h("p", {class: "muted side-empty"}, "Attacks and arts stand here as soon as the character has some.");
  const inlay = h("span", {class: "inlay", role: "img"});
  const plate = h("div", {class: "plate"}, inlay, h("button", {type: "button", class: "plate-name", onclick: openName}, name, title, about), h("div", {class: "numbers"}, cells.map(c => c.node)));
  let shown = null, drawnButtons = "";

  function numbers(sheet, base) {
    const s = facts(sheet), was = base && facts(base);
    NUMBERS.forEach(([, read], i) => {
      const value = known(read(s));
      put(cells[i].value, value);
      cells[i].node.classList.toggle("is-new", Boolean(base) && value !== known(read(was)));
    });
    scores.replaceChildren(...s.abilities.map((row, i) => h("div", {class: [was && was.abilities[i].score !== row.score && "is-new", s.key_ability === row.ability && "is-key"].filter(Boolean).join(" "), title: row.name}, h("dt", null, row.ability), h("dd", null, h("b", null, known(row.score)), h("small", null, row.score && signed(row.modifier))))));
    pool.replaceChildren(...pools(s).map(p => h("span", {class: "pool"}, p.name, h("b", null, p.maximum))));
    const list = trained(s);
    skills.replaceChildren(...list.length ? [h("span", {class: "muted"}, "Trained in "), list.map(row => `${row.skill} ${signed(row.bonus)}`).join(", ")] : []);
  }

  return {nodes: [plate, h("div", {class: "side-body"}, scores, pool, fightBox, empty, skills)], trying,
    show(sheet, draft, share) {
      shown = sheet;
      put(name, draft.name || "Not named yet");
      put(title, draft.title || "");
      put(about, [`Level ${draft.level}`, facts(sheet).path, facts(sheet).realm].filter(Boolean).join(", "));
      inlay.style.setProperty("--fill", share);
      inlay.setAttribute("aria-label", `${Math.round(share * 100)} percent of the character is made`);
      numbers(sheet);
      put(trying, "");
      const buttons = sheet.buttons.filter(b => b.kind !== "roll"), drawn = JSON.stringify(buttons);
      empty.hidden = buttons.length > 0;
      if (drawn === drawnButtons) return;
      drawnButtons = drawn;
      const view = createFight({...sheet, buttons}, {press() {}, presets: {value: (_key, picked) => picked, edit() {}}});
      view.update(null);
      fightBox.replaceChildren(...buttons.length ? [view.fight] : []);
    },
    tryOn(sheet, what) {
      const change = compare(shown, sheet);
      numbers(sheet, shown);
      put(trying, `${what}: ${changeWords({...change, numbers: change.numbers.filter(n => !NUMBERS.some(([l]) => l === n.label))}) || (change.numbers.length ? "see the numbers above" : "nothing on this sheet changes")}`);
    },
    takeOff() { if (shown) { numbers(shown); put(trying, ""); } }};
}
