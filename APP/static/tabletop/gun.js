import {createDesigns} from "./designs.js";
import {icon, relayed} from "./dom.js?v=tablelook1";

const MANY = 40; // cards drawn at once; the search finds the others

export function initGu(page) {
  const {h} = page, root = page.$("panel-gun");
  const post = (body, path = "gun") => page.send(page.url(path), body);
  const act = (label, body, path) => h("button", {type: "button", class: "btn", onclick: () => change(body, path)}, label);
  const give = (label, body) => act(label, body, "advancement/gun"); // practice on the computer: for nothing
  const bench = createDesigns({title: "Joined Moves", one: "Joined Move", hint: "Choose who leads and who joins.",
    ask: (design, job) => post({do: "bench", design, job}), save: designs => change({do: "joined", designs})});
  const jarred = finder("Find a Gun you own"), all = finder("Find any Gun");
  let shelf = null, adding = false;

  async function change(body, path) {
    root.inert = true;
    try {
      const after = await post(body, path);
      Object.assign(page.sheet(), after);
      await page.redraw();
      return after;
    } catch (error) { page.toast("error", "Gun unchanged", error.message); }
    finally { draw(); }
  }

  /** A search field and a family: `show(rows, card)` fills `list` with what fits both. */
  function finder(label) {
    let rows = [], card = null;
    const search = h("input", {type: "search", class: "input", placeholder: label, "aria-label": label, oninput: fill});
    const family = h("select", {class: "input", "aria-label": "Family", onchange: fill});
    const list = h("div", {class: "made-list"}), rest = h("p", {class: "note"});
    function fill() {
      const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
      const fits = rows.filter(row => (!family.value || row.family === family.value)
        && words.every(word => `${row.name} ${row.family} rank ${row.rank} ${row.base}`.toLowerCase().includes(word)));
      list.replaceChildren(...fits.slice(0, MANY).map(card));
      rest.textContent = fits.length > MANY ? `${fits.length - MANY} more. Search or choose a family.` : fits.length ? "" : "No Gun fits.";
    }
    return {node: h("section", {class: "designs"}, h("div", {class: "tools-row"}, h("label", {class: "search"}, icon("search"), search), family), list, rest), show(now, draws) {
      const chosen = family.value, families = [...new Set(now.map(row => row.family))].sort();
      [rows, card] = [now, draws];
      family.replaceChildren(h("option", {value: ""}, "Every family"), ...families.map(name => h("option", {value: name, selected: name === chosen}, name)));
      fill();
    }};
  }

  const head = row => [h("p", {class: "made-job"}, row.heart && "Heart Gun · ", row.family, row.rank && ` · rank ${row.rank}`), h("h3", null, row.name)];

  function card(row, list) {
    const tempers = new Map([[row.temper.name, row.raise_with?.[0]], ...(row.raise_with || []).map(id => [list[id].temper.name, id])]);
    return h("article", {class: "made"}, head(row),
      row.hunger && h("p", {class: "note"}, row.hunger, " · eats ", row.food),
      h("p", null, row.base), h("p", null, h("b", null, "Part · "), row.part),
      h("p", {class: "made-of"}, h("b", null, row.temper.name), " · ", row.temper.text),
      h("div", {class: "made-acts"}, row.action && act(row.label, {do: row.action, ids: [row.id]}),
        !relayed() && row.raise_with && [...tempers].map(([temper, id]) =>
          give(tempers.size > 1 ? `${row.raise_label}, ${temper}` : row.raise_label, {do: "raise", ids: [row.id, id], temper})),
        !relayed() && row.can_bind && give("Bind as Heart Gun", {do: "heart", ids: [row.id]})));
  }

  function innerLand(land) {
    const choose = (label, value, entries, body) => h("label", null, label,
      h("select", {"aria-label": label, onchange: event => change({...body, value: event.target.value})},
        entries.map(name => h("option", {value: name, selected: name === value}, name))));
    const field = (row, index) => h("article", {class: "made"},
      choose("Field " + (index + 1), row.use, Object.keys(land.uses), {do: "field", index}),
      h("p", null, row.bare ? "Bare until your next Full Cultivation Session." : land.uses[row.use]));
    const law = (name, index) => h("article", {class: "made"},
      choose("Law " + (index + 1), name, Object.keys(land.choices).filter(x => name === x || !land.laws.includes(x)), {do: "law", index}),
      h("p", null, land.choices[name]));
    return h("section", {class: "designs"}, h("h2", null, "Inner Land"),
      land.two_fires && choose("Open", land.open, ["Inner Land", "Dao"], {do: "open"}),
      h("p", null, h("b", null, "Honey · " + land.honey), " maximum · recover 1 each turn"),
      h("p", null, h("b", null, "Grain · "), Object.entries(land.grain).map(([family, n]) =>
        family + " " + n + (n >= 10 && land.damage[family] ? " (" + land.damage[family] + (n >= 36 ? " immunity)" : " resistance)") : "")).join(" · ")),
      h("h3", null, "Fields"), h("p", {class: "note"}, "Change one Field and your laws in a Full Cultivation Session."),
      h("div", {class: "made-list"}, land.fields.map(field)),
      land.laws.length > 0 && h("h3", null, "Closed Valley"),
      land.laws.length > 0 && h("div", {class: "made-list"}, land.laws.map(law)));
  }

  /** The short life of a rare body: its clock, and on the computer the ways to win time. */
  function short(tide) {
    async function go(way, pick) {
      const after = await change({do: "tide", way, pick}, "advancement/gun");
      if (after?.told) page.toast("info", tide.name, after.told);
      if (after?.rises) location.href = page.$("level-up").href;
    }
    const row = way => {
      const pick = way.of && h("select", {class: "input", "aria-label": way.label}, way.of.map(({id, name}) => h("option", {value: id}, name)));
      return h("article", {class: "made"}, h("h3", null, way.label), h("p", null, way.line),
        way.of?.length === 0 ? h("p", {class: "note"}, "You own none.")
          : h("div", {class: "made-acts"}, pick, h("button", {type: "button", class: "btn", onclick: () => go(way.do, pick && Number(pick.value))}, way.label)));
    };
    return h("section", {class: "designs"}, h("h2", null, `The tide of the ${tide.name}`), h("p", null, tide.line),
      !relayed() && tide.ways.length > 0 && h("details", null, h("summary", null, "Win time, or let it pass"), h("div", {class: "made-list"}, tide.ways.map(row))));
  }

  /** For practice on the computer: what the jars could become, and every Gun there is. */
  function practice(jars) {
    async function open(event) {
      adding = event.target.open;
      if (!adding || shelf) return;
      shelf = (await post({do: "shelf"}, "advancement/gun")).shelf.map(({id, name, group, line, rank}) => ({id, name, family: group, base: line, rank}));
      all.show(shelf, offer);
    }
    const offer = kind => h("article", {class: "made"}, head(kind), h("p", null, kind.base), h("div", {class: "made-acts"}, give("Add", {do: "add", ids: [kind.id]})));
    const recipe = row => h("article", {class: "made"}, h("p", {class: "made-job"}, row.from.join(" + ")), h("h3", null, row.name), h("p", null, row.line),
      h("div", {class: "made-acts"}, give("Make it", {do: "combine", ids: [row.id]})));
    return [jars.recipes.length > 0 && h("h2", null, "Recipes you have everything for"), jars.recipes.length > 0 && h("div", {class: "made-list"}, jars.recipes.map(recipe)),
      h("details", {open: adding, ontoggle: open}, h("summary", null, "Add a Gun"), all.node)];
  }

  function draw() {
    const jars = page.sheet().gun, draws = row => card(row, jars.list);
    const byRank = jars.list.toSorted((a, b) => b.heart - a.heart || b.rank - a.rank || a.name.localeCompare(b.name));
    const asleep = byRank.filter(row => !row.awake);
    jarred.show(asleep, draws);
    if (jars.joined) bench.update(jars.joined.designs, jars.joined.places);
    root.inert = Boolean(page.live());
    root.replaceChildren(...[jars.land && innerLand(jars.land), jars.tide && short(jars.tide),
      h("div", {class: "designs"}, h("h2", null, `Awake · ${jars.title} · ${jars.depth} dantian`),
        h("p", {class: "note"}, "Families · ", jars.standing.map(([family, n]) => `${family} ${n}`).join(" · ")),
        h("div", {class: "made-list"}, byRank.filter(row => row.awake).map(draws)),
        asleep.length > 0 && [h("h2", null, `Asleep in the jars · ${asleep.length}`), jarred.node], !relayed() && practice(jars)),
      jars.joined && bench.node].filter(Boolean));
  }
  page.onLive(() => { root.inert = Boolean(page.live()); });
  return draw;
}
