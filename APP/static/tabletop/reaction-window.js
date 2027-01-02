// The question of a moment: what happened, what it does to the fighter, and every answer it has, in one window over the panel.
// Every sentence comes finished from the engine (combat/reaction_words.py); this only lays them out and adds up the prices.
import {h} from "./dom.js?v=tablelook1";
import {choose, setting, sign, strokes} from "./reactions.js";
import {renderReadableRules} from "./rules.js?v=tablelook1";

const TRACK = ["Swing", "Hit", "Damage"];
const and = list => list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`;
const capital = text => text.charAt(0).toUpperCase() + text.slice(1);

/** "2 Stamina + 1 CP" and "1 Stamina" together: "3 Stamina and 1 CP". */
export function total(prices) {
  const sum = new Map();
  for (const part of prices.flatMap(price => price ? price.split(" + ") : [])) {
    const [, n, what] = /^(\d+) (.+)$/.exec(part) || [null, 0, part];
    sum.set(what, (sum.get(what) || 0) + Number(n));
  }
  return and([...sum].map(([what, n]) => n ? `${n} ${what}` : what));
}

/**
 * Asks in `dialog` and hands the answer to `done`. `faces`: {foe, own} (own only where the screen plays several fighters).
 * `plan`: the fighter's settings, or null; `changed()` after one of them was set here. `cancel` takes back the player's own
 * ability while it is not sent yet. Returns {key(event), draw(plan), close()}.
 */
export function askWindow(dialog, prompt, {faces, plan, changed, cancel, done}) {
  const {window: asked, context} = prompt, {answers, hp} = asked;
  const byId = new Map(answers.map(row => [row.id, row])), inner = new Set(answers.flatMap(row => row.opens));
  const tops = answers.filter(row => !inner.has(row.id)), solo = answers.length === 1;
  const picks = new Map(answers.filter(row => row.ready || solo).map(row => [row.id, row.usual])), told = new Set();

  const opened = row => row.opens.map(id => byId.get(id)).filter(more => !(more.takes_reaction && row.takes_reaction));
  const chosen = () => [...new Set(tops.filter(row => picks.has(row.id)).flatMap(row => [row, ...opened(row).filter(more => picks.has(more.id))]))];
  const optionOf = row => row.options.find(option => option.id === picks.get(row.id));
  const priceOf = row => optionOf(row)?.price ?? row.price;

  const pass = quiet => done({selection: "DECLINE", ...quiet && {quiet: {turn: asked.turn, abilities: [...new Set(answers.map(row => row.feature_id))]}}});
  const use = () => done({selection: "USE", ...prompt.choice && {option_ids: chosen().map(row => picks.get(row.id))}});

  function press(row) {
    if (solo) return;
    if (!picks.delete(row.id)) {
      if (row.takes_reaction) answers.forEach(other => other.takes_reaction && picks.delete(other.id));
      picks.set(row.id, row.usual);
    }
    draw();
  }

  /** The small (i) and what it opens in place: a finger has no hover card. */
  const more = (key, name) => h("button", {type: "button", class: "more", "data-key": `i ${key}`, "aria-expanded": String(told.has(key)), "aria-label": `Rules of ${name}`,
    onclick: () => { told.delete(key) || told.add(key); draw(); }}, strokes("", "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 11v5.5M12 7.6v.1"));

  function cause() {
    const {name, does, text, card} = asked.cause;
    return h("div", {class: "cause"}, h("p", {tip: () => ({ability: {name, text, hover: card}})}, h("b", null, `${name}: `), does), more("cause", name),
      told.has("cause") && h("div", {class: "detail"}, renderReadableRules(document, text)));
  }

  function answer(row) {
    const on = picks.has(row.id), takes = row.takes_reaction, price = on ? priceOf(row) : row.price, rule = plan?.choices.find(one => one.id === row.feature_id);
    const counted = row.held != null, unit = counted && row.options[0].price.replace(/^\d+ /, "");
    const only = answers.filter(one => one.takes_reaction).length < 2;
    const under = on ? opened(row) : [];
    return [h("div", {class: `answer${on && !solo ? " is-on" : ""}${solo ? " is-solo" : ""}`},
      h(solo ? "div" : "button", {class: "pick", tip: () => ({ability: {name: row.name, text: row.rules || row.does}}), ...!solo && {type: "button", role: takes && !only ? "radio" : "checkbox", "aria-checked": String(on), "data-key": row.id, onclick: () => press(row)}},
        h("span", {class: takes && !only ? "box is-round" : "box"}, strokes("", "m5 12.5 4.5 4.5L19 7.5")), h("span", {class: "name"}, row.name),
        h("span", {class: takes ? "price takes" : "price"}, takes ? [h("strong", null, sign(true), "Your Reaction"), price && h("small", null, `and ${price}`)]
          : [h("strong", null, price || "Free"), h("small", {class: "stays"}, "Reaction stays")]),
        rule?.when && h("span", {class: "when"}, h("b", null, "Trigger: "), rule.when),
        h("span", {class: "does"}, row.does, row.if_needed && h("small", null, " Used only if it is still needed then."))),
      on && row.options.length > 1 && h("div", {class: "choose", role: "group", "aria-label": `${row.name}: choose`}, row.options.map(option =>
        h("button", {type: "button", "data-key": option.id, "aria-pressed": String(picks.get(row.id) === option.id), onclick: () => { picks.set(row.id, option.id); draw(); }},
          counted ? option.price.split(" ")[0] : option.short)), counted && h("small", null, `of ${row.held} ${unit}`)),
      more(row.id, row.name),
      told.has(row.id) && h("div", {class: "detail"}, renderReadableRules(document, row.rules || row.does),
        rule && h("p", null, "From now on", setting([rule], row.name, value => { choose(plan, [rule], value); changed(); draw(); })))),
    under.length > 0 && h("div", {class: "under"}, h("p", {class: "note"}, `With ${row.name} you can also use:`), under.map(answer))];
  }

  function stakes() {
    const after = hp.after, share = n => `${Math.max(0, n) / hp.max * 100}%`;
    return (asked.stakes || after != null) && h("div", {class: "stakes"}, asked.stakes && h("p", null, asked.stakes),
      after != null && h("div", {class: "bar", "aria-hidden": "true"}, h("b", {style: {width: share(after)}}), h("i", {style: {width: share(hp.now - after)}})),
      after != null && h("p", {class: "ends"}, h("span", null, `You have ${hp.now} of ${hp.max}.`), h("b", null, after ? `If you pass: ${after}` : "If you pass: 0, you drop")));
  }

  function draw() {
    const scroll = dialog.querySelector(".inside")?.scrollTop || 0, key = dialog.contains(document.activeElement) && document.activeElement.dataset.key;
    const takes = tops.filter(row => row.takes_reaction), stays = tops.filter(row => !row.takes_reaction);
    const used = chosen(), names = used.map(row => row.name), spends = used.some(row => row.takes_reaction), price = total([spends && "your Reaction", ...used.map(priceOf)]);
    const whole = capital(price) + (spends ? "" : `${price ? ". " : ""}Reaction stays`);
    const foes = asked.to_act, count = answers.length, blocked = asked.blocked || [], later = asked.later || [];
    dialog.replaceChildren(
      h("h2", {id: "ttAskTitle", tabindex: "-1"}, faces.foe, asked.title || prompt.trigger.replace(/\.$/, "")),
      h("div", {class: "inside"},
        faces.own && h("p", {class: "fighter"}, faces.own, prompt.reactor),
        stakes(),
        asked.cause && cause(),
        asked.step != null && h("ol", {class: "track", "aria-label": "How far the attack has come"}, TRACK.map((name, i) =>
          h("li", {class: i < asked.step ? "was" : null, "aria-current": i === asked.step ? "step" : null}, name))),
        asked.spent && h("p", {class: "gone"}, sign(false), h("span", null, h("b", null, "Your Reaction is spent. "), asked.spent)),
        takes.length > 0 && h("section", null, h("h3", null, takes.length > 1 ? "Takes your Reaction: pick one" : "Takes your Reaction",
          foes != null && h("span", null, foes ? `${foes} ${foes === 1 ? "foe" : "foes"} still to act` : "No foe still to act")), takes.map(answer)),
        stays.length > 0 && h("section", null, h("h3", null, takes.length ? "Your Reaction stays: add any" : "Your Reaction stays"), stays.map(answer)),
        later.length > 0 && h("p", {class: "note"}, `Still possible if you pass and it goes on: ${and(later)}.`),
        blocked.length > 0 && h("details", {open: Boolean(dialog.querySelector("details")?.open)},
          h("summary", null, blocked.length === 1 ? "1 more fits this moment but can’t be used" : `${blocked.length} more fit this moment but can’t be used`),
          h("ul", null, blocked.map(([name, why]) => h("li", null, h("b", null, name), `: ${why}`)))),
        h("button", {type: "button", class: "hush", onclick: () => pass(true)}, `Pass, and don’t ask about ${count === 1 ? "this one" : `these ${count}`} until my turn`)),
      h("div", {class: "foot"},
        cancel && h("button", {type: "button", class: "btn", "data-cancel-ability": "", onclick: cancel}, "Cancel ability"),
        h("button", {type: "button", class: "btn", "data-answer": "DECLINE", onclick: () => pass()}, "Pass", h("small", null, "Spend nothing")),
        h("button", {type: "button", class: "btn btn-accent", "data-answer": "USE", disabled: !used.length, onclick: use},
          used.length ? `Use ${names.length > 2 ? `${names[0]} and ${names.length - 1} more` : and(names)}` : "Pick an answer", used.length > 0 && h("small", null, whole))));
    dialog.querySelector(".inside").scrollTop = scroll;
    if (key) [...dialog.querySelectorAll("[data-key]")].find(node => node.dataset.key === key)?.focus({preventScroll: true});
  }

  draw();
  dialog.show();
  dialog.querySelector("h2").focus();
  return {
    // 1 to 9 pick in the order of the window, Enter uses. Escape is the table's own key for every question.
    key(event) {
      if (/^[1-9]$/.test(event.key)) dialog.querySelectorAll(".pick")[event.key - 1]?.click();
      else if (event.key === "Enter" && !event.target.closest("button, summary") && chosen().length) use();
      else return false;
      event.preventDefault();
      return true;
    },
    draw(sheetPlan) { plan = sheetPlan; draw(); },
    close() { dialog.close(); dialog.replaceChildren(); },
  };
}
