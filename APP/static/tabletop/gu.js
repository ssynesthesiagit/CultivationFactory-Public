import {createDesigns} from "./designs.js";
import {relayed} from "./dom.js?v=tablelook1";

export function initGu(page) {
  const {h} = page, root = page.$("panel-gu");
  const post = (body, path = "gu") => page.send(page.url(path), body);
  const act = (label, body, path) => h("button", {type: "button", class: "btn", onclick: () => change(body, path)}, label);
  const give = (label, body) => act(label, body, "advancement/gu"); // practice on the computer: for nothing
  const bench = createDesigns({title: "Joined Moves", one: "Joined Move", hint: "Choose who leads and who joins.",
    ask: (design, job) => post({do: "bench", design, job}), save: designs => change({do: "joined", designs})});

  async function change(body, path) {
    root.inert = true;
    try {
      Object.assign(page.sheet(), await post(body, path));
      await page.redraw();
    } catch (error) { page.toast("error", "Gu unchanged", error.message); }
    finally { draw(); }
  }

  function card(row, list) {
    const lesson = one => h("p", null, h("b", null, one.name, " · ", one.grade), " ", one.text);
    const more = row.lessons.filter(one => !one.known);
    return h("article", {class: "made"},
      h("p", {class: "made-job"}, row.heart && "Heart Gu · ", row.family, " · ", row.grade),
      h("h3", null, row.name), row.hunger && h("p", {class: "note"}, row.hunger, " · ", row.food),
      h("p", null, h("b", null, row.temper.name), " · ", row.temper.text),
      h("p", null, row.base), h("p", null, h("b", null, "Part · "), row.part),
      row.lessons.filter(one => one.known).map(lesson),
      more.length > 0 && h("details", null, h("summary", null, "More"), more.map(lesson)),
      !relayed() && row.raise_with?.map(id => h("details", null, h("summary", null, row.raise_label),
        h("div", {class: "made-acts"}, [row, list[id]].map(other =>
          give("Keep " + other.temper.name, {do: "raise", ids: [row.id, id], temper: other.temper.name}))))),
      row.action && act(row.label, {do: row.action, ids: [row.id]}));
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
      land.laws.length > 0 && h("div", {class: "made-list"}, land.laws.map(law)),
      h("h3", null, "Undying Gu"), h("p", null, land.heart_name, " · Undying Heart"),
      h("div", {class: "made-list"}, land.rare.map(gu => h("article", {class: "made"},
        h("p", {class: "made-job"}, gu.family, " · ", gu.call.cost[0][0].amount + (land.grain[gu.family] ? 0 : 1), " Honey"),
        h("h3", null, gu.name), h("p", null, gu.text), h("p", null, h("b", null, "Part · "), gu.part_text),
        h("p", {class: "note"}, "Eats ", gu.food)))));
  }

  function draw() {
    const jars = page.sheet().gu;
    const cards = awake => h("div", {class: "made-list"}, jars.list.filter(row => row.awake === awake).sort((a, b) => b.heart - a.heart).map(row => card(row, jars.list)));
    if (jars.joined) bench.update(jars.joined.designs, jars.joined.places);
    root.inert = Boolean(page.live());
    root.replaceChildren(...(jars.land ? [innerLand(jars.land)] : []), h("div", {class: "designs"},
      h("h2", null, jars.title, " · ", jars.depth), cards(true),
      h("h2", null, "In the jars"), cards(false),
      !relayed() && jars.kinds && h("details", null, h("summary", null, "Add a Gu"),
        h("div", {class: "made-acts"}, jars.kinds.map(kind => give(kind.name, {do: "add", ids: [kind.id]}))))),
      ...(jars.joined ? [bench.node] : []));
  }
  page.onLive(() => { root.inert = Boolean(page.live()); });
  return draw;
}
