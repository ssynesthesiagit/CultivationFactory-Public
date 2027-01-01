// The sheet's cultivation journal: the Aspects this character knows, what it saw in its last fight, and what else it has come across (creation/journal.py). Only that is offered when it gains levels.

import {relayed} from "./dom.js?v=tablelook1";

export function initJournal({h, $, send, url, toast, roll}) {
  const root = $("journal-root");
  const ask = (path, body = {}) => send(url(`advancement/ways/${path}`), body);
  let data = null, aspect = null;

  async function change(path, body, said) {
    try { data = await ask(path, body); }
    catch (error) { toast("error", "Not written down", error.message); return; }
    paint();
    toast("ok", said);
  }

  const row = (title, line, act, ...more) => h("li", {class: "ability journal-row"}, h("div", null, act, h("strong", null, title), ...more), h("p", {class: "muted"}, line));

  const met = one => row(one.name, one.line, h("button", {type: "button", class: "btn btn-sm", onclick: () => void change("strike", {id: one.id}, `${one.name} struck out`)}, "Strike out"),
    one.kind === "aspect" ? "" : h("span", {class: "muted"}, one.kind === "art" ? ` an art of ${one.of}` : ` a version of ${one.of}`),
    h("p", {class: "journal-from"}, [one.how === "heard" ? "" : data.how[one.how], one.from].filter(Boolean).join(": "), one.waits ? h("span", {class: "grow-why"}, ` ${one.waits}`) : null));

  async function ponder(one) {
    root.inert = true; // one try for each fight
    const {total, groups} = await roll(`Think back on ${one.name}`, data.roll, "check"), passed = total >= one.dc || groups[0].value === 20;
    root.inert = false;
    await change("ponder", {id: one.id, passed}, passed ? `Worked out: ${one.name}` : "It went too fast to follow");
  }

  const seen = one => row(one.name, one.line, h("button", {type: "button", class: "btn btn-sm", onclick: () => void ponder(one)}, `Work it out, DC ${one.dc}`),
    h("span", {class: "muted"}, one.of ? ` of ${one.of}, used by ${one.who}` : `, used by ${one.who}`));

  const known = one => h("li", {class: "ability journal-row"}, h("div", null, h("strong", null, one.name), one.version ? h("span", {class: "muted"}, ` as ${one.version.name}`) : ""),
    h("p", {class: "muted"}, one.version?.line || one.line),
    one.open.length ? h("details", null, h("summary", null, `Your level has opened ${one.open.length} more of its arts`), h("p", {class: "muted"}, `${one.open.join(", ")}.`)) : "");

  async function choose(id) {
    aspect = id ? {...await ask("aspect", {id}), id} : null;
    paint();
    root.querySelector("[name=what]").focus();
  }

  function form() {
    const itself = data.all.find(one => one.id === aspect?.id && !one.known);
    const part = (label, rows) => rows.length ? h("optgroup", {label}, ...rows.map(one => h("option", {value: one.id}, one.name))) : "";
    return h("form", {class: "journal-form", onsubmit: event => {
      event.preventDefault();
      const {what, how, source} = event.target.elements;
      aspect = null;
      void change("write", {id: what.value, how: how.value, source: source.value.trim()}, `Written down: ${what.selectedOptions[0].text}`);
    }},
    h("label", {class: "field"}, "Aspect", h("select", {required: true, onchange: event => void choose(event.target.value)},
      h("option", {value: ""}, "Choose…"), ...data.all.map(one => h("option", {value: one.id, selected: one.id === aspect?.id}, one.known ? `${one.name} (known)` : one.name)))),
    h("label", {class: "field"}, "What of it", h("select", {name: "what", required: true, disabled: !aspect}, ...aspect ? [itself ? h("option", {value: itself.id}, "The Aspect itself") : "", part("Versions", aspect.versions), part("Arts", aspect.arts)] : [])),
    h("label", {class: "field"}, "How", h("select", {name: "how"}, ...Object.entries(data.how).map(([key, text]) => h("option", {value: key}, text)))),
    h("label", {class: "field"}, "From whom, or where", h("input", {class: "input", name: "source", maxlength: 120})),
    h("button", {class: "btn btn-accent", disabled: !aspect}, "Write it down"));
  }

  function paint() {
    const open = data.met.filter(one => !data.closed.includes(one.how)), group = (how, title, line) => {
      const rows = data.met.filter(one => one.how === how);
      return rows.length ? h("section", null, h("h2", null, title), h("p", {class: "muted"}, line), h("ul", null, ...rows.map(met))) : "";
    };
    root.replaceChildren(
      data.fight.length ? h("section", null, h("h2", null, "What you saw in your last fight"), h("p", {class: "muted"}, `Think back on one of these for an hour: ${data.roll} against the DC beside it. There is one try for each fight, and it seldom works. What you do not work out stays in the journal, and a manual on it may turn up.`),
        h("ul", null, ...data.fight.map(seen))) : "",
      h("section", null, h("h2", null, "Aspects of the Dao"), h("ul", null, ...data.known.map(known))),
      h("section", null, h("h2", null, "Open to you"), h("p", {class: "muted"}, "A new Aspect, a version of one, or an art of somebody else's Aspect comes from a teacher, a manual, a jade slip, an old inscription, the core of a beast, a place of power, or a fight that you have thought over. What stands here is offered when you gain a level."),
        open.length ? h("ul", null, ...open.map(met)) : h("p", null, "Nothing yet.")),
      group("witnessed", "Seen in a fight", "You know what it does, and not yet how. A sect's library or a bookseller may have a manual on it."),
      group("heard", "Only heard of", "Somebody who has it could show you, or a manual on it."),
      relayed() ? "" : h("section", null, h("h2", null, "Write down what you came across"), form()));
  }

  return async () => {
    try { data = await ask("look"); }
    catch (error) { root.replaceChildren(h("p", {class: "muted"}, `Could not load this: ${error.message}`)); return; }
    paint();
  };
}
